from pdfaccess.graph import route_after_inspect, route_after_validate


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
