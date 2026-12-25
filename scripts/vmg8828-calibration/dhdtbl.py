exec(open('rel.py').read().replace("'wl.ko'","'dhd.ko'").split('hits=')[0].replace("return d[a:d.index(b'\\0',a)].decode('latin1')","e=d.find(b'\\0',a); return d[a:e].decode('latin1') if 0<=a<len(d) and e>=0 else ''"))
def ent(sec,o):
    _,m,fl,off,msk=struct.unpack_from('<IIIHH',d,S[sec][4]+o); nm=rel.get((sec,o))
    return (cstr(*nm) if nm else None),m,fl,off,msk
def table(sec,s):
    r=[]
    while s+16<=S[sec][5] and ent(sec,s)[0] is not None:
        r.append(ent(sec,s)); s+=16
    return r
tables={}
for (sec,o),v in rel.items():
    if cstr(*v) in ('devid','maxp5gb0a','maxp2ga','swctrlmap4_cfg','pa5g40a','maxp5gb0a0','pa2ga','rxgains5gmelnagaina'):
        s=o
        while s>=16 and ent(sec,s-16)[0] is not None: s-=16
        tables[(sec,s)]=table(sec,s)
