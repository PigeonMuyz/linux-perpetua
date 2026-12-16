#!/bin/sh
# Run in the patched 7.2.12 kernel tree. DT tools supplied by dtc.
set -eu
p=${PORT:-/port}
out=$p/build
dt=arch/arm64/boot/dts/mediatek
n=mt6873-xiaomi-bomb
cp "$p/kernel/$n.dts" "$dt/"
awk '$1!="chosen" && $1!="reserved_memory" {printf "        shim_%s: %s-placeholder { status = \"disabled\"; };\n", $1, $1}' "$p/kernel/bomb-symbols.txt" > "$dt/bomb-fixups.dtsi"
gcc -E -nostdinc -undef -D__DTS__ -x assembler-with-cpp -I scripts/dtc/include-prefixes -I include -I "$dt" "$dt/$n.dts" > "$out/bomb.pre.dts"
dtc -@ -I dts -O dtb -o "$out/$n.dtb" "$out/bomb.pre.dts"
python3 "$p/tools/overlay.py" "$out/$n.dtb" "${DTBO:-$p/private/reference-dtbo.img}"
