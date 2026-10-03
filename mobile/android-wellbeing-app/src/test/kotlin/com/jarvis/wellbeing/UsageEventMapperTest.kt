package com.jarvis.wellbeing

import org.junit.Assert.assertEquals
import org.junit.Test

class UsageEventMapperTest {
    @Test
    fun mapsForegroundAndBackgroundEventsDroppingSystemPackages() {
        val events = listOf(
            WellbeingSync.UsageEvent(
                "com.example.reader", WellbeingSync.UsageEvent.TYPE_FOREGROUND, 1719424800000L,
            ),
            WellbeingSync.UsageEvent(
                "android", WellbeingSync.UsageEvent.TYPE_FOREGROUND, 1719424860000L,
            ),
            WellbeingSync.UsageEvent(
                "com.example.reader", WellbeingSync.UsageEvent.TYPE_BACKGROUND, 1719424920000L,
            ),
        )

        val actual = WellbeingSync.UsageEventMapper.toWellbeingPayload(events)
        val expected =
            """{"platform":"android","events":[{"event_type":"app_focused","app_package":"com.example.reader","occurred_at":"2024-06-26T18:00:00Z"},{"event_type":"app_blurred","app_package":"com.example.reader","occurred_at":"2024-06-26T18:02:00Z"}]}"""

        assertEquals(expected, actual)
    }
}
