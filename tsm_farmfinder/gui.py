"""Desktop-Oberfläche (Tkinter, läuft unter Linux und Windows ohne Zusatzpakete).

Start:  python -m tsm_farmfinder.gui    (Windows: farmfinder-gui.bat, Linux: ./farmfinder-gui.sh)
Sprache (Englisch/Deutsch) und Theme (dunkel/hell) lassen sich oben rechts umschalten.
"""
from __future__ import annotations

import json
import os
import queue
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from pathlib import Path

try:
    import tkinter as tk
    import tkinter.font  # noqa: F401
    from tkinter import filedialog, messagebox, ttk
except ImportError:  # pragma: no cover - abhängig vom System
    tk = None

from . import __version__, i18n
from .download import DownloadError, app_dir, db_info, download_foreverdb, downloaded_db
from .engine import Config, EngineError, load_prices, locate_foreverdb, open_source, run
from .i18n import fmt_dt, tr
from .report import PROF_ORDER, _kills, _kills_long, _levels, _mob_name, _spot_name, _top_loot, _zones, \
    method_label, unit, write_csv, write_html
from .tsm import find_appdata
from .util import fmt_gold
from .wowhead import WowheadError

SETTINGS_FILE = "gui.json"
# Schlüssel -> deutscher Text (wird mit tr() übersetzt; der Schlüssel steht vorne, damit er erkannt wird)
PRICE_LABELS = {
    "auto": "auto (Markt → Verkauf → Region → Mindestgebot)",
    "market": "market – Realm-Marktwert",
    "sale": "sale – Ø Verkaufspreis Region",
    "region": "region – Region-Marktwert",
    "historical": "historical – Region historisch",
    "minbuyout": "minbuyout – aktuelles Mindestgebot",
}
DB_MODES = [
    ("auto", "Automatisch (AddOn im WoW-Ordner, sonst Download)"),
    ("folder", "Eigener Ordner (verlinken):"),
    ("wowhead", "Wowhead online (meist blockiert)"),
]
PROF_SKILL = {"skinning": "skinning_skill", "herbalism": "herb_skill", "mining": "mining_skill",
              "fishing": "fishing_skill", "pickpocket": None}
LAYER_COLORS = ["#e8453c", "#3d8ff0", "#ff9f1c", "#b07cf0", "#3fbf5f", "#c98a5a"]
LANGS = {"en": "English", "de": "Deutsch"}

# Farben je Theme
THEMES = {
    "dark": dict(bg="#1d2026", panel="#262a32", field="#2e333d", fg="#e4e7ec", dim="#98a1ad", border="#3b414d",
                 accent="#5b9bff", select="#35598f", odd="#23272e", hover="#363c48", ok="#7ccf7c", warn="#f0b04a",
                 err="#ff7b72", map_bg="#171a1f", map_frame="#22262d", zone_fill="#2c3d2c", zone_line="#80b860",
                 grid="#363c46", grid_text="#848d99", dot_line="#0d0f12", marker="#ffffff"),
    "light": dict(bg="#eceef1", panel="#e0e3e8", field="#ffffff", fg="#1d2026", dim="#666d76", border="#b9c0c8",
                  accent="#2f6fd6", select="#4a78c2", odd="#f4f6f8", hover="#d3d8df", ok="#2a6b2a", warn="#a65e00",
                  err="#b03030", map_bg="#eef1f4", map_frame="#f8faf6", zone_fill="#dde9cf", zone_line="#5d7d48",
                  grid="#d0d6dc", grid_text="#7a838c", dot_line="#222222", marker="#000000"),
}

# Felder, die gespeichert werden: Name -> Standardwert (als Text bzw. bool)
FIELDS = {
    "level": "20", "below": "5", "above": "2", "range_lo": "", "range_hi": "",
    "wow_path": "", "appdata": "", "realm": "", "price_source": "auto", "min_price_gold": "0", "min_sold": "0.2",
    "prof_skinning": True, "prof_herbalism": True, "prof_mining": True, "prof_fishing": True,
    "prof_pickpocket": False,
    "skinning_skill": "", "herb_skill": "", "mining_skill": "", "fishing_skill": "",
    "min_chance_pct": "0.1", "include_elites": True, "include_rares": False, "include_bosses": False,
    "include_dungeons": False, "include_gold": True, "min_spawns": "3", "raw_rates": False,
    "kills_per_hour": "120", "nodes_per_hour": "40", "casts_per_hour": "80",
    "db_mode": "auto", "foreverdb": "", "auto_download": True, "wowhead_pages": "",
    "lang": "en", "theme": "dark",
}


def price_label(key: str) -> str:
    return tr(PRICE_LABELS.get(key, PRICE_LABELS["auto"]))


def _num(text, kind=float, default=None, name=""):
    text = str(text).strip().replace(",", ".")
    if not text:
        return default
    try:
        return kind(float(text)) if kind is int else kind(text)
    except ValueError:
        raise EngineError(tr("Ungültige Zahl bei '{name}': {text}", name=name, text=text)) from None


def config_from_values(v: dict) -> Config:
    profs = {p for p in PROF_SKILL if v.get(f"prof_{p}")}
    mode = v.get("db_mode", "auto")
    lo, hi = _num(v["range_lo"], int, name=tr("Fester Bereich von")), _num(v["range_hi"], int, name=tr("bis"))
    cfg = Config(
        level=_num(v["level"], int, name="Level"),
        below=_num(v["below"], int, 5, "Level −"), above=_num(v["above"], int, 2, "Level +"),
        range_lo=lo if hi is not None else None, range_hi=hi if lo is not None else None,
        wow_path=v["wow_path"].strip() or None, appdata=v["appdata"].strip() or None,
        realm=v["realm"].strip() or None, price_source=v["price_source"].split(" ")[0] or "auto",
        min_price_gold=_num(v["min_price_gold"], float, 0.0, tr("Mindestpreis (Gold)")),
        min_sold=_num(v["min_sold"], float, 0.0, tr("Mind. Verkäufe/Tag")),
        professions=profs,
        min_chance_pct=_num(v["min_chance_pct"], float, 0.0, tr("Mindestchance (%)")),
        include_elites=bool(v["include_elites"]), include_rares=bool(v["include_rares"]),
        include_bosses=bool(v["include_bosses"]), include_dungeons=bool(v["include_dungeons"]),
        include_gold=bool(v["include_gold"]), min_spawns=_num(v["min_spawns"], int, 0, tr("Mindest-Spawns")),
        raw_rates=bool(v["raw_rates"]),
        kills_per_hour=_num(v["kills_per_hour"], int, 120, tr("Kills pro Stunde")),
        nodes_per_hour=_num(v["nodes_per_hour"], int, 40, tr("Knoten pro Stunde")),
        casts_per_hour=_num(v["casts_per_hour"], int, 80, tr("Angelwürfe pro Stunde")),
        source={"auto": "auto", "folder": "foreverdb", "wowhead": "wowhead"}.get(mode, "auto"),
        foreverdb=(v["foreverdb"].strip() or None) if mode == "folder" else None,
        auto_download=bool(v["auto_download"]), wowhead_pages=v["wowhead_pages"].strip() or None,
    )
    for p, field_name in PROF_SKILL.items():
        if field_name:
            setattr(cfg, field_name, _num(v[field_name], int, None, method_label(p)))
    if mode == "folder" and not cfg.foreverdb:
        raise EngineError(tr("Bitte den ForeverDB-Ordner auswählen (oder 'Automatisch' wählen)."))
    return cfg


def clip_polygon(loop, lo=0.0, hi=100.0):
    """Schneidet ein Polygon auf das Kartenquadrat zu (Zonen reichen oft bis ins Meer hinaus)."""
    def clip(pts, inside, cut):
        out = []
        for i, cur in enumerate(pts):
            prev = pts[i - 1]
            if inside(cur):
                if not inside(prev):
                    out.append(cut(prev, cur))
                out.append(cur)
            elif inside(prev):
                out.append(cut(prev, cur))
        return out

    def at_x(x):
        return lambda a, b: (x, a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0]))

    def at_y(y):
        return lambda a, b: (a[0] + (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]), y)

    pts = list(loop)
    for inside, cut in ((lambda p: p[0] >= lo, at_x(lo)), (lambda p: p[0] <= hi, at_x(hi)),
                        (lambda p: p[1] >= lo, at_y(lo)), (lambda p: p[1] <= hi, at_y(hi))):
        if not pts:
            break
        pts = clip(pts, inside, cut)
    return pts


def best_cluster(points, radius=6.0):
    """Mittelpunkt der dichtesten Spawn-Gruppe (für /way)."""
    if not points:
        return None
    r2 = radius * radius
    best = max(points, key=lambda p: sum((p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 <= r2 for q in points))
    near = [q for q in points if (best[0] - q[0]) ** 2 + (best[1] - q[1]) ** 2 <= r2]
    return sum(q[0] for q in near) / len(near), sum(q[1] for q in near) / len(near), len(near)


# ---------------------------------------------------------------------------------------------------------------
if tk is not None:

    class ScrollFrame(ttk.Frame):
        """Senkrecht scrollbarer Bereich für das lange Einstellungsformular."""

        def __init__(self, master, colors):
            super().__init__(master)
            self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, background=colors["bg"])
            bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
            self.inner = ttk.Frame(self.canvas)
            self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
            self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
            self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
            self.canvas.configure(yscrollcommand=bar.set)
            self.canvas.pack(side="left", fill="both", expand=True)
            bar.pack(side="right", fill="y")
            for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.inner.bind_all(seq, self._wheel)  # ersetzt den Handler einer alten Oberfläche

        def _wheel(self, e):
            w = e.widget
            try:
                while w is not None and w is not self:
                    w = getattr(w, "master", None)
            except tk.TclError:
                return
            if w is None or isinstance(e.widget, (tk.Text, ttk.Treeview)) or not self.winfo_exists():
                return
            step = -1 if (getattr(e, "num", 0) == 4 or getattr(e, "delta", 0) > 0) else 1
            self.canvas.yview_scroll(step * 3, "units")

    class ResultTable(ttk.Frame):
        """Sortierbare Tabelle mit Suchfeld und Detailansicht."""

        def __init__(self, app, master, columns):
            super().__init__(master)
            self.app = app
            c = app.colors
            self.columns = columns  # (id, Überschrift, Breite, Ausrichtung)
            self.rows = []  # (Objekt, Werte, Sortierwerte, Suchtext)
            self.objects = {}
            self.sort_col, self.sort_rev = None, False

            top = ttk.Frame(self)
            top.pack(fill="x", pady=(4, 2))
            ttk.Label(top, text=tr("Filter:")).pack(side="left")
            self.filter = tk.StringVar()
            self.filter.trace_add("write", lambda *a: self.refresh())
            ttk.Entry(top, textvariable=self.filter, width=30).pack(side="left", padx=4)
            ttk.Label(top, text=tr("(Name, Zone oder Item)"), style="Dim.TLabel").pack(side="left")
            self.count = ttk.Label(top, text="")
            self.count.pack(side="right")

            pane = ttk.PanedWindow(self, orient="vertical")
            pane.pack(fill="both", expand=True)
            tf = ttk.Frame(pane)
            self.tree = ttk.Treeview(tf, columns=[col[0] for col in columns], show="headings", selectmode="browse")
            for cid, head, width, anchor in columns:
                self.tree.heading(cid, text=head, command=lambda cc=cid: self.sort_by(cc))
                self.tree.column(cid, width=width, anchor=anchor, stretch=anchor == "w")
            ys = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
            self.tree.configure(yscrollcommand=ys.set)
            self.tree.pack(side="left", fill="both", expand=True)
            ys.pack(side="right", fill="y")
            self.tree.tag_configure("odd", background=c["odd"])
            self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_detail())
            self.tree.bind("<Double-1>", lambda e: self.on_map())
            pane.add(tf, weight=3)

            df = ttk.Frame(pane)
            bf = ttk.Frame(df)
            bf.pack(fill="x", pady=2)
            self.map_btn = ttk.Button(bf, text=tr("Auf Karte zeigen"), command=self.on_map, state="disabled")
            self.map_btn.pack(side="left")
            self.wh_btn = ttk.Button(bf, text=tr("Bei Wowhead öffnen"), command=self.on_wowhead, state="disabled")
            self.wh_btn.pack(side="left", padx=4)
            ttk.Label(bf, text=tr("Doppelklick auf eine Zeile = Karte"), style="Dim.TLabel").pack(side="left",
                                                                                               padx=8)
            self.detail = tk.Text(df, height=9, wrap="none", relief="flat", padx=6, pady=4, font="TkFixedFont",
                                  background=c["field"], foreground=c["fg"], insertbackground=c["fg"],
                                  selectbackground=c["select"], highlightthickness=0)
            self.detail.pack(fill="both", expand=True)
            self._bold = tk.font.nametofont("TkFixedFont").copy()
            self._bold.configure(weight="bold")
            self.detail.tag_configure("b", font=self._bold)
            self.detail.tag_configure("dim", foreground=c["dim"])
            self.detail.configure(state="disabled")
            pane.add(df, weight=1)

        def set_rows(self, rows):
            self.rows = rows
            self.refresh()

        def refresh(self):
            needle = self.filter.get().strip().lower()
            self.tree.delete(*self.tree.get_children())
            self.objects.clear()
            rows = self.rows
            if self.sort_col is not None:
                idx = [col[0] for col in self.columns].index(self.sort_col)
                rows = sorted(rows, key=lambda r: r[2][idx], reverse=self.sort_rev)
            shown = 0
            for obj, values, _sort, search in rows:
                if needle and needle not in search:
                    continue
                iid = self.tree.insert("", "end", values=values, tags=("odd",) if shown % 2 else ())
                self.objects[iid] = obj
                shown += 1
            self.count.configure(text=tr("{n} Einträge", n=shown))
            self.show_detail()

        def sort_by(self, col):
            self.sort_rev = not self.sort_rev if self.sort_col == col else col not in ("name", "zone", "nr")
            self.sort_col = col
            self.refresh()

        def selected(self):
            sel = self.tree.selection()
            return self.objects.get(sel[0]) if sel else None

        def show_detail(self):
            obj = self.selected()
            self.detail.configure(state="normal")
            self.detail.delete("1.0", "end")
            if obj is not None:
                for text, tag in self.app.describe(obj):
                    self.detail.insert("end", text, tag)
            self.detail.configure(state="disabled")
            st = "normal" if obj is not None else "disabled"
            self.map_btn.configure(state=st)
            self.wh_btn.configure(state=st if obj is not None and hasattr(obj, "kind") else "disabled")

        def on_map(self):
            obj = self.selected()
            if obj is not None:
                self.app.show_on_map(obj)

        def on_wowhead(self):
            obj = self.selected()
            if obj is not None and hasattr(obj, "kind") and self.app.last:
                webbrowser.open(self.app.last.source.url(obj.kind, obj.id))

    class MapView(ttk.Frame):
        """Zonengrenze + Spawnpunkte in WoW-Koordinaten (0-100, wie /way)."""

        def __init__(self, app, master):
            super().__init__(master)
            self.app = app
            self.c = app.colors
            self.layers = []  # (Name, Farbe, kind, ids)
            self.points = []  # [(Name, Farbe, [(x,y)])] für die aktuelle Zone
            self.outline = []
            self.zone_ids = []
            self.marker = None
            self.best = None
            self.note = ""
            self.message = ""

            top = ttk.Frame(self)
            top.pack(fill="x", pady=4)
            self.title = ttk.Label(top, text=tr("Noch nichts ausgewählt – in einer Ergebnisliste doppelklicken."),
                                   style="Title.TLabel")
            self.title.pack(side="left")
            self.zone_var = tk.StringVar()
            self.zone_box = ttk.Combobox(top, textvariable=self.zone_var, state="readonly", width=34)
            self.zone_box.bind("<<ComboboxSelected>>", lambda e: self.load_zone())
            self.zone_box.pack(side="right")
            ttk.Label(top, text="Zone:").pack(side="right", padx=4)

            self.canvas = tk.Canvas(self, background=self.c["map_bg"], highlightthickness=0)
            self.canvas.pack(fill="both", expand=True)
            self.canvas.bind("<Configure>", lambda e: self.draw())
            self.canvas.bind("<Motion>", self.on_motion)
            self.canvas.bind("<Button-1>", self.on_click)

            bottom = ttk.Frame(self)
            bottom.pack(fill="x", pady=4)
            self.coord = ttk.Label(bottom, text="", width=16)
            self.coord.pack(side="left")
            self.best_btn = ttk.Button(bottom, text=tr("/way zum dichtesten Spawn-Gebiet kopieren"),
                                       state="disabled", command=self.copy_best)
            self.best_btn.pack(side="left", padx=6)
            self.info = ttk.Label(bottom, text=tr("Klick in die Karte kopiert einen /way-Befehl (TomTom)."),
                                  style="Dim.TLabel")
            self.info.pack(side="left", padx=6)

        # ---- Daten
        def show(self, title, layers, zones, note=""):
            self.layers, self.note, self.marker = layers, note, None
            self.title.configure(text=title)
            src = self.app.last.source if self.app.last else None
            self.zone_ids = [z for z in zones if z > 0]
            if src is not None and hasattr(src, "map_points") and self.zone_ids:
                def count(z):  # Zonen mit den meisten Spawns zuerst
                    return sum(len(src.map_points(k, ids, z)) for _n, _c, k, ids in layers if ids)
                counts = {z: count(z) for z in self.zone_ids}
                self.zone_ids.sort(key=lambda z: -counts[z])
            names = [self.app.zone_label(z) for z in self.zone_ids]
            self.zone_box.configure(values=names)
            if names:
                self.zone_box.current(0)
            else:
                self.zone_var.set("")
            self.load_zone()

        def load_zone(self):
            src = self.app.last.source if self.app.last else None
            self.points, self.outline, self.best = [], [], None
            i = self.zone_box.current()
            if src is None or not hasattr(src, "map_points"):
                self.message = tr("Die Karte braucht ForeverDB als Datenquelle.") if self.layers else ""
            elif i < 0:
                self.message = tr("Keine Außenwelt-Zone bekannt (z.B. nur in Dungeons).")
            else:
                ui = self.zone_ids[i]
                self.outline = [c for c in (clip_polygon(l) for l in src.zone_outline(ui)) if len(c) >= 3]
                for name, color, kind, ids in self.layers:
                    self.points.append((name, color, src.map_points(kind, ids, ui) if ids else []))
                self.best = best_cluster(self.points[0][2] if self.points else [])
                total = sum(len(p) for _n, _c, p in self.points)
                self.message = self.note or ("" if total else tr("Keine Spawnpunkte in dieser Zone gespeichert."))
            self.best_btn.configure(state="normal" if self.best else "disabled")
            self.draw()

        # ---- Zeichnen
        def _geom(self):
            w, h = self.canvas.winfo_width(), self.canvas.winfo_height()
            m = 28
            mw, mh = max(w - 2 * m, 50), max(h - 2 * m - 20, 50)
            sw = min(mw, mh * 1.5)  # Zonenkarten sind 3:2
            sh = sw / 1.5
            x0, y0 = (w - sw) / 2, m + (mh - sh) / 2
            return x0, y0, sw, sh

        def draw(self):
            c, col = self.canvas, self.c
            c.delete("all")
            x0, y0, sw, sh = self._geom()

            def P(x, y):
                return x0 + x / 100 * sw, y0 + y / 100 * sh

            c.create_rectangle(x0, y0, x0 + sw, y0 + sh, fill=col["map_frame"], outline=col["border"])
            for loop in self.outline:
                c.create_polygon([v for p in loop for v in P(*p)], fill=col["zone_fill"], outline=col["zone_line"],
                                 width=2)
            for k in range(0, 101, 10):
                xa, ya = P(k, 0)
                xb, yb = P(k, 100)
                c.create_line(xa, ya, xb, yb, fill=col["grid"], dash=(2, 4))
                c.create_text(xa, ya - 9, text=str(k), fill=col["grid_text"], font=("TkDefaultFont", 8))
                xa, ya = P(0, k)
                xb, yb = P(100, k)
                c.create_line(xa, ya, xb, yb, fill=col["grid"], dash=(2, 4))
                c.create_text(xa - 12, ya, text=str(k), fill=col["grid_text"], font=("TkDefaultFont", 8))
            r = 4 if sum(len(p) for _n, _c, p in self.points) < 400 else 3
            for _name, color, pts in reversed(self.points):
                for x, y in pts:
                    px, py = P(x, y)
                    c.create_oval(px - r, py - r, px + r, py + r, fill=color, outline=col["dot_line"], width=1)
            if self.best:
                bx, by = P(self.best[0], self.best[1])
                rr = 6 / 100 * sw
                c.create_oval(bx - rr, by - rr * 1.5, bx + rr, by + rr * 1.5, outline=LAYER_COLORS[0], width=2,
                              dash=(5, 3))
            if self.marker:
                mx, my = P(*self.marker)
                c.create_line(mx - 9, my, mx + 9, my, fill=col["marker"], width=2)
                c.create_line(mx, my - 9, mx, my + 9, fill=col["marker"], width=2)
            ly = y0 + 8  # Legende
            for name, color, pts in self.points:
                c.create_oval(x0 + 10, ly - 5, x0 + 20, ly + 5, fill=color, outline=col["dot_line"])
                c.create_text(x0 + 26, ly, text=f"{name}  ({len(pts)})", anchor="w", fill=col["fg"],
                              font=("TkDefaultFont", 9))
                ly += 16
            if self.message:
                c.create_text(x0 + sw / 2, y0 + sh + 14, text=self.message, fill=col["warn"])

        def _to_map(self, e):
            x0, y0, sw, sh = self._geom()
            x, y = (e.x - x0) / sw * 100, (e.y - y0) / sh * 100
            return (x, y) if 0 <= x <= 100 and 0 <= y <= 100 else None

        def on_motion(self, e):
            p = self._to_map(e)
            self.coord.configure(text=f"{p[0]:.1f}, {p[1]:.1f}" if p else "")

        def _copy(self, x, y, extra=""):
            cmd = f"/way {x:.1f} {y:.1f}" + (" " + extra if extra else "")
            self.clipboard_clear()
            self.clipboard_append(cmd)
            self.info.configure(text=tr("Kopiert: {cmd}", cmd=cmd))

        def on_click(self, e):
            p = self._to_map(e)
            if p:
                self.marker = p
                self._copy(*p)
                self.draw()

        def copy_best(self):
            if self.best:
                self.marker = self.best[:2]
                self._copy(self.best[0], self.best[1], self.layers[0][0] if self.layers else "")
                self.draw()

    class App:
        def __init__(self, root):
            self.root = root
            self.q = queue.Queue()
            self.busy = False
            self.last = None  # RunResult
            self.cache = {"prices": None, "prices_key": None, "source": None, "source_key": None}
            self.vars = {}
            self.log_lines: list[str] = []
            self.tsm_prices = None  # zuletzt eingelesene TSM-Daten (für die Statuszeile)
            self.tsm_error = None
            self.realms: list[str] = []
            self.map_obj = None  # zuletzt auf der Karte gezeigter Eintrag
            root.geometry("1280x820")
            root.minsize(900, 600)
            values = dict(FIELDS)
            values.update(self._read_settings())
            self._setup(values)
            root.protocol("WM_DELETE_WINDOW", self.on_close)
            root.after(100, self._poll)
            root.after(300, lambda: self.load_realms(quiet=True))

        def _setup(self, values):
            """Baut die komplette Oberfläche (auch nach Sprach-/Themewechsel)."""
            i18n.set_language(values.get("lang", "en"))
            self.colors = THEMES.get(values.get("theme"), THEMES["dark"])
            self.root.title(tr("TSM Farmfinder für WoW Forever {v}", v=__version__))
            self.vars = {}
            self.var("lang").set(i18n.get_language())
            self.var("theme").set("light" if values.get("theme") == "light" else "dark")
            self._style()
            self._build()
            for k, v in values.items():
                if k in FIELDS:
                    try:
                        self.var(k).set(v)
                    except tk.TclError:
                        pass
            self.var("price_source").set(price_label(str(self.var("price_source").get()).split(" ")[0]))
            self.var("foreverdb").trace_add("write", lambda *a: self.refresh_db_status())
            self.var("wow_path").trace_add("write", lambda *a: self.refresh_db_status())
            self.lang_var.set(LANGS.get(values.get("lang"), "English"))
            self.refresh_db_status()
            self.realm_box.configure(values=self.realms)
            self.show_tsm_status()
            self.log_text.configure(state="normal")
            self.log_text.insert("end", "".join(line + "\n" for line in self.log_lines))
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
            if self.last:
                self.fill_tables()
                for b in (self.html_btn, self.csv_btn):
                    b.configure(state="normal")

        def rebuild(self):
            if self.busy:
                messagebox.showinfo(tr("Bitte warten"), tr("Bitte warten, bis die Suche fertig ist."),
                                    parent=self.root)
                return False
            values = self.values()
            tab = self.nb.index(self.nb.select())
            names = [self.nb.tab(t, "text") for t in self.nb.tabs()]
            for w in self.root.winfo_children():
                w.destroy()
            self._setup(values)
            self.save_settings()
            if self.map_obj is not None:
                self.show_on_map(self.map_obj)
            if tab < len(self.nb.tabs()) and len(names) == len(self.nb.tabs()):
                self.nb.select(tab)  # gleiche Tab-Anordnung wie vorher
            return True

        # ------------------------------------------------------------------ Aufbau
        def _style(self):
            c = self.colors
            st = ttk.Style(self.root)
            if "clam" in st.theme_names():
                st.theme_use("clam")  # einziges Standardtheme, das sich überall vollständig einfärben lässt
            st.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["field"],
                         bordercolor=c["border"], lightcolor=c["panel"], darkcolor=c["panel"], troughcolor=c["bg"],
                         selectbackground=c["select"], selectforeground="#ffffff", insertcolor=c["fg"],
                         arrowcolor=c["fg"], focuscolor=c["accent"])
            st.map(".", foreground=[("disabled", c["dim"])])
            st.configure("TFrame", background=c["bg"])
            st.configure("TLabel", background=c["bg"], foreground=c["fg"])
            st.configure("Dim.TLabel", foreground=c["dim"])
            st.configure("Title.TLabel", font=("TkDefaultFont", 11, "bold"))
            st.configure("TLabelframe", background=c["bg"], bordercolor=c["border"])
            st.configure("TLabelframe.Label", background=c["bg"], foreground=c["accent"],
                         font=("TkDefaultFont", 10, "bold"))
            st.configure("TButton", background=c["panel"], foreground=c["fg"], bordercolor=c["border"],
                         padding=(10, 3))
            st.map("TButton", background=[("disabled", c["bg"]), ("pressed", c["select"]), ("active", c["hover"])])
            st.configure("Big.TButton", font=("TkDefaultFont", 11, "bold"), padding=(14, 6), background=c["accent"],
                         foreground="#ffffff")
            st.map("Big.TButton", background=[("disabled", c["panel"]), ("pressed", c["select"]),
                                              ("active", c["select"])])
            for w in ("TEntry", "TSpinbox", "TCombobox"):
                st.configure(w, fieldbackground=c["field"], foreground=c["fg"], background=c["panel"],
                             insertcolor=c["fg"], bordercolor=c["border"], arrowcolor=c["fg"])
            st.map("TCombobox", fieldbackground=[("readonly", c["field"]), ("disabled", c["bg"])],
                   foreground=[("readonly", c["fg"])], selectbackground=[("readonly", c["field"])],
                   selectforeground=[("readonly", c["fg"])], background=[("active", c["hover"])])
            st.map("TSpinbox", background=[("active", c["hover"])])
            for w in ("TCheckbutton", "TRadiobutton"):
                st.configure(w, background=c["bg"], foreground=c["fg"], indicatorbackground=c["field"],
                             indicatorforeground=c["fg"], upperbordercolor=c["border"], lowerbordercolor=c["border"])
                st.map(w, background=[("active", c["bg"])], indicatorbackground=[("selected", c["accent"]),
                                                                                   ("active", c["hover"])],
                       indicatorforeground=[("selected", "#ffffff")])
            st.configure("TNotebook", background=c["bg"], bordercolor=c["border"], tabmargins=(4, 4, 4, 0))
            st.configure("TNotebook.Tab", background=c["panel"], foreground=c["dim"], padding=(10, 4),
                         bordercolor=c["border"])
            st.map("TNotebook.Tab", background=[("selected", c["field"]), ("active", c["hover"])],
                   foreground=[("selected", c["fg"]), ("active", c["fg"])])
            st.configure("Treeview", background=c["field"], fieldbackground=c["field"], foreground=c["fg"],
                         rowheight=22, bordercolor=c["border"])
            st.map("Treeview", background=[("selected", c["select"])], foreground=[("selected", "#ffffff")])
            st.configure("Treeview.Heading", background=c["panel"], foreground=c["fg"], bordercolor=c["border"],
                         font=("TkDefaultFont", 9, "bold"))
            st.map("Treeview.Heading", background=[("active", c["hover"])])
            st.configure("TScrollbar", background=c["panel"], troughcolor=c["bg"], bordercolor=c["bg"],
                         arrowcolor=c["dim"])
            st.map("TScrollbar", background=[("active", c["hover"])])
            st.configure("Horizontal.TProgressbar", background=c["accent"], troughcolor=c["panel"],
                         bordercolor=c["border"])
            st.configure("TSeparator", background=c["border"])
            st.configure("TPanedwindow", background=c["bg"])
            st.configure("Sash", sashthickness=6, gripcount=0, background=c["bg"])
            self.root.configure(background=c["bg"])
            # klassische Tk-Widgets (Dropdown-Listen, Dateidialoge unter Linux)
            for opt, val in (("*TCombobox*Listbox.background", c["field"]),
                             ("*TCombobox*Listbox.foreground", c["fg"]),
                             ("*TCombobox*Listbox.selectBackground", c["select"]),
                             ("*TCombobox*Listbox.selectForeground", "#ffffff"),
                             ("*Background", c["bg"]), ("*Foreground", c["fg"]),
                             ("*selectBackground", c["select"]), ("*selectForeground", "#ffffff"),
                             ("*insertBackground", c["fg"]), ("*Entry.background", c["field"]),
                             ("*Listbox.background", c["field"]), ("*Text.background", c["field"])):
                self.root.option_add(opt, val)

        def var(self, name):
            if name not in self.vars:
                d = FIELDS[name]
                self.vars[name] = tk.BooleanVar(value=d) if isinstance(d, bool) else tk.StringVar(value=d)
            return self.vars[name]

        def _build(self):
            bar = ttk.Frame(self.root, padding=(8, 6))
            bar.pack(fill="x")
            ttk.Label(bar, text="Level:", style="Title.TLabel").pack(side="left")
            ttk.Spinbox(bar, from_=1, to=60, width=4, textvariable=self.var("level"),
                        font=("TkDefaultFont", 11)).pack(side="left", padx=(4, 10))
            ttk.Label(bar, text=tr("Bereich:") + " −").pack(side="left")
            ttk.Spinbox(bar, from_=0, to=30, width=3, textvariable=self.var("below")).pack(side="left")
            ttk.Label(bar, text=" / +").pack(side="left")
            ttk.Spinbox(bar, from_=0, to=30, width=3, textvariable=self.var("above")).pack(side="left")
            self.run_btn = ttk.Button(bar, text=tr("Farms suchen"), style="Big.TButton", command=self.start_run)
            self.run_btn.pack(side="left", padx=14)
            self.html_btn = ttk.Button(bar, text=tr("HTML-Report"), command=self.export_html, state="disabled")
            self.html_btn.pack(side="left")
            self.csv_btn = ttk.Button(bar, text="CSV", command=self.export_csv, state="disabled")
            self.csv_btn.pack(side="left", padx=4)

            # Sprache und Theme ganz rechts
            dark = self.var("theme").get() == "dark"
            ttk.Button(bar, text=tr("☀ Hell") if dark else tr("☾ Dunkel"), width=8,
                       command=self.toggle_theme).pack(side="right")
            self.lang_var = tk.StringVar(value=LANGS[i18n.get_language()])
            lb = ttk.Combobox(bar, textvariable=self.lang_var, values=list(LANGS.values()), state="readonly",
                              width=8)
            lb.bind("<<ComboboxSelected>>", lambda e: self.change_language())
            lb.pack(side="right", padx=4)
            # Statusleiste unten
            sb = ttk.Frame(self.root, padding=(8, 0, 8, 4))
            sb.pack(side="bottom", fill="x")
            self.progress = ttk.Progressbar(sb, length=180, mode="determinate")
            self.progress.pack(side="right")
            self.status = ttk.Label(sb, text=tr("Bereit."))
            self.status.pack(side="left", fill="x", expand=True)
            self.root.bind("<Return>", lambda e: self.start_run() if not isinstance(e.widget, tk.Text) else None)

            self.nb = ttk.Notebook(self.root)
            self.nb.pack(fill="both", expand=True, padx=6, pady=(0, 6))
            self._build_settings()
            self.tables = {}
            per_h = tr("pro Std.")
            mob_cols = [("nr", "#", 40, "e"), ("name", "Mob", 220, "w"), ("lvl", "Level", 60, "center"),
                        ("zone", "Zone", 200, "w"), ("kills", "Kills", 60, "e"), ("loot", "Loot", 80, "e"),
                        ("gold", "Gold", 70, "e"), ("skin", tr("Kürschn."), 75, "e"),
                        ("sum", tr("Summe/Kill"), 90, "e"), ("hour", per_h, 90, "e"),
                        ("top", tr("Wertvollster Loot"), 320, "w")]
            self.tables["mobs"] = ResultTable(self, self.nb, mob_cols)
            self.nb.add(self.tables["mobs"], text="Mobs")
            zone_cols = [("nr", "#", 40, "e"), ("name", "Zone", 200, "w"), ("lvl", "Level", 70, "center"),
                         ("mobs", tr("Mobs pro Std."), 110, "e"), ("best", tr("Beste Mobs"), 300, "w"),
                         ("gath", tr("Sammeln pro Std."), 120, "e"), ("gbest", tr("Bestes Vorkommen"), 280, "w")]
            self.tables["zones"] = ResultTable(self, self.nb, zone_cols)
            self.nb.add(self.tables["zones"], text=tr("Zonen"))
            for m in PROF_ORDER:
                cols = [("nr", "#", 40, "e"), ("name", "Name", 260, "w"), ("lvl", "Level", 60, "center"),
                        ("zone", tr("Zonen"), 260, "w"), ("ev", tr("pro {unit}", unit=unit(m)), 90, "e"),
                        ("hour", per_h, 90, "e"), ("top", tr("Wertvollste Items"), 340, "w")]
                self.tables[m] = ResultTable(self, self.nb, cols)
            self.map = MapView(self, self.nb)
            self.nb.add(self.map, text=tr("Karte"))
            lf = ttk.Frame(self.nb)
            c = self.colors
            self.log_text = tk.Text(lf, wrap="word", state="disabled", font=("TkFixedFont", 9), background=c["field"],
                                    foreground=c["fg"], relief="flat", highlightthickness=0, padx=6, pady=4)
            ys = ttk.Scrollbar(lf, orient="vertical", command=self.log_text.yview)
            self.log_text.configure(yscrollcommand=ys.set)
            self.log_text.pack(side="left", fill="both", expand=True)
            ys.pack(side="right", fill="y")
            self.nb.add(lf, text=tr("Protokoll"))

        def _row(self, parent, r, label, widget, hint=""):
            ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", padx=(6, 8), pady=3)
            widget.grid(row=r, column=1, sticky="we", pady=3)
            if hint:
                ttk.Label(parent, text=hint, style="Dim.TLabel", wraplength=230, justify="left").grid(
                    row=r, column=2, sticky="w", padx=6)

        def _path_entry(self, parent, name, kind, title, filetypes=None):
            f = ttk.Frame(parent)
            ttk.Entry(f, textvariable=self.var(name)).pack(side="left", fill="x", expand=True)

            def browse():
                cur = self.var(name).get().strip()
                start = cur if cur and os.path.exists(cur) else str(Path.home())
                if kind == "dir":
                    p = filedialog.askdirectory(parent=self.root, title=title, initialdir=start)
                else:
                    p = filedialog.askopenfilename(parent=self.root, title=title, initialdir=os.path.dirname(start)
                                                   if os.path.isfile(start) else start, filetypes=filetypes or [])
                if p:
                    self.var(name).set(p)
            ttk.Button(f, text="…", width=3, command=browse).pack(side="left", padx=(4, 0))
            return f

        def _build_settings(self):
            sf = ScrollFrame(self.nb, self.colors)
            self.nb.add(sf, text=tr("Einstellungen"))
            body = sf.inner
            body.columnconfigure(0, weight=1, uniform="c")
            body.columnconfigure(1, weight=1, uniform="c")

            # --- TSM
            f = ttk.LabelFrame(body, text=" " + tr("TSM-Preise") + " ", padding=6)
            f.grid(row=0, column=0, sticky="nwe", padx=6, pady=6)
            f.columnconfigure(1, weight=1)
            self._row(f, 0, tr("WoW-Ordner"), self._path_entry(f, "wow_path", "dir", tr("WoW-Ordner wählen")))
            ttk.Label(f, text=tr("leer = automatisch suchen"), style="Dim.TLabel").grid(row=1, column=1, sticky="w")
            self._row(f, 2, "AppData.lua", self._path_entry(f, "appdata", "file", tr("AppData.lua wählen"),
                                                           [("TSM AppData", "AppData.lua"), ("Lua", "*.lua")]))
            ttk.Label(f, text=tr("optional, statt WoW-Ordner"), style="Dim.TLabel").grid(row=3, column=1, sticky="w")
            rf = ttk.Frame(f)
            ttk.Button(rf, text=tr("Neu einlesen"), command=self.load_realms).pack(side="right", padx=(4, 0))
            self.realm_box = ttk.Combobox(rf, textvariable=self.var("realm"), width=18)
            self.realm_box.pack(side="left", fill="x", expand=True)
            self._row(f, 4, "Realm", rf)
            self.tsm_status = ttk.Label(f, text="", style="Dim.TLabel", wraplength=480, justify="left")
            self.tsm_status.grid(row=5, column=0, columnspan=3, sticky="w", padx=6)
            self._row(f, 6, tr("Preisquelle"), ttk.Combobox(f, textvariable=self.var("price_source"),
                                                            state="readonly",
                                                            values=[price_label(k) for k in PRICE_LABELS]))
            self._row(f, 7, tr("Mindestpreis (Gold)"), ttk.Entry(f, textvariable=self.var("min_price_gold"), width=8))
            self._row(f, 8, tr("Mind. Verkäufe/Tag"), ttk.Entry(f, textvariable=self.var("min_sold"), width=8))

            # --- Datenquelle
            f = ttk.LabelFrame(body, text=" " + tr("Dropdaten: ForeverDB") + " ", padding=6)
            f.grid(row=0, column=1, sticky="nwe", padx=6, pady=6)
            f.columnconfigure(0, weight=1)
            r = 0
            for key, text in DB_MODES:
                ttk.Radiobutton(f, text=tr(text), value=key, variable=self.var("db_mode"),
                                command=self.refresh_db_status).grid(row=r, column=0, sticky="w")
                r += 1
                if key == "folder":
                    pe = self._path_entry(f, "foreverdb", "dir", tr("ForeverDB-Ordner wählen"))
                    pe.grid(row=r, column=0, sticky="we", padx=(22, 0))
                    r += 1
            ttk.Checkbutton(f, text=tr("Herunterladen, wenn keine ForeverDB da ist"),
                            variable=self.var("auto_download"),
                            command=self.refresh_db_status).grid(row=r, column=0, sticky="w", pady=(6, 0))
            r += 1
            dl = ttk.Frame(f)
            dl.grid(row=r, column=0, sticky="we", pady=4)
            self.dl_btn = ttk.Button(dl, text=tr("Herunterladen / aktualisieren"), command=self.start_download)
            self.dl_btn.pack(side="left")
            ttk.Button(dl, text=tr("Ordner öffnen"), command=self.open_db_folder).pack(side="left", padx=4)
            r += 1
            self.db_status = ttk.Label(f, text="", style="Dim.TLabel", wraplength=480, justify="left")
            self.db_status.grid(row=r, column=0, sticky="w")
            r += 1
            ttk.Separator(f).grid(row=r, column=0, sticky="we", pady=6)
            r += 1
            ttk.Label(f, text=tr("Gespeicherte Wowhead-Seiten (optional):")).grid(row=r, column=0, sticky="w")
            r += 1
            self._path_entry(f, "wowhead_pages", "dir", tr("Ordner mit gespeicherten Wowhead-Seiten")).grid(
                row=r, column=0, sticky="we")
            r += 1
            ttk.Checkbutton(f, text=tr("Rohe Dropraten (keine Glättung)"),
                            variable=self.var("raw_rates")).grid(row=r, column=0, sticky="w", pady=(4, 0))

            # --- Berufe
            f = ttk.LabelFrame(body, text=" " + tr("Berufe") + " ", padding=6)
            f.grid(row=1, column=0, sticky="nwe", padx=6, pady=6)
            ttk.Label(f, text=tr("Skill (leer = alles zeigen)"), style="Dim.TLabel").grid(row=0, column=1, sticky="w")
            for i, p in enumerate(PROF_ORDER, 1):
                ttk.Checkbutton(f, text=method_label(p), variable=self.var(f"prof_{p}")).grid(
                    row=i, column=0, sticky="w", padx=(6, 16), pady=2)
                if PROF_SKILL[p]:
                    ttk.Spinbox(f, from_=0, to=300, increment=5, width=6,
                                textvariable=self.var(PROF_SKILL[p])).grid(row=i, column=1, sticky="w")
            ttk.Label(f, text=tr("Taschendiebstahl nur für Schurken sinnvoll."), style="Dim.TLabel").grid(
                row=len(PROF_ORDER) + 1, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 0))

            # --- Mobs
            f = ttk.LabelFrame(body, text=" Mobs ", padding=6)
            f.grid(row=1, column=1, sticky="nwe", padx=6, pady=6)
            f.columnconfigure(1, weight=1)
            checks = [("include_elites", "Elites"), ("include_rares", "Rare-Mobs"), ("include_bosses", "Bosse"),
                      ("include_dungeons", "Dungeon-Mobs"), ("include_gold", "Gold-Drops mitzählen")]
            cf = ttk.Frame(f)
            cf.grid(row=0, column=0, columnspan=3, sticky="w")
            for i, (n, t) in enumerate(checks):
                ttk.Checkbutton(cf, text=tr(t), variable=self.var(n)).grid(row=i // 3, column=i % 3, sticky="w",
                                                                             padx=(6, 14), pady=2)
            self._row(f, 1, tr("Mindestchance (%)"), ttk.Entry(f, textvariable=self.var("min_chance_pct"), width=8))
            self._row(f, 2, tr("Mindest-Spawns"), ttk.Entry(f, textvariable=self.var("min_spawns"), width=8))
            ttk.Separator(f).grid(row=3, column=0, columnspan=3, sticky="we", pady=6)
            self._row(f, 4, tr("Fester Bereich von"), ttk.Entry(f, textvariable=self.var("range_lo"), width=8),
                      tr("optional, statt Level ± Bereich"))
            self._row(f, 5, tr("bis"), ttk.Entry(f, textvariable=self.var("range_hi"), width=8))

            # --- Schätzung
            f = ttk.LabelFrame(body, text=" " + tr("Schätzung pro Stunde") + " ", padding=6)
            f.grid(row=2, column=0, sticky="nwe", padx=6, pady=6)
            self._row(f, 0, tr("Kills pro Stunde"), ttk.Entry(f, textvariable=self.var("kills_per_hour"), width=8))
            self._row(f, 1, tr("Knoten pro Stunde"), ttk.Entry(f, textvariable=self.var("nodes_per_hour"), width=8))
            self._row(f, 2, tr("Angelwürfe pro Stunde"),
                      ttk.Entry(f, textvariable=self.var("casts_per_hour"), width=8))

            f = ttk.Frame(body, padding=6)
            f.grid(row=2, column=1, sticky="nwe", padx=6, pady=6)
            ttk.Label(f, text=tr("Einstellungen werden gespeichert in {path}", path=app_dir() / SETTINGS_FILE),
                      style="Dim.TLabel", wraplength=520).pack(anchor="w")
            ttk.Button(f, text=tr("Auf Standard zurücksetzen"), command=self.reset_settings).pack(anchor="w", pady=4)

        # ------------------------------------------------------------------ Einstellungen
        def values(self):
            return {k: v.get() for k, v in self.vars.items()}

        @staticmethod
        def _read_settings():
            try:
                data = json.loads((app_dir() / SETTINGS_FILE).read_text(encoding="utf-8"))
                return data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                return {}

        def save_settings(self):
            data = self.values()
            data["price_source"] = str(data.get("price_source", "auto")).split(" ")[0]
            try:
                app_dir().mkdir(parents=True, exist_ok=True)
                (app_dir() / SETTINGS_FILE).write_text(json.dumps(data, indent=1, ensure_ascii=False),
                                                       encoding="utf-8")
            except OSError:
                pass

        def reset_settings(self):
            if messagebox.askyesno(tr("Zurücksetzen"), tr("Alle Einstellungen auf Standard setzen?"),
                                   parent=self.root):
                keep = {k: self.var(k).get() for k in ("lang", "theme")}
                for k, d in FIELDS.items():
                    self.var(k).set(keep.get(k, d))
                self.var("price_source").set(price_label("auto"))

        def change_language(self):
            code = next((k for k, v in LANGS.items() if v == self.lang_var.get()), "en")
            if code != self.var("lang").get():
                old = self.var("lang").get()
                self.var("lang").set(code)
                if not self.rebuild():
                    self.var("lang").set(old)
                    self.lang_var.set(LANGS[old])

        def toggle_theme(self):
            old = self.var("theme").get()
            self.var("theme").set("light" if old == "dark" else "dark")
            if not self.rebuild():
                self.var("theme").set(old)

        def on_close(self):
            self.save_settings()
            self.root.destroy()

        # ------------------------------------------------------------------ Hilfen
        def log(self, msg):
            self.log_lines.append(msg)
            self.log_text.configure(state="normal")
            self.log_text.insert("end", msg + "\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        def set_busy(self, busy, text=None):
            self.busy = busy
            for b in (self.run_btn, self.dl_btn):
                b.configure(state="disabled" if busy else "normal")
            if text is not None:
                self.status.configure(text=text)
            if not busy:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)

        def _thread(self, fn, *args):
            def wrap():
                try:
                    fn(*args)
                except (EngineError, DownloadError, WowheadError) as e:
                    self.q.put(("error", str(e)))
                except Exception:  # noqa: BLE001 - alles anzeigen statt still abzubrechen
                    self.q.put(("error", tr("Unerwarteter Fehler:") + "\n" + traceback.format_exc()))
            threading.Thread(target=wrap, daemon=True).start()

        def _poll(self):
            try:
                while True:
                    msg = self.q.get_nowait()
                    getattr(self, "_on_" + msg[0])(*msg[1:])
            except queue.Empty:
                pass
            self.root.after(80, self._poll)

        def _on_log(self, text):
            self.log(text)

        def _on_progress(self, frac, text):
            if frac is None:
                if str(self.progress.cget("mode")) != "indeterminate":
                    self.progress.configure(mode="indeterminate")
                    self.progress.start(12)
            else:
                self.progress.stop()
                self.progress.configure(mode="determinate", value=frac * 100)
            if text:
                self.status.configure(text=text)

        def _on_error(self, text):
            self.set_busy(False, tr("Fehler – siehe Meldung."))
            self.log(tr("FEHLER:") + " " + text)
            messagebox.showerror(tr("Fehler"), text, parent=self.root)

        def _dl_progress(self, label, done, total):
            frac = done / total if total else None
            self.q.put(("progress", frac, tr("Lade {label} … {mb} MB", label=label, mb=f"{done / 1e6:.1f}")))

        def zone_label(self, z):
            if self.last and z in self.last.names:
                return self.last.names[z]
            src = self.last.source if self.last else None
            if src is not None and hasattr(src, "zone_name") and z > 0:
                try:
                    return src.zone_name(z)
                except Exception:  # noqa: BLE001
                    pass
            return f"Zone {z}"

        # ------------------------------------------------------------------ TSM / Realms
        def load_realms(self, quiet=False):
            try:
                cfg = config_from_values(self.values())
            except EngineError as e:
                if not quiet:
                    messagebox.showerror(tr("Fehler"), str(e), parent=self.root)
                return

            def work():
                try:
                    prices = load_prices(cfg, lambda m: self.q.put(("log", m)))
                except EngineError as e:
                    self.q.put(("tsm", None, str(e)))
                    return
                self.q.put(("tsm", prices, None))
            threading.Thread(target=work, daemon=True).start()

        def _on_tsm(self, prices, err):
            self.tsm_prices, self.tsm_error = prices, err
            if prices is not None:
                self.realms = prices.tsm.realm_keys
                self.realm_box.configure(values=self.realms)
                if not self.var("realm").get() and self.realms:
                    self.var("realm").set(self.realms[0])
            self.show_tsm_status()
            self.refresh_db_status()

        def show_tsm_status(self):
            prices = self.tsm_prices
            if self.tsm_error:
                self.tsm_status.configure(text="⚠ " + self.tsm_error, foreground=self.colors["err"])
            elif prices is not None:
                when = tr(", Stand {when}", when=fmt_dt(prices.newest)) if prices.newest else ""
                self.tsm_status.configure(text=f"✓ {prices.appdata}\n   " + tr("Regionen:") + " "
                                          + (", ".join(prices.tsm.region_keys) or "-") + when,
                                          foreground=self.colors["ok"])

        # ------------------------------------------------------------------ ForeverDB
        def current_db_folder(self):
            v = self.values()
            mode = v["db_mode"]
            if mode == "wowhead":
                return None, tr("Wowhead online – keine lokale Datenbank.")
            if mode == "folder":
                p = v["foreverdb"].strip()
                if not p:
                    return None, tr("Bitte einen Ordner wählen (den ForeverDB-Ordner oder den Ordner darüber).")
                return locate_foreverdb(Config(foreverdb=p), None), None
            if v["appdata"].strip():
                appdata = Path(v["appdata"].strip())
            else:
                try:
                    found = find_appdata(v["wow_path"].strip() or None)
                except OSError:
                    found = []
                forever = [f for f in found if f[1] == "forever"] or found
                appdata = forever[0][0] if forever else None
            return locate_foreverdb(Config(), appdata), None

        def refresh_db_status(self):
            if not hasattr(self, "db_status") or not self.db_status.winfo_exists():
                return
            c = self.colors
            try:
                folder, msg = self.current_db_folder()
            except Exception as e:  # noqa: BLE001
                folder, msg = None, str(e)
            if msg:
                self.db_status.configure(text=msg, foreground=c["dim"])
                return
            info = db_info(folder)
            if not info["path"]:
                text = (tr("⚠ Keine ForeverDB im gewählten Ordner gefunden.")
                        if self.var("db_mode").get() == "folder" else tr("⚠ Keine ForeverDB im WoW-Ordner gefunden."))
                text += " " + (tr("Sie wird beim Suchen automatisch heruntergeladen.")
                               if self.var("auto_download").get() else tr("Bitte herunterladen."))
                self.db_status.configure(text=text, foreground=c["warn"])
                return
            text = f"✓ {info['path']}\n   Version {info['version'] or '?'}"
            text += tr(" + Full-Paket") if info["full"] else tr(" (ohne Full-Paket: Droplisten gekürzt)")
            if info["downloaded"]:
                try:
                    when = fmt_dt(datetime.fromtimestamp(float(info["downloaded"])))
                except (TypeError, ValueError, OSError):
                    when = str(info["downloaded"])
                text += "\n   " + tr("heruntergeladen am {when}", when=when)
            self.db_status.configure(text=text, foreground=c["ok"])

        def open_db_folder(self):
            folder = self.current_db_folder()[0] or downloaded_db()
            target = Path(folder).parent if folder else app_dir()
            target.mkdir(parents=True, exist_ok=True)
            if sys.platform.startswith("win"):
                os.startfile(str(target))  # noqa: S606
            else:
                webbrowser.open(target.as_uri())

        def start_download(self):
            if self.busy:
                return
            self.set_busy(True, tr("Lade ForeverDB …"))
            self.log(tr("Lade ForeverDB von GitHub (foreverfraddons/forever-db) …"))

            def work():
                folder = download_foreverdb(progress=self._dl_progress)
                self.q.put(("downloaded", str(folder)))
            self._thread(work)

        def _on_downloaded(self, folder):
            self.cache["source"] = self.cache["source_key"] = None
            info = db_info(folder)
            self.log(tr("ForeverDB gespeichert: {path} (Version {v})", path=folder, v=info["version"]))
            if self.var("db_mode").get() == "folder":
                # Die heruntergeladene Kopie gleich verlinken, sonst bliebe der alte Ordner aktiv
                self.var("foreverdb").set(folder)
            self.set_busy(False, tr("ForeverDB {v} bereit.", v=info["version"]))
            self.refresh_db_status()

        # ------------------------------------------------------------------ Analyse
        def start_run(self):
            if self.busy:
                return
            try:
                cfg = config_from_values(self.values())
                if not cfg.level and cfg.range_lo is None:
                    raise EngineError(tr("Bitte ein Level eintragen."))
            except EngineError as e:
                messagebox.showerror(tr("Eingabe prüfen"), str(e), parent=self.root)
                return
            self.save_settings()
            self.set_busy(True, tr("Suche …"))
            self.log("—" * 60)
            self._thread(self._work, cfg)

        def _work(self, cfg: Config):
            log = lambda m: self.q.put(("log", m))  # noqa: E731
            self.q.put(("progress", None, tr("Lese TSM-Daten …")))
            appdata_key = (cfg.wow_path, cfg.appdata, cfg.flavor)
            prices = self.cache["prices"]
            if prices is not None and self.cache["prices_key"] == appdata_key:
                try:
                    if prices.appdata.stat().st_mtime != self.cache["prices_mtime"]:
                        prices = None  # TSM-Daten wurden aktualisiert
                except OSError:
                    prices = None
            else:
                prices = None
            if prices is None:
                prices = load_prices(cfg, log)
                self.cache.update(prices=prices, prices_key=appdata_key, prices_mtime=prices.appdata.stat().st_mtime)

            src_key = (cfg.source, cfg.foreverdb, cfg.wowhead_pages, str(prices.appdata))
            source = self.cache["source"] if self.cache["source_key"] == src_key else None
            if source is None:
                self.q.put(("progress", None, tr("Lade Dropdaten (beim ersten Mal bis zu einer Minute) …")))
                source, _label = open_source(cfg, prices, log, self._dl_progress)
                self.cache.update(source=source, source_key=src_key)
                self.q.put(("dbchanged",))

            state = {"last": -1}

            def progress(n, total, _item):
                pct = int(100 * n / max(total, 1))
                if pct != state["last"]:
                    state["last"] = pct
                    self.q.put(("progress", n / max(total, 1), tr("Analysiere {n}/{total} Items …", n=n,
                                                                    total=total)))

            out = run(cfg, log=log, progress=progress, prices=prices, source=source)
            self.q.put(("done", out))

        def _on_dbchanged(self):
            self.refresh_db_status()

        def _on_done(self, out):
            self.last = out
            self.map_obj = None
            res, s = out.result, out.settings
            self.fill_tables()
            for b in (self.html_btn, self.csv_btn):
                b.configure(state="normal")
            msg = tr("Fertig: {mobs} Mobs, {spots} Sammel-/Angelspots, Level {lo}-{hi}.", mobs=len(res.mobs),
                     spots=len(res.gathering), lo=s.min_level, hi=s.max_level)
            if res.blocked:
                msg += " " + tr("Wowhead blockiert – ForeverDB nutzen!")
            for e in res.errors:
                self.log(tr("WARNUNG:") + " " + e)
            self.log(msg)
            self.set_busy(False, msg)
            self.nb.select(self.tables["mobs"])

        # ------------------------------------------------------------------ Tabellen
        def fill_tables(self):
            out = self.last
            res, s, names = out.result, out.settings, out.names

            def search(sp):
                return " ".join([sp.name, _zones(sp, names, 20)] + [l.name for l in sp.loot]).lower()

            rows = []
            for i, m in enumerate(res.mobs, 1):
                loot = m.ev_for("drop") + m.ev_for("pickpocket")
                vals = (i, _mob_name(m), _levels(m), _zones(m, names), _kills(m), fmt_gold(loot),
                        fmt_gold(m.ev_for("gold")), fmt_gold(m.ev_for("skinning")), fmt_gold(m.ev),
                        fmt_gold(m.ev * s.kills_per_hour), _top_loot(m, 2))
                sort = (i, m.name.lower(), m.minlevel or 0, _zones(m, names).lower(), m.kills or 0, loot,
                        m.ev_for("gold"), m.ev_for("skinning"), m.ev, m.ev, 0)
                rows.append((m, vals, sort, search(m)))
            self.tables["mobs"].set_rows(rows)

            rows = []
            for i, z in enumerate(res.zones, 1):
                lvl = f"{z.minlevel}-{z.maxlevel}" if z.minlevel else "?"
                best = sorted(z.mobs, key=lambda m: m.ev, reverse=True)[:3]
                g = max(z.gathering, key=lambda g: g.ev * s.per_hour(g.method)) if z.gathering else None
                mph = z.mob_score * s.kills_per_hour
                gph = g.ev * s.per_hour(g.method) if g else 0
                vals = (i, z.name, lvl, fmt_gold(mph) if best else "-", ", ".join(m.name for m in best),
                        fmt_gold(gph) if g else "-", f"{method_label(g.method)}: {_spot_name(g)}" if g else "")
                sort = (i, z.name.lower(), z.minlevel or 0, mph, 0, gph, 0)
                text = " ".join([z.name] + [m.name for m in z.mobs] + [x.name for x in z.gathering]).lower()
                rows.append((z, vals, sort, text))
            self.tables["zones"].set_rows(rows)

            for m in PROF_ORDER:
                t = self.tables[m]
                if m not in s.professions:
                    if str(t) in self.nb.tabs():
                        self.nb.forget(t)
                    continue
                if str(t) not in self.nb.tabs():
                    self.nb.insert(self.map, t, text=method_label(m))
                per_h = s.per_hour(m)
                rows = []
                for i, sp in enumerate(res.by_method(m), 1):
                    ev = sp.ev_for(m)
                    name = _mob_name(sp) if sp.kind == "npc" else _spot_name(sp)
                    vals = (i, name, _levels(sp) if sp.kind == "npc" else "", _zones(sp, names, 3), fmt_gold(ev),
                            fmt_gold(ev * per_h), _top_loot(sp, 2, m))
                    sort = (i, name.lower(), sp.minlevel or 0, _zones(sp, names, 3).lower(), ev, ev, 0)
                    rows.append((sp, vals, sort, search(sp)))
                t.set_rows(rows)
                self.nb.tab(t, text=f"{method_label(m)} ({len(rows)})")
            self.nb.tab(self.tables["mobs"], text=f"Mobs ({len(res.mobs)})")
            self.nb.tab(self.tables["zones"], text=f"{tr('Zonen')} ({len(res.zones)})")

        def describe(self, obj):
            """Text für die Detailansicht: [(Text, Tag)]."""
            out = self.last
            s, names = out.settings, out.names
            if not hasattr(obj, "kind"):  # Zone
                z = obj
                parts = [(z.name, "b"), (f"  Level {z.minlevel}-{z.maxlevel}\n" if z.minlevel else "\n", "dim")]
                if z.mobs:
                    parts.append((tr("Beste Mobs:") + "\n", "b"))
                    for m in sorted(z.mobs, key=lambda m: m.ev, reverse=True)[:6]:
                        parts.append((f"  {_mob_name(m)} ({_levels(m)}): {fmt_gold(m.ev)}/Kill, "
                                      f"{fmt_gold(m.ev * s.kills_per_hour)}/h\n", None))
                if z.gathering:
                    parts.append((tr("Sammeln / Angeln:") + "\n", "b"))
                    for g in sorted(z.gathering, key=lambda g: g.ev * s.per_hour(g.method), reverse=True)[:6]:
                        parts.append((f"  {method_label(g.method)}: {_spot_name(g)} – "
                                      f"{fmt_gold(g.ev * s.per_hour(g.method))}/h\n", None))
                return parts
            sp = obj
            name = _mob_name(sp) if sp.kind == "npc" else _spot_name(sp)
            parts = [(name, "b")]
            if sp.kind == "npc":
                parts.append((f"   Level {_levels(sp)} · " + tr("Datenbasis:") + f" {_kills_long(sp)}\n", "dim"))
            else:
                parts.append((f"   {method_label(sp.method)}\n", "dim"))
            parts.append((tr("Zonen:") + f" {_zones(sp, names, 12)}\n", None))
            parts.append((tr("Wert gesamt: {v} pro {unit}", v=fmt_gold(sp.ev), unit=unit(sp.method)) + "\n\n", None))
            parts.append((f"{'Item':<40} {tr('Art'):<16} {'Chance':>8} {tr('Preis'):>11} {tr('Wert'):>10} "
                          f"{tr('Verk./Tag'):>9}\n", "b"))
            for l in sorted(sp.loot, key=lambda l: l.ev, reverse=True):
                sold = "" if l.sold_per_day is None else f"{l.sold_per_day:.1f}"
                parts.append((f"{l.name[:40]:<40} {method_label(l.method):<16} "
                              f"{l.chance * 100:>7.2f}% {fmt_gold(l.price):>11} {fmt_gold(l.ev):>10} {sold:>9}\n",
                              None))
            return parts

        # ------------------------------------------------------------------ Karte
        def _layer(self, sp, color):
            name = _spot_name(sp) if sp.kind != "npc" else sp.name
            if sp.kind == "npc":
                return (name, color, "c", [sp.id])
            if sp.kind == "object":
                return (name, color, "o", [sp.id] + list(sp.extra_ids))
            return (name, color, None, [])

        def show_on_map(self, obj):
            if not self.last:
                return
            self.map_obj = obj
            if hasattr(obj, "kind"):
                sp = obj
                note = tr("Überall im offenen Wasser der Zone angeln.") if sp.kind == "zone" else ""
                title = _mob_name(sp) if sp.kind == "npc" else _spot_name(sp)
                if sp.kind == "npc" and sp.minlevel:
                    title += f"  (Level {_levels(sp)})"
                self.map.show(title, [self._layer(sp, LAYER_COLORS[0])], sp.zones, note)
            else:
                z = obj
                s = self.last.settings
                spots = sorted(z.mobs, key=lambda m: m.ev, reverse=True)[:3]
                spots += sorted([g for g in z.gathering if g.kind != "zone"],
                                key=lambda g: g.ev * s.per_hour(g.method), reverse=True)[:3]
                layers = [self._layer(sp, LAYER_COLORS[i % len(LAYER_COLORS)]) for i, sp in enumerate(spots)]
                self.map.show(z.name, layers, [z.zone_id])
            self.nb.select(self.map)

        # ------------------------------------------------------------------ Export
        def _export(self, kind):
            if not self.last:
                return
            s = self.last.settings
            default = f"farmfinder-{s.min_level}-{s.max_level}.{kind}"
            path = filedialog.asksaveasfilename(parent=self.root, defaultextension="." + kind,
                                                initialfile=default, filetypes=[(kind.upper(), "*." + kind)])
            if not path:
                return
            out = self.last
            try:
                if kind == "html":
                    write_html(path, out.result, s, out.names, out.source.url, out.source_label)
                else:
                    write_csv(path, out.result, s, out.names)
            except OSError as e:
                messagebox.showerror(tr("Fehler"), tr("Konnte nicht speichern: {err}", err=e), parent=self.root)
                return
            self.log(tr("Gespeichert: {path}", path=path))
            if kind == "html" and messagebox.askyesno(tr("Gespeichert"), tr("Report im Browser öffnen?"),
                                                      parent=self.root):
                webbrowser.open(Path(path).resolve().as_uri())

        def export_html(self):
            self._export("html")

        def export_csv(self):
            self._export("csv")


def _dpi_awareness():
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass


def main(argv=None) -> int:
    if tk is None:
        print("Tkinter is missing. Linux: install 'tk' (Arch) or 'python3-tk' (Debian/Ubuntu). "
              "Windows: install Python from python.org with the 'tcl/tk' option.", file=sys.stderr)
        return 1
    _dpi_awareness()
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
