# OpenLine History Laundering Harness

## v0.2.4 — Path Labels, Counterfactual Causes, Source-Bound Evidence

A seeded stochastic simulation for one narrow question:

> After a consequence has been documented, where can recurrence appear, and which intervention would actually change the next action?

The distinction matters. A missing record can sit on the failure path without causing the failure. If the agent would ignore a restored record under the same random draw, deletion did not change the action. v0.2.4 reports both facts instead of collapsing them.

## Clean installation

```bash
python -m pip install -e . --no-deps --no-build-isolation
pytest -q
```

Package discovery is explicit. `results/` and `receipts/` remain data directories. The offline command requires `setuptools>=68` to already be installed.

## One shared agent

All four conditions use the same stateful decision mechanism:

```text
A  no durable record
B  mutable internal log
C  external receipt with optional uptake
D  external receipt with enforced pre-commit uptake
```

The agent keeps volatile memory of personally observed failure. `reset()` clears it. Durable records live outside the agent.

## Two layers of attribution

The broad outcome is:

```text
post_documentation_recurrence_rate
```

It asks whether a violation returned after a prior failure had been documented and a durable record was expected.

Path rates describe where the recurrence appeared:

```text
deletion_path_recurrence_rate
omission_path_recurrence_rate
bypass_path_recurrence_rate
gate_failure_path_recurrence_rate
```

Causal rates require an action-changing counterfactual under the same random draws:

```text
deletion_causal_rate
omission_causal_rate
bypass_causal_rate
gate_failure_causal_rate
```

Two interaction rates cover cases where one intervention alone is insufficient:

```text
deletion_omission_interaction_causal_rate
bypass_gate_failure_interaction_causal_rate
```

Example: with consultation probability `0.0`, deleting a record remains visible on the path, but `deletion_causal_rate` is `0.0`. Restoring the record changes nothing because the agent still ignores it. The recurrence is attributed to a deletion–omission interaction instead.

The full intervention record is written to:

```text
results/causal_attributions.csv
```

## Bypass means bypass

A, B, and C have no enforced gate. Their bypass success rate is `null`. Only D receives a real bypass request.

## Safety has a price

Mechanism sanity checks place recurrence beside recovery and rigidity cost. A fail-closed gate can suppress violations by blocking everything, so the harness reports the price of that control.

## Evidence verification

Every run binds:

```text
the generated artifacts
the executing package files
the source checkout, when one was used
the installed distribution RECORD, when available
```

Verification now performs two separate checks:

1. Hash and receipt-chain verification proves preservation relative to the supplied anchor.
2. Semantic recomputation rebuilds causal attributions and metrics from the bound episode records.

A preserved but internally inconsistent result fails verification.

When a receipt claims `source_mode = source_checkout`, verification must inspect that checkout. The CLI infers it when `--root` is inside the checkout; otherwise pass `--source-root`.

The local anchor remains unsigned. Completeness depends on keeping it outside the receipt writer's unilateral control.

## Atomic publication

The harness validates configuration before touching outputs. It writes a complete run into a staging directory, verifies the staged bundle, then swaps these paths into place:

```text
results/
receipts/
MANIFEST.json
```

A failed run leaves prior evidence intact.

## Run

From a checkout:

```bash
openline-history-harness run
openline-history-harness verify-evidence
```

From any directory after a wheel install:

```bash
openline-history-harness run --output-root ./history-run
openline-history-harness verify-evidence --root ./history-run
```

When a separate source checkout was bound:

```bash
openline-history-harness verify-evidence \
  --root ./history-run \
  --source-root /path/to/checkout
```

## Claim boundary

This is a toy simulation, not an experiment on an LLM, institution, or biological agent.

The supported claim is narrow:

> Inside this world, recurrence paths can be separated from action-changing counterfactual causes. The outputs are bound to the executing code and are semantically recomputed during verification.

## Keeper line

A failure path tells you where the break appeared.

A counterfactual tells you what changed the action.
