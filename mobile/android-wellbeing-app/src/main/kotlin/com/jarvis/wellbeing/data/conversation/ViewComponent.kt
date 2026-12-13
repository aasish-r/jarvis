package com.jarvis.wellbeing.data.conversation

import org.json.JSONArray
import org.json.JSONObject

/**
 * One View Component the Assistant rendered in a turn, mirroring the server's
 * `ViewReference` (`backend/app/ai/capabilities/contract.py`): an id, a title,
 * and the typed `params` payload the component renders from.
 *
 * ADR-0030: mobile renders a core subset (TaskList, Confirmation) natively
 * and everything else as a [ViewSummary] card the server composes. The card
 * travels with the assistant message, so a reload rebuilds it from the
 * persisted `view_references` just as the live `view` SSE event does.
 */
data class ViewComponent(
    val componentId: String,
    val title: String,
    val params: Map<String, Any?> = emptyMap(),
    val summary: ViewSummary? = null,
) {
    /** The summary to render: the server's, else title plus "Open on web". */
    val effectiveSummary: ViewSummary
        get() = summary ?: ViewSummary.default(title)


    companion object {
        /**
         * Parse one `ViewReference` object. A row missing an id is not a card we
         * can render or act on, so it yields null and the caller skips it.
         */
        fun fromJson(json: JSONObject): ViewComponent? {
            val id = json.optString("component_id")
            if (id.isEmpty()) return null
            return ViewComponent(
                componentId = id,
                title = json.optString("title"),
                params = json.optJSONObject("params").toMap(),
                summary = ViewSummary.fromJson(json.optJSONObject("summary")),
            )
        }
    }
}

/** One tap target on a summary card: `message` fills the composer, `open` opens the web app. */
data class SummaryAction(val label: String, val kind: String, val target: String) {
    companion object {
        const val KIND_MESSAGE = "message"
        const val KIND_OPEN = "open"
    }
}

/**
 * The server's compact summary of a View Component (title, optional figure,
 * line and sparkline, up to three actions). Tolerant: missing or garbage
 * fields are dropped, never thrown on.
 */
data class ViewSummary(
    val title: String,
    val figure: String? = null,
    val line: String? = null,
    val sparkline: List<Double>? = null,
    val actions: List<SummaryAction> = emptyList(),
) {
    companion object {
        const val MAX_ACTIONS = 3

        /** What the phone shows when the server sent no summary. */
        fun default(title: String) = ViewSummary(
            title = title,
            actions = listOf(SummaryAction("Open on web", SummaryAction.KIND_OPEN, "/")),
        )

        fun fromJson(json: JSONObject?): ViewSummary? {
            if (json == null) return null
            val actions = ArrayList<SummaryAction>()
            val array = json.optJSONArray("actions")
            if (array != null) {
                for (i in 0 until array.length()) {
                    if (actions.size >= MAX_ACTIONS) break
                    val row = array.optJSONObject(i) ?: continue
                    val kind = row.optStringOrNull("kind") ?: continue
                    if (kind != SummaryAction.KIND_MESSAGE && kind != SummaryAction.KIND_OPEN) continue
                    val label = row.optStringOrNull("label") ?: continue
                    val target = row.optStringOrNull("target") ?: continue
                    actions.add(SummaryAction(label, kind, target))
                }
            }
            var spark: List<Double>? = null
            val sparkArray = json.optJSONArray("sparkline")
            if (sparkArray != null) {
                val values = ArrayList<Double>()
                for (i in 0 until sparkArray.length()) {
                    val v = sparkArray.opt(i)
                    if (v is Number && v.toDouble().isFinite()) values.add(v.toDouble())
                }
                spark = values.takeIf { it.isNotEmpty() }
            }
            return ViewSummary(
                title = json.optStringOrNull("title").orEmpty(),
                figure = json.optStringOrNull("figure"),
                line = json.optStringOrNull("line"),
                sparkline = spark,
                actions = actions,
            )
        }
    }
}

/**
 * How a request asks mobile to render a component (ADR-0030). Only the task
 * list and the confirmation get a native card; anything else is a [Summary].
 */
enum class ComponentKind { TaskList, Confirmation, Summary }

/**
 * Route a component id to its native renderer. Pure so the routing is testable
 * without Compose; the id list mirrors the backend registry
 * (`backend/app/ai/capabilities/views.py`) for the task views plus the
 * confirmation id.
 */
object ViewComponentRouting {
    /** Every component id that renders as the interactive task list. */
    val TASK_LIST_IDS = setOf("tasks.list", "tasks.today", "tasks.board", "tasks.backlog")

    /** The staged-destructive confirmation id (backend `CONFIRMATION_COMPONENT_ID`). */
    const val CONFIRMATION_ID = "assistant.confirmation"

    fun kindOf(componentId: String): ComponentKind = when (componentId) {
        in TASK_LIST_IDS -> ComponentKind.TaskList
        CONFIRMATION_ID -> ComponentKind.Confirmation
        else -> ComponentKind.Summary
    }
}

/** One task row of a TaskList card (`TaskListViewItem` on the wire). */
data class TaskListItem(
    val id: String,
    val title: String,
    val status: String? = null,
    val priority: Int? = null,
    val lifeArea: String? = null,
    val dueDate: String? = null,
    val scheduledDate: String? = null,
) {
    /** True once the row is complete, so it renders struck-through and dimmed. */
    val isDone: Boolean get() = status == "done" || status == "completed"

    /** The life-area chip label, or null when the task has none. */
    val lifeAreaLabel: String?
        get() = lifeArea?.takeIf { it.isNotBlank() }

    companion object {
        fun fromJson(json: JSONObject): TaskListItem? {
            val id = json.optString("id")
            if (id.isEmpty()) return null
            return TaskListItem(
                id = id,
                title = json.optString("title"),
                status = json.optStringOrNull("status"),
                priority = if (json.isNull("priority")) null else json.optInt("priority"),
                lifeArea = json.optStringOrNull("life_area"),
                dueDate = json.optStringOrNull("due_date"),
                scheduledDate = json.optStringOrNull("scheduled_date"),
            )
        }
    }
}

/** Read the `tasks` array of a TaskList payload, skipping malformed rows. */
fun viewComponentTaskItems(params: Map<String, Any?>): List<TaskListItem> {
    val array = params.toJsonArray("tasks") ?: return emptyList()
    val out = ArrayList<TaskListItem>(array.length())
    for (i in 0 until array.length()) {
        val row = array.optJSONObject(i) ?: continue
        TaskListItem.fromJson(row)?.let(out::add)
    }
    return out
}

/**
 * One affected record the confirmation card lists by name (`ConfirmationItem`
 * on the wire, #145): the record's `id` and its human `label` (a task title).
 */
data class ConfirmationItem(
    val id: String,
    val label: String,
) {
    companion object {
        /** A row without a label has nothing to show, so it yields null. */
        fun fromJson(json: JSONObject): ConfirmationItem? {
            val label = json.optString("label").takeIf { it.isNotBlank() } ?: return null
            return ConfirmationItem(id = json.optString("id"), label = label)
        }
    }
}

/**
 * The Confirmation payload: the staged action's id, its human summary, and the
 * affected records the card itemises under the summary (mockup B4, #145/#148).
 */
data class ConfirmationPayload(
    val pendingActionId: String,
    val capability: String? = null,
    val summary: String? = null,
    val items: List<ConfirmationItem> = emptyList(),
    /** `pending` | `approved` | `rejected` | `expired`, set by the server on a thread reload. */
    val status: String? = null,
) {
    /** True once the staged action was approved, rejected or expired: no buttons. */
    val isResolved: Boolean
        get() = status == "approved" || status == "rejected" || status == "expired"

    companion object {
        fun from(params: Map<String, Any?>, fallbackId: String = ""): ConfirmationPayload {
            val id = (params["pending_action_id"] as? String).orEmpty().ifBlank { fallbackId }
            return ConfirmationPayload(
                pendingActionId = id,
                capability = (params["capability"] as? String)?.takeIf { it.isNotBlank() },
                summary = (params["summary"] as? String)?.takeIf { it.isNotBlank() },
                items = viewComponentConfirmationItems(params),
                status = (params["status"] as? String)?.takeIf { it.isNotBlank() },
            )
        }
    }
}

/** Read the `items` array of a Confirmation payload, skipping malformed rows. */
fun viewComponentConfirmationItems(params: Map<String, Any?>): List<ConfirmationItem> {
    val array = params.toJsonArray("items") ?: return emptyList()
    val out = ArrayList<ConfirmationItem>(array.length())
    for (i in 0 until array.length()) {
        val row = array.optJSONObject(i) ?: continue
        ConfirmationItem.fromJson(row)?.let(out::add)
    }
    return out
}

/** The life-area chip label for `work`/`personal`, or null for anything else. */
fun lifeAreaLabel(lifeArea: String?): String? = when (lifeArea?.lowercase()) {
    "work" -> "Work"
    "personal" -> "Personal"
    null, "" -> null
    else -> lifeArea.replaceFirstChar { it.uppercase() }
}

private fun JSONObject?.toMap(): Map<String, Any?> {
    if (this == null) return emptyMap()
    val out = LinkedHashMap<String, Any?>()
    for (key in keys()) out[key] = get(key)
    return out
}

private fun Map<String, Any?>.toJsonObject(key: String): JSONObject? = this[key] as? JSONObject

private fun Map<String, Any?>.toJsonArray(key: String): JSONArray? = this[key] as? JSONArray

private fun JSONObject.optStringOrNull(key: String): String? {
    if (!has(key) || isNull(key)) return null
    return optString(key).takeIf { it.isNotBlank() }
}
