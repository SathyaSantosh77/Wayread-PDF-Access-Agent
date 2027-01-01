from pdfaccess.graph import build_graph
from pdfaccess.nodes import solve as solve_module


def test_steps_run_in_order_and_each_sees_the_previous_result(monkeypatch):
    seen = []

    def first(state):
        seen.append(("first", state.get("working_pdf")))
        return {"working_pdf": "after-first.pdf", "attempts": 1, "notes": ["one"]}

    def second(state):
        seen.append(("second", state.get("working_pdf"), state.get("attempts")))
        return {"placeholders_pending": 2, "notes": ["two"]}

    def third(state):
        seen.append(("third", state.get("placeholders_pending")))
        return {"validated": True, "notes": ["three"]}

    monkeypatch.setattr(solve_module, "STEPS", (first, second, third))
    result = solve_module.solve({"working_pdf": "start.pdf", "notes": ["old"]})

    assert seen == [("first", "start.pdf"), ("second", "after-first.pdf", 1), ("third", 2)]
    assert result == {"working_pdf": "after-first.pdf", "attempts": 1, "placeholders_pending": 2,
                      "validated": True, "notes": ["one", "two", "three"]}   # old notes are not repeated


def test_a_step_that_returns_nothing_is_fine(monkeypatch):
    monkeypatch.setattr(solve_module, "STEPS", (lambda s: None, lambda s: {"validated": False}))
    assert solve_module.solve({}) == {"validated": False, "notes": []}


def test_the_real_steps_are_metadata_form_fields_placeholders_bookmarks_page_labels_validate_in_that_order():
    # form fields before placeholders, so a named field is no longer counted as 'Annotation';
    # bookmarks before validate, so the check sees the file with its bookmarks
    assert [step.__name__ for step in solve_module.STEPS] == ["metadata", "form_fields", "placeholders", "bookmarks",
                                                              "page_labels", "validate"]


def test_graph_loops_solve_and_apply_fixers():
    graph = build_graph().get_graph()
    edges = {(e.source, e.target) for e in graph.edges}
    assert ("tag", "solve") in edges
    assert ("solve", "apply_fixers") in edges
    assert ("apply_fixers", "solve") in edges
    assert ("solve", "describe_charts") in edges
    assert not {"metadata", "placeholders", "validate"} & set(graph.nodes)
