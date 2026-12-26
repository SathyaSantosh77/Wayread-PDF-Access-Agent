import json

from pdfaccess import settings


def test_a_missing_file_gives_the_defaults(tmp_path):
    assert settings.load(str(tmp_path / "none.json")) == settings.DEFAULTS


def test_choices_are_saved_and_read_back(tmp_path):
    path = str(tmp_path / "s.json")
    assert settings.save({"font_size": 18, "theme": "dark", "save_dir": str(tmp_path)}, path)
    assert settings.load(path) == {"font_size": 18, "theme": "dark", "save_dir": str(tmp_path),
                                   "model": settings.DEFAULT_MODEL}


def test_a_broken_file_is_ignored(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{not json")
    assert settings.load(str(path)) == settings.DEFAULTS


def test_bad_values_are_replaced_by_safe_ones(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"font_size": 500, "theme": "pink", "save_dir": "/no/such/folder", "extra": 1}))
    values = settings.load(str(path))
    assert values["font_size"] == settings.MAX_SIZE and values["theme"] == "windows" and values["save_dir"] is None
    assert "extra" not in values


def test_text_size_stays_in_range():
    assert settings.clamp_size(1) == settings.MIN_SIZE and settings.clamp_size(99) == settings.MAX_SIZE
    assert settings.clamp_size("x") == settings.DEFAULTS["font_size"] and settings.clamp_size("14") == 14


def test_saving_where_nothing_can_be_written_does_not_crash(tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    assert settings.save({"font_size": 12}, str(blocker / "s.json")) is False


def test_the_themes_have_what_the_window_needs():
    for name, colours in settings.THEMES.items():
        assert name == "windows" or set(colours) == {"background", "text", "field"}


def test_the_chart_model_written_by_the_installer_is_used(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"model": "qwen3-vl:2b-instruct"}))
    assert settings.load(str(path))["model"] == "qwen3-vl:2b-instruct"


def test_a_blank_chart_model_falls_back_to_the_default(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"model": " "}))
    assert settings.load(str(path))["model"] == settings.DEFAULT_MODEL
