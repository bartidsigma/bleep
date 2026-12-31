"""Bleep for Windows: the window is ui.html (WebView2); this file is the bridge it calls into."""
import ctypes, os, sys, time, urllib.parse
from dataclasses import asdict

import webview

import bleep_core as core
import live

HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))  # PyInstaller unpacks here
TITLE = f"Bleep {core.VERSION}"


def dark_title_bar(palette):
    """Paint the native Windows title bar in the palette's background (caption colour needs Windows 11)."""
    try:
        hwnd = ctypes.windll.user32.FindWindowW(None, TITLE)
        bg = core.PALETTES[palette]["bg"]
        bgr = ctypes.c_int(int(bg[5:7] + bg[3:5] + bg[1:3], 16))
        for attr, val in ((20, ctypes.c_int(1)), (35, bgr)):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4)
    except Exception:
        pass


class LocalBridge:
    """Expose only the selected metadata and paired playback operations."""
    def __init__(self, spotify, cfg, track, fallback=None):
        import threading
        self._lock = threading.Lock()
        self._spotify, self._cfg = spotify, cfg
        self._seed = {k: (track or {}).get(k, "") for k in ("artist", "title", "duration")}
        self._fallback = fallback
        self._paused = None
        self._closed = False

    def seed(self):
        return self._seed

    def fallback(self):
        with self._lock:
            if self._closed or self._paused or not self._fallback:
                return "Nie można teraz uruchomić Spotify."
            action, self._fallback = self._fallback, None
        return action()

    def library(self):
        """Read only one exact filename for the selected track, never a JS-supplied path."""
        import base64
        from pathlib import Path
        artist, title = self._seed["artist"], self._seed["title"]
        if not artist or not title:
            return ""
        names = {f"{a} - {b}".casefold() for a, b in [(artist, title), (title, artist)]}
        for folder in ("Music", "Downloads"):
            try:
                for file in (Path.home() / folder).iterdir():
                    if file.stem.casefold() not in names or file.suffix.lower() not in (
                            ".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac"):
                        continue
                    if file.is_symlink() or not file.is_file() or file.stat().st_size > 32*1024*1024:
                        continue
                    return base64.b64encode(file.read_bytes()).decode("ascii")
            except OSError:
                continue
        return ""

    @staticmethod
    def _identity(state):
        return ((state.get("device") or {}).get("id"), (state.get("item") or {}).get("uri"))

    def take(self):
        with self._lock:
            if self._closed:
                return "error"
            if self._paused:
                return "ok"
            if not self._cfg.logged_in:
                return "offline"
            try:
                state = self._spotify.playback_state()
                if state and state.get("is_playing"):
                    identity = self._identity(state)
                    if not all(identity):
                        return "error"
                    if not self._spotify.control("pause?device_id=" + urllib.parse.quote(identity[0], safe="")):
                        return "error"
                    self._paused = identity
                return "ok"
            except Exception:
                return "error"

    def release(self):
        with self._lock:
            if not self._paused:
                return "ok"
            try:
                state = self._spotify.playback_state()
                if state and not state.get("is_playing") and self._identity(state) == self._paused:
                    if not self._spotify.control("play?device_id=" + urllib.parse.quote(self._paused[0], safe="")):
                        return "error"
                self._paused = None
                return "ok" if state else "error"
            except Exception:
                return "error"

    def _close(self):
        with self._lock:
            self._closed = True
        self.release()


class Api:
    """Every public method is callable from JavaScript. Names with "_" stay private to Python."""

    def __init__(self):
        self._cfg = core.Settings()
        self._sp = core.Spotify(self._cfg)
        self._live = live.Live(self._cfg, self._sp)

    def _do_open(self, track):
        t = core.Track(**track)
        try:
            if self._cfg.logged_in and self._sp.play(t):
                return "Gra w Spotify."
        except (core.SpotifyError, OSError):
            pass
        # Fallback without the API: let Windows open the song (or a search for it) in the Spotify app.
        if len(t.id) == 22 and t.id.isalnum():
            os.startfile(f"spotify:track:{t.id}")
        else:
            os.startfile("spotify:search:" + urllib.parse.quote(f"{t.title} {t.artist}"))
        return "Otworzyłem w Spotify - kliknij tam play. Żeby grało od razu, zaloguj się ponownie w Ustawieniach."

    def _do_queue(self, track):
        if not self._cfg.logged_in:
            return "Zaloguj się do Spotify w Ustawieniach."
        try:
            if self._sp.play(core.Track(**track), queue=True):
                return "Dodano do kolejki Spotify."
        except (core.SpotifyError, OSError):
            pass
        return "Nie dodano. Sprawdź konto Premium, aktywne urządzenie i logowanie."

    def _do_local(self, track=None):
        # Isolate the AI libraries from the main window's Spotify bridge.
        path = os.path.join(HERE, "local.html") if getattr(sys, "frozen", False) else os.path.join(
            HERE, "..", "app", "src", "main", "assets", "local.html")
        bridge = LocalBridge(self._sp, self._cfg, track, (lambda: self._do_open(track)) if track else None)
        window = webview.create_window("Bleep • Lokalnie", os.path.abspath(path), width=660,
                                       height=800, js_api=bridge, background_color="#0B0B0F")
        window.events.closed += bridge._close

    def _do_play(self):
        live.play_pause()

    def _do_live(self, action=None):
        if action == "start":
            self._live.start()
        elif action == "stop":
            self._live.stop()
        elif action == "test":
            self._live.test()
        return {"running": self._live.running, "status": self._live.status, "diag": self._live.diag,
                **{k: self._cfg[k] for k in ("effect", "offset", "margin", "whole")}}

    def call(self, name, *args):
        try:
            return {"ok": getattr(self, "_do_" + name)(*args)}
        except core.SpotifyError as e:
            return {"error": str(e)}
        except Exception as e:
            return {"error": f"Błąd: {e}"}

    def _do_state(self):
        c = self._cfg
        return {**{k: c[k] for k in ("client_id", "mild", "censor", "custom_words", "palette")},
                "logged": c.logged_in, "version": core.VERSION, "build": core.BUILD,
                "palettes": core.PALETTES, "redirect": core.REDIRECT}

    def _do_save(self, key, value):
        if key in ("client_id", "mild", "censor", "custom_words", "palette",
                   "effect", "offset", "margin", "whole"):
            self._cfg[key] = value
        if key == "palette":
            dark_title_bar(value)

    def _do_top(self, artist):
        name, tracks = core.top_tracks(artist)
        return {"name": name, "tracks": [asdict(t) for t in tracks]}

    def _do_suggest(self, artist, title):
        return [asdict(t) for t in core.suggest_tracks(artist, title)]

    def _do_analyze(self, track):
        m = core.build_matcher(self._cfg["mild"], self._cfg["custom_words"])
        return asdict(core.analyze(core.Track(**track), m))

    def _do_now(self):
        t = self._sp.current()
        return asdict(t) if t else None

    def _do_playlists(self):
        return [{"id": "liked", "name": "Polubione utwory", "total": 0}] + self._sp.playlists()

    def _do_tracks(self, pid):
        ts = self._sp.saved_tracks() if pid == "liked" else self._sp.playlist_tracks(pid)
        return [asdict(t) for t in ts]

    def _do_login(self):
        err = self._sp.login(None)
        if err:
            raise core.SpotifyError(0, err)

    def _do_logout(self):
        self._cfg.clear_tokens()


def demo_data():
    """Made-up songs, used only by the CI screenshot (--shot)."""
    def cover(c):
        svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='200' height='200'><rect width='200' height='200' fill='{c}'/>"
               "<circle cx='100' cy='100' r='55' fill='#F6D860'/></svg>")
        return "data:image/svg+xml," + urllib.parse.quote(svg)
    songs = [core.Track(str(i), n, "Przykładowy Artysta", "", 200, i == 1, cover(c)) for i, (n, c) in enumerate(
        (("Poranek", "#2F6FB5"), ("Nocna jazda", "#3F8F5F"), ("Intro", "#B5722F"), ("Lato", "#6B55B0"), ("Deszcz", "#B04A78")))]
    core.top_tracks = lambda a, limit=25: ("Przykładowy Artysta", songs)
    core.fetch_lyrics = lambda t: ("notfound", None) if t.title == "Intro" else (
        "found", "Jadę nocą przez miasto\nTy kurwa znowu korek\nI said fuck this shit" if t.id == "1" else "la la la")


def screenshot(window, path):
    from PIL import ImageGrab
    for _ in range(60):  # WebView2's first start can be slow: wait until the page has really loaded
        time.sleep(0.5)
        if window.evaluate_js("!!(typeof S!=='undefined' && S && document.getElementById('qa'))"):
            break
    window.evaluate_js("demo(); 1")
    time.sleep(7)
    window.on_top = True
    time.sleep(1)
    ImageGrab.grab().save(path)
    window.destroy()


def main():
    if "--check" in sys.argv:  # CI: prove the packed exe really contains the Windows audio/media modules
        import comtypes, winrt.windows.media.control  # noqa: F401
        live.Muter(core.Settings())._volumes()  # exercises the mixer code on real Windows
        return
    shot = sys.argv[2] if len(sys.argv) > 2 and sys.argv[1] == "--shot" else None
    if shot:
        demo_data()
    api = Api()
    palette = api._cfg["palette"]
    window = webview.create_window(TITLE, os.path.join(HERE, "ui.html"), js_api=api,
                                   width=1000 if shot else 1200, height=700 if shot else 800,
                                   x=0 if shot else None, y=0 if shot else None,
                                   min_size=(900, 620), background_color=core.PALETTES[palette]["bg"])
    window.events.shown += lambda: dark_title_bar(palette)
    if shot:
        webview.start(screenshot, (window, shot), gui="edgechromium")
    else:
        webview.start(gui="edgechromium")
        api._live.stop()  # never leave Spotify muted


if __name__ == "__main__":
    main()
