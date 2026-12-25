"""Tests for the glyph-width fixer. A tiny Type 1 font is built here, so no sample file is needed."""
import re

import pikepdf
from fontTools.misc.eexec import decrypt, encrypt
from fontTools.misc.psCharStrings import T1CharString

from pdfaccess.fixers.glyph_widths import fix_glyph_widths

CLEAR = (b"%!PS-AdobeFont-1.0: Tiny\n/FontName /Tiny def\n/Encoding 256 array\n"
         b"0 1 255 {1 index exch /.notdef put} for\ndup 65 /A put\nreadonly def\n"
         b"/FontMatrix [0.00100 0 0 0.00100 0 0] readonly def\ncurrentdict end\ncurrentfile eexec\n")


def _glyph(width):
    glyph = T1CharString(program=[0, width, "hsbw", "endchar"])
    glyph.compile()
    return encrypt(b"\0\0\0\0" + glyph.bytecode, 4330)[0]


def _pdf(tmp_path, widths):
    """One font program shared by one font dictionary per entry of widths (the width each gives code 65)."""
    a = _glyph(500)
    private = (b"\0\0\0\0dup /Private 2 dict dup begin /lenIV 4 def /CharStrings 1 dict dup begin\n"
               b"/A %d RD " % len(a) + a + b" ND\nend end\nmark currentfile closefile\n")
    body = encrypt(private, 55665)[0]
    pdf = pikepdf.new()
    page = pdf.add_blank_page()
    program = pdf.make_stream(CLEAR + body, Length1=len(CLEAR), Length2=len(body), Length3=0)
    descriptor = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontFile=program))
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary({f"/F{i}": pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Tiny, FirstChar=65, LastChar=65,
        Widths=[w], FontDescriptor=descriptor)) for i, w in enumerate(widths)}))
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def _program_width(path):
    with pikepdf.open(path) as pdf:
        stream = pdf.pages[0].Resources.Font.F0.FontDescriptor.FontFile
        data, first = stream.read_bytes(), int(stream.Length1)
        private = decrypt(data[first:first + int(stream.Length2)], 55665)[0]
        match = re.search(rb"/A (\d+) RD ", private)
        glyph = T1CharString(decrypt(private[match.end():match.end() + int(match.group(1))], 4330)[0][4:])
        glyph.decompile()
        return glyph.program[1]


def test_the_font_program_gets_the_width_the_page_uses(tmp_path):
    path = _pdf(tmp_path, [600])
    assert fix_glyph_widths(path) == 1
    assert _program_width(path) == 600
    assert fix_glyph_widths(path) == 0                         # nothing left to do


def test_a_glyph_two_fonts_want_at_different_widths_is_left_alone(tmp_path):
    path = _pdf(tmp_path, [600, 700])
    assert fix_glyph_widths(path) == 0
    assert _program_width(path) == 500
