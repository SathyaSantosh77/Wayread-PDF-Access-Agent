
from .bookmarks import bookmarks
from .form_fields import form_fields
from .metadata import metadata
from .placeholders import placeholders
from .validate import validate

STEPS = (metadata, form_fields, placeholders, bookmarks, validate)


def solve(state):
    current = dict(state)          # what the next step sees
    changes = {}                   # what this node hands back to LangGraph
    notes = []
    for step in STEPS:
        result = step(current) or {}
        notes.extend(result.get("notes", []))
        update = {key: value for key, value in result.items() if key != "notes"}
        current.update(update)
        changes.update(update)
    changes["notes"] = notes
    return changes
