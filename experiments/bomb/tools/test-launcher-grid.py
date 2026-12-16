#!/usr/bin/env python3
"""Bounded model of Denial mobile grid placement. No user files or device I/O."""
from hashlib import sha1
from math import ceil, floor
from pathlib import Path


def check_source(file, expected):
    path = Path(__file__).resolve().parents[1] / "upstream/denial" / file
    if path.is_file():
        data = path.read_bytes()
        oid = sha1(b'blob %d\0' % len(data) + data).hexdigest()
        if oid != expected:
            raise RuntimeError('Review the placement model against the updated SDK')


def geometry(width, height, scale):
    """HomeSurface padding, HomePager inset and HomeGridGeometry.forViewport."""
    available = width / scale - 2 * 22
    rows_height = height / scale - 66 - 4 - 7
    columns = min(14, max(4, ceil((available + 22) / (224 + 22))))
    phone_height = (available - 22 * (columns - 1)) / columns / 0.78
    fitting_height = (rows_height - 2 * 22) / 3
    tile = 131 if phone_height > 240 else max(131, min(phone_height, fitting_height))
    rows = min(16, max(1, floor((rows_height + 22) / (tile + 22) + 1e-6)))
    return columns, rows


def fits(index, columns, rows, w, h, shared, reflow):
    """Empty grid. A real occupied grid can only reduce the available positions."""
    page = columns * rows
    if index % columns + w > columns:
        return False
    last = index + (h - 1) * columns + w - 1
    if reflow and last // page != index // page:
        return False
    for y in range(h):
        for x in range(w):
            cell = index + y * columns + x
            bottom = rows >= 2 and (cell % page) // columns == rows - 1
            if bottom and (h > 1 or (shared and cell >= page)):
                return False
    return True


def placements(columns, rows, w, h, shared, reflow):
    # For multi-row widgets the predicate is period columns*rows. For shared
    # single-row items page zero is exceptional. All pages after it are equal.
    page = columns * rows
    return tuple(i for i in range(page * 2)
                 if fits(i, columns, rows, w, h, shared, reflow))


def main():
    check_source('packages/denial_flutter_sdk/lib/src/launcher/controllers/home_grid_layout.dart',
                 'd5139fc419040a4346ae978b87612de5faacd985')
    check_source('plugins/denial_desktop/lib/src/launcher/home_grid_geometry.dart',
                 '6fadae6ab560893354525af7cb53c671ddc0585f')
    portrait = geometry(1080, 2400, 2.75)
    landscape = geometry(2400, 1080, 2.75)
    print('Synthetic geometry at 2.75 scale', 'portrait', portrait, 'landscape', landscape)
    assert portrait[0] == 4 and portrait[1] >= 3 and landscape == (4, 2)
    for shared in (False, True):
        for reflow in (True, False):
            stage = 'reflowSlots' if reflow else 'placeItemAfter'
            full = placements(*landscape, 4, 2, shared, reflow)
            short = placements(*landscape, 4, 1, shared, reflow)
            assert not full and 0 in short and 8 in short
            assert placements(*portrait, 4, 2, shared, reflow)
            print(f'PASS {stage} shared={shared} landscape 4x2={full} 4x1={short}')

    tested = 0
    for columns in range(4, 15):
        for rows in range(1, 17):
            for w in range(2, 5):
                for h in range(1, 4):
                    for shared in (False, True):
                        for reflow in (True, False):
                            bounded_height = min(h, max(1, rows - 1))
                            # The start of the next completely empty page is a
                            # constructive upper bound on search, even with a dock.
                            assert fits(columns * rows, columns, rows, w, bounded_height,
                                        shared, reflow)
                            tested += 1
    print('PASS capped height admits an anchor on the next empty page in', tested, 'cases')


if __name__ == '__main__':
    main()
