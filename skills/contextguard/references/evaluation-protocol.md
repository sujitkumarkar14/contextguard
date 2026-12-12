# Evaluation protocol

## Configurations

- **A:** schema-only Gemini + shared read-only safety
- **B:** KC-grounded Gemini + same safety
- **C:** KC + ContextGuard contracts/validation/repair/canonical

Shared: model, dataset access, budgets, question wording. A must not receive policy grounding text. B and C should share one frozen context snapshot per controlled run.

## Rules

- Goldens/holdouts stay outside prompts
- Separate answerable accuracy vs behavioral correct-decision rate
- Classify infrastructure failures separately from abstentions
- Canonical fallback counted independently (not “LLM improvement”)
- Never overwrite immutable v1 archives

## Execution

CLI `contextguard benchmark` is a **stub**. Live runs use `eval/benchmark_runner.py` only after explicit budget approval tokens.
