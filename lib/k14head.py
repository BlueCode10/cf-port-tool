"""Decode the 2K14 hihead mesh from a png####.iff (layout found for png1307.iff).

Index buffer: chunk1 @0, u16 triangle strip.  Stream descriptors in chunk0 give:
  stream0 POSITION0 SHORT4N stride 8 (chunk0, self-relative ptr), pos = v*70 + (0,50,0)
  stream1 NORMAL/TANGENT SHORT4N, TEXCOORD0 SHORT2N, BLENDIDX UBYTE4, BLENDW UBYTE4N, stride 28 (chunk1)
  stream2 TEXCOORD2 FLOAT1 stride 4 (chunk0, baked AO)
"""
import sys, os, struct
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from iff2k import Iff


def find_streams(c0, V):
    out = {}
    for stride in (8, 28, 4):
        pat = struct.pack('<II', stride, stride * V)
        j = c0.find(pat)
        assert j >= 0, stride
        ptr = struct.unpack_from('<I', c0, j + 8)[0]
        out[stride] = (j + 8, ptr)
    return out


def load(path):
    f = Iff(path)
    c0, c1 = bytes(f.chunks[0]), bytes(f.chunks[1])
    # vertex count: stream0 record stride 8 must match a V where stride*V follows
    V = None
    for j in range(0, len(c0) - 8, 4):
        s, n = struct.unpack_from('<II', c0, j)
        if s == 8 and n % 8 == 0 and 100 < n // 8 < 65536:
            v = n // 8
            if c0.find(struct.pack('<II', 28, 28 * v)) >= 0:
                V = v
                break
    st = find_streams(c0, V)
    p_field, p_ptr = st[8]
    pos_off = p_field + (p_ptr & ~1)
    s1_off = st[28][1] & ~1
    a_field, a_ptr = st[4]
    ao_off = a_field + (a_ptr & ~1)
    raw = np.frombuffer(c0[pos_off:pos_off + V * 8], '<i2').reshape(V, 4).astype(float)
    pos = raw[:, :3] / 32767.0 * 70.0 + np.array([0.0, 50.0, 0.0])
    s1 = np.frombuffer(c1[s1_off:s1_off + V * 28], np.uint8).reshape(V, 28)
    nrm = s1[:, 0:8].copy().view('<i2').astype(float)[:, :3] / 32767.0
    uv = s1[:, 16:20].copy().view('<i2').astype(float) / 32767.0
    bw = s1[:, 24:28].astype(float) / 255.0
    ao = np.frombuffer(c0[ao_off:ao_off + V * 4], '<f4')
    # index buffer (strips and/or lists): from the mesh node (falls back to chunk1 0 .. stream1 for the stock layout)
    try:
        node = mesh_node(c0)
        ib = struct.unpack_from('<I', c0, node + 36)[0] & ~1; ni = struct.unpack_from('<I', c0, node + 32)[0]
        idx = np.frombuffer(c1[ib:ib + 2 * ni], '<u2')
        assert len(idx) == ni
    except Exception:
        idx = np.frombuffer(c1[0:s1_off], '<u2')
    return dict(f=f, V=V, pos=pos, nrm=nrm, uv=uv, bw=bw, ao=ao, strip=idx,
                pos_off=pos_off, s1_off=s1_off, ao_off=ao_off)


MATERIALS = ['headband', 'face', 'teeth', 'eye', 'eye_AO', 'lashes', 'hair']
STRIP, LIST = 5, 4


def mesh_node(c0):
    """chunk0 offset of the mesh node: a self-relative pointer to the vertex description. Around it:
    node-12 prim count, node-8 -> prim table (0x40-byte records), node+32 index count, node+36 -> index buffer."""
    c0 = bytes(c0)
    for j in range(0, len(c0) - 12, 4):
        s, n = struct.unpack_from('<II', c0, j)
        if s == 8 and n % 8 == 0 and 100 < n // 8 < 65536:
            V = n // 8
            if struct.unpack_from('<I', c0, j - 28)[0] == V and c0.find(struct.pack('<II', 28, 28 * V)) > 0:
                break
    else:
        raise ValueError('vertex description not found')
    desc = j - 28 - 12
    for k in range(0, len(c0) - 4, 4):
        if c0[k] & 1 and k + (struct.unpack_from('<i', c0, k)[0] & ~1) == desc:
            return k
    raise ValueError('mesh node not found')


def prims(c0, V):
    """Primitive records (0x40 bytes): [type, start, count, primitives, 0, minV, numV, ?, mat, mask, ...];
    type 5 = triangle strip (primitives = count - 2), 4 = triangle list (RED MC saves; primitives = count / 3).
    Returns [(start, count, minV, numV, mat, type, primitives)] read through the mesh node; falls back to the run
    of strip records whose vertex ranges tile 0..V."""
    c0 = bytes(c0)
    try:
        node = mesh_node(c0)
        n = struct.unpack_from('<I', c0, node - 12)[0]
        pt = node - 8 + (struct.unpack_from('<i', c0, node - 8)[0] & ~1)
        out = []
        for i in range(n):
            t, s, cnt, n2, z, mv, nv = struct.unpack_from('<7I', c0, pt + 0x40 * i)
            if t not in (STRIP, LIST) or n2 != (cnt - 2 if t == STRIP else cnt // 3) or mv + nv > V:
                raise ValueError('bad primitive record')
            out.append((s, cnt, mv, nv, struct.unpack_from('<I', c0, pt + 0x40 * i + 0x20)[0], t, n2))
        if 1 <= n <= 32:
            return out
    except Exception:
        pass
    out = []
    for j in range(0, len(c0) - 0x40, 4):
        if struct.unpack_from('<IIII', c0, j)[0] == 5:
            t, s, n, n2, z, mv, nv = struct.unpack_from('<7I', c0, j)
            if n2 == n - 2 and z == 0 and mv + nv <= V and s == (out[-1][1] + out[-1][2] if out else 0):
                mat = struct.unpack_from('<I', c0, j + 0x20)[0]
                out.append((j, s, n, mv, nv, mat))
                if mv + nv == V:
                    return [(s, n, mv, nv, mat, STRIP, n - 2) for _, s, n, mv, nv, mat in out]
    raise ValueError('primitive table not found')


def prim_tris(strip, prs):
    tris = []
    for s, n, mv, nv, mat, typ, _ in prs:
        seg = strip[s:s + n]
        if typ == LIST:
            for i in range(0, len(seg) - 2, 3):
                a, b, c = int(seg[i]), int(seg[i + 1]), int(seg[i + 2])
                if a != b and b != c and a != c:
                    tris.append(((a, b, c), mat))
            continue
        for i in range(len(seg) - 2):
            a, b, c = int(seg[i]), int(seg[i + 1]), int(seg[i + 2])
            if a == b or b == c or a == c:
                continue
            tris.append(((a, b, c) if i % 2 == 0 else (b, a, c), mat))
    return np.array([t for t, _ in tris]), np.array([m for _, m in tris])


def strip_to_tris(strip, V):
    tris = []
    for i in range(len(strip) - 2):
        a, b, c = int(strip[i]), int(strip[i + 1]), int(strip[i + 2])
        if a == b or b == c or a == c or max(a, b, c) >= V:
            continue
        tris.append((a, b, c) if i % 2 == 0 else (b, a, c))
    return np.array(tris)


if __name__ == '__main__':
    from PIL import Image, ImageDraw
    m = load(sys.argv[1])
    V, pos = m['V'], m['pos']
    print('V', V, 'pos@c0 %X s1@c1 %X ao@c0 %X' % (m['pos_off'], m['s1_off'], m['ao_off']))
    print('pos min', pos.min(0).round(2), 'max', pos.max(0).round(2))
    print('normal len mean %.3f std %.3f' % (np.linalg.norm(m['nrm'], axis=1).mean(), np.linalg.norm(m['nrm'], axis=1).std()))
    print('uv min', m['uv'].min(0).round(3), 'max', m['uv'].max(0).round(3))
    print('weights sum mean %.3f min %.3f max %.3f' % (m['bw'].sum(1).mean(), m['bw'].sum(1).min(), m['bw'].sum(1).max()))
    print('ao min %.3f max %.3f' % (m['ao'].min(), m['ao'].max()))
    tris = strip_to_tris(m['strip'], V)
    print('strip len', len(m['strip']), 'tris', len(tris))
    out = sys.argv[2]
    W = 512
    im = Image.new('RGB', (W * 2, W), (32, 32, 32))
    d = ImageDraw.Draw(im)
    cx, cy = (pos[:, 0].min() + pos[:, 0].max()) / 2, (pos[:, 1].min() + pos[:, 1].max()) / 2
    sc = 0.9 * W / max(np.ptp(pos[:, 0]), np.ptp(pos[:, 1]))
    for i in np.argsort(pos[:, 2]):
        x, y, z = pos[i]
        g = int(np.clip(128 + z * 6, 50, 255))
        d.point((W / 2 + (x - cx) * sc, W / 2 - (y - cy) * sc), fill=(g, g, g))
    uv = m['uv']
    for t in tris[::1]:
        pts = [(W + (uv[k, 0] * 0.5 + 0.5) * W, (uv[k, 1] * 0.5 + 0.5) * W) for k in t]
        d.line(pts + [pts[0]], fill=(90, 160, 220))
    im.save(out)
    print('preview', out)
