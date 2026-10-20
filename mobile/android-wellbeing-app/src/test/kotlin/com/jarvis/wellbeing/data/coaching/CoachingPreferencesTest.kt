package com.jarvis.wellbeing.data.coaching

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The read-only coaching preferences on More (#191): families the server sent
 * in canonical order (an unknown family is never assumed on), the push level's
 * name, and the method set.
 */
class CoachingPreferencesTest {

    @Test
    fun familiesKeepTheEditorOrderAndUnknownFamiliesFollow() {
        val preferences = CoachingPreferences.parse(
            JSONObject(
                """{"families":{"cycle":true,"journal":true,"calendar_timetable":false,
                     "activity_health":false,"finances":true},
                    "push_level":2,"methods":[]}""",
            ),
        )
        assertEquals(
            listOf("journal", "calendar_timetable", "activity_health", "cycle", "finances"),
            preferences.families.map { it.key },
        )
        assertEquals("Journal", preferences.families.first().label)
        assertEquals("Finances", preferences.families.last().label)
        assertTrue(preferences.families.last().enabled)
    }

    @Test
    fun aFamilyTheServerDidNotSendIsOmittedNeverAssumedOn() {
        val preferences = CoachingPreferences.parse(
            JSONObject("""{"families":{"journal":false},"push_level":1,"methods":[]}"""),
        )
        assertEquals(listOf("journal"), preferences.families.map { it.key })
        assertFalse(preferences.families.single().enabled)
        assertNull(preferences.families.firstOrNull { it.key == "cycle" })
    }

    @Test
    fun pushLevelsCarryTheirServerNames() {
        assertEquals("Witness", pushLevelName(1))
        assertEquals("Balanced", pushLevelName(3))
        assertEquals("Rigorous", pushLevelName(5))
        assertNull(pushLevelName(0))
        assertNull(pushLevelName(6))
        assertEquals("Balanced · 3 of 5", pushLevelLabel(3))
        // An unknown level is a dash, never a guessed name.
        assertEquals("—", pushLevelLabel(0))
    }

    @Test
    fun methodsKeepTheirNamesAndState() {
        val preferences = CoachingPreferences.parse(
            JSONObject(
                """{"families":{},"push_level":3,
                    "methods":[{"key":"anchor_if_then","name":"Anchor it","enabled":true},
                      {"key":"fresh_start","name":"Start fresh","enabled":false}]}""",
            ),
        )
        assertEquals(2, preferences.methods.size)
        assertTrue(preferences.methods.first().enabled)
        assertFalse(preferences.methods.last().enabled)
        assertEquals("Start fresh", preferences.methods.last().name)
    }

    @Test
    fun aMethodWithoutANameFallsBackToItsReadableKey() {
        val preferences = CoachingPreferences.parse(
            JSONObject(
                """{"families":{},"push_level":3,
                    "methods":[{"key":"smallest_step","enabled":true}]}""",
            ),
        )
        assertEquals("Smallest step", preferences.methods.single().name)
    }

    @Test
    fun anEmptyPayloadReadsAsNoFamiliesNoMethodsAndNoLevel() {
        val preferences = CoachingPreferences.parse(JSONObject("{}"))
        assertTrue(preferences.families.isEmpty())
        assertTrue(preferences.methods.isEmpty())
        assertEquals(0, preferences.pushLevel)
        assertEquals("—", pushLevelLabel(preferences.pushLevel))
    }
}
