#!/bin/sh
# External MT6873 WMT + gen4m stack for the patched Linux 7.2.12 tree.
# Run in the arm64 Linux guest. The fetch step can also run on the host.
set -eu
cd "$(dirname "$0")/.."
port=$PWD
rev=64859a93c2d5cbb04cc09fa79592900127193a7c
archive=$port/upstream/astro-$rev.tar.gz
sha=ebfcc62bfa76001f69764ad374ed44d628f712018409a803540a81240815d860
kdir=${KDIR:-/linux-7.2.12}
work=${WIFI_WORK:-/wifi-work}
out=${WIFI_OUT:-$port/build/wifi-modules}
fail() { echo "wifi-build: $*" >&2; exit 1; }
verify() {
    if command -v sha256sum >/dev/null; then
        printf '%s  %s\n' "$sha" "$1" | sha256sum -c -
    else
        printf '%s  %s\n' "$sha" "$1" | shasum -a 256 -c -
    fi
}
case "${1:-modules}" in
    fetch|prepare|objects|modules) ;;
    *) fail "usage: $0 [fetch|prepare|objects|modules]" ;;
esac
if [ ! -f "$archive" ]; then
    mkdir -p "$port/upstream"
    curl -fLSs --retry 3 "https://codeload.github.com/atzandrew/astro-linux618/tar.gz/$rev" -o "$archive.partial"
    verify "$archive.partial"
    mv "$archive.partial" "$archive"
else
    verify "$archive"
fi
[ "${1:-modules}" != fetch ] || exit 0
case "$work" in /*) ;; *) fail "WIFI_WORK must be absolute" ;; esac
mkdir -p "$work"
patches=$port/kernel/wifi
key=$(cat "$patches"/*.patch | sha256sum | cut -c 1-16)
src=$work/$rev-$key
if [ ! -f "$src/.prepared" ]; then
    tmp=$(mktemp -d "$work/src.XXXXXXXX")
    trap 'rm -rf "$tmp"' EXIT
    tar -xzf "$archive" -C "$tmp" --strip-components 6 \
        "astro-linux618-$rev/kernel/delta/drivers/misc/mediatek-connectivity"
    (cd "$tmp" && git apply "$patches"/*.patch)
    touch "$tmp/.prepared"
    mv "$tmp" "$src"
    trap - EXIT
fi
printf 'Wi-Fi sources in %s\n' "$src"
[ "${1:-modules}" != prepare ] || exit 0

export ARCH=arm64
cfg=$kdir/include/config/auto.conf
test -s "$cfg" || fail "prepare the kernel in $kdir first"
release=$(cat "$kdir/include/config/kernel.release")
[ "$release" = 7.2.12-denial-bomb ] || fail "unexpected kernel release: $release"
for key in MODULES MFD_MT6397 REGULATOR_MT6359 OF_RESERVED_MEM DMA_DECLARE_COHERENT FW_LOADER CFG80211; do
    grep -Eq "^CONFIG_${key}=[ym]$" "$cfg" || fail "missing CONFIG_$key"
done
if grep -Eq '^CONFIG_ATOM_(EMIMPU|WMT_SERVICES)=[ym]$' "$cfg"; then
    fail "Atom WMT and EMI exports conflict with the external drivers"
fi
kbuild() {
    make -C "$kdir" -j"${JOBS:-3}" M="$src" MTK_ROOT="$src" \
        CONFIG_MTK_WCN_CONSYS=m CONFIG_MTK_WCN_GEN4M=m \
        KCFLAGS=-Werror=incompatible-pointer-types "$@"
}
if [ "${1:-modules}" = objects ]; then
    kbuild modules.order
    exit 0
fi
test -z "${KBUILD_MODPOST_WARN:-}" || fail "unresolved symbols must be fatal"
test -s "$kdir/scripts/module.lds" || fail "run make modules_prepare in $kdir"
if [ -s "$kdir/Module.symvers" ]; then
    kbuild modules
else
    # Image.gz alone creates vmlinux.symvers. Linux 7.2 warns that the full
    # module index is missing, but all undefined references remain fatal.
    grep -qx CONFIG_CFG80211=y "$cfg" || fail "modular cfg80211 needs make modules"
    test -s "$kdir/vmlinux.symvers" || fail "finish Image.gz and modules_prepare first"
    # Unlike Module.symvers this extra index is not a make dependency.
    # Relink against a new UFS export set even if the release did not change.
    if [ "$kdir/vmlinux.symvers" -nt "$src/Module.symvers" ]; then
        rm -f "$src/Module.symvers"
    fi
    kbuild modules KBUILD_EXTRA_SYMBOLS="$kdir/vmlinux.symvers"
fi
mkdir -p "$out"
for name in btif_drv connadp wmt_drv wmt_chrdev_wifi wlan_drv_gen4m_6873; do
    ko=$(find "$src" -type f -name "$name.ko")
    test -s "$ko" || fail "missing $name.ko"
    readelf -p .modinfo "$ko" | grep -Fq "vermagic=$release " || fail "wrong vermagic for $name"
    readelf -p .modinfo "$ko" | grep -Fq "name=$name" || fail "wrong module name for $name"
    strip --strip-debug -o "$out/$name.ko" "$ko"
done
printf '%s\n' "$release" > "$out/kernel.release"
(cd "$out" && sha256sum ./*.ko kernel.release > SHA256SUMS && sha256sum -c SHA256SUMS)
