package com.jarvis.wellbeing.data.coaching

import org.json.JSONArray
import org.json.JSONObject

/**
 * One consent family, read-only on the phone. Consent is account-level and
 * sensitive, so the device shows what the server says and never writes it
 * (design record §2, I9). A family the server did not send is *omitted*, never
 * assumed on.
 */
data class ConsentFamily(
    val key: String,
    val label: String,
    val enabled: Boolean,
)

/** One coaching method and whether it may be proposed (#184). */
data class CoachMethod(
    val key: String,
    val name: String,
    val enabled: Boolean,
)

/**
 * `GET /api/coaching/device/preferences`: the read-only summary the More tab
 * shows. Editing happens on the web Settings page.
 */
data class CoachingPreferences(
    val families: List<ConsentFamily>,
    val pushLevel: Int,
    val methods: List<CoachMethod>,
) {
    companion object {
        fun parse(json: JSONObject): CoachingPreferences {
            val familiesJson = json.optJSONObject("families") ?: JSONObject()
            val byKey = LinkedHashMap<String, Boolean>()
            for (key in FAMILY_ORDER) {
                if (!familiesJson.has(key) || familiesJson.isNull(key)) continue
                byKey[key] = familiesJson.optBoolean(key, false)
            }
            // An unknown family still shows, after the four known ones, so a new
            // server family is never silently hidden.
            val unknown = familiesJson.keys().asSequence()
                .filterNot { it in FAMILY_ORDER }
                .sorted()
                .toList()
            for (key in unknown) {
                byKey[key] = familiesJson.optBoolean(key, false)
            }

            val methods = ArrayList<CoachMethod>()
            json.optJSONArray("methods")?.let { array: JSONArray ->
                for (i in 0 until array.length()) {
                    val row = array.optJSONObject(i) ?: continue
                    val key = row.optStringOrNull("key") ?: continue
                    methods.add(
                        CoachMethod(
                            key = key,
                            name = row.optStringOrNull("name") ?: readableKey(key),
                            enabled = row.optBoolean("enabled", false),
                        ),
                    )
                }
            }

            return CoachingPreferences(
                families = byKey.map { (key, enabled) ->
                    ConsentFamily(key = key, label = familyLabel(key), enabled = enabled)
                },
                // An out-of-range or missing level is unknown, not clamped to a
                // value the server never sent.
                pushLevel = json.optInt("push_level", 0).takeIf { it in 1..5 } ?: 0,
                methods = methods,
            )
        }
    }
}

/** The consent families in the order the settings editor lists them. */
val FAMILY_ORDER: List<String> = listOf(
    "journal",
    "calendar_timetable",
    "activity_health",
    "cycle",
)

/** The names the settings editor uses; unknown keys become readable text. */
fun familyLabel(key: String): String = when (key) {
    "journal" -> "Journal"
    "calendar_timetable" -> "Calendar and timetable"
    "activity_health" -> "Activity and health"
    "cycle" -> "Cycle"
    else -> readableKey(key)
}

/**
 * The push-level name, mirroring `backend/app/domains/settings/push.py` and the
 * web's `PUSH_LEVELS`. An unknown level yields null rather than a guess.
 */
fun pushLevelName(level: Int): String? = when (level) {
    1 -> "Witness"
    2 -> "Gentle"
    3 -> "Balanced"
    4 -> "Direct"
    5 -> "Rigorous"
    else -> null
}

/** `Balanced · 3 of 5`, or `—` when the server sent no level. */
fun pushLevelLabel(level: Int): String {
    val name = pushLevelName(level) ?: return "—"
    return "$name · $level of 5"
}

private fun readableKey(key: String): String =
    key.replace('_', ' ').replaceFirstChar { it.uppercaseChar() }
