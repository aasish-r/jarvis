# Jarvis Android Wellbeing — Legacy Automate Runbook

This flow is legacy. For the native Android app, use [`android-wellbeing-app/README.md`](./android-wellbeing-app/README.md).

## Prerequisites

- Android phone (8.0+)
- [Automate](https://play.google.com/store/apps/details?id=com.llamalab.automate) app installed (free tier works)
- Jarvis account with access to Settings → Digital Wellbeing

## Step 1: Grant Usage Stats Permission

1. Open Android Settings → Apps → Special access → Usage access
2. Find "Automate" and toggle ON
3. This allows Automate to read which apps were in foreground

## Step 2: Generate Pairing Code

1. Open Jarvis Settings → Digital Wellbeing → Android Phone
2. Click "Generate pairing code"
3. Note the 6-character code (valid for 10 minutes)

## Step 3: Pair Device

Using any HTTP client (or Automate's HTTP block for a one-time setup):

```
POST https://jarvis-assist.help/api/wellbeing/exchange
Content-Type: application/json

{"code": "ABC123", "device_name": "Android — Automate"}
```

Save the returned `token` value — this is your `JARVIS_DEVICE_TOKEN`.

## Step 4: Import the Automate Flow

1. Transfer `jarvis-android-wellbeing.flo` to your phone
2. Open Automate → ⋮ menu → Import
3. Select the `.flo` file

## Step 5: Configure Flow Variables

1. In Automate, tap the imported flow to open it
2. Tap ⋮ → Variables
3. Set:
   - `JARVIS_BASE_URL` = `https://jarvis-assist.help`
   - `JARVIS_DEVICE_TOKEN` = the token from Step 3

## Step 6: Start the Flow

1. Tap the play (▶) button on the flow
2. The flow will run every 15 minutes automatically
3. First run collects the last hour of app usage

## Step 7: Verify Data

1. Wait 15 minutes (or tap "Force Run" in Automate)
2. Open Jarvis → Digital Wellbeing widget on dashboard
3. You should see Android app data alongside browser data

## Step 8: Enable Autostart

1. In Automate → Settings → enable "Run on boot"
2. Disable battery optimization for Automate:
   - Settings → Apps → Automate → Battery → Unrestricted

## Troubleshooting

| Problem | Solution |
|---------|----------|
| No data appearing | Check Usage Stats permission is granted |
| "Device token revoked" toast | Re-pair in Settings (Steps 2-3) |
| Flow stops after phone restart | Enable "Run on boot" in Automate settings |
| Large gap in data | Normal — next run catches up automatically |
| Only system apps showing | Check that tracked apps are in your allowlist (Settings → Android apps) |
