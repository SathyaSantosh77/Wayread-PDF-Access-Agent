"""Pair each picture found on a page with the Figure that the tagger made for it.

No PDF is opened here. This is plain list work, so it is easy to test.
"""
from .pdf_images import MIN_SIZE


def _counts(figure):
    """A figure is counted unless we know it holds no picture of at least MIN_SIZE (a drawing, a tiny icon).
    figure["rect"] = (x0, top, x1, bottom) of its pictures, or None for none; no "rect" key = not known."""
    rect = figure.get("rect", ())
    return rect == () or (rect is not None and min(rect[2] - rect[0], rect[3] - rect[1]) >= MIN_SIZE)


def _inside(picture, rect):
    """True when at least half of the picture lies inside the figure's rectangle."""
    width = min(picture["x1"], rect[2]) - max(picture["x0"], rect[0])
    height = min(picture["bottom"], rect[3]) - max(picture["top"], rect[1])
    area = (picture["x1"] - picture["x0"]) * (picture["bottom"] - picture["top"])
    return width > 0 and height > 0 and width * height >= area / 2


def match_pictures(images, figures):
    """images:  list of dicts from find_images(), each has a "page" (counted from 1).
    figures: list of dicts, one per Figure still waiting for a description, in reading order,
             each has a "page" too.

    Rule: on one page, if the number of pictures equals the number of figures (and is not zero),
    pair them in order: first picture with first figure, and so on.
    If the counts differ on a page, pair nothing there and remember the page.
    Figures known to hold no real picture (see _counts) are left out of the count. When a figure's rectangle is
    known, its picture must lie inside it, or the whole page is skipped: a wrong pair is worse than none. When every
    figure's rectangle is known, pictures are paired by where they lie, not by order.

    Return (pairs, skipped_pages):
      pairs         = list of (picture, figure), sorted by page then by position on the page
      skipped_pages = sorted list of page numbers where something was left unpaired
    """
    # every page that has at least one picture or one figure (left-out figures included, so their page is seen)
    pages = sorted({pic["page"] for pic in images} | {fig["page"] for fig in figures})

    pairs = []
    skipped = []
    for page in pages:
        pictures_here = [pic for pic in images if pic["page"] == page]
        figures_here = [fig for fig in figures if fig["page"] == page and _counts(fig)]
        if figures_here and all(fig.get("rect") for fig in figures_here):
            # every figure's place is known: pair each picture with the first free figure it lies inside, whatever
            # the order (a picture drawn twice on the same spot then simply takes the next figure there). A picture
            # in no figure (a logo the tagger left untagged) stays unpaired and the page is still reported. A figure
            # holding more pictures than there are figures around those same pictures is not paired at all (which one
            # would it be?); a picture drawn twice inside two figures on the same spot is fine.
            def enough(fig):
                held = [pic for pic in pictures_here if _inside(pic, fig["rect"])]
                return len(held) <= sum(all(_inside(pic, other["rect"]) for pic in held) for other in figures_here)
            free = [fig for fig in figures_here if enough(fig)]
            for pic in pictures_here:
                fig = next((fig for fig in free if _inside(pic, fig["rect"])), None)
                if fig is not None:
                    free.remove(fig)
                    pairs.append((pic, fig))
            if len([pair for pair in pairs if pair[0]["page"] == page]) != max(len(pictures_here), len(figures_here)):
                skipped.append(page)
            continue
        together = list(zip(pictures_here, figures_here))

        if len(pictures_here) == len(figures_here) and all(fig.get("rect") is None or _inside(pic, fig["rect"])
                                                           for pic, fig in together):
            pairs.extend(together)                              # same counts, each in its place: pair them
        elif pictures_here or figures_here:
            skipped.append(page)                                # cannot be sure which is which
    return pairs, skipped
