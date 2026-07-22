# gates — socle + webhook (SAMPLE-GATES-1, -2)

Web app « gates » : app FastAPI qui démarre, lit sa config depuis l'environnement (fail-fast),
initialise une base SQLite (tables `commit`, `gate_run`, `gate_log`) et expose `GET /health`,
`GET /status` et **`POST /webhook`** (réception des push GitHub). Le runner de gates et le
dashboard viennent dans les stories suivantes de l'épic.

## Endpoint `POST /webhook` (SAMPLE-GATES-2)

Reçoit les push GitHub du repo surveillé, **vérifie la signature** puis enregistre le commit de
tête en `pending`. En-têtes attendus : `X-Hub-Signature-256: sha256=<hmac>` (HMAC-SHA256 du corps
brut avec `WEBHOOK_SECRET`) et `X-GitHub-Event`.

| Cas | Réponse |
|---|---|
| push signé, repo surveillé, nouveau commit | `202 {sha,status:"pending"}` |
| même commit rejoué (idempotent) | `200 {sha,status:"pending"}` (pas de doublon) |
| `ping` | `200` |
| événement non-push | `204` |
| repo non surveillé / suppression de branche | `204` |
| signature absente/invalide | `401` |
| corps JSON malformé | `400` |

Seul le `head_commit` est enregistré ; toutes les branches sont acceptées ; le `WEBHOOK_SECRET`
n'est jamais exposé dans une réponse.

## Configuration (variables d'environnement)

| Var | Obligatoire | Rôle | Défaut |
|---|---|---|---|
| `REPO_URL` | ✅ | repo GitHub surveillé | — |
| `WEBHOOK_SECRET` | ✅ | secret partagé du webhook | — |
| `DB_PATH` | ❌ | chemin du fichier SQLite | `./gates.db` |
| `HOST` / `PORT` | ❌ | bind HTTP | `127.0.0.1` / `8080` |

Si `REPO_URL` ou `WEBHOOK_SECRET` manque, l'app **refuse de démarrer** (code de sortie non-zéro,
message listant ce qui manque).

## Démarrer

```bash
pip install -e .                       # fastapi + uvicorn
REPO_URL=https://github.com/acme/x WEBHOOK_SECRET=changeme python -m gates.app
# -> http://127.0.0.1:8080/health   et   /status
```

## Tester

```bash
pip install -e '.[test]'               # pytest + httpx
pytest                                 # suite offline/déterministe
```
