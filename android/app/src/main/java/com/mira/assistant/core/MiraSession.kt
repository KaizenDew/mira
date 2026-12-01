package com.mira.assistant.core

import android.content.Context
import android.util.Log
import com.mira.assistant.device.DeviceActions
import com.mira.assistant.net.Discovery
import com.mira.assistant.net.HttpError
import com.mira.assistant.net.MiraApi
import com.mira.assistant.voice.LiveAudio
import com.mira.assistant.voice.LocalVoice
import com.mira.assistant.voice.Speaker
import com.mira.assistant.voice.VoiceInput
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject

/**
 * Uygulamanın tek beyni: sunucu bağlantısı, konuşma geçmişi, dinleme, seslendirme ve
 * telefonda çalışan hızlı komutlar. Tüm durum ana iş parçacığında değişir.
 */
class MiraSession(private val context: Context, val prefs: Prefs) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val api = MiraApi(prefs)
    private val speaker = Speaker(context)
    private val voiceIn = VoiceInput(context)
    private val localVoice = LocalVoice(context)
    private val device = DeviceActions(context)
    private val liveAudio = LiveAudio(context)
    private val updater = Updater(context, api)
    private var updateJob: Job? = null
    private var lastUpdateCheck = 0L

    private val _state = MutableStateFlow(MiraState(link = if (prefs.isPaired) Link.Offline else Link.Unpaired))
    val state: StateFlow<MiraState> = _state
    /** Küre animasyonu: normal cevap sesi ya da canlı sohbet sesi (hangisi çalıyorsa). */
    val speakerLevel: StateFlow<Float> =
        combine(speaker.level, liveAudio.speakLevel) { a, b -> maxOf(a, b) }.stateIn(scope, SharingStarted.Eagerly, 0f)

    // ---- Gemini Live (canlı sohbet) ----
    private var liveOn = false
    private var liveStarting = false
    private var liveUserKey: Long? = null
    private var liveActivityAt = 0L
    private var liveJob: Job? = null

    private var socket: WebSocket? = null
    private var open = false
    private var screens = 0
    private var reconnectJob: Job? = null
    private var idleJob: Job? = null
    private var failures = 0
    private var searchedThisOutage = false
    private var pendingText: String? = null
    private var pendingImages: List<String> = emptyList()
    private var activeAssistant: Long? = null
    private var historyLoaded = false
    private var seq = 0L
    private var lastError: String? = null
    /** Son başarılı bağlantı uzaktan mıydı (null: henüz bağlanmadı); geçişte kullanıcıya not düşülür. */
    private var connectedRemote: Boolean? = null
    /** Şu anki adreste (ev ağı / uzak) üst üste başarısız deneme. */
    private var modeFailures = 0

    private fun describe(t: Throwable): String = when (t) {
        is javax.net.ssl.SSLPeerUnverifiedException, is java.security.cert.CertificateException -> "sertifika eşleşmedi"
        is javax.net.ssl.SSLException -> "güvenli bağlantı kurulamadı (${t.message ?: "SSL"})"
        is java.net.ConnectException -> "bilgisayar bağlantıyı kabul etmedi"
        is java.net.SocketTimeoutException -> "zaman aşımı"
        is java.net.UnknownHostException -> "adres bulunamadı"
        else -> t.message ?: t.javaClass.simpleName
    }

    private var busy = false

    /**
     * "Hey Mira" servisi arka planda çalışırken bağlantı ekran kapanınca da açık kalır: bilgisayardan
     * "telefonun sesini kıs" gibi komutlar (phone_control) her an ulaşır. Servis durunca eski davranış.
     */
    @Volatile var keepAlive = false
    private var working = false
    private var listening = false
    private var speaking = false

    init {
        scope.launch {
            // Parçalar arasındaki kısa boşlukta "konuşuyor" durumu titremesin
            combine(speaker.playing, liveAudio.playing) { a, b -> a || b }.collectLatest { playing ->
                if (!playing) delay(350)
                speaking = playing
                refreshPhase()
            }
        }
        scope.launch {
            liveAudio.micLevel.collect { level -> if (liveOn && !speaking) mutate { it.copy(micLevel = level) } }
        }
    }

    // ---------- Ekran yaşam döngüsü ----------

    /** Bir ekran görünür oldu: bağlantıyı aç ya da canlı tut. */
    fun attach() {
        screens++
        idleJob?.cancel()
        connect()
        // "Bilinmeyen uygulamalar" izin ekranından dönüldüyse güncellemeye kaldığı yerden devam et
        val pending = _state.value.update
        if (pending is UpdateState.NeedsPermission && updater.canInstall()) installUpdate()
        else if (open) checkForUpdate()
    }

    /** Görünür ekran kalmadıysa dinlemeyi ve sesi durdur, bağlantıyı biraz sonra kapat. */
    fun detach() {
        screens = (screens - 1).coerceAtLeast(0)
        if (screens > 0) return
        idleJob?.cancel()
        idleJob = scope.launch {
            delay(1500) // panelden uygulamaya geçerken kesilmesin
            if (screens > 0) return@launch
            stopListening()
            if (liveOn || liveStarting) stopLive()
            speaker.stop()
            localVoice.stop()
            delay(30_000)
            if (screens == 0 && !busy && !keepAlive) disconnect()
        }
    }

    // ---------- Uygulama güncellemesi ----------

    /** Bilgisayarda daha yeni bir sürüm var mı (en fazla 10 dakikada bir; force: hemen). */
    fun checkForUpdate(force: Boolean = false) {
        val now = System.currentTimeMillis()
        if (!force && now - lastUpdateCheck < 10 * 60_000L) return
        val current = _state.value.update
        if (current is UpdateState.Downloading || current is UpdateState.Installing) return
        lastUpdateCheck = now
        scope.launch {
            runCatching { updater.check() }.onSuccess { found ->
                mutate { s -> s.copy(update = if (found == null) UpdateState.None else UpdateState.Ready(found)) }
            }
        }
    }

    /** Yeni sürümü indir ve kur; Android bir onay penceresi gösterir, veriler korunur. */
    fun installUpdate() {
        val update = when (val s = _state.value.update) {
            is UpdateState.Ready -> s.update
            is UpdateState.Failed -> s.update
            is UpdateState.NeedsPermission -> s.update
            else -> return
        }
        if (!updater.canInstall()) {
            mutate { it.copy(update = UpdateState.NeedsPermission(update)) }
            runCatching { context.startActivity(updater.permissionIntent()) }
            return
        }
        updateJob?.cancel()
        InstallEvents.listener = { message ->
            scope.launch {
                val text = if (message.contains("INCOMPATIBLE", ignoreCase = true) || message.contains("signature", ignoreCase = true)) {
                    "Telefondaki sürüm farklı bir anahtarla imzalı; bu sefer bir kereliğine silip kurman gerekiyor."
                } else {
                    "Kurulum tamamlanmadı${if (message.isNotBlank()) ": $message" else "."}"
                }
                mutate { it.copy(update = UpdateState.Failed(update, text)) }
            }
        }
        mutate { it.copy(update = UpdateState.Downloading(update, 0f)) }
        updateJob = scope.launch {
            runCatching {
                updater.downloadAndInstall(update) { p ->
                    scope.launch { mutate { s -> if (s.update is UpdateState.Downloading) s.copy(update = UpdateState.Downloading(update, p)) else s } }
                }
            }.onSuccess {
                mutate { it.copy(update = UpdateState.Installing(update)) }
            }.onFailure { e ->
                mutate { it.copy(update = UpdateState.Failed(update, "İndirilemedi: ${describe(e)}")) }
            }
        }
    }

    fun dismissUpdate() {
        mutate { it.copy(update = UpdateState.None) }
    }

    fun onPaired() {
        disconnect()
        historyLoaded = false
        failures = 0
        mutate { it.copy(link = Link.Offline, entries = emptyList(), problem = null) }
        connect()
    }

    fun forget() {
        disconnect()
        prefs.forget()
        historyLoaded = false
        mutate { MiraState(link = Link.Unpaired) }
    }

    // ---------- Konuşma ----------

    /** Yazılan ya da söylenen cümle: önce telefon komutu mu diye bakılır. */
    fun submit(text: String, images: List<ChatImage> = emptyList()) {
        val clean = text.trim()
        if (images.isNotEmpty()) {
            // Görselli mesaj her zaman bilgisayardaki Mira'ya gider (telefon komutu sayılmaz)
            mutate { it.copy(heard = "", problem = null) }
            sendToServer(clean, images.take(ChatImages.MAX))
            return
        }
        if (clean.isEmpty()) return
        mutate { it.copy(heard = "", problem = null) }
        val reply = device.tryHandle(clean)
        if (reply != null) {
            add(UserEntry(nextKey(), clean))
            add(NoteEntry(nextKey(), reply, Tone.Device))
            if (prefs.speak) localVoice.say(reply)
            return
        }
        sendToServer(clean)
    }

    private fun sendToServer(text: String, images: List<ChatImage> = emptyList()) {
        speaker.stop()
        localVoice.stop()
        activeAssistant = null
        add(UserEntry(nextKey(), text, images.map { it.thumb }))
        busy = true
        working = false
        refreshPhase()
        val urls = images.map { it.dataUrl }
        if (!sendChat(text, urls)) {
            pendingText = text
            pendingImages = urls
            connect()
        }
    }

    private fun sendChat(text: String, images: List<String> = emptyList()): Boolean {
        val ws = socket ?: return false
        if (!open) return false
        // "client": telefondan geldiğini bilen sunucu, açıkça istenmedikçe bilgisayarda bir şey açmaz
        val message = JSONObject().put("type", "chat").put("text", text).put("speak", prefs.speak).put("client", "phone")
        if (images.isNotEmpty()) message.put("images", JSONArray(images))
        if (prefs.voice.isNotEmpty()) message.put("voice", prefs.voice)
        return ws.send(message.toString())
    }

    fun approve(callId: String, approved: Boolean) {
        mutate { s ->
            s.copy(entries = s.entries.map {
                if (it is ApprovalEntry && it.callId == callId) it.copy(decision = if (approved) Decision.Approved else Decision.Rejected) else it
            })
        }
        socket?.send(JSONObject().put("type", "approval_response").put("id", callId).put("approved", approved).toString())
        working = approved
        refreshPhase()
    }

    fun cancel() {
        if (liveOn || liveStarting) {
            stopLive()
            return
        }
        socket?.send(JSONObject().put("type", "cancel").toString())
        speaker.stop()
        localVoice.stop()
    }

    fun hush() {
        speaker.stop()
        localVoice.stop()
        if (liveOn) liveAudio.interrupt()
    }

    fun clearConversation() {
        scope.launch {
            runCatching { api.clear() }
            mutate { it.copy(entries = emptyList()) }
        }
    }

    fun setSpeak(on: Boolean) {
        prefs.speak = on
        if (!on) hush()
    }

    /** Ekran yokken (ör. "Hey Mira" ekran kilitliyken) açık kalan bağlantıyı kapatır. */
    fun releaseIfIdle() {
        if (screens == 0 && !busy && !listening && !keepAlive) disconnect()
    }

    val hasScreen: Boolean get() = screens > 0

    // ---------- Dinleme ----------

    /** Konuşma tanıma başlamadan hemen önce çağrılır: "Hey Mira" dinleyicisi mikrofonu bıraksın. */
    var onMicNeeded: (() -> Unit)? = null

    fun toggleListening() = when {
        liveOn || liveStarting -> stopLive()
        listening -> stopListening()
        else -> listen()
    }

    /** Dinlemeye başlar: bilgisayarda Gemini Live varsa canlı sohbet, yoksa tek cümlelik konuşma tanıma. */
    fun listen() {
        if (liveOn || liveStarting) return
        if (prefs.live && _state.value.liveAvailable && open) {
            startLive()
            return
        }
        listenOnce()
    }

    private fun listenOnce() {
        if (!voiceIn.available) {
            mutate { it.copy(problem = "Bu telefonda konuşma tanıma hizmeti yok.") }
            return
        }
        onMicNeeded?.invoke()
        hush()
        connect() // konuşurken bağlantı ısınsın
        listening = true
        mutate { it.copy(heard = "", micLevel = 0f, problem = null) }
        refreshPhase()
        voiceIn.start(object : VoiceInput.Callbacks {
            override fun onPartial(text: String) = mutate { it.copy(heard = text) }
            override fun onLevel(level: Float) = mutate { it.copy(micLevel = level) }
            override fun onFinal(text: String) {
                endListening()
                submit(text)
            }

            override fun onFailed(message: String?) {
                endListening()
                if (message != null) mutate { it.copy(problem = message) }
            }
        })
    }

    fun stopListening() {
        if (!listening) return
        voiceIn.stop()
        endListening()
    }

    private fun endListening() {
        listening = false
        mutate { it.copy(micLevel = 0f) }
        refreshPhase()
    }

    // ---------- Canlı sohbet (Gemini Live) ----------

    private fun startLive() {
        val ws = socket ?: return listenOnce()
        onMicNeeded?.invoke()
        speaker.stop()
        localVoice.stop()
        liveStarting = true
        liveUserKey = null
        activeAssistant = null
        mutate { it.copy(heard = "", micLevel = 0f, problem = null) }
        refreshPhase()
        val msg = JSONObject().put("type", "live_start").put("client", "phone")
        if (!ws.send(msg.toString())) {
            liveStarting = false
            return listenOnce()
        }
        liveJob?.cancel()
        liveJob = scope.launch {
            delay(LIVE_START_TIMEOUT_MS)
            if (liveStarting) {
                // Bilgisayar cevap vermedi: canlı sohbeti bırak, normal dinlemeyle devam et
                socket?.send(JSONObject().put("type", "live_stop").toString())
                liveStarting = false
                refreshPhase()
                listenOnce()
            }
        }
    }

    private fun onLiveReady() {
        if (!liveStarting) return
        liveStarting = false
        liveOn = true
        liveActivityAt = System.currentTimeMillis()
        mutate { it.copy(live = true) }
        val ws = socket
        liveAudio.start(
            onChunk = { b64 -> ws?.send(JSONObject().put("type", "live_audio").put("data", b64).toString()) },
            onMicFailed = {
                scope.launch {
                    stopLive()
                    add(NoteEntry(nextKey(), "Mikrofon açılamadı; başka bir uygulama kullanıyor olabilir.", Tone.Error))
                }
            },
        )
        refreshPhase()
        // Uzun sessizlikte sohbet kendiliğinden biter (pil ve Gemini kotası boşa gitmesin)
        liveJob?.cancel()
        liveJob = scope.launch {
            while (liveOn) {
                delay(5_000)
                val quiet = System.currentTimeMillis() - liveActivityAt
                if (liveOn && !speaking && !working && quiet > LIVE_IDLE_MS) {
                    stopLive()
                    add(NoteEntry(nextKey(), "Sessiz kaldın, canlı sohbeti kapattım.", Tone.Info))
                }
            }
        }
    }

    /** Kullanıcı kapattı (düğme, ekran kapandı) ya da Mira vedalaştı. */
    fun stopLive() {
        if (!liveOn && !liveStarting) return
        socket?.send(JSONObject().put("type", "live_stop").toString())
        endLiveLocally()
    }

    private fun endLiveLocally() {
        liveJob?.cancel()
        liveJob = null
        liveAudio.stop()
        liveOn = false
        liveStarting = false
        closeLiveTurn()
        mutate { it.copy(live = false, micLevel = 0f, heard = "") }
        refreshPhase()
    }

    private fun closeLiveTurn() {
        activeAssistant?.let { id -> patchAssistant(id) { it.copy(streaming = false) } }
        activeAssistant = null
        liveUserKey = null
        working = false
    }

    private fun onLiveHeard(text: String) {
        // Duyulan söz süreyi uzatmaz: kalabalıkta hep biri konuştuğu için sohbet hiç kapanmıyordu.
        // Süre yalnızca Mira konuşunca (live_audio) yenilenir.
        val key = liveUserKey
        if (key == null) {
            // Yeni bir söz: önceki cevabın altına yeni bir balon
            activeAssistant?.let { id -> patchAssistant(id) { it.copy(streaming = false) } }
            activeAssistant = null
            val newKey = nextKey()
            liveUserKey = newKey
            add(UserEntry(newKey, text.trim()))
        } else {
            mutate { s -> s.copy(entries = s.entries.map { if (it is UserEntry && it.key == key) it.copy(text = (it.text + text).trimStart()) else it }) }
        }
        mutate { it.copy(heard = "") }
    }

    // ---------- Bağlantı ----------

    fun connect() {
        if (!prefs.isPaired) {
            mutate { it.copy(link = Link.Unpaired) }
            return
        }
        if (socket != null) return
        reconnectJob?.cancel()
        // Mobil veride ev ağı yoktur: uzak erişim açıksa doğrudan oradan bağlan
        if (prefs.hasRemote && !prefs.useRemote && !Discovery.onWifi(context)) prefs.useRemote = true
        mutate { it.copy(link = if (it.link == Link.Searching) Link.Searching else Link.Connecting) }
        val ws = try {
            api.openSocket(Listener())
        } catch (e: IllegalArgumentException) {
            mutate { it.copy(link = Link.Offline, problem = "Sunucu adresi geçersiz. Yeniden eşleştir.") }
            return
        }
        socket = ws
    }

    private fun disconnect() {
        reconnectJob?.cancel()
        socket?.close(1000, null)
        socket = null
        open = false
        if (prefs.isPaired) mutate { it.copy(link = Link.Offline) }
    }

    /** Şimdi ağda ara (ayarlar ekranından). */
    fun rediscover() {
        scope.launch { searchForMovedComputer() }
    }

    private inner class Listener : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) = onMain(webSocket) {
            // Sunucu bu bağlantının telefon olduğunu bilsin: "telefona aktar" buraya gelir
            webSocket.send(JSONObject().put("type", "hello").put("client", "phone").toString())
            onConnected()
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            val event = runCatching { JSONObject(text) }.getOrNull() ?: return
            onMain(webSocket) { handle(event) }
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            webSocket.close(1000, null)
            onMain(webSocket) { onDropped(null) }
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            Log.w("MiraLink", "bağlantı hatası (HTTP ${response?.code})", t)
            onMain(webSocket) {
                lastError = response?.code?.let { "HTTP $it" } ?: describe(t)
                onDropped(response?.code)
            }
        }

        private fun onMain(ws: WebSocket, action: () -> Unit) {
            scope.launch { if (ws === socket) action() }
        }
    }

    private fun onConnected() {
        open = true
        failures = 0
        modeFailures = 0
        lastError = null
        searchedThisOutage = false
        if (connectedRemote != prefs.useRemote) {
            if (connectedRemote != null || prefs.useRemote) {
                val note = if (prefs.useRemote) "Evin dışındasın; Mira'ya internet üzerinden bağlandım." else "Ev ağındasın; Mira'ya doğrudan bağlandım."
                add(NoteEntry(nextKey(), note, Tone.Info))
            }
            connectedRemote = prefs.useRemote
        }
        mutate { it.copy(link = Link.Online, problem = null) }
        pendingText?.let {
            val images = pendingImages
            pendingText = null
            pendingImages = emptyList()
            sendChat(it, images)
        }
        if (!historyLoaded) loadHistoryAndConfig()
    }

    private fun onDropped(code: Int?) {
        socket = null
        open = false
        if (liveOn || liveStarting) {
            endLiveLocally()
            add(NoteEntry(nextKey(), "Bağlantı koptu, canlı sohbet kapandı.", Tone.Error))
        }
        if (busy) {
            finishTurn()
            add(NoteEntry(nextKey(), "Bağlantı koptu, cevap yarım kaldı.", Tone.Error))
        }
        if (code == 401 || code == 403) {
            pendingText = null
            pendingImages = emptyList()
            val problem = if (prefs.useRemote) {
                "Uzak giriş reddedildi (Cloudflare ya da Mira anahtarı). Bilgisayarda QR kodu yeniden okutman gerekebilir."
            } else {
                "Bilgisayar bağlantıyı reddetti. Yeniden eşleştirmen gerekebilir."
            }
            mutate { it.copy(link = Link.Offline, problem = problem) }
            return
        }
        // Birkaç denemeden sonra nedenini göster: "ulaşılamıyor" tek başına yardımcı olmuyor
        mutate { s -> s.copy(link = Link.Offline, problem = if (failures >= 1 && lastError != null) "Bağlanamadım: $lastError" else s.problem) }
        scheduleReconnect()
    }

    private fun scheduleReconnect() {
        if (screens == 0 && pendingText == null && !keepAlive) return
        failures++
        modeFailures++
        reconnectJob?.cancel()
        reconnectJob = scope.launch {
            // İki denemede bağlanamazsa bilgisayarın adresi değişmiş olabilir: ağda aynı sertifikayı ara
            if (failures >= 2 && !searchedThisOutage && prefs.certPin.isNotEmpty() && !prefs.useRemote) {
                searchedThisOutage = true
                if (searchForMovedComputer()) return@launch
            }
            // Ev ağında bulunamadıysa evin dışındasın: uzak adrese geç. Uzakta da olmuyorsa ve Wi-Fi'daysan eve dön.
            // Bekleme süresi (failures) sıfırlanmaz: bilgisayar kapalıysa iki adres arasında hızla dönüp pili bitirmesin.
            if (modeFailures >= 2 && prefs.hasRemote) {
                val toRemote = !prefs.useRemote
                if (toRemote || Discovery.onWifi(context)) {
                    prefs.useRemote = toRemote
                    modeFailures = 0
                }
            }
            // Ekran yokken (arka planda) bilgisayar kapalıysa pili bitirmesin: en fazla dakikada bir dene
            delay((500L shl (failures - 1).coerceAtMost(7)).coerceAtMost(if (screens == 0) 60_000 else 15_000))
            connect()
        }
    }

    /** Aynı sertifikayı taşıyan bilgisayarı ağda bulursa adresi günceller ve bağlanır. */
    private suspend fun searchForMovedComputer(): Boolean {
        if (prefs.certPin.isEmpty() || !Discovery.onWifi(context)) return false
        mutate { it.copy(link = Link.Searching) }
        val found = Discovery.scan(context, Discovery.portOf(prefs.serverUrl), prefs.certPin).firstOrNull()
        if (found == null) {
            mutate { it.copy(link = if (open) Link.Online else Link.Offline) }
            return false
        }
        if (found.url != prefs.serverUrl) {
            prefs.moveTo(found.url)
            add(NoteEntry(nextKey(), "Bilgisayarın adresi değişmiş, yenisine bağlandım: ${found.url.removePrefix("https://")}", Tone.Info))
        }
        socket?.cancel()
        socket = null
        open = false
        connect()
        return true
    }

    private fun loadConfigOnly() {
        scope.launch {
            runCatching { api.config() }.onSuccess { cfg -> mutate { it.copy(liveAvailable = cfg.optBoolean("has_gemini_live", false)) } }
        }
    }

    private fun loadHistoryAndConfig() {
        historyLoaded = true
        scope.launch {
            runCatching { api.config() }.onSuccess { cfg ->
                val voices = cfg.optJSONArray("voices")?.let { arr ->
                    (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }.map { Voice(it.optString("id"), it.optString("label")) }
                }.orEmpty()
                mutate {
                    it.copy(
                        assistantName = cfg.optString("assistant_name", "Mira").ifBlank { "Mira" },
                        voices = voices,
                        liveAvailable = cfg.optBoolean("has_gemini_live", false),
                    )
                }
            }
            checkForUpdate()
            runCatching { api.history() }
                .onSuccess { history ->
                    if (_state.value.entries.isNotEmpty()) return@onSuccess // bu arada yeni konuşma başladıysa dokunma
                    val entries = history.mapNotNull { (role, text) ->
                        when (role) {
                            "user" -> UserEntry(nextKey(), text)
                            "assistant" -> AssistantEntry(nextKey(), text = text, streaming = false)
                            else -> null
                        }
                    }
                    mutate { it.copy(entries = entries) }
                }
                .onFailure { if (it is HttpError) historyLoaded = false }
        }
    }

    // ---------- Sunucu olayları ----------

    private fun handle(event: JSONObject) {
        when (event.optString("type")) {
            "live_ready" -> onLiveReady()
            "live_audio" -> if (liveOn) {
                liveActivityAt = System.currentTimeMillis()
                liveAudio.play(event.optString("data"))
            }
            "live_heard" -> if (liveOn) onLiveHeard(event.optString("text"))
            "live_interrupted" -> if (liveOn) {
                liveAudio.interrupt()
                closeLiveTurn()
            }
            "live_turn_done" -> if (liveOn) {
                closeLiveTurn()
                refreshPhase()
            }
            // Mira vedalaştı: veda sesi bitince kapat
            "live_end_requested" -> scope.launch {
                var waited = 0L
                while (liveOn && (speaking || liveAudio.millisSinceAudio() < 700) && waited < 8_000) {
                    delay(200)
                    waited += 200
                }
                stopLive()
            }
            "live_ended" -> {
                val starting = liveStarting
                val wasOn = liveOn || starting
                if (wasOn) endLiveLocally()
                if (event.optBoolean("fallback")) {
                    // Kota doldu ya da model yok: bir süre normal sesle devam
                    mutate { it.copy(liveAvailable = false) }
                    scope.launch {
                        delay(LIVE_REST_MS)
                        loadConfigOnly()
                    }
                    if (wasOn) add(NoteEntry(nextKey(), "Canlı sohbet şu an kullanılamıyor; normal sesle devam ediyorum.", Tone.Info))
                    if (starting) listenOnce()
                }
            }
            "token" -> {
                working = false
                refreshPhase()
                val id = ensureAssistant()
                patchAssistant(id) { a ->
                    var prev = a.text
                    // Araç çağrısından sonraki metin öncekine yapışmasın
                    if (a.needBreak && prev.isNotEmpty() && !prev.last().isWhitespace()) prev += "\n\n"
                    a.copy(text = prev + event.optString("text"), needBreak = false)
                }
            }
            "tool_call" -> {
                working = true
                refreshPhase()
                val id = ensureAssistant()
                val run = ToolRun(event.optString("id"), event.optString("name"), ToolState.Running)
                patchAssistant(id) { it.copy(tools = it.tools + run, needBreak = true) }
            }
            "tool_result" -> {
                val callId = event.optString("id")
                val result = runCatching { JSONObject(event.optString("result")) }.getOrNull()
                val ok = result == null || (result.optBoolean("ok", true) && !result.optBoolean("rejected_by_user", false))
                val detail = result?.let { r -> listOf("error", "message", "note").firstNotNullOfOrNull { r.optString(it).takeIf(String::isNotBlank) } }.orEmpty()
                mutate { s ->
                    s.copy(entries = s.entries.map { e ->
                        if (e is AssistantEntry && e.tools.any { it.id == callId }) {
                            e.copy(tools = e.tools.map { if (it.id == callId) it.copy(state = if (ok) ToolState.Ok else ToolState.Failed, detail = detail) else it })
                        } else e
                    })
                }
            }
            "approval_request" -> {
                working = true
                refreshPhase()
                activeAssistant = null // onaydan sonraki metin kartın altına düşsün
                add(ApprovalEntry(nextKey(), event.optString("id"), event.optString("name"), event.optString("arguments")))
            }
            "approval_timeout" -> mutate { s ->
                s.copy(entries = s.entries.map {
                    if (it is ApprovalEntry && it.callId == event.optString("id") && it.decision == Decision.Pending) it.copy(decision = Decision.Expired) else it
                })
            }
            "audio", "audio_chunk" -> if (prefs.speak) speaker.enqueue(event.optString("audio_b64"), event.optString("audio_mime", "audio/mpeg"))
            // "quiet": bilgi sorusuna eşlik eden kendiliğinden açma; açılamazsa sessizce geçilir
            "phone_open" -> device.openUri(event.optString("url"))?.let { if (!event.optBoolean("quiet")) add(NoteEntry(nextKey(), it, Tone.Error)) }
            "phone_open_app" -> {
                val names = event.optJSONArray("names")?.let { a -> (0 until a.length()).map { a.optString(it) } }
                if (names != null) {
                    device.openFirstApp(names)
                } else {
                    device.openAppRequested(event.optString("name"))?.let { add(NoteEntry(nextKey(), it, Tone.Error)) }
                }
            }
            "phone_control" -> {
                val (ok, text) = runCatching { device.control(event.optString("action"), event.optString("value")) }
                    .getOrElse { false to "Telefonda yapılamadı: ${it.message}" }
                socket?.send(
                    JSONObject().put("type", "phone_control_result").put("id", event.optString("id")).put("ok", ok).put("text", text).toString()
                )
            }
            "phone_open_calendar" -> device.openCalendar(event.optString("date"))?.let { add(NoteEntry(nextKey(), it, Tone.Error)) }
            "done" -> finishTurn()
            "cancelled" -> {
                finishTurn()
                add(NoteEntry(nextKey(), "Durduruldu.", Tone.Info))
            }
            "proactive", "interject", "handoff" -> {
                val prefix = if (event.optString("type") == "handoff") "Devralındı: " else ""
                add(NoteEntry(nextKey(), prefix + event.optString("text"), Tone.Reminder))
                if (prefs.speak && event.optString("audio_b64").isNotEmpty()) speaker.enqueue(event.optString("audio_b64"), event.optString("audio_mime", "audio/mpeg"))
            }
            "reminder_due" -> {
                add(NoteEntry(nextKey(), "Hatırlatma: ${event.optString("text")}", Tone.Reminder))
                if (prefs.speak && event.has("audio_b64")) speaker.enqueue(event.optString("audio_b64"), event.optString("audio_mime", "audio/mpeg"))
            }
            "error" -> {
                finishTurn()
                add(NoteEntry(nextKey(), event.optString("message", "Bilinmeyen hata"), Tone.Error))
            }
        }
    }

    private fun finishTurn() {
        activeAssistant?.let { id -> patchAssistant(id) { it.copy(streaming = false) } }
        activeAssistant = null
        busy = false
        working = false
        refreshPhase()
    }

    private fun ensureAssistant(): Long = activeAssistant ?: nextKey().also {
        activeAssistant = it
        add(AssistantEntry(it))
    }

    private fun patchAssistant(id: Long, fn: (AssistantEntry) -> AssistantEntry) = mutate { s ->
        s.copy(entries = s.entries.map { if (it is AssistantEntry && it.key == id) fn(it) else it })
    }

    // ---------- Yardımcılar ----------

    private fun refreshPhase() {
        val phase = when {
            listening -> Phase.Listening
            speaking -> Phase.Speaking
            working -> Phase.Working
            busy -> Phase.Thinking
            liveOn || liveStarting -> Phase.Listening // canlı sohbette Mira konuşmuyorken dinliyor
            else -> Phase.Idle
        }
        if (_state.value.phase != phase) mutate { it.copy(phase = phase) }
    }

    private fun add(entry: Entry) = mutate { it.copy(entries = it.entries + entry) }

    private fun mutate(fn: (MiraState) -> MiraState) = _state.update(fn)

    private fun nextKey() = ++seq

    private companion object {
        const val LIVE_START_TIMEOUT_MS = 8_000L
        const val LIVE_IDLE_MS = 30_000L // Mira'nın son konuşmasından sonra (bilgisayardakiyle aynı)
        const val LIVE_REST_MS = 15 * 60_000L // sunucudaki kota dinlenmesiyle aynı
    }
}
