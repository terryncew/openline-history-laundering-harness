# Patch Notes v0.3.1

## Schema-Aware Semantic Recomputation

This patch closes a serious regression found during independent review of
v0.3.0.

1. The v0.2.4 history defense is restored in full: observed paths and
   action-changing causal attributions remain separate, source-checkout
   verification fails closed, and history metrics are recomputed from episode
   records.
2. Semantic verification now dispatches by receipt schema.
3. Causal Taphonomy verification rebuilds Chapman estimates, pair and seed
   metrics, three-witness unions, scenario summaries, parameter sweeps,
   headline comparisons, and the falsifier from lower-level CSV records.
4. Raw sensitivity-seed rows and triple-overlap counts are now exported so the
   sweep and three-witness claims can be independently recomputed.
5. Permanent adversarial tests alter reported values, patch the manifest and
   receipt hashes, rebuild the chain, and reseal the unsigned anchor. The chain
   remains valid while semantic verification correctly fails.

The local anchor remains unsigned. A writer who forges every lower-level event
record can still create a self-consistent false history; external authenticity
requires independent custody or signatures.
