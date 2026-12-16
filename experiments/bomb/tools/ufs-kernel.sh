#!/bin/sh
# Run inside the Linux build guest after tools/kernel.sh.
set -eu
cd /linux-7.2.12
export ARCH=arm64
d=arch/arm64/boot/dts/mediatek
n=mt6873-xiaomi-bomb-ufs
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

# The same tree may already have one or both patches after a trial build.
# Stop on a partial patch or changed source rather than forcing any hunks.
for patch in /port/kernel/sensors-strict-id.patch /port/kernel/sensors-ak09918.patch; do
    if git apply --reverse --check "$patch" 2>/dev/null; then
        continue
    fi
    git apply --check "$patch"
    git apply "$patch"
done

copy_if_changed() {
    if ! cmp -s "$1" "$2"; then
        cp "$1" "$2"
    fi
}

# Keep the sensor buses out of the RAM-only and direct-LK images. Start from
# the reviewed source on every run so an incremental rebuild never appends
# another include to the previous build's copy.
for src in /port/handoff/mt6873-xiaomi-bomb-handoff.dts \
           /port/kernel/mt6873-xiaomi-bomb.dts /port/kernel/wifi-bomb.dtsi \
           /port/kernel/sensors-bomb.dtsi; do
    copy_if_changed "$src" "$d/${src##*/}"
done
cp "/port/handoff/$n.dts" "$work/$n.dts"
if ! grep -Fqx '#include "sensors-bomb.dtsi"' "$work/$n.dts"; then
    printf '\n#include "sensors-bomb.dtsi"\n' >>"$work/$n.dts"
fi
copy_if_changed "$work/$n.dts" "$d/$n.dts"
rule="dtb-\$(CONFIG_ARCH_MEDIATEK) += $n.dtb"
grep -Fqx "$rule" "$d/Makefile" || printf '%s\n' "$rule" >>"$d/Makefile"

# LK enters at 0x40080000, 512 KiB past the nearest 2 MiB boundary.
# The neighbouring board defconfig assumes an aligned load from U-Boot.
scripts/config -e RELOCATABLE -d RANDOMIZE_BASE -e FS_ENCRYPTION -e QUOTA -e QFMT_V2 -e QUOTACTL \
    -e CRYPTO_AES -e CRYPTO_XTS -e EXT4_FS -e SCSI_UFS_MEDIATEK \
    -e SCSI_UFSHCD_PLATFORM -e PHY_MTK_UFS -e BLK_DEV_SD -e EFI_PARTITION \
    -e USB_CONFIGFS_ACM -e USB_F_ACM --set-str BUILTIN_DTB_NAME mediatek/"$n"

# libalpm runs downloads as alpm with Landlock and seccomp restrictions.
# Keep the upstream LSM ordering. Check the built-in tree for overrides.
scripts/config -e SECURITY -e SECURITYFS -e SECURITY_LANDLOCK -e SECCOMP -e SECCOMP_FILTER
# AP sensor buses only. The ST IMU is on SPI2 and the compass on I2C1.
scripts/config -e AK8975 -e IIO_ST_LSM6DSX -e IIO_ST_LSM6DSX_SPI \
    -d IIO_ST_LSM6DSX_I2C -d IIO_ST_LSM6DSX_I3C -d BMI270_I2C -d BMI270_SPI
# Enable media/V4L2 core support without probing unverified camera hardware.
scripts/config -e MEDIA_SUPPORT -e MEDIA_SUPPORT_FILTER -e MEDIA_CAMERA_SUPPORT \
    -e MEDIA_PLATFORM_SUPPORT -d MEDIA_SUBDRV_AUTOSELECT -d MEDIA_TEST_SUPPORT \
    -d VIDEO_ADV_DEBUG -d MEDIA_USB_SUPPORT -d MEDIA_PCI_SUPPORT \
    -d V4L_PLATFORM_DRIVERS -d V4L_MEM2MEM_DRIVERS -d MEDIA_CEC_SUPPORT -d VIDEO_HI847
make olddefconfig
grep -Eq '^CONFIG_LSM="([^"]*,)?landlock(,|")' .config || { echo 'Landlock missing from LSM order' >&2; exit 1; }
for key in SECURITY SECURITYFS SECURITY_LANDLOCK SECURITY_PATH SECURITY_NETWORK SECCOMP SECCOMP_FILTER \
    SMP CPU_FREQ CPU_FREQ_THERMAL CPU_FREQ_STAT MTK_CPUFREQ_V1 \
    MTK_TINYSYS_MCUPM_SUPPORT MTK_LVTS_THERMAL CFG80211 MODULES RELOCATABLE \
    ARM64_FDT_HANDOFF FS_ENCRYPTION QUOTA EXT4_FS SCSI_UFS_MEDIATEK BLK_DEV_SD \
    EFI_PARTITION SQUASHFS_ZSTD OVERLAY_FS PHY_MTK_UFS IIO_ST_LSM6DSX \
    IIO_ST_LSM6DSX_SPI AK8975 MEDIA_SUPPORT MEDIA_SUPPORT_FILTER MEDIA_CAMERA_SUPPORT \
    MEDIA_PLATFORM_SUPPORT VIDEO_DEV MEDIA_CONTROLLER VIDEO_V4L2_I2C \
    VIDEO_V4L2_SUBDEV_API V4L2_FWNODE V4L2_ASYNC; do
    grep -Fqx "CONFIG_${key}=y" .config || { echo "Missing CONFIG_$key" >&2; exit 1; }
done
for key in RANDOMIZE_BASE MTK_SCP IIO_ST_LSM6DSX_I2C IIO_ST_LSM6DSX_I3C \
    BMI270_I2C BMI270_SPI MEDIA_SUBDRV_AUTOSELECT MEDIA_TEST_SUPPORT VIDEO_ADV_DEBUG \
    MEDIA_USB_SUPPORT MEDIA_PCI_SUPPORT V4L_PLATFORM_DRIVERS V4L_MEM2MEM_DRIVERS \
    MEDIA_CEC_SUPPORT VIDEO_HI847; do
    if grep -Eq "^CONFIG_${key}=(y|m)$" .config; then
        echo "Unexpected CONFIG_$key" >&2
        exit 1
    fi
done
grep -Fqx "CONFIG_BUILTIN_DTB_NAME=\"mediatek/$n\"" .config

make -j"${JOBS:-4}" Image.gz
make -j"${JOBS:-4}" modules_prepare
test "$(fdtget -l "$d/$n.dtb" /cpus | grep -c '^cpu@')" = 8
args=$(fdtget -t s "$d/$n.dtb" /chosen bootargs)
case "$args" in *lsm=*|*security=*) echo "Check LSM boot argument override"; exit 1 ;; *maxcpus*|*nr_cpus*|*nosmp*) echo "CPU topology limited"; exit 1 ;; esac
test "$(fdtget -t s "$d/$n.dtb" /consys@18002000 compatible)" = mediatek,mt6873-consys
fdtget "$d/$n.dtb" /mt-cpufreq atom,dvfs-init >/dev/null
test "$(fdtget -t s "$d/$n.dtb" /ufs@11270000 status)" = okay
test "$(fdtget -t s "$d/$n.dtb" /chosen/fdt-handoff stock-device-compatible)" = maxim,ds28e16
python3 /port/tools/test-relocation.py vmlinux arch/arm64/boot/Image.gz

# Use the reference tables from tools/fetch.sh, not a cached or live FDT.
python3 -B - "$work" <<'PYTHON'
from pathlib import Path
import sys
sys.path.insert(0, "/port/tools")
from overlay import overlays
work = Path(sys.argv[1])
base, = overlays(Path("/port/private/inputs/reference-dtb.img"))
overlay, = overlays(Path("/port/private/reference-dtbo.img"))
(work / "base.dtb").write_bytes(base)
(work / "overlay.dtbo").write_bytes(overlay)
PYTHON
fdtoverlay -i "$work/base.dtb" -o "$work/stock.dtb" "$work/overlay.dtbo"
python3 /port/tools/sensors-check.py "$work/stock.dtb" "$d/$n.dtb" .config
python3 /port/tools/camera-audit.py --check-inactive "$d/$n.dtb" --config .config --linux .
gcc -Wall -Wextra -static -Os -s /port/tools/shutdown.c -o "$work/bomb-shutdown"
copy_if_changed arch/arm64/boot/Image.gz /port/build/Image.ufs.gz
copy_if_changed "$d/$n.dtb" /port/build/builtin-ufs.dtb
copy_if_changed .config /port/build/ufs.config
copy_if_changed "$work/bomb-shutdown" /port/build/bomb-shutdown
