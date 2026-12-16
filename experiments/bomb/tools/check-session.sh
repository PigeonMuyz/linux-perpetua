#!/bin/sh
set -eu
test "$(adb get-state)" = recovery
test "$(adb shell getprop ro.product.device | tr -d '\r\n')" = bomb
adb shell 'grep -q "^tmpfs /tmp " /proc/mounts'
tmp=$(adb shell 'mktemp -d /tmp/denial-check.XXXXXX'|tr -d '\r\n')
printf "%s\n" "$tmp" | grep -Eq "^/tmp/denial-check\.[[:alnum:]]{6}$" || exit 2
trap 'adb shell "rm -rf $tmp"' EXIT
adb push build/check.tar build/check-session "$tmp/" >/dev/null
adb shell "cd $tmp && tar -xf check.tar && touch dev/null && chmod 700 check-session && ./check-session"
