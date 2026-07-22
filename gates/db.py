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


def list_commits(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Tous les commits, du plus récent au plus ancien (pour le dashboard)."""
    return conn.execute('SELECT * FROM "commit" ORDER BY received_at DESC').fetchall()


def set_commit_status(conn: sqlite3.Connection, sha: str, status: str) -> None:
    """Met à jour le verdict agrégé d'un commit (`pending` -> `pass`/`fail`)."""
    conn.execute('UPDATE "commit" SET status = ? WHERE sha = ?', (status, sha))
    conn.commit()


def create_gate_run(conn: sqlite3.Connection, commit_sha: str, gate: str, started_at: str) -> int:
    """Ouvre un run de gate (verdict NULL tant que non terminé) ; renvoie son id."""
    cur = conn.execute(
        "INSERT INTO gate_run(commit_sha, gate, started_at) VALUES (?, ?, ?)",
        (commit_sha, gate, started_at),
    )
    conn.commit()
    return int(cur.lastrowid)


def finish_gate_run(
    conn: sqlite3.Connection,
    gate_run_id: int,
    *,
    verdict: str,
    exit_code: int | None,
    finished_at: str,
) -> None:
    """Clôt un run de gate avec son verdict, son code de sortie et l'horodatage de fin."""
    conn.execute(
        "UPDATE gate_run SET verdict = ?, exit_code = ?, finished_at = ? WHERE id = ?",
        (verdict, exit_code, finished_at, gate_run_id),
    )
    conn.commit()


def save_gate_log(conn: sqlite3.Connection, gate_run_id: int, content: str) -> None:
    """Persiste les logs (déjà tronqués en amont) d'un run de gate (1 ligne par run)."""
    conn.execute(
        "INSERT OR REPLACE INTO gate_log(gate_run_id, content) VALUES (?, ?)",
        (gate_run_id, content),
    )
    conn.commit()


def list_gate_runs(conn: sqlite3.Connection, commit_sha: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM gate_run WHERE commit_sha = ? ORDER BY id", (commit_sha,)
    ).fetchall()


def get_gate_log(conn: sqlite3.Connection, gate_run_id: int) -> str | None:
    row = conn.execute(
        "SELECT content FROM gate_log WHERE gate_run_id = ?", (gate_run_id,)
    ).fetchone()
    return None if row is None else row["content"]


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    ).fetchall()
    return {r[0] for r in rows}
