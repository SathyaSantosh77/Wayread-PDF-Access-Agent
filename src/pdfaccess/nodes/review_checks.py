"""Node: run the report-only checks (review_checks.py) on the finished file, just before the report.

A check that fails on an unusual file is skipped, never stopping the run.
"""
from ..review_checks import CHECKS


def review_checks(state):
    lines = list(state.get("checks", []))                 # lines an earlier step already added
    for check in CHECKS:
        try:
            lines.extend(check(state["working_pdf"]))
        except Exception:
            continue
    return {"checks": lines}
