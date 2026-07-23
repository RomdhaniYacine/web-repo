# gates — socle + webhook + runner + dashboard (SAMPLE-GATES-1..4)

Web app « gates » : app FastAPI qui démarre, lit sa config depuis l'environnement (fail-fast),
initialise une base SQLite (tables `commit`, `gate_run`, `gate_log`) et expose `GET /health`,
`GET /status` et **`POST /webhook`** (réception des push GitHub). À chaque nouveau commit reçu,
un **runner** exécute la gate `tests` en subprocess et calcule un verdict `pass`/`fail`. Un
**dashboard** HTML (protégé par auth simple) affiche les commits et le détail des logs.

## Dashboard + auth (SAMPLE-GATES-4)

Pages HTML rendues côté serveur, protégées par une **auth simple** (formulaire de login + cookie
de session signé) :

| Route | Accès | Rôle |
|---|---|---|
| `GET /login`, `POST /login` | public | formulaire ; `POST` pose le cookie de session (303) ou renvoie 401 |
| `GET /logout` | — | invalide la session, redirige vers `/login` |
| `GET /` | **auth** | liste des commits (sha, repo, ref, author, verdict, date), récent → ancien |
| `GET /commits/{sha}` | **auth** | détail : gates (verdict/exit_code) + logs ; `404` si inconnu |

Sans session valide → redirection vers `/login`. `/health`, `/webhook`, `/status` restent
**publics**. Tout contenu dynamique est échappé (anti-XSS) ; le cookie est `HttpOnly`/`SameSite` ;
aucun secret n'apparaît dans les pages.

## Runner de gates (SAMPLE-GATES-3)

Sur un commit **nouvellement reçu** (webhook → `202`), une **tâche de fond** récupère le code du
commit (git checkout du SHA), lance la gate `tests` **en subprocess** (borné par timeout), capture
les logs (stdout+stderr, tronqués), en déduit un verdict par gate (`gate_run`/`gate_log`) et met à
jour `commit.status` (`pending` → `pass`/`fail`, `pass` ssi toutes les gates passent). Toute erreur
d'infra (checkout/timeout) → `fail`. La commande vient de la **config** (`GATE_TESTS_CMD`), jamais
du commit. Une redelivery (webhook `200`) ne relance pas la gate.

Le socle est **extensible** (SAMPLE-GATES-5) : outre `tests` (toujours active), les gates `lint`
et `build` s'exécutent dès que `GATE_LINT_CMD` / `GATE_BUILD_CMD` sont fournies. Toutes les gates
configurées tournent (pas de court-circuit) ; le verdict agrégé du commit est `pass` **ssi toutes**
passent. Ajouter une gate = une entrée de config, sans toucher au moteur.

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
| `GATE_TESTS_CMD` | ❌ | commande de la gate `tests` (subprocess) | `npm test` |
| `GATE_TIMEOUT_SECONDS` | ❌ | timeout d'une gate (au-delà → `fail`) | `300` |
| `GATE_LOG_MAX_BYTES` | ❌ | taille max des logs persistés (tronqués au-delà) | `65536` |
| `GATE_LINT_CMD` | ❌ | commande de la gate `lint` (gate absente si non fournie) | — |
| `GATE_BUILD_CMD` | ❌ | commande de la gate `build` (gate absente si non fournie) | — |
| `DASHBOARD_USER` | ✅ | identifiant du dashboard (auth simple) | — |
| `DASHBOARD_PASSWORD` | ✅ | mot de passe du dashboard | — |
| `SESSION_SECRET` | ❌ | clé de signature du cookie de session (sinon aléatoire par process) | aléatoire |

Si une variable **obligatoire** (`REPO_URL`, `WEBHOOK_SECRET`, `DASHBOARD_USER`,
`DASHBOARD_PASSWORD`) manque, l'app **refuse de démarrer** (code de sortie non-zéro, message
listant ce qui manque).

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
