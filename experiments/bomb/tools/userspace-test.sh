#!/bin/sh
# Construct a minimal subset of the actual ARM64 root in a disposable Linux VM.
set -eu
cd /work/stage
dst=/work/check
mkdir -p "$dst"/usr/bin "$dst"/usr/lib "$dst"/proc "$dst"/sys "$dst"/root "$dst"/dev/dri "$dst"/tmp "$dst"/etc
cp -a lib bin "$dst/"
cp -ar etc/denial "$dst/etc/"
cp -ar usr/lib/denial "$dst/usr/lib/"
cp -a etc/passwd etc/group etc/nsswitch.conf "$dst/etc/"
cp -a usr/bin/denial-session "$dst/usr/bin/"
for n in bash dirname readlink install mkdir mktemp mv cat rm sleep cmp env Xwayland deniald denialctl; do
    cp -L "usr/bin/$n" "$dst/usr/bin/$n"
    chroot . /usr/bin/ldd "/usr/bin/$n" | awk '/=> \// {print $3}'
done | sort -u >/work/libs
echo /usr/lib/ld-linux-aarch64.so.1 >>/work/libs
while read -r f; do cp -L ".$f" "$dst/usr/lib/"; done </work/libs
chroot "$dst" /usr/bin/deniald --version
tar -C "$dst" -cf /port/build/check.tar .
