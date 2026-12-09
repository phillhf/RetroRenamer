"""Frontend-Export: Cover laden und Listen fuer RetroArch, EmulationStation (ArkOS/R36) und Pegasus anlegen.

Die Cover kommen aus dem libretro-thumbnails-Projekt. Dort heissen die Bilder genau wie die
No-Intro-/Redump-Spiele - deshalb passt es, nachdem RetroRenamer die Dateien umbenannt hat.
Exportiert werden nur Dateien, die bereits den richtigen Namen tragen (Status OK).
"""

import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

from i18n import tr

RETROARCH, EMULATIONSTATION, PEGASUS = "retroarch", "es", "pegasus"
FRONTENDS = (RETROARCH, EMULATIONSTATION, PEGASUS)
KINDS = {"boxart": "Named_Boxarts", "snap": "Named_Snaps", "title": "Named_Titles"}
PEGASUS_ASSET = {"boxart": "boxFront", "snap": "screenshot", "title": "titlescreen"}
ES_DIR = {"boxart": "images", "snap": "snaps", "title": "titles"}
THREADS = 4

# libretro ersetzt diese Zeichen in Dateinamen durch "_"
_LR_BAD = re.compile(r'[&*/:`<>?\\|]')
_ES_SYSTEMS = {
    "Nintendo - Nintendo Entertainment System": "nes",
    "Nintendo - Family Computer Disk System": "fds",
    "Nintendo - Super Nintendo Entertainment System": "snes",
    "Nintendo - Game Boy": "gb",
    "Nintendo - Game Boy Color": "gbc",
    "Nintendo - Game Boy Advance": "gba",
    "Nintendo - Nintendo 64": "n64",
    "Nintendo - Nintendo DS": "nds",
    "Nintendo - Virtual Boy": "virtualboy",
    "Nintendo - Pokemon Mini": "pokemini",
    "Nintendo - Nintendo GameCube": "gc",
    "Nintendo - Wii": "wii",
    "Sega - Master System - Mark III": "mastersystem",
    "Sega - Mega Drive - Genesis": "megadrive",
    "Sega - Game Gear": "gamegear",
    "Sega - SG-1000 - SC-3000": "sg-1000",
    "Sega - 32X": "sega32x",
    "Sega - Dreamcast": "dreamcast",
    "Sega - Saturn": "saturn",
    "Sega - Mega-CD - Sega CD": "segacd",
    "Sega - Mega CD & Sega CD": "segacd",
    "Sony - PlayStation": "psx",
    "Sony - PlayStation 2": "ps2",
    "Sony - PlayStation Portable": "psp",
    "NEC - PC Engine - TurboGrafx-16": "pcengine",
    "NEC - PC Engine SuperGrafx": "pcengine",
    "NEC - PC Engine CD & TurboGrafx CD": "pcenginecd",
    "Atari - Atari 2600": "atari2600",
    "Atari - 2600": "atari2600",
    "Atari - Atari 5200": "atari5200",
    "Atari - 5200": "atari5200",
    "Atari - Atari 7800": "atari7800",
    "Atari - 7800": "atari7800",
    "Atari - Atari Lynx": "atarilynx",
    "Atari - Lynx": "atarilynx",
    "Atari - Atari Jaguar": "atarijaguar",
    "Atari - Jaguar": "atarijaguar",
    "Bandai - WonderSwan": "wonderswan",
    "Bandai - WonderSwan Color": "wonderswancolor",
    "SNK - NeoGeo Pocket": "ngp",
    "SNK - Neo Geo Pocket": "ngp",
    "SNK - NeoGeo Pocket Color": "ngpc",
    "SNK - Neo Geo Pocket Color": "ngpc",
    "SNK - Neo Geo CD": "neogeocd",
    "Coleco - ColecoVision": "coleco",
    "Mattel - Intellivision": "intellivision",
    "GCE - Vectrex": "vectrex",
    "Microsoft - MSX": "msx",
    "Microsoft - MSX2": "msx2",
    "Commodore - Commodore 64": "c64",
    "Commodore - 64": "c64",
    "Commodore - Amiga": "amiga",
    "Panasonic - 3DO Interactive Multiplayer": "3do",
    "Magnavox - Odyssey 2": "odyssey2",
}


def _norm(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


_ES_LOOKUP = {_norm(k): v for k, v in _ES_SYSTEMS.items()}


def es_folder(system):
    """ArkOS-Ordnername fuer ein DAT-System oder None."""
    base = re.sub(r"\s*\([^)]*\)\s*$", "", system)
    return _ES_LOOKUP.get(_norm(base))


def lr_name(name):
    """Name so, wie libretro-thumbnails ihn in Dateinamen schreibt."""
    return _LR_BAD.sub("_", name)


def thumb_urls(system, game, kind):
    s, g = lr_name(system), lr_name(game)
    path = f"{KINDS[kind]}/{urllib.parse.quote(g)}.png"
    return [
        f"https://raw.githubusercontent.com/libretro-thumbnails/{urllib.parse.quote(s.replace(' ', '_'))}/master/{path}",
        f"https://thumbnails.libretro.com/{urllib.parse.quote(s)}/{path}",
    ]


def _user_agent():
    try:
        from retrorenamer import VERSION
    except Exception:
        VERSION = "?"
    return f"RetroRenamer/{VERSION} (+https://github.com/phillhf/RetroRenamer)"


def fetch_bytes(url, timeout=30):
    """Laedt eine Datei. None bei 'nicht gefunden'."""
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent()})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as ex:
        if ex.code in (403, 404):
            return None
        raise


def download_image(system, game, kind, target, fetch=fetch_bytes):
    """'have' (lag schon da), 'ok' oder 'missing'."""
    if os.path.isfile(target) and os.path.getsize(target) > 0:
        return "have"
    for url in thumb_urls(system, game, kind):
        data = fetch(url)
        if data and data[:8] == b"\x89PNG\r\n\x1a\n":
            os.makedirs(os.path.dirname(target), exist_ok=True)
            tmp = target + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, target)
            return "ok"
    return "missing"


class Game:
    def __init__(self, system, game, files):
        self.system, self.game, self.files = system, game, files

    @property
    def rom(self):
        return self.files[0]


def collect_games(items):
    """Spiele aus einem Scan: nur Dateien mit bereits korrektem Namen. Gibt (spiele, uebersprungen) zurueck."""
    games, seen, skipped = [], set(), 0
    for it in items:
        if it.status != "OK" or not it.system or not it.game:
            if it.system and it.game:
                skipped += 1
            continue
        key = (it.system, it.game)
        if key in seen:
            continue
        seen.add(key)
        files = [it.src] + [c[0] for c in it.companions]
        games.append(Game(it.system, it.game, files))
    return games, skipped


def _by_system(games):
    out = {}
    for g in games:
        out.setdefault(g.system, []).append(g)
    return out


def _safe(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "_"


def _download_all(jobs, progress, log, fetch):
    """jobs: [(system, game, kind, target)] -> Zaehler und Satz fehlender (system, game, kind)."""
    stats = {"ok": 0, "have": 0, "missing": 0, "error": 0}
    missing = set()

    def work(job):
        system, game, kind, target = job
        try:
            return job, download_image(system, game, kind, target, fetch)
        except Exception:
            return job, "error"
    with ThreadPoolExecutor(THREADS) as pool:
        for i, (job, res) in enumerate(pool.map(work, jobs), 1):
            stats[res] += 1
            if res in ("missing", "error"):
                missing.add((job[0], job[1], job[2]))
            if progress:
                progress(i, len(jobs), tr("fe.progress_cover", game=job[1]))
    return stats, missing


# --------------------------------------------------------------------------
# RetroArch
# --------------------------------------------------------------------------

def _export_retroarch(games, out_dir, kinds, progress, log, fetch, copy_roms):
    pl_dir = os.path.join(out_dir, "playlists")
    os.makedirs(pl_dir, exist_ok=True)
    jobs = []
    for system, lst in _by_system(games).items():
        name = lr_name(system)
        pl_path = os.path.join(pl_dir, name + ".lpl")
        data = {"version": "1.5", "default_core_path": "", "default_core_name": "", "label_display_mode": 0,
                "right_thumbnail_mode": 0, "left_thumbnail_mode": 0, "sort_mode": 0, "items": []}
        if os.path.isfile(pl_path):
            try:
                with open(pl_path, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, ValueError):
                pass
        existing = {it.get("path"): it for it in data.get("items", [])}
        for g in lst:
            path = os.path.abspath(g.rom)
            old = existing.get(path, {})
            existing[path] = {"path": path, "label": g.game, "core_path": old.get("core_path", "DETECT"),
                              "core_name": old.get("core_name", "DETECT"), "crc32": old.get("crc32", "DETECT"),
                              "db_name": name + ".lpl"}
            for kind in kinds:
                jobs.append((system, g.game, kind,
                             os.path.join(out_dir, "thumbnails", name, KINDS[kind], lr_name(g.game) + ".png")))
        data["items"] = sorted(existing.values(), key=lambda x: x.get("label", "").lower())
        with open(pl_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        log(tr("fe.playlist", name=name, n=len(lst)))
    return jobs


# --------------------------------------------------------------------------
# EmulationStation (ArkOS / R36)
# --------------------------------------------------------------------------

def _copy_files(files, dest_dir):
    os.makedirs(dest_dir, exist_ok=True)
    first = None
    for src in files:
        dst = os.path.join(dest_dir, os.path.basename(src))
        first = first or dst
        try:
            if os.path.samefile(src, dst):
                continue
        except OSError:
            pass
        if os.path.isfile(dst) and os.path.getsize(dst) == os.path.getsize(src):
            continue
        shutil.copy2(src, dst + ".part")
        os.replace(dst + ".part", dst)
    return first


def _export_es(games, out_dir, kinds, progress, log, fetch, copy_roms):
    jobs = []
    unsupported = set()
    for system, lst in _by_system(games).items():
        folder = es_folder(system)
        if not folder:
            unsupported.add(system)
            continue
        sys_dir = os.path.join(out_dir, folder)
        gl_path = os.path.join(sys_dir, "gamelist.xml")
        os.makedirs(sys_dir, exist_ok=True)
        root = ET.Element("gameList")
        if os.path.isfile(gl_path):
            try:
                root = ET.parse(gl_path).getroot()
            except ET.ParseError:
                pass
        by_path = {(el.findtext("path") or ""): el for el in root.findall("game")}
        for n, g in enumerate(lst, 1):
            if copy_roms:
                rom = _copy_files(g.files, sys_dir)
                if progress:
                    progress(n, len(lst), tr("fe.progress_copy", game=g.game))
            else:
                rom = g.rom
            rel = "./" + os.path.basename(rom) if os.path.dirname(os.path.abspath(rom)) == os.path.abspath(sys_dir) \
                else os.path.abspath(rom)
            el = by_path.get(rel)
            if el is None:
                el = ET.SubElement(root, "game")
                ET.SubElement(el, "path").text = rel
                by_path[rel] = el
            for tag, text in (("name", g.game),):
                child = el.find(tag)
                if child is None:
                    child = ET.SubElement(el, tag)
                child.text = text
            for kind in kinds:
                fname = _safe(g.game) + ".png"
                jobs.append((system, g.game, kind, os.path.join(sys_dir, ES_DIR[kind], fname)))
                tag = {"boxart": "image", "snap": "thumbnail", "title": "marquee"}[kind]
                child = el.find(tag)
                if child is None:
                    child = ET.SubElement(el, tag)
                child.text = f"./{ES_DIR[kind]}/{fname}"
        if hasattr(ET, "indent"):
            ET.indent(root)
        ET.ElementTree(root).write(gl_path, encoding="utf-8", xml_declaration=True)
        log(tr("fe.gamelist", folder=folder, n=len(lst)))
    for s in sorted(unsupported):
        log(tr("fe.es_unsupported", system=s))
    return jobs


# --------------------------------------------------------------------------
# Pegasus
# --------------------------------------------------------------------------

def _export_pegasus(games, out_dir, kinds, progress, log, fetch, copy_roms):
    jobs = []
    for system, lst in _by_system(games).items():
        sys_dir = os.path.join(out_dir, _safe(system))
        os.makedirs(sys_dir, exist_ok=True)
        lines = [f"collection: {system}", ""]
        for g in sorted(lst, key=lambda x: x.game.lower()):
            lines.append(f"game: {g.game}")
            lines.append(f"file: {os.path.abspath(g.rom)}")
            for kind in kinds:
                fname = _safe(g.game) + ".png"
                rel = f"media/{PEGASUS_ASSET[kind]}/{fname}"
                lines.append(f"assets.{PEGASUS_ASSET[kind]}: {rel}")
                jobs.append((system, g.game, kind, os.path.join(sys_dir, "media", PEGASUS_ASSET[kind], fname)))
            lines.append("")
        with open(os.path.join(sys_dir, "metadata.pegasus.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        log(tr("fe.pegasus", name=system, n=len(lst)))
    return jobs


_EXPORTERS = {RETROARCH: _export_retroarch, EMULATIONSTATION: _export_es, PEGASUS: _export_pegasus}


def export(items, frontend, out_dir, kinds=("boxart",), copy_roms=True, progress=None, log=print, fetch=fetch_bytes):
    """Legt Listen fuer das Frontend an und laedt die Cover. Gibt ein Ergebnis-Woerterbuch zurueck."""
    if frontend not in _EXPORTERS:
        raise ValueError(frontend)
    games, skipped = collect_games(items)
    if not games:
        return {"games": 0, "skipped": skipped, "ok": 0, "have": 0, "missing": 0, "error": 0, "missing_list": []}
    os.makedirs(out_dir, exist_ok=True)
    jobs = _EXPORTERS[frontend](games, out_dir, tuple(kinds), progress, log, fetch, copy_roms)
    stats, missing = _download_all(jobs, progress, log, fetch)
    stats.update(games=len(games), skipped=skipped, missing_list=sorted(missing))
    return stats
