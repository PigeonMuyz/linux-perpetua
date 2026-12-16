// SPDX-License-Identifier: MIT
/* Early userspace scanout for the Redmi 10X Pro's single internal DSI panel.
 * Only kernel UAPI headers are needed. No libdrm, udev or GPU userspace. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>
#if __has_include(<drm/drm.h>)
#include <drm/drm.h>
#include <drm/drm_mode.h>
#include <drm/drm_fourcc.h>
#else
#include <libdrm/drm.h>
#include <libdrm/drm_mode.h>
#include <libdrm/drm_fourcc.h>
#endif

enum { WIDTH = 1080, HEIGHT = 2400, CONNECTED = 1 };
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

uint32_t *display_open(const char *path, unsigned *pitch_pixels);
void display_present(void);
void display_close(void);

static struct display {
    int fd;
    uint32_t connector, format;
    struct drm_mode_crtc saved, current;
    struct drm_mode_create_dumb buf;
    uint32_t *scanout, *canvas;
} screen = { .fd = -1 };

static int kms(unsigned long request, void *arg)
{
    int rc;
    do rc = ioctl(screen.fd, request, arg); while (rc < 0 && errno == EINTR);
    return rc;
}

/* A nonzero mode capacity asks for the cached modes. A late panel probe
 * simply means the caller will retry. Never try the writeback connector. */
static int find_panel(void)
{
    uint32_t connectors[32], crtcs[32];
    struct drm_mode_card_res res = {
        .count_connectors = COUNT(connectors), .connector_id_ptr = (uintptr_t)connectors,
        .count_crtcs = COUNT(crtcs), .crtc_id_ptr = (uintptr_t)crtcs
    };
    if (kms(DRM_IOCTL_MODE_GETRESOURCES, &res) < 0 ||
        res.count_connectors > COUNT(connectors) || res.count_crtcs > COUNT(crtcs))
        return 0;

    for (unsigned i = 0; i < res.count_connectors; ++i) {
        struct drm_mode_modeinfo modes[64];
        uint32_t encoders[32];
        struct drm_mode_get_connector c = {
            .connector_id = connectors[i],
            .count_modes = COUNT(modes), .modes_ptr = (uintptr_t)modes,
            .count_encoders = COUNT(encoders), .encoders_ptr = (uintptr_t)encoders
        };
        if (kms(DRM_IOCTL_MODE_GETCONNECTOR, &c) < 0 ||
            c.connector_type != DRM_MODE_CONNECTOR_DSI || c.connection != CONNECTED ||
            c.count_modes > COUNT(modes) || c.count_encoders > COUNT(encoders))
            continue;
        const struct drm_mode_modeinfo *mode = NULL;
        for (unsigned j = 0; j < c.count_modes; ++j) {
            if (modes[j].hdisplay != WIDTH || modes[j].vdisplay != HEIGHT)
                continue;
            mode = &modes[j];
            if (mode->type & DRM_MODE_TYPE_PREFERRED)
                break;
        }
        if (!mode)
            continue;

        uint32_t active = 0, possible = 0;
        for (unsigned j = 0; j <= c.count_encoders; ++j) {
            struct drm_mode_get_encoder e = { .encoder_id = j ? encoders[j - 1] : c.encoder_id };
            if (!e.encoder_id || kms(DRM_IOCTL_MODE_GETENCODER, &e) < 0)
                continue;
            possible |= e.possible_crtcs;
            if (e.encoder_id == c.encoder_id)
                active = e.crtc_id;
        }
        /* Reuse the active pipe. If the panel is off, only claim a free
         * pipe the encoder advertises, never a pipe driving another output. */
        for (unsigned j = 0; j < res.count_crtcs; ++j) {
            if (active ? crtcs[j] != active : !(possible & (1u << j)))
                continue;
            struct drm_mode_crtc old = { .crtc_id = crtcs[j] };
            if (kms(DRM_IOCTL_MODE_GETCRTC, &old) < 0 || (!active && old.mode_valid))
                continue;
            screen.connector = c.connector_id;
            screen.saved = old;
            screen.current = (struct drm_mode_crtc){
                .crtc_id = crtcs[j], .count_connectors = 1,
                .set_connectors_ptr = (uintptr_t)&screen.connector,
                .mode_valid = 1, .mode = *mode
            };
            return 1;
        }
    }
    errno = ENODEV;
    return 0;
}

static int enable_format(uint32_t format)
{
    struct drm_mode_fb_cmd2 fb = {
        .width = WIDTH, .height = HEIGHT, .pixel_format = format,
        .handles = {screen.buf.handle}, .pitches = {screen.buf.pitch}
    };
    if (kms(DRM_IOCTL_MODE_ADDFB2, &fb) < 0)
        return 0;
    screen.current.fb_id = fb.fb_id;
    if (kms(DRM_IOCTL_MODE_SETCRTC, &screen.current) == 0) {
        screen.format = format;
        return 1;
    }
    screen.current.fb_id = 0;
    kms(DRM_IOCTL_MODE_RMFB, &fb.fb_id);
    return 0;
}

uint32_t *display_open(const char *path, unsigned *pitch_pixels)
{
    if (!pitch_pixels || !path) {
        errno = EINVAL;
        return NULL;
    }
    *pitch_pixels = 0;
    if (screen.fd >= 0)
        display_close();
    screen.fd = open(path, O_RDWR | O_CLOEXEC | O_NOFOLLOW);
    if (screen.fd < 0)
        return NULL;
    /* The first primary-node opener is normally already DRM master. */
    kms(DRM_IOCTL_SET_MASTER, NULL);
    if (!find_panel())
        goto failed;
    screen.buf = (struct drm_mode_create_dumb){ .width = WIDTH, .height = HEIGHT, .bpp = 32 };
    if (kms(DRM_IOCTL_MODE_CREATE_DUMB, &screen.buf) < 0)
        goto failed;
    if (screen.buf.pitch < WIDTH * 4 || (screen.buf.pitch & 3) ||
        screen.buf.size < (uint64_t)screen.buf.pitch * HEIGHT || screen.buf.size > 64u * 1024 * 1024) {
        errno = EOVERFLOW;
        goto failed;
    }
    struct drm_mode_map_dumb map = { .handle = screen.buf.handle };
    if (kms(DRM_IOCTL_MODE_MAP_DUMB, &map) < 0)
        goto failed;
    screen.scanout = mmap(NULL, screen.buf.size, PROT_READ | PROT_WRITE,
                          MAP_SHARED, screen.fd, map.offset);
    if (screen.scanout == MAP_FAILED) {
        screen.scanout = NULL;
        goto failed;
    }
    /* Software drawing always has the same layout, including on MediaTek
     * planes accepting only formats with a different channel order. */
    screen.canvas = calloc(WIDTH * HEIGHT, sizeof(*screen.canvas));
    if (!screen.canvas)
        goto failed;
    memset(screen.scanout, 0, screen.buf.size);
    static const uint32_t formats[] = {
        DRM_FORMAT_XRGB8888, DRM_FORMAT_ARGB8888, DRM_FORMAT_XBGR8888,
        DRM_FORMAT_ABGR8888, DRM_FORMAT_RGBA8888, DRM_FORMAT_BGRA8888
    };
    for (unsigned i = 0; i < COUNT(formats); ++i) {
        if (enable_format(formats[i])) {
            *pitch_pixels = WIDTH;
            return screen.canvas;
        }
    }
failed:
    display_close();
    return NULL;
}

void display_present(void)
{
    if (!screen.format)
        return;
    const int swap_rb = screen.format == DRM_FORMAT_XBGR8888 ||
                        screen.format == DRM_FORMAT_ABGR8888 ||
                        screen.format == DRM_FORMAT_BGRA8888;
    const int alpha_low = screen.format == DRM_FORMAT_RGBA8888 ||
                          screen.format == DRM_FORMAT_BGRA8888;
    for (unsigned y = 0; y < HEIGHT; ++y) {
        const uint32_t *src = screen.canvas + y * WIDTH;
        uint32_t *dst = screen.scanout + y * (screen.buf.pitch / 4);
        if (!swap_rb && !alpha_low) {
            memcpy(dst, src, WIDTH * 4);
            continue;
        }
        for (unsigned x = 0; x < WIDTH; ++x) {
            uint32_t p = src[x];
            if (swap_rb)
                p = (p & 0xff00ff00u) | ((p & 255u) << 16) | ((p >> 16) & 255u);
            dst[x] = alpha_low ? (p << 8) | (p >> 24) : p;
        }
    }
    __sync_synchronize();
    struct drm_mode_fb_dirty_cmd dirty = { .fb_id = screen.current.fb_id };
    if (kms(DRM_IOCTL_MODE_DIRTYFB, &dirty) < 0)
        kms(DRM_IOCTL_MODE_SETCRTC, &screen.current);
}

void display_close(void)
{
    if (screen.fd < 0)
        return;
    int saved_errno = errno;
    if (screen.current.fb_id) {
        if (screen.saved.mode_valid && screen.saved.fb_id) {
            screen.saved.count_connectors = 1;
            screen.saved.set_connectors_ptr = (uintptr_t)&screen.connector;
            kms(DRM_IOCTL_MODE_SETCRTC, &screen.saved);
        }
        kms(DRM_IOCTL_MODE_RMFB, &screen.current.fb_id);
    }
    if (screen.scanout)
        munmap(screen.scanout, screen.buf.size);
    if (screen.buf.handle) {
        struct drm_mode_destroy_dumb destroy = { .handle = screen.buf.handle };
        kms(DRM_IOCTL_MODE_DESTROY_DUMB, &destroy);
    }
    free(screen.canvas);
    close(screen.fd);
    screen = (struct display){ .fd = -1 };
    errno = saved_errno;
}
