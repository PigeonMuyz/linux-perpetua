// SPDX-License-Identifier: GPL-2.0-only
/* Optional exitrd. Called as PID 1 only after systemd-shutdown pivots back. */
#include <fcntl.h>
#include <linux/loop.h>
#include <linux/reboot.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/syscall.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (getpid() != 1 || argc < 2 || access("/bomb-exitrd", F_OK))
        return 1;
    int fastboot = !strcmp(argv[1], "reboot") && !access("/fastboot", F_OK);
    sync();
    /* systemd can have already unmounted some or all of these mounts. */
    umount2("/oldroot", MNT_DETACH);
    sync();
    for (int i = access("/direct-store", F_OK) ? 1 : 0; i >= 0; --i) {
        int fd = open(i ? "/dev/loop1" : "/dev/loop0", O_RDONLY | O_CLOEXEC);
        if (fd >= 0) {
            ioctl(fd, LOOP_CLR_FD, 0);
            close(fd);
            const char *backing = i ? "/sys/class/block/loop1/loop/backing_file"
                                    : "/sys/class/block/loop0/loop/backing_file";
            for (int n = 0; n < 30 && access(backing, F_OK) == 0; ++n)
                usleep(50000);
        }
    }
    sync();
    if (fastboot)
        syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
                LINUX_REBOOT_CMD_RESTART2, "bootloader");
    if (!strcmp(argv[1], "poweroff") || !strcmp(argv[1], "halt"))
        syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
                LINUX_REBOOT_CMD_POWER_OFF, 0);
    for (;;) {
        syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
                LINUX_REBOOT_CMD_RESTART, 0);
        sleep(1);
    }
}
