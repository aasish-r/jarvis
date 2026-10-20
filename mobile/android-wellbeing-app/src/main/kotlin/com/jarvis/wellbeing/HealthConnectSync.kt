package com.jarvis.wellbeing

/**
 * Health Connect permission and payload helpers. Android-free so the rules stay
 * unit-testable; the live reads live in [HealthConnectApi].
 */
object HealthConnectSync {
    const val BACKGROUND_PERMISSION: String =
        "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND"

    /**
     * Sleep data for sleep/wake inference (#175). Requested in the same dialog
     * as the core set, but optional: denying sleep must not stop the existing
     * periods/steps/workouts/calories sync.
     */
    const val SLEEP_PERMISSION: String = "android.permission.health.READ_SLEEP"

    fun categories(): List<String> =
        listOf("periods", "steps", "workouts", "active calories", "sleep")

    /** The health record types the existing sync has always required. */
    fun corePermissions(): List<String> = listOf(
        "android.permission.health.READ_MENSTRUATION",
        "android.permission.health.READ_STEPS",
        "android.permission.health.READ_EXERCISE",
        "android.permission.health.READ_ACTIVE_CALORIES_BURNED",
    )

    /** What the single Health Connect permission request asks for. */
    fun requestedPermissions(): List<String> = corePermissions() + SLEEP_PERMISSION

    fun permissionRequest(): List<String> = requestedPermissions() + BACKGROUND_PERMISSION

    fun shouldScheduleBackgroundSync(
        paired: Boolean,
        backgroundFeatureAvailable: Boolean,
        backgroundPermissionGranted: Boolean,
    ): Boolean = paired && backgroundFeatureAvailable && backgroundPermissionGranted

    /** Gates the existing sync: the core set only (sleep is optional). */
    fun hasReadPermissions(grantedPermissions: Set<String>): Boolean =
        grantedPermissions.containsAll(corePermissions())

    /** Gates only the sleep-session read (#175). */
    fun hasSleepPermission(grantedPermissions: Set<String>): Boolean =
        grantedPermissions.contains(SLEEP_PERMISSION)

    fun hasBackgroundPermission(grantedPermissions: Set<String>): Boolean =
        grantedPermissions.contains(BACKGROUND_PERMISSION)

    fun backgroundAccessSummary(
        readPermissionsGranted: Boolean,
        backgroundFeatureAvailable: Boolean,
        backgroundPermissionGranted: Boolean,
    ): String {
        if (!readPermissionsGranted || !backgroundFeatureAvailable) return ""
        return if (backgroundPermissionGranted) {
            "Automatic sync is on."
        } else {
            "Automatic sync is off. Allow background access."
        }
    }

    fun afterUpload(previousCursor: String, uploadedCursor: String, succeeded: Boolean): String =
        if (succeeded) uploadedCursor else previousCursor

    fun payload(
        cursor: String,
        periodId: String,
        periodStart: String,
        periodEnd: String,
        workoutId: String,
        workoutDate: String,
        workoutStart: String,
        workoutEnd: String,
        workoutType: String,
        stepDate: String,
        steps: Int,
        activeCaloriesBurned: Double,
    ): String = "{\"cursor\":\"" + escape(cursor) + "\",\"periods\":[{\"source_id\":\"" +
        escape(periodId) + "\",\"start_date\":\"" + escape(periodStart) + "\",\"end_date\":\"" +
        escape(periodEnd) + "\"}],\"workouts\":[{\"source_id\":\"" + escape(workoutId) +
        "\",\"date\":\"" + escape(workoutDate) + "\",\"start_time\":\"" + escape(workoutStart) +
        "\",\"end_time\":\"" + escape(workoutEnd) + "\",\"workout_type\":\"" + escape(workoutType) +
        "\"}],\"daily_activity\":[{\"date\":\"" + escape(stepDate) + "\",\"steps\":" + steps +
        ",\"active_calories_burned\":" + activeCaloriesBurned + "}]}"

    private fun escape(value: String): String =
        value.replace("\\", "\\\\").replace("\"", "\\\"")
}
