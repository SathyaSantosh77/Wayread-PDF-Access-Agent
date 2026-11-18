def _opener(name, data):
    """"Bar chart titled X." or just "Bar chart." when there is no title (or it was left out as a repeat)."""
    title = str(data.get("title") or "").strip()
    return f"{name} titled {title}." if title else f"{name}."


def _plain(text):
    """Lower case, no punctuation, single spaces: so two spellings of one title compare equal."""
    return " ".join("".join(c if c.isalnum() else " " for c in str(text).lower()).split())


def _already_on_the_page(title, page_text):
    """True when the title is already real text on the page, so a screen reader hears it anyway."""
    title = _plain(title)
    return len(title) >= 4 and title in _plain(page_text or "")


def _show(number):
    """12.0 becomes "12"; 12.5 stays "12.5"."""
    return str(int(number)) if number == int(number) else str(number)


def _names_at(data, target):
    """Names of every bar whose value equals target (more than one when there is a tie)."""
    return [name for name, value in zip(data['categories'], data['values']) if value == target]


def describe_bar(data):
    categories, values = data['categories'], data['values']

    if not categories or len(categories) != len(values):
        raise ValueError("categories and values must be non-empty and the same length")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
        raise ValueError("every value must be a number")

    # 2. one sentence at a time
    parts = [
        _opener("Bar chart", data),
        f"The horizontal axis is {data['x_label']}. The vertical axis is {data['y_label']}.",
    ]
    bars = [f"{name} is {_show(value)}" for name, value in zip(categories, values)]
    count = len(bars)
    parts.append(f"There {'is 1 bar' if count == 1 else f'are {count} bars'}: " + ", ".join(bars) + ".")

    # 3. highest and lowest only make sense with at least two bars
    if count > 1:
        top, bottom = max(values), min(values)
        parts.append(f"The highest is {' and '.join(_names_at(data, top))} at {_show(top)}.")
        parts.append(f"The lowest is {' and '.join(_names_at(data, bottom))} at {_show(bottom)}.")

    return " ".join(parts)

def describe_line(data):

    if not data['series'] or not data['categories']:
        raise ValueError("a line chart needs categories and at least one line")
    for s in data['series']:
        if len(s['values']) != len(data['categories']):
            raise ValueError("every line needs exactly one value per category")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in s['values']):
            raise ValueError("every value must be a number")

    parts = [
        _opener("Line chart", data),
        f"The horizontal axis is {data['x_label']}. The vertical axis is {data['y_label']}.",
    ]

    lines = len(data['series'])
    points = len(data['categories'])
    verb = "is" if lines == 1 else "are"
    line_word = "line" if lines == 1 else "lines"
    point_word = "point" if points == 1 else "points"
    parts.append(f"There {verb} {lines} {line_word} and {points} {point_word}.")
    sentences = []
    for s in data['series']:
        values = s['values']
        categories = data['categories']
        top, bottom = max(values), min(values)
        top_at = " and ".join(c for c, v in zip(categories, values) if v == top)
        bottom_at = " and ".join(c for c, v in zip(categories, values) if v == bottom)
        sentences.append(
            f"{s['name']} starts at {_show(values[0])} in {categories[0]} and ends at {_show(values[-1])} in {categories[-1]}. "
            f"Its highest point is {_show(top)} in {top_at}. "
            f"Its lowest point is {_show(bottom)} in {bottom_at}."
        )
    parts.append(" ".join(sentences))
    return " ".join(parts)


def describe_pie(data):
    """Pie or donut chart (data["type"] is "pie" or "donut").

    data = {"type": "pie", "title": "Where the budget goes", "labels": ["Rent", "Food", "Travel"], "values": [50, 30, 20]}
    values may be percentages or raw counts: always report each slice as a percentage of the total.
    Say: kind and title, every slice with its percentage, the largest slice, the smallest slice (ties name every tied slice).
    """

    """
    Pie chart titled - Where the budget goes, 
    There are 3 slices: Rent is 50%, Food is 30% and Travel is 20%, 
    The largest slice is Rent at 50%. The smallest slice is Travel at 20%.

    """
    kind = data['type']
    slices = data['labels']
    values = data['values']

    # refuse data we cannot describe honestly; the caller keeps the placeholder
    if not slices or len(slices) != len(values):
        raise ValueError("a pie chart needs one value per label")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for v in values):
        raise ValueError("every value must be a number that is not negative")
    total = sum(values)
    if total <= 0:
        raise ValueError("the values must add up to more than zero")

    parts = [_opener(f"{kind.capitalize()} chart", data)]

    slice_texts = []
    for label, value in zip(slices, values):
        percent = value / total * 100
        slice_texts.append(f"{label} is {_show(round(percent, 1))}%")
    parts.append(f"There are {len(slice_texts)} slices: " + ", ".join(slice_texts) + ".")

    top, bottom = max(values), min(values)
    top_at = " and ".join(c for c, v in zip(slices, values) if v == top)
    bottom_at = " and ".join(c for c, v in zip(slices, values) if v == bottom)
    parts.append(f"The largest slice is {top_at} at {_show(round(top / total * 100, 1))}%.")
    parts.append(f"The smallest slice is {bottom_at} at {_show(round(bottom / total * 100, 1))}%.")
    return " ".join(parts)


def describe_scatter(data):

    points = data['points']

    # refuse data we cannot describe honestly; the caller keeps the placeholder
    if not isinstance(points, list) or not points:
        raise ValueError("a scatter plot needs a non-empty list of points")
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise ValueError("every point must be an [x, y] pair")
        if not all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in point):
            raise ValueError("every coordinate must be a number")

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    count = len(points)

    parts = [
        _opener("Scatter plot", data),
        f"The horizontal axis is {data['x_label']}, from {_show(min(xs))} to {_show(max(xs))}.",
        f"The vertical axis is {data['y_label']}, from {_show(min(ys))} to {_show(max(ys))}.",
        f"There {'is 1 point' if count == 1 else f'are {count} points'}.",
    ]
 
    if count <= 12:
        parts.append("The points are " + ", ".join(f"({_show(x)}, {_show(y)})" for x, y in points) + ".")
    return " ".join(parts)


def _cell(value):
    """Text of one table cell: text and numbers are fine, a missing cell is empty."""
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError("every cell must be text or a number")
    return _show(value) if isinstance(value, (int, float)) else value.strip()


def _arrow_sentences(arrows, cells):
    """One short sentence per arrow: "Replication points to DNA."

    Only arrows whose two ends are words that really appear in the table are kept. An arrow the model
    invented, or whose ends we cannot find, is dropped rather than read out."""
    if not isinstance(arrows, list):
        return []
    text = " ".join(cells).lower()
    sentences = []
    for arrow in arrows:
        if not isinstance(arrow, dict):
            continue
        try:
            start, end = _cell(arrow.get("from")), _cell(arrow.get("to"))
        except ValueError:
            continue
        if start and end and start.lower() in text and end.lower() in text and start.lower() != end.lower():
            sentence = f"{start} points to {end}."
            if sentence.lower() not in (x.lower() for x in sentences):
                sentences.append(sentence)
    return sentences


def describe_table(data):
    """A picture of a table. We only repeat the words and numbers that were read, row by row.

    Kept short on purpose: empty rows are not read out, and "the other cells are empty" is said once at the
    end instead of after every row."""
    columns, rows = data.get("columns"), data.get("rows")
    if not isinstance(columns, list) or not columns or not isinstance(rows, list) or not rows:
        raise ValueError("a table needs column names and at least one row")
    columns = [_cell(c) for c in columns]
    if not any(columns):
        raise ValueError("a table needs at least one column name")
    rows = [[_cell(c) for c in row] if isinstance(row, list) else None for row in rows]
    if any(row is None or len(row) != len(columns) for row in rows):
        raise ValueError("every row must have one cell per column")

    parts = [_opener("Table", data)]
    parts.append(f"It has {len(columns)} column{'s' if len(columns) != 1 else ''} and "
                 f"{len(rows)} row{'s' if len(rows) != 1 else ''} below the column names.")
    parts.append("The columns are: " + ", ".join(c or "unnamed" for c in columns) + ".")

    if len(rows) > 15 or len(columns) > 12:                 # too big to read out cell by cell
        parts.append("The table is too large to list here.")
        return " ".join(parts)
    some_empty = False
    for number, row in enumerate(rows, start=1):
        filled = [(name or "unnamed", value) for name, value in zip(columns, row) if value]
        some_empty = some_empty or len(filled) < len(columns)
        if filled:
            parts.append(f"Row {number}: " + ", ".join(f"{name} is {value}" for name, value in filled) + ".")
    if some_empty:
        parts.append("Cells that are not mentioned are empty.")
    parts.extend(_arrow_sentences(data.get("arrows"), columns + [c for row in rows for c in row]))
    return " ".join(parts)


def describe(data, page_text=None):
    """Pick the right writer from data["type"] (bar, line, pie, donut, scatter, table), ignoring capitals.
    Raise ValueError for a missing or unknown type.

    page_text is the real text of the page. When the chart's title is already there, we leave the title out
    of the sentence, so the reader does not hear it twice."""
    writers = {"bar": describe_bar, "line": describe_line, "pie": describe_pie,
               "donut": describe_pie, "scatter": describe_scatter, "table": describe_table}
    kind = str(data.get("type", "")).lower()
    if kind not in writers:
        raise ValueError(f"there is no description writer for chart type {kind!r}")
    if data.get("title") and _already_on_the_page(data["title"], page_text):
        data = dict(data, title="")
    return writers[kind](data)
