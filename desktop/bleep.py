"""Bleep for Windows: finds profanity in songs (Spotify + LRCLIB lyrics)."""
import io
import queue
import threading
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from tkinter import ttk

from PIL import Image, ImageTk

import bleep_core as core
from bleep_core import Report, Track

BG, CARD, CARD2 = "#0B0B0F", "#15151C", "#22222D"
LIME, RED, GREEN, AMBER = "#C6FF3D", "#FF3B4A", "#3DDC97", "#FFB84D"
TEXT, MUTED = "#EDEDF2", "#8A8A99"
FONT = "Segoe UI"

BADGE = {
    core.PROFANE: ("BLEEP", RED), core.CLEAN: ("CZYSTE", GREEN), core.NO_LYRICS: ("BRAK TEKSTU", MUTED),
    core.INSTRUMENTAL: ("INSTRUMENTAL", MUTED), core.ERROR: ("BŁĄD", AMBER), core.PENDING: ("SKANUJĘ", LIME),
}
FILTERS = ["Wszystkie", "Z przekleństwami", "Czyste", "Bez tekstu"]


def button(parent, text, command, primary=True):
    return tk.Button(parent, text=text, command=command, relief="flat", cursor="hand2",
                     bg=LIME if primary else CARD2, fg="black" if primary else TEXT,
                     activebackground="#DDFF8A" if primary else "#33333F",
                     font=(FONT, 10, "bold"), padx=14, pady=6, bd=0)


class ResultView(tk.Frame):
    """Shows one Report: title, verdict badge, bleeped words and the lines they appear in."""

    def __init__(self, master, app):
        super().__init__(master, bg=CARD)
        self.app = app
        top = tk.Frame(self, bg=CARD)
        top.pack(fill="x", padx=14, pady=(12, 0))
        self._cover_id = None
        self.cover = tk.Label(top, bg=CARD)
        self.cover.pack(side="left", padx=(0, 12))
        self.title = tk.Label(top, bg=CARD, fg="white", font=(FONT, 14, "bold"), anchor="w")
        self.title.pack(side="left", fill="x", expand=True)
        self.badge = tk.Label(top, font=(FONT, 9, "bold"), padx=10, pady=3, bg=CARD2)
        self.badge.pack(side="right")
        self.artist = tk.Label(self, bg=CARD, fg=MUTED, font=(FONT, 10), anchor="w")
        self.artist.pack(fill="x", padx=14)
        self.text = tk.Text(self, bg=CARD, fg=TEXT, relief="flat", wrap="word", height=12, padx=14, pady=10,
                            font=(FONT, 10), highlightthickness=0, state="disabled", cursor="arrow")
        self.text.pack(fill="both", expand=True)
        self.text.tag_configure("hit", foreground=RED, font=(FONT, 10, "bold"))
        self.text.tag_configure("muted", foreground=MUTED)
        self.text.tag_configure("good", foreground=GREEN)
        self.text.tag_configure("warn", foreground=AMBER)
        self.text.tag_configure("chip", foreground=RED, font=(FONT, 11, "bold"))

    def _apply_cover(self, tid, img):
        if tid == self._cover_id:
            self.cover.config(image=img)
            self.cover.image = img  # Tk does not keep its own reference to images

    def _put(self, s, tag=None):
        self.text.insert("end", s, tag) if tag else self.text.insert("end", s)

    def show(self, r):
        t = self.text
        t.configure(state="normal")
        t.delete("1.0", "end")
        if r is None:
            self._cover_id = None
            self.cover.config(image="")
            self.title.config(text="")
            self.artist.config(text="")
            self.badge.config(text="")
            t.configure(state="disabled")
            return
        censor = self.app.cfg["censor"]
        label, color = BADGE[r.verdict]
        if r.verdict == core.PROFANE:
            label = f"BLEEP x{r.count}"
        self.title.config(text=r.track.title)
        self.artist.config(text=r.track.artist)
        self._cover_id = r.track.id
        if r.track.cover:
            self.app.load_image(r.track.cover, 64, lambda img, tid=r.track.id: self._apply_cover(tid, img))
        else:
            self.cover.config(image="")
        self.badge.config(text=label, fg=color)
        if r.verdict == core.PENDING:
            self._put("Pobieram tekst i skanuję...", "muted")
        elif r.verdict in (core.PROFANE, core.CLEAN):
            if r.words:
                chips = "   ".join(f"{core.mask(w) if censor else w} x{c}"
                                   for w, c in sorted(r.words.items(), key=lambda kv: -kv[1]))
                self._put(chips + "\n\n", "chip")
                self._put("Fragmenty\n", "muted")
                for text, ranges in r.lines[:12]:
                    pos = 0
                    for a, b in ranges:
                        self._put(text[pos:a])
                        w = text[a:b]
                        self._put(core.mask(w) if censor else w, "hit")  # same length as the word
                        pos = b
                    self._put(text[pos:] + "\n")
                if len(r.lines) > 12:
                    self._put(f"... i {len(r.lines) - 12} więcej linii\n", "muted")
                if r.track.explicit:
                    self._put("\nSpotify: explicit\n", "warn")
            else:
                self._put("Nie znaleziono przekleństw z Twojej listy.\n", "good")
                if r.track.explicit:
                    self._put("Spotify oznacza ten utwór jako explicit, ale w tekście nic z listy nie pasuje.\n", "warn")
        elif r.verdict == core.NO_LYRICS:
            self._put("Nie ma tego tekstu w bazie LRCLIB, więc nie mogę go sprawdzić.\n", "muted")
            if r.track.explicit:
                self._put("Spotify oznacza ten utwór jako explicit - może zawierać przekleństwa.\n", "warn")
        elif r.verdict == core.INSTRUMENTAL:
            self._put("To utwór instrumentalny.", "muted")
        else:
            self._put(r.note or "Coś poszło nie tak.", "warn")
        t.configure(state="disabled")


class SuggestionList(tk.Frame):
    """Scrollable list of songs: cover, title, artist and a live profanity badge per row."""

    def __init__(self, master, app, on_pick):
        super().__init__(master, bg=CARD)
        self.app, self.on_pick = app, on_pick
        self.blank = tk.PhotoImage(width=48, height=48)  # transparent placeholder until the cover arrives
        self.canvas = tk.Canvas(self, bg=CARD, highlightthickness=0, height=250)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=CARD)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.bind_all("<MouseWheel>", self._wheel, add="+")
        self.rows = []

    def _inside(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except (KeyError, tk.TclError):
            return False
        while w is not None:
            if w is self:
                return True
            w = w.master
        return False

    def _wheel(self, e):
        if self._inside(e):
            self.canvas.yview_scroll(int(-e.delta / 120), "units")

    def clear(self):
        for r in self.rows:
            r["frame"].destroy()
        self.rows = []
        self.canvas.yview_moveto(0)

    def set_items(self, reports):
        self.clear()
        for i, rep in enumerate(reports):
            fr = tk.Frame(self.inner, bg=CARD, cursor="hand2")
            fr.pack(fill="x", padx=6, pady=2)
            cover = tk.Label(fr, image=self.blank, bg=CARD2)
            cover.pack(side="left", padx=(0, 10))
            tf = tk.Frame(fr, bg=CARD)
            tf.pack(side="left", fill="x", expand=True)
            t1 = tk.Label(tf, text=rep.track.title, bg=CARD, fg="white", font=(FONT, 11, "bold"), anchor="w")
            t1.pack(fill="x")
            t2 = tk.Label(tf, text=rep.track.artist, bg=CARD, fg=MUTED, font=(FONT, 9), anchor="w")
            t2.pack(fill="x")
            badge = tk.Label(fr, text="...", bg=CARD2, fg=LIME, font=(FONT, 9, "bold"), padx=10, pady=3, width=12)
            badge.pack(side="right", padx=6)
            for w in (fr, cover, tf, t1, t2, badge):
                w.bind("<Button-1>", lambda e, i=i: self.on_pick(i))
            self.rows.append({"frame": fr, "badge": badge})
            if rep.track.cover:
                def put(img, c=cover):
                    try:
                        c.config(image=img)
                        c.image = img
                    except tk.TclError:
                        pass  # the row was replaced by a newer search before the cover arrived
                self.app.load_image(rep.track.cover, 48, put)

    def update_row(self, i, rep):
        if i >= len(self.rows):
            return
        label, color = BADGE[rep.verdict]
        if rep.verdict == core.PROFANE:
            label = f"BLEEP x{rep.count}"
        elif rep.verdict == core.NO_LYRICS:
            label = "BRAK TEKSTU"
        elif rep.verdict == core.PENDING:
            label = "..."
        self.rows[i]["badge"].config(text=label, fg=color)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Bleep")
        self.geometry("980x800")
        self.minsize(760, 560)
        self.configure(bg=BG)
        self.option_add("*highlightThickness", 0)  # no white focus frames around entries/buttons
        self.cfg = core.Settings()
        self.spotify = core.Spotify(self.cfg)
        self.ui_queue = queue.Queue()
        self.now_active = False
        self.now_report = None
        self.scan_reports = []
        self.scan_gen = 0  # bumped on every new scan so late results from an old scan are ignored
        self.playlists = []
        self.img_cache = {}
        self.img_pool = ThreadPoolExecutor(max_workers=4)
        self.sug_gen = 0
        self.sug_reports = []
        self.sug_selected = -1
        self._style()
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
                fn(*a)
        except queue.Empty:
            pass
        self.after(100, self._drain)

    # ---- album covers: downloaded and decoded in worker threads, PhotoImage made on the UI thread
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

    # ---- layout
    def _style(self):
        st = ttk.Style(self)
        st.theme_use("clam")
        st.configure(".", background=BG, foreground=TEXT, fieldbackground=CARD)
        st.configure("TNotebook", background=BG, borderwidth=0, bordercolor=BG, lightcolor=BG, darkcolor=BG, tabmargins=(12, 6, 12, 0))
        st.configure("Vertical.TScrollbar", background=CARD2, troughcolor=CARD, bordercolor=CARD, arrowcolor=TEXT, lightcolor=CARD2, darkcolor=CARD2)
        st.configure("TNotebook.Tab", background=CARD, foreground=MUTED, padding=(18, 8), borderwidth=0, bordercolor=BG, lightcolor=CARD, darkcolor=CARD, font=(FONT, 10, "bold"))
        st.map("TNotebook.Tab", background=[("selected", LIME)], foreground=[("selected", "#000000")])
        st.configure("Treeview", background=CARD, fieldbackground=CARD, foreground=TEXT, rowheight=26, borderwidth=0, font=(FONT, 10))
        st.configure("Treeview.Heading", background=CARD2, foreground=TEXT, relief="flat", font=(FONT, 10, "bold"))
        st.map("Treeview", background=[("selected", CARD2)], foreground=[("selected", "white")])
        st.configure("TCheckbutton", background=CARD, foreground=TEXT, font=(FONT, 10))
        st.map("TCheckbutton", background=[("active", CARD)])
        st.configure("Horizontal.TProgressbar", background=LIME, troughcolor=CARD2, borderwidth=0)

    def _build(self):
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=20, pady=(14, 0))
        # Logo: "ble" + "ep" censored by a lime bar.
        tk.Label(head, text="ble", bg=BG, fg="white", font=(FONT, 26, "bold")).pack(side="left")
        tk.Label(head, text="ep", bg=LIME, fg="black", font=(FONT, 26, "bold")).pack(side="left")
        tk.Label(head, text="   wykrywacz przekleństw w piosenkach", bg=BG, fg=MUTED, font=(FONT, 10)).pack(side="left", pady=(10, 0))

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, pady=(10, 0))
        self.tab_now, self.tab_pl, self.tab_search, self.tab_set = (tk.Frame(self.nb, bg=BG) for _ in range(4))
        for f, name in ((self.tab_now, "Teraz"), (self.tab_pl, "Playlisty"), (self.tab_search, "Szukaj"), (self.tab_set, "Ustawienia")):
            self.nb.add(f, text=name)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self._tab_changed())
        self._build_now()
        self._build_playlists()
        self._build_search()
        self._build_settings()

    def _tab_changed(self):
        self.now_active = self.nb.index(self.nb.select()) == 0
        if self.now_active:
            self.now_report = None  # re-check immediately when coming back to this tab

    # ---- tab: now playing
    def _build_now(self):
        f = self.tab_now
        self.now_status = tk.Label(f, bg=BG, fg=MUTED, font=(FONT, 10), anchor="w", wraplength=820, justify="left")
        self.now_status.pack(fill="x", padx=20, pady=(14, 6))
        self.now_view = ResultView(f, self)
        self.now_view.pack(fill="both", expand=True, padx=20, pady=(0, 10))
        button(f, "Skanuj ponownie", self._rescan_now, primary=False).pack(anchor="w", padx=20, pady=(0, 16))
        self.now_active = True
        self._refresh_now_status()

    def _refresh_now_status(self):
        if not self.cfg.logged_in:
            self.now_status.config(text="Zaloguj się do Spotify w Ustawieniach, żeby sprawdzać utwory na bieżąco. "
                                        "Bez logowania możesz używać zakładki Szukaj.")

    def _rescan_now(self):
        self.now_report = None

    def _poll_now(self):
        """Background loop: every 7 s ask Spotify what is playing (only while the Teraz tab is open)."""
        import time
        while True:
            try:
                if self.now_active and self.cfg.logged_in:
                    self._check_now()
            except Exception as e:  # never let the polling thread die
                self.ui(self.now_status.config, {"text": f"Błąd: {e}"})
            time.sleep(7)

    def _check_now(self):
        try:
            t = self.spotify.current()
        except core.SpotifyError as e:
            self.ui(self.now_status.config, {"text": str(e)})
            return
        except OSError:
            self.ui(self.now_status.config, {"text": "Błąd sieci - próbuję ponownie."})
            return
        if t is None:
            self.ui(self.now_status.config, {"text": "Na Spotify nic teraz nie gra."})
            return
        self.ui(self.now_status.config, {"text": ""})
        cur = self.now_report
        if cur and cur.track.id == t.id and cur.verdict != core.PENDING:
            return
        self.now_report = Report(t)
        self.ui(self.now_view.show, self.now_report)
        matcher = core.build_matcher(self.cfg["mild"], self.cfg["custom_words"])
        r = core.analyze(t, matcher)
        self.now_report = r
        self.ui(self.now_view.show, r)

    # ---- tab: playlists
    def _build_playlists(self):
        f = self.tab_pl
        left = tk.Frame(f, bg=BG)
        left.pack(side="left", fill="y", padx=(20, 10), pady=14)
        tk.Label(left, text="Twoje playlisty", bg=BG, fg=MUTED, font=(FONT, 10)).pack(anchor="w")
        self.pl_list = tk.Listbox(left, width=30, bg=CARD, fg=TEXT, relief="flat", highlightthickness=0, bd=0,
                                  selectbackground=LIME, selectforeground="black", font=(FONT, 10), activestyle="none")
        self.pl_list.pack(fill="y", expand=True, pady=6)
        self.pl_list.bind("<Double-Button-1>", lambda e: self._scan_selected())
        button(left, "Skanuj zaznaczoną", self._scan_selected).pack(fill="x", pady=(0, 6))
        button(left, "Odśwież listę", self._load_playlists, primary=False).pack(fill="x")

        right = tk.Frame(f, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(0, 20), pady=14)
        self.scan_label = tk.Label(right, text="Wybierz playlistę i kliknij »Skanuj«.", bg=BG, fg=MUTED, font=(FONT, 10), anchor="w")
        self.scan_label.pack(fill="x")
        self.progress = ttk.Progressbar(right, mode="determinate")
        self.progress.pack(fill="x", pady=6)
        self.filter_var = tk.StringVar(value=FILTERS[0])
        fr = tk.Frame(right, bg=BG)
        fr.pack(fill="x")
        for name in FILTERS:
            tk.Radiobutton(fr, text=name, value=name, variable=self.filter_var, command=self._refill_tree,
                           indicatoron=False, bg=CARD2, fg=MUTED, selectcolor=LIME, activebackground=CARD2,
                           relief="flat", padx=10, pady=3, font=(FONT, 9, "bold"), bd=0).pack(side="left", padx=(0, 6))
        cols = ("title", "artist", "verdict")
        self.tree = ttk.Treeview(right, columns=cols, show="headings", height=9)
        for c, w, h in (("title", 260, "Utwór"), ("artist", 170, "Wykonawca"), ("verdict", 110, "Wynik")):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=w, anchor="w")
        self.tree.tag_configure(core.PROFANE, foreground=RED)
        self.tree.tag_configure(core.CLEAN, foreground=GREEN)
        self.tree.tag_configure(core.PENDING, foreground=MUTED)
        self.tree.tag_configure(core.NO_LYRICS, foreground=MUTED)
        self.tree.tag_configure(core.INSTRUMENTAL, foreground=MUTED)
        self.tree.tag_configure(core.ERROR, foreground=AMBER)
        self.tree.pack(fill="both", expand=True, pady=6)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._tree_select())
        self.pl_view = ResultView(right, self)
        self.pl_view.pack(fill="both", expand=True)
        self.nb.bind("<<NotebookTabChanged>>", lambda e: (self._tab_changed(), self._maybe_load_playlists()))

    def _maybe_load_playlists(self):
        if self.nb.index(self.nb.select()) == 1 and self.cfg.logged_in and not self.playlists:
            self._load_playlists()

    def _load_playlists(self):
        if not self.cfg.logged_in:
            self.scan_label.config(text="Zaloguj się do Spotify w Ustawieniach.")
            return
        self.scan_label.config(text="Pobieram playlisty...")

        def work():
            try:
                pls = [{"id": "liked", "name": "Polubione utwory", "total": 0}] + self.spotify.playlists()
                self.ui(self._set_playlists, pls)
            except core.SpotifyError as e:
                self.ui(self.scan_label.config, {"text": str(e)})
            except OSError:
                self.ui(self.scan_label.config, {"text": "Błąd sieci przy pobieraniu playlist."})
        threading.Thread(target=work, daemon=True).start()

    def _set_playlists(self, pls):
        self.playlists = pls
        self.pl_list.delete(0, "end")
        for p in pls:
            self.pl_list.insert("end", p["name"] + (f"  ({p['total']})" if p["total"] else ""))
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
        matcher = core.build_matcher(self.cfg["mild"], self.cfg["custom_words"])

        def work():
            try:
                tracks = self.spotify.saved_tracks() if p["id"] == "liked" else self.spotify.playlist_tracks(p["id"])
            except core.SpotifyError as e:
                self.ui(self.scan_label.config, {"text": str(e)})
                return
            except OSError:
                self.ui(self.scan_label.config, {"text": "Błąd sieci podczas skanowania."})
                return
            if gen != self.scan_gen:
                return
            reports = [Report(t) for t in tracks]
            self.ui(self._start_scan, gen, p["name"], reports)
            done = [0]
            lock = threading.Lock()

            def one(i):
                if gen != self.scan_gen:
                    return
                r = core.analyze(tracks[i], matcher)
                with lock:
                    done[0] += 1
                    n = done[0]
                self.ui(self._scan_result, gen, i, r, n, len(tracks))
            # 4 lyrics downloads at once: quick, but polite to a free community service.
            with ThreadPoolExecutor(max_workers=4) as pool:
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
        self.scan_label.config(text=f"Sprawdzono {n}/{total}  -  z przekleństwami: {prof}")
        iid = str(i)
        if self.tree.exists(iid):
            self.tree.item(iid, values=self._row(r), tags=(r.verdict,))
        elif self._visible(r):
            self._refill_tree()

    def _row(self, r):
        label, _ = BADGE[r.verdict]
        if r.verdict == core.PROFANE:
            label = f"BLEEP x{r.count}"
        return (r.track.title, r.track.artist, label)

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
    HINT = "Wpisz wykonawcę, żeby zobaczyć jego najpopularniejsze piosenki, albo zacznij wpisywać tytuł."

    def _build_search(self):
        f = self.tab_search
        box = tk.Frame(f, bg=BG)
        box.pack(fill="x", padx=20, pady=(14, 4))
        box.columnconfigure(1, weight=1)
        self.s_artist, self.s_title = tk.StringVar(), tk.StringVar()
        self._suppress = False  # set while we fill the fields from a clicked suggestion, so it doesn't re-search
        self._debounce = None
        for row, (label, var) in enumerate((("Wykonawca", self.s_artist), ("Tytuł", self.s_title))):
            tk.Label(box, text=label, bg=BG, fg=MUTED, font=(FONT, 10)).grid(row=row, column=0, sticky="w", pady=4)
            e = tk.Entry(box, textvariable=var, bg=CARD, fg="white", insertbackground=LIME, relief="flat", font=(FONT, 11))
            e.grid(row=row, column=1, padx=10, ipady=5, sticky="we")
            e.bind("<Return>", lambda ev: self._manual())
            var.trace_add("write", lambda *a: self._schedule_suggest())
        button(box, "Sprawdź", self._manual).grid(row=0, column=2, rowspan=2, padx=(0, 4), sticky="ns")
        self.sug_label = tk.Label(f, text=self.HINT, bg=BG, fg=MUTED, font=(FONT, 10), anchor="w")
        self.sug_label.pack(fill="x", padx=20, pady=(2, 4))
        self.sug = SuggestionList(f, self, self._pick_suggestion)
        self.sug.pack(fill="both", expand=True, padx=20)
        self.s_view = ResultView(f, self)
        self.s_view.text.config(height=8)
        self.s_view.pack(fill="x", padx=20, pady=(8, 14))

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
        matcher = core.build_matcher(self.cfg["mild"], self.cfg["custom_words"])

        def work():
            try:
                if title:
                    tracks, head = core.suggest_tracks(artist, title), "Podpowiedzi (kliknij utwór, żeby zobaczyć szczegóły)"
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
                if gen != self.sug_gen:
                    return
                self.ui(self._sug_report, gen, i, core.analyze(tracks[i], matcher))
            # Count profanity for each hint: 4 lyrics lookups at a time, results appear row by row.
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
        t = Track("manual", title, self.s_artist.get().strip())
        self.sug_selected = -1
        self.s_view.show(Report(t))
        matcher = core.build_matcher(self.cfg["mild"], self.cfg["custom_words"])
        threading.Thread(target=lambda: self.ui(self.s_view.show, core.analyze(t, matcher)), daemon=True).start()

    # ---- tab: settings
    def _build_settings(self):
        f = tk.Frame(self.tab_set, bg=CARD)
        f.pack(fill="both", expand=True, padx=20, pady=16)
        pad = {"padx": 16, "anchor": "w"}
        tk.Label(f, text="Spotify", bg=CARD, fg="white", font=(FONT, 13, "bold")).pack(pady=(14, 4), **pad)
        tk.Label(f, bg=CARD, fg=MUTED, font=(FONT, 10), justify="left", text=(
            "1. Wejdź na developer.spotify.com/dashboard i utwórz aplikację (Web API).\n"
            f"2. W Redirect URIs dodaj dokładnie: {core.REDIRECT}\n"
            "3. Skopiuj Client ID i wklej go poniżej.   Uwaga: Spotify wymaga Premium u właściciela aplikacji.")).pack(**pad)
        row = tk.Frame(f, bg=CARD)
        row.pack(fill="x", padx=16, pady=10)
        tk.Label(row, text="Client ID", bg=CARD, fg=MUTED, font=(FONT, 10)).pack(side="left")
        self.cid_var = tk.StringVar(value=self.cfg["client_id"])
        self.cid_var.trace_add("write", lambda *a: self.cfg.__setitem__("client_id", self.cid_var.get().strip()))
        tk.Entry(row, textvariable=self.cid_var, bg=CARD2, fg="white", insertbackground=LIME, relief="flat",
                 font=(FONT, 11), width=46).pack(side="left", padx=10, ipady=5)
        row2 = tk.Frame(f, bg=CARD)
        row2.pack(fill="x", padx=16)
        button(row2, "Kopiuj Redirect URI", self._copy_redirect, primary=False).pack(side="left")
        self.login_btn = button(row2, "", self._login_or_logout)
        self.login_btn.pack(side="left", padx=10)
        self._update_login_btn()
        self.auth_msg = tk.Label(f, bg=CARD, fg=AMBER, font=(FONT, 10), wraplength=760, justify="left")
        self.auth_msg.pack(pady=6, **pad)

        tk.Label(f, text="Wykrywanie", bg=CARD, fg="white", font=(FONT, 13, "bold")).pack(pady=(10, 4), **pad)
        self.mild_var = tk.BooleanVar(value=self.cfg["mild"])
        self.censor_var = tk.BooleanVar(value=self.cfg["censor"])
        ttk.Checkbutton(f, text="Uwzględniaj łagodne słowa (damn, cholera, dupa...)", variable=self.mild_var,
                        command=lambda: self.cfg.__setitem__("mild", self.mild_var.get())).pack(**pad)
        ttk.Checkbutton(f, text="Cenzuruj słowa w wynikach (k****)", variable=self.censor_var,
                        command=lambda: self.cfg.__setitem__("censor", self.censor_var.get())).pack(**pad)
        tk.Label(f, text="Własne słowa (jedno w linii, gwiazdka na końcu = dowolne zakończenie, np. kurw*)",
                 bg=CARD, fg=MUTED, font=(FONT, 10)).pack(pady=(10, 2), **pad)
        self.words = tk.Text(f, height=5, bg=CARD2, fg="white", insertbackground=LIME, relief="flat", font=(FONT, 10), highlightthickness=0)
        self.words.pack(fill="x", padx=16)
        self.words.insert("1.0", self.cfg["custom_words"])
        self.words.bind("<KeyRelease>", lambda e: self.cfg.__setitem__("custom_words", self.words.get("1.0", "end").strip("\n")))
        tk.Label(f, bg=CARD, fg=MUTED, font=(FONT, 9), justify="left", wraplength=760, text=(
            "Utwory pochodzą ze Spotify, teksty z LRCLIB (lrclib.net). Spotify nie udostępnia tekstów w swoim API, "
            "więc niektórych piosenek może brakować.")).pack(pady=14, **pad)

    def _copy_redirect(self):
        self.clipboard_clear()
        self.clipboard_append(core.REDIRECT)
        self.auth_msg.config(text="Skopiowano Redirect URI.")

    def _update_login_btn(self):
        self.login_btn.config(text="Wyloguj" if self.cfg.logged_in else "Zaloguj ze Spotify")

    def _login_or_logout(self):
        if self.cfg.logged_in:
            self.cfg.clear_tokens()
            self.auth_msg.config(text="Wylogowano.")
            self._update_login_btn()
            self.playlists = []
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
        self._update_login_btn()
        self._refresh_now_status()
        if not err:
            self.now_report = None
            self._load_playlists()


if __name__ == "__main__":
    App().mainloop()
