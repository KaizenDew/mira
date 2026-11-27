package com.mira.assistant

import android.app.Application
import android.content.Context
import com.mira.assistant.core.MiraSession
import com.mira.assistant.core.Prefs

class MiraApp : Application() {
    lateinit var session: MiraSession
        private set

    override fun onCreate() {
        super.onCreate()
        session = MiraSession(this, Prefs(this))
        WakeService.createChannels(this)
    }
}

val Context.mira: MiraSession get() = (applicationContext as MiraApp).session
