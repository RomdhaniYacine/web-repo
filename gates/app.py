"""Surface HTTP du socle : `create_app()` factory + entrypoint `python -m gates.app`.

Invariants (spec-tech SAMPLE-GATES-1) :
- `create_app()` est une factory SANS effet de bord à l'import (pas de lecture d'env ni de DB
  au niveau module) — instanciable en test avec une `Config` injectée ;
- `GET /health` renvoie exactement `{"status":"ok"}` et NE touche PAS la base (liveness pur) ;
- `GET /status` renvoie `repo`, `db`, `commits`, `version` ; `db == "error"` (jamais une 500)
  si la base est inaccessible ;
- le `WEBHOOK_SECRET` n'apparaît dans AUCUNE réponse.

Invariants (spec-tech SAMPLE-GATES-2) — endpoint `POST /webhook` :
- signature vérifiée sur le CORPS BRUT (`await request.body()`), AVANT tout parse JSON ;
- ordre : 401 (signature) -> aiguillage événement -> 400 (JSON) -> 204 (repo/commit) -> 202/200 ;
- seul le head_commit est enregistré, idempotent (202 nouveau / 200 déjà présent) ;
- le WEBHOOK_SECRET n'apparaît dans AUCUNE réponse.

Invariants (spec-tech SAMPLE-GATES-3) — déclenchement du runner :
- la gate tourne en BackgroundTask APRÈS la réponse ; planifiée UNIQUEMENT sur 202 (commit
  nouvellement inséré) -> pas de double exécution sur redelivery (200).
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.background import BackgroundTask

from .config import Config, ConfigError
from .dashboard import register_dashboard
from .db import connect, count_commits, init_schema, insert_commit
from .runner import run_gates_bg
from .version import __version__
from .webhook import parse_push, repo_matches, verify_signature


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

    @app.post("/webhook")
    async def webhook(request: Request) -> Response:
        # 1. Signature vérifiée sur le CORPS BRUT, avant tout parse (401 avant 400).
        body = await request.body()
        if not verify_signature(cfg.webhook_secret, body, request.headers.get("X-Hub-Signature-256")):
            return JSONResponse({"error": "invalid signature"}, status_code=401)

        # 2. Aiguillage par type d'événement : ping -> 200, non-push -> 204.
        event = request.headers.get("X-GitHub-Event", "")
        if event == "ping":
            return JSONResponse({"status": "pong"}, status_code=200)
        if event != "push":
            return Response(status_code=204)

        # 3. Parse JSON du corps brut (400 si malformé).
        try:
            payload = json.loads(body)
        except ValueError:
            return JSONResponse({"error": "invalid payload"}, status_code=400)

        # 4. Filtre repo surveillé, puis head_commit (204 si hors périmètre / rien à enregistrer).
        if not isinstance(payload, dict) or not repo_matches(cfg.repo_url, payload):
            return Response(status_code=204)
        commit = parse_push(payload)
        if commit is None:
            return Response(status_code=204)

        # 5. Enregistrement idempotent : 202 (nouveau) / 200 (déjà présent), statut inchangé.
        with closing(connect(cfg.db_path)) as conn:
            inserted = insert_commit(
                conn,
                sha=commit.sha,
                repo=commit.repo,
                ref=commit.ref,
                author=commit.author,
                message=commit.message,
                received_at=datetime.now(timezone.utc).isoformat(),
            )
        # 6. GATES-3 : sur un commit NOUVEAU (202), planifie la gate en tâche de fond (après la
        #    réponse). Sur redelivery (200), aucun trigger -> pas de double exécution.
        background = BackgroundTask(run_gates_bg, cfg, commit.sha) if inserted else None
        return JSONResponse(
            {"sha": commit.sha, "status": "pending"},
            status_code=202 if inserted else 200,
            background=background,
        )

    # GATES-4 : dashboard HTML + auth simple (routes /login, /logout, /, /commits/{sha}).
    register_dashboard(app, cfg)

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
