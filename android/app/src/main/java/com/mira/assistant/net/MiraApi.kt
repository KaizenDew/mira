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
import java.io.File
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

    /** Bilgisayarda hazır bekleyen telefon uygulaması sürümü. */
    suspend fun latestApp(): JSONObject = JSONObject(call(request("/api/app/latest").build()))

    /** Son APK'yı dosyaya indirir; ilerleme 0..1. */
    suspend fun downloadApk(target: File, expectedSize: Long, onProgress: (Float) -> Unit) = withContext(Dispatchers.IO) {
        val slow = client().newBuilder().readTimeout(60, TimeUnit.SECONDS).build()
        slow.newCall(request("/api/app/apk").build()).execute().use { response ->
            if (!response.isSuccessful) throw HttpError(response.code)
            val body = response.body ?: throw IOException("Boş cevap")
            val total = body.contentLength().takeIf { it > 0 } ?: expectedSize
            var done = 0L
            var lastStep = -1
            body.byteStream().use { input ->
                target.outputStream().use { out ->
                    val buf = ByteArray(1 shl 16)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        done += n
                        if (total > 0) {
                            val step = (done * 100 / total).toInt()
                            if (step != lastStep) {
                                lastStep = step
                                onProgress((done.toFloat() / total).coerceIn(0f, 1f))
                            }
                        }
                    }
                }
            }
        }
    }

    fun openSocket(listener: WebSocketListener): WebSocket =
        client().newWebSocket(request("/ws").build(), listener)
}
