"""Give a Figure tag to real pictures that have none, so a screen reader announces them (plan item W488).

The tagger sometimes leaves a chart or photo out of the tag tree, usually wrapped as an Artifact ("decoration").
A screen reader then skips it, and veraPDF does not notice. For each such picture we:

  1. wrap the one command that draws it ("/Im3 Do") in a marked-content sequence with a new number (MCID). When it
     sits inside an Artifact, that Artifact is closed just before it and opened again just after it;
  2. add a Figure tag that points to that number, with our placeholder description, and its ParentTree entry;
  3. put the tag in reading order, next to the tagged text the picture sits on or below (the same placing as links).

Only the marking changes; every drawing command stays as it was, so the page looks the same. Never tagged:
pictures under MIN_SIZE (bullets, icons), pictures drawn on three or more pages (logos, headers), pictures that cover
most of the page (backgrounds, scans), and pictures inside deeper marked content. A drawing block (Form XObject) that
holds a picture becomes one Figure as a whole, but only when it has no tags of its own; else it is left alone. Those
left alone are counted in the log.
"""
import pikepdf

from ..pdf_images import MIN_SIZE
from .links import _marked_content, _place

PLACEHOLDER = "Image on page {}. No description available yet."
PAGE_SHARE = 0.9                                               # a picture covering this much of the page is a background
GROUPS = ("/Document", "/Part", "/Art", "/Sect", "/Div", "/NonStruct", "/Figure")   # tags a Figure may sit in
REPEATED = 3                                                   # drawn on this many pages or more: a logo or header


def _multiply(a, b):
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2],
            a[2] * b[1] + a[3] * b[3], a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def _scan(page):
    """Walk the page's drawing commands. Yields (index, operands, matrix, marks) for each "Do": matrix is where it is
    drawn, marks the list of open marked-content tags as (name, has an MCID)."""
    matrix, saved, marks = [1, 0, 0, 1, 0, 0], [], []
    for index, (operands, operator) in enumerate(pikepdf.parse_content_stream(page)):
        name = str(operator)
        if name == "q":
            saved.append(matrix)
        elif name == "Q" and saved:
            matrix = saved.pop()
        elif name == "cm":
            matrix = _multiply([float(v) for v in operands], matrix)
        elif name in ("BMC", "BDC"):
            marks.append((str(operands[0]), len(operands) > 1 and isinstance(operands[1], pikepdf.Dictionary)
                          and "/MCID" in operands[1]))
        elif name == "EMC" and marks:
            marks.pop()
        elif name == "Do":
            yield index, operands, matrix, list(marks)


def _box(matrix, x0=0, y0=0, x1=1, y1=1):
    """The rectangle (x0, y0, x1, y1) on the page that the box x0..x1, y0..y1 is drawn into by matrix."""
    corners = [(x0, y0), (x1, y0), (x0, y1), (x1, y1)]
    xs = [matrix[0] * x + matrix[2] * y + matrix[4] for x, y in corners]
    ys = [matrix[1] * x + matrix[3] * y + matrix[5] for x, y in corners]
    return min(xs), min(ys), max(xs), max(ys)


def _real_block(block):
    """True for a drawing block (Form XObject) that holds a picture and has no marks of its own (tags or Artifacts), so
    the whole block can safely become one Figure."""
    holds = any(o.get("/Subtype") == "/Image" for o in block.get("/Resources", {}).get("/XObject", {}).values())
    data = block.read_bytes()
    return holds and b"BMC" not in data and b"BDC" not in data and "/StructParents" not in block


def tag_untagged_pictures(path, skip_pages=()):
    """Tag real pictures that have no tag. skip_pages: page numbers (from 1) to leave alone, e.g. scanned pages.
    Returns (how many were tagged, notes for the log)."""
    pieces = _marked_content(path)
    tagged, nested, in_blocks = 0, 0, 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            return 0, []
        tree = pikepdf.NumberTree(root.ParentTree)
        kids = root.get("/K")
        document = kids[0] if isinstance(kids, pikepdf.Array) and len(kids) else kids
        if not isinstance(document, pikepdf.Dictionary):
            return 0, []
        role_map = root.get("/RoleMap", {})

        def role(element):                                     # the standard tag name, through the RoleMap
            name = str(element.get("/S"))
            return str(role_map.get(name, name))

        pages_of = {}                                          # picture object -> pages it is drawn on
        for number, page in enumerate(pdf.pages, start=1):
            for name, image in page.resources.get("/XObject", {}).items():
                pages_of.setdefault(image.objgen, set()).add(number)
        key = int(root.get("/ParentTreeNextKey", max([k for k, _ in tree.items()] + [-1]) + 1))
        for number, page in enumerate(pdf.pages, start=1):
            if number in skip_pages:
                continue
            images = page.resources.get("/XObject", {})
            box = [float(v) for v in page.mediabox]
            area = (box[2] - box[0]) * (box[3] - box[1])
            found = []
            for index, operands, matrix, marks in _scan(page):
                image = images.get(str(operands[0])) if operands else None
                if image is None or any(has_mcid for _, has_mcid in marks):
                    continue                                   # nothing to draw, or already tagged
                if image.get("/Subtype") == "/Form":           # a drawing block: the whole block becomes the Figure
                    if not _real_block(image):
                        in_blocks += any(o.get("/Subtype") == "/Image"
                                         for o in image.get("/Resources", {}).get("/XObject", {}).values())
                        continue
                    form = [float(v) for v in image.get("/Matrix", [1, 0, 0, 1, 0, 0])]
                    x0, y0, x1, y1 = _box(_multiply(form, matrix), *[float(v) for v in image.BBox])
                else:
                    x0, y0, x1, y1 = _box(matrix)
                if (image.get("/Subtype") not in ("/Image", "/Form") or min(x1 - x0, y1 - y0) < MIN_SIZE
                        or (x1 - x0) * (y1 - y0) >= PAGE_SHARE * area or len(pages_of[image.objgen]) >= REPEATED):
                    continue                                   # decoration, background or logo: leave it
                if len(marks) > 1 or (marks and marks[0][0] != "/Artifact"):
                    nested += 1                                # inside other marked content: not safe to change
                    continue
                found.append((index, (x0, y0, x1, y1), bool(marks)))
            if not found:
                continue
            commands = list(pikepdf.parse_content_stream(page))
            used = [int(o[1].MCID) for o, op in commands if str(op) == "BDC" and len(o) > 1
                    and isinstance(o[1], pikepdf.Dictionary) and "/MCID" in o[1]]
            mcid = max(used + [-1]) + 1
            if "/StructParents" not in page.obj:
                page.obj.StructParents = key
                tree[key] = pdf.make_indirect(pikepdf.Array())
                key += 1
            numbers = tree[int(page.obj.StructParents)]
            artifact_marks = {}
            for index, _, in_artifact in found:
                if in_artifact:                                 # the Artifact's own opening command, to reopen it
                    depth = 0
                    for back in range(index - 1, -1, -1):
                        op = str(commands[back][1])
                        if op == "EMC":
                            depth += 1
                        elif op in ("BMC", "BDC"):
                            if depth == 0:
                                artifact_marks[index] = commands[back]
                                break
                            depth -= 1
            numbered = []
            for index, rect, in_artifact in found:             # tags first, in reading order
                element = pdf.make_indirect(pikepdf.Dictionary(
                    Type=pikepdf.Name.StructElem, S=pikepdf.Name.Figure, Pg=page.obj, K=mcid,
                    Alt=pikepdf.String(PLACEHOLDER.format(number))))
                spot = _place(tree, page, pikepdf.Dictionary(Rect=list(rect)), pieces.get(number - 1, []))
                if spot is not None and role(spot[0]) not in GROUPS:
                    # beside the paragraph (or heading) the text belongs to, not inside it
                    text, holder = spot[0], spot[0].get("/P")
                    at = next((i for i, kid in enumerate(holder.get("/K", [])) if kid == text), None) \
                        if isinstance(holder, pikepdf.Dictionary) and isinstance(holder.get("/K"), pikepdf.Array) else None
                    after = spot[1] > 0
                    spot = None if at is None or role(holder) not in GROUPS else (holder, at + after)
                if spot is None:
                    if not isinstance(document.get("/K"), pikepdf.Array):
                        document["/K"] = pikepdf.Array([document.K] if "/K" in document else [])
                    spot = (document, len(document.K))
                parent, at = spot
                element.P = parent
                parent.K.insert(at, element)
                while len(numbers) <= mcid:
                    numbers.append(None)
                numbers[mcid] = element
                numbered.append((index, in_artifact, mcid))
                mcid += 1
                tagged += 1
            tree[int(page.obj.StructParents)] = numbers
            for index, in_artifact, number_here in reversed(numbered):   # then the drawing, from the end
                start = pikepdf.ContentStreamInstruction([pikepdf.Name.Figure, pikepdf.Dictionary(MCID=number_here)],
                                                          pikepdf.Operator("BDC"))
                wrapped = [start, commands[index], pikepdf.ContentStreamInstruction([], pikepdf.Operator("EMC"))]
                if in_artifact:                                 # close the Artifact before the picture, reopen it after
                    reopen = artifact_marks[index]
                    wrapped = ([pikepdf.ContentStreamInstruction([], pikepdf.Operator("EMC"))] + wrapped
                               + [pikepdf.ContentStreamInstruction(list(reopen[0]), reopen[1])])
                commands[index:index + 1] = wrapped
            page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(commands))
        if tagged:
            root["/ParentTreeNextKey"] = key
            pdf.save(path)
    notes = [f"Gave a Figure tag to {tagged} picture{'s' if tagged != 1 else ''} that had none."] if tagged else []
    if nested or in_blocks:
        notes.append(f"Left untagged: {nested} picture(s) inside other marked content and {in_blocks} reused drawing "
                     "block(s) that already hold tags; changing them safely needs more care.")
    return tagged, notes
