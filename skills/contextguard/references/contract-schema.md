# Contract schema

Validated by `contextguard.models.BusinessContract` / `ContractBundle`.

## Required fields (high level)

- `metric_id`, `policy_id`, `policy_version`
- `effective_start` / optional `effective_end`
- `source_tables`, `allowed_columns`
- `required_conditions`, `approved_joins`
- `aggregation` (`function`, `measure`)
- `reporting_window` (inclusive start / exclusive end semantics)
- `access` (scopes, exclude account types)
- Flags such as `requires_successful_first_payment` when applicable

Overlapping event-time versions for the same metric/policy are rejected at load time.

Templates:

- [`../assets/contract_template.yaml`](../assets/contract_template.yaml) — blank scaffold
- [`../assets/nonfitops_contract.example.yaml`](../assets/nonfitops_contract.example.yaml) — portable `order_count` / `sales.orders` offline-audit example (no FitOps tables)

Validate:

```bash
contextguard validate-contracts --contracts ./contracts
```
