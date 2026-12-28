#!/usr/bin/env python3
"""remaster.py: the game's own textures enlarged by a neural network on a video card, and its models refined, as mods.

Made for a Windows PC with an NVIDIA card; start it with remaster.bat beside it (it makes a Python environment of its own
and installs what is needed), or by hand:

    python remaster.py                              a menu: a table of the parts, what is written already, what to make next
    python remaster.py status                       the same table and nothing else
    python remaster.py trial                        the hero's first suit and a few textures of other parts: a small mod
                                                    and a picture to judge by
    python remaster.py textures --parts cars        the textures of the parts named
    python remaster.py models --parts hero,weapons  the models of the parts named, with more triangles
    python remaster.py all --parts cars             both
    python remaster.py scan                         counts the game's textures and models and says what a build would take
    python remaster.py setup                        installs the libraries and downloads the network (about 3 GB from
                                                    pytorch.org, 140 MB)

The work is divided into parts, and each part is a mod of its own, so it can be made on another day and switched on and
off alone:

    player (also: hero)   the hero                 textures and models      "Remaster textures: the hero", "Remaster models: the hero"
    characters            everybody else           textures and models
    weapons               weapons                  textures and models
    items                 things picked up         textures and models
    cars                  cars                     textures and models
    objects               objects of the world     textures and models
    openworld             the open world           textures
    places                the other places         textures
    effects               effects                  textures, only when named

    --parts A,B       which parts (also: all, world = openworld and places, heroes = player and characters). Without it:
                      every part but the effects for textures; the hero, the characters and the weapons for models
    --hours N         stop by itself after N hours; the same command carries on another time
    --profile NAME    balanced (default): the hero, characters, weapons, items and cars four times larger, the objects and
                      the world two times; max: everything four times larger
    --max-side N      no texture grows over this side (default 4096); a texture that would is enlarged two times, or left
    --match TEXT      only textures or models whose path in the game has this text (several with commas)
    --limit N         stop after N textures (a test)
    --game DIR        the game's folder (the one with DP.exe); found by itself beside the script or in Steam's libraries
    --work DIR        the tool's own folder for its lists, the network and the trial picture (default: remaster_work beside it)
    --model FILE      another network: a .safetensors file of a 4x model that spandrel reads
    --tile N          the side of the pieces a texture is given to the network in (default 256; less for a card short of memory)
    --batch N         how many pieces at a time (default: found by trying)
    --fast            shorter number formats on the card, each only when it gives the same picture in a trial at the start
    --torch-build B   which PyTorch build `setup` installs (default cu128, for CUDA 12.8)
    --cpu             the network on the processor: hundreds of times slower, for a test of the tool
    --again           write again what is written already;  --yes: no questions (little disk space, installing outside remaster.bat)

Everything is read straight from your own copy of the game (DP.exe and UPDATA\\_FLINK\\DPSERIAL.001..003); nothing of the game
is unpacked to the disk and the game's files are not changed. The mods are written into UltimateFix\\mods; switch them on in
the F10 menu. Nothing of the game is in this repository, and a pack built with this tool is made of the game's pictures and
models: whether and how to share one is for you to decide.

Textures. The network is 4x-PBRify_UpscalerV4 by Kim2091 (the DAT2 architecture, licence CC0, trained to restore game
textures and their DXT compression), run through spandrel on PyTorch. The file is downloaded from its release on GitHub and
its SHA-256 is checked against the one written below; only the .safetensors form is taken, which holds numbers and no code.
What is done to each texture is what texpack.py does (its head tells why): textures are told apart by the hash the mod
looks replacements up by, colour under full transparency is filled in, the picture is padded by wrapping round, the
network's result is reduced when a smaller scale is asked, the large-scale colour of the original is put back, transparency
is enlarged by ordinary resampling, every smaller level is written, DXT1 or DXT5 as the original. Left as the game has
them: normal maps, cube maps, textures that are not DXT-compressed, the interface (its groups, the language folders, the
map pictures, every texture with a side that is not a power of two, and every texture the interface shares with the
world), debug and light pictures, and, unless named with --parts, the effects. A texture that several parts share goes
to one of them, the first in the table above.

Memory. The game is a 32-bit program and keeps a copy of every texture in its own 4 GB of address space. A texture four
times larger takes sixteen times the memory. That is why the world is enlarged two times by default and why every part is
a mod of its own: the heaviest can be switched off alone when the game runs out of memory. `--profile max` has not been
run in the game by anybody.

Models. No network makes them: `xmd.py smooth` does (a subdivision surface that keeps hard edges, see
docs/technical/14-models.md). The hero's models are refined at two levels (16 times the triangles), the others at one (4
times). A model the tool cannot refine is left as the game has it. The mod takes at most 2048 game files from all mods
together, so the tool stops at 1900 models; the world's own models are not touched.

A run that was stopped (Ctrl+C, --hours, a power cut) is carried on by starting the same command again: what is written
stays. Mods written by the first version of this tool ("Remaster characters", "Remaster world", "Remaster models") are
moved into the mods by part at the next start.
"""
import argparse, collections, hashlib, io, json, os, shutil, signal, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dpserial, xpc  # noqa: E402

WEIGHTS_NAME = "4x-PBRify_UpscalerV4.safetensors"
WEIGHTS_URL = "https://github.com/Kim2091/Kim2091-Models/releases/download/4x-PBRify_UpscalerV4/" + WEIGHTS_NAME
WEIGHTS_SIZE = 139793020
WEIGHTS_SHA256 = "a00fa50116895a9b766aeb012edad0a14d66f3afda65539efc0f6fc28c991ba2"
TORCH_INDEX = "https://download.pytorch.org/whl/"
TORCH_BUILD = "cu128"   # CUDA 12.8: the first build that knows the RTX 50 cards
LIBS = ["spandrel>=0.4.1,<0.5", "safetensors", "numpy", "Pillow>=11.2"]

UI_FOLDERS = {"MENU", "PROFILE", "CLEAR", "TITLE", "CREDIT", "MESSAGE", "COCKPIT", "SCENE", "FONT", "CONTINUE", "GAMEOVER",
              "LOADING", "MINIGAME", "RANKING"}
# The parts the work is divided into: key, what the lists call it, the name in mod folders, how many levels its models are
# refined at (0: its models are not touched).
PARTS = [("player", "the hero", "hero", 2), ("characters", "other characters", "characters", 1), ("weapons", "weapons", "weapons", 1),
         ("items", "items", "items", 1), ("cars", "cars", "cars", 1), ("objects", "objects", "objects", 1),
         ("openworld", "the open world", "open_world", 0), ("places", "the other places", "places", 0), ("effects", "effects", "effects", 0)]
PART_KEYS = [x[0] for x in PARTS]
PART_TITLES = dict((x[0], x[1]) for x in PARTS)
PART_FOLDERS = dict((x[0], x[2]) for x in PARTS)
MODEL_LEVELS = dict((x[0], x[3]) for x in PARTS if x[3])
ALIASES = {"hero": ["player"], "heroes": ["player", "characters"], "character": ["characters"], "weapon": ["weapons"], "item": ["items"],
           "car": ["cars"], "auto": ["cars"], "object": ["objects"], "world": ["openworld", "places"], "town": ["openworld"],
           "open_world": ["openworld"], "place": ["places"], "effect": ["effects"]}
# a texture used in several places takes the first of these that any of its places has
CLASS_ORDER = ["interface", "effects", "player", "characters", "weapons", "items", "cars", "objects", "openworld", "places", "other"]
PROFILES = {"balanced": {"player": 4, "characters": 4, "weapons": 4, "items": 4, "cars": 4, "objects": 2, "openworld": 2, "places": 2, "effects": 2},
            "max": dict((k, 4) for k in PART_KEYS)}
DEFAULT_GROUPS = [k for k in PART_KEYS if k != "effects"]
DEFAULT_SETS = ["player", "characters", "weapons"]
MAX_MODEL_FILES = 1900   # the mod takes 2048 game files from all mods together
OLD_TEXTURE_MODS = ["Remaster_characters", "Remaster_world"]   # the first version of this tool wrote these two
OLD_MODEL_MOD = "Remaster_models"
OVERLAP = 16


def texture_mod(part):
    return "Remaster_textures_" + PART_FOLDERS[part]


def model_mod(part):
    return "Remaster_models_" + PART_FOLDERS[part]


def mod_title(folder):
    """The name a mod's folder has in the game's list."""
    if folder == "Remaster_trial":
        return "Remaster trial"
    for key in PART_KEYS:
        if folder == texture_mod(key):
            return "Remaster textures: " + PART_TITLES[key]
        if folder == model_mod(key):
            return "Remaster models: " + PART_TITLES[key]
    return folder.replace("_", " ")


def parse_parts(text, default, allowed, everything=None, option="--parts"):
    """The parts named in a list like "cars,weapons" (also "all", "world", "hero"...), in the tool's own order.
    `everything` is what "all" stands for (all that is allowed when not given)."""
    if not text:
        return list(default)
    picked = set()
    for word in text.replace(" ", ",").split(","):
        word = word.strip().lower()
        if not word:
            continue
        keys = list(everything or allowed) if word == "all" else ALIASES.get(word, [word])
        for k in keys:
            if k not in allowed:
                raise SystemExit("%s: %s is not one of %s" % (option, word, ", ".join(list(allowed) + ["all"])))
            picked.add(k)
    return [k for k in PART_KEYS if k in picked]


def place_class(name):
    """What a file of the game is, by its path in the archives."""
    p = name.upper().replace("\\", "/").split("/")
    if p[0] != "UPDATA" or len(p) < 3:
        return "interface"   # UPDATA_EU: the languages' pictures
    g = p[1]
    if g == "CHARA":
        s = p[2]
        if s == "01_PL":
            return "player"
        if s == "08_IT":
            return "items"
        if s == "09_WP":
            return "weapons"
        if s[:2] in ("02", "03", "04", "05", "06", "07"):
            return "characters"
        return "other"
    if g == "CHARA_FIELD":
        return "characters"
    if g == "BG":
        if p[2] == "SMAP":
            return "interface"   # the map's pictures
        return "openworld" if p[2] == "00" else "places"
    if g == "OBJECT":
        return "cars" if p[2] == "03_OCA" else "objects"
    if g == "EFFECT":
        return "effects"
    if g in UI_FOLDERS:
        return "interface"
    return "other"


def digest_of(data):
    return hashlib.blake2b(data, digest_size=12).hexdigest()


def tile_grid(h, w, tile, ov=OVERLAP):
    """How a picture of h x w is cut for the network: (tile height, tile width, rows, columns, row step, column step)."""
    def one(n):
        whole = -(-(n + 2 * ov) // 16) * 16
        if whole <= tile:
            return whole, 1, whole - 2 * ov
        step = tile - 2 * ov
        return tile, -(-n // step), step
    th, ny, sh = one(h)
    tw, nx, sw = one(w)
    return th, tw, ny, nx, sh, sw


def work_pixels(h, w, tile):
    th, tw, ny, nx, _, _ = tile_grid(h, w, tile)
    return th * tw * ny * nx


# ---- the game's folder ----
def is_game(d):
    return bool(d) and os.path.isfile(os.path.join(d, "DP.exe")) and os.path.isdir(os.path.join(d, "UPDATA"))


def steam_libraries():
    out = []
    if os.name != "nt":
        return out
    try:
        import winreg
        for root, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
            try:
                with winreg.OpenKey(root, key) as k:
                    for value in ("SteamPath", "InstallPath"):
                        try:
                            out.append(winreg.QueryValueEx(k, value)[0])
                        except OSError:
                            pass
            except OSError:
                pass
    except ImportError:
        pass
    libs = []
    for s in out:
        s = os.path.normpath(s)
        if s not in libs:
            libs.append(s)
        vdf = os.path.join(s, "steamapps", "libraryfolders.vdf")
        if os.path.isfile(vdf):
            try:
                for line in open(vdf, encoding="utf-8", errors="replace"):
                    parts = line.strip().split('"')
                    if len(parts) >= 5 and parts[1] == "path":
                        p = os.path.normpath(parts[3].replace("\\\\", "\\"))
                        if p not in libs:
                            libs.append(p)
            except OSError:
                pass
    return libs


def find_game(given):
    if given:
        if not is_game(given):
            raise SystemExit("%s: DP.exe and the UPDATA folder are not there" % given)
        return os.path.abspath(given)
    d = HERE
    for _ in range(6):
        if is_game(d):
            return d
        d = os.path.dirname(d)
    for lib in steam_libraries():
        common = os.path.join(lib, "steamapps", "common")
        if os.path.isdir(common):
            for fn in sorted(os.listdir(common)):
                if is_game(os.path.join(common, fn)):
                    return os.path.join(common, fn)
    if sys.stdin and sys.stdin.isatty():
        while True:
            d = input("The game's folder (the one with DP.exe): ").strip().strip('"')
            if is_game(d):
                return os.path.abspath(d)
            print("  DP.exe and the UPDATA folder are not there")
    raise SystemExit("the game's folder was not found: give it with --game DIR")


def find_archives(game):
    for d in (os.path.join(game, "UPDATA", "_FLINK"), game, os.path.join(game, "UPDATA")):
        if os.path.isdir(d) and any(fn.lower() == "dpserial.001" for fn in os.listdir(d)):
            return d
    raise SystemExit("DPSerial.001 was not found under %s" % game)


class Game:
    def __init__(self, a):
        self.dir = find_game(a.game)
        self.exe = a.exe or os.path.join(self.dir, "DP.exe")
        self.arch = a.arch or find_archives(self.dir)
        self.work = os.path.abspath(a.work or os.path.join(HERE, "remaster_work"))
        os.makedirs(self.work, exist_ok=True)
        self.mods = os.path.abspath(a.out) if a.out else os.path.join(self.dir, "UltimateFix", "mods")
        self.recs = dpserial.load_index(dpserial.Exe(self.exe))
        packs = sum(1 for r in self.recs if r.name.upper().endswith(".XPC"))
        if packs < 1000:
            raise SystemExit("%s is not a build of the game this tool knows (its list of files was not found)" % self.exe)
        st = os.stat(self.exe)
        self.key = [st.st_size, int(st.st_mtime)] + [os.path.getsize(dpserial.arch_path(self.arch, n)) for n in range(3)]

    def files(self, ext):
        return [r for r in self.recs if r.name.upper().endswith(ext) and not dpserial.is_missing(r) and not dpserial.is_dir(r)]


# ---- worker processes (no video card here: they read, hash, pack and write) ----
_W = {}


def w_init(exe, arch):
    signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl+C is the main program's to handle
    _W["recs"] = dpserial.load_index(dpserial.Exe(exe))
    _W["arch"] = arch


def w_scan(idx):
    """Every texture of one pack: (index, [(slot, name, width, height, format, levels, bytes, digest)], error)."""
    try:
        out = []
        for slot, name, dds in xpc.textures_of(dpserial.read_rec(_W["recs"][idx], _W["arch"])):
            info = xpc.dds_info(dds)
            if info:
                out.append((slot, name, info[0], info[1], info[2], info[3], len(dds), digest_of(dds)))
        return idx, out, None
    except (Exception, SystemExit) as e:
        return idx, [], repr(e)


def w_prepare(job):
    """job: (digest, record, slot, name, folder of the result, hash when known, write again). Returns (digest, "ok", hash, RGB, alpha or None, filled),
    (digest, "have", hash) when the result is written already, (digest, "skip", hash, why) or (digest, "err", text)."""
    dig = job[0]
    try:
        import numpy as np
        from PIL import Image
        import texpack
        dds = None
        for slot, _, d in xpc.textures_of(dpserial.read_rec(_W["recs"][job[1]], _W["arch"])):
            if slot == job[2]:
                dds = d
                break
        if dds is None or digest_of(dds) != dig:
            return dig, "err", "the archive does not hold this texture any more: run `scan --again`"
        h = job[5] if job[5] is not None else xpc.sfh(dds)
        if not job[6] and os.path.exists(os.path.join(job[4], "%08x.dds" % h)):
            return dig, "have", h
        if texpack.is_normal_map(dds, job[3], np):
            return dig, "skip", h, "normal map"
        im = Image.open(io.BytesIO(dds))
        im.load()
        rgba = np.asarray(im.convert("RGBA"))
        rgb, alpha = rgba[..., :3], rgba[..., 3]
        has_alpha = bool((alpha < 254).any())
        filled = False
        if has_alpha:
            f = rgb.astype(np.float32) / 255.0
            g = texpack.fill_under_transparent(f, alpha.astype(np.float32) / 255.0, np)
            if g is not f:
                rgb = (np.clip(g, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
                filled = True
        return dig, "ok", h, np.ascontiguousarray(rgb), (np.ascontiguousarray(alpha) if has_alpha else None), filled
    except (Exception, SystemExit) as e:
        return dig, "err", repr(e)


def w_finish(h, rgb, alpha, big4, scale, folder):
    """The network's picture (four times the original) made into the mod's file. Returns (hash, bytes, format, error)."""
    try:
        import numpy as np
        import texpack
        src = rgb.astype(np.float32) / 255.0
        big = big4.astype(np.float32) / 255.0
        del big4
        hh, ww = src.shape[:2]
        size = (ww * scale, hh * scale)
        if scale != 4:
            big = texpack.resize(big, size, np)
        # the original's large-scale colour back: what the result lost or gained when seen at the original's size
        low = texpack.resize(big, (ww, hh), np)
        big += texpack.resize(src - low, size, np)
        np.clip(big, 0.0, 1.0, out=big)
        if alpha is not None:
            a = np.clip(texpack.resize((alpha.astype(np.float32) / 255.0)[..., None], size, np)[..., 0], 0.0, 1.0)
        else:
            a = np.ones((hh * scale, ww * scale), np.float32)
        out = np.empty((hh * scale, ww * scale, 4), np.uint8)
        out[..., :3] = big * 255.0 + 0.5
        out[..., 3] = a * 255.0 + 0.5
        del big, a
        data = texpack.write_dds(texpack.mip_chain(out, np), alpha is not None)
        target = os.path.join(folder, "%08x.dds" % h)
        with open(target + ".part", "wb") as f:   # a stopped run leaves no half-written texture under its final name
            f.write(data)
        os.replace(target + ".part", target)
        return h, len(data), "DXT5" if alpha is not None else "DXT1", None
    except (Exception, SystemExit) as e:
        return h, 0, "", repr(e)


def w_model(job):
    """job: (record, levels, file of the result). Returns (record, "ok" | "left", ...)."""
    idx, levels, target = job
    try:
        import xmd
        data = dpserial.read_rec(_W["recs"][idx], _W["arch"])
        why = "not refined"
        for lv in range(levels, 0, -1):
            try:
                new, meshes, before, after, off, held = xmd.smooth_data(data, lv)
            except xmd.XmdError as e:
                why = str(e)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target + ".part", "wb") as f:
                f.write(new)
            os.replace(target + ".part", target)
            return idx, "ok", lv, before, after, len(new)
        return idx, "left", why
    except (Exception, SystemExit) as e:
        return idx, "left", repr(e)


def make_pool(game, workers=None):
    from concurrent.futures import ProcessPoolExecutor
    n = workers or max(2, min(12, (os.cpu_count() or 4) - 2))
    return ProcessPoolExecutor(n, initializer=w_init, initargs=(game.exe, game.arch)), n


# ---- the list of the game's textures ----
def inventory(game, again=False, quiet=False):
    """digest -> {name, w, h, fmt, mips, bytes, rec, slot, pack, cls, recs}; kept in the work folder between runs.
    rec, slot and pack are the first place the texture lies in, recs every pack that has it."""
    path = os.path.join(game.work, "inventory.json")
    if not again and os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                kept = json.load(f)
            if kept.get("key") == game.key and kept.get("version") == 3:
                return classify(game, kept["textures"])
        except (ValueError, OSError):
            pass
    packs = game.files(".XPC")
    if not quiet:
        print("reading %d texture packs from the game's archives..." % len(packs), flush=True)
    t0 = time.time()
    tex, bad = {}, 0
    pool, _ = make_pool(game)
    with pool:
        for idx, found, err in pool.map(w_scan, [r.idx for r in packs], chunksize=16):
            if err:
                bad += 1
                continue
            for slot, name, w, h, fmt, mips, size, dig in found:
                t = tex.get(dig)
                if t is None:
                    tex[dig] = {"name": name, "w": w, "h": h, "fmt": fmt, "mips": mips, "bytes": size, "rec": idx, "slot": slot,
                                "pack": game.recs[idx].name, "recs": [idx]}
                elif idx not in t["recs"]:
                    t["recs"].append(idx)
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump({"version": 3, "key": game.key, "textures": tex}, f)
    os.replace(path + ".part", path)
    if not quiet:
        print("  %d different textures in %d packs, %.0f s%s" % (len(tex), len(packs), time.time() - t0,
                                                               ("; %d packs are not in the format the game reads now (debug leftovers)" % bad) if bad else ""))
    return classify(game, tex)


def classify(game, tex):
    """Gives every texture its kind: the first in CLASS_ORDER among the kinds of the packs that hold it."""
    kind = {}
    for t in tex.values():
        best = len(CLASS_ORDER) - 1
        for i in t["recs"]:
            c = kind.get(i)
            if c is None:
                c = kind[i] = CLASS_ORDER.index(place_class(game.recs[i].name))
            best = min(best, c)
        t["cls"] = CLASS_ORDER[best]
    return tex


def matches(game, t, texts):
    """Whether the texture's name or the path of any pack that has it holds one of the texts."""
    return any(m in t["name"].upper() or any(m in game.recs[i].name.upper() for i in t["recs"]) for m in texts)


def known_left(game):
    """Textures an earlier run looked into and left as they are (a normal map told by its content): digest -> why.
    Without this list a part with one of them would never count as finished."""
    work = getattr(game, "work", None)
    return load_json(os.path.join(work, "left.json")) if work else {}


def card_speed(game, tuned=None):
    """Pixels a second to count the time left with: the speed measured on a trial piece (tuned, or the one kept from the
    last start) times what the last long run really made of it, the work around the network included. None: not measured."""
    work = getattr(game, "work", None)
    d = load_json(os.path.join(work, "speed.json")) if work else {}
    speed = tuned or d.get("speed")
    if not speed:
        return None
    f = d.get("factor", 1.0)
    return speed * (f if isinstance(f, (int, float)) and 0.3 <= f <= 1.1 else 1.0)


def fit_factor(net_px, seconds, tuned):
    """What a run made of the measured speed (1.0: exactly it); None when the run was too short to tell."""
    if net_px < 20e6 or seconds < 60 or not tuned:
        return None
    return min(1.1, max(0.3, net_px / seconds / tuned))


def plan(game, tex, a):
    """What to enlarge and how: ([(digest, texture, scale)], {why left: count})."""
    scales = PROFILES[a.profile]
    seen = known_left(game)
    groups = parse_parts(getattr(a, "parts", None) or a.groups, DEFAULT_GROUPS, PART_KEYS, DEFAULT_GROUPS)
    match = [m.strip().upper() for m in a.match.split(",") if m.strip()] if a.match else None
    jobs, left = [], collections.Counter()
    for dig in sorted(tex):
        t = tex[dig]
        if match and not matches(game, t, match):
            continue
        w, h, cls = t["w"], t["h"], t["cls"]
        if cls == "interface":
            why = "interface"
        elif cls == "other":
            why = "debug, light and fixed pictures"
        elif cls not in groups:
            why = "part not asked for (%s)" % cls
        elif "cube" in t["fmt"]:
            why = "cube map"
        elif not t["fmt"].startswith("DXT"):
            why = "not DXT-compressed"
        elif w & (w - 1) or h & (h - 1):
            why = "a side is not a power of two (interface atlases)"
        elif min(w, h) < a.min_side:
            why = "smaller than %d" % a.min_side
        elif t["name"].upper().split(".")[0].endswith("_N"):
            why = "normal map"
        elif dig in seen:
            why = str(seen[dig])
        else:
            s = scales[cls]
            while s > 1 and max(w, h) * s > a.max_side:
                s //= 2
            why = None if s > 1 else "as large as --max-side already"
        if why:
            left[why] += 1
        else:
            jobs.append((dig, t, s))
    return jobs, left


def estimate(jobs, tile):
    px = sum(work_pixels(t["h"], t["w"], tile) for _, t, _ in jobs)
    out = sum(t["w"] * t["h"] * s * s * (0.5 if t["fmt"] == "DXT1" else 1.0) * 1.34 for _, t, s in jobs)
    return px, out


def say_plan(jobs, left, tile):
    by = collections.defaultdict(lambda: [0, 0, 0.0, 0.0])
    for _, t, s in jobs:
        b = by[(t["cls"], s)]
        b[0] += 1
        b[1] += t["bytes"]
        b[2] += t["w"] * t["h"] / 1e6
        b[3] += t["w"] * t["h"] * s * s * (0.5 if t["fmt"] == "DXT1" else 1.0) * 1.34
    print("to enlarge: %d textures" % len(jobs))
    for (cls, s), b in sorted(by.items(), key=lambda kv: CLASS_ORDER.index(kv[0][0])):
        print("  %-11s x%d: %5d textures, %7.1f megapixels, %6.0f MB -> about %6.0f MB" % (cls, s, b[0], b[2], b[1] / 1048576.0, b[3] / 1048576.0))
    for why, n in sorted(left.items(), key=lambda kv: -kv[1]):
        print("  left as the game has them: %5d, %s" % (n, why))
    px, out = estimate(jobs, tile)
    print("  through the network: %.0f megapixels; on the disk: about %.2f GB" % (px / 1e6, out / 2.0 ** 30))
    return px, out


# ---- the network ----
def have(module):
    import importlib.util
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def in_env():
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def pip(args):
    print("  pip install %s" % " ".join(args), flush=True)
    return subprocess.call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check"] + args) == 0


def cmd_setup(a, game=None):
    """Installs what is missing and downloads the network. Returns the path of the network's file."""
    need_torch = not (have("torch") and have("torchvision"))
    need_libs = [x for x, m in zip(LIBS, ("spandrel", "safetensors", "numpy", "PIL")) if not have(m)]
    if need_torch or need_libs:
        if not in_env() and not a.yes:
            raise SystemExit("libraries are missing (%s). Start remaster.bat, which keeps them in a folder of its own, or give --yes "
                             "to install them into this Python." % ", ".join((["torch", "torchvision"] if need_torch else []) + need_libs))
        if need_torch:
            build = "cpu" if a.cpu else a.torch_build
            print("installing PyTorch (%s) from pytorch.org: about 3 GB, once" % build)
            if not pip(["torch", "torchvision", "--index-url", TORCH_INDEX + build]):
                raise SystemExit("PyTorch could not be installed (see above). Python 3.10 to 3.13, 64-bit, is needed.")
        if need_libs and not pip(need_libs):
            raise SystemExit("the libraries could not be installed (see above)")
        import importlib
        importlib.invalidate_caches()
    if a.model:
        if not a.model.lower().endswith(".safetensors"):
            raise SystemExit("--model: only a .safetensors file is taken (a .pth file can hold code)")
        if not os.path.isfile(a.model):
            raise SystemExit("%s is not there" % a.model)
        return a.model
    work = game.work if game else os.path.abspath(a.work or os.path.join(HERE, "remaster_work"))
    os.makedirs(work, exist_ok=True)
    path = os.path.join(work, WEIGHTS_NAME)
    if not (os.path.isfile(path) and os.path.getsize(path) == WEIGHTS_SIZE and sha256_of(path) == WEIGHTS_SHA256):
        download(WEIGHTS_URL, path)
    return path


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url, path):
    """The network's file, kept only when its size and SHA-256 are the ones written at the head of this tool."""
    import urllib.request
    print("downloading the network (%d MB): %s" % (WEIGHTS_SIZE // 1000000, url), flush=True)
    got, t = 0, time.time()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "remaster.py"}), timeout=60) as r, open(path + ".part", "wb") as f:
        while True:
            block = r.read(1 << 20)
            if not block:
                break
            got += len(block)
            if got > WEIGHTS_SIZE:
                break
            f.write(block)
            if time.time() - t > 5:
                t = time.time()
                print("  %d MB" % (got // 1000000), flush=True)
    if got != WEIGHTS_SIZE or sha256_of(path + ".part") != WEIGHTS_SHA256:
        os.remove(path + ".part")
        raise SystemExit("the downloaded file is not the one this tool was written for (size or SHA-256 differs): nothing was kept")
    os.replace(path + ".part", path)
    print("  the file is the expected one (SHA-256 checked)")


def stitch(rgb, wrap, tile, batch, run, np):
    """A picture four times larger, made of tiles: each tile is given to `run` with a border of its neighbours (the picture
    wrapped round or its edge repeated) and only its middle is kept."""
    h, w = rgb.shape[:2]
    ov = OVERLAP
    th, tw, ny, nx, sh, sw = tile_grid(h, w, tile)
    ph, pw = ny * sh + 2 * ov, nx * sw + 2 * ov
    pad = np.pad(rgb, ((ov, ph - h - ov), (ov, pw - w - ov), (0, 0)), mode="wrap" if wrap else "edge")
    out = np.empty((ny * sh * 4, nx * sw * 4, 3), np.uint8)
    cells = [(j, i) for j in range(ny) for i in range(nx)]
    for k in range(0, len(cells), batch):
        part = cells[k:k + batch]
        y = run(np.stack([pad[j * sh:j * sh + th, i * sw:i * sw + tw] for j, i in part]))
        for n, (j, i) in enumerate(part):
            out[j * sh * 4:(j + 1) * sh * 4, i * sw * 4:(i + 1) * sw * 4] = y[n, ov * 4:(th - ov) * 4, ov * 4:(tw - ov) * 4]
    return out[:h * 4, :w * 4]


class Upscaler:
    """A 4x network on the video card (or the processor). x4() takes and gives 8-bit RGB pictures."""

    def __init__(self, weights, a):
        import warnings
        warnings.filterwarnings("ignore", category=UserWarning)   # the libraries' notes about their own future versions
        import numpy as np
        import torch
        from spandrel import ImageModelDescriptor, ModelLoader
        self.np, self.torch = np, torch
        self.oom = getattr(torch, "OutOfMemoryError", None) or torch.cuda.OutOfMemoryError
        self.dev = torch.device("cpu")
        if not a.cpu:
            if not torch.cuda.is_available():
                raise SystemExit("PyTorch does not see an NVIDIA card (it was built for: %s). Update the card's driver; if PyTorch "
                                 "was installed without CUDA, delete the folder remaster_work\\env and start again. --cpu runs "
                                 "on the processor: hundreds of times slower, for a test only." % torch.__version__)
            self.dev = torch.device("cuda")
            try:
                x = torch.rand(1, 3, 32, 32, device=self.dev)
                torch.nn.functional.conv2d(x, torch.rand(4, 3, 3, 3, device=self.dev)).sum().item()
            except Exception as e:
                raise SystemExit("this PyTorch (%s) cannot compute on %s: %r. Delete the folder remaster_work\\env and start "
                                 "again with --torch-build cu130." % (torch.__version__, torch.cuda.get_device_name(0), e))
        m = ModelLoader(device=self.dev).load_from_file(weights)
        if not isinstance(m, ImageModelDescriptor) or m.scale != 4 or m.input_channels != 3 or m.output_channels != 3:
            raise SystemExit("%s is not a 4x network for colour pictures" % weights)
        m.to(self.dev).eval()
        self.m = m
        self.tile = a.tile
        self.batch = a.batch or 1
        self.fixed_batch = bool(a.batch)
        self.fast = bool(a.fast)
        self.bf16 = False
        self.tf32 = False
        self.speed = 0.0   # pixels of input a second, measured
        name = torch.cuda.get_device_name(0) if self.dev.type == "cuda" else "the processor"
        print("network: %s (%s), on %s, PyTorch %s" % (os.path.basename(weights), m.architecture.name, name, torch.__version__), flush=True)

    def run(self, x):
        """x: N x H x W x 3 uint8 (numpy). Returns N x 4H x 4W x 3 uint8."""
        torch = self.torch
        t = torch.from_numpy(x).to(self.dev).permute(0, 3, 1, 2).float().div_(255.0)
        with torch.inference_mode():
            if self.bf16:
                with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
                    y = self.m(t)
            else:
                y = self.m(t)
            y = y.float().clamp_(0.0, 1.0).mul_(255.0).round_().to(torch.uint8).permute(0, 2, 3, 1)
            return y.cpu().numpy()

    def shrink(self):
        """After the card ran out of memory: a smaller batch, then a smaller tile. False when nothing smaller is left."""
        if self.dev.type == "cuda":
            self.torch.cuda.empty_cache()
        if self.batch > 1:
            self.batch //= 2
        elif self.tile > 64:
            self.tile = max(64, self.tile // 2 // 16 * 16)
        else:
            return False
        print("  the card ran out of memory: now tiles of %d, %d at a time" % (self.tile, self.batch), flush=True)
        return True

    def set_tf32(self, on):
        # products of 32-bit numbers computed by the card's shorter format (NVIDIA's TF32); the numbers themselves stay 32-bit
        self.torch.backends.cuda.matmul.allow_tf32 = bool(on)
        self.tf32 = bool(on)

    def set_bf16(self, on):
        self.bf16 = bool(on)

    def faster(self, name, switch, timed, ref):
        """--fast: one shorter way of computing, kept only when it gives the same picture here and is really faster.
        ref is the picture of the exact way."""
        np = self.np
        switch(True)
        try:
            s, y = timed(self.batch)
        except Exception as e:
            switch(False)
            if self.dev.type == "cuda":
                self.torch.cuda.empty_cache()
            print("  %s: failed here (%s), left out" % (name, type(e).__name__), flush=True)
            return False
        d = np.abs(y.astype(np.int16) - ref.astype(np.int16))
        mean, top = float(d.mean()), int(d.max())
        keep = s > self.speed * 1.15 and mean < 0.6 and top <= 6
        print("  %s: %.2f times the speed; the picture differs by %.2f of 255 on average, %d at the most: %s" %
              (name, s / max(self.speed, 1e-9), mean, top, "taken" if keep else "left out"), flush=True)
        if keep:
            self.speed = s
        else:
            switch(False)
        return keep

    def tune(self):
        """Picks the batch and the number format by trying, and measures the speed."""
        np, torch = self.np, self.torch

        def timed(n):
            # a made-up picture of the tile's size (the tile may have shrunk since the last try); smooth shapes with a
            # little grain, since a network is not at its usual on plain noise
            rng = np.random.default_rng(7)
            yy, xx = np.mgrid[0:self.tile, 0:self.tile].astype(np.float32)
            base = np.stack([np.sin(xx / 9.0) * np.cos(yy / 13.0), np.sin((xx + yy) / 17.0), np.cos(xx / 5.0 - yy / 23.0)], axis=2)
            pic = np.clip((base * 0.35 + 0.5) * 255.0 + rng.normal(0.0, 6.0, base.shape), 0, 255).astype(np.uint8)
            x = np.repeat(pic[None], n, axis=0)
            self.run(x)
            if self.dev.type == "cuda":
                torch.cuda.synchronize()
            t = time.time()
            y = self.run(x)
            if self.dev.type == "cuda":
                torch.cuda.synchronize()
            return n * self.tile * self.tile / max(time.time() - t, 1e-6), y[0]

        if self.dev.type == "cuda":
            self.set_tf32(False)   # the setting is the program's, not this object's: an earlier run may have left it on
        self.bf16 = False
        while True:
            try:
                self.speed, ref = timed(self.batch)
                break
            except self.oom:
                if not self.shrink():
                    raise SystemExit("the card has too little memory for this network")
        if self.dev.type == "cuda":
            if not self.fixed_batch:
                # more tiles at a time only while that is really faster: a card that runs out of its own memory may borrow
                # the computer's and crawl instead of failing
                best = self.batch
                for n in (2, 4, 8):
                    try:
                        s, _ = timed(n)
                    except self.oom:
                        torch.cuda.empty_cache()
                        break
                    if s < self.speed * 1.1:
                        break
                    self.speed, best = s, n
                self.batch = best
                torch.cuda.empty_cache()
            if self.fast:
                # --fast: each shorter way is tried on top of the one before and compared with the exact picture
                self.faster("short products of 32-bit numbers", self.set_tf32, timed, ref)
                if getattr(self.m, "supports_bfloat16", False):
                    self.faster("16-bit numbers", self.set_bf16, timed, ref)
        print("  tiles of %d, %d at a time, %s: %.2f megapixels a second" %
              (self.tile, self.batch, self.numbers(), self.speed / 1e6), flush=True)
        if self.dev.type == "cuda":
            torch.cuda.empty_cache()
            torch.cuda.reset_peak_memory_stats()
            try:
                timed(self.batch)
            except self.oom:
                pass
            used, total = torch.cuda.max_memory_allocated(), torch.cuda.get_device_properties(0).total_memory
            print("  the card's memory: %.1f of %.1f GB at the most" % (used / 2.0 ** 30, total / 2.0 ** 30), flush=True)
            if used > total * 0.9:
                print("  that is nearly all of it: if the speed is poor, start again with --tile 192 or --tile 128", flush=True)

    def numbers(self):
        return "16-bit numbers" if self.bf16 else "32-bit numbers with short products" if self.tf32 else "32-bit numbers"

    def x4(self, rgb, wrap=True):
        while True:
            try:
                return stitch(rgb, wrap, self.tile, self.batch, self.run, self.np)
            except self.oom:
                if not self.shrink():
                    raise


# ---- building the texture mods ----
def clock(sec):
    sec = int(sec)
    return "%d h %02d min" % (sec // 3600, sec % 3600 // 60) if sec >= 3600 else "%d min %02d s" % (sec // 60, sec % 60)


def write_mod_ini(folder, title, text):
    with open(os.path.join(folder, "mod.ini"), "w", encoding="utf-8", newline="\n") as f:
        f.write("Name=%s\nAuthor=tools/remaster.py of UltimateFIXDP\nVersion=1.0\nDescription=%s\n" % (title, text))


def load_json(path):
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (ValueError, OSError):
            pass
    return {}


def save_json(path, value):
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(path + ".part", path)


def read_list(path):
    """A texture mod's list: hash as eight digits -> its line."""
    lines = {}
    if os.path.isfile(path):
        for line in open(path, encoding="utf-8"):
            if len(line) > 9 and line[8] == "\t":
                lines[line[:8]] = line.rstrip("\n")
    return lines


def listed_size(lines, h):
    p = lines.get("%08x" % h, "").split("\t")
    return p[4] if len(p) > 4 and p[4] != "?" else None


class ModList:
    """A texture mod's folder and its list (readme.txt: the mod's check of a folder takes it for a description)."""

    def __init__(self, root, folder, again):
        self.dir = os.path.join(root, folder)
        self.tex = os.path.join(self.dir, "textures")
        self.title = mod_title(folder)
        os.makedirs(self.tex, exist_ok=True)
        self.path = os.path.join(self.dir, "readme.txt")
        self.lines = {} if again else read_list(self.path)

    def add(self, h, t, scale, fmt, how):
        self.lines["%08x" % h] = "%08x\t%s\t%s\t%dx%d\t%dx%d\t%s\t%s" % (h, t["name"], t["pack"], t["w"], t["h"], t["w"] * scale, t["h"] * scale, fmt, how)

    def size_of(self, h):
        """The size the list says a written texture has ("1024x512"), or None when the list does not know it."""
        return listed_size(self.lines, h)

    def keep(self, h, t):
        self.lines.setdefault("%08x" % h, "%08x\t%s\t%s\t%dx%d\t?\t?\twritten by an earlier run" % (h, t["name"], t["pack"], t["w"], t["h"]))

    def save(self):
        with open(self.path + ".part", "w", encoding="utf-8", newline="\n") as f:
            f.write("%s\nBuilt by tools/remaster.py of UltimateFIXDP from the game's own textures, enlarged by a neural network.\n\n" % self.title)
            f.write("hash\tname\tpack\tfrom\tto\tformat\thow\n")
            for k in sorted(self.lines):
                f.write(self.lines[k] + "\n")
        os.replace(self.path + ".part", self.path)
        write_mod_ini(self.dir, self.title, "The game's own textures enlarged by a neural network (%d textures)." % len(self.lines))


def build_textures(game, a, jobs, mod_of, up=None):
    """Enlarges the planned textures. Returns ([(digest, hash, scale)] written this run, the Upscaler)."""
    from concurrent.futures import FIRST_COMPLETED, wait
    if a.limit:
        jobs = jobs[:a.limit]
    mods = {}
    for folder in sorted(set(mod_of(t) for _, t, _ in jobs)):
        mods[folder] = ModList(game.mods, folder, a.again)
    hpath = os.path.join(game.work, "hashes.json")
    hashes = load_json(hpath)
    seen = known_left(game)
    seen_n = len(seen)

    def save_all():
        with open(hpath + ".part", "w", encoding="utf-8") as f:
            json.dump(hashes, f)
        os.replace(hpath + ".part", hpath)
        if len(seen) != seen_n:
            save_json(os.path.join(game.work, "left.json"), seen)
        for m in mods.values():
            m.save()

    todo, have_n, resize_n = [], 0, 0
    redo = set()   # written at another size by an earlier run (another profile): made again
    for dig, t, s in jobs:
        m = mods[mod_of(t)]
        h = hashes.get(dig)
        if h is not None and not a.again and os.path.exists(os.path.join(m.tex, "%08x.dds" % h)):
            if m.size_of(h) in (None, "%dx%d" % (t["w"] * s, t["h"] * s)):
                m.keep(h, t)
                have_n += 1
                continue
            redo.add(dig)
            resize_n += 1
        todo.append((dig, t, s))
    if have_n:
        print("%d textures are written already" % have_n)
    if resize_n:
        print("%d textures were written at another size (another profile) and are made again" % resize_n)
    if not todo:
        save_all()
        print("nothing is left to enlarge")
        return [], up
    px, out_bytes = estimate(todo, a.tile)
    free = shutil.disk_usage(game.mods if os.path.isdir(game.mods) else game.dir).free
    need = out_bytes * 1.1 + (1 << 30)
    print("to do: %d textures, about %.2f GB; free on the disk: %.1f GB" % (len(todo), out_bytes / 2.0 ** 30, free / 2.0 ** 30))
    if free < need and not a.yes:
        raise SystemExit("too little free space for this (about %.1f GB is needed). Free some, build less (--groups, --profile "
                         "balanced), or give --yes to go on anyway." % (need / 2.0 ** 30))
    if up is None:
        up = Upscaler(cmd_setup(a, game), a)   # installs what is missing before anything needs it
        up.tune()
        spath = os.path.join(game.work, "speed.json")
        save_json(spath, {"speed": up.speed, "tile": up.tile, "factor": load_json(spath).get("factor", 1.0)})
    px = sum(work_pixels(t["h"], t["w"], up.tile) for _, t, _ in todo)
    print("it will take about %s (Ctrl+C stops; the same command carries on)" % clock(px / max(card_speed(game, up.speed), 1.0)), flush=True)

    pool, workers = make_pool(game)
    info = dict((dig, (t, s)) for dig, t, s in todo)
    written, left, failed = [], collections.Counter(), []
    done_px, t0, last_say, last_save = 0, time.time(), time.time(), time.time()
    net_px = 0   # what has really gone through the network, for the time left
    fin = {}   # future -> (digest, megapixels of the result)
    stop = False

    def collect(block):
        if not fin:
            return
        done, _ = wait(list(fin), timeout=None if block else 0, return_when=FIRST_COMPLETED)
        for f in done:
            dig, _ = fin.pop(f)
            t, s = info[dig]
            h, size, fmt, err = f.result()
            if err:
                failed.append((t["name"], err))
            else:
                mods[mod_of(t)].add(h, t, s, fmt, "network" + (", filled under transparency" if dig in filled else ""))
                written.append((dig, h, s))

    filled = set()
    with pool:
        try:
            ahead = collections.deque()
            it = iter(todo)

            def feed():
                while len(ahead) < workers * 2:
                    j = next(it, None)
                    if j is None:
                        return
                    dig, t, s = j
                    folder = mods[mod_of(t)].tex
                    ahead.append(pool.submit(w_prepare, (dig, t["rec"], t["slot"], t["name"], folder, hashes.get(dig), a.again or dig in redo)))

            feed()
            while ahead:
                if getattr(a, "deadline", None) and time.time() > a.deadline:
                    stop = "time"
                    print("the time given is up: the textures in hand are being written...", flush=True)
                    for f in ahead:
                        f.cancel()
                    break
                r = ahead.popleft().result()
                feed()
                dig = r[0]
                t, s = info[dig]
                done_px += work_pixels(t["h"], t["w"], up.tile)
                if r[1] == "err":
                    failed.append((t["name"], r[2]))
                    continue
                hashes[dig] = r[2]
                if r[1] == "have":
                    mods[mod_of(t)].keep(r[2], t)
                    continue
                if r[1] == "skip":
                    left[r[3]] += 1
                    seen[dig] = r[3]
                    continue
                _, _, h, rgb, alpha, was_filled = r
                if was_filled:
                    filled.add(dig)
                big4 = up.x4(rgb, True)
                net_px += work_pixels(t["h"], t["w"], up.tile)
                # at most about four of the largest results in the workers' hands at once: each takes about 1 GB there
                while fin and sum(mp for _, mp in fin.values()) + t["w"] * t["h"] * s * s / 1e6 > 70.0:
                    collect(True)
                collect(False)
                fin[pool.submit(w_finish, h, rgb, alpha, big4, s, mods[mod_of(t)].tex)] = (dig, t["w"] * t["h"] * s * s / 1e6)
                del big4
                now = time.time()
                if now - last_say > 20:
                    last_say = now
                    # by the clock on the wall once there is enough to go by: the work around the network counts too
                    rate = net_px / (now - t0) if net_px > 5e6 and now - t0 > 60 else card_speed(game, up.speed)
                    print("  %d of %d textures, %s gone, about %s left" % (len(written) + len(fin), len(todo), clock(now - t0),
                                                                          clock((px - done_px) / max(rate, 1.0))), flush=True)
                if now - last_save > 300:
                    last_save = now
                    save_all()
        except KeyboardInterrupt:
            stop = True
            print("stopping: the textures in hand are being written...", flush=True)
            for f in ahead:
                f.cancel()
        while fin:
            collect(True)
    save_all()
    f = fit_factor(net_px, time.time() - t0, up.speed)
    if f is not None:
        spath = os.path.join(game.work, "speed.json")
        save_json(spath, dict(load_json(spath), speed=up.speed, tile=up.tile, factor=f))
    for name, err in failed[:20]:
        print("  not done: %s: %s" % (name, err))
    for why, n in left.items():
        print("  left as the game has them: %d, %s" % (n, why))
    print("%d textures written in %s%s" % (len(written), clock(time.time() - t0), "; %d failed" % len(failed) if failed else ""))
    if stop:
        raise SystemExit("%s. Start the same again to carry on." % ("the time given is up" if stop == "time" else "stopped"))
    return written, up


def texture_mod_of(t):
    return texture_mod(t["cls"])


def warn_no_mod(game):
    if not os.path.isdir(os.path.join(game.dir, "UltimateFix")):
        print("note: there is no UltimateFix folder in the game's folder. The mods made here are loaded by UltimateFIXDP: install it first.")


def start_clock(a):
    """--hours: the moment after which a build stops by itself (what is in hand is finished first)."""
    a.deadline = time.time() + a.hours * 3600.0 if a.hours and a.hours > 0 else None


def remove_if_bare(folder):
    """Removes a mod folder of the tool's own that holds nothing but its two texts any more."""
    for _, _, files in os.walk(folder):
        if any(fn.lower() not in ("mod.ini", "readme.txt") for fn in files):
            return False
    shutil.rmtree(folder, ignore_errors=True)
    return True


def write_model_texts(game, part):
    root = os.path.join(game.mods, model_mod(part))
    files = sum(1 for _, _, fs in os.walk(root) for fn in fs if fn.upper().endswith(".XMD"))
    title = mod_title(model_mod(part))
    times = 4 ** MODEL_LEVELS[part]
    write_mod_ini(root, title, "The game's own models with %d times the triangles and a rounded shape (%d models), made by the "
                  "subdivision of tools/xmd.py. The textures are the same." % (times, files))
    with open(os.path.join(root, "readme.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("%s\nBuilt by tools/remaster.py of UltimateFIXDP from the game's own models (xmd.py smooth), %d times the triangles.\n" % (title, times))


def adopt_old(game, tex):
    """What the first version of this tool wrote (two texture mods, one of models) is moved into the mods by part, so nothing
    made already is made again."""
    by_hash = dict((h, dig) for dig, h in load_json(os.path.join(game.work, "hashes.json")).items())
    lists, moved, stay = {}, 0, 0
    for old in OLD_TEXTURE_MODS:
        folder = os.path.join(game.mods, old)
        td = os.path.join(folder, "textures")
        if not os.path.isdir(td):
            continue
        lines = read_list(os.path.join(folder, "readme.txt"))
        for fn in sorted(os.listdir(td)):
            key = fn[:8].lower()
            if len(fn) != 12 or not fn.lower().endswith(".dds"):
                continue
            try:
                h = int(key, 16)
            except ValueError:
                continue
            t = tex.get(by_hash.get(h))
            if t is None or t["cls"] not in PART_KEYS:
                stay += 1
                continue
            new = texture_mod(t["cls"])
            if new not in lists:
                lists[new] = ModList(game.mods, new, False)
            m = lists[new]
            target = os.path.join(m.tex, key + ".dds")
            if os.path.exists(target):
                os.remove(os.path.join(td, fn))
            else:
                os.replace(os.path.join(td, fn), target)
            if key in lines:
                m.lines.setdefault(key, lines[key])
            else:
                m.keep(h, t)
            moved += 1
        remove_if_bare(folder)
    for m in lists.values():
        m.save()
    models, touched = 0, set()
    old = os.path.join(game.mods, OLD_MODEL_MOD)
    if os.path.isdir(old):
        for d, _, files in os.walk(old):
            for fn in files:
                if not fn.upper().endswith(".XMD"):
                    continue
                rel = os.path.relpath(os.path.join(d, fn), old).replace(os.sep, "/").upper()
                part = place_class(rel)
                if part not in MODEL_LEVELS:
                    continue
                target = os.path.join(game.mods, model_mod(part), *rel.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                if os.path.exists(target):
                    os.remove(os.path.join(d, fn))
                else:
                    os.replace(os.path.join(d, fn), target)
                touched.add(part)
                models += 1
        for part in touched:
            write_model_texts(game, part)
        remove_if_bare(old)
    if moved or models:
        print("moved into the mods by part what an earlier version of this tool wrote: %d textures, %d models" % (moved, models))
    if stay:
        print("note: %d textures stay in the older mods (%s): this tool's list does not know them. They keep working." % (stay, ", ".join(OLD_TEXTURE_MODS)))


def part_rows(game, tex, a):
    """One row a part: (key, textures to enlarge, written at the size wanted now, pixels still to go through the network,
    bytes on the disk when all is written, models, written)."""
    hashes = load_json(os.path.join(game.work, "hashes.json"))
    models = collections.defaultdict(list)
    for r in game.files(".XMD"):
        models[place_class(r.name)].append(r)
    rows = []
    for key in PART_KEYS:
        b = argparse.Namespace(**vars(a))
        b.parts, b.groups, b.match = key, None, None
        jobs, _ = plan(game, tex, b)
        folder = os.path.join(game.mods, texture_mod(key), "textures")
        lines = read_list(os.path.join(game.mods, texture_mod(key), "readme.txt"))
        rest = []
        for dig, t, s in jobs:
            h = hashes.get(dig)
            if (h is None or not os.path.isfile(os.path.join(folder, "%08x.dds" % h))
                    or listed_size(lines, h) not in (None, "%dx%d" % (t["w"] * s, t["h"] * s))):
                rest.append((dig, t, s))
        done = len(jobs) - len(rest)
        px, size = estimate(rest, a.tile)[0], estimate(jobs, a.tile)[1]
        mine = models[key] if key in MODEL_LEVELS else []
        root = os.path.join(game.mods, model_mod(key))
        mdone = sum(1 for r in mine if os.path.isfile(os.path.join(root, *r.name.upper().split("/"))))
        rows.append((key, len(jobs), done, px, size, len(mine), mdone))
    return rows


def show_parts(game, tex, a):
    rows = part_rows(game, tex, a)
    speed = card_speed(game)
    scales = PROFILES[a.profile]
    print("   #  part               textures  written  scale     on the disk  card time left  models  written")
    for n, (key, count, done, px, size, mcount, mdone) in enumerate(rows, 1):
        took = (clock(px / speed) if px else "done") if speed and count else "-"
        mtext = "%6d  %7d" % (mcount, mdone) if mcount else "     -        -"
        print("  %2d  %-17s %9d  %7d  up to x%d  %8.2f GB  %-13s  %s" % (n, PART_TITLES[key], count, done, scales[key], size / 2.0 ** 30, took, mtext))
    print("      %-17s %9d  %7d            %8.2f GB  %-13s  %6d  %7d" % ("all of them",
        sum(r[1] for r in rows), sum(r[2] for r in rows), sum(r[4] for r in rows) / 2.0 ** 30,
        clock(sum(r[3] for r in rows) / speed) if speed else "-", sum(r[5] for r in rows), sum(r[6] for r in rows)))
    if not speed:
        print("      (the time left is shown after the first run on the card: the tool measures the card then)")
    return rows


def cmd_status(a):
    game = Game(a)
    print("game: %s\nmods: %s\n" % (game.dir, game.mods))
    tex = inventory(game)
    adopt_old(game, tex)
    show_parts(game, tex, a)


def cmd_scan(a):
    game = Game(a)
    print("game: %s" % game.dir)
    tex = inventory(game, a.again)
    total = collections.defaultdict(lambda: [0, 0, 0.0])
    for t in tex.values():
        b = total[t["cls"]]
        b[0] += 1
        b[1] += t["bytes"]
        b[2] += t["w"] * t["h"] / 1e6
    print("the game's textures by kind:")
    for cls in CLASS_ORDER:
        if cls in total:
            print("  %-11s %5d textures, %7.1f megapixels, %6.0f MB" % (cls, total[cls][0], total[cls][2], total[cls][1] / 1048576.0))
    for prof in ("balanced", "max"):
        a.profile = prof
        print("\n--profile %s" % prof)
        jobs, left = plan(game, tex, a)
        say_plan(jobs, left if prof == "balanced" else {}, a.tile)
    print()
    say_models(game, model_jobs(game, a))


def names_of(folders):
    return ", ".join('"%s"' % mod_title(f) for f in folders)


def cmd_textures(a, up=None):
    game = Game(a)
    print("game: %s\nmods: %s" % (game.dir, game.mods))
    warn_no_mod(game)
    tex = inventory(game)
    adopt_old(game, tex)
    jobs, left = plan(game, tex, a)
    say_plan(jobs, left, a.tile)
    if a.profile == "max":
        print("note: everything four times larger takes sixteen times the memory in a 32-bit game; nobody has run this in the game.\n"
              "      If the game closes or textures go missing, switch the largest mods off in the F10 menu (the open world first).")
    folders = sorted(set(texture_mod_of(t) for _, t, _ in jobs), key=lambda f: [texture_mod(k) for k in PART_KEYS].index(f))
    _, up = build_textures(game, a, jobs, texture_mod_of, up)
    print("done. In the game: F10, Mods, switch on %s." % names_of(folders))
    return up


def cmd_trial(a, up=None):
    game = Game(a)
    print("game: %s\nmods: %s" % (game.dir, game.mods))
    warn_no_mod(game)
    tex = inventory(game)
    b = argparse.Namespace(**vars(a))
    b.parts, b.groups, b.match = None, None, None
    jobs, _ = plan(game, tex, b)
    hero = [j for j in jobs if matches(game, j[1], ["/01_PL/CPL011"])]
    rest = [j for j in jobs if j not in hero and min(j[1]["w"], j[1]["h"]) >= 256 and max(j[1]["w"], j[1]["h"]) <= 1024]
    picked = hero
    for part, n in (("openworld", 6), ("places", 4), ("objects", 3), ("cars", 3), ("characters", 4)):
        picked = picked + [j for j in rest if j[1]["cls"] == part][:n]
    if a.match:
        m = [x.strip().upper() for x in a.match.split(",") if x.strip()]
        picked = [j for j in jobs if matches(game, j[1], m)]
        print("trial: %d textures" % len(picked))
    else:
        print("trial: %d textures (the hero's first suit: %d)" % (len(picked), len(hero)))
    written, up = build_textures(game, a, picked, lambda t: "Remaster_trial", up)
    sheet(game, tex, written, os.path.join(game.work, "trial.png"))
    print("done. Look at %s, then in the game: F10, Mods, switch on \"Remaster trial\"." % os.path.join(game.work, "trial.png"))
    print("Delete or switch off \"Remaster trial\" before you use the whole packs: one texture is taken from one mod only.")
    return up


def sheet(game, tex, written, out):
    """Before and after, side by side, at the new size: a piece from the middle of up to twelve textures."""
    if not written:
        return
    import numpy as np
    from PIL import Image
    cell = 384
    rows = []
    order = sorted(written, key=lambda x: -tex[x[0]]["w"] * tex[x[0]]["h"])[:12]
    for dig, h, s in order:
        t = tex[dig]
        dds = None
        for slot, _, d in xpc.textures_of(dpserial.read_rec(game.recs[t["rec"]], game.arch)):
            if slot == t["slot"]:
                dds = d
        new = os.path.join(game.mods, "Remaster_trial", "textures", "%08x.dds" % h)
        if dds is None or not os.path.isfile(new):
            continue
        a = Image.open(io.BytesIO(dds)).convert("RGB")
        b = Image.open(new).convert("RGB")
        side = max(8, min(cell // s, a.width, a.height))
        x0, y0 = (a.width - side) // 2, (a.height - side) // 2
        left = a.crop((x0, y0, x0 + side, y0 + side)).resize((cell, cell), Image.LANCZOS)
        right = b.crop((x0 * s, y0 * s, (x0 + side) * s, (y0 + side) * s)).resize((cell, cell), Image.LANCZOS)
        rows.append(np.concatenate([np.asarray(left), np.zeros((cell, 4, 3), np.uint8), np.asarray(right)], axis=1))
    if not rows:
        return
    per = 2 if len(rows) > 3 else 1
    while len(rows) % per:
        rows.append(np.zeros_like(rows[0]))
    lines = [np.concatenate([rows[i + k] if k == 0 else np.concatenate([np.zeros((cell, 12, 3), np.uint8), rows[i + k]], axis=1)
                             for k in range(per)], axis=1) for i in range(0, len(rows), per)]
    Image.fromarray(np.concatenate(lines, axis=0)).save(out)

# ---- models ----
def model_jobs(game, a):
    """[(record, levels, file of the result, part)] for the parts asked for."""
    parts = parse_parts(getattr(a, "parts", None) or a.sets, DEFAULT_SETS, list(MODEL_LEVELS))
    match = [m.strip().upper() for m in a.match.split(",") if m.strip()] if a.match else None
    jobs = []
    for r in game.files(".XMD"):
        part = place_class(r.name)
        if part not in parts or (match and not any(m in r.name.upper() for m in match)):
            continue
        jobs.append((r.idx, MODEL_LEVELS[part], os.path.join(game.mods, model_mod(part), *r.name.upper().split("/")), part))
    return jobs


def say_models(game, jobs):
    by = collections.Counter(j[3] for j in jobs)
    print("models to refine: %d (%s)" % (len(jobs), ", ".join("%s %d" % (PART_TITLES[k], by[k]) for k in MODEL_LEVELS if by[k])))
    all_by = collections.Counter(place_class(r.name) for r in game.files(".XMD"))
    print("  the game has: %s" % ", ".join("%s %d" % (PART_TITLES.get(k, k), all_by[k]) for k in CLASS_ORDER if all_by[k]))


def models_on_disk(game):
    """How many models the tool's mods hold now."""
    n = 0
    for part in MODEL_LEVELS:
        for _, _, fs in os.walk(os.path.join(game.mods, model_mod(part))):
            n += sum(1 for fn in fs if fn.upper().endswith(".XMD"))
    return n


def cmd_models(a):
    game = Game(a)
    print("game: %s\nmods: %s" % (game.dir, game.mods))
    warn_no_mod(game)
    adopt_old(game, {})
    jobs = model_jobs(game, a)
    say_models(game, jobs)
    if a.limit:
        jobs = jobs[:a.limit]
    todo = [j for j in jobs if a.again or not os.path.exists(j[2])]
    if len(todo) < len(jobs):
        print("%d models are written already" % (len(jobs) - len(todo)))
    new = sum(1 for j in todo if not os.path.exists(j[2]))
    if models_on_disk(game) + new > MAX_MODEL_FILES and not a.yes:
        raise SystemExit("that would make %d model files, and the mod takes 2048 game files from all mods together (the tool stops at %d). "
                         "Choose fewer parts, or delete a \"Remaster models\" mod you do not need." % (models_on_disk(game) + new, MAX_MODEL_FILES))
    t0, last = time.time(), time.time()
    done = before = after = size = fewer = 0
    asked = dict((j[0], j[1]) for j in todo)
    left = []
    pool, _ = make_pool(game)
    stop = False
    with pool:
        futures = [pool.submit(w_model, j[:3]) for j in sorted(todo, key=lambda j: j[1])]
        try:
            for n, f in enumerate(futures):
                if getattr(a, "deadline", None) and time.time() > a.deadline:
                    stop = "time"
                    print("the time given is up...", flush=True)
                    for g in futures:
                        g.cancel()
                    break
                r = f.result()
                if r[1] == "ok":
                    done += 1
                    fewer += 1 if r[2] < asked[r[0]] else 0
                    before += r[3]
                    after += r[4]
                    size += r[5]
                else:
                    left.append((game.recs[r[0]].name, r[2]))
                if time.time() - last > 20:
                    last = time.time()
                    print("  %d of %d models, %s gone" % (n + 1, len(futures), clock(time.time() - t0)), flush=True)
        except KeyboardInterrupt:
            stop = True
            print("stopping...", flush=True)
            for f in futures:
                f.cancel()
    parts = [k for k in MODEL_LEVELS if any(j[3] == k for j in jobs)]
    for part in parts:
        if os.path.isdir(os.path.join(game.mods, model_mod(part))):
            write_model_texts(game, part)
    print("%d models written in %s: %d -> %d triangles, %.0f MB" % (done, clock(time.time() - t0), before, after, size / 1048576.0))
    if fewer:
        print("  %d of them at one level instead of two: two would make a mesh larger than the format holds" % fewer)
    why = collections.Counter(w.split("(")[0].strip()[:70] for _, w in left)
    for w, n in why.most_common(8):
        print("  left as the game has them: %d, %s" % (n, w))
    if stop:
        raise SystemExit("%s. Start the same again to carry on." % ("the time given is up" if stop == "time" else "stopped"))
    print("done. In the game: F10, Mods, switch on %s." % names_of([model_mod(k) for k in parts]))


# ---- the menu ----
def ask_parts(rows, allowed, what):
    """The parts typed as numbers of the table ("5 3"), names or "all"; None when nothing was typed."""
    text = input("Which parts for the %s? Numbers from the table with spaces (for example: 5 3), or all. Enter: back.  " % what).strip().lower()
    if not text:
        return None
    words = []
    for w in text.replace(",", " ").split():
        if w.isdigit():
            if not 1 <= int(w) <= len(rows):
                print("  there is no part number %s" % w)
                return None
            words.append(rows[int(w) - 1][0])
        else:
            words.append(w)
    try:
        picked = parse_parts(",".join(words), [], PART_KEYS, [k for k in allowed if k != "effects"])
    except SystemExit as e:
        print("  %s" % e)
        return None
    out = [k for k in picked if k in allowed]
    for k in picked:
        if k not in allowed:
            print("  %s: the tool does not make %s for this part" % (PART_TITLES[k], what))
    return out or None


def cmd_menu(a):
    up = None
    while True:
        game = Game(a)
        a.game = game.dir
        tex = inventory(game)
        adopt_old(game, tex)
        print("\nRemaster of the game's own textures and models (UltimateFIXDP)")
        print("game: %s\n" % game.dir)
        rows = show_parts(game, tex, a)
        print()
        print("  1  Trial: the hero's first suit and a few textures of other parts (minutes). Start with this.")
        print("  2  Textures: choose the parts")
        print("  3  Models: choose the parts")
        print("  4  The world, its objects and effects: now %s larger. Switch." % ("four times" if a.profile == "max" else "two times"))
        print("  5  Time for one go: now %s. Change." % ("%g hours, then it stops by itself" % a.hours if a.hours else "no limit"))
        print("  6  Computing on the card: now %s. Switch." % ("the faster ways, each kept only if the picture stays the same" if a.fast else "the exact way"))
        print("  0  Quit\n")
        pick = input("Your choice: ").strip()
        try:
            if pick == "0" or pick.lower() in ("q", "quit", "exit"):
                return
            if pick == "1":
                start_clock(a)
                up = cmd_trial(a, up)
            elif pick == "2":
                parts = ask_parts(rows, PART_KEYS, "textures")
                if parts:
                    a.parts = ",".join(parts)
                    start_clock(a)
                    up = cmd_textures(a, up)
            elif pick == "3":
                parts = ask_parts(rows, list(MODEL_LEVELS), "models")
                if parts:
                    a.parts = ",".join(parts)
                    start_clock(a)
                    cmd_models(a)
            elif pick == "4":
                a.profile = "balanced" if a.profile == "max" else "max"
                if a.profile == "max":
                    print("Four times larger takes sixteen times the memory, and the game is a 32-bit program: it may not hold it.")
            elif pick == "5":
                text = input("Hours for one go (0: no limit): ").strip().replace(",", ".")
                try:
                    a.hours = max(0.0, float(text))
                except ValueError:
                    print("  not a number")
            elif pick == "6":
                a.fast = not a.fast
                up = None   # the network is measured anew at the next run
                if a.fast:
                    print("At the next run the tool tries shorter number formats on the card and prints what each gave: one is taken "
                          "only when it is faster and the picture stays the same. Textures made already are kept.")
        except SystemExit as e:
            if e.code not in (None, 0):
                print(e)
        except KeyboardInterrupt:
            print("stopped")
        a.parts = None


def main():
    ap = argparse.ArgumentParser(description="The game's textures enlarged by a neural network and its models refined, as mods.")
    ap.add_argument("command", nargs="?", default="menu", choices=["menu", "setup", "scan", "status", "trial", "textures", "models", "all"])
    ap.add_argument("--game")
    ap.add_argument("--exe", help="DP.exe when it is not in the game's folder")
    ap.add_argument("--arch", help="the folder of DPSerial.001..003 when it is not the game's own")
    ap.add_argument("--work")
    ap.add_argument("--out", help="where the mods are written (default: the game's UltimateFix\\mods)")
    ap.add_argument("--parts", help="which parts: " + ", ".join(PART_KEYS) + ", all")
    ap.add_argument("--hours", type=float, default=0.0, help="stop by itself after this many hours")
    ap.add_argument("--profile", default="balanced", choices=sorted(PROFILES))
    ap.add_argument("--max-side", type=int, default=4096)
    ap.add_argument("--min-side", type=int, default=32)
    ap.add_argument("--groups", help="the same as --parts, for textures")
    ap.add_argument("--sets", help="the same as --parts, for models")
    ap.add_argument("--match")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--model")
    ap.add_argument("--tile", type=int, default=256)
    ap.add_argument("--batch", type=int, default=0)
    ap.add_argument("--torch-build", default=TORCH_BUILD)
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--fast", action="store_true")
    ap.add_argument("--again", action="store_true")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    for stream in (sys.stdout, sys.stderr):   # a texture's name may hold a letter the console's code page lacks
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    if a.tile < 64 or a.tile % 16:
        raise SystemExit("--tile is a multiple of 16, 64 or more")
    start_clock(a)
    if a.command == "setup":
        cmd_setup(a)
        print("ready")
    elif a.command == "scan":
        cmd_scan(a)
    elif a.command == "status":
        cmd_status(a)
    elif a.command == "trial":
        cmd_trial(a)
    elif a.command == "textures":
        cmd_textures(a)
    elif a.command == "models":
        cmd_models(a)
    elif a.command == "all":
        # the parts named are taken by both halves; parts without models (the world) are textures only
        cmd_textures(a)
        if a.parts or a.groups:
            a.parts = ",".join(k for k in parse_parts(a.parts or a.groups, [], PART_KEYS, DEFAULT_GROUPS) if k in MODEL_LEVELS)
            if not a.parts:
                return
        cmd_models(a)
    else:
        cmd_menu(a)


if __name__ == "__main__":
    main()
