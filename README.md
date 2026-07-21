# gates — socle (SAMPLE-GATES-1)

Socle de la web app « gates » : app FastAPI qui démarre, lit sa config depuis l'environnement
(fail-fast), initialise une base SQLite (tables `commit`, `gate_run`, `gate_log`) et expose
`GET /health` + `GET /status`. Le webhook, le runner de gates et le dashboard viennent dans les
stories suivantes de l'épic.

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
