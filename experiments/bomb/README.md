# Denial Mobile on Redmi 10X Pro 5G (bomb)

Experimental bring-up for an unlocked, single-slot MediaTek device. **The Pro now boots through
a three-entry hardware-key menu to the Denial mobile shell. The tester saw the UI
and confirmed touch input. This is an experimental port.** No partition
installer or vendor images are distributed. See the boot-path limitations
below before considering any experiments.

## Evidence

| Layer | Result |
| --- | --- |
| Hardware | Redmi 10X Pro, `bomb`, 8 GiB. The recovery FDT identifies `mediatek,MT6873` and model `MT6875`. Boot header v2, 2048-byte pages, one entry in the MediaTek DT table, separate 64 MiB boot and 128 MiB recovery partitions, no init_boot. |
| Recovery | OrangeFox, vendor Linux 4.14.186. Read-only DRM probe found MediaTek atomic KMS, dumb buffers and PRIME import/export. DSI-1 reported 1080×2400 at 60 Hz. `fts_ts` reported direct touch, X 0–1079 and Y 0–2399. These are vendor-driver results. |
| Userspace | The official 2026.12.06 ARM64 image supplied Denial 0.6.14 (8615fcc), Flutter ABI 3.47.5.denial3 and systemd 262.2. The compositor version command and `denial-session --check` passed in a private mount namespace in recovery tmpfs. This checks files and selection of the mobile profile and card0. It does not exercise the login manager, render a frame or test Panfrost. |
| Direct DT | The 64 fixups in the device's selected DTBO applied with fdtoverlay. The active Linux nodes stayed unchanged. The vendor overlay includes spi5, onewire_gpio and maxim_ds28e16. |
| Handoff | The host-side Perpetua test with the OrangeFox FDT, kernel bounds 0x40080000–0x41210000 from the experimental build and the built-in DTB returned 0. It retained the initrd and reported 12 memory ranges and 23 reservations. The six synthetic tests passed. A reconstructed atom tree with its model forced to MT6875 returned 2. An Android production FDT and real cross-device captures are still required. |
| RAM boot | LK accepted the first 7274 KiB transfer. The USB connection dropped during the Booting step (macOS e00002ed) and the phone returned to Android. The Linux ACM gadget was never observed. The stock-table handoff build transferred 7412 KiB and dropped USB during the same step. The screen went black or stayed on the startup logo before the phone returned to Android. A later OrangeFox check found an empty pstore and only a RAM console header in last_kmsg. Neither attempt confirmed a kernel handoff. |
| UFS recovery | Tested a locally signed recovery candidate on the same unlocked phone. Full partition readback matched. The phone reached the Redmi logo, the display went dark and the phone restarted. No Linux ACM endpoint was seen. Android boot, DTBO and vbmeta hashes did not change. |
| Relocatable recovery | The rebuilt kernel displayed Linux boot messages. The USB ACM status channel reported the image read, successful SHA-256 verification and UFS unmount. The live system then reported the Denial service active, activating and failed. There was no session socket confirmation. No root filesystem bytes were sent over USB. |
| Graphics diagnosis | The fifth test showed a transient Wayland socket followed by process exit 134. The sixth isolated the MT6315 voltage read timeout on SPMI. The GPU power domain failed to probe, leaving only the display card for GBM. |
| GPU and touch | Initializing the PMIF transaction channel before registering the bus let MT6315 and Panfrost probe. The Pro reported a Mali-G57, renderD128 and a connected 1080×2400 panel. Denial started the Flutter Impeller GLES backend at scale 2.75, submitted frames and received touch events. The tester confirmed the UI and touch. |
| Reboot | The development service accepted a signed one-time USB request on the running Pro. The Mac saw the same model return to bootloader Fastboot without a key press. |
| State and network | Two starts via recovery with a separate ext4-backed upper layer. The second boot read the first marker. Both reached the session socket and returned to Fastboot via signed requests. Read-only e2fsck and a separate libext2fs inspection found a clean state image with two mounts and changes under upper/etc and upper/var. USB Ethernet appeared on both ends. Internet access was not tested. |
| CPU and GPU | All eight cores scheduled work. Both MCUPM frequency domains changed their measured clocks under schedutil. Panfrost completed jobs for the Impeller GLES session. GPU clock scaling is unverified. |
| Internal Wi-Fi | MT6635 powered on with local calibration. NetworkManager listed 2.4 and 5 GHz networks, associated on wlan0, obtained IPv4 and showed increasing RX and TX packet counts. |
| Open | Sustained thermal management, suspend, charging, long-term reliability and power consumption. Modem, Bluetooth, audio, cameras and biometrics are unverified. The original USB-only configuration deliberately disables UFS and the inherited charger node, drops atom's battery profile and omits the Droidloom Android images. |

## Design

There are two Fastboot candidates for the same volatile userspace. The first
supplies a mainline DTB to LK. OEM-only targets live under a disabled node
so LK can resolve its overlay without populating Android clients on Linux
buses. The second keeps the stock `dt_table` from the public OrangeFox device
tree. It embeds the Linux DTB in the kernel and uses the Perpetua FDT handoff.
The reference table matched both local boot and recovery tables byte for byte.

The additional `stock-device-compatible` condition requires an enabled
non-root peripheral. The tested Pro overlay enables `maxim,ds28e16`, while
the sibling reference lacks it. The root names the SoC and the captured
boot arguments contain no product SKU. This identification is provisional
pending more stock captures.

Both builds use the [7.2.12 MT6873 board work](https://github.com/Radiqalo/atom-mainline/tree/cca37b656dfa398f0b7c32f0717ecb979ae09d61)
and the [LK notes for atom](https://github.com/a776058959/atom-mt6873-mainline-linux/tree/154d46ad697ad2da22854ea19302c60ff432ddeb).
The second and subsequent builds backport the handoff from [Linux Perpetua](https://github.com/denialwm/linux-perpetua/tree/2c38ab6b1a7d2d16a3825ae704efe1f8a7b1a1d2).
These are development builds outside the Perpetua release configuration.
The imported MTK drivers produce compiler warnings. The inherited display
graph has a single-port DTC warning. The board description uses the
S6E8FC01 and FocalTech resources of this handset, with the FT5452-compatible
driver as a candidate. The device registered as generic ft5x06 (48). Full coordinate coverage needs testing.

The receiver accepts a single fixed-length SquashFS matching the SHA-256
in its initramfs. Its lower layer is read-only. Changes live in tmpfs and
disappear at power-off. A serial status line reports a session socket if
one becomes available. No shell, login service or storage writer is provided
by the protocol. In case of a USB timeout the host exits. Only use it with
the intended USB device. The transport was tested on a PTY with a wrong
digest, then with a binary payload containing all byte values.

## Boot address

LK logged a 687969-byte ramdisk and an EL2 transfer with PC 0x40080000
and x0 0x4bc80000. This matches the first UFS recovery experiment. The
kernel header has zero text offset. The 7.2.12 ARM64 page table code uses
the low 21 bits of the physical address in its virtual mapping even without
KASLR. This places the expected post-MMU target 0x80000 above its linked
address. The inherited non-relocatable defconfig left the absolute literal
for `__primary_switched` at the linked address. The third image fails
`tools/test-relocation.py` on the compiled kernel and its matching ELF.
The current build enables `CONFIG_RELOCATABLE` and checks that literal
against the ELF relocation table. LK still deviates from the documented
[ARM64 load alignment](https://docs.kernel.org/arch/arm64/booting.html).
The rebuilt ELF contained a matching RELR entry. Both the computed and
expected targets were 0xffff800080db70bc. The subsequent test reached
userspace on the physical device.

## Internal storage probe

A third candidate has its own built-in DTB and initramfs. It retains both
OrangeFox reference tables, enables UFS and includes ext4 encryption and
quota support. It expects the test system file outside the encrypted user
directories. It matches the exact partition name and sector count of the
tested 256 GB unit. A different capacity will stop at the geometry check.
It requests read-only block devices, mounts ext4 without replaying its
journal, copies the image into tmpfs and unmounts the device. A matching
digest is required before booting the volatile system. The USB status
channel is optional. The fourth build starts one CPU, preserves
the bootloader's verified ramoops range on this unit and increases the log
buffer for early bring-up. Those initial tests did not implement persistent user accounts.

The host test used a synthetic ext4 filesystem with encrypt, quota and
project features, a plain system file, and the read-only BusyBox copy and
checksum path. The test VM lacks kernel SquashFS support, so unsquashfs
extracted the verified image before an overlay mount and ARM64 version
checks. This test cannot establish UFS hardware support. Replaying the
recovery FDT with each candidate's actual ramdisk length passed the
handoff harness for both the second and third images.

## Graphics and restart changes

The MTK PMIF driver used to publish the controller before filling in the
transaction register indices. Child probing can be synchronous. Moving that
initialization earlier fixed the voltage read timeout on this unit. This
does not change voltage settings. The first nine tests used a single CPU and permissive
firmware dependency tracking. In test ten all eight PSCI CPUs scheduled
individual tasks. The compositor held five Panfrost clients. Fragment and
vertex cycle counts increased while the tester scrolled, with no llvmpipe
workers observed. The tester reported improvement with some remaining
stutter. The GPU remains on the firmware clock near 358 MHz. This board
reported a 218.4 MHz reference clock. GPU voltage and clock switching have
not been validated on this unit.

For the optional USB restart path, the kernel mirrors the
[MTK watchdog reason](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/cezanne-r-oss/drivers/watchdog/mtk_wdt.c#L244-L252)
and the [RTC fastboot flag](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/cezanne-r-oss/drivers/mfd/mt6358-misc.c#L194-L208)
only on an opted-in bootloader reboot. Neither callback writes the BCB.
The USB receiver is absent unless explicitly packaged. It checks a short-lived
Ed25519 challenge and accepts only a bootloader reboot. No secret key goes into
the image. Serial diagnostics are unauthenticated. Use a trusted computer.

## CPU and thermal management

The UFS DT uses the MT6873 MCUPM configuration without AP control of VPROC.
The scheduler has four Cortex-A55 and four Cortex-A76 cores. Denial receives
both groups only when all eight CPUs are online. The frame thread utilization
hint is gated on the big-core policy and cooling devices. The thermal maps
use passive trips at 70 °C and critical trips at 115 °C. The CPU and CCI
tables, transition delays, CPU identifiers, and connectivity resources can
be compared to the merged stock tables with `tools/test-bomb-dt.py`.
Short boot tests do not establish sustained thermal or battery performance.

## Networking and storage limits

The Android vendor partition has soc2_0_3b_1 firmware but the WMT and gen4m
modules are for 4.14.186. The [Atom kernel source release](https://github.com/Radiqalo/atom-mainline/blob/cca37b656dfa398f0b7c32f0717ecb979ae09d61/KERNEL-ADAPTATIONS.md)
does not include the external modules used to associate on that board.
For the new UFS build, [the Wi-Fi patches](kernel/wifi/README.md) target
the external MT6873 drivers from [astro-linux618](https://github.com/atzandrew/astro-linux618/tree/64859a93c2d5cbb04cc09fa79592900127193a7c/kernel/delta/drivers/misc/mediatek-connectivity).
The optional loader waits for a Wayland session and accepts the exact
single-extent vendor layout on this unit. Under a private mount namespace it mounts the vendor extent and nvdata
read-only with journal replay disabled. It stages the firmware under a
root-only tmpfs directory and hands the local calibration directly to
the driver's RAM buffer. No firmware, network credentials, or calibration
records belong in the source tree or boot image. The loader never writes
either source partition. A different layout requires a fresh audit.

The loader deliberately waits ten seconds after the first Wayland socket
before probing WMT. On the test phone the adapter appeared about 17 seconds
after the graphics service started. An early settings view may temporarily
show no adapter. Scanning both bands does not establish association on
both, WAN reachability, roaming or suspend reliability.

The eighth test exposes USB Ethernet alongside ACM. A DHCP client on usb0
expects the computer to provide a network. The Mac detected the Ethernet
interface. This alone does not provide Internet access.

The optional state mode expects a preallocated 8 GiB ext4 file labeled
`BOMB_STATE` at `denial-bomb/state.ext4` on the same ext4 carrier as
`denial-bomb/system.squashfs`. The root-owned directory is 0700 and the
state file is 0600. The system image is hashed in RAM on every boot.
Only after validation can the carrier be reopened read-write. The state
filesystem holds the OverlayFS upper and work directories. It has no
encryption or authentication. This development mode does not isolate Android
data from a privileged Linux process. Do not use it for sensitive data.
The exitrd handles the final reboot after systemd shutdown. A dirty outer
journal selects a volatile rescue session. User settings stay on disk,
but changes during rescue do not persist. Check the filesystem in OrangeFox
before resuming normal use. A separate maintenance image on the test unit
used `--replay-carrier-journal` for a known interrupted shutdown. It requires
the exact tested feature set, no recorded errors, the correct geometry,
a verified system and the existing state file. Even a read-only ext4 mount
with replay enabled can write committed journal entries. The maintenance
image verified that recovery finished before enabling persistent state.
This option is off in the regular image.

## Vendor-kernel menu

The 64 MiB ordinary boot slot on this single-slot Pro can fit the menu and
the device's original recovery userspace. On this unit the vendor Android
and OrangeFox kernels matched byte for byte. The additional early userspace
program gets its own mount namespace, opens the physical mtk-kpd and DRM
panel, and offers Denial Mobile, OrangeFox or bootloader Fastboot. An eight
second timeout selects Denial. Volume keys pause the timer, and a fresh
power press and release confirms a selection. The menu does not write
storage. OrangeFox is the fallback on a missing display or keypad.

Denial uses the vendor kernel's recovery reboot request. The Linux image
occupies the independent recovery slot. This is a two-stage boot, with two
startup logos possible. The original OrangeFox /init runs directly for the
second menu choice. A normal startup and manual hardware-key selection on
the Pro reached OrangeFox. Selecting Fastboot was also confirmed on the Mac.
The timeout path reached the Denial USB gadget and persistent Linux userspace. This changes the normal meaning of the physical slots.
In particular, a tool assuming OrangeFox is in the recovery slot could
overwrite Denial. No changes to LK or preloader are needed.

For offline review, generate the fixed text masks using Python with Pillow
and one of the font sets documented in tools/make-chooser-font.py. In the
Alpine kernel guest, build the static executable with

```sh
gcc -static -Os -s -I/usr/include/libdrm -Ibuild tools/chooser.c tools/chooser-ui.c tools/chooser-drm.c -o build/chooser-init
gcc -DTEST_CHOOSER tools/chooser.c -o build/chooser-test
build/chooser-test
```

The offline packer requires a private, checksummed OrangeFox image from
the same unit under private/restore-fox. It rejects different component
sizes and checks both published device tables. The trial image prevents
recursive recovery restarts. The boot variant uses the dedicated recovery
reboot path. Device-specific images, keys and private inputs are excluded.

## Reproducing the experiment

Use a private directory at `/port` on an ARM64 Linux builder. If this is part
of a kernel fork, copy just this experiment directory there. Run
`tools/fetch.sh` with Git, curl and sha256sum. It downloads the pinned Linux
source, board patches, [OFRP reference files](https://github.com/ymdzq/OFRP-device_xiaomi_bomb/tree/1c2568843b471be957ab50afdf2cf1226a1fbd9f/prebuilt),
the handoff test and the [Denial system](https://manual.denialwm.org/docs/install-on-a-phone/).
Sources, vendor files and system images are excluded from Git.
Use two fresh Alpine 3.23 ARM64 guests sharing this directory. The kernel
guest needs a case-sensitive native filesystem.

```sh
# Kernel guest, running as root inside the disposable VM
apk add build-base bison flex bc curl openssl openssl-dev elfutils-dev perl python3 git xz linux-headers dtc dtc-dev cpio gzip kmod bash diffutils findutils busybox-static util-linux coreutils rsync libdrm-dev
cd /port
tools/kernel.sh
# Optional, in the same build tree after the two RAM kernels
tools/ufs-kernel.sh
python3 tools/test-bomb-dt.py
python3 tools/test-wifi-layout.py
# Optional external stack, built against the final kernel
tools/wifi-build.sh
```

```sh
# Rootfs guest with loop devices and mount privileges
apk add squashfs-tools e2fsprogs-extra android-tools unzip coreutils attr zstd tar util-linux python3
cd /port
tools/root-source.sh
tools/root-live.sh
tools/userspace-test.sh
# Include the distro's signed regulatory database for built-in cfg80211
for f in regulatory.db regulatory.db.p7s; do
    unsquashfs -cat out/denial-bomb.squashfs usr/lib/firmware/$f >build/$f
done
```

```sh
# Package after both builds, Python 3.11+
python3 tools/pack.py
python3 tools/pack.py --handoff
# Optional unsigned recovery payload for offline inspection only
python3 tools/pack.py --ufs-recovery
python3 tools/test-ufs.py
# Optional wireless variant
python3 tools/pack.py --ufs-recovery --wifi
python3 tools/test-ufs.py
(cd out && sha256sum -c SHA256SUMS)
```

The test recovery payloads were signed locally with a disposable test key.
The key and the OrangeFox restore image are excluded. The AOSP unpacker reproduced the kernel, initramfs and original MediaTek
table for the handoff image. The compressed root was independently extracted,
mounted with a volatile overlay and checked with the ARM64 binaries.
For the optional recovery launcher check, `tools/check-session.sh` requires
one `bomb` in recovery and a tmpfs at /tmp. It deletes its temporary directory.

The default recovery package is volatile. For offline tests of the optional
development path in the kernel guest, install OpenSSL 3 and run

```sh
python3 tools/test-reboot.py
# In a disposable, mount-capable ARM64 Alpine guest with e2fsprogs-extra
# and util-linux, run tools/test-state.sh. Set VM_NO_QUOTA=1 only when
# the VM lacks quota support. The actual phone kernel requires it.
```

An optional read-only inspection tool for ARM64 recovery can be built
with e2fsprogs-dev and e2fsprogs-static in the kernel guest. It only
examines the dedicated state file and expects at least two mounts.

```sh
gcc -static -Os -s tools/check-state.c -o build/check-state -lext2fs -lcom_err
```

On the host, use a new dedicated Ed25519 key pair under private/ and export
only its PEM public key as build/reboot.pub. The paired wireless image uses
`--ufs-recovery --signed-reboot --state-image --wifi`. Run
`python3 tools/test-ufs.py --installed-wifi` before signing it. This check
rejects profiling, driver debugging and journal maintenance flags. The macOS client
`python3 tools/reboot-fastboot.py` needs private/reboot.pem (0600), OpenSSL 3
and fastboot. Close other serial readers first. It checks the USB product,
signs the challenge and checks the Fastboot product after acknowledgment.

The sibling [Atom board report](https://github.com/a776058959/atom-mt6873-mainline-linux/blob/154d46ad697ad2da22854ea19302c60ff432ddeb/README.md#ground-rules-for-this-board)
records loss of Fastboot after a custom boot image. Recovery success on this
Pro alone cannot validate a normal boot path.
The diagnostic build reports graphics driver names and filtered Denial
service failures over the test serial port. Use a trusted host only. Keep a recoverable Android
boot path. The vendor FDT may contain unique identifiers and entropy. Keep
it private. There are no device dumps or binary images here.
