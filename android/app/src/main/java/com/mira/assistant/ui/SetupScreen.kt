package com.mira.assistant.ui

import android.Manifest
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LifecycleEventEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions
import com.mira.assistant.core.Link
import com.mira.assistant.core.MiraSession
import com.mira.assistant.core.PairCheck
import com.mira.assistant.core.PairInfo
import com.mira.assistant.core.Pairing
import com.mira.assistant.core.Phase
import com.mira.assistant.net.CertPin
import com.mira.assistant.net.Discovery
import kotlinx.coroutines.launch

private enum class Mode { Choose, Manual }

/** İlk kurulum: bilgisayarı eşleştir, izinleri ver, asistan tuşunu Mira'ya bağla. */
@Composable
fun SetupScreen(session: MiraSession, incoming: PairInfo?, onIncomingHandled: () -> Unit, onDone: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val state by session.state.collectAsStateWithLifecycle()
    val paired = state.link != Link.Unpaired

    var mode by remember { mutableStateOf(Mode.Choose) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var url by remember { mutableStateOf("https://") }
    var key by remember { mutableStateOf("") }
    var confirm by remember { mutableStateOf<Pair<PairInfo, String>?>(null) }
    var refresh by remember { mutableIntStateOf(0) }
    LifecycleEventEffect(Lifecycle.Event.ON_RESUME) { refresh++ }

    fun verify(info: PairInfo, confirmed: String? = null) {
        scope.launch {
            busy = true
            error = null
            when (val result = Pairing.check(info, confirmed)) {
                is PairCheck.Ok -> {
                    session.prefs.savePairing(info.url, info.key, result.pin)
                    session.prefs.saveRemote(info.remote)
                    if (result.viaRemote) session.prefs.useRemote = true
                    session.onPaired()
                    mode = Mode.Choose
                    key = ""
                }
                is PairCheck.NeedsConfirm -> confirm = info to result.fingerprint
                is PairCheck.Failed -> error = result.message
            }
            busy = false
        }
    }

    val scanner = rememberLauncherForActivityResult(ScanContract()) { result ->
        val raw = result.contents ?: return@rememberLauncherForActivityResult
        val info = Pairing.parse(raw)
        if (info == null) error = "Bu bir Mira eşleştirme kodu değil." else verify(info)
    }
    val micPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { refresh++ }

    // İzinler ve asistan rolü ayarlardan her dönüşte yeniden okunur
    val micOk = remember(refresh) { context.granted(Manifest.permission.RECORD_AUDIO) }
    val assistantOk = remember(refresh) { context.isDefaultAssistant() }

    Column(
        Modifier
            .fillMaxSize()
            .background(Palette.Bg)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 12.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) {
            Orb(if (busy) Phase.Thinking else Phase.Idle, 0f, Modifier.size(150.dp))
        }
        Text("Mira'yı telefonuna bağla", style = MaterialTheme.typography.displaySmall, textAlign = TextAlign.Center, modifier = Modifier.fillMaxWidth())
        Hint("Bir kez eşleştir; sonra asistan tuşuna basıp konuşman yeter.", Palette.Muted)
        Spacer(Modifier.height(4.dp))

        StepCard(1, "Bilgisayarı eşleştir", done = paired, active = true) {
            if (paired && mode == Mode.Choose) {
                Hint("Eşleşti · ${session.prefs.serverUrl.removePrefix("https://")}", Palette.Ok)
                if (session.prefs.certPin.isNotEmpty()) Hint("Parmak izi ${CertPin.short(session.prefs.certPin)}")
                Hint(
                    if (session.prefs.hasRemote) "Evin dışında: ${session.prefs.remoteUrl.removePrefix("https://")}"
                    else "Yalnızca aynı Wi-Fi'da çalışır (bilgisayarda uzak erişim kapalı).",
                )
                LinkButton("Başka bir bilgisayarla eşleştir", { mode = Mode.Manual; url = "https://"; key = "" }, Palette.Muted)
            } else when (mode) {
                Mode.Choose -> {
                    Hint("Bilgisayarda Mira'yı başlat ve tarayıcıda 127.0.0.1:8765/pair adresini aç. Çıkan QR kodu okut.")
                    PrimaryButton("QR kodu tara", {
                        scanner.launch(
                            ScanOptions()
                                .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                                .setPrompt("Bilgisayardaki Mira QR kodunu okut")
                                .setBeepEnabled(false)
                                .setOrientationLocked(false)
                        )
                    }, busy = busy)
                    SecondaryButton("Ağda ara", {
                        scope.launch {
                            busy = true
                            error = null
                            val found = Discovery.scan(context)
                            busy = false
                            when {
                                !Discovery.onWifi(context) -> error = "Wi-Fi'a bağlı değilsin."
                                found.isEmpty() -> error = "Bu ağda Mira bulunamadı. Bilgisayarda Mira açık mı, aynı Wi-Fi'da mısınız?"
                                else -> {
                                    url = found.first().url
                                    mode = Mode.Manual
                                }
                            }
                        }
                    }, enabled = !busy)
                    LinkButton("Adresi elle gir", { mode = Mode.Manual }, Palette.Muted)
                }
                Mode.Manual -> {
                    Field("Sunucu adresi", url, { url = it }, KeyboardType.Uri)
                    Field("Erişim anahtarı", key, { key = it }, KeyboardType.Password, secret = true)
                    PrimaryButton("Bağlan", { verify(PairInfo(url.trim().trimEnd('/'), key.trim(), null)) },
                        enabled = url.startsWith("https://") && key.isNotBlank(), busy = busy)
                    LinkButton("Vazgeç", { mode = Mode.Choose; error = null }, Palette.Muted)
                }
            }
            error?.let { Hint(it, Palette.Error) }
        }

        StepCard(2, "Mikrofon", done = micOk, active = paired) {
            Hint("Seni duyabilmem için. Konuşma tanımayı telefonun kendisi yapar.")
            if (!micOk) SecondaryButton("Mikrofon izni ver", { micPermission.launch(Manifest.permission.RECORD_AUDIO) })
        }

        StepCard(3, "Asistan tuşu", done = assistantOk, active = paired && micOk) {
            Hint("Varsayılan dijital asistan olarak Mira'yı seç: güç ya da ana ekran tuşuna uzun basınca Mira açılır. İstediğin zaman geri alabilirsin.")
            if (!assistantOk) SecondaryButton("Asistan ayarlarını aç", { context.openAssistantSettings() })
        }

        PrimaryButton(if (paired) "Başla" else "Önce bilgisayarı eşleştir", onDone, enabled = paired)
        Spacer(Modifier.height(8.dp))
    }

    incoming?.let { info ->
        AlertDialog(
            onDismissRequest = onIncomingHandled,
            title = { Text("Bu bilgisayarla eşleşilsin mi?") },
            text = { Text("${info.url.removePrefix("https://")}\n\nQR kodu kendi bilgisayarından okuttuysan onayla.") },
            confirmButton = { TextButton({ onIncomingHandled(); verify(info) }) { Text("Eşleştir") } },
            dismissButton = { TextButton(onIncomingHandled) { Text("Vazgeç") } },
        )
    }

    confirm?.let { (info, fp) ->
        AlertDialog(
            onDismissRequest = { confirm = null },
            title = { Text("Bilgisayarı doğrula") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("Bilgisayardaki Mira penceresinde yazan parmak izi bununla aynı mı?")
                    Text(
                        CertPin.short(fp),
                        fontFamily = FontFamily.Monospace,
                        fontSize = 22.sp,
                        color = Palette.Accent,
                        modifier = Modifier.fillMaxWidth().background(Palette.Bg, RoundedCornerShape(12.dp)).padding(14.dp),
                        textAlign = TextAlign.Center,
                    )
                    Text("Aynı değilse Hayır de: araya başka bir cihaz girmiş olabilir.", color = Palette.Muted)
                }
            },
            confirmButton = { TextButton({ confirm = null; verify(info, fp) }) { Text("Evet, aynı") } },
            dismissButton = { TextButton({ confirm = null }) { Text("Hayır") } },
        )
    }
}

@Composable
fun Field(label: String, value: String, onChange: (String) -> Unit, type: KeyboardType, secret: Boolean = false) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(label) },
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = type, autoCorrectEnabled = false),
        visualTransformation = if (secret) PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
        shape = RoundedCornerShape(16.dp),
        colors = OutlinedTextFieldDefaults.colors(
            focusedBorderColor = Palette.Accent,
            unfocusedBorderColor = Palette.Line,
            focusedLabelColor = Palette.Accent,
            cursorColor = Palette.Accent,
        ),
        modifier = Modifier.fillMaxWidth(),
    )
}
