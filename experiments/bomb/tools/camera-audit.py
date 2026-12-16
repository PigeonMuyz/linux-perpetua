#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline camera resource audit for Xiaomi bomb. Never access the phone."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from overlay import check, overlays

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / 'docs/camera-resources.json'
IMAGES = {
    'private/inputs/reference-dtb.img': '57d03c8572861b34b27bd8d835a19bf822895d86d223b7d5eaa1da4eabcfc11d',
    'private/reference-dtbo.img': '5eb0f4669223fe2150372468c9b4c4505a4bca0c1d253d86617b6d27837a9d8d',
}
REV = '9be022c0db171ac622e528752410d613c0e4e64d'
HW = '/kd_camera_hw1@1a004000'
FAN = '/i2c7@11d00000/onsemi,ldo@35'
ROLES = ['main', 'sub', 'main_two', 'sub_two', 'main_three']


def tree(data):
    """Read a trusted v17 FDT into node/property bytes, preserving cell widths."""
    magic, size, offset, strings, _, version, _, _, nstr, nstruct = struct.unpack_from('>10I', data)
    end = offset + nstruct
    check(magic == 0xd00dfeed and version == 17 and
          max(end, strings + nstr) <= size <= len(data), 'invalid DTB header')
    nodes, stack = {}, []
    while offset + 4 <= end:
        token, = struct.unpack_from('>I', data, offset)
        offset += 4
        if token == 1:
            stop = data.index(0, offset, end)
            stack.append(data[offset:stop].decode('ascii'))
            offset = (stop + 4) & ~3
            path = '/'.join(stack) or '/'
            check(path not in nodes, 'duplicate DT node')
            nodes[path] = {}
        elif token == 2:
            stack.pop()
        elif token == 3:
            length, name = struct.unpack_from('>II', data, offset)
            offset += 8
            check(name < nstr and offset + length <= end, 'invalid DT property')
            start = strings + name
            key = data[start:data.index(0, start, strings + nstr)].decode('ascii')
            nodes['/'.join(stack) or '/'][key] = data[offset:offset + length]
            offset = (offset + length + 3) & ~3
        elif token == 9 and not stack:
            return nodes
        else:
            check(token == 4, 'invalid DT structure token')
    raise ValueError('truncated DTB')


def factory():
    work = ROOT / 'build/camera'
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        output = Path(temp) / 'merged.dtb'
        base, overlay = Path(temp) / 'base.dtb', Path(temp) / 'overlay.dtbo'
        for (name, digest), dest in zip(IMAGES.items(), [base, overlay]):
            image = ROOT / name
            check(hashlib.sha256(image.read_bytes()).hexdigest() == digest, 'wrong input ' + name)
            blob, = overlays(image)
            dest.write_bytes(blob)
        cmd = shutil.which('fdtoverlay') or ROOT / 'build/wifi-dt/fdtoverlay'
        subprocess.run([cmd, '-i', base, '-o', output, overlay], check=True)
        return tree(output.read_bytes())


def u32(data):
    return struct.unpack('>I', data)[0]


def cells(data):
    return list(struct.unpack('>%dI' % (len(data) // 4), data))


def strings(data):
    check(data.endswith(b'\0'), 'unterminated DT string')
    return data[:-1].decode('ascii').split('\0')


def enabled(node):
    return node.get('status', b'okay\0') in (b'ok\0', b'okay\0')


def clocks(nodes, refs, node):
    data = cells(node['clocks'])
    result = {}
    for name in strings(node['clock-names']):
        path = refs[data.pop(0)]
        width = u32(nodes[path]['#clock-cells'])
        check(len(data) >= width and name not in result, 'invalid clock specifier')
        result[name] = [path] + data[:width]
        del data[:width]
    check(not data, 'trailing clock cells')
    return result


def extract(nodes):
    refs = {u32(n['phandle']): p for p, n in nodes.items() if 'phandle' in n}
    hw = nodes[HW]
    check(enabled(hw) and strings(hw['compatible']) == ['mediatek,imgsensor'], 'imgsensor DT')
    names = strings(hw['pinctrl-names'])

    def pin(handle):
        return nodes[refs[u32(handle)] + '/pins_cmd_dat']

    def state(name):
        return pin(hw['pinctrl-' + str(names.index(name))])

    def gpio(prefix):
        low, high = state(prefix + '0'), state(prefix + '1')
        val = u32(low['pinmux'])
        check(val % 256 == 0 and low['pinmux'] == high['pinmux'] and
              'output-low' in low and 'output-high' in high, 'GPIO pair ' + prefix)
        return val >> 8

    def supply(node, key):
        provider = nodes[refs[u32(node[key + '-supply'])]]
        return strings(provider['regulator-name'])[0]

    buses, clients = {}, {}
    for path, node in nodes.items():
        if not re.fullmatch(r'/i2c[2478]@[0-9a-f]+', path):
            continue
        bus = str(u32(node['id']))
        check(enabled(node) and path.startswith('/i2c' + bus + '@'), path)
        reg = cells(node['reg'])
        buses[bus] = dict(path=path, mmio=hex(reg[1]), dma=hex(reg[5]),
                          irq=cells(node['interrupts']), clocks=clocks(nodes, refs, node),
                          scl=u32(node['scl-gpio-id']), sda=u32(node['sda-gpio-id']),
                          hz=u32(node['clock-frequency']))
        for p, child in nodes.items():
            if p.rsplit('/', 1)[0] != path or not (p.startswith(path + '/camera_') or p == FAN):
                continue
            name, addr = p.split('/')[-1].split('@')
            check(enabled(child) and int(addr, 16) == u32(child['reg']), p)
            clients[name] = dict(path=p, legacy_client=f'{bus}-{int(addr, 16):04x}')

    check(len(clients) == 14 and len(buses) == 4, 'camera I2C topology')
    slots = []
    for i, role in enumerate(ROLES):
        key, name = f'cam{i}_', 'camera_' + role
        clock_pin, fn = divmod(u32(state(key + 'mclk_off')['pinmux']), 256)
        check(fn == 0, 'MCLK idle mux')
        for drive in (2, 4, 6, 8):
            on = state(f'{key}mclk_{drive}mA')
            check(divmod(u32(on['pinmux']), 256) == (clock_pin, 1), key + 'mclk')
        dvdd = (supply(hw, key + 'vcamd') if key + 'vcamd-supply' in hw
                else 'gpio' + str(gpio(key + 'ldo_vcamd_')))
        slots.append(dict(slot=i, client=name, eeprom=f'camera_eeprom{i}',
                          af=name + '_af' if name + '_af' in clients else None,
                          factory_list=strings(hw[key + 'enable_sensor'])[0].split(),
                          rst=gpio(key + 'rst'), pnd=gpio(key + 'pnd'), mclk_pin=clock_pin,
                          avdd=supply(hw, key + 'vcama'), dvdd=dvdd,
                          dovdd=supply(hw, key + 'vcamio')))
        check(name in clients and slots[-1]['eeprom'] in clients, 'missing ' + name)
    default = pin(nodes[FAN]['pinctrl-0'])
    check('output-high' in default and u32(default['pinmux']) == 20 << 8, 'FAN53870 pinmux')
    af = nodes['/camera_af_hw_node']
    fan = dict(default_pinctrl=refs[u32(nodes[FAN]['pinctrl-0'])],
               default_high_gpio=u32(default['pinmux']) >> 8,
               af=supply(af, 'vcamaf'), ois=supply(af, 'vcamois'),
               init_uv={strings(n['regulator-name'])[0]: u32(n['init-voltage'])
                        for p, n in nodes.items() if p.startswith(FAN + '/')})
    blocks = {}
    for p, n in nodes.items():
        if re.match(r'^/(?:seninf(?:[1-8]|_top)|camsys(?:_raw[abc])?|cam[123]|camsv[1-8])@', p):
            _, addr, _, size = cells(n['reg'])
            blocks[p] = dict(mmio=hex(addr), size=hex(size), irq=cells(n.get('interrupts', b'')))
    check(len(blocks) == 24, 'camera block count')
    return dict(buses=buses, clients=clients, slots=slots, fan53870=fan, blocks=blocks,
                mipi_sel_gpio=gpio('cam_mipi_switch_sel_'),
                seninf_clocks=clocks(nodes, refs, nodes['/seninf_top@1a004000']))


def source_map(root):
    """Read selected source initializers from the pinned MiCode tree."""
    hashes = {}
    prefix = 'drivers/misc/mediatek/imgsensor/src/'
    common = prefix + 'common/v1_1/'
    platform = prefix + 'mt6873/camera_hw/'

    def read(path, cache=None):
        f = root / path
        if not f.is_file():  # Allow a flat, selected-file source cache.
            f = root / (cache or f.name)
        buf = f.read_bytes()
        hashes[path] = hashlib.sha256(buf).hexdigest()
        return re.sub(r'/\*.*?\*/|//[^\n]*', '', buf.decode('utf-8'), flags=re.S)

    def one(pattern, data):
        matches = re.findall(pattern, data, re.M)
        check(len(matches) == 1, 'missing/ambiguous source field ' + pattern)
        return matches[0]

    cfg = read('arch/arm64/configs/bomb_user_defconfig')
    check('CONFIG_MTK_PLATFORM="mt6873"' in cfg, 'not MT6873')
    modules = one(r'^CONFIG_CUSTOM_KERNEL_IMGSENSOR="([^"]+)"', cfg).split()
    check(len(set(modules)) == len(modules) == 10, 'sensor list')
    check(re.search(r'\.addr\s*=\s*id\s*>>\s*1', read(common + 'imgsensor_i2c.c')),
          'write ID conversion changed')
    board = read(platform + 'imgsensor_cfg_table.c')
    ids_header = read('drivers/misc/mediatek/imgsensor/inc/kd_imgsensor.h')
    check('#define MIPI_SWITCH' in read(platform + 'imgsensor_platform.h'), 'no MIPI switch')
    profiles = {}
    for module in modules:
        stem = module.split('_mipi_raw')[0]
        ending = ('_mipi_Sensor.c' if stem.startswith('gc5035') else
                  'mipiraw_Sensor_bomb.c' if stem.startswith('s5k3t2') else 'mipiraw_Sensor.c')
        folder = common + module + '/'
        if stem.startswith('s5k3t2'):
            makefile = read(folder + 'Makefile', stem + '-Makefile')
            check('ifeq ($(CONFIG_MTK_PLATFORM), "mt6873")\nobj-y += ' + stem +
                  'mipiraw_Sensor_bomb.o' in makefile, 'S5K3T2 Makefile variant')
        source = read(folder + stem + ending)
        # MiCode adds one to Sunny IDs after reading a module ID. Keep that
        # logical ID separate from the two chip registers common to both vendors.
        identify = one(r'return_sensor_id\(void\)\s*\{([^}]+)\}', source)
        registers = re.findall(r'read_cmos_sensor(?:_8)?\((0x[\da-fA-F]+)\)', identify)
        check(len(registers) == 2, 'ambiguous chip ID registers ' + module)
        chip = one(r'^#define\s+' + stem.upper() + r'_SENSOR_ID\s+\(?(0x[\da-fA-F]+)', ids_header)
        raw = one(r'^\s*\.i2c_addr_table\s*=\s*\{([^}]+)\}', source)
        ids = [int(i.strip(), 0) for i in raw.split(',') if i.strip()]
        check(ids.pop() == 255 and ids and all(0 < i < 255 and not i % 2 for i in ids), module)
        block = one(r'SENSOR_DRVNAME_' + module.upper() + r',([^#]+)#endif', board)
        profiles[module] = dict(
            raw_chip_id=f'0x{int(chip, 16):04x}', chip_id_registers=[x.lower() for x in registers],
            write_id=[hex(i) for i in ids], addr7=[hex(i >> 1) for i in ids],
            mclk_mhz=int(one(r'^\s*\.mclk\s*=\s*(\d+)', source)),
            phy=one(r'^\s*\.mipi_sensor_type\s*=\s*(\w+)', source),
            lanes_or_trios=int(one(r'^\s*\.mipi_lane_num\s*=\s*SENSOR_MIPI_(\d+)_LANE', source)),
            dvdd_sequence_token=one(r'\{DVDD,\s*(Vol_\d+)', block))
    return dict(revision=REV, sha256=hashes, profiles=profiles)


def audit_dt(built, resources):
    dt = tree(built.read_bytes())
    check('xiaomi,bomb' in strings(dt['/']['compatible']), 'UFS DTB for another device')
    # Match the controller's first MMIO address even if the node is renamed.
    addresses = {int(info['mmio'], 16) for group in ('buses', 'blocks')
                 for info in resources[group].values()}
    for path, node in dt.items():
        if not enabled(node) or 'compatible' not in node:
            continue
        parent = dt.get(path.rsplit('/', 1)[0] or '/', {})
        if 'reg' in node and parent.get('#address-cells') == struct.pack('>I', 2):
            check(int.from_bytes(node['reg'][:8], 'big') not in addresses, 'camera MMIO ' + path)
        if re.search(r'@[0-9a-fA-F]+$', path):
            addr = int(path.rsplit('@', 1)[1], 16)
            check(addr not in addresses, 'review newly enabled camera resource ' + path)
        check('onsemi,fan53870' not in strings(node['compatible']), 'review FAN53870 activation')
    print('CAMERA PASS no factory camera controllers enabled in UFS DTB')


def audit_linux(root, profiles):
    media = root / 'drivers/media'
    sensor = media / 'i2c'
    kconfig = (sensor / 'Kconfig').read_text()
    listed = set(re.findall(r'^config VIDEO_(\w+)', kconfig, re.M))
    names = {re.split(r'sunny|ofilm', name)[0].upper() for name in profiles}
    check(names & listed == {'HI847'}, 'reassess camera drivers in media/i2c')
    hi847 = (sensor / 'hi847.c').read_text()
    check(re.search(r'#define HI847_MCLK\s+19200000\b', hi847) and
          re.search(r'#define HI847_DATA_LANES\s+4\b', hi847) and
          '.acpi_match_table' in hi847 and '.of_match_table' not in hi847, 'reassess HI847')
    platform = media / 'platform/mediatek'
    check({p.name for p in platform.iterdir() if p.is_dir()} ==
          {'mdp', 'mdp3', 'vpu', 'vcodec', 'jpeg'}, 'reassess MediaTek media platform')
    print('CAMERA Linux media audit: HI847 driver requires 19.2 MHz / 4 lanes, board 24 MHz / 2')
    print('CAMERA no dedicated SENINF or CAMSV subdirectory in drivers/media/platform/mediatek')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--micode', type=Path, help='local Xiaomi_Kernel_OpenSource at ' + REV)
    parser.add_argument('--dump', action='store_true', help='write only JSON to stdout, requires --micode')
    parser.add_argument('--check-inactive', type=Path, metavar='UFS_DTB',
                        help='reject enabled camera controllers in this pre-probe build')
    parser.add_argument('--config', type=Path, help='report media core and relevant drivers')
    parser.add_argument('--linux', type=Path, help='audit Linux 7.2.12 media sources')
    args = parser.parse_args()
    if args.dump and (not args.micode or args.check_inactive or args.config or args.linux):
        parser.error('--dump requires --micode and no other checks')
    baseline = None if args.dump else json.loads(SNAPSHOT.read_text())
    micode = source_map(args.micode) if args.micode else baseline['micode']
    check(micode['revision'] == REV, 'MiCode source revision')
    resources = extract(factory())
    profiles = micode['profiles']
    matched = []
    for slot in resources['slots']:
        slot['candidates'] = [m for m in slot['factory_list'] if m in profiles]
        check(len(slot['candidates']) == 2, 'candidate count for ' + slot['client'])
        matched.extend(slot['candidates'])
    check(sorted(matched) == sorted(profiles), 'ambiguous sensor mapping')
    report = dict(factory_sha256=IMAGES, micode=micode, factory=resources)
    if args.dump:
        print(json.dumps(report, indent=2, sort_keys=True))
        return
    for key, val in report.items():
        check(baseline[key] == val, key + ' differs from reviewed camera map')
    print('CAMERA PASS 5 slots, 14 legacy clients, 24 camera blocks, 10 candidate modules')
    print('CAMERA MiCode ' + ('sources rechecked' if args.micode else 'pinned snapshot only'))
    if args.check_inactive:
        audit_dt(args.check_inactive, resources)
    if args.linux:
        audit_linux(args.linux, profiles)
    if args.config:
        config = dict(re.findall(r'^CONFIG_(\w+)=(y|m)$', args.config.read_text(), re.M))
        for keys in ('MEDIA_SUPPORT MEDIA_CONTROLLER VIDEO_DEV VIDEO_V4L2_I2C',
                     'VIDEO_V4L2_SUBDEV_API V4L2_FWNODE VIDEO_HI847 MTK_IOMMU'):
            print('CAMERA ' + ' '.join(f"{k}={config.get(k, 'n')}" for k in keys.split()))
    print('CAMERA physical sensor IDs unknown, streaming untested')


if __name__ == '__main__':
    try:
        main()
    except (OSError, KeyError, IndexError, ValueError, struct.error, subprocess.CalledProcessError) as e:
        sys.exit(f'CAMERA audit failed: {e}')
