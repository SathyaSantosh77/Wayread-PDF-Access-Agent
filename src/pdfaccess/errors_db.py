"""This module provides a class for managing an SQLite database of errors encountered during PDF processing.

Only ids, steps, error types, counts and dates are stored: never document text or file paths.
The file stays on this computer.
"""

import os
import sqlite3

STEPS = [(1, "crop", 101), (2, "model", 201), (3, "check", 301),
         (4, "describe", 401), (5, "table layer", 501), (6, "write", 601)]


def default_path():
    """Where the error database is kept: WAYREAD_ERRORS_DB if set, else the same folder as the window's settings."""
    if os.environ.get("WAYREAD_ERRORS_DB"):
        return os.environ["WAYREAD_ERRORS_DB"]
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "PDFAccess", "errors.db")


class ErrorsDB:
    def __init__(self, db_path):
        self.db_path = db_path
        self.conn = sqlite3.connect(self.db_path, timeout=5)
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.create_table()

    def close(self):
        """Close the database connection."""
        self.conn.close()

    def create_table(self):
        """Create the steps and errors tables if they don't exist, and add the six steps."""
        with self.conn:
            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS steps (
                    step INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    first_id INTEGER NOT NULL
                )''')
            self.conn.executemany("INSERT OR IGNORE INTO steps (step, name, first_id) VALUES (?, ?, ?)", STEPS)

            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS errors (
                    id TEXT PRIMARY KEY,
                    step INTEGER NOT NULL REFERENCES steps(step),
                    error_type TEXT NOT NULL,
                    times_seen INTEGER NOT NULL DEFAULT 1,
                    first_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    last_seen TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (step, error_type)
                )''')

            self.conn.execute('''
                CREATE TABLE IF NOT EXISTS solutions (
                    solution_id INTEGER PRIMARY KEY,
                    error_id TEXT NOT NULL REFERENCES errors(id),
                    position INTEGER NOT NULL,
                    repair TEXT NOT NULL,
                    max_tries INTEGER NOT NULL DEFAULT 1,
                    user_message TEXT,
                    UNIQUE (error_id, position))''')

    def next_id(self, step):
        """Return the next available id for a given step."""
        count = self.conn.execute("SELECT COUNT(*) FROM errors WHERE step = ?", (step,)).fetchone()[0]
        error_id = "CH-" + str(step * 100 + count + 1)
        return error_id

    def get_or_create(self, step, error_type):
        """Return the id of an existing error, or add it as a new error and return its new id."""
        with self.conn:
            row = self.conn.execute("SELECT id FROM errors WHERE step = ? AND error_type = ?", (step, error_type)).fetchone()
            if row is not None:
                # Error already exists, update times_seen and last_seen
                self.conn.execute("UPDATE errors SET times_seen = times_seen + 1, last_seen = CURRENT_TIMESTAMP WHERE id = ?", (row[0],))
                return row[0]
            # Error does not exist, insert a new row
            error_id = self.next_id(step)
            self.conn.execute("INSERT INTO errors (id, step, error_type) VALUES (?, ?, ?)", (error_id, step, error_type))
            return error_id

    def solutions_for(self, error_id):
        """Return a list of solutions for a given error id."""
        rows = self.conn.execute("SELECT position, repair, max_tries, user_message FROM solutions WHERE error_id = ? ORDER BY position", (error_id,)).fetchall()
        return rows