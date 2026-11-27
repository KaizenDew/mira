package com.mira.assistant.core

import android.content.Context
import android.util.Log
import com.mira.assistant.device.DeviceActions
import com.mira.assistant.net.Discovery
import com.mira.assistant.net.HttpError
import com.mira.assistant.net.MiraApi
import com.mira.assistant.voice.LocalVoice
import com.mira.assistant.voice.Speaker
import com.mira.assistant.voice.VoiceInput
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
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

    private val _state = MutableStateFlow(MiraState(link = if (prefs.isPaired) Link.Offline else Link.Unpaired))
    val state: StateFlow<MiraState> = _state
    val speakerLevel: StateFlow<Float> = speaker.level

    private var socket: WebSocket? = null
    private var open = false
    private var screens = 0
    private var reconnectJob: Job? = null
    private var idleJob: Job? = null
    private var failures = 0
    private var searchedThisOutage = false
    private var pendingText: String? = null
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
    private var working = false
    private var listening = false
    private var speaking = false

    init {
        scope.launch {
            // Parçalar arasındaki kısa boşlukta "konuşuyor" durumu titremesin
            speaker.playing.collectLatest { playing ->
                if (!playing) delay(350)
                speaking = playing
                refreshPhase()
            }
        }
    }

    // ---------- Ekran yaşam döngüsü ----------

    /** Bir ekran görünür oldu: bağlantıyı aç ya da canlı tut. */
    fun attach() {
        screens++
        idleJob?.cancel()
        connect()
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
            speaker.stop()
            localVoice.stop()
            delay(30_000)
            if (screens == 0 && !busy) disconnect()
        }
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
    fun submit(text: String) {
        val clean = text.trim()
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

    private fun sendToServer(text: String) {
        speaker.stop()
        localVoice.stop()
        activeAssistant = null
        add(UserEntry(nextKey(), text))
        busy = true
        working = false
        refreshPhase()
        if (!sendChat(text)) {
            pendingText = text
            connect()
        }
    }

    private fun sendChat(text: String): Boolean {
        val ws = socket ?: return false
        if (!open) return false
        // "client": telefondan geldiğini bilen sunucu, açıkça istenmedikçe bilgisayarda bir şey açmaz
        val message = JSONObject().put("type", "chat").put("text", text).put("speak", prefs.speak).put("client", "phone")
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
        socket?.send(JSONObject().put("type", "cancel").toString())
        speaker.stop()
        localVoice.stop()
    }

    fun hush() {
        speaker.stop()
        localVoice.stop()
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
        if (screens == 0 && !busy && !listening) disconnect()
    }

    val hasScreen: Boolean get() = screens > 0

    // ---------- Dinleme ----------

    /** Konuşma tanıma başlamadan hemen önce çağrılır: "Hey Mira" dinleyicisi mikrofonu bıraksın. */
    var onMicNeeded: (() -> Unit)? = null

    fun toggleListening() = if (listening) stopListening() else listen()

    fun listen() {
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
        override fun onOpen(webSocket: WebSocket, response: Response) = onMain(webSocket) { onConnected() }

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
            pendingText = null
            sendChat(it)
        }
        if (!historyLoaded) loadHistoryAndConfig()
    }

    private fun onDropped(code: Int?) {
        socket = null
        open = false
        if (busy) {
            finishTurn()
            add(NoteEntry(nextKey(), "Bağlantı koptu, cevap yarım kaldı.", Tone.Error))
        }
        if (code == 401 || code == 403) {
            pendingText = null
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
        if (screens == 0 && pendingText == null) return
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
            delay((500L shl (failures - 1).coerceAtMost(5)).coerceAtMost(15_000))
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

    private fun loadHistoryAndConfig() {
        historyLoaded = true
        scope.launch {
            runCatching { api.config() }.onSuccess { cfg ->
                val voices = cfg.optJSONArray("voices")?.let { arr ->
                    (0 until arr.length()).mapNotNull { arr.optJSONObject(it) }.map { Voice(it.optString("id"), it.optString("label")) }
                }.orEmpty()
                mutate { it.copy(assistantName = cfg.optString("assistant_name", "Mira").ifBlank { "Mira" }, voices = voices) }
            }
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
            "phone_open_calendar" -> device.openCalendar(event.optString("date"))?.let { add(NoteEntry(nextKey(), it, Tone.Error)) }
            "done" -> finishTurn()
            "cancelled" -> {
                finishTurn()
                add(NoteEntry(nextKey(), "Durduruldu.", Tone.Info))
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
            else -> Phase.Idle
        }
        if (_state.value.phase != phase) mutate { it.copy(phase = phase) }
    }

    private fun add(entry: Entry) = mutate { it.copy(entries = it.entries + entry) }

    private fun mutate(fn: (MiraState) -> MiraState) = _state.update(fn)

    private fun nextKey() = ++seq
}
