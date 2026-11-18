"""The window: choose a PDF (or drop one in), watch the progress, read the result, read the repaired PDF.

Needs wxPython (pip install wxPython). wxPython draws the real Windows controls, so a screen reader
such as NVDA reads them like any other Windows program. We never draw our own controls.

Rules that keep it usable without a mouse or eyes:
  * every control can be reached with Tab, and has a letter shortcut (Alt+C, Alt+R, ...), and the
    menus carry the same actions with their keys;
  * each label is created directly before the control it names, so the screen reader says it;
  * the slow work runs on a second thread, so the window never freezes;
  * when the work ends the focus moves to the result box, so the screen reader reads it;
  * nothing is conveyed by colour alone: every status has words as well as an icon.

For people who see the screen but not well:
  * text size can be changed with Ctrl+= and Ctrl+- (and Ctrl+0 resets it), and is remembered;
  * the default look uses the Windows colours, so Windows dark mode and high-contrast themes apply;
  * the View menu has a dark theme and a black-and-yellow high-contrast theme of our own;
  * buttons are tall, and grow with the text.

Reading the repaired PDF. A viewer that draws pages as pictures would be silent for a screen reader, which
defeats the purpose. So "Read here" uses the Edge viewer (WebView2), which reads the PDF's tags and which
NVDA can read. Where Edge is not available, we open the user's own PDF reader instead.
"""
import os
import threading
from pathlib import Path

import wx

from . import __version__, launcher, settings
from .cli import STEP_COUNT, run, summarize

TITLE = "Make PDFs accessible"
TAGLINE = "Free and private. Your files never leave this computer."
INTRO = ("Choose a PDF, or drop one into this window. A repaired copy is saved and the original is never "
         "changed. This can take a minute. When it is done, the result is read here.")
DESCRIBE_ON = "&Describe charts with the local AI model. Ollama was found. This takes longer."
DESCRIBE_OFF = "&Describe charts with the local AI model. Ollama was not found, so charts keep a placeholder."
ASSETS = Path(__file__).parent / "assets"

# status kind -> (icon from Windows, default words). The words always come with the icon.
STATUS_ICONS = {"ready": "ART_INFORMATION", "working": "ART_INFORMATION", "ok": "ART_TICK_MARK",
                "warn": "ART_WARNING", "error": "ART_ERROR"}
HEAD_READY = "Ready. Choose a PDF to start."
HEAD_WORKING = "Working. Please wait."
HEAD_OK = "Done. The repaired copy is ready."
HEAD_WARN = "Repaired. Some parts need a person."
HEAD_ERROR = "Something went wrong."

SHORTCUTS = (
    "Choose a PDF: Ctrl+O, or Alt+C\n"
    "Change where repaired copies are saved: Alt+L\n"
    "Read the repaired PDF in this program: Alt+R\n"
    "Open it in your own PDF reader: Alt+O\n"
    "Show it in its folder: Alt+I\n"
    "Larger text: Ctrl+= (the plus key)\n"
    "Smaller text: Ctrl+-\n"
    "Normal text size: Ctrl+0\n"
    "Menus: Alt+F (File), Alt+V (View), Alt+H (Help)\n"
    "Close a reading window: Ctrl+W\n"
    "Close this program: Escape or Alt+F4"
)


def edge_viewer_available():
    """True when a PDF can be shown inside our window (the Edge WebView2 viewer)."""
    try:
        import wx.html2 as html2
        return bool(html2.WebView.IsBackendAvailable(html2.WebViewBackendEdge))
    except Exception:
        return False


def open_with_default_reader(path):
    """Open the file in the program the user has chosen for PDFs (Acrobat, Edge, ...)."""
    if hasattr(os, "startfile"):                # Windows
        os.startfile(path)
    else:
        import webbrowser
        webbrowser.open(Path(path).as_uri())


def show_in_folder(path):
    """Open the folder that holds the file."""
    folder = os.path.dirname(path)
    if hasattr(os, "startfile"):
        os.startfile(folder)
    else:
        import webbrowser
        webbrowser.open(Path(folder).as_uri())


def walk(window):
    """The window and everything inside it."""
    yield window
    for child in window.GetChildren():
        yield from walk(child)


def load_bitmap(name):
    """A picture from the assets folder, or None when it is missing (the window works without it)."""
    try:
        bitmap = wx.Bitmap(str(ASSETS / name), wx.BITMAP_TYPE_PNG)
        return bitmap if bitmap.IsOk() else None
    except Exception:
        return None


def load_icon():
    icon = wx.Icon()
    try:
        icon.LoadFile(str(ASSETS / "icon.ico"), wx.BITMAP_TYPE_ICO)
    except Exception:
        pass
    return icon


class PdfDrop(wx.FileDropTarget):
    """Lets a sighted user drop a PDF on the window. An extra: everything also works by keyboard."""

    def __init__(self, frame):
        super().__init__()
        self.frame = frame

    def OnDropFiles(self, x, y, filenames):
        pdfs = [name for name in filenames if name.lower().endswith(".pdf")]
        if not pdfs:
            return False
        wx.CallAfter(self.frame.start_from_drop, pdfs[0])
        return True


class ReaderFrame(wx.Frame):
    """A window that shows one PDF with the Edge viewer. Ctrl+W or Alt+F4 closes it."""

    def __init__(self, parent, path):
        super().__init__(parent, title="Reading " + os.path.basename(path), size=(900, 700))
        import wx.html2 as html2
        self.view = html2.WebView.New(self, backend=html2.WebViewBackendEdge)
        # "#toolbar=0&navpanes=0" hides Edge's own toolbar and side panel, so a screen reader reads the document
        # and not the zoom and print buttons. Ctrl+= and Ctrl+- still zoom.
        self.view.LoadURL(Path(path).as_uri() + "#toolbar=0&navpanes=0")
        close_id = wx.NewIdRef()
        self.Bind(wx.EVT_MENU, lambda event: self.Close(), id=close_id)
        self.SetAcceleratorTable(wx.AcceleratorTable([wx.AcceleratorEntry(wx.ACCEL_CTRL, ord("W"), close_id)]))
        self.Centre()
        self.view.SetFocus()


class MainFrame(wx.Frame):
    def __init__(self):
        super().__init__(None, title=TITLE, size=(780, 760))
        self.settings = settings.load()
        self.font_size = self.settings["font_size"]
        self.theme = self.settings["theme"]
        self.save_dir = self.settings["save_dir"]      # None means: next to the original file
        self.output_pdf = None                         # the last repaired copy
        self.busy = False
        self.headings = []                             # (widget, extra points, bold): bigger text for titles
        self.SetIcon(load_icon())
        self.panel = wx.Panel(self)
        self.build_menus()
        self.build_controls()
        self.bind_events()
        self.panel.SetDropTarget(PdfDrop(self))
        self.set_status("ready", HEAD_READY)
        self.apply_look()
        self.Centre()
        self.choose.SetFocus()

    # ----- building the window -----

    def build_menus(self):
        bar = wx.MenuBar()
        file_menu = wx.Menu()
        self.menu_open = file_menu.Append(wx.ID_OPEN, "&Choose a PDF...\tCtrl+O")
        file_menu.AppendSeparator()
        self.menu_exit = file_menu.Append(wx.ID_EXIT, "E&xit")
        view_menu = wx.Menu()
        self.menu_larger = view_menu.Append(wx.ID_ANY, "&Larger text\tCtrl+=")
        self.menu_smaller = view_menu.Append(wx.ID_ANY, "&Smaller text\tCtrl+-")
        self.menu_reset = view_menu.Append(wx.ID_ANY, "&Normal text size\tCtrl+0")
        themes = wx.Menu()
        self.menu_themes = {
            "windows": themes.AppendRadioItem(wx.ID_ANY, "&Follow Windows (default)"),
            "dark": themes.AppendRadioItem(wx.ID_ANY, "&Dark"),
            "contrast": themes.AppendRadioItem(wx.ID_ANY, "&High contrast (black and yellow)"),
        }
        self.menu_themes[self.theme].Check(True)
        view_menu.AppendSubMenu(themes, "&Colours")
        help_menu = wx.Menu()
        self.menu_keys = help_menu.Append(wx.ID_ANY, "&Keyboard shortcuts")
        self.menu_about = help_menu.Append(wx.ID_ANY, "&About this program")
        bar.Append(file_menu, "&File")
        bar.Append(view_menu, "&View")
        bar.Append(help_menu, "&Help")
        self.SetMenuBar(bar)

    def heading(self, widget, extra, bold=True):
        self.headings.append((widget, extra, bold))
        return widget

    def build_controls(self):
        panel = self.panel
        # the banner: logo, name, promise
        banner = wx.BoxSizer(wx.HORIZONTAL)
        logo = load_bitmap("logo64.png")
        if logo is not None:
            banner.Add(wx.StaticBitmap(panel, bitmap=logo), 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 10)
        names = wx.BoxSizer(wx.VERTICAL)
        names.Add(self.heading(wx.StaticText(panel, label=TITLE), 8), 0)
        names.Add(wx.StaticText(panel, label=TAGLINE), 0, wx.TOP, 2)
        banner.Add(names, 1, wx.ALIGN_CENTER_VERTICAL)

        self.intro = wx.StaticText(panel, label=INTRO)
        self.choose = wx.Button(panel, label="&Choose a PDF")
        self.heading(self.choose, 2)

        # the options, in one labelled group
        options = wx.StaticBoxSizer(wx.VERTICAL, panel, "Options")
        box = options.GetStaticBox()
        ready = launcher.model_ready()          # is Ollama running with the model? Then describe charts by default
        self.describe = wx.CheckBox(box, label=DESCRIBE_ON if ready else DESCRIBE_OFF)
        self.describe.SetValue(ready)
        self.save_label = wx.StaticText(box, label="&Save the repaired copy in")
        self.folder = wx.TextCtrl(box, value=self.save_dir or "", style=wx.TE_READONLY)
        self.change = wx.Button(box, label="Change &location...")
        options.Add(self.describe, 0, wx.ALL, 6)
        options.Add(self.save_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 6)
        options.Add(self.folder, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 6)
        options.Add(self.change, 0, wx.ALL, 6)

        # progress: a bar the screen reader reports, and the words for each step
        self.progress_label = wx.StaticText(panel, label="Progress")
        self.gauge = wx.Gauge(panel, range=STEP_COUNT + 1, style=wx.GA_HORIZONTAL)
        self.step_text = wx.StaticText(panel, label="No PDF is being repaired.")

        # the status card: an icon and a sentence (never colour alone)
        card = wx.BoxSizer(wx.HORIZONTAL)
        self.status_icon = wx.StaticBitmap(panel)
        self.status_text = self.heading(wx.StaticText(panel, label=HEAD_READY), 4)
        card.Add(self.status_icon, 0, wx.ALL | wx.ALIGN_CENTER_VERTICAL, 8)
        card.Add(self.status_text, 1, wx.ALIGN_CENTER_VERTICAL)

        self.result_label = wx.StaticText(panel, label="Res&ult")
        self.result = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.read_here = wx.Button(panel, label="&Read here")
        self.open_reader = wx.Button(panel, label="&Open in my PDF reader")
        self.show_folder = wx.Button(panel, label="Show &in folder")
        self.set_result_buttons(False)
        row = wx.BoxSizer(wx.HORIZONTAL)
        row.Add(self.read_here, 0, wx.RIGHT, 10)
        row.Add(self.open_reader, 0, wx.RIGHT, 10)
        row.Add(self.show_folder, 0)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(banner, 0, wx.EXPAND)
        sizer.Add(self.intro, 0, wx.ALL | wx.EXPAND, 10)
        sizer.Add(self.choose, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)
        sizer.Add(options, 0, wx.ALL | wx.EXPAND, 10)
        sizer.Add(self.progress_label, 0, wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self.gauge, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)
        sizer.Add(self.step_text, 0, wx.ALL, 10)
        sizer.Add(card, 0, wx.LEFT | wx.RIGHT | wx.EXPAND, 10)
        sizer.Add(self.result_label, 0, wx.LEFT | wx.RIGHT | wx.TOP, 10)
        sizer.Add(self.result, 1, wx.ALL | wx.EXPAND, 10)
        sizer.Add(row, 0, wx.ALL, 10)
        panel.SetSizer(sizer)

    def bind_events(self):
        self.choose.Bind(wx.EVT_BUTTON, self.on_choose)
        self.change.Bind(wx.EVT_BUTTON, self.on_change_location)
        self.read_here.Bind(wx.EVT_BUTTON, self.on_read_here)
        self.open_reader.Bind(wx.EVT_BUTTON, self.on_open_reader)
        self.show_folder.Bind(wx.EVT_BUTTON, self.on_show_folder)
        self.Bind(wx.EVT_MENU, self.on_choose, self.menu_open)
        self.Bind(wx.EVT_MENU, lambda event: self.Close(), self.menu_exit)
        self.Bind(wx.EVT_MENU, lambda event: self.change_size(+2), self.menu_larger)
        self.Bind(wx.EVT_MENU, lambda event: self.change_size(-2), self.menu_smaller)
        self.Bind(wx.EVT_MENU, lambda event: self.change_size(None), self.menu_reset)
        for name, item in self.menu_themes.items():
            self.Bind(wx.EVT_MENU, lambda event, name=name: self.set_theme(name), item)
        self.Bind(wx.EVT_MENU, self.on_keys, self.menu_keys)
        self.Bind(wx.EVT_MENU, self.on_about, self.menu_about)
        self.Bind(wx.EVT_CHAR_HOOK, self.on_key)
        self.Bind(wx.EVT_SIZE, self.on_size)

    # ----- how it looks -----

    def make_font(self, extra=0, bold=False):
        weight = wx.FONTWEIGHT_BOLD if bold else wx.FONTWEIGHT_NORMAL
        return wx.Font(self.font_size + extra, wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, weight, faceName="Segoe UI")

    def client_width(self):
        try:
            return int(self.GetClientSize().GetWidth())
        except Exception:
            return 700

    def apply_look(self):
        """Text size, button height and colours. Called at the start and after every change."""
        font = self.make_font()
        for widget in walk(self.panel):
            widget.SetFont(font)
        for widget, extra, bold in self.headings:
            widget.SetFont(self.make_font(extra, bold))
        height = max(44, self.font_size * 4)            # tall buttons are easier to hit, and grow with the text
        for widget in (self.choose, self.change, self.read_here, self.open_reader, self.show_folder):
            widget.SetMinSize(wx.Size(-1, height))
        self.apply_theme()
        self.intro.Wrap(max(300, self.client_width() - 60))
        self.panel.Layout()
        self.Layout()

    def apply_theme(self):
        colours = settings.THEMES.get(self.theme)
        for widget in walk(self.panel):
            if isinstance(widget, wx.Button):
                continue                                   # native buttons keep the Windows look
            if colours is None:                            # back to the Windows colours
                widget.SetBackgroundColour(wx.NullColour)
                widget.SetForegroundColour(wx.NullColour)
                continue
            field = isinstance(widget, wx.TextCtrl)
            widget.SetBackgroundColour(wx.Colour(*colours["field" if field else "background"]))
            widget.SetForegroundColour(wx.Colour(*colours["text"]))
        self.panel.Refresh()

    def remember(self):
        settings.save({"font_size": self.font_size, "theme": self.theme, "save_dir": self.save_dir})

    def change_size(self, step):
        """step +2 or -2 changes the size, None goes back to the normal size."""
        self.font_size = settings.DEFAULTS["font_size"] if step is None else settings.clamp_size(self.font_size + step)
        self.remember()
        self.apply_look()

    def set_theme(self, name):
        self.theme = name
        self.remember()
        self.apply_theme()

    def on_size(self, event):
        self.intro.Wrap(max(300, self.client_width() - 60))
        event.Skip()

    def set_status(self, kind, words):
        """The status card: icon plus words. The words are what a screen reader reads."""
        self.status_text.SetLabel(words)
        try:
            bitmap = wx.ArtProvider.GetBitmap(getattr(wx, STATUS_ICONS[kind]), wx.ART_OTHER, wx.Size(32, 32))
            if bitmap.IsOk():
                self.status_icon.SetBitmap(bitmap)
        except Exception:
            pass                                           # no icon is fine, the words are enough

    def set_result_buttons(self, enabled):
        for button in (self.read_here, self.open_reader, self.show_folder):
            button.Enable(enabled)

    # ----- what the user does -----

    def on_key(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.Close()
        else:
            event.Skip()                       # every other key works as normal

    def on_keys(self, event):
        wx.MessageBox(SHORTCUTS, "Keyboard shortcuts", wx.OK | wx.ICON_INFORMATION, self)

    def on_about(self, event):
        wx.MessageBox(f"{TITLE}, version {__version__}\n\n{TAGLINE}\n\n"
                      "It adds headings, tables, reading order, a language and chart descriptions to a PDF, "
                      "so a screen reader can read it. It is free and open source.\n\n"
                      "Chart and table descriptions written by the AI model are marked "
                      "\"AI-written\" inside the file, but a screen reader does not say so. Please check them.", "About", wx.OK | wx.ICON_INFORMATION, self)

    def on_change_location(self, event):
        with wx.DirDialog(self, "Choose the folder for the repaired copies",
                          defaultPath=self.save_dir or os.path.expanduser("~")) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return                         # Cancel
            self.save_dir = dialog.GetPath()
        self.folder.SetValue(self.save_dir)
        self.remember()

    def on_choose(self, event):
        if self.busy:
            return
        with wx.FileDialog(self, "Choose a PDF", wildcard="PDF files (*.pdf)|*.pdf",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return                         # Cancel
            path = dialog.GetPath()
        self.start(path, describe=self.describe.GetValue())

    def start_from_drop(self, path):
        if not self.busy:
            self.start(path, describe=self.describe.GetValue())

    def start(self, path, describe):
        self.busy = True
        wait = "Describing charts can take several minutes." if describe else "This can take a minute."
        self.result.SetValue("Working on " + os.path.basename(path) + ". Please wait. " + wait)
        self.set_status("working", HEAD_WORKING)
        self.gauge.SetValue(0)
        self.step_text.SetLabel("Starting...")
        self.result.SetFocus()                 # the screen reader reads this sentence
        self.choose.Disable()
        self.change.Disable()
        self.set_result_buttons(False)
        wx.Bell()
        threading.Thread(target=self.work, args=(path, describe, self.save_dir), daemon=True).start()

    def report_progress(self, number, text):   # called on the second thread
        wx.CallAfter(self.on_progress, number, text)

    def on_progress(self, number, text):
        self.gauge.SetValue(min(number, STEP_COUNT))
        self.step_text.SetLabel(f"Step {number}: {text}.")

    def work(self, path, describe, save_dir):  # runs on the second thread: never touch a control here
        output, kind, head = None, "error", HEAD_ERROR
        try:
            state = run(path, out_dir=save_dir, describe=describe, progress=self.report_progress)
            lines, code = summarize(state)
            text = "\n".join(lines)
            output = state.get("output_pdf")
            kind, head = ("ok", HEAD_OK) if code == 0 else ("warn", HEAD_WARN)
        except Exception as error:             # a plain sentence instead of a stack trace
            text = f"Something went wrong. {error}"
        wx.CallAfter(self.finish, text, output, kind, head)    # hand the text back to the window's own thread

    def finish(self, text, output=None, kind="ok", head=HEAD_OK):
        self.busy = False
        self.output_pdf = output
        self.set_status(kind, head)
        self.gauge.SetValue(STEP_COUNT + 1 if output else 0)
        self.step_text.SetLabel("Finished." if output else "Stopped.")
        text = head + "\n" + text
        if output:
            text += "\nPress Tab to reach the buttons that read or open the repaired PDF."
        self.result.SetValue(text)
        self.result.SetInsertionPoint(0)
        self.choose.Enable()
        self.change.Enable()
        self.set_result_buttons(bool(output))
        self.result.SetFocus()                 # the screen reader reads the result
        wx.Bell()

    def on_read_here(self, event):
        if not self.output_pdf:
            return
        if edge_viewer_available():
            try:
                ReaderFrame(self, self.output_pdf).Show()
                return
            except Exception:                  # fall through to the user's own reader
                pass
        open_with_default_reader(self.output_pdf)

    def on_open_reader(self, event):
        if self.output_pdf:
            open_with_default_reader(self.output_pdf)

    def on_show_folder(self, event):
        if self.output_pdf:
            show_in_folder(self.output_pdf)


def main():
    app = wx.App()
    MainFrame().Show()
    app.MainLoop()
    return 0
