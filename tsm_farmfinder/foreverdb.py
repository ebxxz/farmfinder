"""Lokale Datenquelle: das Addon ForeverDB (github.com/foreverfraddons/forever-db, GPL-3.0).

ForeverDB bündelt Forever-Clientdaten, QuestieDB, VMaNGOS, cMaNGOS, pfQuest und echte Forever-Lootzählungen
(Drop Tables) in Lua-Dateien unter Interface/AddOns/ForeverDB (+ optional ForeverDB_Full mit
ungekürzten Droplisten). Benutzte Tabellen:

    npc[id]   = {name, sub, minLv, maxLv, rank}          rank: 0 normal, 1 elite, 2 rar-elite, 3 boss, 4 rar
    obj[id]   = {name}
    item[id]  = {name, quality, reqLevel, ?, class, subclass, ...}
    drop/odrop/skin[item] = {quelle, chance_pro_10000, quelle, chance, ...}   (0 = Rate unbekannt)
    gold[npc] = {Ø Kupfer pro Kill, min, max, kills}
    spw["c<npc>"/"o<obj>"] = {{mapId, x, y, x, y, ...}, ...}   Weltkoordinaten
    spm["c<npc>"] = {[uiMap] = {x, y, ...}}                      Kartenpositionen (Forever-Inhalte)
    umap[uiMap] = {name, parent, type, ...}      umaa[id] = {uiMap, mapId, areaId, ..., minX, minY, minZ, maxX, maxY, maxZ}
    oskill[obj] = {"Herbalism"/"Mining", skill}
"""
from __future__ import annotations

import hashlib
import json
import pickle
import re
import statistics
from pathlib import Path

TABLES = {"npc", "obj", "item", "drop", "odrop", "skin", "gold", "spw", "spm", "umap", "umaa", "oskill",
          "zbord", "nfac", "area", "fish"}
FULL_TABLES = {"drop", "odrop", "skin", "gold", "spw"}
PARSER_VERSION = 10

TOKEN_RE = re.compile(
    r'\s*(?:(?P<str>"(?:[^"\\]|\\.)*")|(?P<num>-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)'
    r"|(?P<name>[A-Za-z_]\w*)|(?P<p>[{}\[\]=,;]))"
)
BLOCK_RE = re.compile(r"local t = D\.(\w+)")
ENTRY_RE = re.compile(r'^t\[("(?:[^"\\]|\\.)*"|-?\d+)\]=(.*)$')

# Klassische Skill-Anforderungen, falls ForeverDB (oskill) keine liefert
NODE_SKILL = {
    # Bergbau
    "Copper Vein": 1, "Tin Vein": 65, "Silver Vein": 75, "Incendicite Mineral Vein": 65,
    "Lesser Bloodstone Deposit": 75, "Iron Deposit": 125, "Indurium Mineral Vein": 150, "Gold Vein": 155,
    "Mithril Deposit": 175, "Ooze Covered Mithril Deposit": 175, "Truesilver Deposit": 230,
    "Ooze Covered Truesilver Deposit": 230, "Dark Iron Deposit": 230, "Small Thorium Vein": 245,
    "Ooze Covered Thorium Vein": 245, "Rich Thorium Vein": 275, "Ooze Covered Rich Thorium Vein": 275,
    # Kräuterkunde
    "Peacebloom": 1, "Silverleaf": 1, "Earthroot": 15, "Mageroyal": 50, "Briarthorn": 70, "Stranglekelp": 85,
    "Bruiseweed": 100, "Wild Steelbloom": 115, "Grave Moss": 120, "Kingsblood": 125, "Liferoot": 150,
    "Fadeleaf": 160, "Goldthorn": 170, "Khadgar's Whisker": 185, "Wintersbite": 195, "Firebloom": 205,
    "Purple Lotus": 210, "Arthas' Tears": 220, "Sungrass": 230, "Blindweed": 235, "Ghost Mushroom": 245,
    "Gromsblood": 250, "Golden Sansam": 260, "Dreamfoil": 270, "Mountain Silversage": 280, "Plaguebloom": 285,
    "Icecap": 290, "Black Lotus": 300,
}
INSTANCE_NAMES = {
    30: "Alterac Valley", 33: "Shadowfang Keep", 34: "The Stockade", 36: "The Deadmines", 43: "Wailing Caverns",
    47: "Razorfen Kraul", 48: "Blackfathom Deeps", 70: "Uldaman", 90: "Gnomeregan", 109: "Sunken Temple",
    129: "Razorfen Downs", 189: "Scarlet Monastery", 209: "Zul'Farrak", 229: "Blackrock Spire",
    230: "Blackrock Depths", 249: "Onyxia's Lair", 289: "Scholomance", 309: "Zul'Gurub", 329: "Stratholme",
    349: "Maraudon", 389: "Ragefire Chasm", 409: "Molten Core", 429: "Dire Maul", 469: "Blackwing Lair",
    489: "Warsong Gulch", 509: "Ruins of Ahn'Qiraj", 529: "Arathi Basin", 531: "Temple of Ahn'Qiraj",
    533: "Naxxramas",
}
FISHING_WORDS = ("School", "Wreckage", "Pool", "Floating Debris", "Oil Spill", "Elemental Water")

ITEM_CLASS_TRADE = 7
SUB_HERB, SUB_METAL = 9, 7


WORLD_DROP_CLASSES = (2, 4, 9)  # Waffen, Rüstung, Rezepte
WORLD_DROP_MIN_SOURCES = 10  # ab so vielen NPCs gilt ein Item als Weltdrop
SKIN_SUBCLASS = 6  # Itemunterklasse "Leder" der Handwerkswaren (Klasse 7)

class LuaSyntaxError(ValueError):
    pass


def parse_lua_value(text: str):
    """Parst ein Lua-Literal (Tabellen, Strings, Zahlen, nil/true/false).

    Reine Array-Tabellen werden zu list, Tabellen mit Schlüsseln zu dict.
    """
    tokens = [(m.lastgroup, m.group(m.lastgroup)) for m in TOKEN_RE.finditer(text)]
    pos = 0

    def value():
        nonlocal pos
        kind, tok = tokens[pos]
        pos += 1
        if kind == "num":
            return float(tok) if any(c in tok for c in ".eE") else int(tok)
        if kind == "str":
            s = tok[1:-1]
            return s.replace('\\"', '"').replace("\\\\", "\\") if "\\" in s else s
        if kind == "name":
            return {"nil": None, "true": True, "false": False}.get(tok, tok)
        if tok == "{":
            return table()
        raise LuaSyntaxError(f"Unerwartet: {tok}")

    def table():
        nonlocal pos
        arr, hsh = [], {}
        while True:
            kind, tok = tokens[pos]
            if tok == "}":
                pos += 1
                break
            if tok in (",", ";"):
                pos += 1
                continue
            if tok == "[":
                pos += 1
                key = value()
                pos += 2  # "]" "="
                hsh[key] = value()
            elif kind == "name" and pos + 1 < len(tokens) and tokens[pos + 1][1] == "=":
                pos += 2
                hsh[tok] = value()
            else:
                arr.append(value())
        if not hsh:
            return arr
        for i, v in enumerate(arr, 1):
            hsh[i] = v
        return hsh

    return value()


def _parse_files(files: list[Path], wanted: set[str]) -> dict[str, dict]:
    out: dict[str, dict] = {t: {} for t in wanted}
    for f in files:
        current = None
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith(";(function()"):
                    m = BLOCK_RE.search(line)
                    current = m.group(1) if m and m.group(1) in wanted else None
                    continue
                if current is None or not line.startswith("t["):
                    continue
                m = ENTRY_RE.match(line.rstrip("\n"))
                if not m:
                    continue
                key = m.group(1)
                key = key[1:-1] if key.startswith('"') else int(key)
                try:
                    out[current][key] = parse_lua_value(m.group(2))
                except (LuaSyntaxError, IndexError):
                    continue
    return out


def _toc_files(folder: Path) -> list[Path]:
    toc = next(folder.glob("*.toc"), None)
    if toc is None:
        return sorted(folder.glob("*.lua"))
    files = []
    for line in toc.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and line.endswith(".lua"):
            files.append(folder / line.replace("\\", "/"))
    return [f for f in files if f.is_file()]


def looks_valid(folder: str | Path) -> bool:
    """Schneller Formatcheck: Original-ForeverDB-Dateien enthalten Blöcke wie ';(function() local t = D.npc'."""
    files = _toc_files(Path(folder)) if (Path(folder) / "ForeverDB.toc").is_file() else []
    for f in files[:2]:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                if "local t = D." in fh.read(400_000):
                    return True
        except OSError:
            pass
    return False


def find_foreverdb(addons_dirs: list[Path]) -> Path | None:
    for d in addons_dirs:
        p = Path(d) / "ForeverDB"
        if (p / "ForeverDB.toc").is_file() and looks_valid(p):
            return p
    return None


def _flat_pairs(v):
    """{a, ca, b, cb, ...} -> [(a, ca), (b, cb), ...]"""
    if not isinstance(v, list):
        return []
    return [(v[i], v[i + 1]) for i in range(0, len(v) - 1, 2)]


class ForeverDB:
    """Liefert dieselbe Schnittstelle wie die Wowhead-Klasse (item(), zone(), url() ...), aber lokal."""

    offline = True
    local = True
    requests_made = 0
    flavor = "forever"

    def __init__(self, folder: str | Path, cache_dir: str | Path | None = None, verbose: bool = True):
        self.folder = Path(folder)
        full = self.folder.parent / "ForeverDB_Full"
        self.full_folder = full if (full / "ForeverDB_Full.toc").is_file() else None
        cache_dir = Path(cache_dir or Path.home() / ".tsm-farmfinder" / "cache")
        cache_dir.mkdir(parents=True, exist_ok=True)

        files = _toc_files(self.folder)
        full_files = _toc_files(self.full_folder) if self.full_folder else []
        self.files = files + full_files
        if not files:
            raise FileNotFoundError(f"Keine ForeverDB-Daten in {self.folder}")
        sig = hashlib.sha1(
            repr([PARSER_VERSION] + [(str(f), f.stat().st_size, f.stat().st_mtime) for f in files + full_files]).encode()
        ).hexdigest()[:16]
        cache = cache_dir / f"foreverdb-{sig}.pickle"
        self.build = None
        if cache.is_file():
            with open(cache, "rb") as fh:
                self.t = pickle.load(fh)
        else:
            if verbose:
                print("Lese ForeverDB (einmalig, ~30 s)…", flush=True)
            self.t = _parse_files(files, TABLES)
            if full_files:
                full = _parse_files(full_files, FULL_TABLES)
                for name, tab in full.items():
                    self.t[name].update(tab)
            self._index()
            for old in cache_dir.glob("foreverdb-*.pickle"):
                old.unlink()
            with open(cache, "wb") as fh:
                pickle.dump(self.t, fh, protocol=pickle.HIGHEST_PROTOCOL)
        m = re.search(r'build="([^"]+)"', files[0].read_text(encoding="utf-8", errors="replace")[:2000])
        self.build = m.group(1) if m else None

    # ------------------------------------------------------------ Vorberechnung
    def _index(self):
        t = self.t
        # Zonen-Rechtecke: nur echte Zonenkarten (Typ 3)
        rects = []
        for e in t["umaa"].values():
            if not isinstance(e, list) or len(e) < 13:
                continue
            ui, map_id = e[0], e[1]
            um = t["umap"].get(ui)
            if not um or len(um) < 3 or um[2] != 3:
                continue
            x0, y0, x1, y1 = e[7], e[8], e[10], e[11]
            rects.append((map_id, min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), ui,
                          abs(x1 - x0) * abs(y1 - y0)))
        rects.sort(key=lambda r: r[6])  # kleinste zuerst = genaueste Zone

        # Echte Zonenumrisse (zbord: Weltkoordinaten-Polygone), sonst Rechtecke
        polys = []  # (map_id, minx, miny, maxx, maxy, ui, loops)
        for z in t["zbord"].values():
            if not isinstance(z, dict) or not isinstance(z.get("w"), list) or z.get("ui") not in t["umap"]:
                continue
            loops = [l for l in z["w"] if isinstance(l, list) and len(l) >= 6]
            if not loops:
                continue
            xs = [v for l in loops for v in l[0::2]]
            ys = [v for l in loops for v in l[1::2]]
            polys.append((z.get("c"), min(xs), min(ys), max(xs), max(ys), z["ui"], loops))
        poly_maps = {p[0] for p in polys}

        def in_loops(x, y, loops):
            inside = False
            for l in loops:
                n = len(l) // 2
                j = n - 1
                for i in range(n):
                    xi, yi, xj, yj = l[2 * i], l[2 * i + 1], l[2 * j], l[2 * j + 1]
                    if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
                        inside = not inside
                    j = i
            return inside

        cell_cache: dict[tuple, int | None] = {}

        def zone_at(map_id, x, y):
            key = (map_id, int(x // 25), int(y // 25))
            if key in cell_cache:
                return cell_cache[key]
            found = None
            if map_id in poly_maps:
                cands = [p for p in polys if p[0] == map_id and p[1] <= x <= p[3] and p[2] <= y <= p[4]]
                if len(cands) == 1 and in_loops(x, y, cands[0][6]):
                    found = cands[0][5]
                else:
                    for p in cands:
                        if in_loops(x, y, p[6]):
                            found = p[5]
                            break
            if found is None:
                for r in rects:
                    if r[0] == map_id and r[1] <= x <= r[3] and r[2] <= y <= r[4]:
                        found = r[5]
                        break
            cell_cache[key] = found
            return found

        spawns: dict[str, int] = {}
        outdoor_maps = poly_maps | {r[0] for r in rects}

        def zones_of(key):
            counts: dict[int, int] = {}
            total = 0
            spm = t["spm"].get(key)
            if isinstance(spm, dict):
                for ui, pts in spm.items():
                    k = max(1, len(pts) // 2) if isinstance(pts, list) else 1
                    total += k
                    um = t["umap"].get(ui)
                    if um and len(um) > 2 and um[2] == 3:
                        counts[ui] = counts.get(ui, 0) + k
            for group in t["spw"].get(key) or []:
                if not isinstance(group, list) or len(group) < 3:
                    continue
                map_id = group[0]
                total += (len(group) - 1) // 2
                if map_id not in outdoor_maps:
                    # Instanz: Zone = -mapId
                    counts[-map_id] = counts.get(-map_id, 0) + (len(group) - 1) // 2
                    continue
                for i in range(1, min(len(group) - 1, 81), 2):
                    z = zone_at(map_id, group[i], group[i + 1])
                    if z is not None:
                        counts[z] = counts.get(z, 0) + 1
            spawns[key] = total
            return [z for z, _ in sorted(counts.items(), key=lambda kv: -kv[1])]

        t["_npczones"] = {nid: zones_of(f"c{nid}") for nid in t["npc"]}
        t["_dungeon"] = {nid for nid, zs in t["_npczones"].items() if zs and zs[0] < 0}
        t["_objzones"] = {oid: zones_of(f"o{oid}") for oid in t["obj"]}
        t["_spawns"] = spawns

        # Levelbereich je Zone aus den dort lebenden (normalen) NPCs
        levels: dict[int, list[int]] = {}
        for nid, zs in t["_npczones"].items():
            n = t["npc"].get(nid)
            if not n or len(n) < 4 or not isinstance(n[2], int) or not 1 < n[2] <= 63:
                continue
            if (n[4] if len(n) > 4 else 0) not in (0, None) or nid in t["nfac"]:
                continue
            if spawns.get(f"c{nid}", 0) < 3:
                continue
            for z in zs[:1]:
                if z > 0:
                    levels.setdefault(z, []).append(n[2])
        zl = {}
        for z, lv in levels.items():
            if len(lv) >= 5:
                q = statistics.quantiles(lv, n=10)
                zl[z] = (int(q[0]), int(q[-1]) + 1)
        t["_zonelevels"] = zl

        # Objekt-Typ bestimmen (Kräuter / Erz / Fischschwarm)
        obj_loot: dict[int, list[tuple[int, float]]] = {}
        for item_id, v in t["odrop"].items():
            for oid, ch in _flat_pairs(v):
                obj_loot.setdefault(oid, []).append((item_id, ch))
        kinds = {}
        for oid, loot in obj_loot.items():
            name = (t["obj"].get(oid) or ["?"])[0] or "?"
            sk = t["oskill"].get(oid)
            if isinstance(sk, list) and sk and sk[0] in ("Herbalism", "Mining"):
                kinds[oid] = ("herbalism" if sk[0] == "Herbalism" else "mining", sk[1] if len(sk) > 1 else None)
                continue
            if any(w in name for w in FISHING_WORDS):
                kinds[oid] = ("fishing", None)
                continue
            for item_id, ch in loot:
                it = t["item"].get(item_id) or []
                if len(it) > 5 and it[4] == ITEM_CLASS_TRADE and ch >= 5000:
                    if it[5] == SUB_HERB:
                        kinds[oid] = ("herbalism", NODE_SKILL.get(name))
                        break
                    if it[5] == SUB_METAL and ("Vein" in name or "Deposit" in name):
                        kinds[oid] = ("mining", NODE_SKILL.get(name))
                        break
        t["_objkind"] = kinds

        # Kürschnertabelle bereinigen: Echte Kürschnerbeute ist immer Handwerkswaren/Leder (Leder, Bälge,
        # Schuppen; Klasse 7, Unterklasse 6). Die Tabelle enthält vereinzelt Fehleinträge wie Fleisch und Eier bei
        # Kondoren, Stoff oder Ausrüstung - die werden verworfen.
        def is_skin_product(item_id):
            it = t["item"].get(item_id)
            return isinstance(it, list) and len(it) > 5 and it[4] == 7 and it[5] == SKIN_SUBCLASS
        t["skin"] = {iid: v for iid, v in t["skin"].items() if is_skin_product(iid)}

        # Datenbasis pro NPC schätzen: kleinste beobachtete Chance ~ 1/Kills (bzw. Kills aus der Gold-Tabelle)
        min_ch: dict[int, float] = {}
        for table in ("drop", "skin"):
            for v in t[table].values():
                for nid, ch in _flat_pairs(v):
                    if ch and ch > 0 and (nid not in min_ch or ch < min_ch[nid]):
                        min_ch[nid] = ch
        # Die kleinsten Chancen stammen oft aus Emulator-Daten (0,01 %) und täuschen dann 10000 Kills vor.
        # Gibt es echte Forever-Aufzeichnungen (Kills in der Gold-Tabelle), zählen deshalb diese.
        kills = {nid: int(round(10000 / ch)) for nid, ch in min_ch.items()}
        for nid, g in t["gold"].items():
            if isinstance(g, list) and len(g) > 3 and isinstance(g[3], (int, float)) and g[3] > 0:
                kills[nid] = int(g[3])
        t["_kills"] = kills

        # Area-ID (AreaTable) -> uiMap der Zone, für Angeldaten und Wowhead-Zonenseiten
        area_ui = {}
        for e in t["umaa"].values():
            if isinstance(e, list) and len(e) > 2 and isinstance(e[2], int) and e[2] > 0:
                um = t["umap"].get(e[0])
                if um and len(um) > 2 and um[2] == 3:
                    area_ui.setdefault(e[2], e[0])
        t["_areaui"] = area_ui

    # ------------------------------------------------------------ Schnittstelle
    def is_cached(self, kind, obj_id) -> bool:
        return True

    def url(self, kind: str, obj_id: int) -> str:
        return f"https://www.wowhead.com/forever/{kind}={obj_id}"

    def item_name(self, item_id: int) -> str:
        it = self.t["item"].get(item_id)
        return it[0] if it else f"Item {item_id}"

    # ------------------------------------------------------------ Angeln im offenen Wasser
    def _fishing_index(self):
        if hasattr(self, "_fish_by_item"):
            return self._fish_by_item
        t = self.t
        zones: dict[int, dict] = {}  # uiMap -> {"skill", "items": {item: chance}, "src"}
        data_file = Path(__file__).parent / "data" / "fishing_classic.json"
        if data_file.is_file():
            for area, e in json.loads(data_file.read_text(encoding="utf-8"))["zones"].items():
                area = int(area)
                ui = t["_areaui"].get(area)
                a = t["area"].get(area)
                if ui is None and isinstance(a, list) and len(a) > 2 and a[2]:
                    ui = t["_areaui"].get(a[2])  # Subzone -> Zone
                if ui is None or ui in zones and area not in t["_areaui"]:
                    continue
                zones[ui] = {"skill": e.get("skill"), "items": {i: c for i, c in e["items"]}, "src": "Classic"}
        # Aufzeichnungen aus Forever (ForeverDB fish[uiMap] = {{item, chance*10000}, ...}) haben Vorrang
        for ui, rows in t["fish"].items():
            if isinstance(rows, list) and rows and isinstance(rows[0], list):
                old = zones.get(ui, {})
                zones[ui] = {"skill": old.get("skill"), "items": {r[0]: r[1] / 10000 for r in rows if len(r) > 1},
                             "src": "Forever"}
        for ui, e in getattr(self, "_wh_fish", {}).items():
            old = zones.get(ui, {})
            zones[ui] = {"skill": old.get("skill"), "items": e, "src": "Wowhead"}
        by_item: dict[int, list] = {}
        for ui, e in zones.items():
            for item, ch in e["items"].items():
                by_item.setdefault(item, []).append((ui, ch, e["skill"], e["src"]))
        self._fish_by_item = by_item
        self.fishing_zones = len(zones)
        return by_item

    # ------------------------------------------------------------ gespeicherte Wowhead-Seiten
    def load_wowhead_pages(self, folder: str | Path) -> dict:
        """Liest im Browser gespeicherte Wowhead-Seiten (NPC, Item, Zone) als genauere Quelle ein."""
        from .wowhead import extract_listviews, parse_item_page

        self._wh_npc: dict[int, dict] = {}  # npc -> {method: {item: chance}, "kills": n}
        self._wh_pair: dict[tuple, float] = {}  # (item, npc, method) -> chance
        self._wh_fish: dict[int, dict] = {}
        stats = {"npc": 0, "item": 0, "zone": 0, "unbekannt": 0}
        npc_lv = {"drops": "drop", "skinning": "skinning", "pickpocketing": "pickpocket"}
        for f in sorted(Path(folder).expanduser().glob("**/*.htm*")):
            page = f.read_text(encoding="utf-8", errors="replace")
            m = re.search(r'<link rel="canonical" href="[^"]*?/(npc|item|zone)=(\d+)', page) or \
                re.search(r'property="og:url" content="[^"]*?/(npc|item|zone)=(\d+)', page)
            if not m:
                stats["unbekannt"] += 1
                continue
            kind, oid = m.group(1), int(m.group(2))
            lvs = extract_listviews(page)
            if kind == "npc":
                entry = {}
                for lv, data in lvs:
                    if lv not in npc_lv:
                        continue
                    rates = {}
                    for e in data:
                        if isinstance(e, dict) and isinstance(e.get("id"), int):
                            c, o = e.get("count"), e.get("outof")
                            if isinstance(c, (int, float)) and isinstance(o, (int, float)) and c > 0 and o > 0:
                                rates[e["id"]] = c / o
                                entry["kills"] = max(entry.get("kills", 0), int(o))
                    if rates:
                        entry[npc_lv[lv]] = rates
                if entry:
                    self._wh_npc[oid] = entry
                    stats["npc"] += 1
            elif kind == "item":
                info = parse_item_page(page, oid)
                for src in info["sources"]:
                    if src["kind"] == "npc":
                        self._wh_pair[(oid, src["id"], src["method"])] = src["chance"]
                stats["item"] += 1
            elif kind == "zone":
                for lv, data in lvs:
                    if lv != "fishing":
                        continue
                    ui = self.t["_areaui"].get(oid)
                    rates = {e["id"]: e["count"] / e["outof"] for e in data if isinstance(e, dict)
                             and isinstance(e.get("count"), (int, float)) and e.get("outof") and e["count"] > 0}
                    if ui and rates:
                        self._wh_fish[ui] = rates
                        stats["zone"] += 1
        self.__dict__.pop("_fish_by_item", None)
        return stats

    def _is_boss(self, nid) -> bool:
        n = self.t["npc"].get(nid) or []
        return len(n) > 4 and n[4] == 3

    def _npc_source(self, nid, method, chance, kills=None, rate_src="ForeverDB"):
        t = self.t
        n = t["npc"].get(nid)
        if not n:
            return None
        n = list(n) + [None] * (5 - len(n))
        return {
            "kind": "npc", "method": method, "id": nid, "name": n[0] or f"NPC {nid}",
            "chance": chance, "zones": t["_npczones"].get(nid, []),
            "minlevel": n[2], "maxlevel": n[3], "classification": n[4] or 0,
            "spawns": t["_spawns"].get(f"c{nid}", 0), "friendly": nid in t["nfac"],
            "dungeon": nid in t["_dungeon"],
            "kills": kills if kills is not None else t["_kills"].get(nid), "rate_src": rate_src,
        }

    def item_class(self, item_id: int):
        it = self.t["item"].get(item_id) or []
        return it[4] if len(it) > 4 else None

    def _world_drop_cap(self, item_id: int, pairs) -> float | None:
        """Obergrenze (0-1) für Ausrüstung/Rezepte, die als Weltdrop von vielen NPCs fallen.

        Solche Items droppen überall mit ähnlich kleiner Chance (z.B. 0,02 %). Einzelne NPCs mit 35 % oder 100 %
        stammen aus Mini-Stichproben (1-2 Kills) oder Datenfehlern und werden auf den typischen Wert begrenzt.
        """
        if self.item_class(item_id) not in WORLD_DROP_CLASSES:
            return None
        chances = sorted(ch for _nid, ch in pairs if ch and ch > 0)
        if len(chances) < WORLD_DROP_MIN_SOURCES:
            return None
        median = chances[len(chances) // 2]
        p75 = chances[(len(chances) * 3) // 4]
        return max(5 * median, p75, 1) / 10000

    def item(self, item_id: int) -> dict | None:
        t = self.t
        sources = []
        wh_npc = getattr(self, "_wh_npc", {})
        wh_pair = getattr(self, "_wh_pair", {})
        for table, method in (("drop", "drop"), ("skin", "skinning")):
            pairs = list(_flat_pairs(t[table].get(item_id)))
            cap = self._world_drop_cap(item_id, pairs) if method == "drop" else None
            for nid, ch in pairs:
                if not ch or ch <= 0:
                    continue
                if method in wh_npc.get(nid, {}):
                    continue  # vollständige Wowhead-Loottabelle für diesen NPC vorhanden
                pair = wh_pair.get((item_id, nid, method))
                chance = ch / 10000
                if cap is not None and chance > cap and not self._is_boss(nid):
                    chance = cap
                src = self._npc_source(nid, method, pair if pair is not None else chance,
                                       rate_src="Wowhead" if pair is not None else "ForeverDB")
                if src:
                    sources.append(src)
        for nid, entry in wh_npc.items():
            for method in ("drop", "skinning", "pickpocket"):
                ch = entry.get(method, {}).get(item_id)
                if ch:
                    src = self._npc_source(nid, method, ch, entry.get("kills"), "Wowhead")
                    if src:
                        sources.append(src)
        for ui, ch, skill, src_name in self._fishing_index().get(item_id, []):
            um = t["umap"].get(ui)
            sources.append({
                "kind": "zone", "method": "fishing", "id": ui,
                "name": f"Offenes Wasser: {um[0] if um else ui}", "chance": ch, "zones": [ui],
                "skill": None if skill is None else max(1, skill + 95), "rate_src": src_name,
            })
        for oid, ch in _flat_pairs(t["odrop"].get(item_id)):
            kind = t["_objkind"].get(oid)
            if not kind or not ch or ch <= 0:
                continue
            o = t["obj"].get(oid) or [f"Objekt {oid}"]
            sources.append({
                "kind": "object", "method": kind[0], "id": oid, "name": o[0], "chance": ch / 10000,
                "zones": t["_objzones"].get(oid, []), "skill": kind[1],
            })
        return {"id": item_id, "name": self.item_name(item_id), "sources": sources}

    def zone(self, zone_id: int) -> dict:
        if zone_id < 0:
            name = INSTANCE_NAMES.get(-zone_id, f"Instanz {-zone_id}")
            return {"id": zone_id, "name": f"{name} (Instanz)", "minlevel": None, "maxlevel": None}
        um = self.t["umap"].get(zone_id)
        lo, hi = self.t["_zonelevels"].get(zone_id, (None, None))
        return {"id": zone_id, "name": um[0] if um else f"Zone {zone_id}", "minlevel": lo, "maxlevel": hi}

    def gold_mobs(self):
        """[(npc-Quelle wie bei item(), Ø Kupfer pro Kill, Kills)]"""
        out = []
        for nid, g in self.t["gold"].items():
            if not isinstance(g, list) or not g or not g[0]:
                continue
            n = self.t["npc"].get(nid)
            if not n:
                continue
            n = list(n) + [None] * (5 - len(n))
            src = {"kind": "npc", "method": "gold", "id": nid, "name": n[0], "chance": 1.0,
                   "zones": self.t["_npczones"].get(nid, []), "minlevel": n[2], "maxlevel": n[3],
                   "classification": n[4] or 0, "spawns": self.t["_spawns"].get(f"c{nid}", 0),
                   "friendly": nid in self.t["nfac"], "dungeon": nid in self.t["_dungeon"]}
            out.append((src, float(g[0]), g[3] if len(g) > 3 else None))
        return out

    # ------------------------------------------------------------ Karte
    def _ui_bounds(self, ui: int):
        """(mapId, minX, minY, maxX, maxY) der Zonenkarte."""
        cache = self.__dict__.setdefault("_bounds", {})
        if ui not in cache:
            cache[ui] = None
            for e in self.t["umaa"].values():
                if isinstance(e, list) and len(e) >= 13 and e[0] == ui:
                    cache[ui] = (e[1], min(e[7], e[10]), min(e[8], e[11]), max(e[7], e[10]), max(e[8], e[11]))
                    break
        return cache[ui]

    def map_points(self, kind: str, ids, ui: int) -> list[tuple[float, float]]:
        """Spawnpunkte von NPCs (kind 'c') oder Objekten ('o') auf der Karte ui, als 0-100 (wie /way)."""
        pts = []
        b = self._ui_bounds(ui)
        for oid in ids:
            key = f"{kind}{oid}"
            spm = self.t["spm"].get(key)
            if isinstance(spm, dict) and isinstance(spm.get(ui), list):
                v = spm[ui]
                pts += [(v[i] / 10, v[i + 1] / 10) for i in range(0, len(v) - 1, 2)]
            if not b:
                continue
            map_id, x0, y0, x1, y1 = b
            for group in self.t["spw"].get(key) or []:
                if not isinstance(group, list) or len(group) < 3 or group[0] != map_id:
                    continue
                for i in range(1, len(group) - 1, 2):
                    wx, wy = group[i], group[i + 1]
                    if x0 <= wx <= x1 and y0 <= wy <= y1:
                        pts.append(((y1 - wy) / (y1 - y0) * 100, (x1 - wx) / (x1 - x0) * 100))
        return pts

    def zone_outline(self, ui: int) -> list[list[tuple[float, float]]]:
        """Zonengrenze(n) auf der eigenen Karte, 0-100."""
        loops = []
        for z in self.t["zbord"].values():
            if isinstance(z, dict) and z.get("ui") == ui and isinstance(z.get("m"), list):
                for l in z["m"]:
                    if isinstance(l, list) and len(l) >= 6:
                        loops.append([(l[i] / 10, l[i + 1] / 10) for i in range(0, len(l) - 1, 2)])
        return loops

    def zone_name(self, ui: int) -> str:
        return self.zone(ui)["name"]

    def stats(self) -> dict:
        return {k: len(self.t[k]) for k in ("npc", "item", "drop", "odrop", "skin", "gold")} | {
            "nodes": len(self.t["_objkind"]), "fishzones": (self._fishing_index() and self.fishing_zones)}
