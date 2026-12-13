package com.jarvis.wellbeing.data.conversation

import org.json.JSONObject
import java.io.File
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pure-logic coverage for the View Component model (ADR-0030, #127): the
 * component-type routing, task-list parsing, summary parsing, and the
 * confirmation payload.
 */
class ViewComponentTest {

    @Test
    fun routesTasksAndConfirmationNativelyAndEverythingElseToSummary() {
        ViewComponentRouting.TASK_LIST_IDS.forEach { id ->
            assertEquals(id, ComponentKind.TaskList, ViewComponentRouting.kindOf(id))
        }
        assertEquals(ComponentKind.TaskList, ViewComponentRouting.kindOf("tasks.today"))
        assertEquals(
            ComponentKind.Confirmation,
            ViewComponentRouting.kindOf("assistant.confirmation"),
        )
        assertEquals(ComponentKind.Summary, ViewComponentRouting.kindOf("finance.overview"))
        assertEquals(ComponentKind.Summary, ViewComponentRouting.kindOf("fitness.weight_trend"))
        assertEquals(ComponentKind.Summary, ViewComponentRouting.kindOf("planner.dayPlan"))
        assertEquals(ComponentKind.Summary, ViewComponentRouting.kindOf(""))
    }

    @Test
    fun everyNativeIdExistsInTheBackendRegistry() {
        val file = generateSequence(File(System.getProperty("user.dir") ?: ".").absoluteFile) { it.parentFile }
            .map { File(it, "backend/app/ai/capabilities/views.py") }
            .firstOrNull { it.isFile }
            ?: error("backend/app/ai/capabilities/views.py not found above ${System.getProperty("user.dir")}")
        val source = file.readText()
        val native = ViewComponentRouting.TASK_LIST_IDS + ViewComponentRouting.CONFIRMATION_ID
        native.forEach { id ->
            assertTrue("$id is not registered in views.py", source.contains("id=\"$id\""))
        }
    }

    private fun parse(json: String) = ViewComponent.fromJson(JSONObject(json))!!

    @Test
    fun parsesAFullSummary() {
        val view = parse(
            """{"component_id":"fitness.weight_trend","title":"Weight","summary":{
                "title":"Weight trend","figure":"72.4 kg","line":"Down 0.6 kg this week",
                "sparkline":[73,72.8,72.4],
                "actions":[{"label":"Log weight","kind":"message","target":"Log my weight "},
                           {"label":"Open","kind":"open","target":"/fitness"}]}}""",
        )
        val summary = view.effectiveSummary
        assertEquals("Weight trend", summary.title)
        assertEquals("72.4 kg", summary.figure)
        assertEquals("Down 0.6 kg this week", summary.line)
        assertEquals(listOf(73.0, 72.8, 72.4), summary.sparkline)
        assertEquals(SummaryAction("Log weight", "message", "Log my weight "), summary.actions[0])
        assertEquals(SummaryAction("Open", "open", "/fitness"), summary.actions[1])
    }

    @Test
    fun aPartialSummaryKeepsOnlyWhatIsThere() {
        val summary = parse("""{"component_id":"x.y","title":"T","summary":{"title":"Money"}}""").effectiveSummary
        assertEquals("Money", summary.title)
        assertNull(summary.figure)
        assertNull(summary.line)
        assertNull(summary.sparkline)
        assertTrue(summary.actions.isEmpty())
    }

    @Test
    fun garbageSummaryFieldsAreDroppedWithoutThrowing() {
        val summary = parse(
            """{"component_id":"x.y","title":"T","summary":{"title":5,"figure":null,"line":"",
                "sparkline":["a",null,1,2],
                "actions":["bad",{"label":"A","kind":"teleport","target":"/"},
                           {"label":"","kind":"open","target":"/"},
                           {"label":"Ok","kind":"open","target":"/ok"}]}}""",
        ).effectiveSummary
        assertNull(summary.figure)
        assertNull(summary.line)
        assertEquals(listOf(1.0, 2.0), summary.sparkline)
        assertEquals(listOf(SummaryAction("Ok", "open", "/ok")), summary.actions)
    }

    @Test
    fun aSummaryKeepsAtMostThreeActions() {
        val actions = (1..5).joinToString(",") { """{"label":"A$it","kind":"open","target":"/$it"}""" }
        val summary = parse("""{"component_id":"x.y","title":"T","summary":{"title":"T","actions":[$actions]}}""")
            .effectiveSummary
        assertEquals(listOf("A1", "A2", "A3"), summary.actions.map { it.label })
    }

    @Test
    fun anAbsentSummaryFallsBackToTitleAndOpenOnWeb() {
        val view = parse("""{"component_id":"goals.list","title":"Goals"}""")
        assertNull(view.summary)
        val summary = view.effectiveSummary
        assertEquals("Goals", summary.title)
        assertNull(summary.figure)
        assertNull(summary.line)
        assertNull(summary.sparkline)
        assertEquals(listOf(SummaryAction("Open on web", "open", "/")), summary.actions)
    }

    @Test
    fun parsesAViewComponentReferenceAndRejectsOneWithoutAnId() {
        val view = ViewComponent.fromJson(
            JSONObject(
                """{"component_id":"tasks.list","title":"Task list",
                    "params":{"tasks":[{"id":"t1","title":"Call amma"}]}}""",
            ),
        )
        assertEquals("tasks.list", view?.componentId)
        assertEquals("Task list", view?.title)
        assertNull(ViewComponent.fromJson(JSONObject("""{"title":"no id"}""")))
    }

    @Test
    fun parsesTaskItemsWithLifeAreaPriorityAndStatus() {
        val params = mapOf<String, Any?>(
            "tasks" to org.json.JSONArray(
                """
                [
                  {"id":"t1","title":"Review PR #123","status":"planned",
                   "priority":2,"life_area":"work"},
                  {"id":"t2","title":"Call amma","status":"done","life_area":"personal"},
                  {"title":"no id"}
                ]
                """,
            ),
        )
        val tasks = viewComponentTaskItems(params)
        assertEquals(2, tasks.size)
        assertEquals("Review PR #123", tasks[0].title)
        assertEquals("work", tasks[0].lifeArea)
        assertEquals(2, tasks[0].priority)
        assertTrue(tasks[1].isDone)
        assertEquals("Personal", lifeAreaLabel(tasks[1].lifeArea))
        assertEquals("Work", lifeAreaLabel("work"))
        assertNull(lifeAreaLabel(null))
        assertNull(lifeAreaLabel(""))
    }

    @Test
    fun missingTaskListYieldsAnEmptyList() {
        assertTrue(viewComponentTaskItems(emptyMap()).isEmpty())
    }

    @Test
    fun confirmationPayloadReadsTheServersResolvedStatus() {
        val open = ConfirmationPayload.from(mapOf("pending_action_id" to "p1", "status" to "pending"))
        assertEquals(false, open.isResolved)
        for (status in listOf("approved", "rejected", "expired")) {
            val payload = ConfirmationPayload.from(mapOf("pending_action_id" to "p1", "status" to status))
            assertEquals(true, payload.isResolved)
        }
        assertEquals(false, ConfirmationPayload.from(mapOf("pending_action_id" to "p1")).isResolved)
    }

    @Test
    fun parsesConfirmationPayloadAndFallsBackToTheEventId() {
        val payload = ConfirmationPayload.from(
            mapOf(
                "pending_action_id" to "p1",
                "capability" to "tasks.bulk_delete",
                "summary" to "delete 3 completed tasks",
            ),
        )
        assertEquals("p1", payload.pendingActionId)
        assertEquals("tasks.bulk_delete", payload.capability)
        assertEquals("delete 3 completed tasks", payload.summary)

        // A param-less view falls back to the explicit event id.
        val fallback = ConfirmationPayload.from(emptyMap(), fallbackId = "p2")
        assertEquals("p2", fallback.pendingActionId)
        assertNull(fallback.capability)
    }

    @Test
    fun parsesConfirmationItemsAndSkipsMalformedRows() {
        val payload = ConfirmationPayload.from(
            mapOf(
                "pending_action_id" to "p1",
                "summary" to "delete 3 completed tasks",
                "items" to org.json.JSONArray(
                    """
                    [
                      {"id":"t1","label":"Pay the electricity bill"},
                      {"id":"t2","label":"Call amma"},
                      {"id":"t3","label":"Buy groceries"},
                      {"id":"t4","label":""},
                      {"id":"t5"}
                    ]
                    """,
                ),
            ),
        )
        assertEquals(3, payload.items.size)
        assertEquals("t1", payload.items[0].id)
        assertEquals("Pay the electricity bill", payload.items[0].label)
        assertEquals("Buy groceries", payload.items[2].label)
    }

    @Test
    fun aConfirmationWithoutItemsStillParsesWithAnEmptyList() {
        val payload = ConfirmationPayload.from(
            mapOf("pending_action_id" to "p1", "summary" to "delete 3 completed tasks"),
        )
        assertTrue(payload.items.isEmpty())
        assertTrue(viewComponentConfirmationItems(emptyMap()).isEmpty())
        // A non-array `items` is not a crash: it simply yields no rows.
        assertTrue(viewComponentConfirmationItems(mapOf("items" to "nope")).isEmpty())
    }
}
