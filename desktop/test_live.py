import unittest
import bleep_core as core
import live

M = core.Matcher(["kurw*"])


class TimingTest(unittest.TestCase):
    def test_word_position(self):
        self.assertEqual(live.plan("[00:10.00] ala kurwa ola\n[00:20.00] x", M, 100, False), [(10413, 11256)])

    def test_long_break_not_censored(self):
        self.assertEqual(live.plan("[00:10.00]kurwa\n[01:00.00]x", M, 0, True), [(10000, 10950)])

    def test_prefixed_forms(self):
        m = core.Matcher(core.STRONG)
        for w in "wkurwiony podkurwiony powkurwiali niewyjebany zajebiscie odpierdol nachujal obsrany".split():
            self.assertTrue(m.matches(w), w)
        for w in "kurtka podjazd niebo posrebrzany pizza class hello gown".split():
            self.assertFalse(m.matches(w), w)

    def test_unknown_duration_keeps_lyrics(self):
        r = [{"syncedLyrics": "x", "duration": 200}]
        self.assertEqual(live.pick_synced(r, 0), "x")
        self.assertEqual(live.pick_synced(r, 202), "x")
        self.assertIsNone(live.pick_synced(r, 230))

    def test_clock(self):
        t = [1000]
        c = live.Clock(lambda: t[0])
        c.sync(5000, True); t[0] += 300
        self.assertEqual(c.position(), 5300)
        c.sync(5300, False); t[0] += 900
        self.assertEqual(c.position(), 5300)


if __name__ == "__main__":
    unittest.main()
