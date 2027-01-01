from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from pdfaccess.nodes.inspect_pdf import inspect_pdf
from pdfaccess.pdf_images import colour_only_charts, find_drawn_charts


def pdf_with(path, draw):
    c = canvas.Canvas(str(path), pagesize=letter)
    draw(c)
    c.showPage()
    c.save()
    return str(path)


def bars(c):
    for i, h in enumerate([120, 200, 80, 160, 140]):
        c.setFillColor(colors.steelblue)
        c.rect(100 + i * 60, 300, 40, h, fill=1, stroke=0)


def pie(c):
    start = 0
    for i, extent in enumerate([120, 90, 60, 50, 40]):
        c.setFillColor(colors.HexColor(["#4c78a8", "#f58518", "#54a24b", "#e45756", "#72b7b2"][i]))
        c.wedge(150, 300, 350, 500, start, extent, fill=1, stroke=0)
        start += extent


def line_chart(c):
    points = [(100, 300), (160, 380), (220, 340), (280, 450), (340, 420), (400, 500)]
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        c.line(x1, y1, x2, y2)


def text_page(c):
    for i in range(30):
        c.drawString(72, 740 - i * 20, "A line of ordinary text in a paragraph.")
    c.line(72, 100, 540, 100)                      # one rule under the text is not a chart


def test_bars_are_reported(tmp_path):
    assert find_drawn_charts(pdf_with(tmp_path / "a.pdf", bars)) == [1]


def test_pie_slices_are_reported(tmp_path):
    assert find_drawn_charts(pdf_with(tmp_path / "a.pdf", pie)) == [1]


def test_a_line_chart_is_reported(tmp_path):
    assert find_drawn_charts(pdf_with(tmp_path / "a.pdf", line_chart)) == [1]


def test_a_text_page_is_not_reported(tmp_path):
    assert find_drawn_charts(pdf_with(tmp_path / "a.pdf", text_page)) == []


def test_a_picture_is_not_a_drawn_chart(tmp_path):
    def picture(c):
        c.drawImage(ImageReader(Image.new("RGB", (60, 40), "steelblue")), 100, 300, width=200, height=120)
    assert find_drawn_charts(pdf_with(tmp_path / "a.pdf", picture)) == []


def test_a_table_with_a_grid_and_banded_rows_is_not_reported(tmp_path):
    path = str(tmp_path / "t.pdf")
    rows = [["Faculty", "Students"]] + [[f"Faculty {i}", str(1000 + i * 37)] for i in range(12)]
    table = Table(rows)
    table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.whitesmoke])]))
    SimpleDocTemplate(path, pagesize=letter).build([table])
    assert find_drawn_charts(path) == []


def test_only_the_page_with_the_chart_is_reported(tmp_path):
    path = str(tmp_path / "a.pdf")
    c = canvas.Canvas(path, pagesize=letter)
    text_page(c); c.showPage()
    bars(c); c.showPage()
    text_page(c); c.showPage()
    c.save()
    assert find_drawn_charts(path) == [2]


def test_the_inspect_step_reports_drawn_charts_in_the_state_and_as_an_issue(tmp_path):
    path = pdf_with(tmp_path / "a.pdf", bars)
    result = inspect_pdf({"input_path": path, "work_dir": str(tmp_path / "work")})
    assert result["drawn_chart_pages"] == [1]
    assert result["agent_issues"][0]["id"] == "agent:drawn-charts"
    assert "1" in result["agent_issues"][0]["description"]


def test_the_inspect_step_reports_nothing_when_there_are_no_drawn_charts(tmp_path):
    path = pdf_with(tmp_path / "a.pdf", text_page)
    result = inspect_pdf({"input_path": path, "work_dir": str(tmp_path / "work")})
    assert result["drawn_chart_pages"] == [] and result["agent_issues"] == []


# colour_only_charts: drawn charts whose series differ only by colour

BLUE, ORANGE = "#1f77b4", "#d9731a"          # about 1.4:1 apart: the same grey in a greyscale print


def grouped_bars(first, second):
    def draw(c):
        for i, (a, b) in enumerate([(120, 160), (200, 90), (80, 140)]):
            c.setFillColor(colors.HexColor(first))
            c.rect(100 + i * 100, 300, 30, a, fill=1, stroke=0)
            c.setFillColor(colors.HexColor(second))
            c.rect(130 + i * 100, 300, 30, b, fill=1, stroke=0)
    return draw


def two_lines(second_dash):
    def draw(c):
        for colour, dash, points in ((colors.red, None, [(100, 300), (160, 380), (220, 340), (280, 450)]),
                                     (colors.green, second_dash, [(100, 320), (160, 300), (220, 420), (280, 400)])):
            c.setStrokeColor(colour)
            c.setDash(*dash) if dash else c.setDash()
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                c.line(x1, y1, x2, y2)
    return draw


def test_grouped_bars_in_two_similar_colours_are_listed(tmp_path):
    path = pdf_with(tmp_path / "a.pdf", grouped_bars(BLUE, ORANGE))
    [found] = colour_only_charts(path, [1])
    assert found["page"] == 1 and found["series"] == 2 and found["lowest_ratio"] < 3


def test_bars_in_black_and_light_grey_stay_apart_in_greyscale(tmp_path):
    path = pdf_with(tmp_path / "a.pdf", grouped_bars("#000000", "#cccccc"))
    assert colour_only_charts(path, [1]) == []


def test_one_series_in_one_colour_is_not_listed(tmp_path):
    assert colour_only_charts(pdf_with(tmp_path / "a.pdf", bars), [1]) == []


def test_two_solid_lines_in_red_and_green_are_listed(tmp_path):
    path = pdf_with(tmp_path / "a.pdf", two_lines(None))
    assert [f["page"] for f in colour_only_charts(path, [1])] == [1]


def test_a_solid_and_a_dashed_line_can_be_told_apart(tmp_path):
    assert colour_only_charts(pdf_with(tmp_path / "a.pdf", two_lines((4, 3))), [1]) == []


def test_coloured_cards_are_not_a_chart(tmp_path):
    def cards(c):                                  # same-size badges in two colours: no bar lengths differ
        for i in range(4):
            for j, colour in enumerate((BLUE, ORANGE)):
                c.setFillColor(colors.HexColor(colour))
                c.rect(100 + i * 110, 300 + j * 80, 90, 50, fill=1, stroke=0)
    assert colour_only_charts(pdf_with(tmp_path / "a.pdf", cards), [1]) == []


def test_pages_not_asked_about_are_not_looked_at(tmp_path):
    path = pdf_with(tmp_path / "a.pdf", grouped_bars(BLUE, ORANGE))
    assert colour_only_charts(path, []) == [] and colour_only_charts(path, None) == []


def test_the_inspect_step_reports_colour_only_charts_as_an_issue(tmp_path):
    path = pdf_with(tmp_path / "a.pdf", grouped_bars(BLUE, ORANGE))
    result = inspect_pdf({"input_path": path, "work_dir": str(tmp_path / "work")})
    assert result["colour_only_chart_pages"] == [1]
    issue = next(i for i in result["agent_issues"] if i["id"] == "agent:colour-only-charts")
    assert issue["source"] == "agent" and issue["fixable"] is False and issue["count"] == 1
    assert "page 1" in issue["description"] and "only by colour" in issue["description"]
    assert "did not change the chart" in issue["description"]


def test_a_text_page_gets_no_colour_only_issue(tmp_path):
    result = inspect_pdf({"input_path": pdf_with(tmp_path / "a.pdf", text_page), "work_dir": str(tmp_path / "work")})
    assert result["colour_only_chart_pages"] == []


def test_table_cells_and_bullet_dots_holding_text_are_not_a_drawn_chart(tmp_path):
    def cards(c):                                  # shaded cells of different widths with words, and bullet dots
        for row in range(4):
            for x, width in ((72, 64), (140, 320), (465, 100)):
                c.setFillColor(colors.HexColor("#e8eef5"))
                c.rect(x, 600 - row * 30, width, 21, fill=1, stroke=0)
                c.setFillColor(colors.black)
                c.drawString(x + 4, 606 - row * 30, "Success criterion text")
            c.circle(80, 400 - row * 16, 1.5, fill=1, stroke=0)
            c.drawString(90, 397 - row * 16, "A bullet point")
    assert find_drawn_charts(pdf_with(tmp_path / "a.pdf", cards)) == []


def test_a_bar_chart_with_its_values_written_on_the_bars_is_still_found(tmp_path):
    def labelled(c):
        for i, h in enumerate([120, 200, 80, 160]):
            c.setFillColor(colors.steelblue)
            c.rect(100 + i * 60, 300, 40, h, fill=1, stroke=0)
            c.setFillColor(colors.white)
            c.drawString(108 + i * 60, 300 + h - 14, f"{h / 10:.1f}%")
    assert find_drawn_charts(pdf_with(tmp_path / "a.pdf", labelled)) == [1]
