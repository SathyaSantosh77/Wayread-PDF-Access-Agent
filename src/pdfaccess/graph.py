"""The LangGraph graph for the quick-fix stage (no AI model needed).

start -> inspect -> coverage -> (ocr, only when pages are pictures of text) -> tag
      -> solve (metadata, placeholders, validate) -> (repair: apply_fixers -> solve again, or describe_charts -> report) -> end

coverage measures how well the file is already tagged; it only measures, nothing is switched on yet (every file still
goes to tag; route_by_coverage is not used in the graph).

The slow stage (describe_charts, a local vision model) runs once, after validation, so the repair loop never repeats it.
"""
from langgraph.graph import END, START, StateGraph

from .nodes.apply_fixers import apply_fixers
from .nodes.coverage import coverage
from .nodes.describe_charts import describe_charts
from .nodes.inspect_pdf import inspect_pdf
from .nodes.ocr import ocr
from .nodes.report import report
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


def build_graph():
    graph = StateGraph(AgentState)
    for name, node in [("inspect", inspect_pdf), ("coverage", coverage), ("ocr", ocr), ("tag", tag), ("solve", solve),
                       ("apply_fixers", apply_fixers), ("describe_charts", describe_charts), ("report", report)]:
        graph.add_node(name, node)
    graph.add_edge(START, "inspect")
    graph.add_edge("inspect", "coverage")       # measures the original; route_by_coverage is not switched on yet
    graph.add_conditional_edges("coverage", route_after_inspect, {"ocr": "ocr", "tag": "tag"})
    graph.add_edge("ocr", "tag")
    graph.add_edge("tag", "solve")
    graph.add_conditional_edges("solve", route_after_validate, {"repair": "apply_fixers", "report": "describe_charts"})   # "report" = we are done repairing; the last two steps follow
    graph.add_edge("apply_fixers", "solve")
    graph.add_edge("describe_charts", "report")
    graph.add_edge("report", END)
    return graph.compile()

