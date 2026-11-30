package com.mira.assistant.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.File

class UpdaterTest {
    private val sha = "a".repeat(64)

    private fun info(code: Int, pkg: String = "com.mira.assistant", hash: String = sha) = JSONObject()
        .put("available", true).put("version_code", code).put("version_name", "1.8")
        .put("package", pkg).put("size", 1234).put("sha256", hash).put("built_at", "2026-11-29T14:05")

    @Test
    fun offersOnlyANewerBuildOfThisApp() {
        assertNotNull(Updater.parse(info(20), 10, "com.mira.assistant"))
        assertNull(Updater.parse(info(10), 10, "com.mira.assistant"))
        assertNull(Updater.parse(info(5), 10, "com.mira.assistant"))
        assertNull(Updater.parse(info(20, pkg = "com.baska.uygulama"), 10, "com.mira.assistant"))
        assertNull(Updater.parse(info(20, hash = "kisa"), 10, "com.mira.assistant"))
        assertNull(Updater.parse(JSONObject().put("available", false), 10, "com.mira.assistant"))
    }

    @Test
    fun readsTheUpdateFields() {
        val update = Updater.parse(info(42), 10, "com.mira.assistant")!!
        assertEquals(42, update.versionCode)
        assertEquals(1234L, update.size)
        assertEquals("29.11 14:05", Updater.shortTime(update.builtAt))
        assertEquals("", Updater.shortTime("bozuk"))
    }

    @Test
    fun hashesFiles() {
        val f = File.createTempFile("mira", ".apk").apply { writeText("abc"); deleteOnExit() }
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", Updater.sha256(f))
    }
}
