#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Sample only the bound IIO devices. No raw motion, field, or log data leaves
# the handset. Call sparingly: the ST driver waits for settling on every axis.
export LC_ALL=C

sample_axes() {
    dir=$1
    kind=$2
    prefix=$3
    if [ -r "$dir/buffer/enable" ] && [ "$(cat "$dir/buffer/enable")" = 1 ]; then
        echo "SENSOR $kind sample=buffer-active"
        return
    fi
    # The readings are independent one-shots, not a simultaneous vector.
    # shellcheck disable=SC2016  # awk owns its field references.
    if result=$(timeout 5 awk '
        FNR != 1 || $0 !~ /^-?[0-9]+$/ || $1 < -32768 || $1 > 32767 {bad=1}
        $1 != 0 {nonzero=1}
        END {
            if (bad || NR != 3) exit 1
            print nonzero ? "nonzero" : "all-zero"
        }' "$dir/in_${prefix}_x_raw" "$dir/in_${prefix}_y_raw" "$dir/in_${prefix}_z_raw" 2>/dev/null); then
        echo "SENSOR $kind xyz=$result"
    else
        echo "SENSOR $kind sample=unavailable"
    fi
}

spi=missing
i2c=missing
[ ! -L /sys/bus/platform/devices/11012000.spi/driver ] || spi=bound
[ ! -L /sys/bus/platform/devices/11d20000.i2c/driver ] || i2c=bound
echo "SENSOR spi2=$spi i2c1=$i2c"
timeout 3 journalctl -q -k -b -o cat --no-pager 2>/dev/null | awk '
/LSM6DSO ID verified$/ {imu="verified"}
/LSM6DSO ID read failed|failed to read whoami register/ {imu="read-failed"}
/LSM6DSO ID mismatch|unsupported whoami/ {imu="mismatch"}
/AK09918 ID verified$/ {mag="verified"}
/AK09918 ID mismatch/ {mag="mismatch"}
/ak8975 .*Error reading WIA/ {mag="read-failed"}
/ak8975 .*Unexpected device/ && !mag {mag="unconfirmed"}
END {
    if (imu) print "SENSOR lsm6dso id=" imu
    if (mag) print "SENSOR ak09918 id=" mag
}'

accel=0
gyro=0
magn=0
for dev in /sys/bus/iio/devices/iio:device*; do
    [ -r "$dev/name" ] || continue
    case "$(readlink -f "$dev")/$(cat "$dev/name")" in
        */11012000.spi/*/lsm6dso_accel)
            accel=1
            sample_axes "$dev" accel accel ;;
        */11012000.spi/*/lsm6dso_gyro)
            gyro=1
            sample_axes "$dev" gyro anglvel ;;
        */11d20000.i2c/*-000c/*)
            [ -r "$dev/in_magn_x_raw" ] || continue
            magn=1
            sample_axes "$dev" magn magn ;;
    esac
done
echo "SENSOR iio accel=$accel gyro=$gyro magn=$magn"

# Check an already-running Phonewave daemon. Do not start it, make a claim,
# or report the orientation of the device.
if command -v busctl >/dev/null && systemctl is-active --quiet steinerd.service 2>/dev/null; then
    for prop in HasAccel HasGyro HasCompass HasOrientation HasLight HasProximity; do
        value=$(timeout 2 busctl --system --auto-start=no --timeout=1 get-property \
            org.steinerd /org/steinerd org.steinerd.Sensors1 "$prop" 2>/dev/null)
        case "$value" in
            'b true') echo "SENSOR steinerd $prop=1" ;;
            'b false') echo "SENSOR steinerd $prop=0" ;;
            *) echo 'SENSOR steinerd unavailable'; break ;;
        esac
    done
fi
