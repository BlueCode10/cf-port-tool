import sys, os, struct
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'port'))
import numpy as np, texture2ddecoder as t2d
from iff64 import Iff64
import mlayout
a = Iff64(sys.argv[1]); b = Iff64(sys.argv[2])     # mine, sample
c0a, c0b = bytes(a.chunks[0]), bytes(b.chunks[0])
print('chunk0 len mine %X sample %X' % (len(c0a), len(c0b)))
if len(c0a) == len(c0b):
    d = [o for o in range(0, len(c0a), 4) if c0a[o:o+4] != c0b[o:o+4]]
    print('chunk0 differing words:', len(d), ['%X' % o for o in d[:20]])
ha, hb = bytes(a.d[:0x310]), bytes(b.d[:0x310])
print('header differing u64:', ['%X: %X / %X' % (o, struct.unpack_from('<Q', ha, o)[0], struct.unpack_from('<Q', hb, o)[0]) for o in range(0, 0x310, 8) if ha[o:o+8] != hb[o:o+8]][:40])
me = mlayout.mesh_end(a.d); print('mesh end mine %X sample %X' % (me, mlayout.mesh_end(b.d)), 'mesh part equal:', bytes(a.chunks[1][:me]) == bytes(b.chunks[1][:me]))
if bytes(a.chunks[1][:me]) != bytes(b.chunks[1][:me]):
    x = np.frombuffer(bytes(a.chunks[1][:me]), np.uint8); y = np.frombuffer(bytes(b.chunks[1][:me]), np.uint8)
    dd = np.nonzero(x != y)[0]; print('   mesh bytes differ: %d, first %X last %X' % (len(dd), dd[0], dd[-1]))
La, Lb = mlayout.layout(a), mlayout.layout(b)
def dec(m, L, name):
    r = L[name]; w = r['w']; p, n = r['levels'][w]; d = bytes(m.chunks[1][p:p+n])
    if r['fmt'] == 16: x = np.frombuffer(t2d.decode_etc2a8(d, w, w), np.uint8).reshape(w, w, 4)[..., [2, 1, 0, 3]]
    elif r['fmt'] == 15: x = np.frombuffer(t2d.decode_etc2(d, w, w), np.uint8).reshape(w, w, 4)[..., [2, 1, 0, 3]]
    elif r['fmt'] == 7: x = np.frombuffer(d, np.uint8).reshape(w, w, 2)
    else: x = np.frombuffer(d, np.uint8).reshape(w, w, 4)
    return x.astype(float)
for name in La:
    x, y = dec(a, La, name), dec(b, Lb, name)
    if x.shape != y.shape: print(name, 'size differs', x.shape, y.shape); continue
    ch = []
    for i in range(x.shape[2]):
        if x[..., i].std() < 1 or y[..., i].std() < 1: ch.append('ch%d flat (mean %.0f/%.0f)' % (i, x[..., i].mean(), y[..., i].mean())); continue
        ch.append('ch%d r=%.3f mae=%.1f' % (i, np.corrcoef(x[..., i].ravel(), y[..., i].ravel())[0, 1], np.abs(x[..., i] - y[..., i]).mean()))
    print('%-15s %s' % (name, '  '.join(ch)))
