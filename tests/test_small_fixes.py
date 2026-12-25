"""Tests for the small fixers (layer names, CharSet, CIDToGIDMap), the control-code fixer and the XMP wrapper."""
import glob
import os

import pikepdf

from pdfaccess.fixers.control_codes import map_control_codes_to_space
from pdfaccess.fixers.small_fixes import (
    add_identity_cid_to_gid_map,
    fill_file_names,
    name_unnamed_layer_configs,
    remove_bad_charsets,
    show_layers,
)
from pdfaccess.nodes.metadata import _wrap_xmp

FONT_DIR = os.path.join(os.path.dirname(__import__("pdfaccess").__file__), "fonts")


def _font_bytes():
    return open(sorted(glob.glob(os.path.join(FONT_DIR, "LiberationSans-Regular.ttf")))[0], "rb").read()


def test_unnamed_layer_configs_get_names(tmp_path):
    path = str(tmp_path / "a.pdf")
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.Root.OCProperties = pikepdf.Dictionary(OCGs=pikepdf.Array([]), D=pikepdf.Dictionary(),
                                               Configs=pikepdf.Array([pikepdf.Dictionary(Name=pikepdf.String("Kept")),
                                                                      pikepdf.Dictionary()]))
    pdf.save(path)
    assert name_unnamed_layer_configs(path) == 2
    with pikepdf.open(path) as out:
        assert str(out.Root.OCProperties.D.Name) == "Default"
        assert str(out.Root.OCProperties.Configs[0].Name) == "Kept"      # an author's name is never replaced
        assert str(out.Root.OCProperties.Configs[1].Name) == "Configuration 2"
    assert name_unnamed_layer_configs(path) == 0


def test_no_layers_is_a_no_op(tmp_path):
    path = str(tmp_path / "a.pdf")
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.save(path)
    assert name_unnamed_layer_configs(path) == 0


def test_charset_removed_only_from_embedded_fonts(tmp_path):
    path = str(tmp_path / "a.pdf")
    pdf = pikepdf.new()
    pdf.add_blank_page()
    embedded = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name.A,
                                                    CharSet=pikepdf.String("/a/b"), FontFile=pikepdf.Stream(pdf, b"x")))
    bare = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name.B,
                                                CharSet=pikepdf.String("/a/b")))
    pdf.Root.Keep = pikepdf.Array([embedded, bare])
    pdf.save(path)
    assert remove_bad_charsets(path) == 1
    with pikepdf.open(path) as out:
        assert "/CharSet" not in out.Root.Keep[0] and "/CharSet" in out.Root.Keep[1]


def test_identity_cid_to_gid_map_added(tmp_path):
    path = str(tmp_path / "a.pdf")
    pdf = pikepdf.new()
    pdf.add_blank_page()
    desc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontFile2=pikepdf.Stream(pdf, b"x")))
    cid = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.CIDFontType2, FontDescriptor=desc))
    other = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.CIDFontType2,
                                                 CIDToGIDMap=pikepdf.Stream(pdf, b"\0\0")))
    pdf.Root.Keep = pikepdf.Array([cid, other])
    pdf.save(path)
    assert add_identity_cid_to_gid_map(path) == 1
    with pikepdf.open(path) as out:
        assert out.Root.Keep[0].CIDToGIDMap == "/Identity"
        assert isinstance(out.Root.Keep[1].CIDToGIDMap, pikepdf.Stream)       # an existing map is never replaced


def _truetype_pdf(path, flags=32, first=0, last=40):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    desc = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.FontDescriptor, FontName=pikepdf.Name.AAAAAA_Test,
                                                Flags=flags, FontFile2=pdf.make_stream(_font_bytes())))
    font = pdf.make_indirect(pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.TrueType, BaseFont=pikepdf.Name.AAAAAA_Test,
        Encoding=pikepdf.Name.WinAnsiEncoding, FontDescriptor=desc, FirstChar=first, LastChar=last,
        Widths=pikepdf.Array([0 if c < 32 else 300 + c for c in range(first, last + 1)])))
    pdf.Root.Keep = pikepdf.Array([font])
    pdf.save(path)


def test_control_codes_become_spaces_with_space_width(tmp_path):
    path = str(tmp_path / "a.pdf")
    _truetype_pdf(path)
    assert map_control_codes_to_space(path) == 1
    with pikepdf.open(path) as out:
        font = out.Root.Keep[0]
        assert str(font.Encoding.BaseEncoding) == "/WinAnsiEncoding"
        assert [str(x) for x in font.Encoding.Differences if isinstance(x, pikepdf.Name)] == ["/space"] * 32
        assert float(font.Widths[9]) == float(font.Widths[32]) == 332.0
    assert map_control_codes_to_space(path) == 0                          # already named: nothing to do


def test_symbolic_fonts_are_left_alone(tmp_path):
    path = str(tmp_path / "a.pdf")
    _truetype_pdf(path, flags=4)
    assert map_control_codes_to_space(path) == 0


def test_xmp_without_wrapper_gets_one(tmp_path):
    path = str(tmp_path / "a.pdf")
    pdf = pikepdf.new()
    pdf.add_blank_page()
    packet = (b'<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>\n<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
              b'<rdf:Description rdf:about=""/></rdf:RDF>\n<?xpacket end="w"?>')
    pdf.Root.Metadata = pdf.make_stream(packet, Type=pikepdf.Name.Metadata, Subtype=pikepdf.Name.XML)
    pdf.save(path)
    with pikepdf.open(path, allow_overwriting_input=True) as p:
        _wrap_xmp(p)
        data = bytes(p.Root.Metadata.read_bytes())
        assert b"<x:xmpmeta" in data and data.count(b"<rdf:RDF") == 1
        _wrap_xmp(p)
        assert bytes(p.Root.Metadata.read_bytes()).count(b"<x:xmpmeta") == 1   # second call changes nothing


def test_xmp_description_with_two_about_attributes_is_repaired(tmp_path):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    packet = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
              b'<rdf:Description about="" rdf:about=""/><rdf:Description rdf:about=""/></rdf:RDF></x:xmpmeta>')
    pdf.Root.Metadata = pdf.make_stream(packet, Type=pikepdf.Name.Metadata, Subtype=pikepdf.Name.XML)
    with pdf:
        _wrap_xmp(pdf)
        data = bytes(pdf.Root.Metadata.read_bytes())
    assert b' about=""' not in data.replace(b"rdf:about", b"")
    assert data.count(b'rdf:about=""') == 2                                # the valid attributes stay


def test_an_embedded_file_gets_the_name_it_was_missing_and_none_is_made_up(tmp_path):
    pdf = pikepdf.new()
    data = pdf.make_stream(b"x")
    names = [{"F": pikepdf.String("Press Quality.joboptions")}, {"UF": pikepdf.String("notes.xml")}, {}]
    specs = [pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Filespec, EF=pikepdf.Dictionary(F=data), **n))
             for n in names]
    pdf.Root.Specs = pikepdf.Array(specs)
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    assert fill_file_names(path) == 2
    with pikepdf.open(path) as pdf:
        got = [(str(s.get("/F", "")), str(s.get("/UF", ""))) for s in pdf.Root.Specs]
    assert got == [("Press Quality.joboptions", "(Attachment) Press Quality.joboptions"), ("notes.xml",) * 2, ("", "")]


def _layers(tmp_path, **default):
    pdf = pikepdf.new()
    layers = [pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.OCG, Name=pikepdf.String(name)))
              for name in ("ViewOnly", "PrintOnly", "Notes")]
    config = pikepdf.Dictionary(Name=pikepdf.String("Default"), **{k: v(layers) for k, v in default.items()})
    pdf.Root.OCProperties = pikepdf.Dictionary(OCGs=layers, D=config, Configs=[pikepdf.Dictionary(AS=[])])
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def test_auto_states_go_and_layers_the_author_switched_off_are_shown(tmp_path):
    path = _layers(tmp_path, OFF=lambda layers: [layers[2]], AS=lambda layers: [])
    assert show_layers(path) == (3, ["Hidden layers were turned on, so the page and the screen reader show them: Notes."])
    with pikepdf.open(path) as pdf:
        props = pdf.Root.OCProperties
        assert "/AS" not in props.D and "/AS" not in props.Configs[0] and "/OFF" not in props.D
        assert props.D.BaseState == "/ON"
    assert show_layers(path) == (0, [])


def test_a_base_state_of_off_hides_every_layer_not_listed_as_on(tmp_path):
    path = _layers(tmp_path, BaseState=lambda layers: pikepdf.Name.OFF, ON=lambda layers: [layers[0]])
    assert show_layers(path)[1] == ["Hidden layers were turned on, so the page and the screen reader show them: "
                                    "PrintOnly, Notes."]
