# -*- coding: utf-8 -*-
"""The *.XNV file that lies beside a model of Deadly Premonition: The Director's Cut (PC): reader and editor.

An XNV is the physics set-up of a model's bodies (coat tails, tie, hair, skirts, ropes, breakable props): one
body record and one joint record per MODEL NODE (the record's place in the table is the node's number; the names
in the file are never read), plus a table of extra links between two bodies. The game reads it in
FUN_00713E60 / FUN_00713FA0 (DP.exe 1.01b) and feeds PhysX 2.8.1 with it. Joint types met in the records the game
reads: 8 spherical, 9 revolute, 10 locked D6 that can break, 11 distance in the joint table; 8 and 11 in the links.
The format is described in docs/technical/14-models.md (section "The physics file").

    xnv.py FILE.XNV                  header and the records the game reads (nodes with physics shapes;
                                     every named record when the model is not found), links in use
    xnv.py FILE.XNV --named          ... every named record
    xnv.py FILE.XNV --all            ... every slot of the three tables
    xnv.py --stats DIR               every *.XNV of a directory: values seen per field, broken assumptions,
                                     files whose records do not sit under their own node's number
    xnv.py validate FILE-or-DIR      the rules the mod applies before a mod's XNV reaches the game (src/xmdcheck.h)
    xnv.py set IN.XNV OUT.XNV WHAT=VALUE ...
                                     a changed copy. WHAT is header.FIELD, body.N.FIELD, joint.N.FIELD or
                                     link.N.FIELD; N is a record's number (for body and joint: the model node's
                                     number) or the name written in the record, when only one record has it.
                                     Fields: header inertia_scale; body inertia_scale, flags, density,
                                     collide_mask; joint and link type, id, max_distance, min_distance,
                                     twist_damper, twist_low, twist_high, swing, swing_spring, twist_spring,
                                     hinge_low, hinge_high, joint_spring, swing_damper, spring_target, node_a,
                                     node_b, enabled, projection. Whole numbers may be written as 0x... .
                                     Example: xnv.py set CPL0111.XNV out/CPL0111.XNV body.PR_JK011.density=1
                                     joint.13.swing_spring=4. The copy is written only when it passes `validate`.

The model of the same name (NAME.XMD, or <id-1>_NAME.XMD beside <id>_NAME.XNV) is read through xmd.py (beside
this tool) when it can be found: its node names are compared and the nodes that carry physics shapes are marked,
because the game reads a record only for such nodes. A field whose name starts with "unk_" was never seen read by
the code.
"""
import os
import struct
import sys

SIZE = 64280
HEAD = 0x28
N = 220                 # records per table (header +20h)
BODY = 0x34             # table 1 record
JOINT = 0x78            # table 2 and table 3 record
LINKS_READ = 200        # FUN_00713FA0 walks only the first 200 records of table 3 (0x71593D)
FREE = "NONORD"         # name of a slot that is not in use

# table 1 +20h: the bits the code tests (0x714870, 0x714E73, 0x714EA2, 0x714F94)
BODY_FLAGS = {0x8: "NO_GRAVITY", 0x80: "CCD", 0x10000: "OWN_INERTIA_SCALE", 0x20000: "KEPT_20000"}
BODY_FLAGS_DATA = 0x2000    # set in many records, never tested by the code
# NxGroupsMask.bits0 classes the game gives a body by its node name (FUN_0071B2A0); table 1 +2Ch is matched
# against them (bits2, filter ops OR, OR, SWAP_AND)
CLASS_BITS = {0x4: "RAG", 0x4000: "BODY1", 0x8000: "BODY3", 0x10000: "BONE_OTHER", 0x20000: "BONE",
              0x40000: "HEAD", 0x80000: "BODY", 0x100000: "ARM", 0x200000: "HAND", 0x400000: "LEG",
              0x800000: "FOOT", 0x1000000: "HIP", 0x2000000: "HAIR", 0x4000000: "L1", 0x8000000: "L2",
              0x10000000: "R1", 0x20000000: "R2", 0x40000000: "NECK"}
JOINT_TYPES = {0: "revolute(plain)", 1: "fixed", 2: "spherical(plain)", 4: "pulley", 5: "cylindrical",
               6: "prismatic", 7: "d6", 8: "spherical", 9: "revolute", 10: "locked-d6", 11: "distance"}
TYPES_SEEN = (8, 9, 10, 11)
# what FUN_006F0110's filler of each type takes from a record (the rest of the record is not read for that type)
READ_BY_TYPE = {8: ("twist_low", "twist_high", "swing", "swing_spring", "twist_spring", "joint_spring",
                    "twist_damper", "swing_damper", "projection"),
                9: ("hinge_low", "hinge_high", "swing_spring", "projection"),
                10: ("spring_target",),
                11: ("max_distance", "min_distance", "swing_spring", "swing_damper", "spring_target")}


def dynamic(node_name):
    """True for a node whose body the game leaves to the physics (FUN_00713FA0's last pass: a body whose node
    name has "N_" or "NT_" in its first four characters is driven by the animation instead)."""
    return "N_" not in node_name[:4] and "NT_" not in node_name[:4]


def cstr(b):
    return b.split(b"\0", 1)[0].decode("latin1")


def bits(v, names):
    out = [n for b, n in sorted(names.items()) if v & b]
    rest = v & ~sum(names)
    if rest:
        out.append("%X" % rest)
    return "|".join(out) if out else "0"


def g(v):
    return "%g" % v


class Xnv:
    def __init__(self, data):
        if len(data) < HEAD:
            raise ValueError("too short for an XNV header")
        d = data
        self.size = len(d)
        # the name is a C string in 16 bytes: what follows its zero is left-over memory (one file fills all 16)
        (name, self.unk_10, self.unk_14, self.unk_16, self.unk_18, self.inertia_scale,
         self.count, self.count2) = struct.unpack_from("<16sfHHIfII", d, 0)
        self.model_name = cstr(name)
        n = self.count
        self.t1 = HEAD
        self.t2 = self.t1 + n * BODY          # FUN_00713E60: +28h + count * 34h
        self.t3 = self.t2 + n * JOINT         # ... + count * 78h
        self.end = self.t3 + n * JOINT
        if self.end > len(d):
            raise ValueError("the tables (count %d) do not fit the file" % n)
        self.bodies = [self._body(d, self.t1 + i * BODY) for i in range(n)]
        self.joints = [self._joint(d, self.t2 + i * JOINT) for i in range(n)]
        self.links = [self._joint(d, self.t3 + i * JOINT) for i in range(n)]

    @staticmethod
    def _body(d, o):
        name = cstr(d[o:o + 20])
        unk_14, ident, inertia, flags, unk_24, density, mask, unk_30 = struct.unpack_from("<iIfIIfII", d, o + 0x14)
        return dict(name=name, unk_14=unk_14, id=ident, inertia_scale=inertia, flags=flags, unk_24=unk_24,
                    density=density, collide_mask=mask, unk_30=unk_30)

    @staticmethod
    def _joint(d, o):
        name = cstr(d[o:o + 32])
        typ, unk_24, ident = struct.unpack_from("<IiI", d, o + 0x20)
        f = struct.unpack_from("<14f", d, o + 0x2C)
        node_a, node_b, unk_6c, enabled = struct.unpack_from("<iiiI", d, o + 0x64)
        proj = struct.unpack_from("<f", d, o + 0x74)[0]
        return dict(name=name, type=typ, unk_24=unk_24, id=ident, unk_2c=f[0], max_distance=f[1],
                    min_distance=f[2], twist_damper=f[3], twist_low=f[4], twist_high=f[5], swing=f[6],
                    swing_spring=f[7], twist_spring=f[8], hinge_low=f[9], hinge_high=f[10], joint_spring=f[11],
                    swing_damper=f[12], spring_target=f[13], node_a=node_a, node_b=node_b, unk_6c=unk_6c,
                    enabled=enabled, projection=proj)


# ---------------------------------------------------------------------------------------------------------------------
# the model beside the file
# ---------------------------------------------------------------------------------------------------------------------
_xmd = None


def xmd_module():
    """xmd.py (beside this tool), imported as a module; None when it cannot be found."""
    global _xmd
    if _xmd is None:
        _xmd = False
        here = os.path.dirname(os.path.abspath(__file__))
        cands = [os.environ.get("XMD_TOOLS", ""), here]
        for c in cands:
            if c and os.path.isfile(os.path.join(c, "xmd.py")):
                sys.dont_write_bytecode = True          # nothing is written beside the tool
                sys.path.insert(0, c)
                try:
                    import xmd
                    _xmd = xmd
                except Exception:                        # a broken tool must not stop the reader
                    _xmd = False
                finally:
                    sys.path.pop(0)
                break
    return _xmd or None


def model_path(xnv_path, listing=None):
    """NAME.XMD or <id-1>_NAME.XMD beside the XNV (the extraction names files <hex id>_<NAME>)."""
    folder, base = os.path.split(os.path.abspath(xnv_path))
    stem = os.path.splitext(base)[0]
    cands = [stem + ".XMD", stem + ".xmd"]
    if "_" in stem:
        head, tail = stem.split("_", 1)
        try:
            cands.insert(0, "%04X_%s.XMD" % (int(head, 16) - 1, tail))
        except ValueError:
            pass
    for c in cands:
        p = os.path.join(folder, c)
        if (c in listing) if listing is not None else os.path.isfile(p):
            return p
    if "_" in stem and listing is not None:              # any id, the same name
        tail = stem.split("_", 1)[1] + ".XMD"
        for c in listing:
            if c.endswith("_" + tail):
                return os.path.join(folder, c)
    return None


def model_info(path):
    """(node names, parents, set of nodes with a physics shape, shape count per node) or None."""
    x = xmd_module()
    if not x or not path:
        return None
    try:
        m = x.load(path)
    except Exception:
        return None
    per = {}
    for s in m.shapes:
        per[s[0x28]] = per.get(s[0x28], 0) + 1
    return [n.name for n in m.nodes], [n.parent for n in m.nodes], set(per), per


# ---------------------------------------------------------------------------------------------------------------------
# one file
# ---------------------------------------------------------------------------------------------------------------------
def other(i, rec_name, names):
    """Note for a record that carries another node's name than the node whose number it sits under."""
    if names and i < len(names) and rec_name[:15] != names[i][:15]:
        return "   <- THE GAME GIVES THIS RECORD TO NODE %d %s" % (i, names[i])
    return ""


def body_line(i, b, mark, names=None):
    return "  %3d %s %-15s id %-3d density %-5s inertia %-5s flags %-28s collides with %s%s%s" % (
        i, mark, b["name"], b["id"], g(b["density"]),
        "x" + g(b["inertia_scale"]) if b["flags"] & 0x10000 else "(hdr)", bits(b["flags"], BODY_FLAGS),
        bits(b["collide_mask"], CLASS_BITS),
        "" if (b["unk_14"], b["unk_24"], b["unk_30"]) == (-1, 0, 0) else
        "  unk_14 %d unk_24 %X unk_30 %X" % (b["unk_14"], b["unk_24"], b["unk_30"]),
        other(i, b["name"], names))


def joint_text(j, table3=False):
    """The fields the filler of the record's type reads, in words."""
    t = j["type"]
    if t == 8:
        return ("twist %s..%s swing %s deg; springs swing %s twist %s joint %s; dampers twist %s swing %s; "
                "projection %s" % (g(j["twist_low"]), g(j["twist_high"]), g(j["swing"]), g(j["swing_spring"]),
                                   g(j["twist_spring"]), g(j["joint_spring"]), g(j["twist_damper"]),
                                   g(j["swing_damper"]), g(j["projection"])))
    if t == 9:
        return "hinge %s..%s deg; spring %s; projection %s" % (
            g(j["hinge_low"]), g(j["hinge_high"]), g(j["swing_spring"]), g(j["projection"]))
    if t == 10:
        v = j["spring_target"]
        return "all six motions locked; " + ("breaks at force %s, torque %s" % (g(v / 10.0), g(v * 10.0))
                                              if v else "does not break")
    if t == 11:
        lo, hi = (j["min_distance"], j["max_distance"]) if table3 else (0.0, j["projection"])
        return "distance %s..%s; spring %s damper %s target %s" % (
            g(lo), g(hi), g(j["swing_spring"]), g(j["swing_damper"]), g(j["spring_target"]))
    return "(a type no file uses in a record the game reads)"


def joint_line(i, j, mark, names=None):
    return "  %3d %s %-15s type %-2d %-9s id %-3d %s%s" % (
        i, mark, j["name"], j["type"], JOINT_TYPES.get(j["type"], "?"), j["id"], joint_text(j),
        other(i, j["name"], names))


def link_line(i, j, names):
    def nm(k):
        return "%d %s" % (k, names[k]) if names and 0 <= k < len(names) else str(k)
    s = "  %3d %-15s type %-2d %-9s id %-3d %s <-> %s  %s" % (
        i, j["name"], j["type"], JOINT_TYPES.get(j["type"], "?"), j["id"], nm(j["node_a"]), nm(j["node_b"]),
        joint_text(j, True))
    if i >= LINKS_READ:
        s += "  (slot not read by the game: it walks 200)"
    return s


def show(path, everything=False, named=False):
    with open(path, "rb") as f:
        x = Xnv(f.read())
    info = model_info(model_path(path))
    names = info[0] if info else None
    shaped = info[2] if info else None
    print("%s: %d bytes%s" % (os.path.basename(path), x.size, "" if x.size == SIZE else "  (not %d!)" % SIZE))
    print("header")
    print("  +00 model_name      %s   (16 bytes; read only to tell three special models apart)" % x.model_name)
    print("  +10 unk_10          %s   (not read)" % g(x.unk_10))
    print("  +14 unk_14, unk_16  %d, %d   (not read)" % (x.unk_14, x.unk_16))
    print("  +18 unk_18          %08X   (looks like a left-over pointer, not read)" % x.unk_18)
    print("  +1C inertia_scale   %s   (bodies without OWN_INERTIA_SCALE; below 1 the game takes 1)"
          % g(x.inertia_scale))
    print("  +20 count           %d   (records per table: table 2 at %Xh, table 3 at %Xh, end %Xh)"
          % (x.count, x.t2, x.t3, x.end))
    print("  +24 count2          %d   (not read)" % x.count2)
    if info:
        wrong = [i for i in sorted(shaped) if i < x.count and x.bodies[i]["name"][:15] != names[i][:15]]
        print("model: %d nodes, %d of them with physics shapes (marked *: the only records the game reads)"
              % (len(names), len(shaped)))
        if wrong:
            print("  %d of those records carry another node's name (the game goes by the number alone)" % len(wrong))
    else:
        print("model: not found beside the file (records of nodes without physics shapes are never read)")

    def mark(i):
        return ("*" if i in shaped else " ") if info else "?"

    def wanted(i, name):
        if everything:
            return True
        if named or not info:
            return name != FREE
        return i in shaped

    print("bodies: table 1, by node number (+%Xh, %Xh bytes each)" % (x.t1, BODY))
    for i, b in enumerate(x.bodies):
        if wanted(i, b["name"]):
            print(body_line(i, b, mark(i), names))
    print("joints: table 2, a node's body to the nearest ancestor with a body (+%Xh, %Xh bytes each)"
          % (x.t2, JOINT))
    for i, j in enumerate(x.joints):
        if wanted(i, j["name"]):
            print(joint_line(i, j, mark(i), names))
    print("links: table 3, between any two bodies (+%Xh, %Xh bytes each; used when +70h is not 0)" % (x.t3, JOINT))
    k = 0
    for i, j in enumerate(x.links):
        if everything or j["enabled"]:
            print(link_line(i, j, names))
            k += 1
    if not k:
        print("  none")
    return 0


# ---------------------------------------------------------------------------------------------------------------------
# all files
# ---------------------------------------------------------------------------------------------------------------------
class Seen:
    """Values of one field: the set while it is small, then only the range and the count."""

    def __init__(self, fmt=g, keep=8):
        self.vals = {}
        self.fmt = fmt
        self.keep = keep
        self.n = 0

    def add(self, v):
        self.n += 1
        self.vals[v] = self.vals.get(v, 0) + 1

    def __str__(self):
        if not self.vals:
            return "-"
        ks = sorted(self.vals)
        if len(ks) <= self.keep:
            out = []                                     # two floats that print alike are shown as one value
            for k in ks:
                t = self.fmt(k)
                if out and out[-1][0] == t:
                    out[-1][1] += self.vals[k]
                else:
                    out.append([t, self.vals[k]])
            return ", ".join("%s (%d)" % (t, n) for t, n in out)
        top = sorted(self.vals.items(), key=lambda kv: -kv[1])[:4]
        return "%d values, %s .. %s; most often %s" % (
            len(ks), self.fmt(ks[0]), self.fmt(ks[-1]), ", ".join("%s (%d)" % (self.fmt(k), c) for k, c in top))


def hx(v):
    return "%Xh" % v


HEXED = ("flags", "collide_mask", "unk_24", "unk_30")
BKEYS = ("unk_14", "id", "inertia_scale", "flags", "unk_24", "density", "collide_mask", "unk_30")
JKEYS = ("type", "unk_24", "id", "unk_2c", "max_distance", "min_distance", "twist_damper", "twist_low",
         "twist_high", "swing", "swing_spring", "twist_spring", "hinge_low", "hinge_high", "joint_spring",
         "swing_damper", "spring_target", "node_a", "node_b", "unk_6c", "enabled", "projection")


class Group:
    def __init__(self, keys):
        self.n = 0
        self.f = {k: Seen(hx if k in HEXED else g) for k in keys}

    def add(self, rec):
        self.n += 1
        for k, s in self.f.items():
            s.add(rec[k])

    def lines(self, keys):
        return ["    %-14s %s" % (k, self.f[k]) for k in keys]

    def varying(self, skip=()):
        ks = [k for k, s in self.f.items() if len(s.vals) > 1 and k not in skip]
        return ", ".join(ks) if ks else "none"


def stats(folder):
    listing = sorted(os.listdir(folder))
    lset = set(listing)
    files = [f for f in listing if f.upper().endswith(".XNV")]
    if not files:
        print("no *.XNV in %s" % folder)
        return 1
    broken = []                      # (file, what): something the layout or the reading of the code did not expect

    def bad(f, what):
        broken.append((f, what))

    head = {k: Seen(hx if k == "unk_18" else g, 10) for k in
            ("unk_10", "unk_14", "unk_16", "unk_18", "inertia_scale", "count", "count2")}
    name_len = Seen(g, 10)
    b_read, b_named, b_free = Group(BKEYS), Group(BKEYS), Group(BKEYS)
    j_read = {t: Group(JKEYS) for t in TYPES_SEEN}
    j_named, j_free = Group(JKEYS), Group(JKEYS)
    l_used = {t: Group(JKEYS) for t in TYPES_SEEN}
    l_free = Group(JKEYS)
    own_inertia = Seen(g)
    flag_bits = Seen(hx, 40)
    mask_bits = Seen(lambda b: CLASS_BITS.get(b, hx(b)), 40)
    prefixes = Seen(str, 40)
    nodes_seen = Seen(g, 4)
    c = dict(files=0, with_model=0, bodies=0, links=0, links_files=0, name_other=0, links_skipped=0,
             shaped_free=0, shaped_free_files=0, tail_named=0)
    shifted = []                     # (dynamic bodies under a wrong record, all wrong, shaped, file, header name)

    for f in files:
        p = os.path.join(folder, f)
        with open(p, "rb") as fh:
            d = fh.read()
        if len(d) != SIZE:
            bad(f, "size %d, not %d" % (len(d), SIZE))
        try:
            x = Xnv(d)
        except ValueError as e:
            bad(f, str(e))
            continue
        c["files"] += 1
        for k in head:
            head[k].add(getattr(x, k))
        name_len.add(len(x.model_name))
        if x.count != N or x.count2 != N:
            bad(f, "counts %d and %d, not %d" % (x.count, x.count2, N))
        if x.end != len(d):
            bad(f, "tables end at %Xh, file is %Xh" % (x.end, len(d)))
        stem = os.path.splitext(f)[0]
        own = stem.split("_", 1)[1] if "_" in stem else stem
        if x.model_name.upper() != (own + ".XMD").upper():
            c["name_other"] += 1
        info = model_info(model_path(p, lset))
        names, shaped = None, None
        if info:
            c["with_model"] += 1
            names, parents, shaped, per = info
            nodes_seen.add(len(names))
            if len(names) > x.count:
                bad(f, "model has %d nodes, more than the %d records" % (len(names), x.count))
            if any(i >= x.count for i in shaped):
                bad(f, "a physics shape on a node beyond the tables")
            inside = [i for i in sorted(shaped) if i < x.count]
            wrong = [i for i in inside if x.bodies[i]["name"][:15] != names[i][:15]
                     or x.joints[i]["name"][:15] != names[i][:15]]
            free = [i for i in inside if x.bodies[i]["name"] == FREE]
            if wrong:
                shifted.append((len([i for i in wrong if dynamic(names[i])]), len(wrong), len(inside), f,
                                x.model_name))
            if free:
                c["shaped_free"] += len(free)
                c["shaped_free_files"] += 1
            if any(x.bodies[i]["name"] != FREE or x.joints[i]["name"] != FREE
                   for i in range(len(names), x.count)):
                c["tail_named"] += 1
        else:
            bad(f, "no model beside it (names and shapes not compared)")
        for i in range(x.count):
            b, j = x.bodies[i], x.joints[i]
            read = shaped is None and b["name"] != FREE or shaped is not None and i in shaped
            if read:
                b_read.add(b)
                c["bodies"] += 1
                if b["flags"] & 0x10000:
                    own_inertia.add(b["inertia_scale"])
                nm = names[i] if names else b["name"]
                prefixes.add(nm.split("_", 1)[0] + "_" if "_" in nm else nm)
                for bit in range(32):
                    if b["flags"] >> bit & 1:
                        flag_bits.add(1 << bit)
                    if b["collide_mask"] >> bit & 1:
                        mask_bits.add(1 << bit)
                if b["flags"] & ~(sum(BODY_FLAGS) | BODY_FLAGS_DATA):
                    bad(f, "table 1 record %d: flags %Xh hold a bit not met before" % (i, b["flags"]))
                if (b["unk_14"], b["unk_24"], b["unk_30"]) != (-1, 0, 0) and b["name"] != FREE:
                    bad(f, "table 1 record %d: unk_14 %d unk_24 %X unk_30 %X, not -1 0 0"
                        % (i, b["unk_14"], b["unk_24"], b["unk_30"]))
                if j["type"] in j_read:
                    j_read[j["type"]].add(j)
                else:
                    bad(f, "table 2 record %d (%s): type %d" % (i, j["name"], j["type"]))
            elif b["name"] == FREE:
                b_free.add(b)
                j_free.add(j)
            else:
                b_named.add(b)
                j_named.add(j)
        n_links = 0
        for i, j in enumerate(x.links):
            if not j["enabled"]:
                l_free.add(j)
                continue
            n_links += 1
            if i >= LINKS_READ:
                bad(f, "table 3 link in slot %d, beyond the 200 the game walks" % i)
            if j["type"] in l_used:
                l_used[j["type"]].add(j)
            else:
                bad(f, "table 3 link %d: type %d" % (i, j["type"]))
            if names is not None and not (0 <= j["node_a"] < len(names) and 0 <= j["node_b"] < len(names)):
                bad(f, "table 3 link %d: node %d or %d is not in the model" % (i, j["node_a"], j["node_b"]))
            elif shaped is not None and (j["node_a"] not in shaped or j["node_b"] not in shaped):
                c["links_skipped"] += 1
        c["links"] += n_links
        c["links_files"] += 1 if n_links else 0

    print("%d files, %d with their model read (nodes per model: %s)" % (c["files"], c["with_model"], nodes_seen))
    print("header (28h bytes)")
    print("    %-14s lengths %s; differs from the file's own name in %d files"
          % ("model_name", name_len, c["name_other"]))
    for k in ("unk_10", "unk_14", "unk_16", "unk_18", "inertia_scale", "count", "count2"):
        print("    %-14s %s" % (k, head[k]))

    print("table 1, records the game reads (the node has a physics shape): %d" % b_read.n)
    for ln in b_read.lines(BKEYS):
        print(ln)
    print("    inertia_scale where OWN_INERTIA_SCALE is set: %s" % own_inertia)
    print("    flag bits: %s" % flag_bits)
    print("    collide_mask bits: %s" % mask_bits)
    print("    node name prefixes: %s" % prefixes)
    print("  named records of nodes without a shape (never read): %d; free slots (%s): %d, fields that vary there: %s"
          % (b_named.n, FREE, b_free.n, b_free.varying()))

    never2 = ("unk_24", "unk_2c", "unk_6c", "max_distance", "min_distance", "node_a", "node_b", "enabled")
    for t in TYPES_SEEN:
        gr = j_read[t]
        print("table 2, records the game reads, type %d %s: %d" % (t, JOINT_TYPES[t], gr.n))
        if gr.n:
            keys = [k for k in READ_BY_TYPE[t] if k not in ("max_distance", "min_distance")]
            if t == 11:
                keys.insert(0, "projection")          # serves as the largest distance in table 2
            for ln in gr.lines(["id"] + keys):
                print(ln)
            print("    not read for this type and not constant: %s"
                  % gr.varying(skip=["id", "type"] + keys))
    print("  never read in table 2 (all types): %s" % "; ".join(
        "%s %s" % (k, _merge([j_read[t].f[k] for t in TYPES_SEEN])) for k in never2))
    print("  named records of nodes without a shape (never read): %d; free slots: %d" % (j_named.n, j_free.n))

    never3 = ("unk_24", "unk_2c", "unk_6c")
    for t in TYPES_SEEN:
        gr = l_used[t]
        print("table 3, links in use (+70h not 0), type %d %s: %d" % (t, JOINT_TYPES[t], gr.n))
        if gr.n:
            keys = list(READ_BY_TYPE[t])
            for ln in gr.lines(["id", "enabled"] + keys):
                print(ln)
    print("  never read in table 3: %s" % "; ".join(
        "%s %s" % (k, _merge([l_used[t].f[k] for t in TYPES_SEEN])) for k in never3))
    print("  %d links in %d files; %d of them name a node without a physics shape (the game skips such a link); "
          "slots not in use: %d" % (c["links"], c["links_files"], c["links_skipped"], l_free.n))

    print("records and nodes")
    print("  %d bodies in all; %d shaped nodes in %d files sit on a free slot (they get the slot's values)"
          % (c["bodies"], c["shaped_free"], c["shaped_free_files"]))
    print("  %d files have named records beyond the model's node count" % c["tail_named"])
    shifted.sort(key=lambda r: (-r[0], -r[1], r[3]))
    print("  %d files where a shaped node sits under a record that carries ANOTHER node's name "
          "(file, header name: physics-driven bodies hit / all bodies hit / bodies):" % len(shifted))
    for dyn, wrong, total, f, hname in shifted[:16]:
        print("    %-20s %-12s %3d / %3d / %3d" % (f, hname, dyn, wrong, total))
    if len(shifted) > 16:
        rest = shifted[16:]
        print("    and %d more with %d..%d physics-driven bodies hit: %s" % (
            len(rest), min(r[0] for r in rest), max(r[0] for r in rest),
            " ".join(os.path.splitext(r[3])[0].split("_", 1)[-1] for r in rest)))

    print("broken assumptions: %d" % len(broken))
    kinds = {}
    for f, what in broken:
        key = "".join(ch for ch in what if not ch.isdigit())[:50]
        kinds.setdefault(key, []).append((f, what))
    for key, items in sorted(kinds.items(), key=lambda kv: -len(kv[1])):
        fs = sorted(set(i[0] for i in items))
        print("  %d x in %d files, e.g. %s: %s" % (len(items), len(fs), items[0][0], items[0][1]))
    return 0


def _merge(seens):
    m = Seen(seens[0].fmt, 6)
    for s in seens:
        for k, n in s.vals.items():
            m.vals[k] = m.vals.get(k, 0) + n
    return str(m)


# ---------------------------------------------------------------------------------------------------------------------
# the mod's check, and changing a file
# ---------------------------------------------------------------------------------------------------------------------
MILLION, BILLION = 1e6, 1e9


def _positive(d, o, most):
    v = struct.unpack_from("<f", d, o)[0]
    return v == v and 0.0 <= v <= most


def _sized(d, o, count, most):
    return all(v == v and abs(v) <= most for v in struct.unpack_from("<%df" % count, d, o))


def problem(d):
    """None when the mod gives the file to the game, else what is wrong: the same rules, in the same order, as
    XnvProblem in src/xmdcheck.h."""
    if len(d) != SIZE:
        return "not the size of the game's physics files"
    if struct.unpack_from("<I", d, 0x20)[0] != N:
        return "the record count is not the game's"
    if not _positive(d, 0x1C, MILLION):
        return "the inertia scale in the header is not a sane number"
    t1, t2, t3 = HEAD, HEAD + N * BODY, HEAD + N * BODY + N * JOINT
    for i in range(N):
        b = t1 + i * BODY
        if not _positive(d, b + 0x28, MILLION):
            return "a body's density is not a sane number"
        if struct.unpack_from("<I", d, b + 0x20)[0] & 0x10000 and not _positive(d, b + 0x1C, MILLION):
            return "a body's inertia scale is not a sane number"
        j = t2 + i * JOINT
        if not 8 <= struct.unpack_from("<I", d, j + 0x20)[0] <= 11:
            return "a joint of a type the game's files do not use"
        if not _sized(d, j + 0x38, 11, BILLION) or not _sized(d, j + 0x74, 1, BILLION):
            return "a joint's value is not a sane number"
    for i in range(LINKS_READ):
        l = t3 + i * JOINT
        if not struct.unpack_from("<I", d, l + 0x70)[0]:
            continue
        if not 8 <= struct.unpack_from("<I", d, l + 0x20)[0] <= 11:
            return "a link of a type the game's files do not use"
        if not _sized(d, l + 0x30, 13, BILLION) or not _sized(d, l + 0x74, 1, BILLION):
            return "a link's value is not a sane number"
    return None


def validate(path):
    files = [path]
    if os.path.isdir(path):
        files = [os.path.join(path, f) for f in sorted(os.listdir(path)) if f.upper().endswith(".XNV")]
    bad = 0
    for f in files:
        with open(f, "rb") as h:
            why = problem(h.read())
        if why:
            bad += 1
            print("%s: %s" % (os.path.basename(f), why))
    print("%d file(s), %d refused" % (len(files), bad))
    return 1 if bad else 0


HEADER_FIELDS = {"inertia_scale": (0x1C, "f")}
BODY_FIELDS = {"inertia_scale": (0x1C, "f"), "flags": (0x20, "I"), "density": (0x28, "f"), "collide_mask": (0x2C, "I")}
JOINT_FIELDS = {"type": (0x20, "I"), "id": (0x28, "I"), "max_distance": (0x30, "f"), "min_distance": (0x34, "f"),
                "twist_damper": (0x38, "f"), "twist_low": (0x3C, "f"), "twist_high": (0x40, "f"), "swing": (0x44, "f"),
                "swing_spring": (0x48, "f"), "twist_spring": (0x4C, "f"), "hinge_low": (0x50, "f"),
                "hinge_high": (0x54, "f"), "joint_spring": (0x58, "f"), "swing_damper": (0x5C, "f"),
                "spring_target": (0x60, "f"), "node_a": (0x64, "i"), "node_b": (0x68, "i"), "enabled": (0x70, "I"),
                "projection": (0x74, "f")}
TABLES = {"body": (HEAD, BODY, BODY_FIELDS, 20), "joint": (HEAD + N * BODY, JOINT, JOINT_FIELDS, 32),
          "link": (HEAD + N * BODY + N * JOINT, JOINT, JOINT_FIELDS, 32)}


def _place(d, what):
    """(offset, struct code) of header.FIELD or TABLE.RECORD.FIELD."""
    parts = what.split(".")
    if parts[0] == "header" and len(parts) == 2:
        fields, base = HEADER_FIELDS, 0
    elif parts[0] in TABLES and len(parts) >= 3:
        start, size, fields, name_len = TABLES[parts[0]]
        rec = ".".join(parts[1:-1])                      # a node name has no dot, but be exact anyway
        if rec.isdigit():
            i = int(rec)
            if i >= N:
                raise ValueError("%s: a table has records 0..%d" % (what, N - 1))
        else:
            hits = [k for k in range(N) if cstr(d[start + k * size:start + k * size + name_len]) == rec]
            if len(hits) != 1:
                raise ValueError("%s: %d records are named %s; give the record's number" % (what, len(hits), rec))
            i = hits[0]
        base = start + i * size
    else:
        raise ValueError("%s: write header.FIELD, body.N.FIELD, joint.N.FIELD or link.N.FIELD" % what)
    if parts[-1] not in fields:
        raise ValueError("%s: no field %s; there are: %s" % (what, parts[-1], ", ".join(sorted(fields))))
    off, code = fields[parts[-1]]
    return base + off, code


def set_values(src_path, out_path, changes):
    with open(src_path, "rb") as h:
        d = bytearray(h.read())
    why = problem(bytes(d))
    if why:
        print("%s is not a sound XNV: %s" % (src_path, why))
        return 1
    try:
        for c in changes:
            if "=" not in c:
                raise ValueError("%s: write WHAT=VALUE" % c)
            what, value = c.split("=", 1)
            o, code = _place(d, what)
            v = float(value) if code == "f" else int(value, 0)
            old = struct.unpack_from("<" + code, d, o)[0]
            struct.pack_into("<" + code, d, o, v)
            print("%s: %s -> %s   (at %04Xh)" % (what, g(old) if code == "f" else old, g(v) if code == "f" else v, o))
    except (ValueError, struct.error) as e:
        print(e)
        return 1
    why = problem(bytes(d))
    if why:
        print("not written: the mod would refuse the result (%s)" % why)
        return 1
    if os.path.abspath(src_path) == os.path.abspath(out_path):
        print("not written: the result must be another file than the source")
        return 1
    with open(out_path, "wb") as h:
        h.write(d)
    print("written: %s" % out_path)
    return 0


def main(a):
    if len(a) == 2 and a[0] == "--stats":
        return stats(a[1])
    if len(a) == 2 and a[0] == "validate":
        return validate(a[1])
    if len(a) >= 4 and a[0] == "set":
        return set_values(a[1], a[2], a[3:])
    paths = [x for x in a if not x.startswith("--")]
    if len(paths) != 1 or any(x not in ("--all", "--named") for x in a if x.startswith("--")):
        print(__doc__)
        return 2
    return show(paths[0], "--all" in a, "--named" in a)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
