#!/usr/bin/env python3
"""Read only bomb diagnostic frames from one attached development device."""
import argparse
import os
from pathlib import Path
import re
import runpy
import subprocess
import termios
import time
import tty

serial = runpy.run_path(str(Path(__file__).with_name('reboot-fastboot.py')))
prefix = re.compile(r'^(?:BOMB-(?:UFS|DIAG)/1|NET|CPU|THERMAL|GPU|WIFI|DENIAL|SESSION_SOCKET_READY|SYSTEM|DRM|DRIVER|PANEL|INPUT|KERNEL|UNIT|SESSION|FAILED)(?: |$)')
private = re.compile(r'(?i)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}|ssid|password|serialno|credential|cookie|token|authorization|BOMB-REBOOT/')
# Match the entire diagnostic record. Never print an arbitrary log, raw sensor
# reading, filesystem path or device name just because its prefix is known.
binding = r'(?:absent|bound|unbound)'
aggregates = re.compile(
    r'CAMERA v4l2_class=[01] media_bus=[01] media_nodes=\d{1,5} subdev_nodes=\d{1,5} '
    r'video_nodes=\d{1,5} known_processing=\d{1,5} capture=untested'
    rf'|CAMERA i2c2={binding} i2c4={binding} i2c7={binding} i2c8={binding} seninf_top={binding} camsys={binding}'
    r'|SENSOR spi2=(?:bound|missing) i2c1=(?:bound|missing)'
    r'|SENSOR (?:lsm6dso|ak09918) id=(?:verified|read-failed|mismatch|unconfirmed)'
    r'|SENSOR (?:accel|gyro|magn) (?:xyz=(?:nonzero|all-zero)|sample=(?:buffer-active|unavailable))'
    r'|SENSOR iio accel=[01] gyro=[01] magn=[01]'
    r'|SENSOR steinerd (?:unavailable|Has(?:Accel|Gyro|Compass|Orientation|Light|Proximity)=[01])'
    r'|STATE native userdata migrated=(?:yes|no)'
    r'|STATE root_kib=\d{1,18} used_kib=\d{1,18} free_kib=\d{1,18}'
    r'|STATE (?:verified previous boot marker|first mounted|volatile userdata requires a filesystem check)'
    r'|STATE ext4 journal replay complete, clean carrier, no recorded errors'
    r'|STATE existing user settings files= *\d{1,10}'
    r'|STATE carrier valid=[01] features=\d{1,10} errors=\d{1,10}'
)


def diagnostic(raw):
    if serial['CHALLENGE'].fullmatch(raw):
        return 'BOMB-DIAG/1 REBOOT_READY'
    if not raw.isascii():
        return None
    line = raw.decode('ascii')
    if not line.isprintable() or private.search(line):
        return None
    if aggregates.fullmatch(line) or prefix.match(line):
        return line.rstrip()
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, default=155)
    args = parser.parse_args()
    until = time.monotonic() + args.seconds
    seen = set()
    while time.monotonic() < until:
        port = serial['PORT']
        if (not os.path.exists(port) or
                subprocess.check_output(['ioreg', '-p', 'IOUSB', '-w0']).count(b'Denial-Bomb-UFS@') != 1):
            time.sleep(0.5)
            continue
        fd = os.open(port, os.O_NOCTTY | os.O_NONBLOCK | os.O_RDWR)
        try:
            tty.setraw(fd, termios.TCSANOW)
            for raw in serial['read_lines'](fd, until - time.monotonic()):
                line = diagnostic(raw)
                if line is None or line in seen:
                    continue
                print(time.strftime('%H:%M:%S'), line[:360], flush=True)
                seen.add(line)
                if line == 'BOMB-DIAG/1 END' or 'STOP ' in line:
                    return
        except OSError:
            time.sleep(0.5)
        finally:
            os.close(fd)
    if not seen:
        raise SystemExit('No USB diagnostic frames received.')


if __name__ == '__main__':
    main()
