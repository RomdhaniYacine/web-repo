"""Couvre les critères d'acceptation AC1→AC10 de SAMPLE-GATES-2 (endpoint POST /webhook).

Déterministe / offline : TestClient + create_app(Config injectée), corps signés localement.
Chaque requête envoie le CORPS BRUT signé (content=bytes) pour matcher la vérif de signature.
"""
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from gates.app import create_app
from gates.config import Config
from gates.db import connect, count_commits, get_commit

_SECRET = "SENTINEL-SECRET-do-not-leak-42"
_REPO = "https://github.com/acme/watched"


@pytest.fixture(autouse=True)
def _no_bg_gate(monkeypatch):
    """Neutralise le runner GATES-3 (BackgroundTask) : ces tests portent sur le webhook seul.

    Sans ça, le trigger tenterait un `git clone` réel et ferait passer le commit à `fail`
    avant l'assertion — le runner a ses propres tests (test_runner.py)."""
    monkeypatch.setattr("gates.app.run_gates_bg", lambda cfg, sha: None)


@pytest.fixture()
def ctx(tmp_path):
    db = str(tmp_path / "gates.db")
    cfg = Config(repo_url=_REPO, webhook_secret=_SECRET, db_path=db)
    return TestClient(create_app(cfg)), db


def _sign(body: bytes, secret: str = _SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _push(sha="a1b2c3d4", ref="refs/heads/main", full_name="acme/watched"):
    return {
        "ref": ref,
        "after": sha,
        "repository": {"full_name": full_name, "html_url": f"https://github.com/{full_name}"},
        "head_commit": {"id": sha, "message": "fix things", "author": {"name": "Alice"}},
    }


def _post(client, payload=None, *, event="push", sign=True, raw=None, secret=_SECRET):
    body = raw if raw is not None else json.dumps(payload).encode()
    headers = {"X-GitHub-Event": event}
    if sign:
        headers["X-Hub-Signature-256"] = _sign(body, secret)
    return client.post("/webhook", content=body, headers=headers)


def test_ac1_push_signed_new_commit(ctx):
    client, db = ctx
    resp = _post(client, _push(sha="deadbeef", ref="refs/heads/main"))
    assert resp.status_code == 202
    assert resp.json() == {"sha": "deadbeef", "status": "pending"}
    with connect(db) as conn:
        row = get_commit(conn, "deadbeef")
        assert row is not None
        assert row["status"] == "pending"
        assert row["ref"] == "main"
        assert row["author"] == "Alice"
        assert row["message"] == "fix things"
        assert row["repo"] == "acme/watched"
        assert row["received_at"]  # renseigné


def test_ac2_missing_signature(ctx):
    client, db = ctx
    resp = _post(client, _push(), sign=False)
    assert resp.status_code == 401
    with connect(db) as conn:
        assert count_commits(conn) == 0


def test_ac2_invalid_signature(ctx):
    client, db = ctx
    body = json.dumps(_push()).encode()
    resp = client.post(
        "/webhook", content=body,
        headers={"X-GitHub-Event": "push", "X-Hub-Signature-256": "sha256=" + "0" * 64},
    )
    assert resp.status_code == 401
    with connect(db) as conn:
        assert count_commits(conn) == 0


def test_ac3_ping(ctx):
    client, db = ctx
    resp = _post(client, {"zen": "keep it simple"}, event="ping")
    assert resp.status_code == 200
    with connect(db) as conn:
        assert count_commits(conn) == 0


def test_ac4_non_push_event(ctx):
    client, db = ctx
    resp = _post(client, {"action": "opened"}, event="pull_request")
    assert resp.status_code == 204
    with connect(db) as conn:
        assert count_commits(conn) == 0


def test_ac5_duplicate_delivery_idempotent(ctx):
    client, db = ctx
    payload = _push(sha="dup123")
    assert _post(client, payload).status_code == 202
    # le statut évolue (simule une gate passée) : le rejeu ne doit PAS l'écraser
    with connect(db) as conn:
        conn.execute('UPDATE "commit" SET status = ? WHERE sha = ?', ("pass", "dup123"))
        conn.commit()
    resp = _post(client, payload)  # rejeu à l'identique
    assert resp.status_code == 200
    with connect(db) as conn:
        assert count_commits(conn) == 1
        assert get_commit(conn, "dup123")["status"] == "pass"  # inchangé


def test_ac6_non_default_branch(ctx):
    client, db = ctx
    resp = _post(client, _push(sha="feat99", ref="refs/heads/feature-x"))
    assert resp.status_code == 202
    with connect(db) as conn:
        assert get_commit(conn, "feat99")["ref"] == "feature-x"


def test_ac7_unwatched_repo(ctx):
    client, db = ctx
    resp = _post(client, _push(sha="other1", full_name="evil/other"))
    assert resp.status_code == 204
    with connect(db) as conn:
        assert count_commits(conn) == 0


def test_ac8_branch_deletion_no_commit(ctx):
    client, db = ctx
    payload = _push()
    payload["head_commit"] = None
    payload["after"] = "0" * 40
    resp = _post(client, payload)
    assert resp.status_code == 204
    with connect(db) as conn:
        assert count_commits(conn) == 0


def test_ac9_malformed_body(ctx):
    client, db = ctx
    resp = _post(client, raw=b"{not valid json")
    assert resp.status_code == 400
    with connect(db) as conn:
        assert count_commits(conn) == 0


def test_ac10_secret_never_leaked(ctx):
    client, _ = ctx
    responses = [
        _post(client, _push(sha="leak1")),                        # 202
        _post(client, _push(sha="leak1")),                        # 200 (doublon)
        _post(client, _push(), sign=False),                       # 401
        _post(client, {"zen": "x"}, event="ping"),                # 200
        _post(client, {"a": 1}, event="pull_request"),            # 204
        _post(client, raw=b"nope"),                               # 400
    ]
    for resp in responses:
        assert _SECRET not in resp.text
