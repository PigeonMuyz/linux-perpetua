#!/usr/bin/env python3
"""Check that the ARM64 post-MMU jump can follow LK's 0x40080000 placement."""
import argparse
import gzip
import re
import struct
import subprocess
from pathlib import Path

def command(*args):
    return subprocess.check_output(args, text=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path)
    parser.add_argument("kernel", type=Path)
    args = parser.parse_args()
    raw = gzip.decompress(args.kernel.read_bytes())
    offset, span = struct.unpack_from("<QQ", raw, 8)
    if raw[56:60] != b"ARM\x64" or not span or offset:
        raise SystemExit("expected a modern ARM64 Image with zero text offset")
    symbols = {}
    for line in command("nm", "-n", args.elf).splitlines():
        cols = line.split()
        if len(cols) == 3 and cols[2] in ("_text", "_end", "__primary_switched"):
            symbols[cols[2]] = int(cols[0], 16)
    start = symbols["_text"]
    if span != symbols["_end"] - start:
        raise SystemExit("ELF and raw Image differ in span")
    target = symbols["__primary_switched"]
    asm = command("objdump", "-d", "--disassemble=__primary_switch", args.elf)
    match = re.search(r"ldr\s+x8,\s*([0-9a-f]+)\s+<.*>.*?br\s+x8", asm, re.S)
    if not match:
        raise SystemExit("unknown post-MMU jump sequence")
    slot = int(match[1], 16)
    literal, = struct.unpack_from("<Q", raw, slot - start)
    # Parse ELF64 section data directly. Binutils' text format for a
    # compressed RELR bitmap differs between versions.
    elf = args.elf.read_bytes()
    if elf[:6] != b"\x7fELF\x02\x01":
        raise SystemExit("expected little endian ELF64")
    shoff, = struct.unpack_from("<Q", elf, 40)
    stride, count = struct.unpack_from("<HH", elf, 58)
    delta = 0x40080000 % (2 * 1024 * 1024)
    resolved = literal
    kind = "missing"
    for i in range(count):
        pos = shoff + i * stride
        section_type, = struct.unpack_from("<I", elf, pos+4)
        if section_type not in (4, 19):  # SHT_RELA, SHT_RELR
            continue
        addr, fileoff, length = struct.unpack_from("<QQQ", elf, pos+16)
        if addr < start:
            continue
        data = elf[fileoff:fileoff+length]
        if data != raw[addr-start:addr-start+length]:
            raise SystemExit("ELF relocation table differs from Image")
        if section_type == 4:
            for dest, info, addend in struct.iter_unpack("<QQQ", data):
                if dest == slot and (info & 0xffffffff) == 1027:
                    resolved, kind = addend + delta, "RELA"
            continue
        base = 0
        for entry, in struct.iter_unpack("<Q", data):
            if entry & 1:
                bit, rem = divmod(slot - base, 8)
                hit = rem == 0 and 0 <= bit < 63 and entry & (2 << bit)
                base += 63 * 8
            else:
                hit = entry == slot
                base = entry + 8
            if hit:
                resolved, kind = literal + delta, "RELR"
    print(f"LK load 0x40080000, ARM64 text offset {offset:#x}, virtual displacement {delta:#x}")
    print(f"post-MMU literal at {slot:#x}, relocation {kind}")
    print(f"simulated target {resolved:#x}, expected {target + delta:#x}")
    if resolved != target + delta:
        raise SystemExit("FAIL post-MMU target does not point to __primary_switched")
    print("PASS relocated post-MMU target")

if __name__ == "__main__":
    main()
