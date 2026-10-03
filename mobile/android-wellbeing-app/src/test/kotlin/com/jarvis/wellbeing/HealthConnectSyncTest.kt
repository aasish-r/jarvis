package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class HealthConnectSyncTest {
    @Test
    fun categoriesAndPermissionsMatchTheBackendContract() {
        assertEquals(
            listOf("periods", "steps", "workouts", "active calories"),
            HealthConnectSync.categories(),
        )
        assertEquals(
            listOf(
                "android.permission.health.READ_MENSTRUATION",
                "android.permission.health.READ_STEPS",
                "android.permission.health.READ_EXERCISE",
                "android.permission.health.READ_ACTIVE_CALORIES_BURNED",
            ),
            HealthConnectSync.requestedPermissions(),
        )
        assertEquals(
            "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND",
            HealthConnectSync.BACKGROUND_PERMISSION,
        )
        assertEquals(
            listOf(
                "android.permission.health.READ_MENSTRUATION",
                "android.permission.health.READ_STEPS",
                "android.permission.health.READ_EXERCISE",
                "android.permission.health.READ_ACTIVE_CALORIES_BURNED",
                "android.permission.health.READ_HEALTH_DATA_IN_BACKGROUND",
            ),
            HealthConnectSync.permissionRequest(),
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
