"""Tests for the Unicode-map fixer. The PDFs are built here, so no sample file is needed."""
import pikepdf

from pdfaccess.fixers.unicode_map import add_missing_unicode_maps, _read_existing_map


def _font(pdf, **kw):
    base = dict(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica,
                FirstChar=32, LastChar=126)
    base.update(kw)
    return pdf.make_indirect(pikepdf.Dictionary(**base))


def _save(tmp_path, *fonts_fn):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    fonts = [fn(pdf) for fn in fonts_fn]
    pdf.Root.Keep = pikepdf.Array(fonts)                    # something must point at the fonts or they are dropped
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def _maps(path):
    with pikepdf.open(path) as pdf:
        out = []
        for o in pdf.Root.Keep:
            out.append(_read_existing_map(o.ToUnicode)[0] if "/ToUnicode" in o else None)
        return out


def test_winansi_font_gets_a_map(tmp_path):
    path = _save(tmp_path, lambda p: _font(p, Encoding=pikepdf.Name.WinAnsiEncoding))
    assert add_missing_unicode_maps(path) == 1
    m = _maps(path)[0]
    assert m[65] == "A" and m[97] == "a"


def test_differences_glyph_names_are_used(tmp_path):
    enc = lambda p: pikepdf.Dictionary(BaseEncoding=pikepdf.Name.WinAnsiEncoding,
                                       Differences=[1, pikepdf.Name.alpha, pikepdf.Name.beta, 30, pikepdf.Name.fi])
    path = _save(tmp_path, lambda p: _font(p, Encoding=enc(p), FirstChar=1, LastChar=40))
    add_missing_unicode_maps(path)
    m = _maps(path)[0]
    assert m[1] == "α" and m[2] == "β" and m[30] == "ﬁ"


def test_meaningless_glyph_names_are_not_invented(tmp_path):
    enc = lambda p: pikepdf.Dictionary(Differences=[1, pikepdf.Name.g183, pikepdf.Name.gid00134])
    path = _save(tmp_path, lambda p: _font(p, Encoding=enc(p), FirstChar=1, LastChar=2))
    assert add_missing_unicode_maps(path) == 0              # nothing could be worked out, so the font is left alone
    assert _maps(path) == [None]


def test_incomplete_map_is_completed_without_changing_existing_entries(tmp_path):
    def make(p):
        cmap = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap 1 begincodespacerange <00> <FF> "
                b"endcodespacerange 1 beginbfchar <41> <0058> endbfchar endcmap end end")
        return _font(p, Encoding=pikepdf.Name.WinAnsiEncoding, ToUnicode=p.make_stream(cmap))
    path = _save(tmp_path, make)
    assert add_missing_unicode_maps(path) == 1
    m = _maps(path)[0]
    assert m[0x41] == "X"                                    # the author's own entry wins
    assert m[0x42] == "B"                                    # a gap was filled


def test_complete_map_is_not_rewritten(tmp_path):
    def make(p):
        lines = "\n".join(f"<{c:02X}> <{c:04X}>" for c in range(32, 127))
        cmap = (f"begincmap 1 begincodespacerange <00> <FF> endcodespacerange 95 beginbfchar\n{lines}\nendbfchar endcmap")
        return _font(p, Encoding=pikepdf.Name.WinAnsiEncoding, ToUnicode=p.make_stream(cmap.encode()))
    path = _save(tmp_path, make)
    assert add_missing_unicode_maps(path) == 0


def test_type3_font_is_left_alone(tmp_path):
    path = _save(tmp_path, lambda p: _font(p, Subtype=pikepdf.Name.Type3, Encoding=pikepdf.Name.WinAnsiEncoding))
    assert add_missing_unicode_maps(path) == 0


def test_second_run_finds_nothing_to_do(tmp_path):
    path = _save(tmp_path, lambda p: _font(p, Encoding=pikepdf.Name.MacRomanEncoding))
    assert add_missing_unicode_maps(path) == 1
    assert add_missing_unicode_maps(path) == 0


def test_a_blank_glyph_name_in_differences_removes_the_base_character(tmp_path):
    enc = lambda p: pikepdf.Dictionary(Differences=[65, pikepdf.Name("/.notdef")])
    path = _save(tmp_path, lambda p: _font(p, Encoding=enc(p), FirstChar=60, LastChar=70))
    add_missing_unicode_maps(path)
    m = _maps(path)[0]
    assert 65 not in m and m[66] == "B"                     # code 65 was overridden to "nothing", so it is left unmapped


def test_tex_math_glyph_names_are_understood():
    from pdfaccess.fixers.unicode_map import _name_to_text
    assert _name_to_text("summationdisplay") == "∑"
    assert _name_to_text("integraldisplay") == "∫"
    assert _name_to_text("parenleftbigg") == "("             # a bigger bracket is still that bracket
    assert _name_to_text("bracketrightBigg") == "]"
    assert _name_to_text("bardbl") == "‖"
    assert _name_to_text("negationslash") == "̸"
    assert _name_to_text("braceleftmid") == "⎨"
    assert _name_to_text("CR") == " "                         # a glyph that draws nothing
    assert _name_to_text("C12") == "" and _name_to_text("gid00134") == ""     # meaningless names stay unmapped


def test_type1_encoding_is_read_from_the_readable_part_of_the_font_program():
    from pdfaccess.fixers.unicode_map import _builtin_encoding
    program = (b"%!PS-AdobeFont-1.0: CMEX10\n/Encoding 256 array\n0 1 255 {1 index exch /.notdef put} for\n"
               b"dup 12 /vextendsingle put\ndup 88 /summationdisplay put\nreadonly def\ncurrentfile eexec\n\x01\x02\x03")
    assert _builtin_encoding("type1", program) == {12: "|", 88: "∑"}


def test_math_extension_font_with_meaningless_names_uses_the_standard_layout(tmp_path):
    path = _save(tmp_path, lambda p: _font(p, BaseFont=pikepdf.Name("/NPISQQ+TeX_CM_Maths_Extension"),
                                           FirstChar=0, LastChar=20))
    assert add_missing_unicode_maps(path) == 1
    m = _maps(path)[0]
    assert m[12] == "|" and m[18] == "("


def test_replacement_character_entries_are_kept_unless_we_know_better(tmp_path):
    def make(p):
        cmap = (b"begincmap 1 begincodespacerange <00> <FF> endcodespacerange 2 beginbfchar <41> <FFFD> <5A> <FFFD> "
                b"endbfchar endcmap")
        return _font(p, Encoding=pikepdf.Name.WinAnsiEncoding, ToUnicode=p.make_stream(cmap), FirstChar=0x41, LastChar=0x5A)
    path = _save(tmp_path, make)
    add_missing_unicode_maps(path)
    m = _maps(path)[0]
    assert m[0x41] == "A" and m[0x5A] == "Z"                  # we could work out the real characters


def test_maths_symbols_font_with_meaningless_names_uses_the_standard_layout(tmp_path):
    path = _save(tmp_path, lambda p: _font(p, BaseFont=pikepdf.Name("/TeX_CM_Maths_Symbols"), FirstChar=1, LastChar=20))
    add_missing_unicode_maps(path)
    m = _maps(path)[0]
    assert m[0] == "−" and m[20] == "≤"                       # code 0 is mapped too: producers draw it below /FirstChar


def test_brace_pieces_stay_unmapped_and_a_checked_pi_glyph_is_mapped():
    from pdfaccess.fixers.unicode_map import _name_to_text
    assert _name_to_text("bracehtipdownleft") == "" and _name_to_text("bracehtipupright") == ""
    assert _name_to_text("H17074") == "▼"


def test_a_list_in_a_range_is_read_as_a_list(tmp_path):
    cmap = b"begincmap 1 beginbfrange <01> <03> [<0041> <0042> <0043>] endbfrange endcmap"
    path = _save(tmp_path, lambda p: _font(p, ToUnicode=p.make_stream(cmap)))
    assert _maps(path)[0] == {1: "A", 2: "B", 3: "C"}         # not "<0041> <0042> <0043>" read as a range


def test_a_range_wider_than_one_byte_block_is_split(tmp_path):
    cmap = (b"begincmap 1 begincodespacerange <0000> <FFFF> endcodespacerange 1 beginbfrange <0000> <FFFF> <0000> "
            b"endbfrange endcmap")
    path = _save(tmp_path, lambda p: _font(p, Subtype=pikepdf.Name.Type0, ToUnicode=p.make_stream(cmap)))
    assert add_missing_unicode_maps(path) == 1
    with pikepdf.open(path) as pdf:
        text = bytes(pdf.Root.Keep[0].ToUnicode.read_bytes()).decode()
    assert "<2000> <20FF> <2000>" in text and "<0000> <FFFF>" not in text.split("endcodespacerange")[1]
    m = _maps(path)[0]
    assert m[0x2014] == "—" and 0xD800 not in m               # half a surrogate pair is not a character


def test_symbol_font_without_cmap_is_read_by_comparing_outlines():
    import io
    import os
    import pytest
    from fontTools.ttLib import TTFont
    from pdfaccess.fixers.unicode_map import _symbol_by_outline
    path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "symbol.ttf")
    if not os.path.exists(path):
        pytest.skip("needs the Windows Symbol font")
    font = TTFont(path)
    bullet = font.getGlyphOrder().index("uniF0B7")
    del font["cmap"]                                         # as Word embeds it: no cmap
    data = io.BytesIO()
    font.save(data)
    assert _symbol_by_outline(data.getvalue())[bullet] == "•"
