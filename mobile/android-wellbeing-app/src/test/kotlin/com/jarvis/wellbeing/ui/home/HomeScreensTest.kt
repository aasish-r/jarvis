package com.jarvis.wellbeing.ui.home

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class HomeScreensTest {
    @Test
    fun mapsScreensViewsAndSummaries() {
        val body = """{"screens":[
          [{"view_id":"fitness.weight_trend","props":{},"title":"Weight trend",
            "summary":{"title":"Weight trend","figure":"72.4 kg","line":"Down 0.3",
            "actions":[{"label":"Log weight","kind":"message","target":"Log my weight"},
                       {"label":"Open on web","kind":"open","target":"/health"}]}}],
          [{"view_id":"planner.dayCalendar","props":{},"title":"Day calendar"}]
        ]}"""
        val screens = HomeScreens.parse(body)
        assertEquals(2, screens.size)
        val first = screens[0][0]
        assertEquals("fitness.weight_trend", first.viewId)
        assertEquals("72.4 kg", first.summary.figure)
        assertEquals(2, first.summary.actions.size)
        // No summary from the server: the default card keeps the title.
        assertEquals("Day calendar", screens[1][0].summary.title)
    }

    @Test
    fun unreadableOrEmptyBodiesAreNoScreens() {
        assertTrue(HomeScreens.parse("not json").isEmpty())
        assertTrue(HomeScreens.parse("""{"screens":[]}""").isEmpty())
        assertTrue(HomeScreens.parse("""{"screens":[[{"props":{}}]]}""").isEmpty())
    }
}
