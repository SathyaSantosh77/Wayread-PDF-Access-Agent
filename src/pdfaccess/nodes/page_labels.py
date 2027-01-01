"""Node step: give the pages labels that match the numbers printed on them (page_numbers.py), so a reader who is told
"see page 3" finds it. A file that already has page labels keeps them; unclear numbers give no labels."""
import pikepdf

from ..page_numbers import label_runs, printed_numbers


def page_labels(state):
    path = state["working_pdf"]
    with pikepdf.open(path) as pdf:
        if "/PageLabels" in pdf.Root or len(pdf.pages) < 2:
            return {}
    runs = label_runs(printed_numbers(path))
    if not runs or runs == [(0, "D", 1)]:
        return {}                                   # none read, or the same as the viewer's own numbers
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        nums = pikepdf.Array()
        for first, style, value in runs:
            nums.extend([first, pikepdf.Dictionary(S=pikepdf.Name("/" + style), St=value) if style else pikepdf.Dictionary()])
        pdf.Root.PageLabels = pikepdf.Dictionary(Nums=nums)
        pdf.save(path)
    shown = ", ".join(f"{'roman' if style == 'r' else 'numbers'} from page {first + 1}" for first, style, _ in runs if style)
    return {"notes": [f"Page labels now match the printed page numbers ({shown})."]}
