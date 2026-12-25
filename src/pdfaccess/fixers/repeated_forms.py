"""Rule 7.20-2: a drawing block (Form XObject) that holds tagged content may be drawn only once.

Repeated page headers are often one block drawn on many pages. Each extra placement gets its own copy of the block,
with its own tags placed in that page's reading order: after the tag drawn just before it, else before the page's
first tag. So a screen reader hears the header on every page where it is drawn.

A block whose marks belong to no tag (left over when a PDF was exported with its tags stripped; its number in the
tag tree points to something else) is not copied: its marks become Artifact marks. Nothing read changes: those marks
were never read, as they belong to no tag.
"""
import re

import pikepdf

_TAGGED_MARK = re.compile(rb"/[^\s/<>\[\]()]+\s*<<[^<>]*/MCID\s+\d+[^<>]*>>\s*BDC")


def _tagged_forms(page):
    """{resource name: block} of the page's drawing blocks that hold tagged content of their own."""
    blocks = page.obj.get("/Resources", {}).get("/XObject", {})
    return {str(name): block for name, block in blocks.items()
            if block.get("/Subtype") == "/Form" and "/StructParents" in block}


def _placements(page, names):
    """[(name, the MCID drawn just before it or None, the page's first MCID or None)] for each Do of a tagged block."""
    found, last, first = [], None, None
    for operands, operator in pikepdf.parse_content_stream(page):
        op = str(operator)
        if op == "BDC" and isinstance(operands[1], pikepdf.Dictionary) and "/MCID" in operands[1]:
            last = int(operands[1].MCID)
            first = last if first is None else first
        elif op == "Do" and str(operands[0]) in names:
            found.append([str(operands[0]), last])
    return [(name, before, first) for name, before in found]


def _leftover(block, marks):
    """True when the block's marks belong to no tag: its number points to nothing, or to something that is not
    its list of tags."""
    return not isinstance(marks, pikepdf.Array) or not any(isinstance(m, pikepdf.Dictionary) for m in marks)


def _to_artifact(pdf, block):
    block.write(_TAGGED_MARK.sub(b"/Artifact BMC", block.read_bytes()))
    if "/StructParents" in block:
        del block["/StructParents"]


def _copy(pdf, block, key):
    copy = pdf.make_stream(block.read_bytes())
    for name, value in block.items():
        if name not in ("/Length", "/Filter", "/DecodeParms", "/StructParents"):
            copy[name] = value
    copy.StructParents = key
    return copy


def _own_resources(page, name, copy):
    """Point this page's name at the copy, without changing other pages that share the same resources."""
    resources = pikepdf.Dictionary({k: v for k, v in page.obj.Resources.items()})
    resources.XObject = pikepdf.Dictionary({k: v for k, v in page.obj.Resources.XObject.items()})
    resources.XObject[name] = copy
    page.obj.Resources = resources


def _insert(tree, page, before, first, new):
    """Put the new tag after the tag of the MCID drawn just before the block, else before the page's first tag."""
    mcid, after = (before, True) if before is not None else (first, False)
    if mcid is None or "/StructParents" not in page.obj or int(page.obj.StructParents) not in tree:
        return False
    marks = tree[int(page.obj.StructParents)]
    if mcid >= len(marks) or not isinstance(marks[mcid], pikepdf.Dictionary):
        return False
    target = marks[mcid]
    parent = target.get("/P")
    if parent is None:
        return False
    if not isinstance(parent.get("/K"), pikepdf.Array):
        parent.K = pikepdf.Array([parent.K])
    for index, kid in enumerate(parent.K):
        if kid == target:
            for offset, element in enumerate(new):
                element.P = parent
                parent.K.insert(index + offset + (1 if after else 0), element)
            return True
    return False


def copy_repeated_forms(path):
    """Give every extra placement of a tagged drawing block its own copy and tags. Returns how many blocks changed."""
    copies = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            return 0
        tree = pikepdf.NumberTree(root.ParentTree)
        key = int(root.get("/ParentTreeNextKey", max([k for k, _ in tree.items()] + [-1]) + 1))
        seen = set()
        for page in pdf.pages:
            names = _tagged_forms(page)
            for name, before, first in _placements(page, names):
                block = names[name]
                if "/StructParents" not in block:        # already made an Artifact above
                    continue
                marks = tree[int(block.StructParents)] if int(block.StructParents) in tree else None
                if _leftover(block, marks):
                    _to_artifact(pdf, block)
                    copies += 1
                    continue
                if block.objgen not in seen:             # the first placement keeps the block itself
                    seen.add(block.objgen)
                    continue
                copy = _copy(pdf, block, key)
                own, new = [], {}                      # one new tag per original tag, holding its MCIDs in the copy
                for mcid, element in enumerate(marks):
                    if not isinstance(element, pikepdf.Dictionary):
                        own.append(None)
                        continue
                    if element.objgen not in new:
                        twin = pikepdf.Dictionary({k: v for k, v in element.items() if k not in ("/K", "/P", "/ID")})
                        twin.K = pikepdf.Array()
                        new[element.objgen] = pdf.make_indirect(twin)
                    twin = new[element.objgen]
                    twin.K.append(pikepdf.Dictionary(Type=pikepdf.Name.MCR, MCID=mcid, Pg=page.obj, Stm=copy))
                    own.append(twin)
                if not new or not _insert(tree, page, before, first, list(new.values())):
                    continue
                tree[key] = pikepdf.Array(own)
                _own_resources(page, name, copy)
                names[name] = copy
                key += 1
                copies += 1
        if copies:
            root.ParentTreeNextKey = key
            pdf.save(path)
    return copies
