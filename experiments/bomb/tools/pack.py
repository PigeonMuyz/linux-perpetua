#!/usr/bin/env python3
"""Build v2 boot experiments. No device access or AVB changes."""
import argparse, base64, gzip, hashlib, stat, struct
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

def ramdisk(root, ufs=False, reboot=False, state=False, wifi=False, profile=False, replay=False, migrate=False):
    records=[]
    def add(name,mode,data=b'',rdev=(0,0)):
        label=name.encode()+b'\0'
        meta=[len(records)+1,mode,0,0,2 if stat.S_ISDIR(mode) else 1,0,len(data),0,0,*rdev,len(label),0]
        records.append(align(b'070701'+''.join(f'{x:08x}' for x in meta).encode()+label,4)+align(data,4))
    for n in ('bin','dev','sys','run','proc','newroot','tmp'):
        add(n,stat.S_IFDIR|0o755)
    for n,d in [('dev/null',(1,3)),('dev/console',(5,1))]:
        add(n,stat.S_IFCHR|0o600,rdev=d)
    init=(p/'initramfs'/('init-ufs' if ufs else 'init')).read_bytes()
    if not init.startswith(b'#!/bin/sh\n') or b'\r' in init: raise ValueError('init format')
    add('init',0o100755,init)
    service='ufs-status.service' if ufs else 'bomb-status.service'
    add('bomb-status.service',0o100644,(p/'initramfs'/service).read_bytes())
    if ufs:
        for name in ('ufs-status','ufs-cpu','ufs-gpu','ufs-wireless-status'):
            add(name,0o100644 if name.endswith('.service') else 0o100700,(p/'initramfs'/name).read_bytes())
        for name in ('camera-status', 'sensors-status.sh'):
            add(name,0o100700,(p/'tools'/name).read_bytes())
        if migrate:
            add('ufs-migrate',0o100700,(p/'initramfs/ufs-migrate').read_bytes())
            add('data-tools',stat.S_IFDIR|0o700)
            for name in ('loader','rsync','libacl.so.1','libidn2.so.0','liblz4.so.1','libpopt.so.0',
                         'libunistring.so.5','libxxhash.so.0','libz.so.1','libzstd.so.1'):
                blob=(build/'data-tools'/name).read_bytes()
                if blob[:4]!=b'\x7fELF' or blob[18:20]!=b'\xb7\0':
                    raise ValueError('expected ARM64 tool: '+name)
                add('data-tools/'+name,0o100700,blob)
        if replay:
            add('replay-carrier-journal',0o100400)
        if profile:
            add('render-profile',0o100400)
        if wifi:
            if profile:
                add('ufs-wifi-debug',0o100700,(p/'initramfs/ufs-wifi-debug').read_bytes())
            add('ufs-wifi',0o100700,(p/'initramfs/ufs-wifi').read_bytes())
            add('ufs-wifi.service',0o100644,(p/'initramfs/ufs-wifi.service').read_bytes())
            # Built-in cfg80211 requests the signed database before switch_root.
            for dirname in ('lib','lib/firmware'):
                add(dirname,stat.S_IFDIR|0o755)
            for f,expected in (
                ('regulatory.db','7e236caecd939c8ec98be4870bf30422f28ffef2565a38aaaa2d9ddabd0c2641'),
                ('regulatory.db.p7s','50332f0db09b8bcc719235ec4985c27377f2cc2f42abb7b5dcf951866c5a888a')):
                data=(build/f).read_bytes()
                if hashlib.sha256(data).hexdigest()!=expected: raise ValueError(f)
                add('lib/firmware/'+f,0o100644,data)
            mods=build/'wifi-modules'
            release=(mods/'kernel.release').read_bytes()
            if release!=b'7.2.12-denial-bomb\n': raise ValueError('wrong Wi-Fi module release')
            add('wifi-modules',stat.S_IFDIR|0o700)
            add('wifi-modules/kernel.release',0o100600,release)
            for name in ('btif_drv','connadp','wmt_drv','wmt_chrdev_wifi','wlan_drv_gen4m_6873'):
                blob=(mods/(name+'.ko')).read_bytes()
                if (blob[:6]!=b'\x7fELF\x02\x01' or blob[16:20]!=b'\x01\x00\xb7\x00' or
                        b'vermagic='+release.strip()+b' ' not in blob or b'name='+name.encode()+b'\x00' not in blob):
                    raise ValueError('wrong Wi-Fi module: '+name)
                add('wifi-modules/'+name+'.ko',0o100600,blob)
        if state:
            binary=(build/'bomb-shutdown').read_bytes()
            if binary[:4]!=b'\x7fELF' or binary[18:20]!=b'\xb7\0':
                raise ValueError('expected ARM64 shutdown binary')
            add('bomb-shutdown',0o100700,binary)
        if reboot:
            # Only an RFC 8410 Ed25519 public key may enter the image.
            pub=(build/'reboot.pub').read_bytes()
            header, body, footer=pub.splitlines()
            der=base64.b64decode(body,validate=True)
            if (header!=b'-----BEGIN PUBLIC KEY-----' or footer!=b'-----END PUBLIC KEY-----'
                or len(der)!=44 or not der.startswith(bytes.fromhex('302a300506032b6570032100'))):
                raise ValueError('Expected a single Ed25519 public key')
            add('reboot.pub',0o100400,pub)
            add('ufs-reboot',0o100700,(p/'initramfs/ufs-reboot').read_bytes())
            add('ufs-reboot.service',0o100644,(p/'initramfs/ufs-reboot.service').read_bytes())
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
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--handoff',action='store_true')
    group.add_argument('--ufs-recovery',action='store_true')
    group.add_argument('--ufs-boot-test',action='store_true')
    parser.add_argument('--signed-reboot',action='store_true')
    parser.add_argument('--state-image',action='store_true')
    parser.add_argument('--wifi',action='store_true')
    parser.add_argument('--render-profile',action='store_true')
    parser.add_argument('--replay-carrier-journal',action='store_true',
                        help='maintenance boot for the previously checked bomb ext4 carrier only')
    parser.add_argument('--migrate-store',action='store_true')
    args=parser.parse_args()
    if args.migrate_store and not (args.state_image and args.ufs_recovery):
        parser.error('store migration requires persistent recovery')
    if args.replay_carrier_journal and not (args.state_image and args.ufs_recovery):
        parser.error('journal maintenance requires the UFS state recovery image')
    ufs=args.ufs_recovery or args.ufs_boot_test
    handoff=ufs or args.handoff
    if (args.signed_reboot or args.state_image or args.wifi or args.render_profile) and not ufs:
        parser.error('these options require UFS')
    kernel=(build/('Image.ufs.gz' if ufs else 'Image.handoff.gz' if handoff else 'Image.gz')).read_bytes()
    raw=gzip.decompress(kernel)
    if raw[56:60]!=b'ARM\x64' or len(raw)>0x7c00000: raise ValueError('arm64 Image')
    # The board loader places the kernel 512 KiB beyond a 2 MiB boundary.
    # Refuse even a valid-looking Image if its absolute jump cannot relocate.
    begin=raw.index(b'IKCFG_ST')+8
    config=gzip.decompress(raw[begin:raw.index(b'IKCFG_ED',begin)]).splitlines()
    if b'CONFIG_RELOCATABLE=y' not in config:
        raise ValueError('LK load address 0x40080000 requires a relocatable kernel')
    if args.wifi and not {b'CONFIG_CFG80211=y',b'CONFIG_MODULES=y'}.issubset(config):
        raise ValueError('Wi-Fi requires built-in cfg80211 and module support')
    rd=ramdisk(root,ufs,args.signed_reboot,args.state_image,args.wifi,args.render_profile,args.replay_carrier_journal,args.migrate_store)
    dt=(build/'mt6873-xiaomi-bomb.dtb').read_bytes()
    if struct.unpack_from('>II',dt)!=(0xd00dfeed,len(dt)) or b'xiaomi,bomb\0' not in dt:
        raise ValueError('dtb')
    table=struct.pack('>16I',0xd7b7ab1e,64+len(dt),32,32,1,32,PAGE,0,len(dt),64,0,0,0,0,0,0)+dt
    if handoff:
        builtin=(build/('builtin-ufs.dtb' if ufs else 'builtin.dtb')).read_bytes()
        if not (builtin in raw and b'stock-device-compatible' in builtin):
            raise ValueError('built-in tree does not match the compiled Image')
        table=(p/'private/inputs/reference-dtb.img').read_bytes()
        if hashlib.sha256(table).hexdigest()!='57d03c8572861b34b27bd8d835a19bf822895d86d223b7d5eaa1da4eabcfc11d':
            raise ValueError('unexpected vendor dt table')
    overlay=b''
    if args.ufs_recovery:
        overlay=(p/'private/reference-dtbo.img').read_bytes()
        if hashlib.sha256(overlay).hexdigest()!='5eb0f4669223fe2150372468c9b4c4505a4bca0c1d253d86617b6d27837a9d8d':
            raise ValueError('unexpected recovery overlay table')
    overlay_off=PAGE+len(align(kernel))+len(align(rd)) if overlay else 0
    h=bytearray(PAGE)
    h[:8]=b'ANDROID!'
    struct.pack_into('<10I',h,8,len(kernel),0x40080000,len(rd),0x47c80000,0,0,0x4bc80000,PAGE,2,0x220001aa if args.ufs_recovery else 0x18000176 if args.ufs_boot_test else 0)
    cmd=b'bootopt=64S3,32N2,64N2 console=tty0 loglevel=6 rdinit=/init panic=0 noresume systemd.gpt_auto=no systemd.show_status=1 systemd.mask=serial-getty@ttyGS0.service'
    if handoff:
        cmd=b'bootopt=64S3,32N2,64N2 buildvariant=user'
    if args.ufs_recovery: cmd=b'bootopt=64S3,32N2,64N2 buildvariant=eng'
    h[64:64+len(cmd)]=cmd
    legacy=hashlib.sha1()
    for section in (kernel,rd,b'',overlay,table):
        legacy.update(section+struct.pack('<I',len(section)))
    h[576:596]=legacy.digest()
    struct.pack_into('<IQIIQ',h,1632,len(overlay),overlay_off,1660,len(table),0x4bc80000)
    image=h+align(kernel)+align(rd)+align(overlay)+align(table)
    if len(image)>64*1024**2 or len(rd)>0x4000000: raise ValueError('image bounds')
    (build/('initramfs-ufs.cpio.gz' if ufs else 'initramfs.cpio.gz')).write_bytes(rd)
    file=out/('bomb-ufs-boot-test.img' if args.ufs_boot_test else 'bomb-ufs-recovery.img' if ufs else 'bomb-handoff-ram.img' if handoff else 'bomb-live-ram.img')
    file.write_bytes(image)
    (out/'SHA256SUMS').write_text(''.join(f'{digest(f)}  {f.name}\n' for f in [*sorted(out.glob('bomb-*.img')),root]))
    print('v2, bytes: kernel',len(kernel),'ramdisk',len(rd),'dt_table',len(table),'image',len(image))
if __name__=='__main__': main()
