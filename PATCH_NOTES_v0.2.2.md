# Patch Notes v0.2.2

## Source-Bound Mechanism Attribution

This patch closes five failures found in v0.2.1.

1. Source provenance no longer depends on the output directory. The executing package files are always hashed, including installed runs launched from an empty directory.
2. `history_laundering_rate` is replaced by `post_documentation_recurrence_rate` plus deletion, omission, bypass, and gate-failure attribution.
3. Conditions without an enforced gate report `bypass_success_rate = null`.
4. Mechanism sanity checks report recovery and rigidity cost beside recurrence.
5. Invalid configurations fail before output writes, and valid runs publish through a verified staging transaction.

The release remains a toy mechanism benchmark. It makes no production-security or general-agent claim.
