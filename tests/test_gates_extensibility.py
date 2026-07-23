"""Couvre AC1→AC8 de SAMPLE-GATES-5 (gates lint + build, extensibilité du registre).

Offline/déterministe : checkout injecté (no-op), commandes shell locales. Le moteur `run_gates`
n'est pas touché ; on vérifie le comportement via le registre enrichi.
"""
from __future__ import annotations

import pytest

from gates.config import Config
from gates.db import connect, get_commit, init_schema, insert_commit, list_gate_runs
from gates.runner import run_gates


def _cfg(tmp_path, **over) -> Config:
    base = dict(repo_url="https://github.com/acme/watched", webhook_secret="s",
                db_path=str(tmp_path / "gates.db"),
                dashboard_user="u", dashboard_password="p", session_secret="k")
    base.update(over)
    return Config(**base)


def _noop_checkout(repo_url, sha, workdir):
    return None


def _seed(cfg, sha):
    conn = connect(cfg.db_path)
    init_schema(conn)
    insert_commit(conn, sha=sha, repo="acme/watched", ref="main", author="A",
                  message="m", received_at="2026-01-01T00:00:00+00:00")
    return conn


def _verdicts(conn, sha) -> dict[str, str]:
    return {r["gate"]: r["verdict"] for r in list_gate_runs(conn, sha)}


def test_ac1_lint_runs_when_configured(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0", gate_lint_cmd="exit 0")
    conn = _seed(cfg, "s1")
    run_gates(cfg, conn, "s1", checkout=_noop_checkout)
    assert "lint" in _verdicts(conn, "s1")


def test_ac2_build_runs_when_configured(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0", gate_build_cmd="exit 0")
    conn = _seed(cfg, "s2")
    run_gates(cfg, conn, "s2", checkout=_noop_checkout)
    assert "build" in _verdicts(conn, "s2")


def test_ac3_gate_absent_when_not_configured(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0")  # ni lint ni build
    conn = _seed(cfg, "s3")
    run_gates(cfg, conn, "s3", checkout=_noop_checkout)
    assert "lint" not in _verdicts(conn, "s3")
    assert "build" not in _verdicts(conn, "s3")


def test_ac4_all_gates_run_no_short_circuit(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0", gate_lint_cmd="exit 1", gate_build_cmd="exit 0")
    conn = _seed(cfg, "s4")
    run_gates(cfg, conn, "s4", checkout=_noop_checkout)
    assert _verdicts(conn, "s4") == {"tests": "pass", "lint": "fail", "build": "pass"}


def test_ac5_aggregate_pass_only_if_all_pass(tmp_path):
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0", gate_lint_cmd="exit 0", gate_build_cmd="exit 0")
    conn = _seed(cfg, "s5a")
    assert run_gates(cfg, conn, "s5a", checkout=_noop_checkout) == "pass"
    assert get_commit(conn, "s5a")["status"] == "pass"

    cfg2 = _cfg(tmp_path, gate_tests_cmd="exit 0", gate_lint_cmd="exit 0", gate_build_cmd="exit 2")
    conn2 = _seed(cfg2, "s5b")
    assert run_gates(cfg2, conn2, "s5b", checkout=_noop_checkout) == "fail"
    assert get_commit(conn2, "s5b")["status"] == "fail"


def test_ac7_tests_only_when_no_lint_build(tmp_path):  # non-régression GATES-3
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0")
    conn = _seed(cfg, "s7")
    run_gates(cfg, conn, "s7", checkout=_noop_checkout)
    assert list(_verdicts(conn, "s7").keys()) == ["tests"]


def test_ac8_each_gate_runs_its_own_command(tmp_path):
    # verdicts distincts par gate -> chaque gate a bien lancé SA commande
    cfg = _cfg(tmp_path, gate_tests_cmd="exit 0", gate_lint_cmd="exit 5", gate_build_cmd="exit 0")
    conn = _seed(cfg, "s8")
    run_gates(cfg, conn, "s8", checkout=_noop_checkout)
    runs = {r["gate"]: r["exit_code"] for r in list_gate_runs(conn, "s8")}
    assert runs["tests"] == 0 and runs["lint"] == 5 and runs["build"] == 0
