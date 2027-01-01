"""Node: run the report-only checks (review_checks.py) on the finished file, just before the report.

A check that fails on an unusual file is skipped, never stopping the run.
"""
from ..review_checks import CHECKS, pages_text, unmapped_characters


def review_checks(state):
    lines = list(state.get("checks", []))                 # lines an earlier step already added
    for check in CHECKS:
        try:
            lines.extend(check(state["working_pdf"]))
        except Exception:
            continue
    update = {"checks": lines}
    try:
        count, pages = unmapped_characters(state["working_pdf"])
    except Exception:
        count = 0
    if count:                                       # a real gap, not a judgment call: an issue, with the count
        issues = [i for i in state.get("agent_issues", []) if i["id"] != "agent:unmapped-characters"]
        issues.append({"id": "agent:unmapped-characters", "source": "agent", "fixable": False, "count": count,
                       "description": f"{count} character(s) still have no Unicode value, so a screen reader cannot "
                                      f"read them ({pages_text(pages)})."})
        update["agent_issues"] = issues
    return update
