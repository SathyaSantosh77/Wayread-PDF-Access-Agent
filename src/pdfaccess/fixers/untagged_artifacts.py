"""Rule 7.1-3: every piece of page content must be tagged or marked as an Artifact (content a screen reader skips).

In a file that is already tagged, the pieces left outside any mark are page furniture: background boxes, rules,
headers and footers that the program forgot to mark. Each shape drawn outside any mark (its path and the command
that paints it), each picture and each shading is wrapped in /Artifact BMC ... EMC. Nothing moves,
so the page looks the same; tagged content is not touched.
"""
import pikepdf

PATH = {"m", "l", "c", "v", "y", "h", "re"}                       # building a shape, before it is painted
PAINT = {"f", "F", "f*", "S", "s", "B", "B*", "b", "b*", "n"}     # painting it ("n" ends a clip with no paint)
ALONE = {"sh", "INLINE IMAGE"}                                     # drawn by one command (pictures: see _picture)


def _picture(instruction, pictures):
    """True for a Do that draws a picture. A drawing block may hold tagged content, so it is never wrapped."""
    return str(instruction.operator) == "Do" and str(instruction.operands[0]) in pictures


def _wrap(instructions, pictures=()):
    """The instructions with every shape, picture and shading outside any mark put inside an Artifact, and how many."""
    artifact = pikepdf.ContentStreamInstruction([pikepdf.Name.Artifact], pikepdf.Operator("BMC"))
    end = pikepdf.ContentStreamInstruction([], pikepdf.Operator("EMC"))
    out, shape, depth, in_text, wrapped = [], [], 0, False, 0
    for instruction in instructions:
        op = str(instruction.operator) if hasattr(instruction, "operator") else "INLINE IMAGE"
        if op in ("BMC", "BDC"):
            depth += 1
        elif op == "EMC":
            depth -= 1
        elif op == "BT":
            in_text = True
        elif op == "ET":
            in_text = False
        if depth or in_text:
            out += shape + [instruction]
            shape = []
            continue
        if op in PATH or op in ("W", "W*"):
            shape.append(instruction)
            continue
        if op in PAINT and shape:
            clip = any(str(i.operator) in ("W", "W*") for i in shape)
            if op == "n" or clip:                          # a clip changes what is drawn later: leave it as it is
                out += shape + [instruction]
            else:
                out += [artifact, *shape, instruction, end]
                wrapped += 1
            shape = []
            continue
        if op in ALONE or _picture(instruction, pictures):
            out += shape + [artifact, instruction, end]
            wrapped += 1
            shape = []
            continue
        out += shape + [instruction]
        shape = []
    return out + shape, wrapped


def mark_untagged_as_artifacts(path):
    """Wrap untagged shapes, pictures and shadings on every page of a tagged file in Artifacts. Returns how many."""
    total = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        if "/StructTreeRoot" not in pdf.Root:
            return 0                                       # an untagged file is re-tagged, not patched
        for page in pdf.pages:
            blocks = page.obj.get("/Resources", {}).get("/XObject", {})
            pictures = {name for name, block in blocks.items() if block.get("/Subtype") == "/Image"}
            out, wrapped = _wrap(pikepdf.parse_content_stream(page), pictures)
            if wrapped:
                page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(out))
                total += wrapped
        if total:
            pdf.save(path)
    return total
