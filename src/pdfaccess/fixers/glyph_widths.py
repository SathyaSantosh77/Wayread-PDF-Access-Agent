"""Fixer for veraPDF rule 7.21.5-1: a glyph's width in the font dictionary and in the embedded font program differ.

Viewers place text with the font dictionary's /Widths (or /MissingWidth for codes outside it), so that is what the
reader sees today. We leave those alone and write the same width into the embedded font program instead, so the page
looks exactly the same and the two now agree. Only embedded Type 1 fonts (FontFile) are done: their glyphs start
with "sbx wx hsbw", and we change wx. Other font types are left as they are.
"""
import re

import pikepdf
from fontTools.encodings.StandardEncoding import StandardEncoding
from fontTools.misc.eexec import decrypt, encrypt
from fontTools.misc.psCharStrings import T1CharString


def _dictionary_width(font, code):
    first = int(font.get("/FirstChar", 0))
    widths = font.get("/Widths", [])
    if first <= code < first + len(widths):
        return float(widths[code - first])
    return float(font.FontDescriptor.get("/MissingWidth", 0))


def _code_names(font, clear):
    """{code: glyph name}: the font program's own encoding, changed by the dictionary's /Differences."""
    if b"/Encoding StandardEncoding" in clear:
        names = {c: n for c, n in enumerate(StandardEncoding) if n != ".notdef"}
    else:
        names = {int(c): n.decode() for c, n in re.findall(rb"dup (\d+) ?/([^\s/]+) put", clear)}
    encoding = font.get("/Encoding")
    if isinstance(encoding, pikepdf.Dictionary):
        code = 0
        for item in encoding.get("/Differences", []):
            if isinstance(item, pikepdf.Name):
                names[code] = str(item)[1:]
                code += 1
            else:
                code = int(item)
    return names


def _fix_font(fonts):
    """Write the dictionary widths into the font program the fonts share. Returns how many glyphs changed."""
    stream = fonts[0].FontDescriptor.FontFile
    data, first, second = stream.read_bytes(), int(stream.Length1), int(stream.Length2)
    clear = data[:first]
    matrix = re.search(rb"/FontMatrix\s*[\[{]([^\]}]*)[\]}]", clear)
    if not matrix or [float(v) for v in matrix.group(1).split()] != [0.001, 0, 0, 0.001, 0, 0]:
        return 0                                                  # widths would need scaling: leave it
    private, _ = decrypt(data[first:first + second], 55665)
    wanted = {}
    for font in fonts:
        for code, name in _code_names(font, clear).items():
            wanted.setdefault(name, set()).add(_dictionary_width(font, code))
    changed = 0
    for match in reversed(list(re.finditer(rb"/([^\s/]+) (\d+) (RD|-\|) ", private))):
        widths = wanted.get(match.group(1).decode())
        if not widths or len(widths) != 1:                       # unused, or two widths asked for the same glyph
            continue
        start = match.end()
        plain, _ = decrypt(private[start:start + int(match.group(2))], 4330)
        glyph = T1CharString(plain[4:])
        glyph.decompile()
        width = round(widths.pop())
        if len(glyph.program) < 3 or glyph.program[2] != "hsbw" or abs(glyph.program[1] - width) <= 1:
            continue
        glyph.program[1] = width
        glyph.compile()
        code, _ = encrypt(plain[:4] + glyph.bytecode, 4330)
        private = (private[:match.start()] + b"/%s %d %s " % (match.group(1), len(code), match.group(3)) + code
                   + private[start + int(match.group(2)):])
        changed += 1
    if changed:
        body, _ = encrypt(private, 55665)
        stream.write(clear + body + data[first + second:])
        stream.Length1, stream.Length2 = first, len(body)
    return changed


def fix_glyph_widths(path):
    """Make embedded Type 1 font programs agree with the font dictionaries' widths. Returns how many glyphs."""
    programs = {}                                                 # font program -> the font dictionaries using it
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for obj in pdf.objects:
            if (isinstance(obj, pikepdf.Dictionary) and obj.get("/Type") == "/Font" and obj.get("/Subtype") == "/Type1"
                    and "/FontFile" in obj.get("/FontDescriptor", {})):
                programs.setdefault(obj.FontDescriptor.FontFile.objgen, []).append(obj)
        changed = sum(_fix_font(fonts) for fonts in programs.values())
        if changed:
            pdf.save(path)
    return changed
