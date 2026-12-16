# Redmi 10X Pro 的运动和环境传感器

第十七版之后的开发内核尝试让 Linux 通过 SPI2 和 I²C1 直接读取传感器。这里只记录原厂线索、驱动保护和测试方法。固件里存在某个驱动名称，只能说明该型号是候选。需要在实机上核对身份、IIO 采样和上层服务。

## 原厂线索

合并原厂 DTB 与 DTBO 后，`/gyro` 和 `/als` 都只有 phandle。SPI2、I²C1 没有挂在主处理器侧的子设备。原厂指纹设备使用 SPI1，本次保留其原有状态。参照 [atom 的 MT6873 移植](https://github.com/Radiqalo/atom-mainline)核实控制器、时钟和引脚复用方式。Pro 的出厂传感器固件中出现 `lsm6dso`、`lsm6dsoq`、`akm09918` 和 `TMD2750`。没有复制出厂固件、传感器校准数据或个人配置。

| 原厂 OrangeFox 的管脚状态 | 主处理器模式 1 | 驱动检查 |
| --- | --- | --- |
| GPIO114 至 117，模式 2，SCP SPI2 | SPI2，物理地址 `0x11012000`，中断 161 | CS0，1 MHz，LSM6DSO 系列 |
| GPIO118、119，模式 2，SCP I²C0 | I²C1，物理地址 `0x11d20000`，中断 113 | 400 kHz，7 位地址 `0x0c`，AK09918 |

协处理器和主处理器的 I²C 总线编号不同。原厂 `scl-gpio-id` 和 `sda-gpio-id` 分别是 118、119。MT6873 引脚定义将这两个引脚的模式 1 映射到主处理器的 SCL1 和 SDA1。[开发设备树](../kernel/sensors-bomb.dtsi)只在不运行 SCP 的 UFS 内核中使用。不要在运行原厂传感器协处理器的环境中切换总线。这里没有添加电压、复位 GPIO、IRQ 布线或安装方向假设。

## 身份检查

- [LSM6DSO 规格书第 9.11 节](https://www.st.com/resource/en/datasheet/lsm6dso.pdf#page=48)给出 `WHO_AM_I` 地址 `0x0f` 和固定值 `0x6c`。[驱动补丁](../kernel/sensors-strict-id.patch)让使用 `st,disable-sensor-hub` 的这类设备先连续读取两次身份值。读取失败或结果不符时直接退出，不写传感器的页面选择和配置寄存器。停用 IMU 辅助总线的自动探测。这个 ID 不能独立区分所有 LSM6DSO 系列变体。
- [AK09918 规格书](https://files.waveshare.com/upload/c/cf/AKM-AK09918C.pdf#page=22)给出 WIA1 和 WIA2。[磁力计补丁](../kernel/sensors-ak09918.patch)要求设备完整返回 `0x48 0x0c`。AK09918 没有旧型号的灵敏度熔丝读取模式，跳过该步并按标称 0.15 µT/LSB 换算。
- 光感与接近传感器暂时只保留 TMD2750 这一固件线索。没有足够的硬件应答和寄存器资料，未做盲扫或写入，未启用接近传感器发射器。

## 集成与验证

在 Linux 7.2.12 应用四个基础补丁后，再应用上述两个传感器补丁。只在 UFS 的内置设备树包含 `sensors-bomb.dtsi`，并内建 `CONFIG_IIO_ST_LSM6DSX`、`CONFIG_IIO_ST_LSM6DSX_SPI` 和 `CONFIG_AK8975`。现有 MTK SPI、I²C、MT8192 I²C 时钟控制器和 IIO 配置也须保留。主机使用 `fdtget` 对照本机合并后的原厂树、目标内置树和构建配置。

```sh
python3 tools/sensors-check.py build/wifi-dt/merged.dtb build/builtin-ufs.dtb build/ufs.config
```

[状态采样脚本](../tools/sensors-status.sh)在手机上读取已绑定的 IIO 设备，分开报告控制器、芯片身份、IIO 注册和三轴读取状态。三个轴分次读取，静止时陀螺仪全零也可能正常。脚本跳过已启用缓冲采样的通道，USB 只回传分类。读取 ST 单次样本需要等待传感器稳定，避免高频调用。

若 Phonewave 的 `steinerd` 已经运行，脚本会查询 `org.steinerd.Sensors1` 的能力标志。自动旋转需单独校验安装方向，指南针还需校准和实测方向。三轴可读无法证明这两项功能已通过。

## 实机结果

第二十二版通过 SPI2 确认了 LSM6DSO 系列身份和两组三轴读数。I²C1 可以注册，AK09918 初次读 WIA 却返回 -110。第二十四版改用板上 I²C0 和 I²C5 已使用的 MT6875 控制器兼容项，启用对应 APDMA 同步路径，保留引脚、地址、供电和分频。随后的启动通过磁力计身份检查，磁场三轴可读。Phonewave 报告 HasAccel、HasGyro、HasOrientation、HasCompass 为真。指南针未进行硬铁、软铁和安装方向校准。光感、接近仍不可用。

ST 驱动单次读取每个轴时等待 3 至 4 个采样周期。在同一台手机上，12.5 Hz 的每组三轴读取需要 729 至 732 毫秒。改用加速度计 208 Hz、陀螺仪 104 Hz 后，第二十五版连续三次读数分别耗时 47、48、48 毫秒和 96、96、96 毫秒。这里测的是顺序读取时间。方向服务还会等待姿势稳定。

第二十四版竖持时曾返回 right-up，平放屏幕朝上时加速度主轴为 +Z。第二十五版将加速度和角速度从芯片坐标变到屏幕坐标，采用 X = -Y、Y = X、Z = Z 的正交变换。实机从两组 IIO 的 mount_matrix 读回该矩阵。用户确认旋转方向恢复正常。该矩阵只适用于此处核实的惯性传感器。
