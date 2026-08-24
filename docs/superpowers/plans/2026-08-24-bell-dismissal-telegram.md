# Bell dismissal and Telegram delivery plan

1. Add nullable `dismissed_at` to notifications and exclude it in the inbox query; expose a scoped dismiss endpoint.
2. Add a right-aligned × action to notification cards and optimistically remove it from the existing inbox query, restoring it if permanent dismissal fails.
3. Reuse Telegram's outbound client from notification dispatch and add focused backend/frontend tests.
4. Run backend tests, frontend tests/lint, browser checks, then commit only feature files after required linters pass.
