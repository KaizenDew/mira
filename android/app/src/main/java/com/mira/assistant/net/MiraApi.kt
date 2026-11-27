package com.mira.assistant.net

import com.mira.assistant.core.Prefs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

class HttpError(val code: Int) : IOException("HTTP $code")

/** Mira sunucusunun REST uçları ve /ws bağlantısı; her istek erişim anahtarını taşır. */
class MiraApi(private val prefs: Prefs) {
    private var cache: Pair<String, OkHttpClient>? = null

    @Synchronized
    fun client(): OkHttpClient {
        // Uzak adres Cloudflare'in gerçek sertifikasını taşır: normal doğrulama. Ev ağında bilgisayarın kendi sertifikası.
        val pin = if (prefs.useRemote) "" else prefs.certPin
        cache?.let { (cachedPin, client) -> if (cachedPin == pin) return client }
        val client = CertPin.apply(OkHttpClient.Builder(), pin)
            .connectTimeout(if (prefs.useRemote) 10L else 6L, TimeUnit.SECONDS)
            .readTimeout(30, TimeUnit.SECONDS)
            .pingInterval(15, TimeUnit.SECONDS)
            .build()
        cache = pin to client
        return client
    }

    /** Şu an kullanılan adres: ev ağı ya da evin dışı. */
    val baseUrl: String get() = if (prefs.useRemote) prefs.remoteUrl else prefs.serverUrl

    private fun request(path: String) = Request.Builder()
        .url(baseUrl + path)
        .header("Authorization", "Bearer ${prefs.accessKey}")
        .apply {
            if (prefs.useRemote && prefs.hasAccessToken) {
                // Bilgisayarda Cloudflare Access kuruluysa onun girişi; Mira ayrıca kendi erişim anahtarını da ister
                header("CF-Access-Client-Id", prefs.accessClientId)
                header("CF-Access-Client-Secret", prefs.accessClientSecret)
            }
        }

    private suspend fun call(request: Request): String = withContext(Dispatchers.IO) {
        client().newCall(request).execute().use { response ->
            if (!response.isSuccessful) throw HttpError(response.code)
            response.body?.string().orEmpty()
        }
    }

    suspend fun config(): JSONObject = JSONObject(call(request("/api/config").build()))

    /** Sunucudaki son konuşma: (rol, metin) eskiden yeniye. */
    suspend fun history(): List<Pair<String, String>> {
        val messages = JSONObject(call(request("/api/memory").build())).optJSONArray("messages") ?: return emptyList()
        return (0 until messages.length())
            .mapNotNull { messages.optJSONObject(it) }
            .map { it.optString("role") to it.optString("content") }
    }

    suspend fun clear() {
        call(request("/api/clear").post(ByteArray(0).toRequestBody()).build())
    }

    fun openSocket(listener: WebSocketListener): WebSocket =
        client().newWebSocket(request("/ws").build(), listener)
}
