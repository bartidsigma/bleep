package com.bartidsigma.bleep

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ComponentName
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioManager
import android.media.MediaMetadata
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import android.service.notification.NotificationListenerService
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient

/**
 * Empty on purpose. Android only lets an app see other apps' media sessions if it has an enabled
 * notification listener. We never read any notification.
 */
class SpotifyListener : NotificationListenerService()

private data class Now(val title: String, val artist: String, val album: String, val durationSec: Int)

/** Foreground service, so the censoring keeps running with the screen off. */
class CensorService : Service() {
    companion object {
        val running = MutableStateFlow(false)
        val status = MutableStateFlow("Wyłączone")
        const val STOP = "stop"
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var loop: Job? = null
    private val clock = PlaybackClock { SystemClock.elapsedRealtime() }
    private lateinit var prefs: Prefs
    private lateinit var censor: Censor

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        prefs = Prefs(this)
        censor = Censor(this, prefs)
        Censor.restore(getSystemService(AudioManager::class.java), prefs) // leftover from a crash
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        foreground()
        running.value = true
        if (loop == null) loop = scope.launch {
            try {
                run()
            } catch (e: kotlinx.coroutines.CancellationException) {
                throw e
            } catch (e: Exception) {
                status.value = "Błąd: ${e.message}"
                stopSelf()
            } finally {
                censor.stop() // whatever happened, the volume comes back
            }
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        scope.cancel()
        censor.stop()
        censor.release()
        running.value = false
        super.onDestroy()
    }

    private fun foreground() {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel("censor", "Cenzura na żywo", NotificationManager.IMPORTANCE_LOW))
        val stop = PendingIntent.getService(
            this, 0, Intent(this, CensorService::class.java).setAction(STOP), PendingIntent.FLAG_IMMUTABLE
        )
        val n = Notification.Builder(this, "censor")
            .setSmallIcon(R.drawable.ic_fg_0)
            .setContentTitle("Bleep: cenzura na żywo")
            .addAction(Notification.Action.Builder(null, "Wyłącz", stop).build())
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= 29) startForeground(1, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
        else startForeground(1, n)
    }

    private fun matcher(): Profanity.Matcher {
        val words = ArrayList(Profanity.strong)
        if (prefs.includeMild) words.addAll(Profanity.mild)
        words.addAll(prefs.customWords.lines())
        return Profanity.Matcher(words)
    }

    private suspend fun run() {
        val http = OkHttpClient()
        val lrc = LrcLib(http)
        val spotify = SpotifyApi(http, prefs)
        var song: Now? = null
        var lyrics: String? = null
        var spans = emptyList<Span>()
        var planKey = ""
        var load: Job? = null
        var api: Job? = null
        var apiNow: Now? = null
        var apiNote = ""
        var tick = 0
        var session: Now? = null

        while (scope.isActive) {
            val local = NotificationManagerCompat.getEnabledListenerPackages(this).contains(packageName)
            if (local) {
                // Cheap local read every 100 ms: pause, seek and track change show up almost at once.
                if (tick % 5 == 0) session = readSession()
            } else if (api?.isActive != true) {
                // Fallback: progress_ms from the Web API, every 4 s; the clock interpolates in between.
                api = scope.launch {
                    try {
                        val before = SystemClock.elapsedRealtime()
                        val p = spotify.playback()
                        val after = SystemClock.elapsedRealtime()
                        if (p == null || p.device != "Smartphone") {
                            apiNow = null
                            apiNote = "Spotify nie gra na tym telefonie."
                        } else {
                            apiNow = Now(p.track.title, p.track.artist, p.track.album, p.track.durationSec)
                            clock.sync(p.progressMs, p.playing, (before + after) / 2)
                        }
                    } catch (e: SpotifyException) {
                        apiNote = e.message ?: "Błąd Spotify"
                    } catch (e: java.io.IOException) {
                        apiNote = "Brak sieci."
                    }
                    delay(4000)
                }
            }
            val current = if (local) session else apiNow

            if (current != song) {
                censor.stop()
                song = current
                lyrics = null
                planKey = ""
                load?.cancel()
                if (current != null) load = scope.launch {
                    status.value = "Szukam tekstu: ${current.title}"
                    val found = lrc.synced(current.title, current.artist, current.durationSec)
                    lyrics = found
                    status.value = if (found == null) {
                        "${current.title}: brak zsynchronizowanego tekstu - nic nie wyciszam."
                    } else "Pilnuję: ${current.title}"
                }
            }
            if (current == null) status.value = if (local) "Czekam na Spotify..." else apiNote

            // settings may change while we run: recompute the spans only when they do
            val text = lyrics
            val key = "${text?.hashCode()}|${prefs.margin}|${prefs.wholeLine}|${prefs.includeMild}|${prefs.customWords}"
            if (key != planKey) {
                planKey = key
                spans = if (text == null) emptyList()
                else CensorPlanner.plan(text, matcher(), prefs.margin.toLong(), prefs.wholeLine)
            }

            // positive offset = censor later (Bluetooth plays the sound after Spotify reports it)
            val hit = current != null && clock.playing && CensorPlanner.censored(spans, clock.position() - prefs.offset)
            if (hit) censor.start(Effect.entries[prefs.effect]) else if (censor.active) censor.stop()
            tick++
            delay(20)
        }
    }

    private fun readSession(): Now? {
        val controller = getSystemService(MediaSessionManager::class.java)
            .getActiveSessions(ComponentName(this, SpotifyListener::class.java))
            .firstOrNull { it.packageName == "com.spotify.music" } ?: return null
        val state = controller.playbackState ?: return null
        val meta = controller.metadata ?: return null
        clock.sync(state.position, state.state == PlaybackState.STATE_PLAYING, state.lastPositionUpdateTime, state.playbackSpeed)
        return Now(
            meta.getString(MediaMetadata.METADATA_KEY_TITLE) ?: return null,
            meta.getString(MediaMetadata.METADATA_KEY_ARTIST) ?: "",
            meta.getString(MediaMetadata.METADATA_KEY_ALBUM) ?: "",
            (meta.getLong(MediaMetadata.METADATA_KEY_DURATION) / 1000).toInt()
        )
    }
}
