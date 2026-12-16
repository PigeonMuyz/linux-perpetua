#!/bin/sh
# Use a disposable Linux arm64 environment with loop and mount support.
set -eu
cd /port
echo '1df32991690296a087b768eefa43de86d39f7f921c34ef14196f2928a92c6666  upstream/denial.zip' | sha256sum -c -
mkdir -p /work /stock
cd /work
unzip -p /port/upstream/denial.zip denial-mobile-2026.12.06/userdata.img > userdata.img
echo 'c9a5368b9e3b1740e5b93e4878605f78b714ffd6c7bf9c147867b10f3f35cd30  userdata.img' | sha256sum -c -
simg2img userdata.img root.raw
e2fsck -fn root.raw
mount -t ext4 -o ro,noload,loop root.raw /stock
test -x /stock/usr/bin/deniald
test -f /stock/etc/systemd/system/denial.service.d/user.conf
cat /stock/etc/os-release | head -4
du -sh /stock
