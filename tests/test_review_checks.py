from pdfaccess.nodes.review_checks import review_checks
import pikepdf

from pdfaccess.review_checks import checked_fields, form_looks, hidden_links, large_decoration, no_page_numbers, no_running_header, no_submit_button, serif_main_font, tables_without_headers, two_column_pages, undefined_acronyms, untagged_lists, vague_links
from tagged import build


def _table(head="TH"):
    return ("Table", [("TR", [(head, "Year"), (head, "Cost")]), ("TR", [("TD", "2020"), ("TD", "5")])])


def test_a_table_with_no_header_cell_is_listed_with_its_page(tmp_path):
    path = build(tmp_path / "a.pdf", [("P", "Intro", 1), ("P", "Later", 2), ("Table", [("TR", [("TD", "2020", 2)], 2)], 2)],
                 pages=2)
    lines = tables_without_headers(path)
    assert len(lines) == 1 and "1 table(s) have no header cells" in lines[0] and "(page 2)" in lines[0]


def test_a_table_with_a_header_row_is_not_listed(tmp_path):
    assert tables_without_headers(build(tmp_path / "a.pdf", [_table("TH")])) == []


def test_the_node_gathers_the_lines_and_survives_a_broken_file(tmp_path):
    path = build(tmp_path / "a.pdf", [_table("TD")])
    assert len(review_checks({"working_pdf": path})["checks"]) == 1
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    assert review_checks({"working_pdf": str(broken)}) == {"checks": []}


def _with_picture(marked, pages=1, size=200):
    """A page design that draws one picture, inside an Artifact or inside a tagged Figure's marked content."""
    def add(pdf):
        image = pikepdf.Stream(pdf, b"\x80" * 3 * 4, Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=2,
                               Height=2, ColorSpace=pikepdf.Name.DeviceRGB, BitsPerComponent=8)
        for number, page in enumerate(pdf.pages):
            page.obj.Resources.XObject = pikepdf.Dictionary(Im1=image)
            mark = b"/Figure <</MCID 9>> BDC" if marked else b"/Artifact BMC"
            page.obj.Contents = pikepdf.Stream(pdf, page.obj.Contents.read_bytes() + b"\n" + mark
                                               + b" q %d 0 0 %d 100 300 cm /Im1 Do Q EMC" % (size, size))
    return add


def test_a_larger_picture_marked_as_decoration_is_listed(tmp_path):
    lines = large_decoration(build(tmp_path / "a.pdf", [("P", "Text")], extra=_with_picture(False)))
    assert len(lines) == 1 and "1 larger picture(s) are treated as decoration" in lines[0] and "(page 1)" in lines[0]


def test_tagged_small_and_repeated_pictures_are_not_listed(tmp_path):
    assert large_decoration(build(tmp_path / "a.pdf", [("P", "Text")], extra=_with_picture(True))) == []
    assert large_decoration(build(tmp_path / "b.pdf", [("P", "Text")], extra=_with_picture(False, size=40))) == []
    assert large_decoration(build(tmp_path / "c.pdf", [("P", "Text")], pages=3, extra=_with_picture(False))) == []


def test_bulleted_lines_outside_a_list_are_listed_once_per_group(tmp_path):
    path = build(tmp_path / "a.pdf", [("P", "Intro text"), ("P", "- apples"), ("P", "- pears"),
                                      ("P", "Middle"), ("P", "1. first", 2), ("P", "2. second", 2), ("P", "3. third", 2)], pages=2)
    lines = untagged_lists(path)
    assert len(lines) == 1 and "2 group(s)" in lines[0] and "(pages 1, 2)" in lines[0]


def test_a_real_list_or_a_single_numbered_line_is_not_listed(tmp_path):
    real = [("L", [("LI", [("LBody", "\u2022 apples")]), ("LI", [("LBody", "\u2022 pears")])])]
    assert untagged_lists(build(tmp_path / "a.pdf", real)) == []
    assert untagged_lists(build(tmp_path / "b.pdf", [("P", "1. Only one numbered line"), ("P", "Ordinary text")])) == []


def _column_page(tmp_path, columns):
    from reportlab.pdfgen import canvas
    path = str(tmp_path / "c.pdf")
    c = canvas.Canvas(path, pagesize=(612, 792))
    for row in range(30):
        y = 740 - 20 * row
        if columns == 2:
            c.drawString(60, y, "left column words here ok")
            c.drawString(330, y, "right column words here ok")
        else:
            c.drawString(60, y, "one wide line of words that runs right across the whole page from side to side")
    c.save()
    return path


def test_a_two_column_page_is_listed_and_a_one_column_page_is_not(tmp_path):
    lines = two_column_pages(_column_page(tmp_path, 2))
    assert len(lines) == 1 and "(page 1)" in lines[0]
    assert two_column_pages(_column_page(tmp_path, 1)) == []


def _linked(tmp_path, texts):
    from reportlab.pdfgen import canvas
    path = str(tmp_path / "l.pdf")
    c = canvas.Canvas(path, pagesize=(612, 792))
    for row, text in enumerate(texts):
        y = 700 - 30 * row
        c.drawString(72, y, text)
        c.linkURL("https://example.org", (70, y - 3, 74 + c.stringWidth(text), y + 11))
    c.save()
    return path


def test_links_that_say_nothing_are_listed_with_their_words(tmp_path):
    lines = vague_links(_linked(tmp_path, ["Click here", "The 2024 budget report", "more"]))
    assert len(lines) == 1 and lines[0].startswith("2 link(s) say nothing")
    assert 'page 1: "Click here"' in lines[0] and 'page 1: "more"' in lines[0]


def test_links_that_name_their_target_are_not_listed(tmp_path):
    assert vague_links(_linked(tmp_path, ["The 2024 budget report", "www.example.org"])) == []


def _styled_links(tmp_path, style):
    from reportlab.pdfgen import canvas
    path = str(tmp_path / "s.pdf")
    c = canvas.Canvas(path, pagesize=(612, 792))
    for row in range(5):
        c.drawString(72, 700 - 20 * row, "Ordinary body text on this page")
    text, y = "The 2024 budget report", 560
    if style == "blue":
        c.setFillColorRGB(0, 0, 1)
    c.drawString(72, y, text)
    width = c.stringWidth(text)
    if style == "underlined":
        c.line(72, y - 2, 72 + width, y - 2)
    c.linkURL("https://example.org", (70, y - 3, 74 + width, y + 11))
    c.save()
    return path


def test_a_link_that_looks_like_plain_text_is_listed(tmp_path):
    lines = hidden_links(_styled_links(tmp_path, "plain"))
    assert len(lines) == 1 and 'page 1: "The 2024 budget report"' in lines[0]


def test_a_blue_or_underlined_link_is_not_listed(tmp_path):
    assert hidden_links(_styled_links(tmp_path, "blue")) == []
    assert hidden_links(_styled_links(tmp_path, "underlined")) == []


def test_a_file_with_no_printed_page_numbers_is_reported(tmp_path):
    from test_page_labels import _book
    lines = no_page_numbers(_book(tmp_path, [None, None, None]))
    assert lines and "No page numbers were found printed on the 3 pages" in lines[0]
    assert no_page_numbers(_book(tmp_path, ["1", "2", "3"], name="n.pdf")) == []
    assert no_page_numbers(_book(tmp_path, [None, None], name="short.pdf")) == []


def test_a_long_file_with_no_running_header_or_footer_is_reported(tmp_path):
    from test_page_labels import _book
    lines = no_running_header(_book(tmp_path, [None] * 11))
    assert lines and "The 11 pages have no header or footer that repeats" in lines[0]
    assert no_running_header(_book(tmp_path, [f"Annual report page {n}" for n in range(1, 12)], name="f.pdf")) == []
    assert no_running_header(_book(tmp_path, [None] * 10, name="short.pdf")) == []


def _form(tmp_path, items, name="form.pdf"):
    """items: (name, FT, flags, extra keys) per field, each with one widget on page 1."""
    def add(pdf):
        widgets = []
        for field_name, kind, flags, extra in items:
            widget = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Annot, Subtype=pikepdf.Name.Widget,
                                                          FT=pikepdf.Name(kind), T=pikepdf.String(field_name), Ff=flags,
                                                          Rect=[100, 100, 200, 120], **extra))
            widgets.append(widget)
        pdf.pages[0].obj.Annots = pikepdf.Array(widgets)
        pdf.Root.AcroForm = pikepdf.Dictionary(Fields=pikepdf.Array(widgets))
    return build(tmp_path / name, [("P", "A form")], extra=add)


def test_a_form_gets_a_line_about_how_its_fields_look_and_a_plain_file_does_not(tmp_path):
    lines = form_looks(_form(tmp_path, [("name", "/Tx", 0, {}), ("agree", "/Btn", 0, {}), ("go", "/Btn", 65536, {})]))
    assert lines and lines[0].startswith("The file has 2 form field(s).")
    assert form_looks(build(tmp_path / "plain.pdf", [("P", "No form")])) == []


def test_fields_with_a_rule_that_checks_what_is_typed_are_listed(tmp_path):
    rule = {"AA": pikepdf.Dictionary(V=pikepdf.Dictionary(S=pikepdf.Name.JavaScript, JS="AFNumber_Keystroke(2)"))}
    lines = checked_fields(_form(tmp_path, [("amount", "/Tx", 0, rule), ("name", "/Tx", 0, {})]))
    assert lines and lines[0].startswith("1 form field(s) check what is typed: amount (page 1).")
    assert checked_fields(_form(tmp_path, [("name", "/Tx", 0, {})], name="plain.pdf")) == []


def test_a_form_without_a_submit_button_is_reported(tmp_path):
    assert no_submit_button(_form(tmp_path, [("name", "/Tx", 0, {}), ("reset", "/Btn", 65536, {})]))
    send = {"A": pikepdf.Dictionary(S=pikepdf.Name.SubmitForm)}
    assert no_submit_button(_form(tmp_path, [("name", "/Tx", 0, {}), ("b1", "/Btn", 65536, send)], name="a.pdf")) == []
    caption = {"MK": pikepdf.Dictionary(CA=pikepdf.String("Submit"))}
    assert no_submit_button(_form(tmp_path, [("name", "/Tx", 0, {}), ("b2", "/Btn", 65536, caption)], name="b.pdf")) == []
    assert no_submit_button(build(tmp_path / "plain.pdf", [("P", "No form")])) == []


def _english(pdf):
    pdf.Root.Lang = pikepdf.String("en-CA")


def test_an_acronym_never_written_out_is_listed_and_a_spelled_out_one_is_not(tmp_path):
    alone = build(tmp_path / "a.pdf", [("P", "Apply to ESDC before June."), ("P", "ESDC will answer by mail.")], extra=_english)
    lines = undefined_acronyms(alone)
    assert lines and "ESDC (page 1)" in lines[0]
    spelled = build(tmp_path / "b.pdf", [("P", "Employment and Social Development Canada (ESDC) runs it."),
                                         ("P", "ESDC will answer by mail.")], extra=_english)
    assert undefined_acronyms(spelled) == []


def test_known_acronyms_headings_in_capitals_and_other_languages_are_left_out(tmp_path):
    known = build(tmp_path / "a.pdf", [("P", "Save the PDF file."), ("P", "The PDF opens.")], extra=_english)
    assert undefined_acronyms(known) == []
    banner = build(tmp_path / "b.pdf", [("P", "ANNUAL REPORT SUMMARY"), ("P", "ANNUAL REPORT SUMMARY")], extra=_english)
    assert undefined_acronyms(banner) == []
    french = build(tmp_path / "c.pdf", [("P", "Voir ESDC."), ("P", "ESDC encore.")])
    assert undefined_acronyms(french) == []


def test_a_serif_main_font_is_reported_and_a_sans_serif_one_is_not(tmp_path):
    lines = serif_main_font(build(tmp_path / "a.pdf", [("P", "Some text in a serif font")], font="Times-Roman"))
    assert lines and lines[0].startswith("Most of the text is set in Times-Roman, a serif font.")
    assert serif_main_font(build(tmp_path / "b.pdf", [("P", "Some text")], font="Helvetica")) == []
    assert serif_main_font(build(tmp_path / "c.pdf", [("P", "Some text")], font="Courier")) == []


def test_characters_with_no_unicode_value_become_an_issue_with_their_count(tmp_path, monkeypatch):
    import pdfaccess.nodes.review_checks as node
    path = build(tmp_path / "a.pdf", [("P", "Text")])
    monkeypatch.setattr(node, "unmapped_characters", lambda p: (7, [2, 5]))
    result = review_checks({"working_pdf": path, "agent_issues": [{"id": "agent:other"}]})
    issue = result["agent_issues"][-1]
    assert issue["id"] == "agent:unmapped-characters" and issue["count"] == 7
    assert issue["description"] == "7 character(s) still have no Unicode value, so a screen reader cannot read them (pages 2, 5)."
    monkeypatch.undo()
    assert review_checks({"working_pdf": build(tmp_path / "b.pdf", [("P", "Text")])}).get("agent_issues") is None

