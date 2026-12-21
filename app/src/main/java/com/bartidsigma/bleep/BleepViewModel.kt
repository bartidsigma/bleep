package com.bartidsigma.bleep

import android.app.Application
import android.net.Uri
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import okhttp3.OkHttpClient
import java.util.concurrent.TimeUnit

/**
 * All app state lives here (not in the composables) so it survives screen rotation and tab switches.
 * State is held in Compose "mutableStateOf" values: when one changes, the UI that reads it redraws.
 */
class BleepViewModel(app: Application) : AndroidViewModel(app) {

    companion object {
        const val LIKED_ID = "liked"
        const val MAX_TRACKS = 300
    }

    val prefs = Prefs(app)

    private val http = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .build()
    private val lrc = LrcLib(http)
    private val spotify = SpotifyApi(http, prefs)

    // ----- settings -----
    var clientId by mutableStateOf(prefs.clientId)
        private set
    var includeMild by mutableStateOf(prefs.includeMild)
        private set
    var censor by mutableStateOf(prefs.censor)
        private set
    var customWords by mutableStateOf(prefs.customWords)
        private set
    var loggedIn by mutableStateOf(prefs.loggedIn)
        private set
    var authMessage by mutableStateOf<String?>(null)
        private set

    fun updateClientId(v: String) { clientId = v; prefs.clientId = v.trim() }
    fun updateIncludeMild(v: Boolean) { includeMild = v; prefs.includeMild = v }
    fun updateCensor(v: Boolean) { censor = v; prefs.censor = v }
    fun updateCustomWords(v: String) { customWords = v; prefs.customWords = v }

    private fun matcher(): Profanity.Matcher {
        val entries = ArrayList<String>(Profanity.strong)
        if (includeMild) entries.addAll(Profanity.mild)
        entries.addAll(customWords.lines())
        return Profanity.Matcher(entries)
    }

    // ----- login -----
    fun loginUrl(): String? {
        val u = spotify.loginUrl()
        if (u == null) authMessage = "Najpierw wpisz Client ID."
        return u
    }

    fun onAuthCallback(uri: Uri) {
        viewModelScope.launch {
            val err = spotify.handleCallback(uri)
            if (err == null) {
                loggedIn = true
                authMessage = "Zalogowano do Spotify."
                loadPlaylists(force = true)
            } else {
                authMessage = err
            }
        }
    }

    fun logout() {
        prefs.clearTokens()
        loggedIn = false
        now = null
        playlists = emptyList()
        authMessage = "Wylogowano."
    }

    private fun sessionDied() {
        prefs.clearTokens()
        loggedIn = false
    }

    // ----- analysis (shared by every screen) -----
    private suspend fun analyze(track: Track): Report {
        val m = matcher()
        return when (val r = lrc.fetch(track.title, track.artist, track.album, track.durationSec)) {
            is LyricsResult.Found -> {
                val s = Profanity.scan(r.text, m)
                Report(track, if (s.total > 0) Verdict.PROFANE else Verdict.CLEAN, s.total, s.words, s.lines)
            }
            is LyricsResult.Instrumental -> Report(track, Verdict.INSTRUMENTAL)
            is LyricsResult.NotFound -> Report(track, Verdict.NO_LYRICS)
            is LyricsResult.Failure -> Report(track, Verdict.ERROR, note = r.message)
        }
    }

    // ----- "now playing" -----
    var now by mutableStateOf<Report?>(null)
        private set
    var nowStatus by mutableStateOf("")
        private set
    private var pollJob: Job? = null

    fun setNowActive(active: Boolean) {
        pollJob?.cancel()
        pollJob = null
        if (!active || !loggedIn) return
        pollJob = viewModelScope.launch {
            while (isActive) {
                refreshNow()
                delay(7000)
            }
        }
    }

    fun rescanNow() { now = null }

    private suspend fun refreshNow() {
        try {
            val t = spotify.currentlyPlaying()
            if (t == null) {
                nowStatus = "Na Spotify nic teraz nie gra."
                return
            }
            nowStatus = ""
            val cur = now
            if (cur != null && cur.track.id == t.id && cur.verdict != Verdict.PENDING) return
            now = Report(t)
            now = analyze(t)
        } catch (e: CancellationException) {
            throw e
        } catch (e: SpotifyException) {
            nowStatus = e.message ?: "Błąd Spotify"
            if (e.code == 401) sessionDied()
        } catch (e: Exception) {
            nowStatus = "Błąd sieci - próbuję ponownie."
        }
    }

    // ----- playlists + scanning -----
    var playlists by mutableStateOf<List<PlaylistInfo>>(emptyList())
        private set
    var playlistsLoading by mutableStateOf(false)
        private set
    var playlistsError by mutableStateOf<String?>(null)
        private set

    fun loadPlaylists(force: Boolean = false) {
        if (!loggedIn || playlistsLoading) return
        if (!force && playlists.isNotEmpty()) return
        playlistsLoading = true
        playlistsError = null
        viewModelScope.launch {
            try {
                val liked = PlaylistInfo(LIKED_ID, "Polubione utwory", 0, null)
                playlists = listOf(liked) + spotify.playlists()
            } catch (e: CancellationException) {
                throw e
            } catch (e: SpotifyException) {
                playlistsError = e.message
                if (e.code == 401) sessionDied()
            } catch (e: Exception) {
                playlistsError = "Błąd sieci przy pobieraniu playlist."
            } finally {
                playlistsLoading = false
            }
        }
    }

    var scanTitle by mutableStateOf<String?>(null)
        private set
    var scanReports by mutableStateOf<List<Report>>(emptyList())
        private set
    var scanning by mutableStateOf(false)
        private set
    var scanDone by mutableStateOf(0)
        private set
    var scanError by mutableStateOf<String?>(null)
        private set
    var scanTruncated by mutableStateOf(false)
        private set
    private var scanJob: Job? = null

    fun openPlaylist(p: PlaylistInfo) {
        scanJob?.cancel()
        scanTitle = p.name
        scanReports = emptyList()
        scanDone = 0
        scanError = null
        scanTruncated = false
        scanning = true
        scanJob = viewModelScope.launch {
            try {
                val tracks = if (p.id == LIKED_ID) spotify.savedTracks(MAX_TRACKS) else spotify.playlistTracks(p.id, MAX_TRACKS)
                scanTruncated = tracks.size >= MAX_TRACKS
                scanReports = tracks.map { Report(it) }
                // 4 lyrics downloads at a time: fast enough, and polite to a free community service.
                val gate = Semaphore(4)
                coroutineScope {
                    tracks.forEachIndexed { i, t ->
                        launch {
                            gate.withPermit {
                                val r = analyze(t)
                                val copy = scanReports.toMutableList()
                                if (i < copy.size) {
                                    copy[i] = r
                                    scanReports = copy
                                }
                                scanDone += 1
                            }
                        }
                    }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: SpotifyException) {
                scanError = e.message
                if (e.code == 401) sessionDied()
            } catch (e: Exception) {
                scanError = "Błąd sieci podczas skanowania."
            } finally {
                scanning = false
            }
        }
    }

    fun closeScan() {
        scanJob?.cancel()
        scanTitle = null
        scanReports = emptyList()
        scanning = false
    }

    // ----- manual search -----
    var manual by mutableStateOf<Report?>(null)
        private set
    private var manualJob: Job? = null

    fun manualSearch(artist: String, title: String) {
        if (title.isBlank()) return
        manualJob?.cancel()
        val t = Track("manual", title.trim(), artist.trim(), "", 0, false, null)
        manual = Report(t)
        manualJob = viewModelScope.launch { manual = analyze(t) }
    }
}
