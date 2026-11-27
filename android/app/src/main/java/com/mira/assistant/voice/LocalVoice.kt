package com.mira.assistant.voice

import android.content.Context
import android.speech.tts.TextToSpeech
import java.util.Locale

/** Telefonda yapılan hızlı işlerin kısa cevabı için cihazın kendi Türkçe sesi (sunucuya gitmez). */
class LocalVoice(context: Context) {
    private var ready = false
    private var pending: String? = null
    private val tts: TextToSpeech = TextToSpeech(context.applicationContext) { status ->
        ready = status == TextToSpeech.SUCCESS && run {
            val result = engine().setLanguage(Locale("tr", "TR"))
            result != TextToSpeech.LANG_MISSING_DATA && result != TextToSpeech.LANG_NOT_SUPPORTED
        }
        if (ready) pending?.let { say(it) }
        pending = null
    }

    private fun engine() = tts

    fun say(text: String) {
        if (!ready) {
            pending = text
            return
        }
        tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, "mira-local")
    }

    fun stop() {
        pending = null
        if (ready) tts.stop()
    }
}
