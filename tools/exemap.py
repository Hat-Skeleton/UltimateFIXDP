# -*- coding: utf-8 -*-
"""A map of the game's executable: which functions exist, which class each belongs to, what they touch.

    python3 tools/exemap.py DP.exe --out OUTDIR [--sites src/sites.h]

It reads the owner's own DP.exe (1.01b, Steam) and writes names and facts only, never the game's code:

    functions.tsv   every function found: address, size, zone, name, how the name was got, class, hints
    classes.tsv     every class with run-time type information: bases, tables of virtual methods, functions tied
    data.tsv        named data: tables of virtual methods, singletons' pointers, the addresses the mod names
    symbols.txt     "name address f|l" lines (the form Ghidra's ImportSymbolsScript reads)
    summary.txt     the counts and the checks

Zones (the `kind` column): `game` is the game's own code, `library` the compiler's library and the import
stubs behind it, `unwind` the exception clean-up pieces at the end of the code.

How a function is found (the `found` column): called directly, a slot of a table of methods, a pointer kept in
data or loaded as a number, or nothing refers to it (code that sits between known functions and decodes).

How a name or a class is got (the `source` column):
    mod        the mod's own table (src/sites.h) names this address
    notes      named by reading what the mod's documents and sources say about this address (`notes?`: the
               role follows from them but is not stated outright)
    texts      named after the texts the function holds (file names, formats) and the mod's places inside it
    code       named by a reading of the function's own code (the listing `--read` writes), done by a language
               model and not checked in the game (`code?`: the reading fits, another one is possible); when the
               function was tied to a class before, the hint `class by:` keeps how
    slot       a slot of virtual methods whose meaning is known for a whole family of classes
    field      named only after the save file field it reads or writes
    label      the function holds a text of the form Class::Method
    vmethod    a slot of a class's table of virtual methods; the owner is the class nearest the root that has it
    deldtor    a class's deleting destructor (its slot tests the "free the memory" flag)
    dtor       the destructor a deleting destructor calls on its own object
    ctor       writes the class's table through the object pointer it was given (a constructor; for a class
               without a destructor found another way it may be the destructor)
    getter     makes a singleton on the first call and returns it
    object     called on a global whose class is known (a singleton), by at least half of its callers
    member     called by methods of one class on their own object or on a member of a known class, by at least
               half of its callers
    import     a one-jump stub of an imported function
    shared     one body that unrelated classes share (the linker folds equal functions)
    (empty)    no name; `used_by` tells the class when every caller belongs to one, `hints` the rest

The first six kinds of class come from the file's own tables. `object` and `member` are inferred from how the
function is called: they say "works on an object of this class or of its base", and they can be wrong. A name
of the form Class::fn_ADDRESS or Class::vfN says where the function belongs, not what it does.
A class named Single_ADDRESS is a singleton whose class has no name in the file; the address is its pointer.

Needs the `capstone` module. Nothing here runs the game's code.
"""
import argparse
import array
import collections
import os
import re
import struct
import sys

try:
    from capstone import Cs, CS_ARCH_X86, CS_MODE_32
except ImportError:
    sys.exit("exemap: the capstone module is needed (pip install capstone)")

HEX = re.compile(r"0x([0-9a-f]+)")
JTAB = re.compile(r"^dword ptr \[(?:\w+ \+ )?(\w+)\*4 \+ 0x([0-9a-f]+)\]$")
BTAB = re.compile(r"byte ptr \[\w+ \+ 0x([0-9a-f]+)\]$")
MEMSLOT = re.compile(r"^dword ptr \[0x([0-9a-f]+)\]$")
VTWRITE = re.compile(r"^dword ptr \[(\w+)\], 0x([0-9a-f]+)$")
REGS = ("eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp")


class Image:
    def __init__(self, path):
        self.d = d = open(path, "rb").read()
        pe = struct.unpack_from("<I", d, 0x3C)[0]
        if d[pe:pe + 4] != b"PE\0\0":
            sys.exit("exemap: not a PE file")
        nsec = struct.unpack_from("<H", d, pe + 6)[0]
        self.stamp = struct.unpack_from("<I", d, pe + 8)[0]
        opt = pe + 24
        if struct.unpack_from("<H", d, opt)[0] != 0x10B:
            sys.exit("exemap: a 32-bit executable is expected")
        self.entry = struct.unpack_from("<I", d, opt + 16)[0]
        self.base = struct.unpack_from("<I", d, opt + 28)[0]
        self.entry += self.base
        optsz = struct.unpack_from("<H", d, pe + 20)[0]
        self.secs = []
        for i in range(nsec):
            o = opt + optsz + 40 * i
            name = d[o:o + 8].rstrip(b"\0").decode("latin1")
            vs, va, rs, ro = struct.unpack_from("<IIII", d, o + 8)
            ch = struct.unpack_from("<I", d, o + 36)[0]
            self.secs.append((name, self.base + va, vs, ro, rs, ch))
        code = [s for s in self.secs if s[5] & 0x20]
        if len(code) != 1:
            sys.exit("exemap: one code section is expected")
        _, self.tlo, tvs, tro, trs, _ = code[0]
        self.text = d[tro:tro + min(tvs, trs)]
        self.thi = self.tlo + len(self.text)
        self.dlo = min(s[1] for s in self.secs if not s[5] & 0x20)
        self.dhi = max(s[1] + max(s[2], s[4]) for s in self.secs)
        self.impdir = struct.unpack_from("<II", d, opt + 96 + 8)

    def off(self, va):
        for _, lo, vs, ro, rs, _ in self.secs:
            if lo <= va < lo + rs:
                return ro + va - lo
        return None

    def sec(self, name):
        for s in self.secs:
            if s[0] == name:
                return s
        return None

    def u32(self, va):
        o = self.off(va)
        if o is None or o + 4 > len(self.d):
            return None
        return struct.unpack_from("<I", self.d, o)[0]

    def cstr(self, va, limit=160):
        o = self.off(va)
        if o is None:
            return None
        e = self.d.find(b"\0", o, o + limit)
        if e < 0 or e - o < 4 or (o > 0 and self.d[o - 1] != 0):
            return None                                     # a text counts only from its first byte: a number
        s = self.d[o:e]                                     # like 00800000h lands inside a long text by chance
        for c in s:
            if not (32 <= c < 127 or c in (9, 10, 13)):
                return None
        return s.decode("ascii")

    def in_text(self, v):
        return self.tlo <= v < self.thi

    def in_data(self, v):
        return self.dlo <= v < self.dhi

    def imports(self):
        """IAT slot address -> 'dll!name'."""
        out = {}
        o = self.off(self.base + self.impdir[0])
        while o is not None:
            ilt, _, _, nm, iat = struct.unpack_from("<IIIII", self.d, o)
            if not nm:
                break
            n = self.off(self.base + nm)
            dll = self.d[n:self.d.index(b"\0", n)].decode("latin1")
            dll = dll.rsplit(".", 1)[0]
            t = self.off(self.base + (ilt or iat))
            i = 0
            while True:
                v = struct.unpack_from("<I", self.d, t + 4 * i)[0]
                if not v:
                    break
                if v & 0x80000000:
                    fn = "#%d" % (v & 0xFFFF)
                else:
                    h = self.off(self.base + v) + 2
                    fn = self.d[h:self.d.index(b"\0", h)].decode("latin1")
                out[self.base + iat + 4 * i] = "%s!%s" % (dll, fn)
                i += 1
            o += 20
        return out


# ---- class names --------------------------------------------------------------------------------

PRIM = {"X": "void", "D": "char", "C": "signed char", "E": "unsigned char", "F": "short", "G": "unsigned short",
        "H": "int", "I": "unsigned", "J": "long", "K": "unsigned long", "M": "float", "N": "double",
        "_N": "bool", "_J": "__int64", "_K": "unsigned __int64", "_W": "wchar_t"}


class Demangle:
    """Enough of the Visual C++ scheme for the names of classes; anything else is kept as it is written."""

    def __init__(self, s):
        self.s, self.i, self.names = s, 0, []

    def fail(self):
        raise ValueError(self.s)

    def peek(self, n=1):
        return self.s[self.i:self.i + n]

    def name_part(self):
        if self.peek(2) == "?$":
            self.i += 2
            outer = self.names
            self.names = []
            base = self.fragment()
            args = []
            while self.peek() != "@":
                if self.i >= len(self.s):
                    self.fail()
                args.append(self.type())
            self.i += 1
            self.names = outer
            name = "%s<%s>" % (base, ",".join(args))
            self.names.append(name)
            return name
        if self.peek().isdigit():
            k = int(self.peek())
            self.i += 1
            if k >= len(self.names):
                self.fail()
            return self.names[k]
        if self.peek() == "?":
            self.fail()
        name = self.fragment()
        self.names.append(name)
        return name

    def fragment(self):
        e = self.s.find("@", self.i)
        if e < 0 or e == self.i:
            self.fail()
        name = self.s[self.i:e]
        self.i = e + 1
        return name

    def qualified(self):
        parts = [self.name_part()]
        while self.peek() != "@":
            if self.i >= len(self.s):
                self.fail()
            parts.append(self.name_part())
        self.i += 1
        return "::".join(reversed(parts))

    def type(self):
        c = self.peek()
        if c in ("V", "U", "T"):
            self.i += 1
            return self.qualified()
        if c == "W":
            self.i += 2
            return self.qualified()
        if c in ("P", "Q", "A"):
            mod = self.s[self.i + 1:self.i + 2]
            if mod not in ("A", "B"):
                self.fail()
            self.i += 2
            inner = self.type()
            return ("const " if mod == "B" else "") + inner + ("&" if c == "A" else "*")
        if c == "_":
            t = PRIM.get(self.peek(2))
            if not t:
                self.fail()
            self.i += 2
            return t
        if c == "$":
            if self.peek(2) == "$0":
                self.i += 2
                return self.number()
            self.fail()
        t = PRIM.get(c)
        if not t:
            self.fail()
        self.i += 1
        return t

    def number(self):
        neg = self.peek() == "?"
        if neg:
            self.i += 1
        c = self.peek()
        if c.isdigit():
            self.i += 1
            v = int(c) + 1
        else:
            v = 0
            while self.peek() != "@":
                c = self.peek()
                if not ("A" <= c <= "P"):
                    self.fail()
                v = v * 16 + ord(c) - 65
                self.i += 1
            self.i += 1
        return str(-v if neg else v)


def class_name(mangled):
    """'.?AVCNxContact@CPhysicsCore@@' -> 'CPhysicsCore::CNxContact'."""
    body = mangled[4:]
    try:
        dm = Demangle(body)
        name = dm.qualified()
        if dm.i != len(body):
            raise ValueError(mangled)
        return name
    except (ValueError, IndexError):
        return mangled


# ---- run-time type information ------------------------------------------------------------------

class Rtti:
    def __init__(self, img, code_imms):
        self.img = img
        self.td = {}          # type descriptor address -> class name
        self.bases = {}       # class -> list of every base class, nearest first as the compiler lists them
        self.vtables = []     # (address, class, offset in the object, [slot targets])
        d = img.d
        for name, lo, vs, ro, rs, ch in img.secs:
            if ch & 0x20:
                continue
            blob = d[ro:ro + rs]
            for m in re.finditer(rb"\.\?A[VU][A-Za-z0-9_@?$]{1,200}?@@\0", blob):
                self.td[lo + m.start() - 8] = class_name(m.group()[:-1].decode("ascii"))
        rd = img.sec(".rdata")
        _, rlo, rvs, rro, rrs, _ = rd
        words = struct.unpack_from("<%dI" % (rrs // 4), d, rro)
        cols = {}
        for i in range(len(words) - 5):
            if words[i] == 0 and words[i + 3] in self.td and rlo <= words[i + 4] < rlo + rrs:
                cols[rlo + 4 * i] = (words[i + 1], words[i + 3], words[i + 4])
        for col, (offset, td, chd) in cols.items():
            cls = self.td[td]
            if cls in self.bases:
                continue
            n = img.u32(chd + 8)
            arr = img.u32(chd + 12)
            bl = []
            if n is not None and arr is not None and n < 64:
                for k in range(1, n):
                    bcd = img.u32(arr + 4 * k)
                    btd = img.u32(bcd) if bcd else None
                    if btd in self.td:
                        bl.append(self.td[btd])
            self.bases[cls] = bl
        for i in range(len(words) - 1):
            c = cols.get(words[i])
            if not c:
                continue
            va = rlo + 4 * (i + 1)
            slots = []
            j = i + 1
            while j < len(words) and img.in_text(words[j]):
                if slots and (rlo + 4 * j) in code_imms:
                    break                                   # another table starts here
                slots.append(words[j])
                j += 1
            if slots:
                self.vtables.append((va, self.td[c[1]], c[0], slots))
        self.vtables.sort()


# ---- finding the code ---------------------------------------------------------------------------

class Code:
    def __init__(self, img, imports):
        self.img, self.imports = img, imports
        n = len(img.text)
        self.mark = bytearray(n)      # 1 an instruction starts, 2 inside one, 3 table data, 4 padding
        self.isz = bytearray(n)
        self.term = bytearray(n)      # 1: control does not fall through
        self.br = {}                  # instruction -> tuple of jump targets
        self.calls = []               # (instruction, target)
        self.call_targets = set()
        self.imp_calls = []           # (instruction, slot)
        self.imp_jumps = {}           # instruction -> slot (jmp [slot])
        self.drefs = []               # (instruction, address outside the code)
        self.crefs = set()            # code addresses met as plain numbers (callbacks)
        self.vtw = []                 # (instruction, register, value)
        self.conflicts = 0
        self.clash = []
        self.bad = 0
        self.md = Cs(CS_ARCH_X86, CS_MODE_32)

    def table(self, va, count, cap=1024):
        img, out = self.img, []
        k = 0
        while k < cap and (count is None or k < count):
            a = va + 4 * k
            if img.in_text(a):
                o = a - img.tlo
                if o + 4 > len(img.text) or self.mark[o] in (1, 2):
                    break
                v = struct.unpack_from("<I", img.text, o)[0]
            else:
                v = img.u32(a)
            if v is None or not img.in_text(v):
                break
            if img.in_text(a):
                self.mark[a - img.tlo:a - img.tlo + 4] = b"\x03\x03\x03\x03"
            out.append(v)
            k += 1
        return out

    def walk(self, seeds):
        img, text, tlo, thi = self.img, self.img.text, self.img.tlo, self.img.thi
        mark, isz, term = self.mark, self.isz, self.term
        work = list(seeds)
        lite = self.md.disasm_lite
        while work:
            a = work.pop()
            if not tlo <= a < thi:
                continue
            m = mark[a - tlo]
            if m == 1:
                continue
            if m:
                self.conflicts += 1
                self.clash.append((a, "seed inside something", m))
                continue
            last_cmp = None
            bytetab = None
            done = False
            while not done:
                o = a - tlo
                chunk = text[o:o + 4096]
                got = 0
                for addr, size, mn, ops in lite(chunk, a):
                    o = addr - tlo
                    if mark[o] == 1:
                        done = True
                        break
                    if mark[o:o + size].count(0) != size:
                        self.conflicts += 1
                        self.clash.append((addr, "runs into something", a))
                        done = True
                        break
                    if len(chunk) - (addr - a) < 16 and o + 16 < len(text):
                        break                               # too near the chunk's end: decode again from here
                    got += 1
                    mark[o] = 1
                    if size > 1:
                        mark[o + 1:o + size] = b"\x02" * (size - 1)
                    isz[o] = size
                    c0 = mn[0]
                    if c0 == "j":
                        if mn == "jmp":
                            term[o] = 1
                            done = True
                            if ops.startswith("0x"):
                                t = int(ops, 16)
                                self.br[addr] = (t,)
                                work.append(t)
                            else:
                                jt = JTAB.match(ops)
                                ms = MEMSLOT.match(ops)
                                if jt:
                                    n = None
                                    if bytetab is not None:
                                        n = max(bytetab) + 1 if bytetab else None
                                    elif last_cmp is not None:
                                        n = last_cmp + 1
                                    tg = self.table(int(jt.group(2), 16), n)
                                    self.br[addr] = tuple(tg)
                                    work.extend(tg)
                                elif ms:
                                    slot = int(ms.group(1), 16)
                                    if slot in self.imports:
                                        self.imp_jumps[addr] = slot
                                    else:
                                        self.drefs.append((addr, slot))
                            break
                        if ops.startswith("0x"):
                            t = int(ops, 16)
                            self.br[addr] = (t,)
                            work.append(t)
                        continue
                    if c0 == "c" and mn == "call":
                        if ops.startswith("0x"):
                            t = int(ops, 16)
                            if tlo <= t < thi:
                                self.calls.append((addr, t))
                                self.call_targets.add(t)
                                work.append(t)
                        else:
                            ms = MEMSLOT.match(ops)
                            if ms:
                                slot = int(ms.group(1), 16)
                                if slot in self.imports:
                                    self.imp_calls.append((addr, slot))
                                else:
                                    self.drefs.append((addr, slot))
                        continue
                    if c0 == "r" and mn in ("ret", "retf"):
                        term[o] = 1
                        done = True
                        break
                    if c0 == "l" and mn in ("loop", "loope", "loopne"):
                        t = int(ops, 16)
                        self.br[addr] = (t,)
                        work.append(t)
                        continue
                    if mn in ("int3", "hlt", "ud2"):
                        term[o] = 1
                        done = True
                        break
                    if "0x" in ops:
                        if c0 == "c" and mn == "cmp":
                            p = ops.rfind(", 0x")
                            last_cmp = int(ops[p + 4:], 16) if p >= 0 and "]" not in ops[p:] else None
                            if last_cmp is not None and last_cmp > 4096:
                                last_cmp = None
                        for h in HEX.findall(ops):
                            v = int(h, 16)
                            if v < tlo:
                                continue
                            if v < thi:
                                bt = BTAB.search(ops) if mn == "movzx" else None
                                if bt and int(bt.group(1), 16) == v and last_cmp is not None:
                                    bo = v - tlo
                                    bytetab = text[bo:bo + last_cmp + 1]
                                    if mark[bo:bo + len(bytetab)].count(0) == len(bytetab):
                                        mark[bo:bo + len(bytetab)] = b"\x03" * len(bytetab)
                                elif "[" not in ops or ops.rfind("0x") > ops.rfind("]"):
                                    self.crefs.add(v)
                            elif v < img.dhi:
                                self.drefs.append((addr, v))
                                if c0 == "m" and mn == "mov":
                                    w = VTWRITE.match(ops)
                                    if w:
                                        self.vtw.append((addr, w.group(1), v))
                    elif c0 == "c" and mn == "cmp":
                        p = ops.rfind(", ")
                        tail = ops[p + 2:] if p >= 0 else ""
                        last_cmp = int(tail) if tail.isdigit() else None
                else:
                    if got == 0:
                        self.bad += 1
                        done = True
                if not done:
                    a = addr if got and mark[addr - tlo] == 0 else addr + size if got else a
                    if got == 0:
                        done = True

    def plausible(self, a):
        """A trial of a start nobody calls: a few instructions must decode over untouched bytes."""
        img, tlo = self.img, self.img.tlo
        if not img.in_text(a):
            return False
        o = a - tlo
        if self.mark[o] == 1:
            return True
        if self.mark[o]:
            return False
        n = 0
        for addr, size, mn, ops in self.md.disasm_lite(img.text[o:o + 96], a):
            oo = addr - tlo
            if self.mark[oo] == 1:
                return n > 0
            if self.mark[oo:oo + size].count(0) != size:
                return False
            if mn in ("int3", "hlt", "in", "out", "insb", "insd", "outsb", "outsd", "iretd", "retf", "ljmp",
                      "lcall", "into", "aaa", "aas", "daa", "das", "arpl", "bound", "salc", "les", "lds"):
                return False
            n += 1
            if mn in ("ret", "jmp") or n >= 8:
                return True
        return False

    def boundary(self, a):
        """True when the byte before `a` ends something: padding, a return, a jump, marked data."""
        o = a - self.img.tlo
        if o == 0:
            return True
        t, m = self.img.text, self.mark[o - 1]
        if m in (3, 4):
            return True
        if m:
            p = self.last_start(o - 1)                      # the instruction before must end here and end the flow
            return p + self.isz[p] == o and self.term[p] == 1
        return t[o - 1] in (0xCC, 0x90, 0xC3) or (o >= 3 and t[o - 3] == 0xC2)

    def last_start(self, o):
        while o > 0 and self.mark[o] != 1:
            o -= 1
        return o

    PADS = (b"\xcc", b"\x90", b"\x8d\x49\x00", b"\x8d\x64\x24\x00", b"\x8d\x9b\x00\x00\x00\x00",
            b"\x8d\xa4\x24\x00\x00\x00\x00", b"\x8d\x80\x00\x00\x00\x00", b"\x8d\x40\x00", b"\x8b\xff",
            b"\x8d\xb6\x00\x00\x00\x00", b"\x8d\xbf\x00\x00\x00\x00", b"\x8d\x76\x00", b"\x8d\x7f\x00",
            b"\x8d\x74\x26\x00", b"\x8d\xbc\x27\x00\x00\x00\x00", b"\x8d\xb4\x26\x00\x00\x00\x00",
            b"\x00")

    def gaps(self):
        """Mark padding in the untouched stretches; return the first real byte of each as a candidate start."""
        t, mark, tlo = self.img.text, self.mark, self.img.tlo
        out = []
        o, n = 0, len(t)
        while o < n:
            if mark[o]:
                o += 1
                continue
            e = o
            while e < n and not mark[e]:
                e += 1
            p = o
            while p < e:
                for pad in self.PADS:
                    if pad == b"\x8b\xff":
                        continue
                    if t.startswith(pad, p) and p + len(pad) <= e:
                        mark[p:p + len(pad)] = b"\x04" * len(pad)
                        p += len(pad)
                        break
                else:
                    break
            if p < e:
                out.append(tlo + p)
            o = e
        return out


# ---- the mod's own table ------------------------------------------------------------------------

def read_sites(path):
    sites, consts = [], []
    if not path or not os.path.exists(path):
        return sites, consts
    src = open(path, encoding="utf-8").read()
    for m in re.finditer(r'constexpr\s+SiteDef\s+(\w+)\s*=\s*\{\s*"([^"]*)"\s*,\s*0x([0-9A-Fa-f]+)', src):
        sites.append((int(m.group(3), 16), m.group(1), m.group(2)))
    for m in re.finditer(r"constexpr\s+uint32_t\s+(\w+)\s*=\s*0x([0-9A-Fa-f]+)\s*;", src):
        consts.append((int(m.group(2), 16), m.group(1)))
    return sites, consts


TOKEN = re.compile(rb"(?<![A-Za-z0-9_:])([A-Z][A-Za-z0-9_]*)::([A-Za-z_][A-Za-z0-9_]*)")
SINGLE = re.compile(r"^CSingleton<(.+)>$")
G_LOAD = re.compile(r"^(e[a-z]{2}), dword ptr \[0x([0-9a-f]+)\]$")
G_ADDR = re.compile(r"^(e[a-z]{2}), 0x([0-9a-f]+)$")
G_STORE = re.compile(r"^dword ptr \[0x([0-9a-f]+)\], (e[a-z]{2})$")
REG2 = re.compile(r"^(e[a-z]{2}), (e[a-z]{2})$")
LEA = re.compile(r"^(e[a-z]{2}), \[(e[a-z]{2}) \+ (0x[0-9a-f]+|\d+)\]$")
ADDI = re.compile(r"^(e[a-z]{2}), (0x[0-9a-f]+|\d+)$")
WRITERS = ("mov", "lea", "pop", "xor", "movzx", "movsx", "add", "sub", "and", "or", "xchg", "imul", "shl", "shr",
           "sar", "inc", "dec", "neg", "not", "sbb", "adc", "cmove", "cmovne", "cmovg", "cmovl", "cmovge",
           "cmovle", "cmova", "cmovb", "cmovae", "cmovbe", "cmovs", "cmovns", "setne", "sete", "bswap", "rol",
           "ror", "cdq", "cwde")


def labels_at(img, va, limit=200):
    """Tokens of the form Class::Method inside the text at `va` (the text may hold Japanese bytes too)."""
    o = img.off(va)
    if o is None:
        return ()
    e = img.d.find(b"\0", o, o + limit)
    if e < 0 or e - o < 6 or (o > 0 and img.d[o - 1] != 0):
        return ()
    out = []
    for m in TOKEN.finditer(img.d[o:e]):
        c, f = m.group(1).decode("ascii"), m.group(2).decode("ascii")
        if c.startswith(("IDirect", "ID3D", "Nx", "std")) or len(c) < 3:
            continue
        out.append((c, f))
    return tuple(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("exe")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sites", default=None, help="the mod's src/sites.h")
    ap.add_argument("--names", default=None, help="names given by reading: address, name, kind of basis, basis")
    ap.add_argument("--slots", default=None, help="names of virtual method slots: class, slot, name, basis")
    ap.add_argument("--mask", default=None, help="words to replace in everything written: word, replacement")
    ap.add_argument("--cards", default=None, help="write a card for every function still without a telling name")
    ap.add_argument("--read", default=None, help="write the code of functions, with names put in, for reading")
    ap.add_argument("--read-list", default=None, help="addresses to write with --read (default: all without a telling name)")
    ap.add_argument("--read-max", type=int, default=200, help="longer functions are written as an outline")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    img = Image(args.exe)
    imports = img.imports()
    tlo, thi, text = img.tlo, img.thi, img.text
    say = (lambda *a: None) if args.quiet else (lambda *a: print(*a, file=sys.stderr))

    # every number in the code that points past the code: used to find where a table of methods ends
    raw_imms = set()
    for sh in range(4):
        cnt = (len(text) - sh) // 4
        for v in set(struct.unpack_from("<%dI" % cnt, text, sh)):
            if thi <= v < img.dhi:
                raw_imms.add(v)
    rtti = Rtti(img, raw_imms)
    say("classes with type information: %d, tables of virtual methods: %d" % (len(rtti.td), len(rtti.vtables)))

    code = Code(img, imports)
    seeds = [img.entry]
    for va, cls, offset, slots in rtti.vtables:
        seeds.extend(slots)
    sites, consts = read_sites(args.sites)
    code.walk(seeds)
    starts = set(code.call_targets) | set(seeds)
    say("first walk: %d starts" % len(starts))

    def pointer_seeds():
        cand = set(code.crefs)
        for name, lo, vs, ro, rs, ch in img.secs:
            if ch & 0x20 or name == ".rsrc":
                continue
            cnt = rs // 4
            for v in set(struct.unpack_from("<%dI" % cnt, img.d, ro)):
                if tlo <= v < thi:
                    cand.add(v)
        return [v for v in cand if v not in starts and code.boundary(v) and code.plausible(v)]

    found_by = {}
    for va, cls, offset, slots in rtti.vtables:
        for a in slots:
            found_by[a] = "table of methods"
    found_by[img.entry] = "entry"
    tried = set()
    for rnd in range(60):
        new = [a for a in pointer_seeds() if a not in tried]
        tried |= set(new)
        code.walk(new)
        for a in new:
            found_by.setdefault(a, "pointer")
        starts |= set(new) | code.call_targets
        g = [a for a in code.gaps() if a not in starts and a not in tried and code.boundary(a) and code.plausible(a)]
        tried |= set(g)
        code.walk(g)
        for a in g:
            found_by.setdefault(a, "unreferenced")
        starts |= set(g) | code.call_targets
        say("round %d: %d by pointers, %d unreferenced" % (rnd, len(new), len(g)))
        if not new and not g:
            break
    code.gaps()
    for a in code.call_targets:
        if found_by.get(a) in (None, "pointer", "unreferenced"):
            found_by[a] = "called"
    mark, isz, term, br = code.mark, code.isz, code.term, code.br
    starts = sorted(a for a in starts if mark[a - tlo] == 1)

    # ---- zones. The game's own objects come first and their functions sit on 16-byte bounds; the libraries
    # ---- (the compiler's, the import stubs) follow packed; the exception clean-up pieces are last.
    called = [a for a in starts if found_by.get(a) == "called"]
    lib_start = thi
    for i in range(len(called) - 8):
        if called[i] & 15 and sum(1 for a in called[i:i + 8] if a & 15) >= 6:
            lib_start = called[i]
            break
    pair = collections.Counter()
    stub_at = {}
    for a, ts in br.items():
        o = a - tlo
        if text[o] == 0xE9 and o >= 12 and text[o - 5] == 0xB8 and mark[o - 5] == 1 and isz[o - 5] == 5:
            if text[o - 12:o - 9] == b"\x33\xc8\xe8" or (a - 5) in code.crefs:
                pair[ts[0]] += 1
                stub_at[a - 5] = ts[0]
    frame_handler = pair.most_common(1)[0][0] if pair else None
    stubs = sorted(a for a, t in stub_at.items() if t == frame_handler and a >= lib_start)
    eh_start = thi
    if len(stubs) >= 20:
        k = starts.index(max(s for s in starts if s <= stubs[len(stubs) // 50]))
        while k > 0 and found_by.get(starts[k - 1]) in ("pointer", "unreferenced") and starts[k - 1] >= lib_start:
            k -= 1
        eh_start = starts[k]
    say("libraries from %08X, exception clean-up from %08X, frame handler %s" % (
        lib_start, eh_start, "%08X" % frame_handler if frame_handler else "-"))

    # a start nobody calls that is off the 16-byte grid inside the game's zone is a piece of the function
    # before it (a catch block, a dead branch, a loop the compiler aligned), not a function
    fragments = [a for a in starts if a < lib_start and a & 15 and found_by.get(a) in ("pointer", "unreferenced")]
    fragset = set(fragments)
    starts = [a for a in starts if a not in fragset]
    startset = set(starts)

    owner = array.array("i", [-1]) * len(text)
    nf = len(starts)
    fsize = [0] * nf
    fend = [0] * nf
    tails = collections.defaultdict(set)

    def claim(fi, seed, own):
        stack = [seed]
        while stack:
            a = stack.pop()
            while tlo <= a < thi:
                o = a - tlo
                if mark[o] != 1 or owner[o] != -1:
                    break
                if a != own and a in startset:
                    tails[fi].add(a)
                    break
                owner[o] = fi
                fsize[fi] += isz[o]
                if a + isz[o] > fend[fi]:
                    fend[fi] = a + isz[o]
                for t in br.get(a, ()):
                    if t in startset and t != own:
                        tails[fi].add(t)
                    else:
                        stack.append(t)
                if term[o]:
                    break
                a += isz[o]

    for fi, s in enumerate(starts):
        claim(fi, s, s)
    orphan = 0
    for a in fragments:
        o = a - tlo - 1
        lim = max(0, o - 65536)
        while o > lim and not (mark[o] == 1 and owner[o] != -1):
            o -= 1
        if owner[o] == -1:
            orphan += 1
            continue
        claim(owner[o], a, starts[owner[o]])

    def func_of(a):
        if not tlo <= a < thi:
            return -1
        o = a - tlo
        while o > 0 and mark[o] == 2:
            o -= 1
        return owner[o] if mark[o] == 1 else -1

    index = {s: i for i, s in enumerate(starts)}
    kind = ["game" if s < lib_start else "library" if s < eh_start else "unwind" for s in starts]
    callers = collections.defaultdict(set)
    callees = collections.defaultdict(list)
    for a, t in code.calls:
        fi = func_of(a)
        if fi >= 0:
            callees[fi].append((a, t))
            if t in index:
                callers[index[t]].add(fi)

    name = [""] * nf
    source = [""] * nf
    klass = [""] * nf
    hints = [[] for _ in range(nf)]

    def setname(fi, n, src, cls=""):
        if not name[fi]:
            name[fi], source[fi] = n, src
        if cls and not klass[fi]:
            klass[fi] = cls

    # ---- 1. the mod's own table
    site_ok = 0
    bad_sites = []
    for va, cname, textname in sites:
        if img.in_text(va):
            fi = func_of(va)
            if fi >= 0 and mark[va - tlo] == 1:
                site_ok += 1
                hints[fi].append("mod site: " + textname)
            else:
                bad_sites.append((va, cname))
    data_names = {}
    for va, cname in consts:
        if img.in_text(va):
            if va in index:
                setname(index[va], cname, "mod")
            else:
                fi = func_of(va)
                if fi >= 0:
                    hints[fi].append("mod address: " + cname)
        elif img.in_data(va):
            data_names.setdefault(va, cname)

    # ---- 2. texts
    strings_of = collections.defaultdict(list)
    labels_of = collections.defaultdict(list)
    label_users = collections.defaultdict(set)
    drefs_of = collections.defaultdict(set)
    scache, lcache = {}, {}
    for a, v in code.drefs:
        fi = func_of(a)
        if fi < 0:
            continue
        drefs_of[fi].add(v)
        s = scache.get(v, 0)
        if s == 0:
            s = scache[v] = img.cstr(v)
            lcache[v] = labels_at(img, v)
        if s is not None and s not in strings_of[fi]:
            strings_of[fi].append(s)
        for lab in lcache[v]:
            if lab not in labels_of[fi]:
                labels_of[fi].append(lab)
                label_users[lab].add(fi)

    # ---- 3. classes: tables of virtual methods
    ancestors = {c: set(b) for c, b in rtti.bases.items()}
    primary = {}
    slot_use = collections.defaultdict(list)
    for va, cls, offset, slots in rtti.vtables:
        if offset == 0 and cls not in primary:
            primary[cls] = (va, slots)
        for k, t in enumerate(slots):
            slot_use[t].append((cls, offset, k))
        data_names[va] = "%s::vftable" % cls if offset == 0 else "%s::vftable@%d" % (cls, offset)
    known = set(rtti.td.values())

    def lineage(c):
        return ancestors.get(c, set()) | {c}

    def owner_class(classes):
        classes = set(classes)
        for c in classes:
            if all(c == o or c in ancestors.get(o, ()) for o in classes):
                return c
        return None

    def common_class(classes):
        """The class nearest the leaves that every one of `classes` is or derives from."""
        classes = list(set(classes))
        if not classes:
            return None
        both = set(lineage(classes[0]))
        for c in classes[1:]:
            both &= lineage(c)
        if not both:
            return None
        return max(both, key=lambda c: (len(ancestors.get(c, ())), c))

    deldtor = {}
    for t, uses in slot_use.items():
        fi = index.get(t)
        if fi is None:
            continue
        oc = owner_class(u[0] for u in uses)
        body = text[t - tlo:fend[fi] - tlo] if fend[fi] > t else b""
        is_del = fsize[fi] <= 96 and (b"\xf6\x44\x24\x08\x01" in body or b"\xf6\x45\x08\x01" in body
                                      or b"\xf6\x44\x24\x0c\x01" in body or b"\xf6\x44\x24\x10\x01" in body
                                      or body.startswith(b"\xf6\x44\x24\x04\x01"))
        if oc is None:
            setname(fi, "shared_%08X" % t, "shared")
            hints[fi].append("in the tables of %d unrelated classes" % len(set(u[0] for u in uses)))
            continue
        mine = sorted(u for u in uses if u[0] == oc)
        _, offset, slot = mine[0]
        if is_del:
            setname(fi, "%s::deleting_destructor" % oc, "deldtor", oc)
            deldtor[fi] = oc
        elif offset == 0:
            setname(fi, "%s::vf%d" % (oc, slot), "vmethod", oc)
        else:
            setname(fi, "%s::vf%d@%d" % (oc, slot, offset), "vmethod", oc)
    # ---- 4. one pass over every function: what its registers hold when it calls or stores
    vt_class = {va: cls for va, cls, offset, slots in rtti.vtables if offset == 0}
    getter_g = {}
    for fi, s in enumerate(starts):
        o = s - tlo
        if text[o] == 0xA1 and text[o + 5] == 0xC3:
            getter_g[s] = struct.unpack_from("<I", text, o + 1)[0]
    md = code.md
    lite = md.disasm_lite
    this_calls = collections.defaultdict(set)       # function -> functions it calls on its own object
    g_calls = collections.defaultdict(dict)         # function -> global whose pointer it was called on -> callers
    o_calls = collections.defaultdict(dict)         # function -> global object it was called on -> callers
    g_store = collections.defaultdict(set)          # global -> functions that store their own object there
    g_made = {}                                     # global -> class made and stored there (a lazy singleton)
    this_writes = collections.defaultdict(list)     # function -> classes whose table it writes through `this`
    made = collections.defaultdict(list)
    lazy = {}                                       # function -> global it returns after making the object
    m_calls = collections.defaultdict(set)          # function -> (offset in its own object, function called on it)

    def scan():
        for c in (this_calls, g_calls, o_calls, g_store, g_made, this_writes, made, lazy, m_calls):
            c.clear()
        for fi, s in enumerate(starts):
            if kind[fi] == "unwind":
                continue
            tag = {"ecx": "this"}
            fresh = None                 # the register that holds what the last call returned
            newcls = {}                  # register -> class whose table was written through it (not `this`)
            o, end = s - tlo, fend[fi] - tlo
            first_load = set()
            n_ins = 0
            while o < end:
                if mark[o] != 1 or owner[o] != fi:
                    o += 1
                    continue
                e = o
                while e < end and mark[e] == 1 and owner[e] == fi:
                    e += isz[e]
                for addr, size, mn, ops in lite(text[o:e], tlo + o):
                    n_ins += 1
                    if mn == "call":
                        if ops.startswith("0x"):
                            t = int(ops, 16)
                            tg = tag.get("ecx")
                            if tg == "this":
                                this_calls[fi].add(t)
                            elif tg is None or tg[0] == "new":
                                pass
                            elif tg[0] == "m":
                                m_calls[fi].add((tg[1], t))
                            else:
                                (g_calls if tg[0] == "g" else o_calls)[t].setdefault(tg[1], set()).add(fi)
                        for r in ("eax", "ecx", "edx"):
                            tag.pop(r, None)
                            newcls.pop(r, None)
                        fresh = "eax"
                        if ops.startswith("0x") and int(ops, 16) in getter_g:
                            tag["eax"] = ("g", getter_g[int(ops, 16)])
                        continue
                    if mn == "mov":
                        m = REG2.match(ops)
                        if m:
                            dst, src = m.group(1), m.group(2)
                            if src in tag:
                                tag[dst] = tag[src]
                            else:
                                tag.pop(dst, None)
                            if src in newcls:
                                newcls[dst] = newcls[src]
                            else:
                                newcls.pop(dst, None)
                            if src == fresh or (fresh and src == "eax" and fresh == "eax"):
                                tag.setdefault(dst, None)
                                if tag[dst] is None:
                                    del tag[dst]
                                    tag[dst] = ("new", addr)
                            continue
                        m = G_LOAD.match(ops)
                        if m:
                            g = int(m.group(2), 16)
                            tag[m.group(1)] = ("g", g)
                            newcls.pop(m.group(1), None)
                            if n_ins <= 16 and m.group(1) == "eax":
                                first_load.add(g)
                            if m.group(1) == "eax":
                                fresh = None
                            continue
                        m = G_ADDR.match(ops)
                        if m and img.in_data(int(m.group(2), 16)):
                            tag[m.group(1)] = ("o", int(m.group(2), 16))
                            newcls.pop(m.group(1), None)
                            if m.group(1) == "eax":
                                fresh = None
                            continue
                        m = G_STORE.match(ops)
                        if m:
                            g, r = int(m.group(1), 16), m.group(2)
                            if tag.get(r) == "this":
                                g_store[g].add(fi)
                                continue
                            if r in newcls:
                                g_made[g] = newcls[r]
                                lazy[fi] = g
                            elif r == "eax" and fresh == "eax" or (tag.get(r) or ("",))[0] == "new":
                                lazy.setdefault(fi, g)
                            tag[r] = ("g", g)               # from here the register is what the global holds
                            continue
                        w = VTWRITE.match(ops)
                        if w and int(w.group(2), 16) in vt_class:
                            r, cls = w.group(1), vt_class[int(w.group(2), 16)]
                            if tag.get(r) == "this":
                                this_writes[fi].append(cls)
                            elif r not in ("esp", "ebp"):
                                newcls[r] = cls
                                if cls not in made[fi]:
                                    made[fi].append(cls)
                            continue
                    if mn == "lea" or mn == "add":
                        m = (LEA if mn == "lea" else ADDI).match(ops)
                        if m:
                            dst = m.group(1)
                            base = m.group(2) if mn == "lea" else dst
                            off = int(m.group(m.lastindex), 0)
                            was = tag.get(base)
                            newcls.pop(dst, None)
                            if dst == "eax":
                                fresh = None
                            if was == "this" and 0 < off < 0x100000:
                                tag[dst] = ("m", off)
                            else:
                                tag.pop(dst, None)
                            continue
                    if mn in WRITERS or mn.startswith("cmov") or mn.startswith("set"):
                        dst = ops.split(",")[0].strip()
                        if dst in REGS:
                            tag.pop(dst, None)
                            if not (mn == "xor" and ops == dst + ", " + dst):
                                newcls.pop(dst, None)       # "xor r, r" is the failed-allocation branch of a `new`
                            if dst == "eax":
                                fresh = None
                o = e
            if fi in lazy and lazy[fi] in first_load and fsize[fi] <= 160:
                getter_g[s] = lazy[fi]                      # longer ones only have the getter put inline
            else:
                lazy.pop(fi, None)

    known_getters = len(getter_g)
    scan()
    if len(getter_g) != known_getters:
        scan()

    # the destructor proper and operator delete: what a deleting destructor calls
    delete_votes = collections.Counter()
    dtor_claims = collections.defaultdict(set)
    for fi, cls in deldtor.items():
        cs = [t for a, t in sorted(callees[fi])]
        if len(cs) >= 2:
            if cs[0] in this_calls[fi]:                     # called on the object itself, not a body put inline
                dtor_claims[cs[0]].add(cls)
            delete_votes[cs[-1]] += 1
        elif len(cs) == 1:
            delete_votes[cs[0]] += 1
    op_delete = None
    if delete_votes:
        op_delete, votes = delete_votes.most_common(1)[0]
        if op_delete in index and votes >= 10:
            setname(index[op_delete], "operator_delete", "deldtor")
            hints[index[op_delete]].append("the last call of %d deleting destructors" % votes)
    known_dtor = {}
    for t, classes in dtor_claims.items():
        if t == op_delete or t not in index:
            continue
        oc = owner_class(classes)
        if oc:
            setname(index[t], "%s::destructor" % oc, "dtor", oc)
            known_dtor[index[t]] = oc
    has_dtor = set(known_dtor.values()) | set(deldtor.values())

    # constructors and destructors from the writes through `this`
    ctor_of = collections.defaultdict(list)
    for fi, classes in this_writes.items():
        if name[fi] and source[fi] != "mod":
            continue
        first, lastc = classes[0], classes[-1]
        if first != lastc and lastc in ancestors.get(first, ()):
            setname(fi, "%s::destructor" % first, "dtor", first)
        else:
            ctor_of[lastc].append(fi)
    ctor_class = {}
    for cls, fis in ctor_of.items():
        fis.sort()
        for k, fi in enumerate(fis):
            n = "%s::constructor" % cls if len(fis) == 1 else "%s::constructor_%d" % (cls, k + 1)
            setname(fi, n, "ctor", cls)
            ctor_class[starts[fi]] = cls
            if cls not in has_dtor:
                hints[fi].append("or the destructor: the class has no destructor found another way")
    for fi, classes in made.items():
        for cls in classes:
            hints[fi].append("makes " + cls)

    def plain(c):
        m = SINGLE.match(c)
        return m.group(1) if m else c

    # what class a global holds
    g_class = {}
    for g, cls in g_made.items():
        g_class[g] = plain(cls)
    for g, fis in g_store.items():
        if g in g_class:
            continue
        cs = {klass[fi] for fi in fis if source[fi] == "ctor"}
        if len(cs) == 1:
            g_class[g] = plain(next(iter(cs)))
    for s, g in getter_g.items():                   # a getter whose object has no table of methods: the class has
        if g not in g_class and index[s] in lazy:   # no name in the file, the global's address stands for it
            g_class[g] = "Single_%08X" % g
    o_class = {}
    for t, gmap in o_calls.items():
        if t in ctor_class:
            for g in gmap:
                o_class.setdefault(g, set()).add(ctor_class[t])
    o_class = {g: next(iter(cs)) for g, cs in o_class.items() if len(cs) == 1}
    for g, cls in g_class.items():
        data_names.setdefault(g, "g_p%s" % cls)
    for g, cls in o_class.items():
        data_names.setdefault(g, "g_%s" % cls)
    for s, g in getter_g.items():
        if g in g_class:
            setname(index[s], "%s::GetInstance" % g_class[g], "getter", g_class[g])
        else:
            hints[index[s]].append("returns the global %08X" % g)

    # ---- 5. methods: called on an object of a known class. The evidence is a caller that had such an object in
    # ---- ecx: a global of a known class, its own object (the caller being a method), a member of its own object.
    # ---- A function is tied only when at least half of its callers give evidence and the classes they give
    # ---- have one class in common: a plain helper that happens to be called with a stale ecx stays untied.
    STRONG = ("vmethod", "deldtor", "dtor", "ctor")
    strong_class = {fi: klass[fi] for fi in range(nf) if source[fi] in STRONG and klass[fi]}
    x_agree = x_differ = 0
    x_list = []

    def related(a, b):
        return a == b or a in lineage(b) or b in lineage(a)

    def tie(fi, cls, src):
        klass[fi] = cls
        if not name[fi]:
            name[fi], source[fi] = "%s::fn_%08X" % (cls, starts[fi]), src

    rounds = 0
    alias = collections.defaultdict(set)
    field = {}                                      # (class, offset) -> class of the object kept there
    while True:
        cand = collections.defaultdict(set)
        ev = collections.defaultdict(set)
        direct = set()
        for calls, table in ((g_calls, g_class), (o_calls, o_class)):
            for t, gmap in calls.items():
                ti = index.get(t)
                if ti is None:
                    continue
                for g, fis in gmap.items():
                    if g in table:
                        cand[ti].add(table[g])
                        ev[ti] |= fis
                        direct.add(ti)
        for fi, ts in this_calls.items():
            if not klass[fi]:
                continue
            for t in ts:
                ti = index.get(t)
                if ti is not None:
                    cand[ti].add(klass[fi])
                    ev[ti].add(fi)
        seen = collections.defaultdict(set)
        for fi, ms in m_calls.items():
            if not klass[fi]:
                continue
            for off, t in ms:
                ti = index.get(t)
                if ti is not None and source[ti] in ("ctor", "dtor") and klass[ti]:
                    seen[(klass[fi], off)].add(klass[ti])
        for key, cs in seen.items():
            c = common_class(cs)
            if c:
                field[key] = c
        for fi, ms in m_calls.items():
            if not klass[fi]:
                continue
            for off, t in ms:
                c = field.get((klass[fi], off))
                ti = index.get(t)
                if c and ti is not None:
                    cand[ti].add(c)
                    ev[ti].add(fi)
        changed = 0
        for ti, cs in cand.items():
            if kind[ti] != "game" or 2 * len(ev[ti]) < len(callers[ti]):
                continue
            if rounds == 0 and ti in strong_class:
                want = strong_class[ti]
                if len(cs) == 1 and next(iter(cs)).startswith("Single_"):
                    alias[next(iter(cs))].add(plain(want))  # the nameless singleton shows its class
                elif all(related(plain(want), c) or related(want, c) for c in cs):
                    x_agree += 1
                else:
                    x_differ += 1
                    x_list.append((starts[ti], want, sorted(cs)))
            if klass[ti]:
                continue
            c = common_class(cs)
            if c:
                tie(ti, c, "object" if ti in direct else "member")
                changed += 1
        rounds += 1
        if not changed or rounds > 60:
            break

    renamed = {}
    for synth, cs in alias.items():
        c = common_class(cs)
        if c:
            renamed[synth] = c
    if renamed:
        for fi in range(nf):
            if klass[fi] in renamed:
                old_c, new_c = klass[fi], renamed[klass[fi]]
                klass[fi] = new_c
                if name[fi].startswith(old_c + "::"):
                    name[fi] = new_c + name[fi][len(old_c):]
        for g in list(g_class):
            if g_class[g] in renamed:
                g_class[g] = renamed[g_class[g]]
                data_names[g] = "g_p%s" % g_class[g]

    # ---- 6. text labels: a name when the function is the only holder of its only label; and a check of the
    # ---- classes found above against the classes the texts name
    agree = differ = 0
    differing = []
    for fi in range(nf):
        labs = labels_of.get(fi)
        if not labs:
            continue
        classes = {c for c, f in labs}
        if klass[fi] and len(classes) == 1:
            c = next(iter(classes))
            if c == klass[fi] or c in lineage(klass[fi]) or klass[fi] in lineage(c):
                agree += 1
            else:
                differ += 1
                differing.append((starts[fi], klass[fi], c))
        if len(labs) == 1 and len(label_users[labs[0]]) == 1:
            c, f = labs[0]
            if source[fi] in ("", "vmethod", "object", "member"):
                name[fi], source[fi] = "%s::%s" % (c, f), "label"
                if not klass[fi]:
                    klass[fi] = c
        elif len(classes) == 1 and not klass[fi]:
            klass[fi] = next(iter(classes))
            if not name[fi]:
                name[fi], source[fi] = "%s::fn_%08X" % (klass[fi], starts[fi]), "label"

    # ---- 7. stubs of imports, what is called from outside, what the clean-up pieces tell
    for a, slot in code.imp_jumps.items():
        if a in index:
            fi = index[a]
            name[fi], source[fi] = imports[slot].replace("!", "_").replace("#", "ord"), "import"
            kind[fi] = "library"
    imp_of = collections.defaultdict(list)
    for a, slot in code.imp_calls:
        fi = func_of(a)
        if fi >= 0 and imports[slot] not in imp_of[fi]:
            imp_of[fi].append(imports[slot])
    cleanup = collections.Counter()
    for fi in range(nf):
        if kind[fi] == "unwind":
            for t in tails.get(fi, ()):
                if t != frame_handler:
                    cleanup[t] += 1
    if frame_handler in index:
        setname(index[frame_handler], "__CxxFrameHandler", "eh")
    for t, n in cleanup.items():
        if t in index:
            hints[index[t]].append("exception clean-up runs it on a local object in %d places: a destructor" % n)

    # a function tied to nothing whose every caller belongs to one class: not its member for sure, but its
    # neighbourhood is known
    used_by = [""] * nf
    for fi in range(nf):
        if klass[fi] or kind[fi] != "game" or not callers[fi]:
            continue
        cs = {klass[c] for c in callers[fi]}
        if "" in cs:
            continue
        c = common_class(cs)
        if c:
            used_by[fi] = c

    read_names = 0
    if args.names and os.path.exists(args.names):
        for ln in open(args.names, encoding="utf-8"):
            ln = ln.rstrip("\n")
            if not ln or ln.startswith("#") or ln.startswith("address"):
                continue
            cols = ln.split("\t")
            a = int(cols[0], 16)
            if a not in index:
                sys.exit("exemap: %s names %08X, which is not a function's start" % (args.names, a))
            fi = index[a]
            if source[fi] in ("mod", "import", "label"):
                continue
            if len(cols) > 3 and cols[2] == "read":
                # no name: only what a reader of the code could say about it
                hints[fi].append("read: " + cols[-1])
                continue
            given = cols[1]
            if source[fi] in ("vmethod", "object", "member", "shared"):
                # the new name hides how the class was got: keep it among the hints
                hints[fi].append("class by: %s (was %s)" % (source[fi], name[fi]))
            if klass[fi] and "::" not in given:
                given = "%s::%s" % (klass[fi], given)
            name[fi], source[fi] = given, cols[2] if len(cols) > 3 else "notes"
            if cols[-1]:
                hints[fi].insert(0, "named by: " + cols[-1])
            read_names += 1
    if args.slots and os.path.exists(args.slots):
        rules = []
        for ln in open(args.slots, encoding="utf-8"):
            cols = ln.rstrip("\n").split("\t")
            if len(cols) >= 3 and cols[1].isdigit():
                rules.append((cols[0], int(cols[1]), cols[2], cols[3] if len(cols) > 3 else ""))
        for va, cls, offset, slots in rtti.vtables:
            if offset:
                continue
            for root, slot, given, basis in rules:
                if (cls == root or root in ancestors.get(cls, ())) and slot < len(slots):
                    fi = index.get(slots[slot])
                    if fi is not None and source[fi] == "vmethod" and name[fi].endswith("::vf%d" % slot):
                        name[fi], source[fi] = "%s::%s" % (klass[fi], given), "slot"
                        hints[fi].insert(0, "named by: " + basis)

    dup = collections.Counter(n for n in name if n)
    for fi in range(nf):
        if name[fi] and dup[name[fi]] > 1:
            name[fi] = "%s_%08X" % (name[fi], starts[fi])

    # ---- write
    os.makedirs(args.out, exist_ok=True)
    masks = []
    if args.mask and os.path.exists(args.mask):
        for ln in open(args.mask, encoding="utf-8"):
            cols = ln.rstrip("\n").split("\t")
            if len(cols) == 2 and cols[0] and not cols[0].startswith("#"):
                masks.append((re.compile(re.escape(cols[0]), re.I), cols[1]))

    def clean(t):
        for rx, to in masks:
            t = rx.sub(lambda m: to.upper() if m.group().isupper() else to, t)
        return t

    covered = sum(1 for m in mark if m in (1, 2))
    tabled = sum(1 for m in mark if m == 3)
    padded = sum(1 for m in mark if m == 4)
    unknown = len(text) - covered - tabled - padded
    REAL = ("mod", "label", "getter", "deldtor", "dtor", "ctor", "import", "eh", "notes", "notes?", "texts", "slot",
            "code", "code?")
    hinted = [False] * nf
    SHAPES = (
        (r"ret( \S+)?", "does nothing"),
        (r"(?:xor eax, eax|xor al, al) / ret( \S+)?", "returns 0"),
        (r"mov (?:eax|al), (\S+) / ret(?: \S+)?", "returns the number {0}"),
        (r"(?:mov (?:eax|ax|al)|movzx eax|movsx eax|fld), (?:dword|word|byte) ptr \[ecx(?: \+ (\S+))?\] / ret",
         "returns the field +{0} of its object"),
        (r"lea eax, \[ecx \+ (\S+)\] / ret", "returns the address of the member +{0} of its object"),
        (r"mov (?:dword|word|byte) ptr \[ecx(?: \+ (\S+))?\], (\S+) / ret", "sets the field +{0} of its object to {1}"),
        (r"mov (?:eax|al|ax), (?:dword|word|byte) ptr \[esp \+ 4\] / mov (?:dword|word|byte) ptr \[ecx(?: \+ (\S+))?\], "
         r"(?:eax|al|ax) / ret 4", "sets the field +{0} of its object from its argument"),
    )
    SHAPES = tuple((re.compile(rx + "$"), txt) for rx, txt in SHAPES)

    def shape(fi):
        # what a function of one to three instructions does, said in words
        if fsize[fi] > 16:
            return ""
        o = starts[fi] - tlo
        ins = [(mn + " " + ops).strip() for _, _, mn, ops in code.md.disasm_lite(bytes(text[o:o + fsize[fi]]), starts[fi])]
        if not ins or len(ins) > 3:
            return ""
        if len(ins) == 1 and ins[0].startswith("jmp 0x"):
            t = int(ins[0][4:], 16)
            if t in index:
                return "only jumps to %s" % (name[index[t]] or "%08X" % t)
            return ""
        line = " / ".join(ins)
        for rx, txt in SHAPES:
            m = rx.match(line)
            if m:
                g = [x if x else "0" for x in m.groups()]
                return txt.format(*[x[2:].upper() + "h" if x.startswith("0x") else x for x in g]) if g else txt
        return ""

    with open(os.path.join(args.out, "functions.tsv"), "w", encoding="utf-8") as f:
        f.write("address\tsize\tkind\tname\tsource\tclass\tused_by\tcallers\tfound\thints\n")
        for fi, s in enumerate(starts):
            h = list(hints[fi])
            if kind[fi] == "game" and source[fi] not in REAL:
                sh = shape(fi)
                if sh:
                    h.append("shape: " + sh)
            if imp_of[fi]:
                h.append("calls " + ", ".join(imp_of[fi][:8]))
            if strings_of[fi]:
                h.append("text: " + " | ".join(repr(x)[1:-1][:60] for x in strings_of[fi][:6]))
            hinted[fi] = bool(h)
            f.write(clean("%08X\t%d\t%s\t%s\t%s\t%s\t%s\t%d\t%s\t%s\n" % (
                s, fsize[fi], kind[fi], name[fi], source[fi], klass[fi], used_by[fi], len(callers[fi]),
                found_by.get(s, "?"), "; ".join(h).replace("\t", " "))))
    with open(os.path.join(args.out, "classes.tsv"), "w", encoding="utf-8") as f:
        f.write("class\tbases\ttables\tslots\tfunctions\n")
        tabs = collections.defaultdict(list)
        for va, cls, offset, slots in rtti.vtables:
            tabs[cls].append((offset, va, len(slots)))
        per_class = collections.Counter(klass)
        for cls in sorted(known | set(per_class) - {""}):
            t = sorted(tabs.get(cls, []))
            f.write(clean("%s\t%s\t%s\t%s\t%d\n" % (cls, ", ".join(rtti.bases.get(cls, [])),
                                                    ", ".join("%08X@%d" % (va, off) for off, va, n in t),
                                                    ", ".join(str(n) for off, va, n in t), per_class[cls])))
    with open(os.path.join(args.out, "data.tsv"), "w", encoding="utf-8") as f:
        f.write("address\tname\n")
        for va in sorted(data_names):
            f.write(clean("%08X\t%s\n" % (va, data_names[va])))
    safe = re.compile(r"[^A-Za-z0-9_@$?]")
    with open(os.path.join(args.out, "symbols.txt"), "w", encoding="utf-8") as f:
        for fi, s in enumerate(starts):
            if name[fi]:
                f.write(clean("%s 0x%08X f\n" % (safe.sub("_", name[fi].replace("::", "__")), s)))
        for va in sorted(data_names):
            f.write(clean("%s 0x%08X l\n" % (safe.sub("_", data_names[va].replace("::", "__")), va)))

    per_kind = collections.Counter(kind)
    game = [fi for fi in range(nf) if kind[fi] == "game"]
    gbytes = sum(fsize[fi] for fi in game) or 1
    counts = collections.Counter(source[fi] for fi in game)
    tied = [fi for fi in game if klass[fi]]
    real = [fi for fi in game if source[fi] in REAL]
    known_fn = [fi for fi in game if source[fi]]
    near = [fi for fi in game if not source[fi] and used_by[fi]]
    only_hints = [fi for fi in game if not source[fi] and not used_by[fi] and hinted[fi]]
    said = [fi for fi in game if source[fi] not in REAL and any(h.startswith("read: ") for h in hints[fi])]
    shaped = [fi for fi in game if source[fi] not in REAL and shape(fi)]
    nothing = len(game) - len(known_fn) - len(near) - len(only_hints)

    def share(fis):
        return "%d (%.1f%%, %.1f%% of the bytes)" % (len(fis), 100.0 * len(fis) / max(1, len(game)),
                                                      100.0 * sum(fsize[fi] for fi in fis) / gbytes)

    lines = [
        "executable time stamp %08X, code %d bytes at %08X" % (img.stamp, len(text), tlo),
        "bytes: %d instructions (%.1f%%), %d jump tables, %d padding, %d not reached (%.2f%%)"
        % (covered, 100.0 * covered / len(text), tabled, padded, unknown, 100.0 * unknown / len(text)),
        "decoding: %d clashes, %d undecodable starts, %d pieces joined to the function before them (%d left alone)"
        % (code.conflicts, code.bad, len(fragments) - orphan, orphan),
        "zones: the game's code to %08X, libraries to %08X, exception clean-up after" % (lib_start, eh_start),
        "functions: %d (the game's %d, libraries' %d, clean-up pieces %d)" % (
            nf, per_kind["game"], per_kind["library"], per_kind["unwind"]),
        "classes: %d names, %d with a table of virtual methods, %d tables; globals with a known class: %d pointers, "
        "%d objects; members with a known class: %d" % (len(known), len(primary), len(rtti.vtables), len(g_class),
                                                         len(o_class), len(field)),
        "the game's functions, %d bytes:" % gbytes,
        "  tied to a class or named in any way: " + share(known_fn),
        "    tied to a class: " + share(tied),
        "    with a name that says what it is (the mod's table and notes, a label, the texts it holds, a named "
        "slot, constructor, destructor, getter, a reading of its code): " + share(real),
        "      of them named by a reading of the code: surely " + share([fi for fi in game if source[fi] == "code"])
        + ", likely " + share([fi for fi in game if source[fi] == "code?"]),
        "    named only after the save field it touches: " + share([fi for fi in game if source[fi] == "field"]),
        "  no class, but every caller belongs to one class: " + share(near),
        "  none of that, hints only (texts, imports, the mod's places, what the code does): " + share(only_hints),
        "  nothing: %d (%.1f%%)" % (nothing, 100.0 * nothing / max(1, len(game))),
        "  without a telling name, but with its code's work said in words: read %d, one to three instructions %d"
        % (len(said), len(shaped)),
        "  by source of the name:",
    ]
    for k in ("mod", "notes", "notes?", "texts", "code", "code?", "slot", "field", "label", "getter", "ctor", "dtor",
              "deldtor", "vmethod", "object", "member", "shared"):
        lines.append("    %-8s %d" % (k, counts[k]))
    lines += [
        "  of those tied to a class, to a nameless one (a singleton without a table of methods): %d" % sum(
            1 for fi in game if klass[fi].startswith("Single_")),
        "check, the mod's places: %d on an instruction of a found function, %d not" % (site_ok, len(bad_sites)),
        "check, classes against the texts' labels: %d agree, %d differ" % (agree, differ),
        "check, the call rules tried where the tables of methods already give the class: %d agree, %d differ"
        % (x_agree, x_differ),
    ]
    for a, c1, c2 in differing[:30]:
        lines.append("  differ at %08X: found %s, the text says %s" % (a, c1, c2))
    for a, want, cs in x_list[:60]:
        lines.append("  differ at %08X: the tables say %s, called as %s" % (a, want, ", ".join(cs)))
    for a, what, extra in code.clash[:40]:
        lines.append("  clash at %08X: %s (%X)" % (a, what, extra))
    for va, cname in bad_sites[:20]:
        lines.append("  not on an instruction: %08X %s" % (va, cname))
    if masks:
        lines.append("%d words are replaced in everything written (names that give the story away)" % len(masks))
    with open(os.path.join(args.out, "summary.txt"), "w", encoding="utf-8") as f:
        f.write(clean("\n".join(lines)) + "\n")

    if args.cards:
        # what a reader needs to name a function: its texts, what it calls by class, who calls it
        with open(args.cards, "w", encoding="utf-8") as f:
            todo = [fi for fi in game if source[fi] not in REAL]
            todo.sort(key=lambda fi: -fsize[fi])
            for fi in todo:
                cc = collections.Counter()
                for a, t in callees[fi]:
                    ti = index.get(t)
                    if ti is not None and ti != fi:
                        cc[name[ti] if source[ti] in REAL else klass[ti] or ""] += 1
                cc.pop("", None)
                cb = collections.Counter(klass[c] for c in callers[fi] if klass[c])
                if not (hints[fi] or strings_of[fi] or imp_of[fi] or cc):
                    continue
                f.write("%08X %d bytes, %d callers, %s\n" % (starts[fi], fsize[fi], len(callers[fi]),
                                                             name[fi] or ("~" + used_by[fi] if used_by[fi] else "-")))
                if hints[fi]:
                    f.write("  H " + "; ".join(hints[fi])[:300] + "\n")
                if strings_of[fi]:
                    f.write("  S " + " | ".join(repr(x)[1:-1][:40] for x in strings_of[fi][:16]) + "\n")
                if imp_of[fi]:
                    f.write("  I " + ", ".join(x.split("!")[1] for x in imp_of[fi][:10]) + "\n")
                if cc:
                    f.write("  C " + ", ".join("%s x%d" % kv for kv in cc.most_common(8)) + "\n")
                if cb:
                    f.write("  B " + ", ".join("%s x%d" % kv for kv in cb.most_common(3)) + "\n")
    if args.read:
        want = None
        if args.read_list:
            want = set()
            for ln in open(args.read_list, encoding="utf-8"):
                if ln.strip() and not ln.startswith("#"):
                    want.add(int(ln.split()[0], 16))
        owned = collections.defaultdict(list)
        for o in range(len(text)):
            if mark[o] == 1 and owner[o] >= 0:
                owned[owner[o]].append(o)
        impcall = dict(code.imp_calls)
        impcall.update(code.imp_jumps)
        hexnum = re.compile(r"0x[0-9a-f]+")
        rsec = img.sec(".rdata")
        rlo, rhi = rsec[1], rsec[1] + rsec[2]

        def fname(fi):
            return name[fi] or "fn_%08X" % starts[fi]

        def listing(fi):
            s0 = starts[fi]
            out = []
            for o in owned[fi]:
                a = tlo + o
                ins = next(code.md.disasm_lite(bytes(text[o:o + isz[o]]), a), None)
                if ins is None:
                    continue
                _, _, mn, ops = ins
                note = []
                keep = mn in ("call", "ret", "retn")
                if a in impcall:
                    ops = imports[impcall[a]].split("!")[1]
                    keep = True
                else:
                    def put(m):
                        v = int(m.group(), 16)
                        if tlo <= v < thi:
                            if v in index:
                                return fname(index[v])
                            if owner[v - tlo] == fi:
                                return "+%X" % (v - s0)
                            return m.group()
                        if not img.in_data(v):
                            return m.group()
                        if v in data_names:
                            note.append("")
                            return data_names[v]
                        t = img.cstr(v)
                        if t is not None and len(t) >= 2:
                            note.append("")
                            return '"%s"' % repr(t)[1:-1][:48]
                        if rlo <= v < rhi and mn[0] == "f" and "[" in ops:
                            try:
                                if "qword" in ops:
                                    note.append("%.6g" % struct.unpack_from("<d", img.d, img.off(v))[0])
                                elif "dword" in ops:
                                    note.append("%.6g" % struct.unpack_from("<f", img.d, img.off(v))[0])
                            except Exception:
                                pass
                        return "g_%08X" % v
                    ops = hexnum.sub(put, ops)
                if note:
                    keep = True
                tail = " ".join(x for x in note if x)
                out.append((keep, "%X %s %s%s" % (a - s0, mn, ops, "  ; " + tail if tail else "")))
            return out

        with open(args.read, "w", encoding="utf-8") as f:
            for fi in game:
                if want is not None:
                    if starts[fi] not in want:
                        continue
                elif source[fi] in REAL:
                    continue
                rows = listing(fi)
                f.write("== %08X %d bytes%s%s\n" % (starts[fi], fsize[fi], ", class " + klass[fi] if klass[fi] else
                                                    ", used by " + used_by[fi] if used_by[fi] else "",
                                                    ", now " + name[fi] if name[fi] else ""))
                cs = collections.Counter(fname(c) for c in callers[fi])
                if cs:
                    f.write("called by %d: %s\n" % (len(cs), ", ".join(k for k, _ in cs.most_common(8))))
                if hints[fi]:
                    f.write("hints: " + "; ".join(hints[fi])[:400] + "\n")
                if len(rows) <= args.read_max:
                    for _, r in rows:
                        f.write(r + "\n")
                else:
                    head = 50
                    for _, r in rows[:head]:
                        f.write(r + "\n")
                    f.write("... outline of the other %d instructions (calls, texts, globals, numbers):\n" % (len(rows) - head))
                    last, rep, shown = None, 0, 0
                    for keep, r in rows[head:]:
                        if not keep:
                            continue
                        body = r.split(" ", 1)[1]
                        if body == last:
                            rep += 1
                            continue
                        if rep:
                            f.write("  (the same %d more times)\n" % rep)
                        if shown >= 2 * args.read_max:
                            f.write("  ... cut\n")
                            rep = 0
                            break
                        f.write(r + "\n")
                        last, rep, shown = body, 0, shown + 1
                    if rep:
                        f.write("  (the same %d more times)\n" % rep)
                f.write("\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
