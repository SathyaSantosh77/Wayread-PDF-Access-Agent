"""Rule 7.1-2: tagged content may not sit inside an Artifact (content a screen reader skips).

Real content that was wrapped in an Artifact comes out of it: the Artifact mark is closed just before the tagged
piece and opened again just after it. No drawing command moves, so the page looks the same. A drawing block taken
out this way has its own untagged drawing marked as an Artifact, as it was before. A block whose marks belong to no
tag stays where it is, and its marks become Artifact marks (see repeated_forms.py).
"""
import pikepdf

from .repeated_forms import _leftover, _to_artifact


def _real(block, tree):
    """True when the block's marks belong to tags: its number in the tag tree points to its list of tags."""
    key = block.get("/StructParents")
    return key is not None and int(key) in tree and not _leftover(block, tree[int(key)])


def _tagged(block, seen, tree):
    """True when the drawing block, or a block it draws, holds tagged content that belongs to a tag."""
    if block.objgen in seen:
        return False
    seen.add(block.objgen)
    if _real(block, tree):
        return True
    blocks = block.get("/Resources", {}).get("/XObject", {})
    return any(child.get("/Subtype") == "/Form" and _tagged(child, seen, tree) for child in blocks.values())


def _mcid(operands, marks):
    """True when this mark's MCID belongs to a tag (marks = the tags of this page or block, by MCID)."""
    if len(operands) < 2 or not isinstance(operands[1], pikepdf.Dictionary) or "/MCID" not in operands[1]:
        return False
    mcid = int(operands[1].MCID)
    return isinstance(marks, pikepdf.Array) and mcid < len(marks) and isinstance(marks[mcid], pikepdf.Dictionary)


def _lift(instructions, blocks, taken, tree, marks):
    """The instructions with every tagged piece inside an Artifact taken out of it, and how many were taken out.
    The drawing blocks taken out are added to taken."""
    out, stack, reopen, lifted = [], [], [], 0
    for operands, operator in instructions:
        op = str(operator)
        name = str(operands[0]) if operands else ""
        tagged_block = op == "Do" and name in blocks and blocks[name].get("/Subtype") == "/Form" \
            and _tagged(blocks[name], set(), tree)
        if (tagged_block or (op == "BDC" and _mcid(operands, marks))) and "/Artifact" in [str(o[0][0]) for o in stack]:
            depth = len(stack) - [str(o[0][0]) for o in stack].index("/Artifact")
            closed = stack[-depth:]
            out += [pikepdf.ContentStreamInstruction([], pikepdf.Operator("EMC"))] * depth
            del stack[-depth:]
            lifted += 1
            if op == "Do":
                taken.add(blocks[name].objgen)
                out.append(pikepdf.ContentStreamInstruction(operands, operator))
                out += [pikepdf.ContentStreamInstruction(*mark) for mark in closed]
                stack += closed
                continue
            reopen.append((len(stack) + 1, closed))       # reopen after this tagged mark ends
        out.append(pikepdf.ContentStreamInstruction(operands, operator))
        if op in ("BMC", "BDC"):
            stack.append((list(operands), operator))
        elif op == "EMC" and stack:
            stack.pop()
            if reopen and reopen[-1][0] == len(stack) + 1:
                closed = reopen.pop()[1]
                out += [pikepdf.ContentStreamInstruction(*mark) for mark in closed]
                stack += closed
    return out, lifted


def lift_tagged_out_of_artifacts(path):
    """Take tagged content out of the Artifacts around it on every page and in every drawing block. Returns how
    many pieces were taken out."""
    total, done, taken = 0, set(), set()
    artifact = pikepdf.ContentStreamInstruction([pikepdf.Name.Artifact], pikepdf.Operator("BMC"))
    end = pikepdf.ContentStreamInstruction([], pikepdf.Operator("EMC"))
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            return 0
        tree = pikepdf.NumberTree(root.ParentTree)

        def fix(owner, resources, is_page):
            nonlocal total
            key = owner.obj.get("/StructParents") if is_page else owner.get("/StructParents")
            marks = tree[int(key)] if key is not None and int(key) in tree else None
            blocks = (resources or {}).get("/XObject", {})
            instructions = pikepdf.parse_content_stream(owner)
            wrapped = not is_page and owner.objgen in taken       # was drawn inside an Artifact: keep its drawing one
            if wrapped:
                instructions = [artifact, *instructions, end]
            out, lifted = _lift(instructions, blocks, taken, tree, marks)
            if lifted or wrapped:
                data = pikepdf.unparse_content_stream(out)
                if is_page:
                    owner.obj.Contents = pdf.make_stream(data)
                else:
                    owner.write(data)
                total += lifted
            for block in blocks.values():
                if block.get("/Subtype") == "/Form" and block.objgen not in done:
                    done.add(block.objgen)
                    if b"/MCID" in block.read_bytes() and not _real(block, tree):
                        _to_artifact(pdf, block)               # its marks belong to no tag
                        total += 1
                    fix(block, block.get("/Resources"), False)

        for page in pdf.pages:
            fix(page, page.obj.get("/Resources"), True)
        if total:
            pdf.save(path)
    return total
