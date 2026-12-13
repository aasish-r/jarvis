package com.jarvis.wellbeing.ui.home

import com.jarvis.wellbeing.data.conversation.ViewSummary
import org.json.JSONObject

/** One view the owner added to Home on the web, with the server's summary card (#577 AC6). */
data class HomeView(val viewId: String, val summary: ViewSummary)

/**
 * Home screens 2+ from `GET /api/settings/home-screens`. Screen 1 (Today) is not
 * in the list; the phone puts it first. Pure so a JVM test pins the mapping.
 */
object HomeScreens {
    /** A body the phone cannot read is no further screens, never an error. */
    fun parse(body: String): List<List<HomeView>> {
        val screens = runCatching { JSONObject(body).optJSONArray("screens") }.getOrNull() ?: return emptyList()
        val result = ArrayList<List<HomeView>>()
        for (i in 0 until screens.length()) {
            val entries = screens.optJSONArray(i) ?: continue
            val views = ArrayList<HomeView>()
            for (j in 0 until entries.length()) {
                val entry = entries.optJSONObject(j) ?: continue
                val id = entry.optString("view_id").takeIf { it.isNotBlank() } ?: continue
                val title = entry.optString("title")
                val summary = ViewSummary.fromJson(entry.optJSONObject("summary")) ?: ViewSummary.default(title)
                views.add(HomeView(id, summary))
            }
            if (views.isNotEmpty()) result.add(views)
        }
        return result
    }
}
