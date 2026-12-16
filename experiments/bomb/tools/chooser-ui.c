// SPDX-License-Identifier: GPL-2.0-only
// A fixed-size 1080x2400 boot picker. The caller owns the pixel buffer and
// all input, presentation and timing. Regenerate masks with make-chooser-font.py.
#include <stdint.h>
#include <stddef.h>

enum { WIDTH = 1080, HEIGHT = 2400, CENTER = 540 };
struct surface { uint32_t *base; unsigned pitch; };
struct mask { uint16_t w, h, runs; const uint16_t *data; };
#include "chooser-font.h"

static inline uint32_t mix(uint32_t bg, uint32_t fg, unsigned alpha)
{
    unsigned back = 256u - alpha;
    uint32_t rb = (((bg & 0xff00ffu) * back + (fg & 0xff00ffu) * alpha) >> 8) & 0xff00ffu;
    uint32_t g = (((bg & 0xff00u) * back + (fg & 0xff00u) * alpha) >> 8) & 0xff00u;
    return 0xff000000u | rb | g;
}

static void background(struct surface s)
{
    // A low-intensity pool of light behind the mark, dark by the first row.
    for (int y = 0; y < HEIGHT; y++) {
        uint32_t *row = s.base + (size_t)y * s.pitch;
        uint32_t base = mix(0x0c171e, 0x080c12, y < 1152 ? (unsigned)y * 2 / 9 : 256);
        for (int x = 0; x < WIDTH; x++) {
            int radius2 = (x - CENTER) * (x - CENTER) + (y - 290) * (y - 290);
            int light = 256 - radius2 / 1400;
            row[x] = light > 0 ? mix(base, 0x104647, (unsigned)(light * light) >> 8) : base;
        }
    }
}

// Coordinates are fixed by this module. Clip text masks so custom fonts can
// never touch row padding, even if they have unusual ascenders or descenders.
static void paint(struct surface s, const struct mask *m, int left, int top, uint32_t color)
{
    unsigned pos = 0;
    for (unsigned i = 0; i < m->runs; ++i) {
        unsigned span = m->data[i] & 4095u;
        unsigned strength = m->data[i] >> 12;
        if (!strength) {
            pos += span;
            continue;
        }
        unsigned alpha = (strength * 256 + 7) / 15;
        while (span) {
            unsigned col = pos % m->w;
            unsigned n = span < m->w - col ? span : m->w - col;
            int y = top + (int)(pos / m->w);
            int x = left + (int)col;
            if ((unsigned)y < HEIGHT) {
                uint32_t *row = s.base + (size_t)y * s.pitch;
                for (unsigned j = 0; j < n; j++, x++)
                    if ((unsigned)x < WIDTH) row[x] = mix(row[x], color, alpha);
            }
            pos += n;
            span -= n;
        }
    }
}

static void centered(struct surface s, const struct mask *m, int cx, int cy, uint32_t color)
{
    paint(s, m, cx - m->w / 2, cy - m->h / 2, color);
}

// All shapes below are contained in the visible canvas. Double coordinates
// keep pixel centers exact and provide one pixel of antialiasing at curves.
static void rect(struct surface s, int x, int y, int w, int h, int r, uint32_t color)
{
    color |= 0xff000000u;
    for (int v = 0; v < h; v++) {
        uint32_t *p = s.base + (size_t)(y + v) * s.pitch + x;
        int dy = 2 * (v < h / 2 ? v : h - v - 1) + 1 - 2 * r;
        if (dy > 0) dy = 0;
        for (int u = 0; u < w; u++) {
            int dx = 2 * (u < w / 2 ? u : w - u - 1) + 1 - 2 * r;
            if (dx > 0) dx = 0;
            int d = dx * dx + dy * dy - 4 * r * r;
            if (d <= -4 * r) p[u] = color;
            else if (d < 4 * r) p[u] = mix(p[u], color, (unsigned)(4 * r - d) * 32 / (unsigned)r);
        }
    }
}

static void card(struct surface s, int index, int selected)
{
    static const struct mask *const name[] = { &m_denial, &m_recovery, &m_fastboot };
    static const struct mask *const caption[] = { &m_linux, &m_restore, &m_flash };
    static const struct mask *const icon[] = { &m_tiles, &m_fox, &m_terminal };
    static const uint32_t accent[] = { 0x63f0ce, 0xffb071, 0x92b6ff };
    int active = index == selected;
    int top = 780 + index * 266;
    int cy = top + 117;
    int edge = active ? 4 : 2;
    uint32_t tint = accent[index];
    uint32_t fill = active ? mix(0x0d181f, tint, 35) : 0x141d27;
    rect(s, 88, top, 904, 234, 44, active ? tint : 0x293341);
    rect(s, 88 + edge, top + edge, 904 - 2*edge, 234 - 2*edge, 44 - edge, fill);

    rect(s, 143, cy - 58, 116, 116, 31, active ? tint : mix(fill, tint, 30));
    centered(s, icon[index], 201, cy, active ? 0x0f1d25 : tint);
    paint(s, name[index], 301, cy - 37 - name[index]->h / 2, 0xf6f9fc);
    paint(s, caption[index], 302, cy + 45 - caption[index]->h / 2,
          active ? 0xd6e5e9 : 0xaab9c9);

    rect(s, 874, cy - 30, 60, 60, 30, active ? tint : 0x596978);
    if (active) centered(s, &m_check, 904, cy, 0x0e1e24);
    else rect(s, 878, cy - 26, 52, 52, 26, fill);
}

static void countdown(struct surface s, int seconds)
{
    static const struct mask *const digit[] = { &m_digit1, &m_digit2, &m_digit3, &m_digit4,
                                                &m_digit5, &m_digit6, &m_digit7, &m_digit8 };
    if (seconds <= 0) {
        int left = CENTER - (m_paused.w + 56) / 2;
        rect(s, left, 1706, 11, 39, 4, 0xffcf85);
        rect(s, left + 20, 1706, 11, 39, 4, 0xffcf85);
        paint(s, &m_paused, left + 56, 1725 - m_paused.h / 2, 0xd7dfe8);
        return;
    }
    if (seconds > 8) seconds = 8;
    int left = CENTER - (m_timer.w + 50) / 2;
    centered(s, digit[seconds - 1], left + 15, 1693, 0x63f0ce);
    paint(s, &m_timer, left + 50, 1693 - m_timer.h / 2, 0xd7e4ef);
    rect(s, 316, 1761, 448, 10, 5, 0x293645);
    rect(s, 316, 1761, 56 * seconds, 10, 5, 0x63f0ce);
}

static void hints(struct surface s)
{
    uint32_t ink = 0xc8d4e2;
    for (int i = 0; i < 3; i++) {
        int x = i == 2 ? 764 : 260 + i * 112;
        rect(s, x - 45, 1998, 90, 82, 23, 0x4e6072);
        rect(s, x - 42, 2001, 84, 76, 20, 0x141e28);
        if (i == 2) centered(s, &m_power, x, 2039, ink);
        else {
            rect(s, x - 19, 2036, 38, 6, 3, ink);
            if (!i) rect(s, x - 3, 2020, 6, 38, 3, ink);
        }
    }
    rect(s, 539, 2000, 2, 150, 1, 0x283443);
    centered(s, &m_volume, 316, 2145, ink);
    centered(s, &m_confirm, 764, 2145, ink);
}

void chooser_draw(uint32_t *pixels, unsigned pitch_pixels, int selected, int seconds)
{
    if (!pixels || pitch_pixels < WIDTH) return;
#if SIZE_MAX <= UINT32_MAX
    if (pitch_pixels > SIZE_MAX / HEIGHT / sizeof(*pixels)) return;
#endif
    if ((unsigned)selected >= 3) selected = 0;
    struct surface s = { pixels, pitch_pixels };
    background(s);
    centered(s, &m_layer, CENTER, 358, 0x21a7ab);
    centered(s, &m_layer, CENTER, 315, 0x3bd5bf);
    centered(s, &m_diamond, CENTER, 268, 0x89fadd);
    centered(s, &m_heading, CENTER, 524, 0xf6f9fc);
    centered(s, &m_model, CENTER, 637, 0xabc4ce);
    for (int i = 0; i < 3; i++) card(s, i, selected);
    countdown(s, seconds);
    hints(s);
}
