#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The floor plans of the pause map: the XLY layout files and the tables in DP.exe that say which plan a floor has.

    python3 tools/xly.py show SMAPF1.XLY      the parts of one layout
    python3 tools/xly.py floors DP.exe        every floor that has a plan: area, set, floor, layout, place in the world

A layout says where pieces of the pictures beside it (SMAP00.XPC, SMAP01.XPC: one DXT1 picture each, see xpc.py) lie on the
plan. Get the files out of the game's archives with dpserial.py (`extract-all OUT --ext XLY`). The format and the rule that
turns a place in the world into a pixel of the plan are in docs/technical/06-multiplayer-and-quest-editor.md, section 21.
"""
import struct
import sys

# in .data, the same in the Steam and the GOG build: per area {first floor, count}; the first record of an area; the layout's
# resource number per record; {origin x, origin z, world units per pixel} per record. Set A, then set B of the areas.
TABLES = ((0x8C5730, 0x8C5A00, 0x8C5AB8, 0x8C5B40, 33), (0x8C5898, 0x8C5CD0, 0x8C5D88, 0x8C5E38, 44))
AREAS = 0x2D


def parse(b):
    """A layout: the names of its files and pictures, its groups, parts and points."""
    def names(p):
        count, = struct.unpack_from('<I', b, p)
        p += 4
        out = []
        for _ in range(count):
            n = b[p]
            out.append(b[p + 1:p + 1 + n].split(b'\0')[0].decode('latin-1'))
            p += n + 1
        return out, p
    second, = struct.unpack_from('<I', b, 0)
    files, p = names(4)
    pictures, p = names(p)
    q = second
    count, = struct.unpack_from('<I', b, q)
    q += 16
    groups = [dict(zip(('scale_x', 'scale_y', 'x', 'y', 'turn'), struct.unpack_from('<5f', b, q + i * 0x20))) for i in range(count)]
    q += count * 0x20
    count, = struct.unpack_from('<I', b, q)
    q += 16
    parts = []
    for i in range(count):
        at = q + i * 0x50
        f = struct.unpack_from('<12f', b, at)
        file, picture, group = struct.unpack_from('<hhi', b, at + 0x30)
        sx, sy, x, y, turn = struct.unpack_from('<5f', b, at + 0x38)
        parts.append({'rect': f[0:4], 'uv': f[4:8], 'colour': f[8:12], 'file': file, 'picture': picture, 'group': group,
                      'scale': (sx, sy), 'pos': (x, y), 'turn': turn, 'shown': b[at + 0x4C]})
    q += count * 0x50
    count, = struct.unpack_from('<I', b, q)
    points = [struct.unpack_from('<4f', b, q + 16 + i * 0x10) for i in range(count)]
    return {'files': files, 'pictures': pictures, 'groups': groups, 'parts': parts, 'points': points}


def show(path):
    x = parse(open(path, 'rb').read())
    print('files', x['files'], 'pictures', x['pictures'])
    for i, g in enumerate(x['groups']):
        print('group %d: at (%.1f, %.1f), scale (%.3f, %.3f), turn %.3f' % (i, g['x'], g['y'], g['scale_x'], g['scale_y'], g['turn']))
    g = x['groups'][0] if x['groups'] else {'x': 0.0, 'y': 0.0}
    for i, p in enumerate(x['parts']):
        # where the part lies on the plan: its own place less the group's, plus its corners; a turned part turns about its place
        x0, y0 = p['pos'][0] - g['x'] + p['rect'][0], p['pos'][1] - g['y'] + p['rect'][1]
        x1, y1 = p['pos'][0] - g['x'] + p['rect'][2], p['pos'][1] - g['y'] + p['rect'][3]
        name = x['pictures'][p['picture']] if 0 <= p['picture'] < len(x['pictures']) else '-'
        print('part %2d: plan (%.0f, %.0f)-(%.0f, %.0f), %s uv (%.4f, %.4f)-(%.4f, %.4f), turn %.3f%s'
              % ((i, x0, y0, x1, y1, name) + tuple(p['uv']) + (p['turn'], '' if p['shown'] else ', hidden')))
    print('%d points' % len(x['points']))


def floors(path):
    d = open(path, 'rb').read()
    pe, = struct.unpack_from('<I', d, 0x3C)
    count, opt = struct.unpack_from('<H', d, pe + 6)[0], struct.unpack_from('<H', d, pe + 20)[0]
    base, = struct.unpack_from('<I', d, pe + 24 + 28)
    sections = [struct.unpack_from('<IIII', d, pe + 24 + opt + i * 40 + 8) for i in range(count)]

    def at(va):
        for size, start, raw_size, raw in sections:
            if base + start <= va < base + start + raw_size:
                return raw + va - base - start
        raise SystemExit('%X is not in the file' % va)
    total = 0
    for letter, (floor_table, index, layout, place, records) in zip('AB', TABLES):
        for area in range(1, AREAS):
            first, n = struct.unpack_from('<ii', d, at(floor_table + area * 8))
            k, = struct.unpack_from('<i', d, at(index + area * 4))
            if k < 0 or not 1 <= n <= 16:
                continue
            for i in range(n):
                if k + i >= records:
                    break
                number, = struct.unpack_from('<i', d, at(layout + (k + i) * 4))
                ox, oz, scale = struct.unpack_from('<3f', d, at(place + (k + i) * 12))
                print('set %s area %2d floor %2d: layout %Xh, origin (%.1f, %.1f), %.4f world units a pixel' % (letter, area, first + i, number, ox, oz, scale))
                total += 1
    print('%d floors with a plan' % total)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'show':
        show(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == 'floors':
        floors(sys.argv[2])
    else:
        sys.exit(__doc__)
