#!/usr/bin/env python3
"""Build two offline menu candidates around the unit's unmodified vendor kernel."""
import gzip
from pathlib import Path
import hashlib
import struct

root = Path(__file__).resolve().parents[1]
out = root / 'build/chooser'
out.mkdir(mode=0o700, exist_ok=True)
src = root / 'private/restore-fox'
original = (src/'orangefox.img').read_bytes()
chooser = (root/'build/chooser-init').read_bytes()


def check(expr, detail):
    if not expr:
        raise ValueError(detail)


def up(size, alignment=2048):
    return size + (-size % alignment)


def pad(data, alignment=2048):
    return data.ljust(up(len(data), alignment), b'\0')


def entry(index, name, data, mode):
    tag=name.encode()+b'\0'
    fields=[index,mode,0,0,1,0,len(data),0,0,0,0,len(tag),0]
    return pad(b'070701'+b''.join(b'%08x'%n for n in fields)+tag,4)+pad(data,4)


check(hashlib.sha256(original).hexdigest()==(src/'SHA256SUMS').read_text().split()[0], 'recovery checksum')
check(chooser[:4]==b'\x7fELF' and chooser[18:20]==b'\xb7\0', 'ARM64 menu')
check(original[:8]==b'ANDROID!' and len(original)==134217728, 'recovery header')
ks, ka, rs, ra, second, _, tags, page, version, osver=struct.unpack_from('<10I',original,8)
ds, do, hsize, dtlen, dta=struct.unpack_from('<IQIIQ',original,1632)
check((ka,ra,tags,page,version,second,hsize,dta)==(0x40080000,0x47c80000,0x4bc80000,2048,2,0,1660,0x4bc80000), 'layout')
check((ks,rs,ds,dtlen)==(17276384,48266663,87250,166639),'untested kernel or recovery')
kernel=original[page:page+ks]
rd=page+up(ks)
ramdisk=original[rd:rd+rs]
check(do==rd+up(rs),'overlay offset')
overlay=original[do:do+ds]
table=original[do+up(ds):do+up(ds)+dtlen]
check(table==(root/'private/inputs/reference-dtb.img').read_bytes(), 'vendor DTB')
check(overlay==(root/'private/reference-dtbo.img').read_bytes(), 'vendor DTBO')
raw=gzip.decompress(ramdisk)
check(b'init\0' in raw and b'/system/bin/init' in raw and b'bomb-chooser\0' not in raw, 'init')
# Append a separate initramfs member, keeping the original /init and all files intact.
for trial in (True,False):
    extra=entry(940000,'bomb-chooser',chooser,0o100755)
    if trial:
        extra+=entry(940001,'bomb-menu-trial',b'1\n',0o100400)
    extra=pad(extra+entry(940002,'TRAILER!!!',b'',0),512)
    payload=ramdisk+gzip.compress(extra,compresslevel=9,mtime=0)
    check(gzip.decompress(payload)==raw+extra,'ramdisk integrity')
    dtbo=overlay if trial else b''
    header=bytearray(original[:page])
    struct.pack_into('<I',header,16,len(payload))
    if not trial:
        struct.pack_into('<I',header,44,0x18000176)
    cmd=b'bootopt=64S3,32N2,64N2 buildvariant=eng rdinit=/bomb-chooser'
    header[64:576]=cmd.ljust(512,b'\0')
    header[608:1632]=bytes(1024)
    struct.pack_into('<IQ',header,1632,len(dtbo),rd+up(len(payload)) if trial else 0)
    sha=hashlib.sha1()
    for segment in (kernel,payload,b'',dtbo,table):
        sha.update(segment+struct.pack('<I',len(segment)))
    header[576:608]=sha.digest().ljust(32,b'\0')
    image=header+pad(kernel)+pad(payload)+pad(dtbo)+pad(table)
    check(ra+len(payload)<dta and len(image)<67108864-69632,'size/AVB margin')
    name='recovery' if trial else 'boot'
    (out/(name+'-raw.img')).write_bytes(image)
    print('PASS',name,len(image),'bytes, same vendor kernel and init, menu trial flag',trial)
