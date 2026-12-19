"""2K14 head skeleton (chunk0): per-player bone records, 48 bytes each
   +0  u32   ?
   +4  u32   bone name hash
   +8  u16   parent bone id, u16 first child (0xFFFF = none)
   +12 u32   next sibling
   +16 3f+1  world position
   +32 3f+1  offset from the parent bone (world - parent world)
Bone id of a record = its index in the table. Face bones (lids, brows, cheeks, lips) differ per player and
match that player's face, so the game reads them from the head file.
"""
import struct
import numpy as np

LID_HASH = 0x0A548FB7          # first eye-area bone record, same name hash in every 2K14 head


def _table(c0):
    b = bytes(c0)
    h = b.find(struct.pack('<I', LID_HASH))
    if h < 0:
        raise ValueError('face skeleton not found')
    r0 = h - 4
    # walk back to the table start: records keep a 48-byte stride with w = 1.0 at +28 and +44
    s = r0
    while s - 48 >= 0 and struct.unpack_from('<f', b, s - 48 + 28)[0] == 1.0 \
            and struct.unpack_from('<f', b, s - 48 + 44)[0] == 1.0:
        s -= 48
    e = r0
    while e + 48 <= len(b) and struct.unpack_from('<f', b, e + 28)[0] == 1.0 and struct.unpack_from('<f', b, e + 44)[0] == 1.0:
        e += 48
    return s, (e - s) // 48


def read(c0):
    """parent = the bone whose world position equals world - offset (face bones use unrotated offsets; body
    bones whose offsets are in a rotated parent frame get parent None and are never edited)"""
    s, n = _table(c0); b = bytes(c0); recs = []
    for k in range(n):
        o = s + 48 * k
        recs.append(dict(off=o, id=k, hash=struct.unpack_from('<I', b, o + 4)[0],
                         world=np.array(struct.unpack_from('<3f', b, o + 16)),
                         local=np.array(struct.unpack_from('<3f', b, o + 32))))
    W = np.array([rr['world'] for rr in recs])
    for rr in recs:
        d = np.linalg.norm(W - (rr['world'] - rr['local']), axis=1); d[rr['id']] = 9e9
        p = int(d.argmin()); rr['parent'] = p if d[p] < 2e-3 and np.linalg.norm(rr['local']) > 1e-6 else None
    return recs


def move_eye_bones(c0, eyes_new, full=2.6, zero=4.5):
    """eyes_new: {side(+1/-1): new eyeball centre}. Returns log lines; edits c0 in place."""
    recs = read(c0); out = []
    lid = [rr for rr in recs if rr['hash'] == LID_HASH][0]
    face_root = recs[lid['id'] + 16]['parent'] if lid['id'] + 16 < len(recs) else None
    if face_root is None:
        return ['face bones: face root not found, skeleton left as is']
    parents = {rr['parent'] for rr in recs}
    kids = [rr for rr in recs if rr['parent'] == face_root and rr['id'] not in parents]   # leaf face bones only (not the jaw)
    # each eye's old centre = the pair of face bones sharing an x position on that side (eye pivots)
    old = {}
    for sd, cn in eyes_new.items():
        best = None
        for i, a in enumerate(kids):
            for bb in kids[i + 1:]:
                if np.sign(a['world'][0]) != sd or np.sign(bb['world'][0]) != sd:
                    continue
                dx = abs(a['world'][0] - bb['world'][0])
                if dx < 0.2:
                    mid = (a['world'] + bb['world']) / 2; sc = dx + 0.2 * np.linalg.norm(mid - cn)
                    if best is None or sc < best[0]:
                        best = (sc, mid, a['id'], bb['id'])
        if best is None or np.linalg.norm(best[1] - cn) > 4:
            return ['face bones: eye pivots not found, skeleton left as is']
        old[sd] = best[1]
        out.append('eye pivot bones %d,%d side %+d: %s -> %s' % (best[2], best[3], sd, best[1].round(2), np.round(cn, 2)))
    moved = 0
    for rr in kids:
        acc = np.zeros(3); wsum = 0
        for sd, cn in eyes_new.items():
            d = np.linalg.norm(rr['world'] - old[sd])
            w = float(np.clip((zero - d) / (zero - full), 0, 1))
            acc += w * (np.asarray(cn) - old[sd]); wsum += w
        if wsum == 0:
            continue
        nw = rr['world'] + acc / max(1.0, wsum)
        par = recs[rr['parent']]['world']
        struct.pack_into('<3f', c0, rr['off'] + 16, *nw)
        struct.pack_into('<3f', c0, rr['off'] + 32, *(nw - par))
        moved += 1
        # children of a moved bone keep their world position: fix their offsets
        for ch in recs:
            if ch['parent'] == rr['id']:
                struct.pack_into('<3f', c0, ch['off'] + 32, *(ch['world'] - nw))
    out.append('face bones: %d eye-area bones moved with the eyes' % moved)
    return out


def move_lid_pivots(c0, eyes_new):
    """Move only the four lid pivot bones (upper / lower lid per side, see eye_pivots) so each side's pair is
    centred on that side's new eyeball centre (pair spacing kept). In stock heads the eyeball centre sits on
    these pivots; with the bigger 2K27 eyeball 1 unit further back, lids lifting around the old pivot sink into
    the eyeball and the iris shows over the lid. Leaf bones, so no child offsets to fix. Edits c0 in place."""
    recs = read(c0); piv = eye_pivots(c0); out = []
    for sd, cn in eyes_new.items():
        ids = [b for b, w in piv.items() if np.sign(w[0]) == sd]
        if len(ids) != 2:
            out.append('lid pivots: side %+d not found, left as is' % sd); continue
        mid = (piv[ids[0]] + piv[ids[1]]) / 2; d = np.asarray(cn) - mid
        for b in ids:
            rr = recs[b]; nw = rr['world'] + d
            struct.pack_into('<3f', c0, rr['off'] + 16, *nw)
            if rr['parent'] is not None:
                struct.pack_into('<3f', c0, rr['off'] + 32, *(nw - recs[rr['parent']]['world']))
        out.append('lid pivot bones %d,%d side %+d moved by %s onto the eyeball centre' % (ids[0], ids[1], sd, d.round(2)))
    return out


def palette(c0, prim_rec):
    """bone ids of a prim's bone palette (prim record +28 -> [count<<16 | 1, ?, ids...])"""
    b = bytes(c0); q = prim_rec + 28; po = q + (struct.unpack_from('<i', b, q)[0] & ~1)
    n = struct.unpack_from('<I', b, po)[0] >> 16
    return list(struct.unpack_from('<%dI' % n, b, po + 8))


def eye_pivots(c0):
    """{bone id: world pos} of the lid pivot bones (leaf face bones sitting at the 2K14 eyeball centres,
    in same-x pairs: upper / lower lid per side)"""
    recs = read(c0)
    lid = [rr for rr in recs if rr['hash'] == LID_HASH][0]
    root = recs[lid['id'] + 16]['parent'] if lid['id'] + 16 < len(recs) else None
    parents = {rr['parent'] for rr in recs}
    kids = [rr for rr in recs if rr['parent'] == root and root is not None and rr['id'] not in parents]
    out = {}
    for sd in (-1, 1):
        best = None
        for i, a in enumerate(kids):
            for bb in kids[i + 1:]:
                if np.sign(a['world'][0]) == sd == np.sign(bb['world'][0]) and abs(a['world'][0] - bb['world'][0]) < 0.2 \
                        and np.linalg.norm(a['world'] - bb['world']) < 1.0 and 1.5 < abs(a['world'][0]) < 5:
                    sc = abs(a['world'][0] - bb['world'][0])
                    if best is None or sc < best[0]:
                        best = (sc, a, bb)
        if best:
            for rr in best[1:]:
                out[rr['id']] = rr['world']
    return out
