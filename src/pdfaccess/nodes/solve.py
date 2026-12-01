"""Node: the "solve" phase. Runs three steps that always belong together, in this order:

  1. metadata     - language, title and the other document settings
  2. placeholders - an honest placeholder instead of useless picture labels
  3. validate     - the PDF/UA check with veraPDF

The repair loop goes solve -> apply_fixers -> solve, until nothing fixable is left (see graph.py).

The three steps stay separate functions in their own files, so each keeps its own tests and describe_charts can
still call validate() on its own.

Each step returns only what it changed. LangGraph would normally merge that into the state between nodes; inside
one node we do it ourselves, so every step sees what the step before it just did. "notes" is a list that is added
to, never replaced (see state.py), so the notes of the three steps are joined.
"""
from .metadata import metadata
from .placeholders import placeholders
from .validate import validate

STEPS = (metadata, placeholders, validate)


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
