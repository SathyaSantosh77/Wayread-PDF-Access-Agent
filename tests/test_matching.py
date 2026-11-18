from pdfaccess.matching import match_pictures


def pic(page, top=0):
    return {"page": page, "top": top}


def fig(page, name="f"):
    return {"page": page, "name": name}


def test_nothing_in_nothing_out():
    assert match_pictures([], []) == ([], [])


def test_one_picture_and_one_figure_on_the_same_page_are_paired():
    p, f = pic(1), fig(1)
    assert match_pictures([p], [f]) == ([(p, f)], [])


def test_pictures_and_figures_are_paired_in_order():
    p1, p2 = pic(2, 100), pic(2, 400)
    f1, f2 = fig(2, "first"), fig(2, "second")
    pairs, skipped = match_pictures([p1, p2], [f1, f2])
    assert pairs == [(p1, f1), (p2, f2)]
    assert skipped == []


def test_each_page_is_matched_on_its_own():
    p1, p3 = pic(1), pic(3)
    f1, f3 = fig(1), fig(3)
    pairs, skipped = match_pictures([p1, p3], [f1, f3])
    assert pairs == [(p1, f1), (p3, f3)]
    assert skipped == []


def test_different_counts_on_a_page_pair_nothing_and_report_the_page():
    pairs, skipped = match_pictures([pic(1), pic(1)], [fig(1)])
    assert pairs == []
    assert skipped == [1]


def test_a_bad_page_does_not_stop_the_good_pages():
    good_p, good_f = pic(2), fig(2)
    pairs, skipped = match_pictures([pic(1), pic(1), good_p], [fig(1), good_f])
    assert pairs == [(good_p, good_f)]
    assert skipped == [1]


def test_a_picture_with_no_figure_is_reported():
    assert match_pictures([pic(4)], []) == ([], [4])


def test_a_figure_with_no_picture_is_reported():
    assert match_pictures([], [fig(5)]) == ([], [5])


def test_skipped_pages_are_sorted_and_have_no_repeats():
    pairs, skipped = match_pictures([pic(7), pic(7), pic(3)], [fig(7), fig(3), fig(3)])
    assert pairs == []
    assert skipped == [3, 7]
