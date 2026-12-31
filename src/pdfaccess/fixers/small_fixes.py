"""Seven small fixers, each for a veraPDF rule that is a single missing or wrong entry.

  7.10-1     An optional-content (layer) configuration has no name. We name it.
  7.10-2     A layer configuration has /AS, which makes a viewer switch layers by itself on printing or viewing. We
             remove it, and show every layer when the file opens (hidden by the author or not), so the screen reader
             gets the same content as the page.
  7.11-1     An embedded file has its name in /F but not /UF (or the other way). We fill the empty one: a missing /UF
             becomes "(Attachment) " and the /F name; a missing /F becomes the /UF name.
  7.21.4.2-1 A Type 1 font carries an optional /CharSet list that does not match the font. We delete the list.
  7.21.3.2-1 A TrueType CID font has no /CIDToGIDMap. The PDF standard says a missing map means "Identity", so we write
             that down.
  7.1-5      A tag type that PDF 1.7 does not know (such as /Strong or /Em from PDF 2.0, which Chrome writes) has no
             entry in the role map. We map it: the PDF 2.0 inline types to /Span, anything else to /Div.
  7.2-20     A list item (/LI) holds tags other than its label (/Lbl) and body (/LBody), as Chrome writes them. We put
             those tags, in their order, inside one new /LBody.

All but the layer fixer only write down or remove something the standard treats as optional or defaulted, so they
cannot change how the page looks. Showing a hidden layer can.
"""
import pikepdf


def name_unnamed_layer_configs(path):
    """Give every optional-content configuration a name. Returns how many were named."""
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        props = pdf.Root.get("/OCProperties")
        if props is None:
            return 0
        configs = []
        if "/D" in props:
            configs.append(("Default", props.D))
        for i, cfg in enumerate(props.get("/Configs", []), start=1):
            configs.append((f"Configuration {i}", cfg))
        for label, cfg in configs:
            name = cfg.get("/Name")
            if name is None or not str(name).strip():
                cfg["/Name"] = pikepdf.String(label)
                fixed += 1
        if fixed:
            pdf.save(path)
    return fixed


def remove_bad_charsets(path):
    """Delete the optional /CharSet list from the description of every embedded Type 1 font. Returns how many."""
    removed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for obj in pdf.objects:
            if isinstance(obj, pikepdf.Dictionary) and obj.get("/Type") == "/FontDescriptor" \
                    and "/CharSet" in obj and ("/FontFile" in obj or "/FontFile3" in obj):
                del obj["/CharSet"]
                removed += 1
        if removed:
            pdf.save(path)
    return removed


def add_identity_cid_to_gid_map(path):
    """Write /CIDToGIDMap /Identity into embedded TrueType CID fonts that lack it. Returns how many."""
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for obj in pdf.objects:
            if not isinstance(obj, pikepdf.Dictionary) or obj.get("/Subtype") != "/CIDFontType2":
                continue
            desc = obj.get("/FontDescriptor")
            if desc is not None and "/FontFile2" in desc and "/CIDToGIDMap" not in obj:
                obj["/CIDToGIDMap"] = pikepdf.Name.Identity
                fixed += 1
        if fixed:
            pdf.save(path)
    return fixed


def fill_file_names(path):
    """Give every embedded file both names, /F and /UF, from the one it has. A file with neither is left as it is,
    so no name is made up. Returns how many were filled."""
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for spec in pdf.objects:
            if not isinstance(spec, pikepdf.Dictionary) or "/EF" not in spec:
                continue
            f, uf = str(spec.get("/F", "")).strip(), str(spec.get("/UF", "")).strip()
            if f and not uf:
                spec["/UF"] = pikepdf.String(f"(Attachment) {f}")
            elif uf and not f:
                spec["/F"] = pikepdf.String(uf)
            else:
                continue
            fixed += 1
        if fixed:
            pdf.save(path)
    return fixed


def show_layers(path):
    """Remove /AS from every layer configuration and show every layer when the file opens. Returns how many changes
    were made, and a note naming the layers that were hidden and are now shown."""
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        props = pdf.Root.get("/OCProperties")
        if props is None:
            return 0, []
        fixed = 0
        for config in [props.get("/D")] + list(props.get("/Configs", [])):
            if isinstance(config, pikepdf.Dictionary) and "/AS" in config:
                del config["/AS"]
                fixed += 1
        hidden = []
        default = props.get("/D")
        if isinstance(default, pikepdf.Dictionary):
            on = {layer.objgen for layer in default.get("/ON", [])}
            off = {layer.objgen for layer in default.get("/OFF", [])}
            base_off = default.get("/BaseState") == pikepdf.Name.OFF
            hidden = [str(layer.get("/Name", "unnamed")) for layer in props.get("/OCGs", [])
                      if layer.objgen in off or (base_off and layer.objgen not in on)]
            if hidden:
                default.BaseState = pikepdf.Name.ON
                if "/OFF" in default:
                    del default["/OFF"]
                fixed += len(hidden)
        if fixed:
            pdf.save(path)
    note = f"Hidden layers were turned on, so the page and the screen reader show them: {', '.join(hidden)}."
    return fixed, [note] if hidden else []


# The standard tag types of PDF 1.7 (ISO 32000-1, 14.8.4): a type outside this list needs a role map entry
STANDARD_TYPES = {
    "Document", "Part", "Art", "Sect", "Div", "BlockQuote", "Caption", "TOC", "TOCI", "Index", "NonStruct", "Private",
    "P", "H", "H1", "H2", "H3", "H4", "H5", "H6", "L", "LI", "Lbl", "LBody", "Table", "TR", "TH", "TD", "THead",
    "TBody", "TFoot", "Span", "Quote", "Note", "Reference", "BibEntry", "Code", "Link", "Annot", "Ruby", "RB", "RT",
    "RP", "Warichu", "WT", "WP", "Figure", "Formula", "Form"}
INLINE_TYPES = {"Strong", "Em", "Sub"}                     # PDF 2.0 types that sit inside a line of text


def map_unknown_tag_types(path):
    """Add a role map entry for every tag type PDF 1.7 does not know. Returns how many types were mapped."""
    from ..nodes.placeholders import _walk
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        tree = pdf.Root.get("/StructTreeRoot")
        if tree is None:
            return 0
        role_map = tree.get("/RoleMap")
        known = set(str(key)[1:] for key in role_map.keys()) if role_map is not None else set()
        kinds = set()
        _walk(tree, lambda elem: kinds.add(str(elem.S)[1:]), set())
        unknown = sorted(kind for kind in kinds if kind not in STANDARD_TYPES and kind not in known)
        if not unknown:
            return 0
        if role_map is None:
            tree.RoleMap = role_map = pikepdf.Dictionary()
        for kind in unknown:
            role_map[pikepdf.Name("/" + kind)] = pikepdf.Name.Span if kind in INLINE_TYPES else pikepdf.Name.Div
        pdf.save(path)
    return len(unknown)


def wrap_list_item_bodies(path):
    """Put the tags of a list item that are not its label inside one /LBody. Returns how many items were fixed.
    Content marked straight on the item (a number, not a tag) stays where it is: moving it would need the parent tree."""
    from ..nodes.placeholders import _walk
    fixed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        tree = pdf.Root.get("/StructTreeRoot")
        if tree is None:
            return 0
        items = []
        _walk(tree, lambda elem: items.append(elem) if str(elem.S) == "/LI" else None, set())
        for item in items:
            kids = item.get("/K")
            kids = list(kids) if isinstance(kids, pikepdf.Array) else [kids]
            loose = [kid for kid in kids if isinstance(kid, pikepdf.Dictionary) and "/S" in kid
                     and str(kid.S) not in ("/Lbl", "/LBody")]
            if not loose:
                continue
            body = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.StructElem, S=pikepdf.Name.LBody, P=item,
                                                        K=pikepdf.Array(loose)))
            for kid in loose:
                kid.P = body
            first = kids.index(loose[0])
            item.K = pikepdf.Array([kid for kid in kids[:first] if kid not in loose] + [body]
                                   + [kid for kid in kids[first:] if kid not in loose])
            fixed += 1
        if fixed:
            pdf.save(path)
    return fixed
