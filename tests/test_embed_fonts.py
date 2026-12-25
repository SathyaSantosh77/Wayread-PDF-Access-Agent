"""Tests for the font-embedding fixer. The PDFs are built here, so no sample file is needed."""
import contextlib
import io

import pikepdf
from fontTools.ttLib import TTFont

from pdfaccess.fixers.embed_fonts import classify, classify_fallback, embed_standard_fonts


def _pdf(path, *fonts):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    made = []
    for base_font, extra in fonts:
        d = dict(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name("/" + base_font))
        d.update(extra)
        made.append(pdf.make_indirect(pikepdf.Dictionary(**d)))
    pdf.Root.Keep = pikepdf.Array(made)
    pdf.save(path)


@contextlib.contextmanager
def _fonts(path):
    with pikepdf.open(path) as pdf:
        yield [f for f in pdf.Root.Keep]


def test_names_we_have_an_exact_look_alike_for():
    assert classify("/Helvetica") == ("sans", False, False)
    assert classify("/Arial-BoldMT") == ("sans", True, False)
    assert classify("/ABCDEF+TimesNewRomanPS-BoldItalicMT") == ("serif", True, True)
    assert classify("/Courier-Oblique") == ("mono", False, True)
    assert classify("/Times-Roman") == ("serif", False, False)


def test_names_that_are_not_exact_matches_are_refused():
    for name in ("/Arial-Black", "/ArialNarrow", "/Verdana", "/CGTimes,BoldItalic", "/ZapfDingbats", "/Symbol"):  # exact only
        assert classify(name) is None


def test_standard_font_gets_embedded_and_keeps_its_widths_consistent(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf(path, ("Helvetica", {}))
    fixed, notes = embed_standard_fonts(path)
    assert fixed == 1 and notes == []
    with _fonts(path) as fonts:
        font = fonts[0]
        assert font.Subtype == "/TrueType" and "LiberationSans" in str(font.BaseFont)
        program = TTFont(io.BytesIO(font.FontDescriptor.FontFile2.read_bytes()))
        cmap = program.getBestCmap()
        assert ord("A") in cmap
        width_of_a = font.Widths[ord("A") - int(font.FirstChar)]
        assert abs(float(width_of_a) - program["hmtx"][cmap[ord("A")]][0] * 1000 / program["head"].unitsPerEm) < 1


def test_font_with_no_exact_match_gets_the_closest_free_font(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf(path, ("Verdana-Bold", {}))
    fixed, notes = embed_standard_fonts(path)
    assert fixed == 1 and notes == []                          # replacements are not written to the developer log
    with _fonts(path) as fonts:
        assert "DejaVuSans-Bold" in str(fonts[0].BaseFont)


def test_symbol_font_is_left_alone_and_reported(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf(path, ("Wingdings", {}))
    fixed, notes = embed_standard_fonts(path)
    assert fixed == 0 and len(notes) == 1 and "Wingdings" in notes[0]
    with _fonts(path) as fonts:
        assert "/FontDescriptor" not in fonts[0]


def test_zapfdingbats_and_symbol_get_the_urw_fonts_with_the_same_widths(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf(path, ("ZapfDingbats", {}), ("Symbol", {}), ("ZapfDingbats", {}))
    assert embed_standard_fonts(path) == (3, [])
    with _fonts(path) as (dingbats, symbol, again):
        program = dingbats.FontDescriptor.FontFile
        assert program.read_bytes().startswith(b"%!PS-AdobeFont-1.0: D050000L") and int(program.Length2) > 0
        assert dingbats.Widths[ord("4") - int(dingbats.FirstChar)] == 846      # a20, the check mark: Adobe's width
        assert symbol.Widths[ord("p") - int(symbol.FirstChar)] == 549          # pi
        assert "/Encoding" not in dingbats                                     # the font's own encoding is kept
        assert again.FontDescriptor.objgen == dingbats.FontDescriptor.objgen   # stored once per file
    assert embed_standard_fonts(path) == (0, [])


def test_fallback_picks_family_and_style_from_the_name():
    assert classify_fallback("/Verdana-Italic") == ("dvsans", False, True)
    assert classify_fallback("/Arial-Black") == ("dvsans", True, False)
    assert classify_fallback("/AGaramond-Italic") == ("dvserif", False, True)
    assert classify_fallback("/Trajan-Bold") == ("dvserif", True, False)
    assert classify_fallback("/LucidaConsole") == ("mono", False, False)
    assert classify_fallback("/Symbol") is None and classify_fallback("/Wingdings-Regular") is None


def test_already_embedded_font_is_not_touched(tmp_path):
    path = str(tmp_path / "f.pdf")
    pdf = pikepdf.new()
    pdf.add_blank_page()
    desc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontFile2=pdf.make_stream(b"x")))
    pdf.Root.Keep = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.TrueType, BaseFont=pikepdf.Name.Arial, FontDescriptor=desc))])
    pdf.save(path)
    assert embed_standard_fonts(path)[0] == 0


def test_second_run_finds_nothing_to_do(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf(path, ("Times-Roman", {}))
    assert embed_standard_fonts(path)[0] == 1
    assert embed_standard_fonts(path)[0] == 0


def test_fonts_with_the_same_look_and_encoding_share_one_font_program(tmp_path):
    path = str(tmp_path / "f.pdf")
    _pdf(path, ("Helvetica", {}), ("Arial", {}))
    assert embed_standard_fonts(path)[0] == 2
    with _fonts(path) as fonts:
        a, b = fonts
        assert a.FontDescriptor.FontFile2.objgen == b.FontDescriptor.FontFile2.objgen
