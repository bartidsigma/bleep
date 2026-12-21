package com.bartidsigma.bleep

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject

/**
 * Deezer's public API needs no key and no login, and returns tracks ranked by popularity together with
 * album covers. That powers "top songs of an artist" and as-you-type hints in the Szukaj tab.
 */
class Deezer(private val http: OkHttpClient) {

    private fun get(path: String, params: Map<String, String>): JSONObject? {
        val url = "https://api.deezer.com$path".toHttpUrl().newBuilder().apply {
            params.forEach { (k, v) -> addQueryParameter(k, v) }
        }.build()
        val req = Request.Builder().url(url).header("User-Agent", "Bleep/1.1").build()
        http.newCall(req).execute().use { r ->
            if (!r.isSuccessful) return null
            val body = r.body?.string() ?: return null
            val o = JSONObject(body)
            return if (o.has("error")) null else o
        }
    }

    private fun parse(o: JSONObject?): Track? {
        if (o == null) return null
        val id = o.optLong("id", 0L)
        val title = o.str("title") ?: return null
        if (id == 0L) return null
        val artist = o.optJSONObject("artist")
        val album = o.optJSONObject("album")
        val cover = album?.str("cover_medium") ?: album?.str("cover_small") ?: artist?.str("picture_medium")
        return Track(
            id = "dz$id",
            title = title,
            artist = artist?.str("name") ?: "",
            album = album?.str("title") ?: "",
            durationSec = o.optInt("duration", 0),
            explicit = o.optBoolean("explicit_lyrics", false),
            imageUrl = cover
        )
    }

    private fun dedupe(list: List<Track>): List<Track> {
        val seen = HashSet<String>()
        return list.filter { seen.add(Profanity.fold(it.title) + "|" + Profanity.fold(it.artist)) }
    }

    private fun tracksOf(arr: org.json.JSONArray?): List<Track> {
        val out = ArrayList<Track>()
        if (arr != null) for (i in 0 until arr.length()) parse(arr.optJSONObject(i))?.let { out.add(it) }
        return dedupe(out)
    }

    /** Most popular songs of the best-matching artist: (artist name, tracks). */
    suspend fun top(artist: String, limit: Int = 25): Pair<String, List<Track>> = withContext(Dispatchers.IO) {
        val found = get("/search/artist", mapOf("q" to artist, "limit" to "1"))?.optJSONArray("data")?.optJSONObject(0)
            ?: return@withContext ("" to emptyList<Track>())
        val id = found.optLong("id", 0L)
        val list = get("/artist/$id/top", mapOf("limit" to limit.toString()))?.optJSONArray("data")
        (found.str("name") ?: artist) to tracksOf(list)
    }

    /** As-you-type hints for a half-typed title, optionally narrowed by the artist field. */
    suspend fun suggest(artist: String, title: String, limit: Int = 15): List<Track> = withContext(Dispatchers.IO) {
        val q = "$artist $title".trim()
        var arr = get("/search/autocomplete", mapOf("q" to q, "limit" to limit.toString()))
            ?.optJSONObject("tracks")?.optJSONArray("data")
        if (arr == null || arr.length() == 0) {
            arr = get("/search", mapOf("q" to q, "limit" to limit.toString()))?.optJSONArray("data")
        }
        val tracks = tracksOf(arr)
        if (artist.isBlank()) tracks else {
            val fa = Profanity.fold(artist)
            // sortedBy is stable: Deezer's ranking is kept inside each group
            tracks.sortedBy { if (Profanity.fold(it.artist).contains(fa)) 0 else 1 }
        }
    }
}
