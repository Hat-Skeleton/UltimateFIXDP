#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""dsc.py - decompiler and compiler for the event scripts of Deadly Premonition (UPDATA/EVENT/**/*.DSB).

A script file becomes readable source text (.dsc) and the source becomes the same file again, byte for byte.
The commands, their arguments and what they do are described in dsb_ops.json next to this file (read from the
game's own command handlers); the container format is in dsb.py.

Usage:
  python3 dsc.py d FILE.DSB [OUT.dsc] [--mes MES_ALL.MES]     decompile; with a text file the lines are quoted
  python3 dsc.py d ROOT OUTDIR [--mes MES_ALL.MES]            decompile every script under ROOT
  python3 dsc.py c FILE.dsc OUT.DSB                           compile
  python3 dsc.py check ROOT                                   decompile and compile every script: must be identical
  python3 dsc.py ops [NAME|HEX]                               the command reference, or one command

The language:
  script 900 { file: "0_0900.DSB"; group: "field"; section: "0_0900"; parent: "field"; }
  event 5 "name" {
      TestFlag(flag: 3033);
      Call(when: ifTrue, script: 3, event: 6);
      Fork(actor: Anna) {            // a block runs beside the rest, as the actor's thread
          ...
      }
      WaitFor(what: threads);
  }
  Numbers are decimal, 0x hex or real; names of values and actors may be used in place of numbers. An argument
  left out has its default (`dsc.py ops NAME` shows them). The End command that closes a block or an event is
  written by the compiler. An unknown command is Raw(op: 0x99, args: 2, data: "00 01").

Scripts are game data and are not part of this repository; extract them from your own copy with dpserial.py.
License: MIT.
"""
import glob
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dsb  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
INT = {"u8": "<B", "s8": "<b", "u16": "<H", "s16": "<h", "u32": "<I", "s32": "<i"}
ALIAS = {"flag": "u16", "var": "u16", "actor": "u16", "cond": "u16", "msg": "u32"}
BLOCK_OPS = (0x1C, 0x27, 0x41)


class Err(Exception):
    pass


# ---------------------------------------------------------------------------------------------------------
# The command table

class Op:
    def __init__(s, code, j):
        s.code, s.name, s.args, s.j = code, j["name"], j["args"], j
        s.params = j.get("params", [])
        s.variants = j.get("variants")          # {"by": param name, "cases": {"1": [params]}}
        s.block = code in BLOCK_OPS

    def layout(s, by=None):
        """The parameters; with variants, those of the given selector value follow the common ones."""
        if not s.variants:
            return s.params
        return s.params + s.variants["cases"].get(str(by), s.variants["cases"].get("*", []))


class Table:
    def __init__(s, path=None):
        j = json.load(open(path or os.path.join(HERE, "dsb_ops.json"), encoding="utf-8"))
        s.ops = {int(k, 16): Op(int(k, 16), v) for k, v in j["ops"].items()}
        s.by_name = {o.name: o for o in s.ops.values()}
        assert len(s.by_name) == len(s.ops), "two commands share a name"
        s.actors = {int(k, 16): v for k, v in j["actors"].items()}
        s.actor_id = {v: k for k, v in s.actors.items()}
        s.groups = j.get("groups", [])          # [name, first flag, flags, first variable, variables]
        s.group = {g[0]: g for g in s.groups}
        s.subs = {int(k): v for k, v in j.get("system", {}).items()}
        s.sub_id = {v["name"]: k for k, v in s.subs.items()}


VARS = {0xFFFF: "result", 0xFFFE: "local2", 0xFFFD: "local3", 0xFFFC: "local4"}
VAR_ID = {v: k for k, v in VARS.items()}


def base_type(t):
    return ALIAS.get(t, t)


def f32_text(raw):
    v = struct.unpack("<f", raw)[0]
    for n in range(1, 10):
        t = "%.*g" % (n, v)
        try:
            if struct.pack("<f", float(t)) == raw:
                break
        except (OverflowError, ValueError):
            pass
    else:
        return "bits(0x%08X)" % struct.unpack("<I", raw)[0]
    if "nan" in t or "inf" in t:
        return "bits(0x%08X)" % struct.unpack("<I", raw)[0]
    return t if ("." in t or "e" in t) else t + ".0"


def quote(b):
    """A cp932 string, or its bytes when it does not survive the way through text."""
    try:
        t = b.decode("cp932")
        if t.encode("cp932") == b and all(c >= " " or c in "\n\r\t" for c in t):
            for a, r in (("\\", "\\\\"), ('"', '\\"'), ("\n", "\\n"), ("\r", "\\r"), ("\t", "\\t")):
                t = t.replace(a, r)
            return '"' + t + '"'
    except UnicodeError:
        pass
    return 'hex("%s")' % b.hex(" ")


# ---------------------------------------------------------------------------------------------------------
# Decompiler

class Dec:
    def __init__(s, table, mes=None, names=None):
        s.t, s.mes, s.names = table, mes, names or {}      # names: (script, event) -> the event's name

    def one(s, p, b, o):
        """Reads one parameter at b[o:]. Returns (text, value, new offset)."""
        t = base_type(p["t"])
        if t in INT:
            n = struct.calcsize(INT[t])
            if o + n > len(b):
                raise Err("short")
            v = struct.unpack_from(INT[t], b, o)[0]
            return s.number(p, v), v, o + n
        if t == "f32":
            if o + 4 > len(b):
                raise Err("short")
            return f32_text(b[o:o + 4]), None, o + 4
        if t.startswith("bytes"):
            n = int(t[5:])
            if o + n > len(b):
                raise Err("short")
            r = b[o:o + n]
            return ("0" if not any(r) else 'hex("%s")' % r.hex(" ")), None, o + n
        if t in ("str8", "str16"):
            w = 1 if t == "str8" else 2
            if o + w > len(b):
                raise Err("short")
            n = int.from_bytes(b[o:o + w], "little")
            r = b[o + w:o + w + n]
            if len(r) != n:
                raise Err("short")
            if p.get("z", 1):                  # the zero is counted in the length
                if not r.endswith(b"\0") or b"\0" in r[:-1]:
                    return 'hex("%s")' % r.hex(" "), None, o + w + n
                r = r[:-1]
            return quote(r), None, o + w + n
        raise Err("type " + t)

    def number(s, p, v):
        e = p.get("e")
        if e and str(v) in e:
            return e[str(v)]
        if p["t"] == "actor":
            return s.t.actors.get(v, "0x%04X" % v)
        if p["t"] == "sub":
            return str(v)
        if (p["t"] == "msg" and v == 0xFFFFFFFF) or (p["t"] == "flag" and v == 0xFFFF):
            return "none"
        if p["t"] == "var" and v in VARS:
            return VARS[v]
        if p["t"] == "flag":
            for g in s.t.groups:
                if g[1] <= v < g[1] + g[2]:
                    return "%s[%d]" % (g[0], v - g[1])
        return str(v)

    def command(s, c):
        """Text of a command without the block, or a Raw(...)."""
        op = s.t.ops.get(c.op)
        try:
            if not op or op.args != c.grp or bool(c.fl & 1) != op.block or c.pad or c.fl & ~1:
                raise Err("header")
            out, o, sel, msgs, ref = [], 0, None, [], {}
            pend = list(op.params)
            did = False
            while pend or not did:
                if not pend:
                    did = True
                    if op.variants:
                        pend = op.layout(sel)[len(op.params):]
                    continue
                p = pend.pop(0)
                if p.get("opt") and o == len(c.prm):
                    continue
                t, v, o = s.one(p, c.prm, o)
                if c.op == 0x8F and p["n"] == "command" and v in s.t.subs:
                    t = s.t.subs[v]["name"]
                if op.variants and p["n"] == op.variants["by"]:
                    sel = v
                if p["t"] == "msg" and v not in (None, 0xFFFFFFFF):
                    msgs.append(v)
                if p["n"] in ("dsb", "event"):
                    ref[p["n"]] = v
                if t != p.get("def"):
                    out.append("%s: %s" % (p["n"], t))
            if o != len(c.prm):
                raise Err("tail")
            txt = "%s(%s)" % (op.name, ", ".join(out))
            if encode(s.t, op, parse_args(txt), txt) != c.prm:
                raise Err("not the same")
            nm = s.names.get((ref.get("dsb"), ref.get("event")))
            return txt, msgs + ([nm] if nm else [])
        except Err:
            return 'Raw(op: 0x%02X, args: %d, data: "%s")' % (c.op, c.grp, c.prm.hex(" ")), []

    def quote_mes(s, ids):
        r = []
        for i in ids:
            if isinstance(i, str):
                r.append(i)
                continue
            if not s.mes:
                continue
            x = s.mes.record(i) if i < s.mes.count else None
            if x:
                r.append(re.sub(r"\s+", " ", re.sub(r"\{[^}]*\}|<COLOUR_BACK>|<SIZE_BACK>|<MARK>", "", str(x[4]))).strip())
        return "   // " + " | ".join(r) if r else ""

    def script(s, b):
        d = dsb.parse(b)
        sec = d.secs[0]
        if (sec.id, None) not in s.names:
            s.names = dict(s.names)
            s.names.update({(sec.id, e.id): dsb.text(b, e.name) for e in sec.evs})
        q = lambda x: quote(x)
        y = d.date.hex(" ")
        L = ["script %d {" % sec.id,
             "    file: %s;" % q(d.fname.split(b"\0")[0]), "    group: %s;" % q(d.gname.split(b"\0")[0]),
             "    section: %s;" % q(dsb.cstr(b, sec.name1))]
        if sec.name2:
            L.append("    parent: %s;" % q(dsb.cstr(b, sec.name2)))
        L += ['    stamp: "%s";' % y, "}", ""]
        for e in sec.evs:
            at = []
            if e.mes != -1:
                at.append("title: %d" % e.mes)
            if e.w4:
                at.append("attr1: 0x%X" % e.w4)
            if e.w8:
                at.append("attr2: 0x%X" % e.w8)
            L.append("event %d %s%s {" % (e.id, q(dsb.cstr(b, e.name)), " (%s)" % ", ".join(at) if at else ""))
            cm, _ = dsb.walk_event(b, e.code_off)
            s.body(L, cm, 0, len(cm), 1)
            L += ["}", ""]
        return "\n".join(L)

    def body(s, L, cm, i, n, depth):
        pad = "    " * depth
        while i < n:
            off, _, c = cm[i]
            if i == n - 1 and c.op == 1 and not c.prm and not c.grp and not c.fl:
                return                       # the closing End is implied
            txt, msgs = s.command(c)
            i += 1
            if c.fl & 1:
                end = off + 8 + len(c.prm) + c.blk
                j = i
                while j < n and cm[j][0] < end:
                    j += 1
                L.append(pad + txt + " {")
                s.body(L, cm, i, j, depth + 1)
                last = cm[j - 1][2] if j > i else None
                closed = last is not None and last.op == 1 and not last.fl
                L.append(pad + ("}" if closed else "} open"))
                i = j
            else:
                L.append(pad + txt + ";" + s.quote_mes(msgs))
        if depth == 1:
            raise Err("an event without an End")


# ---------------------------------------------------------------------------------------------------------
# Compiler

TOK = re.compile(r"""\s+|//[^\n]*|/\*.*?\*/|(?P<s>"(?:\\.|[^"\\])*")|(?P<n>[-+]?(?:0[xX][0-9A-Fa-f]+|\d+\.?\d*(?:[eE][-+]?\d+)?|\.\d+))"""
                 r"""|(?P<w>[A-Za-z_][A-Za-z_0-9]*)|(?P<p>[(){};:,\[\]])""", re.S)


def tokens(text):
    out, i, line = [], 0, 1
    while i < len(text):
        m = TOK.match(text, i)
        if not m:
            raise Err("line %d: unexpected %r" % (line, text[i]))
        if m.lastgroup:
            out.append((m.lastgroup, m.group(), line))
        line += m.group().count("\n")
        i = m.end()
    out.append(("e", "end of the file", line))
    return out


def unquote(t):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "r": "\r", "t": "\t"}.get(m.group(1), m.group(1)), t[1:-1])


class Par:
    def __init__(s, text):
        s.k, s.i = tokens(text), 0

    def peek(s):
        return s.k[s.i][1]

    def next(s, want=None, kind=None):
        k = s.k[s.i]
        if (want and k[1] != want) or (kind and k[0] != kind):
            raise Err("line %d: %s expected, found %s" % (k[2], want or {"w": "a name", "n": "a number", "s": "a string"}[kind], k[1]))
        s.i += 1
        return k

    def value(s):
        k = s.next()
        if k[0] == "s":
            return ("s", unquote(k[1]).encode("cp932"))
        if k[0] == "n":
            return ("n", k[1])
        if k[0] == "w":
            if k[1] in ("hex", "bits") and s.peek() == "(":
                s.next("(")
                v = s.next()
                s.next(")")
                return ("h", bytes.fromhex(unquote(v[1]))) if k[1] == "hex" else ("b", int(v[1], 0))
            if s.peek() == "[":
                s.next("[")
                v = s.next(kind="n")
                s.next("]")
                return ("i", (k[1], int(v[1], 0)))
            return ("w", k[1])
        raise Err("line %d: a value expected, found %s" % (k[2], k[1]))

    def args(s):
        a = {}
        s.next("(")
        while s.peek() != ")":
            n = s.next(kind="w")
            s.next(":")
            if n[1] in a:
                raise Err("line %d: %s given twice" % (n[2], n[1]))
            a[n[1]] = s.value()
            if s.peek() != ")":
                s.next(",")
        s.next(")")
        return a


def parse_args(txt):
    p = Par(txt)
    p.next(kind="w")
    return p.args()


def to_int(table, p, v):
    k, x = v
    if k == "i":
        g = table.group.get(x[0])
        if p["t"] != "flag" or not g or not 0 <= x[1] < g[2]:
            raise Err("%s: no flag %s[%d]" % (p["n"], x[0], x[1]))
        return g[1] + x[1]
    if k == "w":
        for num, nm in (p.get("e") or {}).items():
            if nm == x:
                return int(num)
        if p["t"] == "actor" and x in table.actor_id:
            return table.actor_id[x]
        if p["n"] == "command" and x in table.sub_id:
            return table.sub_id[x]
        if x == "none" and p["t"] in ("msg", "flag"):
            return 0xFFFFFFFF if p["t"] == "msg" else 0xFFFF
        if p["t"] == "var" and x in VAR_ID:
            return VAR_ID[x]
        raise Err("%s: unknown value %s" % (p["n"], x))
    if k != "n":
        raise Err("%s: a number expected" % p["n"])
    try:
        return int(x, 0)
    except ValueError:
        raise Err("%s: a whole number expected, found %s" % (p["n"], x))


def encode_one(table, p, v):
    t = base_type(p["t"])
    if t in INT:
        n = to_int(table, p, v)
        size = struct.calcsize(INT[t])
        lo, hi = (-(1 << (8 * size - 1)), (1 << 8 * size) - 1)
        if not lo <= n <= hi:
            raise Err("%s: %d does not fit" % (p["n"], n))
        return (n & hi).to_bytes(size, "little")
    if t == "f32":
        return struct.pack("<I", v[1]) if v[0] == "b" else struct.pack("<f", float(v[1]))
    if t.startswith("bytes"):
        n = int(t[5:])
        r = v[1] if v[0] == "h" else bytes(n) if v == ("n", "0") else None
        if r is None or len(r) != n:
            raise Err("%s: hex of %d bytes expected" % (p["n"], n))
        return r
    if v[0] not in "sh":
        raise Err("%s: a string expected" % p["n"])
    r = v[1] + (b"\0" if v[0] == "s" and p.get("z", 1) else b"")
    return len(r).to_bytes(1 if t == "str8" else 2, "little") + r


def encode(table, op, a, where):
    a = dict(a)
    out = b""
    sel = None

    def run(params):
        nonlocal out, sel
        for p in params:
            if p["n"] in a:
                v = a.pop(p["n"])
            elif p.get("opt"):
                continue
            elif "def" in p:
                v = Par(p["def"]).value()
            else:
                raise Err("%s: %s is missing" % (op.name, p["n"]))
            r = encode_one(table, p, v)
            if op.variants and p["n"] == op.variants["by"]:
                sel = int.from_bytes(r, "little", signed=base_type(p["t"])[0] == "s")
            out += r
    run(op.params)
    if op.variants:
        run(op.layout(sel)[len(op.params):])
    if a:
        raise Err("%s: no argument named %s" % (op.name, ", ".join(a)))
    return out


END = dsb.Cmd(0, 1, 0, 0, 0, b"")


class Comp:
    def __init__(s, table):
        s.t = table

    def block(s, p):
        """The commands between { and }, with the closing End."""
        p.next("{")
        out = []
        while p.peek() != "}":
            k = p.next(kind="w")
            try:
                a = p.args()
                if k[1] == "Raw":
                    c = dsb.Cmd(0, to_int(s.t, {"n": "op", "t": "u8"}, a["op"]), to_int(s.t, {"n": "args", "t": "u8"}, a["args"]), 0, 0,
                                bytes.fromhex(a["data"][1].decode()))
                    blk = c.op in BLOCK_OPS
                else:
                    op = s.t.by_name.get(k[1])
                    if not op:
                        raise Err("no command named " + k[1])
                    c = dsb.Cmd(0, op.code, op.args, 0, 0, encode(s.t, op, a, k[1]))
                    blk = op.block
            except (Err, KeyError, UnicodeError, ValueError) as ex:
                m = str(ex)
                raise Err(m if m.startswith("line") else "line %d: %s" % (k[2], m))
            out.append(c)
            if blk:
                inner = s.block(p)
                if p.peek() == "open":
                    p.next()
                    inner.pop()
                c.fl = 1
                c.blk = sum(8 + len(x.prm) for x in inner)
                if c.blk > 0xFFFF:
                    raise Err("line %d: the block is too long (%d bytes)" % (k[2], c.blk))
                out += inner
            else:
                p.next(";")
        p.next("}")
        return out + [END]

    def script(s, text):
        p = Par(text)
        p.next("script")
        no = int(p.next(kind="n")[1], 0)
        h = {}
        p.next("{")
        while p.peek() != "}":
            n = p.next(kind="w")
            p.next(":")
            h[n[1]] = p.value()[1]
            p.next(";")
        p.next("}")
        evs = []
        while p.peek() == "event":
            line = p.next()[2]
            eid = int(p.next(kind="n")[1], 0)
            name = p.value()[1]
            at = p.args() if p.peek() == "(" else {}
            if any(e[0] == eid for e in evs):
                raise Err("line %d: event %d twice" % (line, eid))
            evs.append((eid, name, s.block(p), at))
        p.next("end of the file")
        fname = h.get("file", b"0_%04d.DSB" % no)
        group = h.get("group", b"")
        b = bytearray(dsb.build_new(no, fname, group, h.get("section", b""), h.get("parent"), [e[:3] for e in evs]))
        if "stamp" in h:
            b[0x28:0x30] = bytes.fromhex(h["stamp"].decode())
        for i, e in enumerate(evs):
            o = 0xA0 + i * 0x20
            g = lambda n, d: int(e[3].get(n, ("n", str(d)))[1], 0)
            struct.pack_into("<II", b, o + 4, g("attr1", 0), g("attr2", 0))
            struct.pack_into("<i", b, o + 0x14, g("title", -1))
        return bytes(b)


# ---------------------------------------------------------------------------------------------------------
# Command line

def show_op(t, o):
    print("%s  (opcode %02X, %d arguments)  [%s, %s]" % (o.name, o.code, o.args, o.j.get("conf", "?"), o.j.get("addr", "")))
    if o.j.get("does"):
        print("  " + o.j["does"])

    def rows(ps, pad):
        for p in ps:
            print("%s%-14s %-7s%s %s%s" % (pad, p["n"], p["t"], " = " + p["def"] if "def" in p else "", p.get("d", ""),
                                            "  {" + ", ".join("%s %s" % x for x in p["e"].items()) + "}" if p.get("e") else ""))
    rows(o.params, "    ")
    if o.variants:
        for k, v in o.variants["cases"].items():
            print("    when %s is %s:" % (o.variants["by"], k))
            rows(v, "        ")
    if o.code == 0x8F:
        for k, v in sorted(t.subs.items()):
            print("    %5d %-28s %s%s" % (k, v["name"], v.get("does", ""), "  -> " + v["result"] if v.get("result") else ""))


def main(argv):
    mes = None
    if "--mes" in argv:
        i = argv.index("--mes")
        import mes as M
        mes = M.Mes(argv[i + 1])
        del argv[i:i + 2]
    if len(argv) < 2 or (argv[1] != "ops" and len(argv) < 3):
        print(__doc__)
        return 2
    t = Table()
    mode = argv[1]
    if mode == "ops":
        for o in t.ops.values():
            if len(argv) < 3 or argv[2].lower() in (o.name.lower(), "%02x" % o.code):
                show_op(t, o)
    elif mode == "d" and os.path.isdir(argv[2]):
        n, names = 0, {}
        for f in dsb.all_files(argv[2]):
            b = open(f, "rb").read()
            if dsb.is_script(b):
                d = dsb.parse(b)
                names.update({(d.secs[0].id, e.id): dsb.text(b, e.name) for e in d.secs[0].evs})
        for f in dsb.all_files(argv[2]):
            b = open(f, "rb").read()
            if dsb.is_script(b):
                o = os.path.join(argv[3], os.path.splitext(os.path.relpath(f, argv[2]))[0] + ".dsc")
                os.makedirs(os.path.dirname(o), exist_ok=True)
                open(o, "w", encoding="utf-8").write(Dec(t, mes, names).script(b))
                n += 1
        print("%d scripts" % n)
    elif mode == "d":
        s = Dec(t, mes).script(open(argv[2], "rb").read())
        if len(argv) > 3:
            open(argv[3], "w", encoding="utf-8").write(s)
        else:
            print(s)
    elif mode == "c" and len(argv) > 3:
        b = Comp(t).script(open(argv[2], encoding="utf-8").read())
        dsb.parse(b)
        open(argv[3], "wb").write(b)
        print("%d bytes" % len(b))
    elif mode == "check":
        ok = bad = raw = cmds = 0
        rawops = {}
        for f in dsb.all_files(argv[2]):
            b = open(f, "rb").read()
            if not dsb.is_script(b):
                continue
            s = Dec(t).script(b)
            for m in re.finditer(r"^\s+Raw\(op: (0x\w\w)", s, re.M):
                rawops[m.group(1)] = rawops.get(m.group(1), 0) + 1
            cmds += len(dsb.parse(b).cmds)
            if Comp(t).script(s) == b:
                ok += 1
            else:
                bad += 1
                print("DIFFERS", f)
        print("%d scripts identical, %d not; %d commands, %d of them raw %s" % (ok, bad, cmds, sum(rawops.values()), rawops or ""))
        return 1 if bad else 0
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Err as ex:
        print("error: %s" % ex)
        sys.exit(1)
    except BrokenPipeError:
        sys.stderr.close()
