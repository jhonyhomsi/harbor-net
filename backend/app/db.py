import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "harbor.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    """Create tables (and add missing columns). Inserts no rows."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = get_conn()
    try:
        conn.executescript(schema)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(devices)")}
        if "probe_error" not in cols:
            conn.execute("ALTER TABLE devices ADD COLUMN probe_error TEXT")
        mt_cols = {r[1] for r in conn.execute("PRAGMA table_info(mikrotik_routers)")}
        if "transport" not in mt_cols:
            conn.execute("ALTER TABLE mikrotik_routers ADD COLUMN transport TEXT NOT NULL DEFAULT 'rest'")
        conn.commit()
    finally:
        conn.close()


def query(sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
    conn = get_conn()
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def execute(sql: str, params: tuple | list = ()) -> int:
    conn = get_conn()
    try:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()
