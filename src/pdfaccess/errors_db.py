"""This module provides a class for managing an SQLite database of errors encountered during PDF processing.

Only ids, steps, error types, counts and dates are stored: never document text or file paths.
The file stays on this computer.
"""

import sqlite3

STEPS = [(1, "crop", 101), (2, "model", 201), (3, "check", 301),
         (4, "describe", 401), (5, "table layer", 501), (6, "write", 601)]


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

    def next_id(self, step):
        """Return the next available id for a given step."""
        count = self.conn.execute("SELECT COUNT(*) FROM errors WHERE step = ?", (step,)).fetchone()[0]
        error_id = "CH-" + str(step * 100 + count + 1)
        return error_id
