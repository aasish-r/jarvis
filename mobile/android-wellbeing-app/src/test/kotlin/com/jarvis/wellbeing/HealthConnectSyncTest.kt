package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HealthConnectSyncTest {
    private val corePermissions = listOf(
        "android.permission.health.READ_MENSTRUATION",
        "android.permission.health.READ_STEPS",
        "android.permission.health.READ_EXERCISE",
        "android.permission.health.READ_ACTIVE_CALORIES_BURNED",
    )

    @Test
    fun categoriesAndPermissionsMatchTheBackendContract() {
        assertEquals(
            listOf("periods", "steps", "workouts", "active calories", "sleep"),
            HealthConnectSync.categories(),
        )
        assertEquals(
            corePermissions,
            HealthConnectSync.corePermissions(),
        )
        assertEquals(
            corePermissions + HealthConnectSync.SLEEP_PERMISSION,
            HealthConnectSync.requestedPermissions(),
        )
        assertEquals(
            "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND",
            HealthConnectSync.BACKGROUND_PERMISSION,
        )
        assertEquals(
            "android.permission.health.READ_SLEEP",
            HealthConnectSync.SLEEP_PERMISSION,
        )
        assertEquals(
            corePermissions + listOf(
                "android.permission.health.READ_SLEEP",
                "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND",
            ),
            HealthConnectSync.permissionRequest(),
        )
    }

    @Test
    fun sleepPermissionIsOptionalForTheExistingSync() {
        // Denying sleep must not stop steps/workouts/periods/calories.
        assertTrue(HealthConnectSync.hasReadPermissions(corePermissions.toSet()))
        assertFalse(HealthConnectSync.hasSleepPermission(corePermissions.toSet()))
        assertTrue(HealthConnectSync.hasSleepPermission(corePermissions.toSet() + HealthConnectSync.SLEEP_PERMISSION))
        assertTrue(
            HealthConnectSync.hasReadPermissions(
                (corePermissions + HealthConnectSync.SLEEP_PERMISSION).toSet(),
            ),
        )
    }

    @Test
    fun dataTypeStatusShowsSleepIndependently() {
        assertEquals(
            "Included",
            HealthConnectStatus.dataTypeStatus("periods", healthGranted = true, sleepGranted = false),
        )
        assertEquals(
            "—",
            HealthConnectStatus.dataTypeStatus("sleep", healthGranted = true, sleepGranted = false),
        )
        assertEquals(
            "Included",
            HealthConnectStatus.dataTypeStatus("sleep", healthGranted = false, sleepGranted = true),
        )
        assertEquals(
            "—",
            HealthConnectStatus.dataTypeStatus("periods", healthGranted = false, sleepGranted = false),
        )
    }

    @Test
    fun backgroundPermissionAndSummary() {
        assertFalse(HealthConnectSync.hasBackgroundPermission(emptySet()))
        assertTrue(
            HealthConnectSync.hasBackgroundPermission(
                setOf(HealthConnectSync.BACKGROUND_PERMISSION),
            ),
        )
        assertEquals("", HealthConnectSync.backgroundAccessSummary(false, true, true))
        assertEquals("", HealthConnectSync.backgroundAccessSummary(true, false, true))
        assertEquals(
            "Automatic sync is off. Allow background access.",
            HealthConnectSync.backgroundAccessSummary(true, true, false),
        )
        assertEquals(
            "Automatic sync is on.",
            HealthConnectSync.backgroundAccessSummary(true, true, true),
        )
    }

    @Test
    fun payloadMatchesTheBackendShape() {
        assertEquals(
            """{"cursor":"cursor-1","periods":[{"source_id":"period-1","start_date":"2026-09-01","end_date":"2026-09-04"}],"workouts":[{"source_id":"workout-1","date":"2026-09-04","start_time":"2026-09-04T08:00:00","end_time":"2026-09-04T08:30:00","workout_type":"running"}],"daily_activity":[{"date":"2026-09-04","steps":8123,"active_calories_burned":456.7}]}""",
            HealthConnectSync.payload(
                "cursor-1", "period-1", "2026-09-01", "2026-09-04", "workout-1", "2026-09-04",
                "2026-09-04T08:00:00", "2026-09-04T08:30:00", "running", "2026-09-04", 8123, 456.7,
            ),
        )
    }

    @Test
    fun uploadCursorAndSchedulingRules() {
        assertEquals("cursor-1", HealthConnectSync.afterUpload("", "cursor-1", true))
        assertEquals("", HealthConnectSync.afterUpload("", "cursor-1", false))
        assertTrue(HealthConnectSync.shouldScheduleBackgroundSync(true, true, true))
        assertFalse(HealthConnectSync.shouldScheduleBackgroundSync(true, true, false))
        assertFalse(HealthConnectSync.shouldScheduleBackgroundSync(true, false, true))
        assertFalse(HealthConnectSync.hasReadPermissions(emptySet()))
        assertTrue(
            HealthConnectSync.hasReadPermissions(
                HealthConnectSync.requestedPermissions().toSet(),
            ),
        )
    }
}
