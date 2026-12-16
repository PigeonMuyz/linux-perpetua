#!/bin/sh
# Run inside the Linux build guest after tools/kernel.sh.
set -eu
cd /linux-7.2.12
export ARCH=arm64
d=arch/arm64/boot/dts/mediatek
n=mt6873-xiaomi-bomb-ufs
cp /port/handoff/"$n".dts /port/kernel/mt6873-xiaomi-bomb.dts /port/kernel/wifi-bomb.dtsi "$d/"
grep -Fq "$n.dtb" "$d/Makefile" || printf 'dtb-$(CONFIG_ARCH_MEDIATEK) += %s.dtb\n' "$n" >>"$d/Makefile"
# LK enters at 0x40080000, 512 KiB past the nearest 2 MiB boundary.
# The neighbouring board defconfig assumes an aligned load from U-Boot.
scripts/config -e RELOCATABLE -d RANDOMIZE_BASE -e FS_ENCRYPTION -e QUOTA -e QFMT_V2 -e QUOTACTL \
    -e CRYPTO_AES -e CRYPTO_XTS -e EXT4_FS -e SCSI_UFS_MEDIATEK \
    -e SCSI_UFSHCD_PLATFORM -e PHY_MTK_UFS -e BLK_DEV_SD -e EFI_PARTITION \
    -e USB_CONFIGFS_ACM -e USB_F_ACM --set-str BUILTIN_DTB_NAME mediatek/"$n"
make olddefconfig
for key in SMP CPU_FREQ CPU_FREQ_THERMAL CPU_FREQ_STAT MTK_CPUFREQ_V1 MTK_TINYSYS_MCUPM_SUPPORT MTK_LVTS_THERMAL CFG80211 MODULES RELOCATABLE ARM64_FDT_HANDOFF FS_ENCRYPTION QUOTA EXT4_FS SCSI_UFS_MEDIATEK BLK_DEV_SD EFI_PARTITION SQUASHFS_ZSTD OVERLAY_FS PHY_MTK_UFS; do
    grep -qx "CONFIG_${key}=y" .config || { echo "Missing CONFIG_$key"; exit 1; }
done
make -j"${JOBS:-4}" Image.gz
make -j"${JOBS:-4}" modules_prepare
test "$(fdtget -l "$d/$n.dtb" /cpus | grep -c '^cpu@')" = 8
args=$(fdtget -t s "$d/$n.dtb" /chosen bootargs)
case "$args" in *maxcpus*|*nr_cpus*|*nosmp*) echo "CPU topology limited"; exit 1 ;; esac
test "$(fdtget -t s "$d/$n.dtb" /consys@18002000 compatible)" = mediatek,mt6873-consys
fdtget "$d/$n.dtb" /mt-cpufreq atom,dvfs-init >/dev/null
test "$(fdtget -t s "$d/$n.dtb" /ufs@11270000 status)" = okay
test "$(fdtget -t s "$d/$n.dtb" /chosen/fdt-handoff stock-device-compatible)" = maxim,ds28e16
python3 /port/tools/test-relocation.py vmlinux arch/arm64/boot/Image.gz
cp arch/arm64/boot/Image.gz /port/build/Image.ufs.gz
cp "$d/$n.dtb" /port/build/builtin-ufs.dtb
cp .config /port/build/ufs.config
gcc -Wall -Wextra -static -Os -s /port/tools/shutdown.c -o /port/build/bomb-shutdown
