# pdfaccess: line-by-line walkthrough

Read this with the code open next to it. Each section says what the file is for, goes through it in order, and ends with the questions an interviewer could ask and the honest answers. Where the code has a weakness, it is named, because you will be asked.

Line numbers refer to the files in `src/pdfaccess/`.

---

## 0. The one-minute story (say this first in an interview)

Blind and low-vision readers get PDFs that screen readers cannot read properly: no headings, no table structure, charts with no description, no language, scanned pages that are only pictures. Existing free tools either only tag the file or need paid software. This agent runs on the reader's own computer, costs nothing, never touches the original, and tells the reader plainly what it fixed and what it could not.

Why an *agent* and not a script: it inspects the file, chooses a path (OCR or not), acts with several tools, checks its own work with an independent validator (veraPDF), and repairs in a loop that is allowed to stop. LangGraph makes that control flow explicit and testable.

Two findings from our own tests drive the design. Say them out loud:

1. Tagging plus metadata fixes took 8 of 10 test PDFs from 0 to passing the PDF/UA validator, with no AI model.
2. The validator still accepted useless alt text like "image 1" and form labels like "Annotation". So passing the validator is not the same as being usable, and the agent has to detect those cases itself.

---

## 1. `state.py`: the shared record

LangGraph passes one dictionary through every node. Each node reads what it needs and returns **only the keys it wants to change**. LangGraph merges those into the state.

- `Issue` (lines 6-11): one problem, from either veraPDF or the agent. `fixable` means a deterministic node can repair it. That one boolean is what drives the repair loop.
- `AgentState(TypedDict, total=False)` (line 14): `total=False` means every key is optional, because the state starts nearly empty and fills up as nodes run.
- Groups: inputs (lines 16-20), progress (22-33), the log (35), outputs (37-38).
- `notes: Annotated[list, operator.add]` (line 35): this is the important line. For normal keys a node's return value **replaces** the old value. For `notes`, the `operator.add` reducer means returned lists are **appended**. So every node can add plain sentences and none overwrites another's. The final report is built from this list.
- `validated: Optional[bool]` (line 31): three values on purpose. `True` passed, `False` failed, `None` means "the validator was not available". Treating "not checked" differently from "failed" avoids lying to the user.

Interview: *Why a reducer on notes only?* Because every node contributes to it, while other fields have one owner at a time. *Why TypedDict and not a class?* LangGraph's native state format, plain dicts, easy to serialize for a future checkpointer.

---

## 2. `graph.py`: the control flow

Imports each node function, then defines two routing functions and the builder.

> **Since this was written:** the graph now goes inspect -> **coverage**, and `route_after_coverage` sends a fully tagged file straight to solve (keep), others to ocr or tag. After tag, `route_after_tag` sends files that had tags before to **carry_over** (keeps image descriptions, heading levels, title and language), then solve. See `src/pdfaccess/graph.py`.

**`route_after_inspect` (line 20).** Returns the *name of the next node*. Scanned pages exist, go to `ocr`. Otherwise go straight to `tag`.

**`route_after_validate` (lines 24-33).** Returns `"repair"` or `"report"`. Three stop conditions, checked in order:
1. `not fixable` (line 27): nothing a node can fix is left. Go to report.
2. `attempts >= max_attempts` (line 29): cap reached. Go to report. Default is 3.
3. `fixable == last_repair_ids` (line 31): the problems are the same as last time, so another try would change nothing. Go to report.

Only if all three pass does it return `"repair"`.

**`build_graph` (lines 36-49).**
- `StateGraph(AgentState)`: creates a graph that uses our state type.
- The loop at lines 38-40 registers each node under a name.
- `add_edge(START, "inspect")`: fixed starting point.
- `add_conditional_edges("inspect", route_after_inspect, {"ocr": "ocr", "tag": "tag"})`: after inspect, call the routing function, then map its answer to a node name. The dict is also how LangGraph knows the possible destinations for drawing the graph.
- `ocr -> tag -> metadata -> placeholders -> validate`: fixed edges.
- `validate` is conditional: `"repair"` maps to `"metadata"` (that is the loop) and `"report"` maps to `"report"`.
- `report -> END`, then `.compile()` turns the definition into a runnable object.

Interview: *Why a cap and a no-progress check?* A loop without both can run forever or burn time repeating the same failed fix. *Why is the repair target `metadata` and not a bigger node?* Because the only fixable rules we have today are metadata rules.

**Honest weakness:** because `metadata` is deterministic, a second pass usually produces the same file, so the loop mostly runs once or not at all. Its real value is the structure: when later repair nodes exist (for example a model that fixes a table), the loop and its stop conditions already work. Say that, do not oversell it.

---

## 3. `cli.py`: the entry point

- Docstring (lines 1-4): the exit-code contract. 0 passed with nothing left for a person, 2 partly fixed, 1 error. Scripts and a future right-click item can read this.
- `run()` (lines 14-20): checks the path is a real `.pdf` (line 16), creates a temporary work folder that is deleted afterwards (line 18), builds the graph and calls `.invoke()` with the starting state (line 19). `notes: []` must be passed in so the reducer has a list to append to. `run()` is separate from `main()` so tests can call it without parsing arguments.
- `main()` (lines 23-44): `argparse` with a `fix` subcommand and three options. The `try/except` (lines 32-36) turns any error into one plain sentence, because a stack trace is unreadable to a screen reader user. Lines 37-38 print where the files are. Lines 40-44 decide exit code 0 or 2.

---

## 4. The nodes, in the order they run

### 4.1 `inspect_pdf.py`
Purpose: look before touching anything.
- Line 10: open with `pypdf`. Line 11: encrypted files are rejected with a plain message, because we cannot edit them.
- Lines 13-15: copy the file into the work folder as `working.pdf`. **Every later node edits this copy**, which is how the original is never changed.
- Lines 17-28: scanned-page heuristic. For each page get the text. The `try/except` is there because some PDFs make text extraction crash. A page is "scanned" if it has fewer than 20 characters of text **and** at least one image.
- Lines 30-33: builds the first notes, with correct singular/plural.
- Lines 34-36: **returns the initial values for everything the later nodes read** (`attempts: 0`, empty lists, `validated: None`). This is why later nodes can safely use `state.get(...)`.

Weakness: the 20-character rule is a heuristic. A page with a scanned photo and a short caption could be misjudged. A fix would be to compare image area to page area.

### 4.2 `ocr.py` (untested)
- Line 12: look for the `ocrmypdf` program. If missing (lines 13-18), **do not crash**. Add an `Issue` that says plainly the scanned pages are unreadable, and add a note. This is the "no silent failures" principle in code.
- Line 20: run `ocrmypdf --skip-text`, which leaves pages that already have text alone.
- Lines 21-25: nonzero exit means failure, record the last 200 characters of the error as an issue.
- Line 26: on success, point `working_pdf` at the OCR output.

Be upfront: this node has never been run for real. Your first job on a Windows machine is to install OCRmyPDF and test it on a scanned file.

### 4.3 `tag.py`
- Line 11: find the `opendataloader-pdf` command. Missing raises an error with install instructions, because without tagging nothing else makes sense.
- Line 17: run it with `-f tagged-pdf` and an output folder, with a 30-minute timeout.
- Line 18: the tool names its output `<stem>_tagged.pdf`, so the code computes that name.
- Lines 19-20: failure or missing output file raises an error that includes the tool's own message.
- Line 21: point `working_pdf` at the tagged file.

What tagging adds: a structure tree, which is what a screen reader walks to find headings, paragraphs, lists and tables, in reading order.

### 4.4 `metadata.py`
Purpose: the cheap fixes that took 8 of 10 files to passing.
- `detect_language` (lines 12-29): optional `langdetect` library. Reads the first 3 pages of text. Returns `None` if the library is missing, the text is under 40 characters, or detection fails. `DetectorFactory.seed = 0` makes detection deterministic, otherwise it can give different answers on repeated runs.
- `GENERIC_TITLES` and `_title_is_missing` (lines 32-37): a title like "Untitled" or "report.docx" counts as missing.
- Language choice (lines 42-50), in priority order: the user's `--lang`, then detected, then `en-US` assumed. **Each branch writes a note that says how the value was chosen**, so the report can ask the user to check it.
- `pikepdf.open(..., allow_overwriting_input=True)` (line 52): edits and saves the same file.
- Lines 53-57: if the title is missing, use the file name with `_` and `-` turned into spaces.
- Line 59: `/Lang` on the document root. This is what a screen reader uses to pick the voice.
- Lines 60-63: `DisplayDocTitle = True` so the reader shows the title, not the file name.
- Lines 64-67: write the title and the `pdfuaid:part = 1` marker into the XMP metadata, plus the old-style Info dictionary. PDF/UA requires the marker.
- Lines 68-70: pages with form fields get `/Tabs /S` so Tab follows the document structure.
- Lines 73-76: **increments `attempts`** and **records `last_repair_ids`**. These two values are what the router in `graph.py` reads. Read both files side by side.

### 4.5 `placeholders.py`
Purpose: stop the validator from lying to us.
- Regexes (lines 10-11): `GENERIC_ALT` matches empty text or things like "image 3". `OUR_PLACEHOLDER` matches the exact sentence we write, so we recognise our own work.
- `_walk` (lines 18-33): a depth-first walk of the structure tree. `objgen` is a PDF object's identity, and the `seen` set stops infinite loops, since PDF structure trees can share objects. It visits every element that has an `/S` (structure type), then goes into its children `/K`.
- `placeholders` (lines 36-71): maps each page object to its page number (line 41). The `visit` function:
  - A `/Figure` whose alt text is already our placeholder is only counted as pending (line 48). **This makes the node idempotent**: running it twice does not change anything.
  - A `/Figure` with missing or generic alt text gets: "Image on page N. No description available yet." (line 53).
  - A `/Form` element whose alt is "Annotation" is counted as an unlabeled form field (line 56).
- Lines 63-69: rebuilds the agent's issue list. It removes old chart and form issues first, then re-adds them with fresh counts, so repeated runs do not double-count.

Interview: *Why not write fake-but-plausible alt text?* A wrong description is worse than an honest "none yet", because a blind reader cannot check it.

### 4.6 `validate.py`
- `FIXABLE_BY_METADATA` (line 14): the veraPDF rule IDs that the metadata node can repair. **Be careful here:** this list came from the rules that failed in the prototype, and I have not proven each of the six IDs is fixed by the metadata node. Verify them against real failing files before you defend this in an interview.
- `PLAIN` (lines 17-24): translates rule codes into sentences a person can understand. Anything not listed falls back to veraPDF's own description.
- `_command` (lines 27-32): find veraPDF two ways: the `VERAPDF_CLASSPATH` environment variable (jar files run through Java) or a `verapdf` command on the PATH.
- `parse_result` (lines 35-44): pulls the rule summaries out of veraPDF's JSON. It is a separate pure function so it can be unit tested with saved JSON and no Java.
- `validate` (lines 47-62): no veraPDF means `validated: None` and an explanatory note (lines 49-51). Otherwise run it with `--flavour ua1`. If the output cannot be parsed, again `validated: None` (lines 54-58). Success returns the pass flag, the issues, and `fixable_ids`, which the router reads.

### 4.7 `report.py`
- Lines 11-16: builds output names `<name> (accessible).pdf` and `<name> (accessibility report).txt`, and copies the working file there. The original is never overwritten.
- Lines 18-27: chooses the one-line result from the combination of `validated` and `agent_issues`: not checked, passed with nothing left, passed but needs a person, or partly fixed.
- Lines 29-39: the report text. Plain sentences, a dash list, no tables, so a screen reader reads it cleanly.

**Known wart (a good first fix for you):** line 38 always says chart descriptions are not written yet, even for a PDF with no images. It should only appear when `placeholders_pending > 0`.

---

## 5. Tests

- `test_routing.py`: tests the two routing functions alone. No PDFs, no Java. This is the cheapest and most important test, because routing is the decision logic.
- `test_placeholders.py`: builds small PDFs in memory and checks that generic alt text is replaced and the node is idempotent.
- `test_validate_parse.py`: feeds saved veraPDF JSON into `parse_result`.
- `test_end_to_end.py`: runs the whole graph on a real PDF; skipped when opendataloader or Java is missing.

---

## 6. What a run looks like, step by step

For a 5-page syllabus with no tags:
1. `inspect` copies it, finds 5 pages, 0 scanned.
2. Router goes to `tag`. `tag` adds headings and reading order.
3. `metadata` sets language `en`, takes the title from the file name, writes the PDF/UA marker. `attempts = 1`.
4. `placeholders` finds no figures.
5. `validate` runs veraPDF. One font rule still fails and it is not fixable by metadata, so `fixable_ids` is empty.
6. Router returns `report`. `report` writes the two files.

---

## 7. Questions you should be able to answer

1. Why LangGraph instead of a plain script? Explicit state, conditional routing and a bounded loop that are easy to draw, test and extend with parallel chart descriptions and resumable runs.
2. How do you know the output is good? An independent validator (veraPDF) plus our own check for useless alt text, and a planned measured success table on about 100 real course PDFs.
3. Where does it fail? Fonts with no Unicode map, scanned pages (OCR untested), complex charts, merged-cell tables, math. Each one is recorded in the report instead of hidden.
4. Why not let an AI model write all the alt text? Our own test showed models get structured data mostly right but write wrong trend sentences. So the plan is: the model returns numbers only, code writes the sentence.
5. How do you protect the user's file? Work on a copy, save to a new name, never overwrite.
6. What would you do next? Chart descriptions with a local vision model, then easy entry points (right-click, file picker), then testing with a blind user.

## 8. Your homework before we continue

- Run `pytest -q` and read each test.
- Change the `max_attempts` default and the 20-character scanned-page threshold, and watch the behaviour change.
- Fix the report wart in section 4.7.
- Write down, in your own words, what `Annotated[list, operator.add]` does.
