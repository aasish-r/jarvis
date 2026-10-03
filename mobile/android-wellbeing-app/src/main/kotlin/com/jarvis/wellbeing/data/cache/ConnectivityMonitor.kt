package com.jarvis.wellbeing.data.cache

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.distinctUntilChanged

/**
 * How the app decides whether the network is reachable (ADR-0031). The offline
 * cache reads from this: online means "fetch and refresh the cache", offline
 * means "serve the last snapshot and disable sending".
 *
 * [isOnline] answers the moment-to-moment question; [onlineFlow] drives the
 * reconnect refresh so a device coming back from airplane mode re-syncs without
 * the user lifting a finger.
 */
interface ConnectivityMonitor {
    /** True when a validated internet-capable network is available right now. */
    fun isOnline(): Boolean

    /**
     * Emits the current state immediately, then every change. Distinct until
     * changed so a burst of link-property callbacks does not re-trigger a fetch.
     */
    fun onlineFlow(): Flow<Boolean>
}

/**
 * [ConnectivityMonitor] over Android's `ConnectivityManager`. `ACCESS_NETWORK_STATE`
 * is already declared, so no permission change is needed.
 */
class AndroidConnectivityMonitor(context: Context) : ConnectivityMonitor {
    private val manager = context.applicationContext
        .getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager

    override fun isOnline(): Boolean {
        val network = manager.activeNetwork ?: return false
        val capabilities = manager.getNetworkCapabilities(network) ?: return false
        return capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) &&
            capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
    }

    override fun onlineFlow(): Flow<Boolean> = callbackFlow {
        // Seed with the current state so a collector knows where it stands
        // before the first callback fires.
        trySend(isOnline())
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) {
                trySend(isOnline())
            }

            override fun onLost(network: Network) {
                trySend(isOnline())
            }

            override fun onCapabilitiesChanged(
                network: Network,
                capabilities: NetworkCapabilities,
            ) {
                trySend(isOnline())
            }
        }
        val request = NetworkRequest.Builder()
            .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .build()
        manager.registerNetworkCallback(request, callback)
        awaitClose { manager.unregisterNetworkCallback(callback) }
    }.distinctUntilChanged()
}
