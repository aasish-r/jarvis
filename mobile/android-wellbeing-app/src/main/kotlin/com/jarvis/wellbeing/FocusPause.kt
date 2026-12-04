package com.jarvis.wellbeing

import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.LocalDateTime
import java.time.OffsetDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import kotlin.math.max

/**
 * The pause during focus (#557), the Android-free half.
 *
 * While a focus block runs (a planned block's window, or a focus session the
 * owner started), opening a tracked app shows a pause that asks "What pulled
 * you here?". Outside a focus window nothing pauses and nothing is asked.
 *
 * The phone decides offline from a cached copy of `GET /api/mental/pause/context`
 * so the pause never waits on the network. This object holds that cache's
 * shape, the window and decision rules, the open grant ("Open <app> for 5 min")
 * and the wire format of `POST /api/mental/pause`. The watcher service, the
 * overlay window and the HTTP client sit on top of it.
 */
object FocusPause {
    /** Prefs keys, in the app's one `jarvis_wellbeing` file. */
    const val PREF_CONTEXT = "focus_pause_context"
    const val PREF_CONTEXT_AT = "focus_pause_context_at"
    const val PREF_OPEN_GRANTS = "focus_pause_open_grants"

    /** How long an app opens after a pause when the server does not say. */
    const val DEFAULT_OPEN_MINUTES = 5

    /** Start watching this early when a window is about to begin. */
    const val ARM_LEAD_MS: Long = 15L * 60L * 1000L

    // --- The cached context ---------------------------------------------------

    /** A focus window the phone may pause in. Instants are epoch milliseconds. */
    data class Window(
        val timeBlockId: String,
        val title: String,
        val startsAtMs: Long,
        val endsAtMs: Long,
        /** `planned` (a focus block's window) or `session` (started live). */
        val source: String,
    ) {
        fun contains(nowMs: Long): Boolean = nowMs in startsAtMs until endsAtMs
    }

    /** A tracked Android app and the server's verdict on whether it pauses. */
    data class TrackedApp(
        val packageName: String,
        val label: String,
        /** False when the owner switched the pause off or marked the app as work. */
        val pauses: Boolean,
    )

    /** What the phone knows about focus right now, cached from the server. */
    data class Context(
        val windows: List<Window>,
        val change: String?,
        val shortcuts: List<String>,
        val tracked: List<TrackedApp>,
        val openMinutes: Int,
    )

    /**
     * Parse `GET /api/mental/pause/context`. The running window is folded into
     * [Context.windows] so one list answers "is a block running now?"; web items
     * are dropped (Chrome pauses sites, the phone pauses apps).
     */
    fun parseContext(json: String): Context {
        val root = JSONObject(json)
        val windows = LinkedHashMap<String, Window>()
        root.optJSONObject("running")?.let { parseWindow(it) }?.let { windows[it.timeBlockId] = it }
        val list = root.optJSONArray("windows") ?: JSONArray()
        for (i in 0 until list.length()) {
            val window = list.optJSONObject(i)?.let { parseWindow(it) } ?: continue
            windows.putIfAbsent(window.timeBlockId, window)
        }
        val tracked = ArrayList<TrackedApp>()
        val items = root.optJSONArray("tracked") ?: JSONArray()
        for (i in 0 until items.length()) {
            val item = items.optJSONObject(i) ?: continue
            if (item.optString("kind") != "android") continue
            val pkg = item.optStringOrNull("app_package") ?: continue
            tracked.add(
                TrackedApp(
                    packageName = pkg,
                    label = item.optStringOrNull("label") ?: pkg,
                    pauses = item.optBoolean("pauses", false),
                ),
            )
        }
        val shortcuts = ArrayList<String>()
        val labels = root.optJSONArray("shortcuts") ?: JSONArray()
        for (i in 0 until labels.length()) {
            val label = labels.optString(i).trim()
            if (label.isNotEmpty() && label !in shortcuts) shortcuts.add(label)
        }
        val openMinutes = root.optInt("open_minutes", DEFAULT_OPEN_MINUTES)
        return Context(
            windows = windows.values.sortedBy { it.startsAtMs },
            change = root.optStringOrNull("change")?.trim()?.takeIf { it.isNotEmpty() },
            shortcuts = shortcuts.take(3),
            tracked = tracked,
            openMinutes = if (openMinutes > 0) openMinutes else DEFAULT_OPEN_MINUTES,
        )
    }

    private fun parseWindow(item: JSONObject): Window? {
        val id = item.optStringOrNull("time_block_id") ?: return null
        val start = parseInstantMs(item.optStringOrNull("starts_at")) ?: return null
        val end = parseInstantMs(item.optStringOrNull("ends_at")) ?: return null
        if (end <= start) return null
        return Window(
            timeBlockId = id,
            title = item.optStringOrNull("title")?.trim()?.takeIf { it.isNotEmpty() } ?: "Focus",
            startsAtMs = start,
            endsAtMs = end,
            source = item.optStringOrNull("source") ?: "planned",
        )
    }

    /** ISO-8601 with an offset or `Z`; a bare timestamp is read as UTC. */
    fun parseInstantMs(value: String?): Long? {
        if (value.isNullOrBlank()) return null
        return runCatching { OffsetDateTime.parse(value).toInstant().toEpochMilli() }
            .recoverCatching { LocalDateTime.parse(value).toInstant(ZoneOffset.UTC).toEpochMilli() }
            .getOrNull()
    }

    // --- Windows --------------------------------------------------------------

    /** The window running at [nowMs] (start inclusive, end exclusive), or null. */
    fun activeWindow(context: Context?, nowMs: Long): Window? =
        context?.windows?.firstOrNull { it.contains(nowMs) }

    /** The next window that starts after [nowMs], or null. */
    fun nextWindow(context: Context?, nowMs: Long): Window? =
        context?.windows?.filter { it.startsAtMs > nowMs }?.minByOrNull { it.startsAtMs }

    /** Whole minutes left in [window], rounded up, never below zero. */
    fun minutesLeft(window: Window, nowMs: Long): Int {
        val ms = window.endsAtMs - nowMs
        if (ms <= 0) return 0
        return ((ms + 59_999L) / 60_000L).toInt()
    }

    /** What the watcher should be doing at [nowMs]. */
    enum class Mode {
        /** A window is running: watch the foreground app. */
        WATCH,

        /** A window starts within [ARM_LEAD_MS]: stay up, but do not watch yet. */
        ARM,

        /** Nothing soon: the watcher stops (cheap: it only runs around windows). */
        IDLE,
    }

    fun mode(context: Context?, nowMs: Long, leadMs: Long = ARM_LEAD_MS): Mode {
        if (activeWindow(context, nowMs) != null) return Mode.WATCH
        val next = nextWindow(context, nowMs) ?: return Mode.IDLE
        return if (next.startsAtMs - nowMs <= leadMs) Mode.ARM else Mode.IDLE
    }

    // --- The decision ---------------------------------------------------------

    /** Why the phone did not pause. */
    enum class Quiet { NO_CONTEXT, NO_WINDOW, NO_APP, OWN_APP, NOT_TRACKED, PAUSE_OFF, OPEN }

    sealed interface Decision {
        data class Pause(val window: Window, val app: TrackedApp, val minutesLeft: Int) : Decision

        data class Stay(val reason: Quiet) : Decision
    }

    /**
     * Should opening [foregroundPackage] at [nowMs] pause? The focus window is
     * checked first: outside one nothing pauses, whatever the app (AC9). Inside
     * one only a tracked app the server says pauses (pause on, not marked as
     * work), and only when it was not just opened through a pause.
     */
    fun decide(
        context: Context?,
        nowMs: Long,
        foregroundPackage: String?,
        openGrants: Map<String, Long>,
        ownPackage: String,
    ): Decision {
        if (context == null) return Decision.Stay(Quiet.NO_CONTEXT)
        val window = activeWindow(context, nowMs) ?: return Decision.Stay(Quiet.NO_WINDOW)
        if (foregroundPackage.isNullOrEmpty()) return Decision.Stay(Quiet.NO_APP)
        if (foregroundPackage == ownPackage) return Decision.Stay(Quiet.OWN_APP)
        val app = context.tracked.firstOrNull { it.packageName == foregroundPackage }
            ?: return Decision.Stay(Quiet.NOT_TRACKED)
        if (!app.pauses) return Decision.Stay(Quiet.PAUSE_OFF)
        if ((openGrants[foregroundPackage] ?: 0L) > nowMs) return Decision.Stay(Quiet.OPEN)
        return Decision.Pause(window, app, minutesLeft(window, nowMs))
    }

    // --- Open grants ----------------------------------------------------------

    /** Let [packageName] open for [minutes] from [nowMs]; expired grants are dropped. */
    fun grantOpen(
        grants: Map<String, Long>,
        packageName: String,
        nowMs: Long,
        minutes: Int,
    ): Map<String, Long> {
        val next = grants.filterValues { it > nowMs }.toMutableMap()
        next[packageName] = nowMs + max(1, minutes) * 60_000L
        return next
    }

    // --- The watcher's state machine -----------------------------------------

    /** What the watcher does on one tick. */
    sealed interface Step {
        data object Nothing : Step

        data class Show(val pause: Decision.Pause) : Step

        /** The owner left the paused app while the pause was up. */
        data class Dismiss(val packageName: String) : Step
    }

    /**
     * One pause at a time. A pause shows when a pausing app is in front during
     * a running window and no pause is up; it goes away when the owner leaves
     * that app (home, recents, another app). While the voice recognizer is up
     * the foreground is the recognizer, so leaving is not detected then. After
     * a choice that leaves the app (back home, the planner), the app cannot
     * pause again until the owner is seen outside it, so a late usage event
     * never re-shows the pause over the home screen.
     */
    class Watcher(private val ownPackage: String) {
        /** The package the pause is showing over, or null. */
        var showingPackage: String? = null
            private set

        var voiceActive: Boolean = false

        /** Left through a choice; quiet until the owner is seen outside it. */
        private var leaving: String? = null

        fun tick(
            context: Context?,
            nowMs: Long,
            foregroundPackage: String?,
            openGrants: Map<String, Long>,
        ): Step {
            leaving?.let { left ->
                if (foregroundPackage == left) return Step.Nothing
                leaving = null
            }
            val showing = showingPackage
            if (showing != null) {
                if (voiceActive) return Step.Nothing
                if (foregroundPackage != null &&
                    foregroundPackage != showing &&
                    foregroundPackage != ownPackage
                ) {
                    showingPackage = null
                    return Step.Dismiss(showing)
                }
                return Step.Nothing
            }
            val decision = decide(context, nowMs, foregroundPackage, openGrants, ownPackage)
            if (decision is Decision.Pause) {
                showingPackage = decision.app.packageName
                return Step.Show(decision)
            }
            return Step.Nothing
        }

        /** The owner chose at the pause; the overlay is gone. */
        fun closed(leftApp: Boolean = false) {
            leaving = if (leftApp) showingPackage else null
            showingPackage = null
            voiceActive = false
        }
    }

    // --- Choices at the pause -------------------------------------------------

    /** Every way a pause can end. */
    enum class Choice {
        /** "Back to <block>" before answering: record `back`, go home. */
        BACK,

        /** "Skip and open": record `skip`, the app opens for the open minutes. */
        SKIP,

        /** The owner left the app while asked: counts as back to work. */
        LEFT,

        /** "Back to it" after the reply: already recorded, go home. */
        BACK_TO_IT,

        /** "Open <app> for 5 min" after the reply: already recorded, the app opens. */
        OPEN,

        /** "Split '<task>' into steps": already recorded, open the web planner. */
        SPLIT,
    }

    /** What a [Choice] does: the outcome to post (if any) and where the owner goes. */
    data class Effect(
        val record: String?,
        val goHome: Boolean,
        val grantOpen: Boolean,
        val openPlanner: Boolean,
    )

    fun effectOf(choice: Choice): Effect = when (choice) {
        Choice.BACK -> Effect(record = "back", goHome = true, grantOpen = false, openPlanner = false)
        Choice.SKIP -> Effect(record = "skip", goHome = false, grantOpen = true, openPlanner = false)
        Choice.LEFT -> Effect(record = "back", goHome = false, grantOpen = false, openPlanner = false)
        Choice.BACK_TO_IT -> Effect(record = null, goHome = true, grantOpen = false, openPlanner = false)
        Choice.OPEN -> Effect(record = null, goHome = false, grantOpen = true, openPlanner = false)
        Choice.SPLIT -> Effect(record = null, goHome = false, grantOpen = false, openPlanner = true)
    }

    // --- The wire: POST /api/mental/pause -------------------------------------

    /** One pause outcome, as the device reports it. */
    data class Outcome(
        /** `back`, `skip` or `answered`. */
        val outcome: String,
        val packageName: String,
        val timeBlockId: String?,
        val occurredAtMs: Long,
        val answer: String? = null,
        val shortcut: String? = null,
    )

    fun requestJson(outcome: Outcome): String {
        val body = JSONObject()
        body.put("outcome", outcome.outcome)
        body.put("platform", "android")
        body.put("app_package", outcome.packageName)
        outcome.timeBlockId?.let { body.put("time_block_id", it) }
        body.put("occurred_at", formatInstant(outcome.occurredAtMs))
        if (outcome.outcome == "answered") {
            val shortcut = outcome.shortcut?.trim().orEmpty()
            val answer = outcome.answer?.trim().orEmpty()
            if (shortcut.isNotEmpty()) {
                body.put("shortcut", shortcut.take(120))
            } else if (answer.isNotEmpty()) {
                body.put("answer", answer.take(500))
            }
        }
        return body.toString()
    }

    fun formatInstant(ms: Long): String =
        DateTimeFormatter.ISO_INSTANT.format(Instant.ofEpochMilli(ms))

    /** The task the reply offers to split, an existing planner task. */
    data class SplitTask(val taskId: String, val taskTitle: String)

    /** Jarvis's one next step (AC10). */
    data class Reply(val headline: String, val body: String, val split: SplitTask?)

    /** `POST /api/mental/pause`'s answer. */
    data class Recorded(
        val id: String,
        val reply: Reply?,
        val theme: String?,
        val openMinutes: Int,
    )

    fun parseRecorded(json: String): Recorded {
        val root = JSONObject(json)
        val reply = root.optJSONObject("reply")?.let { item ->
            val headline = item.optStringOrNull("headline")?.trim().orEmpty()
            val body = item.optStringOrNull("body")?.trim().orEmpty()
            val split = item.optJSONObject("action")?.let { action ->
                val id = action.optStringOrNull("task_id")
                val title = action.optStringOrNull("task_title")?.trim()
                if (action.optString("kind") == "split_task" && id != null && !title.isNullOrEmpty()) {
                    SplitTask(id, title)
                } else {
                    null
                }
            }
            if (headline.isEmpty() && body.isEmpty()) null else Reply(headline, body, split)
        }
        val openMinutes = root.optInt("open_minutes", DEFAULT_OPEN_MINUTES)
        return Recorded(
            id = root.optString("id"),
            reply = reply,
            theme = root.optStringOrNull("theme")?.trim()?.takeIf { it.isNotEmpty() },
            openMinutes = if (openMinutes > 0) openMinutes else DEFAULT_OPEN_MINUTES,
        )
    }

    /** "Split '<task>' into steps" opens the web planner, where the task lives. */
    fun plannerUrl(serverUrl: String): String =
        WellbeingSync.normalizeServerUrl(serverUrl) + "/planner"

    // --- Copy -----------------------------------------------------------------

    fun minutesLeftLabel(minutes: Int): String =
        if (minutes == 1) "1 min left" else "$minutes min left"

    fun backLabel(blockTitle: String): String = "Back to $blockTitle"

    fun openLabel(appLabel: String, minutes: Int): String = "Open $appLabel for $minutes min"

    fun splitLabel(taskTitle: String): String = "Split ‘$taskTitle’ into steps"

    // --- The cache ------------------------------------------------------------

    /** The cached context and the open grants, in the app's prefs. */
    class Store(private val prefs: SharedPreferences) {
        fun saveContext(json: String, fetchedAtMs: Long) {
            // Parse first so a malformed body never replaces a good cache.
            parseContext(json)
            prefs.edit()
                .putString(PREF_CONTEXT, json)
                .putLong(PREF_CONTEXT_AT, fetchedAtMs)
                .apply()
        }

        fun context(): Context? {
            val json = prefs.getString(PREF_CONTEXT, null) ?: return null
            return runCatching { parseContext(json) }.getOrNull()
        }

        fun fetchedAtMs(): Long = prefs.getLong(PREF_CONTEXT_AT, 0L)

        fun openGrants(nowMs: Long): Map<String, Long> {
            val json = prefs.getString(PREF_OPEN_GRANTS, null) ?: return emptyMap()
            val root = runCatching { JSONObject(json) }.getOrNull() ?: return emptyMap()
            val grants = HashMap<String, Long>()
            for (key in root.keys()) {
                val until = root.optLong(key, 0L)
                if (until > nowMs) grants[key] = until
            }
            return grants
        }

        fun grantOpen(packageName: String, nowMs: Long, minutes: Int) {
            val next = grantOpen(openGrants(nowMs), packageName, nowMs, minutes)
            val root = JSONObject()
            next.forEach { (pkg, until) -> root.put(pkg, until) }
            prefs.edit().putString(PREF_OPEN_GRANTS, root.toString()).apply()
        }

        /** Unpairing forgets everything the pause cached. */
        fun clear() {
            prefs.edit()
                .remove(PREF_CONTEXT)
                .remove(PREF_CONTEXT_AT)
                .remove(PREF_OPEN_GRANTS)
                .apply()
        }
    }

    private fun JSONObject.optStringOrNull(key: String): String? =
        if (isNull(key)) null else optString(key).takeIf { it.isNotEmpty() }
}
