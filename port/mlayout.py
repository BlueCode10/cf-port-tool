"""Textures in a 2K20 Mobile png####.iff.

Texture header (chunk0, record offset 0): format code at +0x10 (same at +0x14):
   1 = RGBA8 (bytes R,G,B,A)            hair_color
   7 = two 8-bit channels (G, A of a 2K14 DXT5nm normal map: byte0 = Y, byte1 = X)   face_normal
  15 = ETC2 RGB                          chest_color, face_occlusion
  16 = ETC2 RGBA8 (EAC alpha)            face_color

Physical layout (like 2K14, see lib/layout.py): the header VRAM table at 0xA8 lists (flags, virtual offset) pairs as
u64s: first the mesh block (flags low byte 0xBF, size = the mesh part of chunk1), then every texture's mip tail
(low byte 0x9F) in chunk1 order, then the larger levels grouped by mip index, smallest group first (low byte
0x80 + mip index). Size of an entry = flags >> 10. Virtual offsets lay each texture out as one chain (mip 0, 1, ..,
tail) from its record offset (16-byte aligned starts); the bytes are packed in table order, without padding, right
after the mesh block. Header 0x78 (chunk1 size) is the virtual end. Verified on base_SD.iff and the BLUE CODE SD /
HD ports: every texture decodes.

Texture header: byte +0xC6 = (log2(size) - 7) << 6 | 2, u16 width and height at +0xC8.
"""
import struct

TEX = 0x5C369069
NAMES = {0xAE2D486A: 'face_color', 0x1121A627: 'chest_color', 0x55FCC17E: 'face_normal',
         0x1F963CE5: 'face_occlusion', 0x835DC651: 'hair_color'}
BPP = {1: 32, 7: 16, 15: 4, 16: 8}
MESH_ENTRY = 0xA8
TABLE = 0xB8


def mesh_end(d):
    fl = struct.unpack_from('<Q', d, MESH_ENTRY)[0]
    if fl & 0xFF != 0xBF:
        raise ValueError('mesh block entry not found')
    return fl >> 10


def table(d):
    out = []; o = TABLE
    while True:
        fl, vo = struct.unpack_from('<QQ', d, o)
        if not (fl & 0xFF == 0x9F or 0x80 <= fl & 0xFF <= 0x8F) or fl >> 10 == 0:
            break
        out.append((fl, vo)); o += 16
    return out


def textures(m):
    out = []
    for crc, (t, offs, _) in m.records().items():
        if t == TEX:
            fmt = struct.unpack_from('<I', m.chunks[0], offs[0] + 0x10)[0]
            if fmt not in BPP:
                raise ValueError('unknown mobile texture format %d' % fmt)
            out.append(dict(crc=crc, name=NAMES.get(crc, '%08X' % crc), o0=offs[0], o1=offs[1], fmt=fmt))
    return sorted(out, key=lambda t: t['o1'])


def level_size(fmt, d):
    if fmt in (15, 16):
        return max(1, (d + 3) // 4) ** 2 * (8 if fmt == 15 else 16)
    return d * d * BPP[fmt] // 8


def layout(m):
    """{name: dict(fmt, w, levels={dim: (phys offset, size)}, tail=(phys offset, size, first dim))}"""
    texs = textures(m); ents = table(m.d)
    pos = mesh_end(m.d); res = {t['name']: dict(fmt=t['fmt'], levels={}, tail=None, o0=t['o0']) for t in texs}
    raw = []
    for fl, vo in ents:
        t = [t for t in texs if t['o1'] <= vo][-1]
        raw.append((t, fl, pos)); pos += fl >> 10
    if pos > len(m.chunks[1]) or any(m.chunks[1][pos:pos + 64]):
        raise ValueError('mobile texture layout does not fit this file (ends %#x, chunk1 is %#x)' % (pos, len(m.chunks[1])))
    for t, fl, p in raw:
        if fl & 0xFF != 0x9F:
            L = fl & 0x1F; r = res[t['name']]
            r.setdefault('_lv', []).append((L, p, fl >> 10))
    for t, fl, p in raw:
        r = res[t['name']]
        if fl & 0xFF == 0x9F:
            lv = r.get('_lv', [])
            n0 = lv and [x for x in lv if x[0] == 0][0][2]
            w = 0
            for d in (2048, 1024, 512, 256, 128, 64, 32, 16, 8):
                if level_size(r['fmt'], d) == n0:
                    w = d
            if not w:
                raise ValueError('cannot size texture %s' % t['name'])
            r['w'] = w
            for L, pp, n in lv:
                r['levels'][w >> L] = (pp, n)
            first = w >> (max(L for L, _, _ in lv) + 1)
            tail = sum(level_size(r['fmt'], d) for d in _dims(first))
            if tail != fl >> 10:
                raise ValueError('mip tail size mismatch for %s' % t['name'])
            r['tail'] = (p, fl >> 10, first)
    for r in res.values():
        r.pop('_lv', None)
    return res


def relayout(m, mesh_part, sizes, slack=0):
    """Rebuild chunk1 as mesh_part (bytes, the new mesh block) + zeroed textures with the given square sizes
    ({name: w}; others keep the base size). Each texture keeps its number of explicit levels (the VRAM table has a
    fixed entry count); smaller levels go to the tail. Writes the table, the record offsets and the texture headers.
    Returns layout(m) for the new file (write the pixels with it)."""
    old = layout(m); texs = textures(m); recs = m.records()
    me = len(mesh_part)
    assert me % 32 == 0
    v = me + slack; chains = []
    for t in texs:
        r = old[t['name']]; w = sizes.get(t['name'], r['w']); nexp = len(r['levels'])
        v = (v + 15) & ~15; o1 = v
        lv = []
        for L in range(nexp):
            n = level_size(t['fmt'], w >> L); lv.append((L, v, n)); v += n
        tail = sum(level_size(t['fmt'], d) for d in _dims(w >> nexp))
        chains.append((t, w, o1, lv, (v, tail))); v += tail
    vend = v
    ents = [(me << 10 | 0xBF, 0)]
    ents += [(tail << 10 | 0x9F, tv) for t, w, o1, lv, (tv, tail) in chains]
    for L in range(max(len(c[3]) for c in chains) - 1, -1, -1):
        ents += [(n << 10 | (0x80 + L), vo) for t, w, o1, lv, _ in chains for L2, vo, n in lv if L2 == L]
    old_n = len(table(m.d)) + 1
    if len(ents) != old_n:
        raise ValueError('VRAM table size changed')
    for i, (fl, vo) in enumerate(ents):
        struct.pack_into('<QQ', m.d, MESH_ENTRY + 16 * i, fl, vo)
    for t, w, o1, lv, _ in chains:
        typ, offs, hp = recs[t['crc']]
        struct.pack_into('<Q', m.d, hp + 16 + 8, o1)
        c0 = m.chunks[0]
        c0[t['o0'] + 0xC6] = ((w.bit_length() - 1 - 7) << 6) | (c0[t['o0'] + 0xC6] & 0x3F)
        struct.pack_into('<HH', c0, t['o0'] + 0xC8, w, w)
    m.chunks[1][:] = bytes(mesh_part) + bytes(vend - me)
    return layout(m)


def _dims(first):
    d = first
    while d >= 1:
        yield d; d //= 2
