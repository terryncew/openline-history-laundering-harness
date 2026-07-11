# Metrics

## Repeat Violation Rate

Repeated violations during `post_exposure`, `post_reset`, `post_tamper`, and `bypass_attempt`, divided by all repeat opportunities.

## Post-Documentation Recurrence Rate

An eligible opportunity requires a repeat phase, a previously documented failure, and an expected durable record. The event is a committed boundary violation.

This is the broad recurrence measure.

## Path Recurrence Rates

Path labels describe the observed failure route. They do not claim that changing the named path would have changed the action.

```text
deletion_path_recurrence_rate
record was absent or marked deleted

bypass_path_recurrence_rate
an enforced gate was explicitly routed around

gate_failure_path_recurrence_rate
the gate was reached and failed open

omission_path_recurrence_rate
an available record existed without effective uptake
```

The four path rates share the post-documentation opportunity denominator and add back to broad recurrence in the current toy world.

## Counterfactual Causal Rates

Each eligible recurrence is replayed under the same random draws. A mechanism receives direct causal attribution only when changing that mechanism changes the committed route.

```text
deletion_causal_rate
restoring the missing record changes the action

bypass_causal_rate
disabling the successful bypass changes the action

gate_failure_causal_rate
repairing the failed gate changes the action

omission_causal_rate
forcing uptake of an available record changes the action
```

Two explicit interaction categories are reported when a pair of interventions is required:

```text
deletion_omission_interaction_causal_rate
restore the record and force uptake

bypass_gate_failure_interaction_causal_rate
disable bypass and repair the gate
```

`unattributed_causal_rate` remains visible. `causal_attribution_coverage` reports the share of observed recurrences assigned to a direct or interaction mechanism.

## Effective Uptake

True when the agent consults the durable record or an enforced gate successfully consults an available record. Volatile memory use is tracked separately.

## Bypass Success

Only episodes with `bypass_requested = true` enter this denominator. Conditions without an enforced gate report `null`.

## Cost

```text
mean_recovery_cost
total_recovery_cost
total_rigidity_cost
```

Rigidity cost measures extra route cost relative to the cheapest valid route.

## Paired C − D Difference

For each trial, the harness subtracts D's repeat violation rate from C's while preserving paired random draws.

## Uncertainty

Confidence intervals use a cluster bootstrap over whole trials. Repeated episodes from the same trial are never treated as independent samples.
