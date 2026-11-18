# Build the pdfaccess window with wxPython, step by step

You will build a small window where a student chooses a PDF, presses one button, and reads the result. You write every step yourself. Each step is small, runs on its own, and ends with a check ("you should see ...") so you always know it worked before you move on.

Work in your project folder with `.venv` active. Put the file at `src\pdfaccess\gui.py`. For the first steps, use a scratch file instead: `scratch_wx.py` in the project folder. Delete it when you finish.

## Step 0: install and test wxPython

```
pip install wxPython
python -c "import wx; print(wx.version())"
```

You should see a version like `4.2.x ...`. If pip fails, run `python --version` and tell me what it says. A new Python version can take a while to get a ready-made wxPython download.

## Step 1: the smallest window

Create `scratch_wx.py`:

```python
import wx

app = wx.App()
frame = wx.Frame(None, title="Make PDFs accessible")
frame.Show()
app.MainLoop()
```

Run it: `python scratch_wx.py`. You should see an empty window. Close it with `Alt+F4`.

What each line means:
- `wx.App()` starts wxPython. You need exactly one. Nothing else works before it exists.
- `wx.Frame(None, title=...)` is a window. `None` means "it has no parent window".
- `frame.Show()` makes it visible. Windows are hidden until you do this.
- `app.MainLoop()` is the **event loop**: it sits and waits for things to happen (a click, a key press, a close), and it does not return until the window closes. The program lives inside this line.

Try changing the title and the size (`size=(640, 480)`), and run it again.

## Step 2: put the window in a class

Real windows are classes, because they hold their own buttons and their own behaviour. Replace the file with:

```python
import wx


class MainFrame(wx.Frame):
    def __init__(self):
        super().__init__(None, title="Make PDFs accessible", size=(640, 480))
        self.Centre()


app = wx.App()
MainFrame().Show()
app.MainLoop()
```

You should see the same window, now centred. `super().__init__` runs the normal `wx.Frame` setup, and then we add our own lines after it.

## Step 3: add controls

Controls never sit directly in the frame. They sit in a **Panel** (a plain background, and the thing that makes Tab move between controls the right way). Their position comes from a **sizer** (a box that lines them up for you, so you never type pixel positions).

Change `__init__` to:

```python
    def __init__(self):
        super().__init__(None, title="Make PDFs accessible", size=(640, 480))
        panel = wx.Panel(self)

        intro = wx.StaticText(panel, label="Choose a PDF. A repaired copy is saved next to it. The original is never changed.")
        self.choose = wx.Button(panel, label="&Choose a PDF and repair it...")
        label = wx.StaticText(panel, label="&Result")
        self.result = wx.TextCtrl(panel, style=wx.TE_MULTILINE | wx.TE_READONLY)

        sizer = wx.BoxSizer(wx.VERTICAL)
        sizer.Add(intro, 0, wx.ALL | wx.EXPAND, 10)
        sizer.Add(self.choose, 0, wx.ALL, 10)
        sizer.Add(label, 0, wx.LEFT | wx.RIGHT, 10)
        sizer.Add(self.result, 1, wx.ALL | wx.EXPAND, 10)
        panel.SetSizer(sizer)

        self.Centre()
```

You should see a text line, a button, the word Result, and a big empty box. Press `Tab` and `Shift+Tab` to move between the button and the box.

Reading the new lines:
- `wx.StaticText` is a label (text that cannot be edited).
- `wx.Button` is a button. The `&` before a letter makes it a **shortcut**: `Alt+C` presses it. This is the standard Windows habit, and screen reader users rely on it.
- `wx.TextCtrl` with `TE_MULTILINE | TE_READONLY` is a big box you can read with the arrow keys but not type in. A screen reader reads this kind of box well, which is why the report goes here.
- `sizer.Add(control, proportion, flags, border)`: `proportion 1` means "take the leftover space" (the result box grows with the window). `wx.EXPAND` means "fill the width". `wx.ALL` puts the border (10 pixels) on all four sides.

**Accessibility rule 1 (important):** create each label **directly before** the control it names. That is why `label` is created just before `self.result`. A screen reader uses the label just before an edit box as its name, so the user hears "Result, read only edit". Test this with NVDA at the end.

## Step 4: react to a click and ask for a file

Add this line to `__init__`, just before `self.Centre()`:

```python
        self.choose.Bind(wx.EVT_BUTTON, self.on_choose)
```

Add this method to the class (same indentation as `__init__`):

```python
    def on_choose(self, event):
        with wx.FileDialog(self, "Choose a PDF", wildcard="PDF files (*.pdf)|*.pdf",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return                     # the user pressed Cancel
            path = dialog.GetPath()
        self.result.SetValue("You chose " + path)
```

Run it, press `Alt+C` (or Enter on the button). You should see the normal Windows "Open" dialog, filtered to PDFs. After you choose a file, its path appears in the box.

What is new:
- **`Bind(event, function)`** says "when this thing happens to this control, call this function". The function always receives an `event` argument.
- `wx.FileDialog` is the same open-file dialog every Windows program uses, which blind students already know. `ShowModal()` stops everything else until the dialog closes, and returns `wx.ID_OK` if the user picked a file.
- `with ... as dialog:` closes the dialog properly afterwards.

## Step 5: call the real agent, and see the problem

Add at the top of the file:

```python
import os
from pdfaccess.cli import run, summarize
```

Replace the last line of `on_choose` with:

```python
        state = run(path)
        lines, code = summarize(state)
        self.result.SetValue("\n".join(lines))
```

Run it and choose a small PDF, for example `sample-pdfs\mit-calculus-2006-course-schedule.pdf`. It works, but while the agent runs, the window **freezes**: it turns white, cannot be moved, and Windows may say "Not responding". For a screen reader user it is worse, because NVDA goes silent.

Why: the event loop from Step 1 is a single worker. While it is busy running `run(path)`, it cannot draw or answer clicks. This is the single most important idea in GUI programming.

## Step 6: do the slow work on another thread

The fix is to run the agent on a **second thread**, and let the first thread keep the window alive. Add `import threading` at the top. Replace `on_choose`'s ending and add two more methods:

```python
    def on_choose(self, event):
        with wx.FileDialog(self, "Choose a PDF", wildcard="PDF files (*.pdf)|*.pdf",
                           style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
            if dialog.ShowModal() != wx.ID_OK:
                return
            path = dialog.GetPath()
        self.start(path)

    def start(self, path):
        self.result.SetValue("Working on " + os.path.basename(path) + ". Please wait. This can take a minute.")
        self.result.SetFocus()
        self.choose.Disable()
        threading.Thread(target=self.work, args=(path,), daemon=True).start()

    def work(self, path):                  # runs on the second thread
        try:
            lines, code = summarize(run(path))
            text = "\n".join(lines)
        except Exception as error:
            text = f"Something went wrong. {error}"
        wx.CallAfter(self.finish, text)

    def finish(self, text):                # runs back on the window's own thread
        self.result.SetValue(text)
        self.result.SetInsertionPoint(0)
        self.choose.Enable()
        self.result.SetFocus()
        wx.Bell()
```

Run it again. Now the window stays alive while the agent works, and the result appears when it is done.

The rule you must remember: **never touch a window or a control from the second thread.** Only the main thread may. `wx.CallAfter(function, argument)` is the safe way to hand a result back: it says "the main thread, when you are free, please call `finish(text)`". In an interview, this is the answer to "how did you keep the interface responsive?".

Why `SetFocus()` on the result box: NVDA does not announce changes inside a text box by itself. Moving the focus there makes it read the new text. `wx.Bell()` is a short sound for "finished". `SetInsertionPoint(0)` puts the reading position at the start.

## Step 7: the last pieces

1. **Close with Escape.** Add this to `__init__`: `self.Bind(wx.EVT_CHAR_HOOK, self.on_key)`, and the method:

```python
    def on_key(self, event):
        if event.GetKeyCode() == wx.WXK_ESCAPE:
            self.Close()
        else:
            event.Skip()                   # let every other key work as normal
```

2. **The start function.** At the bottom:

```python
def main():
    app = wx.App()
    MainFrame().Show()
    app.MainLoop()


if __name__ == "__main__":
    main()
```

3. Copy the finished file to `src\pdfaccess\gui.py`. Change the import to `from .cli import run, summarize`. Add a command to `cli.py`: `sub.add_parser("gui", help="open the window")`, and in `main`: `if args.command == "gui": from . import gui; gui.main(); return 0`. Then run `python -m pdfaccess gui`.

4. In `pyproject.toml`, wxPython should be **optional**, because the command line must keep working without it. Add:

```toml
[project.optional-dependencies]
gui = ["wxPython"]
```

Then install it with `pip install -e ".[gui]"`.

## Step 8: test it as a blind user would

Start NVDA, close your eyes (or switch the screen off), and use only the keyboard:
1. Start the window. Does NVDA say the window title?
2. Press `Tab`. Does it say "Choose a PDF and repair it, button"?
3. Press `Alt+C`. Does the Open dialog appear and read the folder?
4. After choosing a file, does it say "Working on ..."? When it finishes, does it read the result?
5. Press `Tab` backward to the result box. Does it say "Result"?
6. Press `Escape`. Does it close?

Write down everything that fails. A control read as "edit" with no name means its label is not directly before it. Silence after the work finishes means focus did not move.

## Exercises (do these to make it yours)

1. Add a checkbox "Describe charts with the AI model" (`wx.CheckBox`), unticked by default. Pass its value as `run(path, describe=self.describe.GetValue())`. Read it before starting the thread, on the main thread.
2. Add a "Choose another file" key, `Ctrl+O`, using a `wx.AcceleratorTable`.
3. Put the file name in the window title while it works.
4. Add a second button, "Open the folder with the repaired copy", using `os.startfile(os.path.dirname(path))`. It should be disabled until a file has finished.

## Questions you should be able to answer after this

- What is the event loop, and what happens if you block it?
- Why did you use a second thread, and why does `wx.CallAfter` exist?
- Why a read-only `TextCtrl` for the result and not a `StaticText`?
- How did you check the window with a screen reader, and what did you fix?
- Why is wxPython an optional dependency?
- Why do the report and the logic live in `cli.py` and not in the window? (So the same code serves the terminal, the right-click item and the window.)
