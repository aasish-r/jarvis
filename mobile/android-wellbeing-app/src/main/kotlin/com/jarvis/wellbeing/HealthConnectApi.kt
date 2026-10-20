package com.jarvis.wellbeing

import android.content.Context
import android.content.Intent
import android.content.SharedPreferences
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.HealthConnectFeatures
import androidx.health.connect.client.PermissionController
import androidx.health.connect.client.aggregate.AggregateMetric
import androidx.health.connect.client.aggregate.AggregationResultGroupedByPeriod
import androidx.health.connect.client.records.ActiveCaloriesBurnedRecord
import androidx.health.connect.client.records.ExerciseSessionRecord
import androidx.health.connect.client.records.MenstruationPeriodRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.SleepSessionRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.request.AggregateGroupByPeriodRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import java.time.Duration
import java.time.Instant
import java.time.LocalDateTime
import java.time.Period
import java.time.ZoneId
import java.time.temporal.ChronoUnit

/**
 * Health Connect read client and upload path. Blocks the calling (background)
 * thread on the Health Connect suspending APIs, matching the original Java
 * behaviour exactly.
 */
internal object HealthConnectApi {
    const val PREF_CURSOR = "health_connect_cursor"
    const val PREF_DISCONNECTED = "health_connect_disconnected"
    private const val PAGE_SIZE = 1_000

    fun permissions(context: Context): Set<String> {
        val permissions = HashSet(HealthConnectSync.requestedPermissions())
        if (backgroundFeatureAvailable(context)) {
            permissions.add(HealthConnectSync.BACKGROUND_PERMISSION)
        }
        return permissions
    }

    fun isAvailable(context: Context): Boolean =
        HealthConnectClient.getSdkStatus(context) == HealthConnectClient.SDK_AVAILABLE

    fun backgroundFeatureAvailable(context: Context): Boolean {
        if (!isAvailable(context)) return false
        return try {
            HealthConnectClient.getOrCreate(context).features
                .getFeatureStatus(HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_IN_BACKGROUND) ==
                HealthConnectFeatures.FEATURE_STATUS_AVAILABLE
        } catch (_: Exception) {
            false
        }
    }

    fun permissionIntent(context: Context): Intent =
        PermissionController.createRequestPermissionResultContract()
            .createIntent(context, permissions(context))

    fun canReadInBackground(context: Context): Boolean {
        // Background read needs both the device feature and the separately granted permission.
        return backgroundFeatureAvailable(context) &&
            HealthConnectSync.hasBackgroundPermission(granted(context))
    }

    fun hasReadPermissions(context: Context): Boolean =
        HealthConnectSync.hasReadPermissions(granted(context))

    /** Sleep sessions are read only when the optional `READ_SLEEP` grant exists. */
    fun hasSleepPermission(context: Context): Boolean =
        HealthConnectSync.hasSleepPermission(granted(context))

    /**
     * Incremental read of Health Connect sleep sessions (#175). Returns session
     * summaries (start/end, data origin, stage minutes) — never stage-level raw
     * records — for at most the 14-day retention window.
     */
    @Throws(Exception::class)
    fun sleepSessions(context: Context): List<SleepEvidence.SleepSession> {
        if (!isAvailable(context)) return emptyList()
        val prefs = context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
        if (prefs.getBoolean(PREF_DISCONNECTED, false)) return emptyList()
        if (!hasSleepPermission(context)) return emptyList()
        val now = Instant.now()
        val earliest = now.minus(SleepEvidence.RETENTION_DAYS.toLong(), ChronoUnit.DAYS)
        val cursor = try {
            Instant.parse(prefs.getString(SleepEvidenceSettings.PREF_SLEEP_CURSOR, "").orEmpty())
        } catch (_: Exception) {
            earliest
        }
        val start = if (cursor.isBefore(earliest)) earliest else cursor
        if (!start.isBefore(now)) return emptyList()
        val client = HealthConnectClient.getOrCreate(context)
        val response = runBlocking {
            client.readRecords(request(SleepSessionRecord::class, start, now))
        }
        val sessions = response.records.mapNotNull { record ->
            val startMs = record.startTime.toEpochMilli()
            val endMs = record.endTime.toEpochMilli()
            if (endMs <= startMs) return@mapNotNull null
            SleepEvidence.SleepSession(
                sourceId = record.metadata.id,
                startMs = startMs,
                endMs = endMs,
                sourceLabel = record.metadata.dataOrigin.packageName,
                stageMinutes = stageMinutes(record),
            )
        }
        prefs.edit()
            .putString(SleepEvidenceSettings.PREF_SLEEP_CURSOR, now.toString())
            .apply()
        return sessions
    }

    private fun stageMinutes(record: SleepSessionRecord): Map<String, Int> {
        val out = HashMap<String, Int>()
        for (stage in record.stages) {
            val minutes = Duration.between(stage.startTime, stage.endTime).toMinutes().toInt()
            if (minutes <= 0) continue
            val key = SleepEvidence.stageKey(stage.stage)
            out[key] = (out[key] ?: 0) + minutes
        }
        return out
    }

    @Throws(Exception::class)
    fun sync(context: Context, serverUrl: String, token: String): Result {
        val prefs = context.getSharedPreferences("jarvis_wellbeing", Context.MODE_PRIVATE)
        // Capture is consent-gated and independent of the Health Connect gates:
        // device-activity evidence is retained locally even while Health Connect
        // is unavailable, so it can upload once the existing sync path works.
        SleepEvidenceCapture.captureIfEnabled(context)
        if (prefs.getBoolean(PREF_DISCONNECTED, false)) return Result.retry("Health Connect is disconnected.")
        if (!isAvailable(context)) return Result.retry("Health Connect is unavailable on this device.")
        val granted = granted(context)
        if (!hasReadPermissions(context)) {
            return Result.retry("Grant Health Connect permissions before syncing.")
        }
        val end = Instant.now()
        val start = cursorStart(prefs.getString(PREF_CURSOR, "").orEmpty(), end)
        val body = JSONObject()
        body.put("cursor", end.toString())
        body.put("periods", periods(context, start, end, granted))
        body.put("workouts", workouts(context, start, end, granted))
        body.put("daily_activity", dailyActivity(context, start, end, granted))
        attachSleepEvidence(body, context, prefs, end)
        val response = WellbeingSync.postJson(
            "$serverUrl/api/health-connect/sync", body.toString(), token,
        )
        if (response.code == 200) {
            prefs.edit().putString(PREF_CURSOR, end.toString()).apply()
            return Result.ok("Health Connect synced.")
        }
        return Result.retry("Health Connect sync will retry (HTTP ${response.code}).")
    }

    /**
     * Adds the retained sleep evidence to the existing sync request. Only runs
     * behind the explicit on-device consent; revoked source permissions omit
     * that source rather than sending stale data. Omitted arrays mean "no
     * evidence", never "slept zero".
     */
    private fun attachSleepEvidence(
        body: JSONObject,
        context: Context,
        prefs: SharedPreferences,
        end: Instant,
    ) {
        if (!prefs.getBoolean(SleepEvidenceSettings.PREF_CONSENT, false)) return
        val nowMs = end.toEpochMilli()
        val zone = ZoneId.systemDefault()
        val snapshot = SleepEvidenceStore.forContext(context).snapshot()
        val upload = SleepEvidenceUpload.select(
            snapshot = snapshot,
            consent = true,
            sleepPermission = hasSleepPermission(context),
            usageAccess = WellbeingSync.hasUsageAccess(context),
            nowMs = nowMs,
            zone = zone,
        )
        if (upload.sleepSessions.isNotEmpty()) {
            body.put(
                "sleep_sessions",
                SleepEvidencePayload.sleepSessionsJson(upload.sleepSessions, zone),
            )
        }
        if (upload.activityWindows.isNotEmpty()) {
            body.put(
                "activity_windows",
                SleepEvidencePayload.activityWindowsJson(upload.activityWindows, zone),
            )
        }
        if (upload.sleepWindows.isNotEmpty()) {
            body.put(
                "sleep_windows",
                SleepEvidencePayload.sleepWindowsJson(upload.sleepWindows, zone),
            )
        }
    }

    @Throws(Exception::class)
    private fun periods(
        context: Context,
        start: Instant,
        end: Instant,
        granted: Set<String>,
    ): JSONArray {
        val out = JSONArray()
        if (!granted.contains("android.permission.health.READ_MENSTRUATION")) return out
        val client = HealthConnectClient.getOrCreate(context)
        val response = runBlocking {
            client.readRecords(request(MenstruationPeriodRecord::class, start, end))
        }
        for (record in response.records) {
            val row = JSONObject()
            row.put("source_id", record.metadata.id)
            row.put(
                "start_date",
                record.startTime.atZone(ZoneId.systemDefault()).toLocalDate().toString(),
            )
            row.put(
                "end_date",
                record.endTime.atZone(ZoneId.systemDefault()).toLocalDate().toString(),
            )
            row.put("source_label", "Health Connect")
            out.put(row)
        }
        return out
    }

    @Throws(Exception::class)
    private fun workouts(
        context: Context,
        start: Instant,
        end: Instant,
        granted: Set<String>,
    ): JSONArray {
        val out = JSONArray()
        if (!granted.contains("android.permission.health.READ_EXERCISE")) return out
        val client = HealthConnectClient.getOrCreate(context)
        val response = runBlocking {
            client.readRecords(request(ExerciseSessionRecord::class, start, end))
        }
        for (record in response.records) {
            val row = JSONObject()
            row.put("source_id", record.metadata.id)
            row.put(
                "date",
                record.startTime.atZone(ZoneId.systemDefault()).toLocalDate().toString(),
            )
            row.put(
                "start_time",
                record.startTime.atZone(ZoneId.systemDefault()).toOffsetDateTime().toString(),
            )
            row.put(
                "end_time",
                record.endTime.atZone(ZoneId.systemDefault()).toOffsetDateTime().toString(),
            )
            val type = ExerciseSessionRecord.EXERCISE_TYPE_INT_TO_STRING_MAP[record.exerciseType]
            row.put("workout_type", type ?: "other_workout")
            row.put("source_label", "Health Connect")
            out.put(row)
        }
        return out
    }

    @Throws(Exception::class)
    private fun dailyActivity(
        context: Context,
        start: Instant,
        end: Instant,
        granted: Set<String>,
    ): JSONArray {
        val out = JSONArray()
        if (!granted.contains("android.permission.health.READ_STEPS")) return out
        val client = HealthConnectClient.getOrCreate(context)
        val zone = ZoneId.systemDefault()
        val localStart = start.atZone(zone).toLocalDate().atStartOfDay()
        val localEnd = end.atZone(zone).toLocalDate().plusDays(1).atStartOfDay()
        val metrics = HashSet<AggregateMetric<*>>()
        metrics.add(StepsRecord.COUNT_TOTAL)
        metrics.add(ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL)
        val request = AggregateGroupByPeriodRequest(
            metrics, TimeRangeFilter.between(localStart, localEnd), Period.ofDays(1), emptySet(),
        )
        val groups: List<AggregationResultGroupedByPeriod> = runBlocking {
            client.aggregateGroupByPeriod(request)
        }
        for (group in groups) {
            val steps = group.result[StepsRecord.COUNT_TOTAL]
            val activeCalories = group.result[ActiveCaloriesBurnedRecord.ACTIVE_CALORIES_TOTAL]
            if (steps == null && activeCalories == null) continue
            val row = JSONObject()
            row.put("date", group.startTime.toLocalDate().toString())
            row.put("steps", steps ?: 0)
            if (activeCalories != null) {
                row.put("active_calories_burned", activeCalories.inKilocalories)
            }
            row.put("source_label", "Health Connect")
            out.put(row)
        }
        return out
    }

    private fun granted(context: Context): Set<String> {
        if (!isAvailable(context)) return emptySet()
        return try {
            runBlocking {
                HealthConnectClient.getOrCreate(context).permissionController.getGrantedPermissions()
            }        } catch (_: Exception) {
            emptySet()
        }
    }

    private fun cursorStart(cursor: String, end: Instant): Instant =
        try {
            Instant.parse(cursor)
        } catch (_: Exception) {
            end.minusSeconds(30L * 24L * 60L * 60L)
        }

    private fun <T : Record> request(
        type: kotlin.reflect.KClass<T>,
        start: Instant,
        end: Instant,
    ): ReadRecordsRequest<T> = ReadRecordsRequest(
        recordType = type,
        timeRangeFilter = TimeRangeFilter.between(start, end),
        dataOriginFilter = emptySet(),
        ascendingOrder = true,
        pageSize = PAGE_SIZE,
        pageToken = null,
    )

    class Result private constructor(val synced: Boolean, val message: String) {
        companion object {
            fun ok(message: String): Result = Result(true, message)

            fun retry(message: String): Result = Result(false, message)
        }
    }
}
