"""Runs the whole graph on a real file. Skipped unless the free tools are installed:
opendataloader-pdf (needs Java) and veraPDF (see the README)."""
import hashlib
import os
import shutil
import shutil as sh

import pikepdf
import pytest

from pdfaccess.cli import run

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "untagged-syllabus.pdf")
have_tools = sh.which("opendataloader-pdf") and (os.environ.get("VERAPDF_CLASSPATH") or sh.which("verapdf"))
pytestmark = pytest.mark.skipif(not have_tools, reason="needs opendataloader-pdf and veraPDF")


def digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def test_syllabus_end_to_end(tmp_path):
    src = tmp_path / "Syllabus.pdf"
    shutil.copyfile(FIXTURE, src)
    before = digest(src)
    state = run(str(src), lang="en-US")

    assert digest(src) == before, "the original must never change"
    assert os.path.exists(state["output_pdf"]) and os.path.exists(state["output_report"])
    with pikepdf.open(state["output_pdf"]) as pdf:
        assert "/StructTreeRoot" in pdf.Root          # it is tagged now
        assert str(pdf.Root.Lang) == "en-US"
    report = open(state["output_report"], encoding="utf-8").read()
    assert "The original file was not changed" in report
    assert state["attempts"] >= 1
