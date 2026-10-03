package com.jarvis.wellbeing.data.conversation

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pure-logic coverage for the View Component model (ADR-0030, #127): the
 * component-type routing, task-list parsing, planner parsing plus its
 * create_slot params, and the confirmation payload.
 */
class ViewComponentTest {

    @Test
    fun routesCoreComponentsNativelyAndEverythingElseToFallback() {
        ViewComponentRouting.TASK_LIST_IDS.forEach { id ->
            assertEquals(id, ComponentKind.TaskList, ViewComponentRouting.kindOf(id))
        }
        assertEquals(ComponentKind.Planner, ViewComponentRouting.kindOf("planner.dayPlan"))
        assertEquals(
            ComponentKind.Confirmation,
            ViewComponentRouting.kindOf("assistant.confirmation"),
        )
        // A chart and a workspace are not core: they get the quiet fallback.
        assertEquals(ComponentKind.Fallback, ViewComponentRouting.kindOf("fitness.weight_trend"))
        assertEquals(ComponentKind.Fallback, ViewComponentRouting.kindOf("goals.list"))
        assertEquals(ComponentKind.Fallback, ViewComponentRouting.kindOf("planner.dayCalendar"))
        assertEquals(ComponentKind.Fallback, ViewComponentRouting.kindOf("notes.list"))
        assertEquals(ComponentKind.Fallback, ViewComponentRouting.kindOf(""))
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
    fun parsesTheDayPlanAndLabelsBlocksFromTaskTitles() {
        val plan = DayPlan.from(plannerParams())
        assertEquals("2026-10-03", plan.date)
        assertEquals("A steady day.", plan.planSummary)
        assertEquals(1, plan.blocks.size)
        val block = plan.blocks.single()
        assertEquals("09:00", block.startsAt)
        assertEquals("Deep work", plan.labelFor(block))
    }

    @Test
    fun buildsCreateSlotParamsAnchoredToThePlanDate() {
        val params = DayPlan.from(plannerParams()).createSlotParams(0)
        assertEquals("focus", params?.getString("block_type"))
        assertEquals("2026-10-03T09:00:00", params?.getString("starts_at"))
        assertEquals("2026-10-03T10:30:00", params?.getString("ends_at"))
        assertEquals("work", params?.getString("life_area"))
        assertEquals("ai", params?.getString("source"))
        assertEquals("deep_work", params?.getString("effort_category"))
        assertEquals("t1", params!!.getJSONArray("task_ids").getString(0))
        assertNull(DayPlan.from(plannerParams()).createSlotParams(9))
    }

    @Test
    fun aBlockWithoutTimesBuildsNoSlotParams() {
        val params = mapOf<String, Any?>(
            "date" to "2026-10-03",
            "proposal" to JSONObject("""{"blocks":[{"starts_at":"","ends_at":""}]}"""),
        )
        assertNull(DayPlan.from(params).createSlotParams(0))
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

    private fun plannerParams(): Map<String, Any?> = mapOf(
        "date" to "2026-10-03",
        "proposal" to JSONObject(
            """
            {"plan_summary":"A steady day.","blocks":[
              {"starts_at":"09:00","ends_at":"10:30","block_type":"focus",
               "effort_category":"deep_work","life_area":"work","task_ids":["t1"]}
            ]}
            """,
        ),
        "task_titles" to JSONObject("""{"t1":"Deep work"}"""),
    )
}
