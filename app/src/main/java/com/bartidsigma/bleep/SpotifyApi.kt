package com.bartidsigma.bleep

import android.net.Uri
import android.util.Base64
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.security.MessageDigest
import java.security.SecureRandom

class SpotifyException(val code: Int, message: String) : Exception(message)

/**
 * Minimal Spotify Web API client.
 *
 * Login uses OAuth "Authorization Code with PKCE": the app never needs (or stores) a client secret.
 * That is the flow Spotify recommends for apps that ship on a phone, because a secret inside an APK
 * can always be extracted.
 */
class SpotifyApi(private val http: OkHttpClient, private val prefs: Prefs) {

    companion object {
        const val REDIRECT = "bleep://callback"
        const val SCOPES = "user-read-currently-playing user-read-playback-state " +
            "playlist-read-private playlist-read-collaborative user-library-read user-modify-playback-state"
        private const val TOKEN_URL = "https://accounts.spotify.com/api/token"
        private const val API = "https://api.spotify.com/v1"
        private const val CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    }

    private val tokenMutex = Mutex()

    // ---------- login ----------

    private fun randomString(len: Int): String {
        val r = SecureRandom()
        val sb = StringBuilder(len)
        repeat(len) { sb.append(CHARS[r.nextInt(CHARS.length)]) }
        return sb.toString()
    }

    private fun challengeOf(verifier: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII))
        return Base64.encodeToString(digest, Base64.URL_SAFE or Base64.NO_PADDING or Base64.NO_WRAP)
    }

    /** Returns the URL to open in the browser, or null when no Client ID is set yet. */
    fun loginUrl(): String? {
        val cid = prefs.clientId.trim()
        if (cid.isEmpty()) return null
        val verifier = randomString(64)
        val state = randomString(16)
        prefs.verifier = verifier
        prefs.state = state
        return Uri.parse("https://accounts.spotify.com/authorize").buildUpon()
            .appendQueryParameter("client_id", cid)
            .appendQueryParameter("response_type", "code")
            .appendQueryParameter("redirect_uri", REDIRECT)
            .appendQueryParameter("code_challenge_method", "S256")
            .appendQueryParameter("code_challenge", challengeOf(verifier))
            .appendQueryParameter("state", state)
            .appendQueryParameter("scope", SCOPES)
            .build()
            .toString()
    }

    /** Called when the browser sends us back to bleep://callback. Returns an error message, or null on success. */
    suspend fun handleCallback(uri: Uri): String? {
        val error = uri.getQueryParameter("error")
        if (error != null) return "Spotify odrzucił logowanie: $error"
        val code = uri.getQueryParameter("code") ?: return "Brak kodu autoryzacji w odpowiedzi Spotify"
        if (uri.getQueryParameter("state") != prefs.state) return "Niezgodny parametr state - spróbuj zalogować się ponownie"
        val form = FormBody.Builder()
            .add("grant_type", "authorization_code")
            .add("code", code)
            .add("redirect_uri", REDIRECT)
            .add("client_id", prefs.clientId.trim())
            .add("code_verifier", prefs.verifier)
            .build()
        return withContext(Dispatchers.IO) {
            try {
                http.newCall(Request.Builder().url(TOKEN_URL).post(form).build()).execute().use { r ->
                    val body = r.body?.string() ?: ""
                    if (r.isSuccessful) {
                        saveTokens(JSONObject(body), "")
                        null
                    } else {
                        "Nie udało się pobrać tokenu (${r.code}): " + errorText(body)
                    }
                }
            } catch (e: IOException) {
                "Brak połączenia ze Spotify"
            }
        }
    }

    private fun errorText(body: String): String =
        try {
            val o = JSONObject(body)
            o.str("error_description") ?: o.str("error") ?: body.take(120)
        } catch (e: Exception) {
            body.take(120)
        }

    private fun saveTokens(o: JSONObject, oldRefresh: String) {
        prefs.accessToken = o.getString("access_token")
        prefs.expiresAt = System.currentTimeMillis() + o.optLong("expires_in", 3600L) * 1000L
        prefs.refreshToken = o.str("refresh_token") ?: oldRefresh
    }

    /** Returns a valid access token, refreshing it if needed. Null means "not logged in / session dead". */
    suspend fun ensureToken(): String? = tokenMutex.withLock {
        withContext(Dispatchers.IO) {
            val tok = prefs.accessToken
            if (tok.isNotEmpty() && System.currentTimeMillis() < prefs.expiresAt - 60_000L) {
                return@withContext tok
            }
            val refresh = prefs.refreshToken
            val cid = prefs.clientId.trim()
            if (refresh.isEmpty() || cid.isEmpty()) return@withContext null
            val form = FormBody.Builder()
                .add("grant_type", "refresh_token")
                .add("refresh_token", refresh)
                .add("client_id", cid)
                .build()
            try {
                http.newCall(Request.Builder().url(TOKEN_URL).post(form).build()).execute().use { r ->
                    val body = r.body?.string() ?: ""
                    if (r.isSuccessful) {
                        saveTokens(JSONObject(body), refresh)
                        prefs.accessToken
                    } else {
                        if (r.code == 400 || r.code == 401) prefs.clearTokens()
                        null
                    }
                }
            } catch (e: IOException) {
                null
            }
        }
    }

    // ---------- HTTP ----------

    private suspend fun get(url: String): Pair<Int, String> {
        val token = ensureToken() ?: throw SpotifyException(401, "Sesja Spotify wygasła - zaloguj się ponownie w Ustawieniach.")
        return withContext(Dispatchers.IO) {
            var last: Pair<Int, String> = 0 to ""
            for (attempt in 0..3) {
                val req = Request.Builder().url(url).header("Authorization", "Bearer $token").build()
                val res = http.newCall(req).execute().use { r ->
                    Triple(r.code, r.body?.string() ?: "", r.header("Retry-After"))
                }
                last = res.first to res.second
                if (res.first != 429) break
                // Rate limited: wait as long as Spotify asks (capped), then retry.
                delay((res.third?.toLongOrNull() ?: 2L).coerceAtMost(10L) * 1000L)
            }
            last
        }
    }

    private fun ensureOk(code: Int, body: String) {
        if (code in 200..299) return
        val apiMsg = try {
            JSONObject(body).optJSONObject("error")?.str("message")
        } catch (e: Exception) {
            null
        }
        val text = when (code) {
            401 -> "Sesja Spotify wygasła - zaloguj się ponownie w Ustawieniach."
            403 -> "Spotify odmówił dostępu (403). Konto właściciela aplikacji musi mieć Premium, a Twoje konto " +
                "musi być dodane w User Management w Dashboardzie. " + (apiMsg ?: "")
            429 -> "Spotify: za dużo zapytań, spróbuj za chwilę."
            else -> "Spotify: błąd $code " + (apiMsg ?: "")
        }
        throw SpotifyException(code, text.trim())
    }

    // ---------- data ----------

    private fun imageUrl(arr: JSONArray?): String? {
        if (arr == null || arr.length() == 0) return null
        // index 1 is usually the ~300px version: sharp enough for a thumbnail, light on data
        return arr.optJSONObject(minOf(1, arr.length() - 1))?.str("url")
    }

    private fun parseTrack(item: JSONObject): Track? {
        val id = item.str("id") ?: item.str("uri") ?: return null
        val title = item.str("name") ?: return null
        val artists = item.optJSONArray("artists")
        val names = ArrayList<String>()
        if (artists != null) {
            for (i in 0 until artists.length()) {
                artists.optJSONObject(i)?.str("name")?.let { names.add(it) }
            }
        }
        val album = item.optJSONObject("album")
        return Track(
            id = id,
            title = title,
            artist = names.joinToString(", "),
            album = album?.str("name") ?: "",
            durationSec = item.optInt("duration_ms", 0) / 1000,
            explicit = item.optBoolean("explicit", false),
            imageUrl = imageUrl(album?.optJSONArray("images"))
        )
    }

    /** Starts the song on this phone's Spotify. False if Spotify refuses or the song isn't found. */
    suspend fun play(track: Track, queue: Boolean = false): Boolean {
        var id = track.id.takeIf { it.length == 22 && it.all(Char::isLetterOrDigit) }
        if (id == null) { // a Deezer search result: find the same song on Spotify
            val (code, body) = get("$API/search?type=track&limit=1&q=" + Uri.encode("${track.title} ${track.artist}"))
            if (code != 200) return false
            id = JSONObject(body).optJSONObject("tracks")?.optJSONArray("items")?.optJSONObject(0)?.str("id") ?: return false
        }
        if (queue) return command("queue?uri=" + Uri.encode("spotify:track:$id"), true)
        val (code, body) = get("$API/me/player/devices")
        if (code != 200) return false
        val devices = JSONObject(body).optJSONArray("devices") ?: return false
        val phones = (0 until devices.length()).mapNotNull { devices.optJSONObject(it) }.filter { it.str("type") == "Smartphone" }
        val device = (phones.firstOrNull { it.optBoolean("is_active") } ?: phones.firstOrNull())?.str("id") ?: return false
        val token = ensureToken() ?: return false
        val json = JSONObject().put("uris", JSONArray().put("spotify:track:$id")).toString()
        return withContext(Dispatchers.IO) {
            val request = Request.Builder().url("$API/me/player/play?device_id=$device")
                .header("Authorization", "Bearer $token")
                .put(json.toRequestBody("application/json".toMediaType()))
                .build()
            http.newCall(request).execute().use { it.isSuccessful }
        }
    }

    suspend fun command(path: String, post: Boolean = false): Boolean {
        val token = ensureToken() ?: return false
        return withContext(Dispatchers.IO) {
            val request = Request.Builder().url("$API/me/player/$path")
                .header("Authorization", "Bearer $token")
                .method(if (post) "POST" else "PUT", ByteArray(0).toRequestBody(null))
                .build()
            http.newCall(request).execute().use { it.isSuccessful }
        }
    }

    suspend fun currentlyPlaying(): Track? {
        val (code, body) = get("$API/me/player/currently-playing?additional_types=track")
        if (code == 204 || body.isBlank()) return null
        ensureOk(code, body)
        val item = JSONObject(body).optJSONObject("item") ?: return null
        val type = item.str("type")
        if (type != null && type != "track") return null
        return parseTrack(item)
    }

    data class Playback(val track: Track, val progressMs: Long, val playing: Boolean, val device: String, val deviceId: String = "")

    /** Like currentlyPlaying(), plus position and which device is playing. */
    suspend fun playback(): Playback? {
        val (code, body) = get("$API/me/player?additional_types=track")
        if (code == 204 || body.isBlank()) return null
        ensureOk(code, body)
        val o = JSONObject(body)
        val track = parseTrack(o.optJSONObject("item") ?: return null) ?: return null
        return Playback(track, o.optLong("progress_ms"), o.optBoolean("is_playing"), o.optJSONObject("device")?.str("type") ?: "", o.optJSONObject("device")?.str("id") ?: "")
    }

    suspend fun playlists(): List<PlaylistInfo> {
        val out = ArrayList<PlaylistInfo>()
        var url: String? = "$API/me/playlists?limit=50"
        var guard = 0
        while (url != null && guard++ < 10) {
            val (code, body) = get(url)
            ensureOk(code, body)
            val o = JSONObject(body)
            val arr = o.optJSONArray("items") ?: JSONArray()
            for (i in 0 until arr.length()) {
                val p = arr.optJSONObject(i) ?: continue
                // Since Feb 2026 Spotify calls the track reference "items"; older responses say "tracks".
                val ref = p.optJSONObject("items") ?: p.optJSONObject("tracks")
                out.add(
                    PlaylistInfo(
                        id = p.str("id") ?: continue,
                        name = p.str("name") ?: "Playlista",
                        total = ref?.optInt("total", 0) ?: 0,
                        imageUrl = imageUrl(p.optJSONArray("images"))
                    )
                )
            }
            url = o.str("next")
        }
        return out
    }

    suspend fun playlistTracks(id: String, max: Int): List<Track> =
        paged("$API/playlists/$id/items?limit=50&additional_types=track", "$API/playlists/$id/tracks?limit=50", max)

    suspend fun savedTracks(max: Int): List<Track> =
        paged("$API/me/tracks?limit=50", null, max)

    private suspend fun paged(firstUrl: String, fallbackUrl: String?, max: Int): List<Track> {
        val out = ArrayList<Track>()
        var url: String? = firstUrl
        var first = true
        var guard = 0
        while (url != null && out.size < max && guard++ < 20) {
            var res = get(url)
            if (first && res.first == 404 && fallbackUrl != null) {
                // Older endpoint name, in case /items is not available for this app.
                res = get(fallbackUrl)
            }
            first = false
            ensureOk(res.first, res.second)
            val o = JSONObject(res.second)
            val arr = o.optJSONArray("items") ?: JSONArray()
            for (i in 0 until arr.length()) {
                val entry = arr.optJSONObject(i) ?: continue
                // New responses use "item", old ones "track". Entries can be null, local files or podcast episodes.
                val item = entry.optJSONObject("item") ?: entry.optJSONObject("track") ?: continue
                val type = item.str("type")
                if (type != null && type != "track") continue
                val t = parseTrack(item) ?: continue
                out.add(t)
            }
            url = o.str("next")
        }
        return out.take(max)
    }
}
