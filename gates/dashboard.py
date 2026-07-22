"""Dashboard HTML + auth simple (SAMPLE-GATES-4), branché dans la factory `create_app`.

Invariants (spec-tech SAMPLE-GATES-4) :
- pages dashboard protégées : sans session valide -> redirection vers /login ;
- /health, /webhook, /status restent publics (non-régression) ;
- TOUTE donnée dynamique est échappée (`html.escape`) -> anti-XSS ;
- cookie de session HttpOnly + SameSite ; aucun secret/mot de passe dans une réponse.

Le POST /login lit le corps `application/x-www-form-urlencoded` à la main (pas de dépendance
`python-multipart`).
"""
from __future__ import annotations

import html
from contextlib import closing
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from .auth import make_session, verify_credentials, verify_session
from .config import Config
from .db import connect, get_commit, get_gate_log, list_commits, list_gate_runs

_COOKIE = "session"

_VERDICT_LABEL = {"pass": "✅ pass", "fail": "❌ fail", "pending": "⏳ pending"}


def _page(title: str, body: str) -> str:
    return (
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title></head><body>"
        f"<header><a href='/'>gates</a> · <a href='/logout'>déconnexion</a></header>"
        f"<h1>{html.escape(title)}</h1>{body}</body></html>"
    )


def _login_html(error: str = "") -> str:
    err = f"<p role='alert'>{html.escape(error)}</p>" if error else ""
    form = (
        "<form method='post' action='/login'>"
        "<label>Utilisateur <input name='username' autofocus></label>"
        "<label>Mot de passe <input name='password' type='password'></label>"
        "<button type='submit'>Se connecter</button></form>"
    )
    return _page("Connexion", err + form)


def _list_html(rows) -> str:
    if not rows:
        return _page("Commits", "<p>Aucun commit reçu.</p>")
    lines = []
    for r in rows:
        sha = html.escape(r["sha"])
        lines.append(
            "<tr>"
            f"<td><a href='/commits/{sha}'>{html.escape(r['sha'][:10])}</a></td>"
            f"<td>{html.escape(r['repo'] or '')}</td>"
            f"<td>{html.escape(r['ref'] or '')}</td>"
            f"<td>{html.escape(r['author'] or '')}</td>"
            f"<td>{html.escape((r['message'] or '')[:60])}</td>"
            f"<td>{html.escape(_VERDICT_LABEL.get(r['status'], r['status'] or ''))}</td>"
            f"<td>{html.escape(r['received_at'] or '')}</td>"
            "</tr>"
        )
    table = (
        "<table><thead><tr><th>commit</th><th>repo</th><th>ref</th><th>author</th>"
        "<th>message</th><th>verdict</th><th>reçu le</th></tr></thead>"
        f"<tbody>{''.join(lines)}</tbody></table>"
    )
    return _page("Commits", table)


def _detail_html(commit, runs, logs) -> str:
    head = (
        f"<p><b>{html.escape(commit['sha'])}</b> — {html.escape(_VERDICT_LABEL.get(commit['status'], commit['status'] or ''))}</p>"
        f"<p>repo {html.escape(commit['repo'] or '')} · ref {html.escape(commit['ref'] or '')} · "
        f"author {html.escape(commit['author'] or '')} · reçu {html.escape(commit['received_at'] or '')}</p>"
        f"<p>message : {html.escape(commit['message'] or '')}</p>"
    )
    blocks = []
    for run in runs:
        log = logs.get(run["id"]) or ""
        blocks.append(
            f"<section><h2>gate {html.escape(run['gate'])} — "
            f"{html.escape(_VERDICT_LABEL.get(run['verdict'], run['verdict'] or 'n/a'))}"
            f" (exit {html.escape(str(run['exit_code']))})</h2>"
            f"<pre>{html.escape(log)}</pre></section>"
        )
    if not blocks:
        blocks.append("<p>Aucune gate exécutée.</p>")
    return _page(f"Commit {commit['sha'][:10]}", head + "".join(blocks))


def _notfound_html(sha: str) -> str:
    return _page("Introuvable", f"<p>Commit {html.escape(sha)} introuvable.</p>")


def register_dashboard(app, cfg: Config) -> None:
    """Ajoute les routes dashboard (login/logout + liste + détail) à l'app."""

    def _authenticated(request: Request) -> str | None:
        return verify_session(cfg.session_secret, request.cookies.get(_COOKIE))

    @app.get("/login", response_class=HTMLResponse)
    def login_form() -> HTMLResponse:
        return HTMLResponse(_login_html())

    @app.post("/login")
    async def login(request: Request) -> Response:
        form = parse_qs((await request.body()).decode("utf-8"))
        username = (form.get("username") or [""])[0]
        password = (form.get("password") or [""])[0]
        if not verify_credentials(cfg, username, password):
            return HTMLResponse(_login_html("Identifiants invalides."), status_code=401)
        resp = RedirectResponse("/", status_code=303)
        resp.set_cookie(_COOKIE, make_session(cfg.session_secret, username),
                        httponly=True, samesite="lax")
        return resp

    @app.get("/logout")
    def logout() -> Response:
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(_COOKIE)
        return resp

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> Response:
        if not _authenticated(request):
            return RedirectResponse("/login", status_code=303)
        with closing(connect(cfg.db_path)) as conn:
            rows = list_commits(conn)
        return HTMLResponse(_list_html(rows))

    @app.get("/commits/{sha}", response_class=HTMLResponse)
    def detail(sha: str, request: Request) -> Response:
        if not _authenticated(request):
            return RedirectResponse("/login", status_code=303)
        with closing(connect(cfg.db_path)) as conn:
            commit = get_commit(conn, sha)
            if commit is None:
                return HTMLResponse(_notfound_html(sha), status_code=404)
            runs = list_gate_runs(conn, sha)
            logs = {run["id"]: get_gate_log(conn, run["id"]) for run in runs}
        return HTMLResponse(_detail_html(commit, runs, logs))
