"""Node: save the accessible copy and a plain-language report next to the original.

The original file is never changed. The report uses plain sentences, no tables or symbols,
so a screen reader reads it cleanly.
"""
import os
import shutil


def report(state):
    stem = os.path.splitext(os.path.basename(state["input_path"]))[0]
    out_dir = state.get("out_dir") or os.path.dirname(os.path.abspath(state["input_path"]))
    os.makedirs(out_dir, exist_ok=True)
    # Windows will not let us replace a file that is open in a PDF reader. Then we save under a new number instead
    # of failing, and say so.
    out_pdf = out_txt = None
    for number in range(1, 21):
        suffix = "" if number == 1 else f" {number}"
        out_pdf = os.path.join(out_dir, f"{stem} (accessible{suffix}).pdf")
        out_txt = os.path.join(out_dir, f"{stem} (accessibility report{suffix}).txt")
        try:
            shutil.copyfile(state["working_pdf"], out_pdf)
            break
        except PermissionError:
            if number == 20:
                raise
    renamed = not out_pdf.endswith("(accessible).pdf")

    validated = state.get("validated")
    leftovers = list(state.get("agent_issues", [])) + [i for i in state.get("validator_issues", [])]
    if validated is None:
        result = "Not checked. The file was repaired but could not be validated."
    elif validated and not state.get("agent_issues"):
        result = "Passed the PDF/UA check, with nothing left for a person to fix."
    elif validated:
        result = "Passed the PDF/UA check, but some parts still need a person."
    else:
        result = "Partly fixed. Some problems remain."

    lines = [f"Accessibility report for {os.path.basename(state['input_path'])}", "", f"Result: {result}", "",
             "What the agent did:"]
    lines += [f"- {n}" for n in state.get("notes", [])]
    if renamed:
        lines += ["- The usual file name was in use, probably because that file is open in a PDF reader. "
                  f"The repaired copy was saved as {os.path.basename(out_pdf)} instead."]
    lines += ["", "What still needs a person:"]
    todo = [f"- {i['description']}" for i in leftovers]
    lines += todo or ["- Nothing was found."]
    for page, printed, heading, which, place, why in state.get("review", []):
        under = f', under "{heading}"' if heading else (", before the first heading" if heading == "" else "")
        lines.append(f"  - {which.capitalize() + ' figure' if which else 'Figure'} on page {page}"
                     + (f" (printed {printed})" if printed else "") + f", {place}{under}: {why}.")
    lines += ["", "Please check:"]
    lines += [f"- {state['language_note']}" if state.get("language_note") else "- Language: not set."]
    if state.get("charts_described"):
        lines += ["- Some picture descriptions were written by a local AI model. "
                  "They are marked as AI-written inside the file, but a screen reader does not say so. "
                  "They may contain mistakes, so please check them."]
    lines += [f"- {line}" for line in state.get("checks", [])]
    if state.get("placeholders_pending"):
        lines += ["- Some images or charts have no description yet. Each carries a placeholder that says so."]
    lines += ["", f"The original file was not changed. The repaired copy is {os.path.basename(out_pdf)}."]
    with open(out_txt, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return {"output_pdf": out_pdf, "output_report": out_txt}
