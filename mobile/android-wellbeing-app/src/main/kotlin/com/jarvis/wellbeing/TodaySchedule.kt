package com.jarvis.wellbeing

import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter

/** Small, Android-free Today state so the display rules stay unit-testable. */
object TodaySchedule {
    private val LOCAL_TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

    class Slot(
        val id: String,
        val startsAt: String,
        val endsAt: String,
        val title: String,
        val type: String,
        val status: String,
        var actionable: Boolean = false,
    )

    fun visibleSlots(slots: List<Slot>, now: String): List<Slot> {
        for (slot in slots) {
            slot.actionable = slot.status == "planned" && slot.endsAt > now
        }
        return ArrayList(slots)
    }

    fun formatLocalTime(value: String, zone: ZoneId): String =
        OffsetDateTime.parse(value).atZoneSameInstant(zone).format(LOCAL_TIME)
}
