package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.OffsetDateTime
import java.time.ZoneId

class TodayScheduleTest {
    private val now = OffsetDateTime.parse("2026-10-03T10:15:00Z")

    private fun slot(
        id: String,
        start: String = "2026-10-03T10:00:00Z",
        end: String? = "2026-10-03T10:30:00Z",
        title: String = "Write",
        type: String = "focus",
        status: String = "planned",
    ) = TodaySchedule.Slot(id, start, end, title, type, status)

    @Test
    fun parseReadsBareArrayAndWrapper() {
        val bare = TodaySchedule.parse(
            """[{"id":"a","title":"Write","starts_at":"2026-10-03T10:00:00Z",""" +
                """"ends_at":"2026-10-03T10:30:00Z","block_type":"focus","status":"planned"}]""",
        )
        assertEquals(1, bare.size)
        assertEquals("a", bare[0].id)
        assertEquals("focus", bare[0].type)

        val wrapped = TodaySchedule.parse("""{"slots":[{"id":"b","starts_at":"2026-10-03T11:00:00Z"}]}""")
        assertEquals(1, wrapped.size)
        assertEquals("b", wrapped[0].id)
        assertNull(wrapped[0].endsAt)
        assertEquals("planned", wrapped[0].status)
    }

    @Test
    fun parseSkipsRowsWithoutAnIdOrStart() {
        val slots = TodaySchedule.parse(
            """[{"id":"","starts_at":"2026-10-03T11:00:00Z"},""" +
                """{"id":"b"},{"id":"c","starts_at":"2026-10-03T12:00:00Z"}]""",
        )
        assertEquals(listOf("c"), slots.map { it.id })
    }

    @Test
    fun parseToleratesGarbageQuietly() {
        assertTrue(TodaySchedule.parse("").isEmpty())
        assertTrue(TodaySchedule.parse("not json").isEmpty())
    }

    @Test
    fun buildViewSplitsNowUpcomingAndTasks() {
        val slots = listOf(
            slot("past", start = "2026-10-03T09:00:00Z", end = "2026-10-03T09:30:00Z"),
            slot("now", start = "2026-10-03T10:00:00Z", end = "2026-10-03T10:30:00Z"),
            slot("later", start = "2026-10-03T11:00:00Z", end = "2026-10-03T11:30:00Z"),
            slot("done", status = "done"),
            slot("cancelled", start = "2026-10-03T12:00:00Z", status = "cancelled"),
        )
        val tasks = listOf(
            TodaySchedule.Task("t1", "Ship the report", "work"),
            TodaySchedule.Task("t2", "Call mum", "personal"),
        )

        val view = TodaySchedule.buildView(slots, tasks, now)

        assertEquals("now", view.now?.id)
        assertEquals(listOf("later"), view.upcoming.map { it.id })
        assertEquals(listOf("t1", "t2"), view.tasks.map { it.id })
    }

    @Test
    fun buildViewKeepsTaskSlotsOutOfTheCalendar() {
        // A `task` block_type slot is a tasks-due entry, not a calendar block: it
        // never lands in Now/Upcoming regardless of its clock time (#143).
        val view = TodaySchedule.buildView(
            listOf(slot("task-slot", start = "2026-10-03T18:00:00Z", end = null, type = "task")),
            emptyList(),
            now,
        )

        assertNull(view.now)
        assertTrue(view.upcoming.isEmpty())
        assertTrue(view.tasks.isEmpty())
    }

    @Test
    fun twoArgBuildViewDerivesLegacyTaskSlots() {
        // Kept for the chat witness, which only has the device-today payload.
        val view = TodaySchedule.buildView(
            listOf(slot("task-slot", start = "2026-10-03T18:00:00Z", end = null, type = "task")),
            now,
        )
        assertEquals(listOf("task-slot"), view.tasks.map { it.id })
        assertTrue(view.upcoming.isEmpty())
    }

    @Test
    fun parseTaskBoardReadsTaskLifeAreaAndDefaults() {
        val tasks = TodaySchedule.parseTaskBoard(
            """[{"id":"t1","title":"Ship the report","life_area":"work","priority":1,"status":"confirmed"},""" +
                """{"id":"t2","title":"Call mum"}]""",
        ).tasks
        assertEquals(2, tasks.size)
        assertEquals("work", tasks[0].lifeArea)
        assertEquals(1, tasks[0].priority)
        assertEquals("personal", tasks[1].lifeArea)
        assertEquals("confirmed", tasks[1].status)
        assertEquals(3, tasks[1].priority)
    }

    @Test
    fun parseTaskBoardToleratesWrapperAndGarbage() {
        val wrapped = TodaySchedule.parseTaskBoard("""{"tasks":[{"id":"t1","title":"x"}]}""")
        assertEquals(listOf("t1"), wrapped.tasks.map { it.id })
        assertTrue(TodaySchedule.parseTaskBoard("").tasks.isEmpty())
        assertTrue(TodaySchedule.parseTaskBoard("not json").tasks.isEmpty())
        assertTrue(TodaySchedule.parseTaskBoard("""[{"title":"no id"}]""").tasks.isEmpty())
    }

    @Test
    fun taskChipCapitalizesTheLifeArea() {
        assertEquals("Work", TodaySchedule.taskChip("work"))
        assertEquals("Personal", TodaySchedule.taskChip("personal"))
        assertEquals("Personal", TodaySchedule.taskChip(""))
    }

    @Test
    fun buildViewPrefersServerInProgressAndSortsUpcoming() {
        val slots = listOf(
            slot("later", start = "2026-10-03T11:00:00Z", end = "2026-10-03T11:30:00Z"),
            slot("live", start = "2026-10-03T09:00:00Z", end = "2026-10-03T09:30:00Z", status = "in_progress"),
            slot("soon", start = "2026-10-03T10:30:00Z", end = "2026-10-03T11:00:00Z"),
        )

        val view = TodaySchedule.buildView(slots, emptyList(), now)

        assertEquals("live", view.now?.id)
        assertEquals(listOf("soon", "later"), view.upcoming.map { it.id })
    }

    @Test
    fun buildViewHasNothingToShowWhenOnlyPastSlots() {
        val view = TodaySchedule.buildView(
            listOf(slot("past", start = "2026-10-03T08:00:00Z", end = "2026-10-03T08:30:00Z")),
            emptyList(),
            now,
        )
        assertNull(view.now)
        assertTrue(view.upcoming.isEmpty())
        assertTrue(view.tasks.isEmpty())
        assertTrue(view.isEmpty)
    }

    @Test
    fun buildViewIsNotEmptyWhenOnlyTasksRemain() {
        val view = TodaySchedule.buildView(
            emptyList(),
            listOf(TodaySchedule.Task("t1", "Buy milk", "personal")),
            now,
        )
        assertTrue(view.now == null && view.upcoming.isEmpty())
        assertFalse(view.isEmpty)
    }

    @Test
    fun statusLineNarratesTimeLeftForTheActiveSlot() {
        assertEquals(
            "In progress · 15 min left",
            TodaySchedule.statusLine(
                slot("now", start = "2026-10-03T10:00:00Z", end = "2026-10-03T10:30:00Z"),
                now,
            ),
        )
        assertEquals(
            "Starting in 45 min",
            TodaySchedule.statusLine(
                slot("later", start = "2026-10-03T11:00:00Z", end = "2026-10-03T11:30:00Z"),
                now,
            ),
        )
    }

    @Test
    fun dateEyebrowReadsAsAWeekdayAndMonth() {
        assertEquals(
            "Saturday · October 3",
            TodaySchedule.dateEyebrow(OffsetDateTime.parse("2026-10-03T10:15:00Z")),
        )
    }

    @Test
    fun formatRangeUsesTheRequestedZone() {
        assertEquals(
            "15:30 – 16:00",
            TodaySchedule.formatRange(
                "2026-08-29T10:00:00Z",
                "2026-08-29T10:30:00Z",
                ZoneId.of("Asia/Kolkata"),
            ),
        )
        assertEquals(
            "9:00",
            TodaySchedule.formatRange("2026-08-29T03:30:00Z", null, ZoneId.of("Asia/Kolkata")),
        )
    }

    @Test
    fun formatLocalTimeConvertsToTheRequestedZone() {
        assertEquals(
            "15:30",
            TodaySchedule.formatLocalTime("2026-08-29T10:00:00Z", ZoneId.of("Asia/Kolkata")),
        )
        assertEquals(
            "06:00",
            TodaySchedule.formatLocalTime("2026-08-29T10:00:00+00:00", ZoneId.of("America/New_York")),
        )
    }

    // --- Device tasks envelope: tasks + quota cards (#279) ----------------

    @Test
    fun parseTaskBoardReadsTheEnvelopeTasksAndQuotaCards() {
        val board = TodaySchedule.parseTaskBoard(
            """{"tasks":[{"id":"t1","title":"Ship the report","life_area":"work"}],""" +
                """"quotas":[{"series_id":"q1","title":"Work out",""" +
                """"progress_label":"1 of 3 this week · 2 left",""" +
                """"cadence_label":"3 times a week","remaining":2,"met":false}],""" +
                """"extra":"ignored"}""",
        )

        assertEquals(listOf("t1"), board.tasks.map { it.id })
        assertEquals(listOf("q1"), board.quotas.map { it.seriesId })
        assertEquals("Work out", board.quotas[0].title)
        assertEquals("1 of 3 this week · 2 left", board.quotas[0].progressLabel)
        assertEquals("3 times a week", board.quotas[0].cadenceLabel)
    }

    @Test
    fun parseTaskBoardStillReadsALegacyBareArrayAndAMissingQuotaList() {
        val bare = TodaySchedule.parseTaskBoard("""[{"id":"t1","title":"x"}]""")
        assertEquals(listOf("t1"), bare.tasks.map { it.id })
        assertTrue(bare.quotas.isEmpty())

        val tasksOnly = TodaySchedule.parseTaskBoard("""{"tasks":[{"id":"t2","title":"y"}]}""")
        assertEquals(listOf("t2"), tasksOnly.tasks.map { it.id })
        assertTrue(tasksOnly.quotas.isEmpty())

        val empty = TodaySchedule.parseTaskBoard("not json")
        assertTrue(empty.tasks.isEmpty())
        assertTrue(empty.quotas.isEmpty())
    }

    @Test
    fun parseTaskBoardSkipsMalformedQuotaRowsQuietly() {
        val board = TodaySchedule.parseTaskBoard(
            """{"tasks":[],"quotas":[{"title":"no series id"},null,""" +
                """{"series_id":"q1","title":"Run",""" +
                """"progress_label":"2 of 3 this week · 1 left",""" +
                """"cadence_label":"3 times a week"}]}""",
        )

        assertEquals(listOf("q1"), board.quotas.map { it.seriesId })
        assertEquals("2 of 3 this week · 1 left", board.quotas[0].progressLabel)
    }

    @Test
    fun buildViewAttachesQuotaCardsAndCountsThemForEmptiness() {
        val quota = TodaySchedule.Quota(
            seriesId = "q1",
            title = "Work out",
            progressLabel = "1 of 3 this week · 2 left",
            cadenceLabel = "3 times a week",
        )

        val view = TodaySchedule.buildView(emptyList(), emptyList(), listOf(quota), now)

        assertEquals(listOf("q1"), view.quotas.map { it.seriesId })
        assertNull(view.now)
        assertTrue(view.upcoming.isEmpty())
        assertTrue(view.tasks.isEmpty())
        assertFalse(view.isEmpty)
    }

    @Test
    fun legacyBuildViewOverloadsCarryNoQuotas() {
        // The chat witness and the offline cache pass no quota cards: quotas are
        // live derived state and are never cached (ADR-0031).
        assertTrue(TodaySchedule.buildView(emptyList(), emptyList(), now).quotas.isEmpty())
        assertTrue(TodaySchedule.buildView(emptyList(), now).quotas.isEmpty())
    }

    @Test
    fun quotaLogPostsToTheDeviceSeriesRoute() {
        // The wire is pinned here because the Today tab's log gesture is the
        // only writer on this route (#279); the day is the server's today.
        assertEquals("/api/planner/device/quota/abc/log", TodayApi.quotaLogPath("abc"))
        assertEquals("{}", TodayApi.QUOTA_LOG_BODY)
    }

    @Test
    fun homeRowWritesUseTheDeviceTokenTaskRoutes() {
        // #577: the phone's Home rows write through /api/tasks with the device token.
        assertEquals("/api/tasks/t%2F1/complete", TodayApi.taskPath("t/1", "complete"))
        assertEquals("/api/tasks/abc/restore", TodayApi.taskPath("abc", "restore"))
        assertEquals("/api/tasks/abc", TodayApi.taskPath("abc"))
        assertEquals("/api/planner/device/home-tasks", TodayApi.HOME_TASKS_PATH)
    }
}
