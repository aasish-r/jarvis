package com.jarvis.wellbeing.ui.today

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Test

/** The "+ Add task" dialog builds the `POST /device/tasks` body (#143). */
class AddTaskBodyTest {
    @Test
    fun trimsTitleAndKeepsTheChosenLifeArea() {
        val body = JSONObject(addTaskBody("  Buy milk ", "personal"))
        assertEquals("Buy milk", body.getString("title"))
        assertEquals("personal", body.getString("life_area"))
    }

    @Test
    fun workLifeAreaIsSentAsWork() {
        assertEquals("work", JSONObject(addTaskBody("Ship report", "work")).getString("life_area"))
    }

    @Test
    fun anUnknownLifeAreaFallsBackToPersonal() {
        val body = JSONObject(addTaskBody("Mystery", "sidequest"))
        assertEquals("personal", body.getString("life_area"))
    }
}
