"""One database connection per owner. SQLite locally or PostgreSQL on Render."""
import os
import sqlite3
import psycopg


def connect():
    url = os.getenv("KRIK_POSTGRES_URL")
    if url:
        return Postgres(url)
    if os.getenv("REQUIRE_POSTGRES") == "1":
        raise RuntimeError("Set KRIK_POSTGRES_URL before deploying")
    conn = sqlite3.connect(os.getenv("DB_PATH", "match.sqlite"))
    conn.row_factory = sqlite3.Row
    return conn


def named_row(cursor):
    # Support both positional reads and dict(row), like sqlite3.Row.
    names = [c.name for c in cursor.description] if cursor.description else []
    class Row(tuple):
        def keys(self):
            return names

        def __getitem__(self, key):
            return super().__getitem__(names.index(key) if isinstance(key, str) else key)
    return Row


class Postgres:
    def __init__(self, url):
        self.conn = psycopg.connect(url, autocommit=True, row_factory=named_row,
                                    connect_timeout=8, prepare_threshold=None)

    def executescript(self, schema):
        with self:
            for statement in schema.split(";"):
                sql = statement.strip()
                if not sql or sql.startswith("PRAGMA"):
                    continue
                sql = sql.replace("(id INTEGER PRIMARY KEY", "(id SERIAL PRIMARY KEY")
                sql = sql.replace("expiry INTEGER", "expiry DOUBLE PRECISION")
                sql = sql.replace("ts REAL", "ts DOUBLE PRECISION")
                self.execute(sql)

    def execute(self, sql, args=()):
        # Application SQL uses ? only for bound parameters.
        return self.conn.execute(sql.replace("?", "%s"), args)

    def __enter__(self):
        self.transaction = self.conn.transaction()
        return self.transaction.__enter__()

    def __exit__(self, *exc):
        return self.transaction.__exit__(*exc)

    def close(self):
        self.conn.close()
