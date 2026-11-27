package com.mira.assistant

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import com.mira.assistant.core.PairInfo
import com.mira.assistant.core.Pairing
import com.mira.assistant.ui.HomeScreen
import com.mira.assistant.ui.MiraTheme
import com.mira.assistant.ui.SettingsScreen
import com.mira.assistant.ui.SetupScreen

class MainActivity : ComponentActivity() {
    private var incoming by mutableStateOf<PairInfo?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (savedInstanceState == null) incoming = Pairing.parse(intent?.dataString)
        val session = mira
        setContent {
            MiraTheme {
                var screen by rememberSaveable { mutableStateOf(if (session.prefs.isPaired) "home" else "setup") }
                val shown = if (incoming != null) "setup" else screen
                AnimatedContent(shown, transitionSpec = { fadeIn() togetherWith fadeOut() }, label = "screen") { s ->
                    when (s) {
                        "setup" -> SetupScreen(
                            session = session,
                            incoming = incoming,
                            onIncomingHandled = { incoming = null },
                            onDone = { screen = "home" },
                        )
                        "settings" -> SettingsScreen(session, onBack = { screen = "home" }, onRepair = { screen = "setup" })
                        else -> HomeScreen(session, onSettings = { screen = "settings" })
                    }
                }
            }
        }
    }

    // Uygulama açıkken QR kod okutulursa
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        Pairing.parse(intent.dataString)?.let { incoming = it }
    }

    override fun onStart() {
        super.onStart()
        mira.attach()
        // Ön plandayken başlatmak her Android sürümünde serbest: açılışta başlayamadıysa burada toparlanır
        WakeService.sync(this)
    }

    override fun onStop() {
        super.onStop()
        mira.detach()
    }
}
