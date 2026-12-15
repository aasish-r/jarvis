# T9 findings: design audit

This task is an audit, not a spike, so it proved nothing on devices. The deliverable is [AUDIT.md](AUDIT.md), with the full per-area reports in [areas/](areas/).

- **Seeds:** all 15 verified. 11 confirmed, often worse than stated. 4 corrected: seed 4 (only 2 jobs run every minute), seed 10 (undo is a recipe or diff, with snapshots only in places), seed 13 (LIKE search is narrower than stated) and seed 14 (`LegacyFinanceCapture.kt` is a live purge shim, not dead).
- **Items:** 93 in the main table (15 seeds plus 78 new), each with evidence and a fix in the new design. The area reports hold about 140 more detailed findings.
- **Ask the owner:** 24 unused, duplicated or overlapping features and modules. Nothing is marked for removal.
- **Live bugs in today's code** (owner decides whether to fix before the rewrite): `health/periods.py` `cycle_context` crashes for 2-6 cycles; Health Connect ids are unique across all users rather than per user; forgot-password lockout; the `mobile/` tree is served from the web origin; finance strong-dedupe can merge real identical purchases; blocking web push inside async code.
- **Modern Web Guidance legacy scan:** 38 findings. About 29 were kept and folded into W-6, W-7 and cleanup; about 9 were dropped under the tool's own criteria. See areas/5-frontend.md.
- **Limits:** Python dependencies were not installed in the audit environment, so route counts come from grep (309 decorators plus about 20 generated routes) and the `get_db` commit-timing claim (C-5) is unconfirmed at runtime. `deploy/azure/.secrets/` was never opened.
