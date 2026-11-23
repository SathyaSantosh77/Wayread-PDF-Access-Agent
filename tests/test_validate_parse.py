import json

from pdfaccess.nodes.validate import parse_result


def fake(compliant, rules):
    return json.dumps({"report": {"jobs": [{"validationResult": [{
        "compliant": compliant,
        "details": {"ruleSummaries": [{"clause": c, "testNumber": t, "failedChecks": n, "description": d} for c, t, n, d in rules]}}]}]}})


def test_passing_file_has_no_issues():
    passed, issues = parse_result(fake(True, []))
    assert passed and issues == []


def test_rules_are_marked_fixable_or_not():
    passed, issues = parse_result(fake(False, [("7.2", 34, 10, "Natural language ..."), ("7.21.8", 1, 2, "The .notdef glyph ...")]))
    by_id = {i["id"]: i for i in issues}
    assert not passed
    assert by_id["verapdf:7.2-34"]["fixable"] is True
    assert by_id["verapdf:7.21.8-1"]["fixable"] is False          # no fixer for this rule yet


def test_font_embedding_rule_is_fixable():
    passed, issues = parse_result(fake(False, [("7.21.4.1", 1, 2, "font programs ...")]))
    by_id = {i["id"]: i for i in issues}
    assert by_id["verapdf:7.21.4.1-1"]["fixable"] is True
    assert "fonts are not stored" in by_id["verapdf:7.21.4.1-1"]["description"]


def test_rule_with_a_registered_fixer_is_marked_fixable():
    passed, issues = parse_result(fake(False, [("7.21.4.2", 2, 11, "If the FontDescriptor dictionary ...")]))
    by_id = {i["id"]: i for i in issues}
    assert by_id["verapdf:7.21.4.2-2"]["fixable"] is True
    assert "incorrect list of its glyphs" in by_id["verapdf:7.21.4.2-2"]["description"]
