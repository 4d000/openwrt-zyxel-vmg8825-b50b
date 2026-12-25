"""brcmfmac NVRAM for VMG8828-B50B: stock map + stock board patch, decoded with the layout in stock dhd.ko."""
exec(open('dhdtbl.py').read())
import re,glob,os,sys
common,perpath=[[x for x in tables[(secs.index('.rodata'),o)] if x[1]&(1<<13)] for o in (0x6d8,0x36f8)]
k=open(os.environ.get('VMG_KERNEL') or sys.exit('set VMG_KERNEL=/path/to/decompressed/stock/vmlinux'),'rb').read()
def radio(va):
    w=list(struct.unpack('<590H',open(os.environ.get('VMG_MAP') or sys.exit('set VMG_MAP=/path/to/stock/bcm43664_map.bin'),'rb').read())); o=va-0xc0008000
    while True:
        off,val=struct.unpack_from('<HH',k,o); o+=4
        if (off==0 and val==0) or off>=590: return w
        w[off]=val
def fields(rows,base,suf):
    i=0
    while i<len(rows):
        name=rows[i][0]; fl=rows[i][2]; parts=[]
        while True:
            _,_,f,off,msk=rows[i]; i+=1; parts.append((base+off,msk,f))
            if f&1 and i<len(rows) and rows[i][0]=='': i+=1   # unnamed row = high half
            if not f&0x100: break
        yield name+suf,fl,parts
allf=list(fields(common,0,''))
for c,b in enumerate((256,328,400,512)): allf+=list(fields(perpath,b,str(c)))
def decode(w):
    out={}
    for name,fl,parts in allf:
        if fl&0xa0 or not name: continue          # NOVAR, MAC
        vals=[]
        for off,msk,f in parts:
            sh=(msk&-msk).bit_length()-1
            if f&1: vals.append((w[off]|w[off+1]<<16,0xffffffff))
            else: vals.append(((w[off]&msk)>>sh, msk>>sh))
        if fl&0x10:                               # country code: two ASCII chars
            v=vals[0][0]
            if v not in(0,0xffff): out[name]=chr(v>>8)+chr(v&255)
            continue
        if not fl&2 and all(v==m and m!=1 for v,m in vals): continue   # unprogrammed; 1-bit "1" is a real value
        out[name]=','.join(('0x%x'%v) if fl&6 or v>9 else str(v) for v,_ in vals)
    out['sromrev']='13'; return out
g5,g2=decode(radio(0xc04fc41c)),decode(radio(0xc04fbdc0))
assert g2['devid']=='0x43c4' and g5['devid']=='0x43c5'
def text(secs_):
    lines=[]
    for dom,v,mac in secs_:
        v=dict(v,ledbh9='0x88')
        if mac: v['macaddr']=mac   # omitted when not supplied: stays per-unit
        lines+=['pcie/%d/1/%s=%s'%(dom,n,x) for n,x in v.items()]
    return '\n'.join(lines)+'\n'
mac5=os.environ.get('VMG_MAC_5G',''); mac2=os.environ.get('VMG_MAC_2G','')
secs=[(1,g5,mac5),(2,g2,mac2)]
open(os.environ.get('VMG_OUT','v2.txt'),'w').write(text(secs))
print('written', os.environ.get('VMG_OUT','v2.txt'))
