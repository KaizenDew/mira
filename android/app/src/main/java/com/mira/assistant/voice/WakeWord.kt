package com.mira.assistant.voice

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.util.Log
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import java.io.File
import java.util.concurrent.locks.ReentrantLock
import kotlin.concurrent.withLock
import kotlin.math.abs
import kotlin.math.max

/**
 * "Hey Mira" uyandırma kelimesi: tamamen telefonda, internetsiz çalışır (Vosk).
 *
 * Ses hiçbir yere gönderilmez. Pil için sessizlikte tanıyıcı çalışmaz: yalnızca ortam
 * gürültüsünün belirgin üstünde bir ses gelince (ve öncesindeki 0,4 sn ile) tanıyıcıya verilir.
 *
 * Tanıyıcı yalnızca küçük bir kelime listesiyle çalışır. "hey mira" dışındaki kelimeler,
 * "hemen", "hey Melis" gibi benzer seslerin "hey mira"ya zorlanmasını engelleyen tuzaklardır.
 * Bilgisayarda Mira'nın Türkçe sesleriyle denendi: 24/24 doğru, 60 benzer cümlede 0 yanlış.
 *
 * İkinci aşama (2026-11-29): video ya da sohbet sesinde "Hey Melis", "hey Mila", "hey bir dakika"
 * kısa listeyle "hey mira"ya benziyordu (saatte ~42 yanlış uyanma). Artık şüpheli an listesiz
 * (serbest) tanımayla bir kez daha çözülür; "mira"ya benzeyen bir kelime duyulmazsa uyanılmaz.
 * Bilgisayardaki mira/desktop_voice.py ile aynı kural; ölçümde yanlış uyanma 0'a indi.
 */
class WakeWord(
    private val context: Context,
    private val onWake: () -> Unit,
    private val onMicBlocked: () -> Unit,
) {
    private val lock = ReentrantLock()
    private val wakeUp = lock.newCondition()
    @Volatile private var running = false
    @Volatile private var paused = false
    private var thread: Thread? = null
    private var record: AudioRecord? = null

    // Son sıfırlamadan beri tanıyıcıya verilen ses (yalnızca dinleme iş parçacığı kullanır)
    private val heard = ShortArray(BUFFER_SAMPLES)
    private var heardLen = 0
    private var dropped = 0L // tampondan baştan atılan örnek; kelime zamanları baştan sayılır

    fun start() {
        if (running) return
        running = true
        thread = Thread(::loop, "mira-wake").apply {
            priority = Thread.NORM_PRIORITY - 1
            start()
        }
    }

    fun stop() {
        running = false
        lock.withLock {
            runCatching { record?.stop() }
            wakeUp.signalAll()
        }
        thread = null
    }

    /** Mikrofonu hemen bırakır; dönünce başka bir tanıyıcı (konuşma) mikrofonu kullanabilir. */
    fun pause() {
        lock.withLock {
            paused = true
            runCatching { record?.stop() }
        }
    }

    fun resume() {
        lock.withLock {
            paused = false
            wakeUp.signalAll()
        }
    }

    private fun loop() {
        val recognizer = try {
            Recognizer(loadModel(context), RATE.toFloat(), GRAMMAR).apply { setWords(true) }
        } catch (e: Exception) {
            Log.e(TAG, "model yüklenemedi", e)
            running = false
            return
        }
        // Yeni tanıyıcının zamanı sıfırdan başlar
        heardLen = 0
        dropped = 0
        val frame = ShortArray(FRAME)
        val preRoll = ArrayDeque<ShortArray>()
        var noiseFloor = 300f
        var openUntil = 0L
        var gateOpen = false
        var zeroFrames = 0
        var blockedReported = false
        try {
            while (running) {
                if (paused) {
                    if (!waitWhilePaused()) break
                    // Duraklamadan önceki ses (ör. Mira'nın kendi sesi) yeniden işlenmesin
                    preRoll.clear()
                    gateOpen = false
                    openUntil = 0L
                    resetAll(recognizer)
                }
                val rec = openRecord() ?: run { Thread.sleep(2000); null } ?: continue
                val n = rec.read(frame, 0, FRAME)
                if (n <= 0 || paused || !running) {
                    if (paused || !running) {
                        closeRecord()
                    } else {
                        // Mikrofon hatası: kapatıp biraz sonra yeniden aç
                        closeRecord()
                        Thread.sleep(500)
                    }
                    continue
                }

                // Android başka bir uygulama (ör. telefon görüşmesi) mikrofonu alınca bize sıfır verir
                var sum = 0L
                var allZero = true
                for (i in 0 until n) {
                    val s = frame[i].toInt()
                    if (s != 0) allZero = false
                    sum += abs(s)
                }
                zeroFrames = if (allZero) zeroFrames + 1 else 0
                if (zeroFrames == ZERO_FRAMES_BLOCKED && !blockedReported) {
                    blockedReported = true
                    onMicBlocked()
                }
                if (!allZero) blockedReported = false

                val level = sum.toFloat() / n
                val now = System.currentTimeMillis()
                if (level > max(noiseFloor * 2.5f, MIN_LEVEL)) openUntil = now + HOLD_MS
                // Sessizlikte hızlı, ses varken yavaş uyum: sürekli açık bir televizyon kapıyı hep açık tutmasın
                val rate = if (gateOpen) 0.002f else 0.02f
                noiseFloor = noiseFloor * (1 - rate) + level * rate

                val chunk = frame.copyOf(n)
                if (now < openUntil) {
                    if (!gateOpen) {
                        gateOpen = true
                        for (old in preRoll) if (feed(recognizer, old)) { wake(recognizer); break }
                        preRoll.clear()
                    }
                    if (!paused && feed(recognizer, chunk)) wake(recognizer)
                } else {
                    if (gateOpen) {
                        gateOpen = false
                        resetAll(recognizer)
                    }
                    preRoll.addLast(chunk)
                    while (preRoll.size > PRE_ROLL_FRAMES) preRoll.removeFirst()
                }
            }
        } catch (e: InterruptedException) {
            // kapanıyor
        } catch (e: Exception) {
            Log.e(TAG, "dinleme durdu", e)
        } finally {
            closeRecord()
            recognizer.close()
        }
    }

    /** true: "hey mira" duyuldu ve serbest tanımayla doğrulandı. */
    private fun feed(recognizer: Recognizer, chunk: ShortArray): Boolean {
        remember(chunk)
        return if (recognizer.acceptWaveForm(chunk, chunk.size)) {
            verified(recognizer.result)
        } else {
            val partial = JSONObject(recognizer.partialResult).optString("partial")
            // Anlık sonuçta göründüyse son kararı hemen iste: hem hızlı hem daha isabetli
            KEYS.any { it in partial } && verified(recognizer.finalResult)
        }
    }

    private fun remember(chunk: ShortArray) {
        if (heardLen + chunk.size > heard.size) {
            val cut = heardLen + chunk.size - heard.size
            System.arraycopy(heard, cut, heard, 0, heardLen - cut)
            heardLen -= cut
            dropped += cut
        }
        System.arraycopy(chunk, 0, heard, heardLen, chunk.size)
        heardLen += chunk.size
    }

    private fun resetAll(recognizer: Recognizer) {
        // Vosk reset() kelime zamanlarını sıfırlamıyor, saymaya devam ediyor: atılan ses de sayılmalı.
        // Eskiden dropped=0 yapılınca doğrulama boş sesi kesiyor, ilk uyanmadan sonra "Hey Mira" reddediliyordu.
        recognizer.reset()
        dropped += heardLen
        heardLen = 0
    }

    private fun verified(json: String): Boolean {
        val (hey, mira) = candidate(json) ?: return false
        val heardTexts = mutableListOf<String>()
        try {
            val free = Recognizer(loadModel(context), RATE.toFloat())
            try {
                // Arka planda konuşma varken tek kesim gerçek "Hey Mira"yı kaçırıyordu: birkaç kesimden biri yeter
                for ((before, after) in VERIFY_WINDOWS) {
                    val start = (((hey.optDouble("start") - before) * RATE).toLong() - dropped).coerceIn(0, heardLen.toLong()).toInt()
                    val end = (((mira.optDouble("end") + after) * RATE).toLong() - dropped).coerceIn(start.toLong(), heardLen.toLong()).toInt()
                    val pad = RATE / 5
                    val seg = ShortArray(pad + (end - start) + pad)
                    System.arraycopy(heard, start, seg, pad, end - start)
                    free.reset()
                    free.acceptWaveForm(seg, seg.size)
                    val text = JSONObject(free.finalResult).optString("text")
                    if (miraLike(text)) return true
                    heardTexts += text
                }
            } finally {
                free.close()
            }
        } catch (e: Exception) {
            Log.w(TAG, "doğrulama yapılamadı", e)
            return false
        }
        Log.i(TAG, "Hey Mira'ya benzeyen ses doğrulanmadı: ${heardTexts.joinToString(" / ")}")
        return false
    }

    private fun wake(recognizer: Recognizer) {
        resetAll(recognizer)
        pause() // oturum bitince servis yeniden başlatır
        onWake()
    }

    private fun waitWhilePaused(): Boolean {
        lock.withLock {
            while (paused && running) {
                closeRecordLocked()
                wakeUp.await()
            }
        }
        return running
    }

    @SuppressLint("MissingPermission") // servis başlamadan önce izin denetlenir
    private fun openRecord(): AudioRecord? = lock.withLock {
        if (paused || !running) return@withLock null
        record?.let { if (it.recordingState == AudioRecord.RECORDSTATE_RECORDING) return@withLock it }
        closeRecordLocked()
        val min = AudioRecord.getMinBufferSize(RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val r = try {
            AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, RATE, AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT, max(min, FRAME * 2 * 4))
        } catch (e: Exception) {
            Log.w(TAG, "mikrofon açılamadı", e)
            return@withLock null
        }
        if (r.state != AudioRecord.STATE_INITIALIZED) {
            r.release()
            return@withLock null
        }
        r.startRecording()
        record = r
        r
    }

    private fun closeRecord() = lock.withLock { closeRecordLocked() }

    private fun closeRecordLocked() {
        record?.let {
            runCatching { it.stop() }
            it.release()
        }
        record = null
    }

    companion object {
        private const val TAG = "MiraWake"
        private const val RATE = 16000
        private const val FRAME = 1600 // 100 ms
        private const val PRE_ROLL_FRAMES = 4
        private const val HOLD_MS = 1800L
        private const val MIN_LEVEL = 90f
        private const val ZERO_FRAMES_BLOCKED = 100 // 10 sn
        private const val MIN_CONF = 0.3
        private const val VERIFY_BEFORE = 0.25 // "hey"den önce alınan ses (sn)
        private const val VERIFY_AFTER = 0.35 // "mira"dan sonra alınan ses (sn)
        // mira/desktop_voice.py VERIFY_WINDOWS ile aynı: (önce, sonra) saniye
        private val VERIFY_WINDOWS = listOf(VERIFY_BEFORE to VERIFY_AFTER, 0.1 to 0.2, 0.4 to 0.6, 0.0 to 0.5)
        private const val BUFFER_SAMPLES = RATE * 20 // en fazla 20 sn ses tutulur
        private val MIRA_LIKE = setOf(
            "mira", "meera", "mirror", "myra", "meta", "nita", "mirra", "amira", "mera", "miro", "mirah", "nira",
            "neera", "meara",
        )
        // "kira", "lira", "nida" çıkarıldı (2026-12-01): gündelik Türkçe kelimeler, kalabalıkta Mira sanılıyordu
        private val MIRA_ENDINGS = listOf("mira", "myra", "mera", "meera", "mirror", "mirra", "nira", "nita", "meta")

        /** Serbest tanımada "mira"ya benzeyen bir kelime var mı (mira/desktop_voice.py mira_like ile aynı). */
        fun miraLike(freeText: String): Boolean =
            freeText.lowercase().split(' ').any { w -> w in MIRA_LIKE || MIRA_ENDINGS.any { w.endsWith(it) } }
        private val KEYS = listOf("hey mira", "hey meera")

        private val GRAMMAR = JSONObject.wrap(
            listOf(
                "hey mira", "hey meera", "hey", "mirror", "here", "amir", "era", "okay", "amen", "human",
                "heaven", "hey man", "hemming", "gel", "lemon", "melissa", "miss", "me", "mean", "meal", "[unk]",
            )
        )!!.toString()

        /** İlk aşama: "hey" + "mira/meera" art arda ve yeterince emin (zamanlarıyla). */
        private fun candidate(json: String): Pair<JSONObject, JSONObject>? {
            val words = JSONObject(json).optJSONArray("result") ?: return null
            for (i in 0 until words.length() - 1) {
                val a = words.getJSONObject(i)
                val b = words.getJSONObject(i + 1)
                if (a.optString("word") == "hey" && b.optString("word") in setOf("mira", "meera") &&
                    minOf(a.optDouble("conf"), b.optDouble("conf")) >= MIN_CONF
                ) return a to b
            }
            return null
        }

        @Volatile private var cached: Model? = null

        /** Uygulamaya gömülü modeli ilk seferde uygulama klasörüne açar (bir kere, ~70 MB). */
        @Synchronized
        fun loadModel(context: Context): Model {
            cached?.let { return it }
            val dir = File(context.filesDir, "vosk-model-$MODEL_VERSION")
            val marker = File(dir, ".ok")
            if (!marker.exists()) {
                context.filesDir.listFiles { f -> f.name.startsWith("vosk-model") }?.forEach { it.deleteRecursively() }
                copyAssets(context, ASSET_DIR, dir)
                marker.writeText("ok")
            }
            return Model(dir.absolutePath).also { cached = it }
        }

        fun modelBundled(context: Context): Boolean =
            runCatching { context.assets.list("$ASSET_DIR/am")?.contains("final.mdl") == true }.getOrDefault(false)

        private fun copyAssets(context: Context, path: String, target: File) {
            val children = context.assets.list(path).orEmpty()
            if (children.isEmpty()) {
                target.parentFile?.mkdirs()
                context.assets.open(path).use { input -> target.outputStream().use { input.copyTo(it) } }
                return
            }
            target.mkdirs()
            for (child in children) copyAssets(context, "$path/$child", File(target, child))
        }

        private const val ASSET_DIR = "vosk-model"
        private const val MODEL_VERSION = "small-en-us-0.15"
    }
}
