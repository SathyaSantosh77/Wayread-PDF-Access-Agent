import pytest

from pdfaccess.graph import route_after_coverage, route_after_inspect, route_after_validate, route_by_coverage


def test_ocr_only_when_pages_are_scans():
    assert route_after_inspect({"scanned_pages": [2, 3]}) == "ocr"
    assert route_after_inspect({"scanned_pages": []}) == "tag"


def test_report_when_nothing_is_fixable():
    assert route_after_validate({"fixable_ids": [], "attempts": 1, "max_attempts": 3}) == "report"


def test_repair_when_fixable_and_progressing():
    state = {"fixable_ids": ["verapdf:7.1-8"], "attempts": 1, "max_attempts": 3, "last_repair_ids": []}
    assert route_after_validate(state) == "repair"


def test_stops_at_attempt_limit():
    state = {"fixable_ids": ["verapdf:7.1-8"], "attempts": 3, "max_attempts": 3, "last_repair_ids": []}
    assert route_after_validate(state) == "report"


def test_stops_when_same_problems_repeat():
    state = {"fixable_ids": ["verapdf:7.1-8"], "attempts": 1, "max_attempts": 3, "last_repair_ids": ["verapdf:7.1-8"]}
    assert route_after_validate(state) == "report"


@pytest.mark.parametrize("verdict, path", [
    ("untagged", "tag"),
    ("badly", "tag_and_carry"),
    ("partly", "tag_and_carry"),
    ("fully", "keep"),
])
def test_each_coverage_verdict_goes_to_its_path(verdict, path):
    assert route_by_coverage({"coverage": {"verdict": verdict}}) == path


def test_no_coverage_falls_back_to_tagging():
    assert route_by_coverage({}) == "tag"


def test_coverage_set_to_none_falls_back_to_tagging():
    assert route_by_coverage({"coverage": None}) == "tag"


def test_coverage_without_a_verdict_falls_back_to_tagging():
    assert route_by_coverage({"coverage": {}}) == "tag"


def test_unknown_verdict_falls_back_to_tagging():
    assert route_by_coverage({"coverage": {"verdict": "something new"}}) == "tag"


def test_coverage_that_is_a_string_falls_back_to_tagging():
    assert route_by_coverage({"coverage": "fully"}) == "tag"


def test_coverage_that_is_a_list_falls_back_to_tagging():
    assert route_by_coverage({"coverage": ["fully"]}) == "tag"


def test_verdict_that_is_a_list_falls_back_to_tagging():
    assert route_by_coverage({"coverage": {"verdict": ["fully"]}}) == "tag"


def test_verdict_that_is_a_dict_falls_back_to_tagging():
    assert route_by_coverage({"coverage": {"verdict": {"name": "fully"}}}) == "tag"


@pytest.mark.parametrize("verdict, scanned, path", [
    ("fully", [], "keep"),
    ("fully", [2], "keep"),           # a fully tagged file keeps its tags even if a page looks scanned
    ("partly", [], "tag"),
    ("badly", [], "tag"),
    ("untagged", [], "tag"),
    ("untagged", [1], "ocr"),
    (None, [], "tag"),
])
def test_route_after_coverage(verdict, scanned, path):
    state = {"scanned_pages": scanned}
    if verdict is not None:
        state["coverage"] = {"verdict": verdict}
    assert route_after_coverage(state) == path
