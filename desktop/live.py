"""Live censoring on Windows: mute only Spotify's process and play our own sound over the gap."""
import asyncio, io, math, os, random, re, struct, tempfile, threading, time, wave
from datetime import datetime, timezone

import bleep_core as core

MS_PER_CHAR = 90
STAMP = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)]")


def plan(lrc, matcher, margin, whole_line):
    """Same maths as CensorPlanner.kt: synced lyrics -> merged [start, end) spans in ms."""
    lines = sorted(((int(m) * 60000 + int(float(s) * 1000), STAMP.sub("", raw).strip())
                    for raw in lrc.splitlines() for m, s in STAMP.findall(raw)), key=lambda x: x[0])
    spans = []
    for i, (start, text) in enumerate(lines):
        if not text:
            continue
        # only the line's START is known: cap its length so a long break isn't censored
        sung = len(text) * MS_PER_CHAR + 500
        if i + 1 < len(lines):
            sung = min(sung, lines[i + 1][0] - start)
        folded = core.fold(text)
        for m in re.finditer("[a-z]+", folded):
            if matcher.matches(m.group()):
                a = 0 if whole_line else sung * m.start() // len(text)
                b = sung if whole_line else sung * m.end() // len(text)
                spans.append((max(0, start + a - margin), start + b + margin))
    merged = []
    for a, b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


class Clock:
    """Last known position + elapsed time. Pause and seek are simply a new sync."""

    def __init__(self, now=lambda: time.monotonic() * 1000):
        self.now, self.pos, self.at, self.playing = now, 0, 0, False

    def sync(self, pos, playing, at=None):
        self.pos, self.playing, self.at = pos, playing, self.now() if at is None else at

    def position(self):
        return self.pos + (self.now() - self.at if self.playing else 0)


def pick_synced(results, duration):
    ok = [o for o in results if o.get("syncedLyrics")]
    if duration <= 0:  # length unknown: take LRCLIB's best match instead of rejecting everything
        return ok[0]["syncedLyrics"] if ok else None
    # another edit of the song would shift every timestamp: allow 3 s of difference at most
    ok = [o for o in ok if abs((o.get("duration") or 0) - duration) <= 3]
    return min(ok, key=lambda o: abs(o["duration"] - duration))["syncedLyrics"] if ok else None


def _search(query):
    """LRCLIB results that have timestamps. A slow or failed request is retried and then REPORTED:
    it must not look like "this song has no synced lyrics"."""
    error = ""
    for _ in range(3):
        try:
            code, body, _headers = core._http_json(
                "https://lrclib.net/api/search?" + core.urllib.parse.urlencode(query), timeout=25)
            if code == 200:
                return [o for o in core.json.loads(body) if o.get("syncedLyrics")]
            error = f"błąd {code}"
        except (OSError, ValueError) as e:
            error = str(e)
        time.sleep(1.5)
    raise OSError(f"LRCLIB: {error}")


def synced_lyrics(title, artist, duration):
    """Returns (lrc or None, note). The song length Windows reports is not reliable, unlike on the
    phone, so there are two fallbacks after the strict match."""
    title, artist = core._clean_title(title), core._main_artist(artist)
    found = []
    for query in ({"track_name": title, "artist_name": artist}, {"q": f"{artist} {title}"}):
        found += _search(query)
        lrc = pick_synced(found, duration)
        if lrc:
            return lrc, ""

    def same(name, who):
        return core.fold(title) in core.fold(name or "") and core.fold(artist) in core.fold(who or "")

    matching = [o for o in found if same(o.get("trackName"), o.get("artistName"))]
    if not matching:
        return None, "LRCLIB nie ma tekstu z czasami dla tego utworu"
    # 1) ask Deezer how long the song really is
    try:
        for t in core.suggest_tracks(artist, title, 5):
            if t.duration > 0 and same(t.title, t.artist):
                lrc = pick_synced(matching, t.duration)
                if lrc:
                    return lrc, ""
    except (OSError, ValueError):
        pass
    # 2) same song, different length: better slightly shifted than no censoring, but say so
    best = min(matching, key=lambda o: abs((o.get("duration") or 0) - duration))
    return best["syncedLyrics"], (f"uwaga: tekst z wersji {int(best.get('duration') or 0)} s, u Ciebie {duration} s"
                                  " - w razie czego przesuń opóźnienie")


def _wav(noise):
    """One second of beep or noise, written to a temp file (winsound can only loop files asynchronously)."""
    path = os.path.join(tempfile.gettempdir(), "bleep_noise.wav" if noise else "bleep_beep.wav")
    with wave.open(path, "wb") as w:
        w.setparams((1, 2, 22050, 0, "NONE", ""))
        w.writeframes(b"".join(struct.pack("<h", int(32767 * (random.uniform(-.15, .15) if noise else
                      .3 * math.sin(2 * math.pi * 1000 * i / 22050)))) for i in range(22050)))
    return path


class Muter:
    """Changes the volume of Spotify.exe only, via the Windows mixer (pycaw)."""

    def __init__(self, settings):
        self.cfg, self.active, self.seen = settings, False, -1

    def _volumes(self):
        """Spotify's sliders on EVERY active output: it may play on headphones that aren't the default."""
        import psutil
        from comtypes import CLSCTX_ALL, CoCreateInstance
        from pycaw.constants import CLSID_MMDeviceEnumerator
        from pycaw.pycaw import IAudioSessionControl2, IAudioSessionManager2, IMMDeviceEnumerator, ISimpleAudioVolume
        enum = CoCreateInstance(CLSID_MMDeviceEnumerator, IMMDeviceEnumerator, CLSCTX_ALL)
        devices = enum.EnumAudioEndpoints(0, 1)  # playback devices, active only
        found = []
        for i in range(devices.GetCount()):
            manager = devices.Item(i).Activate(IAudioSessionManager2._iid_, CLSCTX_ALL, None)
            sessions = manager.QueryInterface(IAudioSessionManager2).GetSessionEnumerator()
            for j in range(sessions.GetCount()):
                control = sessions.GetSession(j).QueryInterface(IAudioSessionControl2)
                try:
                    if psutil.Process(control.GetProcessId()).name().lower() == "spotify.exe":
                        found.append(control.QueryInterface(ISimpleAudioVolume))
                except psutil.Error:
                    pass
        self.seen = len(found)
        return found

    def start(self, effect):
        if self.active:
            return
        vols = self._volumes()
        if not vols:
            return
        # Windows remembers mixer levels after we exit, so save the old one on disk first
        self.cfg["saved_volume"] = vols[0].GetMasterVolume()
        self.active = True
        for v in vols:
            v.SetMasterVolume(self.cfg["saved_volume"] * (0.2 if effect == "duck" else 0.0), None)
        if effect in ("beep", "noise"):
            import winsound
            winsound.PlaySound(_wav(effect == "noise"), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP)

    def stop(self):
        self.active = False
        saved = self.cfg["saved_volume"]
        if saved < 0:
            return
        import winsound
        winsound.PlaySound(None, 0)
        vols = self._volumes()
        for v in vols:
            v.SetMasterVolume(saved, None)
        if vols:  # Spotify closed: keep the value and restore it next time
            self.cfg["saved_volume"] = -1


async def _toggle():
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
    for s in (await Manager.request_async()).get_sessions():
        if "spotify" in s.source_app_user_model_id.lower():
            return await s.try_toggle_play_pause_async()
    return False


def play_pause():
    """Toggle Spotify through Windows media controls; if it isn't listed there, press the media key."""
    try:
        if asyncio.run(_toggle()):
            return
    except Exception:
        pass
    import ctypes
    for flags in (0, 2):  # key down, key up
        ctypes.windll.user32.keybd_event(0xB3, 0, flags, 0)


async def _smtc(manager):
    """Position from Windows' media controls (the counterpart of Android's MediaSession)."""
    for s in manager.get_sessions():
        if "spotify" not in s.source_app_user_model_id.lower():
            continue
        tl, info = s.get_timeline_properties(), s.get_playback_info()
        props = await s.try_get_media_properties_async()
        playing = int(info.playback_status) == 4
        pos = tl.position.total_seconds() * 1000
        if playing:  # the timeline is only refreshed now and then: add the age of the value
            pos += max(0, (datetime.now(timezone.utc) - tl.last_updated_time).total_seconds() * 1000)
        length = int((tl.end_time - tl.start_time).total_seconds())
        if length <= 0 or tl.last_updated_time.year < 2000:
            pos = None  # Spotify gave Windows no usable timeline
        return (props.title, props.artist, max(0, length)), pos, playing
    return None


class Live:
    def __init__(self, settings, spotify):
        self.cfg, self.sp, self.status, self.thread = settings, spotify, "Wyłączone", None
        self.diag, self.note = "", ""
        self.stopping = threading.Event()

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive())

    def start(self):
        if not self.running:
            self.stopping.clear()
            self.thread = threading.Thread(target=self._thread, daemon=True)
            self.thread.start()

    def stop(self):
        self.stopping.set()
        if self.thread:
            self.thread.join(3)

    def test(self):
        if not self.running:
            import comtypes
            comtypes.CoInitialize()
            muter = Muter(self.cfg)
            try:
                muter.start(self.cfg["effect"])
                time.sleep(1.5)
            finally:
                muter.stop()

    def _thread(self):
        import comtypes
        comtypes.CoInitialize()
        muter = Muter(self.cfg)
        try:
            muter.stop()  # leftover from a crash
            asyncio.run(self._run(muter))
        except Exception as e:
            self.status = f"Błąd: {e}"
        finally:
            muter.stop()

    async def _run(self, muter):
        try:
            from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager
            manager = await Manager.request_async()
        except Exception:
            manager = None
        clock, song, lyrics, spans, key, tick, last_api = Clock(), None, [None], [], None, 0, 0
        current, api_song = None, None
        while not self.stopping.is_set():
            if tick % 5 == 0:
                found = await _smtc(manager) if manager else None
                good = bool(found and found[1] is not None)
                if not good and self.cfg.logged_in and time.monotonic() - last_api > 4:
                    last_api = time.monotonic()  # fallback: progress_ms, every 4 s
                    api_song = self._api(clock)
                if good:
                    current, source = found[0], "Windows"
                    clock.sync(found[1], found[2])
                elif self.cfg.logged_in and api_song:
                    current, source = api_song, "Spotify API"
                else:
                    current, source = (found[0] if found else None), "brak pozycji"
                    clock.sync(0, False)
                p = int(clock.position() / 1000)
                self.diag = (f"{current[1] + ' - ' + current[0] + f' ({current[2]} s)' if current else '-'} · źródło: {source} · pozycja {p // 60}:{p % 60:02d} · fragmenty do wyciszenia: {len(spans)}"
                             f" · Spotify w mikserze: {'?' if muter.seen < 0 else muter.seen} {self.note}")
                if tick % 100 == 0:
                    muter._volumes()  # refresh the mixer count shown above
                if current and source == "brak pozycji":
                    self.status = "Spotify nie podaje Windowsowi pozycji utworu - zaloguj się do Spotify w Ustawieniach."
            if current != song:
                muter.stop()
                song, lyrics, key = current, [None], None
                if song:
                    threading.Thread(target=self._load, args=(song, lyrics), daemon=True).start()
                else:
                    self.status = "Czekam na Spotify (aplikacja na tym komputerze)..."
            new_key = (lyrics[0], self.cfg["margin"], self.cfg["whole"], self.cfg["mild"], self.cfg["custom_words"])
            if new_key != key:
                key = new_key
                spans = plan(lyrics[0], core.build_matcher(new_key[3], new_key[4]), new_key[1], new_key[2]) if lyrics[0] else []
            p = clock.position() - self.cfg["offset"]
            if song and clock.playing and any(a <= p < b for a, b in spans):
                muter.start(self.cfg["effect"])
            elif muter.active:
                muter.stop()
            tick += 1
            await asyncio.sleep(0.03)

    def _api(self, clock):
        try:
            before = clock.now()
            code, body = self.sp._get(f"{self.sp.API}/me/player?additional_types=track")
            if code != 200:
                return None
            o = core.json.loads(body)
            t = self.sp._track(o.get("item"))
            if not t or (o.get("device") or {}).get("type") != "Computer":
                return None
            clock.sync(o.get("progress_ms") or 0, bool(o.get("is_playing")), (before + clock.now()) / 2)
            self.note = ""
            return (t.title, t.artist, t.duration)
        except (core.SpotifyError, OSError) as e:
            self.note = f"· {e}"
            return None

    def _load(self, song, box):
        self.status = f"Szukam tekstu: {song[0]}"
        for attempt in range(3):
            try:
                box[0], note = synced_lyrics(*song)
            except (OSError, ValueError) as e:
                self.status = f"{song[0]}: nie udało się pobrać tekstu ({e}). Próbuję ponownie."
                time.sleep(5)
                continue
            self.status = f"Pilnuję: {song[0]}. {note}" if box[0] else f"{song[0]}: {note} - nic nie wyciszam."
            return
