# Installation

## Requirements

- Python 3.12+
- pip
- Optional live cloud: `gcloud` CLI, approved GCP project, runtime SA impersonation (no keys)
- Optional upstream: Node 22.12+ and `@google-cloud/kcmd` only when publishing OKF Context Sets

## Install ContextGuard package + skill

From the **repository root** (the directory containing `pyproject.toml`):

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # fill locally; never commit .env
```

Skill path for agents: `skills/contextguard/` (also linked from `.agents/skills/contextguard`).

### Helpers from an unrelated workspace

After `pip install` (editable or wheel), copy or symlink the skill directory into the agent skills path (directory name must be `contextguard`):

```bash
# Example: agent skills root elsewhere
cp -R /path/to/contextguard/skills/contextguard "$AGENT_SKILLS/contextguard"
cd /tmp/any-unrelated-workdir
python "$AGENT_SKILLS/contextguard/scripts/doctor.py" --help
python "$AGENT_SKILLS/contextguard/scripts/validate_contracts.py" --contracts /path/to/contracts
python "$AGENT_SKILLS/contextguard/scripts/audit_sql.py" --file q.sql --metric METRIC --contracts /path/to/contracts --dataset DS
```

Scripts bootstrap via `_bootstrap.ensure_package()` → installed `contextguard` package (no sibling checkout required). Prefer `contextguard …` CLI when available.

**Path resolution:** helpers live under the **skill directory** (`…/contextguard/scripts/`). The **user workspace** supplies `--file`, `--contracts`, and cwd for discovery—pass absolute or workspace-relative paths. Do not invent flags beyond those documented on each script’s `--help`.

Verified audit flags: `--file`, `--metric`, `--contracts`, `--dataset`, `--policy-version`.  
Verified ask: positional `question` only.  
Verified discover: `--path`.  
Verified validate: `--contracts`.

Verify:

```bash
contextguard doctor
contextguard validate-contracts
python skills/contextguard/scripts/doctor.py --help   # from repo root
```

## Install without adjacent upstream clones

The ContextGuard package and skill scripts do **not** require `../upstream/` at runtime.

For Knowledge Catalog grounding helpers, install Abirami’s skill separately (pinned SHA in repo `docs/UPSTREAM.md`):

```bash
# Example: copy or submodule into .agents/skills/gcp-knowledge-grounding
# Then use its scripts/lookup_context.py etc.
```

IF upstream is absent: offline `audit-sql` / `validate-contracts` still work; live LookupContext workflows must stop and request install.

## Clean / temp workspace

```bash
pip install -e "/path/to/contextguard[dev]"
export CONTEXTGUARD_CONTEXT_MODE=fixture
contextguard validate-contracts --contracts /path/to/contextguard/contracts
```

Do not hardcode machine-specific absolute paths into committed skill files.

## Missing dependency signals

| Symptom | Action |
|---------|--------|
| `ModuleNotFoundError: contextguard` | `pip install -e .` from package root |
| `PROJECT_ID missing` in live mode | Set env or stay in `fixture` / offline audit |
| Upstream script not found | Install `gcp-knowledge-grounding` skill |
