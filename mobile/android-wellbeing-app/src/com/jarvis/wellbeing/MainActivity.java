package com.jarvis.wellbeing;

import android.app.Activity;
import android.app.AppOpsManager;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.provider.Settings;
import android.text.InputType;
import android.text.TextUtils;
import android.text.method.ScrollingMovementMethod;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.app.usage.UsageEvents;
import android.app.usage.UsageStatsManager;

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

public final class MainActivity extends Activity {
    private static final String PREFS_NAME = "jarvis_wellbeing";
    private static final String PREF_SERVER_URL = "server_url";
    private static final String PREF_DEVICE_TOKEN = "device_token";
    private static final String PREF_LAST_SYNC_MS = "last_sync_ms";
    private static final long LOOKBACK_MS = 60L * 60L * 1000L;
    private static final String DEFAULT_SERVER_URL = "https://jarvis-assist.help";

    private SharedPreferences prefs;
    private EditText serverUrlInput;
    private EditText pairingCodeInput;
    private TextView statusView;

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

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);

        ScrollView scrollView = new ScrollView(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(16);
        root.setPadding(pad, pad, pad, pad);

        serverUrlInput = new EditText(this);
        serverUrlInput.setHint("Server URL");
        serverUrlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        serverUrlInput.setText(prefs.getString(PREF_SERVER_URL, DEFAULT_SERVER_URL));

        pairingCodeInput = new EditText(this);
        pairingCodeInput.setHint("Pairing code");
        pairingCodeInput.setInputType(InputType.TYPE_CLASS_TEXT);

        Button pairButton = new Button(this);
        pairButton.setText("Pair");
        pairButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                pairDevice();
            }
        });

        Button usageAccessButton = new Button(this);
        usageAccessButton.setText("Usage Access");
        usageAccessButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS));
            }
        });

        Button syncButton = new Button(this);
        syncButton.setText("Sync Now");
        syncButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                syncNow();
            }
        });

        statusView = new TextView(this);
        statusView.setMovementMethod(new ScrollingMovementMethod());
        statusView.setText(hasUsageAccess() ? "Ready" : "Grant usage access and pair the device");

        addFullWidth(root, serverUrlInput);
        addFullWidth(root, pairingCodeInput);
        addFullWidth(root, pairButton);
        addFullWidth(root, usageAccessButton);
        addFullWidth(root, syncButton);
        addFullWidth(root, statusView);

        scrollView.addView(root);
        setContentView(scrollView);
    }

    private void pairDevice() {
        final String serverUrl = normalizeServerUrl(serverUrlInput.getText().toString());
        final String code = pairingCodeInput.getText().toString().trim();
        if (TextUtils.isEmpty(code)) {
            setStatus("Enter a pairing code");
            return;
        }

        prefs.edit().putString(PREF_SERVER_URL, serverUrl).apply();
        setStatus("Pairing...");

        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    JSONObject body = new JSONObject();
                    body.put("code", code);
                    body.put("device_name", "Jarvis Android");
                    HttpResponse response = postJson(
                            serverUrl + "/api/wellbeing/exchange",
                            body.toString(),
                            null
                    );
                    if (response.code != HttpURLConnection.HTTP_OK) {
                        throw new IOException("HTTP " + response.code + ": " + response.body);
                    }
                    JSONObject payload = new JSONObject(response.body);
                    prefs.edit()
                            .putString(PREF_DEVICE_TOKEN, payload.getString("token"))
                            .putString(PREF_SERVER_URL, serverUrl)
                            .apply();
                    setStatus("Paired");
                } catch (Exception e) {
                    setStatus("Pairing failed: " + e.getMessage());
                }
            }
        }).start();
    }

    private void syncNow() {
        final String serverUrl = normalizeServerUrl(serverUrlInput.getText().toString());
        final String token = prefs.getString(PREF_DEVICE_TOKEN, "");
        if (TextUtils.isEmpty(token)) {
            setStatus("Pair the device first");
            return;
        }
        if (!hasUsageAccess()) {
            setStatus("Grant usage access first");
            return;
        }

        prefs.edit().putString(PREF_SERVER_URL, serverUrl).apply();
        setStatus("Syncing...");

        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    long endMs = System.currentTimeMillis();
                    long startMs = prefs.getLong(PREF_LAST_SYNC_MS, endMs - LOOKBACK_MS);
                    if (startMs > endMs) {
                        startMs = endMs - LOOKBACK_MS;
                    }
                    List<UsageEvent> events = collectUsageEvents(startMs, endMs);
                    String payload = UsageEventMapper.toWellbeingPayload(events);
                    if (events.isEmpty()) {
                        prefs.edit().putLong(PREF_LAST_SYNC_MS, endMs).apply();
                        setStatus("No new events");
                        return;
                    }

                    HttpResponse response = postJson(
                            serverUrl + "/api/wellbeing/events",
                            payload,
                            token
                    );
                    if (response.code == HttpURLConnection.HTTP_ACCEPTED) {
                        prefs.edit().putLong(PREF_LAST_SYNC_MS, endMs).apply();
                        setStatus("Synced " + events.size() + " events");
                    } else if (response.code == HttpURLConnection.HTTP_UNAUTHORIZED) {
                        setStatus("Device token revoked. Re-pair in Settings.");
                    } else {
                        setStatus("Sync failed: HTTP " + response.code);
                    }
                } catch (Exception e) {
                    setStatus("Sync failed: " + e.getMessage());
                }
            }
        }).start();
    }

    private List<UsageEvent> collectUsageEvents(long startMs, long endMs) {
        ArrayList<UsageEvent> events = new ArrayList<UsageEvent>();
        UsageStatsManager manager = (UsageStatsManager) getSystemService(Context.USAGE_STATS_SERVICE);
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

    private boolean hasUsageAccess() {
        AppOpsManager appOps = (AppOpsManager) getSystemService(Context.APP_OPS_SERVICE);
        if (appOps == null) {
            return false;
        }
        int mode = appOps.checkOpNoThrow(
                AppOpsManager.OPSTR_GET_USAGE_STATS,
                android.os.Process.myUid(),
                getPackageName()
        );
        return mode == AppOpsManager.MODE_ALLOWED;
    }

    private HttpResponse postJson(String targetUrl, String json, String bearerToken) throws IOException {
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

    private void setStatus(final String text) {
        runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (statusView != null) {
                    statusView.setText(text);
                }
            }
        });
    }

    private static String normalizeServerUrl(String raw) {
        String value = raw == null ? "" : raw.trim();
        while (value.endsWith("/")) {
            value = value.substring(0, value.length() - 1);
        }
        return value.isEmpty() ? DEFAULT_SERVER_URL : value;
    }

    private int dp(int value) {
        return (int) (value * getResources().getDisplayMetrics().density);
    }

    private static void addFullWidth(LinearLayout root, View view) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
        );
        params.topMargin = 16;
        root.addView(view, params);
    }

    private static final class HttpResponse {
        final int code;
        final String body;

        HttpResponse(int code, String body) {
            this.code = code;
            this.body = body;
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
