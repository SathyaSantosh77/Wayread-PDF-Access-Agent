"""Node: check the file with veraPDF (free) against the PDF/UA-1 accessibility standard.

Find veraPDF in one of three ways:
  * the environment variable VERAPDF_CLASSPATH pointing at the veraPDF jars, e.g. "/path/to/lib/*",
  * a `verapdf` command on the PATH (the official installer provides it), or
  * one of the folders the installer usually puts it in (VERAPDF_FOLDERS), for when it is not on the PATH.
If none exists the step is skipped and the report says the file was not checked.
"""
import json
import os
import shutil
import subprocess

from ..fixers.registry import REGISTRY

# Rules that the metadata node can repair without any AI model.
FIXABLE_BY_METADATA = {"7.1-8", "7.1-9", "7.1-10", "7.2-34", "7.18.3-1", "7.2-22", "7.2-24", "5-1"}
# Rules that have a fixer in the registry (see fixers/registry.py).
FIXABLE_RULES = FIXABLE_BY_METADATA | set(REGISTRY)


PLAIN = {
    "7.21.4.1-1": "Some fonts are not stored inside the file, so the text may look or sound wrong on another computer.",
    "7.21.4.2-2": "A font has an incorrect list of its glyphs. The agent deletes the optional list.",
    "7.21.7-1": "Some characters have no text equivalent, so a screen reader may skip or mispronounce them.",
    "7.10-1": "A layer setting has no name. The agent names it.",
    "7.21.4.2-1": "A font has an incorrect list of its characters. The agent deletes the optional list.",
    "7.21.3.2-1": "A font is missing its glyph map. The agent writes the default one.",
    "7.21.8-1": "Some codes, such as tab and line break, are drawn as missing glyphs. The agent maps them to a space.",
    "7.21.4.1-2": "Some codes, such as tab and line break, are drawn as missing glyphs. The agent maps them to a space.",
    "7.1-8": "The file is missing the document information a screen reader and PDF/UA need.",
    "7.2-34": "The language of the text is not set.",
    "7.18.1-3": "A form field has no label, so a screen reader cannot say what to type.",
    "7.18.4-1": "A form field is not placed inside the document structure.",
}


# Where the veraPDF installer usually puts it (it was at E:\VeraPDF but not on the PATH, and was reported missing)
VERAPDF_FOLDERS = [r"C:\Program Files\veraPDF", os.path.expandvars(r"%LOCALAPPDATA%\veraPDF"),
                   os.path.expanduser("~/verapdf")] + [f"{letter}:\\VeraPDF" for letter in "CDEFGH"]


def _command():
    cp = os.environ.get("VERAPDF_CLASSPATH")
    if cp:
        return ["java", "-cp", cp, "org.verapdf.apps.GreenfieldCliWrapper"]
    exe = shutil.which("verapdf")
    if exe:
        return [exe]
    name = "verapdf.bat" if os.name == "nt" else "verapdf"
    found = next((os.path.join(folder, name) for folder in VERAPDF_FOLDERS if os.path.isfile(os.path.join(folder, name))), None)
    return [found] if found else None


def parse_result(raw_json):
    """returns (passed, issues) from veraPDF's JSON output"""
    result = json.loads(raw_json)["report"]["jobs"][0]["validationResult"][0]
    issues = []
    for rule in result["details"]["ruleSummaries"]:
        rule_id = f"{rule['clause']}-{rule['testNumber']}"
        issues.append({"id": f"verapdf:{rule_id}", "source": "verapdf", "count": rule["failedChecks"],
                       "fixable": rule_id in FIXABLE_RULES,
                       "description": PLAIN.get(rule_id) or "The PDF/UA check reported a problem: " + rule["description"]})
    return bool(result.get("compliant", False)), issues


def validate(state):
    cmd = _command()
    if cmd is None:
        return {"validated": None, "validator_issues": [], "fixable_ids": [],
                "notes": ["The file was not checked, because veraPDF was not found. See the README to set it up."]}
    run = subprocess.run(cmd + ["--flavour", "ua1", "--format", "json", "--maxfailuresdisplayed", "1", state["working_pdf"]],
                         capture_output=True, text=True, timeout=1800)
    try:
        passed, issues = parse_result(run.stdout)
    except (ValueError, KeyError, IndexError):
        return {"validated": None, "validator_issues": [], "fixable_ids": [],
                "notes": ["veraPDF ran but its answer could not be read, so the file was not checked."]}
    fixable = sorted(i["id"] for i in issues if i["fixable"])
    kinds = "1 kind of problem" if len(issues) == 1 else f"{len(issues)} kinds of problem"
    note = "The file passed the PDF/UA check." if passed else f"The PDF/UA check found {kinds}."
    return {"validated": passed, "validator_issues": issues, "fixable_ids": fixable, "notes": [note]}
