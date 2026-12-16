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
prefix = re.compile(r'^(?:BOMB-(?:UFS|DIAG)/1|STATE|NET|CPU|THERMAL|GPU|WIFI|DENIAL|SESSION_SOCKET_READY|SYSTEM|DRM|DRIVER|PANEL|INPUT|KERNEL|UNIT|SESSION|FAILED)(?: |$)')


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
                line = raw.decode('ascii', 'ignore').strip()
                if serial['CHALLENGE'].fullmatch(raw):
                    line = 'BOMB-DIAG/1 REBOOT_READY'
                if not prefix.match(line) or line in seen or not line.isprintable():
                    continue
                if re.search(r'(?i)(?:[0-9a-f]{2}:){5}[0-9a-f]{2}|ssid|password|serialno|credential|cookie|token|BOMB-REBOOT/', line):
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
