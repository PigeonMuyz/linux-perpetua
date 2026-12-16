#!/usr/bin/env python3
"""Build a v2 RAM boot image. No partition I/O or AVB changes."""
import gzip, hashlib, stat, struct, sys
from pathlib import Path

p=Path(__file__).resolve().parents[1]
out=p/'out'
build=p/'build'
PAGE=2048
def align(data,n=PAGE):
    return data + b'\0'*(-len(data)%n)
def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def ramdisk(root):
    records=[]
    def add(name,mode,data=b'',rdev=(0,0)):
        label=name.encode()+b'\0'
        meta=[len(records)+1,mode,0,0,2 if stat.S_ISDIR(mode) else 1,0,len(data),0,0,*rdev,len(label),0]
        records.append(align(b'070701'+''.join(f'{x:08x}' for x in meta).encode()+label,4)+align(data,4))
    for n in ('bin','dev','sys','run','proc','newroot','tmp'):
        add(n,stat.S_IFDIR|0o755)
    for n,d in [('dev/null',(1,3)),('dev/console',(5,1))]:
        add(n,stat.S_IFCHR|0o600,rdev=d)
    add('init',0o100755,(p/'initramfs/init').read_bytes())
    add('bomb-status.service',0o100644,(p/'initramfs/bomb-status.service').read_bytes())
    add('bin/sh',stat.S_IFLNK|0o777,b'busybox')
    for name in ('busybox','drm-probe'):
        b=(build/name).read_bytes()
        if b[:4]!=b'\x7fELF' or b[18:20]!=b'\xb7\0': raise ValueError(name)
        add('bin/'+name,0o100755,b)
    add('payload',0o100444,f'{root.stat().st_size} {digest(root)}\n'.encode())
    add('TRAILER!!!',0)
    return gzip.compress(align(b''.join(records),512),compresslevel=9,mtime=0)

def main():
    root=out/'denial-bomb.squashfs'
    with root.open('rb') as f:
        if f.read(4)!=b'hsqs': raise ValueError('squashfs')
    handoff=sys.argv[1:]==['--handoff']
    if sys.argv[1:] and not handoff: raise SystemExit('pack.py [--handoff]')
    kernel=(build/('Image.handoff.gz' if handoff else 'Image.gz')).read_bytes()
    raw=gzip.decompress(kernel)
    if raw[56:60]!=b'ARM\x64' or len(raw)>0x7c00000: raise ValueError('arm64 Image')
    rd=ramdisk(root)
    dt=(build/'mt6873-xiaomi-bomb.dtb').read_bytes()
    if struct.unpack_from('>II',dt)!=(0xd00dfeed,len(dt)) or b'xiaomi,bomb\0' not in dt:
        raise ValueError('dtb')
    table=struct.pack('>16I',0xd7b7ab1e,64+len(dt),32,32,1,32,PAGE,0,len(dt),64,0,0,0,0,0,0)+dt
    if handoff:
        builtin=(build/'builtin.dtb').read_bytes()
        if not (builtin in raw and b'stock-device-compatible' in builtin):
            raise ValueError('built-in tree does not match the compiled Image')
        table=(p/'private/inputs/reference-dtb.img').read_bytes()
        if hashlib.sha256(table).hexdigest()!='57d03c8572861b34b27bd8d835a19bf822895d86d223b7d5eaa1da4eabcfc11d':
            raise ValueError('unexpected vendor dt table')
    h=bytearray(PAGE)
    h[:8]=b'ANDROID!'
    struct.pack_into('<10I',h,8,len(kernel),0x40080000,len(rd),0x47c80000,0,0,0x4bc80000,PAGE,2,0)
    cmd=b'bootopt=64S3,32N2,64N2 console=tty0 loglevel=6 rdinit=/init panic=0 noresume systemd.gpt_auto=no systemd.show_status=1 systemd.mask=serial-getty@ttyGS0.service'
    if handoff:
        cmd=b'bootopt=64S3,32N2,64N2 buildvariant=user'
    h[64:64+len(cmd)]=cmd
    legacy=hashlib.sha1()
    for section in (kernel,rd,b'',b'',table):
        legacy.update(section+struct.pack('<I',len(section)))
    h[576:596]=legacy.digest()
    struct.pack_into('<IQIIQ',h,1632,0,0,1660,len(table),0x4bc80000)
    image=h+align(kernel)+align(rd)+align(table)
    if len(image)>64*1024**2 or len(rd)>0x4000000: raise ValueError('image bounds')
    (build/'initramfs.cpio.gz').write_bytes(rd)
    file=out/('bomb-handoff-ram.img' if handoff else 'bomb-live-ram.img')
    file.write_bytes(image)
    (out/'SHA256SUMS').write_text(''.join(f'{digest(f)}  {f.name}\n' for f in [*sorted(out.glob('bomb-*-ram.img')),root]))
    print('v2, bytes: kernel',len(kernel),'ramdisk',len(rd),'dt_table',len(table),'image',len(image))
if __name__=='__main__': main()
