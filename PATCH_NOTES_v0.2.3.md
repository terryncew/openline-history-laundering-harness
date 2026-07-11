# Patch Notes v0.2.3

## Offline Install and Executing-Version Binding

This patch closes two provenance defects found during independent review of
v0.2.2.

1. The documented offline install now disables PEP 517 build isolation and
   states its local `setuptools>=68` prerequisite. The vendored receipt core
   removes the unpublished runtime dependency; it cannot supply pip's build
   backend.
2. Source-checkout receipts now read the version from the package actually
   executing. They no longer inherit a stale version or `RECORD` hash from an
   unrelated installed distribution.

The stochastic mechanism, metrics, and supported claim remain unchanged.
