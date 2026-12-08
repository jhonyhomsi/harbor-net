"""Create an EMPTY data/harbor.db: DESTROYS any existing database and all its data.

Deletes the database file if it exists, recreates the schema with init_db()
(no rows are inserted), then prints every table with its row count (all 0).
"""
from app.db import DB_PATH, init_db, query


def main() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    init_db()
    print("db:", DB_PATH)
    tables = query(
        "SELECT name FROM sqlite_master WHERE type = 'table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    )
    for row in tables:
        table = row["name"]
        print(f"{table}: {query(f'SELECT COUNT(*) AS n FROM {table}')[0]['n']}")


if __name__ == "__main__":
    main()
