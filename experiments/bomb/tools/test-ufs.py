#!/usr/bin/env python3
"""Offline integrity checks for the separate, unsigned recovery experiment."""
from pathlib import Path
from hashlib import sha1, sha256, file_digest
from struct import unpack_from, pack
from gzip import decompress
import stat, sys

root = Path(__file__).resolve().parents[1]
test_boot = sys.argv[1:] == ['--ufs-boot-test']
img = (root / ('out/bomb-ufs-boot-test.img' if test_boot else 'out/bomb-ufs-recovery.img')).read_bytes()
kernel_size, addr, ram_size, ram_addr, second, _, tags, page, version, _ = unpack_from('<10I', img, 8)
overlay_size, offset, hsize, dtlen, dtaddr = unpack_from('<IQIIQ', img, 1632)
def check(cond, reason):
    if not cond:
        raise ValueError(reason)

def up(n, m):
    return (n + m - 1) // m * m

check(img[:8] == b'ANDROID!' and (version, hsize, page, second) == (2, 1660, 2048, 0), 'header')
check((addr, ram_addr, dtaddr) == (0x40080000, 0x47c80000, 0x4bc80000) and tags == dtaddr, 'addresses')
rd = page + up(kernel_size, page)
if test_boot:
    check(offset == overlay_size == 0, 'normal boot must use external DTBO')
    check(unpack_from('<I',img,44)[0] == 0x18000176, 'OS version')
    check(img[64:576].split(b'\0')[0] == b'bootopt=64S3,32N2,64N2 buildvariant=user', 'boot args')
    offset = rd + up(ram_size,page)
check(rd + up(ram_size, page) == offset, 'DTBO offset')
dt = offset + up(overlay_size, page)
check(dt + up(dtlen, page) == len(img), 'unexpected padding or content')
kernel, ram = img[page:page + kernel_size], img[rd:rd + ram_size]
overlay, table = img[offset:offset + overlay_size], img[dt:dt + dtlen]
if not test_boot: check(sha256(overlay).hexdigest() == '5eb0f4669223fe2150372468c9b4c4505a4bca0c1d253d86617b6d27837a9d8d', 'overlay')
check(sha256(table).hexdigest() == '57d03c8572861b34b27bd8d835a19bf822895d86d223b7d5eaa1da4eabcfc11d', 'DT table')
h = sha1()
for part in (kernel, ram, b'', overlay, table):
    h.update(part + pack('<I', len(part)))
check(h.digest() == img[576:596], 'legacy ID')
print('PASS v2 header, component layout, reference tables and legacy ID')
raw = decompress(kernel)
builtin = (root / 'build/builtin-ufs.dtb').read_bytes()
check(raw[56:60] == b'ARM\x64' and builtin in raw and b'maxim,ds28e16' in builtin, 'built-in FDT')
span, = unpack_from('<Q', raw, 16)
check(len(raw) <= span and addr + span <= ram_addr and ram_addr + ram_size <= dtaddr, 'memory overlap')
print('PASS ARM64 kernel, load ranges and embedded DTB')
b = decompress(ram)
files = {}
i = 0
while True:
    check(b[i:i+6] == b'070701', 'cpio magic')
    values = [int(b[j:j+8], 16) for j in range(i + 6, i + 110, 8)]
    j = i + 110
    name = b[j:j + values[11] - 1].decode()
    check(name not in files and not name.startswith('/') and '..' not in name.split('/'), 'cpio path')
    j = up(j + values[11], 4)
    end = j + values[6]
    check(end <= len(b), 'truncated cpio')
    if name == 'TRAILER!!!':
        break
    files[name] = (values[1], b[j:end])
    i = up(end, 4)
check(files['init'] == (0o100755, (root / 'initramfs/init-ufs').read_bytes()), 'init script')
check(files['bin/sh'] == (stat.S_IFLNK | 0o777, b'busybox'), 'shell')
check(files['bin/busybox'][1][18:20] == b'\xb7\0', 'ARM64 userspace')
payload = root / 'out/denial-bomb.squashfs'
with payload.open('rb') as f:
    digest = file_digest(f, 'sha256').hexdigest()
check(files['payload'][1] == f'{payload.stat().st_size} {digest}\n'.encode(), 'payload binding')
print('PASS initramfs, BusyBox, init, length and SHA-256 of system image')
if 'reboot.pub' in files:
    check(files['reboot.pub'] == (0o100400, (root/'build/reboot.pub').read_bytes()), 'reboot public key')
    for name, mode in [('ufs-reboot',0o100700),('ufs-reboot.service',0o100644)]:
        check(files[name] == (mode, (root/'initramfs'/name).read_bytes()), name)
    check(b'PRIVATE KEY-----' not in b, 'secret in initrd')
    print('PASS signed bootloader restart service and public key only')
else:
    check('ufs-reboot' not in files and 'ufs-reboot.service' not in files, 'unexpected serial control')
    print('PASS read-only USB diagnostics without reboot service')

if 'bomb-shutdown' in files:
    check(files['bomb-shutdown'] == (0o100700, (root/'build/bomb-shutdown').read_bytes()), 'exitrd')
    check(b'state.ext4' in files['init'][1], 'state init')
    print('PASS persistent overlay and ARM64 exitrd')
