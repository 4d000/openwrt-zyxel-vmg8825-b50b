import struct,sys
def load(p):
    d=open(p,'rb').read()
    shoff=struct.unpack_from('<I',d,32)[0]; es,n,sx=struct.unpack_from('<HHH',d,46)
    S=[list(struct.unpack_from('<10I',d,shoff+i*es)) for i in range(n)]
    st=S[sx][4]; name=lambda o,t: d[t+o:d.index(b'\0',t+o)].decode('latin1')
    secs=[name(s[0],st) for s in S]
    syms=[]
    for i,s in enumerate(S):
        if s[1]==2:
            strt=S[s[6]][4]
            for k in range(s[5]//16):
                nm,val,sz,info,oth,shn=struct.unpack_from('<IIIBBH',d,s[4]+k*16)
                syms.append((name(nm,strt),val,sz,shn,info))
    return d,S,secs,syms
