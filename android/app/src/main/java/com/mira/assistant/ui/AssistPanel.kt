package com.mira.assistant.ui

import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Keyboard
import androidx.compose.material.icons.rounded.OpenInFull
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mira.assistant.core.ApprovalEntry
import com.mira.assistant.core.AssistantEntry
import com.mira.assistant.core.Decision
import com.mira.assistant.core.MiraSession
import com.mira.assistant.core.NoteEntry
import com.mira.assistant.core.Phase
import com.mira.assistant.core.UserEntry

/** Asistan tuşuyla açılan alt panel: yalnızca bu turun sorusu ve cevabı. */
@Composable
fun AssistPanel(
    session: MiraSession,
    onDismiss: () -> Unit,
    onExpand: () -> Unit,
    onApprove: (String, Boolean) -> Unit = session::approve,
) {
    val state by session.state.collectAsStateWithLifecycle()
    val speakerLevel by session.speakerLevel.collectAsStateWithLifecycle()
    val level = when (state.phase) {
        Phase.Listening -> state.micLevel
        Phase.Speaking -> speakerLevel
        else -> 0f
    }
    PhaseHaptics(state.phase)

    // Bu tur: son kullanıcı mesajından sonrası
    val lastUser = state.entries.indexOfLast { it is UserEntry }
    val turn = if (lastUser >= 0) state.entries.subList(lastUser, state.entries.size) else emptyList()
    val question = (turn.firstOrNull() as? UserEntry)?.text
    val answer = turn.filterIsInstance<AssistantEntry>().lastOrNull()
    val approval = turn.filterIsInstance<ApprovalEntry>().lastOrNull { it.decision == Decision.Pending }
    val note = turn.filterIsInstance<NoteEntry>().lastOrNull()

    var typing by remember { mutableStateOf(false) }

    Box(
        Modifier
            .fillMaxSize()
            .clickable(remember { MutableInteractionSource() }, indication = null, onClick = onDismiss),
        contentAlignment = Alignment.BottomCenter,
    ) {
        Column(
            Modifier
                .fillMaxWidth()
                .clickable(remember { MutableInteractionSource() }, indication = null) {} // panele dokunmak kapatmasın
                .background(Palette.Surface, RoundedCornerShape(topStart = 30.dp, topEnd = 30.dp))
                .navigationBarsPadding()
                .imePadding()
                .padding(horizontal = 22.dp)
                .padding(top = 10.dp, bottom = 14.dp)
                .animateContentSize(),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Box(Modifier.align(Alignment.CenterHorizontally).size(width = 36.dp, height = 4.dp).background(Palette.Line, RoundedCornerShape(50)))

            Row(verticalAlignment = Alignment.CenterVertically) {
                Orb(state.phase, level, Modifier.size(72.dp))
                Spacer(Modifier.width(14.dp))
                Column(Modifier.weight(1f)) {
                    Text(
                        when {
                            state.link == com.mira.assistant.core.Link.Searching -> "Bilgisayarı arıyorum…"
                            state.link == com.mira.assistant.core.Link.Offline && state.phase == Phase.Idle -> "Bilgisayara ulaşılamıyor"
                            else -> phaseLabel(state.phase)
                        },
                        style = MaterialTheme.typography.labelLarge,
                        color = Palette.Accent,
                    )
                    val spoken = if (state.phase == Phase.Listening) state.heard.ifBlank { "Seni dinliyorum…" } else question ?: "Nasıl yardımcı olabilirim?"
                    AnimatedContent(spoken, transitionSpec = { fadeIn() togetherWith fadeOut() }, label = "q") { q ->
                        Text(q, style = MaterialTheme.typography.headlineSmall, maxLines = 3)
                    }
                }
            }

            if (answer != null || note != null || state.problem != null) {
                Column(
                    Modifier.fillMaxWidth().heightIn(max = 340.dp).verticalScroll(rememberScrollState(), reverseScrolling = true),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    answer?.let {
                        if (it.tools.isNotEmpty()) ToolChips(it.tools)
                        if (it.text.isNotEmpty()) RichText(it.text, caret = it.streaming) else if (it.streaming) TypingDots()
                    }
                    note?.let { NoteLine(it) }
                    state.problem?.let { Text(it, color = Palette.Warn, style = MaterialTheme.typography.bodyMedium) }
                }
            }

            approval?.let { ApprovalCard(it, onApprove) }

            if (typing) {
                val focus = remember { FocusRequester() }
                var text by remember { mutableStateOf("") }
                LaunchedEffect(Unit) { focus.requestFocus() }
                Box(
                    Modifier.fillMaxWidth().background(Palette.Bg, RoundedCornerShape(22.dp)).padding(horizontal = 16.dp, vertical = 13.dp)
                ) {
                    if (text.isEmpty()) Text("Yaz ve gönder…", color = Palette.Muted, style = MaterialTheme.typography.bodyLarge)
                    BasicTextField(
                        text, { text = it },
                        textStyle = MaterialTheme.typography.bodyLarge.copy(color = Palette.Text),
                        cursorBrush = SolidColor(Palette.Accent),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = {
                            session.submit(text)
                            text = ""
                            typing = false
                        }),
                        modifier = Modifier.fillMaxWidth().focusRequester(focus),
                    )
                }
            }

            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconButton(onClick = {
                    session.stopListening()
                    typing = !typing
                }) { Icon(Icons.Rounded.Keyboard, "Yaz", tint = Palette.Muted) }
                MicButton(state.phase == Phase.Listening, level, onClick = {
                    typing = false
                    session.toggleListening()
                }, size = 64.dp)
                IconButton(onClick = onExpand) { Icon(Icons.Rounded.OpenInFull, "Uygulamada aç", tint = Palette.Muted) }
            }
            Spacer(Modifier.height(2.dp))
        }
    }
}
