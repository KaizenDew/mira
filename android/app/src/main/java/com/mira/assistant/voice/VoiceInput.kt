package com.mira.assistant.voice

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer

/** Telefonun Türkçe konuşma tanıması: anlık metin, ses seviyesi ve son cümle. Ana iş parçacığında kullanılır. */
class VoiceInput(private val context: Context) {
    interface Callbacks {
        fun onPartial(text: String)
        fun onLevel(level: Float)
        fun onFinal(text: String)
        fun onFailed(message: String?)
    }

    private var recognizer: SpeechRecognizer? = null

    val available: Boolean get() = SpeechRecognizer.isRecognitionAvailable(context)

    fun start(callbacks: Callbacks) {
        stop()
        val rec = SpeechRecognizer.createSpeechRecognizer(context)
        recognizer = rec
        rec.setRecognitionListener(object : RecognitionListener {
            private var done = false

            override fun onPartialResults(partialResults: Bundle?) {
                first(partialResults)?.let(callbacks::onPartial)
            }

            override fun onResults(results: Bundle?) {
                if (done) return
                done = true
                release(rec)
                val text = first(results)
                if (text == null) callbacks.onFailed("Bir şey duyamadım.") else callbacks.onFinal(text)
            }

            override fun onError(error: Int) {
                if (done) return
                done = true
                release(rec)
                callbacks.onFailed(message(error))
            }

            override fun onRmsChanged(rmsdB: Float) {
                callbacks.onLevel(((rmsdB + 2f) / 12f).coerceIn(0f, 1f))
            }

            override fun onReadyForSpeech(params: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onEndOfSpeech() = callbacks.onLevel(0f)
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        rec.startListening(
            Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "tr-TR")
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                .putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
                .putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, context.packageName)
        )
    }

    fun stop() {
        recognizer?.let(::release)
    }

    private fun release(rec: SpeechRecognizer) {
        if (recognizer === rec) recognizer = null
        runCatching { rec.cancel() }
        rec.destroy()
    }

    private fun first(bundle: Bundle?): String? =
        bundle?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull()?.trim()?.takeIf { it.isNotEmpty() }

    /** null: kullanıcıya gösterilmeyecek (iptal) */
    private fun message(error: Int): String? = when (error) {
        SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "Bir şey duyamadım."
        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Mikrofon izni gerekli."
        SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> "Konuşma tanıma için internet gerekli."
        SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "Konuşma tanıma meşgul, tekrar dene."
        SpeechRecognizer.ERROR_CLIENT -> null
        else -> "Konuşma tanınamadı (kod $error)."
    }
}
