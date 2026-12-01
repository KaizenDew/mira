package com.mira.assistant.voice

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** İkinci aşama kuralı: bilgisayardaki mira/desktop_voice.py mira_like ile aynı sonucu vermeli. */
class WakeWordTest {
    @Test
    fun realWakeWordsPassSecondStage() {
        for (heard in listOf("hey mira", "hey mirror", "hey myra", "and hey meta", "you're a mirror and")) {
            assertTrue(heard, WakeWord.miraLike(heard))
        }
    }

    @Test
    fun soundAlikesFromVideoAndChatAreRejected() {
        // Ölçümde yanlış uyandıran sesler ("hey Mila", "Hey Melis", "hey bir dakika") serbest çözümde bunlar oldu
        for (heard in listOf("said hey mila have you", "hey meet us miss it", "hey medicine that", "maybe mia at the", "")) {
            assertFalse(heard, WakeWord.miraLike(heard))
        }
        // Kalabalıkta geçen gündelik Türkçe kelimeler de uyandırmamalı
        for (heard in listOf("hey kira", "on lira", "hey nida")) {
            assertFalse(heard, WakeWord.miraLike(heard))
        }
    }
}
