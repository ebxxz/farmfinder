"""Sprachumschaltung Deutsch/Englisch.

Im Code stehen die deutschen Texte; tr() liefert bei Englisch die Übersetzung aus EN. Platzhalter werden mit
str.format gefüllt: tr("Level {lo}-{hi}", lo=1, hi=5). Fehlt eine Übersetzung, erscheint der deutsche Text.
"""
from __future__ import annotations

from datetime import datetime

_LANG = "de"


def set_language(lang: str) -> None:
    global _LANG
    _LANG = "en" if str(lang).lower().startswith("en") else "de"


def get_language() -> str:
    return _LANG


def lang_code() -> str:
    return _LANG


def tr(text: str, **kw) -> str:
    s = EN.get(text, text) if _LANG == "en" else text
    return s.format(**kw) if kw else s


def fmt_dt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M" if _LANG == "en" else "%d.%m.%Y %H:%M")


EN = {
    # --- Berufe, Einheiten, Mob-Typen
    "Loot": "Loot", "Kürschnern": "Skinning", "Taschendiebstahl": "Pickpocketing", "Kräuterkunde": "Herbalism",
    "Bergbau": "Mining", "Angeln": "Fishing", "Gold": "Gold",
    "Kill": "kill", "Knoten": "node", "Wurf": "cast",
    "Elite": "Elite", "Rar-Elite": "Rare Elite", "Boss": "Boss", "Rar": "Rare",
    # --- Download
    "{name} enthält keinen Ordner {folder}/ mit .toc ({count} Dateien)":
        "{name} contains no folder {folder}/ with a .toc ({count} files)",
    "Download fehlgeschlagen ({url}): {err}": "Download failed ({url}): {err}",
    "{name} ist keine gültige Zip-Datei": "{name} is not a valid zip file",
    "Ungültiger Pfad im Archiv: {name}": "Invalid path in archive: {name}",
    # --- Engine
    "Datenquelle: Wowhead ({flavor}). Tipp: Mit ForeverDB geht es lokal und ohne Sperren.":
        "Data source: Wowhead ({flavor}). Tip: ForeverDB works offline and without blocks.",
    "TSM-Daten: {path}": "TSM data: {path}",
    "  {n} Items mit Preisen": "  {n} items with prices",
    "Levelbereich: {lo}-{hi}  ·  Berufe: ": "Level range: {lo}-{hi}  ·  Professions: ",
    "Bitte ein Level oder einen Levelbereich angeben.": "Please enter a level or a level range.",
    "TSM-Daten (TradeSkillMaster_AppHelper/AppData.lua) nicht gefunden. Bitte den WoW-Ordner oder die AppData.lua "
    "angeben.": "TSM data (TradeSkillMaster_AppHelper/AppData.lua) not found. Please select the WoW folder or the "
                "AppData.lua file.",
    "Kein _forever_-Ordner mit TSM-Daten gefunden, nehme eine andere Installation.":
        "No _forever_ folder with TSM data found, using another installation.",
    "Mehrere WoW-Versionen gefunden, nehme {path}": "Several WoW versions found, using {path}",
    "Fehler beim Lesen der TSM-Daten: {err}": "Error reading the TSM data: {err}",
    "Hinweis: ": "Note: ",
    "ForeverDB nicht gefunden – lade sie von GitHub herunter …": "ForeverDB not found – downloading it from GitHub …",
    "ForeverDB gespeichert in {path}": "ForeverDB saved to {path}",
    "ForeverDB nicht gefunden. Ordner angeben oder herunterladen lassen.":
        "ForeverDB not found. Select a folder or let it download.",
    ", Stand {when}": ", as of {when}",
    "keine": "none",
    "ForeverDB in {path} enthält keine lesbaren Daten (Dateien: {files}). Das Paket hat offenbar ein anderes Format "
    "als die Original-ForeverDB. Lösung: ForeverDB herunterladen lassen (GUI: Knopf 'Herunterladen', "
    "Kommandozeile: --update-db).":
        "ForeverDB in {path} contains no readable data (files: {files}). The package seems to use a different "
        "format than the original ForeverDB. Fix: let the tool download ForeverDB (GUI: 'Download' button, "
        "command line: --update-db).",
    "  ({npc} NPCs, {drop} Drop-Items, {skin} Kürschner-Items, {nodes} Sammel-/Angelobjekte, {fishzones} "
    "Angelzonen)": "  ({npc} NPCs, {drop} drop items, {skin} skinning items, {nodes} gathering/fishing objects, "
                   "{fishzones} fishing zones)",
    "ForeverDB konnte nicht gelesen werden: {err}": "Could not read ForeverDB: {err}",
    "Wowhead-Seiten: {npc} NPCs, {item} Items, {zone} Zonen": "Wowhead pages: {npc} NPCs, {item} items, {zone} zones",
    " ({n} Dateien nicht erkannt)": " ({n} files not recognized)",
    "Datenquelle: ": "Data source: ",
    # --- TSM
    "Keine Auktionsdaten in {path} gefunden. Läuft die TSM-Desktop-App und hat sie schon synchronisiert?":
        "No auction data found in {path}. Is the TSM desktop app running and has it synced yet?",
    "Mehrere Realms in den TSM-Daten gefunden, bitte einen wählen: ":
        "Several realms found in the TSM data, please pick one: ",
    "Realm '{realm}' nicht gefunden. Vorhanden: {realms}": "Realm '{realm}' not found. Available: {realms}",
    # --- Report
    "{n} Kills (geschätzt, ForeverDB)": "{n} kills (estimated, ForeverDB)",
    "{n} Kills (Wowhead)": "{n} kills (Wowhead)",
    "Offenes Wasser": "Open water",
    "{name} ({chance}% à {price})": "{name} ({chance}% × {price})",
    "=== Beste Mob-Farmen für Level {lo}-{hi} (Wert pro Kill, ~{kph} Kills/h) ===":
        "=== Best mob farms for level {lo}-{hi} (value per kill, ~{kph} kills/h) ===",
    "  Keine passenden Mobs gefunden. Tipp: --min-price senken oder Levelbereich erweitern.":
        "  No matching mobs found. Tip: lower --min-price or widen the level range.",
    "Kürschn.": "Skinning", "Summe": "Total", "pro Std.": "per hour", "Wertvollster Loot": "Most valuable loot",
    "=== Beste Zonen (Gold pro Stunde: Ø der 3 besten Mobs bzw. bestes Vorkommen) ===":
        "=== Best zones (gold per hour: avg of the 3 best mobs or best node) ===",
    "=== {label} (Wert pro {unit}, ~{n}/h) ===": "=== {label} (value per {unit}, ~{n}/h) ===",
    "  Keine Daten für deinen Levelbereich.": "  No data for your level range.",
    "Geprüfte Items: {n}  (ohne Quelle, z.B. hergestellt: {m})":
        "Items checked: {n}  (without a source, e.g. crafted: {m})",
    "WARNUNG:": "WARNING:",
    "Typ": "Type", "Methode": "Method", "Name": "Name", "ID": "ID", "Level": "Level",
    "Klassifikation": "Classification", "Zonen": "Zones", "Gold pro Kill/Knoten (gesamt)": "Gold per kill/node (total)",
    "Item": "Item", "Item-ID": "Item ID", "Chance %": "Chance %", "Preis (Gold)": "Price (gold)",
    "Wert (Gold)": "Value (gold)", "Verkäufe/Tag": "Sales/day",
    "Gold (Münzen)": "Gold (coins)", "Ø pro Kill": "avg per kill", "{n}/Tag": "{n}/day",
    "Keine Daten für deinen Levelbereich.": "No data for your level range.",
    "Quelle": "Source", "pro {unit}": "per {unit}", "pro Stunde": "per hour",
    "Ausbeute (Chance × Preis)": "Yield (chance × price)",
    "Erstellt {when} · Preise: TSM ({src}) · Quellen: {label} · {kph} Kills/h, {nph} Knoten/h, {cph} Würfe/h "
    "angenommen · {n} Items geprüft": "Created {when} · Prices: TSM ({src}) · Sources: {label} · assuming {kph} "
                                      "kills/h, {nph} nodes/h, {cph} casts/h · {n} items checked",
    "Beste Mobs (Loot + Gold + Kürschnern)": "Best mobs (loot + gold + skinning)",
    "Beste Mobs (Loot + Gold)": "Best mobs (loot + gold)",
    "Farm-Empfehlungen für Level {lo}–{hi}": "Farming recommendations for level {lo}–{hi}",
    "Beste Zonen": "Best zones", "Mobs pro Stunde (Ø Top 3)": "Mobs per hour (avg top 3)", "Beste Mobs": "Best mobs",
    "Sammeln/Angeln": "Gathering/fishing", "Datenbasis": "Sample size", "pro Kill": "per kill",
    "Loot (Chance × Preis)": "Loot (chance × price)",
    "Hinweis: Werte = AH-Preis laut TSM × Chance. Händlerwert grauer Items und die 5 % AH-Gebühr sind nicht "
    "enthalten. Dropchancen aus kleinen Stichproben können stark schwanken.":
        "Note: values = TSM auction price × chance. Vendor value of grey items and the 5% AH cut are not included. "
        "Drop chances from small samples can vary a lot.",
    # --- GUI: Preisquellen, Datenquellen, Filter
    "auto (Markt → Verkauf → Region → Mindestgebot)": "auto (market → sale → region → min buyout)",
    "market – Realm-Marktwert": "market – realm market value",
    "sale – Ø Verkaufspreis Region": "sale – avg region sale price",
    "region – Region-Marktwert": "region – region market value",
    "historical – Region historisch": "historical – region historical",
    "minbuyout – aktuelles Mindestgebot": "minbuyout – current min buyout",
    "Automatisch (AddOn im WoW-Ordner, sonst Download)": "Automatic (addon in WoW folder, otherwise download)",
    "Eigener Ordner (verlinken):": "Custom folder (link):",
    "Wowhead online (meist blockiert)": "Wowhead online (usually blocked)",
    "Elites": "Elites", "Rare-Mobs": "Rare mobs", "Bosse": "Bosses", "Dungeon-Mobs": "Dungeon mobs",
    "Gold-Drops mitzählen": "Count gold drops",
    # --- GUI
    "TSM Farmfinder für WoW Forever {v}": "TSM Farm Finder for WoW Forever {v}",
    "Bitte den ForeverDB-Ordner auswählen (oder 'Automatisch' wählen).":
        "Please select the ForeverDB folder (or choose 'Automatic').",
    "Ungültige Zahl bei '{name}': {text}": "Invalid number for '{name}': {text}",
    "Fertig: {mobs} Mobs, {spots} Sammel-/Angelspots, Level {lo}-{hi}.":
        "Done: {mobs} mobs, {spots} gathering/fishing spots, level {lo}-{hi}.",
    "Fester Bereich von": "Fixed range from", "bis": "to",
    "Mindestpreis (Gold)": "Min. price (gold)", "Mind. Verkäufe/Tag": "Min. sales/day",
    "Mindestchance (%)": "Min. chance (%)", "Mindest-Spawns": "Min. spawns",
    "Kills pro Stunde": "Kills per hour", "Knoten pro Stunde": "Nodes per hour",
    "Angelwürfe pro Stunde": "Fishing casts per hour",
    "WoW-Ordner": "WoW folder", "Preisquelle": "Price source",
    "optional, statt Level ± Bereich": "optional, instead of level ± range",
    "Zurücksetzen": "Reset", "Alle Einstellungen auf Standard setzen?": "Reset all settings to defaults?",
    "Fehler – siehe Meldung.": "Error – see message.", "Fehler": "Error",
    " + Full-Paket": " + full package", " (ohne Full-Paket: Droplisten gekürzt)":
        " (no full package: drop lists shortened)",
    "Lade ForeverDB …": "Downloading ForeverDB …",
    "Lade ForeverDB von GitHub (foreverfraddons/forever-db) …":
        "Downloading ForeverDB from GitHub (foreverfraddons/forever-db) …",
    "ForeverDB gespeichert: {path} (Version {v})": "ForeverDB saved: {path} (version {v})",
    "ForeverDB {v} bereit.": "ForeverDB {v} ready.",
    "Suche …": "Searching …", "Gespeichert: {path}": "Saved: {path}",
    "Auf Karte zeigen": "Show on map", "Bei Wowhead öffnen": "Open on Wowhead", "{n} Einträge": "{n} entries",
    "Noch nichts ausgewählt – in einer Ergebnisliste doppelklicken.":
        "Nothing selected yet – double-click an entry in a result list.",
    "/way zum dichtesten Spawn-Gebiet kopieren": "Copy /way to densest spawn area",
    "Klick in die Karte kopiert einen /way-Befehl (TomTom).": "Click the map to copy a /way command (TomTom).",
    "Die Karte braucht ForeverDB als Datenquelle.": "The map needs ForeverDB as data source.",
    "Keine Außenwelt-Zone bekannt (z.B. nur in Dungeons).": "No outdoor zone known (e.g. dungeons only).",
    "Kopiert: {cmd}": "Copied: {cmd}",
    "Bitte warten": "Please wait", "Bitte warten, bis die Suche fertig ist.": "Please wait until the search is done.",
    "Farms suchen": "Find farms", "HTML-Report": "HTML report", "Bereit.": "Ready.",
    "Summe/Kill": "Total/kill", "Mobs pro Std.": "Mobs per hour", "Sammeln pro Std.": "Gathering/hour",
    "Bestes Vorkommen": "Best node", "Karte": "Map", "Protokoll": "Log", "Einstellungen": "Settings",
    "WoW-Ordner wählen": "Select WoW folder", "AppData.lua wählen": "Select AppData.lua",
    "Herunterladen / aktualisieren": "Download / update",
    "Lade {label} … {mb} MB": "Downloading {label} … {mb} MB",
    "Wowhead online – keine lokale Datenbank.": "Wowhead online – no local database.",
    "⚠ Keine ForeverDB im gewählten Ordner gefunden.": "⚠ No ForeverDB found in the selected folder.",
    "⚠ Keine ForeverDB im WoW-Ordner gefunden.": "⚠ No ForeverDB found in the WoW folder.",
    "heruntergeladen am {when}": "downloaded {when}",
    "Lese TSM-Daten …": "Reading TSM data …",
    "Wowhead blockiert – ForeverDB nutzen!": "Wowhead is blocking – use ForeverDB!",
    "Überall im offenen Wasser der Zone angeln.": "Fish anywhere in the zone's open water.",
    "Gespeichert": "Saved", "Report im Browser öffnen?": "Open the report in your browser?",
    "Wertvollste Items": "Most valuable items",
    "ForeverDB-Ordner wählen": "Select ForeverDB folder",
    "Ordner mit gespeicherten Wowhead-Seiten": "Folder with saved Wowhead pages",
    "FEHLER:": "ERROR:",
    "Bitte einen Ordner wählen (den ForeverDB-Ordner oder den Ordner darüber).":
        "Please select a folder (the ForeverDB folder or the folder above it).",
    "Sie wird beim Suchen automatisch heruntergeladen.": "It will be downloaded automatically when you search.",
    "Bitte herunterladen.": "Please download it.",
    "Bitte ein Level eintragen.": "Please enter a level.", "Eingabe prüfen": "Check input",
    "Lade Dropdaten (beim ersten Mal bis zu einer Minute) …": "Loading drop data (up to a minute the first time) …",
    "Zonen:": "Zones:", "Wert gesamt: {v} pro {unit}": "Total value: {v} per {unit}",
    "Konnte nicht speichern: {err}": "Could not save: {err}",
    "Filter:": "Filter:", "(Name, Zone oder Item)": "(name, zone or item)",
    "Doppelklick auf eine Zeile = Karte": "Double-click a row = map",
    "Keine Spawnpunkte in dieser Zone gespeichert.": "No spawn points stored for this zone.",
    "TSM-Preise": "TSM prices", "leer = automatisch suchen": "empty = search automatically",
    "optional, statt WoW-Ordner": "optional, instead of WoW folder", "Neu einlesen": "Reload",
    "Dropdaten: ForeverDB": "Drop data: ForeverDB",
    "Herunterladen, wenn keine ForeverDB da ist": "Download if no ForeverDB is found",
    "Ordner öffnen": "Open folder", "Gespeicherte Wowhead-Seiten (optional):": "Saved Wowhead pages (optional):",
    "Rohe Dropraten (keine Glättung)": "Raw drop rates (no smoothing)",
    "Berufe": "Professions", "Skill (leer = alles zeigen)": "Skill (empty = show all)",
    "Taschendiebstahl nur für Schurken sinnvoll.": "Pickpocketing only makes sense for rogues.",
    "Schätzung pro Stunde": "Hourly estimate",
    "Einstellungen werden gespeichert in {path}": "Settings are saved to {path}",
    "Auf Standard zurücksetzen": "Reset to defaults",
    "Analysiere {n}/{total} Items …": "Analyzing {n}/{total} items …",
    "Art": "Type", "Preis": "Price", "Wert": "Value", "Verk./Tag": "Sales/day", "Bereich:": "Range:",
    "☀ Hell": "☀ Light", "☾ Dunkel": "☾ Dark",
    "Beste Mobs:": "Best mobs:", "Sammeln / Angeln:": "Gathering / fishing:", "Datenbasis:": "Sample size:",
    "Regionen:": "Regions:", "Unerwarteter Fehler:": "Unexpected error:",
}
