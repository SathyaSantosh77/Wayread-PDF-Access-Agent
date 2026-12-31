import pikepdf
from pikepdf import Array, Dictionary, Name

from pdfaccess.nodes import carry_over as co


def make_pdf(path, items, pages=1):
    """items: list of (page, kind, text). Each text is written on its own line inside marked content with its own
    MCID, and a tag of `kind` points to it, in this order (= reading order)."""
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(612, 792))
    font = Dictionary(Type=Name.Font, Subtype=Name.Type1, BaseFont=Name.Helvetica)
    streams = {n: [] for n in range(1, pages + 1)}
    mcid_on_page = {n: 0 for n in range(1, pages + 1)}
    tags = []
    for page, kind, text in items:
        mcid = mcid_on_page[page]
        mcid_on_page[page] += 1
        y = 740 - 30 * mcid
        streams[page].append(f"/{kind} <</MCID {mcid}>> BDC BT /F1 12 Tf 72 {y} Td ({text}) Tj ET EMC")
        tags.append(pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name("/" + kind),
                                                 Pg=pdf.pages[page - 1].obj, K=mcid)))
    for number, page in enumerate(pdf.pages, start=1):
        page.obj.Resources = Dictionary(Font=Dictionary(F1=font))
        page.obj.Contents = pikepdf.Stream(pdf, "\n".join(streams[number]).encode())
    pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=Array(tags)))
    pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(str(path))
    return str(path)


def kinds(path):
    with pikepdf.open(path) as pdf:
        return [str(tag.S) for tag in pdf.Root.StructTreeRoot.K]


def run(tmp_path, original_items, new_items, pages=1):
    original = make_pdf(tmp_path / "original.pdf", original_items, pages)
    new = make_pdf(tmp_path / "new.pdf", new_items, pages)
    note = co.carry_over({"input_path": original, "working_pdf": new})["notes"][1]    # the second note is headings
    return kinds(new), note


def test_the_level_is_copied_when_the_text_matches(tmp_path):
    new_kinds, note = run(tmp_path, [(1, "H1", "Introduction"), (1, "H2", "Results")],
                          [(1, "H1", "Introduction"), (1, "H3", "Results")])
    assert new_kinds == ["/H1", "/H2"]
    assert note == "Carried over the heading level of 2 of 2 headings."


def test_a_paragraph_with_exactly_the_heading_text_becomes_that_heading(tmp_path):
    new_kinds, note = run(tmp_path, [(1, "H1", "Introduction")], [(1, "P", "Introduction"), (1, "P", "Body text")])
    assert new_kinds == ["/H1", "/P"]
    assert "(1 paragraph became a heading)" in note


def test_a_paragraph_with_more_text_is_not_promoted(tmp_path):
    new_kinds, _ = run(tmp_path, [(1, "H1", "Introduction")], [(1, "P", "Introduction and more words")])
    assert new_kinds == ["/P"]


def test_a_heading_on_another_page_is_not_matched(tmp_path):
    new_kinds, note = run(tmp_path, [(1, "H1", "Introduction")], [(2, "P", "Introduction")], pages=2)
    assert new_kinds == ["/P"]
    assert "1 skipped" in note


def test_two_headings_with_the_same_text_are_ambiguous_and_skipped(tmp_path):
    new_kinds, note = run(tmp_path, [(1, "H1", "Summary"), (1, "H2", "Summary")], [(1, "P", "Summary"), (1, "P", "Summary")])
    assert new_kinds == ["/P", "/P"]
    assert "2 skipped" in note


def test_a_level_that_would_skip_one_is_not_applied(tmp_path):
    new_kinds, note = run(tmp_path, [(1, "H1", "Title"), (1, "H4", "Details")],
                          [(1, "H1", "Title"), (1, "P", "Details")])
    assert new_kinds == ["/H1", "/P"]                 # H1 then H4 would skip H2 and H3, so Details stays as it was
    assert "1 skipped" in note


def test_a_first_heading_below_h1_is_not_applied(tmp_path):
    new_kinds, _ = run(tmp_path, [(1, "H4", "Recitation 1")], [(1, "P", "Recitation 1")])
    assert new_kinds == ["/P"]                        # the MIT case: an H4 with no H1..H3 before it


def test_no_headings_in_the_original_says_so(tmp_path):
    _, note = run(tmp_path, [(1, "P", "Just text")], [(1, "P", "Just text")])
    assert note == "The original had no numbered headings to carry over."


def test_errors_never_raise_and_are_reported(tmp_path):
    original = make_pdf(tmp_path / "original.pdf", [(1, "H1", "Introduction")])
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    notes = co.carry_over({"input_path": original, "working_pdf": str(broken)})["notes"]
    assert notes[1].startswith("Heading levels from the original could not be carried over")
    assert broken.read_bytes() == b"not a pdf"


# ---------------------------------------------------------------- read_headings

def test_read_headings_gives_level_words_and_page_in_reading_order(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "H1", "Title"), (1, "P", "Intro"), (1, "H2", "Part One"), (2, "H3", "Detail")],
                    pages=2)
    headings = co.read_headings(path)
    assert [(h["level"], h["text"], h["page"]) for h in headings] == [(1, "Title", 1), (2, "Part One", 1), (3, "Detail", 2)]
    assert headings[0]["top"] < headings[1]["top"]                       # top is measured from the top of the page


def test_read_headings_counts_a_plain_h_as_level_1_and_keeps_capitals(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "H", "WCAG Rules")])
    assert [(h["level"], h["text"]) for h in co.read_headings(path)] == [(1, "WCAG Rules")]


def test_read_headings_is_empty_when_the_file_has_no_headings(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", "Only a paragraph")])
    assert co.read_headings(path) == []
