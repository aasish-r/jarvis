package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MoreLogicTest {
    // --- Pairing ------------------------------------------------------------

    @Test
    fun pairingCodeMustBeSixAlphanumericCharacters() {
        assertTrue(Pairing.isValidCode("ABC123"))
        assertTrue(Pairing.isValidCode("abcdef"))
        assertFalse(Pairing.isValidCode("ABC12"))
        assertFalse(Pairing.isValidCode("ABC1234"))
        assertFalse(Pairing.isValidCode("AB 123"))
        assertFalse(Pairing.isValidCode(""))
    }

    @Test
    fun pairingStatusSummary() {
        assertEquals("Paired", Pairing.statusSummary(true))
        assertEquals("Not paired", Pairing.statusSummary(false))
    }

    // --- Health Connect -----------------------------------------------------

    @Test
    fun dataTypesMatchTheSyncCategories() {
        assertEquals(HealthConnectSync.categories(), HealthConnectStatus.dataTypes())
    }

    @Test
    fun syncSummaryReflectsTheWorstBlocker() {
        assertEquals(
            "Pair Jarvis first",
            HealthConnectStatus.syncSummary(paired = false, available = true, disconnected = false, granted = true, cursor = "c"),
        )
        assertEquals(
            "Unavailable on this device",
            HealthConnectStatus.syncSummary(true, available = false, disconnected = false, granted = true, cursor = "c"),
        )
        assertEquals(
            "Disconnected",
            HealthConnectStatus.syncSummary(true, true, disconnected = true, granted = true, cursor = "c"),
        )
        assertEquals(
            "Permissions needed",
            HealthConnectStatus.syncSummary(true, true, disconnected = false, granted = false, cursor = "c"),
        )
        assertEquals(
            "Not synced yet",
            HealthConnectStatus.syncSummary(true, true, false, true, cursor = ""),
        )
        assertEquals(
            "Synced",
            HealthConnectStatus.syncSummary(true, true, false, true, cursor = "2026-10-03T00:00:00Z"),
        )
    }

    @Test
    fun syncAndConnectActionsGatedOnState() {
        assertTrue(HealthConnectStatus.canSync(true, true, disconnected = false, granted = true))
        assertFalse(HealthConnectStatus.canSync(true, true, disconnected = true, granted = true))
        assertFalse(HealthConnectStatus.canSync(true, true, disconnected = false, granted = false))
        assertFalse(HealthConnectStatus.canSync(false, true, false, true))

        assertTrue(HealthConnectStatus.canConnect(true, true, disconnected = true, granted = true))
        assertTrue(HealthConnectStatus.canConnect(true, true, disconnected = false, granted = false))
        assertFalse(HealthConnectStatus.canConnect(true, true, disconnected = false, granted = true))

        assertTrue(HealthConnectStatus.canDisconnect(true, true, disconnected = false, granted = true))
        assertFalse(HealthConnectStatus.canDisconnect(true, true, disconnected = true, granted = true))
    }

    @Test
    fun backgroundAccessOnlyWhenFeatureExistsAndPermissionMissing() {
        assertTrue(
            HealthConnectStatus.canRequestBackground(
                paired = true, available = true, backgroundFeature = true,
                disconnected = false, granted = true, backgroundGranted = false,
            ),
        )
        assertFalse(
            HealthConnectStatus.canRequestBackground(true, true, backgroundFeature = false, false, true, false),
        )
        assertFalse(
            HealthConnectStatus.canRequestBackground(true, true, true, false, true, backgroundGranted = true),
        )
        assertFalse(
            HealthConnectStatus.canRequestBackground(false, true, true, false, true, false),
        )
    }

    // --- Notification toggles ----------------------------------------------

    @Test
    fun notificationTogglesHaveStableKeysAndDefaults() {
        assertEquals(
            listOf("notifications_push", "notifications_focus", "notifications_tasks"),
            MoreSettings.Notification.entries.map { it.prefKey },
        )
        assertEquals(
            listOf("Push notifications", "Focus reminders", "Task due alerts"),
            MoreSettings.Notification.entries.map { it.label },
        )
        assertEquals(
            mapOf(
                MoreSettings.Notification.Push to true,
                MoreSettings.Notification.Focus to true,
                MoreSettings.Notification.TaskDue to false,
            ),
            MoreSettings.defaults(),
        )
    }
}
