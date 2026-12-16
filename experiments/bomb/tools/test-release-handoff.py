#!/usr/bin/env python3
"""Compare release DTBs with a synthetic Pro input or an unmodified local OrangeFox FDT."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from gzip import decompress
from pathlib import Path
import re
from shutil import which
from struct import unpack_from
import subprocess as sp
import tempfile

from overlay import overlays

ROOT = Path(__file__).resolve().parents[1]


def run(*command):
    return sp.run(command, check=True, stdout=sp.PIPE).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', type=Path, default=ROOT/'upstream/perpetua')
    parser.add_argument('--image', type=Path, default=ROOT/'out/installed/recovery.img')
    parser.add_argument('--dtb', type=Path, default=ROOT/'build/builtin-ufs.dtb')
    parser.add_argument('--orangefox-fdt', type=Path, metavar='FILE',
                        help='use the capture as-is, including its own initrd bounds')
    parser.add_argument('--summary', action='store_true',
                        help='print only aggregate results (always used with --orangefox-fdt)')
    args = parser.parse_args()
    tree = args.tree.resolve()
    script = tree/'devices/handoff/test'
    src = tree/'arch/arm64/boot/dts'
    header = args.image.read_bytes()
    if header[:8] != b'ANDROID!' or unpack_from('<I', header, 40)[0] != 2:
        raise ValueError('expected the local recovery v2 image')
    ks, start, rs, ram = unpack_from('<4I', header, 8)
    page = unpack_from('<I', header, 36)[0]
    kernel = decompress(header[page:page+ks])
    end = start + unpack_from('<Q', kernel, 16)[0]
    if args.dtb.read_bytes() not in kernel or start != 0x40080000 or end > ram:
        raise ValueError('embedded board or load range mismatch')

    with tempfile.TemporaryDirectory() as scratch:
        tmp = Path(scratch)
        fixture = args.orangefox_fdt
        summary = args.summary or fixture is not None
        if fixture is not None:
            if not fixture.is_file():
                parser.error('a readable local OrangeFox FDT is required')
            source = 'unmodified OrangeFox FDT'
        else:
            source = 'synthetic bomb input'
            base, overlay, fixture = [tmp/name for name in ('base.dtb', 'vendor.dtbo', 'test.dtb')]
            dt, = overlays(ROOT/'private/inputs/reference-dtb.img')
            dto, = overlays(ROOT/'private/reference-dtbo.img')
            base.write_bytes(dt)
            overlay.write_bytes(dto)
            run('fdtoverlay', '-i', base, '-o', fixture, overlay)
            # Only the synthetic input gets the test image's initrd bounds.
            if which('fdtput'):
                run('fdtput', '-t', 's', fixture, '/', 'model', 'MT6875')
                for where, value in (('start',ram), ('end',ram+rs)):
                    run('fdtput', '-t', 'x', fixture, '/chosen', 'linux,initrd-'+where, '0', hex(value))
            else:
                # The local kernel build supplies dtc and fdtoverlay only.
                fixup = tmp/'synthetic.dts'
                fixup.write_text('/dts-v1/;\n/plugin/;\n'
                                 '&{/} { model = "MT6875"; };\n'
                                 '&{/chosen} {\n'
                                 f'  linux,initrd-start = <0 {ram:#x}>;\n'
                                 f'  linux,initrd-end = <0 {ram+rs:#x}>;\n'
                                 '};\n')
                run('dtc', '-I', 'dts', '-O', 'dtb', '-o', tmp/'fixup.dtbo', fixup)
                run('fdtoverlay', '-i', fixture, '-o', tmp/'synthetic.dtb', tmp/'fixup.dtbo')
                fixture = tmp/'synthetic.dtb'

        def check(name, builtin, expected):
            # The harness reports boot arguments and imported properties. Never
            # retain its diagnostics or request an output tree for a capture.
            result = sp.run([script, builtin, fixture, hex(start), hex(end)],
                            stdout=sp.DEVNULL, stderr=sp.DEVNULL)
            if result.returncode != expected:
                raise ValueError(f'{name} exit {result.returncode}, expected {expected}')
            return f'PASS {name} built-in vs {source} = {expected}'

        def peer(config):
            name = config.parent.name
            key = re.search(r'^CONFIG_BUILTIN_DTB_NAME="(.+)"', config.read_text(), re.M)
            dts = src/(key.group(1)+'.dts')
            text, dtb = tmp/(name+'.i'), tmp/(name+'.dtb')
            run('gcc','-E','-nostdinc','-undef','-D__DTS__','-x','assembler-with-cpp',
                '-I',tree/'include','-I',src,'-I',src/'qcom','-I',src/'mediatek',
                '-o',text,dts)
            run('dtc','-q','-I','dts','-O','dtb','-i',dts.parent,'-o',dtb,text)
            return check(name, dtb, 2)

        configs = sorted((tree/'devices').glob('*/kernel.config'))
        if len(configs) < 19:
            raise ValueError('release device configuration checkout is incomplete')
        own = check('bomb', args.dtb, 0)
        if not summary:
            print('Synthetic fixture only. No Android stock captures or cross-device boot tests.')
            print(f'Image bounds {start:#x}..{end:#x}, ramdisk {ram:#x}..{ram+rs:#x}')
            print(own)
        with ThreadPoolExecutor(3) as pool:
            for line in pool.map(peer, configs):
                if not summary:
                    print(line)
        if summary:
            print(f'PASS {source} | bomb accepted (exit 0) | '
                  f'{len(configs)}/{len(configs)} other built-ins declined (exit 2)')


if __name__ == '__main__':
    main()
