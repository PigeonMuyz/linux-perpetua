# Denial mobile clock placement

Run `python3 -B tools/test-launcher-grid.py` from the project root.
This is a bounded Python model of the placement predicates. It does not
run Flutter, read a home layout, or access any device.

At 1080 × 2400 and scale 2.75, the reference viewport calculation yields a
4-column, 5-row portrait grid and a 4-column, 2-row landscape grid. The
launcher still lays out while covered by an application.

Consider an empty two-row page with a 4 × 2 clock. A full-width widget must
start at column zero. Each possible anchor intersects the bottom row, which
rejects every multi-row widget regardless of whether that row is shared.
The predicate repeats every eight cells. Occupied cells can only remove
candidates. Incrementing the index forever cannot find a valid anchor.

Both [first rotation](https://github.com/denialwm/denial/blob/11ef3eef3d078d8e0cbea25f9c1fff403b6179b2/packages/denial_flutter_sdk/lib/src/launcher/controllers/home_grid_layout.dart#L223-L249)
and [restoring an invalid layout](https://github.com/denialwm/denial/blob/11ef3eef3d078d8e0cbea25f9c1fff403b6179b2/packages/denial_flutter_sdk/lib/src/launcher/controllers/home_grid_layout.dart#L281-L300)
search without a bound. [The bottom-row check](https://github.com/denialwm/denial/blob/11ef3eef3d078d8e0cbea25f9c1fff403b6179b2/packages/denial_flutter_sdk/lib/src/launcher/controllers/home_grid_layout.dart#L319-L350)
is the same in 0.6.14 and the inspected dev revision.

## Durable fix

- Fit a copy of the widget to the target grid before searching. Once the
  target rows are known, cap its height at `max(1, rows - 1)` and its width
  at the column count. Apply this in reflow, saved-layout restore, catalog
  refresh and conformance. Preserve the source orientation's saved layout.
- Use a consistent grid for each transaction. On cold start the controller
  [loads portrait first](https://github.com/denialwm/denial/blob/11ef3eef3d078d8e0cbea25f9c1fff403b6179b2/packages/denial_flutter_sdk/lib/src/launcher/controllers/home_grid_controller.dart#L175-L189).
  Do not apply landscape restrictions to that layout. Defer conformance
  until the corresponding viewport is known or choose that viewport's
  saved layout first.
- Bound each search at the start of a completely empty page after the
  greater of the requested index and slot list length. A fitted clock
  can always start there. On inconsistent geometry, keep the last valid
  state without saving a partial rearrangement.
- Set both static columns and rows in tests and reset them afterward.
  Include portrait 4 × 2 → landscape 4 × 1 → portrait 4 × 2, restored
  oversized landscape layouts, cold starts in both orientations, and
  both values of the shared-row option. The bounded model covers 6336
  combinations of grid size, widget dimensions, placement and sharing.

## Device comparison

Keep portrait unchanged and store a separate landscape clock at 4 × 1.
Keep scale, browser, display power policy and automatic rotation unchanged.
Start upright. Test both landscape directions, return to portrait and
sleep/wake with the browser open. Check that frames continue and the
portrait widget stays 4 × 2. This workaround does not change the Dart code.
