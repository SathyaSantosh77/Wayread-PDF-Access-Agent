"""wxPython is not needed to test the window's logic: a stand-in module replaces it."""
import importlib
import sys
import threading
import types

import pytest


REGISTRY = []          # every widget created in a test, so the stand-in panel can list its children


class _Anything:
    """Accepts any call and any attribute, like a window would, and remembers what matters to the tests."""
    def __init__(self, *args, **kwargs):
        if not kwargs.pop("_helper", False):         # objects made by stand-in method calls are not widgets
            REGISTRY.append(self)
        self.value = kwargs.get("value", "")
        self.label = kwargs.get("label", "")
        self.enabled = True
        self.focused = False
        self.colours = {}
        self.min_size = None
        self.font = None
        self.gauge = 0

    def __getattr__(self, name):
        return lambda *a, **k: _Anything(_helper=True)

    def __iter__(self):
        return iter(())

    def SetValue(self, value):
        self.value = value
        self.gauge = value

    def GetValue(self):
        return self.value if isinstance(self.value, bool) else False

    def SetLabel(self, text):
        self.label = text

    def Disable(self):
        self.enabled = False

    def Enable(self, on=True):
        self.enabled = on

    def SetFocus(self):
        self.focused = True

    def SetMinSize(self, size):
        self.min_size = size

    def SetFont(self, font):
        self.font = font

    def SetBackgroundColour(self, colour):
        self.colours["background"] = colour

    def SetForegroundColour(self, colour):
        self.colours["text"] = colour


@pytest.fixture
def gui(monkeypatch):
    REGISTRY.clear()
    wx = types.ModuleType("wx")
    for name in ("Frame", "Panel", "StaticText", "CheckBox", "Button", "TextCtrl", "BoxSizer", "StaticBoxSizer",
                 "Gauge", "StaticBitmap", "FileDropTarget", "Menu", "MenuBar", "Icon", "Bitmap", "Font", "Colour", "Size"):
        setattr(wx, name, type(name, (_Anything,), {}))
    wx.Panel.GetChildren = lambda self: [w for w in REGISTRY if not isinstance(w, (wx.Frame, wx.Panel))]
    wx.ArtProvider = _Anything()
    wx.NullColour = "system"
    for name in ("VERTICAL", "HORIZONTAL", "ALL", "EXPAND", "LEFT", "RIGHT", "TOP", "ALIGN_CENTER_VERTICAL", "TE_MULTILINE",
                 "TE_READONLY", "EVT_BUTTON", "EVT_CHAR_HOOK", "EVT_MENU", "EVT_SIZE", "WXK_ESCAPE", "FD_OPEN",
                 "FD_FILE_MUST_EXIST", "ID_OK", "ID_OPEN", "ID_EXIT", "ID_ANY", "GA_HORIZONTAL", "BITMAP_TYPE_PNG",
                 "BITMAP_TYPE_ICO", "ART_INFORMATION", "ART_TICK_MARK", "ART_WARNING", "ART_ERROR", "ART_OTHER",
                 "FONTFAMILY_DEFAULT", "FONTSTYLE_NORMAL", "FONTWEIGHT_NORMAL", "FONTWEIGHT_BOLD", "OK", "ICON_INFORMATION"):
        setattr(wx, name, 1)
    wx.Bell = lambda: None
    called = []
    wx.CallAfter = lambda fn, *a: called.append((fn, a))
    messages = []
    wx.MessageBox = lambda *a, **k: messages.append(a)
    monkeypatch.setitem(sys.modules, "wx", wx)
    sys.modules.pop("pdfaccess.gui", None)
    module = importlib.import_module("pdfaccess.gui")
    module._called = called
    module._messages = messages
    monkeypatch.setattr(module.settings, "load", lambda path=None: dict(module.settings.DEFAULTS))
    saved = []
    monkeypatch.setattr(module.settings, "save", lambda values, path=None: saved.append(dict(values)) or True)
    module._saved = saved
    monkeypatch.setattr(module.launcher, "model_ready", lambda *a, **k: False)
    return module


def finish_the_pending_call(gui):
    (function, args), = gui._called
    function(*args)
    gui._called.clear()


GOOD = {"output_pdf": "x (accessible).pdf", "output_report": "x (accessibility report).txt",
        "validated": True, "agent_issues": []}


def test_a_finished_run_puts_the_sentences_in_the_result_box(gui, monkeypatch):
    monkeypatch.setattr(gui, "run", lambda path, out_dir=None, describe=False, model=None, progress=None: GOOD)
    frame = gui.MainFrame()
    frame.work("x.pdf", False, None)
    finish_the_pending_call(gui)
    assert frame.result.value.startswith(gui.HEAD_OK) and "Done." in frame.result.value
    assert frame.choose.enabled and frame.result.focused and not frame.busy
    assert frame.status_text.label == gui.HEAD_OK


def test_a_run_that_leaves_things_for_a_person_says_so_in_words(gui, monkeypatch):
    partly = dict(GOOD, validated=False, agent_issues=[{"id": "agent:x"}])
    monkeypatch.setattr(gui, "run", lambda path, out_dir=None, describe=False, model=None, progress=None: partly)
    frame = gui.MainFrame()
    frame.work("x.pdf", False, None)
    finish_the_pending_call(gui)
    assert frame.status_text.label == gui.HEAD_WARN and frame.result.value.startswith(gui.HEAD_WARN)


def test_an_error_becomes_a_plain_sentence(gui, monkeypatch):
    def boom(path, out_dir=None, describe=False, model=None, progress=None):
        raise RuntimeError("Java is too old.")
    monkeypatch.setattr(gui, "run", boom)
    frame = gui.MainFrame()
    frame.work("x.pdf", False, None)
    finish_the_pending_call(gui)
    assert "Something went wrong. Java is too old." in frame.result.value
    assert frame.status_text.label == gui.HEAD_ERROR and not frame.read_here.enabled and frame.output_pdf is None


def test_start_disables_the_buttons_and_uses_a_second_thread(gui, monkeypatch):
    seen = {}
    done = threading.Event()

    def fake_run(path, out_dir=None, describe=False, model=None, progress=None):
        seen["thread"] = threading.current_thread()
        done.set()
        return GOOD
    monkeypatch.setattr(gui, "run", fake_run)
    frame = gui.MainFrame()
    frame.start("x.pdf", False)
    assert not frame.choose.enabled and frame.busy and "Working on x.pdf" in frame.result.value
    assert frame.status_text.label == gui.HEAD_WORKING
    assert done.wait(5) and seen["thread"] is not threading.main_thread()


def test_progress_moves_the_bar_and_names_the_step(gui, monkeypatch):
    frame = gui.MainFrame()
    frame.report_progress(3, "Added headings")
    finish_the_pending_call(gui)
    assert frame.gauge.gauge == 3 and frame.step_text.label == "Step 3: Added headings."
    frame.on_progress(99, "x")
    assert frame.gauge.gauge == gui.STEP_COUNT            # the bar never goes past the end


def test_the_chosen_folder_is_used_and_the_reading_buttons_wake_up(gui, monkeypatch):
    seen = {}

    def fake_run(path, out_dir=None, describe=False, model=None, progress=None):
        seen["out_dir"], seen["model"] = out_dir, model
        return dict(GOOD, output_pdf="E:/out/x (accessible).pdf")
    monkeypatch.setattr(gui, "run", fake_run)
    frame = gui.MainFrame()
    assert not frame.read_here.enabled and not frame.show_folder.enabled
    frame.save_dir = "E:/out"
    frame.work("x.pdf", False, frame.save_dir)
    finish_the_pending_call(gui)
    assert seen["model"] == gui.settings.DEFAULTS["model"]                 # the chart model from the settings
    assert seen["out_dir"] == "E:/out" and frame.output_pdf == "E:/out/x (accessible).pdf"
    assert frame.read_here.enabled and frame.show_folder.enabled
    assert "Press Tab" in frame.result.value


def test_read_here_opens_the_pdf_in_edge(gui, monkeypatch, tmp_path):
    edge = tmp_path / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    edge.parent.mkdir(parents=True)
    edge.write_bytes(b"")
    started = []
    monkeypatch.setenv("PROGRAMFILES(X86)", str(tmp_path))
    monkeypatch.setattr(gui.subprocess, "Popen", started.append)
    monkeypatch.setattr(gui, "open_with_default_reader", lambda path: started.append("own reader"))
    frame = gui.MainFrame()
    frame.output_pdf = str(tmp_path / "a (accessible).pdf")
    frame.on_read_here(None)
    assert started == [[str(edge), (tmp_path / "a (accessible).pdf").as_uri()]]


def test_read_here_falls_back_to_the_users_own_reader_without_edge(gui, monkeypatch):
    opened = []
    monkeypatch.setattr(gui, "EDGE_FOLDERS", ())
    monkeypatch.setattr(gui, "open_with_default_reader", opened.append)
    frame = gui.MainFrame()
    frame.output_pdf = "a.pdf"
    frame.on_read_here(None)
    assert opened == ["a.pdf"]


def test_charts_are_described_by_default_only_when_ollama_is_ready(gui, monkeypatch):
    monkeypatch.setattr(gui.launcher, "model_ready", lambda *a, **k: True)
    assert gui.MainFrame().describe.value is True
    monkeypatch.setattr(gui.launcher, "model_ready", lambda *a, **k: False)
    assert gui.MainFrame().describe.value is False


# ----- low-vision comfort, themes, and remembering -----

def test_text_size_grows_shrinks_resets_and_is_remembered(gui):
    frame = gui.MainFrame()
    start = frame.font_size
    frame.change_size(+2)
    assert frame.font_size == start + 2 and gui._saved[-1]["font_size"] == start + 2
    frame.change_size(-2)
    frame.change_size(-2)
    assert frame.font_size == start - 2
    frame.change_size(None)
    assert frame.font_size == gui.settings.DEFAULTS["font_size"]


def test_text_size_never_leaves_the_safe_range(gui):
    frame = gui.MainFrame()
    for _ in range(40):
        frame.change_size(+2)
    assert frame.font_size == gui.settings.MAX_SIZE
    for _ in range(40):
        frame.change_size(-2)
    assert frame.font_size == gui.settings.MIN_SIZE


def test_buttons_stay_tall_and_grow_with_the_text(gui):
    frame = gui.MainFrame()
    frame.font_size = 24
    frame.apply_look()
    assert frame.choose.min_size is not None


def test_a_theme_sets_colours_on_labels_but_leaves_buttons_native(gui):
    frame = gui.MainFrame()
    frame.set_theme("contrast")
    assert frame.theme == "contrast" and gui._saved[-1]["theme"] == "contrast"
    assert frame.status_text.colours["text"] is not None and frame.choose.colours == {}
    frame.set_theme("windows")
    assert frame.status_text.colours["text"] == "system" and frame.status_text.colours["background"] == "system"


def test_the_saved_theme_and_folder_are_used_at_start(gui, monkeypatch):
    monkeypatch.setattr(gui.settings, "load", lambda path=None: {"font_size": 20, "theme": "dark", "save_dir": "E:/out", "model": "m"})
    frame = gui.MainFrame()
    assert (frame.font_size, frame.theme, frame.save_dir) == (20, "dark", "E:/out")
    assert frame.folder.value == "E:/out"


def test_changing_the_folder_is_remembered(gui):
    frame = gui.MainFrame()
    frame.save_dir = "E:/out"
    frame.remember()
    assert gui._saved[-1]["save_dir"] == "E:/out"
    assert gui._saved[-1]["model"] == gui.settings.DEFAULTS["model"]      # saving never loses the chart model


# ----- drag and drop -----

def test_dropping_a_pdf_starts_a_repair_and_other_files_are_refused(gui, monkeypatch):
    started = []
    frame = gui.MainFrame()
    monkeypatch.setattr(frame, "start", lambda path, describe: started.append(path))
    drop = gui.PdfDrop(frame)
    assert drop.OnDropFiles(0, 0, ["notes.txt"]) is False and gui._called == []
    assert drop.OnDropFiles(0, 0, ["a.txt", "b.PDF"]) is True
    finish_the_pending_call(gui)
    assert started == ["b.PDF"]


def test_a_drop_while_busy_is_ignored(gui, monkeypatch):
    started = []
    frame = gui.MainFrame()
    monkeypatch.setattr(frame, "start", lambda path, describe: started.append(path))
    frame.busy = True
    frame.start_from_drop("a.pdf")
    assert started == []


# ----- the messages -----

def test_the_help_windows_have_text(gui):
    frame = gui.MainFrame()
    frame.on_keys(None)
    frame.on_about(None)
    assert "Ctrl+O" in gui._messages[0][0] and gui.__name__ and "AI-written" in gui._messages[1][0]
    assert gui.__version__ in gui._messages[1][0]
