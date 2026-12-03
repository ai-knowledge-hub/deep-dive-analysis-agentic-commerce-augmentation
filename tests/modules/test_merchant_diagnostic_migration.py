"""An applied 066 database upgrades without rewriting old experiment evidence."""

import shutil
import sqlite3

from shared.db.migrations import MIGRATIONS_PATH, apply_migrations


def test_067_preserves_old_experiments_and_applies_once(tmp_path):
    previous = tmp_path / "previous"
    previous.mkdir()
    for migration in sorted(MIGRATIONS_PATH.glob("*.sql")):
        if migration.name.startswith("067_"):
            break
        shutil.copy2(migration, previous / migration.name)
    with sqlite3.connect(tmp_path / "old.sqlite") as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript((MIGRATIONS_PATH.parent / "schema.sql").read_text())
        apply_migrations(conn, migrations_path=previous)
        conn.execute("INSERT INTO clients(id,name) VALUES ('a','A')")
        conn.execute("INSERT INTO brands(id,client_id,name) VALUES ('brand','a','A')")
        conn.execute(
            "INSERT INTO products(id,brand_id,name) VALUES ('product','brand','TV')"
        )
        conn.execute(
            "INSERT INTO experiments(id,client_id,product_id,name) VALUES ('exp','a','product','Old experiment')"
        )
        conn.commit()
        original = dict(conn.execute("SELECT * FROM experiments").fetchone())
        apply_migrations(conn)
        apply_migrations(conn)
        assert dict(conn.execute("SELECT * FROM experiments").fetchone()) == original
        assert (
            conn.execute(
                "SELECT count(*) FROM schema_migrations WHERE name LIKE '067_%'"
            ).fetchone()[0]
            == 1
        )
        assert not conn.execute("SELECT 1 FROM diagnostic_protocols").fetchone()
        conn.execute("DELETE FROM experiments WHERE id='exp'")
        conn.commit()
        assert not conn.execute("SELECT 1 FROM experiments").fetchone()
