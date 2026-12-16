// SPDX-License-Identifier: MIT
/* Early menu for the verified vendor kernel. No disk writes or USB control. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <linux/reboot.h>
#include <poll.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/sysmacros.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

uint32_t *display_open(const char *, unsigned *);
void display_present(void);
void display_close(void);
void chooser_draw(uint32_t *, unsigned, int, int);

enum { DENIAL, FOX, FASTBOOT };
struct selection {
    int selected;
    int paused;
    int power;
    long long deadline;
};

static long long now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000LL + t.tv_nsec / 1000000;
}

static int transition(struct selection *s, unsigned code, int value)
{
    if (value == 1 && (code == KEY_VOLUMEUP || code == KEY_VOLUMEDOWN)) {
        s->selected = (s->selected + (code == KEY_VOLUMEUP ? 2 : 1)) % 3;
        s->paused = 1;
        s->power = 0;
    } else if (code == KEY_POWER && value == 1) {
        s->power = 1;
        s->paused = 1;
    } else if (code == KEY_POWER && !value && s->power) {
        return s->selected;
    }
    return -1;
}

#ifdef TEST_CHOOSER
#include <assert.h>
int main(void)
{
    struct selection s = {0};
    assert(now() > 0);
    assert(transition(&s, KEY_POWER, 0) < 0);
    assert(transition(&s, KEY_VOLUMEUP, 1) < 0 && s.selected == FASTBOOT && s.paused);
    assert(transition(&s, KEY_VOLUMEUP, 2) < 0 && s.selected == FASTBOOT);
    assert(transition(&s, KEY_VOLUMEDOWN, 1) < 0 && s.selected == DENIAL);
    assert(transition(&s, KEY_VOLUMEDOWN, 1) < 0 && s.selected == FOX);
    assert(transition(&s, KEY_POWER, 1) < 0 && transition(&s, KEY_POWER, 0) == FOX);
    puts("PASS wrap, pause, ignore repeats, require a fresh power press and release");
}
#else
static int node(const char *sys, const char *path)
{
    unsigned major_no, minor_no;
    FILE *f = fopen(sys, "r");
    if (!f)
        return 0;
    int ok = fscanf(f, "%u:%u", &major_no, &minor_no) == 2;
    fclose(f);
    return ok && (mknod(path, S_IFCHR | 0600, makedev(major_no,minor_no)) == 0 || errno == EEXIST);
}

static int keypad(void)
{
    for (unsigned i = 0; i < 20; ++i) {
        char sys[80], path[64], name[80] = {0};
        snprintf(sys, sizeof sys, "/sys/class/input/event%u/dev", i);
        snprintf(path, sizeof path, "/dev/key%u", i);
        if (!node(sys, path))
            continue;
        int fd = open(path, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (fd < 0)
            continue;
        if (ioctl(fd, EVIOCGNAME(sizeof name - 1), name) >= 0 && !strcmp(name, "mtk-kpd"))
            return fd;
        close(fd);
    }
    return -1;
}

static int choose(void)
{
    if (unshare(CLONE_NEWNS) < 0 ||
        mount(NULL, "/", NULL, MS_PRIVATE | MS_REC, NULL) < 0 ||
        mount("sysfs","/sys","sysfs", MS_RDONLY | MS_NOSUID | MS_NODEV | MS_NOEXEC,NULL) < 0 ||
        mount("tmpfs","/dev","tmpfs",MS_NOSUID | MS_NOEXEC,"mode=0700,size=1m") < 0)
        return FOX;
    mknod("/dev/kmsg", S_IFCHR | 0600, makedev(1,11));
    int msg = open("/dev/kmsg", O_WRONLY|O_CLOEXEC);
    dprintf(msg, "<6>bomb-menu: early init\n");
    int fd = -1;
    uint32_t *canvas = NULL;
    unsigned pitch = 0;
    long long limit = now() + 9000;
    while (now() < limit) {
        if (fd < 0)
            fd = keypad();
        if (fd >= 0 && node("/sys/class/drm/card0/dev", "/dev/card0"))
            canvas = display_open("/dev/card0", &pitch);
        if (canvas)
            break;
        usleep(150000);
    }
    if (!canvas) {
        dprintf(msg, "<4>bomb-menu: fallback keypad=%d display_errno=%d\n", fd >= 0, errno);
        return FOX;
    }
    dprintf(msg, "<6>bomb-menu: keypad and DSI ready\n");
    struct input_event ev;
    while (read(fd,&ev,sizeof ev) == sizeof ev) {}
    struct selection s = {.deadline=now()+8000};
    int last_item = -1, last_second = -2;
    int result = DENIAL;
    for (;;) {
        int remaining = s.paused ? -1 : (int)((s.deadline-now()+999)/1000);
        if (!s.paused && remaining <= 0)
            break;
        if (last_item != s.selected || remaining != last_second) {
            chooser_draw(canvas,pitch,s.selected,remaining);
            display_present();
            last_item = s.selected;
            last_second = remaining;
        }
        struct pollfd p = {.fd=fd,.events=POLLIN};
        int r = poll(&p, 1, 80);
        if (r < 0 && errno == EINTR)
            continue;
        if (r < 0 || p.revents & (POLLERR | POLLNVAL | POLLHUP)) {
            result = FOX;
            break;
        }
        if (r && read(fd,&ev,sizeof ev)==sizeof ev && ev.type==EV_KEY) {
            int choice = transition(&s, ev.code, ev.value);
            if (choice >= 0) {
                result = choice;
                break;
            }
        }
    }
    dprintf(msg,"<6>bomb-menu: choice=%d manual=%d\n",result,s.paused);
    display_close();
    close(fd);
    return result;
}

int main(int argc, char **argv)
{
    if (getpid() != 1 || !argc)
        return 1;
    int trial = !access("/bomb-menu-trial",F_OK);
    pid_t child = fork();
    if (!child)
        _exit(choose());
    int status = 0, result = FOX;
    if (child > 0) {
        pid_t waited;
        do waited = waitpid(child,&status,0); while (waited < 0 && errno == EINTR);
        if (waited == child && WIFEXITED(status))
            result = WEXITSTATUS(status);
    }
    /* The trial runs in recovery itself. Never point recovery back at itself. */
    if (result == FASTBOOT || (result == DENIAL && !trial))
        syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
                LINUX_REBOOT_CMD_RESTART2, result == FASTBOOT ? "bootloader" : "recovery");
    argv[0] = "/init";
    execv("/init", argv);
    syscall(SYS_reboot, LINUX_REBOOT_MAGIC1, LINUX_REBOOT_MAGIC2,
            LINUX_REBOOT_CMD_RESTART2,"bootloader");
    for (;;)
        pause();
}
#endif
