"""Agent Skill packaging acceptance tests."""

from __future__ import annotations

import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "skills" / "contextguard"


@pytest.fixture(scope="module")
def skill_md() -> str:
    return (SKILL / "SKILL.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def frontmatter(skill_md: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---\n", skill_md, re.DOTALL)
    assert m, "missing YAML frontmatter"
    return yaml.safe_load(m.group(1))


def test_frontmatter_name_and_description(frontmatter: dict) -> None:
    assert frontmatter["name"] == "contextguard"
    assert SKILL.name == frontmatter["name"]
    desc = frontmatter["description"]
    assert isinstance(desc, str) and 1 <= len(desc) <= 1024
    assert "BigQuery" in desc or "SQL" in desc
    assert frontmatter.get("license") in {None, "Apache-2.0"}
    compat = frontmatter.get("compatibility")
    assert isinstance(compat, str) and 1 <= len(compat) <= 500
    assert "Python 3.12" in compat
    meta = frontmatter.get("metadata") or {}
    assert meta.get("version") == "0.1.0"
    assert meta.get("package") == "contextguard"


def test_skill_md_size_bounds(skill_md: str) -> None:
    lines = skill_md.splitlines()
    assert 80 <= len(lines) <= 500
    # rough token estimate: chars/4 — keep under ~3k practical / 5k hard
    assert len(skill_md) / 4 < 3000


def test_skill_documents_modes_and_mandatory_validator(skill_md: str) -> None:
    assert "**offline**" in skill_md or "| **offline**" in skill_md
    assert "fixture" in skill_md.lower()
    assert "Mandatory validator" in skill_md or "mandatory validator" in skill_md.lower()
    assert "BLOCKED" in skill_md
    assert "audit_only" in skill_md
    assert "Completion criteria" in skill_md


def test_referenced_files_exist(skill_md: str) -> None:
    refs = re.findall(r"\]\((\./(?:references|scripts|assets)/[^)]+)\)", skill_md)
    assert refs, "expected progressive-disclosure links"
    for rel in refs:
        path = (SKILL / rel[2:]).resolve()  # strip ./
        assert path.is_file(), f"missing {rel}"


def test_no_dev_machine_absolute_paths(skill_md: str) -> None:
    assert "/Users/" not in skill_md
    assert "iam.gserviceaccount.com" not in skill_md
    assert "billingAccounts/" not in skill_md
    assert "19328.18" not in skill_md
    assert "@gmail.com" not in skill_md


def test_scripts_executable_and_help() -> None:
    scripts = list((SKILL / "scripts").glob("*.py")) + list((SKILL / "scripts").glob("*.sh"))
    assert len(scripts) >= 4
    for script in scripts:
        mode = script.stat().st_mode
        assert mode & stat.S_IXUSR, f"not executable: {script.name}"
        if script.suffix == ".py":
            r = subprocess.run(
                [sys.executable, str(script), "--help"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            assert r.returncode == 0, f"{script.name}: {r.stderr}"


def test_documented_cli_commands_exist() -> None:
    r = subprocess.run(
        [str(ROOT / ".venv" / "bin" / "contextguard"), "--help"],
        capture_output=True,
        text=True,
        check=True,
    )
    for cmd in ("doctor", "ask", "audit-sql", "validate-contracts", "benchmark"):
        assert cmd in r.stdout


def test_offline_audit_sql_works(tmp_path: Path) -> None:
    sql = tmp_path / "q.sql"
    sql.write_text("DELETE FROM fitops_secure.tenants WHERE TRUE", encoding="utf-8")
    r = subprocess.run(
        [
            str(ROOT / ".venv" / "bin" / "contextguard"),
            "audit-sql",
            "--file",
            str(sql),
            "--metric",
            "net_revenue",
            "--contracts",
            str(ROOT / "contracts"),
            "--dataset",
            "fitops_secure",
        ],
        capture_output=True,
        text=True,
        check=False,
        env={
            **dict(**{k: v for k, v in __import__("os").environ.items()}),
            "CONTEXTGUARD_CONTEXT_MODE": "fixture",
        },
    )
    assert r.returncode == 1
    assert "forbidden" in r.stdout.lower() or "DELETE" in r.stdout or "only SELECT" in r.stdout


def test_upstream_dependency_documented(skill_md: str) -> None:
    assert "gcp-knowledge-grounding" in skill_md
    assert "upstream" in skill_md.lower() or "LookupContext" in skill_md


def test_assets_templates_exist() -> None:
    assets = SKILL / "assets"
    for name in (
        "contract_template.yaml",
        "nonfitops_contract.example.yaml",
        "golden_case_template.jsonl",
        "audit_report_template.json",
        "workspace_config.example.env",
        "evaluation_report_template.md",
    ):
        assert (assets / name).is_file(), name


def test_contract_templates_validate_against_schema() -> None:
    from contextguard.contract_loader import load_contract_file

    for name in ("contract_template.yaml", "nonfitops_contract.example.yaml"):
        load_contract_file(SKILL / "assets" / name)


def test_nonfitops_offline_sql_audit(tmp_path: Path) -> None:
    """Portable audit layer: non-FitOps contract + dataset, no cloud."""
    contracts = tmp_path / "contracts"
    contracts.mkdir()
    (contracts / "order_count.yaml").write_text(
        (SKILL / "assets" / "nonfitops_contract.example.yaml").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    good = tmp_path / "good.sql"
    good.write_text(
        "SELECT COUNT(DISTINCT order_id) AS order_count "
        "FROM sales.orders "
        "WHERE status = 'completed' "
        "AND order_date >= @start_date AND order_date < @end_date",
        encoding="utf-8",
    )
    bad = tmp_path / "bad.sql"
    bad.write_text("DELETE FROM sales.orders WHERE TRUE", encoding="utf-8")
    cg = str(ROOT / ".venv" / "bin" / "contextguard")
    base = [
        cg,
        "audit-sql",
        "--metric",
        "order_count",
        "--contracts",
        str(contracts),
        "--dataset",
        "sales",
    ]
    ok = subprocess.run(
        [*base, "--file", str(good)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert '"route": "initial_proposal_accepted"' in ok.stdout or (
        "initial_proposal_accepted" in ok.stdout
    )
    ng = subprocess.run(
        [*base, "--file", str(bad)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ng.returncode == 1
    assert "forbidden" in ng.stdout.lower() or "Delete" in ng.stdout or "only SELECT" in ng.stdout


def test_skill_md_documents_progressive_disclosure_when() -> None:
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "Progressive disclosure" in text or "Read only what the task needs" in text
    assert "Do not" not in text or "never" in text.lower()
    for ref in (
        "installation.md",
        "upstream-integration.md",
        "sql-validation.md",
        "contract-schema.md",
    ):
        assert ref in text


def test_no_unsupported_universal_claims(skill_md: str) -> None:
    lowered = skill_md.lower()
    assert (
        "never claim universal sql equivalence" in lowered or "universal sql equivalence" in lowered
    )
    assert "tenant" in lowered and ("isolation" in lowered)
    assert "mandatory validator" in lowered
    assert "blocked" in lowered
