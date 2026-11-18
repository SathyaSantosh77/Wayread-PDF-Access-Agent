import pikepdf

from pdfaccess import cli
from pdfaccess.tree import tree_lines


def make(path, with_tree=True):
    pdf = pikepdf.new()
    pdf.add_blank_page()
    pdf.add_blank_page()
    if with_tree:
        def elem(kind, **extra):
            return pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name("/" + kind), **extra))
        figure = elem("Figure", Pg=pdf.pages[1].obj, Alt=pikepdf.String("A chart."), PDFAccessAIWritten=True)
        heading = elem("H1", Pg=pdf.pages[0].obj)
        top = elem("Document", K=pikepdf.Array([heading, figure]))
        pdf.Root.StructTreeRoot = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=pikepdf.Array([top])))
    pdf.save(path)


def test_the_tree_is_printed_in_reading_order_with_pages_and_descriptions(tmp_path):
    make(tmp_path / "a.pdf")
    assert tree_lines(str(tmp_path / "a.pdf")) == [
        "H1  (page 1)",
        "Figure  (page 2)  Alt: A chart.  [AI-written]",
    ]


def test_an_untagged_pdf_says_so(tmp_path):
    make(tmp_path / "a.pdf", with_tree=False)
    assert "no structure tree" in tree_lines(str(tmp_path / "a.pdf"))[0]


def test_the_command_prints_the_tree(tmp_path, capsys):
    make(tmp_path / "a.pdf")
    assert cli.main(["tree", str(tmp_path / "a.pdf")]) == 0
    assert "H1  (page 1)" in capsys.readouterr().out


def test_the_command_explains_a_file_it_cannot_read(tmp_path, capsys):
    assert cli.main(["tree", str(tmp_path / "missing.pdf")]) == 1
    assert "Something went wrong" in capsys.readouterr().out
