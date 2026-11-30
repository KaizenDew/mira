package com.mira.assistant.core

enum class Phase { Idle, Listening, Thinking, Working, Speaking }

enum class Link { Unpaired, Offline, Connecting, Searching, Online }

enum class ToolState { Running, Ok, Failed }

data class ToolRun(val id: String, val name: String, val state: ToolState, val detail: String = "")

enum class Decision { Pending, Approved, Rejected, Expired }

enum class Tone { Info, Reminder, Error, Device }

sealed interface Entry {
    val key: Long
}

data class UserEntry(
    override val key: Long,
    val text: String,
    val images: List<android.graphics.Bitmap> = emptyList(), // eklenen görsellerin küçük önizlemeleri
) : Entry

data class AssistantEntry(
    override val key: Long,
    val text: String = "",
    val tools: List<ToolRun> = emptyList(),
    val streaming: Boolean = true,
    val needBreak: Boolean = false,
) : Entry

data class ApprovalEntry(
    override val key: Long,
    val callId: String,
    val tool: String,
    val arguments: String,
    val decision: Decision = Decision.Pending,
) : Entry

data class NoteEntry(override val key: Long, val text: String, val tone: Tone) : Entry

data class Voice(val id: String, val label: String)

data class MiraState(
    val link: Link,
    val phase: Phase = Phase.Idle,
    val entries: List<Entry> = emptyList(),
    val heard: String = "",
    val micLevel: Float = 0f,
    val assistantName: String = "Mira",
    val voices: List<Voice> = emptyList(),
    val problem: String? = null,
    /** Gemini Live canlı sohbeti açık ("Hey Mira"dan sonra adını söylemeden konuşulur). */
    val live: Boolean = false,
    /** Bilgisayarda Gemini Live kullanılabilir mi (anahtar var, kota dolmadı). */
    val liveAvailable: Boolean = false,
    /** Bilgisayarda bu telefondakinden yeni bir uygulama sürümü varsa. */
    val update: UpdateState = UpdateState.None,
)
