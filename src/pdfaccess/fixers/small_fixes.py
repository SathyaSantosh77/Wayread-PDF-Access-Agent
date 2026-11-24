"""Three small fixers, each for a veraPDF rule that is a single missing or wrong entry.

  7.10-1     An optional-content (layer) configuration has no name. We name it.
  7.21.4.2-1 A Type 1 font carries an optional /CharSet list that does not match the font. We delete the list.
  7.21.3.2-1 A TrueType CID font has no /CIDToGIDMap. The PDF standard says a missing map means "Identity", so we write
             that down.

All three only write down or remove something the standard treats as optional or defaulted, so they cannot change how
the page looks.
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
