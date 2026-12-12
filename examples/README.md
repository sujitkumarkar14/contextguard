# Offline audit examples

These files are used by the README quickstart. No GCP credentials required.

| File | Expected |
|------|----------|
| `nonfitops/order_count_valid.sql` | accept |
| `nonfitops/order_count_missing_condition.sql` | reject |
| `nonfitops/order_count_wrong_aggregation.sql` | reject |
| `fitops/studio_activation_valid.sql` | accept |
| `fitops/studio_activation_invalid.sql` | reject |

Contract for portable examples: `nonfitops/order_count.yaml`.
