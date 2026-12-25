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


def _page_with_font(path, font, drawing):
    """One page whose resources hold `font` as /F1 written straight in (not a separate object), drawing `drawing`."""
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.pages[0].Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(**font)))
    pdf.pages[0].Contents = pdf.make_stream(b"BT /F1 12 Tf 72 700 Td (" + drawing + b") Tj ET")
    pdf.save(path)


def test_a_font_written_straight_into_the_page_is_embedded(tmp_path):
    path = str(tmp_path / "f.pdf")
    _page_with_font(path, dict(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica), b"Hi")
    assert embed_standard_fonts(path) == (1, [])
    with pikepdf.open(path) as pdf:
        assert "LiberationSans" in str(pdf.pages[0].Resources.Font.F1.BaseFont)


def test_a_code_the_look_alike_lacks_only_matters_when_the_page_draws_it(tmp_path):
    ffl = dict(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name("/Times-Roman"),
               Encoding=pikepdf.Dictionary(Differences=[19, pikepdf.Name.ffl]))     # Liberation has no ffl ligature
    unused, drawn = str(tmp_path / "unused.pdf"), str(tmp_path / "drawn.pdf")
    _page_with_font(unused, ffl, b"Hi")
    _page_with_font(drawn, ffl, b"Hi \\023")
    assert embed_standard_fonts(unused) == (1, [])
    assert embed_standard_fonts(drawn) == (0, ["Font Times-Roman was left as it is: the replacement font lacks the "
                                                 "characters for codes [19]."])


def test_an_opentype_file_labelled_bare_cff_gets_its_cff_table(tmp_path):
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.t2CharStringPen import T2CharStringPen
    pen = T2CharStringPen(500, None)
    pen.moveTo((0, 0)), pen.lineTo((500, 0)), pen.lineTo((0, 500)), pen.closePath()
    builder = FontBuilder(1000, isTTF=False)
    builder.setupGlyphOrder([".notdef", "A"])
    builder.setupCharacterMap({65: "A"})
    builder.setupCFF("Stamp", {}, {".notdef": pen.getCharString(), "A": pen.getCharString()}, {})
    for table in ("setupHorizontalMetrics", "setupHorizontalHeader", "setupNameTable", "setupOS2", "setupPost"):
        getattr(builder, table)(*([{".notdef": (500, 0), "A": (500, 0)}] if table == "setupHorizontalMetrics"
                                  else [{"familyName": "Stamp", "styleName": "Regular"}] if table == "setupNameTable" else []))
    otf = io.BytesIO()
    builder.save(otf)
    path = str(tmp_path / "f.pdf")
    pdf = pikepdf.new()
    program = pdf.make_stream(otf.getvalue(), Subtype=pikepdf.Name.CIDFontType0C)
    cid = pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.CIDFontType0, BaseFont=pikepdf.Name.Stamp,
                             FontDescriptor=pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontFile3=program))
    pdf.Root.Keep = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type0,
                                                         DescendantFonts=[cid]))
    pdf.save(path)
    assert embed_standard_fonts(path)[0] == 1
    with pikepdf.open(path) as pdf:
        data = pdf.Root.Keep.DescendantFonts[0].FontDescriptor.FontFile3.read_bytes()
    assert data == TTFont(io.BytesIO(otf.getvalue())).reader["CFF "]                      # the bare CFF, same glyphs


def test_a_font_makers_label_does_not_hide_the_family():
    assert classify("/HelveticaLTStd-Roman") == ("sans", False, False)
    assert classify("/HelveticaLTStd-Bold") == ("sans", True, False)
    assert classify("/TimesLTPro-Italic") == ("serif", False, True)
    assert classify("/HelveticaNeueLTStd-Roman") is None              # a different design stays a fallback
