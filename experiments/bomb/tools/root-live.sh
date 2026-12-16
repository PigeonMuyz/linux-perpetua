#!/bin/sh
# A volatile root. Keep the official setup session, disable network listeners,
# remove only Android images and optional development/documentation payloads.
set -eu
test -f /stock/etc/systemd/system/denial.service.d/user.conf
dev=/port/phonewave/devices/bomb
mkdir -p /work/stage /port/out
cd /work/stage
test ! -e usr
(cd /stock && tar --xattrs --acls --numeric-owner -cf - \
 --exclude=./usr/lib/droidloom/images --exclude=./usr/lib/droidloom/addons \
 --exclude=./usr/include --exclude=./usr/share/doc --exclude=./usr/share/man \
 --exclude=./usr/share/gtk-doc .) | tar --numeric-owner --xattrs --acls -xf -
printf '# / is a live overlay assembled by the bomb initramfs.\n' >etc/fstab
cp "$dev/outputs.conf" etc/denial/outputs.conf
cp "$dev/boot/tail/systemd/system/denial.service.d/bomb.conf" etc/systemd/system/denial.service.d/
for unit in phonewave-droidloom.service phonewave-flashed-packages.service phonewave-tail-packages.service sshd.service sshd.socket avahi-daemon.service avahi-daemon.socket systemd-networkd-wait-online.service NetworkManager-wait-online.service pacman-keyring.service systemd-pstore.service; do
    ln -sfn /dev/null "etc/systemd/system/$unit"
done
mkdir -p etc/systemd/user
for u in usr/lib/systemd/user/droidloom*.service usr/lib/systemd/user/droidloom*.socket; do
    ln -sfn /dev/null "etc/systemd/user/${u##*/}"
done
test -L etc/systemd/system/multi-user.target.wants/denial.service
test -x usr/bin/denial-session
test -e usr/lib/dri/panfrost_dri.so
test -x usr/lib/systemd/systemd
test -s usr/lib/denial/flutter/lib/libapp.so
chroot . /usr/bin/deniald --version
chroot . /usr/lib/systemd/systemd --version | head -n1
mksquashfs . /work/bomb.squashfs -noappend -processors 3 -mem 384M -no-progress -comp zstd -Xcompression-level 8 -b 256K
unsquashfs -s /work/bomb.squashfs
cp /work/bomb.squashfs /port/out/denial-bomb.squashfs
