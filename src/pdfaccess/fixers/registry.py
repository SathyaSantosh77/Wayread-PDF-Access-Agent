from .cidset import remove_bad_cidsets
from .unicode_map import add_missing_unicode_maps

# veraPDF rule id ("clause-test") -> (short name for the developer log, function)
REGISTRY = {
    "7.21.4.2-2": ("incorrect font checklists (CIDSet)", remove_bad_cidsets),
    "7.21.7-1": ("fonts without a Unicode map", add_missing_unicode_maps),
}
