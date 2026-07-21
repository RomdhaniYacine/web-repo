"""Couvre AC5 (schéma initialisé) et AC6 (persistance après redémarrage, idempotence)."""
from __future__ import annotations

from contextlib import closing

from gates.db import connect, count_commits, init_schema, table_names

_EXPECTED_TABLES = {"commit", "gate_run", "gate_log"}


def test_init_creates_expected_tables(tmp_path):  # AC5
    db = tmp_path / "gates.db"
    with closing(connect(str(db))) as conn:
        init_schema(conn)
        assert _EXPECTED_TABLES <= table_names(conn)
    assert db.exists()


def test_init_schema_is_idempotent(tmp_path):  # AC5 / AC6
    db = tmp_path / "gates.db"
    with closing(connect(str(db))) as conn:
        init_schema(conn)
        init_schema(conn)  # rejoué : ne doit pas lever ni dupliquer
        names = table_names(conn)
    assert _EXPECTED_TABLES <= names
    # une seule table par nom (pas de doublon)
    assert len(names) == len(set(names))


def test_data_survives_reconnect(tmp_path):  # AC6
    db = tmp_path / "gates.db"
    with closing(connect(str(db))) as conn:
        init_schema(conn)
        conn.execute(
            'INSERT INTO "commit" (sha, repo, received_at) VALUES (?, ?, ?)',
            ("abc123", "acme/x", "2026-07-21T00:00:00Z"),
        )
        conn.commit()

    # "redémarrage" : nouvelle connexion sur le même fichier + init rejoué
    with closing(connect(str(db))) as conn:
        init_schema(conn)
        assert count_commits(conn) == 1
        assert _EXPECTED_TABLES <= table_names(conn)
