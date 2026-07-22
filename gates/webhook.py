"""Réception & vérification du webhook GitHub (SAMPLE-GATES-2) — logique pure, testable sans HTTP.

Invariants (spec-tech SAMPLE-GATES-2) :
- la signature est vérifiée sur le CORPS BRUT (bytes reçus), jamais un JSON re-sérialisé ;
- comparaison de signature en TEMPS CONSTANT (`hmac.compare_digest`, jamais `==`) ;
- seul le `head_commit` est enregistré (pas de boucle sur `commits[]`) ;
- le `WEBHOOK_SECRET` n'apparaît dans aucune sortie de ce module.
"""
from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

_REF_HEADS = "refs/heads/"


@dataclass(frozen=True)
class Commit:
    """Commit de tête extrait d'un push, prêt à persister (status 'pending')."""
    sha: str
    repo: str
    ref: str
    author: str
    message: str


def verify_signature(secret: str, body: bytes, header: str | None) -> bool:
    """HMAC-SHA256 du corps brut, comparé en temps constant à l'en-tête `sha256=<hex>`."""
    if not header or not header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)


def _slug(repo_url: str) -> str:
    """Extrait `owner/repo` (minuscule, sans `.git`) d'une URL ou d'un slug."""
    s = repo_url.strip().rstrip("/")
    if s.endswith(".git"):
        s = s[:-4]
    parts = [p for p in s.replace(":", "/").split("/") if p]
    return "/".join(parts[-2:]).lower() if len(parts) >= 2 else s.lower()


def repo_matches(repo_url: str, payload: dict) -> bool:
    """Le repo du payload correspond-il au repo surveillé (`REPO_URL`) ?"""
    repo = payload.get("repository") or {}
    target = _slug(repo_url)
    candidates = (repo.get("full_name"), repo.get("html_url"), repo.get("clone_url"), repo.get("ssh_url"))
    return any(c and _slug(c) == target for c in candidates)


def parse_push(payload: dict) -> Commit | None:
    """Extrait le `head_commit` ; renvoie None si aucun commit de tête (suppression de branche)."""
    head = payload.get("head_commit")
    after = payload.get("after") or ""
    if not head or (after and set(after) == {"0"}):
        return None
    sha = head.get("id")
    if not sha:
        return None
    ref = payload.get("ref") or ""
    branch = ref[len(_REF_HEADS):] if ref.startswith(_REF_HEADS) else ref
    author = head.get("author") or {}
    repo = payload.get("repository") or {}
    return Commit(
        sha=sha,
        repo=repo.get("full_name") or "",
        ref=branch,
        author=author.get("name") or author.get("username") or "",
        message=head.get("message") or "",
    )
