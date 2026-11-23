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
