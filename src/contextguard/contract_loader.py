"""Load and validate versioned YAML business contracts."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from contextguard.models import BusinessContract, ContractBundle


def load_contract_file(path: Path) -> BusinessContract:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"contract root must be a mapping: {path}")
    return BusinessContract.model_validate(data)


def load_contracts(contracts_dir: Path) -> ContractBundle:
    paths = list(contracts_dir.rglob("*.yaml")) + list(contracts_dir.rglob("*.yml"))
    unique = sorted({p.resolve(): p for p in paths}.values(), key=lambda p: str(p))
    contracts = [load_contract_file(path) for path in unique]
    return ContractBundle(contracts=contracts)


def get_contract(
    bundle: ContractBundle,
    metric_id: str,
    policy_version: str | None = None,
    as_of: date | None = None,
) -> BusinessContract:
    candidates = [c for c in bundle.contracts if c.metric_id == metric_id]
    if not candidates:
        raise KeyError(f"no contracts for metric {metric_id}")

    if policy_version is not None:
        for contract in candidates:
            if contract.policy_version == policy_version:
                return contract
        raise KeyError(f"policy version {policy_version} not found for {metric_id}")

    as_of = as_of or date.today()
    applicable = []
    for contract in candidates:
        end = contract.effective_end or date.max
        if contract.effective_start <= as_of < end:
            applicable.append(contract)
    if not applicable:
        raise KeyError(f"no applicable contract for {metric_id} as_of {as_of}")
    if len(applicable) > 1:
        raise ValueError(f"conflicting applicable contracts for {metric_id} as_of {as_of}")
    return applicable[0]
