"""The list of fixers: which veraPDF rule each fixer repairs.

To add a fixer: write a function that takes the path of a PDF, repairs it, and returns how many things it changed,
then add one line to REGISTRY. validate marks the rule as fixable, and the repair step runs the fixer.
"""
from .artifact_marks import lift_tagged_out_of_artifacts
from .cidset import remove_bad_cidsets
from .control_codes import map_control_codes_to_space
from .embed_fonts import embed_standard_fonts
from .forms import split_form_tags, tag_form_fields
from .glyph_widths import fix_glyph_widths
from .headings import fix_heading_levels
from .links import add_link_descriptions, tag_untagged_links
from .repeated_forms import copy_repeated_forms
from .small_fixes import (add_identity_cid_to_gid_map, fill_file_names, map_unknown_tag_types, name_unnamed_layer_configs,
                          remove_bad_charsets, show_layers, wrap_list_item_bodies)
from .tables import fix_overlapping_cells, fix_table_rows
from .unicode_map import add_missing_unicode_maps
from .untagged_artifacts import mark_untagged_as_artifacts

# veraPDF rule id ("clause-test") -> (short name for the developer log, function)
REGISTRY = {
    "7.21.4.2-2": ("incorrect font checklists (CIDSet)", remove_bad_cidsets),
    "7.21.4.1-1": ("fonts that were not embedded", embed_standard_fonts),
    "7.21.4.2-1": ("incorrect font character lists (CharSet)", remove_bad_charsets),
    "7.21.3.2-1": ("CID fonts without a glyph map", add_identity_cid_to_gid_map),
    "7.10-1": ("unnamed layer configurations", name_unnamed_layer_configs),
    "7.10-2": ("layers switched by the viewer on its own", show_layers),
    "7.11-1": ("embedded files missing one of their names", fill_file_names),
    "7.21.8-1": ("control codes drawn as missing glyphs", map_control_codes_to_space),
    "7.21.4.1-2": ("control codes drawn as missing glyphs", map_control_codes_to_space),
    "7.21.7-1": ("fonts without a Unicode map", add_missing_unicode_maps),
    "7.18.5-2": ("links without a description", add_link_descriptions),
    "7.18.1-2": ("links without a description", add_link_descriptions),
    "7.18.5-1": ("links without a tag", tag_untagged_links),
    "7.4.2-1": ("heading levels that skip", fix_heading_levels),
    "7.21.5-1": ("glyph widths that disagree with the font", fix_glyph_widths),
    "7.2-15": ("overlapping table cells", fix_overlapping_cells),
    "7.20-2": ("drawing blocks with tags drawn more than once", copy_repeated_forms),
    "7.1-2": ("tagged content inside an Artifact", lift_tagged_out_of_artifacts),
    "7.1-3": ("shapes such as background boxes that were neither tagged nor marked as page decoration", mark_untagged_as_artifacts),
    "7.1-5": ("tag types missing from the role map", map_unknown_tag_types),
    "7.2-20": ("list items whose text was not inside a list body", wrap_list_item_bodies),
    "7.2-41": ("table rows of different widths", fix_table_rows),
    "7.2-42": ("table rows of different widths", fix_table_rows),
    "7.2-43": ("table rows of different widths", fix_table_rows),
    "7.18.4-2": ("form tags holding more than one field", split_form_tags),
    "7.18.4-1": ("form fields without a tag or description", tag_form_fields),
    "7.18.1-3": ("form fields without a tag or description", tag_form_fields),
}
