"""Configuration du socle, chargée depuis l'environnement (12-factor), validée fail-fast.

Invariants (spec-tech SAMPLE-GATES-1) :
- collecte TOUTES les variables obligatoires manquantes puis lève UNE seule `ConfigError`
  les listant (pas de `KeyError` brut, pas d'échec sur la première seulement) ;
- le secret (`WEBHOOK_SECRET`) est porté par la Config mais n'est JAMAIS exposé par l'API.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Mapping

#: Variables d'environnement obligatoires (absence/vide -> refus de démarrer).
REQUIRED: tuple[str, ...] = ("REPO_URL", "WEBHOOK_SECRET")
#: Chemin SQLite par défaut si `DB_PATH` n'est pas fourni.
DEFAULT_DB_PATH = "./gates.db"
#: Réglages OPTIONNELS du runner de gates (SAMPLE-GATES-3) — défaut si absent (jamais fail-fast).
DEFAULT_GATE_TESTS_CMD = "npm test"
DEFAULT_GATE_TIMEOUT_SECONDS = 300
DEFAULT_GATE_LOG_MAX_BYTES = 65536


class ConfigError(Exception):
    """Config invalide au démarrage (variable obligatoire manquante ou vide)."""


@dataclass(frozen=True)
class Config:
    repo_url: str
    webhook_secret: str
    db_path: str
    gate_tests_cmd: str = DEFAULT_GATE_TESTS_CMD
    gate_timeout_seconds: int = DEFAULT_GATE_TIMEOUT_SECONDS
    gate_log_max_bytes: int = DEFAULT_GATE_LOG_MAX_BYTES

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Config":
        env = os.environ if env is None else env
        # Fail-fast : on collecte TOUT ce qui manque avant de lever une seule erreur.
        # NB: seules REQUIRED sont obligatoires ; les réglages de gate ont un défaut.
        missing = [k for k in REQUIRED if not (env.get(k) or "").strip()]
        if missing:
            raise ConfigError("config manquante: " + ", ".join(missing))
        return cls(
            repo_url=env["REPO_URL"].strip(),
            webhook_secret=env["WEBHOOK_SECRET"],
            db_path=(env.get("DB_PATH") or DEFAULT_DB_PATH),
            gate_tests_cmd=(env.get("GATE_TESTS_CMD") or DEFAULT_GATE_TESTS_CMD),
            gate_timeout_seconds=int(env.get("GATE_TIMEOUT_SECONDS") or DEFAULT_GATE_TIMEOUT_SECONDS),
            gate_log_max_bytes=int(env.get("GATE_LOG_MAX_BYTES") or DEFAULT_GATE_LOG_MAX_BYTES),
        )
