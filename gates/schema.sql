-- Schéma du socle SAMPLE-GATES. Idempotent (CREATE TABLE IF NOT EXISTS) : rejouable
-- au démarrage sans perte ni doublon. Aucun DROP/DELETE ici.
-- NB: "commit" est un mot-clé SQL -> toujours quoté en identifiant.

CREATE TABLE IF NOT EXISTS "commit" (
  sha         TEXT PRIMARY KEY,
  repo        TEXT NOT NULL,
  ref         TEXT,                              -- branche / ref
  author      TEXT,
  message     TEXT,
  received_at TEXT NOT NULL,                     -- ISO-8601
  status      TEXT NOT NULL DEFAULT 'pending'    -- pending | pass | fail
);

CREATE TABLE IF NOT EXISTS gate_run (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  commit_sha  TEXT NOT NULL REFERENCES "commit"(sha),
  gate        TEXT NOT NULL,                     -- ex. "tests" | "lint" | "build"
  verdict     TEXT,                              -- pass | fail (NULL tant que non exécutée)
  exit_code   INTEGER,
  started_at  TEXT,
  finished_at TEXT
);

CREATE TABLE IF NOT EXISTS gate_log (
  gate_run_id INTEGER NOT NULL REFERENCES gate_run(id),
  content     TEXT,                              -- logs capturés (tronqués en amont si trop longs)
  PRIMARY KEY (gate_run_id)
);
