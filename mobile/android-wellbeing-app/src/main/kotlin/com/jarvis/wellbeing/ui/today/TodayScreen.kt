package com.jarvis.wellbeing.ui.today

import android.content.Context
import android.content.SharedPreferences
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.LifecycleResumeEffect
import com.jarvis.wellbeing.TodayApi
import com.jarvis.wellbeing.TodaySchedule
import com.jarvis.wellbeing.WellbeingSync
import com.jarvis.wellbeing.data.cache.AndroidConnectivityMonitor
import com.jarvis.wellbeing.data.cache.CachingTodaySource
import com.jarvis.wellbeing.data.cache.OfflineCacheProvider
import com.jarvis.wellbeing.data.cache.TodayFetch
import com.jarvis.wellbeing.data.cache.TodayLoad
import com.jarvis.wellbeing.data.coaching.CoachingApiClient
import com.jarvis.wellbeing.data.coaching.CoachingSnapshotStore
import com.jarvis.wellbeing.data.coaching.CoachingTodayState
import com.jarvis.wellbeing.data.coaching.DispositionOutcome
import com.jarvis.wellbeing.data.coaching.ResolveRequest
import com.jarvis.wellbeing.data.coaching.todayCoachingState
import com.jarvis.wellbeing.ui.coaching.CoachingDispositionSheet
import com.jarvis.wellbeing.ui.coaching.CoachingNextStep
import com.jarvis.wellbeing.ui.coaching.CoachingReasonTarget
import com.jarvis.wellbeing.ui.coaching.CoachingTodayBlock
import com.jarvis.wellbeing.ui.components.JarvisHeader
import com.jarvis.wellbeing.ui.theme.JarvisPill
import com.jarvis.wellbeing.ui.theme.LocalJarvisTokens
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZoneId

/** The state a load can land in; failures stay quiet per the witness framing. */
private sealed interface TodayUiState {
    data object Loading : TodayUiState

    /** [fromCache] is true when the read-only cache served an offline day. */
    data class Ready(val day: TodaySchedule.Today, val fromCache: Boolean) : TodayUiState

    /** A quiet line instead of a card — never red, never a retry button. */
    data class Quiet(val line: String) : TodayUiState
}

/**
 * Mockup A2 · Today — the day at a glance, one tab away from chat.
 *
 * Loads `/api/planner/device/today` and `/api/planner/device/tasks` with the
 * paired device token, splits the calendar into Now / Upcoming, and lists the
 * day's tasks with their life areas. Refreshes on first show, on resume, and on
 * pull-to-refresh. Every failure renders a quiet line: the tab witnesses the
 * day, it does not shout.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TodayScreen(
    modifier: Modifier = Modifier,
    badge: String? = null,
    onOpenBell: () -> Unit = {},
    onOpenChat: () -> Unit = {},
) {
    val context = LocalContext.current
    val prefs = remember(context) {
        context.getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)
    }
    // ADR-0031: the day reads through the Room cache; actions stay network-only.
    val connectivity = remember(context) { AndroidConnectivityMonitor(context) }
    val cache = remember(context) { OfflineCacheProvider.get(context) }
    val todaySource = remember(prefs, cache, connectivity) {
        CachingTodaySource(
            fetchOnline = { fetchDay(prefs) },
            cache = cache,
            connectivity = connectivity,
        )
    }
    val coachingClient = remember(prefs) { CoachingApiClient.fromPrefs(prefs) }
    val coachingStore = remember(prefs) { CoachingSnapshotStore(prefs) }
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf<TodayUiState>(TodayUiState.Loading) }
    var refreshing by remember { mutableStateOf(false) }
    var addingTask by remember { mutableStateOf(false) }
    var offline by remember { mutableStateOf(!connectivity.isOnline()) }

    // Coaching (#191/#200) is its own read, with its own quiet failure: the
    // planner day must render even when the coaching route is unavailable.
    var coaching by remember { mutableStateOf<CoachingTodayState>(CoachingTodayState.Hidden) }
    var coachingBusy by remember { mutableStateOf<String?>(null) }
    var coachingNotice by remember { mutableStateOf<String?>(null) }
    var coachingNextStep by remember { mutableStateOf<CoachingNextStep?>(null) }
    var reasonTarget by remember { mutableStateOf<CoachingReasonTarget?>(null) }
    var reasonSaving by remember { mutableStateOf(false) }
    var reasonError by remember { mutableStateOf<String?>(null) }

    suspend fun loadCoaching() {
        val today = LocalDate.now()
        val remote: Result<com.jarvis.wellbeing.data.coaching.CoachingTodaySnapshot?> =
            withContext(Dispatchers.IO) { runCatching { coachingClient.loadToday() } }
        val cached = coachingStore.read()
        coaching = todayCoachingState(
            remote = remote,
            cached = cached,
            today = today,
            offline = !connectivity.isOnline(),
        )
        // Replace, never merge: a successful read is the whole truth for today.
        remote.getOrNull()?.let(coachingStore::write)
    }

    suspend fun load() {
        val result = withContext(Dispatchers.IO) {
            try {
                Result.success(todaySource.loadToday())
            } catch (t: Throwable) {
                Result.failure(t)
            }
        }
        offline = !connectivity.isOnline()
        state = result.fold(
            onSuccess = { loaded ->
                when {
                    // Offline with nothing cached yet: say so quietly.
                    loaded.day == null && loaded.fromCache ->
                        TodayUiState.Quiet("Offline — nothing cached for today yet.")
                    loaded.day == null -> TodayUiState.Quiet("Nothing from today yet.")
                    else -> TodayUiState.Ready(loaded.day, fromCache = loaded.fromCache)
                }
            },
            onFailure = { t ->
                if (t is TodayApi.HttpStatusException && t.statusCode == 401) {
                    TodayUiState.Quiet("Pair this device to see your day.")
                } else {
                    TodayUiState.Quiet("Nothing from today yet.")
                }
            },
        )
        loadCoaching()
    }

    suspend fun act(action: suspend () -> Unit) {
        withContext(Dispatchers.IO) {
            try {
                action()
            } catch (_: Exception) {
                // A failed action leaves the day as-is; the refresh below reconciles.
            }
        }
        load()
    }

    /**
     * Resolve one coaching day item or answer one digest observation. `Done` is
     * one tap; a drop may carry an optional reason, and the sheet may save with
     * none at all (ADR-0035).
     */
    fun resolveCoaching(
        target: CoachingReasonTarget,
        outcome: DispositionOutcome,
        reason: com.jarvis.wellbeing.data.coaching.DispositionReason? = null,
    ) {
        if (reasonSaving) return
        reasonSaving = true
        reasonError = null
        coachingBusy = target.key()
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    when (target) {
                        is CoachingReasonTarget.Item -> coachingClient.resolve(
                            ResolveRequest(
                                refType = target.refType,
                                refId = target.refId,
                                outcome = outcome,
                                reason = reason,
                            ),
                        )

                        is CoachingReasonTarget.Digest -> {
                            coachingClient.answerDigest(
                                itemId = target.itemId,
                                outcome = outcome,
                                reason = reason,
                            )
                            null
                        }
                    }
                }
            }
            reasonSaving = false
            coachingBusy = null
            result.fold(
                onSuccess = { resolved ->
                    reasonTarget = null
                    coachingNotice = null
                    coachingNextStep = resolved?.nextStep
                        ?.takeIf { it.isNotBlank() }
                        ?.let(::CoachingNextStep)
                    loadCoaching()
                },
                onFailure = {
                    // Keep the card and the sheet; the day is unchanged.
                    reasonError = "Couldn't save that. Your day is unchanged."
                    coachingNotice = "Couldn't save that. Your day is unchanged."
                },
            )
        }
    }

    val today = LocalDate.now()
    val coachingBlock: @Composable () -> Unit = {
        CoachingTodayBlock(
            state = coaching,
            today = today,
            now = OffsetDateTime.now(ZoneId.systemDefault()),
            busyRef = coachingBusy,
            notice = coachingNotice,
            nextStep = coachingNextStep,
            onDone = { item ->
                item.refType?.let { refType ->
                    resolveCoaching(
                        CoachingReasonTarget.Item(
                            refType = refType,
                            refId = item.refId,
                            title = item.title,
                        ),
                        DispositionOutcome.Done,
                    )
                }
            },
            onReason = { reasonTarget = it },
            onDigestDone = { item ->
                resolveCoaching(
                    CoachingReasonTarget.Digest(
                        itemId = item.id,
                        title = item.statement,
                    ),
                    DispositionOutcome.Done,
                )
            },
            onTalkItThrough = {
                coachingNextStep = null
                onOpenChat()
            },
            onLater = { coachingNextStep = null },
        )
    }

    reasonTarget?.let { target ->
        CoachingDispositionSheet(
            title = "Why is it dropped?",
            pending = reasonSaving,
            error = reasonError,
            onDismiss = {
                reasonTarget = null
                reasonError = null
            },
            onSave = { reason ->
                resolveCoaching(target, DispositionOutcome.Dropped, reason)
            },
        )
    }

    // ADR-0031: the schedule is cached read-only; returning to the tab is the
    // natural moment to revalidate against the server. This effect also fires on
    // first show, so no separate initial load is needed.
    LifecycleResumeEffect(Unit) {
        scope.launch { load() }
        onPauseOrDispose { }
    }

    if (addingTask) {
        AddTaskDialog(
            onDismiss = { addingTask = false },
            onConfirm = { title, lifeArea ->
                addingTask = false
                scope.launch { act { TodayApi.createTask(prefs, addTaskBody(title, lifeArea)) } }
            },
        )
    }

    val tokens = LocalJarvisTokens.current
    PullToRefreshBox(
        isRefreshing = refreshing,
        onRefresh = {
            refreshing = true
            scope.launch {
                load()
                refreshing = false
            }
        },
        modifier = modifier
            .fillMaxSize()
            .background(tokens.bgPage)
            .testTag("screen_today"),
    ) {
        when (val current = state) {
            is TodayUiState.Loading -> Box(
                modifier = Modifier.fillMaxSize(),
                contentAlignment = Alignment.Center,
            ) {
                CircularProgressIndicator(color = tokens.gold, strokeWidth = 2.dp)
            }

            is TodayUiState.Quiet -> QuietBody(
                line = current.line,
                badge = badge,
                onOpenBell = onOpenBell,
                coaching = coachingBlock,
            )

            is TodayUiState.Ready -> TodayBody(
                day = current.day,
                offline = offline,
                fromCache = current.fromCache,
                badge = badge,
                onOpenBell = onOpenBell,
                coaching = coachingBlock,
                onSnooze = { slot -> scope.launch { act { TodayApi.snooze(prefs, slot.id) } } },
                onComplete = { slot -> scope.launch { act { TodayApi.complete(prefs, slot.id) } } },
                onAddTask = { if (!offline) addingTask = true },
                onLogQuota = { quota ->
                    scope.launch { act { TodayApi.logQuota(prefs, quota.seriesId) } }
                },
            )
        }
    }
}

/** The `POST /device/tasks` body for a task entered in the "+ Add task" dialog. */
internal fun addTaskBody(title: String, lifeArea: String): String =
    org.json.JSONObject()
        .put("title", title.trim())
        .put("life_area", if (lifeArea == "work") "work" else "personal")
        .toString()

/**
 * Fetch today's raw slots, tasks and quota cards (ADR-0031). The calendar, the
 * tasks-due list and the quota cards are independent routes/reads; one failing
 * (non-auth) must not blank the other, so each degrades to empty. A `401`
 * propagates so the caller can show the pairing line rather than an empty day.
 */
private suspend fun fetchDay(
    prefs: SharedPreferences,
): TodayFetch {
    val slots = runCatching { TodaySchedule.parse(TodayApi.getToday(prefs)) }
        .getOrElse { if (it is TodayApi.HttpStatusException && it.statusCode == 401) throw it else emptyList() }
    val board = runCatching { TodaySchedule.parseTaskBoard(TodayApi.getTasks(prefs)) }
        .getOrElse {
            if (it is TodayApi.HttpStatusException && it.statusCode == 401) throw it
            TodaySchedule.TaskBoard(emptyList(), emptyList())
        }
    return TodayFetch(slots = slots, tasks = board.tasks, quotas = board.quotas)
}

@Composable
private fun QuietBody(
    line: String,
    badge: String?,
    onOpenBell: () -> Unit,
    coaching: @Composable () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp, vertical = 6.dp),
    ) {
        JarvisHeader(
            badge = badge,
            onBellClick = onOpenBell,
            contentPadding = PaddingValues(end = 6.dp),
        ) {
            PageHead(eyebrow = "", heading = "Today")
        }
        coaching()
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(top = 48.dp),
            contentAlignment = Alignment.TopCenter,
        ) {
            Text(
                text = line,
                style = MaterialTheme.typography.headlineSmall,
                color = tokens.textDim,
                fontStyle = FontStyle.Italic,
            )
        }
    }
}

@Composable
private fun TodayBody(
    day: TodaySchedule.Today,
    offline: Boolean,
    fromCache: Boolean,
    badge: String?,
    onOpenBell: () -> Unit,
    coaching: @Composable () -> Unit,
    onSnooze: (TodaySchedule.Slot) -> Unit,
    onComplete: (TodaySchedule.Slot) -> Unit,
    onAddTask: () -> Unit,
    onLogQuota: (TodaySchedule.Quota) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 16.dp),
        verticalArrangement = Arrangement.spacedBy(9.dp),
    ) {
        item {
            JarvisHeader(
                badge = badge,
                onBellClick = onOpenBell,
                contentPadding = PaddingValues(end = 6.dp),
            ) {
                PageHead(eyebrow = day.eyebrow, heading = "Today")
            }
        }

        // The coaching block sits under PageHead and above Now (#191/#200):
        // day line, the items needing a decision, then the digest row.
        item { coaching() }

        // ADR-0031: a quiet inline line when the day is served from the cache
        // and no new action can be taken; never a red error.
        if (offline || fromCache) {
            item { OfflineNote() }
        }

        val now = day.now
        when {
            now != null -> {
                item { SectionLabel("Now", first = true) }
                item {
                    NowCard(
                        now,
                        offline = offline,
                        onSnooze = { onSnooze(now) },
                        onComplete = { onComplete(now) },
                    )
                }
            }

            day.upcoming.isEmpty() -> item {
                Text(
                    text = "Nothing on the calendar today.",
                    style = MaterialTheme.typography.headlineSmall,
                    color = tokens.textDim,
                    modifier = Modifier.padding(horizontal = 6.dp, vertical = 12.dp),
                )
            }
        }

        if (day.upcoming.isNotEmpty()) {
            item { SectionLabel("Upcoming", first = now == null) }
            items(day.upcoming, key = { it.id }) { slot -> BlockCard(slot) }
        }

        // On repeat: one warm card per quota the week still needs (#279). Network
        // only — a quota log is a write, so the cache never serves one offline.
        // The label stays cadence language, not "Habits": a quota need not be
        // goal-linked, and the glossary reserves Habit for a goal-linked one.
        if (day.quotas.isNotEmpty()) {
            item { SectionLabel("On repeat", first = false) }
            items(day.quotas, key = { it.seriesId }) { quota ->
                QuotaCard(
                    quota = quota,
                    enabled = !offline && !fromCache,
                    onLog = { onLogQuota(quota) },
                )
            }
        }

        // Always reachable: "+ Add task" lives here even on an empty day.
        item { SectionLabel("Tasks due", first = false) }
        item { TasksCard(day.tasks, enabled = !offline, onAddTask) }

        item { Spacer(Modifier.height(10.dp)) }
    }
}

/** A quiet offline notice on the Today tab (ADR-0031). */
@Composable
private fun OfflineNote() {
    val tokens = LocalJarvisTokens.current
    Text(
        text = "Offline — showing your cached day. Reconnect to make changes.",
        style = MaterialTheme.typography.bodySmall,
        color = tokens.textMuted,
        fontStyle = FontStyle.Italic,
        modifier = Modifier
            .padding(horizontal = 6.dp)
            .testTag("today_offline_notice"),
    )
}

@Composable
private fun SectionLabel(text: String, first: Boolean) {
    val tokens = LocalJarvisTokens.current
    Text(
        text = text.uppercase(),
        style = MaterialTheme.typography.labelSmall,
        color = tokens.textDim,
        modifier = Modifier.padding(
            start = 2.dp,
            end = 2.dp,
            top = if (first) 4.dp else 12.dp,
            bottom = 1.dp,
        ),
    )
}

@Composable
private fun NowCard(
    slot: TodaySchedule.Slot,
    offline: Boolean,
    onSnooze: () -> Unit,
    onComplete: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    BlockShell(accentGold = true) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = timeRange(slot),
                style = MaterialTheme.typography.labelMedium,
                color = tokens.textDim,
            )
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(
                    modifier = Modifier
                        .size(6.dp)
                        .clip(RoundedCornerShape(3.dp))
                        .background(tokens.gold),
                )
                Spacer(Modifier.width(6.dp))
                Text(
                    text = TodaySchedule.statusLine(slot, OffsetDateTime.now(ZoneId.systemDefault())),
                    style = MaterialTheme.typography.labelMedium,
                    color = tokens.textMuted,
                )
            }
        }
        Spacer(Modifier.height(5.dp))
        Text(
            text = slot.title,
            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.SemiBold),
            color = tokens.textPrimary,
        )
        Spacer(Modifier.height(11.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(
                onClick = onSnooze,
                enabled = !offline,
                shape = MaterialTheme.shapes.medium,
                colors = ButtonDefaults.outlinedButtonColors(contentColor = tokens.textMuted),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
            ) {
                Text("Snooze 10 min", style = MaterialTheme.typography.bodySmall)
            }
            Button(
                onClick = onComplete,
                enabled = !offline,
                shape = MaterialTheme.shapes.medium,
                colors = ButtonDefaults.buttonColors(
                    containerColor = tokens.textPrimary,
                    contentColor = tokens.bgPage,
                ),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
            ) {
                Text("Complete", style = MaterialTheme.typography.bodySmall)
            }
        }
    }
}

@Composable
private fun BlockCard(slot: TodaySchedule.Slot) {
    val tokens = LocalJarvisTokens.current
    BlockShell(accentGold = false) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = timeRange(slot),
                style = MaterialTheme.typography.labelMedium,
                color = tokens.textDim,
            )
            TypeChip(slot.type)
        }
        Spacer(Modifier.height(5.dp))
        Text(
            text = slot.title,
            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.SemiBold),
            color = tokens.textPrimary,
        )
    }
}

/**
 * One quota card on the Today tab (#279): the title, the server's one progress
 * line ("1 of 3 this week · 2 left"), the quiet cadence line, and one Log it
 * gesture. The copy is the server's so Today and the web board cannot drift.
 * Log it is network-only, like "+ Add task": disabled offline or on a cached
 * day, with no offline write queue (ADR-0031 stays read-only).
 */
@Composable
private fun QuotaCard(
    quota: TodaySchedule.Quota,
    enabled: Boolean,
    onLog: () -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    BlockShell(accentGold = false) {
        Text(
            text = quota.title,
            style = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.SemiBold),
            color = tokens.textPrimary,
        )
        Spacer(Modifier.height(4.dp))
        Text(
            text = quota.progressLabel,
            style = MaterialTheme.typography.bodyMedium,
            color = tokens.textMuted,
        )
        Spacer(Modifier.height(2.dp))
        Text(
            text = quota.cadenceLabel,
            style = MaterialTheme.typography.labelSmall,
            color = tokens.textDim,
        )
        Spacer(Modifier.height(9.dp))
        Text(
            text = "Log it",
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) tokens.gold else tokens.textDisabled,
            modifier = Modifier
                .padding(vertical = 3.dp)
                .testTag("today_log_quota")
                .clickable(enabled = enabled, onClick = onLog),
        )
    }
}

/**
 * The mockup card anatomy: `bg.card`, 1px `border.default`, 8px radius, 15/13
 * padding. [accentGold] draws the 3px gold left edge that marks the live block.
 */
@Composable
private fun BlockShell(accentGold: Boolean, content: @Composable ColumnScope.() -> Unit) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(8.dp)
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .background(tokens.bgCard, shape)
            .border(1.dp, tokens.borderDefault, shape),
    ) {
        if (accentGold) {
            Box(
                modifier = Modifier
                    .width(3.dp)
                    .fillMaxHeight()
                    .clip(RoundedCornerShape(topStart = 8.dp, bottomStart = 8.dp))
                    .background(tokens.gold),
            )
        }
        Column(
            modifier = Modifier
                .weight(1f)
                .padding(horizontal = 15.dp, vertical = 13.dp),
            content = content,
        )
    }
}

@Composable
private fun TypeChip(type: String) {
    val tokens = LocalJarvisTokens.current
    val (bg, fg) = when (type) {
        "personal" -> tokens.lifePersonalBg to tokens.lifePersonalText
        "focus", "task" -> tokens.lifeWorkBg to tokens.lifeWorkText
        else -> tokens.bgChip to tokens.textMuted
    }
    Box(
        modifier = Modifier
            .clip(JarvisPill)
            .background(bg)
            .padding(horizontal = 8.dp, vertical = 3.dp),
    ) {
        Text(
            text = type.uppercase(),
            style = MaterialTheme.typography.labelSmall,
            color = fg,
        )
    }
}

@Composable
private fun TasksCard(tasks: List<TodaySchedule.Task>, enabled: Boolean, onAddTask: () -> Unit) {
    val tokens = LocalJarvisTokens.current
    val shape = RoundedCornerShape(8.dp)
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .background(tokens.bgCard, shape)
            .border(1.dp, tokens.borderDefault, shape)
            .padding(start = 14.dp, end = 14.dp, top = 4.dp, bottom = 10.dp),
    ) {
        tasks.forEachIndexed { index, task ->
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(vertical = 7.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Box(
                    modifier = Modifier
                        .size(15.dp)
                        .border(1.5.dp, tokens.borderDefault, RoundedCornerShape(4.dp)),
                )
                Spacer(Modifier.width(10.dp))
                Text(
                    text = task.title,
                    style = MaterialTheme.typography.bodyMedium,
                    color = tokens.textPrimary,
                    modifier = Modifier.weight(1f),
                )
                LifeAreaChip(task.lifeArea)
            }
            if (index < tasks.lastIndex) {
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(1.dp)
                        .background(tokens.borderSubtle),
                )
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(
            text = "+ Add task",
            style = MaterialTheme.typography.labelLarge,
            color = if (enabled) tokens.gold else tokens.textDisabled,
            modifier = Modifier
                .padding(vertical = 4.dp)
                .testTag("today_add_task")
                .clickable(enabled = enabled, onClick = onAddTask),
        )
    }
}

/** The work/personal chip on a tasks-due row, driven by the device life area. */
@Composable
private fun LifeAreaChip(lifeArea: String) {
    val tokens = LocalJarvisTokens.current
    val work = lifeArea == "work"
    val (bg, fg) = if (work) {
        tokens.lifeWorkBg to tokens.lifeWorkText
    } else {
        tokens.lifePersonalBg to tokens.lifePersonalText
    }
    Box(
        modifier = Modifier
            .clip(JarvisPill)
            .background(bg)
            .padding(horizontal = 8.dp, vertical = 3.dp),
    ) {
        Text(
            text = TodaySchedule.taskChip(lifeArea).uppercase(),
            style = MaterialTheme.typography.labelSmall,
            color = fg,
        )
    }
}

/**
 * The "+ Add task" sheet: a title field plus a work/personal picker. Composes
 * the `POST /device/tasks` body and hands it back; the caller refreshes.
 */
@Composable
private fun AddTaskDialog(
    onDismiss: () -> Unit,
    onConfirm: (title: String, lifeArea: String) -> Unit,
) {
    val tokens = LocalJarvisTokens.current
    var title by remember { mutableStateOf("") }
    var lifeArea by remember { mutableStateOf("personal") }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = tokens.bgCard,
        title = {
            Text(
                text = "Add a task",
                style = MaterialTheme.typography.headlineSmall,
                color = tokens.textPrimary,
            )
        },
        text = {
            Column {
                OutlinedTextField(
                    value = title,
                    onValueChange = { title = it },
                    singleLine = true,
                    label = { Text("What needs doing?") },
                    modifier = Modifier
                        .fillMaxWidth()
                        .testTag("add_task_title"),
                )
                Spacer(Modifier.height(14.dp))
                Text(
                    text = "Life area",
                    style = MaterialTheme.typography.labelSmall,
                    color = tokens.textMuted,
                )
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf("work", "personal").forEach { area ->
                        val selected = lifeArea == area
                        Box(
                            modifier = Modifier
                                .clip(JarvisPill)
                                .background(if (selected) tokens.goldPale else tokens.bgChip)
                                .border(
                                    1.dp,
                                    if (selected) tokens.borderFocus else tokens.borderDefault,
                                    JarvisPill,
                                )
                                .clickable { lifeArea = area }
                                .padding(horizontal = 14.dp, vertical = 7.dp)
                                .testTag("add_task_area_$area"),
                            contentAlignment = Alignment.Center,
                        ) {
                            Text(
                                text = area.replaceFirstChar { it.uppercaseChar() },
                                style = MaterialTheme.typography.bodyMedium,
                                color = if (selected) tokens.gold else tokens.textMuted,
                            )
                        }
                    }
                }
            }
        },
        confirmButton = {
            Button(
                onClick = { onConfirm(title, lifeArea) },
                enabled = title.isNotBlank(),
                shape = MaterialTheme.shapes.medium,
                colors = ButtonDefaults.buttonColors(
                    containerColor = tokens.textPrimary,
                    contentColor = tokens.bgPage,
                ),
            ) {
                Text("Add task", style = MaterialTheme.typography.bodySmall)
            }
        },
        dismissButton = {
            OutlinedButton(
                onClick = onDismiss,
                shape = MaterialTheme.shapes.medium,
                colors = ButtonDefaults.outlinedButtonColors(contentColor = tokens.textMuted),
            ) {
                Text("Cancel", style = MaterialTheme.typography.bodySmall)
            }
        },
    )
}

@Composable
private fun PageHead(eyebrow: String, heading: String) {
    val tokens = LocalJarvisTokens.current
    Column(modifier = Modifier.padding(horizontal = 6.dp, vertical = 6.dp)) {
        if (eyebrow.isNotEmpty()) {
            Text(
                text = eyebrow.uppercase(),
                style = MaterialTheme.typography.labelSmall,
                color = tokens.textDim,
            )
            Spacer(Modifier.height(6.dp))
        }
        Text(
            text = heading,
            style = MaterialTheme.typography.headlineMedium,
            color = tokens.textPrimary,
        )
    }
}

private fun timeRange(slot: TodaySchedule.Slot): String =
    TodaySchedule.formatRange(slot.startsAt, slot.endsAt, ZoneId.systemDefault())

/** The stable key the day item's busy state is tracked under. */
private fun CoachingReasonTarget.key(): String = when (this) {
    is CoachingReasonTarget.Item -> "${refType.wire}:$refId"
    is CoachingReasonTarget.Digest -> "digest:$itemId"
}
