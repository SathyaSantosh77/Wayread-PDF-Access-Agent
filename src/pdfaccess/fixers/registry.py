"""The list of fixers: which veraPDF rule each fixer repairs.

To add a fixer: write a function that takes the path of a PDF, repairs it, and returns how many things it changed,
then add one line to REGISTRY. validate marks the rule as fixable, and the repair step runs the fixer.
"""
from .cidset import remove_bad_cidsets

# veraPDF rule id ("clause-test") -> (short name for the developer log, function)
REGISTRY = {
    "7.21.4.2-2": ("incorrect font checklists (CIDSet)", remove_bad_cidsets),
}
