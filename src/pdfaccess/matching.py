"""Pair each picture found on a page with the Figure that the tagger made for it.

No PDF is opened here. This is plain list work, so it is easy to test.
"""


def match_pictures(images, figures):
    """images:  list of dicts from find_images(), each has a "page" (counted from 1).
    figures: list of dicts, one per Figure still waiting for a description, in reading order,
             each has a "page" too.

    Rule: on one page, if the number of pictures equals the number of figures (and is not zero),
    pair them in order: first picture with first figure, and so on.
    If the counts differ on a page, pair nothing there and remember the page.

    Return (pairs, skipped_pages):
      pairs         = list of (picture, figure), sorted by page then by position on the page
      skipped_pages = sorted list of page numbers where something was left unpaired
    """
    # every page that has at least one picture or one figure
    pages = sorted({pic["page"] for pic in images} | {fig["page"] for fig in figures})

    pairs = []
    skipped = []
    for page in pages:
        pictures_here = [pic for pic in images if pic["page"] == page]
        figures_here = [fig for fig in figures if fig["page"] == page]

        if len(pictures_here) == len(figures_here):
            pairs.extend(zip(pictures_here, figures_here))      # same counts: pair them in order
        else:
            skipped.append(page)                                # cannot be sure which is which
    return pairs, skipped
