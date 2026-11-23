"""The LangGraph graph for the quick-fix stage (no AI model needed).

start -> inspect -> (ocr, only when pages are pictures of text) -> tag -> metadata
      -> placeholders -> validate -> (repair: apply_fixers -> metadata -> ... -> validate again, or describe_charts -> report) -> end

The slow stage (describe_charts, a local vision model) runs once, after validation, so the repair loop never repeats it.
"""
from langgraph.graph import END, START, StateGraph

from .nodes.apply_fixers import apply_fixers
from .nodes.describe_charts import describe_charts
from .nodes.inspect_pdf import inspect_pdf
from .nodes.metadata import metadata
from .nodes.ocr import ocr
from .nodes.placeholders import placeholders
from .nodes.report import report
from .nodes.tag import tag
from .nodes.validate import validate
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


def build_graph():
    graph = StateGraph(AgentState)
    for name, node in [("inspect", inspect_pdf), ("ocr", ocr), ("tag", tag), ("apply_fixers", apply_fixers), ("metadata", metadata),
                       ("placeholders", placeholders), ("validate", validate),
                       ("describe_charts", describe_charts), ("report", report)]:
        graph.add_node(name, node)
    graph.add_edge(START, "inspect")
    graph.add_conditional_edges("inspect", route_after_inspect, {"ocr": "ocr", "tag": "tag"})
    graph.add_edge("ocr", "tag")
    graph.add_edge("tag", "metadata")
    graph.add_edge("apply_fixers", "metadata")
    graph.add_edge("metadata", "placeholders")
    graph.add_edge("placeholders", "validate")
    graph.add_conditional_edges("validate", route_after_validate, {"repair": "apply_fixers", "report": "describe_charts"})   # "report" = we are done repairing; the last two steps follow
    graph.add_edge("describe_charts", "report")
    graph.add_edge("report", END)
    return graph.compile()

