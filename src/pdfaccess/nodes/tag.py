"""Node: add headings, paragraphs, lists, tables and reading order with opendataloader-pdf.

opendataloader-pdf is free (Apache 2.0) and needs Java.

Two ways to call it:
  * the `opendataloader-pdf` command, when it is on the PATH (normal pip install), or
  * the Python function inside the package, when there is no command (the packaged .exe has none).
Both run the same Java program.
"""
import os
import shutil
import subprocess
import sys

from ..false_headings import demote_false_headings
from ..heading_spaces import add_heading_spaces
from ..inline_forms import inline_tagged_forms
from ..numbered_headings import promote_numbered_sections
from ..palettes import restore_palettes

JAVA_TOO_OLD = ("Automatic tagging failed because your Java is too old. The tagging tool needs "
                "Java 11 or newer. Install Temurin 21 from adoptium.net (tick 'Set JAVA_HOME' and "
                "'Add to PATH'), open a new terminal, and run 'pdfaccess check' to confirm.")
TAGGER_TOO_NEW = ("Automatic tagging failed because this opendataloader-pdf version is too new: from 2.6 it no longer "
                  "writes tagged PDFs. Run: python -m pip install \"opendataloader-pdf<2.6\"")
JAVA_MISSING = ("Automatic tagging failed because Java is not installed. The tagging tool needs "
                "Java 11 or newer. Install Temurin 21 from adoptium.net (tick 'Add to PATH').")


def _run_tagger(exe, src, out_dir):
    """Run the tagger. Return (return code, its text output)."""
    if exe:
        result = subprocess.run([exe, "-f", "tagged-pdf", "-o", out_dir, src], capture_output=True, text=True, timeout=1800)
        return result.returncode, (result.stderr or "") + (result.stdout or "")
    import opendataloader_pdf
    try:
        opendataloader_pdf.convert(src, output_dir=out_dir, format="tagged-pdf", quiet=True)
        return 0, ""
    except FileNotFoundError:                     # there is no `java` program to run
        return 1, "java: command not found"
    except subprocess.CalledProcessError as error:
        return error.returncode, (error.stderr or "") + (error.stdout or "")


def _has_tagger():
    if shutil.which("opendataloader-pdf"):
        return True
    try:
        import opendataloader_pdf  # noqa: F401
        return True
    except ImportError:
        return False


def tag(state):
    # the packaged program uses its own copy, never another version that happens to be on the PATH
    exe = None if getattr(sys, "frozen", False) else shutil.which("opendataloader-pdf")
    if not exe and not _has_tagger():
        raise RuntimeError("opendataloader-pdf is not installed. Run: pip install opendataloader-pdf (it also needs Java).")
    out_dir = os.path.join(state["work_dir"], "tagged")
    os.makedirs(out_dir, exist_ok=True)
    src = state["working_pdf"]
    code, output = _run_tagger(exe, src, out_dir)
    produced = os.path.join(out_dir, os.path.splitext(os.path.basename(src))[0] + "_tagged.pdf")
    if code != 0 or not os.path.exists(produced):
        if "UnsupportedClassVersionError" in output:
            raise RuntimeError(JAVA_TOO_OLD)
        if "tagged-pdf is removed" in output:
            raise RuntimeError(TAGGER_TOO_NEW)
        if "java: command not found" in output:
            raise RuntimeError(JAVA_MISSING)
        raise RuntimeError("Automatic tagging failed: " + output.strip()[-300:])
    notes = ["Headings, paragraphs, tables and reading order were added automatically."]
    try:
        restored, failed = restore_palettes(src, produced)
    except Exception:                          # never lose the tagged file over this extra check
        restored, failed = 0, 0
    if restored:
        notes.append(f"The tagging tool damaged the colour table of {restored} picture(s). The original tables were put back, "
                     "so Adobe Acrobat does not report a page error.")
    if failed:
        notes.append(f"{failed} picture(s) have a damaged colour table that could not be repaired. "
                     "Adobe Acrobat may report an error on those pages.")
    try:
        moved = inline_tagged_forms(produced)
    except Exception:                          # the file stays as the tagger wrote it
        moved = 0
    if moved:
        notes.append(f"Moved the tagged text of {moved} drawing block(s) into their pages, because Adobe Acrobat does "
                     "not give a screen reader the words of tagged text inside such blocks.")
    try:
        promoted = promote_numbered_sections(produced)
    except Exception:                          # the tagger's lists stay as they are
        promoted = []
    if promoted:
        notes.append(f"Made {len(promoted)} numbered section title(s) the tagger had tagged as a one-item list into "
                     "headings, at the level of the file's other headings numbered the same way and in the same font.")
    try:
        demoted = demote_false_headings(produced)
    except Exception:                          # the tagger's headings stay as they are
        demoted = []
    if demoted:
        notes.append(f"Made {len(demoted)} tag(s) the tagger had marked as headings into plain text: rotated margin "
                     "text, figure and table captions, and words inside charts and tables are not section headings.")
    try:
        spaced = add_heading_spaces(produced)
    except Exception:                          # the headings read as the page draws them
        spaced = []
    if spaced:
        notes.append(f"Gave {len(spaced)} heading(s) the spaces between their words, measured from the gaps between "
                     "the letters, because the page places those words without drawing a space.")
    return {"working_pdf": produced, "notes": notes}
