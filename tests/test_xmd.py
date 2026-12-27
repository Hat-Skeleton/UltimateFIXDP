#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests of tools/xmd.py on a made-up model (no game file is needed, none is in the repository).

    python3 tests/test_xmd.py [OUT.XMD]

Checks: the made-up model is rebuilt to the same bytes; its triangles survive OBJ export and import; a changed OBJ (moved
points, more triangles) is imported with bones, weights and colours taken from the nearest original vertex, new strips, new
boxes and counts; the strip builder returns exactly the triangles it was given; `smooth` makes four triangles of one, keeps
the old vertices, keeps a closed thing closed, rounds a ball and an open rim, leaves folds, corners and a seam with an
unchosen mesh alone, holds a new point within its limit and joins the weights; every rule of the validator refuses the damage aimed at it. With OUT.XMD the made-up model is also written there (tests/test_xmdcheck.cpp reads it).
"""
import contextlib, io, math, os, random, shutil, struct, sys, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import xmd

failed = 0


def check(ok, what):
    global failed
    if not ok:
        failed += 1
        print("FAIL: %s" % what, file=sys.stderr)


def identity():
    return (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0)


def made_up(skin=2, colour=True, uv2=True, collision=True):
    """A box of twelve triangles on two bones, with one physics shape and (optionally) a collision floor."""
    m = xmd.Model()
    vf = 0x8000 | (0x20 if colour else 0) | (0x40 if uv2 else 0)
    s0 = 20 if skin else 20
    s1 = 12 + (4 if colour else 0) + (4 if uv2 else 0)
    head = bytearray(0xB0)
    head[0:4] = xmd.MAGIC
    struct.pack_into("<H", head, 0x32, vf)
    head[0x34], head[0x35], head[0x39], head[0x3A] = skin, 0, s0, s1
    m.head = bytes(head)
    m.materials = [b"BOX_A".ljust(16, b"\0")]
    for i, (name, parent, t) in enumerate((("M_ROOT", 0xFF, (0, 0, 0)), ("N_LOW", 0, (0, 0, 0)), ("N_HIGH", 1, (0, 2.0, 0)))):
        n = xmd.Node()
        n.name_raw = name.encode().ljust(15, b"\0")
        n.parent = parent
        loc = list(identity())
        loc[12:15] = t
        n.local = tuple(loc)
        world_y = 2.0 if i == 2 else 0.0
        inv = list(identity())
        inv[13] = -world_y
        n.inverse = tuple(inv)
        m.nodes.append(n)
    m.palettes = [[1, 2]]
    x = xmd.Mesh()
    x.name_raw = b"_01_BOX".ljust(14, b"\0")
    x.material, x.unk10, x.node, x.flags = 0, -1, 1, 0x141
    x.palette, x.weights, x.tail = 0, skin or 1, bytes(10)
    corners = [(sx, sy, sz) for sy in (0.0, 4.0) for sz in (-1.0, 1.0) for sx in (-1.0, 1.0)]
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    verts0, verts1, tris = [], [], []
    for q in quads:
        a, b, c = (corners[q[0]], corners[q[1]], corners[q[2]])
        nrm = xmd.normalize(xmd.cross(xmd.sub(b, a), xmd.sub(c, a)))
        nrm = tuple(v * xmd.FRONT for v in nrm)
        base = len(verts0)
        for j, ci in enumerate(q):
            p = corners[ci]
            uv = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))[j]
            w_high = 100 if p[1] > 2 else (50 if skin > 1 and j % 2 else 0)
            bones = (1, 0, 0, 0) if w_high == 100 else (0, 1, 0, 0)
            weights = (100, 0, 0, 0) if w_high in (0, 100) else (50, 50, 0, 0)
            if skin:
                verts0.append((p[0], p[1], p[2], 0.0, uv[0], uv[1]) + bones + weights)
            else:
                verts0.append((p[0], p[1], p[2], uv[0], uv[1], 0, 0, 0, 0))
            v1 = nrm + (1.0, 0.0, 0.0)
            if uv2:
                v1 += (uv[0] * 0.5, uv[1] * 0.5)
            if colour:
                v1 += (200 - 10 * j, 200 - 10 * j, 200 - 10 * j, 255)
            verts1.append(v1)
        tris += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
    x.verts0, x.verts1, x.extra1, x.asis = verts0, verts1, b"", {}
    x.strip = xmd.stripify(tris)
    x.center = x.extent = (0.0, 0.0, 0.0)
    x.radius = 0.0
    m.meshes = [x]
    m.set_bounds(x)
    m.set_model_bounds(True)
    m.shapes = [struct.pack("<9fIBBHI", 0, 1, 0, 0, 0, 0, 1, 1, 1, 2, 1, 0, 0, 0)]
    if collision:
        m.cvectors = [(-5.0, 0.0, -5.0), (5.0, 0.0, -5.0), (5.0, 0.0, 5.0), (-5.0, 0.0, 5.0), (0.0, 1.0, 0.0)]
        m.cindices = [0, 1, 2, 0, 2, 3]
        m.cattrs = [0x31, 0, 0, 0, 4, 0x31, 0, 0, 0, 4]
        m.groups = [(-1, 0, 6, 0, 0)]
    return m


def points(pts):
    """Vertices for made-up points: one a point, the normal pointing away from the middle."""
    mid = (0.0, 2.0, 0.0)
    v0, v1 = [], []
    for p in pts:
        nrm = xmd.normalize(xmd.sub(p, mid))
        uv = (0.5 + math.atan2(nrm[2], nrm[0]) / (2 * math.pi), 0.5 - nrm[1] / 2)
        bones = (1, 0, 0, 0) if p[1] > 2 else (0, 1, 0, 0)
        v0.append((p[0], p[1], p[2], 0.0, uv[0], uv[1]) + bones + (100, 0, 0, 0))
        v1.append(nrm + (1.0, 0.0, 0.0) + (uv[0] * 0.5, uv[1] * 0.5) + (200, 200, 200, 255))
    return v0, v1


def reshape(m, pts, tris):
    """Give the made-up model's mesh other points."""
    x = m.meshes[0]
    x.verts0, x.verts1 = points(pts)
    x.strip = xmd.stripify(tris)
    m.set_bounds(x)
    m.set_model_bounds(True)
    return m


def add_mesh(m, pts, tris):
    """A second mesh, named _02_REST, with points of its own."""
    xa = m.meshes[0]
    x = xmd.Mesh()
    x.name_raw = b"_02_REST".ljust(14, b"\0")
    x.material, x.unk10, x.node, x.flags = xa.material, xa.unk10, xa.node, xa.flags
    x.palette, x.weights, x.tail = xa.palette, xa.weights, xa.tail
    x.verts0, x.verts1 = points(pts)
    x.extra1, x.asis = b"", {}
    x.center = x.extent = (0.0, 0.0, 0.0)
    x.radius = 0.0
    x.strip = xmd.stripify(tris)
    m.meshes.append(x)
    m.set_bounds(x)
    m.set_model_bounds(True)
    return m


def ball(squeezed, faceted=False):
    """Twenty triangles round the point (0, 2, 0), every corner at the distance 1; `squeezed`: one corner is moved
    next to another, which leaves one very short edge between long ones."""
    f = (1 + math.sqrt(5)) / 2
    pts = [(-1, f, 0), (1, f, 0), (-1, -f, 0), (1, -f, 0), (0, -1, f), (0, 1, f), (0, -1, -f), (0, 1, -f), (f, 0, -1), (f, 0, 1), (-f, 0, -1), (-f, 0, 1)]
    tris = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8),
            (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    pts = [xmd.normalize(p) for p in pts]
    if squeezed:
        pts[1] = xmd.normalize(tuple(pts[0][i] * 0.97 + pts[1][i] * 0.03 for i in range(3)))
    pts = [(p[0], p[1] + 2.0, p[2]) for p in pts]
    if not faceted:
        return reshape(made_up(3), pts, tris)
    m = reshape(made_up(3), [pts[i] for t in tris for i in t], [(i * 3, i * 3 + 1, i * 3 + 2) for i in range(len(tris))])
    x = m.meshes[0]
    for i in range(len(tris)):
        a, b, c = (x.verts0[i * 3 + j][:3] for j in range(3))
        nrm = tuple(v * xmd.FRONT for v in xmd.normalize(xmd.cross(xmd.sub(b, a), xmd.sub(c, a))))
        for j in range(3):
            x.verts1[i * 3 + j] = nrm + x.verts1[i * 3 + j][3:]
    return m


def tube(sides):
    """An open tube round the Y axis, radius 1, from y = 1 to y = 3."""
    pts = [(math.cos(2 * math.pi * i / sides), y, math.sin(2 * math.pi * i / sides)) for y in (1.0, 3.0) for i in range(sides)]
    tris = []
    for i in range(sides):
        j = (i + 1) % sides
        tris += [(i, sides + i, j), (j, sides + i, sides + j)]
    return reshape(made_up(3), pts, tris)


def fan(sides):
    """A flat fan of triangles round the point (0, 2, 0), radius 1, looking up."""
    pts = [(0.0, 2.0, 0.0)] + [(math.cos(2 * math.pi * i / sides), 2.0, math.sin(2 * math.pi * i / sides)) for i in range(sides)]
    return reshape(made_up(3), pts, [(0, 1 + (i + 1) % sides, 1 + i) for i in range(sides)])


def soup(m, x):
    pos = m.positions(x)
    out = []
    for t in x.triangles():
        k = [pos[i] for i in t]
        r = min(range(3), key=lambda j: k[j])
        out.append(tuple(k[(r + j) % 3] for j in range(3)))
    return sorted(out)


def main():
    tmp = tempfile.mkdtemp(prefix="xmdtest")
    try:
        with contextlib.redirect_stdout(io.StringIO()) as quiet:     # the tool's own lines
            run(tmp, quiet)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("test_xmd: %d checks failed" % failed)
    return 1 if failed else 0


def run(tmp, quiet):
    out = sys.argv[1] if len(sys.argv) > 1 else None

    # 1. the made-up model: valid, and the same bytes after a rebuild, in every vertex layout
    for skin in (0, 1, 2, 3):
        for colour in (False, True):
            for uv2 in (False, True):
                m = made_up(skin, colour, uv2)
                d = m.build()
                check(xmd.problem(d) is None, "made-up model (skin %d) refused: %s" % (skin, xmd.problem(d)))
                check(xmd.Model.parse(d).build() == d, "made-up model (skin %d) changes when rebuilt" % skin)
    m = made_up()
    d = m.build()
    if out:
        with open(out, "wb") as f:
            f.write(d)
        # the same box hung on one bone with no weights, for the C++ test's rigid rules
        with open(os.path.splitext(out)[0] + "_rigid.XMD", "wb") as f:
            f.write(made_up(0).build())
    src = os.path.join(tmp, "BOX.XMD")
    with open(src, "wb") as f:
        f.write(d)
    check(len(m.meshes[0].triangles()) == 12, "the box has twelve triangles")

    # 2. the strip builder: the triangles that come out are the triangles that went in, winding kept
    random.seed(7)
    for trial in range(60):
        nv = random.randrange(4, 40)
        tris = set()
        for _ in range(random.randrange(1, 60)):
            a, b, c = random.sample(range(nv), 3)
            r = min((a, b, c), (b, c, a), (c, a, b))
            tris.add(r)
        tris = sorted(tris)
        x = xmd.Mesh()
        x.strip = xmd.stripify(tris)
        back = sorted(min((a, b, c), (b, c, a), (c, a, b)) for a, b, c in x.triangles())
        check(back == tris, "strips lose or turn triangles (trial %d)" % trial)
        check(all(i < nv or i == xmd.RESTART for i in x.strip), "strips hold a wrong index")
    grid = [(r * 9 + c, r * 9 + c + 1, (r + 1) * 9 + c) for r in range(8) for c in range(8)] + \
           [(r * 9 + c + 1, (r + 1) * 9 + c + 1, (r + 1) * 9 + c) for r in range(8) for c in range(8)]
    check(len(xmd.stripify(grid)) < len(grid) * 2, "a regular grid should strip to under two indices a triangle")

    # 3. OBJ out and in again: the same triangles in the same places, the same bones
    obj = os.path.join(tmp, "box.obj")
    xmd.cmd_obj(src, obj)
    back = os.path.join(tmp, "BOX2.XMD")
    xmd.cmd_import(src, obj, back)
    a, b = xmd.load(src), xmd.load(back)
    check(soup(a, a.meshes[0]) == soup(b, b.meshes[0]), "the triangles change in an export and import")
    check(sorted(a.meshes[0].verts0) == sorted(b.meshes[0].verts0), "positions, bones or weights change in an export and import")
    check(sorted(v[:3] + v[6:] for v in a.meshes[0].verts1) == sorted(v[:3] + v[6:] for v in b.meshes[0].verts1),
          "normals, second coordinates or colours change in an export and import")
    check(a.meshes[0].center == b.meshes[0].center and a.meshes[0].extent == b.meshes[0].extent, "the box changes")
    check(a.cindices == b.cindices and a.shapes == b.shapes and a.palettes == b.palettes, "collision, shapes or palettes change")
    with open(back, "rb") as f:
        check(xmd.problem(f.read()) is None, "the imported model is refused")

    # 4. a changed OBJ: every point moved up by 1 and pushed out, each triangle cut in three
    lines = open(obj).read().split("\n")
    vs = [l for l in lines if l.startswith("v ")]
    vts = [l for l in lines if l.startswith("vt ")]
    vns = [l for l in lines if l.startswith("vn ")]
    fs = [l for l in lines if l.startswith("f ")]
    pts = [[float(c) for c in l.split()[1:]] for l in vs]
    pts = [[p[0] * 2.0, p[1] + 1.0, p[2]] for p in pts]
    tex = [[float(c) for c in l.split()[1:]] for l in vts]
    nfs = []
    for l in fs:
        ids = [int(c.split("/")[0]) for c in l.split()[1:]]
        cen = [sum(pts[i - 1][k] for i in ids) / 3 for k in range(3)]
        pts.append(cen)
        tex.append([sum(tex[i - 1][k] for i in ids) / 3 for k in range(2)])
        n = len(pts)
        for j in range(3):
            p, q = ids[j], ids[(j + 1) % 3]
            nfs.append("f %d/%d %d/%d %d/%d" % (p, p, q, q, n, n))        # no normals: the tool must make them
    edited = os.path.join(tmp, "box_edit.obj")
    with open(edited, "w") as f:
        f.write("\n".join(["v %r %r %r" % tuple(p) for p in pts] + ["vt %r %r" % tuple(t) for t in tex] +
                          ["o m00__01_BOX"] + nfs) + "\n")
    res = os.path.join(tmp, "BOX3.XMD")
    xmd.cmd_import(src, edited, res)
    with open(res, "rb") as f:
        rd = f.read()
    c = xmd.Model.parse(rd)
    x = c.meshes[0]
    check(xmd.problem(rd) is None, "the changed model is refused: %s" % xmd.problem(rd))
    check(len(x.triangles()) == 36, "the changed box has 36 triangles, got %d" % len(x.triangles()))
    check(abs(x.center[1] - 3.0) < 1e-3 and abs(x.extent[0] - 2.0) < 1e-3 and abs(x.extent[1] - 2.0) < 1e-3,
          "the mesh's box follows the new points: %r %r" % (x.center, x.extent))
    hb = struct.unpack_from("<7f", rd, 0x3C)
    check(abs(hb[1] - 3.0) < 1e-3 and abs(hb[3] - 2.0) < 1e-3, "the model's box follows the mesh")
    check(abs(x.radius - math.sqrt(sum(e * e for e in x.extent))) < 1e-3, "the radius is the half diagonal")
    check(struct.unpack_from("<II", rd, 8) == (len(x.strip), len(x.verts0)), "the header counts follow")
    pos = c.positions(x)
    top = [v for v, p in zip(x.verts0, pos) if p[1] > 4.5]
    check(top and all(v[6:14] == (1, 0, 0, 0, 100, 0, 0, 0) for v in top), "the upper points keep the upper bone")
    nrm_ok = all(abs(math.sqrt(sum(c2 * c2 for c2 in v[:3])) - 1.0) < 2e-2 for v in x.verts1)
    tan_ok = all(abs(sum(v[i] * v[3 + i] for i in range(3))) < 5e-2 for v in x.verts1)
    check(nrm_ok and tan_ok, "made normals are unit and tangents square to them")
    # the normals must look out of the box (centre x = 0, z = 0)
    outward = sum(1 for v, p in zip(x.verts1, pos) if v[0] * p[0] + v[2] * p[2] + v[1] * (p[1] - 3.0) > 0)
    check(outward > len(pos) * 0.9, "made normals look outwards (%d of %d)" % (outward, len(pos)))
    check(all(v[8:12] in [(200 - 10 * j,) * 3 + (255,) for j in range(4)] for v in x.verts1), "colours come from the original")
    check(c.cindices == a.cindices and c.shapes == a.shapes, "collision and shapes stay")
    check(xmd.Model.parse(rd).build() == rd, "the changed model is rebuilt to the same bytes")

    # 5. glTF: it is JSON with the skeleton, a skin and all vertices
    import json, base64
    g = os.path.join(tmp, "box.gltf")
    xmd.cmd_gltf(src, g)
    j = json.load(open(g))
    check(len(j["skins"][0]["joints"]) == 3 and len(j["meshes"]) == 1, "glTF has the three nodes as joints and one mesh")
    prim = j["meshes"][0]["primitives"][0]
    check(j["accessors"][prim["attributes"]["POSITION"]]["count"] == 24 and j["accessors"][prim["indices"]]["count"] == 36,
          "glTF has 24 vertices and 36 indices")
    raw = base64.b64decode(j["buffers"][0]["uri"].split(",", 1)[1])
    check(len(raw) == j["buffers"][0]["byteLength"], "glTF buffer length")
    wv = j["bufferViews"][j["accessors"][prim["attributes"]["WEIGHTS_0"]]["bufferView"]]
    ws = struct.unpack_from("<96f", raw, wv["byteOffset"])
    check(all(abs(sum(ws[i * 4:i * 4 + 4]) - 1.0) < 1e-6 for i in range(24)), "glTF weights sum to one")

    # 6. the validator: every rule refuses the damage aimed at it
    def damaged(edit):
        b = bytearray(d)
        edit(b, struct.unpack_from("<19I", b, 0x64))
        return xmd.problem(bytes(b))

    def put(fmt, where_fn, value):
        def e(b, sec):
            struct.pack_into(fmt, b, where_fn(sec), value)
        return e
    rules = [
        ("shorter than a model's header", lambda b, s: b.__delitem__(slice(0x40, None))),
        ("not an XMD3 model", put("<B", lambda s: 3, 0x32)),
        ("the size in the header is not the file's", put("<I", lambda s: 4, len(d) + 16)),
        ("more than three weights a vertex", put("<B", lambda s: 0x34, 4)),
        ("an unknown body type", put("<B", lambda s: 0x35, 6)),
        ("a reserved header field is not zero", put("<B", lambda s: 0x36, 1)),
        ("the model's box is not a number", put("<I", lambda s: 0x40, 0x7F800000)),
        ("the number of nodes is out of range", put("<H", lambda s: 0x2A, 256)),
        ("no meshes or no texture sets", put("<H", lambda s: 0x2C, 0)),
        ("a count is out of range", put("<I", lambda s: 0x14, 0x10000)),
        ("the first vertex stream has an unknown size", put("<B", lambda s: 0x39, 28)),
        ("the second vertex stream has an unknown size", put("<B", lambda s: 0x3A, 12)),
        ("palettes do not fit the model's kind", put("<H", lambda s: 0x5A, 0)),
        ("a section the game's models never have", put("<I", lambda s: 0x64 + 15 * 4, 0x12345678)),
        ("the index section is not in the file", put("<I", lambda s: 0x64 + 10 * 4, 0)),
        ("an empty section has an offset", lambda b, s: (b.__setitem__(0x37, 0), None)[1]),
        ("a section lies outside the block before the indices", put("<I", lambda s: 0x64 + 1 * 4, 0xFFFFFF00)),
        ("the indices run past the end of the file", put("<I", lambda s: 8, 0x7FFFFFF)),
        ("the first vertex stream is not in the file", put("<I", lambda s: 0x64 + 11 * 4, 16)),
        ("the second vertex stream is not in the file", put("<I", lambda s: 0x64 + 12 * 4, len(d) - 8)),
        ("a texture set's name has no end", lambda b, s: b.__setitem__(slice(s[0], s[0] + 16), b"A" * 16)),
        ("a node's name has no end", lambda b, s: b.__setitem__(slice(s[1], s[1] + 15), b"A" * 15)),
        ("a node's parent does not come before it", put("<B", lambda s: s[1] + 0x90 + 15, 2)),
        ("a node's matrix is not a number", put("<I", lambda s: s[1] + 0x50, 0xFFC00000)),
        ("a palette's range is wrong", put("<H", lambda s: s[17], 1)),
        ("a palette names a node the model does not have", put("<B", lambda s: s[17] + 5, 3)),
        ("the palettes' total is not the header's", put("<I", lambda s: 0x5C, 3)),
        ("a mesh's name has no end", lambda b, s: b.__setitem__(slice(s[2], s[2] + 14), b"A" * 14)),
        ("a mesh field the game's models keep at -1 is not", put("<H", lambda s: s[2] + 0x10, 0)),
        ("a mesh hangs on a node the model does not have", put("<H", lambda s: s[2] + 0x12, 3)),
        ("a mesh's box is not a number", put("<I", lambda s: s[2] + 0x30, 0x7F800001)),
        ("a mesh has too few indices or a wrong number of vertices", put("<I", lambda s: s[2] + 0x34, 2)),
        ("a mesh's index or vertex range is out of step", put("<I", lambda s: s[2] + 0x3C, 1)),
        ("a mesh has more than three weights a vertex", put("<B", lambda s: s[2] + 0x45, 4)),
        ("a mesh field has a value the game's models never have", put("<B", lambda s: s[2] + 0x46, 2)),
        ("a reserved mesh field is not zero", put("<B", lambda s: s[2] + 0x4F, 1)),
        ("a mesh uses a palette the model does not have", put("<B", lambda s: s[2] + 0x44, 1)),
        ("an index points past its mesh's vertices", put("<H", lambda s: s[10] + 2, 24)),
        ("a vertex is bound to a bone its palette does not have", put("<B", lambda s: s[11] + 12, 2)),
        ("the meshes do not cover all indices and vertices", put("<I", lambda s: 8, struct.unpack_from("<I", d, 8)[0] + 1)),
        ("a physics shape is not a number", put("<I", lambda s: s[5], 0x7F800000)),
        ("a physics shape is out of range", put("<B", lambda s: s[5] + 0x28, 3)),
        ("the collision counts do not fit each other", put("<I", lambda s: 0x1C, 9)),
        ("a collision group's head is not as the game's models have it", put("<H", lambda s: s[6], 0)),
        ("a collision group's range is wrong", put("<I", lambda s: s[6] + 8, 3)),
        ("a collision triangle points past the points", put("<H", lambda s: s[8] + 4, 5)),
        ("a collision triangle's normal is past the points", put("<H", lambda s: s[9] + 8, 5)),
        ("a collision point is not a number", put("<I", lambda s: s[7] + 4, 0x7F800000)),
    ]
    for want, edit in rules:
        got = damaged(edit)
        check(got == want, "the damage for [%s] gave [%s]" % (want, got))
    check(damaged(lambda b, s: None) is None, "the undamaged model passes")
    # 6. smooth: four triangles for one, the old vertices where they were, closed stays closed, weights whole
    def edge_use(mm):
        use = {}
        xx = mm.meshes[0]
        ps = mm.positions(xx)
        for t in xx.triangles():
            for u, v in ((0, 1), (1, 2), (2, 0)):
                e = tuple(sorted((ps[t[u]], ps[t[v]])))
                use[e] = use.get(e, 0) + 1
        return use
    for skin in (0, 1, 2, 3):
        for halves in (False, True):
            src2 = os.path.join(tmp, "S%d.XMD" % skin)
            with open(src2, "wb") as f:
                f.write(made_up(skin).build())
            dst = os.path.join(tmp, "S%d_out.XMD" % skin)
            xmd.cmd_smooth(src2, dst, 1, None, None, False, halves)
            with open(dst, "rb") as f:
                rd = f.read()
            a0, b0 = xmd.load(src2), xmd.Model.parse(rd)
            xa, xb = a0.meshes[0], b0.meshes[0]
            check(xmd.problem(rd) is None, "the smoothed model (skin %d) is refused: %s" % (skin, xmd.problem(rd)))
            check(b0.build() == rd, "the smoothed model changes when rebuilt")
            check(b0.stride0 == (24 if skin and not halves else 20), "skin %d halves %s: stride %d" % (skin, halves, b0.stride0))
            check(len(xb.triangles()) == 48, "smooth makes four triangles of one, got %d" % len(xb.triangles()))
            check(b0.positions(xb)[:24] == a0.positions(xa) and b0.uvs(xb)[:24] == a0.uvs(xa), "smooth moves an original vertex")
            check(b0.bones(xb)[:24] == a0.bones(xa) and xb.verts1[:24] == xa.verts1, "smooth changes an original vertex")
            check(all(n == 2 for n in edge_use(b0).values()), "the closed box is no longer closed after smooth")
            # the box's corners are hard (three normals a place): every new point lies on a straight edge of the box
            lo, hi = (-1.0, 0.0, -1.0), (1.0, 4.0, 1.0)
            check(all(all(lo[i] - 1e-6 <= pp[i] <= hi[i] + 1e-6 for i in range(3)) and any(abs(pp[i] - lo[i]) < 1e-6 or abs(pp[i] - hi[i]) < 1e-6 for i in range(3))
                      for pp in b0.positions(xb)), "a point of the hard box left its faces")
            if skin:
                k = 5 if b0.stride0 == 24 else 6
                check(all(sum(v[k + 4:k + 8]) == 100 for v in xb.verts0), "weights of a new vertex do not add up to 100")
                check(all(v[k + i] < 2 for v in xb.verts0 for i in range(4) if v[k + 4 + i]), "a new vertex names a bone outside the palette")
                check(all(sum(1 for w in v[k + 4:k + 8] if w) <= skin for v in xb.verts0), "a new vertex has more weights than the mesh")
            check(all(abs(math.sqrt(sum(c * c for c in v[:3])) - 1) < 2e-3 for v in xb.verts1), "a new normal is not unit")
            check(all(v[8:12] in [(200 - 5 * j,) * 3 + (255,) for j in range(8)] for v in xb.verts1), "colours of new vertices are means")
    # the same box with normals that point away from its middle: its folds are sharper than 60 degrees, so it stays a
    # box whatever the normals say
    rm = made_up(3)
    rx = rm.meshes[0]
    mid = (0.0, 2.0, 0.0)
    rx.verts1 = [tuple(xmd.half(c) for c in xmd.normalize(xmd.sub(v0[:3], mid))) + v1[3:] for v0, v1 in zip(rx.verts0, rx.verts1)]
    src3 = os.path.join(tmp, "R.XMD")
    with open(src3, "wb") as f:
        f.write(rm.build())
    dst = os.path.join(tmp, "R_out.XMD")
    xmd.cmd_smooth(src3, dst, 2, None, None, False, False)
    rb = xmd.load(dst)
    ps = rb.positions(rb.meshes[0])
    check(len(rb.meshes[0].triangles()) == 192, "two levels make sixteen triangles of one")
    check(all(any(abs(abs(pp[i] - mid[i]) - (2.0 if i == 1 else 1.0)) < 1e-5 for i in range(3)) for pp in ps),
          "a box with soft normals did not stay a box")

    def outward(mm):
        xx = mm.meshes[0]
        pp = mm.positions(xx)
        n = 0
        for t in xx.triangles():
            pa, pb, pc = (pp[i] for i in t)
            nrm = xmd.cross(xmd.sub(pb, pa), xmd.sub(pc, pa))
            cen = tuple((pa[i] + pb[i] + pc[i]) / 3 - mid[i] for i in range(3))
            n += xmd.dot(nrm, cen) * xmd.FRONT > 0
        return n

    def new_points(flat_model, model, old):
        """(distance from the straight edge's middle, the edge's length, how far it slid along the edge) of every new
    point of a one-level result."""
        gx, yx = flat_model.meshes[0], model.meshes[0]
        gp, yp = flat_model.positions(gx), model.positions(yx)
        out = {}
        for t in gx.triangles():
            was = [i for i in t if i < old]
            if len(was) == 1:
                for i in t:
                    if i >= old:
                        ed = xmd.normalize(xmd.sub(gp[i], gp[was[0]]))
                        out[i] = (math.dist(yp[i], gp[i]), 2 * math.dist(gp[i], gp[was[0]]), abs(xmd.dot(xmd.sub(yp[i], gp[i]), ed)))
        return out

    # a round thing: a ball of twenty triangles (its folds are 42 degrees). The new points go outwards, never past
    # the ball the corners lie on, the triangles keep looking outwards and the thing stays closed
    for squeezed in (False, True):
        src5 = os.path.join(tmp, "BALL.XMD")
        with open(src5, "wb") as f:
            f.write(ball(squeezed).build())
        b0 = xmd.load(src5)
        check(xmd.problem(b0.build()) is None and outward(b0) == 20, "the made-up ball is sound")
        res = {}
        for flat in (False, True):
            for levels in (1, 2):
                dst = os.path.join(tmp, "BALL_out.XMD")
                xmd.cmd_smooth(src5, dst, levels, None, None, flat, False)
                bb = res[flat, levels] = xmd.load(dst)
                nt = 20 * 4 ** levels
                check(len(bb.meshes[0].triangles()) == nt, "the ball has %d triangles after %d level(s)" % (nt, levels))
                check(all(n == 2 for n in edge_use(bb).values()), "the ball is no longer closed (flat %s)" % flat)
                check(outward(bb) == nt, "smooth turned %d triangles of the ball inside out (flat %s, squeezed %s)" % (nt - outward(bb), flat, squeezed))
                far = [math.dist(pp, mid) for pp in bb.positions(bb.meshes[0])]
                check(max(far) <= (1.01 if squeezed else 1.002), "a new point lies outside the ball (flat %s): %.4f" % (flat, max(far)))
        moved = new_points(res[True, 1], res[False, 1], 12)
        check(len(moved) == 30, "a ball of twenty triangles has thirty edges, got %d new points" % len(moved))
        check(all(d <= xmd.ROUND_CAP * e + 1e-6 for d, e, _ in moved.values()), "a new point left its edge by more than the limit allows")
        check(all(al < 1e-5 for _, _, al in moved.values()), "a new point slid along its edge: %.5f" % max(al for _, _, al in moved.values()))
        if squeezed:
            short = [d / e for d, e, _ in moved.values() if e < 0.1]
            check(len(short) == 1 and short[0] > xmd.ROUND_CAP * 0.99, "the squeezed ball's short edge should be held at the limit: %s" % short)
        else:
            f1 = [math.dist(pp, mid) for pp in res[False, 1].positions(res[False, 1].meshes[0])][12:]
            g1 = [math.dist(pp, mid) for pp in res[True, 1].positions(res[True, 1].meshes[0])][12:]
            check(min(f1) > max(g1) + 0.05, "the ball did not swell: new points %.3f from the middle, %.3f when flat" % (min(f1), max(g1)))
            check(all(d < 0.12 * e for d, e, _ in moved.values()), "no point of the even ball should come near the limit")
    # the ball with a vertex of its own for every corner of every triangle and the triangle's normal in it: the
    # model says its edges are hard (the normals at a place are 42 degrees apart), and it stays as it is
    src8 = os.path.join(tmp, "FACETS.XMD")
    with open(src8, "wb") as f:
        f.write(ball(False, True).build())
    fo, ff = os.path.join(tmp, "FACETS_out.XMD"), os.path.join(tmp, "FACETS_flat.XMD")
    xmd.cmd_smooth(src8, fo, 1, None, None, False, False)
    xmd.cmd_smooth(src8, ff, 1, None, None, True, False)
    fa, fb = xmd.load(fo), xmd.load(ff)
    check(len(fa.meshes[0].triangles()) == 80 and fa.positions(fa.meshes[0]) == fb.positions(fb.meshes[0]), "a ball with hard normals should stay as it is")
    # an open thing: a tube of twelve sides. Its two rims are lines of open edges that turn by 30 degrees: their new
    # points stay in the rim's plane and go outwards, the round curve through the rim's corners
    src6 = os.path.join(tmp, "TUBE.XMD")
    with open(src6, "wb") as f:
        f.write(tube(12).build())
    t0 = xmd.load(src6)
    check(xmd.problem(t0.build()) is None and sum(1 for n in edge_use(t0).values() if n == 1) == 24, "the made-up tube is sound")
    dst = os.path.join(tmp, "TUBE_out.XMD")
    xmd.cmd_smooth(src6, dst, 1, None, None, False, False)
    tb = xmd.load(dst)
    tps = tb.positions(tb.meshes[0])
    rim = [pp for pp in tps[24:] if abs(pp[1] - 1.0) < 1e-6 or abs(pp[1] - 3.0) < 1e-6]
    straight = math.cos(math.pi / 12)
    check(len(rim) == 24, "the tube's rims have 24 new points, got %d" % len(rim))
    check(all(straight + 0.01 < math.hypot(pp[0], pp[2]) <= 1.0 + 1e-3 for pp in rim),
          "the rim's new points should lie between the straight edge and the circle: %s" % sorted(set(round(math.hypot(pp[0], pp[2]), 3) for pp in rim)))
    check(all(straight - 1e-3 < math.hypot(pp[0], pp[2]) <= 1.0 + 1e-3 for pp in tps), "a point of the tube left the tube's wall")
    # the same tube with five sides: a side meets the next at a fold of 72 degrees, three sharp edges meet at every
    # corner, which makes it one that never moves: nothing is rounded
    with open(src6, "wb") as f:
        f.write(tube(5).build())
    xmd.cmd_smooth(src6, dst, 1, None, None, False, False)
    tb = xmd.load(dst)
    fl = os.path.join(tmp, "TUBE_flat.XMD")
    xmd.cmd_smooth(src6, fl, 1, None, None, True, False)
    check(tb.positions(tb.meshes[0]) == xmd.load(fl).positions(xmd.load(fl).meshes[0]), "a tube of five sides should stay as it is")
    # a flat fan of triangles round a point: the outline is a line of open edges. With twelve triangles it turns by 30
    # degrees and is rounded in its own plane; with five it turns by 72, every point of it is a corner, nothing moves
    for sides in (12, 5):
        with open(src6, "wb") as f:
            f.write(fan(sides).build())
        xmd.cmd_smooth(src6, dst, 1, None, None, False, False)
        xmd.cmd_smooth(src6, fl, 1, None, None, True, False)
        fa, fb = xmd.load(dst), xmd.load(fl)
        pa, pb = fa.positions(fa.meshes[0]), fb.positions(fb.meshes[0])
        check(len(fa.meshes[0].triangles()) == sides * 4 and all(abs(pp[1] - 2.0) < 1e-6 for pp in pa), "the fan of %d should stay flat" % sides)
        out_most = [math.hypot(pp[0], pp[2]) for pp in pa]
        if sides == 5:
            # (the made-up points are rounded to 16 bits, the fan is not quite even: its spokes may move by that much)
            check(all(math.dist(p_, q_) < 1e-4 for p_, q_ in zip(pa, pb)), "the outline of a fan of five should stay as it is")
        else:
            rim = sorted(o for o in out_most[sides + 1:] if o > 0.9)
            check(len(rim) == sides and rim[0] > math.cos(math.pi / sides) + 0.01 and rim[-1] <= 1.0 + 1e-3,
                  "the outline of a fan of twelve should be rounded: %s" % [round(o, 3) for o in rim])
    # a part of the model that is left alone holds its neighbours: with --only, a place that an unchosen mesh also
    # uses does not move, and an edge between two such places stays straight
    two = ball(False)
    xa = two.meshes[0]
    xb2 = xmd.Mesh()
    xb2.name_raw = b"_02_REST".ljust(14, b"\0")
    xb2.material, xb2.unk10, xb2.node, xb2.flags = xa.material, xa.unk10, xa.node, xa.flags
    xb2.palette, xb2.weights, xb2.tail = xa.palette, xa.weights, xa.tail
    axis = xmd.sub(xa.verts0[0][:3], mid)                # the half round the first corner, and the other half
    side = lambda t: sum(xmd.dot(xmd.sub(xa.verts0[i][:3], mid), axis) for i in t)
    upper = [t for t in xa.triangles() if side(t) > 0]
    lower = [t for t in xa.triangles() if side(t) <= 0]
    xb2.verts0, xb2.verts1, xb2.extra1, xb2.asis = list(xa.verts0), list(xa.verts1), b"", {}
    xb2.center = xb2.extent = (0.0, 0.0, 0.0)
    xb2.radius = 0.0
    xa.strip, xb2.strip = xmd.stripify(upper), xmd.stripify(lower)
    two.meshes.append(xb2)
    two.set_bounds(xa)
    two.set_bounds(xb2)
    two.set_model_bounds(True)
    src7 = os.path.join(tmp, "TWO.XMD")
    with open(src7, "wb") as f:
        f.write(two.build())
    check(xmd.problem(two.build()) is None and len(upper) == 10 and len(lower) == 10, "the ball in two meshes is sound")
    dst = os.path.join(tmp, "TWO_out.XMD")
    xmd.cmd_smooth(src7, dst, 1, None, "BOX", False, False)
    tw = xmd.load(dst)
    check(len(tw.meshes[0].triangles()) == 40 and len(tw.meshes[1].triangles()) == 10, "--only refines the named mesh alone")
    held = set(tw.positions(tw.meshes[1])[i] for t in tw.meshes[1].triangles() for i in t)
    seam = [e for e, n in edge_use(tw).items() if n == 1]
    def on_old_edge(pp):
        return any(abs(math.dist(pp, qa) + math.dist(pp, qb) - math.dist(qa, qb)) < 1e-5 for qa in held for qb in held if qa < qb)
    check(len(seam) == 20 and all(on_old_edge(pa) and on_old_edge(pb) for pa, pb in seam),
          "the edge of the refined half left the straight edges of the half that was left alone")
    swell = sorted(round(math.dist(pp, mid), 4) for pp in tw.positions(tw.meshes[0])[12:])
    check(swell[-1] > swell[0] + 0.001, "the refined half did not swell away from the seam: %s" % swell)
    # a vertex that no triangle uses (the game's models have them) is carried along
    um = ball(False)
    ux = um.meshes[0]
    v0, v1 = points([(0.25, 2.5, 0.25)])
    ux.verts0.append(v0[0])
    ux.verts1.append(v1[0])
    # ... and so is a triangle with no area: two of its corners at one place, the third reached by nothing else
    v0, v1 = points([ux.verts0[0][:3], (0.5, 2.25, 0.25)])
    ux.verts0 += v0
    ux.verts1 += v1
    ux.strip = xmd.stripify(ux.triangles() + [(0, 13, 14)])
    um.set_bounds(ux)
    um.set_model_bounds(True)
    with open(src5, "wb") as f:
        f.write(um.build())
    check(xmd.problem(um.build()) is None and len(ux.triangles()) == 21, "the ball with an idle vertex and a triangle with no area is sound")
    dst = os.path.join(tmp, "IDLE_out.XMD")
    xmd.cmd_smooth(src5, dst, 2, None, None, False, False)
    ub = xmd.load(dst)
    check(len(ub.meshes[0].triangles()) == 336 and ub.positions(ub.meshes[0])[12] == (0.25, 2.5, 0.25), "an idle vertex should be carried along")
    spike = [pp for pp in ub.positions(ub.meshes[0]) if math.dist(pp, mid) < 0.8 and pp != (0.25, 2.5, 0.25)]
    c0 = ub.positions(ub.meshes[0])[0]
    check(len(spike) >= 4 and all(abs(math.dist(pp, c0) + math.dist(pp, (0.5, 2.25, 0.25)) - math.dist(c0, (0.5, 2.25, 0.25))) < 1e-4 for pp in spike),
          "the points of a triangle with no area should lie on its straight line")
    # a lid on the tube, in a mesh that is left alone: the rim under the lid stays straight, the free rim is rounded
    ring = lambda y, r, n=12: [(r * math.cos(2 * math.pi * i / n), y, r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    lid = add_mesh(tube(12), [(0.0, 3.0, 0.0)] + ring(3.0, 1.0), [(0, 1 + i, 1 + (i + 1) % 12) for i in range(12)])
    with open(src6, "wb") as f:
        f.write(lid.build())
    check(xmd.problem(lid.build()) is None, "the tube with a lid is sound")
    xmd.cmd_smooth(src6, dst, 1, None, "BOX", False, False)
    tb = xmd.load(dst)
    tps = tb.positions(tb.meshes[0])[24:]
    top = sorted(math.hypot(pp[0], pp[2]) for pp in tps if abs(pp[1] - 3.0) < 1e-6)
    low = sorted(math.hypot(pp[0], pp[2]) for pp in tps if abs(pp[1] - 1.0) < 1e-6)
    check(len(top) == 12 and abs(top[0] - straight) < 5e-4 and abs(top[-1] - straight) < 5e-4, "the rim under the lid should stay straight: %.4f to %.4f" % (top[0], top[-1]))
    check(len(low) == 12 and low[0] > straight + 0.01, "the free rim should be rounded: %.4f" % low[0])
    # a fin that stands on one edge of the ball, in a mesh that is left alone: that edge stays straight
    bm = ball(False)
    e0, e1 = bm.meshes[0].verts0[0][:3], bm.meshes[0].verts0[1][:3]
    tip = tuple(mid[i] + ((e0[i] + e1[i]) / 2 - mid[i]) * 1.6 for i in range(3))
    add_mesh(bm, [e0, e1, tip], [(0, 1, 2)])
    with open(src5, "wb") as f:
        f.write(bm.build())
    check(xmd.problem(bm.build()) is None, "the ball with a fin is sound")
    dst = os.path.join(tmp, "FIN_out.XMD")
    xmd.cmd_smooth(src5, dst, 1, None, "BOX", False, False)
    fb = xmd.load(dst)
    fp = fb.positions(fb.meshes[0])
    e0, e1 = fp[0], fp[1]
    under = min(fp[12:], key=lambda pp: math.dist(pp, tuple((e0[i] + e1[i]) / 2 for i in range(3))))
    check(math.dist(under, tuple((e0[i] + e1[i]) / 2 for i in range(3))) < 1e-5, "the edge under the fin left the fin")
    check(sum(1 for pp in fp[12:] if math.dist(pp, mid) > 0.9) >= 15, "the ball with a fin did not swell elsewhere")
    # a narrow flange round the tube's top whose outer edge a mesh that is left alone holds straight: the rim beside it
    # would be rounded across that edge, which turns the thin triangles between them over. No new triangle may lean
    # further from the triangle it was cut from than UPRIGHT_COS allows
    fl_pts = ring(1.0, 1.0) + ring(3.0, 1.0) + ring(3.0, 1.01)
    fl_tris = []
    for i in range(12):
        j = (i + 1) % 12
        fl_tris += [(i, 12 + i, j), (j, 12 + i, 12 + j), (12 + i, 24 + i, 12 + j), (12 + j, 24 + i, 24 + j)]
    fm = reshape(made_up(3), fl_pts, fl_tris)
    skirt = ring(3.0, 1.01) + ring(2.5, 1.01)
    add_mesh(fm, skirt, [q for i in range(12) for q in ((i, 12 + i, (i + 1) % 12), ((i + 1) % 12, 12 + i, 12 + (i + 1) % 12))])
    with open(src6, "wb") as f:
        f.write(fm.build())
    check(xmd.problem(fm.build()) is None, "the tube with a flange is sound")
    xmd.cmd_smooth(src6, dst, 1, None, "BOX", False, False)
    xmd.cmd_smooth(src6, fl, 1, None, "BOX", True, False)
    ga, gb = xmd.load(dst), xmd.load(fl)
    pa, pb = ga.positions(ga.meshes[0]), gb.positions(gb.meshes[0])
    lean = 1.0
    for t in ga.meshes[0].triangles():
        n1 = xmd.cross(xmd.sub(pa[t[1]], pa[t[0]]), xmd.sub(pa[t[2]], pa[t[0]]))
        n2 = xmd.cross(xmd.sub(pb[t[1]], pb[t[0]]), xmd.sub(pb[t[2]], pb[t[0]]))
        size = math.sqrt(xmd.dot(n1, n1) * xmd.dot(n2, n2))
        lean = min(lean, xmd.dot(n1, n2) / size if size > 1e-18 else -1.0)
    check(ga.meshes[0].triangles() == gb.meshes[0].triangles() and lean >= xmd.UPRIGHT_COS - 1e-4, "a new triangle of the flange turned over: cosine %.3f" % lean)
    low = sorted(math.hypot(pp[0], pp[2]) for pp in pa[36:] if abs(pp[1] - 1.0) < 1e-6)
    check(len(low) == 12 and low[0] > straight + 0.01, "the flange's tube should still be rounded at its free rim: %.4f" % (low[0] if low else 0))
    # weights of a middle
    check(xmd.join_weights((1, 2, 9, 7, 60, 40, 0, 0), (2, 9, 9, 7, 100, 0, 0, 0), 3, 9) == (2, 1, 9, 7, 70, 30, 0, 0), "two sets of weights joined")
    check(xmd.join_weights((1, 2, 9, 7, 60, 40, 0, 0), (2, 9, 9, 7, 100, 0, 0, 0), 1, 9) == (2, 9, 9, 7, 100, 0, 0, 0), "no room: the heaviest bone alone")
    j3 = xmd.join_weights((1, 2, 3, 7, 34, 33, 33, 0), (4, 9, 9, 7, 100, 0, 0, 0), 3, 9)
    check(sum(j3[4:]) == 100 and j3[0] == 4 and len(set(j3[:3])) == 3 and all(j3[4:7]), "four bones into three: %s" % (j3,))
    check(xmd.join_weights((5, 9, 9, 7, 100, 0, 0, 0), (5, 9, 9, 7, 100, 0, 0, 0), 3, 9) == (5, 9, 9, 7, 100, 0, 0, 0), "the same bone at both ends")

    # the old kind (no palettes): bone bytes are node numbers
    b = bytearray(made_up(skin=1, colour=False, uv2=False, collision=False).build())
    check(xmd.problem(bytes(b)) is None, "a model without collision passes")


if __name__ == "__main__":
    sys.exit(main())
