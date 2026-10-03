package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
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

    @Test
    fun notificationKindsMapToTheirCategory() {
        assertEquals(MoreSettings.Notification.Focus, MoreSettings.categoryForKind("focus_checkin"))
        assertEquals(MoreSettings.Notification.Push, MoreSettings.categoryForKind("slot_lead"))
        assertEquals(MoreSettings.Notification.Push, MoreSettings.categoryForKind("slot_start"))
        assertEquals(MoreSettings.Notification.TaskDue, MoreSettings.categoryForKind("task_reminder"))
        assertEquals(MoreSettings.Notification.TaskDue, MoreSettings.categoryForKind("task_due"))
        assertNull(MoreSettings.categoryForKind("mystery_kind"))
        assertNull(MoreSettings.categoryForKind(null))
    }

    @Test
    fun gatingRespectsEachToggle() {
        // All categories on.
        val on = MoreSettings.Notification.entries.associateWith { true }
        assertTrue(MoreSettings.shouldDeliver("focus_checkin", on))
        assertTrue(MoreSettings.shouldDeliver("slot_lead", on))
        assertTrue(MoreSettings.shouldDeliver("task_due", on))

        // Focus off only: slot/task still deliver.
        val focusOff = on + (MoreSettings.Notification.Focus to false)
        assertFalse(MoreSettings.shouldDeliver("focus_checkin", focusOff))
        assertTrue(MoreSettings.shouldDeliver("slot_lead", focusOff))
        assertTrue(MoreSettings.shouldDeliver("task_due", focusOff))

        // Push off only: focus/task still deliver.
        val pushOff = on + (MoreSettings.Notification.Push to false)
        assertFalse(MoreSettings.shouldDeliver("slot_lead", pushOff))
        assertFalse(MoreSettings.shouldDeliver("slot_start", pushOff))
        assertTrue(MoreSettings.shouldDeliver("focus_checkin", pushOff))
        assertTrue(MoreSettings.shouldDeliver("task_reminder", pushOff))

        // Task due off only (its real default is false anyway).
        val taskOff = on + (MoreSettings.Notification.TaskDue to false)
        assertFalse(MoreSettings.shouldDeliver("task_due", taskOff))
        assertFalse(MoreSettings.shouldDeliver("task_reminder", taskOff))
        assertTrue(MoreSettings.shouldDeliver("focus_checkin", taskOff))
        assertTrue(MoreSettings.shouldDeliver("slot_lead", taskOff))
    }

    @Test
    fun unknownKindsAlwaysDeliver() {
        val allOff = MoreSettings.Notification.entries.associateWith { false }
        assertTrue(MoreSettings.shouldDeliver("mystery_kind", allOff))
        assertTrue(MoreSettings.shouldDeliver(null, allOff))
    }

    @Test
    fun missingToggleFallsBackToDefault() {
        // Push and Focus default on, TaskDue defaults off.
        assertTrue(MoreSettings.shouldDeliver("slot_lead", emptyMap()))
        assertTrue(MoreSettings.shouldDeliver("focus_checkin", emptyMap()))
        assertFalse(MoreSettings.shouldDeliver("task_due", emptyMap()))
    }
}
