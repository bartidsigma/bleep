package com.bartidsigma.bleep

/** A stretch of the song (ms) during which the music must be silenced. */
data class Span(val start: Long, val end: Long)

/**
 * Turns synced lyrics into Spans. No Android imports on purpose: the timing maths is the part most
 * likely to be wrong, and this way it runs in plain unit tests.
 */
object CensorPlanner {
    private const val MS_PER_CHAR = 90L   // rough singing speed
    private val stamp = Regex("""\[(\d+):(\d+(?:\.\d+)?)]""")
    private val word = Regex("[a-z]+")

    /** "[01:02.50] text" -> (62500, "text"), sorted. One line may carry several stamps (choruses). */
    fun parse(lrc: String): List<Pair<Long, String>> = lrc.lines().flatMap { raw ->
        val text = raw.replace(stamp, "").trim()
        stamp.findAll(raw).map {
            val (m, s) = it.destructured
            (m.toLong() * 60_000 + (s.toDouble() * 1000).toLong()) to text
        }.toList()
    }.sortedBy { it.first }

    fun plan(lrc: String, matcher: Profanity.Matcher, margin: Long, wholeLine: Boolean): List<Span> {
        val lines = parse(lrc)
        val spans = ArrayList<Span>()
        lines.forEachIndexed { i, (start, text) ->
            if (text.isEmpty()) return@forEachIndexed
            // LRCLIB only says when a line STARTS. Cap its length by the character count,
            // otherwise a line before an instrumental break would be stretched over the whole break.
            val estimate = text.length * MS_PER_CHAR + 500
            val gap = if (i + 1 < lines.size) lines[i + 1].first - start else estimate
            val sung = minOf(gap, estimate)
            for (m in word.findAll(Profanity.fold(text))) {   // fold() keeps the length
                if (!matcher.matches(m.value)) continue
                val from = if (wholeLine) 0L else sung * m.range.first / text.length
                val to = if (wholeLine) sung else sung * (m.range.last + 1) / text.length
                spans.add(Span(maxOf(0, start + from - margin), start + to + margin))
            }
        }
        // merge overlaps so the volume doesn't flicker between two close words
        val merged = ArrayList<Span>()
        for (s in spans.sortedBy { it.start }) {
            val last = merged.lastOrNull()
            if (last != null && s.start <= last.end) merged[merged.lastIndex] = Span(last.start, maxOf(last.end, s.end))
            else merged.add(s)
        }
        return merged
    }

    fun censored(spans: List<Span>, position: Long) = spans.any { position >= it.start && position < it.end }
}

/** Position between two syncs = last known position + elapsed time. Pause and seek are just a new sync. */
class PlaybackClock(private val now: () -> Long) {
    private var pos = 0L
    private var at = 0L
    private var speed = 0f

    fun sync(position: Long, playing: Boolean, sampledAt: Long = now(), rate: Float = 1f) {
        pos = position
        at = sampledAt
        speed = if (playing) rate else 0f
    }

    val playing get() = speed > 0f
    fun position(): Long = pos + ((now() - at) * speed).toLong()
}
