package com.mira.assistant.core

import android.content.Context

/** Eşleştirme ve tercih bilgileri. Uygulamaya özel alanda durur, yedeklenmez. */
class Prefs(context: Context) {
    private val store = context.getSharedPreferences("mira", Context.MODE_PRIVATE)

    val serverUrl: String get() = store.getString("server_url", "").orEmpty()
    val accessKey: String get() = store.getString("access_key", "").orEmpty()

    /** Boşsa normal sertifika doğrulaması; doluysa yalnızca bu SHA-256 parmak izli sertifika. */
    val certPin: String get() = store.getString("cert_pin", "").orEmpty()

    var speak: Boolean
        get() = store.getBoolean("speak", true)
        set(value) = store.edit().putBoolean("speak", value).apply()

    /** Sunucudaki ses kimliği; boşsa sunucunun varsayılanı. */
    var voice: String
        get() = store.getString("voice", "").orEmpty()
        set(value) = store.edit().putString("voice", value).apply()

    /** "Hey Mira" arka planda dinlensin mi. */
    var wakeWord: Boolean
        get() = store.getBoolean("wake_word", false)
        set(value) = store.edit().putBoolean("wake_word", value).apply()

    /** Panel kilit ekranının üstünde açılabilsin mi (onaylar yine kilidi açmayı ister). */
    var lockScreen: Boolean
        get() = store.getBoolean("lock_screen", true)
        set(value) = store.edit().putBoolean("lock_screen", value).apply()

    val isPaired: Boolean
        get() = serverUrl.startsWith("https://") && accessKey.isNotEmpty()

    fun savePairing(url: String, key: String, pin: String) {
        store.edit()
            .putString("server_url", normalize(url))
            .putString("access_key", key.trim())
            .putString("cert_pin", pin)
            .apply()
    }

    /** Aynı sertifikalı bilgisayar başka bir adreste bulundu. */
    fun moveTo(url: String) {
        store.edit().putString("server_url", normalize(url)).apply()
    }

    fun forget() {
        store.edit().remove("server_url").remove("access_key").remove("cert_pin").apply()
    }

    companion object {
        fun normalize(url: String) = url.trim().trimEnd('/')
    }
}
