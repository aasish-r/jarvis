package com.jarvis.wellbeing

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.PixelFormat
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.speech.RecognizerIntent
import android.util.Log
import android.view.KeyEvent
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.ui.platform.ComposeView
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.lifecycle.ViewModelStore
import androidx.lifecycle.ViewModelStoreOwner
import androidx.lifecycle.setViewTreeLifecycleOwner
import androidx.lifecycle.setViewTreeViewModelStoreOwner
import androidx.savedstate.SavedStateRegistry
import androidx.savedstate.SavedStateRegistryController
import androidx.savedstate.SavedStateRegistryOwner
import androidx.savedstate.setViewTreeSavedStateRegistryOwner
import com.jarvis.wellbeing.ui.FocusPauseOverlay
import com.jarvis.wellbeing.ui.FocusPausePhase
import com.jarvis.wellbeing.ui.FocusPauseSession
import com.jarvis.wellbeing.ui.theme.JarvisTheme
import java.text.DateFormat
import java.util.Date
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * When the pause watcher runs, and the one entry point every wake-up calls.
 *
 * The watcher is a foreground service that only runs around focus windows:
 * from shortly before a window starts until it ends. Android only lets an app
 * start one at certain moments, so every such moment calls [wake]: the app
 * opening or closing, an FCM push, boot, and the alarm set for the next cached
 * window. [wake] decides from the cache first (no network), then refreshes the
 * cache from `GET /api/mental/pause/context` and decides again.
 */
object FocusPauseScheduler {
    private const val TAG = "JarvisFocusPause"
    private const val ALARM_REQUEST = 557
    private const val ALARM_WINDOW_MS: Long = 10L * 60L * 1000L

    /** Outlives any one overlay, so an outcome's post finishes after it closes. */
    val scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    fun prefs(context: Context) =
        context.getSharedPreferences(WellbeingSync.PREFS_NAME, Context.MODE_PRIVATE)

    fun store(context: Context) = FocusPause.Store(prefs(context))

    fun paired(context: Context): Boolean =
        prefs(context).getString(WellbeingSync.PREF_DEVICE_TOKEN, "").orEmpty().isNotBlank()

    fun overlayGranted(context: Context): Boolean = Settings.canDrawOverlays(context)

    /** Paired, can see the foreground app, and can draw the pause. */
    fun ready(context: Context): Boolean =
        paired(context) && overlayGranted(context) && WellbeingSync.hasUsageAccess(context)

    /** An FCM push, the app opening or closing, boot or the window alarm. */
    fun wake(context: Context) {
        val app = context.applicationContext
        reconcile(app)
        if (!paired(app)) return
        scope.launch {
            if (refresh(app)) reconcile(app)
        }
    }

    /**
     * Blocking: refresh the cache, then start or stop the watcher. For callers
     * already on a background thread (the 15-minute sync job, an FCM push).
     */
    fun wakeBlocking(context: Context) {
        val app = context.applicationContext
        reconcile(app)
        if (refresh(app)) reconcile(app)
    }

    /** Fetch and cache the pause context. False when unpaired or offline. */
    fun refresh(context: Context): Boolean {
        val api = FocusPauseApi.fromPrefs(prefs(context)) ?: return false
        return try {
            store(context).saveContext(api.fetchContext(), System.currentTimeMillis())
            true
        } catch (e: Exception) {
            Log.i(TAG, "Pause context not refreshed: ${e.message}")
            false
        }
    }

    /** From the cache alone: start the watcher if a window is running or close, and arm the alarm. */
    fun reconcile(context: Context, nowMs: Long = System.currentTimeMillis()) {
        if (!paired(context)) {
            store(context).clear()
            cancelAlarm(context)
            return
        }
        val cached = store(context).context()
        scheduleAlarm(context, cached, nowMs)
        if (!ready(context)) return
        if (FocusPause.mode(cached, nowMs) != FocusPause.Mode.IDLE) startWatcher(context)
    }

    private fun startWatcher(context: Context) {
        try {
            context.startForegroundService(Intent(context, FocusPauseService::class.java))
        } catch (e: Exception) {
            // Android refuses a background start outside its allowed moments;
            // the next wake-up (push, app open, alarm) tries again.
            Log.w(TAG, "Pause watcher not started: ${e.javaClass.simpleName}")
        }
    }

    /**
     * Wake shortly before the next cached window starts ([FocusPause.alarmAt]):
     * always in the future, and none while the pause cannot run here.
     */
    fun scheduleAlarm(context: Context, cached: FocusPause.Context?, nowMs: Long) {
        val at = FocusPause.alarmAt(cached, nowMs, ready(context))
        if (at == null) {
            cancelAlarm(context)
            return
        }
        val alarms = context.getSystemService(AlarmManager::class.java) ?: return
        alarms.setWindow(AlarmManager.RTC_WAKEUP, at, ALARM_WINDOW_MS, alarmIntent(context))
    }

    private fun cancelAlarm(context: Context) {
        context.getSystemService(AlarmManager::class.java)?.cancel(alarmIntent(context))
    }

    private fun alarmIntent(context: Context): PendingIntent = PendingIntent.getBroadcast(
        context,
        ALARM_REQUEST,
        Intent(context, FocusPauseReceiver::class.java).setAction(FocusPauseReceiver.ACTION_WINDOW),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
    )

    /** More › Pause during focus opens the rationale screen through this. */
    fun setupIntent(context: Context): Intent =
        Intent(context, MainActivity::class.java)
            .setAction(MainActivity.ACTION_FOCUS_PAUSE_SETUP)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP)

    fun overlaySettingsIntent(context: Context): Intent =
        Intent(
            Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
            Uri.parse("package:${context.packageName}"),
        )

    fun usageSettingsIntent(): Intent = Intent(Settings.ACTION_USAGE_ACCESS_SETTINGS)
}

/** The window alarm, boot and app updates all wake the scheduler. */
class FocusPauseReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            ACTION_WINDOW,
            Intent.ACTION_BOOT_COMPLETED,
            Intent.ACTION_MY_PACKAGE_REPLACED,
            -> FocusPauseScheduler.wake(context)
        }
    }

    companion object {
        const val ACTION_WINDOW = "com.jarvis.wellbeing.action.FOCUS_WINDOW"
    }
}

/**
 * The foreground watcher. It holds a [FocusPauseController] while a focus
 * window is running or about to, shows a quiet ongoing notification (Android
 * requires one), and stops itself when nothing is running or close.
 */
class FocusPauseService : Service() {
    private var controller: FocusPauseController? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val cached = FocusPauseScheduler.store(this).context()
        val now = System.currentTimeMillis()
        if (!goForeground(notification(cached, now))) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (!FocusPauseScheduler.ready(this)) {
            stop()
            return START_NOT_STICKY
        }
        val running = controller ?: FocusPauseController(
            appContext = applicationContext,
            store = FocusPauseScheduler.store(this),
            api = { FocusPauseApi.fromPrefs(FocusPauseScheduler.prefs(this)) },
            onIdle = { stop() },
            onModeChange = { context, at -> notify(notification(context, at)) },
        ).also { controller = it }
        running.start()
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        controller?.stop()
        controller = null
        super.onDestroy()
    }

    private fun stop() {
        controller?.stop()
        controller = null
        FocusPauseScheduler.scheduleAlarm(
            this,
            FocusPauseScheduler.store(this).context(),
            System.currentTimeMillis(),
        )
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    private fun goForeground(notification: Notification): Boolean = try {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
        true
    } catch (e: Exception) {
        Log.w("JarvisFocusPause", "Pause watcher not in the foreground: ${e.javaClass.simpleName}")
        false
    }

    private fun notify(notification: Notification) {
        getSystemService(NotificationManager::class.java)?.notify(NOTIFICATION_ID, notification)
    }

    private fun notification(cached: FocusPause.Context?, nowMs: Long): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        manager?.createNotificationChannel(
            NotificationChannel(CHANNEL_ID, "Pause during focus", NotificationManager.IMPORTANCE_LOW),
        )
        val time = DateFormat.getTimeInstance(DateFormat.SHORT)
        val active = FocusPause.activeWindow(cached, nowMs)
        val next = FocusPause.nextWindow(cached, nowMs)
        val (title, text) = when {
            active != null -> active.title to "Focus until ${time.format(Date(active.endsAtMs))}"
            next != null -> next.title to "Focus starts at ${time.format(Date(next.startsAtMs))}"
            else -> "Jarvis" to "Checking for focus"
        }
        val open = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return Notification.Builder(this, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(title)
            .setContentText(text)
            .setOngoing(true)
            .setContentIntent(open)
            .build()
    }

    companion object {
        private const val CHANNEL_ID = "focus_pause"
        private const val NOTIFICATION_ID = 5570
    }
}

/** The app in front, as far as the watcher can tell. */
fun interface ForegroundSource {
    fun current(nowMs: Long): String?
}

/**
 * Reads the foreground app from Usage Access events: the package of the most
 * recent `ACTIVITY_RESUMED`. Each poll reads only the last few seconds, so a
 * poll is one cheap binder call.
 */
class UsageForegroundDetector(context: Context) : ForegroundSource {
    private val usage = context.getSystemService(UsageStatsManager::class.java)
    private var cursorMs = 0L
    private var foreground: String? = null

    override fun current(nowMs: Long): String? {
        val manager = usage ?: return null
        val from = if (cursorMs == 0L) nowMs - FIRST_LOOKBACK_MS else cursorMs - OVERLAP_MS
        val events = runCatching { manager.queryEvents(from, nowMs + 1) }.getOrNull() ?: return foreground
        val event = UsageEvents.Event()
        while (events.hasNextEvent()) {
            events.getNextEvent(event)
            @Suppress("DEPRECATION")
            if (event.eventType == UsageEvents.Event.MOVE_TO_FOREGROUND) {
                foreground = event.packageName
            }
        }
        cursorMs = nowMs
        return foreground
    }

    private companion object {
        const val FIRST_LOOKBACK_MS: Long = 3L * 60L * 60L * 1000L
        const val OVERLAP_MS: Long = 2_000L
    }
}

/** Draws a pause and takes it away. */
interface PauseOverlay {
    /** Show [session]'s pause; [onBack] receives the system back gesture. */
    fun show(session: FocusPauseSession, onBack: () -> Unit): Boolean

    fun hide()
}

/**
 * The watch loop: every half second during a running window it reads the
 * foreground app, asks [FocusPause.Watcher] what to do, and shows or closes
 * the pause. It hands each pause to a [FocusPauseSession] and carries out the
 * owner's choice. The service hosts it; the instrumented test drives it
 * directly with a fake context and API.
 */
class FocusPauseController(
    private val appContext: Context,
    private val store: FocusPause.Store,
    private val api: () -> FocusPauseApi?,
    private val ownPackage: String = appContext.packageName,
    private val foreground: ForegroundSource = UsageForegroundDetector(appContext),
    private val overlay: PauseOverlay = FocusPauseOverlayWindow(appContext),
    private val clock: () -> Long = System::currentTimeMillis,
    private val refreshContext: () -> Boolean = { FocusPauseScheduler.refresh(appContext) },
    private val onIdle: () -> Unit = {},
    private val onModeChange: (FocusPause.Context?, Long) -> Unit = { _, _ -> },
    private val scope: CoroutineScope = FocusPauseScheduler.scope,
) : FocusPauseSession.Host {
    private val handler = Handler(Looper.getMainLooper())
    private val watcher = FocusPause.Watcher(ownPackage)
    private val power = appContext.getSystemService(PowerManager::class.java)
    private var running = false
    private var lastMode: FocusPause.Mode? = null
    private var lastWindowId: String? = null
    private var lastRefreshMs = 0L
    private var voiceStartedMs = 0L

    /** The pause on screen (or behind the voice recognizer), if any. */
    var session: FocusPauseSession? = null
        private set

    private val tickRunnable = Runnable { tick() }

    fun start() {
        if (running) return
        running = true
        lastRefreshMs = clock()
        handler.post(tickRunnable)
    }

    fun stop() {
        running = false
        handler.removeCallbacks(tickRunnable)
        if (session != null) {
            overlay.hide()
            session = null
            watcher.closed()
        }
    }

    private fun tick() {
        if (!running) return
        val now = clock()
        val cached = store.context()
        val mode = FocusPause.mode(cached, now)
        val windowId = FocusPause.activeWindow(cached, now)?.timeBlockId
        if (mode != lastMode || windowId != lastWindowId) {
            lastMode = mode
            lastWindowId = windowId
            onModeChange(cached, now)
        }
        if (now - lastRefreshMs >= REFRESH_MS) {
            lastRefreshMs = now
            scope.launch { refreshContext() }
        }
        if (watcher.voiceActive && now - voiceStartedMs > VOICE_TIMEOUT_MS) {
            onVoiceTimeout(now)
        }
        if (mode == FocusPause.Mode.IDLE && session == null) {
            onIdle()
            return
        }
        if (mode == FocusPause.Mode.WATCH || session != null) {
            val step = watcher.tick(cached, now, foreground.current(now), store.openGrants(now))
            when (step) {
                is FocusPause.Step.Show -> show(step.pause, cached, now)
                is FocusPause.Step.Dismiss -> session?.choose(FocusPause.Choice.LEFT)
                is FocusPause.Step.Expire -> closeSilently()
                FocusPause.Step.Nothing -> Unit
            }
        }
        handler.postDelayed(tickRunnable, nextDelay(mode, cached, now))
    }

    private fun nextDelay(mode: FocusPause.Mode, cached: FocusPause.Context?, now: Long): Long {
        if (mode == FocusPause.Mode.ARM && session == null) {
            val start = FocusPause.nextWindow(cached, now)?.startsAtMs ?: return ARM_TICK_MS
            return (start - now).coerceIn(TICK_MS, ARM_TICK_MS)
        }
        return if (power?.isInteractive == false) SCREEN_OFF_TICK_MS else TICK_MS
    }

    private fun show(pause: FocusPause.Decision.Pause, cached: FocusPause.Context?, now: Long) {
        val context = cached ?: return
        val next = FocusPauseSession(
            pause = pause,
            context = context,
            voiceAvailable = voiceAvailable(),
            occurredAtMs = now,
            api = api(),
            scope = scope,
            host = this,
        )
        session = next
        if (!overlay.show(next, ::onSystemBack)) {
            // No overlay permission any more: nothing is asked.
            session = null
            watcher.closed()
        }
    }

    override fun finish(session: FocusPauseSession, effect: FocusPause.Effect) {
        handler.post {
            val now = clock()
            // Only a launch that worked counts as leaving the app; a failed one
            // leaves the owner in it, and it can pause again.
            var left = false
            if (effect.goHome) left = goHome()
            if (effect.openPlanner) left = openPlanner() || left
            if (this.session === session) {
                overlay.hide()
                this.session = null
                watcher.closed(leftApp = left, nowMs = now)
            }
            if (effect.grantOpen) store.grantOpen(session.packageName, now, session.state.openMinutes)
        }
    }

    /** The window ended under the pause: close it and record nothing. */
    private fun closeSilently() {
        FocusPauseVoice.clear()
        overlay.hide()
        session = null
    }

    override fun startVoice(session: FocusPauseSession) {
        handler.post {
            if (this.session !== session) return@post
            watcher.voiceStarted()
            voiceStartedMs = clock()
            overlay.hide()
            FocusPauseVoice.await { text -> handler.post { onVoiceDone(text) } }
            val started = runCatching {
                appContext.startActivity(
                    Intent(appContext, FocusPauseVoiceActivity::class.java)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_NO_ANIMATION),
                )
            }.isSuccess
            if (!started) FocusPauseVoice.deliver(null)
        }
    }

    private fun onVoiceDone(text: String?) {
        if (!watcher.voiceActive) return
        watcher.voiceEnded(clock())
        FocusPauseVoice.clear()
        val current = session ?: return
        current.onVoiceResult(text)
        reshow(current)
    }

    /** The recognizer never answered: end as left if the owner is elsewhere, else show again. */
    private fun onVoiceTimeout(now: Long) {
        FocusPauseVoice.clear()
        val current = session ?: return
        when (watcher.voiceTimedOut(foreground.current(now), now)) {
            is FocusPause.Step.Dismiss -> current.choose(FocusPause.Choice.LEFT)
            else -> reshow(current)
        }
    }

    private fun reshow(current: FocusPauseSession) {
        if (!overlay.show(current, ::onSystemBack)) {
            session = null
            watcher.closed()
        }
    }

    private fun goHome(): Boolean = runCatching {
        appContext.startActivity(
            Intent(Intent.ACTION_MAIN)
                .addCategory(Intent.CATEGORY_HOME)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
    }.isSuccess

    private fun openPlanner(): Boolean {
        val server = FocusPauseScheduler.prefs(appContext)
            .getString(WellbeingSync.PREF_SERVER_URL, WellbeingSync.DEFAULT_SERVER_URL)
        return runCatching {
            appContext.startActivity(
                Intent(Intent.ACTION_VIEW, Uri.parse(FocusPause.plannerUrl(server.orEmpty())))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            )
        }.isSuccess
    }

    private fun voiceAvailable(): Boolean =
        appContext.packageManager
            .queryIntentActivities(Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH), 0)
            .isNotEmpty()

    /** The reply phase's back gesture means "Back to it"; before that, "Back to <block>". */
    fun onSystemBack() {
        val current = session ?: return
        val choice = when (current.state.phase) {
            FocusPausePhase.ASK -> FocusPause.Choice.BACK
            FocusPausePhase.SENDING -> return
            FocusPausePhase.REPLIED -> FocusPause.Choice.BACK_TO_IT
        }
        current.choose(choice)
    }

    private companion object {
        const val TICK_MS = 500L
        const val SCREEN_OFF_TICK_MS = 3_000L
        const val ARM_TICK_MS = 30_000L
        const val REFRESH_MS = 5L * 60L * 1000L
        const val VOICE_TIMEOUT_MS = 60_000L
    }
}

/**
 * The pause as a full-screen overlay window (`TYPE_APPLICATION_OVERLAY`) over
 * the tracked app, drawn in Compose. A window outside an Activity needs its own
 * lifecycle and saved-state owners, which [OverlayOwner] provides.
 */
class FocusPauseOverlayWindow(private val context: Context) : PauseOverlay {
    private val windows = context.getSystemService(WindowManager::class.java)
    private var root: View? = null
    private var owner: OverlayOwner? = null

    override fun show(session: FocusPauseSession, onBack: () -> Unit): Boolean {
        if (root != null) hide()
        if (!Settings.canDrawOverlays(context)) return false
        val lifecycle = OverlayOwner().also { it.create() }
        val compose = ComposeView(context).apply {
            setContent { JarvisTheme { FocusPauseOverlay(session) } }
        }
        val frame = BackFrame(context, onBack).apply {
            addView(compose)
            setViewTreeLifecycleOwner(lifecycle)
            setViewTreeSavedStateRegistryOwner(lifecycle)
            setViewTreeViewModelStoreOwner(lifecycle)
        }
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.MATCH_PARENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE
            title = "Jarvis pause"
        }
        return try {
            windows.addView(frame, params)
            lifecycle.resume()
            root = frame
            owner = lifecycle
            true
        } catch (e: Exception) {
            Log.w("JarvisFocusPause", "Pause overlay not shown: ${e.javaClass.simpleName}")
            lifecycle.destroy()
            false
        }
    }

    override fun hide() {
        val view = root ?: return
        root = null
        runCatching { windows.removeViewImmediate(view) }
        owner?.destroy()
        owner = null
    }

    /** Routes the system back gesture (key or predictive back) to [onBack]. */
    private class BackFrame(context: Context, private val onBack: () -> Unit) : FrameLayout(context) {
        private var callback: Any? = null

        override fun dispatchKeyEvent(event: KeyEvent): Boolean {
            if (event.keyCode == KeyEvent.KEYCODE_BACK) {
                if (event.action == KeyEvent.ACTION_UP) onBack()
                return true
            }
            return super.dispatchKeyEvent(event)
        }

        override fun onAttachedToWindow() {
            super.onAttachedToWindow()
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                val back = OnBackInvokedCallback { onBack() }
                findOnBackInvokedDispatcher()?.registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT,
                    back,
                )
                callback = back
            }
        }

        override fun onDetachedFromWindow() {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                (callback as? OnBackInvokedCallback)?.let {
                    findOnBackInvokedDispatcher()?.unregisterOnBackInvokedCallback(it)
                }
            }
            callback = null
            super.onDetachedFromWindow()
        }
    }

    private class OverlayOwner : LifecycleOwner, SavedStateRegistryOwner, ViewModelStoreOwner {
        private val registry = LifecycleRegistry(this)
        private val savedState = SavedStateRegistryController.create(this)
        override val lifecycle: Lifecycle get() = registry
        override val savedStateRegistry: SavedStateRegistry get() = savedState.savedStateRegistry
        override val viewModelStore: ViewModelStore = ViewModelStore()

        fun create() {
            savedState.performRestore(null)
            registry.handleLifecycleEvent(Lifecycle.Event.ON_CREATE)
        }

        fun resume() {
            registry.handleLifecycleEvent(Lifecycle.Event.ON_START)
            registry.handleLifecycleEvent(Lifecycle.Event.ON_RESUME)
        }

        fun destroy() {
            if (registry.currentState == Lifecycle.State.INITIALIZED) return
            registry.handleLifecycleEvent(Lifecycle.Event.ON_DESTROY)
            viewModelStore.clear()
        }
    }
}

/** Hands the speech recognizer's words from [FocusPauseVoiceActivity] back to the pause. */
object FocusPauseVoice {
    @Volatile
    private var pending: ((String?) -> Unit)? = null

    fun await(callback: (String?) -> Unit) {
        pending = callback
    }

    fun deliver(text: String?) {
        val callback = pending
        pending = null
        callback?.invoke(text)
    }

    fun clear() {
        pending = null
    }
}

/**
 * A see-through trampoline for voice input: the system speech recognizer only
 * answers an Activity, so the pause hides, this starts the recognizer, and the
 * words come back to the pause's field.
 */
class FocusPauseVoiceActivity : ComponentActivity() {
    private var delivered = false

    private val recognizer = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        val words = result.data
            ?.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS)
            ?.firstOrNull()
        deliver(if (result.resultCode == RESULT_OK) words else null)
        finish()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (savedInstanceState != null) return
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
            .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            .putExtra(RecognizerIntent.EXTRA_PROMPT, "What pulled you here?")
        val launched = runCatching { recognizer.launch(intent) }.isSuccess
        if (!launched) {
            deliver(null)
            finish()
        }
    }

    override fun onDestroy() {
        if (isFinishing) deliver(null)
        super.onDestroy()
    }

    private fun deliver(text: String?) {
        if (delivered) return
        delivered = true
        FocusPauseVoice.deliver(text)
    }
}
