import pikepdf

from pdfaccess.nodes.captions import caption_alts
from pdfaccess.nodes.placeholders import all_figures
from tagged import build

PLACEHOLDER = "Image on page 1. No description available yet."
LONG = "Figure 2. Bar chart of yearly costs, rising from five dollars in 2020 to nine in 2023."


def _placeholders(pdf):
    def walk(node):
        for kid in (node.K if isinstance(node.K, pikepdf.Array) else [node.K]):
            if isinstance(kid, pikepdf.Dictionary):
                if kid.S == "/Figure":
                    kid.Alt = pikepdf.String(PLACEHOLDER)
                walk(kid)
    walk(pdf.Root.StructTreeRoot.K)


def _run(tmp_path, outline):
    path = build(tmp_path / "a.pdf", outline, extra=_placeholders)
    state = {"working_pdf": path, "placeholders_pending": 1,
             "agent_issues": [{"id": "agent:chart-descriptions-pending", "count": 1}]}
    return caption_alts(state), [f["alt"] for f in all_figures(path)]


def test_a_picture_with_a_describing_caption_below_points_to_it(tmp_path):
    result, alts = _run(tmp_path, [("Figure", "x"), ("Caption", LONG)])
    assert alts == ["Image on page 1. Described in the caption below."]
    assert result["placeholders_pending"] == 0 and result["agent_issues"] == []
    assert "check that each caption really says what the picture shows" in result["checks"][0]


def test_a_caption_paragraph_above_also_counts(tmp_path):
    _, alts = _run(tmp_path, [("P", LONG), ("Figure", "x")])
    assert alts == ["Image on page 1. Described in the caption above."]


def test_a_short_caption_or_ordinary_text_is_not_enough(tmp_path):
    assert _run(tmp_path, [("Figure", "x"), ("Caption", "Figure 2. Costs by year")])[1] == [PLACEHOLDER]
    assert _run(tmp_path, [("Figure", "x"), ("P", "The costs rose every year from 2020 to 2023, as the table shows.")])[1] == [PLACEHOLDER]


def test_a_real_description_is_never_replaced(tmp_path):
    def real(pdf):
        pdf.Root.StructTreeRoot.K.K[0].Alt = pikepdf.String("A cat on a mat.")
    path = build(tmp_path / "a.pdf", [("Figure", "x"), ("Caption", LONG)], extra=real)
    assert caption_alts({"working_pdf": path}) == {}
    assert [f["alt"] for f in all_figures(path)] == ["A cat on a mat."]
