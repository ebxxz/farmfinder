"""Holt und parst Drop-/Sammelquellen von Wowhead (mit lokalem Cache).

Wowhead hat keine offizielle API. Die Item-Seiten enthalten aber die Tabellen
("Dropped by", "Skinned from", "Gathered from" ...) als JavaScript:

    new Listview({"template":"npc","id":"dropped-by", ..., "data":[{"id":..,"name":..,
        "minlevel":..,"maxlevel":..,"location":[zoneId],"count":..,"outof":..}, ...]});
"""
from __future__ import annotations

import gzip
import html as htmllib
import json
import re
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

FLAVOR_PREFIX = {
    "forever": "forever",
    "retail": "",
    "classic": "classic",
    "tbc": "tbc",
    "wotlk": "wotlk",
    "cata": "cata",
    "mop": "mop-classic",
}

# Listview-ID -> (Art der Quelle, Methode)
LISTVIEWS = {
    "dropped-by": ("npc", "drop"),
    "skinned-from": ("npc", "skinning"),
    "pickpocketed-from": ("npc", "pickpocket"),
    "gathered-from-object": ("object", "herbalism"),
    "herbed-from-object": ("object", "herbalism"),
    "mined-from-object": ("object", "mining"),
    "fished-in": ("zone", "fishing"),
}

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

CACHE_VERSION = 2


class WowheadError(Exception):
    pass


class WowheadBlocked(WowheadError):
    """Wowhead verweigert automatisierte Abrufe – weitere Anfragen sind sinnlos."""


# ------------------------------------------------------------------ Parsing

def _match_bracket(text: str, start: int) -> int:
    """Index der zu text[start] ('[' oder '{') passenden schließenden Klammer."""
    open_ch = text[start]
    close_ch = {"[": "]", "{": "}"}[open_ch]
    depth = 0
    i = start
    in_str = None
    n = len(text)
    while i < n:
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
        elif c in "\"'":
            in_str = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _loose_json(s: str):
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    # JS-Objektliteral -> JSON (unquoted keys, single quotes, trailing commas)
    s2 = re.sub(r"([{,]\s*)([A-Za-z_$][\w$]*)\s*:", r'\1"\2":', s)
    s2 = re.sub(r"'((?:[^'\\]|\\.)*)'", lambda m: json.dumps(m.group(1)), s2)
    s2 = re.sub(r",\s*([\]}])", r"\1", s2)
    s2 = s2.replace("undefined", "null")
    return json.loads(s2)


def extract_listviews(page: str) -> list[tuple[str, list]]:
    """Gibt [(listview_id, data_array)] aller Listviews einer Seite zurück."""
    out = []
    for m in re.finditer(r"new\s+Listview\s*\(\s*\{", page):
        obj_start = m.end() - 1
        obj_end = _match_bracket(page, obj_start)
        if obj_end < 0:
            continue
        obj = page[obj_start : obj_end + 1]
        dm = re.search(r"""["']?data["']?\s*:\s*\[""", obj)
        if not dm:
            continue
        arr_start = dm.end() - 1
        arr_end = _match_bracket(obj, arr_start)
        if arr_end < 0:
            continue
        head = obj[:arr_start] + obj[arr_end + 1 :]
        im = re.search(r"""["']?\bid["']?\s*:\s*["']([\w-]+)["']""", head)
        if not im:
            continue
        try:
            data = _loose_json(obj[arr_start : arr_end + 1])
        except (json.JSONDecodeError, ValueError):
            continue
        out.append((im.group(1), data))
    return out


def _page_title(page: str) -> str | None:
    m = re.search(r'<meta property="og:title" content="([^"]+)"', page)
    if not m:
        m = re.search(r"<title>([^<]+)</title>", page)
    if not m:
        return None
    title = htmllib.unescape(m.group(1))
    return re.split(r"\s+-\s+", title)[0].strip()


def parse_item_page(page: str, item_id: int) -> dict:
    name = None
    m = re.search(r'"%d"\s*:\s*\{[^{}]*?"name_[a-z]{4}"\s*:\s*"((?:[^"\\]|\\.)*)"' % item_id, page)
    if m:
        name = json.loads('"%s"' % m.group(1))
    name = name or _page_title(page) or f"Item {item_id}"

    sources = []
    for lv_id, data in extract_listviews(page):
        if lv_id not in LISTVIEWS or not isinstance(data, list):
            continue
        kind, method = LISTVIEWS[lv_id]
        for e in data:
            if not isinstance(e, dict):
                continue
            chance = _chance(e)
            if chance is None:
                continue
            src = {
                "kind": kind,
                "method": method,
                "id": e.get("id"),
                "name": e.get("name") or e.get("displayName") or "?",
                "chance": chance,
            }
            if kind == "zone":
                src["zones"] = [e.get("id")]
            else:
                loc = e.get("location") or []
                src["zones"] = [z for z in loc if isinstance(z, int) and z > 0]
            if kind == "npc":
                src["minlevel"] = _int(e.get("minlevel"))
                src["maxlevel"] = _int(e.get("maxlevel"))
                src["classification"] = _int(e.get("classification")) or 0
            sources.append(src)
    return {"id": item_id, "name": name, "sources": sources}


def parse_zone_page(page: str, zone_id: int) -> dict:
    name = _page_title(page) or f"Zone {zone_id}"
    lo = hi = None
    m = re.search(
        r"Level(?:\s*range)?:\s*(?:\[[^\]]*\]|<[^>]*>|\s)*(\d+)(?:\[[^\]]*\]|<[^>]*>|\s)*-(?:\[[^\]]*\]|<[^>]*>|\s)*(\d+)",
        page,
    )
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
    return {"id": zone_id, "name": name, "minlevel": lo, "maxlevel": hi}


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _chance(e: dict) -> float | None:
    count, outof = e.get("count"), e.get("outof")
    if isinstance(count, (int, float)) and isinstance(outof, (int, float)) and count > 0 and outof > 0:
        return min(count / outof, 5.0)
    pct = e.get("percent")
    if isinstance(pct, (int, float)) and pct > 0:
        return pct / 100
    return None


# ------------------------------------------------------------------ Client

class Wowhead:
    def __init__(
        self,
        flavor: str = "forever",
        locale: str = "en",
        cache_dir: str | Path | None = None,
        cache_days: float = 30,
        delay: float = 1.5,
        offline: bool = False,
        verbose: bool = True,
    ):
        if flavor not in FLAVOR_PREFIX:
            raise ValueError(f"Unbekannte Version '{flavor}'. Möglich: {', '.join(FLAVOR_PREFIX)}")
        self.flavor = flavor
        self.locale = locale
        self.cache_dir = Path(cache_dir or Path.home() / ".tsm-farmfinder" / "cache") / f"{flavor}-{locale}"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_seconds = cache_days * 86400
        self.delay = delay
        self.offline = offline
        self.verbose = verbose
        self._last_request = 0.0
        self.requests_made = 0

    def url(self, kind: str, obj_id: int) -> str:
        parts = ["https://www.wowhead.com"]
        if FLAVOR_PREFIX[self.flavor]:
            parts.append(FLAVOR_PREFIX[self.flavor])
        if self.locale and self.locale != "en":
            parts.append(self.locale)
        return "/".join(parts) + f"/{kind}={obj_id}"

    # -- cache
    def _cache_path(self, kind: str, obj_id: int) -> Path:
        return self.cache_dir / f"{kind}_{obj_id}.json"

    def _cache_get(self, kind: str, obj_id: int, any_age: bool = False):
        p = self._cache_path(kind, obj_id)
        if not p.is_file():
            return None
        try:
            entry = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if entry.get("v") != CACHE_VERSION:
            return None
        if not any_age and time.time() - entry.get("ts", 0) > self.cache_seconds:
            return None
        return entry["data"]

    def _cache_put(self, kind: str, obj_id: int, data) -> None:
        entry = {"v": CACHE_VERSION, "ts": time.time(), "data": data}
        self._cache_path(kind, obj_id).write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    def is_cached(self, kind: str, obj_id: int) -> bool:
        return self._cache_get(kind, obj_id) is not None

    # -- http
    def _fetch(self, url: str) -> str | None:
        wait = self._last_request + self.delay - time.time()
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml",
                "Accept-Encoding": "gzip, deflate",
                "Accept-Language": "en-US,en;q=0.8,de;q=0.6",
            },
        )
        for attempt in range(4):
            self._last_request = time.time()
            self.requests_made += 1
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    raw = r.read()
                    enc = r.headers.get("Content-Encoding", "")
                    if enc == "gzip":
                        raw = gzip.decompress(raw)
                    elif enc == "deflate":
                        raw = zlib.decompress(raw)
                    return raw.decode("utf-8", errors="replace")
            except urllib.error.HTTPError as e:
                if e.code == 404:
                    return None
                if e.code in (429, 500, 502, 503, 504):
                    time.sleep(5 * (attempt + 1))
                    continue
                if e.code == 403:
                    raise WowheadBlocked(
                        "Wowhead blockiert automatisierte Abrufe (HTTP 403). Bereits gecachte Daten "
                        "werden weiter genutzt."
                    ) from e
                raise WowheadError(f"HTTP {e.code} bei {url}") from e
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                if attempt == 3:
                    raise WowheadError(f"Netzwerkfehler bei {url}: {e}") from e
                time.sleep(3 * (attempt + 1))
        raise WowheadError(f"Wowhead antwortet nicht: {url}")

    def _get(self, kind: str, obj_id: int, parser):
        cached = self._cache_get(kind, obj_id)
        if cached is not None:
            return cached
        if self.offline:
            return self._cache_get(kind, obj_id, any_age=True)
        page = self._fetch(self.url(kind, obj_id))
        data = parser(page, obj_id) if page else None
        if data is None:
            data = {"id": obj_id, "missing": True}
        self._cache_put(kind, obj_id, data)
        return data

    def item(self, item_id: int) -> dict | None:
        d = self._get("item", item_id, parse_item_page)
        return None if not d or d.get("missing") else d

    def zone(self, zone_id: int) -> dict:
        d = self._get("zone", zone_id, parse_zone_page)
        if not d or d.get("missing"):
            return {"id": zone_id, "name": f"Zone {zone_id}", "minlevel": None, "maxlevel": None}
        return d
