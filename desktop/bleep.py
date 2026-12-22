"""Bleep for Windows: finds profanity in songs (Spotify + LRCLIB lyrics, Deezer hints and covers).

GUI notes: Tk has no rounded widgets or themes of its own, so Pill and Btn draw themselves on a Canvas,
and every colour is a module global that apply_palette() swaps before the window is rebuilt.
"""
import io
import queue
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

import bleep_core as core
from bleep_core import Report, Track

FONT = "Segoe UI"
RED, GREEN, AMBER = "#FF3B4A", "#3DDC97", "#FFB84D"  # meaning colours, same in every palette
TEXT, MUTED = "#EDEDF2", "#8A8A99"
BG = CARD = CARD2 = ACCENT = "#000000"  # filled by apply_palette()
FILTERS = ["Wszystkie", "Z przekleństwami", "Czyste", "Bez tekstu"]
TABS = ["Teraz", "Playlisty", "Szukaj", "Ustawienia"]
VERSION_LINE = f"Bleep v{core.VERSION} (build {core.BUILD})"


def apply_palette(index):
    global BG, CARD, CARD2, ACCENT
    p = core.PALETTES[index % len(core.PALETTES)]
    BG, CARD, CARD2, ACCENT = p["bg"], p["card"], p["card2"], p["primary"]


def shade(color, amount):
    """Mix a #RRGGBB colour towards white (amount 0..1), used for hover effects."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(int(c + (255 - c) * amount) for c in (r, g, b))


def make_icon(size):
    """The app icon (sound wave crossed by a censor bar) drawn in the current palette."""
    s = 512
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=110, fill=BG)
    for cx, (y0, y1) in zip((130, 193, 256, 319, 382), ((215, 297), (180, 332), (140, 372), (180, 332), (215, 297))):
        d.rounded_rectangle((cx - 15, y0, cx + 15, y1), radius=15, fill=ACCENT)
    bar = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(bar).rounded_rectangle((70, 225, 442, 287), radius=8, fill=RED)
    img.alpha_composite(bar.rotate(14, resample=Image.BICUBIC, center=(256, 256)))
    return img.resize((size, size), Image.LANCZOS)


def badge_for(r):
    if r.verdict == core.PROFANE:
        return f"BLEEP x{r.count}", RED
    return {core.CLEAN: ("CZYSTE", GREEN), core.NO_LYRICS: ("BRAK TEKSTU", MUTED),
            core.INSTRUMENTAL: ("INSTRUMENTAL", MUTED), core.ERROR: ("BŁĄD", AMBER),
            core.PENDING: ("SKANUJĘ", ACCENT)}[r.verdict]


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(pts, smooth=True, **kw)


class Pill(tk.Canvas):
    """Small rounded badge."""

    def __init__(self, master, text="", color=None):
        super().__init__(master, highlightthickness=0, bd=0, bg=master["bg"], width=1, height=1)
        self.font = tkfont.Font(family=FONT, size=9, weight="bold")
        self.set(text, color or ACCENT)

    def set(self, text, color):
        self.delete("all")
        if not text:
            self.configure(width=1, height=1)
            return
        w, h = self.font.measure(text) + 24, self.font.metrics("linespace") + 8
        self.configure(width=w, height=h)
        round_rect(self, 1, 1, w - 1, h - 1, h // 2, fill=CARD2)
        self.create_text(w // 2, h // 2, text=text, fill=color, font=self.font)


class Btn(tk.Canvas):
    """Rounded button with a hover effect."""

    def __init__(self, master, text, command, primary=True):
        super().__init__(master, highlightthickness=0, bd=0, bg=master["bg"], cursor="hand2")
        self.font = tkfont.Font(family=FONT, size=10, weight="bold")
        self.command, self.primary = command, primary
        self.text = text
        self.draw(False)
        self.bind("<Enter>", lambda e: self.draw(True))
        self.bind("<Leave>", lambda e: self.draw(False))
        self.bind("<ButtonRelease-1>", lambda e: self.command())

    def set_text(self, text):
        self.text = text
        self.draw(False)

    def draw(self, hover):
        w, h = self.font.measure(self.text) + 36, self.font.metrics("linespace") + 16
        self.configure(width=w, height=h)
        self.delete("all")
        base = ACCENT if self.primary else CARD2
        round_rect(self, 1, 1, w - 1, h - 1, 14, fill=shade(base, 0.2 if self.primary else 0.08) if hover else base)
        self.create_text(w // 2, h // 2, text=self.text, fill="#101014" if self.primary else TEXT, font=self.font)


def card(master):
    return tk.Frame(master, bg=CARD, highlightthickness=1, highlightbackground=CARD2, highlightcolor=CARD2)


def label(master, text="", fg=None, size=10, bold=False, **kw):
    return tk.Label(master, text=text, bg=master["bg"], fg=fg or TEXT,
                    font=(FONT, size, "bold") if bold else (FONT, size), **kw)


def entry(master, var):
    return tk.Entry(master, textvariable=var, bg=CARD2, fg="white", insertbackground=ACCENT, relief="flat",
                    font=(FONT, 11), highlightthickness=1, highlightbackground=CARD2, highlightcolor=ACCENT)


class ResultView(tk.Frame):
    """Shows one Report: cover, badge, bleeped words, matching lines and optionally the whole lyrics."""

    def __init__(self, master, app, height=12):
        super().__init__(master, bg=CARD, highlightthickness=1, highlightbackground=CARD2)
        self.app, self.report, self.full = app, None, False
        top = tk.Frame(self, bg=CARD)
        top.pack(fill="x", padx=16, pady=(14, 4))
        self.cover = tk.Label(top, bg=CARD)
        self.cover.pack(side="left", padx=(0, 14))
        self.badge = Pill(top)
        self.badge.pack(side="right", anchor="n")
        names = tk.Frame(top, bg=CARD)
        names.pack(side="left", fill="x", expand=True)
        self.title = label(names, fg="white", size=15, bold=True, anchor="w")
        self.title.pack(fill="x")
        self.artist = label(names, fg=MUTED, anchor="w")
        self.artist.pack(fill="x")
        self.toggle = label(names, fg=ACCENT, bold=True, anchor="w", cursor="hand2")
        self.toggle.pack(fill="x", pady=(2, 0))
        self.toggle.bind("<Button-1>", lambda e: self._toggle_full())

        body = tk.Frame(self, bg=CARD)
        body.pack(fill="both", expand=True, padx=2, pady=(0, 2))
        self.text = tk.Text(body, bg=CARD, fg=TEXT, relief="flat", wrap="word", height=height, padx=14, pady=8,
                            font=(FONT, 10), highlightthickness=0, state="disabled", cursor="arrow", width=20)
        sb = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        for tag, color in (("muted", MUTED), ("good", GREEN), ("warn", AMBER)):
            self.text.tag_configure(tag, foreground=color)
        self.text.tag_configure("hit", foreground=RED, font=(FONT, 10, "bold"))
        self.text.tag_configure("chip", foreground=RED, font=(FONT, 11, "bold"))

    def _toggle_full(self):
        self.full = not self.full
        self.render()

    def show(self, r):
        new_id = r.track.id if r else None
        old_id = self.report.track.id if self.report else None
        if new_id != old_id:
            self.full = False
            self.cover.config(image="")
            self.cover.image = None
        self.report = r
        if r and r.track.cover:
            self.app.load_image(r.track.cover, 72, lambda img, tid=new_id: self._apply_cover(tid, img))
        self.render()

    def _apply_cover(self, tid, img):
        if self.report and self.report.track.id == tid:
            self.cover.config(image=img)
            self.cover.image = img  # Tk does not keep its own reference to images

    def _put(self, s, tag=None):
        if tag:
            self.text.insert("end", s, tag)
        else:
            self.text.insert("end", s)

    def _put_line(self, text, ranges, censor):
        pos = 0
        for a, b in ranges:
            self._put(text[pos:a])
            w = text[a:b]
            self._put(core.mask(w) if censor else w, "hit")  # mask keeps the length
            pos = b
        self._put(text[pos:] + "\n")

    def render(self):
        t, r = self.text, self.report
        t.configure(state="normal")
        t.delete("1.0", "end")
        self.toggle.config(text="")
        if r is None:
            self.title.config(text="")
            self.artist.config(text="")
            self.badge.set("", MUTED)
            t.configure(state="disabled")
            return
        censor = self.app.cfg["censor"]
        self.title.config(text=r.track.title)
        self.artist.config(text=r.track.artist)
        self.badge.set(*badge_for(r))
        if r.full:
            self.toggle.config(text="‹ Pokaż tylko przekleństwa" if self.full else "Pokaż cały tekst ›")

        if r.full and self.full:
            for text, ranges in r.full:
                self._put_line(text, ranges, censor)
        elif r.verdict == core.PENDING:
            self._put("Pobieram tekst i skanuję...", "muted")
        elif r.verdict in (core.PROFANE, core.CLEAN):
            if r.words:
                chips = "   ".join(f"{core.mask(w) if censor else w} x{c}"
                                   for w, c in sorted(r.words.items(), key=lambda kv: -kv[1]))
                self._put(chips + "\n\n", "chip")
                self._put("Fragmenty\n", "muted")
                for text, ranges in r.lines:
                    self._put_line(text, ranges, censor)
            else:
                self._put("Nie znaleziono przekleństw z Twojej listy.\n", "good")
                if r.track.explicit:
                    self._put("Utwór ma oznaczenie explicit, ale w tekście nic z listy nie pasuje.\n", "warn")
        elif r.verdict == core.NO_LYRICS:
            self._put("Nie ma tego tekstu w bazie LRCLIB, więc nie mogę go sprawdzić.\n", "muted")
            if r.track.explicit:
                self._put("Utwór ma oznaczenie explicit - może zawierać przekleństwa.\n", "warn")
        elif r.verdict == core.INSTRUMENTAL:
            self._put("To utwór instrumentalny.", "muted")
        else:
            self._put(r.note or "Coś poszło nie tak.", "warn")
        t.configure(state="disabled")


class SuggestionList(tk.Frame):
    """Scrollable list of songs: cover, title, artist and a live profanity badge per row."""

    def __init__(self, master, app, on_pick):
        super().__init__(master, bg=CARD, highlightthickness=1, highlightbackground=CARD2)
        self.app, self.on_pick, self.rows, self.selected = app, on_pick, [], -1
        self.blank = tk.PhotoImage(width=48, height=48)  # transparent placeholder until the cover arrives
        self.canvas = tk.Canvas(self, bg=CARD, highlightthickness=0, height=200, width=200)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=CARD)
        win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(win, width=e.width))
        self.bind_all("<MouseWheel>", self._wheel, add="+")

    def _wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return
        while w is not None:
            if w is self:
                self.canvas.yview_scroll(int(-e.delta / 120), "units")
                return
            w = w.master

    def clear(self):
        for r in self.rows:
            r["frame"].destroy()
        self.rows, self.selected = [], -1
        self.canvas.yview_moveto(0)

    def _paint(self, i, on):
        if i < len(self.rows):
            color = CARD2 if on or i == self.selected else CARD
            for w in self.rows[i]["paint"]:
                w.configure(bg=color)

    def _pick(self, i):
        old, self.selected = self.selected, i
        if old >= 0:
            self._paint(old, False)
        self._paint(i, True)
        self.on_pick(i)

    def set_items(self, reports):
        self.clear()
        for i, rep in enumerate(reports):
            fr = tk.Frame(self.inner, bg=CARD, cursor="hand2")
            fr.pack(fill="x", padx=6, pady=2)
            cover = tk.Label(fr, image=self.blank, bg=CARD2, bd=0)
            cover.pack(side="left", padx=(6, 12), pady=6)
            badge = Pill(fr, "...", ACCENT)
            badge.pack(side="right", padx=8)
            tf = tk.Frame(fr, bg=CARD)
            tf.pack(side="left", fill="x", expand=True)
            t1 = label(tf, rep.track.title, fg="white", size=11, bold=True, anchor="w")
            t1.pack(fill="x")
            t2 = label(tf, rep.track.artist, fg=MUTED, size=9, anchor="w")
            t2.pack(fill="x")
            for w in (fr, cover, tf, t1, t2, badge):
                w.bind("<Button-1>", lambda e, i=i: self._pick(i))
            fr.bind("<Enter>", lambda e, i=i: self._paint(i, True))
            fr.bind("<Leave>", lambda e, i=i: self._paint(i, False))
            self.rows.append({"frame": fr, "badge": badge, "paint": [fr, tf, t1, t2, badge]})
            if rep.track.cover:
                def put(img, c=cover):
                    try:
                        c.config(image=img)
                        c.image = img
                    except tk.TclError:
                        pass  # the row was replaced by a newer search before the cover arrived
                self.app.load_image(rep.track.cover, 48, put)

    def update_row(self, i, rep):
        if i < len(self.rows):
            text, color = badge_for(rep)
            self.rows[i]["badge"].set("..." if rep.verdict == core.PENDING else text, color)


class App(tk.Tk):
    HINT = "Wpisz wykonawcę, żeby zobaczyć jego najpopularniejsze piosenki, albo zacznij wpisywać tytuł."

    def __init__(self):
        super().__init__()
        self.title(f"Bleep {core.VERSION}")
        self.geometry("1000x820")
        self.minsize(820, 640)
        self.cfg = core.Settings()
        self.spotify = core.Spotify(self.cfg)
        self.ui_queue = queue.Queue()
        self.img_cache = {}
        self.img_pool = ThreadPoolExecutor(max_workers=4)
        self.now_report = None
        self.tab_index = 0
        self.scan_reports, self.scan_gen, self.playlists = [], 0, []
        self.sug_reports, self.sug_gen, self.sug_selected = [], 0, -1
        self._debounce = None
        self._build()
        self.after(100, self._drain)
        threading.Thread(target=self._poll_now, daemon=True).start()

    # ---- thread -> UI bridge: Tk is not thread-safe, so workers queue callables and the UI thread runs them
    def ui(self, fn, *a):
        self.ui_queue.put((fn, a))

    def _drain(self):
        try:
            while True:
                fn, a = self.ui_queue.get_nowait()
                try:
                    fn(*a)
                except tk.TclError:
                    pass  # the widget was destroyed by a palette change
        except queue.Empty:
            pass
        finally:
            self.after(100, self._drain)

    def load_image(self, url, size, cb):
        key = (url, size)
        if key in self.img_cache:
            cb(self.img_cache[key])
            return

        def work():
            try:
                im = Image.open(io.BytesIO(core.fetch_bytes(url))).convert("RGB").resize((size, size))
            except Exception:
                return
            self.ui(self._finish_image, key, im, cb)
        self.img_pool.submit(work)

    def _finish_image(self, key, im, cb):
        ph = self.img_cache.get(key) or ImageTk.PhotoImage(im)
        self.img_cache[key] = ph
        cb(ph)

    # ---- window layout
    def _style(self):
        apply_palette(self.cfg["palette"])
        self.configure(bg=BG)
        self._icon = ImageTk.PhotoImage(make_icon(64))
        self.iconphoto(True, self._icon)
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure("Vertical.TScrollbar", background=CARD2, troughcolor=CARD, bordercolor=CARD, arrowcolor=MUTED,
                     lightcolor=CARD2, darkcolor=CARD2, gripcount=0)
        st.map("Vertical.TScrollbar", background=[("active", ACCENT)])
        st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=30,
                     borderwidth=0, font=(FONT, 10))
        st.configure("Treeview.Heading", background=CARD2, foreground=TEXT, relief="flat", font=(FONT, 10, "bold"))
        st.map("Treeview", background=[("selected", CARD2)], foreground=[("selected", "white")])
        st.map("Treeview.Heading", background=[("active", CARD2)])
        st.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=CARD2, borderwidth=0,
                     lightcolor=ACCENT, darkcolor=ACCENT, thickness=6)

    def _build(self):
        self._style()
        self.playlists_loaded = False
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=24, pady=(16, 6))
        self._header_icon = ImageTk.PhotoImage(make_icon(44))
        tk.Label(head, image=self._header_icon, bg=BG).pack(side="left", padx=(0, 12))
        label(head, "ble", fg="white", size=24, bold=True, bd=0, padx=0).pack(side="left")
        tk.Label(head, text="ep", bg=ACCENT, fg="#101014", font=(FONT, 24, "bold"), bd=0, padx=2).pack(side="left")
        label(head, "wykrywacz przekleństw", fg=MUTED).pack(side="left", padx=14, pady=(10, 0))
        label(head, f"v{core.VERSION}", fg=MUTED).pack(side="right", pady=(10, 0))

        bar = tk.Frame(self, bg=BG)
        bar.pack(fill="x", padx=18)
        self.tab_widgets = []
        for i, name in enumerate(TABS):
            box = tk.Frame(bar, bg=BG, cursor="hand2")
            box.pack(side="left", padx=6)
            text = label(box, name, fg=MUTED, size=11, bold=True, padx=8, pady=6)
            text.pack()
            line = tk.Frame(box, bg=BG, height=3)
            line.pack(fill="x")
            for w in (box, text, line):
                w.bind("<Button-1>", lambda e, i=i: self.show_tab(i))
            self.tab_widgets.append((text, line))
        tk.Frame(self, bg=CARD2, height=1).pack(fill="x", padx=24)

        label(self, f"{VERSION_LINE}   ·   Spotify · LRCLIB · Deezer", fg=MUTED, size=8, anchor="w").pack(
            side="bottom", fill="x", padx=24, pady=(0, 8))
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=24, pady=12)
        self.pages = [tk.Frame(body, bg=BG) for _ in TABS]
        self._build_now(self.pages[0])
        self._build_playlists(self.pages[1])
        self._build_search(self.pages[2])
        self._build_settings(self.pages[3])
        self.show_tab(self.tab_index)

    def show_tab(self, i):
        self.tab_index = i
        for k, ((text, line), page) in enumerate(zip(self.tab_widgets, self.pages)):
            text.config(fg="white" if k == i else MUTED)
            line.config(bg=ACCENT if k == i else BG)
            page.pack_forget()
        self.pages[i].pack(fill="both", expand=True)
        if i == 0:
            self.now_report = None  # re-check immediately
        if i == 1 and self.cfg.logged_in and not self.playlists_loaded:
            self._load_playlists()

    def set_palette(self, i):
        """Colours are baked into widgets when they are created, so the simplest correct way is a rebuild."""
        self.cfg["palette"] = i
        self.scan_gen += 1
        self.sug_gen += 1
        self.scan_reports, self.sug_reports = [], []
        self.now_report = None
        if self._debounce:
            self.after_cancel(self._debounce)
            self._debounce = None
        for w in self.winfo_children():
            w.destroy()
        self._build()

    def _matcher(self):
        return core.build_matcher(self.cfg["mild"], self.cfg["custom_words"])

    # ---- tab: now playing
    def _build_now(self, f):
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x", pady=(0, 8))
        Btn(row, "Skanuj ponownie", lambda: setattr(self, "now_report", None), primary=False).pack(side="right")
        self.now_status = label(row, fg=MUTED, anchor="w", justify="left", wraplength=700)
        self.now_status.pack(side="left", fill="x", expand=True)
        self.now_view = ResultView(f, self)
        self.now_view.pack(fill="both", expand=True)
        if not self.cfg.logged_in:
            self.now_status.config(text="Zaloguj się do Spotify w Ustawieniach, żeby sprawdzać utwory na bieżąco. "
                                        "Zakładka Szukaj działa bez logowania.")

    def _status(self, text):
        self.ui(lambda: self.now_status.config(text=text))

    def _poll_now(self):
        """Background loop: ask Spotify what is playing (only while the Teraz tab is open)."""
        waited = 7.0
        while True:
            # wake every 0.5 s so "Skanuj ponownie" reacts fast, but only poll every 7 s otherwise
            if self.tab_index == 0 and self.cfg.logged_in and (waited >= 7 or self.now_report is None and waited >= 1.5):
                waited = 0.0
                try:
                    self._check_now()
                except core.SpotifyError as e:
                    self._status(str(e))
                except Exception as e:  # never let the polling thread die
                    self._status(f"Błąd sieci: {e}")
            time.sleep(0.5)
            waited += 0.5

    def _check_now(self):
        t = self.spotify.current()
        if t is None:
            self._status("Na Spotify nic teraz nie gra.")
            return
        self._status("Teraz gra:")
        cur = self.now_report
        if cur and cur.track.id == t.id and cur.verdict != core.PENDING:
            return
        self.now_report = Report(t)
        self.ui(lambda r=self.now_report: self.now_view.show(r))
        r = core.analyze(t, self._matcher())
        self.now_report = r
        self.ui(lambda r=r: self.now_view.show(r))

    # ---- tab: playlists
    def _build_playlists(self, f):
        left = card(f)
        left.pack(side="left", fill="y", padx=(0, 12))
        label(left, "Twoje playlisty", fg="white", size=11, bold=True).pack(anchor="w", padx=12, pady=(12, 6))
        Btn(left, "Skanuj zaznaczoną", self._scan_selected).pack(side="bottom", pady=(4, 12))
        Btn(left, "Odśwież listę", self._load_playlists, primary=False).pack(side="bottom", pady=4)
        self.pl_list = tk.Listbox(left, width=28, bg=CARD, fg=TEXT, relief="flat", highlightthickness=0, bd=0,
                                  selectbackground=ACCENT, selectforeground="#101014", font=(FONT, 10),
                                  activestyle="none", exportselection=False)
        self.pl_list.pack(fill="both", expand=True, padx=8)
        self.pl_list.bind("<Double-Button-1>", lambda e: self._scan_selected())

        right = tk.Frame(f, bg=BG)
        right.pack(side="left", fill="both", expand=True)
        self.scan_label = label(right, "Wybierz playlistę i kliknij »Skanuj«.", fg=MUTED, anchor="w")
        self.scan_label.pack(fill="x")
        self.progress = ttk.Progressbar(right, mode="determinate")
        self.progress.pack(fill="x", pady=6)
        self.filter_var = tk.StringVar(value=FILTERS[0])
        chips = tk.Frame(right, bg=BG)
        chips.pack(fill="x")
        for name in FILTERS:
            tk.Radiobutton(chips, text=name, value=name, variable=self.filter_var, command=self._refill_tree,
                           indicatoron=False, bg=CARD2, fg=MUTED, selectcolor=CARD, activebackground=CARD2,
                           activeforeground="white", relief="flat", offrelief="flat", overrelief="flat",
                           padx=12, pady=4, font=(FONT, 9, "bold"), bd=2).pack(side="left", padx=(0, 6))
        self.tree = ttk.Treeview(right, columns=("title", "artist", "verdict"), show="headings", height=7)
        for c, w, h in (("title", 250, "Utwór"), ("artist", 160, "Wykonawca"), ("verdict", 110, "Wynik")):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w")
        for verdict, color in ((core.PROFANE, RED), (core.CLEAN, GREEN), (core.ERROR, AMBER), (core.PENDING, MUTED),
                               (core.NO_LYRICS, MUTED), (core.INSTRUMENTAL, MUTED)):
            self.tree.tag_configure(verdict, foreground=color)
        self.tree.pack(fill="both", expand=True, pady=6)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._tree_select())
        self.pl_view = ResultView(right, self, height=8)
        self.pl_view.pack(fill="both", expand=True)

    def _scan_status(self, text):
        self.ui(lambda: self.scan_label.config(text=text))

    def _load_playlists(self):
        if not self.cfg.logged_in:
            self.scan_label.config(text="Zaloguj się do Spotify w Ustawieniach.")
            return
        self.playlists_loaded = True
        self.scan_label.config(text="Pobieram playlisty...")

        def work():
            try:
                pls = [{"id": "liked", "name": "Polubione utwory", "total": 0}] + self.spotify.playlists()
                self.ui(self._set_playlists, pls)
            except core.SpotifyError as e:
                self._scan_status(str(e))
            except OSError:
                self._scan_status("Błąd sieci przy pobieraniu playlist.")
        threading.Thread(target=work, daemon=True).start()

    def _set_playlists(self, pls):
        self.playlists = pls
        self.pl_list.delete(0, "end")
        for p in pls:
            self.pl_list.insert("end", "  " + p["name"] + (f"  ({p['total']})" if p["total"] else ""))
        self.scan_label.config(text="Wybierz playlistę i kliknij »Skanuj«.")

    def _scan_selected(self):
        sel = self.pl_list.curselection()
        if not sel:
            return
        p = self.playlists[sel[0]]
        self.scan_gen += 1
        gen = self.scan_gen
        self.scan_reports = []
        self._refill_tree()
        self.pl_view.show(None)
        self.progress.config(value=0)
        self.scan_label.config(text=f"Pobieram utwory z: {p['name']}...")
        matcher = self._matcher()

        def work():
            try:
                tracks = self.spotify.saved_tracks() if p["id"] == "liked" else self.spotify.playlist_tracks(p["id"])
            except core.SpotifyError as e:
                self._scan_status(str(e))
                return
            except OSError:
                self._scan_status("Błąd sieci podczas skanowania.")
                return
            if gen != self.scan_gen:
                return
            self.ui(self._start_scan, gen, p["name"], [Report(t) for t in tracks])
            done, lock = [0], threading.Lock()

            def one(i):
                if gen != self.scan_gen:
                    return
                r = core.analyze(tracks[i], matcher)
                with lock:
                    done[0] += 1
                    n = done[0]
                self.ui(self._scan_result, gen, i, r, n, len(tracks))
            with ThreadPoolExecutor(max_workers=4) as pool:  # polite to a free community service
                list(pool.map(one, range(len(tracks))))
        threading.Thread(target=work, daemon=True).start()

    def _start_scan(self, gen, name, reports):
        if gen != self.scan_gen:
            return
        self.scan_reports = reports
        self.progress.config(maximum=max(len(reports), 1), value=0)
        self.scan_label.config(text=f"{name}: skanuję {len(reports)} utworów...")
        self._refill_tree()

    def _scan_result(self, gen, i, r, n, total):
        if gen != self.scan_gen or i >= len(self.scan_reports):
            return
        self.scan_reports[i] = r
        self.progress.config(value=n)
        prof = sum(1 for x in self.scan_reports if x.verdict == core.PROFANE)
        self.scan_label.config(text=f"Sprawdzono {n}/{total}   ·   z przekleństwami: {prof}")
        iid = str(i)
        if self.tree.exists(iid):
            if self._visible(r):
                self.tree.item(iid, values=self._row(r), tags=(r.verdict,))
            else:
                self.tree.delete(iid)
        elif self._visible(r):
            self._refill_tree()

    def _row(self, r):
        return (r.track.title, r.track.artist, badge_for(r)[0])

    def _visible(self, r):
        f = self.filter_var.get()
        if f == FILTERS[1]:
            return r.verdict == core.PROFANE
        if f == FILTERS[2]:
            return r.verdict == core.CLEAN
        if f == FILTERS[3]:
            return r.verdict in (core.NO_LYRICS, core.INSTRUMENTAL, core.ERROR)
        return True

    def _refill_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, r in enumerate(self.scan_reports):
            if self._visible(r):
                self.tree.insert("", "end", iid=str(i), values=self._row(r), tags=(r.verdict,))

    def _tree_select(self):
        sel = self.tree.selection()
        if sel:
            self.pl_view.show(self.scan_reports[int(sel[0])])

    # ---- tab: search, with popular songs of an artist and as-you-type hints
    def _build_search(self, f):
        top = card(f)
        top.pack(fill="x")
        top.columnconfigure(1, weight=1)
        self.s_artist, self.s_title = tk.StringVar(), tk.StringVar()
        self._suppress = False  # set while a clicked suggestion fills the fields, so it doesn't re-search
        for row, (name, var) in enumerate((("Wykonawca", self.s_artist), ("Tytuł", self.s_title))):
            label(top, name, fg=MUTED).grid(row=row, column=0, sticky="w", padx=(14, 0), pady=6)
            e = entry(top, var)
            e.grid(row=row, column=1, padx=12, pady=6, ipady=5, sticky="we")
            e.bind("<Return>", lambda ev: self._manual())
            var.trace_add("write", lambda *a: self._schedule_suggest())
        Btn(top, "Sprawdź", self._manual).grid(row=0, column=2, rowspan=2, padx=(0, 14))
        self.sug_label = label(f, self.HINT, fg=MUTED, anchor="w")
        self.sug_label.pack(fill="x", pady=(10, 4))
        split = tk.Frame(f, bg=BG)
        split.pack(fill="both", expand=True)
        split.columnconfigure(0, weight=1, uniform="half")
        split.columnconfigure(1, weight=1, uniform="half")
        split.rowconfigure(0, weight=1)
        self.sug = SuggestionList(split, self, self._pick_suggestion)
        self.sug.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.s_view = ResultView(split, self)
        self.s_view.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

    def _schedule_suggest(self):
        """Debounce: wait 450 ms after the last keystroke so we don't fire a request per letter."""
        if self._suppress:
            return
        if self._debounce:
            self.after_cancel(self._debounce)
        self._debounce = self.after(450, self._suggest)

    def _suggest(self):
        self._debounce = None
        artist, title = self.s_artist.get().strip(), self.s_title.get().strip()
        self.sug_gen += 1  # a newer search invalidates every result of the older one
        gen = self.sug_gen
        self.sug_selected = -1
        if len(artist) < 2 and len(title) < 2:
            self.sug.clear()
            self.sug_label.config(text=self.HINT)
            return
        self.sug_label.config(text="Szukam...")
        matcher = self._matcher()

        def work():
            try:
                if title:
                    tracks, head = core.suggest_tracks(artist, title), "Podpowiedzi (kliknij utwór)"
                else:
                    name, tracks = core.top_tracks(artist)
                    head = f"Najpopularniejsze utwory: {name}"
            except (OSError, ValueError):
                self.ui(self._sug_error, gen, "Nie udało się pobrać podpowiedzi - sprawdź połączenie.")
                return
            if gen != self.sug_gen:
                return
            if not tracks:
                self.ui(self._sug_error, gen, "Brak wyników.")
                return
            self.ui(self._show_suggestions, gen, head, tracks)

            def one(i):
                if gen == self.sug_gen:
                    self.ui(self._sug_report, gen, i, core.analyze(tracks[i], matcher))
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(one, range(len(tracks))))
        threading.Thread(target=work, daemon=True).start()

    def _sug_error(self, gen, msg):
        if gen == self.sug_gen:
            self.sug.clear()
            self.sug_label.config(text=msg)

    def _show_suggestions(self, gen, head, tracks):
        if gen != self.sug_gen:
            return
        self.sug_reports = [Report(t) for t in tracks]
        self.sug.set_items(self.sug_reports)
        self.sug_label.config(text=head)

    def _sug_report(self, gen, i, r):
        if gen != self.sug_gen or i >= len(self.sug_reports):
            return
        self.sug_reports[i] = r
        self.sug.update_row(i, r)
        if i == self.sug_selected:
            self.s_view.show(r)

    def _pick_suggestion(self, i):
        if i >= len(self.sug_reports):
            return
        r = self.sug_reports[i]
        self.sug_selected = i
        self._suppress = True
        self.s_artist.set(r.track.artist)
        self.s_title.set(r.track.title)
        self._suppress = False
        self.s_view.show(r)

    def _manual(self):
        title = self.s_title.get().strip()
        if not title:
            return
        t = Track("manual:" + title, title, self.s_artist.get().strip())
        self.sug_selected = -1
        self.s_view.show(Report(t))
        matcher = self._matcher()

        def work():
            r = core.analyze(t, matcher)
            self.ui(lambda: self.s_view.show(r))
        threading.Thread(target=work, daemon=True).start()

    # ---- tab: settings
    def _section(self, parent, title):
        c = card(parent)
        c.pack(fill="x", pady=(0, 10))
        label(c, title, fg="white", size=12, bold=True).pack(anchor="w", padx=16, pady=(10, 4))
        return c

    def _check(self, parent, text, key):
        var = tk.BooleanVar(value=self.cfg[key])
        tk.Checkbutton(parent, text=text, variable=var, bg=CARD, fg=TEXT, selectcolor=CARD2, activebackground=CARD,
                       activeforeground="white", font=(FONT, 10), bd=0, highlightthickness=0,
                       command=lambda: self.cfg.__setitem__(key, var.get())).pack(anchor="w", padx=12)

    def _build_settings(self, f):
        sp = self._section(f, "Spotify")
        label(sp, f"W developer.spotify.com/dashboard dodaj Redirect URI: {core.REDIRECT}\n"
                  "Spotify wymaga Premium u właściciela aplikacji.", fg=MUTED, justify="left").pack(anchor="w", padx=16)
        row = tk.Frame(sp, bg=CARD)
        row.pack(fill="x", padx=16, pady=8)
        label(row, "Client ID", fg=MUTED).pack(side="left")
        self.cid_var = tk.StringVar(value=self.cfg["client_id"])
        self.cid_var.trace_add("write", lambda *a: self.cfg.__setitem__("client_id", self.cid_var.get().strip()))
        e = entry(row, self.cid_var)
        e.configure(width=40)
        e.pack(side="left", padx=10, ipady=4)
        row2 = tk.Frame(sp, bg=CARD)
        row2.pack(fill="x", padx=16)
        Btn(row2, "Kopiuj Redirect URI", self._copy_redirect, primary=False).pack(side="left")
        self.login_btn = Btn(row2, "Wyloguj" if self.cfg.logged_in else "Zaloguj ze Spotify", self._login_or_logout)
        self.login_btn.pack(side="left", padx=10)
        self.auth_msg = label(sp, fg=AMBER, wraplength=820, justify="left")
        self.auth_msg.pack(anchor="w", padx=16, pady=(2, 6))

        look = self._section(f, "Kolory i ikona")
        swatches = tk.Frame(look, bg=CARD)
        swatches.pack(anchor="w", padx=12, pady=(0, 10))
        current = self.cfg["palette"]
        for i, p in enumerate(core.PALETTES):
            box = tk.Frame(swatches, bg=CARD, cursor="hand2")
            box.pack(side="left", padx=8)
            c = tk.Canvas(box, width=44, height=44, bg=CARD, highlightthickness=0)
            c.create_oval(2, 2, 42, 42, fill=p["primary"], outline="white" if i == current else p["bg"], width=3)
            c.pack()
            name = label(box, p["name"], fg="white" if i == current else MUTED, size=9)
            name.pack()
            for w in (box, c, name):
                # after(): finish handling the click before the clicked widget gets destroyed by the rebuild
                w.bind("<Button-1>", lambda ev, i=i: self.after(10, self.set_palette, i))

        det = self._section(f, "Wykrywanie")
        self._check(det, "Uwzględniaj łagodne słowa (damn, cholera, dupa...)", "mild")
        self._check(det, "Cenzuruj słowa w wynikach (k****)", "censor")
        label(det, "Własne słowa (jedno w linii, gwiazdka na końcu = dowolne zakończenie)", fg=MUTED).pack(
            anchor="w", padx=16, pady=(6, 2))
        words = tk.Text(det, height=3, bg=CARD2, fg="white", insertbackground=ACCENT, relief="flat",
                        font=(FONT, 10), highlightthickness=0)
        words.pack(fill="x", padx=16, pady=(0, 12))
        words.insert("1.0", self.cfg["custom_words"])
        words.bind("<KeyRelease>", lambda ev: self.cfg.__setitem__("custom_words", words.get("1.0", "end").strip("\n")))
        label(f, f"{VERSION_LINE}. Teksty: LRCLIB. Podpowiedzi i okładki: Deezer. Spotify nie udostępnia tekstów.",
              fg=MUTED, size=9).pack(anchor="w")

    def _copy_redirect(self):
        self.clipboard_clear()
        self.clipboard_append(core.REDIRECT)
        self.auth_msg.config(text="Skopiowano Redirect URI.")

    def _login_or_logout(self):
        if self.cfg.logged_in:
            self.cfg.clear_tokens()
            self.auth_msg.config(text="Wylogowano.")
            self.login_btn.set_text("Zaloguj ze Spotify")
            self.playlists, self.playlists_loaded = [], False
            return
        if not self.cfg["client_id"].strip():
            self.auth_msg.config(text="Najpierw wpisz Client ID.")
            return
        self.auth_msg.config(text="Otworzyłem przeglądarkę - zaloguj się w Spotify i zatwierdź dostęp...")

        def work():
            err = self.spotify.login(None)
            self.ui(self._login_done, err)
        threading.Thread(target=work, daemon=True).start()

    def _login_done(self, err):
        self.auth_msg.config(text=err or "Zalogowano do Spotify.")
        self.login_btn.set_text("Wyloguj" if self.cfg.logged_in else "Zaloguj ze Spotify")
        if not err:
            self.now_report = None
            self.now_status.config(text="")
            self._load_playlists()


if __name__ == "__main__":
    App().mainloop()
