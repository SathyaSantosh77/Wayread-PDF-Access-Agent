"""Move tagged text out of form blocks (form XObjects) into the page itself.

Some files draw each page's text inside a form block: the page says "draw block X8" and X8 holds the text. The tagger
tags that text where it is, so the tags point into the block (a marked-content reference with /Stm). veraPDF accepts
this, but Adobe Acrobat does not hand such text to a screen reader: NVDA hears "heading level 1" and no words, and the
paragraphs are skipped altogether.

This copies each such block's drawing into the page, in the same place, with the block's position, clip and resources,
and moves its marked-content ids into the page's own numbering, so every tag points at the page. Only blocks that
are drawn once in the whole file are moved, and only when the block does not need its own transparency group (no
soft masks, no opacity below 1, no blend mode other than Normal): moving it cannot change how the page looks.
Blocks drawn inside a moved block are looked at again, so nested blocks are moved too.
"""
import pikepdf

USES = {"/Font": {"Tf": 0}, "/ExtGState": {"gs": 0}, "/XObject": {"Do": 0}, "/ColorSpace": {"cs": 0, "CS": 0},
        "/Shading": {"sh": 0}, "/Properties": {"BDC": 1, "DP": 1}}
PATTERN_OPS = {"scn", "SCN"}
PLAIN_BLEND = {"/Normal", "/Compatible"}


def _content_ops(page):
    return pikepdf.parse_content_stream(page)


def _count_uses(pdf):
    """How many times each form block is drawn, over every page and block."""
    counts, seen = {}, set()

    def visit(stream, resources):
        xobjects = (resources or {}).get("/XObject") or {}
        for operands, operator in pikepdf.parse_content_stream(stream):
            if str(operator) == "Do" and operands and operands[0] in xobjects:
                target = xobjects[operands[0]]
                if isinstance(target, pikepdf.Stream) and target.get("/Subtype") == "/Form":
                    counts[target.objgen] = counts.get(target.objgen, 0) + 1
                    if target.objgen not in seen:
                        seen.add(target.objgen)
                        visit(target, target.get("/Resources"))

    for page in pdf.pages:
        visit(page, page.obj.get("/Resources"))
    return counts


def _plain_transparency(form):
    """True when drawing the block's content straight onto the page looks the same as drawing it as a group: nothing
    in it is see-through (opacity below 1), masked or blended other than Normal. A test on a real file showed that
    see-through shapes look darker once they leave their group, so such blocks stay where they are."""
    group = form.get("/Group")
    if isinstance(group, pikepdf.Dictionary) and bool(group.get("/K", False)):
        return False
    states = ((form.get("/Resources") or {}).get("/ExtGState")) or {}
    for _, state in states.items():
        if not isinstance(state, pikepdf.Dictionary):
            return False
        for key in ("/ca", "/CA"):
            if key in state and float(state[key]) < 1:
                return False
        if "/SMask" in state and state.SMask != pikepdf.Name("/None"):
            return False
        blend = state.get("/BM")
        if blend is not None and (str(blend) if not isinstance(blend, pikepdf.Array) else str(blend[0])) not in PLAIN_BLEND:
            return False
    return True


def _merge_resources(pdf, page_resources, form_resources):
    """Add the block's resources to the page's. Returns {category: {old name: new name}} for names that had to change."""
    renames = {}
    for category, entries in (form_resources or {}).items():
        if category == "/ProcSet" or not isinstance(entries, pikepdf.Dictionary):
            continue
        if category not in page_resources:
            page_resources[category] = pikepdf.Dictionary()
        target = page_resources[category]
        for name, value in entries.items():
            if name in target:
                if target[name].is_indirect and value.is_indirect and target[name].objgen == value.objgen:
                    continue
                number, new = 1, None
                while new is None or new in target:
                    new = pikepdf.Name(f"{name}_w{number}")
                    number += 1
                target[new] = value
                renames.setdefault(category, {})[name] = new
            else:
                target[name] = value
    return renames


def _renamed(operands, operator, renames):
    name = str(operator)
    operands = list(operands)
    for category, uses in USES.items():
        if name in uses and category in renames:
            at = uses[name]
            if len(operands) > at and isinstance(operands[at], pikepdf.Name) and operands[at] in renames[category]:
                operands[at] = renames[category][operands[at]]
    if name in PATTERN_OPS and "/Pattern" in renames and operands and isinstance(operands[-1], pikepdf.Name) \
            and operands[-1] in renames["/Pattern"]:
        operands[-1] = renames["/Pattern"][operands[-1]]
    return operands


def _number(value):
    return float(value)


def _inline_one(pdf, page, name, form, tree, page_key):
    """Draw block `name` straight on the page. Returns True when done. A block drawn inside marked content (an
    artifact, say) is left where it is: its tagged text would end up inside that mark."""
    page_ops = [(list(operands), operator) for operands, operator in _content_ops(page)]
    depth, where = 0, None
    for index, (operands, operator) in enumerate(page_ops):
        if str(operator) in ("BDC", "BMC"):
            depth += 1
        elif str(operator) == "EMC":
            depth -= 1
        elif str(operator) == "Do" and operands and operands[0] == name:
            where = index if depth == 0 else None
            break
    if where is None:
        return False
    form_key = form.get("/StructParents")
    owners = list(tree[int(form_key)]) if form_key is not None and int(form_key) in tree else []
    page_owners = list(tree[page_key]) if page_key in tree else []
    offset = len(page_owners)

    renames = _merge_resources(pdf, page.obj.Resources, form.get("/Resources"))
    body = []
    for operands, operator in pikepdf.parse_content_stream(form):
        operands = _renamed(operands, operator, renames)
        if str(operator) == "BDC" and len(operands) > 1 and isinstance(operands[1], pikepdf.Dictionary) \
                and "/MCID" in operands[1]:
            properties = pikepdf.Dictionary(operands[1])
            properties.MCID = int(properties.MCID) + offset
            operands[1] = properties
        body.append((operands, operator))

    before = [([], pikepdf.Operator("q"))]
    matrix = form.get("/Matrix")
    if matrix is not None:
        before.append(([_number(v) for v in matrix], pikepdf.Operator("cm")))
    box = form.get("/BBox")
    if box is not None:
        x0, y0, x1, y1 = (_number(v) for v in box)
        before += [([min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)], pikepdf.Operator("re")),
                   ([], pikepdf.Operator("W")), ([], pikepdf.Operator("n"))]
    replacement = before + body + [([], pikepdf.Operator("Q"))]

    ops = page_ops[:where] + replacement + page_ops[where + 1:]
    page.obj.Contents = pdf.make_stream(pikepdf.unparse_content_stream(ops))
    del page.obj.Resources.XObject[name]

    if owners:
        tree[page_key] = pdf.make_indirect(pikepdf.Array(page_owners + owners))
        del tree[int(form_key)]
        for element in {o.objgen: o for o in owners if isinstance(o, pikepdf.Dictionary)}.values():
            _point_at_page(element, form, page, offset)
    return True


def _point_at_page(element, form, page, offset):
    kids = element.get("/K")
    single = not isinstance(kids, pikepdf.Array)
    items = [kids] if single else list(kids)
    changed = []
    for kid in items:
        if isinstance(kid, pikepdf.Dictionary) and kid.get("/Type") == "/MCR" and "/Stm" in kid \
                and kid.Stm.objgen == form.objgen:
            mcid = int(kid.MCID) + offset
            element_page = element.get("/Pg")
            if element_page is not None and element_page.objgen == page.obj.objgen:
                changed.append(mcid)
            else:
                changed.append(pikepdf.Dictionary(Type=pikepdf.Name.MCR, MCID=mcid, Pg=page.obj))
        else:
            changed.append(kid)
    element.K = changed[0] if single else pikepdf.Array(changed)


def _key_users(pdf):
    """{parent-tree number: how many pages, blocks and annotations use it}."""
    users, seen = {}, set()
    for page in pdf.pages:
        if "/StructParents" in page.obj:
            users[int(page.obj.StructParents)] = users.get(int(page.obj.StructParents), 0) + 1
        for annot in page.obj.get("/Annots") or []:
            if isinstance(annot, pikepdf.Dictionary) and "/StructParent" in annot:
                users[int(annot.StructParent)] = users.get(int(annot.StructParent), 0) + 1
        stack = [page.obj.get("/Resources")]
        while stack:
            resources = stack.pop()
            for _, xobject in ((resources or {}).get("/XObject") or {}).items():
                if isinstance(xobject, pikepdf.Stream) and xobject.objgen not in seen:
                    seen.add(xobject.objgen)
                    if "/StructParents" in xobject:
                        users[int(xobject.StructParents)] = users.get(int(xobject.StructParents), 0) + 1
                    stack.append(xobject.get("/Resources"))
    return users


def _has_own_marks(page):
    return any(str(operator) == "BDC" and len(operands) > 1 and isinstance(operands[1], pikepdf.Dictionary)
               and "/MCID" in operands[1] for operands, operator in _content_ops(page))


def _own_page_key(pdf, root, tree, page, users):
    """A parent-tree number used by this page alone. Some taggers give a page the same number as a block or a link;
    the page then gets a new number, keeping its list only when the page itself holds marked content."""
    key = page.obj.get("/StructParents")
    if key is not None and users.get(int(key), 0) <= 1:
        return int(key)
    new = int(root.get("/ParentTreeNextKey", max([k for k, _ in tree.items()] + [-1]) + 1))
    keep = key is not None and int(key) in tree and isinstance(tree[int(key)], pikepdf.Array) and _has_own_marks(page)
    tree[new] = pdf.make_indirect(pikepdf.Array(list(tree[int(key)]) if keep else []))
    page.obj.StructParents = new
    root.ParentTreeNextKey = new + 1
    users[new] = 1
    if key is not None:
        users[int(key)] -= 1
    return new


def inline_tagged_forms(path):
    """Move tagged form blocks into their pages (file saved in place). Returns how many blocks were moved."""
    moved = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        root = pdf.Root.get("/StructTreeRoot")
        if root is None or "/ParentTree" not in root:
            return 0
        tree = pikepdf.NumberTree(root.ParentTree)
        users = _key_users(pdf)
        shared = [page for page in pdf.pages
                  if "/StructParents" in page.obj and users.get(int(page.obj.StructParents), 0) > 1]
        for page in shared:                          # first give every page a number of its own
            _own_page_key(pdf, root, tree, page, users)
        for _ in range(5):                           # blocks inside moved blocks come up in the next pass
            uses = _count_uses(pdf)
            moved_now = 0
            for page in pdf.pages:
                xobjects = (page.obj.get("/Resources") or {}).get("/XObject") or {}
                candidates = [(name, form) for name, form in xobjects.items()
                              if isinstance(form, pikepdf.Stream) and form.get("/Subtype") == "/Form"
                              and "/StructParents" in form and uses.get(form.objgen) == 1 and _plain_transparency(form)]
                if not candidates:
                    continue
                users = _key_users(pdf)
                if any(users.get(int(form.StructParents), 0) > 1 for _, form in candidates):
                    candidates = [(n, f) for n, f in candidates if users.get(int(f.StructParents), 0) == 1]
                page_key = _own_page_key(pdf, root, tree, page, users)
                for name, form in candidates:
                    if _inline_one(pdf, page, name, form, tree, page_key):
                        moved_now += 1
            moved += moved_now
            if not moved_now:
                break
        if moved or shared:
            pdf.save(path)
    return moved
