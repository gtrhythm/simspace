# 工艺卡汇总 · laser-engraver

排序 = 装配-工序序列(来料检验 → 下料/打印 → 装配);缺项计数显式列出,不许静默。

| 序 | 零件 | 类别 | 主工艺 | 工序数 | 关键尺寸 | 检验项 | 缺项 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 1 | [x_nut_seat](x_nut_seat.md) | 外购 | incoming-inspection | 2 | 0 | 0 | 2 | PASS |
| 2 | [z_nut_seat](z_nut_seat.md) | 外购 | incoming-inspection | 2 | 0 | 0 | 2 | PASS |

## 外购件 · 免工艺卡(按厂商规格验收;来料检验方式显式登记)

| part_id | 品名 | 来料检验方式 |
|---|---|---|
| alu-profile-2020 | 铝型材 2020 | 按厂商规格页来料检验 |
| alu-profile-2040 | 铝型材 2040 | 按厂商规格页来料检验 |
| alu-profile-4040 | 铝型材 4040 | 按厂商规格页来料检验 |
| alu-profile-4080 | 铝型材 4080 | 按厂商规格页来料检验 |
| linear-rail-mgn12h | 微型直线导轨 MGN12H | 按厂商规格页来料检验 |
| linear-rail-hgr20 | 重载直线导轨 HGR20 | 按厂商规格页来料检验 |
| linear-bearing-lm8uu | 直线轴承 LM8UU(配 8 mm 光轴) | 按厂商规格页来料检验 |
| leadscrew-t8-4start | T8 梯形丝杠(四头) | 按厂商规格页来料检验 |
| leadscrew-t8-single | T8 梯形丝杠(单头) | 按厂商规格页来料检验 |
| ballscrew-sfu1605 | 滚珠丝杠 SFU1605 | 按厂商规格页来料检验 |
| nut-antibacklash-t8 | T8 四头抗间隙螺母 | 按厂商规格页来料检验 |
| belt-gt2-6mm | 同步带 GT2(齿距 2 mm) | 按厂商规格页来料检验 |
| belt-gt3-9mm | 同步带 GT3(齿距 3 mm) | 按厂商规格页来料检验 |
| belt-htd3m-15mm | 同步带 HTD-3M(齿距 3 mm) | 按厂商规格页来料检验 |
| pulley-gt2-20t | 同步带轮 GT2 20 齿 | 按厂商规格页来料检验 |
| pulley-gt2-16t | 同步带轮 GT2 16 齿 | 按厂商规格页来料检验 |
| stepper-nema17-4238 | 步进电机 NEMA 17(42×38 mm) | 按厂商规格页来料检验 |
| stepper-nema17-4248 | 步进电机 NEMA 17(42×48 mm) | 按厂商规格页来料检验 |
| stepper-nema14-3526 | 步进电机 NEMA 14(35×26 mm) | 按厂商规格页来料检验 |
| stepper-28byj48 | 步进电机 28BYJ-48(5.625° 步距,带减速) | 按厂商规格页来料检验 |
| drv-a4988 | 步进驱动器 A4988 | 按厂商规格页来料检验 |
| drv-drv8825 | 步进驱动器 DRV8825 | 按厂商规格页来料检验 |
| drv-tb67s579ftg | 步进驱动器 TB67S579FTG | 按厂商规格页来料检验 |
| drv-mp6603 | 步进驱动器 MP6603 | 按厂商规格页来料检验 |
| drv-tb6600 | 步进驱动器 TB6600(通用模块) | 按厂商规格页来料检验 |
| mcu-arduino-uno-r3 | 主控板 Arduino Uno R3 | 按厂商规格页来料检验 |
| mcu-esp32-devkitc-v4 | 主控板 ESP32-DevKitC V4 | 按厂商规格页来料检验 |
| mcu-raspberry-pi-pico | 主控板 Raspberry Pi Pico(RP2040) | 按厂商规格页来料检验 |
| shield-cnc-v3 | CNC 扩展板 v3(GRBL 专用) | 按厂商规格页来料检验 |
| fw-grbl-v1.1 | 固件 GRBL v1.1 | 按厂商规格页来料检验 |
| fw-grblhal | 固件 grblHAL | 按厂商规格页来料检验 |
| fw-fluidnc | 固件 FluidNC | 按厂商规格页来料检验 |
| fw-smoothieware-v3 | 固件 Smoothieware v3 | 按厂商规格页来料检验 |
| laser-co2-tube-40w | CO2 玻璃管激光器 40 W(K40 型) | 按厂商规格页来料检验 |
| laser-co2-industrial-48s | 工业 CO2 激光器(48S 系列) | 按厂商规格页来料检验 |
| laser-diode-808nm-1w | 红外二极管激光模块 808 nm / 1 W | 按厂商规格页来料检验 |
| laser-dpss-355nm-5w | 二极管泵浦紫外(蓝光)激光器 355 nm / 5 W | 按厂商规格页来料检验 |
| laser-fiber-1064nm-20w | 光纤激光器 1064 nm / 20 W | 按厂商规格页来料检验 |
| lens-focusing-f1064-f4 | 聚焦焦镜 f=106.4 mm F#4 | 按厂商规格页来料检验 |
| lens-aspheric-f80 | 胶合非球面透镜 f=80 mm | 按厂商规格页来料检验 |
| lens-quartz-fused-silica | 熔融石英透镜(355/808 nm 适用) | 按厂商规格页来料检验 |
| laser-alignment-crosshair-650nm | 十字线对位激光模块 650 nm / 5 mW | 按厂商规格页来料检验 |
| align-ir-light-850nm | 红外对位光源 850 nm | 按厂商规格页来料检验 |
| camera-lens-12mm | 机器视觉镜头 12 mm | 按厂商规格页来料检验 |
| cam-ov2640-usb | USB 摄像头 OV2640 | 按厂商规格页来料检验 |
| cam-ov9281-global-shutter | 全局快门相机 OV9281 | 按厂商规格页来料检验 |
| cam-openmv-h7-r2 | 开源智能相机 OpenMV H7 R2 | 按厂商规格页来料检验 |
| cam-flir-blackfly-s-bfsu3-51s5m | 工业 USB3 相机 Blackfly S BFS-U3-51S5M | 按厂商规格页来料检验 |
| proj-dlp4500-dmd | DLP 微显示 DMD 0.45" WXGA | 按厂商规格页来料检验 |
| proj-dlp-lightcrafter-4500 | DLP LightCrafter 4500 评估板 | 按厂商规格页来料检验 |
| proj-uv-led-405nm | 405 nm UV LED 图案板 + 步进 XY 平台 | 按厂商规格页来料检验 |
| proj-laser-grid-650nm | 650 nm 激光点阵/网格投影(振镜或 XY 平台) | 按厂商规格页来料检验 |
| target-aruco-100x100 | ArUco 标定板 100×100 mm | 按厂商规格页来料检验 |
| target-apriltag-36h11 | AprilTag 36h11 标定板 100×100 mm | 按厂商规格页来料检验 |
| target-chessboard-a3 | 棋盘格标定板 A3 | 按厂商规格页来料检验 |
| target-cnc-aluminum-plate | CNC 加工铝标定板 6061 | 按厂商规格页来料检验 |
| wh-spoilboard-mdf | 牺牲板 MDF 6 mm(自制) | 按厂商规格页来料检验 |
| wh-honeycomb-bed | 蜂窝铝工作台(自制) | 按厂商规格页来料检验 |
| wh-clamp-toggle | 夹紧件(可调压夹/凸轮夹) | 按厂商规格页来料检验 |
| wh-vacuum-table | 真空吸附台(自制) | 按厂商规格页来料检验 |
| exhaust-fume-extractor | 工业排烟(单点抽烟) | 按厂商规格页来料检验 |
| exhaust-hose-100mm | 耐温排烟软管 Φ100 | 按厂商规格页来料检验 |
| chiller-water-2l | 激光冷水机(冷却水循环) | 按厂商规格页来料检验 |
| assist-air-pump | 气辅气泵 | 按厂商规格页来料检验 |
| assist-nozzle-8mm | 气嘴 Φ8 mm(单孔/多孔) | 按厂商规格页来料检验 |
| smoke-detector | 烟雾报警器 | 按厂商规格页来料检验 |
| mat-basswood-panel | 椴木层板 3 mm | 按厂商规格页来料检验 |
| mat-birch-plywood | 桦木胶合板 3/5/9/12 mm | 按厂商规格页来料检验 |
| mat-mdf | MDF 密度板 3/6/9 mm | 按厂商规格页来料检验 |
| mat-acrylic-pmma | 亚克力 PMMA 3/5 mm | 按厂商规格页来料检验 |
| mat-carbonfiber-epoxy | 碳纤维板(碳纤维 + 环氧)2/3 mm | 按厂商规格页来料检验 |
| mat-anodized-aluminum | 阳极氧化铝板(激光打标用) | 按厂商规格页来料检验 |
| fastener-tnut-m5 | T 型槽螺母 M5(弹簧滚珠型) | 按厂商规格页来料检验 |
| fastener-shcs-m4x20 | 内六角圆柱头螺钉 ISO 4762 M4×20 | 按厂商规格页来料检验 |
| fastener-heatinsert-m3 | 黄铜热熔螺母 M3 | 按厂商规格页来料检验 |
| fastener-lhx-m3 | 内六角扳手(对边 3 mm) | 按厂商规格页来料检验 |

**统计**:工艺卡 2 张 · 外购免卡 76 件(来料检验显式登记)· 缺项登记 4 条(全部显式登记)· 红项 0
