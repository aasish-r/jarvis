package com.jarvis.wellbeing.ui

import android.content.Context
import android.content.Intent
import android.net.Uri

/**
 * The one browser hop the phone offers: open the paired server URL. Coaching
 * consent, push level and method editing live on the web Settings page (the
 * phone is a paired device, not an account), and the fallback cards' "Open web
 * app" action uses the same intent.
 */
fun openInBrowser(context: Context, url: String) {
    val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    runCatching { context.startActivity(intent) }
}
