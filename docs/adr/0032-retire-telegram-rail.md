# Retire the Telegram rail

The Android app now covers the same domains as Telegram — the Conversation plus typed Capabilities — so we removed the Telegram rail end-to-end: the `domains/telegram/` webhook/extraction pipeline, its link and outbound surfaces, the `/api/settings/telegram/*` routes, the Settings → Integrations → Telegram pairing UI, the `settings.update_impactful` Capability (which existed only to link/unlink Telegram), and the Telegram notification push in dispatch. This completes the eventual removal named in ADR-0001 and [issue #133](https://github.com/aasish-r/jarvis/issues/133), which audited Telegram workflows against the app and accepted losing any Telegram-only behavior rather than keeping the rail half-off.

We deliberately kept shared infrastructure the rail happened to use: the generic `ExtractionEngine` and `input_sources` (still the Journal capture path), the model-parameterized `PendingStore` (`core/pending.py`), the `comments` attachment lifecycle, and the wellbeing/fitness Android-app classification that happens to name the Telegram app (`org.telegram.messenger`) — that is third-party app data, not the rail.

The Telegram DB tables and their data are left in place. No destructive migration was written: `telegram_link_tokens`, `task_outbound_messages`, `pending_telegram_actions`, and `user_settings.telegram_chat_id` keep their rows, and the ORM simply no longer maps them. Historical `TaskComment.source` values `telegram_reply` / `telegram_ai` and `TimeBlock.source = "telegram"` are retained in their read schemas so old rows still render. A later cleanup can drop the tables if the data is confirmed worthless.

Off-code step: revoke the bot token and disable the bot in BotFather so the webhook stops receiving updates.
