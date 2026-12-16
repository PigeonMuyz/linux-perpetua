#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Check the two direct sensor buses against a merged stock bomb tree."""
import argparse
from pathlib import Path
import subprocess


def check(condition, message):
    if not condition:
        raise ValueError(message)


class Tree:
    def __init__(self, path):
        self.path = path

    def get(self, option, node, *args):
        return subprocess.check_output(
            ["fdtget", *option.split(), self.path, node, *args], text=True
        ).strip()

    def cells(self, node, key):
        return tuple(map(int, self.get("-t u", node, key).split()))

    def children(self, node):
        return self.get("-l", node).split()

    def properties(self, node):
        return set(self.get("-p", node).split())


def verify(stock, dt, config):
    for option in ("IIO", "I2C_MT65XX", "SPI_MT65XX", "COMMON_CLK_MT8192_IMP_IIC_WRAP",
                   "IIO_ST_LSM6DSX", "IIO_ST_LSM6DSX_SPI", "AK8975"):
        check(f"CONFIG_{option}=y" in config, "Missing " + option)
    check(not any(line.startswith("CONFIG_MTK_SCP=") for line in config), "SCP enabled")
    check(not any(node.startswith(("scp@", "spi@11010000", "spi1@11010000"))
                  for node in dt.children("/")), "SCP or fingerprint bus is present")
    check(stock.get("-t s", "/spi1@11010000/fingerprint@0", "compatible")
          == "goodix,goodix-fp", "Expected Pro fingerprint on a separate bus")
    check(dt.cells("/clock-controller@11d23000", "reg")
          == stock.cells("/imp_iic_wrap_ws@11d23000", "reg"), "I2C1 clock MMIO")

    pio = "/pinctrl@10005000"
    for name, address, child, gpios, target, chip, allowed in (
        ("spi2", "11012000", "imu@0", (114, 115, 116, 117), 0, "st,lsm6dso",
         {"compatible", "reg", "spi-max-frequency", "mount-matrix", "st,disable-sensor-hub"}),
        ("i2c1", "11d20000", "magnetometer@c", (118, 119), 12, "asahi-kasei,ak09918",
         {"compatible", "reg"}),
    ):
        bus = "/" + name[:-1] + "@" + address
        src = "/" + name + "@" + address
        check(not stock.children(src), f"Stock {name} has AP children")
        check(dt.children(bus) == [child], f"Unexpected devices on {name}")
        for attr in ("reg", "interrupts"):
            check(dt.cells(bus, attr) == stock.cells(src, attr), name + " " + attr)
        check(dt.cells(bus, "clocks")[-1] == stock.cells(src, "clocks")[-1],
              name + " infra clock")
        if name == "spi2":
            check(dt.cells(bus, "mediatek,pad-select") == stock.cells(src, "mediatek,pad-select"),
                  "SPI pad")
            matrix = tuple(map(int, dt.get("-t s", bus + "/" + child, "mount-matrix").split()))
            check(matrix == (0, -1, 0, 1, 0, 0, 0, 0, 1), "IMU mounting matrix")
            check(dt.cells(bus + "/" + child, "spi-max-frequency") == (1000000,), "SPI frequency")
        else:
            check(dt.get("-t s", bus, "compatible") == "mediatek,mt6875-i2c", "I2C1 APDMA")
            for prop in ("clock-div", "clock-frequency"):
                check(dt.cells(bus, prop) == stock.cells(src, prop), prop)
            for index, prop in enumerate(("scl-gpio-id", "sda-gpio-id")):
                check(stock.cells(src, prop) == (gpios[index],), prop)
        node = bus + "/" + child
        check(dt.get("-t s", node, "compatible") == chip, "Chip " + name)
        check(dt.cells(node, "reg") == (target,), "Address " + name)
        check(dt.properties(node) == allowed, "Unexpected sensor properties " + name)
        group = pio + "/" + name + "-sensor-pins"
        check(dt.cells(bus, "pinctrl-0") == dt.cells(group, "phandle"), name + " pinctrl")
        mux = dt.cells(group + "/bus-pins", "pinmux")
        check(mux == tuple(pin * 256 + 1 for pin in gpios), name + " AP pins")

    pins = []
    for group in dt.children(pio):
        prefix = pio + "/" + group
        for child in dt.children(prefix):
            path = prefix + "/" + child
            if "pinmux" in dt.properties(path):
                pins += [cell >> 8 for cell in dt.cells(path, "pinmux")]
    check(all(pins.count(pin) == 1 for pin in range(114, 120)), "Pin conflict")
    print("PASS SPI2 and I2C1 stock MMIO, IRQ, infra gates and AP pinmux")
    print("PASS LSM6DSO CS0 without hub, AK09918 at 0x0c, no SCP or SPI1")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock", help="stock DTB after vendor overlay application")
    parser.add_argument("built", help="built-in UFS DTB")
    parser.add_argument("config", type=Path, help="final Linux .config")
    args = parser.parse_args()
    verify(Tree(args.stock), Tree(args.built), set(args.config.read_text().splitlines()))
