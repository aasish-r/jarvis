package com.jarvis.wellbeing.data.conversation

import com.jarvis.wellbeing.TodaySchedule
import java.time.OffsetDateTime
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pure-logic coverage for the transcript's display rules (mockup A1/B1/B3):
 * the opening witness copy, day dividers, quick-action prompts, and the
 * action-chip labels.
 */
class TranscriptFormatTest {

    private fun slot(
        id: String,
        title: String,
        type: String = "focus",
        status: String = "planned",
        startsAt: String = "2026-10-03T14:00:00+00:00",
        endsAt: String? = "2026-10-03T15:30:00+00:00",
    ) = TodaySchedule.Slot(id, startsAt, endsAt, title, type, status)

    private fun at(value: String) = OffsetDateTime.parse(value)

    @Test
    fun greetingTracksTheTimeOfDayAndOptionalName() {
        assertEquals(
            "Good morning.",
            TranscriptFormat.greetingFor(at("2026-10-03T08:00:00+00:00")),
        )
        assertEquals(
            "Good afternoon, Aasish.",
            TranscriptFormat.greetingFor(at("2026-10-03T14:00:00+00:00"), "Aasish"),
        )
        assertEquals(
            "Good evening, Aasish.",
            TranscriptFormat.greetingFor(at("2026-10-03T18:42:00+00:00"), "Aasish"),
        )
        // A blank name is treated as absent, not rendered as an empty comma.
        assertEquals(
            "Good evening.",
            TranscriptFormat.greetingFor(at("2026-10-03T18:42:00+00:00"), "   "),
        )
    }

    @Test
    fun emptyDayHasNoNarrationAndKeepsTheEmptyState() {
        val now = at("2026-10-03T18:42:00+00:00")
        val day = TodaySchedule.buildView(emptyList(), now)
        val opening = TranscriptFormat.openingWitness(day, now, "Aasish")

        assertEquals("Saturday · October 3", opening.eyebrow)
        assertEquals("Good evening, Aasish.", opening.greeting)
        assertNull(opening.narration)
        assertNull(opening.affirmation)
    }

    @Test
    fun narrationCountsBlocksAndTasksInEffortLanguage() {
        val now = at("2026-10-03T18:42:00+00:00")
        val day = TodaySchedule.buildView(
            listOf(
                slot("t1", "Call amma", type = "task", endsAt = null),
                slot("t2", "Pay the bill", type = "task", endsAt = null),
                slot("u1", "Team standup", startsAt = "2026-10-03T19:00:00+00:00"),
            ),
            now,
        )
        val opening = TranscriptFormat.openingWitness(day, now)
        assertEquals("One block is on your calendar. 2 tasks are due.", opening.narration)
        assertEquals("You're carrying what matters.", opening.affirmation)
    }

    @Test
    fun inProgressBlockLandsInTheNarration() {
        val now = at("2026-10-03T14:30:00+00:00")
        val day = TodaySchedule.buildView(
            listOf(slot("n1", "Deep work — API redesign", status = "in_progress")),
            now,
        )
        val opening = TranscriptFormat.openingWitness(day, now)
        assertEquals(
            "One block is on your calendar. Right now: Deep work — API redesign.",
            opening.narration,
        )
        assertEquals("That's a good amount of day.", opening.affirmation)
    }

    @Test
    fun dayDividerLabelsTodayVersusAnotherDay() {
        val now = at("2026-10-03T18:42:00+00:00")
        assertEquals(
            "Today · 6:42 pm",
            TranscriptFormat.dayDividerLabel(at("2026-10-03T18:42:00+00:00"), now),
        )
        assertEquals(
            "Oct 2 · 9:05 am",
            TranscriptFormat.dayDividerLabel(at("2026-10-02T09:05:00+00:00"), now),
        )
    }

    @Test
    fun dayDividerNeededOnFirstTurnAndOnADayChangeOnly() {
        val first = at("2026-10-03T09:00:00+00:00")
        val sameDayLater = at("2026-10-03T18:00:00+00:00")
        val nextDay = at("2026-10-04T08:00:00+00:00")

        assertTrue(TranscriptFormat.needsDayDivider(first, null))
        assertFalse(TranscriptFormat.needsDayDivider(sameDayLater, first))
        assertTrue(TranscriptFormat.needsDayDivider(nextDay, sameDayLater))
    }

    @Test
    fun actionChipLabelsMirrorTheWeb() {
        val undoable = ConversationAction("a1", "logged water", "applied", undoable = true)
        assertEquals("Undo logged water", TranscriptFormat.undoLabel(undoable))

        val added = ConversationAction("a2", "Task added", "applied", undoable = false)
        assertEquals("task added applied", TranscriptFormat.appliedLabel(added))

        val undone = ConversationAction("a3", "Water", "undone", undoable = false)
        assertEquals("water undone", TranscriptFormat.appliedLabel(undone))
    }

    @Test
    fun promptsLeadWithWhatTheTimeOfDayAsks() {
        assertEquals(
            "Plan my day",
            TranscriptFormat.promptsFor(at("2026-10-04T07:10:00+00:00")).first(),
        )
        assertEquals(
            "What's next?",
            TranscriptFormat.promptsFor(at("2026-10-03T13:00:00+00:00")).first(),
        )
        // Every seeded prompt survives exactly once, whichever leads.
        val prompts = TranscriptFormat.promptsFor(at("2026-10-04T07:10:00+00:00"))
        assertEquals(TranscriptFormat.DEFAULT_PROMPTS.toSet(), prompts.toSet())
        assertEquals(prompts.size, prompts.toSet().size)
    }

    @Test
    fun parseCreatedAtToleratesMissingAndMalformedValues() {
        assertEquals(
            at("2026-10-03T18:42:00+00:00"),
            TranscriptFormat.parseCreatedAt("2026-10-03T18:42:00+00:00"),
        )
        assertNull(TranscriptFormat.parseCreatedAt(null))
        assertNull(TranscriptFormat.parseCreatedAt(""))
        assertNull(TranscriptFormat.parseCreatedAt("not-a-date"))
    }
}
