package com.jarvis.wellbeing.ui.home

import android.content.Context
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.pager.HorizontalPager
import androidx.compose.foundation.pager.rememberPagerState
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.SnackbarResult
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.jarvis.wellbeing.TodayApi
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.WellbeingSync
import com.jarvis.wellbeing.data.cache.todaySourceFor
import com.jarvis.wellbeing.ui.openInBrowser
import com.jarvis.wellbeing.ui.viewcomponent.SummaryCard
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId

private sealed interface HomeUiState {
    data object Loading : HomeUiState

    /** [fromCache] is true when the cache served the day after a failed read. */
    data class Ready(val day: TodaySchedule.Today, val fromCache: Boolean) : HomeUiState

    /** A quiet line; [retry] offers "Try again" after a failed read (AC13). */
    data class Quiet(val line: String, val retry: Boolean) : HomeUiState
}

/**
 * Home: screen 1 is Today; views added on the web (`surfaces.home`) are screens 2+.
 * With more than one screen, dots sit under the header and a horizontal pager
 * moves between them; with one, Home is just Today. Each added view is the
 * generic [SummaryCard] from chat. A failed or empty read leaves Today alone.
 */
@Composable
fun HomeScreen(modifier: Modifier = Modifier, onMessage: () -> Unit = {}) {
    val context = LocalContext.current
    val prefs = remember(context) {
        context.getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
    }
    var extra by remember { mutableStateOf<List<List<HomeView>>>(emptyList()) }
    LifecycleResumeEffect(Unit) {
        val job = CoroutineScope(Dispatchers.Main).launch {
            val body = withContext(Dispatchers.IO) { runCatching { TodayApi.getHomeScreens(prefs) }.getOrNull() }
            if (body != null) extra = HomeScreens.parse(body)
        }
        onPauseOrDispose { job.cancel() }
    }
    if (extra.isEmpty()) {
        TodayScreen(modifier)
        return
    }
    val pager = rememberPagerState { extra.size + 1 }
    val server = prefs.getString(WellbeingSync.PREF_SERVER_URL, WellbeingSync.DEFAULT_SERVER_URL).orEmpty()
    Column(modifier = modifier.fillMaxSize().testTag("home_pager")) {
        PageDots(count = pager.pageCount, selected = pager.currentPage)
        HorizontalPager(state = pager, modifier = Modifier.fillMaxSize()) { page ->
            if (page == 0) {
                TodayScreen(Modifier)
            } else {
                LazyColumn(
                    modifier = Modifier.fillMaxSize().padding(horizontal = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    items(extra[page - 1]) { view ->
                        SummaryCard(
                            summary = view.summary,
                            onMessage = { onMessage() },
                            onOpen = { path ->
                                openInBrowser(
                                    context,
                                    WellbeingSync.normalizeServerUrl(server) + "/" + path.trimStart('/'),
                                )
                            },
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun PageDots(count: Int, selected: Int) {
    val tokens = LocalJarvisTokens.current
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 8.dp).testTag("home_dots"),
        horizontalArrangement = Arrangement.Center,
    ) {
        repeat(count) { index ->
            Box(
                modifier = Modifier
                    .padding(horizontal = 4.dp)
                    .size(8.dp)
                    .clip(CircleShape)
                    .background(if (index == selected) tokens.textPrimary else tokens.textMuted.copy(alpha = 0.35f)),
            )
        }
    }
}

/**
 * Home screen 1, Today (#577 AC2–AC5, mock `final-PhoneToday.dc.html`). The
 * heading "Today · <date>" is the shell header's title; this body is the "Next"
 * line and one list of today's tasks. A row's circle completes it in place (toast "Done · Undo") and reopens it when done; its
 * ⋯ menu holds Open details, Skip (or Restore), Move later and Delete. Delete
 * removes the row at once with an Undo toast and no confirmation.
 *
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun TodayScreen(modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val prefs = remember(context) {
        context.getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
    }
    val source = remember(context) { todaySourceFor(context) }
    val scope = rememberCoroutineScope()
    val snackbar = remember { SnackbarHostState() }
    var state by remember { mutableStateOf<HomeUiState>(HomeUiState.Loading) }
    var refreshing by remember { mutableStateOf(false) }
    val marks = remember { mutableStateMapOf<String, RowMark>() }
    val hidden = remember { mutableStateMapOf<String, Boolean>() }

    suspend fun load() {
        val result = runCatching { source.loadToday() }
        state = result.fold(
            onSuccess = { loaded ->
                when {
                    loaded.day == null && loaded.fromCache ->
                        HomeUiState.Quiet("Offline. Nothing saved for today yet.", retry = true)
                    loaded.day == null -> HomeUiState.Quiet("Nothing planned for today.", retry = false)
                    else -> HomeUiState.Ready(loaded.day, fromCache = loaded.fromCache)
                }
            },
            onFailure = { t ->
                if (t is TodayApi.HttpStatusException && t.statusCode == 401) {
                    HomeUiState.Quiet("Pair this phone to see your day.", retry = false)
                } else {
                    HomeUiState.Quiet("Couldn't load today.", retry = true)
                }
            },
        )
    }

    /** Run one write; on failure undo the optimistic change and say so. */
    fun write(onFailure: () -> Unit, call: () -> Unit) {
        scope.launch {
            val ok = withContext(Dispatchers.IO) { runCatching { call() }.isSuccess }
            if (!ok) {
                onFailure()
                snackbar.showSnackbar("Couldn't save that. Try again.")
            }
        }
    }

    fun onAction(row: HomeRow, action: RowAction) {
        when (action) {
            RowAction.OpenDetails -> {
                val server = prefs.getString(WellbeingSync.PREF_SERVER_URL, WellbeingSync.DEFAULT_SERVER_URL).orEmpty()
                openInBrowser(context, WellbeingSync.normalizeServerUrl(server) + "/tasks")
            }
            RowAction.Skip -> {
                marks[row.id] = RowMark.Skipped
                write(onFailure = { marks.remove(row.id) }) { TodayApi.skipTask(prefs, row.id) }
            }
            RowAction.Restore -> {
                marks[row.id] = RowMark.Open
                write(onFailure = { marks[row.id] = RowMark.Skipped }) { TodayApi.restoreTask(prefs, row.id) }
            }
            RowAction.MoveLater -> {
                hidden[row.id] = true
                write(onFailure = { hidden.remove(row.id) }) { TodayApi.deferTask(prefs, row.id) }
                scope.launch { snackbar.showSnackbar("Moved ${row.title} later") }
            }
            RowAction.Delete -> {
                hidden[row.id] = true
                scope.launch {
                    val deleted = withContext(Dispatchers.IO) {
                        runCatching { TodayApi.deleteTask(prefs, row.id) }.isSuccess
                    }
                    if (!deleted) {
                        hidden.remove(row.id)
                        snackbar.showSnackbar("Couldn't delete that. Try again.")
                        return@launch
                    }
                    val result = snackbar.showSnackbar(
                        message = "Deleted ${row.title}",
                        actionLabel = "Undo",
                        duration = SnackbarDuration.Long,
                    )
                    if (result == SnackbarResult.ActionPerformed) {
                        val restored = withContext(Dispatchers.IO) {
                            runCatching { TodayApi.restoreTask(prefs, row.id) }.isSuccess
                        }
                        if (restored) hidden.remove(row.id) else snackbar.showSnackbar("Couldn't undo that.")
                    }
                }
            }
        }
    }

    /** The circle toggles: open completes (toast with Undo), done reopens. */
    fun complete(row: HomeRow) {
        when (row.mark) {
            RowMark.Skipped -> return
            RowMark.Done -> {
                marks[row.id] = RowMark.Open
                write(onFailure = { marks[row.id] = RowMark.Done }) { TodayApi.restoreTask(prefs, row.id) }
            }
            RowMark.Open -> {
                marks[row.id] = RowMark.Done
                scope.launch {
                    val ok = withContext(Dispatchers.IO) {
                        runCatching { TodayApi.completeTask(prefs, row.id) }.isSuccess
                    }
                    if (!ok) {
                        marks.remove(row.id)
                        snackbar.showSnackbar("Couldn't save that. Try again.")
                        return@launch
                    }
                    val result = snackbar.showSnackbar(
                        message = "Done · ${row.title}",
                        actionLabel = "Undo",
                        duration = SnackbarDuration.Long,
                    )
                    if (result == SnackbarResult.ActionPerformed) {
                        marks[row.id] = RowMark.Open
                        val reopened = withContext(Dispatchers.IO) {
                            runCatching { TodayApi.restoreTask(prefs, row.id) }.isSuccess
                        }
                        if (!reopened) {
                            marks[row.id] = RowMark.Done
                            snackbar.showSnackbar("Couldn't undo that.")
                        }
                    }
                }
            }
        }
    }

    // Revalidate on first show and every return to the tab (ADR-0031).
    LifecycleResumeEffect(Unit) {
        scope.launch { load() }
        onPauseOrDispose { }
    }

    val tokens = LocalJarvisTokens.current
    Box(
        modifier = modifier
            .fillMaxSize()
            .background(tokens.bgPage)
            .testTag("screen_home"),
    ) {
        PullToRefreshBox(
            isRefreshing = refreshing,
            onRefresh = {
                refreshing = true
                scope.launch {
                    marks.clear()
                    hidden.clear()
                    load()
                    refreshing = false
                }
            },
            modifier = Modifier.fillMaxSize(),
        ) {
            when (val current = state) {
                HomeUiState.Loading -> Box(Modifier.fillMaxSize())
                is HomeUiState.Quiet -> QuietLine(
                    line = current.line,
                    onRetry = if (current.retry) {
                        { scope.launch { load() } }
                    } else {
                        null
                    },
                )
                is HomeUiState.Ready -> {
                    val rows = HomeRows.rows(current.day.tasks, marks, hidden.keys)
                    val next = HomeRows.nextLine(
                        current.day.upcoming,
                        OffsetDateTime.now(),
                        ZoneId.systemDefault(),
                    )
                    LazyColumn(
                        modifier = Modifier
                            .fillMaxSize()
                            .padding(horizontal = 16.dp),
                    ) {
                        if (current.fromCache) {
                            item {
                                Text(
                                    text = "Showing the last saved day.",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = tokens.textMuted,
                                    modifier = Modifier
                                        .padding(start = 4.dp, top = 8.dp)
                                        .testTag("home_from_cache"),
                                )
                            }
                        }
                        item {
                            Text(
                                text = HomeRows.heading(LocalDate.now()),
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Medium,
                                color = tokens.textMuted,
                                modifier = Modifier
                                    .padding(start = 4.dp, top = 12.dp, bottom = 4.dp)
                                    .testTag("home_heading"),
                            )
                        }
                        if (next != null) {
                            item {
                                Text(
                                    text = next,
                                    style = MaterialTheme.typography.bodyMedium,
                                    color = tokens.textSecondary,
                                    modifier = Modifier.padding(start = 4.dp, top = 12.dp, bottom = 4.dp),
                                )
                            }
                        }
                        if (rows.isEmpty()) {
                            item {
                                Text(
                                    text = "Nothing left for today.",
                                    style = MaterialTheme.typography.bodyLarge,
                                    color = tokens.textSecondary,
                                    modifier = Modifier.padding(start = 4.dp, top = 16.dp),
                                )
                            }
                        }
                        items(rows, key = { it.id }) { row ->
                            HomeTaskRow(
                                row = row,
                                onComplete = { complete(row) },
                                onAction = { action -> onAction(row, action) },
                            )
                        }
                    }
                }
            }
        }
        SnackbarHost(
            hostState = snackbar,
            modifier = Modifier
                .align(Alignment.BottomCenter)
                .padding(16.dp),
        )
    }
}

@Composable
private fun QuietLine(line: String, onRetry: (() -> Unit)?) {
    val tokens = LocalJarvisTokens.current
    LazyColumn(modifier = Modifier.fillMaxSize().padding(horizontal = 20.dp)) {
        item {
            Row(
                modifier = Modifier.fillMaxWidth().padding(top = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = line,
                    style = MaterialTheme.typography.bodyLarge,
                    color = tokens.textSecondary,
                    modifier = Modifier.weight(1f).testTag("home_quiet"),
                )
                if (onRetry != null) {
                    Box(
                        modifier = Modifier
                            .heightIn(min = 48.dp)
                            .clickable(role = Role.Button, onClick = onRetry)
                            .padding(horizontal = 12.dp)
                            .testTag("home_retry"),
                        contentAlignment = Alignment.Center,
                    ) {
                        Text("Try again", style = MaterialTheme.typography.labelLarge, color = tokens.umber)
                    }
                }
            }
        }
    }
}

/** One task: 48dp circle target, title + meta, 48dp ⋯ menu (mock rows). */
@Composable
internal fun HomeTaskRow(
    row: HomeRow,
    onComplete: () -> Unit,
    onAction: (RowAction) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    var menuOpen by remember { mutableStateOf(false) }
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .heightIn(min = 60.dp)
            .testTag("home_row_${row.id}"),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(
            modifier = Modifier
                .size(48.dp)
                .clip(CircleShape)
                .clickable(enabled = row.mark != RowMark.Skipped, role = Role.Button, onClick = onComplete)
                .semantics {
                    contentDescription = if (row.mark == RowMark.Done) "Reopen ${row.title}" else "Complete ${row.title}"
                }
                .testTag("home_complete_${row.id}"),
            contentAlignment = Alignment.Center,
        ) {
            Circle(row.mark)
        }
        Spacer(Modifier.size(4.dp))
        Column(modifier = Modifier.weight(1f).padding(vertical = 6.dp)) {
            val struck = row.mark != RowMark.Open
            val strikeColor = if (row.mark == RowMark.Done) tokens.textPrimary else tokens.textMuted
            Text(
                text = row.title,
                style = MaterialTheme.typography.titleMedium,
                color = when (row.mark) {
                    RowMark.Open -> tokens.textPrimary
                    RowMark.Done -> tokens.textSecondary
                    RowMark.Skipped -> tokens.textMuted
                },
                modifier = if (struck) {
                    Modifier.handDrawnStrike(strikeColor, dashed = row.mark == RowMark.Skipped)
                } else {
                    Modifier
                },
            )
            Text(
                text = row.meta,
                style = MaterialTheme.typography.bodySmall,
                color = tokens.textMuted,
                modifier = Modifier.testTag("home_meta_${row.id}"),
            )
        }
        Box {
            Box(
                modifier = Modifier
                    .size(48.dp)
                    .clip(RoundedCornerShape(24.dp))
                    .background(if (menuOpen) tokens.bgChip else Color.Transparent)
                    .clickable(role = Role.Button) { menuOpen = true }
                    .semantics { contentDescription = "More actions for ${row.title}" }
                    .testTag("home_menu_${row.id}"),
                contentAlignment = Alignment.Center,
            ) {
                Text("⋯", style = MaterialTheme.typography.headlineSmall, color = tokens.textSecondary)
            }
            DropdownMenu(
                expanded = menuOpen,
                onDismissRequest = { menuOpen = false },
                containerColor = tokens.bgEdit,
                modifier = Modifier.border(1.dp, tokens.borderMenu, RoundedCornerShape(4.dp)),
            ) {
                row.menu.forEach { action ->
                    DropdownMenuItem(
                        text = {
                            Text(
                                text = action.label,
                                style = MaterialTheme.typography.bodyLarge,
                                color = if (action == RowAction.Delete) tokens.red else tokens.textPrimary,
                            )
                        },
                        onClick = {
                            menuOpen = false
                            onAction(action)
                        },
                        modifier = Modifier
                            .heightIn(min = 48.dp)
                            .testTag("home_action_${action.name.lowercase()}"),
                    )
                }
            }
        }
    }
}

@Composable
private fun Circle(mark: RowMark) {
    val tokens = LocalJarvisTokens.current
    when (mark) {
        RowMark.Done -> Box(
            modifier = Modifier.size(24.dp).clip(CircleShape).background(tokens.textPrimary),
            contentAlignment = Alignment.Center,
        ) {
            Text("✓", style = MaterialTheme.typography.labelMedium, color = tokens.bgPage)
        }
        RowMark.Skipped -> Box(
            modifier = Modifier.size(24.dp).drawWithContent {
                drawCircle(
                    color = tokens.textMuted,
                    radius = size.minDimension / 2 - 1.dp.toPx(),
                    style = Stroke(
                        width = 1.5.dp.toPx(),
                        pathEffect = PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 3.dp.toPx())),
                    ),
                )
            }.testTag("home_circle_skipped"),
        )
        RowMark.Open -> Box(
            modifier = Modifier.size(24.dp).border(1.5.dp, tokens.textPrimary, CircleShape),
        )
    }
}

/** The hand-drawn strike across a crossed-off title (solid) or skipped one (dashed). */
private fun Modifier.handDrawnStrike(color: Color, dashed: Boolean): Modifier = drawWithContent {
    drawContent()
    val y = size.height / 2
    val w = size.width
    val path = Path().apply {
        moveTo(-3f, y + 1.dp.toPx())
        cubicTo(w * 0.14f, y - 2.dp.toPx(), w * 0.28f, y + 2.dp.toPx(), w * 0.46f, y - 0.5f.dp.toPx())
        cubicTo(w * 0.64f, y - 3.dp.toPx(), w * 0.82f, y - 1.dp.toPx(), w + 3f, y + 0.5f.dp.toPx())
    }
    drawPath(
        path = path,
        color = color,
        style = Stroke(
            width = (if (dashed) 1.3f else 1.8f).dp.toPx(),
            cap = StrokeCap.Round,
            pathEffect = if (dashed) PathEffect.dashPathEffect(floatArrayOf(4.dp.toPx(), 4.dp.toPx())) else null,
        ),
    )
}
