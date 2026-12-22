package com.bartidsigma.bleep

import java.text.Normalizer

/**
 * Profanity detection.
 *
 * Why this design: song lyrics are full of inflected words (Polish especially: "jebany", "zajebisty",
 * "wypierdalaj"), so a plain exact-word list misses most of them. Entries ending in "*" are prefix
 * matches ("kurw*" catches kurwa, kurwy, kurwiszon). Entries without "*" must match the whole word,
 * which avoids false positives like "ass" inside "class" or "hell" inside "hello".
 */
object Profanity {

    // A swear root can take prefixes: wkurwiony, zajebisty, niewyjebany, powkurwiali. Listing every form is
    // hopeless, so we generate "[nie|naj|po] + prefix + root*" instead.
    private val plPrefixes = listOf(
        "", "za", "wy", "po", "na", "od", "ode", "do", "roz", "roze", "u", "prze", "przy", "przed", "nad",
        "ob", "o", "w", "we", "s", "z", "pod", "pode"
    )
    private val plRoots = listOf("kurw", "jeb", "pierd", "chuj", "huj", "pizd")

    private val inflected: List<String> = buildList {
        for (outer in listOf("", "nie", "naj", "po")) for (p in plPrefixes) {
            for (root in plRoots) add("$outer$p$root*")
            if (p.isNotEmpty()) add("$outer${p}sra*")   // "sra" alone only with a prefix
        }
    }

    val strong: List<String> = buildList {
        addAll(inflected)
        addAll(
            listOf(
                "japierd*", "kurv*", "qrw*", "suke", "sukami", "sukom", "ciota", "cioto", "cioty", "gownian*",
                "gowni*", "gowienk*", "clusterfuck*", "mindfuck*", "dumbfuck*", "unfuck*", "fuk", "fukin",
                "dumbass*", "jackass*", "smartass*",
                // Polish
                "kurw*", "skurw*", "kurewsk*", "skurwysyn*", "chuj*", "huj*", "pizd*", "cwel*", "dziwk*",
                "kutas*", "fiut*", "gowno*", "gowniar*", "ciul*", "sukinsyn*", "suka", "suki",
                "cipa", "cipe", "cipy", "cipka", "cipki", "zasran*", "wysran*", "srac", "sral", "sraj", "sranie",
                // English
                "fuck*", "motherfuck*", "shit*", "bullshit*", "dipshit*", "horseshit*", "bitch*", "bastard*",
                "cunt*", "asshole*", "arsehole*", "dickhead*", "dick", "dicks", "cock", "cocks", "cocksuck*",
                "pussy", "pussies", "whore*", "slut*", "nigga*", "nigger*", "faggot*", "fag", "twat",
                "wank*", "prick", "tits", "titties", "bollocks", "jizz*"
            )
        )
    }

    val mild: List<String> = listOf(
        // Polish
        "dupa", "dupe", "dupy", "dupie", "dupek", "dupki", "kurde", "kurna", "kurcze", "psiakrew",
        "cholera", "cholern*", "szlag*", "szmat*", "wkurz*", "zadupi*", "dupsk*",
        // English
        "damn*", "dammit", "goddamn*", "hell", "crap*", "ass", "asses", "piss*", "douche*", "bloody"
    )

    /**
     * Lower-cases and strips diacritics one character at a time, so the result has EXACTLY the same
     * length as the input. That lets us map match positions back onto the original line for highlighting.
     */
    fun fold(s: String): String {
        val sb = StringBuilder(s.length)
        for (ch in s) {
            if (ch == 'ł' || ch == 'Ł') {
                sb.append('l')
                continue
            }
            val decomposed = Normalizer.normalize(ch.toString(), Normalizer.Form.NFD)
            sb.append(decomposed[0].lowercaseChar())
        }
        return sb.toString()
    }

    fun mask(word: String): String =
        if (word.length <= 1) "*" else word.substring(0, 1) + "*".repeat(word.length - 1)

    class Matcher(entries: Collection<String>) {
        private val exact = HashSet<String>()
        private val prefixes = ArrayList<String>()

        init {
            for (e in entries) {
                val f = fold(e.trim())
                if (f.isEmpty()) continue
                val letters = f.filter { it in 'a'..'z' }
                if (letters.isEmpty()) continue
                if (f.endsWith("*")) prefixes.add(letters) else exact.add(letters)
            }
        }

        fun matches(token: String): Boolean {
            if (token in exact) return true
            for (p in prefixes) if (token.startsWith(p)) return true
            return false
        }
    }

    data class ScanResult(val total: Int, val words: Map<String, Int>, val lines: List<HitLine>, val all: List<HitLine>)

    private val token = Regex("[a-z]+")

    fun scan(lyrics: String, matcher: Matcher): ScanResult {
        val words = LinkedHashMap<String, Int>()
        val lines = ArrayList<HitLine>()
        val all = ArrayList<HitLine>()
        var total = 0
        for (raw in lyrics.lines()) {
            val line = raw.trim()
            if (line.isEmpty()) {
                // keep one empty line between verses in the full-text view
                if (all.isNotEmpty() && all.last().text.isNotEmpty()) all.add(HitLine("", emptyList()))
                continue
            }
            val folded = fold(line)
            val ranges = ArrayList<IntRange>()
            for (m in token.findAll(folded)) {
                if (matcher.matches(m.value)) {
                    ranges.add(m.range)
                    total++
                    words[m.value] = (words[m.value] ?: 0) + 1
                }
            }
            if (ranges.isNotEmpty()) lines.add(HitLine(line, ranges))
            all.add(HitLine(line, ranges))
        }
        return ScanResult(total, words, lines, all)
    }
}
