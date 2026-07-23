"""Runner de gates (SAMPLE-GATES-3) : exécute les gates d'un commit en subprocess.

Invariants (spec-tech SAMPLE-GATES-3) :
- la commande de gate vient de la CONFIG (`gate_tests_cmd`), JAMAIS du payload/commit ;
- le subprocess est TOUJOURS borné par un timeout ; le workdir temporaire est nettoyé (`finally`) ;
- toute erreur d'infra (checkout/lancement/timeout) -> verdict 'fail' (aucune exception ne remonte) ;
- stdout+stderr fusionnés, logs tronqués avant persistance ;
- gates itérées depuis un registre (ajouter une gate = une entrée) ; connexion DB propre côté trigger.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Callable

from .config import Config
from .db import (
    connect,
    create_gate_run,
    finish_gate_run,
    save_gate_log,
    set_commit_status,
)

#: Fonction de checkout injectable : (repo_url, sha, workdir) -> None ; lève en cas d'échec.
Checkout = Callable[[str, str, str], None]

_TRUNCATION_MARKER = "\n... [logs tronqués] ...\n"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_checkout(repo_url: str, sha: str, workdir: str) -> None:
    """Récupère le code du commit dans `workdir` (git clone + checkout <sha>).

    Lève si le repo/sha est introuvable — capturé par le runner -> verdict 'fail'.
    """
    subprocess.run(
        ["git", "clone", "--no-checkout", repo_url, workdir],
        check=True, capture_output=True, timeout=120,
    )
    subprocess.run(
        ["git", "-C", workdir, "checkout", sha],
        check=True, capture_output=True, timeout=120,
    )


def _truncate(text: str, max_bytes: int) -> str:
    """Borne la taille des logs (UTF-8) ; ajoute un marqueur si coupé."""
    data = text.encode("utf-8", "replace")
    if len(data) <= max_bytes:
        return text
    keep = max(max_bytes - len(_TRUNCATION_MARKER.encode("utf-8")), 0)
    return data[:keep].decode("utf-8", "ignore") + _TRUNCATION_MARKER


def _gates(cfg: Config) -> list[tuple[str, str]]:
    """Registre des gates (nom, commande), ordre déterministe.

    `tests` est toujours présente ; `lint`/`build` (SAMPLE-GATES-5) ne sont ajoutées que si leur
    commande est configurée. Ajouter une gate = une entrée ici + un champ de config — le moteur
    `run_gates` (boucle, agrégat, timeout, logs) reste inchangé.
    """
    gates = [("tests", cfg.gate_tests_cmd)]
    if cfg.gate_lint_cmd:
        gates.append(("lint", cfg.gate_lint_cmd))
    if cfg.gate_build_cmd:
        gates.append(("build", cfg.gate_build_cmd))
    return gates


def _run_one_gate(conn, sha: str, gate: str, cmd: str, workdir: str, cfg: Config) -> str:
    """Exécute une gate en subprocess borné, persiste run + logs, renvoie le verdict."""
    run_id = create_gate_run(conn, sha, gate, _now())
    try:
        proc = subprocess.run(
            cmd, cwd=workdir, shell=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=cfg.gate_timeout_seconds, text=True,
        )
        output, exit_code = proc.stdout or "", proc.returncode
        verdict = "pass" if exit_code == 0 else "fail"
    except subprocess.TimeoutExpired as exc:
        output = (exc.output or "") + f"\n[timeout après {cfg.gate_timeout_seconds}s]"
        exit_code, verdict = None, "fail"
    except OSError as exc:
        output, exit_code, verdict = f"[échec de lancement: {exc}]", None, "fail"
    save_gate_log(conn, run_id, _truncate(output, cfg.gate_log_max_bytes))
    finish_gate_run(conn, run_id, verdict=verdict, exit_code=exit_code, finished_at=_now())
    return verdict


def run_gates(cfg: Config, conn, sha: str, *, checkout: Checkout | None = None) -> str:
    """Exécute les gates du commit `sha`, met à jour `commit.status`, renvoie le verdict agrégé.

    Ne lève jamais pour les cas d'infra prévus : checkout KO / timeout / lancement impossible
    -> verdict 'fail'. Le workdir temporaire est nettoyé dans un `finally`.
    """
    checkout = checkout or default_checkout
    workdir = tempfile.mkdtemp(prefix=f"gates-{sha[:12]}-")
    try:
        try:
            checkout(cfg.repo_url, sha, workdir)
        except Exception as exc:  # noqa: BLE001 — checkout KO -> gate 'fail', aucune commande lancée
            run_id = create_gate_run(conn, sha, "tests", _now())
            save_gate_log(conn, run_id, _truncate(f"[checkout échoué: {exc}]", cfg.gate_log_max_bytes))
            finish_gate_run(conn, run_id, verdict="fail", exit_code=None, finished_at=_now())
            set_commit_status(conn, sha, "fail")
            return "fail"

        verdicts = [_run_one_gate(conn, sha, g, cmd, workdir, cfg) for g, cmd in _gates(cfg)]
        aggregate = "pass" if verdicts and all(v == "pass" for v in verdicts) else "fail"
        set_commit_status(conn, sha, aggregate)
        return aggregate
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def run_gates_bg(cfg: Config, sha: str) -> None:
    """Wrapper de la BackgroundTask : ouvre sa PROPRE connexion DB, exécute, ferme.

    Filet de sécurité : ne laisse remonter aucune exception vers la tâche de fond.
    """
    conn = connect(cfg.db_path)
    try:
        run_gates(cfg, conn, sha)
    except Exception:  # noqa: BLE001 — la tâche de fond ne doit jamais crasher le process
        pass
    finally:
        conn.close()
