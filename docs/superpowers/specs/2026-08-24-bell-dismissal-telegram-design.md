# Bell dismissal and Telegram delivery

## Intent

Let a user permanently clear scheduled planning/reflection reminders from the bell, while alerting linked Telegram accounts when those reminders are due.

## Flow

- The bell keeps one chronological feed.
- A notification card has an accessible × action at its upper-right. It disappears from the feed and count immediately, then uses the existing permanent-dismiss endpoint; a failed request restores it. Planner and Journal retain their existing history.
- Scheduled notification dispatch sends to enrolled web channels and, when linked, Telegram. Existing suggestion delivery remains unchanged.

## Boundaries

- No notification archive or restore action.
- No Telegram preference or new delivery table.
- Dismissal is user-scoped and does not alter delivery status.

## Acceptance

- A dismissed notification is excluded from the inbox and unread count.
- A user cannot dismiss another user's item.
- A linked Telegram chat receives the scheduled notification even without web-push enrollment.
