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


def box(page, x0, top, x1, bottom):
    return {"page": page, "x0": x0, "top": top, "x1": x1, "bottom": bottom}


def test_a_figure_with_no_picture_inside_is_left_out_of_the_count():
    chart = box(3, 100, 100, 400, 300)
    drawing, real = fig(3, "drawing"), fig(3, "real")
    drawing["rect"], real["rect"] = None, (100, 100, 400, 300)
    assert match_pictures([chart], [drawing, real]) == ([(chart, real)], [])


def test_a_figure_holding_only_a_tiny_icon_is_left_out_of_the_count():
    chart = box(1, 100, 100, 400, 300)
    icon, real = fig(1, "icon"), fig(1, "real")
    icon["rect"], real["rect"] = (50, 50, 60, 60), (100, 100, 400, 300)
    assert match_pictures([chart], [icon, real]) == ([(chart, real)], [])


def test_a_tempting_wrong_pair_stays_skipped():
    # one big picture and one Figure, but the Figure's own picture is somewhere else on the page
    chart, elsewhere = box(2, 100, 100, 400, 300), fig(2, "photo below")
    elsewhere["rect"] = (100, 500, 400, 700)
    assert match_pictures([chart], [elsewhere]) == ([], [2])


def test_figures_in_another_order_than_their_pictures_are_paired_by_place():
    top_picture, bottom_picture = box(4, 50, 50, 300, 200), box(4, 50, 400, 300, 600)
    bottom_first, top_second = fig(4, "bottom"), fig(4, "top")       # reading order differs from top to bottom
    bottom_first["rect"], top_second["rect"] = (50, 400, 300, 600), (50, 50, 300, 200)
    assert match_pictures([top_picture, bottom_picture], [bottom_first, top_second]) == \
        ([(top_picture, top_second), (bottom_picture, bottom_first)], [])


def test_two_pictures_inside_one_figure_stay_skipped():
    left, right = box(5, 50, 50, 200, 200), box(5, 250, 50, 400, 200)
    both, other = fig(5, "both"), fig(5, "other")
    both["rect"], other["rect"] = (50, 50, 400, 200), (50, 500, 400, 700)
    assert match_pictures([left, right], [both, other]) == ([], [5])


def test_a_picture_in_no_figure_stays_unpaired_while_the_others_are_paired():
    logo, chart = box(6, 60, 50, 470, 150), box(6, 1250, 340, 1850, 760)
    line, real = fig(6, "thin line"), fig(6, "chart")
    line["rect"], real["rect"] = (0, 190, 1920, 193), (1250, 340, 1850, 760)   # a 3 pt line is not a picture
    assert match_pictures([logo, chart], [line, real]) == ([(chart, real)], [6])


def test_a_picture_drawn_twice_in_two_figures_on_the_same_spot_is_paired():
    first, again = box(7, 0, 0, 341, 549), box(7, 0, 0, 341, 549)
    one, two = fig(7, "one"), fig(7, "two")
    one["rect"], two["rect"] = (0, 0, 341, 549), (0, 0, 341.2, 549)              # rectangles a hair apart
    assert match_pictures([first, again], [one, two]) == ([(first, one), (again, two)], [])
