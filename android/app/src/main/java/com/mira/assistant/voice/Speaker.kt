package com.mira.assistant.voice

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.audiofx.Visualizer
import android.util.Base64
import androidx.annotation.OptIn
import androidx.media3.common.AudioAttributes
import androidx.media3.common.C
import androidx.media3.common.MediaItem
import androidx.media3.common.PlaybackException
import androidx.media3.common.Player
import androidx.media3.common.util.UnstableApi
import androidx.media3.exoplayer.ExoPlayer
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import java.io.File
import kotlin.math.sqrt

/**
 * Sunucudan cümle cümle gelen sesi tek bir oynatma listesinde boşluksuz çalar.
 * Diğer uygulamaların sesini kısar (asistan ses odağı) ve küre animasyonu için ses seviyesini ölçer.
 * Yalnızca ana iş parçacığından çağrılır.
 */
@OptIn(UnstableApi::class)
class Speaker(private val context: Context) {
    private val _playing = MutableStateFlow(false)
    val playing: StateFlow<Boolean> = _playing
    private val _level = MutableStateFlow(0f)
    val level: StateFlow<Float> = _level

    private var player: ExoPlayer? = null
    private val files = ArrayDeque<File>()
    private var visualizer: Visualizer? = null
    private val audio = context.getSystemService(AudioManager::class.java)

    // ExoPlayer ses odağını yalnızca müzik/oyun türünde kendisi yönetebilir (asistan türünde çöker).
    // Odak burada istenir: konuşurken diğer uygulamaların sesi kısılır, bitince geri açılır.
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
        .setAudioAttributes(
            android.media.AudioAttributes.Builder()
                .setUsage(android.media.AudioAttributes.USAGE_ASSISTANT)
                .setContentType(android.media.AudioAttributes.CONTENT_TYPE_SPEECH)
                .build()
        )
        .build()
    private var hasFocus = false

    private fun takeFocus() {
        if (!hasFocus) hasFocus = runCatching { audio.requestAudioFocus(focus) }.getOrNull() == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
    }

    private fun dropFocus() {
        if (hasFocus) runCatching { audio.abandonAudioFocusRequest(focus) }
        hasFocus = false
    }

    fun enqueue(base64: String, mime: String) {
        val bytes = runCatching { Base64.decode(base64, Base64.DEFAULT) }.getOrNull() ?: return
        if (bytes.isEmpty()) return
        val file = File.createTempFile("mira", if (mime.contains("wav")) ".wav" else ".mp3", context.cacheDir)
        file.writeBytes(bytes)
        files.addLast(file)
        val p = player()
        p.addMediaItem(MediaItem.fromUri(file.toURI().toString()))
        if (p.playbackState == Player.STATE_IDLE) p.prepare()
        takeFocus()
        p.play()
    }

    fun stop() {
        player?.let {
            it.stop()
            it.clearMediaItems()
        }
        files.forEach { it.delete() }
        files.clear()
        _playing.value = false
        _level.value = 0f
        dropFocus()
    }

    fun release() {
        stop()
        visualizer?.release()
        visualizer = null
        player?.release()
        player = null
    }

    private fun player(): ExoPlayer = player ?: ExoPlayer.Builder(context).build().also { p ->
        p.setAudioAttributes(
            AudioAttributes.Builder()
                .setUsage(C.USAGE_ASSISTANT)
                .setContentType(C.AUDIO_CONTENT_TYPE_SPEECH)
                .build(),
            false,
        )
        p.addListener(object : Player.Listener {
            override fun onIsPlayingChanged(isPlaying: Boolean) {
                _playing.value = isPlaying
                if (isPlaying) attachVisualizer(p.audioSessionId) else _level.value = 0f
            }

            override fun onMediaItemTransition(mediaItem: MediaItem?, reason: Int) {
                // Çalınmış parçaları listeden ve diskten sil
                val played = p.currentMediaItemIndex
                if (played > 0) {
                    p.removeMediaItems(0, played)
                    repeat(played) { files.removeFirstOrNull()?.delete() }
                }
            }

            override fun onPlaybackStateChanged(playbackState: Int) {
                if (playbackState == Player.STATE_ENDED) {
                    // Sonraki parça gelince baştan hazırlanır
                    p.stop()
                    p.clearMediaItems()
                    files.forEach { it.delete() }
                    files.clear()
                    dropFocus()
                }
            }

            override fun onPlayerError(error: PlaybackException) {
                // Bozuk parça: atla
                if (p.mediaItemCount > 1) {
                    p.removeMediaItem(p.currentMediaItemIndex)
                    files.removeFirstOrNull()?.delete()
                    p.prepare()
                    p.play()
                } else {
                    stop()
                }
            }
        })
        player = p
    }

    private fun attachVisualizer(sessionId: Int) {
        if (visualizer != null || sessionId == C.AUDIO_SESSION_ID_UNSET) return
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) return
        visualizer = runCatching {
            Visualizer(sessionId).apply {
                captureSize = Visualizer.getCaptureSizeRange()[0].coerceAtLeast(256)
                setDataCaptureListener(object : Visualizer.OnDataCaptureListener {
                    override fun onWaveFormDataCapture(v: Visualizer?, waveform: ByteArray?, samplingRate: Int) {
                        if (waveform == null || !_playing.value) return
                        var sum = 0.0
                        for (b in waveform) {
                            val s = (b.toInt() and 0xFF) - 128
                            sum += s * s
                        }
                        _level.value = (sqrt(sum / waveform.size) / 42.0).toFloat().coerceIn(0f, 1f)
                    }

                    override fun onFftDataCapture(v: Visualizer?, fft: ByteArray?, samplingRate: Int) {}
                }, (Visualizer.getMaxCaptureRate() / 2).coerceAtMost(20_000), true, false)
                enabled = true
            }
        }.getOrNull()
    }
}
