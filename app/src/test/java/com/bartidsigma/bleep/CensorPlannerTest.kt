package com.bartidsigma.bleep

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class CensorPlannerTest {
    private val m = Profanity.Matcher(listOf("kurw*"))

    @Test fun wordPositionComesFromItsPlaceInTheLine() {
        assertEquals(listOf(Span(10413, 11256)), CensorPlanner.plan("[00:10.00] ala kurwa ola\n[00:20.00] x", m, 100, false))
    }

    @Test fun longBreakIsNotCensored() {
        val s = CensorPlanner.plan("[00:10.00]kurwa\n[01:00.00]x", m, 0, true)
        assertEquals(listOf(Span(10000, 10950)), s)
    }

    @Test fun cleanLyricsGiveNothing() = assertTrue(CensorPlanner.plan("[00:01.00] la la", m, 250, false).isEmpty())

    @Test fun prefixedFormsAreCaughtCleanWordsAreNot() {
        val all = Profanity.Matcher(Profanity.strong)
        for (w in "wkurwiony podkurwiony powkurwiali niewyjebany zajebiscie odpierdol nachujal obsrany".split(" "))
            assertTrue(w, all.matches(w))
        for (w in "kurtka podjazd niebo posrebrzany pizza class hello gown".split(" "))
            assertTrue(w, !all.matches(w))
    }

    @Test fun clockRunsPausesAndSeeks() {
        var t = 1000L
        val c = PlaybackClock { t }
        c.sync(5000, true); t += 300
        assertEquals(5300, c.position())
        c.sync(5300, false); t += 900
        assertEquals(5300, c.position())
        c.sync(60000, true); t += 10
        assertEquals(60010, c.position())
    }
}
