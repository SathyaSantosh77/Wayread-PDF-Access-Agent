"""Tests for the link fixers. The PDFs are built here, so no sample file is needed."""
import pikepdf

from pdfaccess.fixers.links import add_link_descriptions, tag_untagged_links


def _pdf(tmp_path, links, text=b"BT /F1 12 Tf 72 700 Td (Read the report) Tj ET", pages=1, tagged_in_table=False):
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(612, 792))
    page = pdf.pages[0]
    page.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    page.Contents = pdf.make_stream(text)
    annots = []
    for rect, action in links:
        annots.append(pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Link,
                                                           Rect=rect, **action(pdf))))
    page.Annots = pikepdf.Array(annots)
    document = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                    K=pikepdf.Array()))
    root = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=document,
                                                ParentTree=pdf.make_indirect(pikepdf.Dictionary(Nums=[]))))
    document.P = root
    if tagged_in_table:                                       # Table > TR > TD > Link, already pointing at the link
        link = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Link,
                                                    K=pikepdf.Dictionary(Type=pikepdf.Name.OBJR, Obj=annots[0])))
        cell = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.TD, K=[link]))
        row = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.TR, K=[cell]))
        document.K.append(pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Table,
                                                               K=[row])))
        annots[0].StructParent = 0
        root.ParentTree.Nums = [0, link]
        root.ParentTreeNextKey = 1
    pdf.Root.StructTreeRoot = root
    path = str(tmp_path / "f.pdf")
    pdf.save(path)
    return path


def _web(address):
    return lambda pdf: {"A": pikepdf.Dictionary(S=pikepdf.Name.URI, URI=pikepdf.String(address))}


def _annots(path):
    with pikepdf.open(path) as pdf:
        return [(str(a.get("/Contents", "")), a.get("/StructParent")) for a in pdf.pages[0].Annots]


def test_a_link_without_a_description_gets_the_words_it_sits_on(tmp_path):
    path = _pdf(tmp_path, [([70, 690, 300, 715], _web("https://example.org/report"))])
    assert add_link_descriptions(path) == 1
    assert _annots(path)[0][0] == "Read the report"
    assert add_link_descriptions(path) == 0                    # a link that has a description is left alone


def test_a_link_on_no_words_gets_where_it_goes(tmp_path):
    to_page_2 = lambda pdf: {"Dest": pikepdf.Array([pdf.pages[1].obj, pikepdf.Name.Fit])}
    named = lambda pdf: {"Dest": pikepdf.String("section.2")}
    path = _pdf(tmp_path, [([70, 400, 200, 420], _web("https://example.org")), ([70, 300, 200, 320], to_page_2),
                           ([70, 200, 200, 220], named)], pages=2)
    add_link_descriptions(path)
    assert [c for c, _ in _annots(path)] == ["https://example.org", "page 2", "Link to another part of this document"]


def test_an_untagged_link_gets_a_link_tag_and_a_tagged_one_in_a_table_stays(tmp_path):
    path = _pdf(tmp_path, [([70, 690, 300, 715], _web("https://a.org")), ([70, 400, 200, 420], _web("https://b.org"))],
                tagged_in_table=True)
    assert tag_untagged_links(path) == 1
    with pikepdf.open(path) as pdf:
        tree = pikepdf.NumberTree(pdf.Root.StructTreeRoot.ParentTree)
        first, second = pdf.pages[0].Annots
        assert tree[int(first.StructParent)].S == "/Link"                     # still the one in the table cell
        assert tree[int(first.StructParent)].K.Obj.objgen == first.objgen
        new = tree[int(second.StructParent)]
        assert new.S == "/Link" and new.K.Obj.objgen == second.objgen and new.P.S == "/Document"
        assert int(pdf.Root.StructTreeRoot.ParentTreeNextKey) == 2
    assert tag_untagged_links(path) == 0
