package com.bartidsigma.bleep

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.ConcurrentHashMap
import kotlin.math.abs

sealed interface LyricsResult {
    data class Found(val text: String) : LyricsResult
    data object Instrumental : LyricsResult
    data object NotFound : LyricsResult
    data class Failure(val message: String) : LyricsResult
}

/**
 * Lyrics come from LRCLIB (lrclib.net): free, open, no API key.
 * Spotify's own API does not expose lyrics, so this is the missing half of the puzzle.
 */
class LrcLib(private val http: OkHttpClient) {

    private val cache = ConcurrentHashMap<String, LyricsResult>()

    suspend fun fetch(title: String, artist: String, album: String, durationSec: Int): LyricsResult =
        withContext(Dispatchers.IO) {
            val key = Profanity.fold(artist) + "|" + Profanity.fold(title) + "|" + durationSec
            val cached = cache[key]
            if (cached != null) return@withContext cached
            val result: LyricsResult = try {
                lookup(title, artist, album, durationSec)
            } catch (e: IOException) {
                LyricsResult.Failure("Brak połączenia z LRCLIB")
            } catch (e: Exception) {
                LyricsResult.Failure("Błąd odczytu tekstu: " + (e.message ?: "nieznany"))
            }
            if (result !is LyricsResult.Failure) cache[key] = result
            result
        }

    /**
     * Time-stamped lyrics, or null. Stricter than fetch(): another edit of the song (more than 3 s
     * longer or shorter) would put every timestamp in the wrong place.
     */
    suspend fun synced(title: String, artist: String, durationSec: Int): String? = withContext(Dispatchers.IO) {
        try {
            search("https://lrclib.net/api/search".toHttpUrl().newBuilder()
                .addQueryParameter("track_name", cleanTitle(title))
                .addQueryParameter("artist_name", mainArtist(artist))
                .build())
                .filter { it.str("syncedLyrics") != null && abs(it.optInt("duration") - durationSec) <= 3 }
                .minByOrNull { abs(it.optInt("duration") - durationSec) }
                ?.str("syncedLyrics")
        } catch (e: IOException) {
            null
        } catch (e: org.json.JSONException) {
            null
        }
    }

    private fun lookup(title: String, artist: String, album: String, dur: Int): LyricsResult {
        // 1) Exact lookup. Fast, but LRCLIB wants the metadata (esp. duration) to match closely.
        val getUrl = "https://lrclib.net/api/get".toHttpUrl().newBuilder()
            .addQueryParameter("track_name", title)
            .addQueryParameter("artist_name", artist)
            .apply {
                if (album.isNotBlank()) addQueryParameter("album_name", album)
                if (dur > 0) addQueryParameter("duration", dur.toString())
            }
            .build()
        val first = call(getUrl)
        if (first.first == 200) {
            val parsed = parse(JSONObject(first.second))
            if (parsed != null) return parsed
        }

        // 2) Fuzzy search with a cleaned-up title ("Song - Remastered 2011" -> "Song", "(feat. X)" removed).
        val cleanTitle = cleanTitle(title)
        val mainArtist = mainArtist(artist)
        var candidates = search("https://lrclib.net/api/search".toHttpUrl().newBuilder()
            .addQueryParameter("track_name", cleanTitle)
            .addQueryParameter("artist_name", mainArtist)
            .build())
        if (candidates.isEmpty()) {
            candidates = search("https://lrclib.net/api/search".toHttpUrl().newBuilder()
                .addQueryParameter("q", "$mainArtist $cleanTitle")
                .build())
        }
        if (candidates.isEmpty()) return LyricsResult.NotFound

        // Prefer the candidate whose duration is closest to the Spotify track (same recording).
        val best: JSONObject = (if (dur > 0) {
            candidates.minByOrNull { abs(it.optInt("duration", 0) - dur) }
        } else {
            candidates.firstOrNull()
        }) ?: return LyricsResult.NotFound
        if (dur > 0 && abs(best.optInt("duration", 0) - dur) > 20) return LyricsResult.NotFound
        return parse(best) ?: LyricsResult.NotFound
    }

    private fun search(url: HttpUrl): List<JSONObject> {
        val (code, body) = call(url)
        if (code != 200) return emptyList()
        val arr = JSONArray(body)
        val out = ArrayList<JSONObject>()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            if (parse(o) != null) out.add(o)
        }
        return out
    }

    private fun call(url: HttpUrl): Pair<Int, String> {
        val req = Request.Builder()
            .url(url)
            .header("User-Agent", "Bleep/1.0 (https://github.com/bartidsigma/bleep)")
            .build()
        http.newCall(req).execute().use { resp ->
            return resp.code to (resp.body?.string() ?: "")
        }
    }

    private fun parse(o: JSONObject): LyricsResult? {
        val plain = o.str("plainLyrics")
        val synced = o.str("syncedLyrics")
        val text = plain ?: synced?.let { stripTimestamps(it) }
        if (!text.isNullOrBlank()) return LyricsResult.Found(text)
        if (o.optBoolean("instrumental", false)) return LyricsResult.Instrumental
        return null
    }

    private val timestamps = Regex("""\[\d+:\d+(?:[.:]\d+)?]\s*""")
    private fun stripTimestamps(s: String): String = s.replace(timestamps, "")

    private val parens = Regex("""\s*[(\[][^)\]]*[)\]]""")
    private val dashSuffix = Regex("""\s+[-–—]\s+(remaster|remastered|live|radio|single|mono|stereo|version|edit|bonus|deluxe|\d{4}).*""", RegexOption.IGNORE_CASE)

    private fun cleanTitle(t: String): String {
        val c = t.replace(parens, "").replace(dashSuffix, "").trim()
        return c.ifEmpty { t }
    }

    private fun mainArtist(a: String): String =
        a.split(",", " feat.", " ft.", " & ", " x ").first().trim().ifEmpty { a }
}
