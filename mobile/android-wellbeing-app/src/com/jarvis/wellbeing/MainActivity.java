package com.jarvis.wellbeing;

import android.app.job.JobInfo;
import android.app.job.JobScheduler;
import android.app.Activity;
import android.app.AppOpsManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.util.Log;
import android.os.Bundle;
import android.os.Build;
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

import com.google.firebase.FirebaseApp;
import com.google.firebase.appdistribution.FirebaseAppDistribution;

import org.json.JSONArray;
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
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.TimeZone;

public final class MainActivity extends Activity {
    private static final String TAG = "JarvisWellbeing";
    private static final String PREFS_NAME = "jarvis_wellbeing";
    private static final String PREF_SERVER_URL = "server_url";
    private static final String PREF_DEVICE_TOKEN = "device_token";
    private static final String PREF_LAST_SYNC_MS = "last_sync_ms";
    private static final long LOOKBACK_MS = 60L * 60L * 1000L;
    private static final long AUTO_SYNC_INTERVAL_MS = 15L * 60L * 1000L;
    private static final int AUTO_SYNC_JOB_ID = 15015;
    private static final int HEALTH_CONNECT_PERMISSION_REQUEST = 915;
    private static final String DEFAULT_SERVER_URL = "https://jarvis-assist.help";
    private static final int COLOR_PAGE = 0xfffaf7f2;
    private static final int COLOR_CARD = 0xffffffff;
    private static final int COLOR_CHIP = 0xfff0ebe2;
    private static final int COLOR_BORDER = 0xffe4ddd1;
    private static final int COLOR_INK = 0xff2d2a26;
    private static final int COLOR_MUTED = 0xff6b655c;
    private static final int COLOR_GOLD = 0xffc89b63;

    private SharedPreferences prefs;
    private EditText serverUrlInput;
    private EditText pairingCodeInput;
    private LinearLayout pairControls;
    private Button pairButton;
    private Button syncButton;
    private TextView pairStateView;
    private TextView statusView;
    private TextView pendingEventsView;
    private TextView healthConnectStateView;
    private Button healthConnectButton;
    private Button healthSyncButton;
    private Button healthDisconnectButton;
    private Button healthBackgroundButton;
    private boolean healthConnectPermissionsGranted;
    private boolean healthConnectBackgroundGranted;
    private LinearLayout todaySlots;
    private LinearLayout checkinView;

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
        scheduleAutoSyncIfReady(this, prefs);

        ScrollView scrollView = new ScrollView(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(COLOR_PAGE);
        int pad = dp(20);
        root.setPadding(pad, pad, pad, pad);

        TextView brand = new TextView(this);
        brand.setText("JARVIS ASSIST");
        brand.setTextColor(COLOR_MUTED);
        brand.setTextSize(10f);
        brand.setTypeface(Typeface.DEFAULT, Typeface.BOLD);

        TextView pageTitle = new TextView(this);
        pageTitle.setText("Today");
        pageTitle.setTextColor(COLOR_INK);
        pageTitle.setTextSize(30f);
        pageTitle.setTypeface(Typeface.SERIF, Typeface.NORMAL);

        serverUrlInput = new EditText(this);
        serverUrlInput.setHint("Server URL");
        serverUrlInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        serverUrlInput.setText(prefs.getString(PREF_SERVER_URL, DEFAULT_SERVER_URL));
        styleInput(serverUrlInput);

        syncButton = new Button(this);
        syncButton.setText("Sync Now");
        stylePrimaryButton(syncButton);
        syncButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                syncNow();
            }
        });

        pendingEventsView = new TextView(this);
        pendingEventsView.setTextSize(12f);
        pendingEventsView.setAlpha(0.8f);
        pendingEventsView.setVisibility(View.GONE);

        pairControls = new LinearLayout(this);
        pairControls.setOrientation(LinearLayout.VERTICAL);

        pairingCodeInput = new EditText(this);
        pairingCodeInput.setHint("Pairing code");
        pairingCodeInput.setInputType(InputType.TYPE_CLASS_TEXT);
        styleInput(pairingCodeInput);
        addFullWidth(pairControls, pairingCodeInput);

        pairButton = new Button(this);
        pairButton.setText("Pair");
        stylePrimaryButton(pairButton);
        pairButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                pairDevice();
            }
        });
        addFullWidth(pairControls, pairButton);

        Button usageAccessButton = new Button(this);
        usageAccessButton.setText("Usage Access");
        styleQuietButton(usageAccessButton);
        usageAccessButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                startActivity(new Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS));
            }
        });

        pairStateView = new TextView(this);
        pairStateView.setMovementMethod(new ScrollingMovementMethod());
        pairStateView.setTextSize(14f);
        pairStateView.setText(buildStateSummary(hasStoredToken(), hasUsageAccess(this)));
        pairStateView.setTextColor(COLOR_MUTED);

        healthConnectStateView = new TextView(this);
        healthConnectStateView.setTextSize(13f);
        healthConnectStateView.setTextColor(COLOR_MUTED);
        healthConnectButton = new Button(this);
        healthConnectButton.setText("Connect Health Connect");
        stylePrimaryButton(healthConnectButton);
        healthConnectButton.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { connectHealthConnect(); }
        });
        healthSyncButton = new Button(this);
        healthSyncButton.setText("Sync Health Connect");
        styleQuietButton(healthSyncButton);
        healthSyncButton.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { syncHealthConnect(); }
        });
        healthDisconnectButton = new Button(this);
        healthDisconnectButton.setText("Disconnect Health Connect");
        styleQuietButton(healthDisconnectButton);
        healthDisconnectButton.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) {
                prefs.edit().putBoolean(HealthConnectApi.PREF_DISCONNECTED, true).apply();
                refreshHealthConnectState();
                setStatus("Health Connect disconnected. Imported history remains in Jarvis.");
            }
        });
        healthBackgroundButton = new Button(this);
        healthBackgroundButton.setText("Allow background access");
        stylePrimaryButton(healthBackgroundButton);
        healthBackgroundButton.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { requestHealthConnectBackgroundAccess(); }
        });

        statusView = new TextView(this);
        statusView.setMovementMethod(new ScrollingMovementMethod());
        statusView.setText("Ready");
        statusView.setTextColor(COLOR_MUTED);
        statusView.setTextSize(12f);

        TextView todayTitle = new TextView(this);
        todayTitle.setText("YOUR SCHEDULE");
        todayTitle.setTextColor(COLOR_MUTED);
        todayTitle.setTextSize(10f);
        todayTitle.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        todaySlots = new LinearLayout(this);
        todaySlots.setOrientation(LinearLayout.VERTICAL);
        checkinView = new LinearLayout(this);
        checkinView.setOrientation(LinearLayout.VERTICAL);

        addFullWidth(root, brand);
        addFullWidth(root, pageTitle);
        LinearLayout connectionCard = cardLayout();
        addFullWidth(connectionCard, serverUrlInput);
        addFullWidth(connectionCard, syncButton);
        addFullWidth(connectionCard, pendingEventsView);
        addFullWidth(connectionCard, usageAccessButton);
        addFullWidth(connectionCard, pairControls);
        addFullWidth(connectionCard, pairStateView);
        addFullWidth(root, connectionCard);
        LinearLayout healthConnectCard = cardLayout();
        TextView healthConnectTitle = new TextView(this);
        healthConnectTitle.setText("HEALTH CONNECT");
        healthConnectTitle.setTextColor(COLOR_MUTED);
        healthConnectTitle.setTextSize(10f);
        healthConnectTitle.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        addFullWidth(healthConnectCard, healthConnectTitle);
        addFullWidth(healthConnectCard, healthConnectStateView);
        addFullWidth(healthConnectCard, healthBackgroundButton);
        addFullWidth(healthConnectCard, healthConnectButton);
        addFullWidth(healthConnectCard, healthSyncButton);
        addFullWidth(healthConnectCard, healthDisconnectButton);
        addFullWidth(root, healthConnectCard);
        addFullWidth(root, todayTitle);
        addFullWidth(root, todaySlots);
        addFullWidth(root, checkinView);
        addFullWidth(root, statusView);

        scrollView.addView(root);
        setContentView(scrollView);
        refreshUiState();
        refreshHealthConnectPermissionState(false);
        refreshPendingEvents();
        handleNotificationIntent(getIntent());
        checkForAppUpdate();
    }

    private void checkForAppUpdate() {
        try {
            FirebaseApp.initializeApp(this);
            FirebaseAppDistribution.getInstance()
                    .updateIfNewReleaseAvailable()
                    .addOnFailureListener(e -> Log.w(TAG, "App update check failed", e));
        } catch (Throwable t) {
            Log.w(TAG, "App update check unavailable", t);
        }
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshUiState();
        refreshHealthConnectPermissionState(false);
        refreshPendingEvents();
        refreshToday();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == HEALTH_CONNECT_PERMISSION_REQUEST) {
            refreshHealthConnectPermissionState(true);
        }
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleNotificationIntent(intent);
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
                    scheduleAutoSyncIfReady(MainActivity.this, prefs);
                    maybeRegisterFcmToken(serverUrl, payload.getString("token"));
                    runOnUiThread(new Runnable() {
                        @Override public void run() {
                            refreshUiState();
                            connectHealthConnect();
                            refreshPendingEvents();
                            setStatus("Paired");
                        }
                    });
                } catch (Exception e) {
                    setStatus("Pairing failed: " + e.getMessage());
                }
            }
        }).start();
    }

    private void syncNow() {
        final String serverUrl = normalizeServerUrl(serverUrlInput.getText().toString());
        prefs.edit().putString(PREF_SERVER_URL, serverUrl).apply();
        setStatus("Syncing...");

        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    SyncOutcome outcome = performSync(MainActivity.this, serverUrl);
                    runOnUiThread(new Runnable() {
                        @Override public void run() {
                            refreshUiState();
                            refreshPendingEvents();
                            setStatus(outcome.message);
                        }
                    });
                } catch (Exception e) {
                    setStatus("Sync failed: " + e.getMessage());
                }
            }
        }).start();
    }

    private void refreshUiState() {
        boolean paired = hasStoredToken();
        boolean usageAccess = hasUsageAccess(this);
        pairControls.setVisibility(paired ? View.GONE : View.VISIBLE);
        syncButton.setVisibility(paired ? View.VISIBLE : View.GONE);
        syncButton.setEnabled(paired);
        syncButton.setAlpha(paired ? 1f : 0.55f);
        pairStateView.setText(buildStateSummary(paired, usageAccess));
        refreshHealthConnectState();
        if (!paired || !usageAccess) {
            pendingEventsView.setVisibility(View.GONE);
            pendingEventsView.setText("");
        }
        refreshToday();
    }

    private void connectHealthConnect() {
        if (!hasStoredToken()) return;
        if (!HealthConnectApi.isAvailable(this)) {
            setStatus("Health Connect is unavailable on this device.");
            return;
        }
        prefs.edit().putBoolean(HealthConnectApi.PREF_DISCONNECTED, false).apply();
        if (healthConnectPermissionsGranted) {
            refreshHealthConnectState();
            syncHealthConnect();
            return;
        }
        requestHealthConnectPermissions();
    }

    private void requestHealthConnectPermissions() {
        if (Build.VERSION.SDK_INT >= 34) {
            Set<String> permissions = HealthConnectApi.permissions(this);
            requestPermissions(permissions.toArray(new String[0]), HEALTH_CONNECT_PERMISSION_REQUEST);
        } else {
            startActivityForResult(HealthConnectApi.permissionIntent(this), HEALTH_CONNECT_PERMISSION_REQUEST);
        }
    }

    private void requestHealthConnectBackgroundAccess() {
        if (!hasStoredToken() || !HealthConnectApi.isAvailable(this)) return;
        requestHealthConnectPermissions();
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode == HEALTH_CONNECT_PERMISSION_REQUEST) {
            refreshHealthConnectPermissionState(true);
        }
    }

    private void refreshHealthConnectPermissionState(final boolean syncWhenGranted) {
        if (!hasStoredToken() || !HealthConnectApi.isAvailable(this)) return;
        new Thread(new Runnable() {
            @Override public void run() {
                final boolean granted = HealthConnectApi.hasReadPermissions(MainActivity.this);
                final boolean backgroundGranted = HealthConnectApi.canReadInBackground(MainActivity.this);
                runOnUiThread(new Runnable() {
                    @Override public void run() {
                        healthConnectPermissionsGranted = granted;
                        healthConnectBackgroundGranted = backgroundGranted;
                        refreshHealthConnectState();
                        if (granted && syncWhenGranted) syncHealthConnect();
                    }
                });
            }
        }).start();
    }

    private void syncHealthConnect() {
        if (!hasStoredToken()) return;
        final String serverUrl = normalizeServerUrl(serverUrlInput.getText().toString());
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    final HealthConnectApi.Result outcome = HealthConnectApi.sync(
                            MainActivity.this, serverUrl, prefs.getString(PREF_DEVICE_TOKEN, "")
                    );
                    runOnUiThread(new Runnable() {
                        @Override public void run() { refreshHealthConnectState(); setStatus(outcome.message); }
                    });
                } catch (Exception e) {
                    setStatus("Health Connect sync will retry: " + e.getMessage());
                }
            }
        }).start();
    }

    private void refreshHealthConnectState() {
        if (healthConnectStateView == null) return;
        boolean paired = hasStoredToken();
        boolean available = HealthConnectApi.isAvailable(this);
        boolean disconnected = prefs.getBoolean(HealthConnectApi.PREF_DISCONNECTED, false);
        boolean backgroundFeature = HealthConnectApi.backgroundFeatureAvailable(this);
        String cursor = prefs.getString(HealthConnectApi.PREF_CURSOR, "");
        String state = !paired ? "Pair Jarvis first."
                : !available ? "Health Connect unavailable."
                : disconnected ? "Disconnected. Future uploads are stopped."
                : !healthConnectPermissionsGranted ? "Grant Health Connect permissions to sync."
                : "Periods · Steps · Workouts · Active calories" + (TextUtils.isEmpty(cursor) ? "\nNot synced yet." : "\nLast synced: " + cursor);
        String backgroundSummary = HealthConnectSync.backgroundAccessSummary(
                healthConnectPermissionsGranted, backgroundFeature, healthConnectBackgroundGranted);
        if (!TextUtils.isEmpty(backgroundSummary)) {
            state = state + "\n" + backgroundSummary;
        }
        healthConnectStateView.setText(state);
        healthConnectButton.setText(disconnected ? "Reconnect Health Connect" : "Connect Health Connect");
        healthConnectButton.setVisibility(paired && available && (disconnected || !healthConnectPermissionsGranted) ? View.VISIBLE : View.GONE);
        healthBackgroundButton.setVisibility(paired && available && backgroundFeature && !disconnected
                && healthConnectPermissionsGranted && !healthConnectBackgroundGranted ? View.VISIBLE : View.GONE);
        healthSyncButton.setVisibility(paired && available && !disconnected && healthConnectPermissionsGranted ? View.VISIBLE : View.GONE);
        healthDisconnectButton.setVisibility(paired && available && !disconnected && healthConnectPermissionsGranted ? View.VISIBLE : View.GONE);
    }

    private void handleNotificationIntent(Intent intent) {
        String slotId = intent == null ? null : intent.getStringExtra(TodayActionReceiver.EXTRA_SLOT_ID);
        String type = intent == null ? null : intent.getStringExtra("notification_type");
        if (slotId != null && "FOCUS_CHECKIN".equals(type)) {
            showFocusCheckin(slotId);
        }
    }

    private void refreshToday() {
        if (todaySlots == null || !hasStoredToken()) return;
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    final List<TodaySchedule.Slot> slots = parseTodaySlots(TodayApi.getToday(prefs));
                    runOnUiThread(new Runnable() {
                        @Override public void run() { renderToday(slots); }
                    });
                } catch (Exception e) {
                    runOnUiThread(new Runnable() {
                        @Override public void run() { todaySlots.removeAllViews(); }
                    });
                }
            }
        }).start();
    }

    private List<TodaySchedule.Slot> parseTodaySlots(String body) throws Exception {
        Object parsed = body.trim().startsWith("[") ? new JSONArray(body) : new JSONObject(body).optJSONArray("slots");
        JSONArray array = parsed instanceof JSONArray ? (JSONArray) parsed : new JSONArray();
        List<TodaySchedule.Slot> slots = new ArrayList<TodaySchedule.Slot>();
        for (int i = 0; i < array.length(); i++) {
            JSONObject slot = array.getJSONObject(i);
            slots.add(new TodaySchedule.Slot(slot.optString("id"), slot.optString("starts_at"), slot.optString("ends_at"), slot.optString("title"), slot.optString("block_type"), slot.optString("status", "planned")));
        }
        SimpleDateFormat now = new SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.US);
        now.setTimeZone(TimeZone.getTimeZone("UTC"));
        return TodaySchedule.visibleSlots(slots, now.format(new Date()));
    }

    private void renderToday(List<TodaySchedule.Slot> slots) {
        todaySlots.removeAllViews();
        if (slots.isEmpty()) {
            TextView empty = new TextView(this);
            empty.setText("No slots today.");
            empty.setTextColor(COLOR_MUTED);
            empty.setPadding(dp(14), dp(14), dp(14), dp(14));
            empty.setBackground(cardBackground());
            todaySlots.addView(empty);
            return;
        }
        for (final TodaySchedule.Slot slot : slots) {
            LinearLayout card = cardLayout();
            TextView line = new TextView(this);
            line.setText(formatSlotTime(slot.startsAt) + "  " + slot.title);
            line.setTextColor(COLOR_INK);
            line.setTextSize(15f);
            line.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
            card.addView(line);
            TextView meta = new TextView(this);
            meta.setText(slot.type);
            meta.setTextColor(COLOR_MUTED);
            meta.setTextSize(12f);
            card.addView(meta);
            if (slot.actionable) {
                LinearLayout actions = new LinearLayout(this);
                Button snooze = new Button(this);
                snooze.setText("Snooze");
                styleQuietButton(snooze);
                snooze.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { mutateSlot(slot.id, true); } });
                Button cancel = new Button(this);
                cancel.setText("Cancel");
                styleQuietButton(cancel);
                cancel.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { mutateSlot(slot.id, false); } });
                actions.addView(snooze);
                actions.addView(cancel);
                card.addView(actions);
            }
            addFullWidth(todaySlots, card);
        }
    }

    private String formatSlotTime(String value) {
        try {
            return TodaySchedule.formatLocalTime(value, ZoneId.systemDefault());
        } catch (Exception ignored) {
            return value;
        }
    }

    private void mutateSlot(final String slotId, final boolean snooze) {
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    if (snooze) TodayApi.snooze(prefs, slotId); else TodayApi.cancel(prefs, slotId);
                    refreshToday();
                } catch (Exception e) { setStatus("Today update failed: " + e.getMessage()); }
            }
        }).start();
    }

    private void showFocusCheckin(final String slotId) {
        if (checkinView == null) return;
        checkinView.removeAllViews();
        checkinView.setPadding(dp(16), dp(16), dp(16), dp(16));
        checkinView.setBackground(cardBackground());
        final int[] focus = new int[] {0};
        final int[] work = new int[] {0};
        TextView title = new TextView(this);
        title.setText("Focus check-in");
        title.setTextColor(COLOR_INK);
        title.setTextSize(22f);
        title.setTypeface(Typeface.SERIF, Typeface.NORMAL);
        checkinView.addView(title);
        checkinView.addView(ratingRow("Focus quality", focus));
        checkinView.addView(ratingRow("Work done", work));
        final EditText note = new EditText(this);
        note.setHint("A note, if useful");
        note.setMinHeight(dp(76));
        styleInput(note);
        checkinView.addView(note);
        LinearLayout controls = new LinearLayout(this);
        Button save = new Button(this);
        save.setText("Save check-in");
        stylePrimaryButton(save);
        save.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { saveFeedback(slotId, focus[0], work[0], note.getText().toString(), save); } });
        Button close = new Button(this);
        close.setText("Close");
        styleQuietButton(close);
        close.setOnClickListener(new View.OnClickListener() { @Override public void onClick(View v) { checkinView.removeAllViews(); } });
        controls.addView(save);
        controls.addView(close);
        checkinView.addView(controls);
    }

    private LinearLayout ratingRow(String label, final int[] selected) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.VERTICAL);
        TextView title = new TextView(this);
        title.setText(label);
        title.setTextColor(COLOR_INK);
        title.setTextSize(12f);
        title.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        row.addView(title);
        LinearLayout choices = new LinearLayout(this);
        final Button[] buttons = new Button[ratingColumns()];
        for (int i = 1; i <= ratingColumns(); i++) {
            final int rating = i;
            Button button = new Button(this);
            button.setText(String.valueOf(i));
            buttons[i - 1] = button;
            styleRatingButton(button, false);
            button.setOnClickListener(new View.OnClickListener() {
                @Override public void onClick(View v) {
                    selected[0] = rating;
                    for (int index = 0; index < buttons.length; index++) {
                        styleRatingButton(buttons[index], index + 1 == rating);
                    }
                }
            });
            choices.addView(button, new LinearLayout.LayoutParams(0, dp(ratingButtonMinHeightDp()), 1f));
        }
        row.addView(choices);
        return row;
    }

    private void saveFeedback(final String slotId, int focus, int work, String note, final Button saveButton) {
        final String payload;
        try {
            JSONObject body = new JSONObject();
            if (focus > 0) body.put("focus_rating", focus);
            if (work > 0) body.put("work_rating", work);
            if (!TextUtils.isEmpty(note.trim())) body.put("note", note.trim());
            payload = body.toString();
        } catch (Exception e) { return; }
        saveButton.setEnabled(false);
        setStatus("Saving check-in…");
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    TodayApi.feedback(prefs, slotId, payload);
                    runOnUiThread(new Runnable() { @Override public void run() { checkinView.removeAllViews(); setStatus("Check-in saved."); } });
                } catch (TodayApi.HttpStatusException e) {
                    final String message = feedbackResultMessage(e.statusCode);
                    runOnUiThread(new Runnable() {
                        @Override public void run() {
                            if (message != null) checkinView.removeAllViews(); else saveButton.setEnabled(true);
                            setStatus(message != null ? message : "Feedback failed. Try again.");
                        }
                    });
                } catch (Exception e) {
                    runOnUiThread(new Runnable() { @Override public void run() { saveButton.setEnabled(true); setStatus("Feedback failed. Try again."); } });
                }
            }
        }).start();
    }

    private void refreshPendingEvents() {
        if (!hasStoredToken() || !hasUsageAccess(this)) {
            pendingEventsView.setVisibility(View.GONE);
            pendingEventsView.setText("");
            return;
        }
        new Thread(new Runnable() {
            @Override
            public void run() {
                long endMs = System.currentTimeMillis();
                long startMs = prefs.getLong(PREF_LAST_SYNC_MS, endMs - LOOKBACK_MS);
                if (startMs > endMs) {
                    startMs = endMs - LOOKBACK_MS;
                }
                final int pendingCount = collectUsageEvents(MainActivity.this, startMs, endMs).size();
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        if (pendingCount > 0) {
                            pendingEventsView.setText("New events waiting: " + pendingCount);
                            pendingEventsView.setVisibility(View.VISIBLE);
                        } else {
                            pendingEventsView.setText("");
                            pendingEventsView.setVisibility(View.GONE);
                        }
                    }
                });
            }
        }).start();
    }

    public static String buildStateSummary(boolean paired, boolean usageAccess) {
        if (!paired) {
            return "Not paired yet. Enter a pairing code.";
        }
        if (!usageAccess) {
            return "Paired. Grant usage access to sync events.";
        }
        return "Paired. Sync is ready.";
    }

    public static String feedbackResultMessage(int statusCode) {
        return statusCode == HttpURLConnection.HTTP_CONFLICT ? "Already saved" : null;
    }

    public static int ratingColumns() {
        return 5;
    }

    public static int ratingButtonMinHeightDp() {
        return 44;
    }

    private boolean hasStoredToken() {
        return !TextUtils.isEmpty(prefs.getString(PREF_DEVICE_TOKEN, ""));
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

    private static boolean hasUsageAccess(Context context) {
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

    private void maybeRegisterFcmToken(final String serverUrl, final String bearerToken) {
        try {
            Class<?> messagingClass = Class.forName("com.google.firebase.messaging.FirebaseMessaging");
            Object messaging = messagingClass.getMethod("getInstance").invoke(null);
            Object task = messagingClass.getMethod("getToken").invoke(messaging);
            Class<?> taskClass = Class.forName("com.google.android.gms.tasks.Task");
            Class<?> listenerClass = Class.forName("com.google.android.gms.tasks.OnCompleteListener");
            Object listener = java.lang.reflect.Proxy.newProxyInstance(
                    listenerClass.getClassLoader(),
                    new Class<?>[]{listenerClass},
                    (proxy, method, args) -> {
                        if (!"onComplete".equals(method.getName()) || args == null || args.length == 0) {
                            return null;
                        }
                        Object completedTask = args[0];
                        Boolean success = (Boolean) taskClass.getMethod("isSuccessful").invoke(completedTask);
                        if (!Boolean.TRUE.equals(success)) {
                            Log.w(TAG, "FCM token registration skipped: task unsuccessful");
                            return null;
                        }
                        String token = (String) taskClass.getMethod("getResult").invoke(completedTask);
                        if (TextUtils.isEmpty(token)) {
                            return null;
                        }
                        new Thread(new Runnable() {
                            @Override
                            public void run() {
                                try {
                                    JSONObject body = new JSONObject();
                                    body.put("kind", "fcm");
                                    body.put("token", token);
                                    body.put("platform", "android");
                                    HttpResponse response = postJson(
                                            serverUrl + "/api/notifications/device/enroll",
                                            body.toString(),
                                            bearerToken
                                    );
                                    if (response.code >= 400) {
                                        Log.w(TAG, "FCM enroll failed: HTTP " + response.code + " " + response.body);
                                    }
                                } catch (Exception e) {
                                    Log.w(TAG, "FCM enroll failed", e);
                                }
                            }
                        }).start();
                        return null;
                    }
            );
            taskClass.getMethod("addOnCompleteListener", listenerClass).invoke(task, listener);
        } catch (ClassNotFoundException e) {
            Log.i(TAG, "Firebase Messaging SDK not present; skipping token registration");
        } catch (Exception e) {
            Log.w(TAG, "Unable to register FCM token", e);
        }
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

    private LinearLayout cardLayout() {
        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        int padding = dp(14);
        card.setPadding(padding, padding, padding, padding);
        card.setBackground(cardBackground());
        return card;
    }

    private GradientDrawable cardBackground() {
        GradientDrawable background = roundedBackground(COLOR_CARD);
        background.setStroke(dp(1), COLOR_BORDER);
        background.setCornerRadius(dp(8));
        return background;
    }

    private GradientDrawable roundedBackground(int color) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(color);
        background.setCornerRadius(dp(6));
        return background;
    }

    private void stylePrimaryButton(Button button) {
        button.setAllCaps(false);
        button.setTextColor(COLOR_PAGE);
        button.setTextSize(12f);
        button.setMinHeight(dp(44));
        button.setBackground(roundedBackground(COLOR_INK));
    }

    private void styleQuietButton(Button button) {
        button.setAllCaps(false);
        button.setTextColor(COLOR_INK);
        button.setTextSize(12f);
        button.setMinHeight(dp(44));
        button.setBackground(roundedBackground(COLOR_CHIP));
    }

    private void styleRatingButton(Button button, boolean selected) {
        button.setAllCaps(false);
        button.setTextSize(14f);
        button.setTextColor(COLOR_INK);
        button.setMinHeight(dp(ratingButtonMinHeightDp()));
        GradientDrawable background = roundedBackground(selected ? COLOR_GOLD : COLOR_CHIP);
        if (selected) background.setStroke(dp(2), COLOR_INK);
        button.setBackground(background);
    }

    private void styleInput(EditText input) {
        input.setTextColor(COLOR_INK);
        input.setHintTextColor(COLOR_MUTED);
        GradientDrawable background = roundedBackground(COLOR_CARD);
        background.setStroke(dp(1), COLOR_BORDER);
        input.setBackground(background);
        input.setPadding(dp(10), dp(8), dp(10), dp(8));
    }

    private static void addFullWidth(LinearLayout root, View view) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT
        );
        params.topMargin = 16;
        root.addView(view, params);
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
