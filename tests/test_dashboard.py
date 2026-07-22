"""Couvre les critères d'acceptation AC1→AC10 de SAMPLE-GATES-4 (dashboard + auth simple).

Déterministe / offline : TestClient(follow_redirects=False) pour vérifier les redirections ;
base seedée en direct. Le runner (git) est neutralisé quand on touche /webhook.
"""
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from gates.app import create_app
from gates.config import Config, ConfigError
from gates.db import (
    connect,
    create_gate_run,
    finish_gate_run,
    init_schema,
    insert_commit,
    save_gate_log,
    set_commit_status,
)

_REPO = "https://github.com/acme/watched"
_SECRET = "SENTINEL-SECRET-do-not-leak-42"


def _client(tmp_path, **over):
    base = dict(
        repo_url=_REPO, webhook_secret=_SECRET, db_path=str(tmp_path / "gates.db"),
        dashboard_user="admin", dashboard_password="pw", session_secret="test-session-secret",
    )
    base.update(over)
    cfg = Config(**base)
    return TestClient(create_app(cfg), follow_redirects=False), cfg


def _seed(cfg):
    conn = connect(cfg.db_path)
    init_schema(conn)
    insert_commit(conn, sha="aaa111", repo="acme/watched", ref="main", author="Al",
                  message="first", received_at="2026-01-01T00:00:00+00:00")
    insert_commit(conn, sha="bbb222", repo="acme/watched", ref="dev", author="Bo",
                  message="second", received_at="2026-01-02T00:00:00+00:00")
    set_commit_status(conn, "aaa111", "pass")
    rid = create_gate_run(conn, "aaa111", "tests", "2026-01-01T00:00:01+00:00")
    save_gate_log(conn, rid, "line-OUT\nline-ERR")
    finish_gate_run(conn, rid, verdict="pass", exit_code=0, finished_at="2026-01-01T00:00:02+00:00")
    conn.close()


def _login(client, user="admin", pw="pw"):
    return client.post("/login", data={"username": user, "password": pw})


def _signed_push(sha):
    payload = {"ref": "refs/heads/main", "after": sha,
               "repository": {"full_name": "acme/watched"},
               "head_commit": {"id": sha, "message": "m", "author": {"name": "A"}}}
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"X-GitHub-Event": "push", "X-Hub-Signature-256": sig}


def test_ac1_redirect_when_unauthenticated(tmp_path):
    client, _ = _client(tmp_path)
    for path in ("/", "/commits/aaa111"):
        r = client.get(path)
        assert r.status_code == 303
        assert r.headers["location"] == "/login"


def test_ac2_login_success_grants_access(tmp_path):
    client, cfg = _client(tmp_path)
    _seed(cfg)
    r = _login(client)
    assert r.status_code == 303 and r.headers["location"] == "/"
    r2 = client.get("/")  # le cookie de session est envoyé par le client
    assert r2.status_code == 200 and "Commits" in r2.text


def test_ac3_login_failure_denies(tmp_path):
    client, _ = _client(tmp_path)
    r = _login(client, pw="wrong")
    assert r.status_code == 401
    assert client.get("/").status_code == 303  # toujours pas de session valide


def test_ac4_list_sorted_by_received_desc(tmp_path):
    client, cfg = _client(tmp_path)
    _seed(cfg)
    _login(client)
    body = client.get("/").text
    assert body.index("bbb222") < body.index("aaa111")  # plus récent d'abord
    assert "acme/watched" in body


def test_ac5_detail_shows_gate_and_logs(tmp_path):
    client, cfg = _client(tmp_path)
    _seed(cfg)
    _login(client)
    r = client.get("/commits/aaa111")
    assert r.status_code == 200
    assert "tests" in r.text and "line-OUT" in r.text and "line-ERR" in r.text


def test_ac6_detail_unknown_is_404(tmp_path):
    client, cfg = _client(tmp_path)
    _seed(cfg)
    _login(client)
    assert client.get("/commits/does-not-exist").status_code == 404


def test_ac7_logout_invalidates_session(tmp_path):
    client, cfg = _client(tmp_path)
    _seed(cfg)
    _login(client)
    assert client.get("/").status_code == 200
    r = client.get("/logout")
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.get("/").status_code == 303  # session invalidée


def test_ac8_health_and_webhook_stay_public(tmp_path, monkeypatch):
    monkeypatch.setattr("gates.app.run_gates_bg", lambda cfg, sha: None)  # neutralise le runner
    client, _ = _client(tmp_path)
    assert client.get("/health").status_code == 200  # public, sans session
    body, headers = _signed_push("pub1")
    assert client.post("/webhook", content=body, headers=headers).status_code == 202


def test_ac9_failfast_when_dashboard_creds_missing():
    with pytest.raises(ConfigError) as exc:
        Config.from_env({"REPO_URL": "u", "WEBHOOK_SECRET": "s"})  # DASHBOARD_* absents
    msg = str(exc.value)
    assert "DASHBOARD_USER" in msg and "DASHBOARD_PASSWORD" in msg


def test_ac10_no_secret_in_rendered_pages(tmp_path):
    client, cfg = _client(tmp_path, dashboard_password="SUPERPW", session_secret="SEKRET")
    _seed(cfg)
    _login(client, pw="SUPERPW")
    pages = [client.get("/").text, client.get("/commits/aaa111").text, client.get("/login").text]
    for text in pages:
        assert "SUPERPW" not in text
        assert "SEKRET" not in text
        assert _SECRET not in text
