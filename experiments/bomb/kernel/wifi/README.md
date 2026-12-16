# Redmi 10X Pro Wi-Fi modules for Linux 7.2.12

This port uses the MT6873 / MT6635 WMT stack, AXI gen4m, SOC2_2X2 and firmware
flavor 3b. The source is pinned to
[astro-linux618 64859a9](https://github.com/atzandrew/astro-linux618/tree/64859a93c2d5cbb04cc09fa79592900127193a7c/kernel/delta/drivers/misc/mediatek-connectivity).
Its [provenance notes](https://github.com/atzandrew/astro-linux618/blob/64859a93c2d5cbb04cc09fa79592900127193a7c/kernel/delta/drivers/misc/mediatek-connectivity/README.astro)
identify the MediaTek vendor sources, the Zinwa port and the in-kernel WMT
launcher. The upstream source and its individual license notices are preserved
in the downloaded archive. This directory contains the device patches only.

## Build

Run `tools/wifi-build.sh fetch` in the checkout on the host. Then run the
following in the arm64 Linux guest after the final UFS kernel build.

```sh
make -C /linux-7.2.12 ARCH=arm64 modules_prepare
JOBS=3 /port/tools/wifi-build.sh
```

The build unpacks only the driver subtree in `/wifi-work` and uses external
Kbuild. `KDIR`, `WIFI_WORK` and `WIFI_OUT` may point to other absolute paths.
For a parallel compile, run `tools/wifi-build.sh objects` after the kernel
headers are ready, then run the full command after the kernel link. The
in-tree configuration must supply cfg80211 and the MT6359 regulators. Keep
the Atom-specific WMT and EMI exports disabled. The external stack already
supplies its own glue.

The script checks the archive digest, applies each patch, runs modpost and
checks the module release string. If the kernel build produced only
`vmlinux.symvers`, the script supplies that index via `KBUILD_EXTRA_SYMBOLS`.
Kbuild still prints its warning about the missing full `Module.symvers`.
A missing exported symbol fails the build. This path requires built-in
cfg80211. The default output is `build/wifi-modules/` with five stripped
modules, `kernel.release` and `SHA256SUMS`.

## Board changes

- Return management TX and remain-on-channel cookies through the Linux
  7.2.12 cfg80211 output pointers. The imported 7.x adapter passed by value.
- Leave CPU frequency and task placement to Linux. The vendor Wi-Fi boost
  calls request 3,145,728 kHz and keep QoS requests across device teardown.
- Require the two dedicated, low-memory, 16 MiB-aligned reservations in
  [wifi-bomb.dtsi](../wifi-bomb.dtsi). WMT checks its 4 MiB region before
  clearing it, and fails if mapping or probe fails. AXI checks the 6 MiB DMA
  pool before allocating ring buffers. The inherited EMI helper only logs
  calls and makes no secure firmware configuration changes.

The driver uses the signed cfg80211 regulatory database from Denial.
The local database callback in the original vendor implementation can call
`wiphy_apply_custom_regulatory()` under RTNL, recursively taking the same
lock on 7.2. The port leaves channel selection to cfg80211 and passes its
allowed channels to firmware. The handset saw access points on both bands
with this configuration. This test covers one location only.

With `CONFIG_PM_SLEEP=n`, wakeup source registration returns a null
pointer. The first power-up attempt with a working phy faulted in
`osal_wake_lock_count`. Patch 0006 tracks STP's logical active bit in
this configuration. Builds with sleep support keep real wakeup sources
and check for a registration failure. Suspend has not been tested.

## Device boundary

Use the handset's own firmware and NVRAM. The WMT launcher loads the
`soc2_0_*_3b_1_hdr.bin` patch and RAM files. Gen4m requests
`WIFI_RAM_CODE_soc2_0_3b_1.bin`. The chip needs the BTIF transport and BT RAM
file for WMT even with Bluetooth disabled. Before requesting Wi-Fi power,
pass the handset's calibration record to `/dev/wmtWifi` in the same write as
the `WR-BUF:NVRAM` prefix. The
[Astro init script](https://github.com/atzandrew/gemini-debian/blob/79fdf41cdd425903200f40f05607b9bb4f04ea6a/overlay-astro/usr/local/sbin/astro-wifi)
documents this protocol. Its partition layout differs from the Redmi device.

The handset loaded all five modules, accepted local calibration and
created `wlan0`. NetworkManager listed 2.4 and 5 GHz access points,
associated, obtained IPv4 and recorded traffic in both directions.
The optional `wifi_sigma.cfg` and `wifi.cfg` overrides were absent.
Gen4m retained its defaults. No vendor files were added to this repository.
Internet access, hotspot mode, roaming and Bluetooth remain unverified.
