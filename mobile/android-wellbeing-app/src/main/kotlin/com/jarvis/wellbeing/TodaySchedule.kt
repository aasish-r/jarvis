package com.jarvis.wellbeing

import org.json.JSONArray
import org.json.JSONObject
import java.time.Duration
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.TextStyle
import java.util.Locale

/**
 * Small, Android-free Today state so the display rules stay unit-testable.
 *
 * Owns parsing of the `/api/planner/device/today` and `/api/planner/device/tasks`
 * payloads and the classification of calendar slots into the mockup's
 * Now / Upcoming sections. Tasks-due come from their own route (#141), each
 * carrying a life area, rather than being derived from `block_type == "task"`
 * slots. Nothing here touches Compose or the network;
 * [com.jarvis.wellbeing.TodayApi] only carries bytes.
 */
object TodaySchedule {
    private val LOCAL_TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")
    private val RANGE_TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("H:mm")

    class Slot(
        val id: String,
        val startsAt: String,
        val endsAt: String?,
        val title: String,
        val type: String,
        val status: String,
        var actionable: Boolean = false,
    )

    /**
     * One task due on the Today tab, read from `/planner/device/tasks` (#141).
     * [lifeArea] drives the work/personal chip; [id] is the task id, not a slot.
     */
    class Task(
        val id: String,
        val title: String,
        val lifeArea: String,
        val status: String = "confirmed",
        val priority: Int = 3,
    )

    /** The day split into the sections A2 renders. */
    class Today(
        val eyebrow: String,
        val now: Slot?,
        val upcoming: List<Slot>,
        val tasks: List<Task>,
    ) {
        val isEmpty: Boolean get() = now == null && upcoming.isEmpty() && tasks.isEmpty()
    }

    /**
     * Parse the device-today JSON. The route returns a bare array, but a
     * `{"slots": [...]}` wrapper is tolerated so an older server keeps working.
     * Unparseable rows are skipped quietly — one bad slot must not blank the day.
     */
    fun parse(payload: String): List<Slot> {
        val trimmed = payload.trim()
        if (trimmed.isEmpty()) return emptyList()
        val array: JSONArray = when {
            trimmed.startsWith("[") -> JSONArray(trimmed)
            trimmed.startsWith("{") -> JSONObject(trimmed).optJSONArray("slots") ?: JSONArray()
            else -> return emptyList()
        }
        val slots = ArrayList<Slot>(array.length())
        for (i in 0 until array.length()) {
            val row = array.optJSONObject(i) ?: continue
            val id = row.optString("id")
            val startsAt = row.optString("starts_at")
            if (id.isEmpty() || startsAt.isEmpty()) continue
            val endsAt = if (row.isNull("ends_at")) null else row.optString("ends_at").ifEmpty { null }
            slots.add(
                Slot(
                    id = id,
                    startsAt = startsAt,
                    endsAt = endsAt,
                    title = row.optString("title"),
                    type = row.optString("block_type", "focus"),
                    status = row.optString("status", "planned"),
                ),
            )
        }
        return slots
    }

    /**
     * Parse the device-tasks JSON. Like [parse], a bare array or a `{"tasks":
     * [...]}` wrapper both work, and unparseable rows are skipped quietly.
     */
    fun parseTasks(payload: String): List<Task> {
        val trimmed = payload.trim()
        if (trimmed.isEmpty()) return emptyList()
        val array: JSONArray = when {
            trimmed.startsWith("[") -> JSONArray(trimmed)
            trimmed.startsWith("{") -> JSONObject(trimmed).optJSONArray("tasks") ?: JSONArray()
            else -> return emptyList()
        }
        val tasks = ArrayList<Task>(array.length())
        for (i in 0 until array.length()) {
            val row = array.optJSONObject(i) ?: continue
            val id = row.optString("id")
            if (id.isEmpty()) continue
            val lifeArea = row.optString("life_area", "personal").ifEmpty { "personal" }
            tasks.add(
                Task(
                    id = id,
                    title = row.optString("title"),
                    lifeArea = lifeArea,
                    status = row.optString("status", "confirmed"),
                    priority = row.optInt("priority", 3),
                ),
            )
        }
        return tasks
    }

    /**
     * The calendar-only build kept for callers that only have the device-today
     * payload (the chat witness block). Tasks are derived from
     * `block_type == "task"` slots, as before the tasks route existed; the Today
     * tab uses the three-arg overload with the device tasks route (#143).
     */
    fun buildView(slots: List<Slot>, now: OffsetDateTime): Today {
        val legacyTasks = slots
            .filter { it.type == "task" && it.status != "done" && it.status != "cancelled" }
            .map { Task(id = it.id, title = it.title, lifeArea = "personal") }
        return buildView(slots, legacyTasks, now)
    }

    /**
     * Split [slots] into Now / Upcoming at [now] and attach the day's [tasks].
     *
     * The active slot is the in-progress one when the server marks it; otherwise
     * a planned slot whose window contains [now]. Upcoming is every planned slot
     * that starts later, soonest first. `block_type == "task"` slots are not
     * calendar blocks; the task list comes from the device tasks route instead.
     */
    fun buildView(slots: List<Slot>, tasks: List<Task>, now: OffsetDateTime): Today {
        val active = ArrayList<Slot>()
        val upcoming = ArrayList<Slot>()
        for (slot in slots) {
            if (slot.status == "done" || slot.status == "cancelled") continue
            if (slot.type == "task") continue
            val start = parseInstant(slot.startsAt)
            val end = slot.endsAt?.let { parseInstant(it) }
            when {
                slot.status == "in_progress" -> active.add(slot)
                start != null && !start.isAfter(now) && (end == null || end.isAfter(now)) ->
                    active.add(slot)
                start != null && start.isAfter(now) -> upcoming.add(slot)
            }
        }
        upcoming.sortBy { parseInstant(it.startsAt) }
        active.sortBy { parseInstant(it.startsAt) }
        return Today(
            eyebrow = dateEyebrow(now),
            now = active.firstOrNull(),
            upcoming = upcoming,
            tasks = tasks,
        )
    }

    /** "Saturday · October 3" — the page eyebrow from the mockup. */
    fun dateEyebrow(now: OffsetDateTime): String {
        val day = now.dayOfWeek.getDisplayName(TextStyle.FULL, Locale.getDefault())
        val month = now.month.getDisplayName(TextStyle.FULL, Locale.getDefault())
        return "$day · $month ${now.dayOfMonth}"
    }

    /**
     * One quiet narration line for a slot's top row, e.g.
     * "In progress · 30 min left", "Starting in 12 min", or "10:30".
     */
    fun statusLine(slot: Slot, now: OffsetDateTime): String {
        val start = parseInstant(slot.startsAt)
        val end = slot.endsAt?.let { parseInstant(it) }
        val left = end?.let { minutesBetween(now, it) }
        if (slot.status == "in_progress" || (start != null && !start.isAfter(now))) {
            return if (left != null && left > 0) {
                "In progress · $left min left"
            } else {
                "In progress"
            }
        }
        val untilStart = start?.let { minutesBetween(now, it) }
        return if (untilStart != null && untilStart > 0) {
            "Starting in $untilStart min"
        } else {
            end?.let { "Ends at ${it.atZoneSameInstant(now.offset).format(RANGE_TIME)}" } ?: "Upcoming"
        }
    }

    /**
     * The filter chip label for a tasks-due row: the life area, capitalized.
     * "personal" -> "Personal"; an unknown value passes through as-is.
     */
    fun taskChip(lifeArea: String): String {
        val normalized = lifeArea.trim()
        if (normalized.isEmpty()) return "Personal"
        return normalized.replaceFirstChar { it.uppercaseChar() }
    }

    /** "9:00 – 10:30" in the device's zone; a missing end collapses to the start. */
    fun formatRange(start: String, end: String?, zone: ZoneId): String {
        val startLocal = formatRangeTime(start, zone) ?: return ""
        val endLocal = end?.let { formatRangeTime(it, zone) }
        return if (endLocal == null) startLocal else "$startLocal – $endLocal"
    }

    fun formatLocalTime(value: String, zone: ZoneId): String =
        OffsetDateTime.parse(value).atZoneSameInstant(zone).format(LOCAL_TIME)

    private fun formatRangeTime(value: String, zone: ZoneId): String? =
        runCatching {
            OffsetDateTime.parse(value).atZoneSameInstant(zone).format(RANGE_TIME)
        }.getOrNull()

    private fun parseInstant(value: String): OffsetDateTime? =
        runCatching { OffsetDateTime.parse(value) }.getOrNull()

    private fun minutesBetween(from: OffsetDateTime, to: OffsetDateTime): Long =
        Duration.between(from, to).toMinutes()
}
