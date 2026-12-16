#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Disposable privileged Alpine/aarch64 VM test. No device or image arguments.
set -eu
export LC_ALL=C
umask 077
bb=/port/build/busybox
die() { echo "test-state: $*" >&2; exit 1; }
[ "$#" -eq 0 ] || die 'takes no arguments; existing images and devices are not accepted'
[ "$(uname -s):$(uname -m):$(id -u)" = Linux:aarch64:0 ] || die 'requires an Alpine ARM64 VM as root'
[ -f /etc/alpine-release ] && [ -x "$bb" ] || die 'requires Alpine and /port/build/busybox'
for tool in losetup mkfs.ext4 e2fsck awk stat mount umount; do
    command -v "$tool" >/dev/null || die "missing $tool"
done
losetup --version | grep -q 'util-linux' || die 'install util-linux losetup with --show'
[ -r /proc/self/mountinfo ] && [ -d /sys/class/block ] || die 'mount proc and sysfs first'

base=$(mktemp -d /tmp/bomb-state.XXXXXXXXXX)
outer=$base/userdata.ext4
media=$base/media
dir=$media/denial-bomb
image=$dir/state.ext4
lower=$base/lower
state=$base/state
root=$base/merged
outer_loop=
inner_loop=

# Accept only a loop owned by this run. Never detach an unrelated loop,
# even when allocation or an earlier cleanup attempt failed.
owns_loop() {
    case "$1" in /dev/loop[0-9]*) ;; *) return 1 ;; esac
    [ -b "$1" ] && [ "$(cat "/sys/class/block/${1##*/}/loop/backing_file")" = "$2" ]
}
detach() {
    owns_loop "$1" "$2" || return 1
    "$bb" losetup -d "$1" || return 1
    n=0
    while [ -e "/sys/class/block/${1##*/}/loop/backing_file" ]; do
        n=$((n + 1))
        [ "$n" -le 4 ] || return 1
        sleep 1
    done
}
unmount_if_present() {
    if awk -v m="$1" '$5==m {seen=1} END {exit !seen}' /proc/self/mountinfo; then
        umount "$1" || return 1
    fi
}
release_stack() {
    unmount_if_present "$root" || return 1
    unmount_if_present "$state" || return 1
    if [ -n "$inner_loop" ]; then
        detach "$inner_loop" "$image" || return 1
        inner_loop=
    fi
    unmount_if_present "$media" || return 1
    if [ -n "$outer_loop" ]; then
        detach "$outer_loop" "$outer" || return 1
        outer_loop=
    fi
}
cleanup() {
    rc=$?
    trap - EXIT
    trap '' HUP INT TERM
    if release_stack && unmount_if_present "$lower" &&
        awk -v d="$base" '$5==d || index($5,d"/")==1 {busy=1}
                           END {exit (NR==0 || busy)}' /proc/self/mountinfo; then
        rm -rf -- "$base" || exit 1
    else
        echo "test-state: cleanup incomplete. Retaining $base" >&2
        exit 1
    fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

assert_ro() {
    awk -v m="$1" '$5==m && $6 ~ /(^|,)ro(,|$)/ {ro=1} END {exit !ro}' /proc/self/mountinfo ||
        die "expected a read-only mount at $1"
}
check_image() {
    [ -d "$dir" ] && [ ! -L "$dir" ] && [ "$(stat -c %u:%g:%a "$dir")" = 0:0:700 ] ||
        die 'invalid state directory'
    [ -f "$image" ] && [ ! -L "$image" ] &&
        [ "$(stat -c %u:%g:%a:%h:%s "$image")" = 0:0:600:1:100663296 ] ||
        die 'invalid state image'
}
attach_outer() {
    [ -f "$outer" ] && [ ! -L "$outer" ] && [ -z "$outer_loop" ] || die 'invalid outer file'
    outer_loop=$(losetup -f --show "$outer")
    owns_loop "$outer_loop" "$outer" || die 'outer loop ownership mismatch'
}
boot_stack() {
    attach_outer
    "$bb" mount -t ext4 -o ro,noload,nosuid,nodev,noexec "$outer_loop" "$media"
    assert_ro "$media"
    check_image
    umount "$media"
    "$bb" mount -t ext4 -o rw,nosuid,nodev,noexec "$outer_loop" "$media"
    check_image

    # -f only selects a free loop. If another process wins the race the
    # BusyBox attach must fail; record ownership only after a successful bind.
    candidate=$(losetup -f)
    case "$candidate" in /dev/loop[0-9]*) ;; *) die 'unexpected free loop name' ;; esac
    [ -b "$candidate" ] && [ "$candidate" != "$outer_loop" ] &&
        [ ! -e "/sys/class/block/${candidate##*/}/loop/backing_file" ] || die 'loop not free'
    "$bb" losetup "$candidate" "$image"
    inner_loop=$candidate
    owns_loop "$inner_loop" "$image" || die 'inner loop ownership mismatch'
    "$bb" mount -t ext4 -o rw "$inner_loop" "$state"
    mkdir -p "$state/upper" "$state/work"
    "$bb" mount -t overlay -o "lowerdir=$lower,upperdir=$state/upper,workdir=$state/work" overlay "$root"
}
check_lower() {
    assert_ro "$lower"
    [ "$(cat "$lower/base")" = original ] && [ ! -e "$lower/marker" ] ||
        die 'lower layer changed'
}

mkdir "$media" "$base/source" "$lower" "$state" "$root"
echo original >"$base/source/base"
mount -o bind "$base/source" "$lower"
mount -o remount,bind,ro "$base/source" "$lower"
check_lower

# Format only regular files created inside this private scratch tree.
dd if=/dev/zero of="$outer" bs=1M count=0 seek=256
[ -f "$outer" ] && [ ! -L "$outer" ] || die 'not a new regular file'
features=encrypt,quota,project
if [ "${VM_NO_QUOTA:-0}" = 1 ]; then
    echo 'Test VM lacks quota. Testing the persistent stack without project quotas.'
    features=encrypt
fi
mkfs.ext4 -q -F -b 4096 -O "$features" "$outer"
attach_outer
"$bb" mount -t ext4 -o rw,nosuid,nodev,noexec "$outer_loop" "$media"
mkdir -m 0700 "$dir"
dd if=/dev/zero of="$image" bs=1M count=96
chown 0:0 "$dir" "$image"
chmod 0600 "$image"
check_image
mkfs.ext4 -q -F -b 4096 "$image"
release_stack

boot_stack
[ "$(cat "$root/base")" = original ] && [ ! -e "$root/marker" ] || die 'unexpected initial state'
echo persisted >"$root/marker"
echo copied-up >"$root/base"
check_lower
release_stack

boot_stack
[ "$(cat "$root/marker")" = persisted ] && [ "$(cat "$root/base")" = copied-up ] ||
    die 'overlay state did not survive a full unmount and reattach'
check_lower
release_stack

# Check the unmounted inner image through a read-only view of its carrier.
attach_outer
"$bb" mount -t ext4 -o ro,noload,nosuid,nodev,noexec "$outer_loop" "$media"
assert_ro "$media"
check_image
e2fsck -fn "$image"
release_stack
e2fsck -fn "$outer"
echo 'PASS UFS simulation: ext4 carrier, nested BusyBox loop, persistent overlay, immutable lower, both fsck checks'
