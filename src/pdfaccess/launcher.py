"""Things that make the agent easy to start for a person who does not use a terminal.

- the Windows right-click item "Make accessible" (installed per user, no administrator rights needed)
- a spoken-friendly message box for the result (NVDA reads standard message boxes)
- a setup check that says in plain sentences what is installed and what is missing

Everything that touches Windows is kept small and can be replaced in tests.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

from .chart_model import DEFAULT_MODEL

MENU_KEY = r"Software\Classes\SystemFileAssociations\.pdf\shell\pdfaccess"
MENU_TEXT = "Make accessible"


def context_menu_command(python=None):
    """The command Windows runs for the right-click item. pythonw has no console window to flash on screen."""
    python = python or sys.executable
    folder, name = os.path.split(python)
    if name.lower() == "python.exe":
        windowless = os.path.join(folder, "pythonw.exe")
        python = windowless if os.path.exists(windowless) else python
    return f'"{python}" -m pdfaccess fix "%1" --message-box'


def install_context_menu(winreg=None, python=None):
    """Add 'Make accessible' to the right-click menu of PDF files, for the current user only."""
    if winreg is None:
        import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, MENU_KEY) as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, MENU_TEXT)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, MENU_KEY + r"\command") as key:
        winreg.SetValueEx(key, "", 0, winreg.REG_SZ, context_menu_command(python))


def uninstall_context_menu(winreg=None):
    """Remove the right-click item again."""
    if winreg is None:
        import winreg
    for key in (MENU_KEY + r"\command", MENU_KEY):
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except FileNotFoundError:
            pass


def show_message(text, title="pdfaccess"):
    """Show the result in a standard message box. Falls back to printing when that is not possible."""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x40)       # 0x40 = information icon
    except Exception:
        print(text)


def beep():
    """A short sound to say 'started', because the right-click run has no window."""
    try:
        import winsound
        winsound.MessageBeep()
    except Exception:
        pass


def ollama_models(host="http://localhost:11434", timeout=3):
    """Names of the models installed in Ollama, or None when Ollama does not answer."""
    try:
        with urllib.request.urlopen(host + "/api/tags", timeout=timeout) as response:
            return [m.get("name", "") for m in json.loads(response.read()).get("models", [])]
    except Exception:
        return None


def model_ready(model=DEFAULT_MODEL, host="http://localhost:11434"):
    """True when Ollama is running and the model is installed, so picture descriptions can be written."""
    models = ollama_models(host)
    if models is None:
        return False
    return any(name == model or (":" not in model and name.split(":")[0] == model) for name in models)


def java_major_version(exe):
    """The main version number of the Java at `exe` (8 for 1.8.0_431, 21 for 21.0.1), or None if unreadable."""
    try:
        result = subprocess.run([exe, "-version"], capture_output=True, text=True, timeout=15)
    except Exception:
        return None
    match = re.search(r'version "(\d+)(?:\.(\d+))?', result.stderr + result.stdout)   # java prints this on stderr
    if not match:
        return None
    major = int(match.group(1))
    return int(match.group(2) or 0) if major == 1 else major                          # old style: 1.8 means 8


def setup_report(model=DEFAULT_MODEL, host="http://localhost:11434"):
    """Plain sentences about what is ready. Return a list of (ok, sentence)."""
    items = []
    tagger = shutil.which("opendataloader-pdf") or getattr(sys, "frozen", False)   # the packaged .exe carries its own copy
    items.append((bool(tagger), "The tagging tool (opendataloader-pdf) is installed." if tagger
                  else "The tagging tool is missing. Run: pip install opendataloader-pdf"))
    java = shutil.which("java")
    if not java:
        items.append((False, "Java is missing. The tagging tool needs it. Install a free Java 11 or newer "
                             "(Temurin 21 from adoptium.net)."))
    else:
        major = java_major_version(java)
        if major is not None and major < 11:
            items.append((False, f"Java is installed but it is too old (version {major}). The tagging tool needs "
                                 "Java 11 or newer. Install Temurin 21 from adoptium.net, tick 'Set JAVA_HOME' and "
                                 "'Add to PATH', then open a new terminal."))
        else:
            items.append((True, "Java is installed."))
    from .nodes.validate import _command as vera_command
    vera = vera_command()
    items.append((bool(vera), f"veraPDF, the checker, is installed ({vera[-1] if len(vera) == 1 else 'from VERAPDF_CLASSPATH'})." if vera
                  else "veraPDF is missing, so files can be repaired but not checked. See the README."))
    from .nodes.ocr import _command as ocr_command          # the packaged program carries its own OCRmyPDF
    ocr = ocr_command()
    items.append((bool(ocr), "OCRmyPDF is installed, so scanned pages can be read." if ocr
                  else "OCRmyPDF is not installed. Scanned pages will be reported but not read. This is optional."))
    from .table_grid import find_tesseract
    tesseract = find_tesseract()
    items.append((bool(tesseract), "Tesseract is installed, so table pictures can be read word by word." if tesseract
                  else "Tesseract was not found. Table pictures will keep a placeholder, and scans cannot be read. "
                       "Install it, or set TESSERACT_CMD to the full path of tesseract.exe."))
    models = ollama_models(host)
    if models is None:
        items.append((False, "Ollama is not running, so picture descriptions will be skipped. This is optional. "
                             "Install Ollama and start it to get them."))
    elif not any(name == model or name.split(":")[0] == model.split(":")[0] and ":" not in model for name in models):
        items.append((False, f"Ollama is running, but the model {model} is not installed. Run: ollama pull {model}"))
    else:
        items.append((True, f"Ollama is running and the model {model} is installed."))
    return items
