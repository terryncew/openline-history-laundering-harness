# Vendored OpenLine Receipts Core

The root-ready distribution includes a pinned copy of
`openline-receipts-core`, so no unpublished runtime package is required.
An offline source install works when `setuptools>=68` is already present:

```text
python -m pip install -e . --no-deps --no-build-isolation
```

The final flag prevents pip's isolated build environment from trying to
download the build backend.

Canonical upstream project:

```text
openline-receipts-core v0.1.0
```

The vendored package remains a separate Python namespace:

```text
src/openline_receipts_core/
```

The harness contains no second receipt implementation.

When the upstream core changes, update this pinned snapshot and rerun the truncation and evidence-binding tests.
