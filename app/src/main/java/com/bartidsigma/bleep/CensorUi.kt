package com.bartidsigma.bleep

import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.FilterChip
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.content.ContextCompat
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun CensorCard(prefs: Prefs) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val running by CensorService.running.collectAsState()
    val status by CensorService.status.collectAsState()
    var effect by remember { mutableStateOf(prefs.effect) }
    var offset by remember { mutableStateOf(prefs.offset.toFloat()) }
    var margin by remember { mutableStateOf(prefs.margin.toFloat()) }
    var whole by remember { mutableStateOf(prefs.wholeLine) }
    // the service starts whether or not the notification is allowed; asking just makes it visible
    fun start() = ContextCompat.startForegroundService(ctx, Intent(ctx, CensorService::class.java))
    val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { start() }

    InfoCard("Cenzura na żywo") {
        OutlinedButton(onClick = { ctx.startActivity(Intent(ctx, LocalActivity::class.java)) }) {
            Text("Lokalnie • Podkład AI")
        }
        Row {
            Switch(checked = running, onCheckedChange = { on ->
                if (!on) ctx.stopService(Intent(ctx, CensorService::class.java))
                else if (Build.VERSION.SDK_INT >= 33) ask.launch(android.Manifest.permission.POST_NOTIFICATIONS)
                else start()
            })
        }
        Text(if (running) status else "Wyłączone", color = CLime, fontSize = 13.sp)
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Effect.entries.forEach { e ->
                FilterChip(selected = effect == e.ordinal, onClick = { effect = e.ordinal; prefs.effect = e.ordinal }, label = { Text(e.label) })
            }
        }
        Text("Opóźnienie: ${offset.toInt()} ms (w prawo = później)", color = CMuted, fontSize = 12.sp)
        Slider(offset, { offset = it; prefs.offset = it.toInt() }, valueRange = -1500f..1500f)
        Text("Margines: ${margin.toInt()} ms", color = CMuted, fontSize = 12.sp)
        Slider(margin, { margin = it; prefs.margin = it.toInt() }, valueRange = 0f..1000f)
        Row {
            Text("Wycisz całą linię (pewniejsze)  ", color = CText, fontSize = 13.sp)
            Switch(checked = whole, onCheckedChange = { whole = it; prefs.wholeLine = it })
        }
        OutlinedButton(enabled = !running, onClick = {
            scope.launch {
                val c = Censor(ctx, prefs)
                try {
                    c.start(Effect.entries[effect]); delay(1500)
                } finally {
                    c.stop(); c.release()
                }
            }
        }) { Text("Test dźwięku (włącz muzykę)") }
        Spacer(Modifier.height(8.dp))
        OutlinedButton(onClick = { ctx.startActivity(Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)) }) {
            Text("Dostęp do powiadomień (dokładne czasy)")
        }
        // Android 13+ greys that switch out for sideloaded apps until this is allowed in App info
        OutlinedButton(onClick = {
            ctx.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${ctx.packageName}")))
        }) { Text("Info o aplikacji (ustawienia z ograniczeniami, bateria)") }
    }
}
