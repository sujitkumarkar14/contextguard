# Troubleshooting

| Symptom | Likely cause | Action |
|---------|--------------|--------|
| Doctor FAIL project | Env not loaded | Set `GOOGLE_CLOUD_PROJECT` / use fixture mode |
| Audit rejects valid SQL | Dataset allowlist | Pass `--dataset` matching qualified names |
| Ask abstains missing context | Empty LookupContext / fixture mislabel | Fetch entry paths; check mode |
| Ask abstains 429 | KC quota | Wait/backoff; rely on cache; reduce parallel asks |
| Dry-run type error | Wrong column type | Inspect INFORMATION_SCHEMA; fix SQL |
| Base table still readable | Dataset ACL `projectReaders` | Harden ACL; re-probe under runtime SA |
| ModuleNotFoundError | Package not installed | `pip install -e .` from repo root |
| Upstream script missing | Skill not installed | Install `gcp-knowledge-grounding` |
| Benchmark “not_run” | CLI stub | Use approved `eval/benchmark_runner.py` |
