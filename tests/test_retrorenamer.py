"""Selbsttest mit kuenstlichen ROMs und DATs (keine echten ROMs noetig).

Ausfuehren:  python tests/test_retrorenamer.py
"""
import array, hashlib, io, os, shutil, subprocess, sys, tempfile, zipfile, zlib

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT)
import i18n
i18n.set_language("de")
import retrorenamer as rn
import updater

base = tempfile.mkdtemp(prefix="retrorenamer_test_")
roms, dats = os.path.join(base, "roms"), os.path.join(base, "dats")
os.makedirs(os.path.join(roms, "sub")); os.makedirs(os.path.join(roms, "cd")); os.makedirs(dats)
seven = rn.find_7z()
sep = os.sep


def rnd(n, seed):
    out = bytearray(); h = seed.encode()
    while len(out) < n:
        h = hashlib.sha256(h).digest(); out += h
    return bytes(out[:n])


def h(b):
    return f"{zlib.crc32(b) & 0xffffffff:08x}", hashlib.sha1(b).hexdigest()


def w(name, data):
    open(os.path.join(roms, name), "wb").write(data)


def by_src(items, root=roms):
    return {os.path.relpath(it.src, root): it for it in items}


# ---------------------------------------------------------------- DATs
games = {
    "Super Mario Bros. (World)": ("Nintendo - NES", ".nes", rnd(40960, "smb")),
    "Zelda (USA)": ("Nintendo - SNES", ".sfc", rnd(1024 * 1024, "zelda")),
    "Sonic (World)": ("Sega - Mega Drive", ".md", rnd(512 * 1024, "sonic")),
    "Mario 64 (USA)": ("Nintendo - N64", ".z64", b"\x80\x37\x12\x40" + rnd(8 * 1024 * 1024 - 4, "m64")),
    "Pokemon Red (USA, Europe)": ("Nintendo - Game Boy", ".gb", rnd(65536, "pkmn")),
    "Tetris (World)": ("Nintendo - Game Boy", ".gb", rnd(32768, "tetris")),
    "Metroid Fusion (USA)": ("Nintendo - GBA", ".gba", rnd(100000, "mf")),
    "Seven (Japan)": ("Nintendo - GBA", ".gba", rnd(5000, "7z")),
    "CaseTest (USA)": ("Nintendo - GBA", ".gba", rnd(3000, "case")),
}
by_sys = {}
for g, (s, e, d) in games.items():
    by_sys.setdefault(s, []).append((g, e, d))

for s, lst in by_sys.items():
    if s == "Nintendo - Game Boy":  # ClrMamePro-Format
        txt = f'clrmamepro (\n\tname "{s}"\n)\n\n'
        for g, e, d in lst:
            c, sh = h(d)
            txt += (f'game (\n\tname "{g}"\n\tdescription "{g}"\n\trom ( name "{g}{e}" size {len(d)} '
                    f'crc {c.upper()} sha1 {sh.upper()} )\n)\n\n')
        open(os.path.join(dats, "gb.dat"), "w").write(txt)
        continue
    x = f'<?xml version="1.0"?>\n<datafile><header><name>{s}</name></header>\n'
    for g, e, d in lst:
        c, sh = h(d)
        x += (f'<game name="{g}"><description>{g}</description>'
              f'<rom name="{g}{e}" size="{len(d)}" crc="{c}" sha1="{sh}"/></game>\n')
    x += "</datafile>"
    if s == "Nintendo - SNES":  # DAT in einer ZIP
        with zipfile.ZipFile(os.path.join(dats, "pack.zip"), "w") as z:
            z.writestr("snes.dat", x)
    else:
        open(os.path.join(dats, s + ".dat"), "w", encoding="utf-8").write(x)

# Redump-artige DAT: zwei Regionen teilen sich einen identischen Audio-Track
T1_US, T1_EU, T2 = rnd(300000, "t1us"), rnd(300000, "t1eu"), rnd(200000, "audio")
cd_dat = '<?xml version="1.0"?>\n<datafile><header><name>Sony - PlayStation</name></header>\n'
for g, t1 in (("Disc Game (USA)", T1_US), ("Disc Game (Europe)", T1_EU)):
    cd_dat += f'<game name="{g}">'
    for n, d in ((f"{g} (Track 1).bin", t1), (f"{g} (Track 2).bin", T2)):
        c, sh = h(d)
        cd_dat += f'<rom name="{n}" size="{len(d)}" crc="{c}" sha1="{sh}"/>'
    cd_dat += f'<rom name="{g}.cue" size="10" crc="00000000" sha1="{"0" * 40}"/></game>\n'
open(os.path.join(dats, "psx.dat"), "w", encoding="utf-8").write(cd_dat + "</datafile>")

# ---------------------------------------------------------------- ROMs
G = {k: v[2] for k, v in games.items()}
w("smb.nes", b"NES\x1a" + b"\x02\x01" + bytes(10) + G["Super Mario Bros. (World)"])  # iNES-Header
w("zelda_copier.smc", bytes(512) + G["Zelda (USA)"])                                 # Kopierer-Header
body = G["Sonic (World)"]; smd = bytearray()
for i in range(0, len(body), 16384):
    blk = body[i:i + 16384]; smd += blk[1::2] + blk[0::2]
w("sonic.smd", bytes([0] * 8 + [0xAA, 0xBB] + [0] * 502) + bytes(smd))               # SMD interleaved
a = array.array("H", G["Mario 64 (USA)"]); a.byteswap(); w("m64.v64", a.tobytes())   # N64 .v64
w(os.path.join("sub", "track01.bin"), G["Pokemon Red (USA, Europe)"])                 # falsche Endung
w("Tetris (World).gb", G["Tetris (World)"])                                           # schon korrekt
w("tetris_copy.gb", G["Tetris (World)"])                                              # Duplikat
w("casetest (usa).gba", G["CaseTest (USA)"])                                          # nur Gross/Klein
w("sonic_copy.md", G["Sonic (World)"])                                                # .md = Mega Drive
w("homebrew.gba", rnd(4000, "unknown"))                                               # unbekannt
with zipfile.ZipFile(os.path.join(roms, "mf.zip"), "w") as z:
    z.writestr("metroid.gba", G["Metroid Fusion (USA)"]); z.writestr("readme.txt", "hi")
w("readme.txt", b"ignore me")
# CD-Image mit CUE und zwei Tracks
w(os.path.join("cd", "dg 1.bin"), T1_US)
w(os.path.join("cd", "dg 2.bin"), T2)
CUE = (b'FILE "dg 1.bin" BINARY\r\n  TRACK 01 MODE2/2352\r\n    INDEX 01 00:00:00\r\n'
       b'FILE "dg 2.bin" BINARY\r\n  TRACK 02 AUDIO\r\n    INDEX 01 00:00:00\r\n')
w(os.path.join("cd", "dg.cue"), CUE)
w(os.path.join("cd", "broken.cue"), b'FILE "missing.bin" BINARY\r\n  TRACK 01 MODE1/2352\r\n')
if seven:
    tmp7 = os.path.join(base, "tmp7")
    os.makedirs(tmp7)
    open(os.path.join(tmp7, "x.gba"), "wb").write(G["Seven (Japan)"])
    open(os.path.join(tmp7, "info.txt"), "wb").write(b"info")
    subprocess.run([seven, "a", os.path.join(roms, "weird.7z"), os.path.join(tmp7, "x.gba"),
                    os.path.join(tmp7, "info.txt")], capture_output=True)
    open(os.path.join(tmp7, "y.gb"), "wb").write(G["Tetris (World)"])
    subprocess.run([seven, "a", os.path.join(roms, "mixed.7z"), os.path.join(tmp7, "x.gba"),
                    os.path.join(tmp7, "y.gb")], capture_output=True)
else:
    print("Hinweis: 7-Zip nicht gefunden - .7z-Tests werden uebersprungen")


def snapshot():
    out = {}
    for dp, _, ns in os.walk(roms):
        for n in ns:
            p = os.path.join(dp, n)
            if n.startswith("retrorenamer_undo"):
                continue
            out[os.path.relpath(p, roms)] = (sorted(zipfile.ZipFile(p).namelist()) if n.endswith(".zip")
                                             else hashlib.sha1(open(p, "rb").read()).hexdigest())
    return out


# ---------------------------------------------------------------- Scan mit Sortieren
before = snapshot()
idx = rn.load_dats(dats)
expected_entries = len(games) + 6
assert len(idx) == expected_entries, len(idx)
assert len(rn.load_dats(dats)) == expected_entries  # zweiter Aufruf aus dem Cache

opts = rn.Options(sort_by_system=True, move_unknown=True, move_duplicates=True)
items = rn.scan(roms, idx, opts)
for it in items:
    print(f"{it.status_text:<10} {os.path.relpath(it.src, roms):<26} -> "
          f"{os.path.relpath(it.dst, roms) if it.dst else '':<50} {it.inner} | {it.note}")
st = by_src(items)
assert st["smb.nes"].status == rn.ST_RENAME
assert st["smb.nes"].dst.endswith(f"Nintendo - NES{sep}Super Mario Bros. (World).nes")
assert st["zelda_copier.smc"].dst.endswith("Zelda (USA).sfc")
assert st["sonic.smd"].dst.endswith("Sonic (World).smd")
assert st["sonic_copy.md"].dst.endswith("Sonic (World).md"), "Mega-Drive-.md wurde uebersprungen"
assert st["m64.v64"].dst.endswith("Mario 64 (USA).v64")
assert st[os.path.join("sub", "track01.bin")].dst.endswith(f"Nintendo - Game Boy{sep}Pokemon Red (USA, Europe).gb")
assert st["tetris_copy.gb"].status == rn.ST_DUP and rn.dup_dirname() in st["tetris_copy.gb"].dst
assert st["Tetris (World).gb"].status == rn.ST_RENAME  # wird in den System-Ordner verschoben
assert st["homebrew.gba"].status == rn.ST_UNKNOWN and rn.unknown_dirname() in st["homebrew.gba"].dst
assert st["mf.zip"].dst.endswith("Metroid Fusion (USA).zip")
assert st["mf.zip"].inner == [("metroid.gba", "Metroid Fusion (USA).gba")]
cue = st[os.path.join("cd", "dg.cue")]
assert cue.status == rn.ST_RENAME and cue.game == "Disc Game (USA)", (cue.status, cue.game, cue.note)
assert cue.dst.endswith(f"Sony - PlayStation{sep}Disc Game (USA).cue")
assert [os.path.basename(c[2]) for c in cue.companions] == ["Disc Game (USA) (Track 1).bin",
                                                             "Disc Game (USA) (Track 2).bin"]
assert os.path.join("cd", "dg 1.bin") not in st, "Tracks einer CUE duerfen nicht einzeln erscheinen"
assert st[os.path.join("cd", "broken.cue")].status == rn.ST_ERROR
if seven:
    assert st["weird.7z"].dst.endswith("Seven (Japan).7z"), st["weird.7z"].note
    assert st["mixed.7z"].status == rn.ST_MIXED, st["mixed.7z"].status

undo_path, errors = rn.apply_plan(items, roms)
assert errors == 0
after = snapshot()
assert after[os.path.join("Nintendo - GBA", "Metroid Fusion (USA).zip")] == ["Metroid Fusion (USA).gba", "readme.txt"]
assert not any("_tmp" in k for k in after)
new_cue = open(os.path.join(roms, "Sony - PlayStation", "Disc Game (USA).cue"), "rb").read()
assert b'FILE "Disc Game (USA) (Track 1).bin" BINARY\r\n' in new_cue and b"dg 2.bin" not in new_cue

# Zweiter Scan: alles muss OK sein (Sonderordner werden ignoriert)
items2 = rn.scan(roms, idx, opts)
bad = [(i.src, i.status) for i in items2 if i.status not in (rn.ST_OK, rn.ST_ERROR, rn.ST_MIXED)]
assert not bad, bad

# Undo stellt den Ursprungszustand exakt wieder her (inkl. CUE-Inhalt)
assert rn.undo(undo_path) == 0
assert snapshot() == before, "Undo hat den Ursprungszustand nicht wiederhergestellt"

# ---------------------------------------------------------------- Ohne Sortieren, Gross/Kleinschreibung
items3 = rn.scan(roms, idx, rn.Options(workers=1))
st3 = by_src(items3)
assert st3["casetest (usa).gba"].status == rn.ST_RENAME
assert st3["Tetris (World).gb"].status == rn.ST_OK
rn.apply_plan(items3, roms)
assert "CaseTest (USA).gba" in os.listdir(roms)

# ---------------------------------------------------------------- Grosse Dateien werden gestreamt
big = os.path.join(base, "big")
os.makedirs(big)
with zipfile.ZipFile(os.path.join(big, "big.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("a.gba", G["Metroid Fusion (USA)"])
shutil.copyfile(os.path.join(roms, "zelda_copier.smc") if os.path.exists(os.path.join(roms, "zelda_copier.smc"))
                else os.path.join(roms, "Zelda (USA).sfc"), os.path.join(big, "z.sfc"))
old_big = rn.BIG_FILE
rn.BIG_FILE = 10_000
try:
    st_big = by_src(rn.scan(big, idx, rn.Options()), big)
    assert st_big["big.zip"].game == "Metroid Fusion (USA)", st_big["big.zip"].note
    rn.apply_plan(list(st_big.values()), big)
    with zipfile.ZipFile(os.path.join(big, "Metroid Fusion (USA).zip")) as z:
        assert z.read("Metroid Fusion (USA).gba") == G["Metroid Fusion (USA)"]
finally:
    rn.BIG_FILE = old_big

# ---------------------------------------------------------------- Englisch
utf8_env = dict(os.environ, PYTHONIOENCODING="utf-8")  # Windows nutzt bei Umleitung sonst cp1252
i18n.set_language("en")
assert rn.status_text(rn.ST_RENAME) == "RENAME" and rn.dup_dirname() == "_Duplicates"
r = subprocess.run([sys.executable, os.path.join(PROJECT, "retrorenamer.py"), roms, "--dats", dats, "--lang", "en"],
                   capture_output=True, text=True, encoding="utf-8", env=utf8_env)
assert r.returncode == 0, r.stderr
assert "Summary:" in r.stdout and "DUPLICATE" in r.stdout, r.stdout[-500:]
i18n.set_language("de")
r = subprocess.run([sys.executable, os.path.join(PROJECT, "retrorenamer.py"), roms, "--dats", dats, "--lang", "de"],
                   capture_output=True, text=True, encoding="utf-8", env=utf8_env)
assert r.returncode == 0 and "Zusammenfassung:" in r.stdout, r.stderr

# ---------------------------------------------------------------- Updater
assert updater.is_newer("1.0.1", "1.0.0") and updater.is_newer("v1.10.0", "1.9.9")
assert not updater.is_newer("1.0.0", "1.0.0") and not updater.is_newer("0.9", "1.0.0")
app = os.path.join(base, "app")
os.makedirs(os.path.join(app, "dats"))
open(os.path.join(app, "retrorenamer.py"), "w").write("alt")
open(os.path.join(app, "dats", "meine.dat"), "w").write("bleibt")
open(os.path.join(app, "retrorenamer_settings.json"), "w").write("bleibt")
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("phillhf-RetroRenamer-abc123/retrorenamer.py", "neu")
    z.writestr("phillhf-RetroRenamer-abc123/docs/screenshot.png", "bild")
    z.writestr("phillhf-RetroRenamer-abc123/dats/README.md", "readme")
    z.writestr("phillhf-RetroRenamer-abc123/dats/meine.dat", "UEBERSCHRIEBEN")
    z.writestr("phillhf-RetroRenamer-abc123/retrorenamer_settings.json", "UEBERSCHRIEBEN")
updater.install_from_zip(buf.getvalue(), app)
assert open(os.path.join(app, "retrorenamer.py")).read() == "neu"
assert os.path.exists(os.path.join(app, "docs", "screenshot.png"))
assert open(os.path.join(app, "dats", "meine.dat")).read() == "bleibt"
assert open(os.path.join(app, "retrorenamer_settings.json")).read() == "bleibt"
bad_zip = io.BytesIO()
with zipfile.ZipFile(bad_zip, "w") as z:
    z.writestr("x-y-z/irgendwas.txt", "kein RetroRenamer")
try:
    updater.install_from_zip(bad_zip.getvalue(), app)
    raise AssertionError("Ungueltiges Update-Paket wurde akzeptiert")
except RuntimeError:
    pass
# EXE-Austausch
exe = os.path.join(app, "RetroRenamer.exe")
open(exe, "wb").write(b"MZ" + b"alt" * 50000)
updater.replace_executable(b"MZ" + b"neu" * 50000, exe)
assert open(exe, "rb").read()[:5] == b"MZneu" and os.path.exists(exe + ".old")
updater.cleanup_old_executables(exe)
assert not os.path.exists(exe + ".old")
try:
    updater.replace_executable(b"<html>kein exe</html>", exe)
    raise AssertionError("Ungueltige EXE wurde akzeptiert")
except RuntimeError:
    pass
assert open(exe, "rb").read()[:5] == b"MZneu"

# Release-Dateien und Update-Weg (Installer / EXE / Quellcode)
rel = updater.parse_release({"tag_name": "v9.9.9", "zipball_url": "zip", "body": "", "assets": [
    {"name": "RetroRenamer.exe", "browser_download_url": "exe"},
    {"name": "RetroRenamer-Setup-9.9.9.exe", "browser_download_url": "setup"}]})
assert (rel["version"], rel["exe_url"], rel["setup_url"]) == ("9.9.9", "exe", "setup"), rel
setup_dir, plain_dir = os.path.join(base, "inst_setup"), os.path.join(base, "inst_plain")
os.makedirs(setup_dir); os.makedirs(plain_dir)
open(os.path.join(setup_dir, "unins000.exe"), "wb").write(b"MZ")
assert updater.installed_by_setup(setup_dir) and not updater.installed_by_setup(plain_dir)
assert updater.update_method(rel, frozen=True, app_dir=setup_dir) == "setup"
assert updater.update_method(rel, frozen=True, app_dir=plain_dir) == "exe"
assert updater.update_method(rel, frozen=False, app_dir=setup_dir) == "zip"
no_setup = dict(rel, setup_url=None)
assert updater.update_method(no_setup, frozen=True, app_dir=setup_dir) == "exe"   # Rueckfall auf die EXE
assert updater.update_method(dict(rel, setup_url=None, exe_url=None), frozen=True, app_dir=plain_dir) is None
try:
    updater.run_setup(b"<html>kein Installer</html>")
    raise AssertionError("Ungueltiger Installer wurde gestartet")
except RuntimeError:
    pass

# ---------------------------------------------------------------- Redump-Download (ohne Internet, simuliert)
import datfetch
sample = ('<table><tr><td>Konami Twinkle</td><td></td><td></td></tr>'
          '<tr><td>Namco &middot; Sega &middot; Nintendo Triforce</td><td><a href="/cues/trf/">Cuesheets</a></td>'
          '<td><a href="/datfile/trf/">Datfile</a></td></tr>'
          '<tr><td>Sony PlayStation</td><td><a href="/cues/psx/">Cuesheets</a></td><td><a href="/datfile/psx/">Datfile</a>'
          '</td><td></td><td><a href="/datfile/psx-bios/">BIOS Datfile</a></td></tr></table>')
assert datfetch.parse_systems(sample) == [("trf", "Namco · Sega · Nintendo Triforce"), ("psx", "Sony PlayStation")]
rd = os.path.join(base, "redump_dats")
os.makedirs(rd)
open(os.path.join(rd, "Sony - PlayStation - Datfile (10900) (2026-01-01 00-00-00).zip"), "wb").write(b"alt")
open(os.path.join(rd, "eigene.dat"), "wb").write(b"bleibt")
zbuf = io.BytesIO()
with zipfile.ZipFile(zbuf, "w") as z:
    z.writestr("Sony - PlayStation.dat", cd_dat + "</datafile>")
calls = []


def fake_get(url, timeout=60):
    calls.append(url)
    if url.endswith("/datfile/psx/"):
        return zbuf.getvalue(), {"Content-Disposition":
                                 'attachment; filename="Sony - PlayStation - Datfile (10914) (2026-06-15 11-55-46).zip"'}
    if url.endswith("/datfile/kaputt/"):
        return b"<html>Fehler</html>", {}
    raise OSError("offline")


real_get = datfetch._get
datfetch._get = fake_get
try:
    res = datfetch.download_systems(["psx", "kaputt"], rd, pause=0)
    assert res[0][1] == "Sony - PlayStation - Datfile (10914) (2026-06-15 11-55-46).zip" and not res[0][2], res
    assert res[1][1] is None and res[1][2], res
    assert sorted(os.listdir(rd)) == ["Sony - PlayStation - Datfile (10914) (2026-06-15 11-55-46).zip", "eigene.dat"]
    assert datfetch.download_system("psx", rd)[1] is True  # unveraendert -> "schon aktuell"
    systems, live = datfetch.list_systems()                 # offline -> eingebaute Liste
    assert not live and ("psx", "Sony PlayStation") in systems
    assert len(rn.load_dats(rd, log=lambda m: None)) == 6   # geladene ZIP ist als DAT nutzbar
finally:
    datfetch._get = real_get
assert all(c.startswith("http://redump.org/") for c in calls), calls

# ---------------------------------------------------------------- Frontend-Export (ohne Netz)
import frontends, json
fe_out = os.path.join(base, "fe")
fe_roms = os.path.join(base, "ferom"); os.makedirs(fe_roms)
open(os.path.join(fe_roms, "Tetris (World).gb"), "wb").write(b"gb")
open(os.path.join(fe_roms, "Crash & Co (USA).cue"), "wb").write(b"cue")
open(os.path.join(fe_roms, "Crash & Co (USA) (Track 1).bin"), "wb").write(b"bin")
fe_items = [
    rn.PlanItem(src=os.path.join(fe_roms, "Tetris (World).gb"), status="OK", system="Nintendo - Game Boy", game="Tetris (World)"),
    rn.PlanItem(src=os.path.join(fe_roms, "Crash & Co (USA).cue"), kind="CUE", status="OK", system="Sony - PlayStation",
                game="Crash & Co (USA)", companions=[[os.path.join(fe_roms, "Crash & Co (USA) (Track 1).bin"), "", ""]]),
    rn.PlanItem(src=os.path.join(fe_roms, "x.gb"), status="RENAME", system="Nintendo - Game Boy", game="X (World)"),
]
PNG = bytes([137]) + b"PNG" + bytes([13, 10, 26, 10]) + b"0" * 20
asked = []
def fake_fetch(url, timeout=30):
    asked.append(url)
    return PNG if "Tetris" in url and "raw.githubusercontent.com" in url else None
assert frontends.lr_name("Crash & Co: 2") == "Crash _ Co_ 2"
assert frontends.es_folder("Sony - PlayStation") == "psx" and frontends.es_folder("Nintendo - Game Boy (Headered)") == "gb"
assert frontends.es_folder("Unbekannt - Ding") is None
assert frontends.thumb_urls("Sony - PlayStation", "A & B (USA)", "boxart")[0].startswith(
    "https://raw.githubusercontent.com/libretro-thumbnails/Sony_-_PlayStation/master/Named_Boxarts/A%20_%20B%20")
res = frontends.export(fe_items, "retroarch", fe_out, ["boxart"], log=lambda m: None, fetch=fake_fetch)
assert res["games"] == 2 and res["skipped"] == 1 and res["ok"] == 1 and res["missing"] == 1, res
pl = json.load(open(os.path.join(fe_out, "playlists", "Nintendo - Game Boy.lpl"), encoding="utf-8"))
assert pl["items"][0]["label"] == "Tetris (World)" and pl["items"][0]["db_name"] == "Nintendo - Game Boy.lpl", pl
assert os.path.isfile(os.path.join(fe_out, "thumbnails", "Nintendo - Game Boy", "Named_Boxarts", "Tetris (World).png"))
res = frontends.export(fe_items, "retroarch", fe_out, ["boxart"], log=lambda m: None, fetch=fake_fetch)
assert res["have"] == 1 and len(json.load(open(os.path.join(fe_out, "playlists", "Nintendo - Game Boy.lpl")))["items"]) == 1
sd = os.path.join(base, "sd")
res = frontends.export(fe_items, "es", sd, ["boxart", "snap"], log=lambda m: None, fetch=fake_fetch)
assert os.path.isfile(os.path.join(sd, "gb", "Tetris (World).gb")) and os.path.isfile(os.path.join(sd, "psx", "Crash & Co (USA) (Track 1).bin"))
import xml.etree.ElementTree as ET
gl = ET.parse(os.path.join(sd, "gb", "gamelist.xml")).getroot().find("game")
assert gl.findtext("path") == "./Tetris (World).gb" and gl.findtext("name") == "Tetris (World)" and gl.findtext("image") == "./images/Tetris (World).png"
frontends.export(fe_items, "es", sd, ["boxart"], log=lambda m: None, fetch=fake_fetch)
assert len(ET.parse(os.path.join(sd, "gb", "gamelist.xml")).getroot().findall("game")) == 1
pg = os.path.join(base, "peg")
frontends.export(fe_items, "pegasus", pg, ["boxart"], log=lambda m: None, fetch=fake_fetch)
txt = open(os.path.join(pg, "Nintendo - Game Boy", "metadata.pegasus.txt"), encoding="utf-8").read()
assert "collection: Nintendo - Game Boy" in txt and "assets.boxFront: media/boxFront/Tetris (World).png" in txt, txt
assert frontends.export([], "retroarch", fe_out)["games"] == 0

# ---------------------------------------------------------------- GUI darf keine Tk-Interna ueberschreiben
try:
    import tkinter
    import retrorenamer_gui
    allowed = {"report_callback_exception"}
    clash = {n for n in vars(retrorenamer_gui.App) if not n.startswith("__")} & set(dir(tkinter.Tk)) - allowed
    assert not clash, f"GUI ueberschreibt Tkinter-Methoden: {clash}"
except ImportError:
    print("Hinweis: tkinter nicht verfuegbar - GUI-Pruefung uebersprungen")

shutil.rmtree(base, ignore_errors=True)
print("\nALLE TESTS OK")
