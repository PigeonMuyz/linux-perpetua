#!/usr/bin/env python3
"""Run on Linux/aarch64 as an ordinary user. Only this process is restricted."""
import ctypes
import os
import platform
import tempfile


def main():
    if platform.system() != 'Linux' or platform.machine() != 'aarch64' or os.geteuid() == 0:
        raise SystemExit('Run under an unprivileged Linux ARM64 account')
    libc = ctypes.CDLL(None, use_errno=True)
    libc.syscall.restype = ctypes.c_long

    def check(rc):
        if rc < 0:
            e = ctypes.get_errno()
            raise OSError(e, os.strerror(e))
        return rc

    # arm64 Linux syscall table. Query ABI, then handle WRITE_FILE with
    # no exceptions. All path writes by this test process must now fail.
    create_ruleset, restrict_self = 444, 446
    abi = check(libc.syscall(create_ruleset, 0, 0, 1))
    print('Landlock ABI', abi)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'probe')
        with open(path, 'wb') as out:
            out.write(b'test')
        mask = ctypes.c_uint64(1 << 1)
        fd = check(libc.syscall(create_ruleset, ctypes.byref(mask), ctypes.sizeof(mask), 0))
        try:
            check(libc.prctl(38, 1, 0, 0, 0))  # PR_SET_NO_NEW_PRIVS
            check(libc.syscall(restrict_self, fd, 0))
        finally:
            os.close(fd)
        try:
            opened = os.open(path, os.O_WRONLY)
        except PermissionError:
            pass
        else:
            os.close(opened)
            raise SystemExit('Landlock did not deny writes')
        with open(path, 'rb') as f:
            if f.read() != b'test':
                raise SystemExit('unexpected data')
    print('PASS unprivileged Landlock filesystem restriction')


if __name__ == '__main__':
    main()
