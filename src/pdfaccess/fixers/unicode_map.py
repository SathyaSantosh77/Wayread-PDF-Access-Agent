"""Fixer for veraPDF rule 7.21.7-1: every glyph must map to a Unicode character.

A screen reader needs to know which character each glyph stands for. A font can say so in a /ToUnicode map. Many
PDFs leave it out. This fixer adds one, working out the characters from the best source each font offers, in order:

  1. The font's encoding in the PDF (WinAnsi, MacRoman, Standard, plus any /Differences glyph names). Glyph names
     are turned into characters with the Adobe Glyph List. This needs no font file, so it also covers fonts that
     are not embedded.
  2. The font's built-in encoding, read from the embedded font file (Type 1 or CFF), for fonts with no encoding.
  3. The embedded font's own tables: TrueType cmap and glyph names. This also covers Identity-H fonts, where the
     character code is a glyph number.
  4. For a "Symbol" font with neither (Word embeds it so), the Windows Symbol font, but only for glyphs whose
     outline is exactly the same as that font's glyph with the same number.

Separately, a map that covers codes with one range wider than the PDF rules allow (OCR text layers write
<0000> <FFFF>) is split into ranges a reader can follow.

If none of these gives an answer for a code, that code is left out. We never invent a character, because a made-up
map would pass the validator while the screen reader reads rubbish. Fonts with no usable source stay as they were.
"""
import io
import os
import re
from fontTools.agl import toUnicode as _agl_to_unicode
from fontTools.encodings.StandardEncoding import StandardEncoding
from fontTools.ttLib import TTFont

from fontTools.pens.recordingPen import RecordingPen

import pikepdf

from pypdf._codecs import _symbol_encoding

from .tex_names import BLANK_NAMES, BRACES, CMEX_LAYOUT, CMSY_LAYOUT, PI_NAMES, TEX_NAMES

INVALID = {"", "\x00", "\ufeff", "\ufffe"}               # values the rule rejects outright
BAD = INVALID | {"\ufffd"}                                   # and the "unknown character" mark, which we replace when we can


# ---------------------------------------------------------------- glyph names and encodings

_SIZE_SUFFIX = re.compile(r"(.+?)(bigg|Bigg|big|Big|A)$")      # "A": txfonts' alternate bracket pieces


def _name_to_text(name):
    """Glyph name -> characters, or '' when the name carries no meaning (".notdef", "g12", "cid5", "C12"...)."""
    if not name or name.startswith("."):
        return ""
    if "." in name:                                             # "summationtext.1" is a variant of "summationtext"
        return _name_to_text(name.split(".")[0])
    if re.fullmatch(r"(g|gid|glyph|cid|index|G|C)\d+", name):
        return ""
    if name in BLANK_NAMES:
        return " "
    if name in TEX_NAMES:
        return TEX_NAMES[name]
    if name in PI_NAMES:
        return PI_NAMES[name]
    text = _agl_to_unicode(name)
    if text in BAD:
        match = _SIZE_SUFFIX.fullmatch(name)                    # a bracket in a bigger size is still that bracket
        if match:
            return _name_to_text(match.group(1))
        return ""
    return text


def _table_from_codec(codec):
    table = {}
    for code in range(256):
        try:
            text = bytes([code]).decode(codec)
        except UnicodeDecodeError:
            continue
        if text.strip("\x00") and ord(text[0]) >= 0x20 and not 0x7F <= ord(text[0]) < 0xA0:
            table[code] = text
    return table


_WIN = _table_from_codec("cp1252")
_MAC = _table_from_codec("mac_roman")
_STD = {c: _name_to_text(n) for c, n in enumerate(StandardEncoding) if _name_to_text(n)}
_NAMED = {"/WinAnsiEncoding": _WIN, "/MacRomanEncoding": _MAC, "/StandardEncoding": _STD}


def _pdf_encoding(font):
    """(base table or None, {code: text} from /Differences). base is None when the PDF names no base encoding."""
    enc = font.get("/Encoding")
    if enc is None:
        return None, {}
    if isinstance(enc, pikepdf.Name):
        return _NAMED.get(str(enc)), {}
    base = _NAMED.get(str(enc.get("/BaseEncoding", "")))
    diffs, code = {}, 0
    for item in enc.get("/Differences", []):
        if isinstance(item, pikepdf.Name):
            diffs[code] = _name_to_text(str(item)[1:])       # a name with no meaning (".notdef", "g12") blanks the code
            code += 1
        else:
            code = int(item)
    return base, diffs


# ---------------------------------------------------------------- reading the embedded font program

def _font_file(descriptor):
    """(kind, bytes) of the embedded font program, or (None, None)."""
    if descriptor is None:
        return None, None
    for key, kind in (("/FontFile2", "truetype"), ("/FontFile3", "cff"), ("/FontFile", "type1")):
        if key in descriptor:
            try:
                return kind, bytes(descriptor[key].read_bytes())
            except Exception:
                return None, None
    return None, None


def _builtin_encoding(kind, data):
    """{code: text} from the encoding stored inside a Type 1 or CFF font file."""
    return {c: t for c, t in ((c, _name_to_text(n)) for c, n in _builtin_names(kind, data).items()) if t}


def _builtin_names(kind, data):
    """{code: glyph name} from the encoding stored inside a Type 1 or CFF font file."""
    names = {}
    try:
        if kind == "cff":
            from fontTools.cffLib import CFFFontSet
            cff = CFFFontSet()
            cff.decompile(io.BytesIO(data), None)
            top = cff[cff.fontNames[0]]
            enc = getattr(top, "Encoding", None)
            if isinstance(enc, str):
                enc = StandardEncoding if enc == "StandardEncoding" else None
            if isinstance(enc, (list, tuple)):
                names = {c: n for c, n in enumerate(enc) if n and n != ".notdef"}
            elif isinstance(enc, dict):
                names = dict(enc)
        elif kind == "type1":
            # A Type 1 font program starts with readable PostScript, then an encrypted part. The encoding is in the
            # readable part: either "/Encoding StandardEncoding def" or lines like "dup 12 /vextendsingle put".
            # (PDF-embedded Type 1 fonts often lack the trailer fontTools wants, so we read the text ourselves.)
            end = data.find(b"eexec")
            head = data[:end] if end > 0 else data[:30000]
            if re.search(rb"/Encoding\s+StandardEncoding\s+def", head):
                names = {c: n for c, n in enumerate(StandardEncoding) if n != ".notdef"}
            else:
                for m in re.finditer(rb"dup\s+(\d+)\s*/(\S+)\s+put", head):
                    names[int(m.group(1))] = m.group(2).decode("latin-1")
    except Exception:
        return {}
    return names


def _glyph_names(font):
    """{code: glyph name} of a simple font: the font file's own encoding, changed by the PDF's /Differences."""
    names = _builtin_names(*_font_file(font.get("/FontDescriptor")))
    enc, code = font.get("/Encoding"), 0
    if isinstance(enc, pikepdf.Dictionary):
        for item in enc.get("/Differences", []):
            if isinstance(item, pikepdf.Name):
                names[code] = str(item)[1:]
                code += 1
            else:
                code = int(item)
    return names


def _brace_characters(pdf, font, pieces):
    """{code: brace} for the pieces of horizontal braces ({code: piece name}). The pages are read to see which kind
    of brace each piece is drawn in; a piece drawn in both kinds gets nothing."""
    kinds = {}
    for page in pdf.pages:
        names = {str(k) for k, v in page.get("/Resources", {}).get("/Font", {}).items() if v.objgen == font.objgen}
        if not names:
            continue
        drawn, current = [], None
        for operands, op in pikepdf.parse_content_stream(page):
            if str(op) == "Tf":
                current = str(operands[0])
            elif str(op) in ("Tj", "TJ", "'", '"') and current in names:
                for item in (operands[0] if str(op) == "TJ" else operands[-1:]):
                    if isinstance(item, pikepdf.String):
                        drawn += [pieces[b] for b in bytes(item) if b in pieces]
        i = 0
        while i + 4 <= len(drawn):
            brace = BRACES.get(tuple(drawn[i:i + 4]))
            if brace:
                for name in drawn[i:i + 4]:
                    kinds.setdefault(name, set()).add(brace)
            i += 4 if brace else 1
    return {code: next(iter(kinds[name])) for code, name in pieces.items() if len(kinds.get(name, ())) == 1}


def _outline(charstrings, name):
    pen = RecordingPen()
    charstrings[name].draw(pen)
    return repr(pen.value)


def _cff_top(data):
    from fontTools.cffLib import CFFFontSet
    cff = CFFFontSet()
    cff.decompile(io.BytesIO(data), None)
    return cff[cff.fontNames[0]]


def _cid_by_sibling(pdf, font):
    """Mapping for a CID font whose glyphs are only numbered, when the same font is also embedded in the document as
    a simple font with meaningful glyph names: a glyph with exactly the same outline is the same character."""
    cid = font["/DescendantFonts"][0]
    kind, data = _font_file(cid.get("/FontDescriptor"))
    if kind != "cff":
        return None
    base = re.sub(r"^/?([A-Z]{6}\+)?", "", str(cid.get("/BaseFont", "")))
    known = {}
    for other in pdf.objects:
        if not isinstance(other, pikepdf.Dictionary) or other.get("/Type") != "/Font" or \
                str(other.get("/Subtype")) != "/Type1" or re.sub(r"^/?([A-Z]{6}\+)?", "", str(other.get("/BaseFont"))) != base:
            continue
        other_kind, other_data = _font_file(other.get("/FontDescriptor"))
        if other_kind != "cff":
            continue
        glyphs = _cff_top(other_data).CharStrings
        for name in glyphs.keys():                              # its glyph names say what each glyph is
            if _name_to_text(name):
                known[_outline(glyphs, name)] = _name_to_text(name)
    if not known:
        return None
    top = _cff_top(data)
    mapping = {}
    for gid, name in enumerate(top.charset):
        code = int(name[3:]) if re.fullmatch(r"cid\d+", name) else gid
        text = known.get(_outline(top.CharStrings, name))
        if gid and text:
            mapping[code] = text
    return mapping, 2


def _truetype(data):
    try:
        return TTFont(io.BytesIO(data), lazy=True)
    except Exception:
        return None


def _tt_cmap_tables(tt):
    out = {}
    try:
        for t in tt["cmap"].tables:
            out[(t.platformID, t.platEncID)] = t.cmap
    except Exception:
        pass
    return out


def _tt_gid_to_text(tt):
    """{glyph id: text} for a TrueType/OpenType font: Unicode cmap first, then glyph names, then Mac cmap."""
    result = {}
    try:
        order = tt.getGlyphOrder()
    except Exception:
        return result
    index = {name: gid for gid, name in enumerate(order)}
    tables = _tt_cmap_tables(tt)
    for key in ((3, 10), (3, 1), (0, 4), (0, 3), (0, 2), (0, 1), (0, 0)):   # real Unicode tables
        for uni, name in sorted(tables.get(key, {}).items(), reverse=True):  # smaller code points win ties
            gid = index.get(name)
            if gid is not None and not (0xE000 <= uni <= 0xF8FF) and uni >= 0x20:
                result[gid] = chr(uni)
    for code, name in tables.get((1, 0), {}).items():                      # Mac Roman table
        gid = index.get(name)
        if gid is not None and gid not in result:
            text = _MAC.get(code)
            if text:
                result[gid] = text
    for gid, name in enumerate(order):                                      # glyph names from the 'post' table
        if gid not in result:
            text = _name_to_text(name)
            if text:
                result[gid] = text
    return result


def _tt_simple_codes(tt, symbolic_ok=True):
    """{code: text} for a simple TrueType font with no usable PDF encoding."""
    gid_text = _tt_gid_to_text(tt)
    index = {n: g for g, n in enumerate(tt.getGlyphOrder())}
    tables = _tt_cmap_tables(tt)
    out = {}
    sym = tables.get((3, 0), {})
    for code in range(256):
        name = sym.get(0xF000 + code) or sym.get(code) or tables.get((1, 0), {}).get(code)
        gid = index.get(name) if name else None
        if gid is not None and gid in gid_text:
            out[code] = gid_text[gid]
    return out


# ---------------------------------------------------------------- building the /ToUnicode map

def _hex16(text):
    return text.encode("utf-16-be").hex().upper()


def _cmap_bytes(mapping, code_bytes):
    width = code_bytes * 2
    lines = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
             "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
             "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
             "1 begincodespacerange", f"<{'0' * width}> <{'F' * width}>", "endcodespacerange"]
    items = sorted(mapping.items())
    for start in range(0, len(items), 100):
        chunk = items[start:start + 100]
        lines.append(f"{len(chunk)} beginbfchar")
        lines += [f"<{code:0{width}X}> <{_hex16(text)}>" for code, text in chunk]
        lines.append("endbfchar")
    lines += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
    return ("\n".join(lines) + "\n").encode("ascii")


def _simple_font_mapping(font):
    subtype = str(font.get("/Subtype"))
    descriptor = font.get("/FontDescriptor")
    kind, data = _font_file(descriptor)
    base, diffs = _pdf_encoding(font)
    mapping = {}
    if base is not None:
        mapping.update(base)
    mapping.update(diffs)
    first = int(font.get("/FirstChar", 0))
    last = int(font.get("/LastChar", 255))
    wanted = range(max(first, 0), min(last, 255) + 1)
    if base is None and data:                                   # no named base encoding: use what the font file says
        if kind in ("cff", "type1"):
            builtin = _builtin_encoding(kind, data)
            for code, text in builtin.items():
                mapping.setdefault(code, text)
        elif kind == "truetype":
            tt = _truetype(data)
            if tt is not None:
                for code, text in _tt_simple_codes(tt).items():
                    mapping.setdefault(code, text)
    if base is None and not data and subtype != "/TrueType":
        for code, text in _STD.items():                         # unembedded Type 1 with no encoding: Standard
            mapping.setdefault(code, text)
    if kind == "truetype" and data and base is not None:         # fill gaps from the font's own tables
        tt = _truetype(data)
        if tt is not None:
            for code, text in _tt_simple_codes(tt).items():
                mapping.setdefault(code, text)
    mapping = {c: t for c, t in mapping.items() if c in wanted}
    name = str(font.get("/BaseFont", "")).lower()
    for pattern, layout in ((r"cmex|math(s)?_?extension", CMEX_LAYOUT), (r"cmsy|math(s)?_?symbols", CMSY_LAYOUT)):
        if re.search(pattern, name):
            for code, glyph in layout.items():                  # a TeX math font: use its standard layout
                if code not in mapping or mapping[code] in BAD:
                    mapping[code] = _name_to_text(glyph)       # also below /FirstChar: some producers draw code 0
    return {c: t for c, t in mapping.items() if t not in BAD}


def _cid_font_mapping(font):
    """Mapping for a Type0 font whose codes are glyph ids/CIDs (Identity-H/V). Returns ({code: text}, 2) or None."""
    enc = font.get("/Encoding")
    if not isinstance(enc, pikepdf.Name) or str(enc) not in ("/Identity-H", "/Identity-V"):
        return None
    descendants = font.get("/DescendantFonts")
    if not descendants or len(descendants) == 0:
        return None
    cid = descendants[0]
    kind, data = _font_file(cid.get("/FontDescriptor"))
    if not data:
        return None
    gid_text = {}
    if kind == "truetype" or (kind == "cff" and data[:4] in (b"OTTO", b"\x00\x01\x00\x00", b"true")):
        tt = _truetype(data)
        if tt is not None:
            gid_text = _tt_gid_to_text(tt)
    elif kind == "cff":
        try:
            from fontTools.cffLib import CFFFontSet
            cff = CFFFontSet()
            cff.decompile(io.BytesIO(data), None)
            top = cff[cff.fontNames[0]]
            if hasattr(top, "ROS"):                             # CID-keyed: glyph names carry no meaning
                return None
            gid_text = {g: _name_to_text(n) for g, n in enumerate(top.charset)}
        except Exception:
            return None
    if not gid_text and kind == "truetype" and str(cid.get("/BaseFont", "")).endswith("Symbol"):
        gid_text = _symbol_by_outline(data)
    if not gid_text:
        return None
    c2g = cid.get("/CIDToGIDMap")
    mapping = {}
    if isinstance(c2g, pikepdf.Stream):
        raw = bytes(c2g.read_bytes())
        for code in range(len(raw) // 2):
            gid = (raw[2 * code] << 8) | raw[2 * code + 1]
            if gid_text.get(gid):
                mapping[code] = gid_text[gid]
    else:
        mapping = {g: t for g, t in gid_text.items() if t}
    return {c: t for c, t in mapping.items() if t not in BAD}, 2


def _symbol_by_outline(data):
    """{glyph id: text} for an embedded Symbol font with no cmap and no glyph names. Word subsets the Windows Symbol
    font keeping its glyph numbers, so a glyph whose outline is exactly the Windows font's glyph with the same number
    is that glyph. Its code in the Windows font gives the character by the Adobe Symbol encoding."""
    path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "symbol.ttf")
    sub, ref = _truetype(data), (_truetype(open(path, "rb").read()) if os.path.exists(path) else None)
    if sub is None or ref is None:
        return {}
    out = {}
    try:
        names, ref_names = sub.getGlyphOrder(), ref.getGlyphOrder()
        codes = {name: code for code, name in _tt_cmap_tables(ref).get((3, 0), {}).items()}
        for gid in range(1, min(len(names), len(ref_names))):
            a, b = sub["glyf"][names[gid]], ref["glyf"][ref_names[gid]]
            code = codes.get(ref_names[gid], 0) & 0xFF
            if a.numberOfContours and code >= 0x20 and _symbol_encoding[code] and \
                    a.getCoordinates(sub["glyf"])[0] == b.getCoordinates(ref["glyf"])[0]:
                out[gid] = _symbol_encoding[code]
    except Exception:
        return {}
    return out


def _split_wide_ranges(stream):
    """Fixed map bytes when a bfrange covers codes that differ in more than the last byte (the PDF rules forbid it,
    and readers then get the high codes wrong), else None. The range is split into one range per last-byte block;
    pieces that would map to half of a surrogate pair, which is not a character, are dropped."""
    text = bytes(stream.read_bytes()).decode("latin-1")
    blocks = " ".join(re.findall(r"beginbfrange(.*?)endbfrange", text, re.S))
    if re.search(r"\[", blocks):
        return None                                             # ranges with a list of characters: leave alone
    entries = re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]{4})>", blocks)
    if not any(len(lo) > 2 and lo[:-2] != hi[:-2] for lo, hi, _ in entries):
        return None
    width, ranges = len(entries[0][0]), []
    for lo, hi, dst in entries:
        start, end, value = int(lo, 16), int(hi, 16), int(dst, 16)
        while start <= end:
            stop = min(end, start | 0xFF, start + 0xFF - (value & 0xFF))
            if not 0xD800 <= value <= 0xDFFF:
                ranges.append(f"<{start:0{width}X}> <{stop:0{width}X}> <{value:04X}>")
            value += stop - start + 1
            start = stop + 1
    blocks = "".join(f"{len(ranges[i:i + 100])} beginbfrange\n" + "\n".join(ranges[i:i + 100]) + "\nendbfrange\n"
                     for i in range(0, len(ranges), 100))
    text = re.sub(r"\d+\s+beginbfrange.*?endbfrange\s*", "", text, flags=re.S)
    return text.replace("endcmap", blocks + "endcmap", 1).encode("latin-1")


def _read_existing_map(stream):
    """Read the bfchar and bfrange entries of an existing /ToUnicode map: ({code: text}, code length in bytes)."""
    try:
        text = bytes(stream.read_bytes()).decode("latin-1")
    except Exception:
        return None, 1

    def uni(hexstr):
        try:
            return bytes.fromhex(hexstr).decode("utf-16-be")
        except Exception:
            return ""

    mapping, code_len = {}, 0
    for block in re.findall(r"beginbfchar(.*?)endbfchar", text, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            code_len = code_len or len(src) // 2
            mapping[int(src, 16)] = uni(dst)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", text, re.S):
        arrays = r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.*?)\]"
        for lo, hi, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>",
                                      re.sub(arrays, " ", block, flags=re.S)):   # not the codes inside a list
            code_len = code_len or len(lo) // 2
            base = uni(dst)
            if not base:
                continue
            for i, code in enumerate(range(int(lo, 16), min(int(hi, 16), int(lo, 16) + 65535) + 1)):
                mapping[code] = base[:-1] + chr(ord(base[-1]) + i)
        for lo, hi, arr in re.findall(arrays, block, re.S):
            code_len = code_len or len(lo) // 2
            for i, dst in enumerate(re.findall(r"<([0-9A-Fa-f]*)>", arr)):
                mapping[int(lo, 16) + i] = uni(dst)
    return mapping, code_len or 1


def add_missing_unicode_maps(path):
    """Add a /ToUnicode map to every font that lacks one, and fill the gaps in maps that are incomplete, whenever the
    characters can be worked out. Existing entries are never changed. Returns the number of fonts fixed."""
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for obj in pdf.objects:
            if not isinstance(obj, pikepdf.Dictionary) or obj.get("/Type") != "/Font":
                continue
            subtype = str(obj.get("/Subtype"))
            try:
                if "/ToUnicode" in obj:
                    split = _split_wide_ranges(obj["/ToUnicode"])
                    if split:
                        obj["/ToUnicode"] = pdf.make_stream(split)
                        fixed += 1
                        continue
                if subtype in ("/Type1", "/MMType1", "/TrueType"):
                    mapping, code_bytes = _simple_font_mapping(obj), 1
                    pieces = {c: n for c, n in _glyph_names(obj).items() if n.startswith("bracehtip")}
                    if pieces:
                        for code, text in _brace_characters(pdf, obj, pieces).items():
                            mapping.setdefault(code, text)
                elif subtype == "/Type0":
                    result = _cid_font_mapping(obj)
                    if not result or not result[0]:
                        result = _cid_by_sibling(pdf, obj)
                    if result is None:
                        continue
                    mapping, code_bytes = result
                elif subtype == "/Type3":                       # drawn glyphs: only the names the PDF itself gives
                    mapping, code_bytes = {c: t for c, t in _pdf_encoding(obj)[1].items() if t}, 1
                else:
                    continue                                    # anything else: leave alone
                existing = {}
                if "/ToUnicode" in obj:
                    existing, code_bytes = _read_existing_map(obj["/ToUnicode"])
                    if existing is None:
                        continue                                # a map we cannot read: do not touch it
                # An existing entry is replaced only when it is invalid (empty, U+0000, U+FEFF, U+FFFE) or is the
                # replacement character U+FFFD ("unknown") and we know better. Anything else the author wrote stays.
                new = {c: t for c, t in mapping.items()
                       if (existing.get(c, "") in INVALID or existing.get(c) == "\ufffd") and t not in BAD}
                if not new:
                    continue
                merged = {c: t for c, t in existing.items() if t not in INVALID}
                merged.update(new)
                obj["/ToUnicode"] = pdf.make_stream(_cmap_bytes(merged, code_bytes))
            except Exception:
                continue                                        # one odd font must not stop the others
            fixed += 1
        if fixed:
            pdf.save(path)
    return fixed
