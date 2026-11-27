package com.mira.assistant

import android.Manifest
import android.app.KeyguardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.mira.assistant.ui.AssistPanel
import com.mira.assistant.ui.MiraTheme

/** Asistan tuşu, "Hey Mira", sesli komut ya da hızlı ayarlar kutucuğuyla açılan panel. */
class AssistActivity : ComponentActivity() {
    private val handler = Handler(Looper.getMainLooper())
    private val closeIfStillHidden = Runnable { finish() }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val session = mira
        WakeService.cancelTalk(this)
        if (!session.prefs.isPaired || checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            openApp()
            return
        }
        // Kilit ekranının üstünde yalnızca bu turun sorusu ve cevabı görünür;
        // onay vermek ve uygulamayı açmak kilidi açmayı ister.
        if (session.prefs.lockScreen) {
            setShowWhenLocked(true)
            if (intent.getBooleanExtra(EXTRA_WAKE, false)) setTurnScreenOn(true)
        }
        enableEdgeToEdge()
        setContent {
            MiraTheme {
                AssistPanel(
                    session = session,
                    onDismiss = ::finish,
                    onExpand = { unlockThen { openApp() } },
                    onApprove = { id, ok -> if (ok) unlockThen { session.approve(id, true) } else session.approve(id, false) },
                )
            }
        }
        if (savedInstanceState == null) session.listen()
    }

    // Panel açıkken asistan tuşuna yeniden basılırsa tekrar dinle
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        WakeService.cancelTalk(this)
        mira.listen()
    }

    override fun onStart() {
        super.onStart()
        handler.removeCallbacks(closeIfStillHidden)
        mira.attach()
    }

    override fun onStop() {
        super.onStop()
        mira.detach()
        // Görünmeyen panel kapanır (mikrofon açık kalmasın). Ekran kapalıyken "Hey Mira" ile açılınca
        // panel uyanma sırasında bir an durdurulup yeniden başlatılır: hemen kapatılırsa hiç görünmez.
        if (!isChangingConfigurations) handler.postDelayed(closeIfStillHidden, HIDDEN_CLOSE_MS)
    }

    override fun onDestroy() {
        handler.removeCallbacks(closeIfStillHidden)
        super.onDestroy()
    }

    private fun openApp() {
        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        finish()
    }

    private fun unlockThen(action: () -> Unit) {
        val keyguard = getSystemService(KeyguardManager::class.java)
        if (!keyguard.isKeyguardLocked) {
            action()
            return
        }
        keyguard.requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
            override fun onDismissSucceeded() = action()
        })
    }

    companion object {
        const val EXTRA_WAKE = "wake"
        // MiraSession.detach mikrofonu 1,5 sn sonra durdurur; panel bundan önce kapanmaya karar verir
        private const val HIDDEN_CLOSE_MS = 1200L
    }
}
