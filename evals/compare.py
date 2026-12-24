"""Compare two batch runs: which files turned green, which got worse, and how each rule changed.

    python evals/compare.py OLD NEW

OLD and NEW are each a results.csv, or a folder whose results.csv files (for example one per shard) are read together.
Rows are matched by file name. Only the CSVs are read: no PDF is opened and veraPDF is not needed.
"""
import collections
import csv
import glob
import os
import sys


def load(path):
    """All rows of a results.csv, or of every results.csv under a folder, keyed by file name."""
    files = sorted(glob.glob(os.path.join(path, "**", "results.csv"), recursive=True)) if os.path.isdir(path) else [path]
    rows = {}
    for name in files:
        with open(name, encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rows[row["file"]] = row
    return rows


def _passed(row):
    return row.get("validated") == "True"


def _issues(row):
    """The ids left in a row, or None when the run is older than the issues_left column."""
    if "issues_left" not in row:
        return None
    return {i for i in row["issues_left"].split(";") if i}


def _stamp(rows):
    stamps = {(r.get("commit") or "?", r.get("model") or "?") for r in rows.values()}
    return ", ".join(f"commit {c}, model {m}" for c, m in sorted(stamps)) or "no rows"


def compare(old, new):
    """Return the comparison as a list of plain lines."""
    lines = [f"Old run: {len(old)} files ({_stamp(old)})", f"New run: {len(new)} files ({_stamp(new)})", ""]
    both = sorted(set(old) & set(new))
    green = [f for f in both if not _passed(old[f]) and _passed(new[f])]
    stopped = [f for f in both if _passed(old[f]) and not _passed(new[f])]
    lines.append(f"Passed: {sum(_passed(old[f]) for f in both)} -> {sum(_passed(new[f]) for f in both)} of {len(both)} files in both runs")
    lines += [f"Turned green: {len(green)}"] + [f"  {f}" for f in green]
    lines += [f"Stopped passing: {len(stopped)}"] + [f"  {f}" for f in stopped]

    changed = [f for f in both if _issues(old[f]) is not None and _issues(new[f]) is not None
               and _issues(old[f]) != _issues(new[f])]
    if changed:
        lines.append(f"Issues left changed: {len(changed)}")
        for f in changed:
            before, after = _issues(old[f]), _issues(new[f])
            mark = "WORSE " if len(after) > len(before) else ""
            lines.append(f"  {mark}{f}: {len(before)} -> {len(after)}" +
                         (f" (new: {' '.join(sorted(after - before))})" if after - before else ""))

    old_count, new_count = collections.Counter(), collections.Counter()
    for f in both:
        old_count.update(_issues(old[f]) or ())
        new_count.update(_issues(new[f]) or ())
    if any(_issues(old[f]) is None for f in both):
        lines.append("The old run has no issues_left column, so its rule counts show as 0.")
    lines.append("Files per rule, old -> new:")
    for rule in sorted(set(old_count) | set(new_count), key=lambda r: (-max(old_count[r], new_count[r]), r)):
        lines.append(f"  {rule}: {old_count[rule]} -> {new_count[rule]}")

    only_old, only_new = sorted(set(old) - set(new)), sorted(set(new) - set(old))
    lines += [f"Only in the old run: {len(only_old)}"] + [f"  {f}" for f in only_old]
    lines += [f"Only in the new run: {len(only_new)}"] + [f"  {f}" for f in only_new]
    return lines


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    print("\n".join(compare(load(sys.argv[1]), load(sys.argv[2]))))
