package com.jarvis.spike.helper

import android.content.Context
import androidx.work.*
import com.google.firebase.messaging.FirebaseMessaging
import java.util.concurrent.TimeUnit

private val net = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

class GrantWorker(private val ctx: Context, params: WorkerParameters) : Worker(ctx, params) {
    override fun doWork(): Result {
        val source = inputData.getString("source") ?: "push"
        val pushAt = inputData.getLong("pushReceivedAt", System.currentTimeMillis())
        val vault = KeyVault(ctx, Env.userId(ctx))
        return try {
            vault.ensureTasksDek()
            val flow = GrantFlow(Env.api(ctx), vault, PrefsState(ctx), PrefsWakeLog(ctx), Env.DEVICE_ID,
                idle = { Env.idleState(ctx) }, net = { Env.networkType(ctx) })
            val out = flow.run(source, pushAt)
            android.util.Log.i("SpikeHelper", "grant source=$source status=${out.record.status} latencyMs=${out.record.pushToGrantMs}")
            Result.success()
        } catch (e: ApiException) {
            android.util.Log.w("SpikeHelper", "grant http ${e.status} ${e.code}")
            if (e.status >= 500 && runAttemptCount < 5) Result.retry() else Result.failure()
        } catch (e: java.io.IOException) {
            android.util.Log.w("SpikeHelper", "grant io ${e.javaClass.simpleName}")
            if (runAttemptCount < 5) Result.retry() else Result.failure()
        }
    }
}

class RegisterWorker(private val ctx: Context, params: WorkerParameters) : Worker(ctx, params) {
    override fun doWork(): Result = try {
        val token = com.google.android.gms.tasks.Tasks.await(FirebaseMessaging.getInstance().token, 30, TimeUnit.SECONDS)
        Env.api(ctx).registerDevice(Env.DEVICE_ID, token)
        android.util.Log.i("SpikeHelper", "registered helper device")
        Result.success()
    } catch (e: Exception) {
        android.util.Log.w("SpikeHelper", "register failed ${e.javaClass.simpleName}")
        if (runAttemptCount < 5) Result.retry() else Result.failure()
    }
}

object Scheduler {
    fun enqueuePush(ctx: Context, pushReceivedAt: Long) {
        val req = OneTimeWorkRequestBuilder<GrantWorker>()
            .setExpedited(OutOfQuotaPolicy.RUN_AS_NON_EXPEDITED_WORK_REQUEST)
            .setConstraints(net)
            .setInputData(workDataOf("source" to "push", "pushReceivedAt" to pushReceivedAt))
            .build()
        WorkManager.getInstance(ctx).enqueue(req)
    }

    fun enqueueNow(ctx: Context, source: String) {
        val req = OneTimeWorkRequestBuilder<GrantWorker>()
            .setConstraints(net)
            .setInputData(workDataOf("source" to source, "pushReceivedAt" to System.currentTimeMillis()))
            .build()
        WorkManager.getInstance(ctx).enqueue(req)
    }

    fun schedulePeriodic(ctx: Context) {
        // pushReceivedAt defaults to the poll time, so periodic latency is poll-to-grant only.
        val req = PeriodicWorkRequestBuilder<GrantWorker>(15, TimeUnit.MINUTES)
            .setConstraints(net)
            .setInputData(workDataOf("source" to "periodic"))
            .build()
        WorkManager.getInstance(ctx).enqueueUniquePeriodicWork("periodic-poll", ExistingPeriodicWorkPolicy.KEEP, req)
    }

    fun register(ctx: Context) {
        val req = OneTimeWorkRequestBuilder<RegisterWorker>().setConstraints(net)
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS).build()
        WorkManager.getInstance(ctx).enqueueUniqueWork("register", ExistingWorkPolicy.REPLACE, req)
    }
}
