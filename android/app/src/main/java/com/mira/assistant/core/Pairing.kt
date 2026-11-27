package com.mira.assistant.core

import android.net.Uri
import com.mira.assistant.net.CertPin
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.IOException
import java.util.concurrent.TimeUnit

/** Evin dışından erişim: Cloudflare Tunnel adresi ve Cloudflare Access hizmet jetonu. */
data class RemoteInfo(val url: String, val clientId: String, val clientSecret: String)

/**
 * Bilgisayardaki QR kodun içeriği: mira://pair?u=<adres>&k=<anahtar>&f=<parmak izi>
 * ve uzak erişim açıksa &r=<uzak adres>&ci=<jeton kimliği>&cs=<jeton sırrı>.
 */
data class PairInfo(val url: String, val key: String, val fingerprint: String?, val remote: RemoteInfo? = null)

sealed interface PairCheck {
    /** viaRemote: ev ağına ulaşılamadı, eşleştirme uzak adresten doğrulandı. */
    data class Ok(val pin: String, val viaRemote: Boolean = false) : PairCheck
    data class NeedsConfirm(val fingerprint: String) : PairCheck
    data class Failed(val message: String) : PairCheck
}

object Pairing {
    private val hex64 = Regex("[0-9A-F]{64}")

    fun parse(raw: String?): PairInfo? {
        val uri = runCatching { Uri.parse(raw?.trim().orEmpty()) }.getOrNull() ?: return null
        if (uri.scheme != "mira" || uri.host != "pair") return null
        val url = Prefs.normalize(uri.getQueryParameter("u").orEmpty())
        val key = uri.getQueryParameter("k").orEmpty().trim()
        val fp = uri.getQueryParameter("f").orEmpty().trim().uppercase()
        if (!url.startsWith("https://") || key.length < 24 || !hex64.matches(fp)) return null
        val remoteUrl = Prefs.normalize(uri.getQueryParameter("r").orEmpty())
        val clientId = uri.getQueryParameter("ci").orEmpty().trim()
        val clientSecret = uri.getQueryParameter("cs").orEmpty().trim()
        // Uzak adreste de Mira erişim anahtarı ister; Cloudflare jetonu yalnızca ikisi birlikteyse alınır
        val hasToken = clientId.isNotEmpty() && clientSecret.isNotEmpty()
        val remote = if (remoteUrl.startsWith("https://")) {
            RemoteInfo(remoteUrl, if (hasToken) clientId else "", if (hasToken) clientSecret else "")
        } else null
        return PairInfo(url, key, fp, remote)
    }

    /**
     * Sertifikayı ve anahtarı doğrular. QR koddan gelen parmak izi varsa karşılaştırılır;
     * yoksa kullanıcının bilgisayardakiyle karşılaştırıp onaylaması istenir.
     */
    suspend fun check(info: PairInfo, confirmedFingerprint: String? = null): PairCheck = withContext(Dispatchers.IO) {
        val cert = CertPin.inspect(info.url)
        if (cert == null) {
            // Ev ağına ulaşılamadı (ör. telefon mobil veride): uzak adres varsa eşleştirmeyi oradan doğrula.
            // Ev ağı sertifikası QR koddaki parmak iziyle sabitlenir; eve dönünce bağlantı yine ona göre doğrulanır.
            val remote = info.remote
            if (remote != null && info.fingerprint != null) {
                return@withContext verify(remote.url, info.key, pin = "", remote = remote, okPin = info.fingerprint, viaRemote = true)
            }
            return@withContext PairCheck.Failed("Bilgisayara ulaşılamadı. Aynı Wi-Fi'da mısın ve Mira açık mı?")
        }
        val pin = if (cert.systemTrusted) "" else cert.fingerprint
        if (!cert.systemTrusted) {
            if (info.fingerprint != null && info.fingerprint != cert.fingerprint) {
                return@withContext PairCheck.Failed("Sertifika QR koddakiyle eşleşmiyor. Araya başka bir cihaz girmiş olabilir.")
            }
            if (info.fingerprint == null && confirmedFingerprint != cert.fingerprint) {
                return@withContext PairCheck.NeedsConfirm(cert.fingerprint)
            }
        }
        verify(info.url, info.key, pin, remote = null, okPin = pin, viaRemote = false)
    }

    /** Anahtarı /api/config ile dener. Uzak adreste normal sertifika doğrulaması ve varsa Cloudflare jetonu. */
    private fun verify(url: String, key: String, pin: String, remote: RemoteInfo?, okPin: String, viaRemote: Boolean): PairCheck {
        val client = CertPin.apply(OkHttpClient.Builder(), pin).connectTimeout(10, TimeUnit.SECONDS).build()
        val request = Request.Builder()
            .url("$url/api/config")
            .header("Authorization", "Bearer $key")
            .apply {
                if (remote != null && remote.clientId.isNotEmpty() && remote.clientSecret.isNotEmpty()) {
                    header("CF-Access-Client-Id", remote.clientId)
                    header("CF-Access-Client-Secret", remote.clientSecret)
                }
            }
            .build()
        return try {
            client.newCall(request).execute().use { response ->
                when {
                    response.isSuccessful -> PairCheck.Ok(okPin, viaRemote)
                    response.code == 401 -> PairCheck.Failed("Erişim anahtarı kabul edilmedi.")
                    response.code == 403 -> PairCheck.Failed("Sunucu bu adresi tanımadı. Mira'yı bilgisayarda yeniden başlat.")
                    else -> PairCheck.Failed("Sunucu hata verdi (${response.code}).")
                }
            }
        } catch (e: IOException) {
            val where = if (viaRemote) "Ev ağına da uzak adrese de ulaşılamadı" else "Bağlantı kurulamadı"
            PairCheck.Failed("$where: ${e.message ?: e.javaClass.simpleName}")
        }
    }
}
