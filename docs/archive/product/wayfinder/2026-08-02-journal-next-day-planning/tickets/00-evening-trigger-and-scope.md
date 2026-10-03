# Evening trigger and scope

Labels: `wayfinder:grilling`
Status: closed

## Question

When should Journal insight extraction and the next-day reminder run, including days without a Journal entry?

## Resolution

At 23:00 in each user's timezone, Jarvis extracts that date's non-empty Journal entry and upserts one generic **Plan tomorrow** notification. If the entry is empty or absent, it still creates the reminder so Calendar can use tasks and commitments alone. This supersedes the proposed 00:10 Journal extraction design.
