# placeholders.py explained, function by function

The job of this file: after the tagger has run, find every **Figure** in the PDF's structure and make sure its description (`/Alt`) is **honest**. A fake label like "image 3" is replaced with "Image on page N. No description available yet." Real descriptions come later (the `describe_charts` stage).

## Background: what is the structure tree?

A tagged PDF has, besides the visible page, a hidden tree called the **structure tree** (`/StructTreeRoot`). It is what a screen reader walks. Each node is a dictionary:

- `/S` is the kind of node: `/P` paragraph, `/H1` heading, `/Table`, `/Figure`, `/Form`...
- `/K` holds the children (more nodes, or links to page content).
- `/Alt` is the alternative text. Only meaningful on Figures (and form fields).
- `/Pg` is a reference to the page the node belongs to.

pikepdf is the library that lets us read and edit these dictionaries.

## The two patterns at the top

```python
GENERIC_ALT = re.compile(r"^\s*(image|figure|picture|graphic)?\s*\d*\s*$", re.IGNORECASE)
OUR_PLACEHOLDER = re.compile(r"^Image on page (\d+|unknown)\. No description available yet\.$")
```

- `GENERIC_ALT` matches useless labels: "image", "Image 3", "figure 12", "3", or an empty string. `^` and `$` mean the *whole* text must look like that, so a real sentence containing the word "image" does not match. `(...)?` makes the word optional, `\d*` allows digits, `re.IGNORECASE` ignores capitals.
- `OUR_PLACEHOLDER` matches the exact sentence we write ourselves, so we recognise our own work and do not rewrite it again on a second run. `(\d+|unknown)` accepts a page number or the word "unknown".

## `_n(count, one, many)`

A tiny helper for grammar: `_n(1, "image", "images")` gives "1 image", `_n(3, ...)` gives "3 images". It is used in the report sentences so they never say "1 images".

## `_walk(node, visit, seen)`

Walks the whole structure tree and calls `visit(node)` on every node that has a kind (`/S`). Step by step:

1. **A list of children** (`pikepdf.Array`): walk each child, then stop.
2. **Not a dictionary** (a number, for example a link to page content): nothing to do, stop.
3. **Remember what we have seen.** Every PDF object has an id (`objgen`). If we have been here before, return. Without this, a node that is reachable by two paths would be visited twice (and a loop in the tree would run forever).
4. **Call `visit`** if the node has `/S`.
5. **Go down into `/K`**, the children.

It is *depth-first*: go as deep as possible first, so the nodes are visited in **reading order** (the order a screen reader reads). That is why this walk is a good base for the "list the placeholder Figures in order" function we need next.

`visit` is passed in as a function. `_walk` knows how to walk but not what to do at each node; the caller decides. That keeps one walker reusable for different jobs.

## `placeholders(state)`: the graph node

This is the function LangGraph calls. It takes the shared state, returns only what changed.

1. **Setup.** `path = state["working_pdf"]`, counters `changed`, `pending`, `forms` all start at 0.
2. **Open the PDF** with pikepdf (`allow_overwriting_input=True` lets us save back to the same file).
3. **`tree = pdf.Root.get("/StructTreeRoot")`**: the structure tree. A PDF with no tags has none, so later code checks `if tree is not None`.
4. **`page_of`**: a dictionary from a page's object id to its number (1, 2, 3...). Figures only store a *reference* to their page. This table turns that reference into a number for the sentence.
5. **The inner function `visit(elem)`** runs on every node:
   - `kind` is its type, `alt` its description with spaces trimmed.
   - If it is a **Figure**:
     - If the alt already matches `OUR_PLACEHOLDER`: just count it as `pending` (still waiting for a real description).
     - Else if the alt is empty or matches `GENERIC_ALT`: find the page number through `/Pg` and `page_of` ("unknown" if missing), write `Image on page N. No description available yet.` into `/Alt`, and count it both as `changed` and `pending`.
     - Else (a real-looking description): leave it alone.
   - If it is a **Form** field whose alt is only "annotation": count it in `forms`. A blind student hears just "annotation" and cannot tell what to type.
   - `nonlocal` lets the inner function change the three counters that belong to the outer function.
6. **Walk and save**: `_walk(tree, visit, set())` runs `visit` over the whole tree, then `pdf.save(path)` writes the edited PDF.
7. **Build the issue list.** We keep the old issues but drop our own earlier chart/form issues (they start with `agent:chart-` or `agent:form-`), because we are about to recompute them. Re-running the node therefore does not pile up duplicate issues. Then:
   - if `pending`, add "N images or charts have a placeholder instead of a real description";
   - if `forms`, add the unlabeled form fields issue.
   - `fixable: False` marks these as things the metadata repair loop cannot fix.
8. **Notes**: one sentence for the report if anything was replaced.
9. **Return** `placeholders_pending` (a number the report and later stages read), the updated `agent_issues`, and `notes` (which the state *adds* to, thanks to the reducer).

## Why it matters for what we build next

- The Figures with `OUR_PLACEHOLDER` are exactly the ones that `describe_charts` will replace with a real description. `placeholders_pending` tells later stages whether there is any work.
- `_walk` already visits in reading order. A new function that collects `{"page": N, "ref": the Figure}` for each placeholder Figure gives `match_pictures` its second list.

## Interview questions you can now answer

- *Why not trust the validator for alt text?* It accepts "image 3" as valid. Passing is not the same as being usable.
- *Why is the walk depth-first, with a `seen` set?* Reading order, and protection from repeated or looping nodes.
- *Why do you remove old agent issues before adding new ones?* So the node can run more than once (the repair loop) without duplicates.
- *Why keep the original alt text when it looks real?* We never overwrite what a human or the tagger wrote well; we only replace what is clearly useless.
