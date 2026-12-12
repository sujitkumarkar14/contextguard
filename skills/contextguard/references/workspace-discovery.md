# Workspace discovery

1. Locate env templates (`.env.example`), contract dirs, SQL, and docs.
2. Run upstream scanner: `python3 <gcp-knowledge-grounding>/scripts/scan_ungrounded_sql.py --path . --json`
3. List referenced `project.dataset.table` identifiers from scanner output—not guessed names.
4. Map each metric question to an approved contract `metric_id` if present.
5. Note execution mode: offline audit vs live ask vs eval.

Do not assume FitOps datasets (`fitops` / `fitops_secure`) exist in foreign workspaces.
