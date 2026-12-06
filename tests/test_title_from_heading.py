"""Fix 2: when the stored title is junk, the first heading on page 1 becomes the title (before the file name)."""
import pikepdf
from pikepdf import Array, Dictionary, Name
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfaccess.nodes.metadata import MAX_TITLE_CHARS, metadata

BODY = "The committee met on Tuesday to review the annual budget and agreed that the project should continue."


def drawn_pdf(path, heading=None, heading_size=28, title=None, body_lines=12):
    """A page with an optional big heading at the top and ordinary body text below (no tags)."""
    pdf = canvas.Canvas(str(path), pagesize=letter)
    if heading is not None:
        pdf.setFont("Helvetica-Bold", heading_size)
        pdf.drawString(72, 720, heading)
    pdf.setFont("Helvetica", 11)
    for line in range(body_lines):
        pdf.drawString(72, 660 - 16 * line, BODY[:80])
    if title is not None:
        pdf.setTitle(title)
    pdf.save()
    return str(path)


def tagged_pdf(path, items, title=None):
    """items: (kind, text) on page 1, each in its own marked content and tag, all the same size (12 pt)."""
    pdf = pikepdf.new()
    pdf.add_blank_page(page_size=(612, 792))
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)
    lines, tags = [], []
    for mcid, (kind, text) in enumerate(items):
        lines.append(f"/{kind} <</MCID {mcid}>> BDC BT /F1 12 Tf 72 {740 - 30 * mcid} Td ({text}) Tj ET EMC")
        tags.append(pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name("/" + kind), Pg=pdf.pages[0].obj, K=mcid)))
    pdf.pages[0].obj.Resources = Dictionary(Font=Dictionary(F1=font))
    pdf.pages[0].obj.Contents = pikepdf.Stream(pdf, "\n".join(lines).encode())
    pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=Array(tags)))
    if title is not None:
        pdf.docinfo["/Title"] = title
    pdf.save(str(path))
    return str(path)


def run(path, input_name="report_final-v2.pdf"):
    result = metadata({"working_pdf": path, "input_path": input_name, "lang": "en"})
    with pikepdf.open(path) as pdf:
        return str(pdf.docinfo["/Title"]), result["notes"]


def test_a_junk_title_is_replaced_by_the_big_heading_on_page_1(tmp_path):
    # like the Charter: the stored title is a file path
    path = drawn_pdf(tmp_path / "a.pdf", heading="Canadian Charter of Rights", title=r"U:\temp\CHARTER.PDF")
    title, notes = run(path)
    assert title == "Canadian Charter of Rights"
    assert any("first heading on page 1" in note for note in notes)


def test_the_first_h1_tag_on_page_1_is_used(tmp_path):
    path = tagged_pdf(tmp_path / "a.pdf", [("P", "Annual report"), ("H1", "Water Quality in 2025"), ("P", "Body text")],
                      title="Document1")
    assert run(path)[0] == "Water Quality in 2025"


def test_a_real_title_is_kept(tmp_path):
    path = drawn_pdf(tmp_path / "a.pdf", heading="Some Heading", title="Annual Budget Review 2026")
    title, notes = run(path)
    assert title == "Annual Budget Review 2026"
    assert any("was kept from the original file" in note for note in notes)


def test_no_heading_falls_back_to_the_file_name(tmp_path):
    path = drawn_pdf(tmp_path / "a.pdf", heading=None, title="Untitled")
    title, notes = run(path)
    assert title == "report final v2"
    assert any("the file name was used" in note for note in notes)


def test_a_heading_that_is_only_a_number_is_skipped(tmp_path):
    path = drawn_pdf(tmp_path / "a.pdf", heading="2025", title="")
    assert run(path)[0] == "report final v2"


def test_a_page_number_heading_is_skipped(tmp_path):
    path = tagged_pdf(tmp_path / "a.pdf", [("H1", "Page 3"), ("P", "Body text")], title="")
    assert run(path)[0] == "report final v2"


def test_text_that_is_not_bigger_than_the_body_is_not_a_heading(tmp_path):
    path = drawn_pdf(tmp_path / "a.pdf", heading="Just a normal line", heading_size=11, title="")
    assert run(path)[0] == "report final v2"


def test_a_very_long_heading_is_cut_at_a_word(tmp_path):
    long = " ".join(["Accessibility"] * 30)                       # 419 characters
    path = tagged_pdf(tmp_path / "a.pdf", [("H1", long)], title="")
    title = run(path)[0]
    assert len(title) <= MAX_TITLE_CHARS and title.endswith("Accessibility") and long.startswith(title)


def test_a_repair_round_does_not_repeat_the_title_note(tmp_path):
    path = drawn_pdf(tmp_path / "a.pdf", heading="Canadian Charter of Rights", title="")
    run(path)
    second = metadata({"working_pdf": path, "input_path": "x.pdf", "lang": "en", "attempts": 1})
    assert not any("title" in note.lower() and "heading" in note for note in second["notes"])
    with pikepdf.open(path) as pdf:
        assert str(pdf.docinfo["/Title"]) == "Canadian Charter of Rights"


def test_a_broken_file_never_raises_in_the_heading_search(tmp_path):
    from pdfaccess.nodes.metadata import _first_heading
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.4 not really a pdf")
    assert _first_heading(str(broken)) == ""
