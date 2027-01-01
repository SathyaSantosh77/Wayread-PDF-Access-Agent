"""Checks that only report: each reads the finished file and returns plain sentences for the report's
"Please check" part. They never change the file, and they are worded as things for a person to look at, because
each one can be wrong on an unusual file.
"""
import re

import pdfplumber
import pikepdf


def tags(pdf):
    """Every tag in reading order, as (tag, kind with the role map followed, kinds of the tags above it, page
    number or None). A tag's page comes from its own /Pg, else from the nearest tag above it that has one."""
    page_numbers = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}
    tree = pdf.Root.get("/StructTreeRoot")
    if tree is None:
        return []
    role_map = tree.get("/RoleMap", {})
    found, seen = [], set()

    def resolve(kind):
        for _ in range(10):
            if kind not in role_map:
                break
            kind = str(role_map[kind])
        return kind

    def walk(node, above, page):
        if isinstance(node, pikepdf.Array):
            for child in node:
                walk(child, above, page)
            return
        if not isinstance(node, pikepdf.Dictionary) or "/S" not in node:
            return
        if node.objgen != (0, 0):
            if node.objgen in seen:
                return
            seen.add(node.objgen)
        pg = node.get("/Pg")
        if isinstance(pg, pikepdf.Dictionary) and pg.objgen in page_numbers:
            page = page_numbers[pg.objgen]
        kind = resolve(str(node.S))
        found.append((node, kind, above, page))
        walk(node.get("/K"), above + (kind,), page)

    walk(tree.get("/K"), (), None)
    return found


def _marks(node):
    """(page object or None, mcid) of the marked content a tag holds directly, not through child tags."""
    kids = node.get("/K")
    kids = list(kids) if isinstance(kids, pikepdf.Array) else [kids]
    out = []
    for kid in kids:
        if isinstance(kid, int):
            out.append((node.get("/Pg"), int(kid)))
        elif isinstance(kid, pikepdf.Dictionary) and "/MCID" in kid and "/S" not in kid:
            out.append((kid.get("/Pg", node.get("/Pg")), int(kid.MCID)))
    return out


def tag_texts(path):
    """Tags that hold text directly, in reading order: [(kind, kinds above, page, text)]."""
    chars = {}
    with pdfplumber.open(path) as plumber:
        for number, page in enumerate(plumber.pages, start=1):
            for char in page.chars:
                if char.get("mcid") is not None:
                    chars.setdefault((number, char["mcid"]), []).append(char["text"])
    out = []
    with pikepdf.open(path) as pdf:
        page_numbers = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}
        for node, kind, above, page in tags(pdf):
            marks = _marks(node)
            if not marks:
                continue
            text = "".join("".join(chars.get((page_numbers.get(pg.objgen, page) if isinstance(pg, pikepdf.Dictionary)
                                              else page, mcid), [])) for pg, mcid in marks)
            out.append((kind, above, page, " ".join(text.split())))
    return out


def pages_text(pages):
    pages = sorted(set(p for p in pages if p))
    return ("page " if len(pages) == 1 else "pages ") + ", ".join(map(str, pages))


def tables_without_headers(path):
    """Tables with no header cell (TH): a screen reader then cannot say which column a number belongs to."""
    with pikepdf.open(path) as pdf:
        found = tags(pdf)
        pages = []
        for index, (node, kind, above, page) in enumerate(found):
            if kind != "/Table":
                continue
            depth = len(above)
            inside = []
            for other in found[index + 1:]:
                if len(other[2]) <= depth:
                    break
                inside.append(other)
            if not any(k == "/TH" for _, k, _, _ in inside):
                pages.append(page or next((p for *_, p in inside if p), None))
    if not pages:
        return []
    return [f"{len(pages)} table(s) have no header cells, so a screen reader cannot say which column a value is in "
            f"({pages_text(pages)}). If a table has a header row, a person should mark it as headers."]


LARGE = 100            # points: a picture at least this wide and tall is more than an icon or a rule


def large_decoration(path):
    """Larger pictures that a screen reader skips (marked as decoration or left out of the tags). Backgrounds that
    fill most of the page and pictures repeated in the same place on three or more pages (page designs, logos) are
    left out: those are decoration by design."""
    places, spots = [], {}
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            area = float(page.width * page.height) or 1
            for image in page.images:
                width, height = image["x1"] - image["x0"], image["bottom"] - image["top"]
                if width < LARGE or height < LARGE or width * height > 0.85 * area or image.get("mcid") is not None:
                    continue
                spot = (round(image["x0"]), round(image["top"]), round(width), round(height))
                spots[spot] = spots.get(spot, 0) + 1
                places.append((number, spot))
    pages = [number for number, spot in places if spots[spot] < 3]
    if not pages:
        return []
    return [f"{len(pages)} larger picture(s) are treated as decoration, so a screen reader skips them "
            f"({pages_text(pages)}). A person should check whether any of them shows something a reader needs."]


BULLET = re.compile(r"^(?P<mark>[\u2022\u25e6\u25aa\u25ab\u25cf\u25cb\u25a0\u25a1\u2023\u2043\u2013\u2014*-]"
                    r"|\d{1,2}[.)]|\(\d{1,2}\)|\(?[a-z][.)])\s+\S")


def _bullet_kind(text):
    found = BULLET.match(text)
    if not found:
        return None
    mark = found.group("mark")
    digits = re.sub(r"\D", "", mark)
    return int(digits) if digits else "letter" if mark[-1] in ".)" else mark


def _follows(marker, last):
    """Numbers must count up by one (1, 2, 3), so footnote numbers or a year at the start of a line do not make a list."""
    if isinstance(marker, int):
        return isinstance(last, int) and marker == last + 1
    return marker is not None and marker == last


def untagged_lists(path):
    """Two or more paragraphs in a row that start with the same kind of bullet, number or letter, outside any list
    tag: a screen reader then does not say "list of 3 items"."""
    pages, run, last = [], [], None
    for kind, above, page, text in tag_texts(path) + [("", (), None, "")]:
        marker = _bullet_kind(text) if kind == "/P" and not {"/L", "/LI", "/LBody", "/Table"} & set(above) else None
        if _follows(marker, last):
            run.append(page)
            last = marker
            continue
        if len(run) >= 2:
            pages.append(run[0])
        run, last = ([page], marker) if marker is not None else ([], None)
    if not pages:
        return []
    return [f"{len(pages)} group(s) of bulleted or numbered lines are not tagged as a list, so a screen reader does not "
            f"say how many items there are ({pages_text(pages)}). A person should check them."]


def _two_columns(words, width):
    """True when the words form two columns: a clear vertical gap in the middle band of the page that almost no
    line of text crosses, with at least 8 lines of text on each side of it."""
    lines = {}
    for word in words:
        lines.setdefault(round(word["top"] / 3), []).append(word)
    if len(lines) < 16:
        return False
    step = 2
    for gap in range(int(width * 0.35), int(width * 0.65), step):
        crossing = sum(1 for line in lines.values() if any(w["x0"] < gap + 6 and w["x1"] > gap - 6 for w in line))
        if crossing > 0.05 * len(lines):
            continue
        left = sum(1 for line in lines.values() if sum(1 for w in line if w["x1"] < gap) >= 3)
        right = sum(1 for line in lines.values() if sum(1 for w in line if w["x0"] > gap) >= 3)
        if left >= 8 and right >= 8:
            return True
    return False


def two_column_pages(path):
    """Pages laid out in two columns, where the reading order most often goes wrong (across instead of down)."""
    pages = []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            words = page.extract_words()
            if not _two_columns(words, float(page.width)):
                continue
            boxes = [table.bbox for table in page.find_tables()]          # a table's columns are not text columns
            words = [w for w in words if not any(x0 <= w["x0"] and w["x1"] <= x1 and top <= w["top"] and w["bottom"] <= bottom
                                                 for x0, top, x1, bottom in boxes)]
            if _two_columns(words, float(page.width)):
                pages.append(number)
    if not pages:
        return []
    return [f"{len(pages)} page(s) look like they have two columns ({pages_text(pages)}). A person should check that "
            "a screen reader reads each column from top to bottom before the next."]


VAGUE = {"click here", "here", "click", "more", "read more", "learn more", "more info", "more information", "link",
         "this link", "this", "details", "go", "cliquez ici", "ici", "plus", "en savoir plus", "lire la suite"}


def link_words(path, with_looks=False):
    """[(page, words drawn under the link)] for every link annotation with words under it. with_looks adds how the
    link's letters look (see _looks)."""
    rects = {}
    with pikepdf.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            for annot in page.obj.get("/Annots", []):
                if isinstance(annot, pikepdf.Dictionary) and annot.get("/Subtype") == "/Link" and "/Rect" in annot:
                    x0, y0, x1, y1 = [float(v) for v in annot.Rect]
                    rects.setdefault(number, []).append((min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
    found = []
    with pdfplumber.open(path) as pdf:
        for number, boxes in rects.items():
            page = pdf.pages[number - 1]
            words = page.extract_words()
            bottom_y = float(page.mediabox[1]) if hasattr(page, "mediabox") else 0
            top_y = float(page.height) + bottom_y
            for x0, y0, x1, y1 in boxes:
                top, bottom = top_y - y1, top_y - y0
                inside = [w["text"] for w in words if w["x0"] >= x0 - 1 and w["x1"] <= x1 + 1
                          and w["top"] >= top - 2 and w["bottom"] <= bottom + 2]
                if inside:
                    found.append((number, " ".join(inside)) if not with_looks else
                                 (number, " ".join(inside), _looks(page, (x0 - 1, top - 2, x1 + 1, bottom + 2))))
    return found


def _colour(char):
    colour = char.get("non_stroking_color")
    if isinstance(colour, (int, float)):
        colour = (colour,)
    return tuple(round(float(v), 2) for v in colour) if isinstance(colour, (tuple, list)) else None


def _looks(page, box):
    """(colours of the link's letters, True when a thin line is drawn just under them)."""
    x0, top, x1, bottom = box
    chars = [c for c in page.chars if c["x0"] >= x0 and c["x1"] <= x1 and c["top"] >= top and c["bottom"] <= bottom]
    colours = {_colour(c) for c in chars}
    low = max((c["bottom"] for c in chars), default=bottom)
    lines = [shape for shape in page.lines + page.rects
             if abs(shape["top"] - shape["bottom"]) < 2 and low - 2 <= shape["top"] <= low + 4
             and shape["x0"] < x1 and shape["x1"] > x0]
    return colours, bool(lines)


def vague_links(path):
    """Links whose words say nothing about where they go ("click here", "more"), read out of context by a screen
    reader's list of links."""
    vague = []
    for page, words in link_words(path):
        plain = re.sub(r"[^\w\s]", "", words.lower()).strip()
        if plain in VAGUE:
            vague.append((page, words))
    if not vague:
        return []
    shown = "; ".join(f'page {page}: "{words}"' for page, words in vague[:10])
    more = f" and {len(vague) - 10} more" if len(vague) > 10 else ""
    return [f"{len(vague)} link(s) say nothing about where they go ({shown}{more}). A person should reword them, "
            "for example \"the 2024 budget report\" instead of \"click here\"."]


def hidden_links(path):
    """Links drawn in the same colour as the page's ordinary text and not underlined, so a reader who sees the page
    cannot tell they are links. The ordinary text colour is the commonest letter colour on that page. Lines of a table
    of contents (with dot leaders) are left out: there the layout already shows they lead somewhere."""
    body = {}
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            counts = {}
            for char in page.chars:
                counts[_colour(char)] = counts.get(_colour(char), 0) + 1
            body[number] = max(counts, key=counts.get) if counts else None
    hidden = [(page, words) for page, words, (colours, underlined) in link_words(path, with_looks=True)
              if not underlined and colours == {body.get(page)} and "...." not in words]   # contents lines look like text by design
    if not hidden:
        return []
    shown = "; ".join(f'page {page}: "{words[:40]}"' for page, words in hidden[:10])
    more = f" and {len(hidden) - 10} more" if len(hidden) > 10 else ""
    return [f"{len(hidden)} link(s) look like the text around them, with no underline and no other colour ({shown}{more}). "
            "A person should check that readers can see they are links."]


def no_page_numbers(path):
    """A file of three or more pages on which no page number is printed in the header or footer band, so a reader
    cannot match "see page 12" to a page."""
    from .page_numbers import printed_numbers
    numbers = printed_numbers(path)
    if len(numbers) < 3 or any(numbers):
        return []
    return [f"No page numbers were found printed on the {len(numbers)} pages. A person should check whether the pages "
            "need printed numbers, so readers can find a page someone refers to."]


def _band_lines(page):
    """The text lines in the top and bottom tenth of a page, with digits taken out (page numbers change)."""
    height = float(page.height)
    lines = {}
    for word in page.extract_words():
        if 0.1 * height < word["top"] and word["bottom"] < 0.9 * height:
            continue
        lines.setdefault(("top" if word["top"] < height / 2 else "bottom", round(word["top"] / 4)), []).append(word["text"])
    return {(side, re.sub(r"\d+", "#", " ".join(words))) for (side, _), words in lines.items()}


def no_running_header(path):
    """A document over 10 pages with no header or footer that repeats from page to page (a title, a chapter name or a
    page number), which helps a reader know where they are."""
    with pdfplumber.open(path) as pdf:
        if len(pdf.pages) <= 10:
            return []
        counts = {}
        for page in pdf.pages:
            for line in _band_lines(page):
                counts[line] = counts.get(line, 0) + 1
        pages = len(pdf.pages)
    if any(count >= 0.3 * pages for count in counts.values()):
        return []
    from .page_numbers import printed_numbers                  # a page number alone is a running footer too
    if sum(1 for here in printed_numbers(path) if here) >= 0.3 * pages:
        return []
    return [f"The {pages} pages have no header or footer that repeats from page to page. A person should check whether "
            "a running title or page number would help readers know where they are."]


def fields(pdf):
    """Every form field that holds a value (the last level of the field tree), as (full name, type, flags, field,
    pages of its widgets)."""
    page_of = {}
    for number, page in enumerate(pdf.pages, start=1):
        for annot in page.obj.get("/Annots", []):
            if isinstance(annot, pikepdf.Dictionary):
                page_of[annot.objgen] = number
    found, seen = [], set()

    def walk(field, name, kind, flags):
        if not isinstance(field, pikepdf.Dictionary) or field.objgen in seen:
            return
        seen.add(field.objgen)
        part = str(field.get("/T", ""))
        name = f"{name}.{part}" if name and part else name or part
        kind = str(field.get("/FT", kind or ""))
        flags = int(field.get("/Ff", flags or 0))
        kids = [kid for kid in field.get("/Kids", []) if isinstance(kid, pikepdf.Dictionary)]
        named = [kid for kid in kids if "/T" in kid]
        if named:
            for kid in named:
                walk(kid, name, kind, flags)
            return
        widgets = [w for w in (kids or [field]) if not int(w.get("/F", 0)) & 2 and _area(w) > 0]
        if not widgets:
            return                                          # hidden or of no size, like an invisible signature
        found.append((name, kind, flags, field, sorted({page_of.get(w.objgen) for w in widgets} - {None})))

    for field in pdf.Root.get("/AcroForm", {}).get("/Fields", []):
        walk(field, "", None, None)
    return found


def _area(widget):
    try:
        x0, y0, x1, y1 = [float(v) for v in widget.Rect]
    except (AttributeError, ValueError, TypeError):
        return 0
    return abs(x1 - x0) * abs(y1 - y0)


def _is_pushbutton(kind, flags):
    return kind == "/Btn" and bool(flags & 65536)


def form_looks(path):
    """A form is there: how its fields look (a visible focus, labels that stay visible, enough contrast) can only be
    checked by looking at it."""
    with pikepdf.open(path) as pdf:
        count = sum(1 for _, kind, flags, *_ in fields(pdf) if not _is_pushbutton(kind, flags))
    if not count:
        return []
    return [f"The file has {count} form field(s). A person should check how they look and behave when filled in: that "
            "the field in focus can be seen, that each label stays visible, and that the borders and text are easy to see."]


def checked_fields(path):
    """Fields with a rule that checks what is typed (a validate or keystroke action), so a person can test that a wrong
    entry gives a clear error message."""
    with pikepdf.open(path) as pdf:
        names = []
        for name, _, _, field, pages in fields(pdf):
            holders = [field] + [kid for kid in field.get("/Kids", []) if isinstance(kid, pikepdf.Dictionary)]
            actions = [h.get("/AA") for h in holders if isinstance(h.get("/AA"), pikepdf.Dictionary)]
            if any("/V" in a or "/K" in a for a in actions):
                names.append(f"{name} (page {pages[0]})" if pages else name)
    if not names:
        return []
    shown = ", ".join(names[:10]) + (f" and {len(names) - 10} more" if len(names) > 10 else "")
    return [f"{len(names)} form field(s) check what is typed: {shown}. A person should type something wrong in each "
            "and check that the error message says clearly what to fix."]


SUBMIT_WORDS = re.compile(r"submit|send|envoyer|soumettre|enviar|senden|absenden", re.IGNORECASE)


def _submits(field):
    holders = [field] + [kid for kid in field.get("/Kids", []) if isinstance(kid, pikepdf.Dictionary)]
    for holder in holders:
        action = holder.get("/A")
        if isinstance(action, pikepdf.Dictionary) and action.get("/S") == "/SubmitForm":
            return True
        caption = holder.get("/MK", {}).get("/CA", "") if isinstance(holder.get("/MK"), pikepdf.Dictionary) else ""
        if SUBMIT_WORDS.search(" ".join(str(holder.get(key, "")) for key in ("/T", "/TU")) + " " + str(caption)):
            return True
    return False


def no_submit_button(path):
    """A fillable form with no push button that submits it (a submit action, or Submit or Send in its name or caption)."""
    with pikepdf.open(path) as pdf:
        found = fields(pdf)
        fillable = [f for f in found if not _is_pushbutton(f[1], f[2])]
        if not fillable or any(_is_pushbutton(kind, flags) and _submits(field) for _, kind, flags, field, _ in found):
            return []
    return ["The form has no button that clearly submits it. A person should check that readers are told how to send "
            "it, with a Submit button or plain instructions to print, save or email it."]


ACRONYM = re.compile(r"\b[A-Z][A-Z&]{2,5}s?\b")
KNOWN = {"USA", "PDF", "HTML", "URL", "CEO", "FAQ", "DNA", "RNA", "GDP", "COVID", "NATO", "ISBN", "DOI", "USD", "EUR",
         "GBP", "CAD", "ETC", "APA", "NASA", "UNESCO", "OECD", "IMF", "WHO", "AIDS", "HIV", "LED", "GPS", "ATM"}
ROMAN_WORD = re.compile(r"^(?=[IVXLC]+$)C{0,3}(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$")


def undefined_acronyms(path):
    """Acronyms (3 to 6 capitals, used at least twice) that are never written out: never in brackets after their words,
    as in "Employment and Social Development Canada (ESDC)", and never followed by their words in brackets. Left out:
    well-known ones (PDF, GDP...), roman numerals, words that also appear in ordinary letters (a TABLE heading),
    lines written all in capitals, and documents not in English, where the rule was not tried."""
    with pikepdf.open(path) as pdf:
        if not str(pdf.Root.get("/Lang", "")).lower().startswith("en"):
            return []
    pages, first, uses, defined = [], {}, {}, set()
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
    everything = "\n".join(pages)
    ordinary = set(re.findall(r"\b[A-Za-z][a-z]+\b", everything))
    defined.update(re.findall(r"\(([A-Z][A-Z&]{2,5})s?[);,]", everything))     # (ERISA) or (ERISA; P.L. 93-406)
    defined.update(m.group(1) for m in re.finditer(r"\b([A-Z][A-Z&]{2,5})s?\s*\(([A-Za-z][^()]{6,})\)", everything))
    for number, text in enumerate(pages, start=1):
        for line in text.splitlines():
            words = line.split()
            if not words or sum(1 for w in words if w.isupper()) > 0.6 * len(words):
                continue                                     # a heading or banner in capitals
            for found in ACRONYM.finditer(line):
                word = found.group(0)
                word = word[:-1] if word.endswith("s") else word
                if (word in KNOWN or ROMAN_WORD.match(word) or ROMAN_WORD.match(word[:-1])      # IIIB: a section number
                        or word.capitalize() in ordinary or word.lower() in ordinary):
                    continue
                first.setdefault(word, number)
                uses[word] = uses.get(word, 0) + 1
    missing = sorted((page, word) for word, page in first.items() if word not in defined and uses[word] >= 2)
    if not missing:
        return []
    shown = ", ".join(f"{word} (page {page})" for page, word in missing[:12])
    more = f" and {len(missing) - 12} more" if len(missing) > 12 else ""
    return [f"{len(missing)} abbreviation(s) are never written out in full: {shown}{more}. A person should check "
            "that each is spelled out where it is first used, unless readers all know it."]


SANS = re.compile(r"sans|arial|helvetica|calibri|verdana|segoe|tahoma|roboto|open ?sans|lato|frutiger|myriad|univers|"
                  r"gill|futura|franklin|trebuchet|source ?sans|noto ?sans|dejavu ?sans|liberation ?sans|aptos|inter\b|"
                  r"avenir|optima|candara|corbel|ubuntu|fira ?sans|lmsans|cmss", re.IGNORECASE)
SERIF = re.compile(r"serif|times|garamond|georgia|cambria|minion|palatino|palladio|century|baskerville|caslon|bodoni|"
                   r"didot|utopia|charter|book ?antiqua|constantia|sabon|cmr\d|cmti|lmroman|nimbusrom|stix|"
                   r"tex ?gyre ?(termes|pagella|schola)|libertin|computer ?modern|mathpazo|newcentury", re.IGNORECASE)


def serif_main_font(path):
    """The font most of the text is set in, when its name shows it is a serif font (sans-serif is easier for many
    readers with low vision or dyslexia). A font whose name says neither is left alone."""
    counts = {}
    with pdfplumber.open(path) as pdf:
        for page in pdf.pages[:30]:                        # 30 pages tell the main font well enough
            for char in page.chars:
                name = str(char.get("fontname", "")).split("+")[-1]
                counts[name] = counts.get(name, 0) + 1
    if not counts:
        return []
    main = max(counts, key=counts.get)
    if SANS.search(main) or not SERIF.search(main):
        return []
    return [f"Most of the text is set in {main}, a serif font. A person should check whether a sans-serif font, "
            "which many readers with low vision find easier, should be used in the source document."]


def unmapped_characters(path):
    """(how many drawn characters have no Unicode value, their pages): the text reader then gets "(cid:12)" or the
    unknown-character mark instead of a letter, and so does a screen reader."""
    count, pages = 0, []
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            here = sum(1 for char in page.chars if char["text"].startswith("(cid:") or char["text"] == "\ufffd")
            if here:
                count += here
                pages.append(number)
    return count, pages


CHECKS = (tables_without_headers, large_decoration, untagged_lists, two_column_pages, vague_links, hidden_links,
          no_page_numbers, no_running_header, form_looks, checked_fields, no_submit_button,
          undefined_acronyms, serif_main_font)
