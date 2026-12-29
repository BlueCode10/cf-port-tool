"""Port an NBA 2K14 PC cyberface (png####.iff) to NBA 2K20 Mobile, the way CF Port Tool (Android) does it.

The output is the tool's 2K20 Mobile base head (base/base_SD.iff, taken from the APK) with:
  - the 2K14 head's whole mesh (every vertex, the strip index buffer, the 28-byte vertex stream, baked AO) appended
    to the chunks and the stream / index / primitive records pointed at it. The mobile vertex format is the same
    as 2K14's, so the buffers are copied as they are. The base's second hair primitive gets 16 degenerate indices.
  - the textures decoded from the 2K14 file and re-encoded in the mobile formats (ETC2 RGBA, ETC2, RG8, RGBA8) at
    SD or HD sizes, with mips, in the mobile VRAM layout.
  - the face skeleton stays the mobile base's: the 2K14 face bones sit 2-3 units off the mobile bind pose around
    the brows, lids and cheeks and pull the face out of shape in game (checked on png4502, 2026-11-26).
  - the colour multipliers in the face_color / chest_color texture headers replaced: base_SD's are its own player's
    skin colour and made every ported face dark and red (see set_skin, checked in game on png7706, 2026-12-19).
Checked against the BLUE CODE png19337 SD / HD 2K20 ports of the same 2K14 file: same chunk0 (base + changed
records), same buffers and the same texture layout.
"""
import os, sys, struct, tempfile
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(1, os.path.join(os.path.dirname(HERE), 'lib'))
import etcpak                       # noqa: E402
import texture2ddecoder as t2d     # noqa: E402
import k14head, layout, lockfmt, face_bones     # noqa: E402  (2K14 readers from the Cyberface Converter / Compressor)
from iff64 import Iff64             # noqa: E402
import mlayout, mmesh               # noqa: E402

# in the built exe the data files sit in _internal (sys._MEIPASS), where this module also reports itself
BASE = os.path.join(getattr(sys, '_MEIPASS', os.path.dirname(HERE)), 'base', 'base_SD.iff')
K14_MAGIC = bytes.fromhex('94EF3BFF')
# texture sizes of the two BLUE CODE variants
SIZES = {'SD': dict(face_color=256, chest_color=512, face_normal=256, face_occlusion=128, hair_color=128),
         'HD': dict(face_color=512, chest_color=512, face_normal=512, face_occlusion=256, hair_color=512)}
FMT_NAME = {1: 'RGBA8', 7: 'RG8', 15: 'ETC2', 16: 'ETC2 RGBA'}
K14_MATS = [0, 1, 2, 2, 2, 2, 3, 3, 4, 5, 2, 2]      # headband, face, teeth x4, eyes x2, eye AO, lashes, teeth x2

# base_SD.iff records (chunk0 offsets); checked against the file in check_base()
IDX_COUNT, IDX_PTR = 0x510, 0x518
VCOUNT = 0x13D84
POS_DESC, S1_DESC, AO_DESC = 0x13DB0, 0x13DD0, 0x13DF0
PRIM0, PRIM_STRIDE, NPRIM = 0x13750, 0x50, 14
BASE_V, BASE_MESH_END = 6119, 0x8C3E0
DUMMY = 16
VIRT_SLACK = 0x62B00       # the ports start the textures' virtual offsets this far after the mesh block (every sample)
# face_color alpha: the mobile ports put a levels curve on the 2K14 alpha (the skin / hair mask). Fitted on the
# BLUE CODE Ayo Dosunmu and LaMelo Ball ports (each predicts the other within 2 levels); their RGB changes were
# per-player grading, so colours are kept as they are.
ALPHA_KNOTS = [(0, 0), (104, 0), (112, 4), (120, 14), (128, 28), (136, 38), (144, 70), (152, 98), (160, 122),
               (168, 143), (176, 164), (184, 174), (192, 190), (200, 200), (208, 207), (255, 255)]
ALPHA_LUT = np.round(np.interp(np.arange(256), *zip(*ALPHA_KNOTS))).astype(np.uint8)

# lid bones of every 2K14 head (id: world position); the converter's new eyelids move the upper two, see lower_lids
UPPER_LIDS = {48: (-3.107, 68.393, 11.536), 50: (3.179, 68.476, 11.4)}
LOWER_LIDS = {49: (-3.057, 67.903, 11.659), 51: (3.143, 68.069, 11.352)}

# texture header: 4 floats colour multiplier (linear light), then their reciprocals. 2K14 heads: always 1.
TEX_MUL = 0x40
FACE_MUL, ARM_MUL = 0.60, 0.56          # grey levels approved in game; 1.0 would clip under the game's lighting


def _al(n, a):
    return (n + a - 1) & ~(a - 1)


# ------------------------------------------------------------------ 2K14 input
def read_k14(path, log=print):
    d = open(path, 'rb').read()
    name = os.path.basename(path)
    if d[:4] != K14_MAGIC:
        raise ValueError('%s is not a 2K .iff file' % name)
    if struct.unpack_from('<I', d, 4)[0] == 0x310 and d[0x310:0x314] == b'ZLIB':
        raise ValueError('%s is already a 2K20 Mobile file (pick a 2K14 PC png####.iff)' % name)
    tmp = None
    if lockfmt.is_marked(d):
        try:
            d = lockfmt.unlock(d)[0]
        except Exception as e:
            raise ValueError('%s: unknown locked header layout (%s)' % (name, e))
        fd, tmp = tempfile.mkstemp(suffix='.iff'); os.close(fd)
        with open(tmp, 'wb') as fh:
            fh.write(d)
        log('%s is locked (NBA2KHUB / RED MC mark): read as is, the file is not changed' % name)
    try:
        m = k14head.load(tmp or path)
        m['prims'] = k14head.prims(bytes(m['f'].chunks[0]), m['V'])
    except Exception:
        raise ValueError('%s has no 2K14 head mesh (pick a player head, png####.iff)' % name)
    finally:
        if tmp:
            os.remove(tmp)
    f = m['f']
    m['s1_bytes'] = bytes(f.chunks[1][m['s1_off']:m['s1_off'] + m['V'] * 28])
    m['pos_bytes'] = bytes(f.chunks[0][m['pos_off']:m['pos_off'] + m['V'] * 8])
    m['ao_bytes'] = bytes(f.chunks[0][m['ao_off']:m['ao_off'] + m['V'] * 4])
    return m


def lower_lids(m, log=print):
    """Heads made with the Cyberface Converter's new eyelids (2026-12-20) store the upper lid skin raised, with the two
    upper lid bones moved up and back to match: the game puts those bones at its own place, which brings the lids down.
    The port keeps the mobile skeleton, so the lids would stay up (wide, staring eyes). Take the raise out again: each
    vertex goes back by its lid-bone weight x the bone's move. Only heads with exactly that bone move are touched."""
    c0 = bytes(m['f'].chunks[0])
    try:
        recs = face_bones.read(c0)
        move = {b: recs[b]['world'] - np.array(w) for b, w in UPPER_LIDS.items()}
        low = max(np.abs(recs[b]['world'] - np.array(w)).max() for b, w in LOWER_LIDS.items())
    except (ValueError, IndexError):
        return 0                                                   # no such skeleton: nothing to undo
    # the converter's raise moves the upper lid bones only, and never sideways
    if low > 0.002 or any(abs(d[0]) > 0.002 or np.linalg.norm(d) < 0.05 for d in move.values()):
        return 0
    node = k14head.mesh_node(c0); pt = node - 8 + (struct.unpack_from('<i', c0, node - 8)[0] & ~1)
    s1 = np.frombuffer(m['s1_bytes'], np.uint8).reshape(-1, 28); D = np.zeros((m['V'], 3))
    for i, p in enumerate(m['prims']):
        mv, nv = p[2], p[3]; pal = face_bones.palette(c0, pt + 0x40 * i)
        ids = np.array(pal + [0] * (256 - len(pal)))[s1[mv:mv + nv, 20:24]]
        for b, d in move.items():
            D[mv:mv + nv] += (s1[mv:mv + nv, 24:28] / 255.0 * (ids == b)).sum(1)[:, None] * d
    hit = np.abs(D).max(1) > 0; pos = np.frombuffer(m['pos_bytes'], '<i2').reshape(-1, 4).copy()
    pos[hit, :3] = np.round(pos[hit, :3] - D[hit] / 70.0 * 32767).clip(-32767, 32767)
    m['pos_bytes'] = pos.astype('<i2').tobytes()
    log('Eyelids: raised upper lids put back to their normal height (%d vertices)' % hit.sum())
    return int(hit.sum())


def fix_blocks(raw, dxt5):
    """Colour blocks with endpoints c0 <= c1, rewritten so the decoder reads them right. Returns (bytes, texels saved from
    turning black). DXT5 always blends four colours, but texture2ddecoder uses DXT1's rule (index 3 = black) there too.
    In DXT1 the rule is right, except for encoders that never use the three-colour mode (no c0 < c1 block anywhere) yet
    leave stray index 3 texels in flat blocks (c0 == c1): black dots on skin. Those become the block's own colour."""
    b = np.frombuffer(raw, np.uint8).reshape(-1, 16 if dxt5 else 8).copy()
    c = b[:, -8:-4].copy().view('<u2'); ix = b[:, -4:].copy().view('<u4')[:, 0]
    low = c[:, 0] < c[:, 1]; flat = c[:, 0] == c[:, 1]
    if not dxt5 and low.any():
        return raw, 0
    three = ix & (ix >> 1) & 0x55555555                              # one bit per texel with index 3
    n = int(np.unpackbits(three[low | flat].view(np.uint8)).sum())
    if not low.any() and not n:
        return raw, 0
    b[low, -8:-4] = c[low][:, ::-1].copy().view(np.uint8).reshape(-1, 4)   # swap the endpoints ...
    b[low, -4:] = (ix[low] ^ np.uint32(0x55555555)).view(np.uint8).reshape(-1, 4)   # ... and indices 0-1, 2-3
    b[flat, -4:] = 0
    return b.tobytes(), n


def k14_texture(f, name, log=None):
    """top level of a 2K14 texture as an RGBA uint8 array"""
    t = [t for t in layout.textures(f) if t['name'] == name]
    if not t:
        raise ValueError('the 2K14 file has no %s texture' % name)
    t = t[0]; w, h = t['w'], t['h']; raw = layout.read_level(f, name, t['fmt'], w, h)
    if t['fmt'] == 'ARGB':
        px = raw
    else:
        raw, n = fix_blocks(raw, t['fmt'] == 'DXT5')
        if n and log and t['fmt'] == 'DXT1':
            log('Texture %s: %d stray black dots in the 2K14 file filled with the color around them' % (name, n))
        px = (t2d.decode_bc1 if t['fmt'] == 'DXT1' else t2d.decode_bc3)(raw, w, h)
    a = np.frombuffer(px, np.uint8).reshape(h, w, 4)[:, :, [2, 1, 0, 3]]      # BGRA -> RGBA
    return np.ascontiguousarray(a), w if w == h else '%dx%d' % (w, h)


# ------------------------------------------------------------------ base
def check_base(m):
    c0 = m.chunks[0]; u = lambda o: struct.unpack_from('<I', c0, o)[0]; q = lambda o: struct.unpack_from('<Q', c0, o)[0]
    ok = (u(VCOUNT) == BASE_V and u(POS_DESC) == 8 and u(POS_DESC + 4) == 8 * BASE_V and u(S1_DESC) == 28
          and u(S1_DESC + 4) == 28 * BASE_V and u(AO_DESC) == 4 and u(AO_DESC + 4) == 4 * BASE_V
          and q(IDX_PTR) & 1 and u(PRIM0) == 5 and u(PRIM0 + PRIM_STRIDE * (NPRIM - 1)) == 5
          and mlayout.mesh_end(m.d) == BASE_MESH_END)
    if not ok:
        raise ValueError('the mobile base head (base_SD.iff) is not the expected file')


# ------------------------------------------------------------------ mesh
def join_hair(k, log):
    """The mobile head has two hair parts; 2K14 heads can have more (Anthony Davis USA: 3). The third and later ones are
    joined to the second: same material and bones, and the same triangles in the same order. Others are left as they are."""
    pr = k['prims']; extra = pr[NPRIM - 1:]
    if len(pr) <= NPRIM or any(p[4] != 6 for p in extra):
        return
    c0 = bytes(k['f'].chunks[0]); node = k14head.mesh_node(c0); pt = node - 8 + (struct.unpack_from('<i', c0, node - 8)[0] & ~1)
    pals = [face_bones.palette(c0, pt + 0x40 * i) for i in range(NPRIM - 1, len(pr))]
    if any(p != pals[0] for p in pals):
        raise ValueError('the 2K14 head has %d hair parts on different bones; 2K20 Mobile holds 2' % (len(pr) - 12))
    strip = np.asarray(k['strip'], np.uint16); parts = [strip[p[0]:p[0] + p[1]] for p in extra]; typ = extra[0][5]
    if any(p[5] != typ for p in extra):
        raise ValueError('the 2K14 head mixes strip and list hair parts; 2K20 Mobile holds 2 hair parts')
    out = parts[0]
    for p in parts[1:]:                            # strips: repeated indices draw nothing; an even start keeps the winding
        gap = [out[-1], p[0]] + [p[0]] * (len(out) & 1) if typ == k14head.STRIP else []
        out = np.concatenate([out, np.array(gap, np.uint16), p])
    lo = min(p[2] for p in extra); hi = max(p[2] + p[3] for p in extra)
    n2 = len(out) - 2 if typ == k14head.STRIP else len(out) // 3
    rest = max(p[0] + p[1] for p in pr[:NPRIM - 1])              # the parts before end here: the joined one follows
    k['strip'] = np.concatenate([strip[:rest], out])
    k['prims'] = pr[:NPRIM - 1] + [(rest, len(out), lo, hi - lo, 6, typ, n2)]
    log('Hair: %d parts joined into 2 (2K20 Mobile holds 2)' % (len(pr) - 12))


def port_mesh(k, m, log):
    V = k['V']
    if V > 65535:
        raise ValueError('the 2K14 head has %d vertices; 2K20 Mobile index buffers hold at most 65535' % V)
    pr = k['prims']
    mats = [p[4] for p in pr]
    if len(pr) < 12 or mats[:12] != K14_MATS or any(mt != 6 for mt in mats[12:]) or len(pr) > NPRIM:
        raise ValueError('unexpected 2K14 head parts (materials %s)' % mats)
    c0, c1 = m.chunks
    strip = np.asarray(k['strip'], np.uint16)
    # chunk0: + positions + AO
    p0 = _al(len(c0), 16); c0 += bytes(p0 - len(c0)) + k['pos_bytes']
    a0 = len(c0); c0 += k['ao_bytes']; c0 += bytes(_al(len(c0), 16) - len(c0))
    # chunk1: base mesh data + index buffer (+ degenerate indices for the unused prim) + vertex stream
    mesh = bytearray(c1[:BASE_MESH_END])
    ib = len(mesh); idx = np.concatenate([strip, np.full(DUMMY, strip[-1], np.uint16)])
    mesh += idx.astype('<u2').tobytes(); mesh += bytes(_al(len(mesh), 32) - len(mesh))
    s1 = len(mesh); mesh += k['s1_bytes']; mesh += bytes(_al(len(mesh), 32) - len(mesh))
    # records
    struct.pack_into('<I', c0, IDX_COUNT, len(idx)); struct.pack_into('<Q', c0, IDX_PTR, ib | 1)
    struct.pack_into('<I', c0, VCOUNT, V)
    struct.pack_into('<IIQ', c0, POS_DESC, 8, 8 * V, (p0 - (POS_DESC + 8)) | 1)
    struct.pack_into('<IIQ', c0, S1_DESC, 28, 28 * V, s1 | 1)
    struct.pack_into('<IIQ', c0, AO_DESC, 4, 4 * V, (a0 - (AO_DESC + 8)) | 1)
    for i in range(NPRIM):
        o = PRIM0 + PRIM_STRIDE * i
        if i < len(pr):                          # strip (5) or list (4: RED MC saves), as in the 2K14 file
            s, n, mv, nv, _, typ, n2 = pr[i]
            struct.pack_into('<IIII', c0, o, typ, s, n, n2); struct.pack_into('<II', c0, o + 0x14, mv, nv)
        else:                                    # unused hair slot: 16 degenerate indices, draws nothing
            struct.pack_into('<IIII', c0, o, 5, len(strip), DUMMY, DUMMY - 2)
    lists = sum(1 for p in pr if p[5] == k14head.LIST)
    log('Mesh: %d vertices, %d indices, %d parts (%s hair%s)'
        % (V, len(strip), len(pr), ('no', 'with', 'two-part')[len(pr) - 12],
           ', %d as triangle list' % lists if lists else ''))
    return bytes(mesh)


# ------------------------------------------------------------------ textures
def encode_level(fmt, a):
    d = a.shape[0]
    if fmt == 1:
        return a.tobytes()
    if fmt == 7:
        return np.ascontiguousarray(a[:, :, [3, 1]]).tobytes()        # A (X), G (Y): the 2K14 DXT5nm channels
    if d < 4:                                                         # ETC works on 4x4 blocks
        a = np.asarray(Image.fromarray(a, 'RGBA').resize((4, 4), Image.NEAREST))
    data = np.ascontiguousarray(a).tobytes(); w = max(4, d)
    return etcpak.compress_etc2_rgba(data, w, w) if fmt == 16 else etcpak.compress_etc2_rgb(data, w, w)


def resize(a, w, how, cutout=False, how_rgb=None):
    """Resize RGBA. Pillow weights the colours of an RGBA image by alpha, which blackens them where alpha is 0 and leaves
    coloured specks where it is low. Only hair_color's alpha is opacity (cutout): there the weighting keeps the hidden
    background off the strands, so it is kept, in float and with a small floor. Elsewhere alpha is a mask or a normal.
    how_rgb: another filter for the colours. LANCZOS weights go negative, which leaves bright dots beside the strands."""
    ch = lambda x, h=how_rgb or how: np.asarray(Image.fromarray(x.astype(np.float32), 'F').resize((w, w), h))
    al = ch(a[:, :, 3], how)
    if cutout:
        wt = a[:, :, 3].astype(np.float32) + 1.0; den = np.maximum(ch(wt), 0.5)
        rgb = [ch(a[:, :, i] * wt) / den for i in range(3)]
    else:
        rgb = [ch(a[:, :, i]) for i in range(3)]
    return np.ascontiguousarray(np.stack(rgb + [al], 2).round().clip(0, 255).astype(np.uint8))


def write_texture(m, lay, name, rgba):
    r = lay[name]; fmt = r['fmt']; w = r['w']; c1 = m.chunks[1]
    cur = np.ascontiguousarray(rgba); cutout = name == 'hair_color'
    if cur.shape[:2] != (w, w):                  # wide / tall ones become square: UVs are fractions, so they still fit
        wide = cur.shape[0] != cur.shape[1]
        cur = resize(cur, w, Image.LANCZOS if max(cur.shape[:2]) > w else Image.BICUBIC, cutout,
                     Image.HAMMING if wide and cutout else None)
    tail_p, tail_n, _ = r['tail']; tail = bytearray(); d = w
    while d >= 1:
        data = encode_level(fmt, cur)
        assert len(data) == mlayout.level_size(fmt, d), (name, d, len(data))
        if d in r['levels']:
            p, n = r['levels'][d]; assert n == len(data); c1[p:p + n] = data
        else:
            tail += data
        d //= 2
        if d:
            cur = resize(cur, d, Image.BOX, cutout)
    assert len(tail) == tail_n, (name, len(tail), tail_n)
    c1[tail_p:tail_p + tail_n] = tail


def repair_maps(name, a):
    """Blank shading maps some 2K14 files carry: a flat occlusion map shades the whole face, a constant normal channel
    tilts its lighting. Maps with real detail are returned as they are. Returns (rgba, note)."""
    if name == 'face_occlusion' and a[:, :, :3].std(axis=(0, 1)).max() < 2 and a[:, :, :3].mean() < 250:
        a = a.copy(); a[:, :, :3] = 255
        return a, ', flat map set to white'
    if name == 'face_normal' and min(a[:, :, 3].std(), a[:, :, 1].std()) < 0.5:
        a = a.copy()
        for c in (3, 1):
            a[:, :, c] = (a[:, :, c].astype(int) - int(np.median(a[:, :, c])) + 127).clip(0, 255)
        return a, ', blank channel re-centred'
    return a, ''


def _skin(a, boxes, alpha=False):
    """median skin colour (linear light) of boxes given in 512ths of the texture"""
    z, zx = a.shape[0] / 512, a.shape[1] / 512
    px = np.concatenate([a[int(y0 * z):int(y1 * z), int(x0 * zx):int(x1 * zx)].reshape(-1, 4)
                         for x0, y0, x1, y1 in boxes])
    if alpha:
        px = px[px[:, 3] > 250]                                   # skin only: no hair, brows or beard
    if len(px) < 100:
        return None
    c = np.median(px[:, :3], axis=0) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def arm_multiplier(face, chest):
    """ARM_MUL with its hue moved half way from the arm texture's skin to the face texture's, at equal luminance"""
    f = _skin(face, [(230, 85, 280, 120)], True)                  # forehead; cheeks when hair covers it
    if f is None:
        f = _skin(face, [(140, 230, 200, 300), (310, 230, 370, 300)], True)
    c = _skin(chest, [(20, 100, 110, 350)])                       # one arm
    if f is None or c is None or min(f.min(), c.min()) < 0.004:
        return np.full(3, ARM_MUL)
    r = np.sqrt((f / f[0]) / (c / c[0])).clip(0.83, 1.21)
    return r * ARM_MUL / float(r @ (0.2126, 0.7152, 0.0722))


def set_skin(m, lay, face, chest, log):
    arm = arm_multiplier(face, chest)
    for name, v in (('face_color', np.full(3, FACE_MUL)), ('chest_color', arm)):
        struct.pack_into('<8f', m.chunks[0], lay[name]['o0'] + TEX_MUL, *v, 1.0, *(1 / v), 1.0)
    log('Skin color: base player tint removed (face %.2f, arms %.2f / %.2f / %.2f)' % (FACE_MUL, *arm))


# ------------------------------------------------------------------ main entry
def port(src, dst, quality='SD', mobile_alpha=True, log=print):
    log('Reading %s' % os.path.basename(src))
    k = read_k14(src, log)
    lower_lids(k, log); join_hair(k, log)
    m = Iff64(BASE); check_base(m)
    mesh = port_mesh(k, m, log)
    lay = mlayout.relayout(m, mesh, SIZES[quality], VIRT_SLACK)
    f = k['f']; src_tex = {}
    for name in ('face_color', 'chest_color', 'face_normal', 'face_occlusion', 'hair_color'):
        a, w = k14_texture(f, name, log)
        a, extra = repair_maps(name, a); src_tex[name] = a
        if name == 'face_color' and mobile_alpha:
            a = a.copy(); a[:, :, 3] = ALPHA_LUT[a[:, :, 3]]; extra = ', mobile alpha curve'
        write_texture(m, lay, name, a)
        log('Texture %s: %s -> %d %s%s' % (name, w, lay[name]['w'], FMT_NAME[lay[name]['fmt']], extra))
    set_skin(m, lay, src_tex['face_color'], src_tex['chest_color'], log)
    out = m.rebuild()
    chk = Iff64(out); mlayout.layout(chk); mmesh.load(chk)          # sanity: the result reads back
    tmp = dst + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(out)
    os.replace(tmp, dst)
    log('Saved %s (%s, %d KB)' % (dst, quality, len(out) // 1024))
    return dst


if __name__ == '__main__':
    port(sys.argv[1], sys.argv[2], *(sys.argv[3:4] or []))
