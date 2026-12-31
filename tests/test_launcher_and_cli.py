

from pdfaccess import cli, launcher
from pdfaccess.chart_model import DEFAULT_MODEL


class FakeWinreg:
    """Just enough of winreg to record what would be written to the registry."""
    HKEY_CURRENT_USER = "HKCU"
    REG_SZ = 1

    def __init__(self):
        self.keys = {}
        self.deleted = []

    def CreateKey(self, root, path):
        self.keys.setdefault((root, path), {})
        key_path = (root, path)

        class Key:
            def __enter__(self):
                return key_path

            def __exit__(self, *exc):
                return False
        return Key()

    def SetValueEx(self, key, name, reserved, kind, value):
        self.keys[key][name] = value

    def DeleteKey(self, root, path):
        if (root, path) not in self.keys:
            raise FileNotFoundError(path)
        del self.keys[(root, path)]
        self.deleted.append(path)


def test_the_right_click_command_runs_our_module_on_the_clicked_file():
    command = launcher.context_menu_command(python=r"C:\Py\python.exe")
    assert '-m pdfaccess fix "%1"' in command
    assert "--message-box" in command
    assert command.startswith('"')                         # the path is quoted, in case it has spaces


def test_the_command_uses_pythonw_when_it_exists(tmp_path):
    (tmp_path / "python.exe").write_text("")
    (tmp_path / "pythonw.exe").write_text("")
    command = launcher.context_menu_command(python=str(tmp_path / "python.exe"))
    assert "pythonw.exe" in command


def test_installing_writes_the_menu_text_and_the_command():
    registry = FakeWinreg()
    launcher.install_context_menu(winreg=registry, python=r"C:\Py\python.exe")
    assert registry.keys[("HKCU", launcher.MENU_KEY)][""] == "Make accessible"
    assert "-m pdfaccess fix" in registry.keys[("HKCU", launcher.MENU_KEY + r"\command")][""]


def test_the_item_is_installed_for_the_current_user_only():
    assert launcher.MENU_KEY.startswith("Software\\Classes\\")           # HKCU: no administrator rights needed


def test_uninstalling_removes_both_keys_and_is_safe_to_repeat():
    registry = FakeWinreg()
    launcher.install_context_menu(winreg=registry, python=r"C:\Py\python.exe")
    launcher.uninstall_context_menu(winreg=registry)
    assert registry.keys == {}
    launcher.uninstall_context_menu(winreg=registry)         # nothing left: must not crash


def test_setup_report_says_what_is_missing(monkeypatch):
    from pdfaccess import table_grid
    monkeypatch.setattr(launcher.shutil, "which", lambda name: None)
    monkeypatch.setattr(table_grid, "find_tesseract", lambda: None)      # a real install in Program Files must not count
    from pdfaccess.nodes import validate
    monkeypatch.setattr(validate, "VERAPDF_FOLDERS", [])                 # nor a real veraPDF in its install folder
    monkeypatch.delenv("VERAPDF_CLASSPATH", raising=False)
    monkeypatch.setattr(launcher, "ollama_models", lambda host: None)
    items = launcher.setup_report()
    assert all(not ok for ok, _ in items)
    text = " ".join(sentence for _, sentence in items)
    assert "pip install opendataloader-pdf" in text and "Ollama is not running" in text


def test_setup_report_knows_the_packaged_program_carries_ocrmypdf(monkeypatch):
    monkeypatch.setattr(launcher.shutil, "which", lambda name: None)
    monkeypatch.setattr(launcher.sys, "frozen", True, raising=False)
    monkeypatch.setattr(launcher, "ollama_models", lambda host: None)
    assert (True, "OCRmyPDF is installed, so scanned pages can be read.") in launcher.setup_report()


def test_setup_report_notices_a_missing_model(monkeypatch):
    monkeypatch.setattr(launcher, "ollama_models", lambda host: ["llama3:latest"])
    items = launcher.setup_report()
    assert f"ollama pull {DEFAULT_MODEL}" in items[-1][1]


def test_setup_report_is_happy_when_the_model_is_there(monkeypatch):
    monkeypatch.setattr(launcher, "ollama_models", lambda host: [DEFAULT_MODEL])
    assert launcher.setup_report()[-1][0] is True


def test_summary_of_a_clean_run():
    state = {"output_pdf": "a (accessible).pdf", "output_report": "a (report).txt", "validated": True, "agent_issues": []}
    lines, code = cli.summarize(state)
    assert code == 0 and "passed the PDF/UA check" in lines[-1]


def test_summary_mentions_ai_descriptions_and_placeholders():
    state = {"output_pdf": "a.pdf", "output_report": "a.txt", "validated": True, "agent_issues": [{"id": "x"}],
             "charts_described": 2, "placeholders_pending": 1}
    lines, code = cli.summarize(state)
    text = " ".join(lines)
    assert code == 2
    assert "2 picture descriptions were written by an AI model" in text
    assert "1 image still has a placeholder" in text


def test_main_fix_prints_the_summary(monkeypatch, capsys):
    state = {"output_pdf": "a.pdf", "output_report": "a.txt", "validated": True, "agent_issues": []}
    monkeypatch.setattr(cli, "run", lambda *a, **k: state)
    assert cli.main(["fix", "a.pdf"]) == 0
    assert "The repaired copy is saved as a.pdf" in capsys.readouterr().out


def test_main_fix_passes_the_options_on(monkeypatch):
    seen = {}
    monkeypatch.setattr(cli, "run", lambda path, out_dir, lang, attempts, **k: seen.update(k) or
                        {"output_pdf": "a", "output_report": "b", "validated": True, "agent_issues": []})
    cli.main(["fix", "a.pdf", "--no-describe", "--model", "m", "--host", "http://h"])
    assert seen == {"describe": False, "model": "m", "ollama_host": "http://h"}


def test_message_box_mode_shows_the_result_in_a_message_box_and_beeps(monkeypatch):
    shown = []
    monkeypatch.setattr(launcher, "show_message", lambda text, title="pdfaccess": shown.append(text))
    monkeypatch.setattr(launcher, "beep", lambda: shown.append("beep"))
    monkeypatch.setattr(cli, "run", lambda *a, **k: {"output_pdf": "a", "output_report": "b", "validated": True,
                                                   "agent_issues": []})
    cli.main(["fix", "a.pdf", "--message-box"])
    assert shown[0] == "beep" and "The repaired copy" in shown[1]


def test_errors_are_plain_sentences_not_stack_traces(monkeypatch, capsys):
    def boom(*a, **k):
        raise FileNotFoundError("I could not find a PDF file at x.pdf.")
    monkeypatch.setattr(cli, "run", boom)
    assert cli.main(["fix", "x.pdf"]) == 1
    out = capsys.readouterr().out
    assert out.startswith("Something went wrong.") and "Traceback" not in out


def test_check_command_exit_code_follows_the_must_haves(monkeypatch, capsys):
    monkeypatch.setattr(launcher, "setup_report", lambda *a, **k: [(True, "a"), (True, "b"), (True, "c"), (False, "d"), (False, "e")])
    assert cli.main(["check"]) == 0
    monkeypatch.setattr(launcher, "setup_report", lambda *a, **k: [(False, "a"), (True, "b"), (True, "c"), (True, "d"), (True, "e")])
    assert cli.main(["check"]) == 2
    assert "Missing. a" in capsys.readouterr().out


def _fake_java(monkeypatch, stderr):
    class Done:
        pass
    done = Done()
    done.stderr, done.stdout = stderr, ""
    monkeypatch.setattr(launcher.subprocess, "run", lambda *a, **k: done)


def test_java_version_is_read_for_old_and_new_style(monkeypatch):
    _fake_java(monkeypatch, 'java version "1.8.0_431"\nJava(TM) SE Runtime Environment')
    assert launcher.java_major_version("java") == 8
    _fake_java(monkeypatch, 'openjdk version "21.0.1" 2023-10-17')
    assert launcher.java_major_version("java") == 21
    _fake_java(monkeypatch, "nonsense")
    assert launcher.java_major_version("java") is None


def test_setup_report_warns_about_old_java(monkeypatch):
    monkeypatch.setattr(launcher.shutil, "which", lambda name: "x")
    monkeypatch.setattr(launcher, "java_major_version", lambda exe: 8)
    monkeypatch.setattr(launcher, "ollama_models", lambda host: None)
    ok, sentence = launcher.setup_report()[1]
    assert ok is False and "too old" in sentence and "Temurin" in sentence


def test_setup_report_accepts_new_java(monkeypatch):
    monkeypatch.setattr(launcher.shutil, "which", lambda name: "x")
    monkeypatch.setattr(launcher, "java_major_version", lambda exe: 21)
    monkeypatch.setattr(launcher, "ollama_models", lambda host: None)
    assert launcher.setup_report()[1][0] is True


def test_model_ready_needs_ollama_and_the_model(monkeypatch):
    monkeypatch.setattr(launcher, "ollama_models", lambda host: None)
    assert launcher.model_ready() is False
    monkeypatch.setattr(launcher, "ollama_models", lambda host: ["llama3:latest"])
    assert launcher.model_ready() is False
    monkeypatch.setattr(launcher, "ollama_models", lambda host: [DEFAULT_MODEL])
    assert launcher.model_ready() is True
    monkeypatch.setattr(launcher, "ollama_models", lambda host: ["qwen2.5vl:7b"])   # the old default is not enough
    assert launcher.model_ready() is False


def test_summary_says_not_checked_when_nothing_is_known_to_be_wrong(monkeypatch):
    state = {"output_pdf": "a (accessible).pdf", "output_report": "a (accessibility report).txt",
             "validated": False, "agent_issues": [], "validator_issues": []}
    lines, code = cli.summarize(state)
    assert code == 0 and "not installed" in lines[-1] and "0 item" not in " ".join(lines)


def test_progress_is_reported_after_each_step_and_the_result_is_the_same(tmp_path):
    seen = []

    class FakeGraph:
        def stream(self, start, stream_mode):
            assert stream_mode == ["updates", "values"]
            yield "updates", {"inspect": {}}
            yield "values", {"output_pdf": "x", "step": 1}
            yield "updates", {"tag": {}}
            yield "values", {"output_pdf": "x", "step": 2}

        def invoke(self, start):
            raise AssertionError("invoke must not be used when progress is wanted")

    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    original = cli.build_graph
    cli.build_graph = lambda: FakeGraph()
    try:
        state = cli.run(str(pdf), progress=lambda number, text: seen.append((number, text)))
    finally:
        cli.build_graph = original
    assert seen == [(1, "Looked through the PDF"), (2, "Added headings, tables and reading order")]
    assert state["step"] == 2
