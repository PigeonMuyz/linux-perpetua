#!/bin/sh
# No phone required. Run from the standalone experiment checkout.
set -eu
cd "$(dirname "$0")/.."
mkdir -p build upstream private/inputs out
chmod 700 private
fetch() {
    dest=$1
    if [ ! -f "$dest" ]; then
        curl -fLSs --retry 3 "$2" -o "$dest.partial"
        mv "$dest.partial" "$dest"
    fi
    printf '%s  %s\n' "$3" "$dest" | sha256sum -c -
}
fetch upstream/linux-7.2.12.tar.xz https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.2.12.tar.xz bb18468a8dc8978aa00caa6446e753f7b6da3fee56b6b7f38b16f9430ba02d4f
ref=https://raw.githubusercontent.com/ymdzq/OFRP-device_xiaomi_bomb/1c2568843b471be957ab50afdf2cf1226a1fbd9f/prebuilt
fetch private/reference-dtbo.img "$ref/dtbo.img" 5eb0f4669223fe2150372468c9b4c4505a4bca0c1d253d86617b6d27837a9d8d
fetch private/inputs/reference-dtb.img "$ref/dtb.img" 57d03c8572861b34b27bd8d835a19bf822895d86d223b7d5eaa1da4eabcfc11d
rev=cca37b656dfa398f0b7c32f0717ecb979ae09d61
if [ ! -d upstream/atom-mainline/.git ]; then
    git init -q upstream/atom-mainline
    git -C upstream/atom-mainline fetch -q --depth=1 https://github.com/Radiqalo/atom-mainline.git "$rev"
    git -C upstream/atom-mainline checkout -q --detach "$rev"
fi
test "$(git -C upstream/atom-mainline rev-parse HEAD)" = "$rev"
(cd upstream/atom-mainline && sha256sum -c SHA256SUMS)
rev=f52d38d3a2d0b298f4d42c188f8bacd5a62967c9
if [ ! -d upstream/perpetua/.git ]; then
    git init -q upstream/perpetua
    git -C upstream/perpetua remote add origin https://github.com/PigeonMuyz/linux-perpetua.git
    git -C upstream/perpetua sparse-checkout init --no-cone
    git -C upstream/perpetua sparse-checkout set --no-cone '/devices/handoff/' '/scripts/dtc/libfdt/' '/arch/arm64/Kconfig' '/arch/arm64/kernel/fdt-handoff.c' '/arch/arm64/kernel/setup.c' '/arch/arm64/include/asm/setup.h'
    git -C upstream/perpetua fetch -q --depth=1 --filter=blob:none origin "$rev"
    git -C upstream/perpetua checkout -q --detach "$rev"
fi
test "$(git -C upstream/perpetua rev-parse HEAD)" = "$rev"
fetch upstream/denial.zip https://packages.denialwm.org/images/denial-mobile-2026.12.06.zip 1df32991690296a087b768eefa43de86d39f7f921c34ef14196f2928a92c6666
