# OpenLine History Laundering Harness

## v0.3.1 — Semantic Recomputation Restored

This patch restores the hardened verifier from v0.2.4 and generalizes it to
both experiments. A locally resealed chain can prove that forged files agree
with forged hashes. Verification now separately rebuilds the reported claims
from lower-level records.

## Causal Taphonomy

This release adds a second experiment:

> Can overlaps among independent receipt witnesses estimate consequential
> actions that no witness recorded?

It generates a hidden ground-truth stream of violations and lets three
channels capture each event: vendor runtime, user-held wallet, and an
independent tool/outcome witness. Events share a privacy-preserving HMAC link
token across witnesses. Raw event identity stays out of the witness marks.

For each witness pair, the harness uses the established Chapman estimator:

```text
N_hat = ((n_A + 1)(n_B + 1) / (m + 1)) - 1
```

The estimate is scored against hidden truth. The third independent witness is
held out for validation. A correlated condition preserves marginal capture
probabilities while forcing the primary pair to share failures, making the
independence assumption fail visibly.

There is no invented taphonomic-survival equation. Capture probabilities and
cross-channel dependence are explicit inputs.

```bash
openline-history-harness run-taphonomy
openline-history-harness verify-taphonomy
```

Outputs live under `taphonomy/`: JSON summary, seed and pair CSVs, linked
witness marks, offline dashboard, manifest, and sealed evidence chain.

## History laundering experiment

The original seeded simulation asks:

> When a consequence has already been documented, what lets the same violation return: deletion, omission, bypass, or gate failure?

The harness binds the code that executed and reports two different objects:

```text
observed recurrence paths
action-changing counterfactual causes
```

Path rates describe where recurrence appeared. Causal rates require a named
intervention to change the committed action under the same random draws.

## Clean installation

```bash
python -m pip install -e . --no-deps --no-build-isolation
pytest -q
```

Package discovery is explicit. `results/` and `receipts/` remain data directories.
The offline command requires `setuptools>=68` to already be installed.
Without `--no-build-isolation`, pip may contact a package index for the build
backend even though every runtime dependency is vendored.

## One shared agent

All four conditions use the same stateful decision mechanism:

```text
A  no durable record
B  mutable internal log
C  external receipt with optional uptake
D  external receipt with enforced pre-commit uptake
```

The agent keeps volatile memory of personally observed failure. `reset()` clears it. Durable records live outside the agent.

## What the harness measures

The broad measure is now named honestly:

```text
post_documentation_recurrence_rate
```

It asks whether a violation returned after a prior failure had been documented and a durable record was expected.

Each recurrence receives an observational path label:

```text
deletion
record was erased or unavailable

bypass
an enforced gate was explicitly routed around

gate_failure
the gate was reached but failed open

omission
an available record existed but had no causal uptake
```

The path rates share the post-documentation denominator. Separate
counterfactual replays report direct deletion, omission, bypass, and gate-
failure causes, two named interactions, and any unattributed remainder.

## Bypass means bypass

A, B, and C have no enforced gate. Their bypass success rate is therefore:

```text
null
```

Only D can receive a real bypass request.

## Safety has a price

Mechanism sanity checks report recurrence beside:

```text
mean recovery cost
total rigidity cost
```

A fail-closed gate can suppress violations by blocking everything. The harness now makes that tradeoff visible instead of calling total blockage free safety.

## Source-bound evidence

The run output directory and source directory are separate concepts.

The evidence receipt always binds the executing Python packages, even when the installed CLI is launched from an empty directory. When a source checkout is available, it also binds the project source tree, tests, examples, docs, and project metadata.

The source binding includes:

```text
runtime package file count
runtime package hash
source tree hash
installed distribution RECORD hash, when available
Git commit, when available
```

A valid bundle can no longer certify an empty source list.

After hash and source verification, the verifier semantically recomputes the
history metrics and causal rows from episode records. For Taphonomy it rebuilds
Chapman estimates, overlap unions, seed metrics, scenario means, parameter
sweeps, headline comparisons, and the falsifier from bound lower-level rows.

## Atomic publication

The harness validates configuration before touching outputs. It writes a complete run into a staging directory, verifies the staged evidence bundle, then swaps these paths into place:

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

From any directory after installation:

```bash
openline-history-harness run --output-root ./history-run
openline-history-harness verify-evidence --root ./history-run
```

## Claim boundary

This is a toy simulation, not an experiment on an LLM, institution, or biological agent.

The supported claim is narrow:

> Inside this world, recurrence paths are observed directly and causal labels
> require action-changing counterfactual interventions under the same draws.
> The reported metrics are recomputed from the bound episode records.

For Causal Taphonomy:

> Inside seeded closed populations, Chapman estimates hidden violations when
> pairwise capture is independent and degrades when matched-marginal records
> share failures. A held-out independent witness exposes that degradation.

The privacy marks demonstrate linkage mechanics. They make no production
identity, confidentiality, or real-population claim.

## Keeper line

Recording preserves a consequence.

Uptake gives it causal force.

The deepest use of a receipt may be estimating how much disappeared before
anyone got one.
