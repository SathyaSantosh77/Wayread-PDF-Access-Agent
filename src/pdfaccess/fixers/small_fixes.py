"""Five small fixers, each for a veraPDF rule that is a single missing or wrong entry.

  7.10-1     An optional-content (layer) configuration has no name. We name it.
  7.10-2     A layer configuration has /AS, which makes a viewer switch layers by itself on printing or viewing. We
             remove it, and show every layer when the file opens (hidden by the author or not), so the screen reader
             gets the same content as the page.
  7.11-1     An embedded file has its name in /F but not /UF (or the other way). We fill the empty one: a missing /UF
             becomes "(Attachment) " and the /F name; a missing /F becomes the /UF name.
  7.21.4.2-1 A Type 1 font carries an optional /CharSet list that does not match the font. We delete the list.
  7.21.3.2-1 A TrueType CID font has no /CIDToGIDMap. The PDF standard says a missing map means "Identity", so we write
             that down.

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
