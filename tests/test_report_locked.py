import os

import pytest


def test_a_locked_output_name_gets_a_new_number_and_the_report_says_so(tmp_path, monkeypatch):
    import shutil as real_shutil
    from pdfaccess.nodes import report as report_node
    work = tmp_path / "w.pdf"
    work.write_bytes(b"%PDF-1.4 fake")
    original = real_shutil.copyfile

    def locked_first(src, dst):
        if dst.endswith("(accessible).pdf"):
            raise PermissionError(13, "Permission denied", dst)
        return original(src, dst)

    monkeypatch.setattr(report_node.shutil, "copyfile", locked_first)
    state = {"input_path": str(tmp_path / "a.pdf"), "working_pdf": str(work), "validated": True, "agent_issues": [],
             "validator_issues": [], "notes": []}
    result = report_node.report(state)
    assert result["output_pdf"].endswith("a (accessible 2).pdf") and os.path.exists(result["output_pdf"])
    text = open(result["output_report"], encoding="utf-8").read()
    assert "accessible 2" in text and "open in a PDF reader" in text


def test_a_name_that_is_never_free_still_raises(tmp_path, monkeypatch):
    from pdfaccess.nodes import report as report_node
    work = tmp_path / "w.pdf"
    work.write_bytes(b"x")

    def always_locked(src, dst):
        raise PermissionError(13, "Permission denied", dst)

    monkeypatch.setattr(report_node.shutil, "copyfile", always_locked)
    with pytest.raises(PermissionError):
        report_node.report({"input_path": str(tmp_path / "a.pdf"), "working_pdf": str(work)})


def test_the_report_lists_each_figure_to_review(tmp_path):
    from pdfaccess.nodes import report as report_node
    work = tmp_path / "w.pdf"
    work.write_bytes(b"%PDF-1.4 fake")
    state = {"input_path": str(tmp_path / "a.pdf"), "working_pdf": str(work), "validated": True,
             "agent_issues": [{"id": "agent:chart-ai-words-only", "description": "The model gave no data. Pages: 2."}],
             "review": [(2, None, None, None, "near the top", "AI description to check"),
                        (5, "3", "Amended timeline", "second", "near the bottom", "AI description to check"),
                        (6, None, "", None, "in the middle", "AI description to check")]}
    text = open(report_node.report(state)["output_report"], encoding="utf-8").read()
    assert "  - Figure on page 2, near the top: AI description to check." in text
    assert '  - Second figure on page 5 (printed 3), near the bottom, under "Amended timeline": AI description to check.' in text
    assert "  - Figure on page 6, in the middle, before the first heading: AI description to check." in text
