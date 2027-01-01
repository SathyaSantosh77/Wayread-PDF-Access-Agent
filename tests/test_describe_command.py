import pikepdf

from pdfaccess.cli import main
from pdfaccess.nodes.placeholders import all_figures
from tagged import build


def _figures(tmp_path):
    def alts(pdf):
        for tag, alt in zip([t for t in pdf.Root.StructTreeRoot.K.K if t.S == "/Figure"], ["A cat", "Image on page 2. No description available yet."]):
            tag.Alt = pikepdf.String(alt)
        pdf.Root.StructTreeRoot.K.K[1]["/PDFAccessAIWritten"] = True
    return build(tmp_path / "a.pdf", [("Figure", "x", 1), ("Figure", "y", 2), ("P", "text", 2)], pages=2, extra=alts)


def test_with_no_picture_number_the_pictures_are_listed(tmp_path, capsys):
    path = _figures(tmp_path)
    assert main(["describe", path]) == 0
    assert capsys.readouterr().out.splitlines() == [
        "Picture 1, page 1: A cat", "Picture 2, page 2: Image on page 2. No description available yet."]


def test_the_words_go_on_that_picture_only_and_replace_the_ai_mark(tmp_path, capsys):
    path = _figures(tmp_path)
    assert main(["describe", path, "--picture", "2", "--text", "  A bar chart of costs by year.  "]) == 0
    assert [f["alt"] for f in all_figures(path)] == ["A cat", "A bar chart of costs by year."]
    with pikepdf.open(path) as pdf:
        assert "/PDFAccessAIWritten" not in pdf.Root.StructTreeRoot.K.K[1]
    assert "Saved. Picture 2 on page 2" in capsys.readouterr().out


def test_a_wrong_number_or_empty_words_change_nothing(tmp_path, capsys):
    path = _figures(tmp_path)
    before = open(path, "rb").read()
    assert main(["describe", path, "--picture", "3", "--text", "Words"]) == 1
    assert main(["describe", path, "--picture", "1", "--text", "   "]) == 1
    assert open(path, "rb").read() == before
    assert "There is no picture 3. The file has 2 tagged picture(s)." in capsys.readouterr().out
