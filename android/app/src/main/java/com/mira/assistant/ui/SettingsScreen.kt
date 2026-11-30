package com.mira.assistant.ui

import android.Manifest
import android.app.StatusBarManager
import android.content.ComponentName
import android.graphics.drawable.Icon
import android.os.Build
import android.widget.Toast
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mira.assistant.BuildConfig
import com.mira.assistant.MiraTileService
import com.mira.assistant.R
import com.mira.assistant.core.Link
import com.mira.assistant.core.MiraSession
import com.mira.assistant.core.UpdateState
import com.mira.assistant.net.CertPin

@Composable
fun SettingsScreen(session: MiraSession, onBack: () -> Unit, onRepair: () -> Unit) {
    BackHandler(onBack = onBack)
    val context = LocalContext.current
    val state by session.state.collectAsStateWithLifecycle()
    val prefs = session.prefs
    var speak by remember { mutableStateOf(prefs.speak) }
    var live by remember { mutableStateOf(prefs.live) }
    var voice by remember { mutableStateOf(prefs.voice) }
    var confirmClear by remember { mutableStateOf(false) }
    var confirmForget by remember { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { refresh++ }
    val phonePermissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { refresh++ }
    val contactsOk = remember(refresh) { context.granted(Manifest.permission.READ_CONTACTS) && context.granted(Manifest.permission.CALL_PHONE) && context.granted(Manifest.permission.READ_CALL_LOG) }
    val assistantOk = remember(refresh) { context.isDefaultAssistant() }

    Column(Modifier.fillMaxSize().background(Palette.Bg).statusBarsPadding().navigationBarsPadding()) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Rounded.ArrowBack, "Geri") }
            Text("Ayarlar", style = MaterialTheme.typography.titleLarge)
        }
        Column(
            Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SectionTitle("Bilgisayar")
            Card {
                LinkStatus(state)
                if (state.link != Link.Online) state.problem?.let { Hint(it, Palette.Warn) }
                Hint("Ev ağı: ${prefs.serverUrl.removePrefix("https://")}", if (prefs.useRemote) Palette.Muted else Palette.Text)
                if (prefs.hasRemote) {
                    Hint("Evin dışında: ${prefs.remoteUrl.removePrefix("https://")}", if (prefs.useRemote) Palette.Text else Palette.Muted)
                    if (state.link == Link.Online) Hint(if (prefs.useRemote) "Şu an internet üzerinden bağlı" else "Şu an ev ağından bağlı")
                } else {
                    Hint("Uzak erişim kapalı: yalnızca aynı Wi-Fi'da çalışır.")
                }
                Hint(if (prefs.certPin.isNotEmpty()) "Sertifika parmak izi ${CertPin.short(prefs.certPin)}" else "Sertifika: sistem tarafından doğrulanıyor")
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    if (prefs.certPin.isNotEmpty()) LinkButton("Ağda yeniden bul", { session.rediscover() })
                    if (state.link != Link.Online) LinkButton("Yeniden bağlan", { session.connect() })
                }
                Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    LinkButton("Yeniden eşleştir", onRepair, Palette.Muted)
                    LinkButton("Eşleşmeyi kaldır", { confirmForget = true }, Palette.Error)
                }
            }

            SectionTitle("Ses")
            Card {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Sesli cevap", style = MaterialTheme.typography.bodyLarge)
                        Hint("Kapalıyken cevaplar yalnızca yazılır.")
                    }
                    Switch(
                        checked = speak,
                        onCheckedChange = { speak = it; session.setSpeak(it) },
                        colors = SwitchDefaults.colors(checkedTrackColor = Palette.Accent, checkedThumbColor = Color(0xFF1C1007)),
                    )
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        Text("Canlı sohbet (Gemini Live)", style = MaterialTheme.typography.bodyLarge)
                        Hint(
                            when {
                                !state.liveAvailable -> "Bilgisayarda Gemini anahtarı yok ya da kota doldu; normal ses kullanılıyor."
                                else -> "Bir kez \"Hey Mira\" de ya da mikrofona dokun, sonra adını söylemeden konuş. \"Görüşürüz\" deyince ya da sessiz kalınca biter."
                            }
                        )
                    }
                    Switch(
                        checked = live,
                        onCheckedChange = { live = it; prefs.live = it; if (!it) session.stopLive() },
                        colors = SwitchDefaults.colors(checkedTrackColor = Palette.Accent, checkedThumbColor = Color(0xFF1C1007)),
                    )
                }
                if (state.voices.isNotEmpty()) {
                    Text("Ses", style = MaterialTheme.typography.bodyLarge)
                    val selected = voice.ifEmpty { state.voices.first().id }
                    state.voices.forEach { v ->
                        Row(
                            Modifier.fillMaxWidth().clickable { voice = v.id; prefs.voice = v.id },
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            RadioButton(selected = v.id == selected, onClick = { voice = v.id; prefs.voice = v.id },
                                colors = RadioButtonDefaults.colors(selectedColor = Palette.Accent))
                            Text(v.label, style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            }

            WakeSection(session, refresh) { refresh++ }

            SectionTitle("Telefonda anında")
            Card {
                Hint("Bu komutlar bilgisayara gitmeden telefonda çalışır:")
                listOf(
                    "“7:30'a alarm kur”, “10 dakikalık zamanlayıcı”",
                    "“feneri aç”, “telefonun şarjı kaç”",
                    "“telefonun sesini kıs”, “telefonu sessize al”",
                    "“telefonda WhatsApp'ı aç”, “Kadıköy'e yol tarifi”",
                    "“annemi ara”, “annemi hoparlörden ara”",
                    "“0532 123 45 67'yi ara”, “son arayanı geri ara”",
                ).forEach { Text("•  $it", style = MaterialTheme.typography.bodyMedium) }
                StatusRow(
                    "Kişiler ve arama", contactsOk, "İzin verildi", "Kişileri ve son arayanı arayabilmem için gerekli",
                    "İzin ver",
                ) { phonePermissions.launch(arrayOf(Manifest.permission.READ_CONTACTS, Manifest.permission.CALL_PHONE, Manifest.permission.READ_CALL_LOG)) }
            }

            SectionTitle("Asistan")
            Card {
                StatusRow("Varsayılan asistan", assistantOk, "Asistan tuşu Mira'yı açıyor", "Asistan tuşu şu an başka bir uygulamada", "Ayarla") {
                    context.openAssistantSettings()
                }
                if (Build.VERSION.SDK_INT >= 33) {
                    StatusRow("Hızlı ayarlar kutucuğu", false, "", "Bildirim panelinden tek dokunuşla aç", "Ekle") {
                        val sbm = context.getSystemService(StatusBarManager::class.java)
                        sbm?.requestAddTileService(
                            ComponentName(context, MiraTileService::class.java),
                            "Mira",
                            Icon.createWithResource(context, R.drawable.ic_tile),
                            context.mainExecutor,
                        ) { }
                    }
                }
            }

            SectionTitle("Konuşma")
            Card {
                LinkButton("Konuşma geçmişini temizle", { confirmClear = true }, Palette.Error)
            }

            SectionTitle("Uygulama")
            Card {
                val built = remember { java.text.SimpleDateFormat("dd.MM HH:mm", java.util.Locale("tr")).format(java.util.Date(BuildConfig.BUILD_TIME)) }
                val update = state.update
                val hasUpdate = update !is UpdateState.None
                StatusRow(
                    "Mira ${BuildConfig.VERSION_NAME} · $built derlemesi",
                    !hasUpdate,
                    "Güncel",
                    updateText(update),
                    "Güncelle",
                ) { session.installUpdate() }
                if (!hasUpdate) {
                    LinkButton("Güncellemeleri denetle", {
                        session.checkForUpdate(force = true)
                        Toast.makeText(context, "Bilgisayara soruluyor…", Toast.LENGTH_SHORT).show()
                    })
                }
                Hint("Yeni sürüm bilgisayarda derlenince burada ve ana ekranda görünür; silmeden üzerine kurulur, veriler kalır.")
            }

            Hint("Mira ${BuildConfig.VERSION_NAME}", Palette.Muted)
            Spacer(Modifier.height(16.dp))
        }
    }

    if (confirmClear) {
        AlertDialog(
            onDismissRequest = { confirmClear = false },
            title = { Text("Konuşma silinsin mi?") },
            text = { Text("Bilgisayardaki konuşma geçmişi de silinir. Notlar, hatırlatıcılar ve hafıza kalır.") },
            confirmButton = {
                TextButton({
                    confirmClear = false
                    session.clearConversation()
                    Toast.makeText(context, "Konuşma temizlendi", Toast.LENGTH_SHORT).show()
                }) { Text("Sil", color = Palette.Error) }
            },
            dismissButton = { TextButton({ confirmClear = false }) { Text("Vazgeç") } },
        )
    }
    if (confirmForget) {
        AlertDialog(
            onDismissRequest = { confirmForget = false },
            title = { Text("Eşleşme kaldırılsın mı?") },
            text = { Text("Telefon bu bilgisayarın adresini ve anahtarını unutur. Tekrar QR kodla eşleştirebilirsin.") },
            confirmButton = { TextButton({ confirmForget = false; session.forget(); onRepair() }) { Text("Kaldır", color = Palette.Error) } },
            dismissButton = { TextButton({ confirmForget = false }) { Text("Vazgeç") } },
        )
    }
}
