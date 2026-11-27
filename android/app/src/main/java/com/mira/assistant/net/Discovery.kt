package com.mira.assistant.net

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import java.net.Inet4Address

/** Aynı Wi-Fi'daki Mira'yı bulur: /24 ağdaki her adreste Mira portuna bakıp sertifikayı okur. */
object Discovery {
    const val DEFAULT_PORT = 8766

    data class Found(val url: String, val fingerprint: String)

    suspend fun scan(context: Context, port: Int = DEFAULT_PORT, pin: String? = null): List<Found> =
        withContext(Dispatchers.IO) {
            val base = subnetBase(context) ?: return@withContext emptyList()
            val gate = Semaphore(64)
            coroutineScope {
                (1..254).map { i ->
                    async {
                        gate.withPermit {
                            val host = "$base$i"
                            CertPin.inspect(host, port, connectTimeoutMs = 350)?.let { Found("https://$host:$port", it.fingerprint) }
                        }
                    }
                }.awaitAll()
            }.filterNotNull().filter { pin.isNullOrEmpty() || it.fingerprint == pin }
        }

    /** Yalnızca Wi-Fi/Ethernet'te: mobil veride taranacak bir ev ağı yoktur. */
    fun subnetBase(context: Context): String? {
        val cm = context.getSystemService(ConnectivityManager::class.java) ?: return null
        val network = cm.activeNetwork ?: return null
        val caps = cm.getNetworkCapabilities(network) ?: return null
        if (!caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) && !caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)) return null
        val address = cm.getLinkProperties(network)?.linkAddresses
            ?.map { it.address }
            ?.filterIsInstance<Inet4Address>()
            ?.firstOrNull { !it.isLoopbackAddress && !it.isLinkLocalAddress }
            ?: return null
        val b = address.address
        return "${b[0].toInt() and 255}.${b[1].toInt() and 255}.${b[2].toInt() and 255}."
    }

    fun onWifi(context: Context): Boolean = subnetBase(context) != null

    fun portOf(url: String): Int = url.toHttpUrlOrNull()?.port ?: DEFAULT_PORT
}
