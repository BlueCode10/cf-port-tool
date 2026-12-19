import sys,struct
for p in sys.argv[1:]:
    d=open(p,'rb').read(); print('==',p[-40:])
    q=struct.unpack_from('<%dQ'%((0x1d8-0xb8)//8),d,0xb8)
    for i in range(0,len(q)-1,2):
        fl,off=q[i],q[i+1]; print('  off %8X flags %8X  size %X %s'%(off,fl,fl>>10,'tail' if fl&0xff==0x9f else 'mip%d'%(fl&0x1f)))
