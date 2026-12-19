"""Textured preview: the converted 2K14 head next to the 2K27 original (front, 3/4, side).
usage: preview.py <converted 2K14 iff> <2K27 head> <2K27 config> <2K27 geo_hair> <2K27 item_hair> <out.png>"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, k14head, layout, dds
from PIL import Image


S = 420
BAND_COL = (235, 235, 230)   # headband (material 0): white, as a plain 2K14 headband
FLAT = {0: BAND_COL, 2: (235, 235, 225), 3: (235, 235, 235), 4: None, 5: (25, 20, 20)}


def rot(yaw):
    a = np.radians(yaw)
    return np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])


def tex(f, name):
    t = [t for t in layout.textures(f) if t['name'] == name][0]
    raw = layout.read_level(f, name, t['fmt'], t['w'])
    if t['fmt'] == 'ARGB':
        a = np.frombuffer(raw, np.uint8).reshape(t['w'], t['w'], 4)[:, :, [2, 1, 0, 3]]
    else:
        a = np.asarray(dds.decode(t['fmt'], t['w'], t['w'], raw).convert('RGBA'))
    return a.astype(np.float32) / 255



EYE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'base', 'eye_preview.png')


def render(path, yaw, eye=None, W=S, H=S, sc=S / 30.0, cx=0.0, cy=67.0, band=False):
    """band: also draw the headband (2K14 shows it only when the player wears a headband)"""
    m = k14head.load(path); f = m['f']
    PR = k14head.prims(bytes(f.chunks[0]), m['V'])
    tris, tmat = k14head.prim_tris(m['strip'], PR); pos = m['pos']; uv = m['uv']
    P = (pos - np.array([0, 67, 2])) @ rot(yaw).T
    x = (P[:, 0] - cx) * sc + W / 2; y = H / 2 - (P[:, 1] + 67 - cy) * sc; z = P[:, 2]
    fc = tex(f, 'face_color'); hc = tex(f, 'hair_color')
    img = np.full((H, W, 3), 0.92, np.float32); zb = np.full((H, W), -1e9)
    L = np.array([0.3, 0.5, 0.8]); L /= np.linalg.norm(L)

    def raster(t, cb):
        xs, ys = x[t], y[t]
        x0, x1 = int(max(0, np.floor(xs.min()))), int(min(W - 1, np.ceil(xs.max())))
        y0, y1 = int(max(0, np.floor(ys.min()))), int(min(H - 1, np.ceil(ys.max())))
        if x1 < x0 or y1 < y0:
            return
        gy, gx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        d = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
        if abs(d) < 1e-9:
            return
        l1 = ((gx - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (gy - ys[0])) / d
        l2 = ((xs[1] - xs[0]) * (gy - ys[0]) - (gx - xs[0]) * (ys[1] - ys[0])) / d
        l0 = 1 - l1 - l2
        mm = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
        if mm.any():
            cb(gy[mm], gx[mm], l0[mm], l1[mm], l2[mm])

    def shade(t):
        n = np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]]); n /= np.linalg.norm(n) + 1e-12
        return 0.45 + 0.55 * abs(n @ L)

    def samp(tx, t, a, b, c):
        u = a * uv[t[0], 0] + b * uv[t[1], 0] + c * uv[t[2], 0]; v = a * uv[t[0], 1] + b * uv[t[1], 1] + c * uv[t[2], 1]
        h, w = tx.shape[:2]
        return tx[np.clip((v * h).astype(int), 0, h - 1), np.clip((u * w).astype(int), 0, w - 1)]

    for t, mt in zip(tris, tmat):              # opaque pass
        if mt in (4, 5, 6) or (mt == 0 and not band):   # lashes (5) are hidden in previews
            continue
        sh = shade(t)

        def cb(gy, gx, a, b, c, t=t, mt=mt, sh=sh):
            zz = a * z[t[0]] + b * z[t[1]] + c * z[t[2]]
            k = zz > zb[gy, gx]
            gy, gx, a, b, c, zz = gy[k], gx[k], a[k], b[k], c[k], zz[k]
            zb[gy, gx] = zz
            if mt == 1:
                col = samp(fc, t, a, b, c)[:, :3]
            elif mt == 3 and eye is not None:
                col = samp(eye, t, a, b, c)[:, :3]
            else:
                col = np.array(FLAT[mt], np.float32) / 255
            img[gy, gx] = col * sh
        raster(t, cb)
    ht = [(t, z[t].mean()) for t, mt in zip(tris, tmat) if mt == 6]
    for t, _ in sorted(ht, key=lambda q: q[1]):   # hair: back to front, alpha blended
        sh = shade(t)

        def cb(gy, gx, a, b, c, t=t, sh=sh):
            zz = a * z[t[0]] + b * z[t[1]] + c * z[t[2]]
            k = zz > zb[gy, gx] - 0.05
            gy, gx, a, b, c = gy[k], gx[k], a[k], b[k], c[k]
            s = samp(hc, t, a, b, c)
            img[gy, gx] = img[gy, gx] * (1 - s[:, 3:4]) + s[:, :3] * sh * s[:, 3:4]
        raster(t, cb)
    return img


def render27(yaw, mesh, cfg, geo=None, item=None):
    import k27mesh, zipfile, io
    _, pos, uvl, idx, prims = k27mesh.load(mesh); pos = np.array(pos, float); uvl = np.array(uvl, float)
    z = zipfile.ZipFile(cfg)
    fc = np.asarray(Image.open(io.BytesIO(z.read([n for n in z.namelist() if n.startswith('face_color') and n.endswith('.dds')][0]))).convert('RGBA')).astype(np.float32) / 255
    if geo and item:
        _, hp, huv, hidx, hpr = k27mesh.load(geo); hp = np.array(hp, float); huv = np.array(huv, float)
        zi = zipfile.ZipFile(item)
        hc = np.asarray(Image.open(io.BytesIO(zi.read([n for n in zi.namelist() if n.startswith('hair_color') and n.endswith('.dds')][0]))).convert('RGBA')).astype(np.float32) / 255
    else:
        hp = np.zeros((0, 3)); huv = np.zeros((0, 2)); hidx = []; hpr = [dict(Start=0, Count=0)]; hc = np.zeros((1, 1, 4), np.float32)
    mat = None; FT = []; OT = []
    for p in prims:
        mat = p.get('Material', mat)
        seg = np.array(idx[p['Start']:p['Start'] + p['Count']]).reshape(-1, 3)
        if mat == 'face_shader':
            FT.append(seg)
        elif mat in ('l_eye_shader', 'r_eye_shader', 'mouth_shader', 'torso_shader'):   # no lashes in previews
            OT.append((seg, mat))
    FT = np.concatenate(FT)
    HT = np.array(hidx[hpr[0]['Start']:hpr[0]['Start'] + hpr[0]['Count']], int).reshape(-1, 3)
    allp = np.concatenate([pos, hp]); alluv = np.concatenate([uvl, huv]); HT = HT + len(pos)
    P = (allp - np.array([0, 67, 2])) @ rot(yaw).T
    sc = S / 30.0; x = P[:, 0] * sc + S / 2; y = S / 2 - P[:, 1] * sc; zz_ = P[:, 2]
    img = np.full((S, S, 3), 0.92, np.float32); zb = np.full((S, S), -1e9)
    L = np.array([0.3, 0.5, 0.8]); L /= np.linalg.norm(L)

    def raster(t, cb):
        xs, ys = x[t], y[t]
        x0, x1 = int(max(0, np.floor(xs.min()))), int(min(S - 1, np.ceil(xs.max())))
        y0, y1 = int(max(0, np.floor(ys.min()))), int(min(S - 1, np.ceil(ys.max())))
        if x1 < x0 or y1 < y0:
            return
        gy, gx = np.mgrid[y0:y1 + 1, x0:x1 + 1]
        d = (xs[1] - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (ys[1] - ys[0])
        if abs(d) < 1e-9:
            return
        l1 = ((gx - xs[0]) * (ys[2] - ys[0]) - (xs[2] - xs[0]) * (gy - ys[0])) / d
        l2 = ((xs[1] - xs[0]) * (gy - ys[0]) - (gx - xs[0]) * (ys[1] - ys[0])) / d
        l0 = 1 - l1 - l2
        mm = (l0 >= 0) & (l1 >= 0) & (l2 >= 0)
        if mm.any():
            cb(gy[mm], gx[mm], l0[mm], l1[mm], l2[mm])

    def shade(t):
        n = np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]]); n /= np.linalg.norm(n) + 1e-12
        return 0.45 + 0.55 * abs(n @ L)

    def samp(tx, t, a, b, c):
        u = a * alluv[t[0], 0] + b * alluv[t[1], 0] + c * alluv[t[2], 0]; v = a * alluv[t[0], 1] + b * alluv[t[1], 1] + c * alluv[t[2], 1]
        h, w = tx.shape[:2]
        return tx[np.clip((v * h).astype(int), 0, h - 1), np.clip((u * w).astype(int), 0, w - 1)]

    flat = {'l_eye_shader': (235, 235, 235), 'r_eye_shader': (235, 235, 235), 'mouth_shader': (235, 235, 225),
            'eyelashes_shader': (25, 20, 20), 'torso_shader': (120, 70, 50)}
    items = [(t, None) for t in FT] + [(t, mt) for seg, mt in OT for t in seg]
    for t, mt in items:
        sh = shade(t)

        def cb(gy, gx, a, b, c, t=t, mt=mt, sh=sh):
            zz = a * zz_[t[0]] + b * zz_[t[1]] + c * zz_[t[2]]
            k = zz > zb[gy, gx]
            gy, gx, a, b, c, zz = gy[k], gx[k], a[k], b[k], c[k], zz[k]
            zb[gy, gx] = zz
            img[gy, gx] = (samp(fc, t, a, b, c)[:, :3] if mt is None else np.array(flat[mt], np.float32) / 255) * sh
        raster(t, cb)
    for t in sorted(HT, key=lambda t: zz_[t].mean()):
        sh = shade(t)

        def cb(gy, gx, a, b, c, t=t, sh=sh):
            zz = a * zz_[t[0]] + b * zz_[t[1]] + c * zz_[t[2]]
            k = zz > zb[gy, gx] - 0.05
            gy, gx, a, b, c = gy[k], gx[k], a[k], b[k], c[k]
            s = samp(hc, t, a, b, c)
            img[gy, gx] = img[gy, gx] * (1 - s[:, 3:4]) + s[:, :3] * sh * s[:, 3:4]
        raster(t, cb)
    return img


if __name__ == '__main__':
    out_iff, mesh, cfg, geo, item, out = sys.argv[1:7]
    geo = geo if geo != '-' else None; item = item if item != '-' else None
    yaws = (0, 35, 90)
    rows = [np.concatenate([render27(yw, mesh, cfg, geo, item) for yw in yaws], 1),
            np.concatenate([render(out_iff, yw) for yw in yaws], 1)]
    Image.fromarray((np.concatenate(rows, 0).clip(0, 1) * 255).astype(np.uint8)).save(out)
    print('saved ' + out)
    # the converted head on its own, with the eye texture on the eyeballs
    eye = np.asarray(Image.open(EYE).convert('RGBA')).astype(np.float32) / 255 if os.path.isfile(EYE) else None
    solo = os.path.join(os.path.dirname(out), 'converted.png')
    # 16:9 (1920x1080): three 640-px panels, each 28 units wide (fits the side profile and shoulders)
    H16, W3 = 1080, 640; sc = W3 / 28.0
    row = np.concatenate([render(out_iff, yw, eye, W3, H16, sc, cx=2.45 if yw == 90 else 0.0, cy=66.5) for yw in yaws], 1)
    Image.fromarray((row.clip(0, 1) * 255).astype(np.uint8)).save(solo)
    print('saved ' + solo)
    # the same with the headband on (the player wearing a headband in game)
    solo_b = os.path.join(os.path.dirname(out), 'converted_headband.png')
    row = np.concatenate([render(out_iff, yw, eye, W3, H16, sc, cx=2.45 if yw == 90 else 0.0, cy=66.5, band=True)
                          for yw in yaws], 1)
    Image.fromarray((row.clip(0, 1) * 255).astype(np.uint8)).save(solo_b)
    print('saved ' + solo_b)
