"""Node: set the language, title and other document settings that a screen reader and PDF/UA need.

No AI model is involved. This is the step that took 8 of 10 test files from failing to passing.
"""
import re
import os

import pikepdf
from pikepdf import Dictionary, Name
from pypdf import PdfReader


def detect_language(path, pages=3):
    """Returns a language code such as "en" or "fr", or None when it cannot tell."""
    try:
        from langdetect import DetectorFactory, detect
    except ImportError:
        return None
    DetectorFactory.seed = 0
    try:
        reader = PdfReader(path)
        text = " ".join((reader.pages[i].extract_text() or "") for i in range(min(pages, len(reader.pages))))
    except Exception:
        return None
    if len(text.strip()) < 40:
        return None
    try:
        return detect(text)
    except Exception:
        return None


GENERIC_TITLES = {"untitled", "(anonymous)", "anonymous", "document", "untitled document"}


def _title_is_missing(title):
    t = title.strip().lower()
    return not t or t in GENERIC_TITLES or t.endswith((".doc", ".docx", ".indd", ".tex", ".pdf"))


def _wrap_xmp(pdf):
    """Repair two faults that old producers left in the XMP packet and that make validators skip it entirely:
    a missing <x:xmpmeta> wrapper, and a Description tag that has both `about=""` and `rdf:about=""`."""
    meta = pdf.Root.get("/Metadata")
    if meta is None:
        return
    data = bytes(meta.read_bytes())
    fixed = data
    if b"xmpmeta" not in fixed and b"<rdf:RDF" in fixed:
        start, end = fixed.find(b"<rdf:RDF"), fixed.rfind(b"</rdf:RDF>") + len(b"</rdf:RDF>")
        fixed = fixed[:start] + b'<x:xmpmeta xmlns:x="adobe:ns:meta/">' + fixed[start:end] + b"</x:xmpmeta>" + fixed[end:]

    def drop_plain_about(tag):
        text = tag.group(0)
        return re.sub(rb'\sabout=""', b"", text) if b'rdf:about=' in text else text

    fixed = re.sub(rb"<rdf:Description\b[^>]*>", drop_plain_about, fixed)
    if fixed != data:
        meta.write(fixed)


def metadata(state):
    path = state["working_pdf"]
    asked = state.get("lang")
    if asked:
        lang, language_note = asked, f"The document language was set to {asked}, as you asked."
    else:
        found = detect_language(path)
        if found:
            lang, language_note = found, f"The document language was detected as {found}. Please check that this is right."
        else:
            lang, language_note = "en-US", "The document language could not be detected, so English (en-US) was assumed. Use --lang to set it."

    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        title = str(pdf.docinfo.get("/Title", "")).strip()
        if _title_is_missing(title):
            title = os.path.splitext(os.path.basename(state["input_path"]))[0].replace("_", " ").replace("-", " ").strip()
        root = pdf.Root
        root.Lang = pikepdf.String(lang)
        prefs = root.get("/ViewerPreferences")
        if prefs is None:
            root.ViewerPreferences = prefs = pdf.make_indirect(Dictionary())
        prefs.DisplayDocTitle = True
        _wrap_xmp(pdf)
        with pdf.open_metadata(set_pikepdf_as_editor=False) as meta:
            meta["dc:title"] = title
            meta["pdfuaid:part"] = "1"
        pdf.docinfo["/Title"] = title
        for page in pdf.pages:
            if "/Annots" in page.obj and len(page.obj.Annots):
                page.obj.Tabs = Name.S            # tab order follows the document structure
        pdf.save(path)

    attempts = state.get("attempts", 0) + 1
    return {"attempts": attempts, "last_repair_ids": list(state.get("fixable_ids", [])),
            "language_note": language_note,
            "notes": [f"Document settings were written (language, title, tab order), attempt {attempts}."]}
