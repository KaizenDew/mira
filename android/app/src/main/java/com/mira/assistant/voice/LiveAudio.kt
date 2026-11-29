package com.mira.assistant.voice

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.NoiseSuppressor
import android.os.Build
import android.util.Base64
import android.util.Log
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.TimeUnit
import kotlin.math.sqrt

/**
 * Gemini Live için telefonun mikrofonu ve hoparlörü (sunucu üzerinden; anahtar bilgisayarda kalır).
 *
 * Mikrofon 16 kHz tek kanal PCM olarak ~100 ms'lik parçalarla `onChunk`a verilir; gelen 24 kHz sesi
 * kesintisiz çalar. Telefon görüşmesi gibi iletişim modunda çalışır: donanımın yankı engelleyicisi
 * Mira'nın kendi sesini mikrofondan siler, böylece hoparlörden konuşurken araya girilebilir.
 */
class LiveAudio(private val context: Context) {
    private val audio = context.getSystemService(AudioManager::class.java)
    private val _micLevel = MutableStateFlow(0f)
    val micLevel: StateFlow<Float> = _micLevel
    private val _speakLevel = MutableStateFlow(0f)
    val speakLevel: StateFlow<Float> = _speakLevel
    private val _playing = MutableStateFlow(false)
    val playing: StateFlow<Boolean> = _playing

    @Volatile private var running = false
    private var recordThread: Thread? = null
    private var playThread: Thread? = null
    private val queue = LinkedBlockingQueue<ByteArray>()
    @Volatile private var generation = 0
    @Volatile private var lastAudioAt = 0L
    private var track: AudioTrack? = null
    private var previousMode = AudioManager.MODE_NORMAL
    private var previousSpeaker = false

    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
        .setAudioAttributes(attributes())
        .build()

    val active: Boolean get() = running

    /** Son sesin çalınmasından bu yana geçen süre (ms); hiç çalmadıysa çok büyük. */
    fun millisSinceAudio(): Long = if (lastAudioAt == 0L) Long.MAX_VALUE else System.currentTimeMillis() - lastAudioAt

    @SuppressLint("MissingPermission") // izin, çağıran tarafta (konuşma tanımayla aynı) istenir
    fun start(onChunk: (String) -> Unit, onMicFailed: () -> Unit) {
        if (running) return
        running = true
        lastAudioAt = 0L
        enterCallMode()
        runCatching { audio.requestAudioFocus(focus) }
        startPlayback()
        recordThread = Thread({ record(onChunk, onMicFailed) }, "mira-live-mic").apply { start() }
    }

    fun stop() {
        if (!running) return
        running = false
        generation++
        queue.clear()
        recordThread?.join(500)
        recordThread = null
        playThread?.interrupt()
        playThread?.join(500)
        playThread = null
        runCatching { track?.pause(); track?.flush(); track?.release() }
        track = null
        runCatching { audio.abandonAudioFocusRequest(focus) }
        leaveCallMode()
        _micLevel.value = 0f
        _speakLevel.value = 0f
        _playing.value = false
    }

    /** Sunucudan gelen 24 kHz PCM parçası. */
    fun play(b64: String) {
        if (!running) return
        val pcm = runCatching { Base64.decode(b64, Base64.DEFAULT) }.getOrNull() ?: return
        if (pcm.isNotEmpty()) queue.offer(pcm)
    }

    /** Kullanıcı araya girdi: sıradaki ve çalan ses hemen atılır. */
    fun interrupt() {
        generation++
        queue.clear()
        runCatching { track?.pause(); track?.flush(); track?.play() }
        _playing.value = false
        _speakLevel.value = 0f
    }

    // ---------- mikrofon ----------

    @SuppressLint("MissingPermission")
    private fun record(onChunk: (String) -> Unit, onMicFailed: () -> Unit) {
        val minBuf = AudioRecord.getMinBufferSize(IN_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val rec = try {
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_COMMUNICATION,
                IN_RATE,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(minBuf, CHUNK_BYTES * 4),
            )
        } catch (e: Exception) {
            Log.w(TAG, "mikrofon açılamadı", e)
            null
        }
        if (rec == null || rec.state != AudioRecord.STATE_INITIALIZED) {
            rec?.release()
            if (running) onMicFailed()
            return
        }
        val aec = if (AcousticEchoCanceler.isAvailable()) runCatching { AcousticEchoCanceler.create(rec.audioSessionId)?.apply { enabled = true } }.getOrNull() else null
        val ns = if (NoiseSuppressor.isAvailable()) runCatching { NoiseSuppressor.create(rec.audioSessionId)?.apply { enabled = true } }.getOrNull() else null
        val buf = ByteArray(CHUNK_BYTES)
        try {
            rec.startRecording()
            if (rec.recordingState != AudioRecord.RECORDSTATE_RECORDING) {
                if (running) onMicFailed() // başka bir uygulama mikrofonu tutuyor
                return
            }
            while (running) {
                var filled = 0
                while (running && filled < buf.size) {
                    val n = rec.read(buf, filled, buf.size - filled)
                    if (n <= 0) break
                    filled += n
                }
                if (!running || filled <= 0) break
                _micLevel.value = level(buf, filled)
                onChunk(Base64.encodeToString(buf, 0, filled, Base64.NO_WRAP))
            }
        } catch (e: Exception) {
            Log.w(TAG, "mikrofon okunamadı", e)
            if (running) onMicFailed()
        } finally {
            runCatching { rec.stop() }
            aec?.release()
            ns?.release()
            rec.release()
            _micLevel.value = 0f
        }
    }

    // ---------- hoparlör ----------

    private fun startPlayback() {
        val minBuf = AudioTrack.getMinBufferSize(OUT_RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val t = AudioTrack.Builder()
            .setAudioAttributes(attributes())
            .setAudioFormat(
                AudioFormat.Builder()
                    .setSampleRate(OUT_RATE)
                    .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .build()
            )
            .setBufferSizeInBytes(maxOf(minBuf, OUT_RATE)) // ~0,5 sn
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
        track = t
        t.play()
        playThread = Thread({
            while (running) {
                val pcm = try {
                    queue.poll(250, TimeUnit.MILLISECONDS)
                } catch (_: InterruptedException) {
                    break
                }
                if (pcm == null) {
                    if (_playing.value && System.currentTimeMillis() - lastAudioAt > 400) {
                        _playing.value = false
                        _speakLevel.value = 0f
                    }
                    continue
                }
                val gen = generation
                _playing.value = true
                _speakLevel.value = level(pcm, pcm.size)
                var offset = 0
                while (running && gen == generation && offset < pcm.size) {
                    val n = runCatching { t.write(pcm, offset, minOf(4096, pcm.size - offset)) }.getOrDefault(-1)
                    if (n <= 0) break
                    offset += n
                }
                lastAudioAt = System.currentTimeMillis()
            }
        }, "mira-live-out").apply { start() }
    }

    // ---------- ses yönlendirme ----------

    /** İletişim modu + hoparlör: yankı engelleme açılır, ses kulaklık hoparlörüne değil ana hoparlöre gider. */
    private fun enterCallMode() {
        previousMode = audio.mode
        @Suppress("DEPRECATION")
        previousSpeaker = audio.isSpeakerphoneOn
        runCatching { audio.mode = AudioManager.MODE_IN_COMMUNICATION }
        if (headsetConnected()) return
        if (Build.VERSION.SDK_INT >= 31) {
            audio.availableCommunicationDevices.firstOrNull { it.type == AudioDeviceInfo.TYPE_BUILTIN_SPEAKER }
                ?.let { runCatching { audio.setCommunicationDevice(it) } }
        } else {
            @Suppress("DEPRECATION")
            runCatching { audio.isSpeakerphoneOn = true }
        }
    }

    private fun leaveCallMode() {
        if (Build.VERSION.SDK_INT >= 31) {
            runCatching { audio.clearCommunicationDevice() }
        } else {
            @Suppress("DEPRECATION")
            runCatching { audio.isSpeakerphoneOn = previousSpeaker }
        }
        runCatching { audio.mode = previousMode }
    }

    private fun headsetConnected(): Boolean =
        audio.getDevices(AudioManager.GET_DEVICES_OUTPUTS).any {
            it.type in setOf(
                AudioDeviceInfo.TYPE_WIRED_HEADSET,
                AudioDeviceInfo.TYPE_WIRED_HEADPHONES,
                AudioDeviceInfo.TYPE_BLUETOOTH_SCO,
                AudioDeviceInfo.TYPE_BLUETOOTH_A2DP,
                AudioDeviceInfo.TYPE_USB_HEADSET,
            ) || (Build.VERSION.SDK_INT >= 31 && it.type == AudioDeviceInfo.TYPE_BLE_HEADSET)
        }

    private fun attributes() = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_VOICE_COMMUNICATION)
        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
        .build()

    companion object {
        private const val TAG = "MiraLive"
        const val IN_RATE = 16_000
        const val OUT_RATE = 24_000
        private const val CHUNK_BYTES = IN_RATE / 10 * 2 // 100 ms, 16 bit

        /** 0..1 arası kabaca ses yüksekliği (küre animasyonu için). */
        fun level(pcm: ByteArray, len: Int): Float {
            var sum = 0.0
            var n = 0
            var i = 0
            while (i + 1 < len) {
                val s = ((pcm[i + 1].toInt() shl 8) or (pcm[i].toInt() and 0xff)).toShort().toDouble()
                sum += s * s
                n++
                i += 2
            }
            if (n == 0) return 0f
            val rms = sqrt(sum / n) / 32768.0
            return (rms * 6).coerceIn(0.0, 1.0).toFloat()
        }
    }
}
