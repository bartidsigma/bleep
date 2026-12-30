"""Bleep core: profanity detection, LRCLIB lyrics client, Spotify client. No GUI code here,
so it can be tested without a display (the GUI lives in bleep.py)."""
import base64
import hashlib
import json
import os
import secrets
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer

VERSION = "1.4.6"
try:  # written by the CI workflow just before packaging
    from _build import BUILD
except ImportError:
    BUILD = 0

# Same order as in the Android app.
PALETTES = [
    {"name": "Limonka", "bg": "#0B0B0F", "card": "#15151C", "card2": "#22222D", "primary": "#C6FF3D"},
    {"name": "Fiolet", "bg": "#0D0A14", "card": "#171221", "card2": "#241C33", "primary": "#B388FF"},
    {"name": "Ocean", "bg": "#08101A", "card": "#0F1B2A", "card2": "#18293D", "primary": "#2DD4FF"},
    {"name": "Słońce", "bg": "#120C08", "card": "#1D140D", "card2": "#2D2016", "primary": "#FFA62B"},
    {"name": "Róż", "bg": "#140A10", "card": "#201119", "card2": "#321A28", "primary": "#FF6FB5"},
]
# A Spotify Client ID is a public identifier (PKCE uses no secret), so shipping it as a default is safe.
DEFAULT_CLIENT_ID = "e87c4af37c3546549611482d2026f9dc"

REDIRECT_PORT = 8888
# Spotify allows plain http only for loopback addresses (127.0.0.1), which is exactly what a desktop app needs.
REDIRECT = f"http://127.0.0.1:{REDIRECT_PORT}/callback"
SCOPES = ("user-read-currently-playing user-read-playback-state "
          "playlist-read-private playlist-read-collaborative user-library-read user-modify-playback-state")
UA = "Bleep/1.0 (https://github.com/bartidsigma/bleep)"

# ------------------------------------------------------------------ settings

CFG_DIR = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Bleep")
CFG_FILE = os.path.join(CFG_DIR, "settings.json")
DEFAULTS = {"effect": "beep", "offset": 0, "margin": 250, "whole": False, "saved_volume": -1,
            "client_id": DEFAULT_CLIENT_ID, "palette": 0, "mild": True, "censor": True, "custom_words": "",
            "access": "", "refresh": "", "expires": 0}


class Settings:
    def __init__(self):
        self.data = dict(DEFAULTS)
        try:
            with open(CFG_FILE, "r", encoding="utf-8") as f:
                self.data.update(json.load(f))
        except (OSError, ValueError):
            pass

    def __getitem__(self, k):
        return self.data[k]

    def __setitem__(self, k, v):
        self.data[k] = v
        self.save()

    def save(self):
        try:
            os.makedirs(CFG_DIR, exist_ok=True)
            with open(CFG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f)
        except OSError:
            pass

    @property
    def logged_in(self):
        return bool(self.data["refresh"])

    def clear_tokens(self):
        self.data.update({"access": "", "refresh": "", "expires": 0})
        self.save()


# ------------------------------------------------------------------ models

@dataclass
class Track:
    id: str
    title: str
    artist: str
    album: str = ""
    duration: int = 0
    explicit: bool = False
    cover: str = ""  # URL of the album cover (used by the GUI)


PENDING, CLEAN, PROFANE, NO_LYRICS, INSTRUMENTAL, ERROR = (
    "PENDING", "CLEAN", "PROFANE", "NO_LYRICS", "INSTRUMENTAL", "ERROR")


@dataclass
class Report:
    track: Track
    verdict: str = PENDING
    count: int = 0
    words: dict = field(default_factory=dict)
    lines: list = field(default_factory=list)  # (text, [(start, end), ...]) with end exclusive
    note: str = ""
    full: list = field(default_factory=list)  # every lyrics line, same shape as `lines`


# ------------------------------------------------------------------ profanity

# A swear root can take prefixes (wkurwiony, niewyjebany, powkurwiali), so the forms are generated.
PL_PREFIXES = ["", "za", "wy", "po", "na", "od", "ode", "do", "roz", "roze", "u", "prze", "przy", "przed", "nad",
               "ob", "o", "w", "we", "s", "z", "pod", "pode"]
PL_ROOTS = ["kurw", "jeb", "pierd", "chuj", "huj", "pizd"]
OUTER = ["", "nie", "naj", "po"]

# Entries ending in "*" match any word STARTING with them; the rest must match the whole word.
STRONG = [f"{o}{p}{r}*" for o in OUTER for p in PL_PREFIXES for r in PL_ROOTS]
STRONG += [f"{o}{p}sra*" for o in OUTER for p in PL_PREFIXES if p]
STRONG += [
    "japierd*", "kurv*", "qrw*", "suke", "sukami", "sukom", "ciota", "cioto", "cioty", "gownian*", "gowni*",
    "gowienk*", "clusterfuck*", "mindfuck*", "dumbfuck*", "unfuck*", "fuk", "fukin", "dumbass*", "jackass*",
    "smartass*",
    "kurw*", "skurw*", "kurewsk*", "skurwysyn*", "chuj*", "huj*", "pizd*", "cwel*", "dziwk*",
    "kutas*", "fiut*", "gowno*", "gowniar*", "ciul*", "sukinsyn*", "suka", "suki",
    "cipa", "cipe", "cipy", "cipka", "cipki", "zasran*", "wysran*", "srac", "sral", "sraj", "sranie",
    "fuck*", "motherfuck*", "shit*", "bullshit*", "dipshit*", "horseshit*", "bitch*", "bastard*",
    "cunt*", "asshole*", "arsehole*", "dickhead*", "dick", "dicks", "cock", "cocks", "cocksuck*",
    "pussy", "pussies", "whore*", "slut*", "nigga*", "nigger*", "faggot*", "fag", "twat",
    "wank*", "prick", "tits", "titties", "bollocks", "jizz*",
]
MILD = [
    "dupa", "dupe", "dupy", "dupie", "dupek", "dupki", "kurde", "kurna", "kurcze", "psiakrew",
    "cholera", "cholern*", "szlag*", "szmat*", "wkurz*", "zadupi*", "dupsk*",
    "damn*", "dammit", "goddamn*", "hell", "crap*", "ass", "asses", "piss*", "douche*", "bloody",
]


def fold(s: str) -> str:
    """Lower-case + strip diacritics, one character at a time, so the result has the SAME length
    as the input. That lets match positions map straight back onto the original text."""
    out = []
    for ch in s:
        if ch in "łŁ":
            out.append("l")
            continue
        base = unicodedata.normalize("NFD", ch)[0]
        low = base.lower()
        out.append(low if len(low) == 1 else base)
    return "".join(out)


def mask(word: str) -> str:
    return "*" if len(word) <= 1 else word[0] + "*" * (len(word) - 1)


class Matcher:
    def __init__(self, entries):
        self.exact = set()
        self.prefixes = []
        for e in entries:
            f = fold(e.strip())
            letters = "".join(c for c in f if "a" <= c <= "z")
            if not letters:
                continue
            if f.endswith("*"):
                self.prefixes.append(letters)
            else:
                self.exact.add(letters)

    def matches(self, token: str) -> bool:
        if token in self.exact:
            return True
        return any(token.startswith(p) for p in self.prefixes)


def build_matcher(include_mild: bool, custom_words: str) -> Matcher:
    entries = list(STRONG)
    if include_mild:
        entries += MILD
    entries += custom_words.splitlines()
    return Matcher(entries)


def _tokens(s: str):
    start = None
    for i, c in enumerate(s):
        if "a" <= c <= "z":
            if start is None:
                start = i
        elif start is not None:
            yield start, i
            start = None
    if start is not None:
        yield start, len(s)


def scan(lyrics: str, matcher: Matcher):
    words, lines, full, total = {}, [], [], 0
    for raw in lyrics.splitlines():
        line = raw.strip()
        if not line:
            if full and full[-1][0]:  # one blank line between verses in the full-text view
                full.append(("", []))
            continue
        folded = fold(line)
        ranges = []
        for a, b in _tokens(folded):
            w = folded[a:b]
            if matcher.matches(w):
                ranges.append((a, b))
                total += 1
                words[w] = words.get(w, 0) + 1
        if ranges:
            lines.append((line, ranges))
        full.append((line, ranges))
    return total, words, lines, full


# ------------------------------------------------------------------ LRCLIB (lyrics)

_lyrics_cache = {}


def _http_json(url, headers=None, data=None, timeout=20):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace"), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace"), e.headers


def _lrc_text(o):
    plain, synced = o.get("plainLyrics"), o.get("syncedLyrics")
    if plain and plain.strip():
        return plain
    if synced and synced.strip():
        import re
        return re.sub(r"\[\d+:\d+(?:[.:]\d+)?]\s*", "", synced)
    return None


def _clean_title(t):
    import re
    c = re.sub(r"\s*[(\[][^)\]]*[)\]]", "", t)
    c = re.sub(r"\s+[-–—]\s+(remaster|remastered|live|radio|single|mono|stereo|version|edit|bonus|deluxe|\d{4}).*",
               "", c, flags=re.I)
    return c.strip() or t


def _main_artist(a):
    import re
    return re.split(r",| feat\.| ft\.| & | x ", a)[0].strip() or a


def fetch_lyrics(track: Track):
    """Returns ('found', text) | ('instrumental', None) | ('notfound', None) | ('error', message)."""
    key = (fold(track.artist), fold(track.title), track.duration)
    if key in _lyrics_cache:
        return _lyrics_cache[key]
    try:
        res = _lookup(track)
    except (urllib.error.URLError, OSError):
        return ("error", "Brak połączenia z LRCLIB")
    except Exception as e:  # keep the UI alive whatever the server sends back
        return ("error", f"Błąd odczytu tekstu: {e}")
    _lyrics_cache[key] = res
    return res


def _lookup(t: Track):
    q = {"track_name": t.title, "artist_name": t.artist}
    if t.album:
        q["album_name"] = t.album
    if t.duration > 0:
        q["duration"] = str(t.duration)
    code, body, _ = _http_json("https://lrclib.net/api/get?" + urllib.parse.urlencode(q))
    if code == 200:
        o = json.loads(body)
        text = _lrc_text(o)
        if text:
            return ("found", text)
        if o.get("instrumental"):
            return ("instrumental", None)

    title, artist = _clean_title(t.title), _main_artist(t.artist)
    cands = _search({"track_name": title, "artist_name": artist}) or _search({"q": f"{artist} {title}"})
    if not cands:
        return ("notfound", None)
    best = min(cands, key=lambda o: abs(int(o.get("duration") or 0) - t.duration)) if t.duration > 0 else cands[0]
    if t.duration > 0 and abs(int(best.get("duration") or 0) - t.duration) > 20:
        return ("notfound", None)
    text = _lrc_text(best)
    if text:
        return ("found", text)
    return ("instrumental", None) if best.get("instrumental") else ("notfound", None)


def _search(params):
    code, body, _ = _http_json("https://lrclib.net/api/search?" + urllib.parse.urlencode(params))
    if code != 200:
        return []
    out = []
    for o in json.loads(body):
        if _lrc_text(o) or o.get("instrumental"):
            out.append(o)
    return out


def analyze(track: Track, matcher: Matcher) -> Report:
    kind, payload = fetch_lyrics(track)
    if kind == "found":
        total, words, lines, full = scan(payload, matcher)
        return Report(track, PROFANE if total else CLEAN, total, words, lines, full=full)
    if kind == "instrumental":
        return Report(track, INSTRUMENTAL)
    if kind == "notfound":
        return Report(track, NO_LYRICS)
    return Report(track, ERROR, note=payload)


# ------------------------------------------------------------------ Spotify

class SpotifyError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class _CallbackHandler(BaseHTTPRequestHandler):
    result = None

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404)
            self.end_headers()
            return
        _CallbackHandler.result = urllib.parse.parse_qs(parsed.query)
        page = ("<html><body style='background:#0B0B0F;color:#EDEDF2;font-family:Segoe UI,sans-serif;"
                "text-align:center;padding-top:80px'><h1 style='color:#C6FF3D'>Bleep</h1>"
                "<p>Zalogowano. Możesz zamknąć tę kartę i wrócić do aplikacji.</p></body></html>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode("utf-8"))

    def log_message(self, *args):  # silence console logging
        pass


class Spotify:
    API = "https://api.spotify.com/v1"
    TOKEN_URL = "https://accounts.spotify.com/api/token"

    def __init__(self, settings: Settings):
        self.s = settings
        self._lock = threading.Lock()

    # --- login (PKCE: no client secret needed, safe for a program that runs on the user's PC) ---
    def login(self, open_browser, timeout=180):
        """Blocks until the browser redirects back. Returns an error message or None."""
        import webbrowser
        cid = self.s["client_id"].strip()
        if not cid:
            return "Najpierw wpisz Client ID."
        verifier = secrets.token_urlsafe(64)[:96]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(12)
        url = "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
            "client_id": cid, "response_type": "code", "redirect_uri": REDIRECT,
            "code_challenge_method": "S256", "code_challenge": challenge, "state": state, "scope": SCOPES})
        _CallbackHandler.result = None
        try:
            server = HTTPServer(("127.0.0.1", REDIRECT_PORT), _CallbackHandler)
        except OSError:
            return f"Port {REDIRECT_PORT} jest zajęty - zamknij program, który go używa, i spróbuj ponownie."
        server.timeout = 1
        try:
            (open_browser or webbrowser.open)(url)
            deadline = time.time() + timeout
            while _CallbackHandler.result is None and time.time() < deadline:
                server.handle_request()
        finally:
            server.server_close()
        res = _CallbackHandler.result
        if res is None:
            return "Minął czas na zalogowanie."
        if "error" in res:
            return "Spotify odrzucił logowanie: " + res["error"][0]
        if res.get("state", [""])[0] != state or "code" not in res:
            return "Niepoprawna odpowiedź Spotify - spróbuj ponownie."
        code, body, _ = _http_json(self.TOKEN_URL, data=urllib.parse.urlencode({
            "grant_type": "authorization_code", "code": res["code"][0], "redirect_uri": REDIRECT,
            "client_id": cid, "code_verifier": verifier}).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"})
        if code != 200:
            return f"Nie udało się pobrać tokenu ({code}): {body[:150]}"
        self._save(json.loads(body), "")
        return None

    def _save(self, o, old_refresh):
        self.s.data["access"] = o["access_token"]
        self.s.data["expires"] = time.time() + int(o.get("expires_in", 3600))
        self.s.data["refresh"] = o.get("refresh_token") or old_refresh
        self.s.save()

    def token(self):
        with self._lock:
            if self.s["access"] and time.time() < self.s["expires"] - 60:
                return self.s["access"]
            if not self.s["refresh"] or not self.s["client_id"].strip():
                return None
            try:
                code, body, _ = _http_json(self.TOKEN_URL, data=urllib.parse.urlencode({
                    "grant_type": "refresh_token", "refresh_token": self.s["refresh"],
                    "client_id": self.s["client_id"].strip()}).encode(),
                    headers={"Content-Type": "application/x-www-form-urlencoded"})
            except OSError:
                return None
            if code == 200:
                self._save(json.loads(body), self.s["refresh"])
                return self.s["access"]
            if code in (400, 401):
                self.s.clear_tokens()
            return None

    # --- API ---
    def _get(self, url):
        tok = self.token()
        if not tok:
            raise SpotifyError(401, "Sesja Spotify wygasła - zaloguj się ponownie w Ustawieniach.")
        code, body = 0, ""
        for _ in range(4):
            code, body, headers = _http_json(url, headers={"Authorization": "Bearer " + tok})
            if code != 429:
                break
            time.sleep(min(int(headers.get("Retry-After") or 2), 10))
        return code, body

    @staticmethod
    def _ok(code, body):
        if 200 <= code < 300:
            return
        try:
            api = json.loads(body).get("error", {}).get("message", "")
        except (ValueError, AttributeError):
            api = ""
        msgs = {
            401: "Sesja Spotify wygasła - zaloguj się ponownie w Ustawieniach.",
            403: "Spotify odmówił dostępu (403). Konto właściciela aplikacji musi mieć Premium, a Twoje konto "
                 "musi być dodane w User Management w Dashboardzie. " + api,
            429: "Spotify: za dużo zapytań, spróbuj za chwilę.",
        }
        raise SpotifyError(code, msgs.get(code, f"Spotify: błąd {code} {api}").strip())

    @staticmethod
    def _track(item):
        if not item:
            return None
        tid = item.get("id") or item.get("uri")
        name = item.get("name")
        if not tid or not name:
            return None
        if item.get("type") not in (None, "track"):
            return None
        artists = ", ".join(a.get("name", "") for a in item.get("artists", []) if a.get("name"))
        imgs = (item.get("album") or {}).get("images") or []
        return Track(tid, name, artists, (item.get("album") or {}).get("name") or "",
                     int(item.get("duration_ms") or 0) // 1000, bool(item.get("explicit")),
                     imgs[min(1, len(imgs) - 1)].get("url", "") if imgs else "")

    def play(self, track, queue=False):
        """Start a song through the Web API (needs Premium, a login made with 1.4.4+ and Spotify open).
        Returns True if Spotify accepted it."""
        tid = track.id if len(track.id) == 22 and track.id.isalnum() else None
        if not tid:  # a Deezer result: find the same song on Spotify first
            code, body = self._get(f"{self.API}/search?type=track&limit=1&q=" +
                                   urllib.parse.quote(f"{track.title} {track.artist}"))
            items = json.loads(body).get("tracks", {}).get("items", []) if code == 200 else []
            if not items:
                return False
            tid = items[0]["id"]
        if queue:
            return self.control("queue?uri=" + urllib.parse.quote("spotify:track:" + tid, safe=""), "POST")
        req = urllib.request.Request(f"{self.API}/me/player/play", method="PUT",
                                     data=json.dumps({"uris": [f"spotify:track:{tid}"]}).encode(),
                                     headers={"Authorization": f"Bearer {self.token()}",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10):
                return True
        except urllib.error.HTTPError:
            return False

    def control(self, path, method="PUT"):
        req = urllib.request.Request(f"{self.API}/me/player/{path}", method=method, data=b"",
                                     headers={"Authorization": f"Bearer {self.token()}"})
        with urllib.request.urlopen(req, timeout=10) as response:
            return 200 <= response.status < 300

    def playback_state(self):
        code, body = self._get(f"{self.API}/me/player")
        if code == 204:
            return None
        self._ok(code, body)
        return json.loads(body)

    def current(self):
        code, body = self._get(f"{self.API}/me/player/currently-playing?additional_types=track")
        if code == 204 or not body.strip():
            return None
        self._ok(code, body)
        return self._track(json.loads(body).get("item"))

    def playlists(self):
        out, url, guard = [], f"{self.API}/me/playlists?limit=50", 0
        while url and guard < 10:
            guard += 1
            code, body = self._get(url)
            self._ok(code, body)
            o = json.loads(body)
            for p in o.get("items") or []:
                if not p or not p.get("id"):
                    continue
                # Since Feb 2026 the track reference is called "items"; older responses say "tracks".
                ref = p.get("items") if isinstance(p.get("items"), dict) else (p.get("tracks") or {})
                out.append({"id": p["id"], "name": p.get("name") or "Playlista", "total": ref.get("total", 0)})
            url = o.get("next")
        return out

    def _paged(self, first, fallback, limit):
        out, url, is_first, guard = [], first, True, 0
        while url and len(out) < limit and guard < 20:
            guard += 1
            code, body = self._get(url)
            if is_first and code == 404 and fallback:
                code, body = self._get(fallback)
            is_first = False
            self._ok(code, body)
            o = json.loads(body)
            for e in o.get("items") or []:
                t = self._track((e or {}).get("item") or (e or {}).get("track"))
                if t:
                    out.append(t)
            url = o.get("next")
        return out[:limit]

    def playlist_tracks(self, pid, limit=300):
        return self._paged(f"{self.API}/playlists/{pid}/items?limit=50&additional_types=track",
                           f"{self.API}/playlists/{pid}/tracks?limit=50", limit)

    def saved_tracks(self, limit=300):
        return self._paged(f"{self.API}/me/tracks?limit=50", None, limit)


# ------------------------------------------------------------------ Deezer (suggestions + covers)
# Deezer's public API needs no key and no login, and returns tracks ranked by popularity
# together with album covers. That is what powers "top songs of an artist" and as-you-type hints.

def fetch_bytes(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _dz(path, params):
    code, body, _ = _http_json("https://api.deezer.com" + path + "?" + urllib.parse.urlencode(params), timeout=15)
    if code != 200:
        return {}
    try:
        o = json.loads(body)
    except ValueError:
        return {}
    return {} if not isinstance(o, dict) or "error" in o else o


def _dz_track(o):
    if not o or not o.get("id") or not o.get("title"):
        return None
    alb, art = o.get("album") or {}, o.get("artist") or {}
    cover = alb.get("cover_medium") or alb.get("cover_small") or alb.get("cover") or art.get("picture_medium") or ""
    return Track("dz%s" % o["id"], o["title"], art.get("name", ""), alb.get("title", ""),
                 int(o.get("duration") or 0), bool(o.get("explicit_lyrics")), cover)


def _dedupe(tracks):
    seen, out = set(), []
    for t in tracks:
        if t is None:
            continue
        k = (fold(t.title), fold(t.artist))
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out


def top_tracks(artist_name, limit=25):
    """Most popular songs of the best-matching artist. Returns (artist name, [Track])."""
    data = _dz("/search/artist", {"q": artist_name, "limit": 1}).get("data") or []
    if not data:
        return "", []
    a = data[0]
    top = _dz(f"/artist/{a['id']}/top", {"limit": limit}).get("data") or []
    return a.get("name", ""), _dedupe([_dz_track(x) for x in top])


def suggest_tracks(artist, title, limit=15):
    """As-you-type hints for a half-typed title (optionally narrowed by the artist field)."""
    q = f"{artist} {title}".strip()
    data = (_dz("/search/autocomplete", {"q": q, "limit": limit}).get("tracks") or {}).get("data") or []
    if not data:
        data = _dz("/search", {"q": q, "limit": limit}).get("data") or []
    tracks = _dedupe([_dz_track(x) for x in data])
    if artist:
        fa = fold(artist)
        tracks.sort(key=lambda t: 0 if fa in fold(t.artist) else 1)  # stable: keeps Deezer's ranking inside each group
    return tracks
