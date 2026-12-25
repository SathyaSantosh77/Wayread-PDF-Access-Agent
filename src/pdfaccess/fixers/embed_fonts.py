"""Fixer for veraPDF rule 7.21.4.1-1: every font used must be embedded in the file.

Some PDFs only name a font ("Helvetica") and trust the reader's computer to find it. This fixer puts a free font
inside the file instead. It only handles fonts that have an exact free look-alike, meaning the letter widths are
identical, so nothing on the page moves:

    Helvetica, Arial          -> Liberation Sans
    Times, Times New Roman    -> Liberation Serif
    Courier, Courier New      -> Liberation Mono

Fonts with no exact look-alike (Verdana, Arial Black, Garamond, Univers...) get the closest DejaVu font instead
(DejaVu Sans, or DejaVu Serif for serif faces; Liberation Mono for typewriter faces). Their letters are a little wider or
narrower, so the width list is rewritten to match the new font and letter spacing shifts slightly. Replacements are not
listed in the developer log. ZapfDingbats (check boxes in forms) and Symbol get the free URW fonts D050000L and
StandardSymbolsPS, which have the same glyph names and widths, so they are embedded whole and nothing moves. Other
symbol fonts (Wingdings...) and CID fonts are left alone and listed, because a text font cannot stand in for them.

For each font the fixer: works out which character each code stands for (the same lookup the Unicode fixer uses),
cuts the free font down to just those characters, embeds it, writes the font description the PDF needs, and makes
sure the width list agrees with the embedded font. The Liberation fonts are licensed under the SIL Open Font
License, the DejaVu fonts under the Bitstream Vera licence and the URW fonts under the AGPL with an exception for
embedding in documents; all allow embedding in documents (see the LICENSE files in the fonts folder).
"""
import hashlib
import io
import os
import re

import pikepdf
from fontTools import subset
from fontTools.agl import toUnicode as _agl_to_unicode
from fontTools.encodings.StandardEncoding import StandardEncoding
from fontTools.t1Lib import findEncryptedChunks
from fontTools.ttLib import TTFont

from .unicode_map import _MAC, _WIN, _pdf_encoding, _simple_font_mapping

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")
FAMILIES = {"sans": "LiberationSans", "serif": "LiberationSerif", "mono": "LiberationMono",
            "dvsans": "DejaVuSans", "dvserif": "DejaVuSerif"}
_STYLE_WORDS = re.compile(r"bold|italic|oblique|regular|roman")
_MAKER_WORDS = re.compile(r"ltstd|lt|std|pro|com")             # font makers' labels: "HelveticaLTStd-Roman" is Helvetica
SYMBOL_FONTS = {"ZapfDingbats": "D050000L", "Symbol": "StandardSymbolsPS"}    # same glyph names and widths


def classify(base_font):
    """Return (family, bold, italic) for a font name we have an exact look-alike for, else None."""
    name = str(base_font).lstrip("/")
    if len(name) > 7 and name[6] == "+":                      # drop a subset tag such as "ABCDEF+"
        name = name[7:]
    low = re.sub(r"[\s,_\-]", "", name.lower())
    low = re.sub(r"(psmt|ps|mt)(?=bold|italic|oblique|regular|$)", "", low)
    for prefix, family in (("helvetica", "sans"), ("arial", "sans"), ("timesnewroman", "serif"),
                           ("times", "serif"), ("couriernew", "mono"), ("courier", "mono")):
        if low.startswith(prefix):
            rest = _MAKER_WORDS.sub("", _STYLE_WORDS.sub("", low[len(prefix):]))
            if rest:                                           # "black", "narrow", "condensed"...: not an exact match
                return None
            return family, "bold" in low, ("italic" in low or "oblique" in low)
    return None


def _font_path(family, bold, italic):
    if family.startswith("dv"):                                # DejaVu names its slanted styles Oblique (sans) and Italic (serif)
        slant = "Oblique" if family == "dvsans" else "Italic"
        style = {(False, False): "", (True, False): "-Bold", (False, True): f"-{slant}", (True, True): f"-Bold{slant}"}
        return os.path.join(FONT_DIR, f"{FAMILIES[family]}{style[(bold, italic)]}.ttf")
    style = {(False, False): "Regular", (True, False): "Bold", (False, True): "Italic", (True, True): "BoldItalic"}
    return os.path.join(FONT_DIR, f"{FAMILIES[family]}-{style[(bold, italic)]}.ttf")


def classify_fallback(base_font):
    """For a font with no exact look-alike: pick the closest free family. Returns (family, bold, italic), or None for
    symbol fonts, whose characters a text font cannot stand in for."""
    name = str(base_font).lstrip("/")
    if len(name) > 7 and name[6] == "+":
        name = name[7:]
    low = re.sub(r"[\s,_\-]", "", name.lower())
    if re.search(r"symbol|dingbat|wingding|webding|zapf|ornament|picture|icon", low):
        return None
    bold = bool(re.search(r"bold|black|heavy|demi", low))
    italic = bool(re.search(r"italic|oblique|ital$|slanted", low))
    if re.search(r"mono|courier|consol|typewriter|fixed", low):
        family = "mono"
    elif "sans" not in low and re.search(
            r"garamond|trajan|georgia|palatino|bookman|century|caslon|baskerville|minion|cambria|serif|times|roman|"
            r"didot|bodoni|utopia|charter|sabon|goudy|bembo|plantin|perpetua", low):
        family = "dvserif"
    else:
        family = "dvsans"
    return family, bold, italic


def _is_embedded(font):
    desc = font.get("/FontDescriptor")
    return desc is not None and any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3"))


def _subset_font(path, characters):
    font = TTFont(path)
    options = subset.Options()
    options.layout_features = []
    options.name_IDs = [1, 2, 3, 4, 6]
    options.notdef_outline = True
    options.glyph_names = False
    options.hinting = False
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=sorted({ord(c) for c in characters}))
    subsetter.subset(font)
    out = io.BytesIO()
    font.save(out)
    return out.getvalue()


def _tag(name):
    """Six capital letters that make the subset name unique, as the PDF standard asks."""
    digest = hashlib.md5(name.encode()).digest()
    return "".join(chr(65 + b % 26) for b in digest[:6])


def _glyph_names(font):
    """{code: glyph name} the font's own encoding gives, so we can write a clean /Differences list later."""
    names = {}
    enc = font.get("/Encoding")
    if enc is None or (isinstance(enc, pikepdf.Dictionary) and "/BaseEncoding" not in enc):
        names.update({c: n for c, n in enumerate(StandardEncoding) if n != ".notdef"})
    if isinstance(enc, pikepdf.Dictionary):
        code = 0
        for item in enc.get("/Differences", []):
            if isinstance(item, pikepdf.Name):
                names[code] = str(item)[1:]
                code += 1
            else:
                code = int(item)
    return names


def _plan(font):
    """Work out what to embed for one font. Returns (mapping, base table name, differences) or a reason (str)."""
    mapping = _simple_font_mapping(font)
    if not mapping:
        return "could not work out which characters its codes stand for"
    first, last = 0, 255                                        # cover every code: a document may use codes its width list skips
    base, _ = _pdf_encoding(font)
    base_name = "/MacRomanEncoding" if base is _MAC else "/WinAnsiEncoding"
    table = _MAC if base is _MAC else _WIN
    names = _glyph_names(font)
    diffs = {}
    for code in range(max(first, 0), min(last, 255) + 1):
        text = mapping.get(code)
        if text is None or text.strip("\ue000\uf8ff\ufeff") == "" or text == "":
            diffs[code] = "space"                               # nothing to draw for this code
            mapping[code] = " "
        elif text != table.get(code):
            name = names.get(code)
            if name and _agl_to_unicode(name) == text:
                diffs[code] = name                              # a standard Adobe glyph name
            elif text == " ":
                diffs[code] = "space"
            elif len(text) == 1 and ord(text) < 0x10000:
                diffs[code] = f"uni{ord(text):04X}"             # "uniXXXX" names are standard too
            else:
                return f"code {code} has no standard glyph name"
    return mapping, base_name, diffs


def _fonts(pdf):
    """(key, font) for every font dictionary: the separate objects, plus fonts written straight into the resources of a
    page or drawing block (pdf.objects never sees those). key matches the keys of _used_codes."""
    for obj in pdf.objects:
        if isinstance(obj, pikepdf.Dictionary) and obj.get("/Type") == "/Font":
            yield obj.objgen, obj
    for owner, resources in _resources(pdf):
        for name, font in resources.get("/Font", {}).items():
            if isinstance(font, pikepdf.Dictionary) and not font.is_indirect:
                yield (owner, name), font


def _resources(pdf):
    """(owner objgen, resources) of every page and every drawing block (Form XObject) they use."""
    todo, seen = [(page.obj.objgen, page.obj.get("/Resources", pikepdf.Dictionary())) for page in pdf.pages], set()
    while todo:
        owner, resources = todo.pop()
        yield owner, resources
        for block in resources.get("/XObject", {}).values():
            if block.get("/Subtype") == "/Form" and block.objgen not in seen:
                seen.add(block.objgen)
                todo.append((block.objgen, block.get("/Resources", pikepdf.Dictionary())))


def _used_codes(pdf):
    """{font key: set of codes drawn with it} over every page and drawing block."""
    used = {}
    streams = {page.obj.objgen: page for page in pdf.pages}
    for owner, resources in _resources(pdf):
        fonts, key = resources.get("/Font", {}), None
        try:
            commands = pikepdf.parse_content_stream(streams.get(owner) or pdf.get_object(owner))
        except Exception:
            continue
        for operands, operator in commands:
            op = str(operator)
            if op == "Tf" and operands:
                font = fonts.get(str(operands[0]))
                key = None if font is None else font.objgen if font.is_indirect else (owner, str(operands[0]))
            elif op in ("Tj", "'", '"', "TJ") and key is not None:
                texts = operands[0] if op == "TJ" else operands[-1:]
                for text in texts:
                    if isinstance(text, pikepdf.String):
                        used.setdefault(key, set()).update(bytes(text))
    return used


def _fix_opentype_programs(pdf):
    """A font program stored as a whole OpenType file ("OTTO") but labelled bare CFF (CIDFontType0C or Type1C), as in
    the arXiv side stamp: veraPDF cannot read it under that label and calls the font not embedded. Store the CFF table
    the file holds, which is what the label promises; the glyphs are the same, so nothing on the page changes."""
    fixed = 0
    for _, font in _fonts(pdf):
        if font.get("/Subtype") == "/Type0" and "/DescendantFonts" in font:
            font = font.DescendantFonts[0]
        program = font.get("/FontDescriptor", {}).get("/FontFile3")
        if program is None or str(program.get("/Subtype")) not in ("/CIDFontType0C", "/Type1C"):
            continue
        data = program.read_bytes()
        if data[:4] == b"OTTO":
            program.write(TTFont(io.BytesIO(data)).reader["CFF "])
            fixed += 1
    return fixed


def embed_standard_fonts(path):
    """Embed an exact free look-alike in every font that is only a name. Returns (fonts fixed, notes for the log)."""
    fixed, skipped, plans, made = 0, {}, [], {}
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        fixed += _fix_opentype_programs(pdf)
        used = None
        for key, obj in _fonts(pdf):
            if str(obj.get("/Subtype")) not in ("/Type1", "/MMType1", "/TrueType") or _is_embedded(obj):
                continue
            name = str(obj.get("/BaseFont", "")).lstrip("/")
            if name in SYMBOL_FONTS and str(obj.get("/Subtype")) == "/Type1" and "/Encoding" not in obj:
                _embed_symbol_font(pdf, obj, SYMBOL_FONTS[name], made)
                fixed += 1
                continue
            match = classify(name) or classify_fallback(name)       # an exact look-alike if there is one, else the closest
            if match is None:
                skipped.setdefault(name, "a symbol font, which no text font can stand in for")
                continue
            try:
                plan = _plan(obj)
                if isinstance(plan, str):
                    skipped.setdefault(name, plan)
                    continue
                cmap = TTFont(_font_path(*match)).getBestCmap() if match not in _CMAPS else _CMAPS[match]
                _CMAPS[match] = cmap
                bad = sorted(c for c, t in plan[0].items() if len(t) != 1 or ord(t) not in cmap)
                if bad:
                    used = _used_codes(pdf) if used is None else used
                    drawn = [c for c in bad if c in used.get(key, ())]
                    if drawn:
                        skipped.setdefault(name, f"the replacement font lacks the characters for codes {drawn[:5]}")
                        continue
                    for code in set(plan[0]) - used.get(key, set()):   # codes the page never draws: nothing to show
                        plan[0][code], plan[2][code] = " ", "space"
                plans.append((obj, match, plan))
            except Exception as error:                          # one odd font must not stop the others
                skipped.setdefault(name, f"error: {error}")
        # Fonts that read their codes the same way (same look-alike, same encoding) share one embedded font program.
        # veraPDF remembers glyph widths per font program, so fonts with different encodings must not share one.
        shared = {}
        for obj, match, (mapping, base_name, diffs) in plans:
            key = (match, base_name, tuple(sorted(diffs.items())), min(mapping), max(mapping))
            if key not in shared:
                shared[key] = _shared_descriptor(pdf, match, set(mapping.values()))
            _apply(pdf, obj, match, mapping, base_name, diffs, shared[key])
            fixed += 1
        if fixed:
            pdf.save(path)
    notes = [f"Font {n} was left as it is: {why}." for n, why in sorted(skipped.items())]
    return fixed, notes


_CMAPS = {}


def _embed_symbol_font(pdf, font, urw, made):
    """Embed the whole URW Type 1 font, keeping the font's own encoding, and write its widths from the .afm file.
    made = {urw name: (descriptor, widths)} already embedded in this file, so each font program is stored once."""
    base = os.path.join(FONT_DIR, "urw", urw)
    if urw not in made:
        data = open(base + ".t1", "rb").read()
        clear, private, trailer = (len(chunk) for _, chunk in findEncryptedChunks(data))
        program = pdf.make_stream(data, Length1=clear, Length2=private, Length3=trailer)
        afm = open(base + ".afm", encoding="latin-1").read()
        bbox = [int(v) for v in re.search(r"FontBBox (.+)", afm).group(1).split()]
        made[urw] = (pdf.make_indirect(pikepdf.Dictionary(
            Type=pikepdf.Name.FontDescriptor, FontName=font.BaseFont, Flags=4, FontBBox=bbox, ItalicAngle=0,
            Ascent=bbox[3], Descent=bbox[1], CapHeight=int(re.search(r"CapHeight (\d+)", afm).group(1)), StemV=50,
            FontFile=program)), {int(c): int(w) for c, w in re.findall(r"^C (\d+) ; WX (\d+)", afm, re.M)})
    descriptor, widths = made[urw]
    first, last = min(widths), max(widths)
    font["/FontDescriptor"] = descriptor
    font["/FirstChar"], font["/LastChar"] = first, last
    font["/Widths"] = pikepdf.Array([widths.get(code, 0) for code in range(first, last + 1)])


def _shared_descriptor(pdf, match, chars):
    family, bold, italic = match
    source = TTFont(_font_path(*match))
    scale = 1000.0 / source["head"].unitsPerEm
    head, hhea, os2, post = source["head"], source["hhea"], source["OS/2"], source["post"]
    program = _subset_font(_font_path(*match), "".join(chars))
    style = ("Bold" if bold else "") + ("Italic" if italic else "") or "Regular"
    name = f"{_tag(FAMILIES[family] + style)}+{FAMILIES[family]}-{style}"
    flags = 32 | (2 if family in ("serif", "dvserif") else 0) | (1 if family == "mono" else 0) | (64 if italic else 0) \
        | (262144 if bold else 0)
    return pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name("/" + name), Flags=flags,
        FontBBox=pikepdf.Array([round(head.xMin * scale), round(head.yMin * scale),
                                round(head.xMax * scale), round(head.yMax * scale)]),
        ItalicAngle=float(post.italicAngle), Ascent=round(hhea.ascent * scale), Descent=round(hhea.descent * scale),
        CapHeight=round(getattr(os2, "sCapHeight", 0) * scale) or 700, StemV=120 if bold else 80,
        FontFile2=pdf.make_stream(program, Length1=len(program))))


def _apply(pdf, font, match, mapping, base_name, diffs, descriptor):
    source = TTFont(_font_path(*match))
    cmap, hmtx = source.getBestCmap(), source["hmtx"]
    scale = 1000.0 / source["head"].unitsPerEm
    first, last = min(mapping), max(mapping)
    original = {}
    if "/Widths" in font and "/FirstChar" in font:
        start = int(font["/FirstChar"])
        original = {start + i: float(w) for i, w in enumerate(font["/Widths"])}
    widths = []
    for code in range(first, last + 1):
        text = mapping.get(code)
        widths.append(round(hmtx[cmap[ord(text)]][0] * scale) if text else round(original.get(code, 0)))
    encoding = pikepdf.Dictionary(Type=pikepdf.Name.Encoding, BaseEncoding=pikepdf.Name(base_name))
    if diffs:
        items = []
        previous = None
        for code in sorted(diffs):
            if previous is None or code != previous + 1:
                items.append(code)
            items.append(pikepdf.Name("/" + diffs[code]))
            previous = code
        encoding["/Differences"] = pikepdf.Array(items)
    font["/Encoding"] = encoding
    font["/Subtype"] = pikepdf.Name.TrueType
    font["/BaseFont"] = descriptor["/FontName"]
    font["/FontDescriptor"] = pdf.make_indirect(pikepdf.Dictionary({k: v for k, v in descriptor.items()}))
    font["/FirstChar"] = first
    font["/LastChar"] = last
    font["/Widths"] = pikepdf.Array(widths)
