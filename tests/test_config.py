"""Couvre AC1 (config nominale) et AC4 (fail-fast config manquante)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from gates.config import DEFAULT_DB_PATH, Config, ConfigError

_REPO_ROOT = Path(__file__).parents[1]


# Identifiants dashboard requis depuis GATES-4 (REQUIRED étendu) — inclus dans les cas nominaux.
_CREDS = {"DASHBOARD_USER": "admin", "DASHBOARD_PASSWORD": "pw"}


def test_from_env_ok_defaults_db_path():  # AC1
    cfg = Config.from_env({"REPO_URL": "https://github.com/acme/x", "WEBHOOK_SECRET": "s", **_CREDS})
    assert cfg.repo_url == "https://github.com/acme/x"
    assert cfg.webhook_secret == "s"
    assert cfg.db_path == DEFAULT_DB_PATH


def test_from_env_custom_db_path():  # AC1
    cfg = Config.from_env(
        {"REPO_URL": "u", "WEBHOOK_SECRET": "s", "DB_PATH": "/tmp/x.db", **_CREDS}
    )
    assert cfg.db_path == "/tmp/x.db"


def test_missing_all_lists_every_var():  # AC4
    with pytest.raises(ConfigError) as exc:
        Config.from_env({})
    msg = str(exc.value)
    assert "REPO_URL" in msg and "WEBHOOK_SECRET" in msg


def test_missing_one_names_it():  # AC4
    with pytest.raises(ConfigError) as exc:
        Config.from_env({"REPO_URL": "u"})
    msg = str(exc.value)
    assert "WEBHOOK_SECRET" in msg and "REPO_URL" not in msg


def test_empty_string_counts_as_missing():  # AC4
    with pytest.raises(ConfigError):
        Config.from_env({"REPO_URL": "  ", "WEBHOOK_SECRET": ""})


def test_boot_exits_nonzero_when_config_missing():  # AC4 (bout-en-bout, offline)
    proc = subprocess.run(
        [sys.executable, "-m", "gates.app"],
        cwd=_REPO_ROOT,
        env={"PYTHONPATH": str(_REPO_ROOT), "PATH": ""},
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert proc.returncode != 0
    assert "REPO_URL" in proc.stderr and "WEBHOOK_SECRET" in proc.stderr
