"""Lädt die ForeverDB (github.com/foreverfraddons/forever-db, GPL-3.0) aus den GitHub-Releases herunter.

Die Releases enthalten fertige Addon-Ordner:
    forever.zip       -> ForeverDB/        (alle Tabellen, Droplisten gekürzt)
    forever_full.zip  -> ForeverDB_Full/   (ungekürzte Drop-/Spawnlisten)
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

from .i18n import tr

RELEASE_URL = "https://github.com/foreverfraddons/forever-db/releases/latest/download/{asset}"
ASSETS = [("forever.zip", "ForeverDB"), ("forever_full.zip", "ForeverDB_Full")]
USER_AGENT = "tsm-farmfinder"


class DownloadError(Exception):
    pass


def app_dir() -> Path:
    return Path.home() / ".tsm-farmfinder"


def default_db_dir() -> Path:
    return app_dir() / "foreverdb"


def downloaded_db() -> Path | None:
    p = default_db_dir() / "ForeverDB"
    return p if (p / "ForeverDB.toc").is_file() else None


def db_info(folder: str | Path | None) -> dict:
    """Version und Alter einer ForeverDB (aus der .toc bzw. download.json)."""
    info = {"path": None, "version": None, "full": False, "downloaded": None}
    if not folder:
        return info
    folder = Path(folder)
    toc = folder / "ForeverDB.toc"
    if not toc.is_file():
        return info
    info["path"] = str(folder)
    for line in toc.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("## Version:"):
            info["version"] = line.split(":", 1)[1].strip()
    info["full"] = (folder.parent / "ForeverDB_Full" / "ForeverDB_Full.toc").is_file()
    meta = folder.parent / "download.json"
    if meta.is_file():
        try:
            info["downloaded"] = json.loads(meta.read_text(encoding="utf-8")).get("time")
        except (OSError, ValueError):
            pass
    return info


def _fetch(url: str, target: Path, progress=None, label: str = "") -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as r, open(target, "wb") as out:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = r.read(256 * 1024)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(label, done, total)
    except OSError as e:
        raise DownloadError(tr("Download fehlgeschlagen ({url}): {err}", url=url, err=e)) from e


def _safe_extract(zip_path: Path, folder: str, dest: Path) -> None:
    """Entpackt nur Einträge unterhalb von <folder>/ und verhindert Pfade außerhalb von dest."""
    try:
        z = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as e:
        raise DownloadError(tr("{name} ist keine gültige Zip-Datei", name=zip_path.name)) from e
    root = dest.resolve()
    count = 0
    with z:
        for info in z.infolist():
            name = info.filename.replace("\\", "/")
            if not name.startswith(folder + "/") or name.endswith("/"):
                continue
            target = (dest / name).resolve()
            if root not in target.parents:
                raise DownloadError(tr("Ungültiger Pfad im Archiv: {name}", name=name))
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)
            count += 1
    if not (dest / folder / f"{folder}.toc").is_file():
        raise DownloadError(tr("{name} enthält keinen Ordner {folder}/ mit .toc ({count} Dateien)", name=zip_path.name, folder=folder, count=count))


def download_foreverdb(dest: str | Path | None = None, full: bool = True, progress=None) -> Path:
    """Lädt ForeverDB (+ ForeverDB_Full) herunter und ersetzt eine vorhandene Kopie erst, wenn alles geklappt hat.

    progress(label, bytes_done, bytes_total) wird während des Downloads aufgerufen.
    Gibt den Pfad zum Ordner ForeverDB zurück.
    """
    dest = Path(dest or default_db_dir())
    dest.mkdir(parents=True, exist_ok=True)
    assets = ASSETS if full else ASSETS[:1]
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        tmp = Path(tmp)
        staged = tmp / "staged"
        staged.mkdir()
        for asset, folder in assets:
            zip_path = tmp / asset
            _fetch(RELEASE_URL.format(asset=asset), zip_path, progress, asset)
            _safe_extract(zip_path, folder, staged)
        for _, folder in assets:
            final = dest / folder
            old = dest / f"{folder}.old"
            if old.exists():
                shutil.rmtree(old)
            if final.exists():
                final.rename(old)
            (staged / folder).rename(final)
            if old.exists():
                shutil.rmtree(old, ignore_errors=True)
    (dest / "download.json").write_text(json.dumps({"time": time.time(), "source": RELEASE_URL}), encoding="utf-8")
    return dest / "ForeverDB"
