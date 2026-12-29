#!/usr/bin/env python3
"""An independent check of SoftShadows (src/softshadow.h) on the game's own shaders.

The option replaces the filter of the sun shadow in the 24 receiver shaders of DP.exe by a grid of N x N taps (N = 4 or
6): one texel apart (width 0), or of a fixed width whatever the map's size, turned and shifted from pixel to pixel and
laid along the pixel's own surface (width 1..3). This script builds the patched bytecode a second time, from the
description alone, and then RUNS both the game's shader and the patched one in a small interpreter of ps_3_0 on made-up
pixels. For width 0:

  1. With shadow maps that answer a plane (a value linear in the place and the depth asked) a symmetric filter of any
     width answers the value at its centre. So the patched shader must give the picture of the game's own, in every
     cascade and behind the last one. That proves the places and depths the new taps are taken at, and that each result
     reaches the right branch, without trusting the formulas this script and the patch share.
  2. The new taps themselves: N x N of them a cascade, on a grid one texel apart around the centre of the game's own taps,
     at the depth of the game's own taps.
  3. The shader stays within the 512 instruction slots every ps_3_0 device takes.

For width 1..3 the interpreter runs a pixel together with its neighbours to the right and below (the shader asks how its
values change to them), and the inputs change across the screen as a flat surface's do:

  4. Every new tap stands where the description puts it: on the grid of the width's own step (a table of this script,
     apart from the patch's numbers), turned by the angle and shifted by the part of a step that the pixel's place on the
     screen gives, around the centre of the game's own taps.
  5. Every new tap has the depth the surface has at the tap's place. The surface is taken from the game's own taps in the
     pixel and in its two neighbours, not from the patch. Where the surface is steeper than the patch allows, the depth
     step is the allowed one; where the card cannot tell a slope (nothing changes between the pixels), the depth is the
     pixel's own and nothing is divided by zero.
  6. The game's shader, with each map answering the average the new taps met, gives the patched shader's picture: the
     average reaches the right branch, for whatever the shader does with it afterwards.

It prints one line a shader, grid and width with `--table`, `{address, grid, width, words, FNV-1a}`: the table
tests/test_softshadow.cpp holds, which the C++ patch must reproduce bit for bit. Shaders that are the same bytecode at
another address are run once; the different ones run side by side (`--one-process` runs them in turn).

    python3 tests/softshadow_check.py DP.exe            (the game's executable is not part of this repository)
"""
import math
import random
import struct
import sys

RECEIVERS = [0xA17B74, 0xA1807C, 0xA18588, 0xA18A90, 0xA18F9C, 0xA194A4, 0xA1A8A4, 0xA1AE78, 0xA1B450, 0xA1BA24, 0xA1BFFC,
             0xA1C5D0, 0xA1E48C, 0xA1EB3C, 0xA1F1EC, 0xA1F89C, 0xA1FF4C, 0xA205FC, 0xA22590, 0xA22D0C, 0xA23488, 0xA23C04,
             0xA24380, 0xA24AFC]
END = 0x0000FFFF


def load(path):
    d = open(path, "rb").read()
    pe = struct.unpack_from("<I", d, 0x3C)[0]
    count = struct.unpack_from("<H", d, pe + 6)[0]
    opt = struct.unpack_from("<H", d, pe + 20)[0]
    secs = []
    for i in range(count):
        o = pe + 24 + opt + 40 * i
        _, va, rs, ro = struct.unpack_from("<IIII", d, o + 8)
        secs.append((0x400000 + va, rs, ro))
    return d, secs


def words_at(d, secs, va):
    for a, rs, ro in secs:
        if a <= va < a + rs:
            o = va - a + ro
            out = []
            while True:
                w = struct.unpack_from("<I", d, o)[0]
                out.append(w)
                o += 4
                if w == END:
                    return out
                if w & 0xFFFF == 0xFFFE:   # a comment: its words are data, an end token among them means nothing
                    n = (w >> 16) & 0x7FFF
                    out.extend(struct.unpack_from("<%dI" % n, d, o))
                    o += 4 * n
    raise SystemExit("no such address: %X" % va)


def reg_type(t):
    return ((t >> 28) & 7) | ((t >> 8) & 0x18)


def instructions(code):
    """[(index of the first word, opcode, whole first word, operand words)], comments left out."""
    out, i = [], 1
    while code[i] != END:
        tok = code[i]
        if tok & 0xFFFF == 0xFFFE:
            i += 1 + ((tok >> 16) & 0x7FFF)
            continue
        n = (tok >> 24) & 0xF
        out.append((i, tok & 0xFFFF, tok, code[i + 1:i + 1 + n]))
        i += 1 + n
    return out, i


# ---- the patch, written a second time ----
def dst(r, mask):
    return 0x80000000 | (mask << 16) | r


def src(r, swz):
    return 0x80000000 | (swz << 16) | r


def rep(c):
    return c * 0x55   # the swizzle that repeats one component


def cst(idx, swz):
    return 0xA0000000 | (swz << 16) | idx


def inp(idx, swz):
    return 0x90000000 | (swz << 16) | idx


MOV, ADD, MAD, MUL, RCP, TEXLDP, DEF = 0x02000001, 0x03000002, 0x04000004, 0x03000005, 0x02000006, 0x03010042, 0x05000051
MIN, MAX, FRC, SINCOS, DCL, DSX, DSY = 0x0300000A, 0x0300000B, 0x02000013, 0x02000025, 0x0200001F, 0x0200005B, 0x0200005C
NEG = 0x01000000                             # the source modifier "minus"
VPOS_DCL, VPOS_XY = 0x90031000, 0x90041000   # the pixel's place on the screen: dcl vPos.xy, and vPos.xyxx as a source (both as the game's own shaders write them)
# The whole width of the grid in texels of a map of 1024 (the game's own size), by the width setting 1..3; the nearest
# cascade gets it, the middle one a third and the far one a tenth, since their maps cover that much more ground. It does
# not follow the map's real size: where a step comes out under a texel the card's own filtering between texels makes the
# edge (a texel wide, as the game's), and the far shadows keep their detail.
WIDTHS = {1: 6.0, 2: 12.0, 3: 24.0}
SHARE = (1.0, 1.0 / 3.0, 0.1)
DEPTH_STEP = 0.004     # the most the depth may change from one tap to the next (of the map's whole depth)
TINY = 1e-30           # keeps a division by a zero area finite
SAMPLER = [0xA0E40804, 0xA0E40805, 0xA0E40806]
TEMPS = 13             # temp registers the patch takes above the shader's own


def f32(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def as_f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


def patch(code, grid, width=0):
    """width 0: the grid one texel apart, every tap at the pixel's own depth. 1..3: a grid of a fixed width on the ground,
    turned and shifted by a number that differs from pixel to pixel (the holes between its taps then show as fine grain and
    not as steps), every tap at the depth the pixel's own surface has there (or a lit slope would shadow itself)."""
    ins, end = instructions(code)
    if code[0] != 0xFFFF0300:
        raise ValueError("not ps_3_0")
    max_temp, first_def, first_dcl, depth = -1, None, None, 0
    ifs, elses, endifs, used_c = [], [], 0, set()
    v_mask = {}
    for k, (i, op, tok, ops) in enumerate(ins):
        if op in (0x51, 0x30, 0x2F):
            if first_def is None:
                first_def = i
            used_c.add(ops[0] & 0x7FF)
            continue
        if op == 0x1F:
            if first_dcl is None:
                first_dcl = i
            if reg_type(ops[1]) == 17:
                raise ValueError("the shader reads the pixel's place already")
            if reg_type(ops[1]) == 1:
                v_mask[ops[1] & 0x7FF] = ((ops[1] >> 16) & 0xF, ops[0] & 0xF, (ops[0] >> 16) & 0xF)
            continue
        for t in ops:
            if reg_type(t) == 0:
                max_temp = max(max_temp, t & 0x7FF)
            if reg_type(t) == 2:
                used_c.add(t & 0x7FF)
        if op == 0x29:
            ifs.append((k, depth))
            depth += 1
        elif op == 0x2A:
            elses.append((k, depth))
        elif op == 0x2B:
            depth -= 1
            endifs += 1
    if [d for _, d in ifs] != [0, 1, 2] or [d for _, d in elses] != [1, 2, 3] or endifs != 3:
        raise ValueError("the three cascades are not three nested branches")
    if used_c & {27, 28, 29, 30, 31} or first_def is None or first_dcl is None or first_dcl < first_def:
        raise ValueError("c27..c31 are in use")
    if max_temp + TEMPS > 31:
        raise ValueError("no free temp registers")
    if any(v not in v_mask or v_mask[v][1:] != (5, v) for v in (1, 2, 3)):
        raise ValueError("v1..v3 are not texture coordinates 1..3")
    full = [v_mask[v][0] == 0xF for v in (1, 2, 3)]
    if all(full):
        depth_from = None
    elif not any(full) and all(v_mask[v][0] == 0xB for v in (1, 2, 3)) and all(v_mask.get(v) == (0x3, 5, v) for v in (4, 5, 6)):
        depth_from = (4, 5, 6)
    else:
        raise ValueError("an unknown layout of the shadow coordinates")
    dests = []
    for k, _ in elses:
        _, op, tok, ops = ins[k - 1]
        d = ops[0]
        if reg_type(d) != 0 or bin((d >> 16) & 0xF).count("1") != 1 or op in (0x29, 0x2A, 0x2B, 0x41):
            raise ValueError("a cascade's result is not one component of a temp register")
        dests.append(d)
    A, B, C, T, R, ROT, J, UU, VV, ROW, DX, DY, H = (max_temp + n for n in range(1, TEMPS + 1))
    half = grid // 2
    offs = [(31, half - 1 - n) for n in range(half)] + [(30, n) for n in range(half)]   # -2.5.. then 0.5..: (register, component)
    block = [] if width else [RCP, dst(A, 1), cst(0, 0x00)]
    if width:
        # a number that differs from pixel to pixel (interleaved gradient noise of the screen place); an angle and a shift from it
        block += [MUL, dst(J, 3), VPOS_XY, cst(28, 0xE4)]
        block += [ADD, dst(J, 1), src(J, rep(0)), src(J, rep(1))]
        block += [FRC, dst(J, 1), src(J, rep(0))]
        block += [MUL, dst(J, 1), src(J, rep(0)), cst(28, rep(2))]
        block += [FRC, dst(J, 1), src(J, rep(0))]
        block += [MAD, dst(J, 8), src(J, rep(0)), cst(28, rep(3)), cst(27, rep(0))]   # the angle, -pi..pi
        block += [SINCOS, dst(ROT, 3), src(J, rep(3))]                                 # cos, sin
        block += [MOV, dst(ROT, 4), src(ROT, rep(1)) | NEG]                            # -sin
        block += [MOV, dst(ROT, 8), src(ROT, rep(0))]                                  # cos
        block += [MUL, dst(J, 6), src(J, rep(0)), cst(27, 0xE4)]                       # y = n * 17, z = n * 41
        block += [FRC, dst(J, 6), src(J, 0xE4)]
        block += [ADD, dst(J, 6), src(J, 0xE4), cst(31, rep(0))]                       # the shift, -0.5..0.5 of a step
    for k in range(3):
        v = k + 1
        block += [RCP, dst(A, 2), inp(v, rep(3))]
        if depth_from is None:
            block += [MUL, dst(C, 7), src(A, rep(1)), inp(v, 0xE4)]
        else:
            block += [MUL, dst(C, 3), src(A, rep(1)), inp(v, 0xE4)]
            block += [RCP, dst(A, 8), inp(depth_from[k], rep(1))]
            block += [MUL, dst(C, 4), src(A, rep(3)), inp(depth_from[k], rep(0))]
        if not width:
            block += [MOV, dst(B, 4), src(C, rep(2))]
        block += [MOV, dst(B, 8), cst(31, rep(3))]
        first = True
        if width:
            block += [MUL, dst(UU, 3), src(ROT, 0xE4), cst(29, rep(k))]           # the grid's two directions, a step long
            block += [MUL, dst(VV, 3), src(ROT, 0xEE), cst(29, rep(k))]
            # the slope of the pixel's own surface in the map: how its depth changes along the map's two axes, from how
            # the place in the map and the depth change from this pixel to its neighbours on the screen
            block += [DSX, dst(DX, 7), src(C, 0xE4)]
            block += [DSY, dst(DY, 7), src(C, 0xE4)]
            block += [MUL, dst(H, 3), src(DX, 0xE1), src(DY, rep(2))]
            block += [MAD, dst(H, 3), src(DY, 0xE1), src(DX, rep(2)), src(H, 0xE4) | NEG]
            block += [MUL, dst(H, 4), src(DX, rep(0)), src(DY, rep(1))]
            block += [MAD, dst(H, 4), src(DX, rep(1)) | NEG, src(DY, rep(0)), src(H, rep(2))]   # the area
            block += [MUL, dst(H, 8), src(H, rep(2)), src(H, rep(2))]
            block += [ADD, dst(H, 8), src(H, rep(3)), cst(29, rep(3))]
            block += [RCP, dst(H, 8), src(H, rep(3))]
            block += [MUL, dst(H, 8), src(H, rep(3)), src(H, rep(2))]                           # 1 / area, finite at zero
            block += [MUL, dst(H, 3), src(H, 0xE4), src(H, rep(3))]                             # (slope along x, minus slope along y)
            for reg in (UU, VV):                                                                # the depth a step along each direction adds
                block += [MUL, dst(reg, 4), src(H, rep(0)), src(reg, rep(0))]
                block += [MAD, dst(reg, 4), src(H, rep(1)) | NEG, src(reg, rep(1)), src(reg, rep(2))]
                block += [MAX, dst(reg, 4), src(reg, rep(2)), cst(27, rep(3)) | NEG]
                block += [MIN, dst(reg, 4), src(reg, rep(2)), cst(27, rep(3))]
            block += [MAD, dst(C, 7), src(UU, 0xE4), src(J, rep(1)), src(C, 0xE4)]              # the shift, along the surface
            block += [MAD, dst(C, 7), src(VV, 0xE4), src(J, rep(2)), src(C, 0xE4)]
        for creg_y, comp_y in offs:
            if width:
                block += [MAD, dst(ROW, 7), src(VV, 0xE4), cst(creg_y, rep(comp_y)), src(C, 0xE4)]
            else:
                block += [MAD, dst(B, 2), cst(creg_y, rep(comp_y)), src(A, rep(0)), src(C, rep(1))]
            for creg_x, comp_x in offs:
                if width:
                    block += [MAD, dst(B, 7), src(UU, 0xE4), cst(creg_x, rep(comp_x)), src(ROW, 0xE4)]
                else:
                    block += [MAD, dst(B, 1), cst(creg_x, rep(comp_x)), src(A, rep(0)), src(C, rep(0))]
                block += [TEXLDP, dst(T, 0xF), src(B, 0xE4), SAMPLER[k]]
                block += [MOV, dst(A, 4), src(T, rep(0))] if first else [ADD, dst(A, 4), src(A, rep(2)), src(T, rep(0))]
                first = False
        block += [MUL, dst(R, 1 << k), src(A, rep(2)), cst(30, rep(3))]
    out = list(code[:first_def])
    out += [DEF, 0xA00F001E, f32(0.5), f32(1.5), f32(2.5), f32(1.0 / (grid * grid))]
    out += [DEF, 0xA00F001F, f32(-0.5), f32(-1.5), f32(-2.5), f32(1.0)]
    first_if = ins[ifs[0][0]][0]
    if width:
        step = WIDTHS[width] / grid / 1024.0
        out += [DEF, 0xA00F001D] + [f32(step * share) for share in SHARE] + [f32(TINY)]
        out += [DEF, 0xA00F001C, f32(0.06711056), f32(0.00583715), f32(52.9829189), f32(6.2831853)]
        out += [DEF, 0xA00F001B, f32(-3.1415927), f32(17.0), f32(41.0), f32(DEPTH_STEP)]
        out += code[first_def:first_dcl] + [DCL, 0x80000000, VPOS_DCL] + code[first_dcl:first_if] + block
    else:
        out += code[first_def:first_if] + block
    at = first_if
    for n, (k, _) in enumerate(elses):
        i = ins[k][0]
        out += code[at:i] + [MOV, dests[n], src(R, rep(n))]
        at = i
    out += code[at:end + 1]
    return out


SLOTS = {0x25: 8, 0x24: 3, 0x20: 3, 0x21: 2, 0x12: 2, 0x5A: 2, 0x28: 3, 0x29: 3, 0x5D: 3, 0x5F: 2, 0x22: 3}


def slots(code):
    """Instruction slots as Direct3D 9 counts them (sincos is 8, nrm 3, ifc 3 and so on; a def or dcl none)."""
    return sum(SLOTS.get(op, 1) for _, op, _, _ in instructions(code)[0] if op not in (0x51, 0x30, 0x2F, 0x1F))


# ---- a small interpreter of ps_3_0, enough for these shaders ----
class Pixel:
    def __init__(self, v, c, maps, pos):
        self.r = [[0.0] * 4 for _ in range(32)]
        self.v, self.c, self.maps = v, c, maps
        self.pos = [pos[0], pos[1], 0.0, 0.0]
        self.taps, self.out, self.count = [], None, 0
        self.path = []   # what each comparison that was really made answered
        self.skip = []   # the branches we are inside: True while the current one is not taken

    def read(self, t):
        kind, n = reg_type(t), t & 0x7FF
        val = self.pos if kind == 17 else {0: self.r, 1: self.v, 2: self.c}[kind][n]
        s = (t >> 16) & 0xFF
        out = [val[(s >> (2 * i)) & 3] for i in range(4)]
        mod = (t >> 24) & 0xF
        if mod == 1:
            out = [-x for x in out]
        elif mod:
            raise ValueError("a source modifier this interpreter does not know: %d" % mod)
        return out

    def write(self, t, val):
        mask, n = (t >> 16) & 0xF, t & 0x7FF
        if (t >> 20) & 1:
            val = [min(1.0, max(0.0, x)) for x in val]
        kind = reg_type(t)
        if kind == 8:
            self.out = list(val)
            return
        if kind != 0:
            raise ValueError("a write to a register that is not a temp")
        for i in range(4):
            if mask & (1 << i):
                self.r[n][i] = val[i]

    def step(self, op, tok, ops):
        rd = self.read
        if op == 0x01:
            self.write(ops[0], rd(ops[1]))
        elif op == 0x02:
            a, b = rd(ops[1]), rd(ops[2])
            self.write(ops[0], [x + y for x, y in zip(a, b)])
        elif op == 0x04:
            a, b, c = rd(ops[1]), rd(ops[2]), rd(ops[3])
            self.write(ops[0], [x * y + z for x, y, z in zip(a, b, c)])
        elif op == 0x05:
            a, b = rd(ops[1]), rd(ops[2])
            self.write(ops[0], [x * y for x, y in zip(a, b)])
        elif op == 0x06:
            a = rd(ops[1])
            self.write(ops[0], [1.0 / x for x in a])
        elif op == 0x0A:
            a, b = rd(ops[1]), rd(ops[2])
            self.write(ops[0], [min(x, y) for x, y in zip(a, b)])
        elif op == 0x0B:
            a, b = rd(ops[1]), rd(ops[2])
            self.write(ops[0], [max(x, y) for x, y in zip(a, b)])
        elif op == 0x13:
            a = rd(ops[1])
            self.write(ops[0], [x - math.floor(x) for x in a])
        elif op == 0x25:
            a = rd(ops[1])[0]
            self.write(ops[0], [math.cos(a), math.sin(a), 0.0, 0.0])
        elif op == 0x08:
            a, b = rd(ops[1]), rd(ops[2])
            self.write(ops[0], [sum(x * y for x, y in zip(a[:3], b[:3]))] * 4)
        elif op == 0x24:
            a = rd(ops[1])
            n = sum(x * x for x in a[:3]) ** 0.5
            self.write(ops[0], [x / n for x in a])
        elif op == 0x58:
            a, b, c = rd(ops[1]), rd(ops[2]), rd(ops[3])
            self.write(ops[0], [y if x >= 0 else z for x, y, z in zip(a, b, c)])
        elif op == 0x41:
            pass
        elif op == 0x42:
            x, y, z, w = rd(ops[1])
            if (tok >> 16) & 1:
                x, y, z = x / w, y / w, z / w
            s = ops[2] & 0x7FF
            self.taps.append((s, x, y, z))
            self.write(ops[0], [self.maps[s](x, y, z)] * 4)
        else:
            raise ValueError("an instruction this interpreter does not know: %X" % op)


class Run:
    """Runs the shader for a pixel and for its neighbours to the right and below, as the card does, so that dsx and dsy
    (the change of a value from a pixel to the next) have something to answer. `v` is the list of the input registers, or
    a function of the place on the screen that gives it. The results are those of the pixel itself; `quad` keeps all three."""

    def __init__(self, code, v, c, maps, pos=(0.5, 0.5)):
        consts = dict(c)
        ins, _ = instructions(code)
        for _, op, tok, ops in ins:
            if op == 0x51:
                consts[ops[0] & 0x7FF] = [struct.unpack("<f", struct.pack("<I", w))[0] for w in ops[1:5]]
        places = [pos, (pos[0] + 1.0, pos[1]), (pos[0], pos[1] + 1.0)]
        self.quad = [Pixel(v(q) if callable(v) else v, consts, maps, q) for q in places]
        for _, op, tok, ops in ins:
            if op in (0x51, 0x1F):
                continue
            if op in (0x5B, 0x5C):
                if any(any(px.skip) for px in self.quad):
                    raise ValueError("dsx or dsy inside a branch")
                a, b = self.quad[0].read(ops[1]), self.quad[1 if op == 0x5B else 2].read(ops[1])
                for px in self.quad:
                    px.count += 1
                    px.write(ops[0], [y - x for x, y in zip(a, b)])
                continue
            for px in self.quad:
                px.count += 1
                if op == 0x29:
                    x, y = px.read(ops[0])[0], px.read(ops[1])[0]
                    how = (tok >> 16) & 7
                    yes = {1: x > y, 2: x == y, 3: x >= y, 4: x < y, 5: x != y, 6: x <= y}[how]
                    if not any(px.skip):
                        px.path.append(yes)
                    px.skip.append(any(px.skip) or not yes)
                elif op == 0x2A:
                    above = any(px.skip[:-1])
                    px.skip[-1] = above or not px.skip[-1]
                elif op == 0x2B:
                    px.skip.pop()
                elif not any(px.skip):
                    px.step(op, tok, ops)
        me = self.quad[0]
        self.taps, self.out, self.count, self.path = me.taps, me.out, me.count, me.path


def fnv(words):
    h = 0x811C9DC5
    for w in words:
        for b in range(4):
            h = ((h ^ ((w >> (8 * b)) & 0xFF)) * 0x01000193) & 0xFFFFFFFF
    return h


def frac(x):
    return x - math.floor(x)


def plain_trials(va, code, new, grid, rng, say):
    """The grid one texel apart: 240 made-up pixels."""
    size = 1024.0
    seen = set()
    worst = 0.0
    for trial in range(240):
        planes = dict((s, [rng.uniform(-0.2, 0.2) for _ in range(3)] + [rng.uniform(-0.6, -0.4)]) for s in (4, 5, 6))
        maps = dict((s, (lambda x, y, z, p=p: p[0] * x + p[1] * y + p[2] * z + p[3])) for s, p in planes.items())
        v = [[rng.uniform(0.1, 1.0) for _ in range(4)] for _ in range(10)]
        for k in (1, 2, 3):
            v[k][3] = rng.uniform(0.5, 2.0)
        far = sorted(rng.uniform(1.0, 9.0) for _ in range(3))
        c = {0: [size, 0, 0, 0], 1: [rng.uniform(0.0, 0.05), 0, 0, 0], 2: far + [0.0],
             3: [rng.uniform(-1, 1) for _ in range(3)] + [rng.uniform(0.05, 0.3)], 4: [rng.uniform(-1, 1) for _ in range(3)] + [rng.uniform(0.1, 0.6)]}
        # the pixel's distance, by which the shader picks the cascade (whichever component it reads)
        v[0] = [rng.choice([rng.uniform(0.0, far[0]), rng.uniform(far[0], far[1]), rng.uniform(far[1], far[2]), far[2] + 1.0])] * 4
        a, b = Run(code, v, c, maps), Run(new, v, c, maps)
        seen.add(tuple(a.path))
        if a.path != b.path:
            return say("the patched shader takes another branch")
        worst = max(worst, max(abs(x - y) for x, y in zip(a.out, b.out)))
        for s in (4, 5, 6):
            own = [t for t in a.taps if t[0] == s]
            got = [t for t in b.taps if t[0] == s]
            if got[:len(own)] != own or len(got) != len(own) + grid * grid:
                return say("sampler %d has %d taps beside the game's %d" % (s, len(got) - len(own), len(own)))
            cx, cy = sum(t[1] for t in own) / len(own), sum(t[2] for t in own) / len(own)
            want = sorted((cx + (i - (grid - 1) / 2.0) / size, cy + (j - (grid - 1) / 2.0) / size) for i in range(grid) for j in range(grid))
            have = sorted((t[1], t[2]) for t in got[len(own):])
            off = max(max(abs(p[0] - q[0]), abs(p[1] - q[1])) for p, q in zip(want, have))
            deep = max(abs(t[3] - own[0][3]) for t in got[len(own):])
            if off > 1e-9 or deep > 1e-9:
                return say("sampler %d taps are off the grid by %g, the depth by %g" % (s, off, deep))
    if worst > 1e-6:   # 1/36 is kept as a 32-bit number: a rounding of 1e-7, against planes that differ by 0.1 and more
        say("the picture differs from the game's by %g with plane maps" % worst)
    if seen != {(True,), (False, True), (False, False, True), (False, False, False)}:
        say("not every cascade was tried (%r)" % sorted(seen))


# What the wide grid must span, written out apart from the patch's own numbers: texels of a map of 1024 from the first tap
# of a row to one step past the last, by the width setting, for the near, the middle and the far cascade.
SPAN = {1: (6.0, 2.0, 0.6), 2: (12.0, 4.0, 1.2), 3: (24.0, 8.0, 2.4)}


def wide_trials(va, code, new, grid, width, rng, say):
    """The wide grid, on pixels whose inputs change across the screen as a flat surface's do. Returns what was met."""
    met = {"angles": set(), "clamped": 0, "flat": 0, "paths": set()}
    limit = as_f32(DEPTH_STEP)
    for trial in range(84):
        kind = "flat" if trial % 12 == 10 else "steep" if trial % 12 in (4, 9) else "plain"
        size = rng.choice([1024.0, 2048.0, 4096.0, 8192.0])
        pos = (rng.randrange(0, 7680) + 0.5, rng.randrange(0, 4320) + 0.5)
        planes = dict((s, [rng.uniform(-0.2, 0.2) for _ in range(3)] + [rng.uniform(-0.6, -0.4)]) for s in (4, 5, 6))
        maps = dict((s, (lambda x, y, z, p=p: p[0] * x + p[1] * y + p[2] * z + p[3])) for s, p in planes.items())
        base = [[rng.uniform(0.1, 1.0) for _ in range(4)] for _ in range(10)]
        for k in (1, 2, 3):
            base[k][3] = rng.uniform(0.5, 2.0)
        # how the inputs change from a pixel to the next, to the right and down: nothing at all (a surface the card cannot
        # tell the slope of), a little, or the depth a thousand times faster than the place (a surface almost along the light)
        grow = 0.0 if kind == "flat" else 1.0
        dx = [[grow * rng.choice((-1, 1)) * 10 ** rng.uniform(-5.5, -3.5) for _ in range(4)] for _ in range(10)]
        dy = [[grow * rng.choice((-1, 1)) * 10 ** rng.uniform(-5.5, -3.5) for _ in range(4)] for _ in range(10)]
        if kind == "steep":
            for k in (1, 2, 3, 4, 5, 6):
                for d in (dx, dy):
                    d[k][2] *= 3000.0
                    d[k][0] *= 3000.0 if k >= 4 else 1.0
        far = sorted(rng.uniform(1.0, 9.0) for _ in range(3))
        dist = rng.choice([rng.uniform(0.0, far[0]), rng.uniform(far[0], far[1]), rng.uniform(far[1], far[2]), far[2] + 1.0])
        c = {0: [size, 0, 0, 0], 1: [rng.uniform(0.0, 0.05), 0, 0, 0], 2: far + [0.0],
             3: [rng.uniform(-1, 1) for _ in range(3)] + [rng.uniform(0.05, 0.3)], 4: [rng.uniform(-1, 1) for _ in range(3)] + [rng.uniform(0.1, 0.6)]}

        def v(q, base=base, dx=dx, dy=dy, pos=pos, dist=dist):
            out = [[b + gx * (q[0] - pos[0]) + gy * (q[1] - pos[1]) for b, gx, gy in zip(*rows)] for rows in zip(base, dx, dy)]
            out[0] = [dist] * 4
            for k in (1, 2, 3):
                out[k + 3][1] = out[k][3]   # the depth that comes apart is divided by the same w: the surface stays flat in the map
            return out

        a, b = Run(code, v, c, maps, pos), Run(new, v, c, maps, pos)
        met["paths"].add(tuple(a.path))
        if a.path != b.path:
            return say("width %d: the patched shader takes another branch" % width)
        # the number the pixel's place gives, as the description says (the constants are 32-bit numbers)
        n = frac(as_f32(52.9829189) * frac(pos[0] * as_f32(0.06711056) + pos[1] * as_f32(0.00583715)))
        angle = n * as_f32(6.2831853) + as_f32(-3.1415927)
        shift = (frac(n * 17.0) - 0.5, frac(n * 41.0) - 0.5)
        met["angles"].add(round(angle, 3))
        means = {}
        for s in (4, 5, 6):
            k = s - 4
            got = [t for t in b.taps if t[0] == s]
            own = [[t for t in px.taps if t[0] == s] for px in a.quad]
            if got[:len(own[0])] != own[0] or len(got) != len(own[0]) + grid * grid:
                return say("width %d: sampler %d has %d taps beside the game's %d" % (width, s, len(got) - len(own[0]), len(own[0])))
            got = got[len(own[0]):]
            if not all(math.isfinite(x) for t in got for x in t[1:]):
                return say("width %d: sampler %d is read at a place that is not a number" % (width, s))
            # the surface, from the game's own taps in the pixel and in its two neighbours
            mid = [(sum(t[1] for t in o) / len(o), sum(t[2] for t in o) / len(o), o[0][3]) for o in own]
            d1, d2 = [q - p for p, q in zip(mid[0], mid[1])], [q - p for p, q in zip(mid[0], mid[2])]
            area = d1[0] * d2[1] - d1[1] * d2[0]
            inv = area / (area * area + as_f32(TINY))
            slope = ((d2[1] * d1[2] - d1[1] * d2[2]) * inv, (d1[0] * d2[2] - d2[0] * d1[2]) * inv)
            step = SPAN[width][k] / 1024.0 / grid   # whatever the map's size
            uu = [step * math.cos(angle), step * math.sin(angle)]
            vv = [-uu[1], uu[0]]
            for d in (uu, vv):
                raw = slope[0] * d[0] + slope[1] * d[1]
                met["clamped"] += 1 if abs(raw) > limit else 0
                d.append(max(-limit, min(limit, raw)))
            if kind == "flat":
                met["flat"] += 1
                if uu[2] != 0.0 or vv[2] != 0.0:
                    return say("width %d: the test's own surface is not flat" % width)
            worst = 0.0
            for j in range(grid):
                for i in range(grid):
                    fi, fj = shift[0] + i - (grid - 1) / 2.0, shift[1] + j - (grid - 1) / 2.0
                    want = [mid[0][e] + fi * uu[e] + fj * vv[e] for e in range(3)]
                    t = got[j * grid + i]
                    worst = max(worst, max(abs(t[1 + e] - want[e]) / (1e-9 + 1e-6 * step if e < 2 else 1e-9 + 1e-5 * abs(want[e] - mid[0][2])) for e in range(3)))
            if worst > 1.0:
                return say("width %d (%s): sampler %d taps are off the turned grid on the surface, %g times the allowance" % (width, kind, s, worst))
            means[s] = sum(maps[s](*t[1:]) for t in got) / len(got)
        # the picture: the game's shader, with each map answering the average the new taps met, must give the same
        ref = Run(code, v, c, dict((s, (lambda x, y, z, m=m: m)) for s, m in means.items()), pos)
        diff = max(abs(x - y) for x, y in zip(ref.out, b.out))
        if diff > 1e-6:
            return say("width %d: the average of the new taps does not reach the picture (off by %g)" % (width, diff))
    return met


def check_shader(job):
    """One shader (all its grids and widths): the lines to print and the table rows."""
    va, code, seed = job
    rng = random.Random(seed)
    bad, rows, most = [], [], 0
    for grid in (4, 6):
        for width in (0, 1, 2, 3):
            new = patch(code, grid, width)
            rows.append((grid, width, len(new), fnv(new)))
            most = max(most, slots(new))

            def say(text, grid=grid):
                bad.append("FAILED: %X grid %d: %s" % (va, grid, text))

            if width == 0:
                if slots(new) > 512:
                    say("%d instruction slots, more than every ps_3_0 device takes" % slots(new))
                plain_trials(va, code, new, grid, rng, say)
                continue
            met = wide_trials(va, code, new, grid, width, rng, say)
            if met is None:
                continue
            if met["paths"] != {(True,), (False, True), (False, False, True), (False, False, False)}:
                say("width %d: not every cascade was tried (%r)" % (width, sorted(met["paths"])))
            if len(met["angles"]) < 60 or min(met["clamped"], met["flat"]) < 6:
                say("width %d: the trials did not meet every case (%d angles, %d limited depth steps, %d flat)"
                    % (width, len(met["angles"]), met["clamped"], met["flat"]))
    return va, bad, rows, most


def main(argv):
    if len(argv) < 2:
        raise SystemExit(__doc__)
    d, secs = load(argv[1])
    codes = dict((va, tuple(words_at(d, secs, va))) for va in RECEIVERS)
    first = {}   # many of the 24 are the same bytecode at another address: each different one is run once
    for va in RECEIVERS:
        first.setdefault(codes[va], va)
    jobs = [(va, list(code), 2026 + n) for n, (code, va) in enumerate(first.items())]
    if "--one-process" in argv:
        done = [check_shader(j) for j in jobs]
    else:
        import multiprocessing
        with multiprocessing.Pool(min(len(jobs), max(1, (multiprocessing.cpu_count() or 2) - 2))) as pool:
            done = pool.map(check_shader, jobs)
    bad, by_va, most = 0, {}, 0
    for va, lines, rows, top in done:
        by_va[va] = rows
        most = max(most, top)
        bad += len(lines)
        for line in lines:
            print(line)
    if "--table" in argv:
        for va in RECEIVERS:
            for grid, width, n, h in by_va[first[codes[va]]]:
                print("    {0x%08Xu, %d, %d, %du, 0x%08Xu}," % (va, grid, width, n, h))
    print("softshadow_check: %d shaders (%d different), %d instruction slots at most, %d checks failed" % (len(RECEIVERS), len(jobs), most, bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
