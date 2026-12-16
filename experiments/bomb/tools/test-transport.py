#!/usr/bin/env python3
"""Exercise actual BusyBox receiver code against a PTY, including bad hashes."""
import hashlib, os, pty, runpy, sys, tempfile, subprocess, tty
from pathlib import Path
base=Path(__file__).resolve().parents[1]
send=runpy.run_path(str(base/'tools/send-live.py'))['send']
init=(base/'initramfs/init').read_text()
busy=str(base/'build/busybox')
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp)
    payload=t/'sample'
    payload.write_bytes(bytes(range(256))*8192+b'\r\n\0')
    sha=hashlib.sha256(payload.read_bytes()).hexdigest()
    # Identical shell logic on a non-block-aligned binary with all byte values.
    receiver=init[init.index('stty raw'):init.index('mkdir -p /run/bomb/lower')]
    receiver=receiver.replace('file=/run/bomb/live.sqfs','file=received').replace('/run/bomb/probe.txt','probe')
    (t/'probe').write_text('DSI-1\n')
    receiver='exec 3<&0\n' + receiver
    receiver += 'echo ROOT_OK >&3; echo SESSION_SOCKET_READY >&3\n'
    for cmd in ('stty','sleep','grep','head','timeout','sha256sum'):
        (t/cmd).symlink_to(busy)
    for mismatch in (True,False):
        m,s=pty.openpty()
        tty.setraw(s)
        os.set_blocking(m,False)
        key='0'*64 if mismatch else sha
        env={'PATH':tmp+':/usr/bin:/bin','size':str(payload.stat().st_size),'hash':key}
        proc=subprocess.Popen([busy,'sh','-c',receiver],stdin=s,cwd=tmp,env=env)
        try:
            try: send(m,payload)
            except ValueError as e:
                if not mismatch or 'different image' not in str(e):raise
                assert not (t/'received').exists()
                print('PASS mismatch refused')
            else:
                assert not mismatch and proc.wait(timeout=5)==0
                assert payload.read_bytes()==(t/'received').read_bytes()
                print('PASS exact binary delivery')
        finally:
            proc.terminate()
            proc.wait()
            os.close(s)
            os.close(m)
