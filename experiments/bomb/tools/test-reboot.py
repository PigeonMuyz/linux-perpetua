#!/usr/bin/env python3
"""Linux PTY integration test with a disposable key and fake systemctl."""
import os
import pty
import runpy
import subprocess
import tempfile
from pathlib import Path

tools = Path(__file__).resolve().parent
client = runpy.run_path(str(tools / 'reboot-fastboot.py'))
script = (tools.parent / 'initramfs/ufs-reboot').read_text()
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    key = tmp / 'host.pem'
    subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',key],check=True)
    subprocess.run(['openssl','pkey','-in',key,'-pubout','-out',tmp/'reboot.pub'],check=True)
    master, slave = pty.openpty()
    assert script.count('systemctl reboot --reboot-argument=bootloader') == 1
    script = script.replace('/dev/ttyGS0',os.ttyname(slave)).replace('/run/bomb',str(tmp))
    script = script.replace('systemctl reboot --reboot-argument=bootloader',
                            'printf success >' + str(tmp/'done'))
    proc = subprocess.Popen(['bash','-c',script],stdin=subprocess.DEVNULL)
    try:
        lines = client['read_lines'](master,24)
        first = next(lines)
        nonce = client['CHALLENGE'].fullmatch(first)[1]
        sign = client['request'](nonce,key)
        os.write(master,b'REBOOT\n'+sign.replace(b'FASTBOOT ',b'FASTBOOT \x00')+
                 sign[:9]+b'A'*85+b'Q==\n'+b'Z'*112+sign)
        for line in lines:
            assert line != b'BOMB-REBOOT/1 ACK', 'invalid signature accepted'
            if line != first:
                break
        assert line != first, 'nonce never rotated'
        os.write(master,sign)
        assert next(lines) == line and not (tmp/'done').exists(), 'expired request accepted'
        print('PASS malformed, oversized, wrong signature and stale request rejected')
        os.write(master,client['request'](client['CHALLENGE'].fullmatch(line)[1],key))
        assert next(lines) == b'BOMB-REBOOT/1 ACK'
        assert proc.wait(timeout=4)==0 and (tmp/'done').read_text() == 'success'
        print('PASS exactly one valid request accepted by test service')
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=4)
        os.close(master)
        os.close(slave)
