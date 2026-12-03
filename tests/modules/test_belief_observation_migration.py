"""An applied legacy database retains its evidence and supports rollback readers."""

import shutil
import sqlite3

from shared.db.migrations import MIGRATIONS_PATH, apply_migrations


def test_migration_066_preserves_legacy_rows_and_writers(tmp_path):
    previous = tmp_path / "previous"
    previous.mkdir()
    for migration in sorted(MIGRATIONS_PATH.glob("*.sql")):
        if migration.name.startswith("066_"):
            break
        shutil.copy2(migration, previous / migration.name)
    with sqlite3.connect(tmp_path / "legacy.db") as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript((MIGRATIONS_PATH.parent / "schema.sql").read_text())
        apply_migrations(conn, migrations_path=previous)
        conn.execute("INSERT INTO clients(id,name) VALUES ('a','A')")
        legacy_insert = """INSERT INTO belief_revisions
            (id,client_id,hypothesis_key,prior,likelihood,posterior,confidence,evidence_ref_json)
            VALUES (?,'a','fit',0.8,0.9,0.99,0.95,'{"score":0.8}')"""
        conn.execute(legacy_insert, ("before",))
        conn.commit()
        original = dict(conn.execute("SELECT * FROM belief_revisions").fetchone())
        apply_migrations(conn)
        upgraded = dict(conn.execute("SELECT * FROM belief_revisions").fetchone())
        assert {key: upgraded[key] for key in original} == original
        assert all(
            upgraded[key] is None
            for key in (
                "observation_id",
                "observation_hash",
                "algorithm_version",
                "prior_revision_id",
            )
        )
        # An old writer remains readable but cannot claim the v2 repair.
        conn.execute(legacy_insert, ("after",))
        conn.commit()
        apply_migrations(conn)
        assert conn.execute("SELECT count(*) FROM belief_revisions").fetchone()[0] == 2
        assert (
            conn.execute(
                "SELECT count(*) FROM schema_migrations WHERE name LIKE '066_%'"
            ).fetchone()[0]
            == 1
        )
