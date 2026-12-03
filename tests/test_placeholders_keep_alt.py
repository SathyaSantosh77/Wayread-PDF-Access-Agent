import pikepdf
import pytest
from pikepdf import Array, Dictionary, Name

from pdfaccess.nodes import solve as solve_module
from pdfaccess.nodes.coverage import _alt_kind
from pdfaccess.nodes.placeholders import is_useless_alt, placeholders

PLACEHOLDER = "Image on page 1. No description available yet."


def make_pdf(path, alts, kind="Figure", marked=False):
    """One page; one tag of `kind` per entry in alts (None = no /Alt)."""
    pdf = pikepdf.new()
    pdf.add_blank_page()
    page = pdf.pages[0]
    tags = []
    for alt in alts:
        tag = pdf.make_indirect(Dictionary(Type=Name.StructElem, S=Name("/" + kind), Pg=page.obj))
        if alt is not None:
            tag.Alt = pikepdf.String(alt)
        tags.append(tag)
    pdf.Root.StructTreeRoot = pdf.make_indirect(Dictionary(Type=Name.StructTreeRoot, K=Array(tags)))
    if marked:
        pdf.Root.MarkInfo = Dictionary(Marked=True)
    pdf.save(path)
    return str(path)


def read_alts(path):
    with pikepdf.open(path) as pdf:
        return [str(tag["/Alt"]) if "/Alt" in tag else None for tag in pdf.Root.StructTreeRoot.K]


def run(path):
    return placeholders({"working_pdf": path})


def test_a_real_description_is_kept_exactly(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["Bar chart of 2023 sales by region"])
    run(path)
    assert read_alts(path) == ["Bar chart of 2023 sales by region"]


def test_a_missing_description_gets_the_honest_placeholder(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [None])
    result = run(path)
    assert read_alts(path) == [PLACEHOLDER]
    assert result["placeholders_pending"] == 1


@pytest.mark.parametrize("junk", ["", "   ", "image 3", "Picture 12", "ﾷ ﾷ ﾷ", "...", "---", "•", "!!"])
def test_junk_is_treated_as_missing(tmp_path, junk):
    path = make_pdf(tmp_path / "a.pdf", [junk])
    run(path)
    assert read_alts(path) == [PLACEHOLDER]


def test_our_own_placeholder_is_left_as_it_is_and_counted(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [PLACEHOLDER])
    result = run(path)
    assert read_alts(path) == [PLACEHOLDER]
    assert result["placeholders_pending"] == 1 and not result["notes"]      # nothing was changed


def test_running_twice_changes_nothing_more(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["Photo of the lab", None])
    run(path)
    first = read_alts(path)
    second_result = run(path)                      # solve runs again after every repair round
    assert read_alts(path) == first == ["Photo of the lab", PLACEHOLDER]
    assert second_result["notes"] == []            # no new replacements, no stacked placeholders


def test_tags_that_are_not_figures_are_untouched(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [None, "image 1"], kind="Artifact")
    run(path)
    assert read_alts(path) == [None, "image 1"]


def test_a_mixed_file_keeps_the_real_ones_and_fills_the_missing_ones(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", ["Logo of Kraxi Systems", None, "Photo of sales rep.", "image 2"])
    result = run(path)
    assert read_alts(path) == ["Logo of Kraxi Systems", PLACEHOLDER, "Photo of sales rep.", PLACEHOLDER]
    assert result["placeholders_pending"] == 2


@pytest.mark.parametrize("text", ["A", "3D", "Q2", "π", "Ω", "猫", "42",
                                  "Διάγραμμα πωλήσεων ανά περιοχή", "Диаграмма продаж по регионам", "地図"])
def test_real_descriptions_in_other_scripts_are_kept(tmp_path, text):
    path = make_pdf(tmp_path / "a.pdf", [text])
    run(path)
    assert read_alts(path) == [text]


@pytest.mark.parametrize("alt", [None, "", "image 3", "ﾷ ﾷ", "...", "!!", "A", "3D", "π", "猫", "42",
                                 "Photo of the lab", "Диаграмма", PLACEHOLDER])
def test_placeholders_and_coverage_use_the_same_rule(alt):
    useless = is_useless_alt(alt) or (alt == PLACEHOLDER)
    assert useless == (_alt_kind(alt) != "real")


def test_the_solve_steps_keep_a_real_description(tmp_path, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", ["Bar chart of 2023 sales by region", None], marked=True)
    monkeypatch.setattr(solve_module, "STEPS", (solve_module.metadata, solve_module.placeholders,
                                                lambda state: {"validated": True, "validator_issues": []}))
    solve_module.solve({"working_pdf": path, "input_path": path, "notes": []})
    assert read_alts(path) == ["Bar chart of 2023 sales by region", PLACEHOLDER]
