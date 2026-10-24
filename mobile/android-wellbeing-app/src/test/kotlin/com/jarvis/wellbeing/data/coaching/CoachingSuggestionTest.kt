package com.jarvis.wellbeing.data.coaching

import com.jarvis.wellbeing.data.conversation.ConversationClient
import com.jarvis.wellbeing.data.conversation.PendingSuggestion
import java.time.LocalDate
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The coaching view over `PendingSuggestion.parsed_data` (#179/#190): fields,
 * bell order, expiry, one-tap eligibility and the card's outcome list. There is
 * no parallel suggestion model — only typed accessors on the row the server
 * already sends.
 */
class CoachingSuggestionTest {
    private val today = LocalDate.parse("2026-10-20")

    @Test
    fun parsesCheckBackFieldsFromTheConversationPendingPayload() {
        val suggestion = pending(
            """
            {
              "id": "s1",
              "type": "coaching_check_back",
              "body_text": "You said “Run twice this week”. How did it go?",
              "parsed_data": {
                "task_id": "t1",
                "what": "Run twice this week",
                "due_at": "2026-10-19",
                "expires_at": "2026-10-20",
                "signal_kind": "task_overdue",
                "allowed_outcomes": ["done", "moved", "dropped"],
                "one_tap_done": true,
                "delivery": "priority_bell"
              },
              "created_at": "2026-10-20T07:00:00+00:00"
            }
            """.trimIndent(),
        )

        assertEquals(COACHING_CHECK_BACK, suggestion.type)
        val checkBack = CoachingCheckBack.from(suggestion)!!
        assertEquals("t1", checkBack.taskId)
        assertEquals("Run twice this week", checkBack.what)
        assertEquals(LocalDate.parse("2026-10-19"), checkBack.dueAt)
        assertEquals(today, checkBack.expiresAt)
        assertEquals("task_overdue", checkBack.signalKind)
        assertEquals("priority_bell", checkBack.delivery)
        assertEquals(
            listOf(DispositionOutcome.Done, DispositionOutcome.Dropped),
            checkBack.allowedOutcomes,
        )
        assertTrue(checkBack.canOneTapDone)
    }

    @Test
    fun aCheckBackWithoutATaskIdIsNotParsed() {
        val suggestion = pending(
            """{"id":"s1","type":"coaching_check_back","body_text":"x",
               "parsed_data":{"what":"y"},"created_at":"2026-10-20T07:00:00Z"}""",
        )
        assertNull(CoachingCheckBack.from(suggestion))
        assertNull(CoachingCardState.of(suggestion, today))
    }

    @Test
    fun doneIsOfferedOnlyWhenTheServerSaysOneTapDone() {
        val oneTap = checkBack(oneTapDone = true)
        assertEquals(DispositionOutcome.Done, oneTap.outcomes.first())
        assertTrue(oneTap.canOneTapDone)

        val twoTap = checkBack(oneTapDone = false)
        // The task needs the conversation to be marked done; only dropped is an
        // honest inline outcome.
        assertEquals(listOf(DispositionOutcome.Dropped), twoTap.outcomes)
        assertFalse(twoTap.canOneTapDone)
    }

    @Test
    fun aLegacyMovedWireIsNotOfferedAsAnOutcome() {
        // The server no longer sends moved, but an old payload (or a cached bell)
        // must not grow a third button just because it names one (ADR-0035).
        assertEquals(
            listOf(DispositionOutcome.Done, DispositionOutcome.Dropped),
            checkBack(oneTapDone = true, allowedWires = listOf("done", "moved", "dropped"))
                .allowedOutcomes,
        )
    }

    @Test
    fun anAbsentOutcomeListFallsBackToDoneAndDropped() {
        val suggestion = pending(
            """{"id":"s1","type":"coaching_check_back","body_text":"x",
                "parsed_data":{"task_id":"t1","what":"Run twice","one_tap_done":true},
                "created_at":"2026-10-20T07:00:00Z"}""",
        )
        assertEquals(
            listOf(DispositionOutcome.Done, DispositionOutcome.Dropped),
            CoachingCheckBack.from(suggestion)!!.allowedOutcomes,
        )
    }

    @Test
    fun theCardStateCarriesTheTaskAndNeverACount() {
        val card = CoachingCardState.of(
            suggestion = pending(
                """{"id":"s1","type":"coaching_check_back",
                    "body_text":"You said “Run twice”. How did it go?",
                    "parsed_data":{"task_id":"t1","what":"Run twice",
                      "due_at":"2026-10-19","expires_at":"2026-10-20",
                      "one_tap_done":true},
                    "created_at":"2026-10-20T07:00:00Z"}""",
            ),
            today = today,
        )
        assertNotNull(card)
        assertEquals("Check-back", card!!.typeLabel)
        assertEquals("Run twice", checkBack(oneTapDone = true).what)
        assertEquals("Due yesterday", card.contextLine)
        assertTrue(card.opensConversation)
        assertTrue(card.canNotNow)
        // The timing line is dates only: no score, streak or count anywhere.
        assertFalse(card.contextLine!!.any { it.isDigit() })
    }

    @Test
    fun bellOrderIsCheckBackThenCandidateThenOfferThenEverythingNewestFirst() {
        val suggestions = listOf(
            suggestion("task", "2026-10-20T09:00:00Z"),
            suggestion(COACHING_OFFER, "2026-10-20T08:00:00Z"),
            suggestion(COACHING_CANDIDATE, "2026-10-20T07:00:00Z"),
            suggestion(COACHING_CHECK_BACK, "2026-10-20T06:00:00Z"),
            suggestion(COACHING_CHECK_BACK, "2026-10-20T05:00:00Z"),
            suggestion("task", "2026-10-20T10:00:00Z"),
        )

        assertEquals(
            listOf(
                "check-back-2026-10-20T06:00:00Z",
                "check-back-2026-10-20T05:00:00Z",
                "candidate-2026-10-20T07:00:00Z",
                "offer-2026-10-20T08:00:00Z",
                "task-2026-10-20T10:00:00Z",
                "task-2026-10-20T09:00:00Z",
            ),
            bellOrder(suggestions).map { it.id },
        )
    }

    @Test
    fun theProvenanceLinePointsAtTasks() {
        assertEquals("from your tasks", coachingProvenance(COACHING_CHECK_BACK, null))
        assertEquals("from journal", coachingProvenance(COACHING_CANDIDATE, "source-1"))
        assertNull(coachingProvenance(COACHING_OFFER, null))
    }

    @Test
    fun aCheckBackHidesTheDayAfterItsExpiryButNotOnTheDay() {
        val agenda = listOf(
            suggestion(COACHING_CHECK_BACK, "2026-10-20T06:00:00Z", expiresAt = "2026-10-20"),
            suggestion(COACHING_CHECK_BACK, "2026-10-20T05:00:00Z", expiresAt = "2026-10-19"),
            suggestion(COACHING_CANDIDATE, "2026-10-20T07:00:00Z", expiresAt = "2026-10-19"),
            suggestion("task", "2026-10-20T09:00:00Z"),
        )

        assertEquals(
            listOf(
                "check-back-2026-10-20T06:00:00Z",
                "task-2026-10-20T09:00:00Z",
            ),
            bellAgenda(agenda, today).map { it.id },
        )
        assertTrue(checkBack(oneTapDone = true).isExpiredAt(today.plusDays(1)))
        assertFalse(checkBack(oneTapDone = true).isExpiredAt(today))
    }

    @Test
    fun candidateAndOfferParseTheirOwnFields() {
        val candidate = CoachingCandidate.from(
            pending(
                """{"id":"c1","type":"coaching_candidate","body_text":"You wrote: …",
                    "parsed_data":{"quote":"I should run more","what":"Run more",
                      "source_date":"2026-10-18","expires_at":"2026-11-01"},
                    "created_at":"2026-10-20T07:00:00Z"}""",
            ),
        )
        assertNotNull(candidate)
        assertEquals("I should run more", candidate!!.quote)
        assertEquals("Run more", candidate.what)
        assertEquals(LocalDate.parse("2026-10-18"), candidate.sourceDate)

        val offer = CoachingOffer.from(
            pending(
                """{"id":"o1","type":"coaching_offer","body_text":"Run in the mornings?",
                    "parsed_data":{"signal_kind":"timetable_gap","what":"Move the run",
                      "proposal":"Mornings","ref_type":"slot","ref_id":"slot-1",
                      "expires_at":"2026-10-27"},
                    "created_at":"2026-10-20T07:00:00Z"}""",
            ),
        )
        assertNotNull(offer)
        assertEquals("timetable_gap", offer!!.signalKind)
        assertEquals("slot-1", offer.refId)
        assertEquals(LocalDate.parse("2026-10-27"), offer.expiresAt)
    }

    @Test
    fun aNonCoachingRowHasNoCoachingView() {
        val task = suggestion("task", "2026-10-20T09:00:00Z")
        assertNull(CoachingItem.of(task))
        assertNull(CoachingCardState.of(task, today))
        assertFalse(isCoachingType(task.type))
        assertEquals(DEFAULT_RANK, coachingRank(task.type))
        assertEquals("task", coachingTypeLabel(task.type))
    }

    private fun checkBack(
        oneTapDone: Boolean,
        allowedWires: List<String> = listOf("done", "dropped"),
    ): CoachingCheckBack = CoachingCheckBack.from(
        pending(
            """{"id":"s1","type":"coaching_check_back","body_text":"x",
                "parsed_data":{"task_id":"t1","what":"Run twice",
                  "due_at":"2026-10-19","expires_at":"2026-10-20",
                  "allowed_outcomes":${allowedWires.joinToString(",", "[", "]") { "\"$it\"" }},
                  "one_tap_done":$oneTapDone},
                "created_at":"2026-10-20T07:00:00Z"}""",
        ),
    )!!

    private fun suggestion(
        type: String,
        createdAt: String,
        expiresAt: String? = null,
    ): PendingSuggestion = PendingSuggestion(
        id = "${type.removePrefix("coaching_").replace('_', '-')}-$createdAt",
        type = type,
        bodyText = "$type body",
        parsedData = buildMap {
            put("task_id", "t-${type.removePrefix("coaching_")}")
            put("what", "Run twice")
            expiresAt?.let { put("expires_at", it) }
        },
        createdAt = createdAt,
    )

    private fun pending(json: String): PendingSuggestion {
        val payload = JSONObject(
            """{"id":"conv","messages":[],"pending_suggestions":[$json]}""",
        )
        return ConversationClient.parsePending(payload).single()
    }
}
