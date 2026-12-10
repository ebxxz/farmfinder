"""Bewertet Farmspots: erwarteter AH-Wert pro Kill/Knoten/Wurf = Σ Preis × Chance."""
from __future__ import annotations

from dataclasses import dataclass, field

from .wowhead import Wowhead, WowheadBlocked, WowheadError

# Preisquellen in Prioritätsreihenfolge für "auto"
PRICE_SOURCES = {
    "market": "marketValueRecent",  # Realm-Marktwert (DBRecent)
    "sale": "regionSale",  # Ø tatsächlicher Verkaufspreis in der Region
    "region": "regionMarketValue",
    "historical": "regionHistorical",
    "minbuyout": "minBuyout",
}
AUTO_ORDER = ["market", "sale", "region", "minbuyout"]

CLASSIFICATION = {0: "", 1: "Elite", 2: "Rar-Elite", 3: "Boss", 4: "Rar"}

METHOD_LABEL = {
    "drop": "Loot",
    "skinning": "Kürschnern",
    "pickpocket": "Taschendiebstahl",
    "herbalism": "Kräuterkunde",
    "mining": "Bergbau",
    "fishing": "Angeln",
    "gold": "Gold",
}
PROFESSIONS = ["skinning", "herbalism", "mining", "fishing", "pickpocket"]
# Eingaben für --prof (deutsch und englisch)
PROF_ALIASES = {
    "skinning": "skinning", "kürschnern": "skinning", "kuerschnern": "skinning", "skin": "skinning",
    "herbalism": "herbalism", "kräuterkunde": "herbalism", "kraeuterkunde": "herbalism", "herb": "herbalism",
    "kräuter": "herbalism",
    "mining": "mining", "bergbau": "mining", "mine": "mining",
    "fishing": "fishing", "angeln": "fishing", "fish": "fishing",
    "pickpocket": "pickpocket", "taschendiebstahl": "pickpocket", "rogue": "pickpocket", "schurke": "pickpocket",
}


def parse_professions(text: str | None) -> set[str]:
    """'skinning,angeln' -> {'skinning','fishing'}; None/'all' -> alle außer Taschendiebstahl."""
    if not text or text.lower() in ("all", "alle"):
        return {"skinning", "herbalism", "mining", "fishing"}
    if text.lower() in ("none", "keine"):
        return set()
    out = set()
    for part in text.replace(";", ",").split(","):
        key = part.strip().lower()
        if not key:
            continue
        if key not in PROF_ALIASES:
            raise ValueError(f"Unbekannter Beruf '{part}'. Möglich: skinning, herbalism, mining, fishing, pickpocket")
        out.add(PROF_ALIASES[key])
    return out


def max_skinnable_level(skill: int) -> int:
    """Classic-Formel: bis Mob-Level 10 reicht Skill 1, bis 20 braucht man (Level-10)*10, danach Level*5."""
    if skill >= 100:
        return skill // 5
    return 10 + skill // 10


@dataclass
class Settings:
    min_level: int
    max_level: int
    price_source: str = "auto"
    min_price: int = 0  # Kupfer
    min_sold_per_day: float = 0.2
    max_items: int = 300
    min_chance: float = 0.001
    include_elites: bool = True
    include_rares: bool = False
    include_bosses: bool = False
    kills_per_hour: int = 120
    nodes_per_hour: int = 40
    casts_per_hour: int = 80
    professions: set = field(default_factory=lambda: parse_professions(None))
    skinning_skill: int | None = None
    herb_skill: int | None = None
    mining_skill: int | None = None
    fishing_skill: int | None = None
    raw_rates: bool = False  # True = Dropchancen ungedämpft übernehmen
    min_spawns: int = 3
    include_dungeons: bool = False
    include_gold: bool = True

    def per_hour(self, method: str) -> int:
        if method == "fishing":
            return self.casts_per_hour
        if method in ("herbalism", "mining"):
            return self.nodes_per_hour
        return self.kills_per_hour


@dataclass
class Loot:
    item_id: int
    name: str
    price: float
    chance: float
    sold_per_day: float | None
    method: str = "drop"

    @property
    def ev(self) -> float:
        return self.price * self.chance


@dataclass
class Spot:
    kind: str  # npc | object | zone
    method: str  # Hauptmethode (für Objekte/Zonen); NPCs können mehrere haben
    id: int
    name: str
    zones: list[int]
    minlevel: int | None = None
    maxlevel: int | None = None
    classification: int = 0
    loot: list[Loot] = field(default_factory=list)
    skill: int | None = None
    kills: int | None = None  # Datenbasis (Kills) der Dropchancen
    extra_ids: list = field(default_factory=list)  # weitere Objekt-IDs gleichen Namens (für die Karte)
    rate_src: str | None = None

    @property
    def ev(self) -> float:
        return sum(l.ev for l in self.loot)

    def ev_for(self, method: str) -> float:
        return sum(l.ev for l in self.loot if l.method == method)

    @property
    def methods(self) -> list[str]:
        return sorted({l.method for l in self.loot}, key=list(METHOD_LABEL).index)


@dataclass
class ZoneSummary:
    zone_id: int
    name: str
    minlevel: int | None
    maxlevel: int | None
    mobs: list[Spot]
    gathering: list[Spot]

    @property
    def mob_score(self) -> float:
        """Ø Wert pro Kill der 3 besten Mobs der Zone."""
        best = sorted((m.ev for m in self.mobs), reverse=True)[:3]
        return sum(best) / len(best) if best else 0.0


@dataclass
class Result:
    mobs: list[Spot]
    gathering: list[Spot]  # Kräuter-/Erzknoten und Angelgebiete
    zones: list[ZoneSummary]
    items_checked: int
    items_without_source: int
    errors: list[str]
    blocked: bool = False

    def by_method(self, method: str) -> list[Spot]:
        if method in ("skinning", "pickpocket"):
            spots = [m for m in self.mobs if m.ev_for(method) > 0]
        else:
            spots = [g for g in self.gathering if g.method == method]
        return sorted(spots, key=lambda sp: sp.ev_for(method), reverse=True)


def price_of(values: dict, source: str) -> tuple[float | None, str | None]:
    order = AUTO_ORDER if source == "auto" else [source]
    for key in order:
        v = values.get(PRICE_SOURCES[key])
        if v:
            return float(v), key
    return None, None


def select_candidates(items: dict[int, dict], s: Settings) -> list[tuple[int, float, float | None]]:
    """Wählt die interessantesten Items (Preis × Absatz) für die Wowhead-Abfrage."""
    cands = []
    for item_id, values in items.items():
        price, _ = price_of(values, s.price_source)
        if price is None or price < s.min_price:
            continue
        spd = values.get("regionSoldPerDay")
        if spd is not None and spd < s.min_sold_per_day:
            continue
        weight = price * (min(spd, 20) if spd is not None else 1.0)
        cands.append((item_id, price, spd, weight))
    cands.sort(key=lambda c: c[3], reverse=True)
    return [(i, p, spd) for i, p, spd, _ in cands[: s.max_items]]


def level_ok(src: dict, s: Settings) -> bool:
    lo, hi = src.get("minlevel"), src.get("maxlevel")
    if lo is None and hi is None:
        return False
    lo = lo if lo is not None else hi
    hi = hi if hi is not None else lo
    if hi > 1000:  # Wowhead nutzt teils 9999 für skalierende NPCs
        hi = lo
    return lo <= s.max_level and hi >= s.min_level


def npc_allowed(src: dict, s: Settings) -> bool:
    if src.get("friendly"):
        return False
    if src.get("dungeon") and not s.include_dungeons:
        return False
    if "spawns" in src and src["spawns"] < s.min_spawns:
        return False
    c = src.get("classification") or 0
    if c == 3:
        return s.include_bosses
    if c in (2, 4):
        return s.include_rares
    if c == 1:
        return s.include_elites
    return True


def method_allowed(src: dict, s: Settings) -> bool:
    m = src["method"]
    if m == "drop":
        return True
    if m not in s.professions:
        return False
    if m == "skinning" and s.skinning_skill is not None:
        lo = src.get("minlevel") or 0
        return lo <= max_skinnable_level(s.skinning_skill)
    need = src.get("skill")
    if need is not None:
        if m == "herbalism" and s.herb_skill is not None and need > s.herb_skill:
            return False
        if m == "mining" and s.mining_skill is not None and need > s.mining_skill:
            return False
        if m == "fishing" and s.fishing_skill is not None and need > s.fishing_skill:
            return False
    return True


def fitting_zones(zones: list[int], wh, s: Settings) -> list[int]:
    """Zonen, deren Levelbereich (±5) zu deinem passt; unbekannte Zonen bleiben drin."""
    out = []
    for z in zones:
        try:
            info = wh.zone(z)
        except WowheadError:
            out.append(z)
            continue
        lo, hi = info.get("minlevel"), info.get("maxlevel")
        if lo is None or hi is None or (lo <= s.max_level + 5 and hi >= s.min_level - 5):
            out.append(z)
    return out


# Ausrüstung, Rezepte & Co. sind fast immer seltene Weltdrops (typisch 0,01-0,1 %). Bei wenigen Kills wird ein
# einzelner Zufallsfund sonst auf mehrere Prozent hochgerechnet (z.B. 2 von 39 Kills = 5 %).
RARE_CLASSES = {2, 4, 9}  # Waffe, Rüstung, Rezept
RARE_PRIOR, RARE_WEIGHT = 0.0005, 1000
COMMON_WEIGHT = 5


def adjusted_chance(chance: float, kills: int | None, item_class, s: Settings) -> float:
    """Bayes-Dämpfung: (Funde + Gewicht×Erwartung) / (Kills + Gewicht)."""
    if s.raw_rates or not kills or kills <= 0 or chance > 1:
        return chance
    count = chance * kills
    if item_class in RARE_CLASSES:
        return (count + RARE_WEIGHT * RARE_PRIOR) / (kills + RARE_WEIGHT)
    return count / (kills + COMMON_WEIGHT)


def analyze(items: dict[int, dict], wh: Wowhead, s: Settings, progress=None) -> Result:
    cands = select_candidates(items, s)
    mobs: dict[int, Spot] = {}
    gather: dict[tuple, Spot] = {}
    errors: list[str] = []
    no_source = 0
    checked = 0
    blocked = False

    for n, (item_id, price, spd) in enumerate(cands, 1):
        if progress:
            progress(n, len(cands), item_id)
        try:
            info = wh.item(item_id)
        except WowheadBlocked as e:
            # Keine weiteren Online-Abfragen; was im Cache liegt, wird noch ausgewertet.
            if not blocked:
                errors.append(str(e))
                blocked = True
                wh.offline = True
            info = wh.item(item_id)
        except WowheadError as e:
            errors.append(f"Item {item_id}: {e}")
            if len(errors) >= 5:
                errors.append("Zu viele Fehler – Abbruch der Wowhead-Abfragen.")
                break
            continue
        if info is None and blocked:
            continue
        checked += 1
        if not info or not info.get("sources"):
            no_source += 1
            continue
        for src in info["sources"]:
            if src["chance"] < s.min_chance or not method_allowed(src, s):
                continue
            chance = src["chance"]
            if src["kind"] == "npc" and src.get("kills"):
                iclass = wh.item_class(item_id) if hasattr(wh, "item_class") else None
                chance = adjusted_chance(chance, src["kills"], iclass, s)
                if chance < s.min_chance:
                    continue
            loot = Loot(item_id, info["name"], price, chance, spd, src["method"])
            if src["kind"] == "npc":
                if not npc_allowed(src, s) or not level_ok(src, s):
                    continue
                spot = mobs.get(src["id"])
                if spot is None:
                    spot = mobs[src["id"]] = Spot(
                        "npc", src["method"], src["id"], src["name"], src.get("zones", []),
                        src.get("minlevel"), src.get("maxlevel"), src.get("classification") or 0,
                    )
                if src.get("kills") and (spot.kills is None or src["rate_src"] == "Wowhead"):
                    spot.kills, spot.rate_src = src["kills"], src.get("rate_src")
                spot.loot.append(loot)
            else:
                key = (src["kind"], src["method"], src["id"])
                spot = gather.get(key)
                if spot is None:
                    zones = src.get("zones", [])
                    fz = fitting_zones(zones, wh, s) if getattr(wh, "local", False) else zones
                    if zones and not fz:
                        continue
                    spot = gather[key] = Spot(src["kind"], src["method"], src["id"], src["name"], fz or zones,
                                              skill=src.get("skill"), rate_src=src.get("rate_src"))
                spot.loot.append(loot)

    if s.include_gold and hasattr(wh, "gold_mobs"):
        for src, copper, kills in wh.gold_mobs():
            if not npc_allowed(src, s) or not level_ok(src, s):
                continue
            spot = mobs.get(src["id"])
            if spot is None:
                spot = mobs[src["id"]] = Spot(
                    "npc", "drop", src["id"], src["name"], src.get("zones", []),
                    src.get("minlevel"), src.get("maxlevel"), src.get("classification") or 0,
                )
            spot.loot.append(Loot(0, "Gold (Münzen)", copper, 1.0, None, "gold"))

    # Gleichnamige Objekte (z.B. mehrere "Iron Deposit"-IDs) zusammenfassen
    merged: dict[tuple, Spot] = {}
    for g in sorted(gather.values(), key=lambda g: (g.ev, len(g.zones)), reverse=True):
        key = (g.method, g.name)
        if key not in merged:
            merged[key] = g
        else:
            merged[key].extra_ids.append(g.id)
            for z in g.zones:
                if z not in merged[key].zones:
                    merged[key].zones.append(z)
    mob_list = sorted(mobs.values(), key=lambda m: m.ev, reverse=True)
    gather_list = sorted((g for g in merged.values() if g.zones), key=lambda g: g.ev, reverse=True)
    return Result(mob_list, gather_list, [], checked, no_source, errors, blocked)


def build_zones(result: Result, wh: Wowhead, s: Settings, top_zones: int = 15) -> None:
    """Gruppiert nach Zonen und lädt (nur für relevante Zonen) Name + Levelbereich."""
    by_zone: dict[int, tuple[list, list]] = {}
    for m in result.mobs:
        for z in m.zones:
            by_zone.setdefault(z, ([], []))[0].append(m)
    for g in result.gathering:
        for z in g.zones:
            by_zone.setdefault(z, ([], []))[1].append(g)

    def gather_per_hour(gath):
        return max((g.ev * s.per_hour(g.method) for g in gath), default=0)

    def mobs_per_hour(mobs):
        best = sorted((m.ev for m in mobs), reverse=True)[:3]
        return (sum(best) / len(best) if best else 0) * s.kills_per_hour

    def rough(z):
        mobs, gath = by_zone[z]
        return max(mobs_per_hour(mobs), gather_per_hour(gath))

    zones = []
    for zid in sorted(by_zone, key=rough, reverse=True)[: top_zones * 2]:
        try:
            info = wh.zone(zid)
        except WowheadError:
            info = {"name": f"Zone {zid}", "minlevel": None, "maxlevel": None}
        mobs, gath = by_zone[zid]
        # Sammelspots nur in Zonen, die zum Level passen (falls bekannt)
        lo, hi = info.get("minlevel"), info.get("maxlevel")
        if lo is not None and hi is not None and not (lo <= s.max_level + 5 and hi >= s.min_level - 5):
            gath = []
            if not mobs:
                continue
        zones.append(ZoneSummary(zid, info["name"], lo, hi, mobs, gath))
    zones.sort(key=lambda z: max(z.mob_score * s.kills_per_hour, gather_per_hour(z.gathering)), reverse=True)
    result.zones = zones[:top_zones]


def zone_name_cache(wh: Wowhead, zone_ids) -> dict[int, str]:
    names = {}
    for z in zone_ids:
        try:
            names[z] = wh.zone(z)["name"]
        except WowheadError:
            names[z] = f"Zone {z}"
    return names
