"""Liest die lokalen TSM-Preisdaten (TradeSkillMaster_AppHelper/AppData.lua).

Die TSM-Desktop-App schreibt die Auktionshausdaten in diese Datei. Format (pro Zeile):

    select(2, ...).LoadData("AUCTIONDB_NON_COMMODITY_DATA","Classic-Everlook",[[return {downloadTime=...,
        fields={"itemString","minBuyout","numAuctions","marketValueRecent"},data={{2589,1234,10,1200},...}}]])

Alle Preise sind in Kupfer.
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .i18n import tr

LOADDATA_RE = re.compile(
    r'LoadData\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*\[(=*)\[(.*?)\]\3\]\s*\)', re.S
)
FIELDS_RE = re.compile(r"fields\s*=\s*\{([^}]*)\}")
DATA_START_RE = re.compile(r"data\s*=\s*\{")
ROW_RE = re.compile(r"\{([^{}]*)\}")
DOWNLOAD_RE = re.compile(r"downloadTime\s*=\s*(\d+)")
ITEM_RE = re.compile(r"^i:(\d+)$")

# TSM speichert diese Felder skaliert: dezimal ×100, im 32er-Format ×1000 (z.B. 928 = 0,928)
SCALED_FIELDS = {"regionSalePercent", "regionSoldPerDay"}

# WoW-Installationsordner -> Wowhead-Variante
FLAVOR_DIRS = {
    "_forever_": "forever",
    "_retail_": "retail",
    "_classic_era_": "classic",
    "_anniversary_": "tbc",
    "_classic_": "mop",
}


@dataclass
class DataBlock:
    tag: str
    key: str
    download_time: int | None
    fields: list[str]
    rows: dict[int, dict[str, float]]


@dataclass
class TSMData:
    path: Path
    blocks: list[DataBlock] = field(default_factory=list)

    @property
    def realm_keys(self) -> list[str]:
        return sorted({b.key for b in self.blocks if "REGION" not in b.tag})

    @property
    def region_keys(self) -> list[str]:
        return sorted({b.key for b in self.blocks if "REGION" in b.tag})

    def merged(self, realm: str | None) -> dict[int, dict[str, float]]:
        """Fasst Realm- und Regionsdaten pro Item-ID zusammen."""
        realms = self.realm_keys
        if realm is None:
            if len(realms) > 1:
                raise ValueError(tr("Mehrere Realms in den TSM-Daten gefunden, bitte einen wählen: ") + ", ".join(realms))
            realm = realms[0] if realms else None
        elif realm not in realms:
            # unscharfer Treffer, z.B. "everlook" -> "Classic-Everlook"
            hits = [r for r in realms if realm.lower() in r.lower()]
            if len(hits) != 1:
                raise ValueError(tr("Realm '{realm}' nicht gefunden. Vorhanden: {realms}", realm=realm,
                                    realms=", ".join(realms)))
            realm = hits[0]
        prefix = realm.split("-")[0] if realm and "-" in realm else None
        # Regionsdaten: bevorzugt mit gleichem Präfix (z.B. Classic-EU zu Classic-Everlook). In Forever heißen
        # Realms nach Ruleset ("Normal-Alliance"), die Region aber "Forever-EU" - dann alle Regionsblöcke nehmen.
        def is_shared(b):
            return "REGION" in b.tag or ("COMMODITY" in b.tag and "NON_COMMODITY" not in b.tag)

        shared_keys = {b.key for b in self.blocks if is_shared(b)}
        if prefix and any(k.split("-")[0] == prefix for k in shared_keys):
            shared_ok = {k for k in shared_keys if k.split("-")[0] == prefix or "-" not in k}
        else:
            shared_ok = shared_keys

        out: dict[int, dict[str, float]] = {}
        for b in self.blocks:
            if is_shared(b):
                if b.key not in shared_ok:
                    continue
            elif b.key != realm:
                continue
            for item_id, values in b.rows.items():
                out.setdefault(item_id, {}).update(values)
        return out


B32_RE = re.compile(r"^-?[0-9A-V]+$")
HAS_B32_LETTER_RE = re.compile(r"[,{][0-9]*[A-V][0-9A-V]*[,}]")


def _parse_value(raw: str, base32: bool = False):
    raw = raw.strip()
    if not raw or raw == "nil":
        return None
    if raw[0] in "\"'":
        return raw[1:-1]
    if base32 and B32_RE.match(raw):
        return int(raw, 32)
    try:
        return int(raw)
    except ValueError:
        try:
            return float(raw)
        except ValueError:
            return raw


def _item_id(item_string) -> int | None:
    if isinstance(item_string, int):
        return item_string
    if isinstance(item_string, str):
        m = ITEM_RE.match(item_string)
        if m:
            return int(m.group(1))
        if item_string.isdigit():
            return int(item_string)
    return None  # Pets (p:...), Items mit Bonus-IDs usw.


def parse_block(tag: str, key: str, body: str) -> DataBlock | None:
    fm = FIELDS_RE.search(body)
    if not fm:
        return None
    fields = re.findall(r'"([^"]*)"', fm.group(1))
    dm = DATA_START_RE.search(body, fm.end())
    if not dm:
        dm = DATA_START_RE.search(body)
    if not dm or "itemString" not in fields:
        return None
    id_idx = fields.index("itemString")
    dt = DOWNLOAD_RE.search(body)
    # Neuere TSM-Versionen speichern Werte im 32er-System (0-9, A-V), z.B. "1P" = 57 Kupfer.
    # Die itemString-Spalte bleibt dezimal.
    base32 = bool(HAS_B32_LETTER_RE.search(body, dm.end()))
    scale = 1000 if base32 else 100
    rows: dict[int, dict[str, float]] = {}
    for rm in ROW_RE.finditer(body, dm.end()):
        parts = rm.group(1).split(",")
        if len(parts) < len(fields):
            continue
        item_id = _item_id(_parse_value(parts[id_idx]))
        if item_id is None:
            continue
        values = {}
        for i, name in enumerate(fields):
            if i == id_idx:
                continue
            v = _parse_value(parts[i], base32)
            if isinstance(v, (int, float)):
                values[name] = v / scale if name in SCALED_FIELDS else v
        rows[item_id] = values
    return DataBlock(tag, key, int(dt.group(1)) if dt else None, fields, rows)


def load_appdata(path: str | os.PathLike) -> TSMData:
    path = Path(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    data = TSMData(path)
    for m in LOADDATA_RE.finditer(text):
        tag, key, _, body = m.groups()
        if not tag.startswith("AUCTIONDB"):
            continue
        block = parse_block(tag, key, body)
        if block and block.rows:
            data.blocks.append(block)
    if not data.blocks:
        raise ValueError(tr("Keine Auktionsdaten in {path} gefunden. Läuft die TSM-Desktop-App und hat sie schon "
                            "synchronisiert?", path=path))
    return data


# ---------------------------------------------------------------- Pfadsuche

def _candidate_wow_roots() -> list[Path]:
    roots: list[Path] = []
    if sys.platform.startswith("win"):
        try:
            import winreg

            for hive, sub in [
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Blizzard Entertainment\World of Warcraft"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Blizzard Entertainment\World of Warcraft"),
            ]:
                try:
                    with winreg.OpenKey(hive, sub) as k:
                        p = Path(winreg.QueryValueEx(k, "InstallPath")[0])
                        roots.append(p.parent if p.name.startswith("_") else p)
                except OSError:
                    pass
        except ImportError:
            pass
        for drive in "CDEFG":
            roots += [
                Path(f"{drive}:/Program Files (x86)/World of Warcraft"),
                Path(f"{drive}:/Program Files/World of Warcraft"),
                Path(f"{drive}:/World of Warcraft"),
                Path(f"{drive}:/Games/World of Warcraft"),
            ]
    elif sys.platform == "darwin":
        roots.append(Path("/Applications/World of Warcraft"))
    else:
        home = Path.home()
        roots += [
            home / "Games/world-of-warcraft/drive_c/Program Files (x86)/World of Warcraft",
            home / "Games/battlenet/drive_c/Program Files (x86)/World of Warcraft",
            home / ".wine/drive_c/Program Files (x86)/World of Warcraft",
        ]
    return roots


def find_appdata(wow_path: str | None = None) -> list[tuple[Path, str]]:
    """Liefert [(Pfad zu AppData.lua, flavor)] aller gefundenen Installationen."""
    roots = [Path(wow_path)] if wow_path else _candidate_wow_roots()
    found = []
    for root in roots:
        # Nutzer kann auch direkt z.B. ".../_classic_era_" angeben
        flavor_dirs = [root] if root.name in FLAVOR_DIRS else [root / d for d in FLAVOR_DIRS]
        for fd in flavor_dirs:
            f = fd / "Interface" / "AddOns" / "TradeSkillMaster_AppHelper" / "AppData.lua"
            if f.is_file():
                found.append((f, FLAVOR_DIRS[fd.name]))
    return found
