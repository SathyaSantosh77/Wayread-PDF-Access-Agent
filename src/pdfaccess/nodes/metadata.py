"""Node: set the language, title and other document settings that a screen reader and PDF/UA need.

No AI model is involved. This is the step that took 8 of 10 test files from failing to passing.
"""
import re
import os

import pdfplumber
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


MIN_PASSAGE_LETTERS = 40         # shorter than this, a paragraph's language cannot be told reliably
MIN_PASSAGE_PROB = 0.95          # and the guess must be this sure before a paragraph gets a language of its own


def find_other_languages(path, document_lang):
    """Paragraphs written in another language than the document, when long enough to be sure:
    [{"objgen", "page", "lang"}]. A quote in French inside an English file, for example."""
    try:
        from langdetect import DetectorFactory, detect_langs
    except ImportError:
        return []
    from .carry_over import read_text_tags               # here, not at the top: carry_over imports this module
    DetectorFactory.seed = 0
    found = []
    for tag in read_text_tags(path):
        if tag["kind"] != "/P" or sum(ch.isalpha() for ch in tag["text"]) < MIN_PASSAGE_LETTERS:
            continue
        try:
            best = detect_langs(tag["text"])[0]
        except Exception:
            continue
        if best.prob >= MIN_PASSAGE_PROB and _primary(best.lang) != _primary(document_lang):
            found.append({"objgen": tag["objgen"], "page": tag["page"], "lang": best.lang})
    return found


def mark_other_languages(path, document_lang):
    """Give each paragraph in another language its own /Lang, so a screen reader switches voice for it. Returns the
    report line naming the languages and pages for a person to check, or "" when there were none."""
    found = find_other_languages(path, document_lang)
    if not found:
        return ""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for item in found:
            pdf.get_object(item["objgen"]).Lang = pikepdf.String(item["lang"])
        pdf.save(path)
    where = {}
    for item in found:
        where.setdefault(item["lang"], []).append(str(item["page"]) if item["page"] else "?")
    places = "; ".join(f"{lang} on page{'s' if len(pages) > 1 else ''} {', '.join(pages)}" for lang, pages in where.items())
    count = f"{len(found)} paragraph is" if len(found) == 1 else f"{len(found)} paragraphs are"
    return f"{count} in another language than the document and now say{'s' if len(found) == 1 else ''} so ({places}). Please check them."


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

    title, title_note = _choose_title(path, state)
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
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
    notes = [f"Document settings were written (language, title, tab order), attempt {attempts}."]
    if attempts == 1:
        notes.append(title_note)                     # said once; repair rounds keep the title from the first round
        passages = mark_other_languages(path, lang)
        if passages:
            notes.append(passages)
    return {"attempts": attempts, "last_repair_ids": list(state.get("fixable_ids", [])),
            "language_note": language_note, "notes": notes}


MAX_TITLE_CHARS = 150          # a longer heading is cut at a word boundary (no "..." added: nothing is invented)


def _choose_title(path, state):
    """(title, note). The author's title when it is a real one; otherwise the first heading on page 1; otherwise the
    file name. Never raises."""
    try:
        with pikepdf.open(path) as pdf:
            title = str(pdf.docinfo.get("/Title", "")).strip()
    except Exception:
        title = ""
    if not _title_is_missing(title):
        return title, f'The title "{title}" was kept from the original file.'
    heading = _first_heading(path)
    if heading:
        return heading, f'The file had no real title, so the first heading on page 1 was used: "{heading}".'
    name = os.path.splitext(os.path.basename(state["input_path"]))[0].replace("_", " ").replace("-", " ").strip()
    return name, f'The file had no real title and page 1 has no clear heading, so the file name was used: "{name}".'


def _first_heading(path):
    """The words of the first H1 on page 1, or else the largest text near the top of page 1 when it is clearly bigger
    than the body text. Only words that are really on the page; "" when there is no usable heading. Never raises."""
    try:
        with pdfplumber.open(path) as pdf:
            if not pdf.pages:
                return ""
            page = pdf.pages[0]
            for text in (_h1_text(path, page), _largest_text(page, _usual_size(pdf.pages[:3]))):
                text = _clean_title(text)
                if text:
                    return text
    except Exception:
        pass
    return ""


def _h1_text(path, page):
    """Text of the first /H1 tag whose content is on page 1 (role map followed), in the page's own spelling."""
    from .carry_over import _text_tags                 # the same tree walk carry_over uses
    with pikepdf.open(path) as pdf:
        tags = _text_tags(pdf)
    for tag in tags:
        if tag["kind"] != "/H1":
            continue
        mcids = {mcid for number, mcid in tag["marks"] if number == 1}
        if mcids:
            return page.filter(lambda obj: obj.get("mcid") in mcids).extract_text() or ""
    return ""


def _usual_size(pages):
    """The most common text size over the first pages (the body text), or None when there is no text."""
    sizes = sorted(word["size"] for page in pages for word in page.extract_words(extra_attrs=["size"]))
    return sizes[len(sizes) // 2] if sizes else None


def _largest_text(page, usual):
    """The biggest words on page 1, read top to bottom, when they are at least 1.5 times the usual text size and in
    the top half of the page. Consecutive lines of that size are joined (a title often spans several lines).
    `usual` comes from the first pages, because page 1 is often a cover with almost only the title on it."""
    words = page.extract_words(extra_attrs=["size"])
    if not words or not usual:
        return ""
    biggest = max(word["size"] for word in words)
    if biggest < 1.5 * usual:
        return ""
    big = sorted((w for w in words if w["size"] >= biggest - 0.5), key=lambda w: (round(w["top"]), w["x0"]))
    if not big or big[0]["top"] > page.height / 2:
        return ""
    taken, last_top = [], big[0]["top"]
    for word in big:
        if word["top"] - last_top > 2 * biggest:      # a gap bigger than two lines: the title has ended
            break
        taken.append(word["text"])
        last_top = word["top"]
    return " ".join(taken)


def _clean_title(text):
    """One line, single spaces, at most MAX_TITLE_CHARS (cut at a space). "" when it is not a usable title:
    only a number or a page number, no real word, or one of the junk titles."""
    text = " ".join(str(text or "").split())
    if len(text) > MAX_TITLE_CHARS:
        text = text[:MAX_TITLE_CHARS].rsplit(" ", 1)[0]
    if not text or re.fullmatch(r"(page\s*)?[\d\s.,/-]+", text, re.IGNORECASE) or _title_is_missing(text):
        return ""
    return text
