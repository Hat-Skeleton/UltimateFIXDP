#!/usr/bin/env python3
"""Checks of tools/remaster.py that need neither the game nor a video card: how a picture is cut for the network and put
together again, what a file of the game is taken for, which textures are enlarged and how much, the mod's list, and the
check of the downloaded network file. The parts with pictures need numpy and are skipped without it.

    python3 tests/test_remaster.py
"""
import argparse, hashlib, os, shutil, sys, tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import remaster  # noqa: E402

failed = 0


def check(ok, what):
    global failed
    if not ok:
        failed += 1
        print("FAILED: %s" % what)


class Rec:
    def __init__(self, idx, name):
        self.idx, self.name = idx, name


class FakeGame:
    def __init__(self, names, mods=None, work=None):
        self.recs = [Rec(i, n) for i, n in enumerate(names)]
        self.mods, self.work = mods, work

    def files(self, ext):
        return [r for r in self.recs if r.name.upper().endswith(ext)]


def texture(name, w, h, fmt="DXT1", cls="openworld", recs=(0,), pack="UPDATA/BG/00/00/FIELD.XPC"):
    return {"name": name, "w": w, "h": h, "fmt": fmt, "mips": 1, "bytes": w * h // 2, "rec": recs[0], "slot": 0, "pack": pack,
            "cls": cls, "recs": list(recs)}


def options(**kw):
    a = argparse.Namespace(profile="balanced", parts=None, groups=None, sets=None, match=None, max_side=4096, min_side=32)
    for k, v in kw.items():
        setattr(a, k, v)
    return a


# ---- what a file is ----
for name, want in (("UPDATA/CHARA/01_PL/CPL011/CPL0111.XPC", "player"), ("UPDATA/CHARA/03_NF/CNF043/CNF0431.XPC", "characters"),
                   ("UPDATA/CHARA/07_AN/X/X.XMD", "characters"), ("UPDATA/CHARA_FIELD/X/X.XPC", "characters"),
                   ("UPDATA/CHARA/08_IT/X/X.XPC", "items"), ("UPDATA/CHARA/09_WP/CWP003/CWP0031.XPC", "weapons"),
                   ("UPDATA/CHARA/FIXED/X.XPC", "other"), ("UPDATA/BG/00/00/FIELD.XPC", "openworld"), ("UPDATA/BG/SMAP/X.XPC", "interface"),
                   ("UPDATA/BG/06/00/000/LEVEL000.XPC", "places"), ("UPDATA/BG/99/X.XPC", "places"),
                   ("UPDATA/OBJECT/01_OGE/X/X.XPC", "objects"), ("UPDATA/OBJECT/03_OCA/OCA00111/OCA00111.XPC", "cars"),
                   ("UPDATA/OBJECT/03_OCA/HEADLIGHT01.XPC", "cars"), ("UPDATA/EFFECT/TEX/X.XPC", "effects"), ("UPDATA/MENU/X/X.XPC", "interface"),
                   ("UPDATA_EU/_FR/MENU/X.XPC", "interface"), ("UPDATA/LIGHT/SPOT.XPC", "other"), ("UPDATA/ZZZ/X/X.XPC", "other"),
                   ("updata\\object\\03_oca\\x.xmd", "cars"), ("UPDATA/X.XPC", "interface")):
    check(remaster.place_class(name) == want, "place_class(%s) is %s, not %s" % (name, remaster.place_class(name), want))
check(set(remaster.PART_KEYS) == set(remaster.PROFILES["balanced"]) == set(remaster.PROFILES["max"]), "every part has a scale in both profiles")
check(all(c in remaster.CLASS_ORDER for c in remaster.PART_KEYS), "every part has a place in the order")
check([c for c in remaster.CLASS_ORDER if c in remaster.PART_KEYS and c != "effects"] == [k for k in remaster.PART_KEYS if k != "effects"],
      "a shared texture goes to the part that stands first in the table")
check(remaster.CLASS_ORDER[0] == "interface" and remaster.CLASS_ORDER[-1] == "other", "the interface wins a shared texture, debug pictures lose it")
check("effects" not in remaster.DEFAULT_GROUPS and all(k in remaster.MODEL_LEVELS for k in remaster.DEFAULT_SETS), "the defaults")
check("openworld" not in remaster.MODEL_LEVELS and "places" not in remaster.MODEL_LEVELS and remaster.MODEL_LEVELS["player"] == 2
      and remaster.MODEL_LEVELS["cars"] == 1, "the world's own models are not refined; the hero's at two levels")
folders = [remaster.texture_mod(k) for k in remaster.PART_KEYS] + [remaster.model_mod(k) for k in remaster.PART_KEYS]
check(len(set(folders)) == len(folders) and not set(folders) & set(remaster.OLD_TEXTURE_MODS + [remaster.OLD_MODEL_MOD, "Remaster_trial"]),
      "every part's mods have folders of their own, apart from the first version's")
check(remaster.mod_title(remaster.texture_mod("cars")) == "Remaster textures: cars" and remaster.mod_title(remaster.model_mod("player")) == "Remaster models: the hero"
      and remaster.mod_title("Remaster_trial") == "Remaster trial", "the mods' names in the game's list")

# ---- naming the parts ----
P = remaster.parse_parts
check(P(None, ["cars"], remaster.PART_KEYS) == ["cars"] and P("", ["cars"], remaster.PART_KEYS) == ["cars"], "nothing named: the default")
check(P("weapons, cars", [], remaster.PART_KEYS) == ["weapons", "cars"] and P("cars weapons", [], remaster.PART_KEYS) == ["weapons", "cars"],
      "parts come out in the table's order")
check(P("hero,world", [], remaster.PART_KEYS) == ["player", "openworld", "places"] and P("Heroes", [], remaster.PART_KEYS) == ["player", "characters"]
      and P("car", [], remaster.PART_KEYS) == ["cars"], "other words for the parts")
check(P("all", [], remaster.PART_KEYS) == remaster.PART_KEYS and P("all", [], remaster.PART_KEYS, remaster.DEFAULT_GROUPS) == remaster.DEFAULT_GROUPS,
      "all is every part, or what the caller says it is")
check(P("all,effects", [], remaster.PART_KEYS, remaster.DEFAULT_GROUPS) == remaster.PART_KEYS, "the effects can be named beside all")
for bad, allowed in (("walls", remaster.PART_KEYS), ("places", list(remaster.MODEL_LEVELS)), ("world", list(remaster.MODEL_LEVELS))):
    try:
        P(bad, [], allowed)
        check(False, "%s is refused" % bad)
    except SystemExit:
        pass

# ---- how a picture is cut ----
for tile in (64, 128, 256):
    for n in list(range(1, 70)) + [96, 100, 127, 128, 129, 224, 225, 255, 256, 257, 500, 512, 1024, 2048, 4096]:
        th, tw, ny, nx, sh, sw = remaster.tile_grid(n, 3 * n + 1, tile)
        check(th % 16 == 0 and tw % 16 == 0 and th <= max(tile, 16) and tw <= tile, "tile sizes for %d at %d" % (n, tile))
        check(sh == th - 2 * remaster.OVERLAP and sw == tw - 2 * remaster.OVERLAP and sh > 0 and sw > 0, "steps for %d at %d" % (n, tile))
        check(ny * sh >= n and nx * sw >= 3 * n + 1, "the tiles cover %d at %d" % (n, tile))
        check((ny - 1) * sh < n and (nx - 1) * sw < 3 * n + 1, "no tile wholly outside %d at %d" % (n, tile))
        check(ny == 1 or th == tile, "a picture cut in rows uses whole tiles (%d at %d)" % (n, tile))
        check(remaster.work_pixels(n, 3 * n + 1, tile) == th * tw * ny * nx, "the work counted for %d at %d" % (n, tile))
check(remaster.tile_grid(64, 64, 256)[:4] == (96, 96, 1, 1), "a small picture is one small tile, not a whole one")

try:
    import numpy as np
except ImportError:
    np = None
    print("numpy is not here: the checks with pictures are skipped")

if np is not None:
    seen = []

    def nearest(x):
        seen.append(x.shape)
        return np.repeat(np.repeat(x, 4, axis=1), 4, axis=2)

    rng = np.random.default_rng(3)
    for h, w, tile, batch in ((1, 1, 64, 1), (5, 70, 64, 3), (64, 64, 256, 4), (97, 31, 64, 2), (130, 257, 128, 5), (300, 40, 128, 1), (33, 500, 256, 2)):
        pic = rng.integers(0, 256, (h, w, 3), dtype=np.uint8)
        for wrap in (True, False):
            del seen[:]
            out = remaster.stitch(pic, wrap, tile, batch, nearest, np)
            check(out.shape == (h * 4, w * 4, 3) and out.dtype == np.uint8, "the size of the result for %dx%d" % (w, h))
            check(np.array_equal(out, np.repeat(np.repeat(pic, 4, axis=0), 4, axis=1)), "every pixel lands in its place (%dx%d, tile %d, wrap %s)" % (w, h, tile, wrap))
            check(all(s[0] <= batch for s in seen), "no more tiles at a time than asked (%dx%d)" % (w, h))
            check(len(set(s[1:] for s in seen)) == 1, "all tiles of one picture have one size (%dx%d)" % (w, h))
    # what the network is shown beside the picture: the picture wrapped round, or its edge repeated
    pic = rng.integers(0, 256, (40, 48, 3), dtype=np.uint8)
    got = []
    remaster.stitch(pic, True, 256, 1, lambda x: got.append(x.copy()) or nearest(x), np)
    ov = remaster.OVERLAP
    check(np.array_equal(got[0][0, :ov, ov:ov + 48], pic[-ov:]) and np.array_equal(got[0][0, ov:ov + 40, :ov], pic[:, -ov:]),
          "a wrapped picture shows the network its other side")
    del got[:]
    remaster.stitch(pic, False, 256, 1, lambda x: got.append(x.copy()) or nearest(x), np)
    check(bool((got[0][0, :ov, ov:ov + 48] == pic[0]).all()) and bool((got[0][0, ov:ov + 40, :ov] == pic[:, :1]).all()),
          "a picture that does not wrap shows the network its own edge")

# ---- which textures are enlarged ----
game = FakeGame(["UPDATA/BG/00/00/FIELD.XPC", "UPDATA/CHARA/01_PL/CPL011/CPL0111.XPC", "UPDATA/MENU/A.XPC", "UPDATA/OBJECT/B/B.XPC",
                 "UPDATA/OBJECT/03_OCA/C/C.XPC", "UPDATA/BG/06/00/000/LEVEL000.XPC"])
tex = {
    "01": texture("WALL.DDS", 512, 512),
    "02": texture("FACE.DDS", 2048, 1024, "DXT5", "player", (1,), game.recs[1].name),
    "03": texture("SKIN.DDS", 1024, 1024, "DXT5", "player", (1,), game.recs[1].name),
    "04": texture("ICON.DDS", 512, 512, "DXT5", "interface", (2, 0), game.recs[2].name),
    "05": texture("WALL_N.DDS", 512, 512),
    "06": texture("SKY.DDS", 512, 512, "DXT1-cube"),
    "07": texture("RAMP.DDS", 256, 256, "RGB32A"),
    "08": texture("ATLAS.DDS", 640, 480),
    "09": texture("DOT.DDS", 16, 16),
    "10": texture("HUGE.DDS", 4096, 4096),
    "11": texture("SMOKE.DDS", 256, 256, "DXT5", "effects"),
    "12": texture("TEST.DDS", 256, 256, "DXT1", "other"),
    "13": texture("CRATE.DDS", 2048, 2048, "DXT1", "objects", (3, 0), game.recs[3].name),
    "14": texture("STRIP.DDS", 640, 512),
    "15": texture("DOOR.DDS", 512, 256, "DXT1", "cars", (4,), "UPDATA/OBJECT/03_OCA/C/C.XPC"),
    "16": texture("FLOOR.DDS", 256, 256, "DXT1", "places", (5,), "UPDATA/BG/06/00/000/LEVEL000.XPC"),
}
kinds = dict((k, t["cls"]) for k, t in tex.items())
remaster.classify(game, tex)
check(tex["04"]["cls"] == "interface" and tex["13"]["cls"] == "objects" and tex["15"]["cls"] == "cars" and tex["16"]["cls"] == "places"
      and tex["01"]["cls"] == "openworld" and tex["02"]["cls"] == "player", "kinds worked out from the packs that hold a texture")
shared = {"x": texture("X.DDS", 64, 64, recs=(0, 5, 4)), "y": texture("Y.DDS", 64, 64, recs=(5, 0)), "z": texture("Z.DDS", 64, 64, recs=(5, 2))}
remaster.classify(game, shared)
check(shared["x"]["cls"] == "cars" and shared["y"]["cls"] == "openworld" and shared["z"]["cls"] == "interface", "a shared texture takes the first kind")
for k, t in tex.items():   # the made-up kinds of the effects and debug pictures back (their packs are not in the made-up game)
    t["cls"] = kinds[k]
jobs, left = remaster.plan(game, tex, options())
got = dict((t["name"], s) for _, t, s in jobs)
check(got == {"WALL.DDS": 2, "FACE.DDS": 2, "SKIN.DDS": 4, "CRATE.DDS": 2, "DOOR.DDS": 4, "FLOOR.DDS": 2}, "the balanced plan: %r" % got)
check(sum(left.values()) == len(tex) - len(jobs), "every texture left out has its reason")
for why in ("interface", "normal map", "cube map", "not DXT-compressed", "smaller than 32",
            "as large as --max-side already", "part not asked for (effects)", "debug, light and fixed pictures"):
    check(left[why] == 1, "one texture left as: %s (%r)" % (why, dict(left)))
check(left["a side is not a power of two (interface atlases)"] == 2, "one odd side is enough to leave a texture (%r)" % dict(left))
jobs, _ = remaster.plan(game, tex, options(profile="max"))
got = dict((t["name"], s) for _, t, s in jobs)
check(got == {"WALL.DDS": 4, "FACE.DDS": 2, "SKIN.DDS": 4, "CRATE.DDS": 2, "DOOR.DDS": 4, "FLOOR.DDS": 4}, "the max plan: %r" % got)
check(all(max(t["w"], t["h"]) * s <= 4096 for _, t, s in jobs), "nothing grows over the largest side")
jobs, _ = remaster.plan(game, tex, options(profile="max", max_side=2048))
check(dict((t["name"], s) for _, t, s in jobs) == {"WALL.DDS": 4, "SKIN.DDS": 2, "DOOR.DDS": 4, "FLOOR.DDS": 4}, "a smaller largest side")
jobs, _ = remaster.plan(game, tex, options(groups="effects,world"))
check(sorted(t["name"] for _, t, _ in jobs) == ["FLOOR.DDS", "SMOKE.DDS", "WALL.DDS"], "only the parts asked for (the older option)")
jobs, _ = remaster.plan(game, tex, options(parts="cars"))
check([t["name"] for _, t, _ in jobs] == ["DOOR.DDS"], "only the cars")
jobs, _ = remaster.plan(game, tex, options(parts="hero", groups="cars"))
check(sorted(t["name"] for _, t, _ in jobs) == ["FACE.DDS", "SKIN.DDS"], "--parts is heard before the older option")
jobs, _ = remaster.plan(game, tex, options(parts="all"))
check("SMOKE.DDS" not in [t["name"] for _, t, _ in jobs] and len(jobs) == 6, "all leaves the effects out")
jobs, _ = remaster.plan(game, tex, options(match="object/b"))
check([t["name"] for _, t, _ in jobs] == ["CRATE.DDS"], "a texture is found by the path of its first pack")
jobs, _ = remaster.plan(game, tex, options(match="bg/00/00"))
check(sorted(t["name"] for _, t, _ in jobs) == ["CRATE.DDS", "WALL.DDS"], "a texture is found by the path of any pack that has it")
jobs, _ = remaster.plan(game, tex, options(match="skin,wall"))
check(sorted(t["name"] for _, t, _ in jobs) == ["SKIN.DDS", "WALL.DDS"], "a texture is found by its name")
# a texture an earlier run found to be a normal map by its content is left out from then on
tmp = tempfile.mkdtemp()
try:
    game.work = tmp
    remaster.save_json(os.path.join(tmp, "left.json"), {"16": "normal map", "zz": "normal map"})
    jobs, left = remaster.plan(game, tex, options())
    check("FLOOR.DDS" not in [t["name"] for _, t, _ in jobs] and len(jobs) == 5 and left["normal map"] == 2, "a texture left by an earlier run is not planned again")
    os.remove(os.path.join(tmp, "left.json"))
    check(len(remaster.plan(game, tex, options())[0]) == 6, "without that list everything is planned")
    # the speed the time left is counted with
    check(remaster.card_speed(game) is None and remaster.card_speed(game, 100.0) == 100.0, "no speed before the card is measured")
    remaster.save_json(os.path.join(tmp, "speed.json"), {"speed": 200.0, "tile": 256, "factor": 0.8})
    check(abs(remaster.card_speed(game) - 160.0) < 1e-9 and abs(remaster.card_speed(game, 100.0) - 80.0) < 1e-9, "the measured speed times what the last run made of it")
    for bad in (0.0, 5.0, "x", None):
        remaster.save_json(os.path.join(tmp, "speed.json"), {"speed": 200.0, "factor": bad})
        check(remaster.card_speed(game) == 200.0, "a senseless factor (%r) is not used" % (bad,))
    remaster.save_json(os.path.join(tmp, "speed.json"), {"speed": 200.0})
    check(remaster.card_speed(game) == 200.0, "a list of the earlier version is read")
finally:
    game.work = None
    shutil.rmtree(tmp, ignore_errors=True)
check(remaster.card_speed(game) is None, "a game without a work folder has no speed")
F = remaster.fit_factor
check(abs(F(144e6, 1134.0, 150000.0) - 144e6 / 1134.0 / 150000.0) < 1e-12, "what a run made of the measured speed")
check(F(19e6, 600.0, 1e5) is None and F(50e6, 59.0, 1e5) is None and F(50e6, 600.0, 0) is None, "a short run tells nothing")
check(F(50e6, 100.0, 1e5) == 1.1 and F(50e6, 100000.0, 1e5) == 0.3, "the factor is kept within sense")

try:
    remaster.plan(game, tex, options(groups="walls"))
    check(False, "an unknown part is refused")
except SystemExit:
    pass
px, size = remaster.estimate([("01", tex["01"], 2), ("03", tex["03"], 4)], 256)
check(px == remaster.work_pixels(512, 512, 256) + remaster.work_pixels(1024, 1024, 256), "the work of a plan")
check(abs(size - (1024 * 1024 * 0.5 + 4096 * 4096 * 1.0) * 1.34) < 1.0, "the size of a plan on the disk")

# ---- the mod's folder and list ----
tmp = tempfile.mkdtemp(prefix="remaster_test_")
try:
    world = remaster.texture_mod("places")
    m = remaster.ModList(tmp, world, False)
    m.add(0x1A2B3C4D, tex["01"], 2, "DXT1", "network")
    m.keep(0x00000007, tex["13"])
    m.keep(0x1A2B3C4D, tex["01"])
    m.save()
    text = open(os.path.join(tmp, world, "readme.txt"), "rb").read()
    ini = open(os.path.join(tmp, world, "mod.ini"), "rb").read()
    check(b"\r" not in text and b"\r" not in ini, "the mod's texts have plain line ends")
    check(b"1a2b3c4d\tWALL.DDS\tUPDATA/BG/00/00/FIELD.XPC\t512x512\t1024x1024\tDXT1\tnetwork\n" in text, "a written texture's line")
    check(b"00000007\tCRATE.DDS" in text and b"earlier run" in text, "a texture found on the disk gets a line")
    check(text.count(b"1a2b3c4d") == 1, "a known line is not replaced by a poorer one")
    check(ini.startswith(b"Name=Remaster textures: the other places\n") and b"(2 textures)" in ini, "mod.ini names the mod and counts its textures")
    check(b"\nAuthor=tools/remaster.py of UltimateFIXDP\n" in ini, "the author's line reads well after the menu's own \"By\"")
    check(os.path.isdir(os.path.join(tmp, world, "textures")), "the textures folder is made")
    check(m.size_of(0x1A2B3C4D) == "1024x1024" and m.size_of(0x00000007) is None and m.size_of(0x99) is None,
          "the list tells the size a texture was written at, when it knows")
    again = remaster.ModList(tmp, world, False)
    check(sorted(again.lines) == ["00000007", "1a2b3c4d"], "the list is read back by a later run")
    check(remaster.ModList(tmp, world, True).lines == {}, "--again starts the list anew")

    # ---- what the first version of the tool wrote is moved into the mods by part ----
    mods, work = os.path.join(tmp, "mods"), os.path.join(tmp, "work")
    os.makedirs(work)
    g2 = FakeGame([r.name for r in game.recs] + ["UPDATA/CHARA/01_PL/CPL011/CPL0111.XMD", "UPDATA/OBJECT/03_OCA/C/C.XMD",
                                                  "UPDATA/OBJECT/03_OCA/D/D.XMD", "UPDATA/BG/06/00/000/LEVEL000.XMD"], mods, work)
    remaster.save_json(os.path.join(work, "hashes.json"), {"15": 0x15, "16": 0x16, "13": 0x13, "02": 0x02, "11": 0x11, "04": 0x04})

    def put(folder, name, data=b"x"):
        path = os.path.join(mods, folder, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").write(data)

    def there(folder, name):
        return os.path.isfile(os.path.join(mods, folder, *name.split("/")))

    for h in (0x15, 0x16, 0x13, 0x99, 0x04):
        put("Remaster_world", "textures/%08x.dds" % h, b"world %x" % h)
    put("Remaster_world", "readme.txt", b"Remaster world\n\n00000015\tDOOR.DDS\tUPDATA/OBJECT/03_OCA/C/C.XPC\t512x256\t1024x512\tDXT1\tnetwork\n")
    put("Remaster_world", "mod.ini", b"Name=Remaster world\n")
    put("Remaster_characters", "textures/00000002.dds")
    put("Remaster_characters", "mod.ini", b"Name=Remaster characters\n")
    put("Remaster_characters", "readme.txt", b"Remaster characters\n")
    put(remaster.OLD_MODEL_MOD, "UPDATA/CHARA/01_PL/CPL011/CPL0111.XMD")
    put(remaster.OLD_MODEL_MOD, "UPDATA/OBJECT/03_OCA/C/C.XMD")
    put(remaster.OLD_MODEL_MOD, "mod.ini")
    put(remaster.OLD_MODEL_MOD, "readme.txt")
    put(remaster.texture_mod("places"), "textures/00000016.dds", b"newer")
    quiet, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        remaster.adopt_old(g2, tex)
    finally:
        sys.stdout.close()
        sys.stdout = quiet
    check(there(remaster.texture_mod("cars"), "textures/00000015.dds") and there(remaster.texture_mod("objects"), "textures/00000013.dds")
          and there(remaster.texture_mod("player"), "textures/00000002.dds"), "old textures go to their parts' mods")
    check(open(os.path.join(mods, remaster.texture_mod("places"), "textures", "00000016.dds"), "rb").read() == b"newer"
          and not there("Remaster_world", "textures/00000016.dds"), "a texture the new mod has already is not overwritten by the old one")
    check(there("Remaster_world", "textures/00000099.dds") and there("Remaster_world", "textures/00000004.dds") and there("Remaster_world", "mod.ini"),
          "a file the list does not know, or of no part, stays where it works")
    check(not os.path.exists(os.path.join(mods, "Remaster_characters")) and not os.path.exists(os.path.join(mods, remaster.OLD_MODEL_MOD)),
          "an old mod left with nothing but its texts is removed")
    cars = remaster.read_list(os.path.join(mods, remaster.texture_mod("cars"), "readme.txt"))
    check(remaster.listed_size(cars, 0x15) == "1024x512", "a moved texture keeps its line of the list")
    check(remaster.listed_size(remaster.read_list(os.path.join(mods, remaster.texture_mod("objects"), "readme.txt")), 0x13) is None
          and "00000013" in remaster.read_list(os.path.join(mods, remaster.texture_mod("objects"), "readme.txt")), "one without a line gets a line")
    check(there(remaster.model_mod("player"), "UPDATA/CHARA/01_PL/CPL011/CPL0111.XMD") and there(remaster.model_mod("cars"), "UPDATA/OBJECT/03_OCA/C/C.XMD")
          and there(remaster.model_mod("cars"), "mod.ini"), "old models go to their parts' mods, each with its texts")
    rows = dict((r[0], r) for r in remaster.part_rows(g2, tex, options(tile=256)))
    check(rows["cars"][1:3] == (1, 0), "a texture written at another size than wanted now is not counted as written (%r)" % (rows["cars"],))
    check(rows["objects"][1:3] == (1, 1) and rows["places"][1:3] == (1, 1) and rows["player"][1:3] == (2, 1), "written textures by part")
    check(rows["effects"][1:3] == (1, 0), "a texture whose name is known but whose file is not there is not written")
    check(rows["cars"][3] == remaster.work_pixels(256, 512, 256) and rows["objects"][3] == 0, "the work left counts only what is not written")
    check(rows["player"][5:] == (1, 1) and rows["cars"][5:] == (2, 1) and rows["places"][5:] == (0, 0) and rows["openworld"][5:] == (0, 0),
          "models by part: the world's own are not counted")
    check(remaster.models_on_disk(g2) == 2, "the models the tool's mods hold")
    jobs = remaster.model_jobs(g2, options(parts="cars"))
    check([(j[1], j[3]) for j in jobs] == [(1, "cars"), (1, "cars")] and jobs[0][2].endswith(os.path.join("03_OCA", "C", "C.XMD"))
          and remaster.model_mod("cars") in jobs[0][2], "the models of one part, under the game's own path")
    check([j[3] for j in remaster.model_jobs(g2, options())] == ["player"], "without a word: the hero, the characters, the weapons")
    check([j[1] for j in remaster.model_jobs(g2, options(sets="hero"))] == [2], "the hero's models at two levels")
    a = options(hours=0.0)
    remaster.start_clock(a)
    check(a.deadline is None, "no time limit by default")
    a.hours = 2.0
    remaster.start_clock(a)
    check(a.deadline is not None and 7190 < a.deadline - __import__("time").time() < 7210, "--hours sets when to stop")

    # ---- the downloaded network file ----
    good = os.path.join(tmp, "good.bin")
    data = bytes(range(256)) * 300
    open(good, "wb").write(data)
    keep = remaster.WEIGHTS_SIZE, remaster.WEIGHTS_SHA256
    quiet, sys.stdout = sys.stdout, open(os.devnull, "w")
    try:
        remaster.WEIGHTS_SIZE, remaster.WEIGHTS_SHA256 = len(data), hashlib.sha256(data).hexdigest()
        url = "file://" + good.replace(os.sep, "/") if good.startswith("/") else "file:///" + good.replace(os.sep, "/")
        target = os.path.join(tmp, "net.safetensors")
        remaster.download(url, target)
        check(open(target, "rb").read() == data and not os.path.exists(target + ".part"), "the expected file is kept")
        for what, other in (("changed", data[:-1] + b"\x00"), ("shorter", data[:-5]), ("longer", data + b"more")):
            bad = os.path.join(tmp, "bad.bin")
            open(bad, "wb").write(other)
            target = os.path.join(tmp, "net_%s.safetensors" % what)
            try:
                remaster.download(url.replace("good.bin", "bad.bin"), target)
                check(False, "a %s file is refused" % what)
            except SystemExit:
                pass
            check(not os.path.exists(target) and not os.path.exists(target + ".part"), "nothing of a %s file is kept" % what)
    finally:
        sys.stdout.close()
        sys.stdout = quiet
        remaster.WEIGHTS_SIZE, remaster.WEIGHTS_SHA256 = keep
    check(len(remaster.WEIGHTS_SHA256) == 64 and remaster.WEIGHTS_URL.startswith("https://") and remaster.WEIGHTS_URL.endswith(".safetensors"),
          "the network is named by an https address of a .safetensors file and a SHA-256")
    a = options(model=os.path.join(tmp, "net.pth"), yes=False, cpu=True, torch_build="cu128", work=tmp)
    open(a.model, "wb").write(b"x")
    have = remaster.have
    remaster.have = lambda module: True
    try:
        remaster.cmd_setup(a)
        check(False, "a network file that can hold code is refused")
    except SystemExit:
        pass
    finally:
        remaster.have = have
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# --- the measuring at the start, with a made-up card: which ways of computing are kept ---
if np is not None:
    import contextlib, io

    class Short(Exception):
        pass

    class FakeClock:
        now = 1000.0

        @classmethod
        def time(cls):
            return cls.now

    class FakeTorch:
        def __init__(self):
            ns = argparse.Namespace
            self.backends = ns(cuda=ns(matmul=ns(allow_tf32=False)))
            self.cuda = ns(synchronize=lambda: None, empty_cache=lambda: None, reset_peak_memory_stats=lambda: None,
                           max_memory_allocated=lambda: 2 << 30, get_device_properties=lambda i: ns(total_memory=12 << 30))

    def tuned(fast, tf32=(2.0, 0), bf16=(1.5, 0), left_on=False, half=True, was16=False):
        """A network whose two shorter ways are (times faster, how far the picture is off, True when only one value is
        off and not all of them); a way that is "fail" raises."""
        up = object.__new__(remaster.Upscaler)
        up.np, up.torch, up.oom = np, FakeTorch(), Short
        up.dev = argparse.Namespace(type="cuda")
        up.m = argparse.Namespace(supports_bfloat16=half)
        up.tile, up.batch, up.fixed_batch, up.fast, up.bf16, up.tf32, up.speed = 64, 1, False, fast, was16, False, 0.0
        up.torch.backends.cuda.matmul.allow_tf32 = left_on
        calls = []

        def run(x):
            ways = (up.torch.backends.cuda.matmul.allow_tf32, up.bf16)
            calls.append(ways)
            cost = 1.0 * len(x)
            y = np.full((len(x), x.shape[1] * 4, x.shape[2] * 4, 3), 100, np.uint8)
            for on, way in zip(ways, (tf32, bf16)):
                if on:
                    if way == "fail":
                        raise RuntimeError("no such format here")
                    cost /= way[0]
                    if len(way) > 2:
                        y[:, 0, 0, 0] += way[1]
                    else:
                        y += way[1]
            FakeClock.now += cost
            return y

        up.run = run
        keep, out = remaster.time, io.StringIO()
        remaster.time = FakeClock
        try:
            with contextlib.redirect_stdout(out):
                up.tune()
        finally:
            remaster.time = keep
        return up, calls, out.getvalue()

    up, calls, text = tuned(True)
    check(up.tf32 and up.bf16 and up.torch.backends.cuda.matmul.allow_tf32 and up.batch == 1, "both shorter ways are kept when faster and the same")
    check(abs(up.speed - 64 * 64 * 3.0) < 1e-3, "the speed is the kept ways' (%r)" % up.speed)
    check(text.count(": taken") == 2 and "16-bit numbers: 0.50 megapixels" not in text and "tiles of 64, 1 at a time, 16-bit numbers" in text,
          "what was taken is printed (%r)" % text)
    check(calls[0] == (False, False), "the first run is the exact one")
    up, calls, text = tuned(True, left_on=True)
    check(calls[0] == (False, False), "a setting left on by an earlier run is switched off before the exact picture is made")
    up, calls, text = tuned(True, tf32=(1.05, 0), bf16=(3.0, 20))
    check(not up.tf32 and not up.bf16 and not up.torch.backends.cuda.matmul.allow_tf32, "a way that is not faster, or changes the picture, is left out")
    check(abs(up.speed - 64 * 64) < 1e-3 and text.count("left out") == 2 and "32-bit numbers:" in text, "the speed stays the exact way's (%r)" % text)
    up, calls, text = tuned(True, tf32=(2.0, 7, True), bf16=(2.0, 0))
    check(not up.tf32 and up.bf16, "one value too far off is enough to leave a way out; the next way is still tried")
    up, calls, text = tuned(True, tf32=(2.0, 6, True), bf16=(2.0, 0))
    check(up.tf32 and up.bf16, "one value off by six is let through")
    up, calls, text = tuned(True, tf32=(2.0, 0), bf16=(2.0, 1))
    check(up.tf32 and not up.bf16, "every value off by one is not let through")
    up, calls, text = tuned(True, tf32=(1.14, 0), bf16=(1.16, 0))
    check(not up.tf32 and up.bf16, "a way has to be faster by more than the measuring is unsure")
    up, calls, text = tuned(True, tf32=(2.0, 0), bf16=(1.5, 0), half=False)
    check(up.tf32 and not up.bf16 and "with short products" in text, "16-bit numbers are not tried on a network that does not take them")
    up, calls, text = tuned(True, tf32=(2.0, 0), bf16="fail")
    check(up.tf32 and not up.bf16 and "failed here (RuntimeError)" in text, "a way that fails is left out and the work goes on")
    check(calls[-1] == (True, False), "after a failed way the runs are made without it")
    up, calls, text = tuned(False, left_on=True, was16=True)
    check(not up.tf32 and not up.bf16 and all(c == (False, False) for c in calls) and "taken" not in text and "left out" not in text,
          "without --fast nothing shorter is tried")

# --- the menu's switch of the way of computing: the network is measured anew after it ---
def menu_run(answers):
    import builtins, contextlib, io
    a = options(fast=False, hours=0.0, profile="balanced", parts=None, game=None)
    given, feed = [], iter(answers)
    names = ["Game", "inventory", "adopt_old", "show_parts", "cmd_trial", "start_clock"]
    keep = [getattr(remaster, n) for n in names]
    remaster.Game = lambda a: argparse.Namespace(dir="the game")
    remaster.inventory = lambda game: {}
    remaster.adopt_old = lambda game, tex: None
    remaster.show_parts = lambda game, tex, a: {}
    remaster.start_clock = lambda a: None

    def trial(a, up=None):
        given.append((up, a.fast))
        return "the network"

    remaster.cmd_trial = trial
    ask, out = builtins.input, io.StringIO()
    builtins.input = lambda prompt="": next(feed)
    try:
        with contextlib.redirect_stdout(out):
            remaster.cmd_menu(a)
    finally:
        builtins.input = ask
        for n, f in zip(names, keep):
            setattr(remaster, n, f)
    return a, given, out.getvalue()


a, given, text = menu_run(["1", "1", "6", "1", "1", "6", "1", "0"])
check(given == [(None, False), ("the network", False), (None, True), ("the network", True), (None, False)],
      "the menu keeps the network between runs and drops it when the way of computing is switched (%r)" % given)
check(text.count("now the exact way") == 5 and text.count("now the faster ways") == 3 and not a.fast, "the menu says which way is on")

check(remaster.clock(59) == "0 min 59 s" and remaster.clock(3600 * 2 + 60 * 5 + 7) == "2 h 05 min", "times are written in words")
check(remaster.MAX_MODEL_FILES < 2048, "the models leave room in the mod's 2048 game files")
print("test_remaster: %d checks failed" % failed)
sys.exit(1 if failed else 0)
