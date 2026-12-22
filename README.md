# Bleep

Android app that finds profanity in songs.

- **Spotify Web API** (login with PKCE): what is playing now, your playlists, liked songs, the `explicit` flag.
- **LRCLIB** (lrclib.net, free, no key): the lyrics. Spotify's API does not expose lyrics.
- Profanity list (Polish + English) with prefix matching, editable in Settings.

## Setup

1. https://developer.spotify.com/dashboard -> Create app, enable **Web API**.
2. Add Redirect URI: `bleep://callback`
3. Copy the **Client ID**, paste it in the app: *Ustawienia -> Client ID*, then *Zaloguj ze Spotify*.

Spotify requires the app owner to have Premium, and other accounts must be added under *User Management*.

The *Szukaj* tab works without any login.

## Build

GitHub Actions builds `Bleep.apk` and `Bleep-source.zip` on every push to `main` and attaches them to a Release.
Locally: open in Android Studio, or `gradle assembleDebug`.

## Windows (.exe)

`desktop/` holds the PC version (Python + tkinter, packed with PyInstaller). Download `Bleep.exe` from the latest
`win-*` Release. Spotify Redirect URI for it: `http://127.0.0.1:8888/callback` (add it next to the Android one).
The Szukaj tab uses Deezer's public API for popular songs, as-you-type hints and covers (no login needed).

## 1.2.0

- Five colour palettes (Settings), matching app icon. On Windows the window/taskbar icon follows the palette;
  the icon of the `.exe` file itself stays the default one.
- "Show full text" view with highlighted words.
- Version numbers: edit `VERSION` (Android) and `VERSION` in `desktop/bleep_core.py`; build numbers come from CI.
