import os

from pdfaccess.nodes import validate


def test_verapdf_is_found_in_an_install_folder_when_it_is_not_on_the_path(tmp_path, monkeypatch):
    monkeypatch.delenv("VERAPDF_CLASSPATH", raising=False)
    monkeypatch.setattr(validate.shutil, "which", lambda name: None)
    folder = tmp_path / "VeraPDF"
    folder.mkdir()
    program = folder / ("verapdf.bat" if os.name == "nt" else "verapdf")
    program.write_text("")
    monkeypatch.setattr(validate, "VERAPDF_FOLDERS", [str(tmp_path / "nothing here"), str(folder)])
    assert validate._command() == [str(program)]


def test_verapdf_is_missing_when_it_is_nowhere(tmp_path, monkeypatch):
    monkeypatch.delenv("VERAPDF_CLASSPATH", raising=False)
    monkeypatch.setattr(validate.shutil, "which", lambda name: None)
    monkeypatch.setattr(validate, "VERAPDF_FOLDERS", [str(tmp_path)])
    assert validate._command() is None
