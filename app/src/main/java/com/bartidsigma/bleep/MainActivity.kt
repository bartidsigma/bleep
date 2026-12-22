package com.bartidsigma.bleep

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels

class MainActivity : ComponentActivity() {

    private val vm: BleepViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Dark bars with light icons regardless of the phone's light/dark setting (our UI is always dark).
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT),
            navigationBarStyle = SystemBarStyle.dark(android.graphics.Color.TRANSPARENT)
        )
        // if the process was killed while muted, give the volume back now
        if (!CensorService.running.value) {
            Censor.restore(getSystemService(android.media.AudioManager::class.java), Prefs(this))
        }
        handleIntent(intent)
        setContent {
            BleepTheme {
                BleepApp(vm)
            }
        }
    }

    // launchMode="singleTask": when Spotify's login page redirects to bleep://callback,
    // Android re-uses this running activity and delivers the redirect here.
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIntent(intent)
    }

    private fun handleIntent(i: Intent?) {
        val data = i?.data ?: return
        if (data.scheme == "bleep") {
            i.data = null // consume it, so a screen rotation doesn't try to use the one-time code twice
            vm.onAuthCallback(data)
        }
    }
}
