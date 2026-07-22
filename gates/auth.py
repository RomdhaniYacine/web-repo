"""Auth simple du dashboard (SAMPLE-GATES-4) : identifiants + cookie de session signé.

Invariants (spec-tech SAMPLE-GATES-4) :
- comparaisons en TEMPS CONSTANT (`hmac.compare_digest`) pour identifiants ET signature ;
- la session est un cookie SIGNÉ (HMAC-SHA256) ; toute signature invalide -> None ;
- aucun secret / mot de passe n'est exposé (le cookie ne contient pas le mot de passe).
"""
from __future__ import annotations

import base64
import hashlib
import hmac

from .config import Config


def verify_credentials(cfg: Config, user: str | None, password: str | None) -> bool:
    """Vrai si (user, password) correspondent aux identifiants configurés (temps constant)."""
    ok_user = hmac.compare_digest(user or "", cfg.dashboard_user)
    ok_pass = hmac.compare_digest(password or "", cfg.dashboard_password)
    return ok_user and ok_pass


def _sign(secret: str, payload: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def make_session(secret: str, user: str) -> str:
    """Jeton de session = `<b64(user)>.<hmac>` (le mot de passe n'y figure jamais)."""
    payload = base64.urlsafe_b64encode(user.encode("utf-8")).decode("ascii")
    return f"{payload}.{_sign(secret, payload)}"


def verify_session(secret: str, cookie: str | None) -> str | None:
    """Renvoie le user si le cookie est intègre (signature valide), sinon None."""
    if not cookie or "." not in cookie:
        return None
    payload, sig = cookie.rsplit(".", 1)
    if not hmac.compare_digest(_sign(secret, payload), sig):
        return None
    try:
        return base64.urlsafe_b64decode(payload.encode("ascii")).decode("utf-8")
    except Exception:  # noqa: BLE001 — cookie corrompu -> non authentifié
        return None
