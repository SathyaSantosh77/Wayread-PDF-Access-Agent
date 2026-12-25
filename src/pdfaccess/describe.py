import math
import re

# A number as text: optional minus, then plain digits ("1234", "17.75") or digits in groups of three with commas
# ("1,234", "1,234.5") or with single spaces ("140 994", common in charts). Nothing else: "1,23" or "12.345,6" could
# mean two different numbers, so they are refused.
_NUMBER = re.compile(r"^-?(\d+|\d{1,3}(,\d{3})+|\d{1,3}( \d{3})+)(\.\d+)?$")
_CURRENCY = "$€£¥"


# The only units the model may send, and how a sentence says them. Pie charts already say "%" for their slices.
# Said once, at the end, when the numbers could not be checked against numbers printed on the chart.
ESTIMATE_SENTENCE = "These values are estimates read from the picture and may be a little off."

UNIT_WORDS = {"%": "percent", "$": "dollars", "€": "euros", "£": "pounds", "¥": "yen"}
_SCALE = re.compile(r"\b(thousand|million|billion|trillion)s?\b", re.IGNORECASE)
# Money named in an axis title ("Revenue in million U.S. dollars"): it beats the sign the model guessed.
_MONEY_NAMES = [("$", r"\bdollars?\b|\busd\b"), ("€", r"\beuros?\b|\beur\b"),
                ("£", r"\b(british|sterling) pounds?\b|\bpounds? sterling\b|\bgbp\b"), ("¥", r"\byen\b|\bjpy\b")]
# A measure named in an axis title ("kg"): the numbers are not money, whatever sign the model guessed.
_MEASURE = re.compile(r"\b(kg|kilograms?|tonnes?|tons|ha|hectares?|km|kilomet(re|er)s?|met(re|er)s?|lit(re|er)s?)\b",
                      re.IGNORECASE)


def parse_number_unit(value):
    """Like parse_number, but also say which unit sign the text carried: "17.75%" -> (17.75, "%"),
    "$1,234" -> (1234, "$"), "12" -> (12, None). (None, None) when it is not clearly a number. Never raises."""
    if isinstance(value, bool):
        return None, None
    if isinstance(value, int):
        return (value, None) if abs(value) < 1e300 else (None, None)     # a huge int would break float maths later
    if isinstance(value, float):
        return (value, None) if math.isfinite(value) else (None, None)
    if not isinstance(value, str):
        return None, None
    text = value.replace(" ", " ").replace(" ", " ").strip().replace("−", "-")
    unit = None
    if text.endswith("%"):
        text, unit = text[:-1].rstrip(), "%"
    if text and text[0] in _CURRENCY:                            # ("" is in every string, so check it exists)
        text, unit = text[1:].lstrip(), (None if unit else text[0])
        if unit is None:                                          # both "$" and "%": not one clear unit
            return None, None
    elif len(text) > 1 and text[0] == "-" and text[1] in _CURRENCY:
        if unit:
            return None, None
        text, unit = "-" + text[2:].lstrip(), text[1]
    if not _NUMBER.match(text):
        return None, None
    number = float(text.replace(",", "").replace(" ", ""))
    if not math.isfinite(number):
        return None, None
    return (int(number) if number.is_integer() and "." not in text else number), unit


def parse_number(value):
    """Turn one value from the chart model into a number, or None when it is not clearly a number.

    Accepts 12, 12.5, "12", "17.75%", "1,234", "1,234.5", "140 994", "$1,234", "€12", "-3", "−3" (a typographic minus),
    with spaces around it. Refuses booleans, "", "N/A", "12 kg", "1,23", "12.345,6", NaN, infinity. Never raises."""
    return parse_number_unit(value)[0]


def _numbers(values, units):
    """All values as numbers, or the original list unchanged if even one cannot be read (so the writer's own
    check refuses it and the chart keeps its honest placeholder). Unit signs found are added to `units`."""
    if not isinstance(values, list):
        return values
    # None means "this line has no point here" (a line that starts late or stops early); it is kept as None and
    # only the line writer accepts it. Any other value that cannot be read leaves the list unchanged.
    parsed = [(None, None) if value is None else parse_number_unit(value) for value in values]
    if any(number is None and value is not None for (number, _unit), value in zip(parsed, values)):
        return values
    units.update(unit for _number, unit in parsed if unit)
    return [number for number, _unit in parsed]


def _axis_unit(data):
    """The money sign an axis title names, "" when it names a measure such as kg instead, None when neither."""
    text = " ".join(str(data.get(axis) or "") for axis in ("y_label", "x_label"))
    for sign, pattern in _MONEY_NAMES:
        if re.search(pattern, text, re.IGNORECASE):
            return sign
    return "" if _MEASURE.search(text) else None


def _with_numbers(data):
    """A copy of the model's answer where numbers written as text ("17.75%", "1,234") are real numbers, and
    data["unit"] is ONE unit sign from UNIT_WORDS or None. Raises ValueError (= the honest placeholder) when the
    values carry different units, or a unit that disagrees with the model's "unit" field."""
    data = dict(data)
    found = set()
    if isinstance(data.get("values"), list):                    # bar, pie, donut
        data["values"] = _numbers(data["values"], found)
    if isinstance(data.get("series"), list):                    # line: one list of values per line
        data["series"] = [dict(line, values=_numbers(line.get("values"), found)) if isinstance(line, dict) else line
                          for line in data["series"]]
    if isinstance(data.get("points"), list):                    # scatter: [x, y] pairs
        data["points"] = [_numbers(point, found) if isinstance(point, list) else point for point in data["points"]]
    stated = data.get("unit")
    stated = stated.strip() if isinstance(stated, str) and stated.strip() in UNIT_WORDS else None   # anything else: ignored
    if len(found) > 1 or (stated and found and found != {stated}):
        raise ValueError("the values carry different units, so the numbers cannot be read with confidence")
    data["unit"] = stated or (found.pop() if found else None)
    named = _axis_unit(data)
    if named is not None and data["unit"] != "%":              # the axis title says what the numbers are
        data["unit"] = named or None
    # "Expenditure in billion GBP": a money unit keeps its size, so 5.7 is said "5.7 billion pounds"
    sizes = [_SCALE.search(str(data.get(axis) or "")) for axis in ("y_label", "x_label")]
    size = next((found.group(1).lower() for found in sizes if found), None)
    data["unit_size"] = size if data["unit"] in UNIT_WORDS and data["unit"] != "%" else None
    return data


def _amount(number, data):
    """A number as a sentence says it, with the chart's unit: "17.75 percent", "1234 dollars", or just "12"."""
    unit = data.get("unit")
    shown = _around(number, data) + _show(number)
    if data.get("unit_size"):
        shown += " " + data["unit_size"]
    return f"{shown} {UNIT_WORDS[unit]}" if unit in UNIT_WORDS else shown


def _around(number, data):
    """"around " when chart_check.py found the value a little off a number printed on the chart."""
    return "around " if number in (data.get("around") or ()) else ""


def _axis_label(text, data):
    """An axis title worth saying, or "" when there is none. A title that is only a number ("2000") or the same as
    one of the categories is a tick or a label the model copied by mistake, so it is left out too."""
    text = str(text or "").strip().rstrip(".").strip()           # the sentence adds its own full stop
    if not text or parse_number(text) is not None:
        return ""
    if text.casefold() in {str(c).strip().casefold() for c in data.get("categories") or []}:
        return ""
    return text


def _axes(data):
    """"The horizontal axis is X. The vertical axis is Y." with each half only when that axis has a real title."""
    x, y = _axis_label(data.get("x_label"), data), _axis_label(data.get("y_label"), data)
    return " ".join(([f"The horizontal axis is {x}."] if x else []) + ([f"The vertical axis is {y}."] if y else []))


def _axis_range(which, label, low, high):
    """Scatter plots: "The horizontal axis is Year, from 1 to 9." or, without a title, "... goes from 1 to 9."."""
    return f"The {which} axis is {label}, from {low} to {high}." if label else f"The {which} axis goes from {low} to {high}."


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


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _join(names):
    """["a"] -> "a", ["a", "b"] -> "a and b", ["a", "b", "c"] -> "a, b and c"."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def describe_grouped_bar(data):
    """A bar chart with two or more series (grouped or stacked bars): every value, group by group.

    data = {"categories": ["2019", "2020"], "series": [{"name": "Men", "values": [51, 49]},
                                                       {"name": "Women", "values": [44, 46]}], ...}"""
    categories, series = data['categories'], data['series']
    if not categories or len(series) < 2:
        raise ValueError("a bar chart with series needs groups and at least two series")
    names = []
    for number, entry in enumerate(series, start=1):
        values = entry.get('values') if isinstance(entry, dict) else None
        if not isinstance(values, list) or len(values) != len(categories):
            raise ValueError("every series needs exactly one value per group")
        if not all(_is_number(v) for v in values):
            raise ValueError("every value must be a number")
        names.append(str(entry.get('name') or "").strip() or f"Series {number}")
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError("two series have the same name, so the sentences would be unclear")

    parts = [
        _opener("Bar chart", data),
        _axes(data),
        f"There {'is 1 group' if len(categories) == 1 else f'are {len(categories)} groups'} "
        f"and {len(series)} series: {_join(names)}.",
    ]
    for index, group in enumerate(categories):
        bars = [f"{name} is {_amount(entry['values'][index], data)}" for name, entry in zip(names, series)]
        parts.append(f"{group}: {_join(bars)}.")

    every = [(name, group, value) for name, entry in zip(names, series)
             for group, value in zip(categories, entry['values'])]
    for word, target in (("highest", max(v for _n, _g, v in every)), ("lowest", min(v for _n, _g, v in every))):
        where = _join([f"{name} in {group}" for name, group, value in every if value == target])
        parts.append(f"The {word} is {where} at {_amount(target, data)}.")
    return " ".join(part for part in parts if part)


SHORT_LIMIT = 8          # more values than this: a short sentence, and every value goes in a real table after it
TABLE_SENTENCE = "All values are in the table that follows."


def _series_names(names):
    """"Week ending March 8, April 12 and May 3": the words every name starts with are said once."""
    words = [name.split() for name in names]
    same = 0
    while all(len(w) > same + 1 for w in words) and len({w[same].casefold() for w in words}) == 1:
        same += 1
    return _join([names[0]] + [" ".join(w[same:]) for w in words[1:]])


def _grouped_short(data):
    """Grouped bars: how many groups and series and their names, then each series' highest and lowest."""
    categories, series = data["categories"], data["series"]
    names = [str(entry.get("name") or "").strip() or f"Series {n}" for n, entry in enumerate(series, start=1)]
    groups = [str(group) for group in categories]
    parts = [_opener("Bar chart", data), f"There are {len(groups)} groups and {len(series)} series.",
             f"The groups are {_join(groups)}.", f"The series are {_series_names(names)}.", _axes(data)]
    for name, entry in zip(names, series):
        ends = []
        for word, target in (("highest", max(entry["values"])), ("lowest", min(entry["values"]))):
            where = _join([group for group, value in zip(groups, entry["values"]) if value == target])
            ends.append(f"{word} is {where} at {_amount(target, data)}")
        parts.append(f"{name}: {ends[0]}, {ends[1]}.")
    rows = [[group] + [_amount(entry["values"][i], data) for entry in series] for i, group in enumerate(groups)]
    return parts, ["Group"] + names, rows, len(groups) * len(series)


def _bar_short(data):
    """One series of bars: how many, then the 3 highest and the 3 lowest."""
    bars = sorted(zip(data["categories"], data["values"]), key=lambda bar: bar[1], reverse=True)
    top = _join([f"{name} at {_amount(value, data)}" for name, value in bars[:3]])
    bottom = _join([f"{name} at {_amount(value, data)}" for name, value in reversed(bars[-3:])])
    parts = [_opener("Bar chart", data), _axes(data), f"There are {len(bars)} bars.",
             f"The 3 highest are {top}.", f"The 3 lowest are {bottom}."]
    rows = [[str(name), _amount(value, data)] for name, value in zip(data["categories"], data["values"])]
    return parts, ["Name", "Value"], rows, len(bars)


def _line_short(data):
    """Line charts already say only each line's start, end, highest and lowest: the table adds every point."""
    series = data["series"]
    names = [str(line.get("name") or "").strip() or f"Line {n}" for n, line in enumerate(series, start=1)]
    rows = [[str(label)] + ["" if line["values"][i] is None else _amount(line["values"][i], data) for line in series]
            for i, label in enumerate(data["categories"])]
    count = sum(value is not None for line in series for value in line["values"])
    return [describe_line(data)], [_axis_label(data.get("x_label"), data) or "Point"] + names, rows, count


def _scatter_short(data):
    """Scatter plots already give only the ranges when there are many points: the table adds every point."""
    columns = [_axis_label(data.get("x_label"), data) or "Horizontal", _axis_label(data.get("y_label"), data) or "Vertical"]
    rows = [[_show(x), _amount(y, data)] for x, y in data["points"]]
    return [describe_scatter(data)], columns, rows, len(rows)


def short_with_table(data, page_text=None):
    """Bar, line and scatter charts with more than SHORT_LIMIT values: (short sentence, table columns, table rows),
    else None. The sentence gives the shape of the chart; every value goes in the table that follows it.
    Call it only after describe() accepted the data. Pie charts keep their full sentence."""
    kind = str(data.get("type", "")).lower()
    if kind not in ("bar", "line", "scatter"):
        return None
    data = _with_numbers(data)
    if data.get("title") and _already_on_the_page(data["title"], page_text):
        data = dict(data, title="")
    series = data.get("series") if isinstance(data.get("series"), list) else []
    if kind == "bar" and len(series) > 1:
        parts, columns, rows, count = _grouped_short(data)
    elif kind == "bar":
        if series and "values" not in data:                   # one series: an ordinary bar chart
            data = dict(data, values=series[0].get("values"))
        parts, columns, rows, count = _bar_short(data)
    elif kind == "line":
        parts, columns, rows, count = _line_short(data)
    else:
        parts, columns, rows, count = _scatter_short(data)
    if count <= SHORT_LIMIT:
        return None
    if "verified" in data and data["verified"] is not True and not data.get("all_checked"):
        parts.append(ESTIMATE_SENTENCE)
    parts.append(TABLE_SENTENCE)
    return " ".join(part for part in parts if part), columns, rows


def describe_bar(data):
    series = data.get('series')
    if isinstance(series, list) and len(series) > 1:            # grouped or stacked bars
        return describe_grouped_bar(data)
    if isinstance(series, list) and len(series) == 1 and 'values' not in data and isinstance(series[0], dict):
        data = dict(data, values=series[0].get('values'))       # one series: an ordinary bar chart
    categories, values = data['categories'], data['values']

    if not categories or len(categories) != len(values):
        raise ValueError("categories and values must be non-empty and the same length")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values):
        raise ValueError("every value must be a number")

    # 2. one sentence at a time
    parts = [
        _opener("Bar chart", data),
        _axes(data),
    ]
    bars = [f"{name} is {_amount(value, data)}" for name, value in zip(categories, values)]
    count = len(bars)
    parts.append(f"There {'is 1 bar' if count == 1 else f'are {count} bars'}: " + ", ".join(bars) + ".")

    # 3. highest and lowest only make sense with at least two bars
    if count > 1:
        top, bottom = max(values), min(values)
        parts.append(f"The highest is {' and '.join(_names_at(data, top))} at {_amount(top, data)}.")
        parts.append(f"The lowest is {' and '.join(_names_at(data, bottom))} at {_amount(bottom, data)}.")

    return " ".join(part for part in parts if part)

SKIPPED_SENTENCE = "The points skip every other quarter or month, so some points between them may be missing."
_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


def _step(label):
    """A quarter or month label as a running count ("2010 Q3" -> 2010*4+3, "Mar 2015" -> 2015*12+3), else None."""
    text = str(label).lower()
    year = re.search(r"(\d{4})|'(\d{2})", text)
    year = int(year.group(1) or 2000 + int(year.group(2))) if year else 0
    quarter = re.search(r"\bq([1-4])\b", text)
    if quarter:
        return year * 4 + int(quarter.group(1))
    month = next((i for i, m in enumerate(_MONTHS, 1) if re.search(rf"\b{m}", text)), None)
    return year * 12 + month if month else None


def _every_other(categories):
    """True when quarter or month labels go up by two each time (2010 Q1, 2010 Q3, ...): the model has likely read
    only the labelled points and skipped the ones between them."""
    steps = [_step(c) for c in categories]
    return len(steps) >= 4 and None not in steps and all(b - a == 2 for a, b in zip(steps, steps[1:]))


def describe_line(data):
    """Line chart: every line's start, end, highest and lowest point.

    A line may have gaps (None) when it starts late or stops early, as long as at least one line has a value for
    every category, so the categories are known to be real positions on the axis. Each line is then described over
    the points it has: "Romania has one point: 2.2 percent in 2009." """
    categories, series = data['categories'], data['series']
    if not series or not categories:
        raise ValueError("a line chart needs categories and at least one line")
    for s in series:
        if len(s['values']) != len(categories):
            raise ValueError("every line needs exactly one value per category")
        if not all(v is None or _is_number(v) for v in s['values']):
            raise ValueError("every value must be a number")
        if all(v is None for v in s['values']):
            raise ValueError("a line has no points")
    if not any(all(_is_number(v) for v in s['values']) for s in series):
        raise ValueError("no line has a value for every category, so the categories cannot be trusted")

    parts = [
        _opener("Line chart", data),
        _axes(data),
    ]

    lines = len(series)
    points = len(categories)
    verb = "is" if lines == 1 else "are"
    line_word = "line" if lines == 1 else "lines"
    point_word = "point" if points == 1 else "points"
    parts.append(f"There {verb} {lines} {line_word} and {points} {point_word}.")
    sentences = []
    for s in series:
        present = [(c, v) for c, v in zip(categories, s['values']) if v is not None]
        if len(present) == 1:
            (only_at, only), = present
            sentences.append(f"{s['name']} has one point: {_amount(only, data)} in {only_at}.")
            continue
        values = [v for _c, v in present]
        top, bottom = max(values), min(values)
        top_at = " and ".join(c for c, v in present if v == top)
        bottom_at = " and ".join(c for c, v in present if v == bottom)
        (first_at, first), (last_at, last) = present[0], present[-1]
        sentences.append(
            f"{s['name']} starts at {_amount(first, data)} in {first_at} and ends at {_amount(last, data)} in {last_at}. "
            f"Its highest point is {_amount(top, data)} in {top_at}. "
            f"Its lowest point is {_amount(bottom, data)} in {bottom_at}."
        )
    parts.append(" ".join(sentences))
    if _every_other(categories):
        parts.append(SKIPPED_SENTENCE)
    return " ".join(part for part in parts if part)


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

    # Printed percentages are said exactly as printed (19%, 11%, 68% stay that, even though they add up to 98):
    # the model said "%", or the values add up to about 100. Plain counts are turned into a share of the total.
    printed = data.get("percent_printed") or 97 <= total <= 103

    def share(value):
        return value if printed else round(value / total * 100, 1)

    # A label that is only a number ("75%", "58") is not a name: say that slice by its value alone.
    unnamed = [parse_number(label) is not None for label in slices]
    slice_texts = [f"{_around(value, data)}{_show(share(value))}%" if no_name
                   else f"{label} is {_around(value, data)}{_show(share(value))}%"
                   for label, value, no_name in zip(slices, values, unnamed)]
    parts.append(f"There are {len(slice_texts)} slices: " + ", ".join(slice_texts) + ".")
    if any(unnamed):                                  # "the largest slice is 75% at 75%" would repeat a number as a name
        return " ".join(part for part in parts if part)

    top, bottom = max(values), min(values)
    top_at = " and ".join(c for c, v in zip(slices, values) if v == top)
    bottom_at = " and ".join(c for c, v in zip(slices, values) if v == bottom)
    parts.append(f"The largest slice is {top_at} at {_around(top, data)}{_show(share(top))}%.")
    parts.append(f"The smallest slice is {bottom_at} at {_around(bottom, data)}{_show(share(bottom))}%.")
    return " ".join(part for part in parts if part)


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
        _axis_range("horizontal", _axis_label(data.get('x_label'), data), _show(min(xs)), _show(max(xs))),
        _axis_range("vertical", _axis_label(data.get('y_label'), data), _amount(min(ys), data), _amount(max(ys), data)),
        f"There {'is 1 point' if count == 1 else f'are {count} points'}.",
    ]
 
    if count <= 12:
        parts.append("The points are " + ", ".join(f"({_show(x)}, {_show(y)})" for x, y in points) + ".")
    return " ".join(part for part in parts if part)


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
        return " ".join(part for part in parts if part)
    some_empty = False
    for number, row in enumerate(rows, start=1):
        filled = [(name or "unnamed", value) for name, value in zip(columns, row) if value]
        some_empty = some_empty or len(filled) < len(columns)
        if filled:
            parts.append(f"Row {number}: " + ", ".join(f"{name} is {value}" for name, value in filled) + ".")
    if some_empty:
        parts.append("Cells that are not mentioned are empty.")
    parts.extend(_arrow_sentences(data.get("arrows"), columns + [c for row in rows for c in row]))
    return " ".join(part for part in parts if part)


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
    if kind != "table":                                         # tables keep their text cells as they are
        data = _with_numbers(data)                              # may raise ValueError: mixed units
    if kind in ("pie", "donut"):
        # a pie says "%" itself, so no unit word; but remember whether the values were printed as percentages
        data = dict(data, unit=None, percent_printed=data.get("unit") == "%" or bool(data.get("printed_percent")))
    if data.get("title") and _already_on_the_page(data["title"], page_text):
        data = dict(data, title="")
    try:
        sentence = writers[kind](data)
    except (KeyError, TypeError, AttributeError, IndexError) as error:
        # a field is missing or has the wrong kind of value: that is an unusable answer, not a crash
        raise ValueError(f"the chart data is incomplete ({type(error).__name__}: {error})") from error
    if kind != "table" and "verified" in data and data["verified"] is not True and not data.get("all_checked"):
        sentence += " " + ESTIMATE_SENTENCE                    # chart_check.py could not confirm the numbers
    return sentence


AI_DESCRIPTION = "AI description."
AI_DESCRIPTION_WORDS = 40
_NUMBER_IN_TEXT = re.compile(r"-?\d+(?:,\d{3})*(?:\.\d+)?")


def ai_description(text, printed=()):
    """The model's own words about a chart, for when it gave no data we can check, after "AI description.",
    at most 40 words. A sentence with a number is kept only when every number in it is printed on the
    chart (printed = the numbers Tesseract read); one a little off gets "around". None when nothing is left."""
    from .chart_check import agrees, near
    printed = list(printed)

    def year(number):                                # "from 2014 to 2015": a label on the axis, not a value
        return number is not None and number == int(number) and 1800 <= number <= 2100

    def say(match):
        number = parse_number(match.group())
        return f"around {match.group()}" if not year(number) and near(number, printed) else match.group()

    def checked(sentence):
        numbers = [parse_number(n) for n in _NUMBER_IN_TEXT.findall(sentence)]
        return all(n is not None and (year(n) or near(n, printed) or any(agrees(n, p) for p in printed))
                   for n in numbers)

    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", str(text or "").strip())    # "U.S. military" stays one sentence
    kept = [_NUMBER_IN_TEXT.sub(say, s) for s in sentences if s and checked(s)]
    if not kept:
        return None
    whole = []                                       # the full sentences that fit in 40 words
    for sentence in kept:
        if len(" ".join(whole + [sentence]).split()) > AI_DESCRIPTION_WORDS:
            break
        whole.append(sentence)
    words = " ".join(whole) or " ".join(kept[0].split()[:AI_DESCRIPTION_WORDS])   # one long sentence: cut it
    return f"{AI_DESCRIPTION} {words if words[-1] in '.!?' else words + '.'}"
