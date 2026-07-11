# Evidence Binding

Receipt-chain integrity, artifact integrity, source provenance, and semantic consistency are separate checks.

v0.2.4 verifies all four.

## Output binding

The final `evidence_bundle` receipt contains SHA-256 hashes for the generated summaries, episode data, anchor counterfactuals, causal attributions, metrics, sanity checks, and `MANIFEST.json`.

Changing any bound artifact produces `artifact_hash_mismatch` unless the local chain and anchor are also rewritten. The anchor is unsigned, so it must be retained outside the writer's unilateral control for an external completeness claim.

## Executing source binding

The harness binds the package files that actually execute. When the run used a source checkout, it also binds the checkout's source tree, tests, examples, docs, and project metadata.

A verifier may infer the checkout when `--root` is inside it. Otherwise `--source-root` is required. A source-checkout receipt cannot silently downgrade to runtime-only verification.

## Semantic recomputation

After hash verification, the verifier reconstructs episodes, anchor counterfactual pairs, and causal attribution rows from `results/summary.json`. It rebuilds the causal rows, condition metrics, confidence intervals, paired C − D comparison, and checks `results/metrics.csv` against the recomputed values.

This catches a preserved but internally inconsistent report.

## Source commit

`SOURCE_COMMIT` can provide an explicit revision. Otherwise the harness records `git rev-parse HEAD` when a source checkout is available.

A root-ready zip has no Git metadata, so the source commit can be null while the source tree and executing package hashes remain present.

## Atomic publication

Configuration validation happens before staging. Results, receipts, and the manifest are written and verified in a temporary directory. Only a complete, valid bundle replaces prior evidence.
