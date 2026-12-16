#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Backport the pinned Perpetua handoff to a fresh MT6873 test source tree."""
from pathlib import Path
import shutil, subprocess
p=Path(__file__).resolve().parents[1]
src=p/'upstream/perpetua'
arm=Path('arch/arm64')
if subprocess.check_output(['git','-C',str(src),'rev-parse','HEAD'],text=True).strip() != 'f52d38d3a2d0b298f4d42c188f8bacd5a62967c9':
    raise SystemExit('use the pinned Perpetua commit')
def before(path,marker,addition):
    s=path.read_text()
    assert s.count(marker)==1 and addition not in s, path
    path.write_text(s.replace(marker,addition+marker))
def excerpt(f,start,end):
    s=(src/f).read_text()
    return s[s.index(start):s.index(end,s.index(start))]
cfg=arm/'Kconfig'
before(cfg,'config EFI_STUB\n',excerpt(cfg,'config ARM64_FDT_HANDOFF\n','config EFI_STUB\n'))
header=arm/'include/asm/setup.h'
before(header,'static inline bool arch_parse_debug_rodata',excerpt(header,'void *fdt_handoff(','static inline bool arch_parse_debug_rodata'))
kernel=arm/'kernel'
shutil.copyfile(src/kernel/'fdt-handoff.c',kernel/'fdt-handoff.c')
assert 'stock-device-compatible' in (kernel/'fdt-handoff.c').read_text()
with (kernel/'Makefile').open('a') as writer:
    writer.write('\nobj-$(CONFIG_ARM64_FDT_HANDOFF) += fdt-handoff.o\n')
setup=kernel/'setup.c'
before(setup,'static void __init setup_machine_fdt(',excerpt(setup,'/*\n * Swaps the bootloader','static void __init setup_machine_fdt('))
before(setup,'\t/*\n\t * dt_virt is a fixmap',excerpt(setup,'\tif (IS_ENABLED(CONFIG_ARM64_FDT_HANDOFF)','\t/*\n\t * dt_virt is a fixmap'))
d=arm/'boot/dts/mediatek'
shutil.copyfile(p/'handoff/mt6873-xiaomi-bomb-handoff.dts',d/'mt6873-xiaomi-bomb-handoff.dts')
with (d/'Makefile').open('a') as writer:
    writer.write('\ndtb-$(CONFIG_ARCH_MEDIATEK) += mt6873-xiaomi-bomb-handoff.dtb\n')
subprocess.run(['bash','scripts/config','-e','ARM64_FDT_HANDOFF','--set-str','BUILTIN_DTB_NAME','mediatek/mt6873-xiaomi-bomb-handoff'],check=True)
