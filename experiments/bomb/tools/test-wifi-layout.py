#!/usr/bin/env python3
"""Exercise the actual read-only vendor lookup against synthetic LP tables."""
from pathlib import Path
import struct
import tempfile
import subprocess

loader = (Path(__file__).resolve().parents[1]/'initramfs/ufs-wifi').read_text()
parse = loader[loader.index('u32()'):loader.index('loop=\n')]
# A small file represents only the LP metadata. The real size check is kept.
script = '''set -eu
blockdev() { echo "$test_size"; }
super=$1
test_size=$2
''' + parse + 'layout\n'


def example(filename, *, header=128, slot_name=b'vendor', shift=0, count=1, kind=0,
            source=0, length=2881152, size=9126805504, vendor_index=0, valid=False):
    base = 12288
    data = bytearray(16384)
    struct.pack_into('<I', data, 4096, 0x616c4467)
    struct.pack_into('<IHHI', data, base, 0x414c5030, 10, 0, header)
    struct.pack_into('<I', data, base+44, 256)
    struct.pack_into('<IIIIII', data, base+80, 0, 2, 52, 104, 1, 24)
    struct.pack_into('<36sIIII', data, base+header+vendor_index*52, slot_name, 1, 0, count, 1)
    struct.pack_into('<QIQI', data, base+header+104, length, kind, 3564544+shift, source)
    filename.write_bytes(data)
    result = subprocess.run(['bash','-c',script,'test',filename,str(size)], timeout=5)
    if (result.returncode == 0) != valid or data != filename.read_bytes():
        raise RuntimeError('LP validation or read-only invariant failed')


with tempfile.TemporaryDirectory() as tmp:
    f = Path(tmp)/'super-header'
    example(f, valid=True)
    example(f, header=256, vendor_index=1, valid=True)
    for change in [dict(slot_name=b'vendor_a'), dict(shift=1), dict(count=2), dict(kind=1),
                   dict(source=1), dict(length=1), dict(size=1), dict(header=192)]:
        example(f, **change)
print('PASS 2 recognized layouts, 8 rejected layouts, synthetic input unchanged')
