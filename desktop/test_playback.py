import unittest
from unittest.mock import Mock, patch
import sys
sys.modules.setdefault("webview", Mock())
from bleep import LocalBridge
import bleep_core as core

class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.sp = Mock()
        self.state = {"device":{"id":"pc"}, "item":{"uri":"spotify:track:one"}, "is_playing":True}
        self.sp.playback_state.return_value = self.state
        self.bridge = LocalBridge(self.sp, Mock(logged_in=True), None)

    def test_return_once(self):
        self.assertEqual(self.bridge.take(), "ok")
        self.state["is_playing"] = False
        self.bridge.release()
        self.bridge._close()
        self.assertEqual([x.args[0] for x in self.sp.control.call_args_list],
                         ["pause?device_id=pc", "play?device_id=pc"])

    def test_paused(self):
        self.state["is_playing"] = False
        self.bridge.take()
        self.bridge.release()
        self.sp.control.assert_not_called()

    def test_new_track(self):
        self.bridge.take()
        self.state.update(is_playing=False, item={"uri":"other"})
        self.bridge.release()
        self.assertEqual(self.sp.control.call_count, 1)

    def test_new_device(self):
        self.bridge.take()
        self.state.update(is_playing=False, device={"id":"phone"})
        self.bridge._close()
        self.assertEqual(self.sp.control.call_count, 1)

    def test_failed_pause(self):
        self.sp.control.return_value = False
        self.assertEqual(self.bridge.take(), "error")
        self.bridge.release()
        self.assertEqual(self.sp.control.call_count, 1)

    def test_queue_search(self):
        api = Mock()
        api.API = "https://api.spotify.com/v1"
        api._get.return_value = (200, '{"tracks":{"items":[{"id":"abc"}]}}')
        core.Spotify.play(api, Mock(id="1", title="Example", artist="Artist"), queue=True)
        api.control.assert_called_once_with("queue?uri=spotify%3Atrack%3Aabc", "POST")

    def test_missing_file_tries_spotify_once(self):
        play = Mock(return_value="started")
        bridge = LocalBridge(self.sp, Mock(), {"artist":"Example", "title":"Test"}, play)
        self.assertEqual(bridge.fallback(), "started")
        bridge.fallback()
        play.assert_called_once()
        self.sp.control.assert_not_called()

    def test_library_exact_match(self):
        import pathlib, tempfile, base64
        with tempfile.TemporaryDirectory() as root, patch("pathlib.Path.home", return_value=pathlib.Path(root)):
            folder = pathlib.Path(root) / "Downloads"
            folder.mkdir()
            bridge = LocalBridge(self.sp, Mock(), {"artist":"Example", "title":"Test"})
            (folder / "Example - Test (cover).mp3").write_bytes(b"wrong")
            self.assertEqual(bridge.library(), "")
            (folder / "Example - Test.mp3").write_bytes(b"test")
            self.assertEqual(base64.b64decode(bridge.library()), b"test")
