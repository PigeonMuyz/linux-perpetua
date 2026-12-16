# Denial Mobile on Redmi 10X Pro 5G (bomb)

Experimental bring-up for an unlocked, single-slot MediaTek device. **The fourth
candidate booted Linux, read the Denial system from UFS and reached systemd.
The graphical service failed. Do not flash these images.** The scripts build laboratory artifacts and
have no partition installer. The Android boot partition was left intact. A
separate recovery experiment tested the internal storage path.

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
| Open | Graphical session, GPU, touch input, thermal management, suspend, charging and storage writes. Wi-Fi, modem, Bluetooth, audio, cameras and biometrics are unverified. The USB configuration deliberately disables UFS and the inherited charger node, drops atom's battery profile and omits the Droidloom Android images. |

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
driver as a candidate. Actual chip ID and orientation still need testing.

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
buffer for early bring-up. This does not implement persistent user accounts.

The host test used a synthetic ext4 filesystem with encrypt, quota and
project features, a plain system file, and the read-only BusyBox copy and
checksum path. The test VM lacks kernel SquashFS support, so unsquashfs
extracted the verified image before an overlay mount and ARM64 version
checks. This test cannot establish UFS hardware support. Replaying the
recovery FDT with each candidate's actual ramdisk length passed the
handoff harness for both the second and third images.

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
apk add build-base bison flex bc openssl-dev elfutils-dev perl python3 git xz linux-headers dtc dtc-dev cpio gzip kmod bash diffutils findutils busybox-static util-linux coreutils rsync libdrm-dev
cd /port
tools/kernel.sh
# Optional, in the same build tree after the two RAM kernels
tools/ufs-kernel.sh
```

```sh
# Rootfs guest with loop devices and mount privileges
apk add squashfs-tools e2fsprogs-extra android-tools unzip coreutils attr zstd tar util-linux python3
cd /port
tools/root-source.sh
tools/root-live.sh
tools/userspace-test.sh
```

```sh
# Package after both builds, Python 3.11+
python3 tools/pack.py
python3 tools/pack.py --handoff
# Optional unsigned recovery payload for offline inspection only
python3 tools/pack.py --ufs-recovery
python3 tools/test-ufs.py
(cd out && sha256sum -c SHA256SUMS)
```

The test recovery payloads were signed locally with a disposable test key.
The key and the OrangeFox restore image are excluded. The AOSP unpacker reproduced the kernel, initramfs and original MediaTek
table for the handoff image. The compressed root was independently extracted,
mounted with a volatile overlay and checked with the ARM64 binaries.
For the optional recovery launcher check, `tools/check-session.sh` requires
one `bomb` in recovery and a tmpfs at /tmp. It deletes its temporary directory.

The next milestone is a stable compositor session with working input.
The diagnostic build reports graphics driver names and filtered Denial
service failures over the test serial port. Use a trusted host only. Keep a recoverable Android
boot path. The vendor FDT may contain unique identifiers and entropy. Keep
it private. There are no device dumps or binary images here.
