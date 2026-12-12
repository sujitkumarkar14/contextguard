# Policy resolution

Implemented in `contextguard.policy_resolver`.

## Modes

- **event_time:** select version whose effective window covers `as_of` (typically reporting `window_start`).
- **explicit_version:** user/agent requested version overrides event time when valid.

## Behaviors

- Missing context + contract requires context → abstain (`PolicyResolutionError`).
- Unknown explicit version → abstain.
- Do not silently pick “latest” when event-time applies.

## Intent kinds (NL)

- `metric_numeric` / `eligibility` — need reporting window
- `definition` — return contract description; no SQL window required
- `policy_effective_date` — resolve version for `as_of_date`
