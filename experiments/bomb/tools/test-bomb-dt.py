#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Compare the built-in UFS DT against the handset's merged vendor tables."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from overlay import check, overlays

ROOT = Path(__file__).resolve().parents[1]


def prop(tree, node, key):
    return subprocess.check_output(['fdtget', '-t', 'bx', tree, node, key]).strip()


def cpus(tree):
    children = subprocess.check_output(['fdtget', '-l', tree, '/cpus'], text=True)
    return sorted(tuple(prop(tree, '/cpus/' + node, key)
                        for key in ('reg', 'compatible', 'enable-method'))
                  for node in children.split() if node.startswith('cpu@'))


def verify(vendor, built):
    def match(node, keys, stock=None):
        for key in keys.split():
            check(prop(built, node, key) == prop(vendor, stock or node, key),
                  f'{node} {key} differs from vendor')

    topology = cpus(built)
    check(len(topology) == 8 and topology == cpus(vendor), 'CPU topology')
    match('/dvfsp@11bc00', 'reg L-table B-table CCI-table state imax_state change_flag '
          'little-rise-time little-down-time big-rise-time big-down-time', '/dvfsp@0011bc00')
    for group in ('big', 'little'):
        for index in range(4):
            prefix = f'/thermal-zones/cpu-{group}{index}-thermal/'
            for trip, millidegrees in [('trip', 70000), ('crit', 115000)]:
                raw = subprocess.check_output(['fdtget', '-t', 'u', built,
                                               prefix + 'trips/' + trip, 'temperature'])
                check(int(raw) == millidegrees, prefix + trip)
            check(prop(built, prefix + 'cooling-maps/map0', 'trip') ==
                  prop(built, prefix + 'trips/trip', 'phandle'), prefix + 'cooling')
    print('PASS 8 CPU types, MPIDRs and PSCI methods, 3 stock DVFS tables and 8 thermal maps')
    for name in ('/btif@1100c000', '/wifi@18000000', '/consys@18002000'):
        match(name, 'compatible reg interrupts')
    for node, handle in [('consys', '/consys@18002000'), ('wifi', '/wifi@18000000')]:
        pool = f'/reserved-memory/{node}-reserve-memory'
        match(pool, 'compatible size alignment no-map alloc-ranges')
        check(prop(built, handle, 'memory-region') == prop(built, pool, 'phandle'), node)
    print('PASS MT6873 BTIF, WMT and Wi-Fi MMIO ranges, IRQs, DMA constraints and pool references')
    for supply, rail in [('vcn18','vcn18'), ('vcn13','vcn13'), ('vcn33_1_bt','vcn33_1'),
                         ('vcn33_1_wifi','vcn33_1'), ('vcn33_2_wifi','vcn33_2')]:
        path = '/pwrap@10026000/pmic/regulators/ldo_' + rail
        match(path, 'regulator-min-microvolt regulator-max-microvolt regulator-enable-ramp-delay',
              '/pwrap@10026000/mt6359-pmic/mt6359regulator/ldo_' + supply)
        check(prop(built, '/consys@18002000', supply + '-supply') ==
              prop(built, path, 'phandle'), supply)
    print('PASS five stock connectivity supply constraints and regulator references')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dtb', type=Path, nargs='?', default=ROOT/'build/builtin-ufs.dtb')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as workspace:
        base, overlay, stock = [Path(workspace)/n for n in ('base.dtb','overlay.dtbo','stock.dtb')]
        dt, = overlays(ROOT/'private/inputs/reference-dtb.img')
        dto, = overlays(ROOT/'private/reference-dtbo.img')
        base.write_bytes(dt)
        overlay.write_bytes(dto)
        subprocess.run(['fdtoverlay', '-i', base, '-o', stock, overlay], check=True)
        verify(stock, args.dtb)
