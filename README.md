# TSM Farm Finder (WoW: Forever)

Findet die lukrativsten Farmspots für deinen Levelbereich in **World of Warcraft: Forever**. Dazu kombiniert das
Tool deine **lokalen TradeSkillMaster-Preise** mit der **lokalen Datenbank ForeverDB** und braucht kein Internet.

Ausgewertet werden:

- **Mobs**: Loot × Dropchance + Gold pro Kill (+ Kürschnern, wenn du den Beruf hast)
- **Kürschnern**: beste Mobs nach Leder/Fellen pro Kill
- **Kräuterkunde / Bergbau**: beste Vorkommen pro Knoten, mit benötigtem Skill
- **Angeln**: offenes Wasser pro Zone (welche Fische dort beißen × TSM-Preis) und Fischschwärme, mit benötigtem Skill
- **Zonen**: beste Gebiete in Gold pro Stunde

```
Wert pro Kill = Σ (AH-Preis laut TSM × Chance laut ForeverDB) + Ø Gold pro Kill
```

## Voraussetzungen

1. **Python 3.9+** (keine weiteren Pakete nötig)
2. **TSM** ab 4.15 mit der **TSM-Desktop-App**. Sie schreibt die Preise nach
   `World of Warcraft/_forever_/Interface/AddOns/TradeSkillMaster_AppHelper/AppData.lua`.
3. **ForeverDB**: wird **automatisch von GitHub heruntergeladen**, wenn keine gefunden wird (nach
   `~/.tsm-farmfinder/foreverdb`, ca. 10 MB; aktualisieren per Knopf in der Oberfläche oder `--update-db`).
   Ein installiertes Addon unter `_forever_/Interface/AddOns/ForeverDB` wird bevorzugt. Einen beliebigen anderen
   Ordner kannst du verlinken (GUI: „Eigener Ordner“, Kommandozeile: `--foreverdb PFAD`). **ForeverDB_Full**
   (ungekürzte Droplisten) wird mitgeladen bzw. erkannt, wenn es daneben liegt.
   Quelle: <https://github.com/foreverfraddons/forever-db> (GPL-3.0). Die Datenbank verbindet die Forever-Clientdaten,
   QuestieDB, VMaNGOS, cMaNGOS, pfQuest und echte Forever-Lootzählungen von Spielern und aktualisiert sich täglich.

Ohne ForeverDB versucht das Tool Wowhead. Wowhead blockiert automatisierte Abrufe aber meistens (HTTP 403),
deshalb ist ForeverDB der empfohlene Weg.

## Oberfläche (Linux und Windows)

```bash
python -m tsm_farmfinder.gui
```

Oder per Doppelklick: **Windows** `farmfinder-gui.bat`, **Linux** `./farmfinder-gui.sh`.
Tkinter muss vorhanden sein. Unter Windows ist es beim Python von python.org dabei. Unter Linux installierst du es so:
Arch `sudo pacman -S tk`, Debian/Ubuntu `sudo apt install python3-tk`, Fedora `sudo dnf install python3-tkinter`.

- **Einstellungen**: alle Optionen der Kommandozeile als Formular. WoW-Ordner, Realm, Preisquelle, Berufe mit
  Skill, Mob-Filter und ForeverDB-Quelle („Automatisch“, „Eigener Ordner“ oder Wowhead). Dazu der Knopf
  „Herunterladen / aktualisieren“. Die Einstellungen werden in `~/.tsm-farmfinder/gui.json` gespeichert.
- **Ergebnisse**: Tabs für Mobs, Zonen und jeden Beruf. Spaltenköpfe sortieren, ein Filterfeld sucht nach Name,
  Zone oder Item. Unten steht die Lootliste des gewählten Eintrags.
- **Karte**: Doppelklick auf einen Mob, ein Vorkommen oder eine Zone zeigt die Zonengrenze und alle Spawnpunkte in
  WoW-Koordinaten. Ein Klick in die Karte kopiert `/way x y` (für TomTom) in die Zwischenablage. Ein Knopf kopiert
  die Mitte des dichtesten Spawn-Gebiets. Die Karte zeigt nur Umriss und Raster, keine Blizzard-Kartengrafik.
- **HTML-Report / CSV**: exportiert das aktuelle Ergebnis.
- **Sprache und Aussehen**: Standard ist Englisch im dunklen Design. Oben rechts lässt sich auf Deutsch
  bzw. ein helles Design umschalten. Die Wahl wird gespeichert.

## Ohne Python: fertige .exe für Freunde

Wer kein Python hat, bekommt eine einzelne Datei `TSM-Farmfinder.exe`. Doppelklick genügt, nichts muss installiert
werden. Gebaut wird sie **einmal auf einem Windows-PC mit Python** (python.org):

1. Den Projektordner auf den Windows-PC kopieren und **`build-windows.bat`** doppelklicken.
2. Nach 1–2 Minuten liegt die Datei unter `dist\TSM-Farmfinder.exe`. Diese eine Datei kannst du weitergeben.

Alternativ baut GitHub die Datei: Das Projekt in ein GitHub-Repo legen, dann unter *Actions → build → Run workflow*
starten (`.github/workflows/build.yml`). Die `.exe` gibt es danach unter „Artifacts“. Ein Tag wie `v0.1.0` legt
sie zusätzlich als Release-Download an. Für Linux gibt es `build-linux.sh` (ergibt `dist/TSM-Farmfinder`).

Hinweise: Der erste Start dauert ein paar Sekunden, weil sich die Datei entpackt. Unbekannte, unsignierte `.exe`
löst manchmal Windows SmartScreen aus („Weitere Informationen → Trotzdem ausführen“). Gelegentlich meldet auch ein
Virenscanner einen Fehlalarm, das ist bei PyInstaller-Programmen bekannt.

## Kommandozeile

```bash
python -m tsm_farmfinder --level 25
python -m tsm_farmfinder --update-db          # ForeverDB herunterladen/aktualisieren
```

Unter Windows reicht ein Doppelklick auf `farmfinder.bat` (erstellt und öffnet `farm-report.html`).
Der erste Lauf liest ForeverDB ein (~10 s). Danach liegt alles im Cache, und ein Lauf dauert nur wenige Sekunden.

### Beispiele

```bash
# Kürschner + Angler auf Level 25, mit HTML-Report
python -m tsm_farmfinder -l 25 --prof kürschnern,angeln --html report.html

# Skills angeben, damit nur machbare Mobs/Vorkommen auftauchen
python -m tsm_farmfinder -l 30 --prof skinning,mining --skinning-skill 150 --mining-skill 140

# Nur Mobs (keine Berufe), Dungeons einbeziehen, CSV für Excel
python -m tsm_farmfinder -l 40 --prof none --dungeons --csv farm.csv

# Mehrere Rulesets in TSM (PvE, PvP, Hardcore …)
python -m tsm_farmfinder --list-realms
python -m tsm_farmfinder -l 50 --realm hardcore
```

### Optionen

| Option | Bedeutung |
|---|---|
| `--level`, `--below 5`, `--above 2` | Levelbereich (Std: 5 unter bis 2 über dir), oder direkt `--range 30-38` |
| `--prof` | Deine Berufe: `skinning/kürschnern`, `herbalism/kräuterkunde`, `mining/bergbau`, `fishing/angeln`, `pickpocket` (Schurke). Std: alle Sammelberufe; `none` = keine |
| `--skinning-skill`, `--herb-skill`, `--mining-skill`, `--fishing-skill` | Filtert Mobs/Vorkommen/Angelgebiete, für die dein Skill nicht reicht (Angeln: Skill ohne entkommende Fische) |
| `--wowhead-pages ORDNER` | Im Browser gespeicherte Wowhead-Seiten (Strg+S) von NPCs, Items oder Zonen: ersetzen die Dropraten durch Wowheads (meist viel größere) Datenbasis |
| `--raw-rates` | Dropchancen ungedämpft übernehmen |
| `--price-source` | `auto` (Realm-Marktwert, sonst Region-Verkaufspreis …), `market`, `sale`, `region`, `historical`, `minbuyout` |
| `--min-price 0.1` | Items unter 10 Silber ignorieren |
| `--min-sold 0.2` | Items mit weniger als 0,2 Verkäufen/Tag (Region) ignorieren, filtert Ladenhüter |
| `--min-chance 0.1` | Drops unter 0,1 % ignorieren |
| `--no-elites`, `--rares`, `--bosses`, `--dungeons` | Mob-Typen ein-/ausschließen (Std: Elites ja, Rares/Bosse/Dungeons nein) |
| `--min-spawns 3` | Mobs mit weniger Spawnpunkten ignorieren (Einzel-NPCs lassen sich nicht farmen) |
| `--no-gold` | Münzen nicht mitrechnen |
| `--kills-per-hour 120`, `--nodes-per-hour 40`, `--casts-per-hour 80` | Grundlage der Gold/Stunde-Schätzung |
| `--html`, `--csv`, `--top` | Ausgabe |
| `--source`, `--foreverdb` | Datenquelle erzwingen / Pfad zu ForeverDB angeben |
| `--update-db`, `--no-download` | ForeverDB von GitHub laden bzw. nie automatisch laden |
| `--lang en` | Ausgabe und HTML/CSV-Report auf Englisch (Std: `de`) |

## Wie es funktioniert

1. `tsm.py` liest `AppData.lua` (Realm-Daten wie `marketValueRecent`, Regionsdaten wie `regionSale`, `regionSoldPerDay`).
2. `foreverdb.py` liest die ForeverDB-Lua-Dateien ein (Tabellen `npc`, `item`, `drop`, `skin`, `gold`, `odrop`,
   `obj`, `spw`, `umap`, `umaa`, `zbord`, `nfac`) und speichert sie als Cache (`~/.tsm-farmfinder/cache`).
   - Zonen ergeben sich aus den Spawn-Koordinaten und den echten Zonengrenzen des Forever-Clients.
   - Der Levelbereich einer Zone wird aus den dort lebenden Mobs berechnet.
   - Sammelobjekte werden erkannt: Kräuter und Erze anhand ihres Loots, Fischschwärme am Namen.
   - Freundliche NPCs (Wachen, Händler) und Instanz-Mobs werden markiert.
3. `analyzer.py` filtert nach Level, Mob-Typ, Beruf und Skill und berechnet den erwarteten Wert pro Kill/Knoten/Wurf.
4. `report.py` gibt Konsole, HTML und CSV aus.

## Dropraten und Datenbasis

Die Spalte **Kills** zeigt, worauf die Raten eines Mobs beruhen: `~39` = aus ForeverDB geschätzt (kleinste beobachtete
Chance ≈ 1/Kills), `W9248` = aus einer gespeicherten Wowhead-Seite. Bei wenigen Kills wird ein zufälliger Einzelfund
sonst stark hochgerechnet (z.B. eine grüne Halskette 2 von 39 Kills = 5 %, laut Wowhead 0,03 %). Deshalb werden die
Raten gedämpft:

- Ausrüstung und Rezepte (seltene Weltdrops): `(Funde + 1000 × 0,05 %) / (Kills + 1000)`
- alles andere: `Funde / (Kills + 5)`

Bei großen Datenbasen ändert das praktisch nichts. Für Mobs, die dich interessieren, speicherst du die Wowhead-Seite
im Browser (Strg+S, „nur HTML“ reicht) in einen Ordner und gibst ihn mit `--wowhead-pages` an.

## Angeln im offenen Wasser

Die Fische pro Zone stammen aus der Classic-Datenbank cMaNGOS (`tsm_farmfinder/data/fishing_classic.json`, GPL-3.0).
Für Forever-eigene Zonen gibt es dort nichts. Sobald ForeverDB eigene Angel-Aufzeichnungen hat (Tabelle `fish`), oder
du eine Wowhead-Zonenseite speicherst, haben diese Vorrang. Angezeigt wird der Skill, ab dem keine Fische mehr entkommen.

## Grenzen

- **Dropchancen**: ForeverDB nimmt echte Forever-Zählungen, sobald es genug Kills gibt, sonst Classic-Raten.
  Bei kleinen Stichproben können einzelne Werte (z.B. 100 %) stark daneben liegen.
- **Kürschnern**: Daten gibt es nur für Mobs, die Spieler schon gezählt haben. Die Liste wächst mit jedem ForeverDB-Update.
- **Angeln**: Offenes Wasser nutzt Classic-Lootdaten. In Forever können Zonen anders aussehen.
- **Sammel-Skills**: Kommen aus ForeverDB, sonst aus der klassischen Tabelle (Kupfer 1, Zinn 65, Eisen 125 …).
- Der Händlerwert grauer Items und die 5 % AH-Gebühr sind nicht eingerechnet.
- `regionSoldPerDay`/`regionSalePercent` werden wie im TSM-Speicherformat durch 100 geteilt.

## Tests

```bash
python -m unittest discover -s tests -v
```
