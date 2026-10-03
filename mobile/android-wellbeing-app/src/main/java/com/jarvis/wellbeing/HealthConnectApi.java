// TODO(#135): port to Kotlin; delete this Java source.
package com.jarvis.wellbeing;

import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;

import androidx.health.connect.client.HealthConnectClient;
import androidx.health.connect.client.HealthConnectFeatures;
import androidx.health.connect.client.PermissionController;
import androidx.health.connect.client.aggregate.AggregateMetric;
import androidx.health.connect.client.aggregate.AggregationResultGroupedByPeriod;
import androidx.health.connect.client.records.ActiveCaloriesBurnedRecord;
import androidx.health.connect.client.records.ExerciseSessionRecord;
import androidx.health.connect.client.records.MenstruationPeriodRecord;
import androidx.health.connect.client.records.StepsRecord;
import androidx.health.connect.client.request.AggregateGroupByPeriodRequest;
import androidx.health.connect.client.request.ReadRecordsRequest;
import androidx.health.connect.client.response.ReadRecordsResponse;
import androidx.health.connect.client.time.TimeRangeFilter;

import org.json.JSONArray;
import org.json.JSONObject;

import java.time.Instant;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.Period;
import java.time.ZoneId;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

import kotlin.ResultKt;
import kotlin.coroutines.Continuation;
import kotlin.coroutines.CoroutineContext;
import kotlin.coroutines.EmptyCoroutineContext;
import kotlin.jvm.internal.Reflection;

final class HealthConnectApi {
    static final String PREF_CURSOR = "health_connect_cursor";
    static final String PREF_DISCONNECTED = "health_connect_disconnected";
    private static final int PAGE_SIZE = 1_000;

    private HealthConnectApi() {}

    static Set<String> permissions(Context context) {
        Set<String> permissions = new HashSet<String>(HealthConnectSync.requestedPermissions());
        if (backgroundFeatureAvailable(context)) {
            permissions.add(HealthConnectSync.BACKGROUND_PERMISSION);
        }
        return permissions;
    }

    static boolean isAvailable(Context context) {
        return HealthConnectClient.getSdkStatus(context) == HealthConnectClient.SDK_AVAILABLE;
    }

    static boolean backgroundFeatureAvailable(Context context) {
        if (!isAvailable(context)) return false;
        try {
            return HealthConnectClient.getOrCreate(context).getFeatures()
                    .getFeatureStatus(HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_IN_BACKGROUND)
                    == HealthConnectFeatures.FEATURE_STATUS_AVAILABLE;
        } catch (Exception ignored) {
            return false;
        }
    }

    static Intent permissionIntent(Context context) {
        return PermissionController.createRequestPermissionResultContract().createIntent(context, permissions(context));
    }

    static boolean canReadInBackground(Context context) {
        // Background read needs both the device feature and the separately granted permission.
        return backgroundFeatureAvailable(context)
                && HealthConnectSync.hasBackgroundPermission(granted(context));
    }

    static boolean hasReadPermissions(Context context) {
        return HealthConnectSync.hasReadPermissions(granted(context));
    }

    static Result sync(Context context, String serverUrl, String token) throws Exception {
        SharedPreferences prefs = context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE);
        if (prefs.getBoolean(PREF_DISCONNECTED, false)) return Result.retry("Health Connect is disconnected.");
        if (!isAvailable(context)) return Result.retry("Health Connect is unavailable on this device.");
        Set<String> granted = granted(context);
        if (!hasReadPermissions(context)) {
            return Result.retry("Grant Health Connect permissions before syncing.");
        }
        Instant end = Instant.now();
        Instant start = cursorStart(prefs.getString(PREF_CURSOR, ""), end);
        JSONObject body = new JSONObject();
        body.put("cursor", end.toString());
        body.put("periods", periods(context, start, end, granted));
        body.put("workouts", workouts(context, start, end, granted));
        body.put("daily_activity", dailyActivity(context, start, end, granted));
        WellbeingSync.HttpResponse response = WellbeingSync.postJson(
                serverUrl + "/api/health-connect/sync", body.toString(), token
        );
        if (response.code == 200) {
            prefs.edit().putString(PREF_CURSOR, end.toString()).apply();
            return Result.ok("Health Connect synced.");
        }
        return Result.retry("Health Connect sync will retry (HTTP " + response.code + ").");
    }

    private static JSONArray periods(Context context, Instant start, Instant end, Set<String> granted) throws Exception {
        JSONArray out = new JSONArray();
        if (!granted.contains("android.permission.health.READ_MENSTRUATION")) return out;
        HealthConnectClient client = HealthConnectClient.getOrCreate(context);
        BlockingContinuation<ReadRecordsResponse<MenstruationPeriodRecord>> continuation = new BlockingContinuation<ReadRecordsResponse<MenstruationPeriodRecord>>();
        ReadRecordsResponse<MenstruationPeriodRecord> response = await(client.readRecords(
                request(MenstruationPeriodRecord.class, start, end), continuation
        ), continuation);
        for (MenstruationPeriodRecord record : response.getRecords()) {
            JSONObject row = new JSONObject();
            row.put("source_id", record.getMetadata().getId());
            row.put("start_date", record.getStartTime().atZone(ZoneId.systemDefault()).toLocalDate().toString());
            row.put("end_date", record.getEndTime().atZone(ZoneId.systemDefault()).toLocalDate().toString());
            row.put("source_label", "Health Connect");
            out.put(row);
        }
        return out;
    }

    private static JSONArray workouts(Context context, Instant start, Instant end, Set<String> granted) throws Exception {
        JSONArray out = new JSONArray();
        if (!granted.contains("android.permission.health.READ_EXERCISE")) return out;
        HealthConnectClient client = HealthConnectClient.getOrCreate(context);
        BlockingContinuation<ReadRecordsResponse<ExerciseSessionRecord>> continuation = new BlockingContinuation<ReadRecordsResponse<ExerciseSessionRecord>>();
        ReadRecordsResponse<ExerciseSessionRecord> response = await(client.readRecords(
                request(ExerciseSessionRecord.class, start, end), continuation
        ), continuation);
        for (ExerciseSessionRecord record : response.getRecords()) {
            JSONObject row = new JSONObject();
            row.put("source_id", record.getMetadata().getId());
            row.put("date", record.getStartTime().atZone(ZoneId.systemDefault()).toLocalDate().toString());
            row.put("start_time", record.getStartTime().atZone(ZoneId.systemDefault()).toOffsetDateTime().toString());
            row.put("end_time", record.getEndTime().atZone(ZoneId.systemDefault()).toOffsetDateTime().toString());
            String type = ExerciseSessionRecord.EXERCISE_TYPE_INT_TO_STRING_MAP.get(record.getExerciseType());
            row.put("workout_type", type == null ? "other_workout" : type);
            row.put("source_label", "Health Connect");
            out.put(row);
        }
        return out;
    }

    private static JSONArray dailyActivity(Context context, Instant start, Instant end, Set<String> granted) throws Exception {
        JSONArray out = new JSONArray();
        if (!granted.contains("android.permission.health.READ_STEPS")) return out;
        HealthConnectClient client = HealthConnectClient.getOrCreate(context);
        ZoneId zone = ZoneId.systemDefault();
        LocalDateTime localStart = start.atZone(zone).toLocalDate().atStartOfDay();
        LocalDateTime localEnd = end.atZone(zone).toLocalDate().plusDays(1).atStartOfDay();
        Set<AggregateMetric<?>> metrics = new HashSet<AggregateMetric<?>>();
        metrics.add(StepsRecord.COUNT_TOTAL);
        metrics.add(ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL);
        AggregateGroupByPeriodRequest request = new AggregateGroupByPeriodRequest(
                metrics, TimeRangeFilter.between(localStart, localEnd), Period.ofDays(1), Collections.emptySet()
        );
        BlockingContinuation<List<AggregationResultGroupedByPeriod>> continuation = new BlockingContinuation<List<AggregationResultGroupedByPeriod>>();
        List<AggregationResultGroupedByPeriod> groups = await(client.aggregateGroupByPeriod(request, continuation), continuation);
        for (AggregationResultGroupedByPeriod group : groups) {
            Long steps = group.getResult().get(StepsRecord.COUNT_TOTAL);
            androidx.health.connect.client.units.Energy activeCalories =
                    group.getResult().get(ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL);
            if (steps == null && activeCalories == null) continue;
            JSONObject row = new JSONObject();
            row.put("date", group.getStartTime().toLocalDate().toString());
            row.put("steps", steps == null ? 0 : steps);
            if (activeCalories != null) {
                row.put("active_calories_burned", activeCalories.getKilocalories());
            }
            row.put("source_label", "Health Connect");
            out.put(row);
        }
        return out;
    }

    private static Set<String> granted(Context context) {
        if (!isAvailable(context)) return Collections.emptySet();
        try {
            BlockingContinuation<Set<String>> continuation = new BlockingContinuation<Set<String>>();
            return await(HealthConnectClient.getOrCreate(context).getPermissionController().getGrantedPermissions(continuation), continuation);
        } catch (Exception ignored) {
            return Collections.emptySet();
        }
    }

    private static Instant cursorStart(String cursor, Instant end) {
        try { return Instant.parse(cursor); } catch (Exception ignored) { return end.minusSeconds(30L * 24L * 60L * 60L); }
    }

    private static <T extends androidx.health.connect.client.records.Record> ReadRecordsRequest<T> request(
            Class<T> type, Instant start, Instant end
    ) {
        return new ReadRecordsRequest<T>(Reflection.getOrCreateKotlinClass(type), TimeRangeFilter.between(start, end), Collections.emptySet(), true, PAGE_SIZE, null);
    }

    @SuppressWarnings("unchecked")
    private static <T> T await(Object immediate, BlockingContinuation<T> continuation) throws Exception {
        if (immediate != kotlin.coroutines.intrinsics.IntrinsicsKt.getCOROUTINE_SUSPENDED()) return (T) immediate;
        return continuation.await();
    }

    static final class Result {
        final boolean synced;
        final String message;
        private Result(boolean synced, String message) { this.synced = synced; this.message = message; }
        static Result ok(String message) { return new Result(true, message); }
        static Result retry(String message) { return new Result(false, message); }
    }

    private static final class BlockingContinuation<T> implements Continuation<T> {
        private Object value;
        private boolean complete;
        @Override public CoroutineContext getContext() { return EmptyCoroutineContext.INSTANCE; }
        @Override public synchronized void resumeWith(Object value) { this.value = value; this.complete = true; notifyAll(); }
        synchronized T await() throws Exception {
            while (!complete) wait();
            ResultKt.throwOnFailure(value);
            @SuppressWarnings("unchecked") T result = (T) value;
            return result;
        }
    }
}
