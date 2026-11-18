"""Repair damaged colour tables of indexed pictures after tagging.

Some pictures keep their colours in a table: a list of colours, and each pixel is a number that points
into the list. A table for 256 colours must be exactly 768 bytes long (3 bytes per colour).

The tagger (opendataloader-pdf) sometimes writes the table back two bytes short, when the table holds
three backslash characters in a row. Adobe Acrobat then says "An error exists on this page" and may leave
the picture out. Found with MIT 7.012 chart-handout: original table 768 bytes, tagged copy 766.

We never trust the tagger with picture data: a table whose length is wrong is replaced by the table
of the same picture in the original file.
"""
import pikepdf

COMPONENTS = {"/DeviceGray": 1, "/CalGray": 1, "/DeviceRGB": 3, "/CalRGB": 3, "/Lab": 3, "/DeviceCMYK": 4}


def _components(base):
    """How many numbers one colour of this colour space needs, or None when we cannot tell."""
    if isinstance(base, pikepdf.Name):
        return COMPONENTS.get(str(base))
    if isinstance(base, pikepdf.Array) and len(base):
        kind = str(base[0])
        if kind == "/ICCBased":
            try:
                return int(base[1].N)
            except Exception:
                return None
        return COMPONENTS.get(kind)
    return None


def _table(cs):
    """(table bytes, number of bytes it should have) for an indexed colour space, or None."""
    if not isinstance(cs, pikepdf.Array) or len(cs) != 4 or str(cs[0]) != "/Indexed":
        return None
    n = _components(cs[1])
    if n is None:
        return None
    try:
        expected = (int(cs[2]) + 1) * n
        lookup = cs[3]
        data = lookup.read_bytes() if isinstance(lookup, pikepdf.Stream) else bytes(lookup)
    except Exception:
        return None
    return data, expected


def _indexed_pictures(pdf):
    """Yield (page number, picture) for every picture with an indexed colour space."""
    for number, page in enumerate(pdf.pages, start=1):
        seen = set()

        def walk(resources):
            xobjects = resources.get("/XObject") if resources is not None else None
            if xobjects is None:
                return
            for name in list(xobjects.keys()):
                item = xobjects[name]
                if item.objgen != (0, 0):
                    if item.objgen in seen:
                        continue
                    seen.add(item.objgen)
                subtype = str(item.get("/Subtype", ""))
                if subtype == "/Image" and _table(item.get("/ColorSpace")) is not None:
                    found.append((number, item))
                elif subtype == "/Form":
                    walk(item.get("/Resources"))

        found = []
        walk(page.get("/Resources"))
        yield from found


def restore_palettes(original_path, tagged_path):
    """Put back colour tables that the tagger damaged. Return how many were restored and how many could not be."""
    originals = {}
    with pikepdf.open(original_path) as original:
        for number, picture in _indexed_pictures(original):
            data, expected = _table(picture.ColorSpace)
            if len(data) == expected:
                key = (number, int(picture.get("/Width", 0)), int(picture.get("/Height", 0)), expected)
                originals.setdefault(key, data)
    restored = failed = 0
    with pikepdf.open(tagged_path, allow_overwriting_input=True) as tagged:
        for number, picture in _indexed_pictures(tagged):
            data, expected = _table(picture.ColorSpace)
            if len(data) == expected:
                continue
            key = (number, int(picture.get("/Width", 0)), int(picture.get("/Height", 0)), expected)
            good = originals.get(key)
            if good is None:
                failed += 1
                continue
            picture.ColorSpace[3] = pikepdf.String(good)
            restored += 1
        if restored:
            tagged.save(tagged_path)
    return restored, failed
