import sys,os,struct
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from iff64 import Iff64
for p in sys.argv[1:]:
    m=Iff64(p); d=m.d
    hdr_end=struct.unpack_from('<I',d,4)[0]
    print('=====',os.path.basename(p),'hdr',hex(hdr_end),'chunks',[len(c) for c in m.chunks],'decl', [hex(x) for x in struct.unpack_from('<4Q',d,0x20)],'tail',len(d)-m.tail_pos)
    recs=m.records()
    for crc,(t,offs,o) in sorted(recs.items(), key=lambda x:x[1][2]):
        s='  %08X %08X %s'%(crc,t,[hex(x) for x in offs])
        if t==0x5C369069:
            hb=m.chunks[0][offs[0]:offs[0]+0x30]; s+=' fmt %d %d'%struct.unpack_from('<II',hb,0x10)+' f28 %d'%hb[0x28]
        print(s)
