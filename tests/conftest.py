import pytest


@pytest.fixture(autouse=True)
def no_real_errors_db(tmp_path, monkeypatch):
    """A full run (cli.run) would use the real error database in the user's app-data folder: use a temp one."""
    monkeypatch.delenv("WAYREAD_ERRORS_DB", raising=False)
    monkeypatch.setattr("pdfaccess.cli.default_path", lambda: str(tmp_path / "errors.db"))
