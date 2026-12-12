"""Local acceptance checks for discovery (no cloud mutations)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM_SKILL = ROOT / ".agents" / "skills" / "gcp-knowledge-grounding"


def test_python_version_is_312_plus() -> None:
    assert sys.version_info >= (3, 12)


def test_venv_python_exists() -> None:
    # Optional in bare checkouts; required after documented install.
    venv_py = ROOT / ".venv" / "bin" / "python"
    if not venv_py.is_file():
        pytest.skip(".venv not present in this checkout")
    assert venv_py.is_file()


def test_upstream_skill_readable() -> None:
    skill = UPSTREAM_SKILL / "SKILL.md"
    if not skill.is_file():
        pytest.skip("upstream gcp-knowledge-grounding skill not vendored in this checkout")
    text = skill.read_text(encoding="utf-8")
    assert "name: gcp-knowledge-grounding" in text
    assert "LookupContext" in text


def test_upstream_scripts_present() -> None:
    scripts = UPSTREAM_SKILL / "scripts"
    if not scripts.is_dir():
        pytest.skip("upstream gcp-knowledge-grounding scripts not vendored in this checkout")
    for name in (
        "scan_ungrounded_sql.py",
        "check_kc_3identity_iam.sh",
        "lookup_context.py",
    ):
        assert (scripts / name).is_file(), name


def test_persistent_engineering_docs_exist() -> None:
    required = (
        "docs/CONTRIBUTING.md",
        "docs/UPSTREAM.md",
        "docs/LIMITATIONS.md",
        "docs/ARCHITECTURE.md",
        "docs/SECURITY_MODEL.md",
        "docs/EVALUATION.md",
        "docs/LIVE_SETUP.md",
        "examples/nonfitops/order_count_valid.sql",
        "infra/preflight.sh",
        ".env.example",
        "LICENSE",
        "NOTICE",
    )
    for rel in required:
        assert (ROOT / rel).exists(), rel


def test_upstream_shas_recorded() -> None:
    text = (ROOT / "docs" / "UPSTREAM.md").read_text(encoding="utf-8")
    for sha in (
        "6bd729a7e64f7354564255a8cd546d906e4eb69c",
        "cb581e3b5650892ef1d831715dec0cd153848f4a",
        "7d157eba5625dc1c51bf7f89fb8f319d1904ca83",
    ):
        assert sha in text


def test_gitignore_excludes_secrets_and_venv() -> None:
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert ".env" in text
    assert ".venv/" in text
    assert "credentials" in text.lower() or "service-account" in text


def test_preflight_script_is_executable_syntax() -> None:
    script = ROOT / "infra" / "preflight.sh"
    result = subprocess.run(
        ["bash", "-n", str(script)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_env_example_has_no_live_project_id() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    # Placeholder keys only — no concrete project assignment
    assert "GOOGLE_CLOUD_PROJECT=" in text
    for key in ("GOOGLE_CLOUD_PROJECT", "PROJECT_ID", "CONTEXTGUARD_RUNTIME_SA"):
        for line in text.splitlines():
            if line.startswith(f"{key}="):
                assert line.strip() == f"{key}=", f"{key} must be an empty placeholder"
    assert "iam.gserviceaccount.com" not in text
    assert "billingAccounts/" not in text


def test_no_credentials_tracked_by_git() -> None:
    # Local .env is allowed if gitignored; tracked secrets are not.
    git_dir = ROOT / ".git"
    if not git_dir.exists():
        pytest.skip("git metadata not initialized in this checkout")
    result = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files"],
        check=True,
        capture_output=True,
        text=True,
    )
    tracked = set(result.stdout.splitlines())
    forbidden_names = {".env", "credentials.json", "application_default_credentials.json"}
    leaked = [path for path in tracked if Path(path).name in forbidden_names]
    assert leaked == []
    # If a local .env exists, it must be ignored
    if (ROOT / ".env").exists():
        ignored = subprocess.run(
            ["git", "-C", str(ROOT), "check-ignore", "-q", ".env"],
            check=False,
        )
        assert ignored.returncode == 0
