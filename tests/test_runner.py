"""Couvre les critères d'acceptation AC1→AC10 de SAMPLE-GATES-3 (runner de gates).

Déterministe / offline : checkout **injecté** (aucun git ni réseau), commandes shell locales
(`exit`, `echo`, `sleep`, `python3 -c ...`). AC9 bout-en-bout via /webhook + BackgroundTask
(le TestClient exécute la tâche de fond avant de rendre la main).
"""
from __future__ import annotations

import hashlib
import hmac
import json

import pytest
from fastapi.testclient import TestClient

from gates import runner as runner_mod
from gates.app import create_app
from gates.config import Config
from gates.db import (
    connect,
    get_commit,
    get_gate_log,
    init_schema,
    insert_commit,
    list_gate_runs,
)
from gates.runner import run_gates

_REPO = "https://github.com/acme/watched"
_SECRET = "SENTINEL-SECRET-do-not-leak-42"


def _cfg(tmp_path, **over) -> Config:
    base = dict(repo_url=_REPO, webhook_secret=_SECRET, db_path=str(tmp_path / "gates.db"))
    base.update(over)
    return Config(**base)


def _noop_checkout(repo_url, sha, workdir):
    return None


def _boom_checkout(repo_url, sha, workdir):
    raise RuntimeError("repo/sha introuvable")


def _seed_pending(cfg, sha):
    conn = connect(cfg.db_path)
    init_schema(conn)
    insert_commit(conn, sha=sha, repo="acme/watched", ref="main", author="A",
                  message="m", received_at="2026-01-01T00:00:00+00:00")
    return conn


def test_ac1_gate_pass_commit_pass(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0")
    conn = _seed_pending(cfg, "sha_pass")
    assert run_gates(cfg, conn, "sha_pass", checkout=_noop_checkout) == "pass"
    assert get_commit(conn, "sha_pass")["status"] == "pass"
    runs = list_gate_runs(conn, "sha_pass")
    assert len(runs) == 1 and runs[0]["gate"] == "tests"
    assert runs[0]["verdict"] == "pass" and runs[0]["exit_code"] == 0
    assert runs[0]["started_at"] and runs[0]["finished_at"]
    assert get_gate_log(conn, runs[0]["id"]) is not None


def test_ac2_gate_fail_commit_fail(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 3")
    conn = _seed_pending(cfg, "sha_fail")
    assert run_gates(cfg, conn, "sha_fail", checkout=_noop_checkout) == "fail"
    assert get_commit(conn, "sha_fail")["status"] == "fail"
    run = list_gate_runs(conn, "sha_fail")[0]
    assert run["verdict"] == "fail" and run["exit_code"] == 3


def test_ac3_logs_capture_stdout_and_stderr(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="echo OUTLINE; echo ERRLINE 1>&2")
    conn = _seed_pending(cfg, "sha_log")
    run_gates(cfg, conn, "sha_log", checkout=_noop_checkout)
    log = get_gate_log(conn, list_gate_runs(conn, "sha_log")[0]["id"])
    assert "OUTLINE" in log and "ERRLINE" in log


def test_ac4_timeout_marks_fail(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="sleep 5", gate_timeout_seconds=1)
    conn = _seed_pending(cfg, "sha_to")
    assert run_gates(cfg, conn, "sha_to", checkout=_noop_checkout) == "fail"
    run = list_gate_runs(conn, "sha_to")[0]
    assert run["verdict"] == "fail"
    assert "timeout" in get_gate_log(conn, run["id"]).lower()
    assert get_commit(conn, "sha_to")["status"] == "fail"


def test_ac5_checkout_failure_no_command(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0")  # ne doit PAS être exécutée
    conn = _seed_pending(cfg, "sha_co")
    assert run_gates(cfg, conn, "sha_co", checkout=_boom_checkout) == "fail"
    assert get_commit(conn, "sha_co")["status"] == "fail"
    runs = list_gate_runs(conn, "sha_co")
    assert len(runs) == 1 and runs[0]["verdict"] == "fail"
    assert "checkout" in get_gate_log(conn, runs[0]["id"]).lower()


def test_ac6_logs_truncated(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="python3 -c \"print('x' * 5000)\"", gate_log_max_bytes=200)
    conn = _seed_pending(cfg, "sha_tr")
    run_gates(cfg, conn, "sha_tr", checkout=_noop_checkout)
    log = get_gate_log(conn, list_gate_runs(conn, "sha_tr")[0]["id"])
    assert len(log.encode("utf-8")) <= 200
    assert "tronqués" in log


def test_ac7_aggregate_requires_all_pass(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    conn = _seed_pending(cfg, "sha_agg")
    monkeypatch.setattr(runner_mod, "_gates", lambda c: [("tests", "exit 0"), ("lint", "exit 1")])
    assert run_gates(cfg, conn, "sha_agg", checkout=_noop_checkout) == "fail"
    assert get_commit(conn, "sha_agg")["status"] == "fail"
    verdicts = {r["gate"]: r["verdict"] for r in list_gate_runs(conn, "sha_agg")}
    assert verdicts == {"tests": "pass", "lint": "fail"}


def test_ac8_command_comes_from_config(tmp_path):
    marker = tmp_path / "ran.flag"
    cfg = _cfg(tmp_path, gate_tests_cmd=f"echo ok > {marker}")
    conn = _seed_pending(cfg, "sha_cmd")
    run_gates(cfg, conn, "sha_cmd", checkout=_noop_checkout)
    assert marker.exists()  # c'est bien la commande de config qui a tourné


def _signed_push(sha):
    payload = {
        "ref": "refs/heads/main",
        "after": sha,
        "repository": {"full_name": "acme/watched"},
        "head_commit": {"id": sha, "message": "m", "author": {"name": "A"}},
    }
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return body, {"X-GitHub-Event": "push", "X-Hub-Signature-256": sig}


def test_ac9_end_to_end_via_webhook(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0")
    monkeypatch.setattr(runner_mod, "default_checkout", lambda r, s, w: None)
    client = TestClient(create_app(cfg))
    body, headers = _signed_push("e2e123")
    resp = client.post("/webhook", content=body, headers=headers)
    assert resp.status_code == 202
    # le TestClient a exécuté la BackgroundTask -> le commit a un verdict terminal
    conn = connect(cfg.db_path)
    assert get_commit(conn, "e2e123")["status"] == "pass"
    assert len(list_gate_runs(conn, "e2e123")) == 1


def test_ac10_no_double_run_on_redelivery(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0")
    monkeypatch.setattr(runner_mod, "default_checkout", lambda r, s, w: None)
    client = TestClient(create_app(cfg))
    body, headers = _signed_push("dup999")
    assert client.post("/webhook", content=body, headers=headers).status_code == 202
    assert client.post("/webhook", content=body, headers=headers).status_code == 200  # redelivery
    conn = connect(cfg.db_path)
    assert len(list_gate_runs(conn, "dup999")) == 1  # une seule exécution
