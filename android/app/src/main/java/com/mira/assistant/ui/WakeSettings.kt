package com.mira.assistant.ui

import android.Manifest
import android.annotation.SuppressLint
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.PowerManager
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mira.assistant.WakeService
import com.mira.assistant.core.MiraSession
import com.mira.assistant.voice.WakeWord

/** Ayarlar > "Hey Mira": uyandırma kelimesi, kilit ekranı ve arka planda kesintisiz çalışma izinleri. */
@Composable
fun WakeSection(session: MiraSession, refresh: Int, onChanged: () -> Unit) {
    val context = LocalContext.current
    val prefs = session.prefs
    var wake by remember { mutableStateOf(prefs.wakeWord) }
    var lock by remember { mutableStateOf(prefs.lockScreen) }
    val running by WakeService.running.collectAsStateWithLifecycle()
    val bundled = remember { WakeWord.modelBundled(context) }

    val permissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        if (result[Manifest.permission.RECORD_AUDIO] != false && context.granted(Manifest.permission.RECORD_AUDIO)) {
            prefs.wakeWord = true
            wake = true
        }
        WakeService.sync(context)
        onChanged()
    }

    val overlayOk = remember(refresh) { Settings.canDrawOverlays(context) }
    val batteryOk = remember(refresh) { context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName) }
    val noticeHidden = remember(refresh) { WakeService.listenNotificationHidden(context) }
    val fullScreenOk = remember(refresh) {
        Build.VERSION.SDK_INT < 34 || context.getSystemService(NotificationManager::class.java).canUseFullScreenIntent()
    }

    SectionTitle("Hey Mira")
    Card {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("“Hey Mira” ile uyandır", style = MaterialTheme.typography.bodyLarge)
                Hint(
                    when {
                        !bundled -> "Bu sürümde ses modeli yok. Uygulamayı build.ps1 ile yeniden derle."
                        wake && running -> "Dinliyor. Ses telefonda işlenir, hiçbir yere gönderilmez."
                        wake -> "Başlatılıyor…"
                        else -> "Telefona dokunmadan, uzaktan seslen. Tamamen çevrimdışı algılanır."
                    }
                )
            }
            Switch(
                checked = wake,
                enabled = bundled,
                onCheckedChange = { on ->
                    if (on) {
                        val need = buildList {
                            add(Manifest.permission.RECORD_AUDIO)
                            if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS)
                        }
                        permissions.launch(need.toTypedArray())
                    } else {
                        prefs.wakeWord = false
                        wake = false
                        WakeService.sync(context)
                    }
                },
                colors = SwitchDefaults.colors(checkedTrackColor = Palette.Accent, checkedThumbColor = Color(0xFF1C1007)),
            )
        }
        if (wake) {
            StatusRow(
                "Panel anında açılsın", overlayOk, "Ekran açıkken panel her uygulamanın üstünde açılır",
                "İzin verilmezse Mira ekransız cevaplar ve bildirimde gösterir", "İzin ver",
            ) { context.openSafely(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:${context.packageName}"))) }
            StatusRow(
                "Dinleme bildirimi", noticeHidden, "Gizli. “Hey Mira” arka planda çalışmaya devam ediyor",
                "Android arka planda dinleyen uygulamalar için bildirim ister; gizleyebilirsin (mikrofon noktası yine görünür)",
                "Gizle",
            ) {
                context.openSafely(
                    Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS)
                        .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                        .putExtra(Settings.EXTRA_CHANNEL_ID, WakeService.CH_LISTEN)
                )
            }
            StatusRow(
                "Arka planda kesintisiz", batteryOk, "Pil tasarrufu Mira'yı durdurmaz",
                "Pil tasarrufu dinlemeyi bir süre sonra kesebilir", "Kısıtlamayı kaldır",
            ) { context.requestBatteryExemption() }
            if (Build.VERSION.SDK_INT >= 34) {
                StatusRow(
                    "Kilitliyken ekranı açsın", fullScreenOk, "Kilitliyken “Hey Mira” ekranı açar",
                    "Kilitliyken yalnızca bildirim çıkar", "İzin ver",
                ) {
                    context.openSafely(Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, Uri.parse("package:${context.packageName}")))
                }
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("Kilit ekranında çalış", style = MaterialTheme.typography.bodyLarge)
                Hint("Kilit açmadan soru sorabilirsin. Onay vermek ve uygulamayı açmak için kilidi açman gerekir.")
            }
            Switch(
                checked = lock,
                onCheckedChange = { lock = it; prefs.lockScreen = it },
                colors = SwitchDefaults.colors(checkedTrackColor = Palette.Accent, checkedThumbColor = Color(0xFF1C1007)),
            )
        }
    }
}

private fun Context.openSafely(intent: Intent) {
    try {
        startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: Exception) {
        startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}

@SuppressLint("BatteryLife") // kişisel kullanım: sürekli dinleyen bir asistan için gerekli
private fun Context.requestBatteryExemption() =
    openSafely(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
