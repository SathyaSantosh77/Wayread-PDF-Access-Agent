"""Node: run the fixers for the rules veraPDF still reports.

validate lists the failing rule ids in `fixable_ids` (as "verapdf:7.21.4.2-2"). For each id that has an entry in the
fixer registry, this node runs that fixer on the working copy.

Safety: before each fixer the file is copied. If the fixer raises an error, or leaves a file that cannot be opened,
the copy is put back and the developer log says so. The next validate run then shows whether the fix really helped.
"""
import os
import shutil

import pikepdf

from ..fixers.registry import REGISTRY


def _opens(path):
    try:
        with pikepdf.open(path):
            return True
    except Exception:
        return False


def apply_fixers(state):
    path = state["working_pdf"]
    notes = []
    for issue_id in state.get("fixable_ids", []):
        rule = issue_id.split(":", 1)[-1]                      # "verapdf:7.21.4.2-2" -> "7.21.4.2-2"
        if rule not in REGISTRY:
            continue                                           # a rule the metadata step repairs, not a fixer
        name, fixer = REGISTRY[rule]
        backup = os.path.join(state["work_dir"], f"before-fix-{rule}.pdf")
        shutil.copyfile(path, backup)
        try:
            result = fixer(path)
            changed, extra_notes = result if isinstance(result, tuple) else (result, [])   # a fixer may also return log notes
        except Exception as error:
            shutil.copyfile(backup, path)
            notes.append(f"Fixer for {name} (rule {rule}) failed and was undone: {error}")
            continue
        if not _opens(path):
            shutil.copyfile(backup, path)
            notes.append(f"Fixer for {name} (rule {rule}) left a file that could not be opened, so it was undone.")
            continue
        if changed:
            notes.append(f"Fixed {changed} {name} (rule {rule}).")
        notes.extend(extra_notes)
    return {"notes": notes}
