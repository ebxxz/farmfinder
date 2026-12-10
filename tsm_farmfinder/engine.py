"""Gemeinsamer Ablauf für Kommandozeile und GUI: Preise laden, Datenquelle öffnen, analysieren."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .analyzer import METHOD_LABEL, Result, Settings, analyze, build_zones, parse_professions, zone_name_cache
from .download import download_foreverdb, downloaded_db
from .i18n import tr
from .foreverdb import ForeverDB, find_foreverdb
from .tsm import TSMData, find_appdata, load_appdata
from .wowhead import Wowhead


class EngineError(Exception):
    pass


@dataclass
class Config:
    level: int | None = None
    below: int = 5
    above: int = 2
    range_lo: int | None = None
    range_hi: int | None = None
    # TSM
    wow_path: str | None = None
    appdata: str | None = None
    realm: str | None = None
    price_source: str = "auto"
    min_price_gold: float = 0.0
    min_sold: float = 0.2
    # Berufe
    professions: str | set | None = None
    skinning_skill: int | None = None
    herb_skill: int | None = None
    mining_skill: int | None = None
    fishing_skill: int | None = None
    # Mobs
    min_chance_pct: float = 0.1
    include_elites: bool = True
    include_rares: bool = False
    include_bosses: bool = False
    include_dungeons: bool = False
    include_gold: bool = True
    min_spawns: int = 3
    raw_rates: bool = False
    # Schätzung
    kills_per_hour: int = 120
    nodes_per_hour: int = 40
    casts_per_hour: int = 80
    # Datenquelle
    source: str = "auto"  # auto | foreverdb | wowhead
    foreverdb: str | None = None  # eigener Ordner ("verlinkt")
    auto_download: bool = True  # ForeverDB herunterladen, wenn keine gefunden wird
    wowhead_pages: str | None = None
    flavor: str | None = None
    locale: str = "en"
    delay: float = 1.5
    cache_dir: str | None = None
    cache_days: float = 30
    offline: bool = False
    max_items: int = 300


@dataclass
class PriceData:
    appdata: Path
    flavor: str
    tsm: TSMData
    notes: list[str] = field(default_factory=list)

    @property
    def newest(self) -> datetime | None:
        ts = max((b.download_time or 0) for b in self.tsm.blocks)
        return datetime.fromtimestamp(ts) if ts else None


@dataclass
class RunResult:
    result: Result
    settings: Settings
    names: dict
    source: object
    source_label: str
    items: int
    log: list[str]


def level_range(cfg: Config, flavor: str) -> tuple[int, int]:
    if cfg.range_lo is not None and cfg.range_hi is not None:
        lo, hi = cfg.range_lo, cfg.range_hi
    elif cfg.level:
        lo, hi = max(1, cfg.level - cfg.below), cfg.level + cfg.above
    else:
        raise EngineError(tr("Bitte ein Level oder einen Levelbereich angeben."))
    if lo > hi:
        lo, hi = hi, lo
    if flavor == "forever":
        hi = min(hi, 63)  # Maxlevel 60, Elites/Bosse bis 63
    return lo, hi


def load_prices(cfg: Config, log=print) -> PriceData:
    flavor = cfg.flavor
    notes = []
    if cfg.appdata:
        appdata = Path(cfg.appdata).expanduser()
    else:
        found = find_appdata(cfg.wow_path)
        if not found:
            raise EngineError(tr("TSM-Daten (TradeSkillMaster_AppHelper/AppData.lua) nicht gefunden. "
                                 "Bitte den WoW-Ordner oder die AppData.lua angeben."))
        wanted = flavor or "forever"
        matching = [f for f in found if f[1] == wanted]
        if not matching and not flavor:
            notes.append(tr("Kein _forever_-Ordner mit TSM-Daten gefunden, nehme eine andere Installation."))
        found = matching or found
        if len(found) > 1:
            notes.append(tr("Mehrere WoW-Versionen gefunden, nehme {path}", path=found[0][0]))
        appdata, detected = found[0]
        flavor = flavor or detected
    try:
        tsm = load_appdata(appdata)
    except (OSError, ValueError) as e:
        raise EngineError(tr("Fehler beim Lesen der TSM-Daten: {err}", err=e)) from e
    for n in notes:
        log(tr("Hinweis: ") + n)
    return PriceData(Path(appdata), flavor or "forever", tsm, notes)


def locate_foreverdb(cfg: Config, appdata: Path | None) -> Path | None:
    """Eigener Ordner > Addon im WoW-Ordner > heruntergeladene Kopie."""
    if cfg.foreverdb:
        p = Path(cfg.foreverdb).expanduser()
        if p.name != "ForeverDB" and (p / "ForeverDB" / "ForeverDB.toc").is_file():
            p = p / "ForeverDB"  # Nutzer hat den übergeordneten Ordner gewählt
        return p
    dirs = [appdata.resolve().parent.parent] if appdata else []
    return find_foreverdb(dirs) or downloaded_db()  # ungültige Pakete im AddOns-Ordner werden übersprungen


def open_source(cfg: Config, prices: PriceData, log=print, download_progress=None):
    """Gibt (Quelle, Beschriftung) zurück: ForeverDB, falls möglich, sonst Wowhead."""
    if cfg.source in ("auto", "foreverdb"):
        folder = locate_foreverdb(cfg, prices.appdata)
        if folder is None and cfg.auto_download and not cfg.offline:
            log(tr("ForeverDB nicht gefunden – lade sie von GitHub herunter …"))
            folder = download_foreverdb(progress=download_progress)
            log(tr("ForeverDB gespeichert in {path}", path=folder.parent))
        if folder is not None:
            try:
                db = ForeverDB(folder, cache_dir=cfg.cache_dir, verbose=False)
            except (OSError, ValueError) as e:
                raise EngineError(tr("ForeverDB konnte nicht gelesen werden: {err}", err=e)) from e
            if db.stats()["npc"] == 0:
                files = ", ".join(f.name for f in db.files) or tr("keine")
                raise EngineError(tr(
                    "ForeverDB in {path} enthält keine lesbaren Daten (Dateien: {files}). Das Paket hat "
                    "offenbar ein anderes Format als die Original-ForeverDB. Lösung: ForeverDB herunterladen "
                    "lassen (GUI: Knopf 'Herunterladen', Kommandozeile: --update-db).", path=db.folder, files=files))
            if cfg.wowhead_pages:
                ws = db.load_wowhead_pages(cfg.wowhead_pages)
                log(tr("Wowhead-Seiten: {npc} NPCs, {item} Items, {zone} Zonen", **ws)
                    + (tr(" ({n} Dateien nicht erkannt)", n=ws["unbekannt"]) if ws["unbekannt"] else ""))
            st = db.stats()
            label = f"ForeverDB {db.build or ''}".strip()
            log(tr("Datenquelle: ") + label + (" + ForeverDB_Full" if db.full_folder else "")
                + tr("  ({npc} NPCs, {drop} Drop-Items, {skin} Kürschner-Items, {nodes} Sammel-/Angelobjekte, "
                     "{fishzones} Angelzonen)", **st))
            return db, label
        if cfg.source == "foreverdb":
            raise EngineError(tr("ForeverDB nicht gefunden. Ordner angeben oder herunterladen lassen."))
    wh = Wowhead(flavor=prices.flavor, locale=cfg.locale, cache_dir=cfg.cache_dir,
                 cache_days=cfg.cache_days, delay=cfg.delay, offline=cfg.offline)
    log(tr("Datenquelle: Wowhead ({flavor}). Tipp: Mit ForeverDB geht es lokal und ohne Sperren.", flavor=prices.flavor))
    return wh, "Wowhead"


def make_settings(cfg: Config, lo: int, hi: int, local: bool) -> Settings:
    profs = cfg.professions if isinstance(cfg.professions, set) else parse_professions(cfg.professions)
    return Settings(
        min_level=lo, max_level=hi,
        price_source=cfg.price_source,
        min_price=int(cfg.min_price_gold * 10000),
        min_sold_per_day=cfg.min_sold,
        max_items=10**9 if local else cfg.max_items,
        min_chance=cfg.min_chance_pct / 100,
        include_elites=cfg.include_elites,
        include_rares=cfg.include_rares,
        include_bosses=cfg.include_bosses,
        kills_per_hour=cfg.kills_per_hour,
        nodes_per_hour=cfg.nodes_per_hour,
        casts_per_hour=cfg.casts_per_hour,
        professions=profs,
        skinning_skill=cfg.skinning_skill,
        herb_skill=cfg.herb_skill,
        mining_skill=cfg.mining_skill,
        fishing_skill=cfg.fishing_skill,
        raw_rates=cfg.raw_rates,
        min_spawns=cfg.min_spawns,
        include_gold=cfg.include_gold,
        include_dungeons=cfg.include_dungeons,
    )


def run(cfg: Config, log=print, progress=None, download_progress=None, prices: PriceData | None = None,
        source=None) -> RunResult:
    """Kompletter Lauf. prices/source können aus einem früheren Lauf wiederverwendet werden."""
    lines: list[str] = []

    def say(msg):
        lines.append(msg)
        log(msg)

    prices = prices or load_prices(cfg, say)
    lo, hi = level_range(cfg, prices.flavor)
    try:
        items = prices.tsm.merged(cfg.realm)
    except ValueError as e:
        raise EngineError(str(e)) from e
    try:
        parse_professions(cfg.professions) if not isinstance(cfg.professions, set) else None
    except ValueError as e:
        raise EngineError(str(e)) from e

    say(tr("TSM-Daten: {path}", path=prices.appdata))
    say(tr("  {n} Items mit Preisen", n=len(items))
        + (tr(", Stand {when}", when=f"{prices.newest:%d.%m.%Y %H:%M}") if prices.newest else ""))
    if source is None:
        source, label = open_source(cfg, prices, say, download_progress)
    else:
        label = f"ForeverDB {getattr(source, 'build', '') or ''}".strip() if getattr(source, "local", False) \
            else "Wowhead"
    local = getattr(source, "local", False)
    s = make_settings(cfg, lo, hi, local)
    say(tr("Levelbereich: {lo}-{hi}  ·  Berufe: ", lo=lo, hi=hi)
        + (", ".join(tr(METHOD_LABEL[m]) for m in sorted(s.professions)) or tr("keine")))

    res = analyze(items, source, s, progress)
    build_zones(res, source, s)
    n = 200 if local else 30  # bei Wowhead kostet jede Zone eine Anfrage
    zone_ids = {z for sp in res.mobs[:n] + res.gathering[:n] for z in sp.zones[:4]}
    names = {z.zone_id: z.name for z in res.zones}
    names.update(zone_name_cache(source, zone_ids - set(names)))
    return RunResult(res, s, names, source, label, len(items), lines)
