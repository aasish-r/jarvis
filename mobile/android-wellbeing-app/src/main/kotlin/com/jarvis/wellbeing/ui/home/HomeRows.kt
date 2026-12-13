package com.jarvis.wellbeing.ui.home

import com.jarvis.wellbeing.TodaySchedule
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.Locale

/** How a Home row reads after the owner acted on it (#577 AC3, AC4). */
enum class RowMark { Open, Done, Skipped }

/** One entry of a row's ⋯ menu, in menu order. */
enum class RowAction(val label: String) {
    OpenDetails("Open details"),
    Skip("Skip"),
    Restore("Restore"),
    MoveLater("Move later"),
    Delete("Delete"),
}

/** One row of Home screen 1: complete circle, title, meta, ⋯ menu. */
data class HomeRow(
    val id: String,
    val title: String,
    val meta: String,
    val mark: RowMark,
) {
    val menu: List<RowAction> get() = HomeRows.menuFor(mark)
}

/**
 * Android-free rules for Home screen 1, Today (#577): the heading, the "Next"
 * line from the calendar, and one list of today's tasks whose rows keep their
 * place when completed or skipped.
 */
object HomeRows {
    private val HEADING_DATE: DateTimeFormatter = DateTimeFormatter.ofPattern("EEE d MMM", Locale.ENGLISH)
    private val TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")

    /** "Today · Sun 13 Dec". */
    fun heading(date: LocalDate): String = "Today · ${date.format(HEADING_DATE)}"

    /**
     * Today's task rows. [marks] are this session's completions and skips, so a
     * row is crossed off or dimmed in place instead of jumping away; [hidden]
     * holds rows deleted (until Undo) or moved later.
     */
    fun rows(
        tasks: List<TodaySchedule.Task>,
        marks: Map<String, RowMark>,
        hidden: Set<String>,
    ): List<HomeRow> = tasks
        .filter { it.id !in hidden }
        .map { task ->
            val mark = marks[task.id] ?: markOf(task.status)
            HomeRow(id = task.id, title = task.title, meta = meta(task, mark), mark = mark)
        }

    /** The server status as a mark: done and skipped rows arrive marked. */
    fun markOf(status: String): RowMark = when (status) {
        "done", "completed" -> RowMark.Done
        "skipped" -> RowMark.Skipped
        else -> RowMark.Open
    }

    /** "Personal", "Work · Started", "Personal · Skipped". */
    fun meta(task: TodaySchedule.Task, mark: RowMark): String {
        val area = task.lifeArea.replaceFirstChar { it.titlecase(Locale.ENGLISH) }
        val suffix = when {
            mark == RowMark.Skipped -> "Skipped"
            mark == RowMark.Done -> "Done"
            task.status == "in_progress" || task.status == "started" -> "Started"
            else -> null
        }
        return if (suffix == null) area else "$area · $suffix"
    }

    /** Skip lives only here; a skipped row offers Restore instead (AC4). */
    fun menuFor(mark: RowMark): List<RowAction> = when (mark) {
        RowMark.Open -> listOf(RowAction.OpenDetails, RowAction.Skip, RowAction.MoveLater, RowAction.Delete)
        RowMark.Skipped -> listOf(RowAction.OpenDetails, RowAction.Restore, RowAction.Delete)
        RowMark.Done -> listOf(RowAction.OpenDetails, RowAction.Delete)
    }

    /** "Next: Call home 19:30 to 20:00", or null when nothing is ahead today. */
    fun nextLine(upcoming: List<TodaySchedule.Slot>, now: OffsetDateTime, zone: ZoneId): String? {
        val next = upcoming
            .mapNotNull { slot ->
                val start = runCatching { OffsetDateTime.parse(slot.startsAt) }.getOrNull() ?: return@mapNotNull null
                if (start.isBefore(now)) null else slot to start
            }
            .minByOrNull { it.second }
            ?: return null
        val (slot, start) = next
        val startText = start.atZoneSameInstant(zone).format(TIME)
        val end = slot.endsAt?.let { runCatching { OffsetDateTime.parse(it) }.getOrNull() }
        return if (end == null) {
            "Next: ${slot.title} $startText"
        } else {
            "Next: ${slot.title} $startText to ${end.atZoneSameInstant(zone).format(TIME)}"
        }
    }
}
