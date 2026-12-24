import csv
import os

import pikepdf
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from pdfaccess import batch, cli


def tagged_pdf(path, kinds, lang="en-US", title="A title", th=True):
    """A tiny PDF whose structure tree holds the given element kinds, for example ["H1", "Table", "Figure"]."""
    pdf = canvas.Canvas(str(path), pagesize=letter)
    pdf.drawString(72, 72, "x")
    pdf.showPage()
    pdf.save()
    with pikepdf.open(str(path), allow_overwriting_input=True) as doc:
        children = []
        for kind in kinds:
            elem = pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name("/" + kind))
            if kind == "Table":
                cell = pikepdf.Name.TH if th else pikepdf.Name.TD
                row = doc.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.TR, K=pikepdf.Array(
                    [doc.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=cell))])))
                elem.K = pikepdf.Array([row])
            children.append(doc.make_indirect(elem))
        top = doc.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.Document,
                                                   K=pikepdf.Array(children)))
        doc.Root.StructTreeRoot = doc.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructTreeRoot, K=pikepdf.Array([top])))
        if lang:
            doc.Root.Lang = pikepdf.String(lang)
        if title:
            doc.docinfo["/Title"] = title
        elif "/Title" in doc.docinfo:
            del doc.docinfo["/Title"]                      # reportlab adds a default title; remove it
        doc.save(str(path))
    return str(path)


def test_structure_stats_counts_what_is_really_in_the_file(tmp_path):
    path = tagged_pdf(tmp_path / "a.pdf", ["H1", "H2", "P", "Table", "Table", "Figure"])
    stats = batch.structure_stats(path)
    assert stats == {"language_set": True, "title_set": True, "headings": 2, "tables": 2, "tables_with_headers": 2, "figures": 1}


def test_a_table_without_header_cells_is_counted_but_not_as_having_headers(tmp_path):
    path = tagged_pdf(tmp_path / "a.pdf", ["Table"], th=False)
    stats = batch.structure_stats(path)
    assert stats["tables"] == 1 and stats["tables_with_headers"] == 0


def test_missing_language_and_title_are_reported_as_not_set(tmp_path):
    path = tagged_pdf(tmp_path / "a.pdf", ["P"], lang=None, title=None)
    stats = batch.structure_stats(path)
    assert stats["language_set"] is False and stats["title_set"] is False


def test_an_untagged_file_has_zero_everything(tmp_path):
    path = str(tmp_path / "plain.pdf")
    canvas.Canvas(path, pagesize=letter).save()
    stats = batch.structure_stats(path)
    assert stats["headings"] == 0 and stats["tables"] == 0 and stats["figures"] == 0


def test_find_pdfs_skips_our_own_output_and_other_file_types(tmp_path):
    (tmp_path / "sub").mkdir()
    for name in ["a.pdf", "B.PDF", "a (accessible).pdf", "notes.txt", "sub/c.pdf"]:
        (tmp_path / name).write_bytes(b"x")
    names = sorted(os.path.relpath(p, tmp_path) for p in batch.find_pdfs(str(tmp_path)))
    assert names == ["B.PDF", "a.pdf", os.path.join("sub", "c.pdf")]
    flat = sorted(os.path.basename(p) for p in batch.find_pdfs(str(tmp_path), recursive=False))
    assert flat == ["B.PDF", "a.pdf"]


def test_one_failing_file_never_stops_the_others(tmp_path):
    for name in ["good.pdf", "bad.pdf"]:
        (tmp_path / name).write_bytes(b"x")
    done = tagged_pdf(tmp_path / "out.pdf", ["H1"])

    def runner(path, out_dir, **options):
        if "bad" in path:
            raise ValueError("This PDF is password protected.")
        return {"output_pdf": done, "validated": True, "pages": 1, "images": [{}], "charts_described": 1,
                "placeholders_pending": 0, "agent_issues": [], "drawn_chart_pages": [], "scanned_pages": [], "ocr_pages": []}

    rows = batch.run_batch(str(tmp_path), str(tmp_path / "out"), runner)
    by_name = {r["file"]: r for r in rows}
    assert by_name["good.pdf"]["status"] == "done" and by_name["good.pdf"]["headings"] == 1
    assert by_name["bad.pdf"]["status"].startswith("error: This PDF is password protected")


def test_options_and_progress_reach_the_runner(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"x")
    seen, messages = {}, []

    def runner(path, out_dir, **options):
        seen.update(options)
        raise ValueError("stop")

    batch.run_batch(str(tmp_path), "out", runner, progress=messages.append, describe=False, model="m")
    assert seen == {"describe": False, "model": "m"} and messages == ["1 of 1: a.pdf"]


def test_every_row_says_which_code_and_model_made_it(tmp_path, monkeypatch):
    (tmp_path / "a.pdf").write_bytes(b"x")
    monkeypatch.setattr(batch, "_commit", lambda: "abc1234")

    def runner(path, out_dir, **options):
        raise ValueError("stop")

    row = batch.run_batch(str(tmp_path), "out", runner, model="m")[0]
    assert (row["commit"], row["version"], row["model"]) == ("abc1234", batch.__version__, "m")
    assert batch.run_batch(str(tmp_path), "out", runner)[0]["model"] == batch.DEFAULT_MODEL
    assert {"commit", "version", "model"} <= set(batch.COLUMNS)
    assert batch.run_batch(str(tmp_path), "out", runner, describe=False)[0]["model"] == ""     # charts off: no model used


def test_issues_left_lists_the_ids_only(tmp_path):
    done = tmp_path / "done.pdf"
    tagged_pdf(done, ["H1"])
    state = {"output_pdf": str(done), "validated": False,
             "validator_issues": [{"id": "verapdf:7.21.7-1", "description": "Text of the document"}],
             "agent_issues": [{"id": "agent:chart-descriptions-pending", "description": "Page 3"}]}
    row = batch.row_for(str(tmp_path / "a.pdf"), state, 1.0)
    assert row["issues_left"] == "verapdf:7.21.7-1;agent:chart-descriptions-pending"
    assert batch.row_for(str(tmp_path / "a.pdf"), {"output_pdf": str(done), "validated": True}, 1.0)["issues_left"] == ""
    assert "issues_left" in batch.COLUMNS


def rows_for_table():
    base = {"status": "done", "seconds": 10.0, "pages": 3, "validated": True, "language_set": True, "title_set": True,
            "headings": 2, "tables": 2, "tables_with_headers": 1, "figures": 2, "pictures_found": 2, "described": 1,
            "placeholders_left": 1, "pages_skipped": 0, "drawn_chart_pages": 1, "scanned_pages": 0, "ocr_pages": 0}
    return [dict(base, file="a.pdf"), dict(base, file="b.pdf", validated=False, described=0, placeholders_left=2),
            {"file": "c.pdf", "status": "error: boom", "seconds": 1.0}]


def test_the_summary_table_has_real_counts_and_percentages():
    table = batch.summary_table(rows_for_table())
    assert "2 of 3 (67%); 1 failed" in table                     # files
    assert "1 of 2 checked (50%)" in table                       # PDF/UA
    assert "2 of 4 (50%)" in table                               # tables with headers
    assert "1 of 4 found (25%); 3 placeholders left" in table    # pictures


def test_the_table_does_not_crash_on_an_empty_run():
    table = batch.summary_table([])
    assert "0 of 0" in table and "n/a" in table


def test_results_are_written_as_csv_and_markdown(tmp_path):
    csv_path, table_path = batch.write_results(rows_for_table(), str(tmp_path / "out"))
    with open(csv_path, encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert [r["file"] for r in rows] == ["a.pdf", "b.pdf", "c.pdf"]
    assert rows[2]["status"] == "error: boom"
    assert open(table_path, encoding="utf-8").read().startswith("# pdfaccess results")


def test_the_batch_command_runs_a_folder_and_reports(monkeypatch, tmp_path, capsys):
    (tmp_path / "a.pdf").write_bytes(b"x")
    done = tagged_pdf(tmp_path / "out.pdf", ["H1"])
    monkeypatch.setattr(cli, "run", lambda path, out_dir=None, **o: {
        "output_pdf": done, "validated": True, "pages": 1, "images": [], "agent_issues": []})
    code = cli.main(["batch", str(tmp_path), "--no-describe"])
    out = capsys.readouterr().out
    assert code == 0 and "| Category |" in out and os.path.exists(tmp_path / "accessible" / "summary.md")


def test_the_batch_command_says_when_the_folder_is_missing(capsys):
    assert cli.main(["batch", "no-such-folder"]) == 1
    assert capsys.readouterr().out.startswith("Something went wrong.")
