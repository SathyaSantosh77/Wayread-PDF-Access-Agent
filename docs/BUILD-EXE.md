# Build PDFAccess.exe (version 1, simple)

What you get: `dist\PDFAccess\PDFAccess.exe`, a window where you choose a PDF and read the result. No command line for the user.

## What is inside, and what is not

Inside the folder: Python, our code, the tagger (the Java program that comes with the `opendataloader-pdf` package), and wxPython.

NOT inside, and installed separately by the user:
- **Java 11 or newer.** Required. Without it the program says so in plain words.
- veraPDF, OCRmyPDF with Tesseract and Ghostscript, Ollama. All optional. Without them the program repairs the file and the report says what was not done.

## Build it (Windows, project folder, `.venv` active)

```
packaging\build_exe.bat
```

It installs PyInstaller and wxPython, builds, and prints where the result is. The first build takes a few minutes. The result is a FOLDER (`dist\PDFAccess`), about 200 MB. Zip the whole folder to share it. We use a folder instead of one single file because a single file unpacks itself on every start, which means 10 to 20 silent seconds before the window opens. That is bad for a screen reader user, who hears nothing.

## Test it

1. Double-click `dist\PDFAccess\PDFAccess.exe`. A window opens with the title "Make PDFs accessible".
2. Press `Alt+C`, choose a PDF from `sample-pdfs`. You should hear "Working on ..." and then the result.
3. With NVDA on, do the same with the keyboard only.
4. Close with `Escape`.

## If it fails

- A window never appears: run `dist\PDFAccess\PDFAccess.exe` from a terminal and look for a message, or temporarily remove `--windowed` from `build_exe.bat` and build again, so errors are printed.
- "No module named ...": add `--collect-all <that module>` or `--hidden-import <module>` to `build_exe.bat`, and build again.
- "Something went wrong. ... Java ..." : install Temurin 21 and add it to PATH.
- Antivirus warns: PyInstaller programs are sometimes flagged. Unsigned programs are the cause, and signing costs money, so v1 ships unsigned and the README should say so.

## Why it works without a command-line tagger

The tagger node used to call the `opendataloader-pdf` command. A packaged program has no such command, so the node now falls back to the Python function inside the package, which runs the bundled Java program with the user's Java. (Tested on Linux: a packaged copy repaired a PDF with no `opendataloader-pdf` command on the PATH. The Windows build itself has not been run yet.)

## Reading the repaired PDF inside the window

The window has three buttons that wake up after a repair: "Read here" (Alt+R), "Open in my PDF reader" (Alt+O) and "Show in folder" (Alt+F). "Change location..." (Alt+L) chooses the folder for repaired copies.

"Read here" opens a second window that shows the PDF with the Edge viewer (WebView2, the part of Windows that Edge uses). We use it and not a viewer that draws the page as a picture, because a picture of a page is silent for a screen reader. Ctrl+W or Alt+F4 closes it. If the Edge viewer is not available, "Read here" opens your own PDF reader instead.

Not tested yet: the Edge viewer window with NVDA, on real Windows. Test: repair a file, press Alt+R, and check that NVDA reads the headings (press H) and the table (press T). If it does not, tell me, and we use "Open in my PDF reader" as the main way.

## Look and feel (for everyone, built first for people who cannot see well)

- **Text size:** Ctrl+= makes the text larger, Ctrl+- smaller, Ctrl+0 resets. The size is remembered (settings file in `%APPDATA%\PDFAccess`).
- **Colours:** View, Colours: "Follow Windows" (default: uses the Windows colours, so Windows dark mode and Windows high-contrast themes apply), "Dark", or our own "High contrast (black and yellow)". Buttons always keep the native Windows look.
- **Progress:** a progress bar (the screen reader reports its percent) and one sentence per finished step.
- **Status card:** an icon and a sentence ("Done. The repaired copy is ready." / "Repaired. Some parts need a person." / "Something went wrong."). Never colour alone.
- **Drag and drop:** drop a PDF on the window. An extra for people who use a mouse; everything works by keyboard too.
- **Help menu:** a keyboard-shortcut list and an About box.
- The icon (teal, white page, yellow check mark) is in `src\pdfaccess\assets`. The build script puts it in the .exe.

Not tested on real Windows yet: the whole window, the themes, and NVDA reading it. Test: start it, press Tab through everything with NVDA, change the text size, and switch Windows to a high-contrast theme.
