from __future__ import annotations

import argparse
import sys

from . import __version__
from .analyzer import PRICE_SOURCES
from .download import DownloadError, db_info, default_db_dir, download_foreverdb
from .engine import Config, EngineError, level_range, load_prices, open_source, run
from .i18n import set_language
from .report import print_console, write_csv, write_html
from .wowhead import FLAVOR_PREFIX, WowheadError


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="tsm-farmfinder",
        description="Findet lohnende Farmspots (Mobs, Kürschnern, Kräuter, Erz, Angeln) für deinen Levelbereich anhand lokaler TSM-Preise und der lokalen ForeverDB-Datenbank.",
    )
    p.add_argument("-l", "--level", type=int, help="Dein Charakterlevel")
    p.add_argument("--below", type=int, default=5, help="Mobs bis zu N Level unter dir berücksichtigen (Std: 5)")
    p.add_argument("--above", type=int, default=2, help="Mobs bis zu N Level über dir berücksichtigen (Std: 2)")
    p.add_argument("--range", metavar="VON-BIS", help="Levelbereich direkt angeben, z.B. 30-38")

    g = p.add_argument_group("TSM-Daten")
    g.add_argument("--wow-path", help="WoW-Installationsordner (wird sonst automatisch gesucht)")
    g.add_argument("--appdata", help="Direkter Pfad zu TradeSkillMaster_AppHelper/AppData.lua")
    g.add_argument("--realm", help="Realm aus den TSM-Daten (bei mehreren nötig)")
    g.add_argument("--list-realms", action="store_true", help="Realms in den TSM-Daten anzeigen und beenden")
    g.add_argument("--price-source", choices=["auto", *PRICE_SOURCES], default="auto",
                   help="Preisquelle: auto (Std), market, sale, region, historical, minbuyout")
    g.add_argument("--min-price", type=float, default=0.0,
                   help="Items unter X Gold ignorieren (Std: 0 = alle; mit Wowhead empfohlen: 0.1)")
    g.add_argument("--min-sold", type=float, default=0.2,
                   help="Mindestens X Verkäufe/Tag in der Region (Std: 0.2; nur wenn TSM-Regionsdaten vorhanden)")
    g.add_argument("--max-items", type=int, default=300,
                   help="Nur Wowhead: max. Anzahl Items, die nachgeschlagen werden (Std: 300)")

    g = p.add_argument_group("Berufe")
    g.add_argument("--prof", metavar="LISTE",
                   help="Deine Berufe, z.B. 'skinning,fishing' oder 'kürschnern,angeln'. Std: alle Sammelberufe. "
                        "'pickpocket' für Schurken, 'none' für keine")
    g.add_argument("--skinning-skill", type=int, help="Dein Kürschner-Skill (filtert zu hohe Mobs)")
    g.add_argument("--herb-skill", type=int, help="Dein Kräuterkunde-Skill (filtert zu hohe Kräuter)")
    g.add_argument("--mining-skill", type=int, help="Dein Bergbau-Skill (filtert zu hohe Vorkommen)")
    g.add_argument("--fishing-skill", type=int, help="Dein Angel-Skill (Zonen/Schwärme mit Entkommen-Risiko ausblenden)")
    g.add_argument("--casts-per-hour", type=int, default=80,
                   help="Würfe pro Stunde an Fischschwärmen inkl. Laufwege (Std: 80)")

    g = p.add_argument_group("Datenquelle")
    g.add_argument("--source", choices=["auto", "foreverdb", "wowhead"], default="auto",
                   help="auto (Std): ForeverDB, falls installiert, sonst Wowhead")
    g.add_argument("--wowhead-pages", metavar="ORDNER",
                   help="Im Browser gespeicherte Wowhead-Seiten (NPC/Item/Zone) als genauere Dropraten nutzen")
    g.add_argument("--raw-rates", action="store_true",
                   help="Dropchancen ungedämpft übernehmen (Std: seltene Funde bei wenigen Kills dämpfen)")
    g.add_argument("--foreverdb", help="Pfad zu einem ForeverDB-Ordner (Std: Addon neben TSM, sonst heruntergeladene Kopie)")
    g.add_argument("--update-db", action="store_true",
                   help="ForeverDB von GitHub herunterladen bzw. aktualisieren (nach ~/.tsm-farmfinder/foreverdb)")
    g.add_argument("--no-download", action="store_true",
                   help="ForeverDB nie automatisch herunterladen (sonst: wenn keine gefunden wird)")
    g.add_argument("--flavor", choices=list(FLAVOR_PREFIX),
                   help="Spielversion, Standard: forever (WoW: Forever). Weitere: " + ", ".join(FLAVOR_PREFIX))
    g.add_argument("--locale", default="en", help="Wowhead-Sprache, z.B. de (Std: en)")
    g.add_argument("--delay", type=float, default=1.5, help="Sekunden zwischen Wowhead-Anfragen (Std: 1.5)")
    g.add_argument("--cache-dir", help="Cache-Ordner (Std: ~/.tsm-farmfinder/cache)")
    g.add_argument("--cache-days", type=float, default=30, help="Cache-Gültigkeit in Tagen (Std: 30)")
    g.add_argument("--offline", action="store_true", help="Nur Cache verwenden, keine Internetzugriffe")

    g = p.add_argument_group("Filter & Ausgabe")
    g.add_argument("--min-chance", type=float, default=0.1, help="Drops unter X %% Chance ignorieren (Std: 0.1)")
    g.add_argument("--no-elites", action="store_true", help="Elite-Mobs ausschließen")
    g.add_argument("--rares", action="store_true", help="Seltene (Rare) Mobs einbeziehen")
    g.add_argument("--bosses", action="store_true", help="Dungeon-/Raidbosse einbeziehen")
    g.add_argument("--dungeons", action="store_true", help="Mobs in Dungeons einbeziehen (Std: nur Außenwelt)")
    g.add_argument("--min-spawns", type=int, default=3,
                   help="Nur ForeverDB: Mobs mit weniger Spawnpunkten ignorieren (Std: 3)")
    g.add_argument("--no-gold", action="store_true", help="Gold-Drops (Münzen) nicht mitrechnen")
    g.add_argument("--kills-per-hour", type=int, default=120, help="Für die Gold/h-Schätzung (Std: 120)")
    g.add_argument("--nodes-per-hour", type=int, default=40, help="Sammelknoten pro Stunde (Std: 40)")
    g.add_argument("--top", type=int, default=20, help="Anzahl Ergebnisse in der Konsole (Std: 20)")
    g.add_argument("--lang", choices=["de", "en"], default="de", help="Sprache der Ausgabe (Std: de)")
    g.add_argument("--csv", help="Ergebnisse zusätzlich als CSV speichern")
    g.add_argument("--html", help="Ergebnisse zusätzlich als HTML-Report speichern")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def config_from_args(args) -> Config:
    lo = hi = None
    if args.range:
        try:
            lo, hi = (int(x) for x in args.range.split("-"))
        except ValueError:
            raise EngineError("--range bitte als VON-BIS angeben, z.B. 30-38")
    return Config(
        level=args.level, below=args.below, above=args.above, range_lo=lo, range_hi=hi,
        wow_path=args.wow_path, appdata=args.appdata, realm=args.realm, price_source=args.price_source,
        min_price_gold=args.min_price, min_sold=args.min_sold, professions=args.prof,
        skinning_skill=args.skinning_skill, herb_skill=args.herb_skill, mining_skill=args.mining_skill,
        fishing_skill=args.fishing_skill, min_chance_pct=args.min_chance, include_elites=not args.no_elites,
        include_rares=args.rares, include_bosses=args.bosses, include_dungeons=args.dungeons,
        include_gold=not args.no_gold, min_spawns=args.min_spawns, raw_rates=args.raw_rates,
        kills_per_hour=args.kills_per_hour, nodes_per_hour=args.nodes_per_hour, casts_per_hour=args.casts_per_hour,
        source=args.source, foreverdb=args.foreverdb, auto_download=not args.no_download,
        wowhead_pages=args.wowhead_pages, flavor=args.flavor, locale=args.locale, delay=args.delay,
        cache_dir=args.cache_dir, cache_days=args.cache_days, offline=args.offline, max_items=args.max_items,
    )


def _download_progress(label, done, total):
    pct = f"{100 * done / total:5.1f} %" if total else f"{done / 1e6:.1f} MB"
    sys.stdout.write(f"\r  {label}: {pct}   ")
    sys.stdout.flush()


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    set_language(args.lang)
    try:
        cfg = config_from_args(args)
        if args.update_db:
            print(f"Lade ForeverDB herunter nach {default_db_dir()} …")
            folder = download_foreverdb(progress=_download_progress)
            print(f"\nFertig: {folder} (Version {db_info(folder)['version']})")
            if not (args.level or args.range):
                return 0
        if args.list_realms:
            prices = load_prices(cfg)
            print("Realms:  ", ", ".join(prices.tsm.realm_keys) or "-")
            print("Regionen:", ", ".join(prices.tsm.region_keys) or "-")
            return 0
        if not (args.level or args.range):
            raise EngineError("Bitte --level oder --range angeben.")

        state = {"wh": None}

        def progress(n, total, item_id):
            wh = state["wh"]
            if wh is None or getattr(wh, "local", False):
                return
            if not wh.is_cached("item", item_id) or n == total or n % 25 == 0:
                sys.stdout.write(f"\rWowhead: {n}/{total} Items  (Anfragen: {wh.requests_made})   ")
                sys.stdout.flush()

        prices = load_prices(cfg)
        lo, hi = level_range(cfg, prices.flavor)  # früh prüfen
        source, _ = open_source(cfg, prices, print, _download_progress)
        state["wh"] = source
        out = run(cfg, log=lambda m: None if m.startswith("Datenquelle") or m.startswith("Wowhead-Seiten")
                  else print(m), progress=progress, prices=prices, source=source)
    except (EngineError, DownloadError) as e:
        print(f"FEHLER: {e}", file=sys.stderr)
        return 2
    except WowheadError as e:
        print(f"\nWowhead-Fehler: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nAbgebrochen. Bereits geladene Daten bleiben im Cache.")
        return 130

    res, s, names = out.result, out.settings, out.names
    if not getattr(source, "local", False):
        print()
    print_console(res, s, names, args.top)
    if res.blocked:
        print("\nWowhead blockiert automatisierte Abfragen. Empfehlung: ForeverDB nutzen (--update-db).")
    if args.csv:
        write_csv(args.csv, res, s, names)
        print(f"CSV gespeichert: {args.csv}")
    if args.html:
        write_html(args.html, res, s, names, source.url, out.source_label)
        print(f"HTML-Report gespeichert: {args.html}")
    return 0
