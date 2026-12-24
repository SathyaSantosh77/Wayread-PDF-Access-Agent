"""Glyph names used by TeX math fonts, and the characters they stand for.

The Adobe Glyph List covers ordinary letters and signs. TeX's math fonts (Computer Modern and the AMS fonts) also
contain pieces the Adobe list has never heard of: tall brackets built in several sizes, the big sum and integral signs,
wide accents. Their names are published and meaningful ("summationdisplay" is the big sum sign), so we can say what
they mean without guessing. This is the same idea as the TeX glyph list that LaTeX tools use.

Choices worth knowing about:
  * A bracket in a bigger size is still the same bracket, so "parenleftbigg" reads as "(".
  * Pieces of a bracket built from several parts (top, middle, bottom, extender) map to the Unicode bracket-piece
    characters.
  * Wide accents map to the combining accent character, since that is what they do to the letter under them.
"""

# name -> characters
TEX_NAMES = {
    # base names, so that the size variants (big, Big, bigg, Bigg) can be reduced to them
    "floorleft": "⌊", "floorright": "⌋", "ceilingleft": "⌈", "ceilingright": "⌉",
    "angbracketleft": "⟨", "angbracketright": "⟩", "radical": "√",
    "vextendsingle": "|", "vextenddouble": "‖", "bardbl": "‖", "arrowvertex": "⏐",
    # pieces of tall brackets and braces
    "parenlefttp": "⎛", "parenleftex": "⎜", "parenleftbt": "⎝",
    "parenrighttp": "⎞", "parenrightex": "⎟", "parenrightbt": "⎠",
    "bracketlefttp": "⎡", "bracketleftex": "⎢", "bracketleftbt": "⎣",
    "bracketrighttp": "⎤", "bracketrightex": "⎥", "bracketrightbt": "⎦",
    "bracelefttp": "⎧", "braceleftmid": "⎨", "braceleftbt": "⎩", "braceex": "⎪",
    "bracerighttp": "⎫", "bracerightmid": "⎬", "bracerightbt": "⎭",
    "radicalbt": "⎷", "radicaltp": "⏐", "radicalvertex": "⏐",
    # big operators, in running-text size and display size
    "summationtext": "∑", "summationdisplay": "∑", "producttext": "∏", "productdisplay": "∏",
    "coproducttext": "∐", "coproductdisplay": "∐", "integraltext": "∫", "integraldisplay": "∫",
    "contintegraltext": "∮", "contintegraldisplay": "∮", "uniontext": "⋃", "uniondisplay": "⋃",
    "intersectiontext": "⋂", "intersectiondisplay": "⋂", "unionmultitext": "⨄",
    "unionmultidisplay": "⨄", "unionsqtext": "⨆", "unionsqdisplay": "⨆",
    "logicalandtext": "⋀", "logicalanddisplay": "⋀", "logicalortext": "⋁", "logicalordisplay": "⋁",
    "circledottext": "⨀", "circledotdisplay": "⨀", "circleplustext": "⨁", "circleplusdisplay": "⨁",
    "circlemultiplytext": "⨂", "circlemultiplydisplay": "⨂",
    # wide accents
    "hatwide": "̂", "hatwider": "̂", "hatwidest": "̂",
    "tildewide": "̃", "tildewider": "̃", "tildewidest": "̃",
    # Computer Modern symbols (CMSY) and math italic (CMMI)
    "asteriskmath": "∗", "diamondmath": "⋄", "minusplus": "∓", "circleplus": "⊕",
    "circleminus": "⊖", "circlemultiply": "⊗", "circledivide": "⊘", "circledot": "⊙",
    "circlecopyrt": "◯", "openbullet": "◦", "equivasymptotic": "≍", "reflexsubset": "⊆",
    "reflexsuperset": "⊇", "precedesequal": "⪯", "followsequal": "⪰", "similar": "∼",
    "propersubset": "⊂", "propersuperset": "⊃", "lessmuch": "≪", "greatermuch": "≫",
    "precedes": "≺", "follows": "≻", "arrownortheast": "↗", "arrowsoutheast": "↘",
    "arrownorthwest": "↖", "arrowsouthwest": "↙", "similarequal": "≃", "arrowdblleft": "⇐",
    "arrowdblright": "⇒", "arrowdblup": "⇑", "arrowdbldown": "⇓", "arrowdblboth": "⇔",
    "arrowbothv": "↕", "arrowdblbothv": "⇕", "proportional": "∝", "element": "∈",
    "owner": "∋", "triangle": "△", "triangleinv": "▽", "negationslash": "̸", "mapsto": "↦",
    "universal": "∀", "existential": "∃", "logicalnot": "¬", "latticetop": "⊤",
    "perpendicular": "⊥", "aleph": "ℵ", "union": "∪", "intersection": "∩", "unionmulti": "⊎",
    "logicaland": "∧", "logicalor": "∨", "turnstileleft": "⊢", "turnstileright": "⊣",
    "unionsq": "⊔", "intersectionsq": "⊓", "subsetsqequal": "⊑", "supersetsqequal": "⊒",
    "clubsuit": "♣", "diamondsuit": "♢", "heartsuit": "♡", "spadesuit": "♠", "nabla": "∇",
    "emptyset": "∅", "Rfractur": "ℜ", "Ifractur": "ℑ", "epsilon1": "ϵ", "theta1": "ϑ",
    "pi1": "ϖ", "rho1": "ϱ", "sigma1": "ς", "phi1": "ϕ", "arrowhookleft": "↩",
    "arrowhookright": "↪", "harpoonleftup": "↼", "harpoonleftdown": "↽", "harpoonrightup": "⇀",
    "harpoonrightdown": "⇁", "slurbelow": "⌣", "slurabove": "⌢", "lscript": "ℓ",
    "weierstrass": "℘", "vector": "⃗", "dotlessj": "ȷ", "flat": "♭", "natural": "♮",
    "sharp": "♯",
    # AMS symbols (MSAM, MSBM)
    "squaresolid": "■", "square": "□", "notfollowsoreql": "⋡",
    # accents and overlays (txfonts, Computer Modern): combining characters, like the wide accents above
    "dotacc": "̇", "vec": "⃗", "suppress": "̷",
    # Not in this table on purpose: "bracehtipdownleft", "bracehtipdownright", "bracehtipupleft", "bracehtipupright".
    # They are the four pieces TeX builds a horizontal brace (overbrace, underbrace) from. The same piece is the end
    # of one kind of brace and the middle of the other, so no single character is honest for them. unicode_map.py
    # works out per document which kind of brace each piece is drawn in (see BRACES below).
}

# The order TeX draws the four pieces of a horizontal brace in, and the brace that order makes.
BRACES = {
    ("bracehtipupleft", "bracehtipdownright", "bracehtipdownleft", "bracehtipupright"): "⏟",    # underbrace
    ("bracehtipdownleft", "bracehtipupright", "bracehtipupleft", "bracehtipdownright"): "⏞",    # overbrace
}

# Glyph names some symbol ("pi") fonts use, checked against the glyph's own outline.
# Linotype names a glyph by a catalogue number ("H17074"). Each one below was drawn and has an unmistakable shape.
PI_NAMES = {
    "H17074": "▼",           # Universal Pi: a solid triangle pointing down (IRS forms)
    # Mathematical Pi (World Bank). H5007, a bar one em wide, is left out: em dash or a rule, the shape does not say.
    "H11001": "+", "H11002": "−", "H11003": "×", "H11005": "=", "H9266": "π", "H11545": "+", "H11546": "−",
    "H20898": "(", "H20899": ")", "H20900": "[", "H20901": "]", "H20907": "/", "H20862": "/",
    "envelope": "✉",         # FontAwesome: an icon font names each icon by its meaning
}

# glyph names that stand for a blank: they draw nothing, so a space is the honest reading
BLANK_NAMES = {"CR", "LF", "NUL", "nonmarkingreturn", "controlCR", "controlLF"}

# CMEX10 (TeX math extension font): the standard code layout. Some producers rename the glyphs "C12" and so on;
# for a font that is identifiably CMEX we can read the layout instead. Codes 0 to 31 are the bracket sizes.
CMEX_LAYOUT = {
    0: "parenleftbig", 1: "parenrightbig", 2: "bracketleftbig", 3: "bracketrightbig", 4: "floorleftbig",
    5: "floorrightbig", 6: "ceilingleftbig", 7: "ceilingrightbig", 8: "braceleftbig", 9: "bracerightbig",
    10: "angbracketleftbig", 11: "angbracketrightbig", 12: "vextendsingle", 13: "vextenddouble", 14: "slashbig",
    15: "backslashbig", 16: "parenleftBig", 17: "parenrightBig", 18: "parenleftbigg", 19: "parenrightbigg",
    20: "bracketleftbigg", 21: "bracketrightbigg", 22: "floorleftbigg", 23: "floorrightbigg", 24: "ceilingleftbigg",
    25: "ceilingrightbigg", 26: "braceleftbigg", 27: "bracerightbigg", 28: "angbracketleftbigg",
    29: "angbracketrightbigg", 30: "slashbigg", 31: "backslashbigg",
}

# CMSY10 (TeX math symbols font): codes 0 to 31, which producers also rename "C0" and so on.
CMSY_LAYOUT = {
    0: "minus", 1: "periodcentered", 2: "multiply", 3: "asteriskmath", 4: "divide", 5: "diamondmath",
    6: "plusminus", 7: "minusplus", 8: "circleplus", 9: "circleminus", 10: "circlemultiply", 11: "circledivide",
    12: "circledot", 13: "circlecopyrt", 14: "openbullet", 15: "bullet", 16: "equivasymptotic", 17: "equivalence",
    18: "reflexsubset", 19: "reflexsuperset", 20: "lessequal", 21: "greaterequal", 22: "precedesequal",
    23: "followsequal", 24: "similar", 25: "approxequal", 26: "propersubset", 27: "propersuperset", 28: "lessmuch",
    29: "greatermuch", 30: "precedes", 31: "follows",
}
