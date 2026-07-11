# Patch Notes v0.2.4

## Path Labels, Counterfactual Causes, and Verification Hardening

This patch closes four issues found during independent review of v0.2.3.

1. The old mechanism rates are renamed as path recurrence rates. They describe where a recurrence appeared without claiming causation.
2. Every eligible recurrence now receives an action-changing counterfactual replay under the same random draws. Direct and interaction causal rates are reported separately. At consultation probability `0.0`, deletion remains on the path while `deletion_causal_rate` correctly falls to `0.0`.
3. `verify-evidence --root <dir>` now resolves the default receipt and anchor beneath `<dir>`.
4. A source-checkout receipt must verify the checkout it bound. Verification also recomputes causal attribution and metrics from the episode records instead of accepting preserved output hashes alone.

The local anchor remains unsigned. External completeness still requires retaining that anchor outside the receipt writer's unilateral control.
