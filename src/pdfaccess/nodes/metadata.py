"""Node: set the language, title and other document settings that a screen reader and PDF/UA need.

No AI model is involved. This is the step that took 8 of 10 test files from failing to passing.
"""
import re
import os

import pikepdf
from pikepdf import Dictionary, Name
from pypdf import PdfReader


# Overriding the author's own language needs a clear signal: enough text, and the detector very sure.
OVERRIDE_MIN_CHARS = 200
OVERRIDE_MIN_PROBABILITY = 0.95


def _page_text(path, pages=3):
    try:
        reader = PdfReader(path)
        return " ".join((reader.pages[i].extract_text() or "") for i in range(min(pages, len(reader.pages))))
    except Exception:
        return ""


def detect_language_confident(path, pages=3):
    """Returns (code, probability, characters) from the first pages, or (None, 0.0, characters) when it cannot tell.
    Used only to decide whether the author's own language setting is clearly wrong."""
    try:
        from langdetect import DetectorFactory, detect_langs
    except ImportError:
        return None, 0.0, 0
    DetectorFactory.seed = 0
    text = _page_text(path, pages)
    characters = sum(ch.isalpha() for ch in text)
    if characters < 40:
        return None, 0.0, characters
    try:
        best = detect_langs(text)[0]
    except Exception:
        return None, 0.0, characters
    return best.lang, best.prob, characters


def _primary(lang):
    """The language part of a tag: "en-GB" -> "en", "EN-us" -> "en", "zh-cn" -> "zh"."""
    return str(lang).split("-")[0].lower()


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


GENERIC_TITLES = {"untitled", "(anonymous)", "anonymous", "document", "untitled document", "powerpoint presentation",
                  "slide 1", "presentation", "title"}
GENERIC_PREFIXES = ("microsoft word - ", "microsoft powerpoint - ", "microsoft excel - ")
FILE_ENDINGS = (".doc", ".docx", ".indd", ".tex", ".pdf", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".rtf", ".txt")
LANGUAGE_TAG = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
WORD = re.compile(r"[^\W\d_]{2,}")


def is_valid_lang(lang):
    """A usable language tag such as "en", "EN", "en-US" or "fr-CA" (simple BCP 47 shape). Not "", not "x-unknown"."""
    text = str(lang or "").strip()
    return bool(LANGUAGE_TAG.match(text)) and not text.lower().startswith(("x-", "und"))


def _title_is_missing(title):
    """True when the title tells a reader nothing: empty, a file name, a generic word, or "Microsoft Word - x.docx"."""
    t = str(title or "").strip().lower()
    if not t or t in GENERIC_TITLES or t.startswith(GENERIC_PREFIXES) or t.endswith(FILE_ENDINGS):
        return True
    if "\\" in t or t.startswith("/") or re.match(r"[a-z]:/", t) or (re.fullmatch(r"[\w-]+", t) and "_" in t):
        return True                                                           # a path, or a name like file_1
    if re.fullmatch(r"document\s*\d+", t):                                    # Word's default "Document1"
        return True
    return not WORD.search(t)                                                 # no real word at all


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
    with pikepdf.open(path) as pdf:
        existing = str(pdf.Root.get("/Lang", "")).strip()
    if asked:
        lang, language_note = asked, f"The document language was set to {asked}, as you asked."
    elif is_valid_lang(existing) and state.get("attempts", 0) > 0:
        # a repair round: the language was already settled in the first round, so keep it and its note
        lang, language_note = existing, state.get("language_note") or f"The document language is {existing}."
    elif is_valid_lang(existing):
        # the author's own setting: keep it, unless the text is long enough and very clearly another language
        found, probability, characters = detect_language_confident(path)
        clearly_other = (found and _primary(found) != _primary(existing)
                         and probability >= OVERRIDE_MIN_PROBABILITY and characters >= OVERRIDE_MIN_CHARS)
        if clearly_other:
            lang = found
            language_note = (f"The file said {existing} but the text reads as {found}, so the language was set to {found}. "
                             "Please check that this is right.")
        else:
            lang, language_note = existing, f"The document language ({existing}) was kept from the original file."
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
