#!/usr/bin/env python3
"""Request a single signed restart on the bomb USB development image (macOS)."""
import base64
import os
from pathlib import Path
import re
import select
import subprocess
import tempfile
import termios
import time
import tty

ROOT = Path(__file__).resolve().parents[1]
PORT = '/dev/cu.usbmodembomb_ufs1'
CHALLENGE = re.compile(rb'BOMB-REBOOT/1 ([a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12})')


def request(nonce, key):
    if not CHALLENGE.fullmatch(b'BOMB-REBOOT/1 ' + nonce):
        raise ValueError('invalid challenge')
    if key.stat().st_mode & 0o077:
        raise PermissionError('reboot key must be private')
    with tempfile.NamedTemporaryFile() as message:
        message.write(b'BOMB-REBOOT/1 fastboot ' + nonce + b'\n')
        message.flush()
        sig = subprocess.check_output(['openssl', 'pkeyutl', '-sign', '-rawin',
                                       '-inkey', str(key), '-in', message.name])
    if len(sig) != 64:
        raise ValueError('expected an Ed25519 signature')
    return b'FASTBOOT ' + base64.b64encode(sig) + b'\n'


def read_lines(fd, seconds):
    buf = b''
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not select.select([fd], [], [], 0.5)[0]:
            continue
        chunk = os.read(fd, 4096)
        if not chunk:
            break
        buf += chunk
        while b'\n' in buf:
            line, buf = buf.split(b'\n', 1)
            yield line.rstrip(b'\r')
        if len(buf) > 4096:
            buf = b''


def main():
    io = subprocess.check_output(['ioreg', '-p', 'IOUSB', '-w0'])
    if io.count(b'Denial-Bomb-UFS@') != 1:
        raise SystemExit('Expected one attached Denial-Bomb-UFS test phone')
    fd = os.open(PORT, os.O_NOCTTY | os.O_RDWR | os.O_NONBLOCK)
    try:
        tty.setraw(fd, termios.TCSANOW)
        termios.tcflush(fd, termios.TCIFLUSH)
        sent = set()
        for line in read_lines(fd, 32):
            if sent and line == b'BOMB-REBOOT/1 ACK':
                print('Signed reboot acknowledged. Checking Fastboot.', flush=True)
                break
            challenge = CHALLENGE.fullmatch(line)
            if challenge and line not in sent:
                data = request(challenge[1], ROOT / 'private/reboot.pem')
                if os.write(fd, data) != len(data):
                    raise SystemExit('Short USB write')
                sent.add(line)
        else:
            raise SystemExit('No signed reboot acknowledgment. Check the USB port and service.')
    finally:
        os.close(fd)
    for _ in range(60):
        devices = subprocess.check_output(['fastboot', 'devices'], timeout=4).splitlines()
        if len(devices) == 1 and devices[0].split()[-1] == b'fastboot':
            product = subprocess.check_output(['fastboot', 'getvar', 'product'],
                                              stderr=subprocess.STDOUT, timeout=5)
            if b'product: bomb' in product.splitlines():
                print('PASS product bomb is in Fastboot')
                return
        time.sleep(1)
    raise SystemExit('Phone did not return to Fastboot within 60 s')


if __name__ == '__main__':
    main()
