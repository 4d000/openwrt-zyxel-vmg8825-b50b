import struct,subprocess
exec(open('elf.py').read())
import os
p=os.environ.get('VMG_KO') or sys.exit('set VMG_KO=/path/to/stock/dhd.ko')
d,S,secs,syms=load(p)
u=lambda o:struct.unpack_from('<I',d,o)[0]
rel={}   # (section, offset) -> (target section, target offset)
for i,s in enumerate(S):
    if s[1]==9:
        t=s[7]; symt=S[s[6]]
        for k in range(s[5]//8):
            off,info=struct.unpack_from('<II',d,s[4]+k*8)
            if info&0xff!=2: continue
            nm,val,sz,i2,oth,shn=struct.unpack_from('<IIIBBH',d,symt[4]+(info>>8)*16)
            rel[(t,off)]=(shn,val+u(S[t][4]+off))
def cstr(sec,off):
    a=S[sec][4]+off; return d[a:d.index(b'\0',a)].decode('latin1')
hits=[(k,cstr(*v)) for k,v in rel.items() if v[0]<len(S) and secs[v[0]].startswith('.rodata') or v[0]<len(S) and secs[v[0]].startswith('.data')]
for k,n in hits:
    if n in('devid','boardrev','pa2ga0','pa5ga0','femctrl','rxgains2gelnagaina0'): print(n,secs[k[0]],hex(k[1]), d[S[k[0]][4]+k[1]-4:S[k[0]][4]+k[1]+32].hex())
