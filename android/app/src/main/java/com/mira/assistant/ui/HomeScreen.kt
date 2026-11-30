package com.mira.assistant.ui

import android.view.HapticFeedbackConstants
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.material.icons.rounded.AddPhotoAlternate
import androidx.compose.material.icons.rounded.Close
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import com.mira.assistant.core.ChatImage
import com.mira.assistant.core.ChatImages
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.GraphicEq
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material.icons.rounded.Tune
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mira.assistant.core.Link
import com.mira.assistant.core.MiraSession
import com.mira.assistant.core.MiraState
import com.mira.assistant.core.Phase
import java.util.Calendar

@Composable
fun HomeScreen(session: MiraSession, onSettings: () -> Unit) {
    val state by session.state.collectAsStateWithLifecycle()
    val speakerLevel by session.speakerLevel.collectAsStateWithLifecycle()
    val level = when (state.phase) {
        Phase.Listening -> state.micLevel
        Phase.Speaking -> speakerLevel
        else -> 0f
    }
    PhaseHaptics(state.phase)

    Column(
        Modifier
            .fillMaxSize()
            .background(Palette.Bg)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding()
    ) {
        TopBar(state, level, onSettings)
        Box(Modifier.weight(1f).fillMaxWidth()) {
            if (state.entries.isEmpty()) {
                Hero(state, level, onSuggestion = session::submit)
            } else {
                LazyColumn(
                    reverseLayout = true, // en yeni mesaj altta kalır, akış sırasında ekran zıplamaz
                    contentPadding = androidx.compose.foundation.layout.PaddingValues(horizontal = 20.dp, vertical = 16.dp),
                    verticalArrangement = Arrangement.spacedBy(18.dp),
                    modifier = Modifier.fillMaxSize(),
                ) {
                    items(state.entries.asReversed(), key = { it.key }) { entry ->
                        EntryView(entry, session::approve)
                    }
                }
            }
        }
        UpdateBanner(state.update, onInstall = session::installUpdate, onDismiss = session::dismissUpdate)
        LiveStrip(state)
        Composer(
            state = state,
            level = level,
            onSend = { text, images -> session.submit(text, images) },
            onMic = session::toggleListening,
            onStop = session::cancel,
        )
    }
}

@Composable
private fun TopBar(state: MiraState, level: Float, onSettings: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(start = 20.dp, end = 8.dp, top = 8.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (state.entries.isNotEmpty()) {
            Orb(state.phase, level, Modifier.size(34.dp))
            Spacer(Modifier.width(10.dp))
        }
        Column(Modifier.weight(1f)) {
            Text(state.assistantName, style = MaterialTheme.typography.titleLarge)
            LinkStatus(state)
        }
        IconButton(onClick = onSettings) { Icon(Icons.Rounded.Tune, "Ayarlar", tint = Palette.Muted) }
    }
}

@Composable
fun LinkStatus(state: MiraState) {
    val (text, color) = when (state.link) {
        Link.Online -> (if (state.phase == Phase.Idle) "Bilgisayara bağlı" else phaseLabel(state.phase)) to Palette.Ok
        Link.Connecting -> "Bağlanıyor…" to Palette.Warn
        Link.Searching -> "Bilgisayar ağda aranıyor…" to Palette.Warn
        Link.Offline -> "Bilgisayara ulaşılamıyor" to Palette.Error
        Link.Unpaired -> "Eşleştirilmedi" to Palette.Muted
    }
    val dot by animateColorAsState(color, label = "dot")
    Row(verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(7.dp).background(dot, CircleShape))
        Spacer(Modifier.width(6.dp))
        Text(text, style = MaterialTheme.typography.labelMedium, color = Palette.Muted)
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun Hero(state: MiraState, level: Float, onSuggestion: (String) -> Unit) {
    Column(
        Modifier.fillMaxSize().padding(horizontal = 28.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Orb(state.phase, level, Modifier.size(230.dp))
        Spacer(Modifier.height(8.dp))
        Text(greeting(), style = MaterialTheme.typography.displaySmall, textAlign = TextAlign.Center)
        Spacer(Modifier.height(8.dp))
        Text(
            "Bilgisayarın, takvimin, müziğin ve telefonun. Konuş ya da yaz.",
            style = MaterialTheme.typography.bodyMedium,
            color = Palette.Muted,
            textAlign = TextAlign.Center,
        )
        Spacer(Modifier.height(28.dp))
        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.CenterHorizontally),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            listOf(
                "Günaydın rutinini başlat",
                "Bugün takvimimde ne var?",
                "Spotify'da sakin bir şey çal",
                "Bilgisayarım nasıl?",
                "10 dakikalık zamanlayıcı kur",
            ).forEach { Suggestion(it) { onSuggestion(it) } }
        }
    }
}

@Composable
private fun Suggestion(text: String, onClick: () -> Unit) {
    Text(
        text,
        style = MaterialTheme.typography.labelLarge,
        color = Palette.Text.copy(alpha = 0.88f),
        modifier = Modifier
            .clip(RoundedCornerShape(50))
            .border(1.dp, Palette.Line, RoundedCornerShape(50))
            .clickable(onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 9.dp),
    )
}

/** Dinlerken duyulan cümle ve kısa uyarılar, yazma alanının hemen üstünde. */
@Composable
private fun LiveStrip(state: MiraState) {
    val text = when {
        state.phase == Phase.Listening -> state.heard.ifBlank { if (state.live) "Canlı sohbet açık, konuşabilirsin…" else "Dinliyorum…" }
        state.live && state.phase == Phase.Speaking -> "Canlı sohbet · araya girebilirsin"
        state.problem != null -> state.problem
        else -> null
    }
    AnimatedVisibility(text != null, enter = fadeIn() + expandVertically(), exit = fadeOut() + shrinkVertically()) {
        Text(
            text.orEmpty(),
            style = MaterialTheme.typography.bodyLarge,
            color = if (state.phase == Phase.Listening) Palette.AccentSoft else Palette.Warn,
            modifier = Modifier.fillMaxWidth().padding(horizontal = 24.dp, vertical = 6.dp),
        )
    }
}

@Composable
private fun Composer(
    state: MiraState,
    level: Float,
    onSend: (String, List<ChatImage>) -> Unit,
    onMic: () -> Unit,
    onStop: () -> Unit,
) {
    var text by rememberSaveable { mutableStateOf("") }
    var images by remember { mutableStateOf<List<ChatImage>>(emptyList()) }
    var imageNote by remember { mutableStateOf<String?>(null) }
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val busy = state.phase == Phase.Thinking || state.phase == Phase.Working
    val room = ChatImages.MAX - images.size

    // Sistem fotoğraf seçicisi: izin istemez, yalnızca seçilen görsellere erişilir
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickMultipleVisualMedia(ChatImages.MAX)) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        val take = uris.take(room.coerceAtLeast(0))
        imageNote = if (uris.size > take.size) "Bir mesajda en fazla ${ChatImages.MAX} görsel; fazlası eklenmedi." else null
        scope.launch {
            val ready = withContext(Dispatchers.Default) {
                take.mapNotNull { uri -> runCatching { ChatImages.prepare(context, uri) }.getOrNull() }
            }
            if (ready.size < take.size) imageNote = "Bazı görseller açılamadı."
            images = (images + ready).take(ChatImages.MAX)
        }
    }
    val canSend = text.isNotBlank() || images.isNotEmpty()
    val send = {
        if (canSend) {
            onSend(text, images)
            text = ""
            images = emptyList()
            imageNote = null
        }
    }

    Column(Modifier.fillMaxWidth()) {
        if (images.isNotEmpty() || imageNote != null) {
            Row(
                Modifier.fillMaxWidth().padding(start = 20.dp, end = 16.dp, top = 6.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                images.forEachIndexed { i, img ->
                    Box(Modifier.size(58.dp)) {
                        Image(
                            bitmap = img.thumb.asImageBitmap(),
                            contentDescription = "Eklenen görsel ${i + 1}",
                            contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxSize().clip(RoundedCornerShape(12.dp)),
                        )
                        Box(
                            Modifier
                                .align(Alignment.TopEnd)
                                .padding(3.dp)
                                .size(20.dp)
                                .clip(CircleShape)
                                .background(Color(0xCC000000))
                                .clickable { images = images.filterIndexed { j, _ -> j != i } },
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(Icons.Rounded.Close, "Görseli kaldır", tint = Color.White, modifier = Modifier.size(13.dp))
                        }
                    }
                }
                imageNote?.let { Text(it, style = MaterialTheme.typography.labelMedium, color = Palette.Warn) }
            }
        }
        Row(
            Modifier.fillMaxWidth().padding(start = 16.dp, end = 12.dp, top = 6.dp, bottom = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(
                Modifier
                    .weight(1f)
                    .clip(RoundedCornerShape(26.dp))
                    .background(Palette.Surface)
                    .border(1.dp, Palette.Line, RoundedCornerShape(26.dp))
                    .padding(start = 6.dp, end = 18.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(
                    onClick = {
                        picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
                    },
                    enabled = room > 0,
                ) {
                    Icon(Icons.Rounded.AddPhotoAlternate, "Görsel ekle", tint = if (room > 0) Palette.Muted else Palette.Line)
                }
                Box(Modifier.weight(1f).padding(vertical = 14.dp)) {
                    if (text.isEmpty()) {
                        Text(
                            if (images.isNotEmpty()) "Görselle ilgili ne sormak istersin?" else "${state.assistantName}'ya yaz…",
                            color = Palette.Muted,
                            style = MaterialTheme.typography.bodyLarge,
                        )
                    }
                    BasicTextField(
                        value = text,
                        onValueChange = { text = it },
                        textStyle = MaterialTheme.typography.bodyLarge.copy(color = Palette.Text),
                        cursorBrush = SolidColor(Palette.Accent),
                        maxLines = 5,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = { send() }),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }
            Spacer(Modifier.width(10.dp))
            when {
                canSend -> RoundAction(Icons.AutoMirrored.Rounded.Send, "Gönder", filled = true) { send() }
                busy -> RoundAction(Icons.Rounded.Stop, "Durdur", filled = false, onClick = onStop)
                else -> MicButton(state.phase == Phase.Listening, level, onMic)
            }
        }
    }
}

@Composable
fun MicButton(listening: Boolean, level: Float, onClick: () -> Unit, size: Dp = 54.dp) {
    val grow by animateFloatAsState(if (listening) 1f + level * 0.22f else 1f, label = "mic")
    Box(
        Modifier
            .size(size)
            .scale(grow)
            .clip(CircleShape)
            .background(
                if (listening) Brush.radialGradient(listOf(Palette.AccentSoft, Palette.Accent))
                else Brush.radialGradient(listOf(Palette.SurfaceHigh, Palette.Surface))
            )
            .border(1.dp, if (listening) Color.Transparent else Palette.Line, CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(
            if (listening) Icons.Rounded.GraphicEq else Icons.Rounded.Mic,
            if (listening) "Dinlemeyi bitir" else "Konuş",
            tint = if (listening) Color(0xFF1C1007) else Palette.Accent,
            modifier = Modifier.size(size * 0.46f),
        )
    }
}

@Composable
fun RoundAction(icon: androidx.compose.ui.graphics.vector.ImageVector, label: String, filled: Boolean, size: Dp = 54.dp, onClick: () -> Unit) {
    Box(
        Modifier
            .size(size)
            .clip(CircleShape)
            .background(if (filled) Palette.Accent else Palette.Surface)
            .border(1.dp, if (filled) Color.Transparent else Palette.Line, CircleShape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Icon(icon, label, tint = if (filled) Color(0xFF1C1007) else Palette.Text, modifier = Modifier.size(size * 0.42f))
    }
}

/** Dinlemeye başlarken ve cevap gelirken hafif titreşim. */
@Composable
fun PhaseHaptics(phase: Phase) {
    val view = LocalView.current
    val last = remember { mutableStateOf(phase) }
    LaunchedEffect(phase) {
        val before = last.value
        last.value = phase
        when {
            phase == Phase.Listening && before != Phase.Listening -> view.performHapticFeedback(HapticFeedbackConstants.CONTEXT_CLICK)
            before == Phase.Listening && phase == Phase.Thinking -> view.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK)
        }
    }
}

private fun greeting(): String = when (Calendar.getInstance().get(Calendar.HOUR_OF_DAY)) {
    in 5..11 -> "Günaydın."
    in 12..17 -> "İyi günler."
    in 18..22 -> "İyi akşamlar."
    else -> "İyi geceler."
}
