import pytest
from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from pdfaccess.nodes.inspect_pdf import inspect_pdf
from pdfaccess.pdf_images import find_drawn_charts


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
