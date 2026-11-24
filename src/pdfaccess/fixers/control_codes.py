"""Fixer for veraPDF rules 7.21.8-1 and 7.21.4.1-2: a font draws a control code as a missing glyph (".notdef").

Some producers use the codes 9, 10 and 13 (tab, line feed, carriage return) as spacing inside a text string, in a font
that has no glyph for them. A reader draws nothing, a validator reports a missing glyph. The fix is to say in the
font's encoding that those codes mean "space", a glyph every font has, and to give them the width of a space.

Only embedded, non-symbolic TrueType fonts are handled, and only codes 0 to 31 inside the font's own code range that the
encoding does not already name. Everything else is left alone.
"""
import io

import pikepdf
from fontTools.ttLib import TTFont


def _has_space_glyph(font):
    try:
        tt = TTFont(io.BytesIO(bytes(font["/FontDescriptor"]["/FontFile2"].read_bytes())), lazy=True)
        for table in tt["cmap"].tables:
            if table.platformID in (0, 3) and 0x20 in table.cmap:
                return True
    except Exception:
        pass
    return False


def map_control_codes_to_space(path):
    """Returns the number of fonts changed."""
    changed = 0
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        for obj in pdf.objects:
            if not isinstance(obj, pikepdf.Dictionary) or obj.get("/Type") != "/Font" or obj.get("/Subtype") != "/TrueType":
                continue
            desc = obj.get("/FontDescriptor")
            if desc is None or "/FontFile2" not in desc or "/Widths" not in obj or "/FirstChar" not in obj:
                continue
            flags = int(desc.get("/Flags", 0))
            if not flags & 32 or flags & 4:                      # only non-symbolic fonts
                continue
            enc = obj.get("/Encoding")
            if isinstance(enc, pikepdf.Name):
                base, diffs = str(enc), []
            elif isinstance(enc, pikepdf.Dictionary):
                base, diffs = str(enc.get("/BaseEncoding", "/WinAnsiEncoding")), list(enc.get("/Differences", []))
            else:
                continue
            first, last = int(obj.FirstChar), int(obj.get("/LastChar", 255))
            named, code = set(), 0
            for item in diffs:
                if isinstance(item, pikepdf.Name):
                    named.add(code)
                    code += 1
                else:
                    code = int(item)
            codes = [c for c in range(max(first, 0), min(last, 31) + 1) if c not in named]
            widths = [float(w) for w in obj.Widths]
            if not codes or not first <= 32 <= last or len(widths) <= 32 - first or not _has_space_glyph(obj):
                continue
            space_width = widths[32 - first]
            for c in codes:
                widths[c - first] = space_width
                diffs += [c, pikepdf.Name.space]
            obj["/Widths"] = pikepdf.Array(widths)
            obj["/Encoding"] = pikepdf.Dictionary(Type=pikepdf.Name.Encoding, BaseEncoding=pikepdf.Name(base),
                                                  Differences=pikepdf.Array(diffs))
            changed += 1
        if changed:
            pdf.save(path)
    return changed
