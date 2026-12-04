"""Ask a local vision model (through Ollama) to READ a chart and return data, never sentences.

The sentences are written later by describe.py, from these numbers only.

Uses only the Python standard library (urllib), so it adds no dependency.
"""
import base64
import json
import urllib.error
import urllib.request


class ModelUnavailable(Exception):
    """Ollama is not running, is too slow, or does not have the requested model."""


class BadModelAnswer(Exception):
    """The model answered, but not with usable chart data."""


PROMPT = (
    "Look at this chart or table image. Reply with JSON only, no sentences. "
    'Use {"type": "bar" | "line" | "pie" | "donut" | "scatter" | "table" | "other", "title": ..., ...} '
    "with the fields for that type: bar needs x_label, y_label, categories, values; "
    "line needs x_label, y_label, categories, series (each with name and values); "
    "pie and donut need labels and values; scatter needs x_label, y_label, points ([x, y] pairs); "
    "table needs columns (the header text of each column, left to right, including a first column of row names) "
    'and rows (a list of rows, each a list with exactly one text per column, "" for an empty cell). '
    "A row is one horizontal band between two horizontal lines. All text and labels inside one box belong "
    'to that one cell, joined with a space (for example "DNA" above "Replication" in the same box is one cell, '
    '"DNA Replication"). If a cell holds a symbol other than an arrow, write it in square brackets in the place '
    'where it appears, for example "[tick]"; say what it looks like, '
    "never what it means. Do not write arrows inside cells. Instead add arrows: a list with one entry for "
    'each arrow, {"from": the text where the arrow starts, "to": the text where it points}, copying the '
    "words exactly as they appear in the table. Leave arrows out if there are none. Row names go in the first column, never in a later one. "
    "Copy only text and numbers that are visible. Never guess a number. "
    'If the values are shown with "%", "$", "€", "£" or "¥", add "unit" with that one sign; otherwise leave it out. '
    'If it is not one of these chart types, reply {"type": "other"}.'
)


def ask_chart_data(image_bytes, model="qwen2.5vl:7b", host="http://localhost:11434", timeout=120):
    """Send one chart image to Ollama. Return the model's answer as a dict.

    Raises ModelUnavailable (Ollama not running / too slow / model not installed)
    or BadModelAnswer (the reply is not a JSON object with a "type").
    """
    # 1. image_text = the image bytes as base64 text
    image_text = base64.b64encode(image_bytes).decode()

    # 2. body = the dict Ollama expects (model, stream, format, options, messages)
    body = {
        "model": model,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0},
        "messages": [{"role": "user", "content": PROMPT, "images": [image_text]}],
    }

    # 3. build the request and send it
    request = urllib.request.Request(
        host + "/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            reply = json.loads(response.read())
    except urllib.error.HTTPError as error:        # Ollama answered with an error code
        if error.code == 404:
            raise ModelUnavailable(
                f"The model '{model}' is not installed. Install it with: ollama pull {model}"
            ) from error
        raise ModelUnavailable(f"Ollama answered with an error (code {error.code}).") from error
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as error:
        # nobody answered (Ollama not running) or it took longer than the timeout
        raise ModelUnavailable(
            "Could not get an answer from Ollama. Is it running, and is the model fast enough?"
        ) from error

    # 4. the model's text is inside the reply; turn it into a dict
    try:
        text = reply["message"]["content"]
    except (KeyError, TypeError) as error:
        raise BadModelAnswer("Ollama's reply had no message text.") from error

    text = text.strip()
    if text.startswith("```"):                     # some models wrap JSON in ```json ... ```
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()

    try:
        data = json.loads(text)
    except ValueError as error:
        raise BadModelAnswer("The model did not reply with JSON data.") from error
    if not isinstance(data, dict) or "type" not in data:
        raise BadModelAnswer("The model's answer was not a chart-data object with a type.")
    return data
