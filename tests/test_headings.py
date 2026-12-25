"""Tests for the heading-level fixer. The PDFs are built here, so no sample file is needed."""
import pikepdf

from pdfaccess.fixers.headings import fix_heading_levels


def _pdf(tmp_path, tags, roles=None):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    kids = [pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name(t))) for t in tags]
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document, K=kids))
    root = pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document)
    if roles:
        root.RoleMap = pikepdf.Dictionary({k: pikepdf.Name(v) for k, v in roles.items()})
    pdf.Root.StructTreeRoot = pdf.make_indirect(root)
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def _tags(path):
    with pikepdf.open(path) as pdf:
        return [str(k.S) for k in pdf.Root.StructTreeRoot.K.K]


def test_skipped_levels_close_and_the_shape_stays(tmp_path):
    path = _pdf(tmp_path, ["/H1", "/H3", "/P", "/H3", "/H2", "/H4", "/H1", "/H2"])
    assert fix_heading_levels(path) == 3
    assert _tags(path) == ["/H1", "/H2", "/P", "/H2", "/H2", "/H3", "/H1", "/H2"]
    assert fix_heading_levels(path) == 0                       # nothing left to do


def test_a_document_that_starts_below_h1_and_custom_tag_names(tmp_path):
    path = _pdf(tmp_path, ["/H2", "/Heading3", "/H2"], roles={"/Heading3": "/H3"})
    assert fix_heading_levels(path) == 3
    assert _tags(path) == ["/H1", "/H2", "/H1"]                 # the first heading must be H1
