package com.mira.assistant.net

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.OkHttpClient
import java.net.InetSocketAddress
import java.net.Socket
import java.security.KeyStore
import java.security.MessageDigest
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocket
import javax.net.ssl.TrustManagerFactory
import javax.net.ssl.X509TrustManager

/**
 * Bilgisayarın kendi ürettiği sertifikaya parmak iziyle güvenir.
 * Pin boşsa (ör. Tailscale/ngrok adresi) normal sertifika doğrulaması yapılır.
 */
object CertPin {
    data class CertInfo(val fingerprint: String, val systemTrusted: Boolean)

    fun fingerprint(cert: X509Certificate): String =
        MessageDigest.getInstance("SHA-256").digest(cert.encoded).joinToString("") { "%02X".format(it) }

    /** Bilgisayardaki çıktıyla karşılaştırmak için ilk 16 karakter. */
    fun short(fp: String): String = fp.take(16).chunked(4).joinToString(" ")

    fun apply(builder: OkHttpClient.Builder, pin: String): OkHttpClient.Builder {
        if (pin.isEmpty()) return builder
        val pinned = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String): Unit =
                throw CertificateException()

            override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
                val fp = chain.firstOrNull()?.let(::fingerprint).orEmpty()
                if (!MessageDigest.isEqual(fp.toByteArray(), pin.toByteArray())) {
                    throw CertificateException("Bilgisayarın sertifikası değişmiş")
                }
            }

            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        // Sertifika bir adrese bağlı değil, parmak izine bakılır: bilgisayarın IP'si değişse de geçerli kalır.
        val context = SSLContext.getInstance("TLS")
        context.init(null, arrayOf(pinned), null)
        return builder.sslSocketFactory(context.socketFactory, pinned).hostnameVerifier { _, _ -> true }
    }

    fun inspect(url: String): CertInfo? {
        val parsed = url.toHttpUrlOrNull() ?: return null
        return inspect(parsed.host, parsed.port)
    }

    /** host:port'taki sunucunun sertifikasını okur. Ağ kullanır: ana iş parçacığında çağırma. */
    fun inspect(host: String, port: Int, connectTimeoutMs: Int = 4000): CertInfo? {
        val system = systemTrust()
        var info: CertInfo? = null
        val recorder = object : X509TrustManager {
            override fun checkClientTrusted(chain: Array<X509Certificate>, authType: String): Unit =
                throw CertificateException()

            override fun checkServerTrusted(chain: Array<X509Certificate>, authType: String) {
                val leaf = chain.firstOrNull() ?: throw CertificateException("Sertifika yok")
                info = CertInfo(fingerprint(leaf), runCatching { system.checkServerTrusted(chain, authType) }.isSuccess)
            }

            override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
        }
        val context = SSLContext.getInstance("TLS")
        context.init(null, arrayOf(recorder), null)
        try {
            Socket().use { raw ->
                raw.connect(InetSocketAddress(host, port), connectTimeoutMs)
                raw.soTimeout = 3000
                (context.socketFactory.createSocket(raw, host, port, true) as SSLSocket).use { it.startHandshake() }
            }
        } catch (_: Exception) {
            // Sertifika okunduysa el sıkışmanın sonrası önemli değil
        }
        return info
    }

    private fun systemTrust(): X509TrustManager {
        val factory = TrustManagerFactory.getInstance(TrustManagerFactory.getDefaultAlgorithm())
        factory.init(null as KeyStore?)
        return factory.trustManagers.filterIsInstance<X509TrustManager>().first()
    }
}
