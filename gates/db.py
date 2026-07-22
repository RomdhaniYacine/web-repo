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


def insert_commit(
    conn: sqlite3.Connection,
    *,
    sha: str,
    repo: str,
    ref: str,
    author: str,
    message: str,
    received_at: str,
) -> bool:
    """Insère un commit `pending` de façon idempotente (SQL paramétré).

    `INSERT OR IGNORE` sur la clé primaire `sha` : un SHA déjà présent n'est ni dupliqué ni
    écrasé (aucun UPDATE du statut existant). Renvoie True si une ligne a été réellement insérée.
    """
    cur = conn.execute(
        'INSERT OR IGNORE INTO "commit"(sha, repo, ref, author, message, received_at, status) '
        "VALUES (:sha, :repo, :ref, :author, :message, :received_at, 'pending')",
        {
            "sha": sha, "repo": repo, "ref": ref,
            "author": author, "message": message, "received_at": received_at,
        },
    )
    conn.commit()
    return cur.rowcount == 1


def get_commit(conn: sqlite3.Connection, sha: str) -> sqlite3.Row | None:
    return conn.execute('SELECT * FROM "commit" WHERE sha = ?', (sha,)).fetchone()


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    return {r[0] for r in rows}
