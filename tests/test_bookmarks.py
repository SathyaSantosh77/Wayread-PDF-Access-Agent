import pikepdf

from pdfaccess.nodes.bookmarks import bookmarks
from test_carry_over_headings import make_pdf


def tree(path):
    """The bookmarks as (title, page counted from 1, [children])."""
    with pikepdf.open(path) as pdf:
        pages = {page.objgen: number for number, page in enumerate(pdf.pages, start=1)}

        def walk(items):
            return [(item.title, pages[item.destination[0].objgen], walk(item.children)) for item in items]

        with pdf.open_outline() as outline:
            return walk(outline.root)


def test_headings_become_bookmarks_nested_by_level_on_their_pages(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "H1", "Intro"), (1, "H2", "Why"), (2, "H2", "How"), (2, "P", "Text"),
                                         (3, "H1", "Results")], pages=3)
    result = bookmarks({"working_pdf": path})
    assert tree(path) == [("Intro", 1, [("Why", 1, []), ("How", 2, [])]), ("Results", 3, [])]
    assert result["notes"] == ["Added 4 bookmarks from the headings, nested by level."]


def test_a_deeper_heading_after_a_skip_still_sits_under_the_last_higher_one(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "H1", "Top"), (1, "H3", "Deep"), (1, "H2", "Middle")])
    bookmarks({"working_pdf": path})
    assert tree(path) == [("Top", 1, [("Deep", 1, []), ("Middle", 1, [])])]


def test_the_authors_own_bookmarks_are_kept_unchanged(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "H1", "Intro"), (1, "H2", "Why")])
    with pikepdf.open(path, allow_overwriting_input=True) as pdf:
        with pdf.open_outline() as outline:
            outline.root.append(pikepdf.OutlineItem("The author's own", 0))
        pdf.save(path)
    assert bookmarks({"working_pdf": path}) == {}
    assert tree(path) == [("The author's own", 1, [])]


def test_a_file_with_no_headings_gets_no_bookmarks_and_no_note(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "P", "Only text")])
    assert bookmarks({"working_pdf": path}) == {}
    assert tree(path) == []


def test_running_twice_does_not_add_them_twice(tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [(1, "H1", "Intro")])
    bookmarks({"working_pdf": path})
    assert bookmarks({"working_pdf": path}) == {}                   # the repair loop runs solve again
    assert tree(path) == [("Intro", 1, [])]
