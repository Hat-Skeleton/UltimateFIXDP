#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""xmd.py - the 3D models of Deadly Premonition: The Director's Cut (`*.XMD`, format XMD3): read, export, change, rebuild.

    python3 xmd.py info FILE.XMD                       header, materials, nodes, meshes, collision
    python3 xmd.py obj FILE.XMD OUT.obj [--lod N] [--collision]
                                                       the meshes as Wavefront OBJ (Blender: File > Import > Wavefront)
    python3 xmd.py gltf FILE.XMD OUT.gltf [--lod N]    the meshes with the skeleton and the vertex weights, as glTF 2.0
    python3 xmd.py import FILE.XMD EDITED.obj OUT.XMD  put the geometry of an edited OBJ back into the model
    python3 xmd.py smooth FILE.XMD OUT.XMD [--levels N] [--lod N] [--only TEXT[,TEXT]] [--flat] [--halves]
                                                       every triangle becomes four and the shape is rounded
    python3 xmd.py check DIR_OR_FILE [...]             parse and rebuild every model: the bytes must be identical
    python3 xmd.py validate DIR_OR_FILE [...]          would the mod give this model to the game? (the rules of src/xmdcheck.h)

The models come out of the PC archives with dpserial.py (`extract NAME.XMD`; the tool unpacks the XZP1 wrapping). A changed
model goes into a mod's folder under its own name (UltimateFix\\mods\\<mod>\\OCA20111.XMD), unpacked, as this tool writes it.

`obj` writes one object per mesh, named `m<index>_<mesh name>`; `import` looks for objects with these names and replaces
the geometry of exactly those meshes (an object left out of the OBJ keeps its geometry). What `import` takes from the OBJ:
positions, texture coordinates, normals, triangles. What it works out itself: tangents (from the texture coordinates),
triangle strips, the boxes and radii of the meshes and of the model, every count. What it keeps from the original: the bone
of each vertex and its weights (every new vertex takes them from the nearest vertex of the same mesh in the original), the
vertex colours and second texture coordinates (same rule), materials, flags, nodes, collision, physics shapes.

`smooth` refines the meshes of one level of detail (0, the nearest, unless --lod says otherwise; --only keeps to the
meshes whose names hold one of the texts). Every triangle is cut into four at the middles of its edges, and a middle
leaves its straight edge by as much as the smooth surface that the mesh describes (its Loop subdivision surface) rises
over its own chord there, so outlines get rounder while every original vertex stays where it was. Edges that stay
sharp: where the model's normals say so (two triangles use normals more than 30 degrees apart at an end), where the
surface folds by more than 60 degrees, and where it ends; a line of such edges is rounded along itself only, and its
corners (a turn of more than 60 degrees, three sharp edges at a point) do not move. A middle never slides along its
edge, leaves it by a fifth of the edge's length at most, and is pulled back where a new triangle would turn over;
--flat leaves all middles on their edges. A new vertex gets the mean of its two ends for texture coordinates, normal,
tangent and colour, and the two ends' bones with their weights joined (the heaviest ones the mesh has room for, made
to add up to 100). Meshes that meet stay closed: the vertices of all chosen meshes at one point are one place of one
surface, and a place that a mesh left alone also uses does not move, nor does an edge between two such places bend.
A skinned model that keeps its positions as 16-bit numbers (kind C of the format; a figure's head then lies on a grid
of 1/64 of a unit, more than the refinement moves a point) is first rewritten with 32-bit positions (kind B, which the
game's own models of the same sort also use); --halves keeps the 16-bit positions.

Coordinates: the game is left-handed (X right, Y up, Z forward); the OBJ and glTF files are right-handed with Z negated,
which is what Blender expects (-Z forward, Y up). Texture V is flipped (the game counts from the top). A model's units are
those of its node matrices: a person is about 17 units tall.

The format is described in docs/technical/14-models.md. It was read from the game's own loader and drawing code
(DP.exe 1.01b) and checked on all 3026 models of the PC version: each of them is parsed and rebuilt to the same bytes.

No game model is part of this repository. License: MIT.
"""
import base64, json, math, os, struct, sys

MAGIC = b"XMD3"
NODE, MESH, SHAPE, GROUP, PALETTE, NAME = 0x90, 0x50, 0x30, 0x10, 0x50, 0x10
RESTART = 0xFFFF
# section numbers (the table of offsets at +64h)
S_MATERIALS, S_NODES, S_MESHES, S_SHAPES, S_GROUPS, S_CVECTORS, S_CINDICES, S_CATTRS = 0, 1, 2, 5, 6, 7, 8, 9
S_INDICES, S_STREAM0, S_STREAM1, S_PALETTES = 10, 11, 12, 17
ORDER = [S_MATERIALS, S_NODES, S_MESHES, S_SHAPES, S_GROUPS, S_CVECTORS, S_CINDICES, S_CATTRS, S_PALETTES, S_INDICES,
         S_STREAM0, S_STREAM1]


class XmdError(Exception):
    pass


def cstr(b):
    return b.split(b"\0", 1)[0].decode("latin1")


def align16(n):
    return (n + 15) & ~15


class Node:
    """+00 name[15], +0F parent (FFh none), +10 local matrix (4x4, row vectors), +50 the inverse of the world matrix."""
    __slots__ = ("name_raw", "parent", "local", "inverse")

    @property
    def name(self):
        return cstr(self.name_raw)


class Mesh:
    """One draw call. `verts0`/`verts1` are the two vertex streams decoded to tuples, `strip` the indices as stored
    (triangle strips, FFFFh starts a new strip)."""
    __slots__ = ("name_raw", "material", "unk10", "node", "flags", "center", "extent", "radius", "palette", "weights",
                 "tail", "strip", "verts0", "verts1", "extra1", "asis")

    @property
    def name(self):
        return cstr(self.name_raw)

    @property
    def lod(self):
        return (self.flags >> 12) & 3

    def triangles(self):
        """The strips as triangles, in the game's winding, degenerate ones left out."""
        out = []
        s = []
        for i in self.strip + [RESTART]:
            if i != RESTART:
                s.append(i)
                continue
            for k in range(len(s) - 2):
                a, b, c = s[k], s[k + 1], s[k + 2]
                if a == b or b == c or a == c:
                    continue
                out.append((a, b, c) if k % 2 == 0 else (b, a, c))
            s = []
        return out


class Model:
    def __init__(self):
        self.head = None       # the first B0h bytes as read (unknown fields are kept from here)
        self.materials = []    # raw 16-byte names of the texture sets the model uses
        self.nodes = []
        self.meshes = []
        self.shapes = []       # raw 30h records (physics shapes of cloth, hair and body)
        self.groups = []       # collision groups: (unk0, unk2, index count, first index, first attribute word)
        self.cvectors = []     # collision: points and normals, one pool of (x, y, z)
        self.cindices = []     # collision: three per triangle
        self.cattrs = []       # collision: five words per triangle (four of attributes, the fifth the normal's index)
        self.palettes = []     # lists of node numbers; a vertex's bone byte is an index into its mesh's palette
        self.tri_rule = 0

    def count_triangles(self, rule):
        if rule == 0:
            return sum(len(x.strip) - 2 for x in self.meshes)
        return sum((len(x.strip) - 2) // 3 for x in self.meshes)

    # ---- header fields ----
    @property
    def vertex_flags(self):
        return struct.unpack_from("<H", self.head, 0x32)[0]

    @property
    def skin(self):
        return self.head[0x34]

    @property
    def stride0(self):
        return self.head[0x39]

    @property
    def stride1(self):
        return self.head[0x3A]

    def formats(self):
        """(struct format of stream 0, of stream 1, names of the fields). The choice is the game's own:
        FUN_006DFF70 (which table) and FUN_006E6CB0 (which declaration of the table)."""
        s0, s1, vf = self.stride0, self.stride1, self.vertex_flags
        if self.skin == 0:
            f0, n0 = "<3f2e4B", 20          # position, uv, four bytes (the first is the bone)
        elif s0 == 24:
            f0, n0 = "<3f2e4B4B", 24        # position, uv, bones, weights
        else:
            f0, n0 = "<4e2e4B4B", 20        # position as halves (w = 0), uv, bones, weights
        if n0 != s0:
            raise XmdError("stream 0: stride %d does not fit skin %d" % (s0, self.skin))
        f1 = "<6e"                          # normal xyz, tangent xyz
        n1 = 12
        if vf & 0x40:
            f1 += "2e"                      # second texture coordinates
            n1 += 4
        if vf & 0x20:
            f1 += "4B"                      # colour
            n1 += 4
        if s1 == 0:
            return f0, None, 0
        if n1 > s1:
            raise XmdError("stream 1: stride %d is less than the flags %04X ask for" % (s1, vf))
        return f0, f1, s1 - n1              # bytes of stream 1 this tool does not name (two old files)

    # ---- reading ----
    @classmethod
    def parse(cls, d):
        if d[:4] == b"XZP1":
            raise XmdError("this file is still packed (XZP1); extract it with dpserial.py")
        if d[:4] != MAGIC:
            raise XmdError("not an XMD3 file (%r)" % d[:4])
        if len(d) < 0xB0 or struct.unpack_from("<I", d, 4)[0] != len(d):
            raise XmdError("the size in the header is not the file's")
        m = cls()
        m.head = bytes(d[:0xB0])
        sec = struct.unpack_from("<19I", d, 0x64)
        nidx, nvert, ntri, ncv, nci, nca = struct.unpack_from("<6I", d, 8)
        nmat, nnode, nmesh = struct.unpack_from("<3H", d, 0x28)
        nshape, ngroup = d[0x37], d[0x38]
        npal = struct.unpack_from("<H", d, 0x5A)[0]
        f0, f1, extra = m.formats()
        s0, s1 = m.stride0, m.stride1
        sizes = {S_MATERIALS: nmat * NAME, S_NODES: nnode * NODE, S_MESHES: nmesh * MESH, S_SHAPES: nshape * SHAPE,
                 S_GROUPS: ngroup * GROUP, S_CVECTORS: ncv * 12, S_CINDICES: nci * 2, S_CATTRS: nca * 2,
                 S_PALETTES: npal * PALETTE, S_INDICES: nidx * 2, S_STREAM0: nvert * s0, S_STREAM1: nvert * s1}
        for i in range(19):
            if sec[i] and i not in sizes:
                raise XmdError("section %d is not known to this tool" % i)
            if i in sizes and (sec[i] < 0xB0 and sizes[i] or sec[i] + sizes.get(i, 0) > len(d)):
                if sizes[i]:
                    raise XmdError("section %d lies outside the file" % i)
        o = sec[S_MATERIALS]
        m.materials = [bytes(d[o + i * NAME:o + (i + 1) * NAME]) for i in range(nmat)]
        for i in range(nnode):
            o = sec[S_NODES] + i * NODE
            n = Node()
            n.name_raw = bytes(d[o:o + 15])
            n.parent = d[o + 15]
            n.local = struct.unpack_from("<16f", d, o + 0x10)
            n.inverse = struct.unpack_from("<16f", d, o + 0x50)
            m.nodes.append(n)
        want_i = want_v = 0
        for k in range(nmesh):
            o = sec[S_MESHES] + k * MESH
            x = Mesh()
            x.name_raw = bytes(d[o:o + 14])
            x.material, x.unk10, x.node, x.flags = struct.unpack_from("<HhhI", d, o + 0x0E)
            x.center = struct.unpack_from("<3f", d, o + 0x18)
            x.extent = struct.unpack_from("<3f", d, o + 0x24)
            x.radius = struct.unpack_from("<f", d, o + 0x30)[0]
            ic, vc, fi, fv = struct.unpack_from("<4I", d, o + 0x34)
            x.palette, x.weights = d[o + 0x44], d[o + 0x45]
            x.tail = bytes(d[o + 0x46:o + 0x50])
            if fi != want_i or fv != want_v or fi + ic > nidx or fv + vc > nvert:
                raise XmdError("mesh %d: its index or vertex range is out of step" % k)
            want_i += ic
            want_v += vc
            x.strip = list(struct.unpack_from("<%dH" % ic, d, sec[S_INDICES] + fi * 2))
            a = sec[S_STREAM0] + fv * s0
            x.verts0 = list(struct.iter_unpack(f0, d[a:a + vc * s0]))
            x.verts1, x.extra1 = [], b""
            if f1:
                a = sec[S_STREAM1] + fv * s1
                blk = d[a:a + vc * s1]
                if extra:
                    n1 = s1 - extra
                    x.verts1 = [struct.unpack_from(f1, blk, i * s1) for i in range(vc)]
                    x.extra1 = b"".join(blk[i * s1 + n1:(i + 1) * s1] for i in range(vc))
                else:
                    x.verts1 = list(struct.iter_unpack(f1, blk))
            # a vertex with a not-a-number in it (a few level models have such) is written back as it was read
            x.asis = {}
            for st, vs, sz, fv_off in ((0, x.verts0, s0, sec[S_STREAM0] + fv * s0), (1, x.verts1, s1, sec[S_STREAM1] + fv * s1)):
                for i, v in enumerate(vs):
                    if any(c != c for c in v):
                        x.asis[(st, i)] = bytes(d[fv_off + i * sz:fv_off + (i + 1) * sz])
            m.meshes.append(x)
        if want_i != nidx or want_v != nvert:
            raise XmdError("the meshes do not cover all indices and vertices")
        # +10h is a count nothing in the game reads; the files hold it by one of two rules
        m.tri_rule = next((r for r in (0, 1) if m.count_triangles(r) == ntri), None)
        o = sec[S_SHAPES]
        m.shapes = [bytes(d[o + i * SHAPE:o + (i + 1) * SHAPE]) for i in range(nshape)]
        m.groups = [struct.unpack_from("<hHIII", d, sec[S_GROUPS] + i * GROUP) for i in range(ngroup)]
        m.cvectors = list(struct.iter_unpack("<3f", d[sec[S_CVECTORS]:sec[S_CVECTORS] + ncv * 12])) if ncv else []
        m.cindices = list(struct.unpack_from("<%dH" % nci, d, sec[S_CINDICES])) if nci else []
        m.cattrs = list(struct.unpack_from("<%dH" % nca, d, sec[S_CATTRS])) if nca else []
        for k in range(npal):
            o = sec[S_PALETTES] + k * PALETTE
            first, cnt = struct.unpack_from("<HH", d, o)
            if cnt > PALETTE - 4:
                raise XmdError("palette %d is longer than a record holds" % k)
            m.palettes.append(list(d[o + 4:o + 4 + cnt]))
        return m

    # ---- writing ----
    def build(self):
        f0, f1, extra = self.formats()
        s0, s1 = self.stride0, self.stride1
        nidx = sum(len(x.strip) for x in self.meshes)
        nvert = sum(len(x.verts0) for x in self.meshes)
        ntri = struct.unpack_from("<I", self.head, 0x10)[0] if self.tri_rule is None else self.count_triangles(self.tri_rule)
        parts = {}
        parts[S_MATERIALS] = b"".join(self.materials)
        b = bytearray()
        for n in self.nodes:
            b += n.name_raw + bytes([n.parent]) + struct.pack("<16f", *n.local) + struct.pack("<16f", *n.inverse)
        parts[S_NODES] = bytes(b)
        b = bytearray()
        fi = fv = 0
        for x in self.meshes:
            ic, vc = len(x.strip), len(x.verts0)
            b += x.name_raw + struct.pack("<HhhI", x.material, x.unk10, x.node, x.flags)
            b += struct.pack("<3f3ff4I", *x.center, *x.extent, x.radius, ic, vc, fi, fv)
            b += bytes([x.palette, x.weights]) + x.tail
            fi += ic
            fv += vc
        parts[S_MESHES] = bytes(b)
        parts[S_SHAPES] = b"".join(self.shapes)
        parts[S_GROUPS] = b"".join(struct.pack("<hHIII", *g) for g in self.groups)
        parts[S_CVECTORS] = b"".join(struct.pack("<3f", *v) for v in self.cvectors)
        parts[S_CINDICES] = struct.pack("<%dH" % len(self.cindices), *self.cindices)
        parts[S_CATTRS] = struct.pack("<%dH" % len(self.cattrs), *self.cattrs)
        b = bytearray()
        first = 0
        for p in self.palettes:
            b += struct.pack("<HH", first, len(p)) + bytes(p) + b"\xff" * (PALETTE - 4 - len(p))
            first += len(p)
        parts[S_PALETTES] = bytes(b)
        parts[S_INDICES] = b"".join(struct.pack("<%dH" % len(x.strip), *x.strip) for x in self.meshes)
        p0 = struct.Struct(f0).pack
        p1 = struct.Struct(f1).pack if f1 else None
        b0, b1 = [], []
        for x in self.meshes:
            c0 = bytearray(b"".join(p0(*v) for v in x.verts0))
            if not p1:
                c1 = bytearray()
            elif extra:
                c1 = bytearray(b"".join(p1(*v) + x.extra1[i * extra:(i + 1) * extra] for i, v in enumerate(x.verts1)))
            else:
                c1 = bytearray(b"".join(p1(*v) for v in x.verts1))
            for (st, i), raw in x.asis.items():
                if st == 0:
                    c0[i * s0:(i + 1) * s0] = raw
                else:
                    c1[i * s1:(i + 1) * s1] = raw
            b0.append(bytes(c0))
            b1.append(bytes(c1))
        parts[S_STREAM0] = b"".join(b0)
        parts[S_STREAM1] = b"".join(b1)
        if len(parts[S_STREAM0]) != nvert * s0 or len(parts[S_STREAM1]) != nvert * s1:
            raise XmdError("a mesh has vertices of the wrong size")
        head = bytearray(self.head)
        out = bytearray(0xB0)
        sec = [0] * 19
        for i in ORDER:
            data = parts[i]
            if not data:
                continue
            if i == S_STREAM0 or (i == S_STREAM1 and not self.vertex_flags & 0x8000):
                pass                         # the first vertex stream follows the indices at once; in the two models
            else:                            # of the older kind (no palettes) the second follows the first so too
                out += b"\0" * (align16(len(out)) - len(out))
            sec[i] = len(out)
            out += data
        out += b"\0" * (align16(len(out)) - len(out))
        struct.pack_into("<6I", head, 8, nidx, nvert, ntri, len(self.cvectors), len(self.cindices), len(self.cattrs))
        struct.pack_into("<3H", head, 0x28, len(self.materials), len(self.nodes), len(self.meshes))
        head[0x37], head[0x38] = len(self.shapes), len(self.groups)
        struct.pack_into("<H", head, 0x5A, len(self.palettes))
        struct.pack_into("<I", head, 0x5C, sum(len(p) for p in self.palettes))
        struct.pack_into("<19I", head, 0x64, *sec)
        struct.pack_into("<I", head, 4, len(out))
        out[:0xB0] = head
        return bytes(out)

    # ---- geometry helpers ----
    def positions(self, mesh):
        return [v[:3] for v in mesh.verts0]

    def uvs(self, mesh):
        k = 4 if (self.skin and self.stride0 == 20) else 3
        return [v[k:k + 2] for v in mesh.verts0]

    def bones(self, mesh):
        """Per vertex: [(node number, weight 0..1), ...]."""
        k = 6 if (self.skin and self.stride0 == 20) else 5
        pal = self.palettes[mesh.palette] if mesh.palette < len(self.palettes) else None
        out = []
        for v in mesh.verts0:
            idx = v[k:k + 4]
            if self.skin == 0:
                w = (100, 0, 0, 0)
            else:
                w = v[k + 4:k + 8]
            tot = sum(w) or 1
            out.append([((pal[i] if pal and i < len(pal) else i), wi / tot) for i, wi in zip(idx, w) if wi])
        return out

    def set_bounds(self, mesh):
        ps = self.positions(mesh)
        if not ps:
            return
        lo = [min(p[i] for p in ps) for i in range(3)]
        hi = [max(p[i] for p in ps) for i in range(3)]
        mesh.center = tuple(f32((lo[i] + hi[i]) / 2) for i in range(3))
        mesh.extent = tuple(f32((hi[i] - lo[i]) / 2) for i in range(3))
        mesh.radius = f32(math.sqrt(sum(e * e for e in mesh.extent)))

    def mesh_union(self):
        lo, hi = [1e30] * 3, [-1e30] * 3
        for x in self.meshes:
            if not x.verts0:
                continue
            for i in range(3):
                lo[i] = min(lo[i], x.center[i] - x.extent[i])
                hi[i] = max(hi[i], x.center[i] + x.extent[i])
        return (lo, hi) if lo[0] <= hi[0] else None

    def model_box(self):
        c = struct.unpack_from("<7f", self.head, 0x3C)
        return [c[i] - c[3 + i] for i in range(3)], [c[i] + c[3 + i] for i in range(3)]

    def box_is_union(self):
        """In about three models of four the header's box is exactly the box around the meshes' boxes; in the rest it
        is a little larger (models with cloth or chains: the box seems to allow for their movement)."""
        u = self.mesh_union()
        if not u:
            return False
        lo, hi = self.model_box()
        scale = max(1.0, max(abs(v) for v in u[0] + u[1]))
        return all(abs(lo[i] - u[0][i]) < 3e-3 * scale and abs(hi[i] - u[1][i]) < 3e-3 * scale for i in range(3))

    def set_model_bounds(self, exact):
        """After a change of the meshes. exact: the box becomes the box around the meshes; otherwise it only grows."""
        u = self.mesh_union()
        if not u:
            return
        lo, hi = u
        if not exact:
            olo, ohi = self.model_box()
            lo = [min(lo[i], olo[i]) for i in range(3)]
            hi = [max(hi[i], ohi[i]) for i in range(3)]
        c = [f32((lo[i] + hi[i]) / 2) for i in range(3)]
        e = [f32((hi[i] - lo[i]) / 2) for i in range(3)]
        head = bytearray(self.head)
        struct.pack_into("<7f", head, 0x3C, *c, *e, f32(math.sqrt(sum(v * v for v in e))))
        self.head = bytes(head)

    def material_names(self):
        """mesh.material is a number in the texture pack the model is drawn with; the names of the sets a model uses are
        listed in alphabetical order, as the packs are. When the counts agree the numbers can be named."""
        used = sorted({x.material for x in self.meshes if x.material != 0xFFFF})
        names = [cstr(n) for n in self.materials]
        if len(used) == len(names):
            return dict(zip(used, names))
        return {}


def f32(v):
    return struct.unpack("<f", struct.pack("<f", v))[0]


def half(v):
    """The nearest value a 16-bit float holds."""
    try:
        return struct.unpack("<e", struct.pack("<e", v))[0]
    except OverflowError:
        raise XmdError("a value (%g) is too large for the model's 16-bit numbers" % v)


# ---------------------------------------------------------------------------------------------------------------------
# strips
# ---------------------------------------------------------------------------------------------------------------------
def stripify(tris):
    """Triangles (game winding) -> one index list of strips parted by FFFFh. Greedy: grow each strip while a
    neighbour shares the last edge in the right direction."""
    edge = {}
    for t, (a, b, c) in enumerate(tris):
        for e in ((a, b), (b, c), (c, a)):
            edge.setdefault(e, []).append(t)
    used = [False] * len(tris)

    def grow(t, rot, mark):
        a, b, c = tris[t]
        s = [(a, b, c), (b, c, a), (c, a, b)][rot]
        s = list(s)
        taken = [t]
        seen = {t}
        while True:
            k = len(s) - 2                     # the number of the triangle to add
            x, y = s[-2], s[-1]
            want = (y, x) if k % 2 == 0 else (x, y)   # the edge the next triangle must have, in its own winding
            # triangle k is (s[k], s[k+1], z) when k is even and (s[k+1], s[k], z) when odd
            want = (x, y) if k % 2 == 0 else (y, x)
            nxt = None
            for u in edge.get(want, ()):
                if not used[u] and u not in seen:
                    nxt = u
                    break
            if nxt is None:
                break
            p, q, r = tris[nxt]
            z = r if (p, q) == want else (p if (q, r) == want else q)
            s.append(z)
            taken.append(nxt)
            seen.add(nxt)
        if mark:
            for u in taken:
                used[u] = True
        return s

    out = []
    for t in range(len(tris)):
        if used[t]:
            continue
        best = max(range(3), key=lambda r: len(grow(t, r, False)))
        s = grow(t, best, True)
        if out:
            out.append(RESTART)
        out += s
    return out


# ---------------------------------------------------------------------------------------------------------------------
# validation: the same list of rules as the mod's src/xmdcheck.h, in the same order with the same words
# ---------------------------------------------------------------------------------------------------------------------
def problem(d):
    """None when the game may be given this model; otherwise what is wrong. The game's loader checks nothing itself."""
    n = len(d)
    if n < 0xB0:
        return "shorter than a model's header"
    if d[:4] != MAGIC:
        return "not an XMD3 model"
    r16 = lambda o: struct.unpack_from("<H", d, o)[0]
    r32 = lambda o: struct.unpack_from("<I", d, o)[0]

    def finite(o, count):
        return all((v & 0x7F800000) != 0x7F800000 for v in struct.unpack_from("<%dI" % count, d, o))

    def ends(o, k):
        return 0 in d[o:o + k]
    if r32(4) != n:
        return "the size in the header is not the file's"
    nidx, nvert, ncv, nci, nca = r32(8), r32(0xC), r32(0x14), r32(0x18), r32(0x1C)
    nmat, nnode, nmesh = r16(0x28), r16(0x2A), r16(0x2C)
    vf, skin, nshape, ngroup, s0, s1 = r16(0x32), d[0x34], d[0x37], d[0x38], d[0x39], d[0x3A]
    npal, npal_all = r16(0x5A), r32(0x5C)
    old = not vf & 0x8000
    if skin > 3:
        return "more than three weights a vertex"
    if d[0x35] > 5:
        return "an unknown body type"
    if d[0x36] or d[0x3B] or r16(0x30) or r16(0x58) or r32(0x60):
        return "a reserved header field is not zero"
    if not finite(0x3C, 7):
        return "the model's box is not a number"
    if nnode < 1 or nnode > 255:
        return "the number of nodes is out of range"
    if nmesh < 1 or nmat < 1:
        return "no meshes or no texture sets"
    if nidx > 0x7FFFFFF or nvert > 0x7FFFFFF or ncv > 0xFFFF or nci > 0x7FFFFFF or nca > 0x7FFFFFF:
        return "a count is out of range"
    if (s0 != 20) if skin == 0 else (s0 not in (20, 24)):
        return "the first vertex stream has an unknown size"
    need1 = 12 + (4 if vf & 0x40 else 0) + (4 if vf & 0x20 else 0)
    if s1 < need1 or s1 > 24:
        return "the second vertex stream has an unknown size"
    if (npal != 0) if old else (npal < 1):
        return "palettes do not fit the model's kind"
    sec = struct.unpack_from("<19I", d, 0x64)
    if sec[3] or sec[4] or sec[13] or sec[14] or sec[15] or sec[16] or sec[18]:
        return "a section the game's models never have"
    if sec[10] < 0xB0 or sec[10] > n:
        return "the index section is not in the file"
    for i, size in ((0, nmat * NAME), (1, nnode * NODE), (2, nmesh * MESH), (5, nshape * SHAPE), (6, ngroup * GROUP),
                    (7, ncv * 12), (8, nci * 2), (9, nca * 2), (17, npal * PALETTE)):
        if not size:
            if sec[i]:
                return "an empty section has an offset"
            continue
        if sec[i] < 0xB0 or sec[i] + size > sec[10]:
            return "a section lies outside the block before the indices"
    if sec[10] + nidx * 2 > n:
        return "the indices run past the end of the file"
    if sec[11] < sec[10] or sec[11] + nvert * s0 > n:
        return "the first vertex stream is not in the file"
    if sec[12] < sec[11] or sec[12] + nvert * s1 > n:
        return "the second vertex stream is not in the file"
    for i in range(nmat):
        if not ends(sec[0] + i * NAME, NAME):
            return "a texture set's name has no end"
    for i in range(nnode):
        o = sec[1] + i * NODE
        if not ends(o, 15):
            return "a node's name has no end"
        if d[o + 15] != 0xFF and d[o + 15] >= i:
            return "a node's parent does not come before it"
        if not finite(o + 0x10, 32):
            return "a node's matrix is not a number"
    run = 0
    for k in range(npal):
        o = sec[17] + k * PALETTE
        first, cnt = r16(o), r16(o + 2)
        if first != run or cnt < 1 or cnt > PALETTE - 4:
            return "a palette's range is wrong"
        if any(b >= nnode for b in d[o + 4:o + 4 + cnt]):
            return "a palette names a node the model does not have"
        run += cnt
    if run != npal_all:
        return "the palettes' total is not the header's"
    want_i = want_v = 0
    half_pos = bool(skin and s0 == 20)
    for k in range(nmesh):
        o = sec[2] + k * MESH
        if not ends(o, 14):
            return "a mesh's name has no end"
        if r16(o + 0x10) != 0xFFFF:
            return "a mesh field the game's models keep at -1 is not"
        node = r16(o + 0x12)
        if node != 0xFFFF and node >= nnode:
            return "a mesh hangs on a node the model does not have"
        if not finite(o + 0x18, 7):
            return "a mesh's box is not a number"
        ic, vc, fi, fv = struct.unpack_from("<4I", d, o + 0x34)
        pal = d[o + 0x44]
        if ic < 3 or vc < 1 or vc > 0xFFFF:
            return "a mesh has too few indices or a wrong number of vertices"
        if fi != want_i or fv != want_v or ic > nidx - want_i or vc > nvert - want_v:
            return "a mesh's index or vertex range is out of step"
        if d[o + 0x45] > 3:
            return "a mesh has more than three weights a vertex"
        if d[o + 0x46] > 1:
            return "a mesh field has a value the game's models never have"
        if any(d[o + 0x47:o + 0x50]):
            return "a reserved mesh field is not zero"
        if (pal != 0) if old else (pal >= npal):
            return "a mesh uses a palette the model does not have"
        bones = nnode if old else r16(sec[17] + pal * PALETTE + 2)
        idx = struct.unpack_from("<%dH" % ic, d, sec[10] + fi * 2)
        if any(v != RESTART and v >= vc for v in idx):
            return "an index points past its mesh's vertices"
        a = sec[11] + fv * s0
        blk = d[a:a + vc * s0]
        if skin == 0:
            if any(b >= bones for b in blk[16::s0]):
                return "a vertex is bound to a bone its palette does not have"
        else:
            b0 = 12 if half_pos else 16
            for w in range(4):
                if any(wt and bn >= bones for bn, wt in zip(blk[b0 + w::s0], blk[b0 + 4 + w::s0])):
                    return "a vertex is bound to a bone its palette does not have"
        want_i += ic
        want_v += vc
    if want_i != nidx or want_v != nvert:
        return "the meshes do not cover all indices and vertices"
    for k in range(nshape):
        o = sec[5] + k * SHAPE
        if not finite(o, 9):
            return "a physics shape is not a number"
        if r32(o + 0x24) > 8 or d[o + 0x28] >= nnode or d[o + 0x29] > 2 or r16(o + 0x2A) or r32(o + 0x2C):
            return "a physics shape is out of range"
    if nci % 3 or nci // 3 * 5 != nca:
        return "the collision counts do not fit each other"
    if (ngroup == 0) != (nci == 0) or (nci and not ncv):
        return "collision groups without triangles or triangles without groups"
    tri = 0
    for k in range(ngroup):
        o = sec[6] + k * GROUP
        cnt = r32(o + 4)
        if r16(o) != 0xFFFF or r16(o + 2) != 0:
            return "a collision group's head is not as the game's models have it"
        if cnt % 3 or cnt > nci - tri * 3 or r32(o + 8) != tri * 3 or r32(o + 0xC) != tri * 5:
            return "a collision group's range is wrong"
        tri += cnt // 3
    if tri * 3 != nci:
        return "the collision groups do not cover all triangles"
    if nci and max(struct.unpack_from("<%dH" % nci, d, sec[8])) >= ncv:
        return "a collision triangle points past the points"
    if nci and max(struct.unpack_from("<%dH" % nca, d, sec[9])[4::5]) >= ncv:
        return "a collision triangle's normal is past the points"
    if ncv and not finite(sec[7], ncv * 3):
        return "a collision point is not a number"
    return None


def cmd_validate(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                files += [os.path.join(root, n) for n in sorted(names) if n.upper().endswith(".XMD")]
        else:
            files.append(p)
    bad = 0
    for p in files:
        with open(p, "rb") as f:
            r = problem(f.read())
        if r or len(files) < 20:
            print("%s\t%s" % (p, r or "ok"))
        bad += bool(r)
    print("%d models, %d refused" % (len(files), bad))
    return 1 if bad else 0


# ---------------------------------------------------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------------------------------------------------
def load(path):
    with open(path, "rb") as f:
        return Model.parse(f.read())


def obj_name(k, mesh):
    return "m%02d_%s" % (k, "".join(c if c.isalnum() or c in "_-" else "_" for c in mesh.name))


def cmd_info(path):
    m = load(path)
    h = m.head
    c = struct.unpack_from("<7f", h, 0x3C)
    print("%s: %d bytes" % (os.path.basename(path), struct.unpack_from("<I", h, 4)[0]))
    print("  vertex flags %04X, weights per vertex %d, body type %d, strides %d + %d" %
          (m.vertex_flags, m.skin, h[0x35], m.stride0, m.stride1))
    print("  box centre (%.2f %.2f %.2f) half size (%.2f %.2f %.2f) radius %.2f" % c)
    print("  texture sets: %s" % ", ".join(cstr(n) for n in m.materials))
    names = m.material_names()
    print("  nodes: %d" % len(m.nodes))
    for i, n in enumerate(m.nodes):
        print("    %3d %-15s parent %3d  at (%.2f %.2f %.2f)" % (i, n.name, -1 if n.parent == 0xFF else n.parent,
                                                                  n.local[12], n.local[13], n.local[14]))
    print("  meshes: %d" % len(m.meshes))
    for k, x in enumerate(m.meshes):
        tri = len(x.triangles())
        print("    %3d %-14s lod %d set %-12s node %3d flags %08X vertices %5d triangles %5d palette %d weights %d" %
              (k, x.name, x.lod, names.get(x.material, x.material), x.node, x.flags, len(x.verts0), tri, x.palette,
               x.weights))
    if m.palettes:
        print("  palettes: " + ", ".join(str(len(p)) for p in m.palettes) + " nodes")
    if m.shapes:
        print("  physics shapes: %d" % len(m.shapes))
    if m.groups:
        print("  collision: %d groups, %d triangles, %d points and normals" %
              (len(m.groups), len(m.cindices) // 3, len(m.cvectors)))


def wanted(m, lod):
    return [(k, x) for k, x in enumerate(m.meshes) if x.verts0 and (lod is None or x.lod == lod)]


def cmd_obj(path, out, lod=None, collision=False):
    m = load(path)
    names = m.material_names()
    lines = ["# %s, written by xmd.py" % os.path.basename(path), "mtllib %s" % (os.path.basename(out)[:-4] + ".mtl")]
    mats = set()
    if collision:
        if not m.groups:
            raise XmdError("this model has no collision")
        lines.append("o collision")
        for v in m.cvectors:
            lines.append("v %.9g %.9g %.9g" % (v[0], v[1], -v[2]))
        for t in range(len(m.cindices) // 3):
            a, b, c = m.cindices[t * 3:t * 3 + 3]
            lines.append("f %d %d %d" % (a + 1, c + 1, b + 1))
    else:
        base = 1
        for k, x in wanted(m, lod):
            mat = str(names.get(x.material, "set%d" % x.material))
            mats.add(mat)
            lines.append("o %s" % obj_name(k, x))
            lines.append("usemtl %s" % mat)
            for p in m.positions(x):
                lines.append("v %.9g %.9g %.9g" % (p[0], p[1], -p[2]))
            for u in m.uvs(x):
                lines.append("vt %.9g %.9g" % (u[0], 1.0 - u[1]))
            for v in x.verts1:
                lines.append("vn %.9g %.9g %.9g" % (v[0], v[1], -v[2]))
            has_n = bool(x.verts1)
            for a, b, c in x.triangles():
                # the mirror turns the winding over: write the triangle backwards
                ids = [base + a, base + c, base + b]
                lines.append("f " + " ".join("%d/%d/%d" % (i, i, i) if has_n else "%d/%d" % (i, i) for i in ids))
            base += len(x.verts0)
    with open(out, "w") as f:
        f.write("\n".join(lines) + "\n")
    with open(out[:-4] + ".mtl", "w") as f:
        for mat in sorted(mats):
            f.write("newmtl %s\nKd 0.8 0.8 0.8\nmap_Kd %s.dds\n\n" % (mat, mat))
    print("%s: %d objects" % (out, sum(1 for l in lines if l.startswith("o "))))


def read_obj(path):
    """-> {object name: (vertices [(pos, uv, normal)], triangles [(a, b, c)])}, in the game's coordinates and winding."""
    vs, vts, vns = [], [], []
    objs = {}
    cur = None
    with open(path, "r", errors="replace") as f:
        for line in f:
            p = line.split()
            if not p:
                continue
            if p[0] == "v":
                vs.append((float(p[1]), float(p[2]), -float(p[3])))
            elif p[0] == "vt":
                vts.append((float(p[1]), 1.0 - float(p[2])))
            elif p[0] == "vn":
                vns.append((float(p[1]), float(p[2]), -float(p[3])))
            elif p[0] in ("o", "g") and len(p) > 1:
                cur = objs.setdefault(p[1], ({}, [], []))
            elif p[0] == "f":
                if cur is None:
                    cur = objs.setdefault("default", ({}, [], []))
                index, verts, tris = cur
                ids = []
                for c in p[1:]:
                    q = (c.split("/") + ["", ""])[:3]
                    key = tuple((int(s) + (len(l) + 1 if int(s) < 0 else 0)) if s else 0 for s, l in zip(q, (vs, vts, vns)))
                    if key not in index:
                        index[key] = len(verts)
                        verts.append((vs[key[0] - 1], vts[key[1] - 1] if key[1] else None,
                                      vns[key[2] - 1] if key[2] else None))
                    ids.append(index[key])
                for i in range(1, len(ids) - 1):
                    tris.append((ids[0], ids[i + 1], ids[i]))     # backwards: the mirror again
    return {k: (v[1], v[2]) for k, v in objs.items()}


def normalize(v):
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / l, v[1] / l, v[2] / l) if l > 1e-20 else (0.0, 1.0, 0.0)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


FRONT = 1.0     # sign of (b - a) x (c - a) . normal for a triangle of the game (measured on all models)


def face_normals(pos, tris):
    acc = [[0.0, 0.0, 0.0] for _ in pos]
    for a, b, c in tris:
        n = cross(sub(pos[b], pos[a]), sub(pos[c], pos[a]))
        for i in (a, b, c):
            acc[i][0] += n[0] * FRONT
            acc[i][1] += n[1] * FRONT
            acc[i][2] += n[2] * FRONT
    return [normalize(n) for n in acc]


def tangents(pos, uv, nrm, tris):
    """The direction in which U grows along the surface, made square to the normal."""
    acc = [[0.0, 0.0, 0.0] for _ in pos]
    for a, b, c in tris:
        e1, e2 = sub(pos[b], pos[a]), sub(pos[c], pos[a])
        du1, dv1 = uv[b][0] - uv[a][0], uv[b][1] - uv[a][1]
        du2, dv2 = uv[c][0] - uv[a][0], uv[c][1] - uv[a][1]
        det = du1 * dv2 - du2 * dv1
        if abs(det) < 1e-20:
            continue
        t = tuple((e1[i] * dv2 - e2[i] * dv1) / det for i in range(3))
        t = normalize(t)
        for i in (a, b, c):
            acc[i][0] += t[0]
            acc[i][1] += t[1]
            acc[i][2] += t[2]
    out = []
    for t, n in zip(acc, nrm):
        d = dot(t, n)
        t = (t[0] - n[0] * d, t[1] - n[1] * d, t[2] - n[2] * d)
        if dot(t, t) < 1e-12:
            t = cross(n, (0.0, 0.0, 1.0) if abs(n[2]) < 0.9 else (1.0, 0.0, 0.0))
        out.append(normalize(t))
    return out


class Nearest:
    """The nearest points of a set, by a grid."""
    def __init__(self, pts):
        self.pts = pts
        lo = [min(p[i] for p in pts) for i in range(3)]
        hi = [max(p[i] for p in pts) for i in range(3)]
        size = max(hi[i] - lo[i] for i in range(3)) or 1.0
        self.cell = size / max(1.0, len(pts) ** (1.0 / 3.0))
        self.grid = {}
        for i, p in enumerate(pts):
            self.grid.setdefault(self.key(p), []).append(i)

    def key(self, p):
        return (int(math.floor(p[0] / self.cell)), int(math.floor(p[1] / self.cell)), int(math.floor(p[2] / self.cell)))

    def find(self, p):
        """Every point that is as near to p as the nearest one (vertices doubled along a texture seam share a place)."""
        k = self.key(p)
        found = []
        bd = 1e300
        r = 0
        while True:
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    for dz in range(-r, r + 1):
                        if max(abs(dx), abs(dy), abs(dz)) != r:
                            continue
                        for i in self.grid.get((k[0] + dx, k[1] + dy, k[2] + dz), ()):
                            q = self.pts[i]
                            d = (q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2 + (q[2] - p[2]) ** 2
                            found.append((d, i))
                            if d < bd:
                                bd = d
            if found and (bd <= (r * self.cell) ** 2 or r > 64):
                lim = bd + 1e-12 + bd * 1e-6
                return [i for d, i in found if d <= lim]
            r += 1
            if r > 64 and not found:
                return [min(range(len(self.pts)), key=lambda i: sum((self.pts[i][j] - p[j]) ** 2 for j in range(3)))]


def replace_mesh(m, x, verts, tris):
    """Give mesh x new geometry. verts: [(pos, uv or None, normal or None)], tris in the game's winding."""
    if not verts or not tris:
        raise XmdError("mesh %s: the object is empty" % x.name)
    if len(verts) >= RESTART:
        raise XmdError("mesh %s: %d vertices, a mesh holds at most 65534" % (x.name, len(verts)))
    old_pos = m.positions(x)
    old_uv = m.uvs(x)
    near = Nearest(old_pos)
    src = []
    for pv, tv, nv in verts:
        cand = near.find(pv)
        if len(cand) > 1:
            # several original vertices in that place: the one whose texture coordinates and normal are closest
            def far(i):
                d = 0.0
                if tv is not None:
                    d += (old_uv[i][0] - tv[0]) ** 2 + (old_uv[i][1] - tv[1]) ** 2
                if nv is not None and x.verts1:
                    d += sum((x.verts1[i][j] - nv[j]) ** 2 for j in range(3)) * 1e-3
                return d
            cand.sort(key=far)
        src.append(cand[0])
    pos = [v[0] for v in verts]
    uv = [v[1] if v[1] is not None else old_uv[s] for v, s in zip(verts, src)]

    def unit(n):
        l2 = dot(n, n)
        return n if abs(l2 - 1.0) < 2e-3 else normalize(n)
    if any(v[2] is None for v in verts):
        fn = face_normals(pos, tris)
        nrm = [unit(v[2]) if v[2] is not None else fn[i] for i, v in enumerate(verts)]
    else:
        nrm = [unit(v[2]) for v in verts]
    tan = tangents(pos, uv, nrm, tris)
    halfpos = bool(m.skin and m.stride0 == 20)
    v0, v1 = [], []
    for i, s in enumerate(src):
        o = x.verts0[s]
        if halfpos:
            v0.append((half(pos[i][0]), half(pos[i][1]), half(pos[i][2]), 0.0, half(uv[i][0]), half(uv[i][1])) + o[6:])
        else:
            v0.append((f32(pos[i][0]), f32(pos[i][1]), f32(pos[i][2]), half(uv[i][0]), half(uv[i][1])) + o[5:])
        if x.verts1:
            v1.append(tuple(half(c) for c in nrm[i] + tan[i]) + x.verts1[s][6:])
    extra = len(x.extra1) // len(x.verts0) if x.verts0 and x.extra1 else 0
    if extra:
        x.extra1 = b"".join(x.extra1[s * extra:(s + 1) * extra] for s in src)
    x.verts0, x.verts1, x.asis = v0, v1, {}
    x.strip = stripify(tris)
    m.set_bounds(x)


def cmd_import(path, objpath, out):
    m = load(path)
    objs = read_obj(objpath)
    exact = m.box_is_union()
    done = 0
    for k, x in enumerate(m.meshes):
        name = obj_name(k, x)
        hit = objs.get(name)
        if hit is None:      # Blender may add ".001" to a name, or the user may have kept only the index
            for n, v in objs.items():
                if n.split(".")[0] == name or n.split("_")[0] == "m%02d" % k:
                    hit = v
                    break
        if hit is None:
            continue
        verts, tris = hit
        before = (len(x.verts0), len(x.triangles()))
        replace_mesh(m, x, verts, tris)
        print("  %-20s vertices %5d -> %5d, triangles %5d -> %5d, indices %d" %
              (name, before[0], len(x.verts0), before[1], len(x.triangles()), len(x.strip)))
        done += 1
    if not done:
        raise XmdError("no object of %s is named like a mesh of this model (m00_NAME, m01_NAME, ...)" % objpath)
    m.set_model_bounds(exact)
    data = m.build()
    Model.parse(data)          # what was written must read back
    bad = problem(data)
    if bad:
        raise XmdError("the result would be refused by the mod (%s); nothing written" % bad)
    with open(out, "wb") as f:
        f.write(data)
    print("%s: %d meshes replaced, %d bytes" % (out, done, len(data)))


# ---------------------------------------------------------------------------------------------------------------------
# smooth: every triangle into four, the new points on the curve the normals describe
# ---------------------------------------------------------------------------------------------------------------------
HARD_COS = math.cos(math.radians(30.0))     # normals at one place further apart than this make it a hard vertex


def join_weights(ta, tb, room, filler):
    """Bones and weights (b0..b3, w0..w3) of a point halfway between two vertices: the two sets joined, the `room`
    heaviest kept, as whole numbers that add up to 100."""
    acc = {}
    for t in (ta, tb):
        for i in range(4):
            if t[4 + i]:
                acc[t[i]] = acc.get(t[i], 0) + t[4 + i]
    top = sorted(acc.items(), key=lambda kv: (-kv[1], kv[0]))[:max(1, min(room, 3))]
    if not top:
        return ta
    total = sum(w for _, w in top)
    ws = [w * 100 // total for _, w in top]
    for i in range(100 - sum(ws)):
        ws[i % len(ws)] += 1
    bones = [b for b, _ in top] + [filler] * (3 - len(top)) + [ta[3]]
    return tuple(bones) + tuple(ws + [0] * (3 - len(ws))) + (ta[7],)


def to_float_positions(m):
    """A skinned model of kind C (positions as four halves) becomes kind B (three floats): the same values, the first
    stream four bytes a vertex longer. Nothing else of the model depends on the kind."""
    if not (m.skin and m.stride0 == 20):
        return False
    for x in m.meshes:
        if any(st == 0 for st, _ in x.asis):
            raise XmdError("mesh %s has vertices this tool keeps as raw bytes; use --halves" % x.name)
        x.verts0 = [v[:3] + v[4:] for v in x.verts0]
    head = bytearray(m.head)
    head[0x39] = 24
    m.head = bytes(head)
    return True


SHARP_TURN_COS = -0.5     # a sharp line that turns by more than 60 degrees at a point makes the point a corner


def loop_beta(n):
    """Loop's weight of one neighbour when a point with n neighbours is refined."""
    if n == 3:
        return 3.0 / 16
    return (5.0 / 8 - (3.0 / 8 + 0.25 * math.cos(2 * math.pi / n)) ** 2) / n


class Surface:
    """The chosen meshes as the control mesh of one Loop subdivision surface. `pos`: the places (the vertices of all
    the meshes that lie at one point are one place); `tris`: the triangles between places; `crease`: the edges that
    stay sharp (given ones, and every edge that has not exactly two triangles); `corner`: the places that never move
    (given ones, a place where three or more sharp edges meet or a sharp line turns sharply, a place with no surface
    round it: a vertex that no triangle uses). The other places on a sharp line slide along it only; the rest are smooth."""

    def __init__(self, pos, tris, crease, corner):
        self.pos, self.tris = pos, tris
        self.opp = {}
        for t in tris:
            for u, v, w in ((t[0], t[1], t[2]), (t[1], t[2], t[0]), (t[2], t[0], t[1])):
                self.opp.setdefault((u, v) if u < v else (v, u), []).append(w)
        self.crease = set(e for e in crease if e in self.opp) | set(e for e, o in self.opp.items() if len(o) != 2)
        self.nbr = [[] for _ in pos]
        self.line = [[] for _ in pos]
        for u, v in self.opp:
            self.nbr[u].append(v)
            self.nbr[v].append(u)
        for u, v in self.crease:
            self.line[u].append(v)
            self.line[v].append(u)
        self.kind = []                      # 0 smooth, 1 on a sharp line, 2 corner
        for i in range(len(pos)):
            c = self.line[i]
            if i in corner or len(c) > 2 or len(self.nbr[i]) < 3:
                k = 2
            elif len(c) == 2:
                d1, d2 = normalize(sub(pos[c[0]], pos[i])), normalize(sub(pos[c[1]], pos[i]))
                k = 2 if dot(d1, d2) > SHARP_TURN_COS else 1
            else:
                k = 0
            self.kind.append(k)
        self.corner = set(i for i, k in enumerate(self.kind) if k == 2)

    def limit(self):
        """Where each place ends up on the finished surface."""
        out = []
        for i, p in enumerate(self.pos):
            k = self.kind[i]
            if k == 2:
                out.append(p)
            elif k == 1:
                q, r = self.pos[self.line[i][0]], self.pos[self.line[i][1]]
                out.append(tuple(p[j] * (2.0 / 3) + (q[j] + r[j]) / 6 for j in range(3)))
            else:
                ns = self.nbr[i]
                n = len(ns)
                w = 3.0 / (8 * loop_beta(n))
                out.append(tuple((p[j] * w + sum(self.pos[q][j] for q in ns)) / (w + n) for j in range(3)))
        return out

    def refine(self, flat=False):
        """One step: (the finer surface, the place made on each edge). Old places keep their numbers."""
        pos = []
        for i, p in enumerate(self.pos):
            k = 2 if flat else self.kind[i]
            if k == 2:
                pos.append(p)
            elif k == 1:
                q, r = self.pos[self.line[i][0]], self.pos[self.line[i][1]]
                pos.append(tuple(p[j] * 0.75 + (q[j] + r[j]) / 8 for j in range(3)))
            else:
                ns = self.nbr[i]
                bt = loop_beta(len(ns))
                pos.append(tuple(p[j] * (1 - len(ns) * bt) + bt * sum(self.pos[q][j] for q in ns) for j in range(3)))
        made = {}
        crease = set()
        for e in sorted(self.opp):
            o = self.opp[e]
            pa, pb = self.pos[e[0]], self.pos[e[1]]
            i = made[e] = len(pos)
            if flat or e in self.crease:
                pos.append(tuple((pa[j] + pb[j]) / 2 for j in range(3)))
            else:
                pc, pd = self.pos[o[0]], self.pos[o[1]]
                pos.append(tuple((pa[j] + pb[j]) * 0.375 + (pc[j] + pd[j]) * 0.125 for j in range(3)))
            if e in self.crease:
                crease.add((e[0], i))
                crease.add((e[1], i))
        tris = []
        for a, b, c in self.tris:
            ab = made[(a, b) if a < b else (b, a)]
            bc = made[(b, c) if b < c else (c, b)]
            ca = made[(c, a) if c < a else (a, c)]
            tris += [tuple(sorted(t)) for t in ((a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca))]
        return Surface(pos, tris, crease, self.corner), made


FOLD_COS = math.cos(math.radians(60.0))     # two triangles that meet at a sharper fold than this make a sharp edge
ROUND_CAP = 0.2           # a new point leaves its edge by at most this part of the edge's length (a quarter circle: 0.207)
UPRIGHT_COS = 0.2         # a new triangle may lean away from the triangle it was cut from by no more than this cosine allows


def smooth_once(m, ks, flat=False):
    """Cut every triangle of the meshes numbered ks in four. A new point leaves the middle of its edge by as much
    as the Loop surface of the mesh rises over its own chord there, with three limits: the point does not slide
    along its edge (its texture place and weights are the edge's middle), it leaves the edge by ROUND_CAP of the
    edge's length at most, and it is pulled back where a new triangle would turn over. Original vertices keep
    their numbers and their values. Returns (the largest distance of a new point from its straight edge, how many
    new points were held back)."""
    skinned = bool(m.skin)
    halfpos = bool(skinned and m.stride0 == 20)
    uvk = 4 if halfpos else 3
    rest = uvk + 2
    store = half if halfpos else f32
    # places
    place, ppos, vplace = {}, [], {}
    for k in ks:
        got = []
        for v in m.meshes[k].verts0:
            g = place.get(v[:3])
            if g is None:
                g = place[v[:3]] = len(ppos)
                ppos.append(v[:3])
            got.append(g)
        vplace[k] = got
    # a place that a mesh left as it is also uses must not move, or the two would part
    lod = m.meshes[ks[0]].lod
    fixed = set()
    for k, x in enumerate(m.meshes):
        if k not in ks and x.lod == lod:
            drawn = set(i for t in x.triangles() for i in t)
            fixed.update(place[x.verts0[i][:3]] for i in drawn if x.verts0[i][:3] in place)
    # triangles between places; an edge is sharp when the two triangles on it use different normals at an end
    mtris = {k: m.meshes[k].triangles() for k in ks}
    tris, seen, hard, faces = set(), {}, set(), {}
    for k in ks:
        x, g = m.meshes[k], vplace[k]
        for t in mtris[k]:
            gt = (g[t[0]], g[t[1]], g[t[2]])
            if len(set(gt)) == 3 and tuple(sorted(gt)) not in tris:
                tris.add(tuple(sorted(gt)))
                fn = cross(sub(ppos[gt[1]], ppos[gt[0]]), sub(ppos[gt[2]], ppos[gt[0]]))
                if dot(fn, fn) > 1e-24:
                    fn = normalize(fn)
                    for u, v in ((gt[0], gt[1]), (gt[1], gt[2]), (gt[2], gt[0])):
                        faces.setdefault((u, v) if u < v else (v, u), []).append(fn)
            for u, v in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                if g[u] == g[v]:
                    continue
                if g[u] > g[v]:
                    u, v = v, u
                e = (g[u], g[v])
                if e[0] in fixed and e[1] in fixed:
                    hard.add(e)
                if not x.verts1:
                    continue
                nu, nv = x.verts1[u][:3], x.verts1[v][:3]
                if not all(math.isfinite(c) for c in nu + nv):
                    continue
                rec = (normalize(nu), normalize(nv))
                old = seen.get(e)
                if old is None:
                    seen[e] = rec
                elif dot(old[0], rec[0]) < HARD_COS or dot(old[1], rec[1]) < HARD_COS:
                    hard.add(e)
    # ... and when the surface itself folds there
    for e, fs in faces.items():
        if len(fs) == 2 and dot(fs[0], fs[1]) < FOLD_COS:
            hard.add(e)
    tris = sorted(tris)
    surf = Surface(list(ppos), tris, hard, fixed)
    finer, made = surf.refine(flat)
    lim = finer.pos if flat else finer.limit()      # the first len(ppos) of them: where the original places ended up
    # the new points: off the edge only, and not too far
    mids, move, held = {}, {}, set()
    for e, i in made.items():
        pa, pb = ppos[e[0]], ppos[e[1]]
        mid = mids[i] = tuple((pa[j] + pb[j]) / 2 for j in range(3))
        d = tuple(lim[i][j] - (lim[e[0]][j] + lim[e[1]][j]) / 2 for j in range(3))     # the surface over its own chord
        ed = sub(pb, pa)
        l2 = dot(ed, ed)
        if l2 > 0:
            along = dot(d, ed) / l2
            d = tuple(d[j] - along * ed[j] for j in range(3))
        n, cap = math.sqrt(dot(d, d)), ROUND_CAP * math.sqrt(l2)
        if n > cap:
            d = tuple(c * cap / n for c in d)
            held.add(i)
        move[i] = d
    # no new triangle may turn over
    rounds = 0
    while not flat:
        bad = set()
        for a, b, c in tris:
            pn = cross(sub(ppos[b], ppos[a]), sub(ppos[c], ppos[a]))
            pl = math.sqrt(dot(pn, pn))
            if pl < 1e-12:
                continue
            ab, bc, ca = made[(a, b)], made[(b, c)], made[(a, c)]
            if not (any(move[ab]) or any(move[bc]) or any(move[ca])):
                continue
            qa, qb, qc = ppos[a], ppos[b], ppos[c]
            qab, qbc, qca = (tuple(mids[i][j] + move[i][j] for j in range(3)) for i in (ab, bc, ca))
            for u, v, w in ((qa, qab, qca), (qab, qb, qbc), (qca, qbc, qc), (qab, qbc, qca)):
                cn = cross(sub(v, u), sub(w, u))
                cl = math.sqrt(dot(cn, cn))
                if cl < 1e-14 or dot(cn, pn) < UPRIGHT_COS * cl * pl:
                    bad.update((ab, bc, ca))
                    break
        if not bad:
            break
        held |= bad
        for i in bad:
            move[i] = tuple(c * 0.5 for c in move[i]) if rounds < 4 else (0.0, 0.0, 0.0)
        rounds += 1
    final = {i: tuple(mids[i][j] + move[i][j] for j in range(3)) for i in mids}
    off = max([math.sqrt(dot(d, d)) for d in move.values()] or [0.0])
    for k in ks:
        x, g = m.meshes[k], vplace[k]
        v0, v1 = x.verts0, x.verts1
        extra = len(x.extra1) // len(v0) if v0 and x.extra1 else 0
        tails = [x.extra1]
        idle = {}
        if skinned:
            for v in v0:
                for i in range(3):
                    if not v[rest + 4 + i]:
                        idle[v[rest + i]] = idle.get(v[rest + i], 0) + 1
        filler = max(idle, key=idle.get) if idle else 0
        mine = {}

        def mid(a, b):
            e = (a, b) if a < b else (b, a)
            i = mine.get(e)
            if i is not None:
                return i
            va, vb = v0[e[0]], v0[e[1]]
            ga, gb = g[e[0]], g[e[1]]
            gm = made.get((ga, gb) if ga < gb else (gb, ga))
            if ga == gb:
                p = va[:3]
            elif gm is None:            # an edge of triangles with no area only (two corners at one place): no surface there
                p = tuple(store((va[j] + vb[j]) / 2) for j in range(3))
            else:
                p = tuple(store(c) for c in final[gm])
            uv = (half((va[uvk] + vb[uvk]) / 2), half((va[uvk + 1] + vb[uvk + 1]) / 2))
            tail = join_weights(va[rest:], vb[rest:], x.weights, filler) if skinned else va[rest:]
            i = mine[e] = len(v0)
            v0.append(p + va[3:uvk] + uv + tail)
            if v1:
                wa, wb = v1[e[0]], v1[e[1]]
                n = (wa[0] + wb[0], wa[1] + wb[1], wa[2] + wb[2])
                n = normalize(n) if dot(n, n) > 1e-8 else wa[:3]
                t = (wa[3] + wb[3], wa[4] + wb[4], wa[5] + wb[5])     # as the model has them: not made square to the normal
                t = normalize(t) if dot(t, t) > 1e-8 else wa[3:6]
                more = tuple(half((p_ + q_) / 2) if isinstance(p_, float) else (p_ + q_ + 1) // 2 for p_, q_ in zip(wa[6:], wb[6:]))
                v1.append(tuple(half(c) for c in n + t) + more)
            if extra:
                tails.append(x.extra1[e[0] * extra:(e[0] + 1) * extra])
            return i

        out = []
        for a, b, c in mtris[k]:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            out += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
        if len(v0) >= RESTART:
            raise XmdError("mesh %s: %d vertices after the refinement, a mesh holds at most 65534" % (x.name, len(v0)))
        x.extra1 = b"".join(tails)
        x.strip = stripify(out)
        m.set_bounds(x)
    return off, len(held)


def smooth_data(data, levels=1, lod=None, only=None, flat=False, halves=False, say=None):
    """The bytes of a model refined as `smooth` does: (new bytes, meshes, triangles before, triangles after, largest offset,
    points held back). Raises XmdError when the model cannot be refined or the result would be refused by the mod."""
    say = say or (lambda text: None)
    m = Model.parse(data)
    if not halves and to_float_positions(m):
        say("  positions rewritten as 32-bit numbers (first stream 20 -> 24 bytes a vertex)")
    lod = 0 if lod is None else lod
    texts = [t.upper() for t in only.split(",") if t] if only else None
    ks = [k for k, x in enumerate(m.meshes) if x.lod == lod and x.verts0 and x.triangles()
          and (texts is None or any(t in x.name.upper() for t in texts))]
    if not ks:
        raise XmdError("no mesh of level of detail %d%s" % (lod, " with such a name" if texts else ""))
    if not 1 <= levels <= 3:
        raise XmdError("--levels is 1, 2 or 3")
    exact = m.box_is_union()
    before = {k: (len(m.meshes[k].verts0), len(m.meshes[k].triangles())) for k in ks}
    off, held = 0.0, 0
    for _ in range(levels):
        o, h = smooth_once(m, ks, flat)
        off, held = max(off, o), held + h
    for k in ks:
        x = m.meshes[k]
        say("  %-20s vertices %5d -> %5d, triangles %5d -> %5d, indices %d" %
            (obj_name(k, x), before[k][0], len(x.verts0), before[k][1], len(x.triangles()), len(x.strip)))
    m.set_model_bounds(exact)
    data = m.build()
    Model.parse(data)          # what was written must read back
    bad = problem(data)
    if bad:
        raise XmdError("the result would be refused by the mod (%s); nothing written" % bad)
    return (data, len(ks), sum(b[1] for b in before.values()), sum(len(m.meshes[k].triangles()) for k in ks), off, held)


def cmd_smooth(path, out, levels=1, lod=None, only=None, flat=False, halves=False):
    with open(path, "rb") as f:
        src = f.read()
    data, meshes, before, after, off, held = smooth_data(src, levels, lod, only, flat, halves, print)
    with open(out, "wb") as f:
        f.write(data)
    print("%s: %d meshes refined, %d -> %d triangles, a new point at most %.4f off its straight edge, %d held back, %d bytes" %
          (out, meshes, before, after, off, held, len(data)))


# ---- glTF ----
def mat_mul(a, b):
    return [sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4)]


MIRROR = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, -1, 0, 0, 0, 0, 1]


def mirrored(mx):
    """S * M * S for the mirror S = diag(1, 1, -1): the same transform in the right-handed space."""
    return mat_mul(mat_mul(MIRROR, list(mx)), MIRROR)


def cmd_gltf(path, out, lod=None):
    m = load(path)
    names = m.material_names()
    buf = bytearray()
    views, accs = [], []

    def add(fmt, rows, comp, typ, target=None, minmax=False):
        while len(buf) % 4:
            buf.append(0)
        start = len(buf)
        flat = [c for r in rows for c in r] if rows and isinstance(rows[0], (tuple, list)) else list(rows)
        buf.extend(struct.pack("<%d%s" % (len(flat), fmt), *flat))
        v = {"buffer": 0, "byteOffset": start, "byteLength": len(buf) - start}
        if target:
            v["target"] = target
        views.append(v)
        a = {"bufferView": len(views) - 1, "componentType": comp, "count": len(rows), "type": typ}
        if minmax and rows:
            a["min"] = [min(r[i] for r in rows) for i in range(len(rows[0]))]
            a["max"] = [max(r[i] for r in rows) for i in range(len(rows[0]))]
        accs.append(a)
        return len(accs) - 1

    nodes = []
    for i, n in enumerate(m.nodes):
        # the game's matrices act on row vectors; glTF stores columns: the same 16 numbers in the same order
        nodes.append({"name": n.name, "matrix": mirrored(n.local)})
    roots = []
    for i, n in enumerate(m.nodes):
        if n.parent == 0xFF or n.parent >= len(m.nodes):
            roots.append(i)
        else:
            nodes[n.parent].setdefault("children", []).append(i)
    skinned = bool(m.nodes) and bool(m.palettes or m.skin == 0)
    gl_meshes, materials, matidx = [], [], {}
    for k, x in wanted(m, lod):
        pos = [(p[0], p[1], -p[2]) for p in m.positions(x)]
        prim = {"attributes": {"POSITION": add("f", pos, 5126, "VEC3", 34962, True)}}
        prim["attributes"]["TEXCOORD_0"] = add("f", m.uvs(x), 5126, "VEC2", 34962)
        if x.verts1:
            prim["attributes"]["NORMAL"] = add("f", [normalize((v[0], v[1], -v[2])) for v in x.verts1], 5126, "VEC3", 34962)
        if skinned:
            js, ws = [], []
            for b in m.bones(x):
                b = (b + [(0, 0.0)] * 4)[:4]
                if not any(w for _, w in b):
                    b = [(max(x.node, 0), 1.0)] + b[1:]
                js.append([j if w else 0 for j, w in b])
                ws.append([w for _, w in b])
            prim["attributes"]["JOINTS_0"] = add("H", js, 5123, "VEC4", 34962)
            prim["attributes"]["WEIGHTS_0"] = add("f", ws, 5126, "VEC4", 34962)
        tris = [i for a, b, c in x.triangles() for i in (a, c, b)]
        prim["indices"] = add("H", tris, 5123, "SCALAR", 34963)
        mat = str(names.get(x.material, "set%d" % x.material))
        if mat not in matidx:
            matidx[mat] = len(materials)
            materials.append({"name": mat, "pbrMetallicRoughness": {"baseColorFactor": [0.8, 0.8, 0.8, 1], "metallicFactor": 0},
                              "doubleSided": True})
        prim["material"] = matidx[mat]
        gl_meshes.append({"name": obj_name(k, x), "primitives": [prim]})
        node = {"name": obj_name(k, x), "mesh": len(gl_meshes) - 1}
        if skinned:
            node["skin"] = 0
        nodes.append(node)
        roots.append(len(nodes) - 1)
    g = {"asset": {"version": "2.0", "generator": "xmd.py"}, "scene": 0, "scenes": [{"nodes": roots}], "nodes": nodes,
         "meshes": gl_meshes, "materials": materials, "accessors": accs, "bufferViews": views}
    if skinned:
        inv = [mirrored(n.inverse) for n in m.nodes]
        g["skins"] = [{"joints": list(range(len(m.nodes))), "inverseBindMatrices": add("f", inv, 5126, "MAT4")}]
    g["buffers"] = [{"byteLength": len(buf), "uri": "data:application/octet-stream;base64," + base64.b64encode(bytes(buf)).decode()}]
    with open(out, "w") as f:
        json.dump(g, f)
    print("%s: %d meshes, %d nodes" % (out, len(gl_meshes), len(m.nodes)))


def check_one(path):
    with open(path, "rb") as f:
        d = f.read()
    if d[:4] != MAGIC:
        return path, "skipped (%r)" % d[:4]
    try:
        b = Model.parse(d).build()
    except Exception as e:      # noqa
        return path, "error: %s" % e
    if b != d:
        at = next((i for i in range(min(len(b), len(d))) if b[i] != d[i]), min(len(b), len(d)))
        return path, "differs at %Xh (sizes %d and %d)" % (at, len(d), len(b))
    return path, "ok"


def cmd_check(paths):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                files += [os.path.join(root, n) for n in sorted(names) if n.upper().endswith(".XMD")]
        else:
            files.append(p)
    try:
        import multiprocessing
        with multiprocessing.Pool() as pool:
            res = pool.map(check_one, files, chunksize=8)
    except (ImportError, OSError):
        res = [check_one(p) for p in files]
    ok = sum(1 for _, r in res if r == "ok")
    skipped = sum(1 for _, r in res if r.startswith("skipped"))
    for p, r in res:
        if r != "ok" and not r.startswith("skipped"):
            print("%s: %s" % (p, r))
    print("%d models identical after a rebuild, %d not XMD3, %d wrong" % (ok, skipped, len(res) - ok - skipped))
    return 0 if ok + skipped == len(res) else 1


def main(a):
    def opt(name, arg=True):
        if name in a:
            i = a.index(name)
            v = a[i + 1] if arg else True
            del a[i:i + (2 if arg else 1)]
            return v
        return None
    lod = opt("--lod")
    lod = int(lod) if lod is not None else None
    collision = bool(opt("--collision", False))
    levels = opt("--levels")
    only = opt("--only")
    flat = bool(opt("--flat", False))
    halves = bool(opt("--halves", False))
    try:
        if len(a) == 2 and a[0] == "info":
            cmd_info(a[1])
        elif len(a) == 3 and a[0] == "obj":
            cmd_obj(a[1], a[2], lod, collision)
        elif len(a) == 3 and a[0] == "gltf":
            cmd_gltf(a[1], a[2], lod)
        elif len(a) == 4 and a[0] == "import":
            cmd_import(a[1], a[2], a[3])
        elif len(a) == 3 and a[0] == "smooth":
            cmd_smooth(a[1], a[2], int(levels) if levels else 1, lod, only, flat, halves)
        elif len(a) >= 2 and a[0] == "check":
            return cmd_check(a[1:])
        elif len(a) >= 2 and a[0] == "validate":
            return cmd_validate(a[1:])
        else:
            print(__doc__)
            return 2
    except XmdError as e:
        print("xmd.py: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
