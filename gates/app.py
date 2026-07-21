"""Surface HTTP du socle : `create_app()` factory + entrypoint `python -m gates.app`.

Invariants (spec-tech SAMPLE-GATES-1) :
- `create_app()` est une factory SANS effet de bord à l'import (pas de lecture d'env ni de DB
  au niveau module) — instanciable en test avec une `Config` injectée ;
- `GET /health` renvoie exactement `{"status":"ok"}` et NE touche PAS la base (liveness pur) ;
- `GET /status` renvoie `repo`, `db`, `commits`, `version` ; `db == "error"` (jamais une 500)
  si la base est inaccessible ;
- le `WEBHOOK_SECRET` n'apparaît dans AUCUNE réponse.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing

from fastapi import FastAPI

from .config import Config, ConfigError
from .db import connect, count_commits, init_schema
from .version import __version__


def create_app(config: Config | None = None) -> FastAPI:
    cfg = config if config is not None else Config.from_env()

    # Init du schéma une fois au démarrage (idempotent).
    with closing(connect(cfg.db_path)) as conn:
        init_schema(conn)

    app = FastAPI(title="gates")

    @app.get("/health")
    def health() -> dict:
        # Liveness pur : aucune dépendance externe, reste vert même si la base est KO.
        return {"status": "ok"}

    @app.get("/status")
    def status() -> dict:
        try:
            with closing(connect(cfg.db_path)) as conn:
                commits = count_commits(conn)
            db_state = "ok"
        except sqlite3.Error:
            db_state, commits = "error", 0
        # NB: on n'expose jamais cfg.webhook_secret ici.
        return {
            "repo": cfg.repo_url,
            "db": db_state,
            "commits": commits,
            "version": __version__,
        }

    return app


def main() -> None:
    """Entrypoint : fail-fast sur config manquante (sort en code non-zéro), sinon sert HTTP."""
    import os
    import sys

    try:
        cfg = Config.from_env()
    except ConfigError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)

    import uvicorn

    app = create_app(cfg)
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8080"))
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":  # pragma: no cover
    main()
