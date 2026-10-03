package com.jarvis.wellbeing.ui.checkin

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Drives [FocusCheckinViewModel] with a fake [FocusCheckinApi] to prove the
 * load, mood selection, start/snooze posting, and failure paths.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class FocusCheckinViewModelTest {
    private val dispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    private val slot = FocusCheckin.Slot(
        id = "slot-1",
        title = "Deep work",
        startsAt = "2026-10-03T13:00:00+00:00",
        endsAt = "2026-10-03T14:30:00+00:00",
        tasks = listOf(FocusCheckin.Task("t1", "Review endpoints")),
    )

    private class FakeApi(
        var slot: FocusCheckin.Slot?,
        var failOnLoad: Boolean = false,
        var failOnPost: Boolean = false,
    ) : FocusCheckinApi {
        val turns = mutableListOf<String>()
        var snoozed: String? = null

        override suspend fun loadSlot(slotId: String): FocusCheckin.Slot {
            if (failOnLoad) throw FocusCheckinException("nope")
            return slot ?: throw FocusCheckinException("missing")
        }

        override suspend fun postTurn(message: String) {
            if (failOnPost) throw FocusCheckinException("post failed")
            turns += message
        }

        override suspend fun snooze(slotId: String) {
            snoozed = slotId
        }
    }

    @Test
    fun loadsSlotAndDefaultsToSteady() = runTest(dispatcher) {
        val vm = FocusCheckinViewModel("slot-1", FakeApi(slot))
        dispatcher.scheduler.advanceUntilIdle()

        val state = vm.state.value
        assertFalse(state.loading)
        assertEquals("Deep work", state.slot?.title)
        assertEquals(FocusCheckin.Mood.Steady, state.mood)
        assertNull(state.error)
    }

    @Test
    fun loadFailureSurfacesError() = runTest(dispatcher) {
        val vm = FocusCheckinViewModel("slot-1", FakeApi(slot, failOnLoad = true))
        dispatcher.scheduler.advanceUntilIdle()

        val state = vm.state.value
        assertFalse(state.loading)
        assertNotNull(state.error)
        assertNull(state.slot)
    }

    @Test
    fun selectMoodUpdatesState() = runTest(dispatcher) {
        val vm = FocusCheckinViewModel("slot-1", FakeApi(slot))
        dispatcher.scheduler.advanceUntilIdle()

        vm.selectMood(FocusCheckin.Mood.Energized)
        assertEquals(FocusCheckin.Mood.Energized, vm.state.value.mood)
    }

    @Test
    fun startFocusPostsMoodTurnAndCloses() = runTest(dispatcher) {
        val api = FakeApi(slot)
        val vm = FocusCheckinViewModel("slot-1", api)
        dispatcher.scheduler.advanceUntilIdle()

        vm.selectMood(FocusCheckin.Mood.Tired)
        vm.startFocus()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals(1, api.turns.size)
        assertTrue(api.turns[0].contains("tired"))
        assertTrue(api.turns[0].contains("Deep work"))
        assertTrue(vm.state.value.done)
        assertFalse(vm.state.value.submitting)
    }

    @Test
    fun snoozeSnoozesServerAndPostsTurn() = runTest(dispatcher) {
        val api = FakeApi(slot)
        val vm = FocusCheckinViewModel("slot-1", api)
        dispatcher.scheduler.advanceUntilIdle()

        vm.snooze()
        dispatcher.scheduler.advanceUntilIdle()

        assertEquals("slot-1", api.snoozed)
        assertEquals(1, api.turns.size)
        assertTrue(vm.state.value.done)
    }

    @Test
    fun startFailureKeepsScreenOpenWithError() = runTest(dispatcher) {
        val api = FakeApi(slot, failOnPost = true)
        val vm = FocusCheckinViewModel("slot-1", api)
        dispatcher.scheduler.advanceUntilIdle()

        vm.startFocus()
        dispatcher.scheduler.advanceUntilIdle()

        assertFalse(vm.state.value.done)
        assertNotNull(vm.state.value.error)
        assertFalse(vm.state.value.submitting)
    }

    @Test
    fun dismissClosesWithoutPosting() = runTest(dispatcher) {
        val api = FakeApi(slot)
        val vm = FocusCheckinViewModel("slot-1", api)
        dispatcher.scheduler.advanceUntilIdle()

        vm.dismiss()
        dispatcher.scheduler.advanceUntilIdle()

        assertTrue(vm.state.value.done)
        assertTrue(api.turns.isEmpty())
    }
}
