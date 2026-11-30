package com.mira.assistant

import android.Manifest
import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.VibrationEffect
import android.os.Vibrator
import android.provider.Settings
import com.mira.assistant.core.ApprovalEntry
import com.mira.assistant.core.AssistantEntry
import com.mira.assistant.core.Decision
import com.mira.assistant.core.MiraState
import com.mira.assistant.core.NoteEntry
import com.mira.assistant.core.Phase
import com.mira.assistant.voice.WakeWord
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/**
 * "Hey Mira" ön plan servisi. Mikrofonu yalnızca telefonda dinler; uyandırma kelimesi
 * duyulunca paneli açar (ekran kilitliyse kilit ekranının üstünde). Panel açılamıyorsa
 * ekransız konuşur: dinler, bilgisayara gönderir, cevabı seslendirir ve bildirimde gösterir.
 */
class WakeService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private lateinit var engine: WakeWord
    private var wakeLock: PowerManager.WakeLock? = null
    private var resumeJob: Job? = null
    private var releaseJob: Job? = null
    private var headless = false
    private var shownText: String? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createChannels(this)
        startInForeground()
        _running.value = true
        engine = WakeWord(
            this,
            onWake = { scope.launch { onWake() } },
            onMicBlocked = { scope.launch { notifyMicBlocked() } },
        )
        val session = mira
        session.onMicNeeded = { engine.pause() }
        // Google Asistan gibi: ekran kapalıyken de bilgisayardan gelen telefon komutları ulaşsın
        session.keepAlive = true
        session.connect()
        wakeLock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "mira:wake")
            .apply { setReferenceCounted(false); acquire() }
        engine.start()

        // Mira konuşurken ya da dinlerken uyandırma kelimesi beklenmez (kendi sesini duymasın)
        scope.launch {
            session.state.map { it.phase }.distinctUntilChanged().collect { phase ->
                resumeJob?.cancel()
                if (phase == Phase.Idle) {
                    resumeJob = launch {
                        delay(700)
                        engine.resume()
                        if (headless) scheduleRelease()
                    }
                } else {
                    releaseJob?.cancel()
                    engine.pause()
                }
            }
        }
        // Ekransız konuşmada bildirimi güncel tut
        scope.launch {
            session.state.collect { if (headless) showConversation(it) }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            mira.prefs.wakeWord = false
            stopSelf()
            return START_NOT_STICKY
        }
        return START_STICKY
    }

    override fun onDestroy() {
        _running.value = false
        engine.stop()
        mira.onMicNeeded = null
        mira.keepAlive = false
        mira.releaseIfIdle()
        wakeLock?.release()
        scope.cancel()
        super.onDestroy()
    }

    private fun startInForeground() {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val stop = PendingIntent.getService(this, 1, Intent(this, WakeService::class.java).setAction(ACTION_STOP), PendingIntent.FLAG_IMMUTABLE)
        // Android arka planda mikrofon kullanan her uygulamaya bu bildirimi zorunlu tutar. Olabildiğince
        // sessiz: "dinleniyor" yazmaz, kilit ekranında ve durum çubuğunda görünmez. Kullanıcı Ayarlar >
        // Hey Mira > "Dinleme bildirimi" ile kanalı kapatırsa hiç görünmez; dinleme sürer.
        val n = Notification.Builder(this, CH_LISTEN)
            .setSmallIcon(R.drawable.ic_tile)
            .setContentTitle("Mira")
            .setContentIntent(open)
            .setOngoing(true)
            .setShowWhen(false)
            .setCategory(Notification.CATEGORY_SERVICE)
            .setVisibility(Notification.VISIBILITY_SECRET)
            .addAction(Notification.Action.Builder(null, "Kapat", stop).build())
            .build()
        if (Build.VERSION.SDK_INT >= 30) {
            startForeground(ID_LISTEN, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
        } else {
            startForeground(ID_LISTEN, n)
        }
    }

    private fun onWake() {
        chime()
        val session = mira
        if (!session.prefs.isPaired) return
        val power = getSystemService(PowerManager::class.java)
        val keyguard = getSystemService(KeyguardManager::class.java)
        val locked = keyguard.isKeyguardLocked || !power.isInteractive
        val panel = assistIntent()
        val nm = getSystemService(NotificationManager::class.java)
        val canFullScreen = Build.VERSION.SDK_INT < 34 || nm.canUseFullScreenIntent()

        // Panel hiç açılmazsa (bildirim engellendiyse) dinleme sonsuza dek duraklı kalmasın
        scope.launch {
            delay(5000)
            if (session.state.value.phase == Phase.Idle) engine.resume()
        }

        when {
            // Mira zaten ekranda: orada dinle
            session.hasScreen -> {
                headless = false
                session.listen()
            }
            // "Diğer uygulamaların üzerinde göster" izni varsa panel her durumda doğrudan açılır
            Settings.canDrawOverlays(this) && (!locked || session.prefs.lockScreen) -> {
                headless = false
                startActivity(panel)
            }
            // Kilitliyken tam ekran bildirimi ekranı açar ve paneli kilit ekranının üstünde gösterir
            locked && session.prefs.lockScreen && canFullScreen -> {
                headless = false
                val pi = PendingIntent.getActivity(this, 2, panel, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
                nm.notify(
                    ID_TALK,
                    Notification.Builder(this, CH_TALK)
                        .setSmallIcon(R.drawable.ic_tile)
                        .setContentTitle("Mira")
                        .setContentText("Seni dinliyorum…")
                        .setCategory(Notification.CATEGORY_CALL)
                        .setFullScreenIntent(pi, true)
                        .setContentIntent(pi)
                        .setAutoCancel(true)
                        .setTimeoutAfter(8000)
                        .build(),
                )
            }
            // Panel açılamıyorsa ekransız konuş
            else -> {
                headless = true
                shownText = null
                session.listen()
            }
        }
    }

    private fun assistIntent() = Intent(this, AssistActivity::class.java)
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        .putExtra(AssistActivity.EXTRA_WAKE, true)

    private fun showConversation(s: MiraState) {
        val nm = getSystemService(NotificationManager::class.java)
        val last = s.entries.lastOrNull()
        val approval = s.entries.lastOrNull { it is ApprovalEntry && it.decision == Decision.Pending }
        val text = when {
            approval != null -> "Bir işlem onayını bekliyor. Dokun ve onayla."
            s.phase == Phase.Listening -> s.heard.ifBlank { "Seni dinliyorum…" }
            last is AssistantEntry && last.text.isNotBlank() -> last.text
            last is NoteEntry -> last.text
            s.problem != null -> s.problem
            s.phase == Phase.Idle -> return
            else -> "Düşünüyorum…"
        }
        // Bildirim saniyede birkaç kezden fazla güncellenemez: yalnızca metin değişince
        if (text == shownText) return
        shownText = text
        val pi = PendingIntent.getActivity(this, 3, Intent(this, AssistActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        nm.notify(
            ID_TALK,
            Notification.Builder(this, CH_TALK)
                .setSmallIcon(R.drawable.ic_tile)
                .setContentTitle("Mira")
                .setContentText(text)
                .setStyle(Notification.BigTextStyle().bigText(text))
                .setOnlyAlertOnce(true)
                .setContentIntent(pi)
                .setAutoCancel(true)
                .build(),
        )
    }

    private fun scheduleRelease() {
        releaseJob?.cancel()
        releaseJob = scope.launch {
            delay(60_000)
            headless = false
            mira.releaseIfIdle()
        }
    }

    private fun chime() {
        runCatching {
            getSystemService(Vibrator::class.java)?.vibrate(VibrationEffect.createOneShot(35, 120))
        }
        runCatching {
            val tone = ToneGenerator(AudioManager.STREAM_MUSIC, 45)
            tone.startTone(ToneGenerator.TONE_PROP_ACK, 120)
            scope.launch { delay(400); tone.release() }
        }
    }

    private fun notifyMicBlocked() {
        val am = getSystemService(AudioManager::class.java)
        if (am.mode == AudioManager.MODE_IN_CALL || am.mode == AudioManager.MODE_IN_COMMUNICATION) return
        notifyReopen(this, "“Hey Mira” mikrofona ulaşamıyor", "Telefon arka planda mikrofonu kapattı. Dokun, Mira'yı bir kez aç.")
    }

    companion object {
        private const val ACTION_STOP = "com.mira.assistant.STOP_WAKE"
        // Kanal önemi bir kez oluşturulunca değiştirilemez: daha sessiz kanal için yeni ad
        const val CH_LISTEN = "wake_listen_quiet"
        private const val OLD_CH_LISTEN = "wake_listen"
        private const val CH_TALK = "wake_talk"
        private const val ID_LISTEN = 10
        private const val ID_TALK = 11
        private const val ID_REOPEN = 12

        private val _running = MutableStateFlow(false)
        val running: StateFlow<Boolean> = _running

        fun canRun(context: Context) =
            context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED &&
                WakeWord.modelBundled(context)

        /** Tercih açıksa servisi başlatır. Arka plandan başlatılamazsa kullanıcıya dokunma bildirimi bırakır. */
        fun sync(context: Context) {
            val prefs = context.mira.prefs
            if (!prefs.wakeWord || !canRun(context)) {
                context.stopService(Intent(context, WakeService::class.java))
                return
            }
            if (_running.value) return
            try {
                context.startForegroundService(Intent(context, WakeService::class.java))
            } catch (e: Exception) {
                // Android 12+: arka plandan (ör. açılışta) mikrofon servisi başlatılamayabilir
                notifyReopen(context, "“Hey Mira” bekliyor", "Dinlemeyi başlatmak için dokun.")
            }
        }

        /** Dinleme bildirimi kullanıcı tarafından gizlendi mi (kanal kapalı). */
        fun listenNotificationHidden(context: Context): Boolean {
            createChannels(context)
            val ch = context.getSystemService(NotificationManager::class.java).getNotificationChannel(CH_LISTEN)
            return ch?.importance == NotificationManager.IMPORTANCE_NONE
        }

        fun createChannels(context: Context) {
            val nm = context.getSystemService(NotificationManager::class.java)
            nm.deleteNotificationChannel(OLD_CH_LISTEN)
            nm.createNotificationChannel(
                NotificationChannel(CH_LISTEN, "Hey Mira arka planda", NotificationManager.IMPORTANCE_MIN).apply {
                    description = "Android'in arka planda dinleyen uygulamalar için istediği bildirim. Kapatırsan gizlenir, Hey Mira çalışmaya devam eder."
                    setShowBadge(false)
                    setSound(null, null)
                    enableVibration(false)
                    lockscreenVisibility = Notification.VISIBILITY_SECRET
                }
            )
            nm.createNotificationChannel(
                NotificationChannel(CH_TALK, "Mira konuşma", NotificationManager.IMPORTANCE_HIGH).apply {
                    description = "Hey Mira deyince açılan panel ve ekransız cevaplar."
                    setSound(null, null)
                    enableVibration(false)
                }
            )
        }

        private fun notifyReopen(context: Context, title: String, text: String) {
            createChannels(context)
            val pi = PendingIntent.getActivity(context, 4, Intent(context, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
                PendingIntent.FLAG_IMMUTABLE)
            context.getSystemService(NotificationManager::class.java).notify(
                ID_REOPEN,
                Notification.Builder(context, CH_TALK)
                    .setSmallIcon(R.drawable.ic_tile)
                    .setContentTitle(title)
                    .setContentText(text)
                    .setContentIntent(pi)
                    .setAutoCancel(true)
                    .build(),
            )
        }

        fun cancelTalk(context: Context) {
            context.getSystemService(NotificationManager::class.java).cancel(ID_TALK)
        }
    }
}

/** Açılışta ve güncellemeden sonra "Hey Mira"yı yeniden başlatır. */
class BootReceiver : android.content.BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) {
            WakeService.sync(context)
        }
    }
}
