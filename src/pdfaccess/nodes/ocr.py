"""Node: turn pictures of text into real text with OCRmyPDF (free, optional).

Tested end to end on a scanned page (see tests/test_ocr.py); skipped when OCRmyPDF or Tesseract is not installed.
"""
import os
import shutil
import subprocess
import sys

OCR_TIMEOUT = 1800       # seconds (30 minutes): enough for a long scanned book, but a stuck OCR never hangs the run


def _command():
    """OCRmyPDF as a command. The packaged program has no ocrmypdf.exe: it carries OCRmyPDF inside and runs it
    with its own --ocrmypdf switch (see packaging/gui_entry.py)."""
    if getattr(sys, "frozen", False):
        return [sys.executable, "--ocrmypdf"]
    exe = shutil.which("ocrmypdf")
    return [exe] if exe else None


def ocr(state):
    pages = state.get("scanned_pages", [])
    command = _command()
    if not command:
        issue = {"id": "agent:scanned-not-ocr", "source": "agent", "fixable": False, "count": len(pages),
                 "description": "Pages that are pictures of text were not read with OCR because OCRmyPDF is not installed: "
                                + ", ".join(map(str, pages))}
        return {"agent_issues": state.get("agent_issues", []) + [issue],
                "notes": ["OCR was skipped because OCRmyPDF is not installed, so the scanned pages have no readable text."]}
    out = os.path.join(state["work_dir"], "ocr.pdf")
    try:
        result = subprocess.run(command + ["--skip-text", state["working_pdf"], out], capture_output=True, text=True,
                                timeout=OCR_TIMEOUT)
    except subprocess.TimeoutExpired:
        issue = {"id": "agent:ocr-timeout", "source": "agent", "fixable": False, "count": len(pages),
                 "description": f"OCR was stopped after {OCR_TIMEOUT // 60} minutes, so these scanned pages have no "
                                "readable text: " + ", ".join(map(str, pages))}
        return {"agent_issues": state.get("agent_issues", []) + [issue],
                "notes": [f"OCR took longer than {OCR_TIMEOUT // 60} minutes and was stopped, so the scanned pages "
                          "have no readable text."]}
    if result.returncode != 0:
        issue = {"id": "agent:ocr-failed", "source": "agent", "fixable": False, "count": len(pages),
                 "description": "OCR failed on the scanned pages: " + result.stderr.strip()[-200:]}
        return {"agent_issues": state.get("agent_issues", []) + [issue],
                "notes": ["OCR failed, so the scanned pages have no readable text."]}
    return {"working_pdf": out, "ocr_pages": list(pages), "notes": ["OCR was run on the scanned pages."]}
