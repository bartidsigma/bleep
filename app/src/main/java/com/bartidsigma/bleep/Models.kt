package com.bartidsigma.bleep

data class Track(
    val id: String,
    val title: String,
    val artist: String,
    val album: String,
    val durationSec: Int,
    val explicit: Boolean,
    val imageUrl: String?
)

data class PlaylistInfo(
    val id: String,
    val name: String,
    val total: Int,
    val imageUrl: String?
)

enum class Verdict { PENDING, CLEAN, PROFANE, NO_LYRICS, INSTRUMENTAL, ERROR }

/** A lyrics line that contains profanity; [ranges] are the character ranges of the hits in [text]. */
data class HitLine(val text: String, val ranges: List<IntRange>)

data class Report(
    val track: Track,
    val verdict: Verdict = Verdict.PENDING,
    val hitCount: Int = 0,
    val words: Map<String, Int> = emptyMap(),
    val lines: List<HitLine> = emptyList(),
    val note: String? = null,
    val full: List<HitLine> = emptyList()   // the whole lyrics, for the "show full text" view
)
