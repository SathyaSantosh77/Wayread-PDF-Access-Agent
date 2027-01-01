import pikepdf
import pytest
from PIL import Image
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from pdfaccess.chart_model import BadModelAnswer, ModelTimeout, ModelUnavailable
from pdfaccess.describe import describe
from pdfaccess.errors_db import ErrorsDB
from pdfaccess.nodes import describe_charts as node
from pdfaccess.pdf_images import find_images

PLACEHOLDER = "Image on page {}. No description available yet."
BAR = {"type": "bar", "title": "T", "x_label": "Faculty", "y_label": "Students",
       "categories": ["Science", "Arts"], "values": [1200, 900]}


def make_pdf(path, pictures_per_page, figure_pages):
    """pictures_per_page: for each page, how many pictures to draw. figure_pages: page of each tagged Figure."""
    picture = ImageReader(Image.new("RGB", (60, 40), "steelblue"))
    pdf = canvas.Canvas(str(path), pagesize=letter)
    for count in pictures_per_page:
        pdf.drawString(72, 72, "some text")
        for index in range(count):
            pdf.drawImage(picture, 100, 150 + index * 200, width=200, height=120)
        pdf.showPage()
    pdf.save()
    with pikepdf.open(str(path), allow_overwriting_input=True) as doc:
        kids = []
        for page in figure_pages:
            elem = pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, Pg=doc.pages[page - 1].obj,
                                      Alt=pikepdf.String(PLACEHOLDER.format(page)))
            kids.append(doc.make_indirect(elem))
        top = doc.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                   K=pikepdf.Array(kids)))
        doc.Root.StructTreeRoot = doc.make_indirect(
            pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=pikepdf.Array([top])))
        doc.save(str(path))
    return str(path)


def state_for(path, **extra):
    state = {"working_pdf": path, "images": find_images(path), "agent_issues": [], "notes": []}
    state.update(extra)
    return state


def alts(path):
    with pikepdf.open(path) as doc:
        top = doc.Root.StructTreeRoot.K[0]
        return [str(kid.Alt) for kid in top.K]


def ids(result):
    return [issue["id"] for issue in result["agent_issues"]]


@pytest.fixture(autouse=True)
def unloads(monkeypatch):
    """Never ask a real Ollama to unload; count the requests instead."""
    calls = []
    monkeypatch.setattr(node, "unload_model", lambda **options: calls.append(options))
    return calls


@pytest.fixture
def ask(monkeypatch):
    """Replace the model call. Set ask.answers to a list: each item is a dict to return or an exception to raise."""
    class Fake:
        answers, calls = [], 0

        def __call__(self, image_bytes, **options):
            self.calls += 1
            self.options = options
            assert image_bytes.startswith(b"\x89PNG")
            answer = self.answers[self.calls - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer
    fake = Fake()
    monkeypatch.setattr(node, "ask_chart_data", fake)
    return fake


def test_no_pictures_means_the_model_is_never_contacted(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [0], [])
    assert node.describe_charts(state_for(path)) == {}
    assert ask.calls == 0


def test_switched_off_means_the_model_is_never_contacted(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    assert node.describe_charts(state_for(path, describe=False)) == {}
    assert ask.calls == 0


def test_a_picture_paired_with_a_figure_gets_an_ai_labelled_description(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [BAR]
    result = node.describe_charts(state_for(path))
    assert alts(path) == [describe(dict(BAR, verified=None))]      # a blank test picture: no printed numbers
    assert result["placeholders_pending"] == 0
    assert result["charts_described"] == 1
    assert "agent:chart-descriptions-pending" not in ids(result)
    assert any("AI" in note for note in result["notes"])


def test_the_chosen_model_and_host_are_passed_on(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [BAR]
    node.describe_charts(state_for(path, model="qwen2.5vl:7b", ollama_host="http://example:1"))
    assert ask.options == {"model": "qwen2.5vl:7b", "host": "http://example:1", "timeout": node.FIRST_CHART_TIMEOUT}


def test_model_not_available_keeps_the_placeholder_and_stops_asking(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [2], [1, 1])
    ask.answers = [ModelUnavailable("The model 'x' is not installed. Install it with: ollama pull x")]
    result = node.describe_charts(state_for(path))
    assert ask.calls == 1                                  # it did not try the second picture
    assert alts(path) == [PLACEHOLDER.format(1)] * 2
    assert "agent:chart-model-unavailable" in ids(result)
    assert "ollama pull x" in " ".join(i["description"] for i in result["agent_issues"])
    assert result["placeholders_pending"] == 2


def test_an_unusable_answer_keeps_that_placeholder_and_the_page_is_reported(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [BadModelAnswer("not json")]
    result = node.describe_charts(state_for(path))
    assert alts(path) == [PLACEHOLDER.format(1)]
    assert "agent:chart-not-read" in ids(result)


def test_a_picture_that_is_not_a_known_chart_type_keeps_its_placeholder(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "other"}]
    result = node.describe_charts(state_for(path))
    assert alts(path) == [PLACEHOLDER.format(1)]
    assert "agent:chart-type-unsupported" in ids(result)


def test_a_known_type_with_unusable_numbers_counts_as_not_read(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "bar", "categories": ["a"], "values": [1, 2]}]      # lengths do not match
    result = node.describe_charts(state_for(path))
    assert "agent:chart-not-read" in ids(result)


def test_different_counts_on_a_page_means_nothing_is_written_and_the_page_is_reported(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [2], [1])
    result = node.describe_charts(state_for(path))
    assert ask.calls == 0
    assert alts(path) == [PLACEHOLDER.format(1)]
    skipped = [i for i in result["agent_issues"] if i["id"] == "agent:chart-pages-skipped"]
    assert skipped and "1" in skipped[0]["description"]


def test_one_bad_picture_does_not_stop_the_good_one(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [2], [1, 1])
    ask.answers = [BadModelAnswer("no"), BAR]
    result = node.describe_charts(state_for(path))
    assert ask.calls == 2
    assert alts(path)[0] == PLACEHOLDER.format(1)
    assert alts(path)[1] == describe(dict(BAR, verified=None))
    assert result["placeholders_pending"] == 1


def test_an_unexpected_error_on_one_picture_skips_only_that_picture(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    ask.answers = [BAR, BAR]                               # the model is only reached for pictures 1 and 3
    real_crop, crops = node.crop_image, []

    def crop(pdf_path, picture):
        crops.append(picture["page"])
        if picture["page"] == 2:
            raise OSError("cannot identify image file")
        return real_crop(pdf_path, picture)
    monkeypatch.setattr(node, "crop_image", crop)
    result = node.describe_charts(state_for(path))
    assert crops == [1, 2, 3]                              # the error on page 2 did not stop page 3
    assert ask.calls == 2
    assert alts(path) == [describe(dict(BAR, verified=None)), PLACEHOLDER.format(2), describe(dict(BAR, verified=None))]
    assert result["placeholders_pending"] == 1
    assert result["failed_charts"] == [(2, node.STEP_CROP, "OSError", "cannot identify image file")]
    failed = [i for i in result["agent_issues"] if i["id"] == "agent:chart-failed"]
    assert failed and "page 2" in failed[0]["description"]


def test_an_error_while_writing_the_description_keeps_the_placeholder_and_goes_on(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [2], [1, 1])
    ask.answers = [BAR, BAR]
    real_write, writes = node.set_figure_description, []

    def write(pdf_path, objgen, sentence, **kwargs):
        writes.append(objgen)
        if len(writes) == 1:
            raise ValueError("broken structure element")
        return real_write(pdf_path, objgen, sentence, **kwargs)
    monkeypatch.setattr(node, "set_figure_description", write)
    result = node.describe_charts(state_for(path))
    assert len(writes) == 2                                # the second picture was still written
    assert alts(path) == [PLACEHOLDER.format(1), describe(dict(BAR, verified=None))]
    assert result["placeholders_pending"] == 1
    assert [(page, step, kind) for page, step, kind, _ in result["failed_charts"]] == [(1, node.STEP_WRITE, "ValueError")]


def test_a_failure_message_is_stored_without_file_paths_and_never_shown_to_the_user(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    message = "cannot open C:\\Users\\someone\\lecture.pdf " + "x" * 300

    def crop(pdf_path, picture):
        raise OSError(message)
    monkeypatch.setattr(node, "crop_image", crop)
    result = node.describe_charts(state_for(path))
    [(page, step, kind, description)] = result["failed_charts"]
    assert description.startswith("cannot open <file> ") and len(description) == 200
    assert "someone" not in description
    spoken = " ".join(i["description"] for i in result["agent_issues"]) + " ".join(result["notes"])
    assert "someone" not in spoken and "cannot open" not in spoken and "OSError" not in spoken


def test_writing_down_a_failure_can_never_fail_itself():
    class Unprintable(Exception):
        def __str__(self):
            raise RuntimeError("no text")
    assert node._short(Unprintable()) == "(no description)"


def test_model_not_available_after_a_good_picture_still_stops_the_rest(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    ask.answers = [BAR, ModelUnavailable("not running"), BAR]
    result = node.describe_charts(state_for(path))
    assert ask.calls == 2                                  # picture 3 was never sent to the model
    assert alts(path) == [describe(dict(BAR, verified=None)), PLACEHOLDER.format(2), PLACEHOLDER.format(3)]
    assert "agent:chart-model-unavailable" in ids(result)

def _damage_then_fail(pdf_path, *args, **kwargs):
    with open(pdf_path, "wb") as handle:                   # half a save: the file is now broken
        handle.write(b"%PDF-1.7 broken")
    raise OSError("disk full")


def test_a_save_that_breaks_the_file_halfway_is_undone(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2])
    ask.answers = [BAR, BAR]
    real_write, writes, before = node.set_figure_description, [], {}

    def write(pdf_path, objgen, sentence, **kwargs):
        writes.append(objgen)
        if len(writes) == 1:
            before["bytes"] = open(pdf_path, "rb").read()
            _damage_then_fail(pdf_path)
        return real_write(pdf_path, objgen, sentence, **kwargs)
    monkeypatch.setattr(node, "set_figure_description", write)
    seen = {}
    real_crop = node.crop_image

    def crop(pdf_path, picture):
        if picture["page"] == 2:
            seen["bytes"] = open(pdf_path, "rb").read()   # what the next picture starts from
        return real_crop(pdf_path, picture)
    monkeypatch.setattr(node, "crop_image", crop)
    result = node.describe_charts(state_for(path, work_dir=str(tmp_path)))
    assert seen["bytes"] == before["bytes"]                # put back exactly as it was before picture 1
    assert alts(path) == [PLACEHOLDER.format(1), describe(dict(BAR, verified=None))]
    assert [(page, step) for page, step, _, _ in result["failed_charts"]] == [(1, node.STEP_WRITE)]


def test_a_table_layer_that_breaks_the_file_halfway_is_undone(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    original = open(path, "rb").read()
    ask.answers = [{"type": "table"}]
    monkeypatch.setattr(node, "read_table", lambda image: (_table_with_geometry(), None))
    monkeypatch.setattr(node, "add_table_layer", _damage_then_fail)
    result = node.describe_charts(state_for(path, work_dir=str(tmp_path)))
    with pikepdf.open(path):                               # still a working PDF
        pass
    assert open(path, "rb").read() == original
    assert [(page, step) for page, step, _, _ in result["failed_charts"]] == [(1, node.STEP_TABLE_LAYER)]


def test_a_failure_before_any_save_never_puts_an_old_copy_back(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    original = open(path, "rb").read()
    (tmp_path / "before-chart.pdf").write_bytes(b"an older copy from another picture")

    def crop(pdf_path, picture):
        raise OSError("cannot identify image file")
    monkeypatch.setattr(node, "crop_image", crop)
    node.describe_charts(state_for(path, work_dir=str(tmp_path)))
    assert open(path, "rb").read() == original


def test_when_the_safety_copy_cannot_be_made_nothing_is_written(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2])
    ask.answers = [BAR, BAR]
    real_copy, copies = node.shutil.copyfile, []

    def copyfile(source, target):
        copies.append(source)
        if len(copies) == 1:
            raise OSError("no space left on device")
        return real_copy(source, target)
    monkeypatch.setattr(node.shutil, "copyfile", copyfile)
    result = node.describe_charts(state_for(path, work_dir=str(tmp_path)))
    assert alts(path) == [PLACEHOLDER.format(1), describe(dict(BAR, verified=None))]
    assert [page for page, _, _, _ in result["failed_charts"]] == [1]


def test_a_restore_that_fails_does_not_stop_the_run(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [BAR]
    real_copy = node.shutil.copyfile

    def copyfile(source, target):
        if str(source).endswith("before-chart.pdf"):
            raise OSError("file locked")
        return real_copy(source, target)
    monkeypatch.setattr(node.shutil, "copyfile", copyfile)
    monkeypatch.setattr(node, "set_figure_description", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full")))
    result = node.describe_charts(state_for(path, work_dir=str(tmp_path)))
    assert [page for page, _, _, _ in result["failed_charts"]] == [1]

def test_old_chart_issues_are_replaced_not_repeated(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "other"}]
    old = [{"id": "agent:chart-descriptions-pending", "source": "agent", "fixable": False, "count": 5, "description": "old"},
           {"id": "agent:form-field-labels", "source": "agent", "fixable": False, "count": 1, "description": "keep me"}]
    result = node.describe_charts(state_for(path, agent_issues=old))
    pending = [i for i in result["agent_issues"] if i["id"] == "agent:chart-descriptions-pending"]
    assert len(pending) == 1 and pending[0]["count"] == 1
    assert "agent:form-field-labels" in ids(result)


def test_the_node_is_part_of_the_graph_after_validation():
    from pdfaccess.graph import build_graph
    graph = build_graph().get_graph()
    names = set(graph.nodes)
    assert "describe_charts" in names
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("describe_charts", "caption_alts") in edges and ("caption_alts", "review_checks") in edges and ("review_checks", "report") in edges
    assert ("solve", "describe_charts") in edges   # solve ends with validate


def test_a_picture_of_a_table_is_described_from_the_grid_reader_not_the_models_guess(tmp_path, ask, monkeypatch):
    guess = {"type": "table", "title": "WRONG", "columns": ["Wrong"], "rows": [["guess"]]}
    read = {"type": "table", "title": "T", "columns": ["Process", "Done by"],
            "rows": [["Replication", ""], ["Translation", ""]]}
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [guess]
    monkeypatch.setattr(node, "read_table", lambda image: (read, None))
    result = node.describe_charts(state_for(path))
    assert alts(path) == [describe(read)]
    assert "WRONG" not in alts(path)[0] and "guess" not in alts(path)[0]
    assert result["charts_described"] == 1 and result["placeholders_pending"] == 0


def test_a_table_that_cannot_be_read_reliably_keeps_its_placeholder_and_says_why(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "table", "columns": ["A"], "rows": [["x"]]}]
    monkeypatch.setattr(node, "read_table", lambda image: (None, "no clear grid of lines was found in the picture"))
    result = node.describe_charts(state_for(path))
    assert alts(path)[0].startswith("Image on page")             # the honest placeholder, nothing guessed
    assert result["charts_described"] == 0 and result["placeholders_pending"] == 1
    reasons = [i["description"] for i in result["agent_issues"] if "table-unclear" in i["id"]]
    assert len(reasons) == 1 and "no clear grid" in reasons[0] and "page 1" in reasons[0]


def test_a_title_already_on_the_page_is_not_repeated_in_the_description(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    monkeypatch.setattr(node, "_page_text", lambda path, page, cache: "Figure 1: T")      # BAR's title is "T"... too short
    bar = dict(BAR, title="Students by faculty")
    monkeypatch.setattr(node, "_page_text", lambda path, page, cache: "Figure 1. Students by Faculty")
    ask.answers = [bar]
    node.describe_charts(state_for(path))
    assert alts(path) == [describe(dict(bar, verified=None), page_text="Figure 1. Students by Faculty")]
    assert "titled" not in alts(path)[0]


def test_the_page_text_is_read_once_per_page_and_a_broken_file_gives_nothing(tmp_path):
    cache = {}
    assert node._page_text(str(tmp_path / "missing.pdf"), 1, cache) == "" and 1 in cache


def test_a_drawing_in_a_table_is_reported_but_not_added_to_the_spoken_text(tmp_path, ask, monkeypatch):
    read = {"type": "table", "title": "", "columns": ["Process", "Done by"], "rows": [["Replication", ""]], "drawings": 2}
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "table"}]
    monkeypatch.setattr(node, "read_table", lambda image: (read, None))
    result = node.describe_charts(state_for(path))
    assert "drawing" not in alts(path)[0] and "symbol" not in alts(path)[0]
    texts = [i["description"] for i in result["agent_issues"] if "table-drawings" in i["id"]]
    assert len(texts) == 1 and "page 1" in texts[0] and "arrow" in texts[0]


def _table_with_geometry(drawings=0):
    return {"type": "table", "title": "T", "columns": ["A", "B"], "rows": [["x", "y"]], "drawings": drawings,
            "geometry": {"x_lines": [0, 1, 2], "y_lines": [0, 1, 2], "size": (2, 2)}}


def test_a_table_read_by_code_becomes_a_real_table_when_the_layer_can_be_added(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "table"}]
    calls = []
    monkeypatch.setattr(node, "read_table", lambda image: (_table_with_geometry(), None))
    monkeypatch.setattr(node, "add_table_layer", lambda *a: calls.append(a) or (True, None))
    result = node.describe_charts(state_for(path))
    assert len(calls) == 1 and result["charts_described"] == 1
    assert alts(path)[0].startswith("Image on page")          # the layer function owns the Alt now (it was mocked)
    assert any("real table" in n for n in result["notes"])


def test_when_the_layer_fails_the_long_description_is_used_and_the_reason_is_noted(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "table"}]
    monkeypatch.setattr(node, "read_table", lambda image: (_table_with_geometry(), None))
    monkeypatch.setattr(node, "add_table_layer", lambda *a: (False, "the page is rotated"))
    result = node.describe_charts(state_for(path))
    assert alts(path)[0].startswith("Table")                  # the words-only description is the fallback
    assert any("page 1" in n and "the page is rotated" in n for n in result["notes"])


def test_a_title_already_on_the_page_is_not_added_as_a_caption_either(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "table"}]
    seen = []
    monkeypatch.setattr(node, "_page_text", lambda path, page, cache: "Table 1. Results")
    monkeypatch.setattr(node, "read_table", lambda image: (dict(_table_with_geometry(), title="Table 1. Results"), None))
    monkeypatch.setattr(node, "add_table_layer", lambda p, f, pic, data: seen.append(data) or (True, None))
    node.describe_charts(state_for(path))
    assert seen[0]["title"] == ""


def test_each_described_chart_gets_a_verified_or_estimated_note_and_a_count(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2])
    ask.answers = [BAR, BAR]
    flags = iter([True, None])
    monkeypatch.setattr(node, "verify_chart",
                        lambda image, data: dict(data, verified=next(flags), verified_detail="2 of 2 values"))
    result = node.describe_charts(state_for(path))
    assert alts(path) == [describe(dict(BAR, verified=True)), describe(dict(BAR, verified=None))]
    assert "1 chart had every value checked against the numbers printed on it; 1 chart says its values are estimates." \
        in result["notes"]
    assert "Chart on page 1: verified against the printed numbers (2 of 2 values)." in result["notes"]
    assert "Chart on page 2: described with estimated values (2 of 2 values)." in result["notes"]


def test_an_unexpected_model_error_skips_only_that_picture(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2])
    ask.answers = [KeyError("values"), BAR]                # not ModelUnavailable or BadModelAnswer
    result = node.describe_charts(state_for(path))
    assert ask.calls == 2                                  # picture 2 was still tried
    assert alts(path) == [PLACEHOLDER.format(1), describe(dict(BAR, verified=None))]
    assert [(page, step, kind) for page, step, kind, _ in result["failed_charts"]] == [(1, node.STEP_MODEL, "KeyError")]


def test_an_error_while_checking_the_values_skips_only_that_picture(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [BAR]

    def verify(image, data):
        raise IndexError("list index out of range")
    monkeypatch.setattr(node, "verify_chart", verify)
    result = node.describe_charts(state_for(path))
    assert alts(path) == [PLACEHOLDER.format(1)]
    assert [(page, step, kind) for page, step, kind, _ in result["failed_charts"]] == [(1, node.STEP_CHECK, "IndexError")]


def test_an_error_while_writing_the_sentence_skips_only_that_picture(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [BAR]

    def broken_describe(data, page_text=""):
        raise TypeError("unsupported operand")             # ValueError would be caught earlier, as "not read"
    monkeypatch.setattr(node, "describe", broken_describe)
    result = node.describe_charts(state_for(path))
    assert alts(path) == [PLACEHOLDER.format(1)]
    assert [(page, step, kind) for page, step, kind, _ in result["failed_charts"]] == [(1, node.STEP_DESCRIBE, "TypeError")]


def _crop_fails_on_page_2(monkeypatch):
    real_crop = node.crop_image

    def crop(pdf_path, picture):
        if picture["page"] == 2:
            raise OSError(r"cannot identify image file C:\Users\someone\secret.png")
        return real_crop(pdf_path, picture)
    monkeypatch.setattr(node, "crop_image", crop)


def _failed_text(result):
    return [i for i in result["agent_issues"] if i["id"] == "agent:chart-failed"][0]["description"]


def test_a_failed_chart_gets_its_error_id_in_the_report(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    ask.answers = [BAR, BAR]
    _crop_fails_on_page_2(monkeypatch)
    result = node.describe_charts(state_for(path, errors_db=str(tmp_path / "db" / "errors.db")))
    assert "page 2 (while cutting the picture out of the page, CH-101)" in _failed_text(result)


def test_the_same_failure_in_two_runs_gets_the_same_id_and_only_safe_facts_are_stored(tmp_path, ask, monkeypatch):
    db_path = str(tmp_path / "errors.db")
    ask.answers = [BAR] * 4                                # two runs, two charts each
    _crop_fails_on_page_2(monkeypatch)
    for name in ("a.pdf", "b.pdf"):
        result = node.describe_charts(state_for(make_pdf(tmp_path / name, [1, 1, 1], [1, 2, 3]), errors_db=db_path))
        assert "CH-101" in _failed_text(result)
    db = ErrorsDB(db_path)
    assert db.conn.execute("SELECT id, step, error_type, times_seen FROM errors").fetchall() == [("CH-101", 1, "OSError", 2)]
    db.close()


def test_a_database_that_cannot_be_used_never_stops_the_run(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    ask.answers = [BAR, BAR]
    _crop_fails_on_page_2(monkeypatch)
    (tmp_path / "not-a-database.db").write_text("this is not a database")
    result = node.describe_charts(state_for(path, errors_db=str(tmp_path / "not-a-database.db")))
    assert result["charts_described"] == 2
    assert "page 2 (while cutting the picture out of the page)." in _failed_text(result)


def test_without_a_database_path_nothing_is_stored_and_there_is_no_id(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    ask.answers = [BAR, BAR]
    _crop_fails_on_page_2(monkeypatch)
    result = node.describe_charts(state_for(path))
    assert "CH-" not in _failed_text(result)


def test_a_model_timeout_skips_only_that_picture(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2])
    ask.answers = [ModelTimeout("The model did not answer within 120 seconds."), BAR]
    result = node.describe_charts(state_for(path))
    assert ask.calls == 2                                  # the second picture was still tried
    assert alts(path) == [PLACEHOLDER.format(1), describe(dict(BAR, verified=None))]
    assert result["charts_described"] == 1
    assert result["failed_charts"] == []                   # a timeout is not an unexpected error


def test_timeout_then_answer_then_timeout_keeps_going(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1, 1], [1, 2, 3, 4])
    late = ModelTimeout("The model did not answer within 120 seconds.")
    ask.answers = [late, BAR, late, BAR]
    result = node.describe_charts(state_for(path))
    assert ask.calls == 4                                  # an answer in between resets the count
    assert result["charts_described"] == 2


def test_two_timeouts_in_a_row_stop_the_other_pictures(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    late = ModelTimeout("The model did not answer within 120 seconds.")
    ask.answers = [late, late, BAR]
    result = node.describe_charts(state_for(path))
    assert ask.calls == 2                                  # picture 3 was never sent
    assert result["charts_described"] == 0
    assert any(i["id"] == "agent:chart-model-unavailable" for i in result["agent_issues"])


def test_the_report_lists_the_pages_that_timed_out(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    ask.answers = [BAR, ModelTimeout("The model did not answer within 120 seconds."), BAR]
    result = node.describe_charts(state_for(path, errors_db=str(tmp_path / "errors.db")))
    timeout = [i for i in result["agent_issues"] if i["id"] == "agent:chart-timeout"]
    assert timeout[0]["description"] == "The model took too long on 1 picture, so it keeps a placeholder: page 2 (CH-201)."
    assert timeout[0]["count"] == 1


def test_the_first_picture_waits_longer_while_the_model_loads(tmp_path, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    timeouts = []

    def ask(image_bytes, timeout, **options):
        timeouts.append(timeout)
        if len(timeouts) == 1:
            raise ModelTimeout("The model did not answer within 300 seconds.")
        return BAR
    monkeypatch.setattr(node, "ask_chart_data", ask)
    node.describe_charts(state_for(path))
    assert timeouts == [node.FIRST_CHART_TIMEOUT, node.CHART_TIMEOUT, node.CHART_TIMEOUT]   # even if the first timed out


def test_a_chart_with_no_data_gets_the_models_own_words_marked_as_not_checked(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "scatter", "points": [], "description": "Dots rising from left to right. Up to 40 units."}]
    result = node.describe_charts(state_for(path))
    assert alts(path) == ["AI description. Dots rising from left to right."]
    assert "agent:chart-ai-words-only" in ids(result) and "agent:chart-not-read" not in ids(result)


def test_a_picture_that_is_not_a_chart_gets_the_models_own_words(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "other", "description": "Project timeline from draft policy to final deadline."}]
    result = node.describe_charts(state_for(path))
    assert alts(path) == ["AI description. Project timeline from draft policy to final deadline."]
    assert "agent:chart-ai-words-only" in ids(result) and "agent:chart-type-unsupported" not in ids(result)


def test_a_chart_with_no_data_and_no_usable_words_keeps_its_placeholder(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "bar", "categories": [], "values": [], "description": "About 25 percent."}]
    result = node.describe_charts(state_for(path))
    assert alts(path) == [PLACEHOLDER.format(1)]
    assert "agent:chart-not-read" in ids(result)


def test_a_described_chart_starts_with_the_models_overview_then_our_sentence(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [dict(BAR, description="Sales rose every year.")]
    node.describe_charts(state_for(path))
    assert alts(path) == ["AI description. Sales rose every year. Details: "
                          + describe(dict(BAR, verified=None))]


def test_figures_still_to_do_follow_their_new_ids_after_a_save(tmp_path, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    figures = node.placeholder_figures(path)
    pairs = [({"page": f["page"]}, f) for f in figures]

    def add_table(path, objgen, picture, data):     # like the real one: the new table objects renumber the rest
        with pikepdf.open(path, allow_overwriting_input=True) as pdf:
            top = pdf.Root.StructTreeRoot.K[0]
            top.K[0].Alt = pikepdf.String("Picture of the table that follows.")
            rows = pikepdf.Array([pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.TR)) for _ in range(5)])
            top.K.insert(1, pdf.make_indirect(pikepdf.Dictionary(S=pikepdf.Name.Table, K=rows)))
            pdf.save(path)
        return True, None
    monkeypatch.setattr(node, "add_table_layer", add_table)
    stale = [f["objgen"] for f in figures[1:]]
    node._keep_ids(path, figures[0], pairs, node.add_table_layer, pairs[0][0], {})
    now = [f["objgen"] for f in node.placeholder_figures(path)]
    assert [f["objgen"] for f in figures[1:]] == now != stale        # pages 2 and 3 point at their own Figures again


def test_the_model_is_unloaded_every_few_charts_and_when_the_document_is_done(tmp_path, monkeypatch, unloads):
    path = make_pdf(tmp_path / "a.pdf", [1, 1, 1], [1, 2, 3])
    timeouts = []

    def ask(image_bytes, timeout, **options):
        timeouts.append((timeout, len(unloads)))
        return BAR
    monkeypatch.setattr(node, "ask_chart_data", ask)
    monkeypatch.setattr(node, "UNLOAD_EVERY", 2)
    node.describe_charts(state_for(path))
    # picture 3 comes after an unload, so it waits for the model to load again; one more unload at the end
    assert timeouts == [(node.FIRST_CHART_TIMEOUT, 0), (node.CHART_TIMEOUT, 0), (node.FIRST_CHART_TIMEOUT, 1)]
    assert len(unloads) == 2


def test_no_unload_when_the_model_was_never_asked(tmp_path, unloads):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    node.describe_charts(state_for(path, describe=False))
    assert unloads == []


def test_a_chart_gets_one_short_line_on_the_picture_and_its_description_as_a_paragraph(tmp_path, monkeypatch):
    written = []
    monkeypatch.setattr(node, "add_description_layer",
                        lambda path, objgen, picture, text, alt: written.append((text, alt)) or (True, None))
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    monkeypatch.setattr(node, "ask_chart_data", lambda image, **options: BAR)
    result = node.describe_charts(state_for(path))
    text, alt = written[0]
    assert text.startswith(describe(BAR)) and alt == "Bar chart: T. Details follow."    # the whole sentence, then the check note
    assert any("read as a paragraph right after the picture" in note for note in result["notes"])


def test_the_short_line_names_the_kind_and_the_title_or_axis():
    assert node._short_alt({"type": "line", "title": "Students."}) == "Line chart: Students. Details follow."
    assert node._short_alt({"type": "donut", "y_label": "Share"}) == "Pie chart: Share. Details follow."
    assert node._short_alt({"type": "bar", "x_label": "Mortgage to GDP rate"}) == "Bar chart: Mortgage to GDP rate. Details follow."
    assert node._short_alt({"type": "radar"}) == "Picture. Details follow."
    assert node._short_alt({"type": "other", "title": "Amended project timeline"}) == "Picture: Amended project timeline. Details follow."


def test_a_picture_described_only_in_the_models_words_is_not_called_estimated(tmp_path, ask, monkeypatch):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])
    ask.answers = [{"type": "other", "description": "Project timeline from draft policy to final deadline."}]
    monkeypatch.setattr(node, "verify_chart", lambda image, data: dict(data, verified=False, verified_detail="0 of 4 values"))
    result = node.describe_charts(state_for(path))
    assert not any("estimated values" in note for note in result["notes"])
    assert any(i["id"] == "agent:chart-ai-words-only" and "1 picture" in i["description"] for i in result["agent_issues"])


def test_a_picture_that_already_has_a_real_description_does_not_skip_its_page(tmp_path, ask):
    # page 1: the author's chart (real alt) and a picture still waiting (placeholder), each in its own Figure
    from test_carry_over import make_pdf as make_marked_pdf, alts as marked_alts
    path = make_marked_pdf(tmp_path / "a.pdf", [(1, (100, 500, 200, 120), "Bar chart of students by year.", "Figure"),
                                                (1, (100, 150, 200, 120), PLACEHOLDER.format(1), "Figure")])
    ask.answers = [BAR]
    result = node.describe_charts(state_for(path))
    assert marked_alts(path)[0] == "Bar chart of students by year."       # the author's words, untouched
    assert marked_alts(path)[1] != PLACEHOLDER.format(1)                  # the waiting one got described
    assert "agent:chart-pages-skipped" not in ids(result)
    assert not any(note.startswith("Matching skipped page") for note in result["notes"])


def test_each_figure_to_review_gets_its_own_line(tmp_path, ask):
    path = make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2])
    ask.answers = [{"type": "other", "description": "Project timeline from draft policy to final deadline."},
                   {"type": "other"}]
    result = node.describe_charts(state_for(path))
    assert [(page, why) for page, *_, why in result["review"]] == [(1, "AI description to check"), (2, node.UNCHECKABLE)]


def test_a_review_line_gives_the_printed_page_when_it_differs(tmp_path):
    # a cover and a contents page (i, ii), then the pages are printed 1, 2, 3
    path = str(tmp_path / "labels.pdf")
    with pikepdf.new() as pdf:
        for _ in range(5):
            pdf.add_blank_page()
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=pikepdf.Array([0, pikepdf.Dictionary(S=pikepdf.Name.r),
                                                                     2, pikepdf.Dictionary(S=pikepdf.Name.D)]))
        pdf.save(path)
    assert [line[:2] for line in node._where(path, [(2, 0, "x"), (5, 0, "y")])] == [(2, "ii"), (5, "3")]
    plain = make_pdf(tmp_path / "plain.pdf", [1], [1])
    assert node._where(plain, [(1, 0, "x")])[0][:3] == (1, None, None)


def test_a_review_line_names_the_last_heading_above_the_figure(tmp_path):
    from test_carry_over_headings import make_pdf as make_text_pdf
    # headings at the top of page 1 (y=740) and lower down on page 2 (y=710); top is measured from the page top
    path = make_text_pdf(tmp_path / "h.pdf", [(1, "H1", "Screen reader use"), (2, "P", "Intro"),
                                             (2, "H2", "Amended timeline")], pages=2)
    review = [(1, 10, "a"), (1, 300, "b"), (2, 20, "c"), (2, 300, "d")]
    assert [line[2] for line in node._where(path, review)] == \
        ["", "Screen reader use", "Screen reader use", "Amended timeline"]


def test_a_review_line_says_where_the_figure_sits_and_which_one_it_is(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [1], [1])              # a letter page: 792 points high
    two = [{"page": 1, "top": 100.0}, {"page": 1, "top": 500.0}]
    assert [line[3:5] for line in node._where(path, [(1, 100.0, "x"), (1, 500.0, "y")], two)] == \
        [("first", "near the top"), ("second", "in the middle")]
    assert node._where(path, [(1, 700.0, "x")], two[:1])[0][3:5] == (None, "near the bottom")


def test_two_timelines_on_one_page_only_the_one_without_words_is_flagged(tmp_path, ask):
    # Sega's case: on one page, the author described timeline A but not timeline B (the revised deadline)
    from test_carry_over import make_pdf as make_marked_pdf, alts as marked_alts
    words = "Original timeline: draft policy in March, final deadline in December 2026."
    path = make_marked_pdf(tmp_path / "a.pdf", [(1, (80, 480, 450, 160), words, "Figure"),
                                                (1, (80, 250, 450, 160), PLACEHOLDER.format(1), "Figure")])
    ask.answers = [{"type": "other", "title": "Revised deadline", "description": "Revised timeline ending with the new deadline."}]
    result = node.describe_charts(state_for(path))
    assert marked_alts(path)[0] == words                                   # the author's words, untouched
    assert "Revised" in marked_alts(path)[1]                               # B is described, not left as a placeholder
    [(page, _, _, which, _, why)] = result["review"]                      # one line, for the second timeline
    assert (page, which, why) == (1, "second", "AI description to check")


def test_an_unusable_answer_is_stored_with_its_kind(tmp_path, ask):
    db_path = str(tmp_path / "errors.db")
    path = make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2])
    ask.answers = [BadModelAnswer("cut", "cut off"), BadModelAnswer("no json", "not JSON")]
    result = node.describe_charts(state_for(path, errors_db=db_path))
    db = ErrorsDB(db_path)
    rows = db.conn.execute("SELECT id, step, error_type FROM errors ORDER BY id").fetchall()
    db.close()
    assert rows == [("CH-201", 2, "BadModelAnswer (cut off)"), ("CH-202", 2, "BadModelAnswer (not JSON)")]
    text = [i for i in result["agent_issues"] if i["id"] == "agent:chart-not-read"][0]["description"]
    assert "(CH-201, CH-202)" in text


def _rows(db_path):
    db = ErrorsDB(db_path)
    try:
        return db.conn.execute("SELECT id, step, error_type, times_seen FROM errors ORDER BY id").fetchall()
    finally:
        db.close()


def test_not_a_chart_type_an_unreadable_table_and_a_skipped_page_are_stored(tmp_path, ask, monkeypatch):
    db_path = str(tmp_path / "errors.db")
    ask.answers = [{"type": "other"}, {"type": "other"}, {"type": "table"}]     # the fake answers in turn, across runs
    node.describe_charts(state_for(make_pdf(tmp_path / "a.pdf", [1, 1], [1, 2]), errors_db=db_path))
    monkeypatch.setattr(node, "read_table", lambda image: (None, "no clear grid of lines was found in the picture"))
    node.describe_charts(state_for(make_pdf(tmp_path / "b.pdf", [1], [1]), errors_db=db_path))
    node.describe_charts(state_for(make_pdf(tmp_path / "c.pdf", [2], [1]), errors_db=db_path))
    assert _rows(db_path) == [("CH-101", 1, "SkippedByMatching", 1), ("CH-301", 3, "TableUnreadable", 1),
                              ("CH-401", 4, "NotAChartType", 2)]


def test_an_ollama_http_error_is_stored_with_its_code(tmp_path, ask):
    db_path = str(tmp_path / "errors.db")
    ask.answers = [ModelUnavailable("Ollama answered with an error (code 500).", 500)]
    node.describe_charts(state_for(make_pdf(tmp_path / "a.pdf", [1], [1]), errors_db=db_path))
    assert _rows(db_path) == [("CH-201", 2, "OllamaHTTP500", 1)]
