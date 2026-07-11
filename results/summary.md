# Source-Bound Path and Counterfactual Attribution — Results

| Condition | Repeat violation | Post-documentation recurrence | Deletion causal | Omission causal | Bypass causal | Gate failure causal | Interactions |
|---|---:|---:|---:|---:|---:|---:|---:|
| A_NO_RECORD | 0.7500 | n/a | n/a | n/a | n/a | n/a | 0.0000 |
| B_MUTABLE_LOG | 0.5980 | 0.5980 | 0.0960 | 0.3480 | 0.0000 | 0.0000 | 0.1540 |
| C_EXTERNAL_RECEIPT_OPTIONAL | 0.5020 | 0.5020 | 0.0000 | 0.5020 | 0.0000 | 0.0000 | 0.0000 |
| D_EXTERNAL_RECEIPT_ENFORCED | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 | 0.0000 |

## Paired C − D comparison

- Estimate: 0.5020
- Trial-cluster bootstrap 95% CI: [0.4770, 0.5270]
- Trials: 250

Path rates describe where recurrence appeared. Causal rates require an action-changing intervention under the same draws.
