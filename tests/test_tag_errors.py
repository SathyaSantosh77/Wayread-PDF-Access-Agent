import os
import pytest

from pdfaccess.nodes import tag as tag_module


class Result:
    def __init__(self, returncode, stderr="", stdout=""):
        self.returncode, self.stderr, self.stdout = returncode, stderr, stdout


def _state(tmp_path):
    src = tmp_path / "a.pdf"
    src.write_bytes(b"%PDF-1.4")
    return {"work_dir": str(tmp_path), "working_pdf": str(src)}


def test_old_java_is_named_in_plain_words(monkeypatch, tmp_path):
    monkeypatch.setattr(tag_module.shutil, "which", lambda name: "odl")
    bad = Result(1, stderr="Exception in thread main java.lang.UnsupportedClassVersionError: x (class file version 55.0)")
    monkeypatch.setattr(tag_module.subprocess, "run", lambda *a, **k: bad)
    with pytest.raises(RuntimeError) as error:
        tag_module.tag(_state(tmp_path))
    assert "Java is too old" in str(error.value) and "Temurin" in str(error.value)


def test_a_tagger_too_new_to_write_tagged_pdfs_says_how_to_go_back(monkeypatch, tmp_path):
    monkeypatch.setattr(tag_module.shutil, "which", lambda name: "odl")
    removed = Result(2, stdout="--format tagged-pdf is removed. The tagged PDF output moved to OpenDataLoader Accessure")
    monkeypatch.setattr(tag_module.subprocess, "run", lambda *a, **k: removed)
    with pytest.raises(RuntimeError) as error:
        tag_module.tag(_state(tmp_path))
    assert "too new" in str(error.value) and 'pip install "opendataloader-pdf<2.6"' in str(error.value)


def test_other_failures_keep_the_tool_output(monkeypatch, tmp_path):
    monkeypatch.setattr(tag_module.shutil, "which", lambda name: "odl")
    monkeypatch.setattr(tag_module.subprocess, "run", lambda *a, **k: Result(1, stderr="something else broke"))
    with pytest.raises(RuntimeError) as error:
        tag_module.tag(_state(tmp_path))
    assert "something else broke" in str(error.value)


def test_without_the_command_the_python_function_is_used(monkeypatch, tmp_path):
    import sys
    import types
    seen = {}

    def fake_convert(src, output_dir=None, format=None, quiet=False):
        seen.update(src=src, output_dir=output_dir, format=format)
        open(os.path.join(output_dir, "a_tagged.pdf"), "wb").write(b"%PDF-1.4")

    fake = types.ModuleType("opendataloader_pdf")
    fake.convert = fake_convert
    monkeypatch.setitem(sys.modules, "opendataloader_pdf", fake)
    monkeypatch.setattr(tag_module.shutil, "which", lambda name: None)
    result = tag_module.tag(_state(tmp_path))
    assert seen["format"] == "tagged-pdf" and result["working_pdf"].endswith("a_tagged.pdf")


def test_missing_java_is_named_when_there_is_no_command(monkeypatch, tmp_path):
    import sys
    import types

    def fake_convert(*a, **k):
        raise FileNotFoundError("java")

    fake = types.ModuleType("opendataloader_pdf")
    fake.convert = fake_convert
    monkeypatch.setitem(sys.modules, "opendataloader_pdf", fake)
    monkeypatch.setattr(tag_module.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError) as error:
        tag_module.tag(_state(tmp_path))
    assert "Java is not installed" in str(error.value)


def test_the_packaged_program_ignores_a_tagger_on_the_path(monkeypatch, tmp_path):
    import sys
    import types
    seen = {}

    def fake_convert(src, output_dir=None, format=None, quiet=False):
        seen["used"] = "own copy"
        open(os.path.join(output_dir, "a_tagged.pdf"), "wb").write(b"%PDF-1.4")

    fake = types.ModuleType("opendataloader_pdf")
    fake.convert = fake_convert
    monkeypatch.setitem(sys.modules, "opendataloader_pdf", fake)
    monkeypatch.setattr(tag_module.sys, "frozen", True, raising=False)
    monkeypatch.setattr(tag_module.shutil, "which", lambda name: "C:/other/opendataloader-pdf.exe")
    monkeypatch.setattr(tag_module.subprocess, "run", lambda *a, **k: pytest.fail("the PATH tagger was used"))
    tag_module.tag(_state(tmp_path))
    assert seen["used"] == "own copy"
