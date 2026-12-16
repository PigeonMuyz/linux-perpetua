// SPDX-License-Identifier: MIT
// Build in Alpine arm64 with libdrm-dev, see tools/kernel.sh.
// One-shot inventory. No input event reads, display commits or buffer allocation.
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/input.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
#if __has_include(<drm/drm.h>)
#include <drm/drm.h>
#else
#include <libdrm/drm.h>
#endif

static const char *yesno(int value) { return value ? "yes" : "no"; }

static const char *connector_type(unsigned type) {
    static const char *const names[] = {
        "Unknown", "VGA", "DVI-I", "DVI-D", "DVI-A", "Composite", "SVIDEO",
        "LVDS", "Component", "DIN", "DP", "HDMI-A", "HDMI-B", "TV", "eDP",
        "Virtual", "DSI", "DPI", "Writeback", "SPI", "USB"
    };
    return type < sizeof(names) / sizeof(*names) ? names[type] : "Unknown";
}

static void connector(int fd, uint32_t id) {
    // GETCONNECTOR with count_modes == 0 can force a hardware reprobe. Ask
    // for cached modes only, retrying if hotplug changed the required count.
    uint32_t capacity = 8;
    for (int attempt = 0; attempt < 4 && capacity <= 4096; ++attempt) {
        struct drm_mode_modeinfo *modes = calloc(capacity, sizeof(*modes));
        if (!modes) {
            printf("  connector id=%u allocation failed\n", id);
            return;
        }
        struct drm_mode_get_connector c = {
            .connector_id = id, .count_modes = capacity, .modes_ptr = (uintptr_t)modes
        };
        if (ioctl(fd, DRM_IOCTL_MODE_GETCONNECTOR, &c) < 0) {
            printf("  connector id=%u error=%s\n", id, strerror(errno));
            free(modes);
            return;
        }
        if (c.count_modes > capacity) {
            capacity = c.count_modes;
            free(modes);
            continue;
        }
        const char *status = c.connection == 1 ? "connected" :
                             c.connection == 2 ? "disconnected" : "unknown";
        printf("  connector id=%u %s-%u status=%s encoder=%u size_mm=%ux%u cached_modes=%u\n",
               id, connector_type(c.connector_type), c.connector_type_id, status,
               c.encoder_id, c.mm_width, c.mm_height, c.count_modes);
        for (uint32_t i = 0; i < c.count_modes; ++i) {
            const struct drm_mode_modeinfo *m = &modes[i];
            printf("    mode %ux%u refresh=%uHz clock=%ukHz totals=%ux%u preferred=%s flags=0x%x\n",
                   m->hdisplay, m->vdisplay, m->vrefresh, m->clock, m->htotal, m->vtotal,
                   yesno(m->type & DRM_MODE_TYPE_PREFERRED), m->flags);
        }
        free(modes);
        return;
    }
    printf("  connector id=%u mode list too large or unstable\n", id);
}

static void resources(int fd) {
    uint32_t ids[256];
    struct drm_mode_card_res res = {
        .connector_id_ptr = (uintptr_t)ids, .count_connectors = sizeof(ids) / sizeof(*ids)
    };
    if (ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res) < 0) {
        printf("  resources error=%s\n", strerror(errno));
        return;
    }
    printf("  resources crtcs=%u encoders=%u connectors=%u min=%ux%u max=%ux%u\n",
           res.count_crtcs, res.count_encoders, res.count_connectors,
           res.min_width, res.min_height, res.max_width, res.max_height);
    if (res.count_connectors > sizeof(ids) / sizeof(*ids)) {
        puts("  connector list too large");
        return;
    }
    for (uint32_t i = 0; i < res.count_connectors; ++i)
        connector(fd, ids[i]);
}

static void card(int fd, const char *name) {
    char driver[128] = {0};
    struct drm_version version = { .name = driver, .name_len = sizeof(driver) - 1 };
    printf("/dev/dri/%s", name);
    if (ioctl(fd, DRM_IOCTL_VERSION, &version) == 0)
        printf(" driver=%s version=%d.%d.%d\n", driver, version.version_major,
               version.version_minor, version.version_patchlevel);
    else
        printf(" driver=unknown (%s)\n", strerror(errno));

    // There is no GET_CAP for atomic KMS. Both downstream 4.14 and mainline
    // check DRIVER_ATOMIC before accepting 0. This keeps the private fd's
    // atomic and universal-plane flags at their initial disabled values.
    struct drm_set_client_cap a = { .capability = DRM_CLIENT_CAP_ATOMIC, .value = 0 };
    if (ioctl(fd, DRM_IOCTL_SET_CLIENT_CAP, &a) == 0)
        puts("  atomic=yes");
    else if (errno == EINVAL || errno == EOPNOTSUPP)
        puts("  atomic=no");
    else
        printf("  atomic=unknown (%s)\n", strerror(errno));

    struct drm_get_cap d = { .capability = DRM_CAP_DUMB_BUFFER };
    if (ioctl(fd, DRM_IOCTL_GET_CAP, &d) == 0)
        printf("  dumb_buffer=%s\n", yesno(d.value != 0));
    else
        printf("  dumb_buffer=unknown (%s)\n", strerror(errno));
    struct drm_get_cap p = { .capability = DRM_CAP_PRIME };
    if (ioctl(fd, DRM_IOCTL_GET_CAP, &p) == 0)
        printf("  prime_import=%s prime_export=%s\n",
               yesno(p.value & DRM_PRIME_CAP_IMPORT), yesno(p.value & DRM_PRIME_CAP_EXPORT));
    else
        printf("  prime=unknown (%s)\n", strerror(errno));
    resources(fd);
}

static int has_bit(const unsigned char *bits, unsigned bit) {
    return !!(bits[bit / 8] & (1u << (bit % 8)));
}

static void input(int fd, const char *node) {
    unsigned char axes[(ABS_CNT + 7) / 8] = {0};
    if (ioctl(fd, EVIOCGBIT(EV_ABS, sizeof(axes)), axes) < 0) {
        printf("/dev/input/%s axes error=%s\n", node, strerror(errno));
        return;
    }
    if (!has_bit(axes, ABS_MT_POSITION_X) || !has_bit(axes, ABS_MT_POSITION_Y))
        return;
    char name[256] = {0};
    if (ioctl(fd, EVIOCGNAME(sizeof(name) - 1), name) < 0)
        strcpy(name, "unknown");
    unsigned char props[(INPUT_PROP_CNT + 7) / 8] = {0};
    const char *direct = ioctl(fd, EVIOCGPROP(sizeof(props)), props) < 0
        ? "unknown" : yesno(has_bit(props, INPUT_PROP_DIRECT));
    printf("/dev/input/%s name=\"%s\" direct=%s", node, name, direct);
    struct input_absinfo x, y;
    if (ioctl(fd, EVIOCGABS(ABS_MT_POSITION_X), &x) < 0 ||
        ioctl(fd, EVIOCGABS(ABS_MT_POSITION_Y), &y) < 0) {
        printf(" ranges error=%s\n", strerror(errno));
        return;
    }
    printf(" ABS_MT_POSITION_X=%d..%d ABS_MT_POSITION_Y=%d..%d\n",
           x.minimum, x.maximum, y.minimum, y.maximum);
}

static void enumerate(const char *directory, const char *prefix,
                      void (*probe)(int, const char *)) {
    DIR *dir = opendir(directory);
    if (!dir) {
        printf("%s error=%s\n", directory, strerror(errno));
        return;
    }
    const size_t len = strlen(prefix);
    unsigned found = 0, opened = 0;
    struct dirent *entry;
    while ((entry = readdir(dir)) != NULL) {
        const char *name = entry->d_name;
        if (strncmp(name, prefix, len) || !name[len] ||
            name[len + strspn(name + len, "0123456789")])
            continue;
        ++found;
        int fd = openat(dirfd(dir), name, O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOFOLLOW);
        if (fd < 0) {
            printf("%s/%s error=%s\n", directory, name, strerror(errno));
            continue;
        }
        ++opened;
        probe(fd, name);
        close(fd);
    }
    closedir(dir);
    printf("%s/%s* found=%u opened=%u\n", directory, prefix, found, opened);
}

int main(void) {
    enumerate("/dev/dri", "card", card);
    enumerate("/dev/input", "event", input);
    return 0;
}
