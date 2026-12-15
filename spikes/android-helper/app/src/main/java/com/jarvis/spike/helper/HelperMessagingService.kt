package com.jarvis.spike.helper

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

class HelperMessagingService : FirebaseMessagingService() {
    override fun onMessageReceived(message: RemoteMessage) {
        val receivedAt = System.currentTimeMillis()
        if (message.data["type"] != "jobs-ready") return
        android.util.Log.i("SpikeHelper", "push jobs-ready")
        Scheduler.enqueuePush(applicationContext, receivedAt)
    }

    override fun onNewToken(token: String) {
        Scheduler.register(applicationContext)
    }
}
