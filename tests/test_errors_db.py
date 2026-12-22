import sqlite3

import pytest

from pdfaccess.errors_db import STEPS, ErrorsDB, default_path


@pytest.fixture
def db():
    database = ErrorsDB(":memory:")                        # lives in memory only: tests leave no files
    yield database
    database.close()


def test_the_steps_and_errors_tables_are_created(db):
    tables = [name for (name,) in db.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert "steps" in tables and "errors" in tables


def test_the_six_steps_are_added_once_even_when_the_file_is_opened_again(tmp_path):
    path = str(tmp_path / "errors.db")
    ErrorsDB(path).close()
    db = ErrorsDB(path)
    assert db.conn.execute("SELECT step, name, first_id FROM steps ORDER BY step").fetchall() == STEPS
    db.close()


def test_foreign_keys_are_on_so_an_unknown_step_is_refused(db):
    assert db.conn.execute("PRAGMA foreign_keys").fetchone() == (1,)
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("INSERT INTO errors (id, step, error_type) VALUES ('CH-901', 9, 'OSError')")


def test_the_same_step_and_error_type_cannot_be_stored_twice(db):
    db.conn.execute("INSERT INTO errors (id, step, error_type) VALUES ('CH-101', 1, 'OSError')")
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("INSERT INTO errors (id, step, error_type) VALUES ('CH-102', 1, 'OSError')")


def test_next_id_starts_each_step_at_its_own_group(db):
    assert db.next_id(1) == "CH-101"
    assert db.next_id(6) == "CH-601"


def test_a_new_failure_gets_the_next_id_in_its_step(db):
    assert db.get_or_create(2, "KeyError") == "CH-201"
    assert db.get_or_create(2, "TimeoutError") == "CH-202"
    assert db.get_or_create(5, "ValueError") == "CH-501"


def test_the_same_failure_twice_gives_the_same_id_and_times_seen_2(db):
    assert db.get_or_create(1, "OSError") == db.get_or_create(1, "OSError")
    assert db.conn.execute("SELECT times_seen FROM errors WHERE id = 'CH-101'").fetchone() == (2,)


def test_a_new_failure_gets_its_first_and_last_seen_times(db):
    db.get_or_create(1, "OSError")
    first_seen, last_seen = db.conn.execute("SELECT first_seen, last_seen FROM errors").fetchone()
    assert first_seen and last_seen


def test_errors_are_still_there_after_closing_and_opening_the_file(tmp_path):
    path = str(tmp_path / "errors.db")
    db = ErrorsDB(path)
    db.get_or_create(3, "IndexError")
    db.close()
    db = ErrorsDB(path)
    assert db.conn.execute("SELECT id, times_seen FROM errors").fetchall() == [("CH-301", 1)]
    db.close()


def test_the_solutions_table_is_created(db):
    tables = [name for (name,) in db.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    assert "solutions" in tables


def test_a_solution_gets_its_own_number_and_one_try_by_default(db):
    error_id = db.get_or_create(1, "OSError")
    db.conn.execute("INSERT INTO solutions (error_id, position, repair) VALUES (?, 1, 'crop_again')", (error_id,))
    assert db.conn.execute("SELECT * FROM solutions").fetchall() == [(1, "CH-101", 1, "crop_again", 1, None)]


def test_two_solutions_in_the_same_position_for_one_error_are_refused(db):
    error_id = db.get_or_create(1, "OSError")
    db.conn.execute("INSERT INTO solutions (error_id, position, repair) VALUES (?, 1, 'crop_again')", (error_id,))
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("INSERT INTO solutions (error_id, position, repair) VALUES (?, 1, 'other')", (error_id,))


def test_a_solution_for_an_unknown_error_is_refused(db):
    with pytest.raises(sqlite3.IntegrityError):
        db.conn.execute("INSERT INTO solutions (error_id, position, repair) VALUES ('CH-999', 1, 'crop_again')")


def test_solutions_for_gives_the_solutions_in_order_of_position(db):
    error_id = db.get_or_create(1, "OSError")
    for position in (2, 1, 3):
        db.conn.execute("INSERT INTO solutions (error_id, position, repair) VALUES (?, ?, ?)",
                        (error_id, position, f"repair_{position}"))
    assert [row[:2] for row in db.solutions_for(error_id)] == [(1, "repair_1"), (2, "repair_2"), (3, "repair_3")]


def test_solutions_for_an_unknown_error_is_an_empty_list(db):
    assert db.solutions_for("CH-999") == []


def test_the_database_is_kept_in_the_same_folder_as_the_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert default_path() == str(tmp_path / "PDFAccess" / "errors.db")


def test_wayread_errors_db_chooses_another_file(tmp_path, monkeypatch):
    monkeypatch.setenv("WAYREAD_ERRORS_DB", str(tmp_path / "mine.db"))
    assert default_path() == str(tmp_path / "mine.db")
