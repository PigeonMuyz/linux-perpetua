#!/usr/bin/env python3
"""Send a known live filesystem only after the matching initramfs asks for it."""
import argparse, glob, hashlib, os, re, select, sys, termios, time, tty
from pathlib import Path

def until(fd, events, seconds):
    end=time.monotonic()+seconds
    line=bytearray()
    while (left:=end-time.monotonic())>0:
        if not select.select([fd],[],[],left)[0]: break
        try: b=os.read(fd,1)
        except BlockingIOError: continue
        if not b: raise OSError('USB disconnected')
        if b!=b'\n':
            if len(line)>600: raise ValueError('unexpected console data')
            line.extend(b)
            continue
        txt=line.decode('ascii','replace').rstrip()
        line.clear()
        print(txt,flush=True)
        if txt.startswith('FAIL'): raise ValueError(txt)
        if any(txt.startswith(e) for e in events): return txt
    raise TimeoutError('USB timeout: '+','.join(events))

def write_bytes(fd,data):
    view=memoryview(data)
    while view:
        if not select.select([],[fd],[],45)[1]: raise TimeoutError('USB write timeout')
        try: n=os.write(fd,view[:16384])
        except BlockingIOError: continue
        if not n: raise OSError('USB write returned zero')
        view=view[n:]

def send(fd, image):
    with image.open('rb') as stream:
        size=os.fstat(stream.fileno()).st_size
        sha=hashlib.file_digest(stream,'sha256').hexdigest()
        stream.seek(0)
        request=until(fd,['BOMB-LIVE/1 '],25)
        if request!=f'BOMB-LIVE/1 {size} {sha}':
            raise ValueError('device requested a different image, no data sent')
        write_bytes(fd,f'SEND {sha}\n'.encode())
        until(fd,['READY'],30)
        sent=0
        while block:=stream.read(1<<20):
            write_bytes(fd,block)
            sent+=len(block)
            if sent%(64<<20)==0 or sent==size:
                print(f'{sent}/{size}',flush=True)
        until(fd,['ROOT_OK'],420)
        print('Root verified and mounted. Waiting for the session socket.',flush=True)
        until(fd,['SESSION_SOCKET_READY'],190)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    here=Path(__file__).resolve().parent
    parser.add_argument('--port',help='USB ACM of Denial-Bomb-Live')
    parser.add_argument('--image',type=Path,default=here.parent/'out/denial-bomb.squashfs')
    args=parser.parse_args()
    names=[args.port] if args.port else sorted(glob.glob('/dev/cu.usbmodem*')+glob.glob('/dev/ttyACM*'))
    if len(names)!=1:
        sys.exit(f'Expected one Denial USB ACM port, specify --port if needed. Found {names}')
    if not re.fullmatch(r'/dev/(cu\.usbmodem[\w.-]+|ttyACM\d+)',names[0]):
        sys.exit('Expected USB ACM serial port')
    fd=os.open(names[0],os.O_NOCTTY|os.O_NONBLOCK|os.O_RDWR)
    try:
        tty.setraw(fd,termios.TCSANOW)
        send(fd,args.image)
    finally:
        os.close(fd)
if __name__=='__main__': main()
