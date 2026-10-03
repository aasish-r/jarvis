// TODO(#135): port to Kotlin; delete this Java source.
// Extracted from the retired Java MainActivity so the background sync job and
// Health Connect upload path keep compiling. Owns no UI.
package com.jarvis.wellbeing;

import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.app.AppOpsManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;
import android.text.TextUtils;
import android.util.Log;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

public final class WellbeingSync {
    static final String TAG = "JarvisWellbeing";
    static final String PREFS_NAME = "jarvis_wellbeing";
    static final String PREF_SERVER_URL = "server_url";
    static final String PREF_DEVICE_TOKEN = "device_token";
    static final String PREF_LAST_SYNC_MS = "last_sync_ms";
    static final long LOOKBACK_MS = 60L * 60L * 1000L;
    static final long AUTO_SYNC_INTERVAL_MS = 15L * 60L * 1000L;
    static final int AUTO_SYNC_JOB_ID = 15015;
    static final String DEFAULT_SERVER_URL = "https://jarvis-assist.help";

    private WellbeingSync() {}

    public static final class UsageEvent {
        public static final int TYPE_FOREGROUND = 1;
        public static final int TYPE_BACKGROUND = 2;

        public final String packageName;
        public final int eventType;
        public final long timestampMs;

        public UsageEvent(String packageName, int eventType, long timestampMs) {
            this.packageName = packageName;
            this.eventType = eventType;
            this.timestampMs = timestampMs;
        }
    }

    public static void scheduleAutoSyncIfReady(Context context, SharedPreferences prefs) {
        if (TextUtils.isEmpty(prefs.getString(PREF_DEVICE_TOKEN, ""))) {
            return;
        }
        JobScheduler scheduler = (JobScheduler) context.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        if (scheduler == null) {
            return;
        }
        ComponentName serviceName = new ComponentName(context, WellbeingSyncJobService.class);
        JobInfo jobInfo = new JobInfo.Builder(AUTO_SYNC_JOB_ID, serviceName)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true)
                .setPeriodic(AUTO_SYNC_INTERVAL_MS)
                .build();
        int result = scheduler.schedule(jobInfo);
        if (result == JobScheduler.RESULT_FAILURE) {
            Log.w(TAG, "Failed to schedule auto sync job");
        }
    }

    public static SyncOutcome performSync(Context context, String serverUrlOverride) throws Exception {
        SharedPreferences prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        String token = prefs.getString(PREF_DEVICE_TOKEN, "");
        if (TextUtils.isEmpty(token)) {
            return SyncOutcome.noOp("Pair the device first");
        }
        if (!hasUsageAccess(context)) {
            return SyncOutcome.noOp("Grant usage access first");
        }

        String serverUrl = normalizeServerUrl(
                TextUtils.isEmpty(serverUrlOverride)
                        ? prefs.getString(PREF_SERVER_URL, DEFAULT_SERVER_URL)
                        : serverUrlOverride
        );

        long endMs = System.currentTimeMillis();
        long startMs = prefs.getLong(PREF_LAST_SYNC_MS, endMs - LOOKBACK_MS);
        if (startMs > endMs) {
            startMs = endMs - LOOKBACK_MS;
        }

        List<UsageEvent> events = collectUsageEvents(context, startMs, endMs);
        String payload = UsageEventMapper.toWellbeingPayload(events);
        if (events.isEmpty()) {
            prefs.edit().putLong(PREF_LAST_SYNC_MS, endMs).apply();
            return SyncOutcome.noOp("No new events");
        }

        HttpResponse response = postJson(
                serverUrl + "/api/wellbeing/events",
                payload,
                token
        );
        if (response.code == HttpURLConnection.HTTP_ACCEPTED) {
            prefs.edit().putLong(PREF_LAST_SYNC_MS, endMs).apply();
            return SyncOutcome.ok("Synced " + events.size() + " events");
        }
        if (response.code == HttpURLConnection.HTTP_UNAUTHORIZED) {
            return SyncOutcome.noOp("Device token revoked. Re-pair in Settings.");
        }
        return SyncOutcome.noOp("Sync failed: HTTP " + response.code);
    }

    private static List<UsageEvent> collectUsageEvents(Context context, long startMs, long endMs) {
        ArrayList<UsageEvent> events = new ArrayList<UsageEvent>();
        UsageStatsManager manager = (UsageStatsManager) context.getSystemService(Context.USAGE_STATS_SERVICE);
        if (manager == null) {
            return events;
        }

        UsageEvents usageEvents = manager.queryEvents(startMs, endMs);
        UsageEvents.Event event = new UsageEvents.Event();
        while (usageEvents.hasNextEvent()) {
            usageEvents.getNextEvent(event);
            int eventType = event.getEventType();
            if (eventType != UsageEvents.Event.MOVE_TO_FOREGROUND
                    && eventType != UsageEvents.Event.MOVE_TO_BACKGROUND) {
                continue;
            }
            String packageName = event.getPackageName();
            if (UsageEventMapper.isSystemPackage(packageName)) {
                continue;
            }
            int mappedType = eventType == UsageEvents.Event.MOVE_TO_FOREGROUND
                    ? UsageEvent.TYPE_FOREGROUND
                    : UsageEvent.TYPE_BACKGROUND;
            events.add(new UsageEvent(packageName, mappedType, event.getTimeStamp()));
        }
        return events;
    }

    public static boolean hasUsageAccess(Context context) {
        AppOpsManager appOps = (AppOpsManager) context.getSystemService(Context.APP_OPS_SERVICE);
        if (appOps == null) {
            return false;
        }
        int mode = appOps.checkOpNoThrow(
                AppOpsManager.OPSTR_GET_USAGE_STATS,
                android.os.Process.myUid(),
                context.getPackageName()
        );
        return mode == AppOpsManager.MODE_ALLOWED;
    }

    static HttpResponse postJson(String targetUrl, String json, String bearerToken) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(targetUrl).openConnection();
        connection.setConnectTimeout(30000);
        connection.setReadTimeout(30000);
        connection.setRequestMethod("POST");
        connection.setDoOutput(true);
        connection.setRequestProperty("Content-Type", "application/json; charset=utf-8");
        if (!TextUtils.isEmpty(bearerToken)) {
            connection.setRequestProperty("Authorization", "Bearer " + bearerToken);
        }

        BufferedWriter writer = new BufferedWriter(
                new OutputStreamWriter(connection.getOutputStream(), StandardCharsets.UTF_8)
        );
        try {
            writer.write(json);
            writer.flush();
        } finally {
            writer.close();
        }

        int code = connection.getResponseCode();
        String body = readBody(code >= 400 ? connection.getErrorStream() : connection.getInputStream());
        connection.disconnect();
        return new HttpResponse(code, body);
    }

    private static String readBody(InputStream stream) throws IOException {
        if (stream == null) {
            return "";
        }
        BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8));
        try {
            StringBuilder out = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                out.append(line);
            }
            return out.toString();
        } finally {
            reader.close();
        }
    }

    static String normalizeServerUrl(String raw) {
        String value = raw == null ? "" : raw.trim();
        while (value.endsWith("/")) {
            value = value.substring(0, value.length() - 1);
        }
        return value.isEmpty() ? DEFAULT_SERVER_URL : value;
    }

    static final class HttpResponse {
        final int code;
        final String body;

        HttpResponse(int code, String body) {
            this.code = code;
            this.body = body;
        }
    }

    public static final class SyncOutcome {
        public final boolean synced;
        public final String message;

        private SyncOutcome(boolean synced, String message) {
            this.synced = synced;
            this.message = message;
        }

        static SyncOutcome ok(String message) {
            return new SyncOutcome(true, message);
        }

        static SyncOutcome noOp(String message) {
            return new SyncOutcome(false, message);
        }
    }

    public static final class UsageEventMapper {
        public static String toWellbeingPayload(List<UsageEvent> events) {
            StringBuilder out = new StringBuilder();
            out.append("{\"platform\":\"android\",\"events\":[");
            boolean first = true;
            for (UsageEvent event : events) {
                if (isSystemPackage(event.packageName)) {
                    continue;
                }
                if (!first) {
                    out.append(',');
                }
                first = false;
                out.append('{');
                out.append("\"event_type\":\"").append(mapEventType(event.eventType)).append("\",");
                out.append("\"app_package\":\"").append(escapeJson(event.packageName)).append("\",");
                out.append("\"occurred_at\":\"").append(formatIsoUtc(event.timestampMs)).append("\"");
                out.append('}');
            }
            out.append("]}");
            return out.toString();
        }

        static boolean isSystemPackage(String packageName) {
            if (packageName == null) {
                return true;
            }
            return "android".equals(packageName)
                    || packageName.startsWith("android.")
                    || packageName.startsWith("com.android.")
                    || packageName.equals("com.android.systemui")
                    || packageName.equals("com.google.android.apps.nexuslauncher")
                    || packageName.startsWith("com.google.android.launcher")
                    || packageName.startsWith("com.sec.android.app.launcher")
                    || packageName.startsWith("com.miui.home")
                    || packageName.startsWith("com.google.android.googlequicksearchbox");
        }

        private static String mapEventType(int eventType) {
            if (eventType == UsageEvent.TYPE_BACKGROUND) {
                return "app_blurred";
            }
            return "app_focused";
        }

        private static String formatIsoUtc(long timestampMs) {
            SimpleDateFormat format = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US);
            format.setTimeZone(TimeZone.getTimeZone("UTC"));
            return format.format(new Date(timestampMs));
        }

        private static String escapeJson(String value) {
            StringBuilder out = new StringBuilder();
            for (int i = 0; i < value.length(); i++) {
                char ch = value.charAt(i);
                switch (ch) {
                    case '\\':
                        out.append("\\\\");
                        break;
                    case '"':
                        out.append("\\\"");
                        break;
                    case '\b':
                        out.append("\\b");
                        break;
                    case '\f':
                        out.append("\\f");
                        break;
                    case '\n':
                        out.append("\\n");
                        break;
                    case '\r':
                        out.append("\\r");
                        break;
                    case '\t':
                        out.append("\\t");
                        break;
                    default:
                        if (ch < 0x20) {
                            out.append(String.format(Locale.US, "\\u%04x", (int) ch));
                        } else {
                            out.append(ch);
                        }
                        break;
                }
            }
            return out.toString();
        }
    }
}
