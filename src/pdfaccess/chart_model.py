"""Ask a local vision model (through Ollama) to READ a chart and return data, never sentences.

The sentences are written later by describe.py, from these numbers only.

Uses only the Python standard library (urllib), so it adds no dependency.
"""
import base64
import json
import struct
import urllib.error
import urllib.request

from .describe import parse_number


# The vision model used when none is chosen. Measured on 50 ChartQA charts against qwen2.5vl:7b: the same accuracy
# within about one point, a bit faster, and about half the download (3.3 GB). Any other Ollama vision model can be
# chosen with --model.
DEFAULT_MODEL = "qwen3-vl:4b-instruct"


# The room (in tokens) the model has for the picture, the prompt and the answer together. Ollama gives 4096 unless
# told otherwise, so a big picture is refused. We ask for more only when a picture needs it: more room uses more GPU
# memory (qwen3-vl:4b: 3.6 GB at 4096, 4.3 GB at 8192, 5.6 GB at 16384) and Ollama reloads the model to change it.
CONTEXT_SIZES = (4096, 8192, 16384)
PROMPT_TOKENS = 600                                  # the prompt and the schema, with room to spare
ANSWER_TOKENS = 2048                                 # room for the description and 2-3 full lists


def picture_tokens(image_bytes):
    """About how many tokens the model makes of a picture: one per 32 x 32 pixels (qwen3-vl).
    Only PNG is measured (crop_image makes PNG); anything else counts as 0."""
    if image_bytes[:8] != b"\x89PNG\r\n\x1a\n" or len(image_bytes) < 24:
        return 0
    width, height = struct.unpack(">II", image_bytes[16:24])
    return ((width + 31) // 32) * ((height + 31) // 32)


def _context_sizes(image_bytes):
    """The room to try, smallest first. None = Ollama's own setting, used when the picture fits in 4096."""
    need = picture_tokens(image_bytes) + PROMPT_TOKENS + ANSWER_TOKENS
    larger = [size for size in CONTEXT_SIZES[1:] if size >= need]
    return ([None] if need <= CONTEXT_SIZES[0] else []) + (larger or [CONTEXT_SIZES[-1]])


class ModelUnavailable(Exception):
    """Ollama is not running, or does not have the requested model. `code` is Ollama's HTTP error code when it
    answered with one (for example 500), else None."""

    def __init__(self, message="", code=None):
        super().__init__(message)
        self.code = code


class ModelTimeout(Exception):
    """Ollama is running, but did not answer this picture in time."""


class BadModelAnswer(Exception):
    """The model answered, but not with usable chart data. `kind` says how, in a few words, for the error database:
    too big, no text, not JSON, wrong fields, cut off or empty data."""

    def __init__(self, message="", kind="other"):
        super().__init__(message)
        self.kind = kind


# The shape of every answer. Ollama turns this schema into a grammar, so the model cannot answer in any other
# shape: every value comes as a {label, value} pair, which means "5 labels but 4 values" cannot happen.
_TEXT = {"type": "string"}
_VALUE = {"type": ["number", "string"]}                  # 17.75 or "17.75%": describe.py reads both
MAX_POINTS = 50       # the longest real list seen is 37 points; a list this long is a runaway, so it is not trusted
SCHEMA = {
    "type": "object",
    "properties": {
        "description": _TEXT,                            # first, so the model looks at the chart before listing data
        "type": {"type": "string", "enum": ["bar", "line", "pie", "donut", "scatter", "table", "unknown"]},
        "title": _TEXT,
        "x_label": _TEXT,
        "y_label": _TEXT,
        "unit": {"type": "string", "enum": ["", "%", "$", "€", "£", "¥"]},
        "series": {"type": "array", "items": {
            "type": "object",
            "properties": {"name": _TEXT, "points": {"type": "array", "maxItems": MAX_POINTS, "items": {
                "type": "object", "properties": {"label": _TEXT, "value": _VALUE}, "required": ["label", "value"]}}},
            "required": ["name", "points"]}},
        "scatter_points": {"type": "array", "maxItems": MAX_POINTS, "items": {
            "type": "object", "properties": {"x": _VALUE, "y": _VALUE}, "required": ["x", "y"]}},
    },
    "required": ["description", "type", "title", "x_label", "y_label", "unit", "series"],
}

PROMPT = (
    "Read the data in this chart image and reply with JSON only. "
    "description: one or two short sentences, at most 40 words, saying in words what the chart shows, with no numbers. "
    "type: the kind of chart; table for a picture of a table; unknown for anything else. "
    'title, x_label, y_label: the title and axis titles printed on the chart, or "". '
    'unit: the sign printed with the values, or "". '
    "series: one entry per bar colour or line, named as in the legend (\"\" if there is no legend), "
    "with one point per bar or per point on the line, in the order they appear: label is the text that names it "
    "on the axis, value is its number. For a scatter plot, put each dot in scatter_points instead. "
    "Copy only text and numbers that are visible. Never guess a number."
)


def ask_chart_data(image_bytes, model=DEFAULT_MODEL, host="http://localhost:11434", timeout=120):
    """Send one chart image to Ollama. Return the model's answer as a dict.

    Raises ModelUnavailable (Ollama not running / model not installed), ModelTimeout (no answer in time)
    or BadModelAnswer (the reply is not a JSON object with a "type").
    """
    # 1. image_text = the image bytes as base64 text
    image_text = base64.b64encode(image_bytes).decode()

    # 2. body = the dict Ollama expects (model, stream, format, options, messages); 3. send it.
    # A picture too big for the room is refused before the model sees it: then try again with more room.
    for size in _context_sizes(image_bytes):
        options = {"temperature": 0, "num_predict": ANSWER_TOKENS}
        if size:
            options["num_ctx"] = size
        body = {
            "model": model,
            "stream": False,
            "format": SCHEMA,
            "options": options,
            "messages": [{"role": "user", "content": PROMPT, "images": [image_text]}],
        }
        request = urllib.request.Request(
            host + "/api/chat",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                reply = json.loads(response.read())
            break
        except urllib.error.HTTPError as error:        # Ollama answered with an error code
            if error.code == 404:
                raise ModelUnavailable(
                    f"The model '{model}' is not installed. Install it with: ollama pull {model}", 404
                ) from error
            if error.code == 400 and "context" in error.read().decode(errors="replace"):
                continue                               # too big for this room: try the next size
            raise ModelUnavailable(f"Ollama answered with an error (code {error.code}).", error.code) from error
        except TimeoutError as error:                  # Ollama is there, but this answer took longer than the timeout
            raise ModelTimeout(f"The model did not answer within {timeout} seconds.") from error
        except (urllib.error.URLError, ConnectionError, OSError) as error:
            # nobody answered: Ollama is not running
            raise ModelUnavailable("Could not get an answer from Ollama. Is it running?") from error
    else:                                              # only this picture fails; the next one is still asked
        raise BadModelAnswer(f"The picture is too big for the model, even with room for {CONTEXT_SIZES[-1]} tokens.", "too big")

    # 4. the model's text is inside the reply; turn it into a dict
    try:
        text = reply["message"]["content"]
    except (KeyError, TypeError) as error:
        raise BadModelAnswer("Ollama's reply had no message text.", "no text") from error

    text = text.strip()
    if text.startswith("```"):                     # some models wrap JSON in ```json ... ```
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()

    try:
        data = json.loads(text)
    except ValueError as error:
        raise BadModelAnswer("The model did not reply with JSON data.", "not JSON") from error
    if not isinstance(data, dict) or "type" not in data:
        raise BadModelAnswer("The model's answer was not a chart-data object with a type.", "wrong fields")
    lists = [s.get("points") for s in data.get("series") or [] if isinstance(s, dict)] + [data.get("scatter_points")]
    if any(isinstance(found, list) and len(found) >= MAX_POINTS for found in lists):
        raise BadModelAnswer(f"The model's list reached the {MAX_POINTS}-point limit, so it may be cut off.", "cut off")
    return to_writer_shape(data)


UNLOAD_EVERY = 10       # charts between unloads: Ollama's model process grows with every picture (6.5 -> 10 GB in 25)


def unload_model(model=DEFAULT_MODEL, host="http://localhost:11434"):
    """Ask Ollama to let go of the model now, which gives its memory back; the next picture loads it again.
    Never raises: freeing memory must not stop the run."""
    body = json.dumps({"model": model, "keep_alive": 0}).encode()
    try:
        request = urllib.request.Request(host + "/api/generate", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            response.read()
    except Exception:
        pass


def _clean(text):
    """A label or name as plain text: None becomes "", spaces around it go."""
    return "" if text is None else str(text).strip()


def _series_lists(series):
    """[(name, [labels], [values])] for every series that has at least one point. Points that are not
    {label, value} objects are skipped here; their series then has fewer points, which the checks below see."""
    found = []
    for entry in series:
        if not isinstance(entry, dict) or not isinstance(entry.get("points"), list):
            continue
        points = [p for p in entry["points"] if isinstance(p, dict)]
        if points:
            found.append((_clean(entry.get("name")), [_clean(p.get("label")) for p in points],
                          [p.get("value") for p in points]))
    return found


def _one_point_each(found):
    """The model sometimes puts every slice or bar in its own series: [("UK", ["UK"], [26]), ("Spain", ["Spain"],
    [11])]. When EVERY series has exactly one point and all their labels are different, that is one series of
    bars or slices, so join them. (Same labels, e.g. two series that both say "2019", stay a grouped bar.)"""
    if len(found) < 2 or any(len(labels) != 1 for _name, labels, _values in found):
        return found
    labels = [labels[0] for _name, labels, _values in found]
    names = [name for name, _labels, _values in found]
    # Pies are often answered as {name: "Good", points: [{label: "75%", value: 75}]}: the slice's name is the series
    # name and the label is only its printed number. Then the names are the real slice names.
    values = [values[0] for _name, _labels, values in found]
    if all(_is_own_value(label, value) for label, value in zip(labels, values)) and _distinct_words(names):
        labels = names
    if len({label.casefold() for label in labels}) != len(labels):
        return found
    return [("", labels, values)]


def _is_own_value(label, value):
    """True when a label is only the point's own number printed ("75%" for 75), not a real name or a year."""
    number, other = parse_number(label), parse_number(value)
    return number is not None and other is not None and abs(number - other) <= 0.5


def _distinct_words(names):
    """True when every name is real text (not empty, not just a number) and no two are the same."""
    if not all(name and parse_number(name) is None for name in names):
        return False
    return len({name.casefold() for name in names}) == len(names)


def _line_up(found):
    """One list of categories for every series, and each series' values in that order.

    Same labels in the same order: kept as they are. Same labels in another order: reordered. Labels that
    differ between series: the union of labels, with None where a series has no value. None is not a number,
    so describe.py refuses the chart and it keeps its honest placeholder instead of a wrong sentence."""
    labels = [labels for _name, labels, _values in found]
    if all(each == labels[0] for each in labels):
        return labels[0], [values for _name, _labels, values in found]
    keys = [[label.casefold() for label in each] for each in labels]
    if any(len(set(k)) != len(k) for k in keys):                 # a label twice in one series: no safe way to match
        return labels[0], [[None] for _ in found]
    categories, seen = [], set()
    for each in labels:
        for label in each:
            if label.casefold() not in seen:
                seen.add(label.casefold())
                categories.append(label)
    lined = []
    for (_name, each, values) in found:
        by_label = {label.casefold(): value for label, value in zip(each, values)}
        lined.append([by_label.get(c.casefold()) for c in categories])
    return categories, lined


def to_writer_shape(answer):
    """Turn an answer in SCHEMA's shape into the shape describe.py writes from. Never raises.

    bar, one series -> categories + values      bar, 2+ series -> categories + series [{name, values}]
    line            -> categories + series      pie, donut     -> labels + values (one series only)
    scatter         -> points [[x, y], ...]     unknown        -> "other"
    An answer without a "series" list (an older shape, or another model) is returned unchanged."""
    if not isinstance(answer, dict):
        return answer
    data = {key: value for key, value in answer.items() if key not in ("series", "scatter_points")}
    kind = str(answer.get("type", "")).strip().lower()
    data["type"] = "other" if kind == "unknown" else kind
    if isinstance(answer.get("unit"), str) and not answer["unit"].strip():
        data.pop("unit")                                         # "" means: no unit sign
    if kind == "scatter":
        dots = answer.get("scatter_points")
        if isinstance(dots, list):
            data["points"] = [[d.get("x"), d.get("y")] if isinstance(d, dict) else d for d in dots]
            return data
    series = answer.get("series")
    legacy = isinstance(series, list) and series and not any(isinstance(s, dict) and "points" in s for s in series)
    if not isinstance(series, list) or legacy:
        return answer                                            # not our shape: leave it to describe.py's checks
    found = _series_lists(series)
    found = _one_point_each(found)
    if kind in ("pie", "donut"):
        if len(found) == 1:
            data["labels"], data["values"] = found[0][1], found[0][2]
        else:                                                    # no slices, or two pies in one picture
            data["labels"], data["values"] = [], []
        return data
    if not found:
        data["categories"], data["values"] = [], []
        return data
    categories, lined = _line_up(found)
    data["categories"] = categories
    if kind == "bar" and len(found) == 1:
        data["values"] = lined[0]
        return data
    names = [name for name, _labels, _values in found]
    if len(found) == 1 and not names[0]:
        names = [_clean(answer.get("y_label")) or "The line"]
    names = [name or f"Series {number}" for number, name in enumerate(names, start=1)]
    data["series"] = [{"name": name, "values": values} for name, values in zip(names, lined)]
    return data
