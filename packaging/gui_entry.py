"""Start point of the packaged Windows program (PDFAccess.exe).

A windowed program has no console, so sys.stdout and sys.stderr are None. Some libraries print, and
printing to None crashes, so point them at a bin first.
"""
import multiprocessing
import os
import sys

multiprocessing.freeze_support()     # OCRmyPDF starts helper processes; a packaged program needs this

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

if sys.platform == "win32":
    # Java is a console program. Without this, a black window flashes up every time it starts.
    import subprocess
    _original_init = subprocess.Popen.__init__

    def _quiet_init(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | 0x08000000      # CREATE_NO_WINDOW
        _original_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = _quiet_init

# The installer puts a private Java and veraPDF next to the program. Use them when they are there,
# so the user never has to install Java or set anything up.
_here = os.path.dirname(sys.executable)
if os.path.isdir(os.path.join(_here, "java", "bin")):
    os.environ["PATH"] = os.path.join(_here, "java", "bin") + os.pathsep + os.environ.get("PATH", "")
if os.path.isdir(os.path.join(_here, "verapdf", "bin")) and not os.environ.get("VERAPDF_CLASSPATH"):
    os.environ["VERAPDF_CLASSPATH"] = os.path.join(_here, "verapdf", "bin", "*")
# Tesseract (for OCR) is often installed without being added to PATH. Look in its usual folders.
for _folder in (os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Tesseract-OCR"),
                os.path.join(os.environ.get("PROGRAMFILES", ""), "Tesseract-OCR")):
    if os.path.isfile(os.path.join(_folder, "tesseract.exe")):
        os.environ["PATH"] += os.pathsep + _folder
        break

# Wayread runs OCR by starting this same program with --ocrmypdf (see pdfaccess/nodes/ocr.py).
if sys.argv[1:2] == ["--ocrmypdf"]:
    from ocrmypdf.__main__ import run
    sys.exit(run(sys.argv[2:]))

from pdfaccess.gui import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
