"""Persistance SQLite (stdlib, SQL explicite).

`init_schema` est idempotent (le DDL est en `CREATE TABLE IF NOT EXISTS`), donc un redémarrage
ne perd pas les données et ne duplique pas le schéma. Aucun DROP/DELETE dans le chemin de boot.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

_SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def connect(db_path: str) -> sqlite3.Connection:
    """Ouvre la base (crée le fichier s'il est absent), FK activées."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Initialise le schéma — idempotent (rejouable sans perte ni doublon)."""
    conn.executescript(_SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


def count_commits(conn: sqlite3.Connection) -> int:
    return conn.execute('SELECT COUNT(*) FROM "commit"').fetchone()[0]


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    return {r[0] for r in rows}
