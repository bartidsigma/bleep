"""CI only: does the lyrics lookup work from a real Windows machine against the real LRCLIB?"""
import live

for song in (("Lose Yourself", "Eminem", 326), ("Lose Yourself", "Eminem", 200),
             ("Bohemian Rhapsody - Remastered 2011", "Queen", 354), ("Patointeligencja", "Mata", 0)):
    try:
        lrc, note = live.synced_lyrics(*song)
        print(song, "->", f"{len(lrc.splitlines())} linii" if lrc else "BRAK", note)
    except Exception as e:
        print(song, "-> BŁĄD", repr(e))
