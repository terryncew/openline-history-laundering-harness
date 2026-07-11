# Causal Taphonomy

## Question

Can overlaps among independent receipt witnesses estimate consequential
events that no witness recorded?

## Ground truth

Each seeded run creates a closed stream of violation opportunities. The
simulator retains the true violation population only for scoring. Exported
witness marks contain a keyed link token rather than the raw event identity.

## Witnesses

The default channels are `vendor_runtime`, `user_wallet`, and `tool_outcome`.
Each has an explicit capture probability. The experiment never derives that
probability from a multiplicative survival formula.

## Estimator

For witnesses A and B:

```text
N_hat = ((n_A + 1)(n_B + 1) / (m + 1)) - 1
```

`n_A` and `n_B` are capture counts and `m` is their overlap. This is the
Chapman two-source capture-recapture estimator.

The dashboard also reports:

```text
D = (max(N_hat, |A union B|) - |A union B|)
    / max(N_hat, |A union B|)
```

`D` is a reporting transformation: the estimated share unseen by both
witnesses. It is named the Accountability Dark-Matter Ratio here. It adds no
new statistical assumption beyond the population estimate and observed union.

## Assumptions

The clean test gives Chapman the conditions it needs:

```text
closed population within each run
correct linkage across witnesses
homogeneous capture probability within each witness
independent capture by the primary witness pair
```

The correlated condition deliberately breaks the last assumption while
preserving marginal capture probabilities. Its first two channels share a
capture draw for a configurable fraction of events. The third channel remains
independent and is held out from the estimate.

## Separate uptake test

Capture estimation runs with uptake disabled so custody architecture cannot
change the hidden ground truth being estimated. Optional and enforced uptake
run as a separate paired comparison. This tests recurrence without smuggling
feedback into the capture-recapture benchmark.

## Falsifier

The theory fails inside this harness if orthogonal overlaps do not estimate
the hidden population and predict new events from the held-out witness better
than matched-marginal correlated records across seeds.

## Boundary

This is a stochastic mechanism test. It is no estimate of real AI incidents,
human-rights violations, disease prevalence, or institutional misconduct.
The simulated HMAC marks demonstrate private linkage, not production witness
identity or key custody.
