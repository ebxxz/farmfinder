import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIX = ROOT / "tests" / "fixtures"

from tsm_farmfinder import analyzer, cli, foreverdb, tsm, wowhead  # noqa: E402
from tsm_farmfinder.util import fmt_gold  # noqa: E402


def fake_fetch(self, url):
    kind, obj = url.rsplit("/", 1)[1].split("=")
    f = FIX / f"{kind}_{obj}.html"
    self.requests_made += 1
    return f.read_text() if f.exists() else None


class TSMTests(unittest.TestCase):
    def test_parse_appdata(self):
        data = tsm.load_appdata(FIX / "AppData.lua")
        self.assertEqual(data.realm_keys, ["Classic-Everlook"])
        items = data.merged(None)
        self.assertEqual(items[4306]["marketValueRecent"], 10000)
        self.assertAlmostEqual(items[4306]["regionSoldPerDay"], 8.5)
        self.assertIn(4338, items)  # "i:4338"
        self.assertNotIn(1234, items)  # Bonus-ID-Variante ignoriert
        self.assertEqual(len([k for k in items if not isinstance(k, int)]), 0)

    def test_forever_base32(self):
        data = tsm.load_appdata(FIX / "forever" / "AppData.lua")
        self.assertEqual(data.realm_keys, ["Normal-Alliance"])
        items = data.merged(None)
        leather = items[2318]
        self.assertEqual(leather["marketValueRecent"], 1 * 32 + 22)  # "1M"
        self.assertEqual(leather["minBuyout"], 45)  # "1D"
        self.assertEqual(leather["regionMarketValue"], 57)  # "1P" (Regionsdaten trotz anderem Präfix)
        self.assertAlmostEqual(leather["regionSalePercent"], 0.928)  # "T0"
        self.assertAlmostEqual(leather["regionSoldPerDay"], 3352.864)  # "36A90"
        self.assertEqual(items[273087]["minBuyout"], int("48N0", 32))
        self.assertEqual(items[2773]["minBuyout"], 39)  # "17" ist im 32er-System 39

    def test_realm_fuzzy(self):
        data = tsm.load_appdata(FIX / "AppData.lua")
        self.assertIn(4306, data.merged("everlook"))
        with self.assertRaises(ValueError):
            data.merged("nonexistent")

    def test_find_appdata(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "_classic_era_" / "Interface" / "AddOns" / "TradeSkillMaster_AppHelper"
            p.mkdir(parents=True)
            (p / "AppData.lua").write_text("x")
            found = tsm.find_appdata(d)
            self.assertEqual(found[0][1], "classic")
            f = Path(d) / "_forever_" / "Interface" / "AddOns" / "TradeSkillMaster_AppHelper"
            f.mkdir(parents=True)
            (f / "AppData.lua").write_text("x")
            self.assertEqual(tsm.find_appdata(d)[0][1], "forever")


class WowheadTests(unittest.TestCase):
    def test_parse_item(self):
        info = wowhead.parse_item_page((FIX / "item_4306.html").read_text(), 4306)
        self.assertEqual(info["name"], "Silk Cloth")
        self.assertEqual(len(info["sources"]), 4)
        gorilla = info["sources"][0]
        self.assertEqual(gorilla["name"], "Elder Mistvale Gorilla")
        self.assertAlmostEqual(gorilla["chance"], 0.4)
        self.assertEqual(gorilla["zones"], [45])

    def test_loose_json(self):
        lvs = wowhead.extract_listviews((FIX / "item_4306.html").read_text())
        ids = [i for i, _ in lvs]
        self.assertIn("reagent-for", ids)  # JS-Literal mit single quotes

    def test_zone(self):
        z = wowhead.parse_zone_page((FIX / "zone_45.html").read_text(), 45)
        self.assertEqual((z["name"], z["minlevel"], z["maxlevel"]), ("Arathi Highlands", 30, 40))

    def test_urls(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(wowhead.Wowhead("mop", "de", cache_dir=d).url("item", 1),
                             "https://www.wowhead.com/mop-classic/de/item=1")
            self.assertEqual(wowhead.Wowhead(cache_dir=d).url("item", 4306),
                             "https://www.wowhead.com/forever/item=4306")
            self.assertEqual(wowhead.Wowhead("retail", cache_dir=d).url("npc", 2),
                             "https://www.wowhead.com/npc=2")


class ForeverDBTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = foreverdb.ForeverDB(FIX / "ForeverDB", cache_dir=self.tmp.name, verbose=False)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lua_parser(self):
        v = foreverdb.parse_lua_value('{c=0,ui=1417,w={{1,-2.5}},[3]="a\\"b",nil,true}')
        self.assertEqual(v["c"], 0)
        self.assertEqual(v["w"], [[1, -2.5]])
        self.assertEqual(v[3], 'a"b')
        self.assertEqual(v[2], True)

    def test_item_sources(self):
        info = self.db.item(4306)
        by = {src["name"]: src for src in info["sources"]}
        g = by["Elder Mistvale Gorilla"]
        self.assertAlmostEqual(g["chance"], 0.4)
        self.assertEqual(self.db.zone(g["zones"][0])["name"], "Arathi Highlands")
        self.assertTrue(by["Arathi Guard"]["friendly"])
        self.assertNotIn("Defias Pirate", by)  # Rate 0 = unbekannt
        self.assertEqual(self.db.item(4234)["sources"][0]["method"], "skinning")

    def test_objects(self):
        kinds = {src["name"]: src["method"] for src in self.db.item(3356)["sources"]}
        self.assertEqual(kinds, {"Kingsblood": "herbalism"})  # Truhe ist kein Sammelobjekt
        self.assertEqual(self.db.item(3356)["sources"][0]["skill"], 125)
        self.assertEqual(self.db.item(6358)["sources"][0]["method"], "fishing")

    def test_instance(self):
        self.db.t["drop"][4338] = [600, 1000]
        src = self.db.item(4338)["sources"][0]
        self.assertTrue(src["dungeon"])
        self.assertEqual(self.db.zone(src["zones"][0])["name"], "The Deadmines (Instanz)")

    def test_professions(self):
        self.assertEqual(analyzer.parse_professions("kürschnern, Angeln"), {"skinning", "fishing"})
        self.assertEqual(analyzer.parse_professions("none"), set())
        with self.assertRaises(ValueError):
            analyzer.parse_professions("schmieden")
        self.assertEqual(analyzer.max_skinnable_level(100), 20)
        self.assertEqual(analyzer.max_skinnable_level(50), 15)


class RatesAndPages(unittest.TestCase):
    def test_shrinkage(self):
        st = analyzer.Settings(1, 60)
        # 2 von 39 Kills bei Ausrüstung -> weit unter 5 %
        self.assertLess(analyzer.adjusted_chance(2 / 39, 39, 4, st), 0.003)
        # häufiger Handwerksstoff bleibt nahe am Messwert
        self.assertGreater(analyzer.adjusted_chance(11 / 39, 39, 15, st), 0.24)
        # große Datenbasis: kaum Änderung
        self.assertAlmostEqual(analyzer.adjusted_chance(0.01, 100000, 4, st), 0.01, places=3)

    def test_wowhead_pages_override(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stdout", new_callable=StringIO) as out:
            rc = cli.main(["--appdata", str(FIX / "AppData.lua"), "--foreverdb", str(FIX / "ForeverDB"),
                           "--wowhead-pages", str(FIX / "wowhead_pages"), "-l", "33", "--cache-dir", d, "--prof", "none"])
            text = out.getvalue()
            self.assertEqual(rc, 0, text)
            self.assertIn("Wowhead-Seiten: 1 NPCs", text)
            # Wowhead: 20 % Silk à 1g + 1 % Mageweave à 2g50 = 22s50 (minimal gedämpft), + 1s50 Gold
            self.assertRegex(text, r"Elder Mistvale Gorilla .* W10k +22s 49c +1s 50c +23s 99c")


class EndToEnd(unittest.TestCase):
    def test_cli_foreverdb(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stdout", new_callable=StringIO) as out:
            rc = cli.main(["--appdata", str(FIX / "AppData.lua"), "--foreverdb", str(FIX / "ForeverDB"), "--raw-rates",
                           "-l", "33", "--cache-dir", d, "--html", f"{d}/r.html", "--csv", f"{d}/r.csv"])
            text = out.getvalue()
            self.assertEqual(rc, 0, text)
            self.assertIn("ForeverDB 2026-11-30", text)
            # Gorilla: Loot 40% Silk à 1g + 5% Mageweave à 2g50 = 52s50, Gold 1s50, Leder 50% à 80s = 40s
            self.assertRegex(text, r"Elder Mistvale Gorilla .*52s 50c +1s 50c +40s 00c +94s 00c")
            self.assertIn("Kürschnern", text)
            self.assertIn("Kingsblood (Skill 125)", text)
            self.assertIn("Oily Blackmouth School", text)
            for bad in ("VanCleef", "Kobold", "Arathi Guard", "Lonely Ogre", "Battered Chest"):
                self.assertNotIn(bad, text)
            self.assertIn("Heavy Leather", Path(f"{d}/r.csv").read_text(encoding="utf-8-sig"))


    def test_cli(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(wowhead.Wowhead, "_fetch", fake_fetch), \
                mock.patch("sys.stdout", new_callable=StringIO) as out:
            rc = cli.main(["--appdata", str(FIX / "AppData.lua"), "--source", "wowhead", "--flavor", "classic", "--level", "33",
                           "--cache-dir", d, "--delay", "0", "--html", f"{d}/r.html", "--csv", f"{d}/r.csv"])
            text = out.getvalue()
            self.assertEqual(rc, 0, text)
            self.assertIn("Elder Mistvale Gorilla", text)
            self.assertIn("Arathi Highlands", text)
            self.assertNotIn("VanCleef", text)  # Boss gefiltert
            self.assertNotIn("Kobold", text)  # Level zu niedrig
            # 0.4 * 1g + 0.05 * 2g50s = 52s50c pro Kill
            self.assertIn("52s 50c", text)
            self.assertTrue(Path(f"{d}/r.html").stat().st_size > 1000)
            self.assertIn("Kingsblood", Path(f"{d}/r.csv").read_text(encoding="utf-8-sig"))
            # zweiter Lauf: alles aus dem Cache
            with mock.patch.object(wowhead.Wowhead, "_fetch", side_effect=AssertionError("kein Netz")):
                self.assertEqual(cli.main(["--appdata", str(FIX / "AppData.lua"), "--source", "wowhead", "--flavor", "classic",
                                           "-l", "33", "--cache-dir", d, "--offline"]), 0)

    def test_fmt(self):
        self.assertEqual(fmt_gold(1234567), "123g 45s")
        self.assertEqual(fmt_gold(5250), "52s 50c")


if __name__ == "__main__":
    unittest.main()


class GuiHelpers(unittest.TestCase):
    """Teile der Oberfläche, die ohne Bildschirm testbar sind."""

    def test_config_from_values(self):
        from tsm_farmfinder import gui
        v = dict(gui.FIELDS)
        v.update(level="25", prof_herbalism=False, prof_mining=False, skinning_skill="150", db_mode="folder",
                 foreverdb="/x/ForeverDB", price_source=gui.PRICE_LABELS["sale"], min_price_gold="0,5")
        cfg = gui.config_from_values(v)
        self.assertEqual(cfg.level, 25)
        self.assertEqual(cfg.professions, {"skinning", "fishing"})
        self.assertEqual(cfg.skinning_skill, 150)
        self.assertIsNone(cfg.herb_skill)
        self.assertEqual((cfg.source, cfg.foreverdb, cfg.price_source), ("foreverdb", "/x/ForeverDB", "sale"))
        self.assertEqual(cfg.min_price_gold, 0.5)
        v.update(foreverdb="")
        with self.assertRaises(gui.EngineError):
            gui.config_from_values(v)

    def test_clip_and_cluster(self):
        from tsm_farmfinder.gui import best_cluster, clip_polygon
        clipped = clip_polygon([(-50, 50), (50, -50), (150, 50), (50, 150)])
        self.assertTrue(all(0 <= x <= 100 and 0 <= y <= 100 for x, y in clipped))
        self.assertGreaterEqual(len(clipped), 4)
        x, y, n = best_cluster([(10, 10), (11, 10), (10, 12), (80, 80)])
        self.assertEqual(n, 3)
        self.assertAlmostEqual(x, 10.33, places=1)


class Translations(unittest.TestCase):
    def tearDown(self):
        from tsm_farmfinder import i18n
        i18n.set_language("de")

    def test_every_text_has_english(self):
        import ast
        from tsm_farmfinder import analyzer, gui, i18n, report
        keys = set()
        for f in (ROOT / "tsm_farmfinder").glob("*.py"):
            for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "tr" and n.args
                        and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str)):
                    keys.add(n.args[0].value)
        keys |= set(analyzer.METHOD_LABEL.values()) | set(report.UNIT.values())
        keys |= {v for v in analyzer.CLASSIFICATION.values() if v}
        keys |= set(gui.PRICE_LABELS.values()) | {t for _k, t in gui.DB_MODES}
        keys |= {"Elites", "Rare-Mobs", "Bosse", "Dungeon-Mobs", "Gold-Drops mitzählen"}
        missing = sorted(k for k in keys if k not in i18n.EN)
        self.assertEqual(missing, [])
        # Platzhalter müssen in beiden Sprachen gleich sein
        import string
        for de, en in i18n.EN.items():
            fields = lambda t: {f for _l, f, _s, _c in string.Formatter().parse(t) if f}  # noqa: E731
            self.assertEqual(fields(de), fields(en), de)

    def test_cli_english(self):
        with tempfile.TemporaryDirectory() as d, mock.patch("sys.stdout", new_callable=StringIO) as out:
            rc = cli.main(["--appdata", str(FIX / "AppData.lua"), "--foreverdb", str(FIX / "ForeverDB"), "--raw-rates",
                           "-l", "33", "--cache-dir", d, "--lang", "en", "--html", f"{d}/r.html"])
            text = out.getvalue()
            self.assertEqual(rc, 0, text)
            self.assertIn("Best mob farms for level", text)
            self.assertIn("Skinning", text)
            self.assertIn("Farming recommendations", Path(f"{d}/r.html").read_text(encoding="utf-8"))


class WorldDropCap(unittest.TestCase):
    def test_outlier_is_capped(self):
        db = foreverdb.ForeverDB.__new__(foreverdb.ForeverDB)
        db.t = {"item": {1: ["Plans", 2, 0, 38, 9, 4]}}
        pairs = [(n, 2) for n in range(100, 140)] + [(7, 3500)]  # 40x 0,02 %, einmal 35 %
        cap = db._world_drop_cap(1, pairs)
        self.assertLess(cap, 0.002)
        self.assertIsNone(db._world_drop_cap(1, pairs[:5]))  # wenige Quellen: gezielter Drop, nicht begrenzen
        db.t["item"][1][4] = 7  # Handwerkswaren werden nie begrenzt
        self.assertIsNone(db._world_drop_cap(1, pairs))
