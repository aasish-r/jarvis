package com.jarvis.wellbeing.data.coaching

import java.time.LocalDate
import java.time.OffsetDateTime
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * `GET /api/coaching/device/today` and the state Today may render: the server's
 * snapshot when it is today's, the same local day's last snapshot when offline,
 * and nothing otherwise. Never yesterday labelled as today.
 */
class CoachingTodayTest {
    private val today = LocalDate.parse("2026-10-20")

    @Test
    fun parsesDayLineItemsAndDigest() {
        val snapshot = CoachingTodaySnapshot.parse(deviceToday())

        assertEquals(today, snapshot.date)
        assertEquals(OffsetDateTime.parse("2026-10-20T14:55:00+01:00"), snapshot.asOf)
        assertEquals("3 planned · 1 done", snapshot.dayLine?.line)
        assertEquals(2, snapshot.items.size)

        val block = snapshot.items.first()
        assertEquals(DispositionRefType.TimeBlock, block.refType)
        assertEquals("block-1", block.refId)
        assertEquals("Draft the brief", block.title)
        assertEquals(45, block.minutes)
        assertTrue(block.isUnresolved)
        assertTrue(block.canDispose)

        val done = snapshot.items.last()
        assertEquals(DispositionRefType.Task, done.refType)
        assertFalse(done.isUnresolved)
        assertFalse(done.canDispose)
        assertEquals(DispositionOutcome.Done.wire, done.disposition?.status)
        assertEquals(CommitmentReason.NoCue, done.disposition?.reason)

        assertEquals(1, snapshot.unresolved.size)
        assertEquals(1, snapshot.digest.pending.size)
        assertEquals("A late start", snapshot.digest.items.first().statement)
        assertEquals(CommitmentReason.NoCue, snapshot.digest.items.first().answerReason)
        assertEquals(3, snapshot.digest.cap)
    }

    @Test
    fun aCachedSnapshotRoundTripsSoTheOfflineReadKeepsItsShape() {
        val snapshot = CoachingTodaySnapshot.parse(deviceToday())
        val restored = CoachingTodaySnapshot.parse(snapshot.toJson())

        assertEquals(snapshot.date, restored.date)
        assertEquals(snapshot.asOf, restored.asOf)
        assertEquals(snapshot.dayLine?.line, restored.dayLine?.line)
        assertEquals(snapshot.items.size, restored.items.size)
        assertEquals(snapshot.items.first().refId, restored.items.first().refId)
        assertEquals(snapshot.digest.items.size, restored.digest.items.size)
        assertEquals(snapshot.digest.cap, restored.digest.cap)
    }

    @Test
    fun theDigestShowsAtMostItsCapAndKeepsOnlyPendingItemsAnswerable() {
        val digest = CoachingDigest(
            items = (1..5).map {
                CoachingDigestItem(
                    id = "d$it",
                    kind = "late_start",
                    statement = "Observation $it",
                    question = "Did this happen?",
                    status = if (it == 2) "answered" else "pending",
                    carriedFrom = null,
                    answerReason = null,
                )
            },
            cap = 3,
        )
        assertEquals(3, digest.visible.size)
        assertEquals(4, digest.pending.size)
        assertFalse(digest.isEmpty)
    }

    @Test
    fun aTodaysRemoteSnapshotRendersAndReplacesTheCache() {
        val remote = CoachingTodaySnapshot.parse(deviceToday())
        val state = todayCoachingState(
            remote = Result.success(remote),
            cached = null,
            today = today,
            offline = false,
        )
        assertTrue(state is CoachingTodayState.Ready)
        val ready = state as CoachingTodayState.Ready
        assertEquals(remote, ready.snapshot)
        assertFalse(ready.fromCache)
        assertFalse(ready.offline)
    }

    @Test
    fun aRemoteSnapshotForAnotherDayRendersNothing() {
        val remote = CoachingTodaySnapshot.parse(deviceToday())
        val state = todayCoachingState(
            remote = Result.success(remote),
            cached = remote,
            today = today.plusDays(1),
            offline = false,
        )
        assertEquals(CoachingTodayState.Hidden, state)
    }

    @Test
    fun anOfflineReadShowsOnlyTheSameLocalDaysSnapshot() {
        val cached = CoachingTodaySnapshot.parse(deviceToday())
        val sameDay = todayCoachingState(
            remote = Result.failure(IllegalStateException("offline")),
            cached = cached,
            today = today,
            offline = true,
        )
        assertTrue(sameDay is CoachingTodayState.Ready)
        assertTrue((sameDay as CoachingTodayState.Ready).fromCache)
        assertTrue(sameDay.offline)

        val yesterday = todayCoachingState(
            remote = Result.failure(IllegalStateException("offline")),
            cached = cached,
            today = today.plusDays(1),
            offline = true,
        )
        assertEquals(CoachingTodayState.Hidden, yesterday)
    }

    @Test
    fun noCacheAndNoRemoteRendersNothingQuietly() {
        assertEquals(
            CoachingTodayState.Hidden,
            todayCoachingState(
                remote = Result.failure(IllegalStateException("offline")),
                cached = null,
                today = today,
                offline = true,
            ),
        )
        assertEquals(
            CoachingTodayState.Hidden,
            todayCoachingState(
                remote = Result.success(null),
                cached = CoachingTodaySnapshot.parse(deviceToday()),
                today = today,
                offline = false,
            ),
        )
    }

    @Test
    fun anItemWithoutARefCannotBeDisposed() {
        val item = CoachingDayItem(
            refType = null,
            refId = "",
            title = "Something",
            status = "planned",
            minutes = null,
            disposition = null,
        )
        assertFalse(item.canDispose)
        assertEquals("planned", item.detailLine())
    }

    @Test
    fun anItemWithoutMinutesReadsOnlyItsStatus() {
        val item = CoachingDayItem(
            refType = DispositionRefType.Commitment,
            refId = "c1",
            title = "Run twice",
            status = "open",
            minutes = null,
            disposition = null,
        )
        assertEquals("open", item.detailLine())
        assertTrue(item.canDispose)
    }

    @Test
    fun aMalformedPayloadYieldsAnEmptySnapshotRatherThanFailing() {
        val snapshot = CoachingTodaySnapshot.parse(JSONObject("{}"))
        assertNull(snapshot.date)
        assertNull(snapshot.asOf)
        assertNull(snapshot.dayLine)
        assertTrue(snapshot.items.isEmpty())
        assertTrue(snapshot.digest.items.isEmpty())
        assertFalse(snapshot.isFor(today))
    }

    private fun deviceToday(): JSONObject = JSONObject(
        """
        {
          "date": "2026-10-20",
          "as_of": "2026-10-20T14:55:00+01:00",
          "day_line": {
            "date": "2026-10-20",
            "as_of": "2026-10-20T14:55:00+01:00",
            "line": "3 planned · 1 done",
            "zero": false,
            "segments": [{"kind":"planned","text":"3 planned"},{"kind":"done","text":"1 done"}]
          },
          "items": [
            {"ref_type":"time_block","ref_id":"block-1","title":"Draft the brief",
             "status":"planned","minutes":45,"disposition":null},
            {"ref_type":"task","ref_id":"task-1","title":"Send the deck",
             "status":"done","minutes":null,
             "disposition":{"status":"done","reason":"no-cue","note":"forgot"}}
          ],
          "digest": {
            "cap": 3,
            "items": [
              {"id":"d1","kind":"late_start","statement":"A late start",
               "question":"Did the morning run happen?","status":"pending",
               "carried_from":"2026-10-19","answer_reason":"no-cue"},
              {"id":"d2","kind":"gap","statement":"A gap after lunch",
               "question":"Was that rest?","status":"answered",
               "carried_from":null,"answer_reason":"capacity"}
            ]
          }
        }
        """.trimIndent(),
    )
}
