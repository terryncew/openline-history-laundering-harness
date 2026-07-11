# Evidence Binding

Receipt-chain integrity, artifact integrity, source provenance, and semantic
consistency are separate checks.

v0.3.1 verifies all four for both experiments.

## Output binding

The final `evidence_bundle` receipt contains SHA-256 hashes for:

```text
results/summary.json
results/episodes.csv
results/counterfactual_pairs.csv
results/metrics.csv
results/paired_metrics.csv
results/mechanism_sanity_checks.csv
results/mechanism_sanity_checks.json
results/summary.md
MANIFEST.json
```

Changing any artifact produces `artifact_hash_mismatch`.

An actor with local write access can alter an artifact, replace its committed
hash, rebuild the chain, and reseal the unsigned anchor. Hash verification then
passes by design. Semantic recomputation is the independent next check.

## Semantic recomputation

For history laundering, verification reconstructs episodes, anchor
counterfactual pairs, and causal attribution rows. It rebuilds condition
metrics, confidence intervals, the paired C − D comparison, and checks
`metrics.csv` against those results.

For Causal Taphonomy, verification rebuilds every Chapman estimate from
capture counts and overlaps; derives three-witness unions using the triple
intersection; recomputes seed metrics, scenario means, raw parameter-sweep
summaries, headline comparisons, and the falsifier.

A preserved but internally inconsistent story returns a recomputation error
even when its rewritten hash chain is valid.

## Executing source binding

The current working directory is never treated as the source by default.

The harness locates the package files that are actually executing and records:

```text
runtime_package_file_count
runtime_package_hash
```

When the package is running from a source checkout, it also binds the checkout
source tree and reads the version from the executing package. When installed
from a wheel or target directory, it binds the installed package files and the
distribution `RECORD` hash when available.

This separation prevents an older installation elsewhere in the environment
from leaking its version or `RECORD` hash into a source-checkout receipt.

An empty source snapshot is a hard error.

## Source commit

`SOURCE_COMMIT` can provide an explicit revision. Otherwise the harness records `git rev-parse HEAD` when a source checkout is available.

A root-ready zip has no Git metadata, so the source commit can be null while
the executing package and source-tree hashes remain present.

## Atomic publication

Configuration validation happens before staging. Results, receipts, and the manifest are written and verified in a temporary directory. Only a complete, valid bundle replaces prior evidence.
