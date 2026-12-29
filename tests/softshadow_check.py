#!/usr/bin/env python3
"""An independent check of SoftShadows (src/softshadow.h) on the game's own shaders.

The option replaces the filter of the sun shadow in the 24 receiver shaders of DP.exe by a grid of N x N taps one texel
apart (N = 4 or 6). This script builds the patched bytecode a second time, from the description alone, and then RUNS both
the game's shader and the patched one in a small interpreter of ps_3_0 on made-up pixels:

  1. With shadow maps that answer a plane (a value linear in the place and the depth asked) a symmetric filter of any
     width answers the value at its centre. So the patched shader must give the picture of the game's own, in every
     cascade and behind the last one. That proves the places and depths the new taps are taken at, and that each result
     reaches the right branch, without trusting the formulas this script and the patch share.
  2. The new taps themselves: N x N of them a cascade, on a grid one texel apart around the centre of the game's own taps,
     at the depth of the game's own taps.
  3. The shader stays within the 512 instructions every ps_3_0 device takes.

It prints one line a shader and grid, `{address, grid, words, FNV-1a}`: the table tests/test_softshadow.cpp holds, which
the C++ patch must reproduce bit for bit.

    python3 tests/softshadow_check.py DP.exe            (the game's executable is not part of this repository)
"""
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
SAMPLER = [0xA0E40804, 0xA0E40805, 0xA0E40806]


def f32(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


def patch(code, grid):
    ins, end = instructions(code)
    if code[0] != 0xFFFF0300:
        raise ValueError("not ps_3_0")
    max_temp, first_def, depth = -1, None, 0
    ifs, elses, endifs, used_c = [], [], 0, set()
    v_mask = {}
    for k, (i, op, tok, ops) in enumerate(ins):
        if op in (0x51, 0x30, 0x2F):
            if first_def is None:
                first_def = i
            used_c.add(ops[0] & 0x7FF)
            continue
        if op == 0x1F:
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
    if 30 in used_c or 31 in used_c or first_def is None:
        raise ValueError("c30 or c31 is in use")
    if max_temp + 5 > 31:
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
    A, B, C, T, R = (max_temp + n for n in (1, 2, 3, 4, 5))
    half = grid // 2
    offs = [(31, half - 1 - n) for n in range(half)] + [(30, n) for n in range(half)]   # -2.5.. then 0.5..: (register, component)
    block = [RCP, dst(A, 1), cst(0, 0x00)]
    for k in range(3):
        v = k + 1
        block += [RCP, dst(A, 2), inp(v, rep(3))]
        if depth_from is None:
            block += [MUL, dst(C, 7), src(A, rep(1)), inp(v, 0xE4)]
        else:
            block += [MUL, dst(C, 3), src(A, rep(1)), inp(v, 0xE4)]
            block += [RCP, dst(A, 8), inp(depth_from[k], rep(1))]
            block += [MUL, dst(C, 4), src(A, rep(3)), inp(depth_from[k], rep(0))]
        block += [MOV, dst(B, 4), src(C, rep(2))]
        block += [MOV, dst(B, 8), cst(31, rep(3))]
        first = True
        for creg_y, comp_y in offs:
            block += [MAD, dst(B, 2), cst(creg_y, rep(comp_y)), src(A, rep(0)), src(C, rep(1))]
            for creg_x, comp_x in offs:
                block += [MAD, dst(B, 1), cst(creg_x, rep(comp_x)), src(A, rep(0)), src(C, rep(0))]
                block += [TEXLDP, dst(T, 0xF), src(B, 0xE4), SAMPLER[k]]
                block += [MOV, dst(A, 4), src(T, rep(0))] if first else [ADD, dst(A, 4), src(A, rep(2)), src(T, rep(0))]
                first = False
        block += [MUL, dst(R, 1 << k), src(A, rep(2)), cst(30, rep(3))]
    out = list(code[:first_def])
    out += [DEF, 0xA00F001E, f32(0.5), f32(1.5), f32(2.5), f32(1.0 / (grid * grid))]
    out += [DEF, 0xA00F001F, f32(-0.5), f32(-1.5), f32(-2.5), f32(1.0)]
    first_if = ins[ifs[0][0]][0]
    out += code[first_def:first_if] + block
    at = first_if
    for n, (k, _) in enumerate(elses):
        i = ins[k][0]
        out += code[at:i] + [MOV, dests[n], src(R, rep(n))]
        at = i
    out += code[at:end + 1]
    return out


# ---- a small interpreter of ps_3_0, enough for these shaders ----
class Run:
    def __init__(self, code, v, c, maps):
        self.r = [[0.0] * 4 for _ in range(32)]
        self.v, self.c = v, dict(c)
        self.maps, self.taps, self.out, self.count = maps, [], None, 0
        self.path = []   # what each comparison that was really made answered
        ins, _ = instructions(code)
        skip = []   # the branches we are inside: True while the current one is not taken
        for _, op, tok, ops in ins:
            if op == 0x51:
                self.c[ops[0] & 0x7FF] = [struct.unpack("<f", struct.pack("<I", w))[0] for w in ops[1:5]]
                continue
            if op == 0x1F:
                continue
            self.count += 1
            if op == 0x29:
                a, b = self.read(ops[0])[0], self.read(ops[1])[0]
                how = (tok >> 16) & 7
                yes = {1: a > b, 2: a == b, 3: a >= b, 4: a < b, 5: a != b, 6: a <= b}[how]
                if not any(skip):
                    self.path.append(yes)
                skip.append(any(skip) or not yes)
                continue
            if op == 0x2A:
                above = any(skip[:-1])
                skip[-1] = above or not skip[-1]
                continue
            if op == 0x2B:
                skip.pop()
                continue
            if any(skip):
                continue
            self.step(op, tok, ops)

    def read(self, t):
        kind, n = reg_type(t), t & 0x7FF
        val = {0: self.r, 1: self.v, 2: self.c}[kind][n]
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


def fnv(words):
    h = 0x811C9DC5
    for w in words:
        for b in range(4):
            h = ((h ^ ((w >> (8 * b)) & 0xFF)) * 0x01000193) & 0xFFFFFFFF
    return h


def main(argv):
    if len(argv) < 2:
        raise SystemExit(__doc__)
    d, secs = load(argv[1])
    rng = random.Random(2026)
    bad = 0
    rows = []
    size = 1024.0
    for va in RECEIVERS:
        code = words_at(d, secs, va)
        for grid in (4, 6):
            new = patch(code, grid)
            rows.append((va, grid, len(new), fnv(new)))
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
                    bad += 1
                    print("FAILED: %X grid %d: the patched shader takes another branch" % (va, grid))
                    break
                worst = max(worst, max(abs(x - y) for x, y in zip(a.out, b.out)))
                if b.count > 512:
                    bad += 1
                    print("FAILED: %X grid %d runs %d instructions" % (va, grid, b.count))
                    break
                for s in (4, 5, 6):
                    own = [t for t in a.taps if t[0] == s]
                    got = [t for t in b.taps if t[0] == s]
                    if got[:len(own)] != own or len(got) != len(own) + grid * grid:
                        bad += 1
                        print("FAILED: %X grid %d: sampler %d has %d taps beside the game's %d" % (va, grid, s, len(got) - len(own), len(own)))
                        break
                    cx, cy = sum(t[1] for t in own) / len(own), sum(t[2] for t in own) / len(own)
                    want = sorted((cx + (i - (grid - 1) / 2.0) / size, cy + (j - (grid - 1) / 2.0) / size) for i in range(grid) for j in range(grid))
                    have = sorted((t[1], t[2]) for t in got[len(own):])
                    off = max(max(abs(p[0] - q[0]), abs(p[1] - q[1])) for p, q in zip(want, have))
                    deep = max(abs(t[3] - own[0][3]) for t in got[len(own):])
                    if off > 1e-9 or deep > 1e-9:
                        bad += 1
                        print("FAILED: %X grid %d: sampler %d taps are off the grid by %g, the depth by %g" % (va, grid, s, off, deep))
                        break
            if worst > 1e-6:   # 1/36 is kept as a 32-bit number: a rounding of 1e-7, against planes that differ by 0.1 and more
                bad += 1
                print("FAILED: %X grid %d: the picture differs from the game's by %g with plane maps" % (va, grid, worst))
            if seen != {(True,), (False, True), (False, False, True), (False, False, False)}:
                bad += 1
                print("FAILED: %X grid %d: not every cascade was tried (%r)" % (va, grid, sorted(seen)))
    if "--table" in argv:
        for va, grid, n, h in rows:
            print("    {0x%08Xu, %d, %du, 0x%08Xu}," % (va, grid, n, h))
    print("softshadow_check: %d shaders, %d checks failed" % (len(RECEIVERS), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
