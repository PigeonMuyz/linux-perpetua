"""Map LK fixups to inert phandles. Test every overlay; never repack dtbo."""
from pathlib import Path
from subprocess import check_output, check_call
import struct, sys, hashlib

def check(ok, why):
    if not ok:
        raise ValueError(why)

def get(f, key, node='/__symbols__', kind='s'):
    return check_output(['fdtget','-t',kind,str(f),node,key],text=True).strip()

def overlays(path):
    b=path.read_bytes()
    magic,total,hdr,esz,count,offset,_,version=struct.unpack_from('>8I',b)
    check(magic == 0xd7b7ab1e and version == 0 and hdr==32 and esz>=32 and
          0<count<=32 and hdr<=offset and offset+esz*count<=total<=len(b), 'DT table')
    for i in range(count):
        size,at=struct.unpack_from('>2I',b,offset+i*esz)
        check(offset+count*esz<=at and at+size<=total and size>=40, 'DT entry')
        check(struct.unpack_from('>II',b,at)==(0xd00dfeed,size), 'overlay FDT')
        yield b[at:at+size]

def active(f):
    # Compare all active Linux nodes byte for byte following overlay application.
    dts=check_output(['dtc','-q','-s','-I','dtb','-O','dts',str(f)],text=True)
    skip=False
    for line in dts.splitlines():
        if line in ('\t__symbols__ {','\tlk-overlay-targets {','\tchosen {'):
            skip=True
        if not skip and line.strip():
            yield line
        if line=='\t};':
            skip=False

def main(dtb, source):
    labels=set((Path(__file__).resolve().parents[1]/'kernel/bomb-symbols.txt').read_text().split())
    for name in sorted(labels-{'chosen','reserved_memory'}):
        target=get(dtb,'shim_'+name)
        check(target=='/lk-overlay-targets/'+name+'-placeholder',name)
        check(int(get(dtb,'phandle',target,'x'),16)>0,name)
        check_call(['fdtput','-t','s',str(dtb),'/__symbols__',name,target])
    check(get(dtb,'chosen')=='/chosen' and get(dtb,'reserved_memory')=='/reserved-memory','LK roots')
    check(get(dtb,'model','/')=='Xiaomi Redmi 10X Pro 5G','model')
    check(get(dtb,'dr_mode','/usb@11201000')=='peripheral','USB role')
    check(get(dtb,'status','/ufs@11270000')=='disabled','UFS must stay off')
    check(get(dtb,'bootargs','/chosen')=='','LK bootargs seed')
    before=list(active(dtb))
    for i, data in enumerate(overlays(source)):
        overlay=dtb.with_name(f'vendor-{i}.dtbo')
        overlay.write_bytes(data)
        merged=overlay.with_suffix('.merged.dtb')
        wants=set(check_output(['fdtget','-p',str(overlay),'/__fixups__'],text=True).split())
        check(not wants-labels, f'unknown vendor targets {wants-labels}')
        check({'onewire_gpio','maxim_ds28e16','spi5','chosen','reserved_memory'}<=wants,'not the reviewed bomb overlay layout')
        check_call(['fdtoverlay','-i',str(dtb),'-o',str(merged),str(overlay)])
        after=list(active(merged))
        check(before==after, 'vendor DTBO changed Linux nodes')
        check(get(merged,'bootargs','/chosen')=='','changed bootargs')
        print(f'PASS DTBO[{i}] {hashlib.sha256(data).hexdigest()} {len(wants)} labels; active devices unchanged')

if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
