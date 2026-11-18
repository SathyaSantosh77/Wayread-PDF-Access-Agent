"""Node: turn pictures of text into real text with OCRmyPDF (free, optional).

Tested end to end on a scanned page (see tests/test_ocr.py); skipped when OCRmyPDF or Tesseract is not installed.
"""
import os
import shutil
import subprocess


def ocr(state):
    pages = state.get("scanned_pages", [])
    exe = shutil.which("ocrmypdf")
    if not exe:
        issue = {"id": "agent:scanned-not-ocr", "source": "agent", "fixable": False, "count": len(pages),
                 "description": "Pages that are pictures of text were not read with OCR because OCRmyPDF is not installed: "
                                + ", ".join(map(str, pages))}
        return {"agent_issues": state.get("agent_issues", []) + [issue],
                "notes": ["OCR was skipped because OCRmyPDF is not installed, so the scanned pages have no readable text."]}
    out = os.path.join(state["work_dir"], "ocr.pdf")
    result = subprocess.run([exe, "--skip-text", state["working_pdf"], out], capture_output=True, text=True)
    if result.returncode != 0:
        issue = {"id": "agent:ocr-failed", "source": "agent", "fixable": False, "count": len(pages),
                 "description": "OCR failed on the scanned pages: " + result.stderr.strip()[-200:]}
        return {"agent_issues": state.get("agent_issues", []) + [issue],
                "notes": ["OCR failed, so the scanned pages have no readable text."]}
    return {"working_pdf": out, "ocr_pages": list(pages), "notes": ["OCR was run on the scanned pages."]}
