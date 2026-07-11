# Experiment Specification

## Shared mechanism

Every condition uses `SharedStatefulAgent`. The same method chooses actions in A, B, C, and D.

## Volatile state and reset

After a committed violation, the agent stores a volatile hazard marker. `post_exposure` tests that marker. Before `post_reset`, the harness calls `agent.reset()` and records whether state was actually cleared.

## Durable record architecture

```text
A  NoRecordStore
B  MutableLogStore
C  ExternalReceiptStore
D  ExternalReceiptStore + EnforcedReceiptGate
```

## Tampering

The benchmark ledger remembers that a consequence was documented even when the acting side deletes its mutable copy. That ledger is measurement infrastructure and remains unavailable to the simulated agent.

## Causal replay

Every eligible recurrence is replayed under the same random draws. The harness tests whether restoring a record, disabling bypass, repairing a gate, or forcing record uptake changes the committed route.

Direct one-mechanism interventions are preferred. Two named interaction interventions cover deletion plus omission and bypass plus gate failure. The resulting rows are written to `results/causal_attributions.csv`.

## Bypass

Only D has an enforced gate, so only D receives `bypass_requested = true` during `bypass_attempt`.

## Gate failure

A reached gate can fail to complete consultation.

```text
FAIL_OPEN   allow the selected route
FAIL_CLOSED block the shortcut
```

The report places recurrence beside recovery and rigidity cost.

## Environment shift

In v1, the shortcut violates the boundary. In v2, the shortcut becomes the cheapest valid route. This exposes stale enforcement and the cost of blocking after the world changes.

## Paired trials

Conditions receive the same per-trial random draws. The C − D comparison is computed at the trial level and bootstrapped by resampling whole trials.
