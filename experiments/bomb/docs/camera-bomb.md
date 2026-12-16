# Redmi 10X Pro 5G 相机资源与验证

本阶段已核对原机资源、候选驱动、供电路径和当前 Linux 的缺口。未对摄像头上电或读取 EEPROM，未确认实装供应商，尚无图像采集结果。公开的 [资源表](camera-resources.json) 只含筛选后的板级参数和源码校验值，不含原始镜像、设备标识、校准数据或照片。

## 证据范围

- 由原机 DTB 和 DTBO 的各一个条目合并得到 5 个插槽、14 个旧版 I²C 客户端和 24 个相机相关寄存器块。OrangeFox 中的五个 camera、三个 AF、五个 EEPROM 和 FAN53870 客户端均能对应。设备树创建客户端并不要求传感器实际应答。
- 原厂设备树的 14 个候选名与 [MiCode bomb 配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9be022c0db171ac622e528752410d613c0e4e64d/arch/arm64/configs/bomb_user_defconfig#L96) 取交集后剩下 10 个，原机 vendor 的 lib64 库名也能对应这 10 个候选。每组都有 Sunny 和 OFilm。DT 中另有 S5KGW1、两种 OV16A1Q 和 GC02M1B，未纳入首轮候选。
- OrangeFox 未提供可确认模组的 camera_info 记录。其 video0 至 video3 名称依次为 dpe-vid、mtk-vcodec-dec、mtk-vcodec-enc、mtk-jpeg-enc，只能证明相关图像处理、视频编解码和 JPEG 编码接口存在。

## 板级映射

下表的旧客户端来自原机 DT 和 OrangeFox。候选地址取自小米传感器驱动，按[厂商 I²C 层](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9be022c0db171ac622e528752410d613c0e4e64d/drivers/misc/mediatek/imgsensor/src/common/v1_1/imgsensor_i2c.c#L318)对写入 ID 右移一位。两列都不能代替实机 ID 校验。全部候选 MCLK 均为 24 MHz。

| 插槽 | 旧客户端 | 候选族 | 7 位候选地址 | 芯片原始 ID | 接口 | RST / PND / MCLK 引脚 | AVDD / DVDD |
|---|---|---|---|---|---|---|---|
| 0 MAIN | 2-005a | OV48B | 0x36 | 0x4842 | C-PHY 3 组 | 143 / 165 / 149 | L3 / L1 |
| 1 SUB | 4-0020 | S5K3T2 | 0x10，Sunny 另有 0x56 | 0x3142 | NCSI2 4 路 | 144 / 144 / 150 | L5 / L2 |
| 2 MAIN2 | 8-0040 | HI847 | 0x20 | 0x0847 | NCSI2 2 路 | 145 / 145 / 137 | L4 / GPIO147 |
| 3 SUB2 | 8-006e | GC5035 | 0x37 | 0x5035 | NCSI2 2 路 | 130 / 130 / 136 | L5 / GPIO133 |
| 4 MAIN3 | 4-005a | S5K4H7 | 0x2d | 0x487b | NCSI2 4 路 | 131 / 131 / 151 | L4 / GPIO148 |

[S5K3T2 Sunny](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9be022c0db171ac622e528752410d613c0e4e64d/drivers/misc/mediatek/imgsensor/src/common/v1_1/s5k3t2sunny_mipi_raw/s5k3t2sunnymipiraw_Sensor_bomb.c#L215) 与 [OFilm](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9be022c0db171ac622e528752410d613c0e4e64d/drivers/misc/mediatek/imgsensor/src/common/v1_1/s5k3t2ofilm_mipi_raw/s5k3t2ofilmmipiraw_Sensor_bomb.c#L215) 在 MT6873 上使用各自的 _bomb.c。旧写入 ID 0x5a 仅在注释中。五组 Sunny 驱动均在识别到对应供应商时给软件 ID 加一。[MiCode 芯片编号](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9be022c0db171ac622e528752410d613c0e4e64d/drivers/misc/mediatek/imgsensor/inc/kd_imgsensor.h#L637)和原始寄存器值应区别处理，单独读到芯片 ID 不足以判断供应商。

## 启用前必须核实的电气与总线约束

- [MT6873 平台配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9be022c0db171ac622e528752410d613c0e4e64d/drivers/misc/mediatek/imgsensor/src/mt6873/camera_hw/imgsensor_cfg_table.c#L31)将 MAIN 和 SUB 的 DVDD 接入调压器，其余三组经 GPIO 控制。不要把所有 pinctrl 备用状态都映射成独立供电。四个插槽的 RST 与 PND 复用了同一引脚。SUB 和 MAIN3 共用 GPIO146 选择 MIPI 路径，原厂 DT 仅提供 SEL，未见独立的 EN 状态。
- FAN53870 在 7-0035，默认状态名为 reset_active@gpio134，但 pinmux 实值为 0x1400，即 GPIO20 输出高。不能按节点名推断 GPIO134。L1 与 L2 的原厂初始值分别为 1.15 和 1.20 V，传感器时序表中 OV48B 与 S5K3T2 的请求值分别为 1.20 和 1.10 V。初始化值和运行值均需复核，不能直接写入。L4、L5 各有两路使用者，五组 DOVDD 共用 MT6359 的 vcamio。独立 AF 节点引用 L7，OIS 引用 L6。
- 四条 I²C 总线的原厂速率均为 400 kHz。资源表列明控制器、DMA、SCL/SDA、时钟和原始 GIC 三元组。主线的中断号、时钟编号和 I²C 适配器编号不能从旧系统照搬。SENINF_TOP 与 SENINF1 共用 0x1a004000 起始的 4 KiB，且落在 CAMSYS 的 64 KiB 范围内，驱动需要安排共享映射。不能根据插槽序号直接推断 SENINF 端口、CAMSV 通道、lane 顺序或极性。
- [V17 内核配置](checks/linux-ufs-v17.config)关闭 MEDIA_SUPPORT、MTK_IOMMU 和 PHY_MTK_MIPI_CSI_0_5。UFS 板树未启用以上四条 I²C 总线及摄像接收器。Linux 7.2.12 中 drivers/media/platform/mediatek 只有 jpeg、mdp、mdp3、vcodec、vpu。五组候选在 drivers/media/i2c/Kconfig 中只找到 VIDEO_HI847。hi847.c 第 23–24、2809、2873、2934–2946 行使用 19.2 MHz、四通道和 ACPI 匹配，与这里的 [HI847 双通道 24 MHz 配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/9be022c0db171ac622e528752410d613c0e4e64d/drivers/misc/mediatek/imgsensor/src/common/v1_1/hi847sunny_mipi_raw/hi847sunnymipiraw_Sensor.c#L150)不匹配。

## 复核与验收

在项目根目录运行。需要 Python 3、fdtoverlay、原机两份私有 DT 镜像和待检 UFS DTB。工具优先使用 PATH 中的 fdtoverlay，也可使用 build/wifi-dt/fdtoverlay。默认只读取已审阅的 MiCode 摘要。

```sh
python3 tools/camera-audit.py --check-inactive build/builtin-ufs.dtb \
  --config docs/checks/linux-ufs-v17.config
```

如需完整复核，加上 `--micode /path/to/Xiaomi_Kernel_OpenSource --linux /path/to/linux-7.2.12`。前者使用 MiCode 提交 9be022c0db171ac622e528752410d613c0e4e64d，后者只需该版本的 drivers/media。固定源码路径和 17 份文件的 SHA-256 已保存在资源表中。若要重建资源表，可用 `--micode /path/to/Xiaomi_Kernel_OpenSource --dump` 输出到临时文件并审阅差异。工具不会从网络下载、访问设备或自动改写资源表。检查失败时先核查原机镜像、板型和源码版本。

1. 首轮内核只启用 MEDIA_SUPPORT、MEDIA_SUPPORT_FILTER、MEDIA_CAMERA_SUPPORT、MEDIA_PLATFORM_SUPPORT，关闭 MEDIA_SUBDRV_AUTOSELECT、MEDIA_TEST_SUPPORT 和 VIDEO_ADV_DEBUG。运行 olddefconfig 后核对 VIDEO_DEV、MEDIA_CONTROLLER、VIDEO_V4L2_I2C。VIDEO_V4L2_SUBDEV_API、V4L2_FWNODE、V4L2_ASYNC 等隐藏项应由实际驱动选择。不要通过虚拟摄像头或不匹配的传感器驱动制造视频节点。
2. 运行 `/bin/sh tools/camera-status` 只读 sysfs 元数据。两行 CAMERA 输出报告视频类、媒体总线、节点计数和平台绑定。V4L2 核心已注册但所有摄像节点为零符合本阶段预期。仅有视频节点仍不能证明采集成功，脚本不会打开任何视频设备。可传入模拟 sysfs 根目录做离线测试。
3. 后续先核实控制器、调压器、复位、MCLK 以及引脚复用和共享电源引用计数，再逐槽校验芯片 ID 与模组信息。当前不应扫描整条 I²C 总线、盲开电源或向用户空间暴露原始 EEPROM。新增实体控制器时需重新审阅 `--check-inactive` 的适用范围。
4. 出图验收需同时确认传感器、CSI 接收器、CAMSV/RAW、DMA 和媒体拓扑的完整路径。对明确选定的真实摄像头验证连续帧序号、帧率、错误计数和多次停流后重新采集。无授权时不保存、传输或展示图像。

## 手机验证

第二十五版启动时 V4L2 类和媒体总线均已注册。video、media、subdev 节点计数均为零。相机控制器、SENINF 和 CAMSYS 尚未绑定。此阶段没有给未知模组强制上电，没有读出出厂标定数据，也没有生成相机帧。
