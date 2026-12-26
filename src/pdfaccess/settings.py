"""The user's choices that the window remembers: text size, colour theme, save folder and chart model.

Kept in a small JSON file in the user's own app-data folder. A missing or broken file is never an error:
we just use the defaults.
"""
import json
import os

from .chart_model import DEFAULT_MODEL

# "model" is the Ollama model that describes charts. The installer writes the one that fits the PC.
DEFAULTS = {"font_size": 12, "theme": "windows", "save_dir": None, "model": DEFAULT_MODEL}
MIN_SIZE, MAX_SIZE = 9, 32

# "windows" has no colours here on purpose: the window then uses the system colours, so Windows
# dark mode and Windows high-contrast themes work by themselves. The others are for people who
# have not turned those on. Colours are (red, green, blue). Contrast: light text on dark is about 14:1
# in "dark" and about 19:1 in "contrast", both well above the 7:1 that WCAG AAA asks for.
THEMES = {
    "windows": None,
    "dark": {"background": (30, 30, 30), "text": (240, 240, 240), "field": (45, 45, 45)},
    "contrast": {"background": (0, 0, 0), "text": (255, 255, 0), "field": (0, 0, 0)},
}


def clamp_size(size):
    """Keep a text size inside the range that still fits on a screen."""
    try:
        size = int(size)
    except (TypeError, ValueError):
        return DEFAULTS["font_size"]
    return max(MIN_SIZE, min(MAX_SIZE, size))


def settings_path():
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "PDFAccess", "settings.json")


def load(path=None):
    values = dict(DEFAULTS)
    try:
        with open(path or settings_path(), encoding="utf-8") as handle:
            saved = json.load(handle)
        if isinstance(saved, dict):
            values.update({key: saved[key] for key in DEFAULTS if key in saved})
    except (OSError, ValueError):
        pass
    values["font_size"] = clamp_size(values["font_size"])
    if values["theme"] not in THEMES:
        values["theme"] = DEFAULTS["theme"]
    if not (isinstance(values["save_dir"], str) and os.path.isdir(values["save_dir"])):
        values["save_dir"] = None                  # the folder may have been removed
    if not (isinstance(values["model"], str) and values["model"].strip()):
        values["model"] = DEFAULT_MODEL
    return values


def save(values, path=None):
    """Write the choices. Failing to write is not worth bothering the user about, so it returns False."""
    path = path or settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({key: values.get(key, DEFAULTS[key]) for key in DEFAULTS}, handle, indent=2)
        return True
    except OSError:
        return False
