"""Node step: name form fields from the words printed beside them.

On an untagged file the tagger labels every field "Annotation". veraPDF accepts that, so the form fixer would never
run, and a screen reader would say "Annotation" for every box. This step runs it every round. A file without form
fields is not touched.
"""
from ..fixers.forms import tag_form_fields


def form_fields(state):
    """Tag and name the form fields in the working file; fields with no clear label are listed for a person."""
    changed, notes = tag_form_fields(state["working_pdf"])
    if changed:
        notes = [f"Form fields: {changed} tag(s) or name(s) added, names taken from the words beside them."] + notes
    return {"notes": notes}
