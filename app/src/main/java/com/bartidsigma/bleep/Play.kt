package com.bartidsigma.bleep

import android.content.ActivityNotFoundException
import android.content.ComponentName
import android.content.Context
import android.media.session.MediaController
import android.media.session.MediaSessionManager
import android.media.session.PlaybackState
import android.media.MediaMetadata
import android.net.Uri
import android.os.Bundle
import android.widget.Toast
import androidx.core.app.NotificationManagerCompat
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient

private val scope = MainScope()   // not tied to a list row, which may scroll away while we wait
private var job: Job? = null
private val spotifyId = Regex("[A-Za-z0-9]{22}")

/**
 * Plays a song WITHOUT leaving Bleep. Two ways of remote-controlling Spotify:
 * 1) Web API (exact song; needs Premium and a login made with 1.4.5+),
 * 2) Spotify's media session, the same channel car stereos use (needs only notification access).
 * Just opening Spotify with a search would not start anything, so that is never used to "play".
 */
fun playSong(context: Context, track: Track) {
    val app = context.applicationContext
    fun toast(text: String) = Toast.makeText(app, text, Toast.LENGTH_LONG).show()
    job?.cancel()
    job = scope.launch {
        try {
            val prefs = Prefs(app)
            if (prefs.loggedIn && SpotifyApi(OkHttpClient(), prefs).play(track)) return@launch
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            // no network, no Premium, old login: try the media session instead
        }
        if (!NotificationManagerCompat.getEnabledListenerPackages(app).contains(app.packageName)) {
            toast("Włącz dostęp do powiadomień dla Bleep (zakładka Teraz) albo zaloguj się ponownie do Spotify.")
            return@launch
        }
        val spotify = session(app)
        if (spotify == null) {
            toast("Uruchamiam Spotify. Wróć do Bleep i kliknij piosenkę jeszcze raz.")
            try {
                app.packageManager.getLaunchIntentForPackage("com.spotify.music")
                    ?.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
                    ?.let { app.startActivity(it) }
            } catch (e: ActivityNotFoundException) {
                toast("Nie znalazłem aplikacji Spotify.")
            }
            return@launch
        }
        if (spotifyId.matches(track.id)) {
            spotify.transportControls.playFromUri(Uri.parse("spotify:track:${track.id}"), Bundle())
        } else {
            spotify.transportControls.playFromSearch("${track.title} ${track.artist}", Bundle())
        }
        if (!started(spotify, track.title)) toast("Spotify nie uruchomił utworu. Zaloguj się ponownie w Ustawieniach.")
    }
}

private fun session(context: Context): MediaController? =
    context.getSystemService(MediaSessionManager::class.java)
        .getActiveSessions(ComponentName(context, SpotifyListener::class.java))
        .firstOrNull { it.packageName == "com.spotify.music" }

/** Waits up to 4 s to see the requested title actually playing. */
private suspend fun started(c: MediaController, title: String): Boolean {
    val wanted = Profanity.fold(title.substringBefore(" (").substringBefore(" - ").trim())
    repeat(16) {
        delay(250)
        val now = Profanity.fold(c.metadata?.getString(MediaMetadata.METADATA_KEY_TITLE) ?: "")
        if (now.contains(wanted) && c.playbackState?.state == PlaybackState.STATE_PLAYING) return true
    }
    return false
}
