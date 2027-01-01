"""Node: write real descriptions for charts that are stored as pictures.

For each picture that can be safely paired with a Figure label:
  crop the picture -> ask the local vision model for DATA -> our code writes the sentence
  -> write the sentence into the Figure's /Alt.

Anything that goes wrong for a picture leaves its honest placeholder in place and adds a line to the report.
Nothing is ever guessed: no safe pairing, no description.
"""
import os
import re
import shutil

import pikepdf

from ..chart_check import verify_chart
from ..chart_model import UNLOAD_EVERY, BadModelAnswer, ModelTimeout, ModelUnavailable, ask_chart_data, unload_model
from ..describe import _already_on_the_page, ai_description, describe, short_description
from ..errors_db import ErrorsDB
from ..matching import match_pictures, _inside
from ..pdf_images import crop_image
from ..table_grid import read_table
from ..table_layer import add_description_layer, add_table_layer
from .carry_over import read_figures, has_real_alt
from .placeholders import placeholder_figures, set_figure_description
from .validate import validate

PENDING_ID = "agent:chart-descriptions-pending"
DETAILS = "Details:"     # where the model's unchecked words end and our sentence begins
SUPPORTED_TYPES = {"bar", "line", "pie", "donut", "scatter", "table"}
CHART_TIMEOUT = 120                                  # seconds the model may take for one picture
FIRST_CHART_TIMEOUT = 300                            # the first picture also waits for the model to load into memory

# The six steps one picture goes through, in order. `step` in the loop holds the one running now,
# so a failure can say where it happened.
STEP_CROP = 1          # cut the picture out of the page
STEP_MODEL = 2         # ask the vision model for the data
STEP_CHECK = 3         # read a table ourselves, or check a chart's numbers against the picture
STEP_DESCRIBE = 4      # read the page text and write the sentence
STEP_TABLE_LAYER = 5   # tables only: give the screen reader a real table
STEP_WRITE = 6         # save the sentence into the Figure
STEP_NAMES = {STEP_CROP: "cutting the picture out of the page", STEP_MODEL: "reading the chart with the model",
              STEP_CHECK: "checking the values", STEP_DESCRIBE: "writing the sentence",
              STEP_TABLE_LAYER: "adding the real table", STEP_WRITE: "saving the description"}
# Windows (C:\...) or Unix (/home/.../...) paths inside an error message: they can hold the user's name.
FILE_PATH = re.compile(r"[A-Za-z]:[\\/][^\s'\"]*|/(?:[^\s/'\"]+/)+[^\s'\"]*")


def _n(count, one, many):
    return f"{count} {one if count == 1 else many}"


def _pages(pages):
    return ", ".join(str(p) for p in sorted(set(pages)))


def _no_data(data):
    """True when the model's answer holds no values at all (no bars, points, slices or rows)."""
    return not any(data.get(key) for key in ("values", "series", "points", "labels", "rows"))


def _issue(issue_id, description, count):
    return {"id": issue_id, "source": "agent", "fixable": False, "count": count, "description": description}


def _short(error):
    """The error's own text, for the developer only: file paths hidden, at most 200 characters. Never raises."""
    try:
        return FILE_PATH.sub("<file>", str(error))[:200]
    except Exception:
        return "(no description)"


def _error_id(db_path, step, error_type):
    """The failure's id from the local error database (e.g. CH-101), or None. The database never stops the run."""
    if not db_path:
        return None
    try:
        if os.path.dirname(db_path):
            os.makedirs(os.path.dirname(db_path), exist_ok=True)
        db = ErrorsDB(db_path)
        try:
            return db.get_or_create(step, error_type)
        finally:
            db.close()
    except Exception:
        return None


def _page_text(path, page, cache):
    """The real text of one page ('' when there is none or it cannot be read). Used to avoid saying a title twice."""
    if page not in cache:
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                cache[page] = pdf.pages[page - 1].extract_text() or ""
        except Exception:
            cache[page] = ""
    return cache[page]


NOT_READ = "no description (the model's answer was unusable)"
UNCHECKABLE = "no description (this kind of picture cannot be checked)"
ORDINALS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]


KINDS = {"bar": "Bar chart", "line": "Line chart", "pie": "Pie chart", "donut": "Pie chart", "scatter": "Scatter chart",
         "table": "Table"}


def _short_alt(data):
    """One line for the Figure itself: a screen reader says "graphic" before every line of a long alt."""
    kind = KINDS.get(str(data.get("type", "")).lower(), "Picture")      # a timeline or photo is not called a chart
    name = str(data.get("title") or data.get("y_label") or data.get("x_label") or "").strip().rstrip(".")
    return f"{kind}: {name}. Details follow." if name else f"{kind}. Details follow."


def _keep_ids(path, figure, pairs, write, *args, **options):
    """write(path, objgen, ...), then point the Figures still to do at their new ids: saving new objects can
    renumber the other objects in the file, so an id taken before the save may name nothing afterwards."""
    before = [f["objgen"] for f in placeholder_figures(path)]
    done, why = write(path, figure["objgen"], *args, **options)
    if done:
        after = [f["objgen"] for f in placeholder_figures(path)]
        old = [objgen for objgen in before if objgen != figure["objgen"]]     # the same Figures, in the same order
        if len(old) == len(after):
            moved = dict(zip(old, after))
            for _picture, other in pairs:
                other["objgen"] = moved.get(other["objgen"], other["objgen"])
    return done, why


def _headings(path):
    """Every heading tag in reading order as (page, top, text), top measured from the top of the page."""
    from .carry_over import read_headings
    headings = read_headings(path)
    return [(h["page"], h["top"], h["text"]) for h in headings]   


def _where(path, review, images=()):
    """(page, top, why) -> (page, printed, heading, which, place, why) for the report.
    printed: the page number printed on the paper (from /PageLabels) when it differs from the viewer's page, else
             None. A cover and a contents page make viewer page 5 the printed 3.
    heading: the last heading above the figure, "" when the figure comes before the first heading, None when the
             file has no headings at all.
    which:   "second" when the page has more than one picture, else None.
    place:   where on the page ("near the top", "in the middle", "near the bottom"). For "which" every picture counts, also ones that already have the
             author's words, because the reader sees them all."""
    if not review:
        return []
    with pikepdf.open(path) as pdf:
        labels = {page: pdf.pages[page - 1].label for page, _, _ in review}
        heights = {page: float(pdf.pages[page - 1].mediabox[3] - pdf.pages[page - 1].mediabox[1]) for page, _, _ in review}
    headings = _headings(path)
    lines = []
    for page, top, why in review:
        above = [text for h_page, h_top, text in headings if (h_page, h_top) < (page, top)]
        heading = (above[-1] if above else "") if headings else None
        if heading and len(heading) > 60:
            heading = heading[:59].rstrip() + "\u2026"
        on_page = [pic for pic in images if pic["page"] == page]
        place = ("near the top" if top < heights[page] / 3 else
                 "in the middle" if top < 2 * heights[page] / 3 else "near the bottom")
        before = sum(1 for pic in on_page if pic["top"] < top - 1)
        which = (ORDINALS[before] if before < len(ORDINALS) else f"number {before + 1}") if len(on_page) > 1 else None
        lines.append((page, labels[page] if labels[page] != str(page) else None, heading, which, place, why))
    return lines


def describe_charts(state):
    path = state["working_pdf"]
    images = state.get("images", [])
    if state.get("describe") is False or not images:
        return {}                                   # nothing to do: do not even contact the model

    figures = placeholder_figures(path)
    known = {figure["objgen"]: figure for figure in read_figures(path)}
    for figure in figures:
        if known.get(figure["objgen"], {}).get("marked"):            # where its pictures are; None for a drawing
            figure["rect"] = known[figure["objgen"]]["rect"]
    waiting = {figure["objgen"] for figure in figures}
    done = [figure for figure in known.values() if figure["objgen"] not in waiting and figure["rect"] and has_real_alt(figure["alt"])]
    images = [pic for pic in images if not any(pic["page"] == figure["page"] and _inside(pic, figure["rect"]) for figure in done)]
    pairs, skipped_pages = match_pictures(images, figures)
    for _ in skipped_pages:                          # matching comes before cutting the picture out, so step 1
        _error_id(state.get("errors_db"), STEP_CROP, "SkippedByMatching")

    options = {}
    if state.get("model"):
        options["model"] = state["model"]
    if state.get("ollama_host"):
        options["host"] = state["ollama_host"]

    described = 0
    review = []                                      # (page, why) for each figure a person should look at
    texts = {}                                       # page number -> its real text, read only when needed
    bad_ids = []                                      # error ids of unusable answers, in the order of not_read
    not_read, unsupported, ai_only = [], [], []         # ai_only: no data, so only the model's own words
    table_unclear = []                               # (page, reason): a table we refused to describe
    table_drawings = []                              # pages of tables with a drawing or arrow we do not describe
    checked = {True: [], False: [], None: []}         # verified flag -> pages of described charts
    real_tables = 0                                  # table pictures turned into real tables
    layer_failed = []                                # (page, reason): described in words instead
    as_text = []                                     # pages whose description is a paragraph after the picture
    text_failed = []                                 # (page, reason): the description stays in the picture's alt
    notes_per_chart = []                             # one line per described chart: verified or estimated
    failed_charts = []                               # (page, step, error type, description): failed in one of the six steps
    error_ids = []                                   # the id of each failed chart in the error database, or None
    timed_out = []                                   # (page, error id): the model did not answer this picture in time
    timeouts_in_a_row = 0                            # two in a row means the model is stuck: stop asking it
    asked = 0                                        # pictures sent to the model (the first after a load waits longer)
    unavailable = None
    # A safety copy of the PDF, made just before a picture's first save (steps 5 and 6 write to the file in place).
    # One name, overwritten for every picture, so there is never more than one copy.
    backup = os.path.join(state.get("work_dir") or os.path.dirname(path), "before-chart.pdf")
    for picture, figure in pairs:
        copied = False                               # True once THIS picture has made its safety copy
        try:
            step = STEP_CROP
            image = crop_image(path, picture)
            step = STEP_MODEL
            asked += 1
            fresh = asked % UNLOAD_EVERY == 1                # the model must be loaded first: wait longer
            if fresh and asked > 1:                          # give Ollama's growing memory back now and then
                unload_model(**options)
            timeout = FIRST_CHART_TIMEOUT if fresh else CHART_TIMEOUT
            data = ask_chart_data(image, timeout=timeout, **options)
            timeouts_in_a_row = 0
            if str(data.get("type", "")).lower() == "table":
                # The model only told us "this is a table". Its guess at the rows and words is thrown away:
                # the grid comes from the lines in the picture and the words from OCR (see table_grid.py).
                step = STEP_CHECK
                data, reason = read_table(image)
                if data is None:
                    table_unclear.append((picture["page"], reason))
                    _error_id(state.get("errors_db"), STEP_CHECK, "TableUnreadable")
                    continue
                if data.get("drawings"):
                    table_drawings.append(picture["page"])
            else:
                step = STEP_CHECK
                data = verify_chart(image, data)          # are the numbers printed on the chart? (never raises)
            step = STEP_DESCRIBE
            page_text = _page_text(path, picture["page"], texts)
            try:
                sentence = describe(data, page_text=page_text)
                if not data.get("geometry"):
                    sentence = short_description(data, page_text) or sentence     # many bars: the shape, not every value
                overview = ai_description(data.get("description"), data.get("printed") or ())
                if overview:                             # the model's own words first, then the numbers we wrote
                    sentence = f"{overview} {DETAILS} {sentence}"
            except ValueError:
                kind = str(data.get("type", "")).lower()
                empty = kind not in SUPPORTED_TYPES or _no_data(data)   # no writer for this kind, or a chart with no values
                sentence = ai_description(data.get("description"), data.get("printed") or ()) if empty else None
                if sentence is None:                     # no data and no usable words: the placeholder stays
                    (not_read if kind in SUPPORTED_TYPES else unsupported).append(picture["page"])
                    if kind in SUPPORTED_TYPES:
                        bad_ids.append(_error_id(state.get("errors_db"), STEP_MODEL, "BadModelAnswer (empty data)"))
                    else:
                        _error_id(state.get("errors_db"), STEP_DESCRIBE, "NotAChartType")
                    review.append((picture["page"], picture.get("top", 0), NOT_READ if kind in SUPPORTED_TYPES else UNCHECKABLE))
                    continue
                ai_only.append(picture["page"])
                review.append((picture["page"], picture.get("top", 0), "AI description to check"))
                data.pop("verified", None)               # only the model's words are written, so no values to call estimated
            shutil.copyfile(path, backup)
            copied = True
            if data.get("geometry"):
                # A table we read ourselves: give the screen reader a real table (best), else the long description.
                layered = dict(data, title="") if _already_on_the_page(data.get("title", ""), page_text) else data
                step = STEP_TABLE_LAYER
                done, why = _keep_ids(path, figure, pairs, add_table_layer, picture, layered)
                if done:
                    real_tables += 1
                    described += 1
                    continue
                layer_failed.append((picture["page"], why))
            step = STEP_WRITE
            written, why = _keep_ids(path, figure, pairs, add_description_layer, picture, sentence, _short_alt(data))
            if written:
                as_text.append(picture["page"])
            else:
                text_failed.append((picture["page"], why))
                set_figure_description(path, figure["objgen"], sentence, ai_written=True)   # marked in the file, not spoken
            described += 1
            if "verified" in data:
                checked[data["verified"]].append(picture["page"])
                word = "verified against the printed numbers" if data["verified"] else "described with estimated values"
                notes_per_chart.append(f"Chart on page {picture['page']}: {word} ({data.get('verified_detail', '')}).")
        except ModelUnavailable as error:
            if getattr(error, "code", None):            # Ollama answered with an HTTP error: keep its code
                _error_id(state.get("errors_db"), STEP_MODEL, f"OllamaHTTP{error.code}")
            unavailable = error
            break                                    # the model is not there: do not try the other pictures
        except ModelTimeout:
            # the model is there but too slow on this picture: keep its placeholder and try the next one
            timed_out.append((picture["page"], _error_id(state.get("errors_db"), STEP_MODEL, "ModelTimeout")))
            review.append((picture["page"], picture.get("top", 0), "no description (the model took too long)"))
            timeouts_in_a_row += 1
            if timeouts_in_a_row == 2:
                unavailable = ModelUnavailable("The model did not answer two pictures in a row, so the rest were skipped.")
                break
            continue
        except BadModelAnswer as error:
            not_read.append(picture["page"])
            bad_ids.append(_error_id(state.get("errors_db"), STEP_MODEL, f"BadModelAnswer ({getattr(error, 'kind', 'other')})"))
            review.append((picture["page"], picture.get("top", 0), NOT_READ))
            continue
        except Exception as error:
            # Anything else that goes wrong for this picture (any of the six steps): keep its placeholder,
            # write down where and what failed, and go on with the next picture.
            failed_charts.append((picture["page"], step, type(error).__name__, _short(error)))
            error_ids.append(_error_id(state.get("errors_db"), step, type(error).__name__))
            if copied:                               # a save may have broken the file halfway: put the copy back
                try:
                    shutil.copyfile(backup, path)
                except Exception:
                    pass                             # never let the undo itself stop the run
            continue

    if asked:
        unload_model(**options)                      # the document is done: give the memory back
    # rebuild every chart issue from what is true now, so running twice never lists one twice
    issues = [i for i in state.get("agent_issues", []) if not i["id"].startswith("agent:chart-")]
    notes = []
    remaining = len(placeholder_figures(path))
    if remaining:
        issues.append(_issue(PENDING_ID, f"{_n(remaining, 'image or chart has', 'images or charts have')} "
                                         "a placeholder instead of a real description.", remaining))
    if unavailable is not None:
        issues.append(_issue("agent:chart-model-unavailable",
                             f"Picture descriptions were not written. {unavailable}", len(pairs)))
        notes.append("Picture descriptions were skipped because the vision model could not be used.")
    for page in skipped_pages:                                       # why each page was skipped, for the developer
        here = [figure for figure in figures if figure["page"] == page]
        pictures = _n(sum(1 for pic in images if pic["page"] == page), "picture", "pictures")
        empty = sum(1 for figure in here if "rect" in figure and figure["rect"] is None)
        notes.append(f"Matching skipped page {page}: {pictures}, {_n(len(here), 'Figure tag', 'Figure tags')} "
                     f"({empty} with no picture inside).")
    if skipped_pages:
        issues.append(_issue("agent:chart-pages-skipped",
                             "Pictures on these pages could not be safely matched to their figure labels, so they keep a "
                             f"placeholder: {_pages(skipped_pages)}.", len(skipped_pages)))
    if ai_only:
        issues.append(_issue("agent:chart-ai-words-only",
                             f"The model gave no data for {_n(len(ai_only), 'picture', 'pictures')}, so "
                             f"{'it has' if len(ai_only) == 1 else 'they have'} only its own short description, "
                             f"not checked against the picture. Pages: {_pages(ai_only)}.", len(ai_only)))
    if not_read:
        issues.append(_issue("agent:chart-not-read",
                             f"The model's answer for {_n(len(not_read), 'picture', 'pictures')} was unusable, so "
                             f"{'it keeps' if len(not_read) == 1 else 'they keep'} a placeholder. Pages: {_pages(not_read)}"
                             + (f" ({', '.join(sorted(set(i for i in bad_ids if i)))})" if any(bad_ids) else "") + ".",
                             len(not_read)))
    if timed_out:
        where = ", ".join(f"page {page}" + (f" ({error_id})" if error_id else "") for page, error_id in timed_out)
        issues.append(_issue("agent:chart-timeout",
                             f"The model took too long on {_n(len(timed_out), 'picture', 'pictures')}, so "
                             f"{'it keeps' if len(timed_out) == 1 else 'they keep'} a placeholder: {where}.",
                             len(timed_out)))
    if failed_charts:
        where = ", ".join(f"page {page} (while {STEP_NAMES[step]}{', ' + error_id if error_id else ''})"
                          for (page, step, _, _), error_id in zip(failed_charts, error_ids))
        issues.append(_issue("agent:chart-failed",
                             f"{_n(len(failed_charts), 'picture', 'pictures')} could not be described because of an "
                             f"unexpected error, so {'it keeps' if len(failed_charts) == 1 else 'they keep'} a "
                             f"placeholder: {where}.", len(failed_charts)))
    if table_unclear:
        for page, reason in table_unclear:
            issues.append(_issue(f"agent:chart-table-unclear-{page}",
                                 f"The table picture on page {page} was not described because it could not be read "
                                 f"reliably ({reason}). It keeps a placeholder.", 1))
    for page in sorted(set(table_drawings)):
        issues.append(_issue(f"agent:chart-table-drawings-{page}",
                             f"The table picture on page {page} has a drawing or symbol, such as an arrow, that is not "
                             "described. The words and cells were read.", 1))
    if unsupported:
        issues.append(_issue("agent:chart-type-unsupported",
                             f"{_n(len(unsupported), 'picture is', 'pictures are')} not a chart type the agent can describe "
                             f"yet (bar, line, pie, donut, scatter, table). Pages: {_pages(unsupported)}.", len(unsupported)))
    if as_text:
        notes.append(f"{_n(len(as_text), 'description is', 'descriptions are')} read as a paragraph right after "
                     f"the picture, which itself has one short line. Pages: {_pages(as_text)}.")
    for page, why in text_failed:
        notes.append(f"The description on page {page} stays on the picture itself ({why}).")
    if real_tables:
        notes.append(f"{_n(real_tables, 'table picture was', 'table pictures were')} turned into "
                     f"{'a real table' if real_tables == 1 else 'real tables'}: invisible text over the picture, "
                     "so a screen reader can move cell by cell. The picture looks the same.")
    if real_tables or as_text:
        again = validate({"working_pdf": path})                # the file changed, so check it again
        notes.append("Checked again after adding text for screen readers. " + " ".join(again.get("notes", [])))
        validator = {k: again[k] for k in ("validated", "validator_issues") if k in again}
    else:
        validator = {}
    for page, why in layer_failed:
        notes.append(f"The table on page {page} is described in words, not as a real table ({why}).")
    if described:
        notes.append(f"{_n(described, 'picture description was', 'picture descriptions were')} written by a local AI model "
                     "from the picture. " + ("It is" if described == 1 else "They are")
                     + " marked as AI-written inside the file, but that is not read aloud.")
        if checked[True] or checked[False] or checked[None]:
            estimated = len(checked[False]) + len(checked[None])
            notes.append(f"{_n(len(checked[True]), 'chart had', 'charts had')} every value checked against the "
                         f"numbers printed on it; {_n(estimated, 'chart says', 'charts say')} its values are estimates.")
            notes.extend(notes_per_chart)
    return {"placeholders_pending": remaining, "agent_issues": issues, "notes": notes,
            "charts_described": described, "failed_charts": failed_charts, "review": _where(path, sorted(review), state.get("images", [])), **validator}
