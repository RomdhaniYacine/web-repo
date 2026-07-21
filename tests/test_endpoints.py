"""Couvre AC2 (/health), AC3 (/status) et AC7 (pas de fuite de secret)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from gates.app import create_app
from gates.config import Config
from gates.version import __version__

_SECRET = "SENTINEL-SECRET-do-not-leak-42"
_REPO = "https://github.com/acme/watched"


@pytest.fixture()
def client(tmp_path):
    cfg = Config(repo_url=_REPO, webhook_secret=_SECRET, db_path=str(tmp_path / "gates.db"))
    return TestClient(create_app(cfg))


def test_health(client):  # AC2
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_status_reflects_config_and_cold_db(client):  # AC3
    resp = client.get("/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["repo"] == _REPO
    assert body["db"] == "ok"
    assert body["commits"] == 0
    assert body["version"] == __version__


def test_no_secret_leak(client):  # AC7
    for path in ("/health", "/status"):
        resp = client.get(path)
        assert _SECRET not in resp.text
