#!/bin/sh
# Build in a fresh arm64 Alpine Linux guest with this directory at /port.
set -eu
export ARCH=arm64
cd /port
mkdir -p build out
(cd upstream/atom-mainline && sha256sum -c SHA256SUMS)
echo 'bb18468a8dc8978aa00caa6446e753f7b6da3fee56b6b7f38b16f9430ba02d4f  upstream/linux-7.2.12.tar.xz' | sha256sum -c -
test ! -e /linux-7.2.12
tar xJf upstream/linux-7.2.12.tar.xz -C /
cd /linux-7.2.12
for f in /port/upstream/atom-mainline/patches/*.patch /port/upstream/atom-mainline/patches/debian/*.patch; do
    git apply --whitespace=nowarn "$f"
done
git apply /port/kernel/spmi-channel-before-probe.patch
git apply /port/kernel/mt6873-bootloader-reboot.patch
/port/kernel/configure.sh
make -j"${JOBS:-4}" Image.gz
cp arch/arm64/boot/Image.gz /port/build/
python3 /port/tools/test-relocation.py vmlinux /port/build/Image.gz
cp .config /port/build/linux.config
/port/kernel/compile-dt.sh
python3 /port/handoff/integrate.py
make olddefconfig
grep -qx CONFIG_ARM64_FDT_HANDOFF=y .config
make -j"${JOBS:-4}" Image.gz
cp arch/arm64/boot/Image.gz /port/build/Image.handoff.gz
python3 /port/tools/test-relocation.py vmlinux /port/build/Image.handoff.gz
cp .config /port/build/handoff.config
cp arch/arm64/boot/dts/mediatek/mt6873-xiaomi-bomb-handoff.dtb /port/build/builtin.dtb
cp /bin/busybox.static /port/build/busybox
cd /port
gcc -Wall -O2 -static -s -I/usr/include/libdrm tools/drm-probe.c -o build/drm-probe
gcc -static -Os -s tools/check-session.c -o build/check-session
python3 tools/test-transport.py
upstream/perpetua/devices/handoff/test-device-compatible.sh
