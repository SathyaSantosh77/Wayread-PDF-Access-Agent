"""The LangGraph graph for the quick-fix stage (no AI model needed).

start -> inspect -> coverage -> (ocr, only when pages are pictures of text) -> tag
      -> solve (metadata, placeholders, validate) -> (repair: apply_fixers -> solve again, or describe_charts -> report) -> end

coverage measures how well the original is already tagged. A "fully" tagged file skips ocr and tag and goes straight to
solve, so the author's own tags and descriptions are kept. A "badly" or "partly" tagged file is re-tagged, then
carry_over copies the author's real image descriptions onto the new tags (tag -> carry_over -> solve).

The slow stage (describe_charts, a local vision model) runs once, after validation, so the repair loop never repeats it.
"""
from langgraph.graph import END, START, StateGraph

from .nodes.apply_fixers import apply_fixers
from .nodes.captions import caption_alts
from .nodes.carry_over import carry_over
from .nodes.coverage import coverage
from .nodes.describe_charts import describe_charts
from .nodes.inspect_pdf import inspect_pdf
from .nodes.ocr import ocr
from .nodes.report import report
from .nodes.review_checks import review_checks
from .nodes.solve import solve
from .nodes.tag import tag
from .state import AgentState


def route_after_inspect(state):
    return "ocr" if state.get("scanned_pages") else "tag"


def route_after_validate(state):
    """Repair only when something a node can fix is still wrong, and only while it is making progress."""
    fixable = state.get("fixable_ids", [])
    if not fixable:
        return "report"
    if state.get("attempts", 0) >= state.get("max_attempts", 3):
        return "report"
    if fixable == state.get("last_repair_ids", []):     # same problems as last time: stop, do not loop
        return "report"
    return "repair"


VERDICT_TO_PATH = {
    "untagged": "tag",
    "badly": "tag_and_carry",
    "partly": "tag_and_carry",
    "fully": "keep",
}


def route_by_coverage(state):
    """Pick the next path from the coverage verdict. Anything missing or
    unknown means "tag": it is what Wayread does today, so it is the safe choice."""
    coverage = state.get("coverage")
    verdict = coverage.get("verdict") if isinstance(coverage, dict) else None
    if not isinstance(verdict, str):
        return "tag"
    return VERDICT_TO_PATH.get(verdict, "tag")


def route_after_coverage(state):
    """After measuring the original: a fully tagged file keeps its own tags and goes straight to solve.
    Every other file goes the usual way (ocr when pages are pictures of text, then tag). "tag_and_carry" also
    takes the usual way until the carry_over node exists."""
    if route_by_coverage(state) == "keep":
        return "keep"
    return route_after_inspect(state)


def route_after_tag(state):
    """After tag: files whose original was "badly" or "partly" tagged go to carry_over, which copies the author's
    real image descriptions onto the new tags. Everything else (untagged, missing or garbled coverage) goes to solve."""
    coverage = state.get("coverage")
    verdict = coverage.get("verdict") if isinstance(coverage, dict) else None
    return "carry_over" if verdict in ("badly", "partly") else "solve"


def build_graph():
    graph = StateGraph(AgentState)
    for name, node in [("inspect", inspect_pdf), ("coverage", coverage), ("ocr", ocr), ("tag", tag), ("carry_over", carry_over), ("solve", solve),
                       ("apply_fixers", apply_fixers), ("describe_charts", describe_charts),
                       ("caption_alts", caption_alts), ("review_checks", review_checks), ("report", report)]:
        graph.add_node(name, node)
    graph.add_edge(START, "inspect")
    graph.add_edge("inspect", "coverage")       # measures how well the original is already tagged
    graph.add_conditional_edges("coverage", route_after_coverage, {"keep": "solve", "ocr": "ocr", "tag": "tag"})
    graph.add_edge("ocr", "tag")
    graph.add_conditional_edges("tag", route_after_tag, {"carry_over": "carry_over", "solve": "solve"})
    graph.add_edge("carry_over", "solve")
    graph.add_conditional_edges("solve", route_after_validate, {"repair": "apply_fixers", "report": "describe_charts"})   # "report" = we are done repairing; the last two steps follow
    graph.add_edge("apply_fixers", "solve")
    graph.add_edge("describe_charts", "caption_alts")    # pictures still undescribed point to a describing caption
    graph.add_edge("caption_alts", "review_checks")      # report-only checks on the finished file
    graph.add_edge("review_checks", "report")
    graph.add_edge("report", END)
    return graph.compile()

