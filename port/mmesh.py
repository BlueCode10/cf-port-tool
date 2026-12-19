"""Head mesh and face skeleton of a 2K20 Mobile png####.iff.

Mesh: the same streams as 2K14 (lib/k14head.py), with 64-bit pointer fields after each (stride, size) pair:
  stream0 POSITION SHORT4N stride 8, chunk0, self-relative pointer; pos = v * 70 + (0, 50, 0)
  stream1 NORMAL/TANGENT SHORT4N, TEXCOORD0 SHORT2N, BLENDIDX UBYTE4, BLENDW UBYTE4N, stride 28, chunk1
  stream2 baked AO FLOAT1 stride 4, chunk0, self-relative pointer
  index buffer: u16 triangle strip at chunk1 0.
The mobile head keeps the 2K14 head's first 2259 vertices (headband, face, teeth, eyes, eye AO, lashes) in the same
order with the same UVs and bone weights; only the hair differs (two meshes instead of one).

Skeleton: 64-byte records (2K14: 48): +8 u32 name hash, +12 u16 parent / child, +32 world xyzw, +48 offset xyzw.
"""
import struct
import numpy as np

LID_HASH = 0x0A548FB7


def load(m):
    c0, c1 = bytes(m.chunks[0]), bytes(m.chunks[1])
    V = None
    for j in range(0, len(c0) - 8, 4):
        s, n = struct.unpack_from('<II', c0, j)
        if s == 8 and n % 8 == 0 and 100 < n // 8 < 65536 and c0.find(struct.pack('<II', 28, 28 * (n // 8))) >= 0:
            V = n // 8; break
    if V is None:
        raise ValueError('no head mesh in the mobile file')
    st = {}
    for stride in (8, 28, 4):
        j = c0.find(struct.pack('<II', stride, stride * V))
        st[stride] = (j + 8, struct.unpack_from('<Q', c0, j + 8)[0])
    pos_off = st[8][0] + (st[8][1] & ~1); s1_off = st[28][1] & ~1; ao_off = st[4][0] + (st[4][1] & ~1)
    raw = np.frombuffer(c0[pos_off:pos_off + V * 8], '<i2').reshape(V, 4)
    s1 = np.frombuffer(c1[s1_off:s1_off + V * 28], np.uint8).reshape(V, 28)
    return dict(V=V, pos_off=pos_off, s1_off=s1_off, ao_off=ao_off, raw=raw.copy(),
                pos=raw[:, :3].astype(float) / 32767 * 70 + np.array([0, 50, 0]),
                nrm=s1[:, 0:8].copy().view('<i2').astype(float)[:, :3] / 32767,
                uv=s1[:, 16:20].copy().view('<i2').astype(float) / 32767, s1=s1.copy(),
                ao=np.frombuffer(c0[ao_off:ao_off + V * 4], '<f4').copy(),
                strip=np.frombuffer(c1[0:s1_off], '<u2').copy(), prims=_try_prims(c0, V))


def _try_prims(c0, V):
    try:
        return prims(c0, V)
    except ValueError:
        return None          # ported files: parts no longer tile 0..V (unused prim, RED MC gaps)


def prims(c0, V):
    """Primitive records (0x50 bytes): [5, start, count, count-2, 0, minV, numV, ...] tiling 0..V."""
    out = []
    for j in range(0, len(c0) - 0x40, 4):
        t, s, n, n2, z, mv, nv = struct.unpack_from('<7I', c0, j)
        if t == 5 and n2 == n - 2 and z == 0 and mv + nv <= V and s == (out[-1][0] + out[-1][1] if out else 0) \
                and mv == (out[-1][2] + out[-1][3] if out else 0):
            out.append((s, n, mv, nv))
            if mv + nv == V:
                return out
    raise ValueError('mobile primitive table not found')


def bones(c0):
    b = bytes(c0); h = b.find(struct.pack('<I', LID_HASH))
    if h < 0:
        raise ValueError('face skeleton not found in the mobile file')
    r0 = h - 8
    ok = lambda o: 0 <= o and o + 64 <= len(b) and struct.unpack_from('<f', b, o + 44)[0] == 1.0 \
        and struct.unpack_from('<f', b, o + 60)[0] == 1.0
    s = r0
    while ok(s - 64):
        s -= 64
    e = r0
    while ok(e):
        e += 64
    return [dict(off=o, hash=struct.unpack_from('<I', b, o + 8)[0]) for o in range(s, e, 64)]
