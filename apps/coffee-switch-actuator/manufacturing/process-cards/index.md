# 工艺卡汇总 · coffee-switch-actuator

排序 = 装配-工序序列(来料检验 → 下料/打印 → 装配);缺项计数显式列出,不许静默。

| 序 | 零件 | 类别 | 主工艺 | 工序数 | 关键尺寸 | 检验项 | 缺项 | 状态 |
|---|---|---|---|---|---|---|---|---|
| 1 | [made-carriage](made-carriage.md) | 自制 | fdm | 4 | 2 | 2 | 0 | PASS |
| 2 | [made-clamp-base](made-clamp-base.md) | 自制 | laser-cut | 3 | 3 | 3 | 0 | PASS |
| 3 | [made-elec-box](made-elec-box.md) | 自制 | fdm | 4 | 1 | 1 | 0 | PASS |
| 4 | [made-finger-30](made-finger-30.md) | 自制 | fdm | 4 | 7 | 7 | 0 | PASS |
| 5 | [made-finger-35](made-finger-35.md) | 自制 | fdm | 4 | 7 | 7 | 0 | PASS |
| 6 | [made-finger-40](made-finger-40.md) | 自制 | fdm | 4 | 7 | 7 | 0 | PASS |
| 7 | [made-finger-seat](made-finger-seat.md) | 自制 | fdm | 4 | 3 | 3 | 0 | PASS |
| 8 | [made-lateral-seat](made-lateral-seat.md) | 自制 | fdm | 4 | 4 | 4 | 0 | PASS |
| 9 | [made-left-edge-clip](made-left-edge-clip.md) | 自制 | laser-cut | 3 | 2 | 2 | 0 | PASS |
| 10 | [made-lift-cam](made-lift-cam.md) | 自制 | fdm | 4 | 4 | 4 | 0 | PASS |
| 11 | [made-limit-block-1](made-limit-block-1.md) | 自制 | fdm | 4 | 2 | 2 | 0 | PASS |
| 12 | [made-limit-block-2](made-limit-block-2.md) | 自制 | fdm | 4 | 2 | 2 | 0 | PASS |
| 13 | [made-limit-block-3](made-limit-block-3.md) | 自制 | fdm | 4 | 2 | 2 | 0 | PASS |
| 14 | [made-motor-mount](made-motor-mount.md) | 自制 | fdm | 4 | 1 | 1 | 0 | PASS |
| 15 | [made-motor-plate](made-motor-plate.md) | 自制 | laser-cut | 3 | 1 | 1 | 0 | PASS |
| 16 | [made-rail-support-mid](made-rail-support-mid.md) | 自制 | laser-cut | 3 | 1 | 1 | 0 | PASS |
| 17 | [made-rail-support-rear](made-rail-support-rear.md) | 自制 | laser-cut | 3 | 1 | 1 | 0 | PASS |
| 18 | [made-rear-hook](made-rear-hook.md) | 自制 | laser-cut | 3 | 2 | 2 | 0 | PASS |

## 外购件 · 免工艺卡(按厂商规格验收;来料检验方式显式登记)

| part_id | 品名 | 来料检验方式 |
|---|---|---|
| esp32-c3-mini-1 | ESP32-C3-MINI-1 无线模组（BLE 5.0 + Wi-Fi，RISC-V） | 按厂商规格页来料检验 |
| esp32-c6-mini-1 | ESP32-C6-MINI-1 无线模组（BLE 5.3 + Wi-Fi 6 + 802.15.4） | 按厂商规格页来料检验 |
| esp32-c3-wroom-02 | ESP32-C3-WROOM-02 无线模组（PCB 天线 / U.FL） | 按厂商规格页来料检验 |
| esp32-c3-devkitm-1 | ESP32-C3-DevKitM-1 开发板 | 按厂商规格页来料检验 |
| nrf52832-module | nRF52832 BLE 模组（如 Raytac MDK-BT200C / E73-2G4M08S1C） | 按厂商规格页来料检验 |
| nrf52840-module | nRF52840 BLE 模组（BLE 5.0，资源更足） | 按厂商规格页来料检验 |
| adafruit-bluefruit-le-feather-3406 | Adafruit Feather nRF52 Bluefruit LE 开发板（nRF52832） | 按厂商规格页来料检验 |
| tlsr8258-module | Telink TLSR8258 BLE 模组（BLE 5 + 802.15.4 + Zigbee 多协议） | 按厂商规格页来料检验 |
| rtl8763bs-module | Realtek RTL8763BS BLE 模组 | 按厂商规格页来料检验 |
| hc-05 | HC-05 蓝牙串口透传模块（⚠ BR/EDR，不是 BLE） | 按厂商规格页来料检验 |
| hc-06 | HC-06 蓝牙串口透传模块（⚠ BR/EDR，不是 BLE；仅 AT 从机模式） | 按厂商规格页来料检验 |
| hm-10 | HM-10 BLE 串口透传模块（BLE 4.0，CC2541 方案） | 按厂商规格页来料检验 |
| jdy-31 | JDY-31 BLE 串口透传模块（国产 BLE AT，UART 双向透传） | 按厂商规格页来料检验 |
| tb6612fng | TB6612FNG 双 H 桥电机驱动 IC（东芝） | 按厂商规格页来料检验 |
| tb6612fng-module-adafruit-2448 | Adafruit TB6612 1.2A DC/步进驱动 breakout（商品号 2448） | 按厂商规格页来料检验 |
| tb6612fng-carrier-pololu-713 | Pololu TB6612FNG 双电机驱动载板（商品号 713） | 按厂商规格页来料检验 |
| drv8833 | DRV8833 双 H 桥电机驱动 IC（TI，内置电流调节） | 按厂商规格页来料检验 |
| drv8833-breakout-adafruit-3297 | Adafruit DRV8833 DC/步进驱动 breakout（商品号 3297） | 按厂商规格页来料检验 |
| drv8871 | DRV8871 单 H 桥电机驱动 IC（TI，硬件 ILIM 限流） | 按厂商规格页来料检验 |
| drv8871-breakout-adafruit-3190 | Adafruit DRV8871 DC 电机驱动 breakout 3.6A（商品号 3190） | 按厂商规格页来料检验 |
| drv8955 | DRV8955 四半桥电机驱动 IC（TI，内建电流检测 + 展频降 EMI） | 按厂商规格页来料检验 |
| vnh5019-carrier-pololu-1451 | Pololu VNH5019 电机驱动载板（商品号 1451，带电流检测输出） | 按厂商规格页来料检验 |
| l298n-module | L298N 双 H 桥模块（⚠ BJT 架构，效率低） | 按厂商规格页来料检验 |
| bts7960-module | BTS7960 43A 大功率直流电机驱动模块 | 按厂商规格页来料检验 |
| a4988-breakout-adafruit-6109 | Adafruit A4988 步进驱动 breakout（商品号 6109） | 按厂商规格页来料检验 |
| drv8825 | DRV8825 步进驱动 IC（TI，1/32 微步） | 按厂商规格页来料检验 |
| tmc2209-breakout-adafruit-6121 | Adafruit TMC2209 静音步进驱动 breakout（商品号 6121） | 按厂商规格页来料检验 |
| ina219-breakout-adafruit-904 | INA219 高边电流/功率传感器 breakout（商品号 904） | 按厂商规格页来料检验 |
| acs712-5a-module | ACS712 5A 霍尔电流传感器模块 | 按厂商规格页来料检验 |
| ina181a1-opamp | INA181A1 电流检测放大器（增益 20 V/V，轨到轨输出） | 按厂商规格页来料检验 |
| shunt-resistor-0r1-1pct | 0.1 Ω 1% 合金电阻分流器（2512 封装，1 W） | 按厂商规格页来料检验 |
| hall-switch-49e | 49E 霍尔开关（TO-92，单极常闭型）+ 小磁铁 | 按厂商规格页来料检验 |
| as5600-encoder-module | AS5600 磁编码器模块（12 bit 绝对角度） | 按厂商规格页来料检验 |
| limit-switch-micro | 微型行程限位开关（带滚轮柱塞） | 按厂商规格页来料检验 |
| photocoupler-indicator-sense | 光电隔离读数组件（光敏电阻 + 光耦）——读咖啡机指示灯 | 按厂商规格页来料检验 |
| adapter-9v-2a | 9 V / 2 A 开关电源适配器（CCC 认证，带 5.5×2.1 mm DC 头） | 按厂商规格页来料检验 |
| mp1584-buck-module | MP1584 可调降压模块（DC-DC Buck） | 按厂商规格页来料检验 |
| lm2596-buck-module | LM2596 可调降压模块（老牌方案） | 按厂商规格页来料检验 |
| tps5430-sot23-6 | TPS5430 降压转换器（3 A，MOSFET 内置，SOT-23-6） | 按厂商规格页来料检验 |
| ams1117-3v3 | AMS1117-3.3 线性稳压器（LDO） | 按厂商规格页来料检验 |
| me6211c33 | ME6211C33M5G 低静态电流 LDO（3.3 V，±80 mA） | 按厂商规格页来料检验 |
| ss54-schottky | SS54 肖特基二极管（防反接 / 降压续流） | 按厂商规格页来料检验 |
| fuse-resettable-1a1 | 自恢复保险丝（PPTC）1.1 A / 6 V | 按厂商规格页来料检验 |
| electrolytic-470uf-25v | 电解电容 470 µF / 25 V（低 ESR）+ 1 µF 陶瓷 | 按厂商规格页来料检验 |
| mlcc-100nf-50v-x7r | MLCC 陶瓷电容 100 nF / 50 V（X7R，0805） | 按厂商规格页来料检验 |
| common-mode-choke-act45b-101 | 共模扼流圈 100 µH / 600 Ω@100 MHz（电机线用） | 按厂商规格页来料检验 |
| ferrite-bead-blm21pg221 | 铁氧体磁珠 BLM21PG221SN1D（220 Ω@100 MHz，2 A） | 按厂商规格页来料检验 |
| cap-y-10nf-1kv | 安规 Y 电容 10 nF / 1 kV（安规型） | 按厂商规格页来料检验 |
| tvs-smaj-5v | TVS 二极管 SMAJ5.0A（输入过压保护） | 按厂商规格页来料检验 |
| connector-jst-ph-4p | JST-PH 2.0 mm 4P 卧贴/直插连接器 + 对插线 | 按厂商规格页来料检验 |
| terminal-block-5mm-2p | 5.08 mm 接线端子 KF301-2P（电机与电源输入） | 按厂商规格页来料检验 |
| header-2p54 | 2.54 mm 排针 / 排母（1×6 / 2×4） | 按厂商规格页来料检验 |
| wire-silicone-26awg | 硅胶软线 26 AWG（多色，信号用） | 按厂商规格页来料检验 |
| wire-motor-24awg | 电机引线 24 AWG（双绞） | 按厂商规格页来料检验 |
| nrf-connect-app | nRF Connect（手机 App，Nordic 出品，BLE 调试/串口透传） | 按厂商规格页来料检验 |
| flutter-blue-plus-sdk | flutter_blue_plus（Flutter BLE 插件，量产 App 用） | 按厂商规格页来料检验 |
| espressif-esp-idf | ESP-IDF（BLE SoC 固件框架，开源） | 按厂商规格页来料检验 |
| resistor-rilim-294k-383k-499k | DRV8871 限流设定电阻（E96，1%，三档力位各一只） | 按厂商规格页来料检验 |
| battery-18650-holder-2s | 2×18650 电池盒（便携方案，7.4 V） | 按厂商规格页来料检验 |
| rail-mgn12h | 微型直线导轨 MGN12H(导轨条) | 按厂商规格页来料检验 |
| block-mgn12h | 微型直线导轨滑块 MGN12H | 按厂商规格页来料检验 |
| block-mgn9h | 微型直线导轨滑块 MGN9H(窄型) | 按厂商规格页来料检验 |
| linear-bearing-lm8uu | 直线轴承 LM8UU(配 8 mm 光轴) | 按厂商规格页来料检验 |
| shaft-8mm-1000 | 冷拉光轴 Ø8 × 1000 mm | 按厂商规格页来料检验 |
| leadscrew-t8x2 | T8×2 梯形丝杠(单头 2 mm 导程) | 按厂商规格页来料检验 |
| leadscrew-t8x1 | T8×1 梯形丝杠(单头,自锁最好) | 按厂商规格页来料检验 |
| nut-t8-antibacklash | T8 消隙(防间隙)梯形螺母 | 按厂商规格页来料检验 |
| ballscrew-sfu1605 | 滚珠丝杠 SFU1605(带预压螺母) | 按厂商规格页来料检验 |
| support-bk15 | 丝杠固定座 BK15(带锁紧螺母) | 按厂商规格页来料检验 |
| bearing-608zz | 深沟球轴承 608ZZ(8×22×7) | 按厂商规格页来料检验 |
| bearing-625zz | 深沟球轴承 625ZZ(5×16×5) | 按厂商规格页来料检验 |
| bearing-626zz | 深沟球轴承 626ZZ(6×19×6) | 按厂商规格页来料检验 |
| bearing-mr126 | 薄壁轴承 MR126(6×13×4,MGN12 用) | 按厂商规格页来料检验 |
| belt-gt2-6mm | 同步带 GT2 / S2M(齿距 2 mm,宽 6 mm) | 按厂商规格页来料检验 |
| belt-gt3-9mm | 同步带 GT3 / S3M(齿距 3 mm,宽 9 mm) | 按厂商规格页来料检验 |
| pulley-gt2-16t | 同步带轮 GT2-16T(带宽 6 mm 型) | 按厂商规格页来料检验 |
| pulley-gt2-20t | 同步带轮 GT2-20T(带宽 6 mm 型) | 按厂商规格页来料检验 |
| pulley-gt3-20t | 同步带轮 GT3-20T(带宽 9 mm 型) | 按厂商规格页来料检验 |
| spur-gear-m1-z20 | 直齿轮 模数 1 / 齿数 20 / 孔径 5 mm | 按厂商规格页来料检验 |
| rack-m1 | 齿条 模数 1(铝,带安装孔) | 按厂商规格页来料检验 |
| worm-gear-wga-1-40 | 蜗轮蜗杆 模数 1 / 蜗轮 40 齿(青铜蜗轮) | 按厂商规格页来料检验 |
| planetary-gearbox-nema14-1-10 | 行星减速箱 NEMA14 1:10(输出扭矩约 1 N·m) | 按厂商规格页来料检验 |
| coupling-jm5 | 梅花型弹性联轴器 JM5(夹紧式) | 按厂商规格页来料检验 |
| rod-end-kf08 | 杆端球头(单杆端)KF08 / M8 | 按厂商规格页来料检验 |
| rod-end-kf10 | 杆端球头 KF10 / M10 | 按厂商规格页来料检验 |
| ball-stud-m6 | 球头销 M6(带螺纹杆) | 按厂商规格页来料检验 |
| spring-comp-d1-d8-n7 | 压缩弹簧 线径 1.0 / 中径 8 / 有效圈 7(k≈2.8 N/mm) | 按厂商规格页来料检验 |
| spring-comp-d1.1-d8-n7 | 压缩弹簧 线径 1.1 / 中径 8 / 有效圈 7(k≈4.0 N/mm) | 按厂商规格页来料检验 |
| spring-ext-light | 拉簧(轻力,用于浮动压头预压,k≈0.5 N/mm) | 按厂商规格页来料检验 |
| leaf-steel-301-0p5 | 弹簧钢片 301 / 0.5 × 10 mm(弹性指/压头) | 按厂商规格页来料检验 |
| silicone-bumper-6x6x3 | 自粘硅胶减震脚 6×6×3 mm(邵氏 50A) | 按厂商规格页来料检验 |
| silicone-cushion-30x20x3 | 硅胶减震垫片 30×20×3 mm(邵氏 50A) | 按厂商规格页来料检验 |
| silicone-tube-4x2 | 硅胶管 内径 4 / 外径 6 mm(套杆端防磨) | 按厂商规格页来料检验 |
| pu-foam-poron-4701-30 | PU 泡棉片 Poron 4701-30(厚 2 mm,填缝/垫平) | 按厂商规格页来料检验 |
| tpe-pad-2mm | TPE 垫片 2 mm(贴漆面不留痕) | 按厂商规格页来料检验 |
| pu-roller-6mm | PU 滚轮 Ø6 × 12 mm(压头滚动接触) | 按厂商规格页来料检验 |
| felt-pad | 毛毡垫 1 mm(防滑/防噪垫) | 按厂商规格页来料检验 |
| adhesive-3m-vhb-4905 | 3M VHB 4905 双面胶带(厚 1 mm,黑色) | 按厂商规格页来料检验 |
| adhesive-3m-vhb-5952 | 3M VHB 5952 双面胶带(厚 1.2 mm,黑色,高粘) | 按厂商规格页来料检验 |
| adhesive-loctite-243 | 乐泰 243 螺纹锁固剂(中强度,可拆) | 按厂商规格页来料检验 |
| screw-m3x10 | 十字盘头螺钉 M3×10(不锈钢) | 按厂商规格页来料检验 |
| screw-m2x6 | 十字盘头螺钉 M2×6(不锈钢) | 按厂商规格页来料检验 |
| screw-m4x12 | 内六角圆柱头螺钉 M4×12(铝件用) | 按厂商规格页来料检验 |
| heatset-insert-m3 | M3 热熔螺母(黄铜/不锈钢) | 按厂商规格页来料检验 |
| dowel-pin-4mm | 圆柱销 Ø4 × 20 mm(定位销,GB/T 119.1) | 按厂商规格页来料检验 |
| circlip-4mm | 轴用弹性挡圈 Ø4 mm(外径 4 mm 轴用) | 按厂商规格页来料检验 |
| material-petg-filament | PETG 打印线材 1.75 mm(原型件) | 按厂商规格页来料检验 |
| material-pa12-filament | PA12 尼龙打印线材 1.75 mm(受力件/凸轮) | 按厂商规格页来料检验 |
| material-pa-cf-filament | PA-CF 碳纤增强尼龙 1.75 mm(量产受力件) | 按厂商规格页来料检验 |
| material-alu-plate-6061-3mm | 铝板 6061-T6 厚 3 mm(电机座/限位块) | 按厂商规格页来料检验 |
| material-acrylic-3mm | 亚克力板 3 mm(激光切割连杆/治具) | 按厂商规格页来料检验 |
| material-mdf-3mm | 中密度板 MDF 3 mm(激光切割试模/治具) | 按厂商规格页来料检验 |
| material-steel-304-1mm | 不锈钢板 304 厚 1 mm(压头弹片/护板) | 按厂商规格页来料检验 |
| material-pom-sheet | POM 板 5 mm(低摩擦衬套/滑块) | 按厂商规格页来料检验 |
| cable-bowden-1p5 | Bowden 拉索(内线 Ø1.5 mm / 外皮 Ø2 mm,不锈钢) | 按厂商规格页来料检验 |
| cable-control-misumi | 控制电缆(带护套与端头,Ø2.5 mm) | 按厂商规格页来料检验 |
| cable-end-ferrule | 拉索端头(压接式,Ø2 mm 专用) | 按厂商规格页来料检验 |
| magnet-n35-8x3 | 钕铁硼磁铁 N35 Ø8×3 mm(镀镍) | 按厂商规格页来料检验 |
| consumable-lubricant-grease | 锂基润滑脂(导轨/齿面) | 按厂商规格页来料检验 |
| consumable-print-service | 3D 打印代工(PA12,按克计价) | 按厂商规格页来料检验 |
| consumable-silicone-adhesive | 硅胶专用粘接剂(免粘接自粘硅胶脚备用) | 按厂商规格页来料检验 |
| pulley-htd5m-40t | HTD-5M 同步带轮 40 齿(钢芯/铝) | 按厂商规格页来料检验 |
| belt-htd5m-5mm-steel-core | HTD-5M 同步带 5 mm 宽(钢芯) | 按厂商规格页来料检验 |
| pulley-htd5m-20t | HTD-5M 同步带轮 20 齿(孔 8 mm) | 按厂商规格页来料检验 |
| pulley-htd5m-16t | HTD-5M 同步带轮 16 齿(孔 5 mm)★ 力窗口正解 | 按厂商规格页来料检验 |
| pololu-20d-12v-cb-31to1 | 20D 金属齿轮减速电机 12V 长寿命碳刷 31:1 (N20) | 按厂商规格页来料检验 |
| pololu-20d-12v-cb-100to1 | 20D 金属齿轮减速电机 12V 长寿命碳刷 100:1 (N20) | 按厂商规格页来料检验 |
| pololu-20d-12v-cb-250to1 | 20D 金属齿轮减速电机 12V 长寿命碳刷 250:1 (N20) | 按厂商规格页来料检验 |
| pololu-20d-12v-cb-488to1 | 20D 金属齿轮减速电机 12V 长寿命碳刷 488:1 (N20) | 按厂商规格页来料检验 |
| pololu-37d-12v-30to1-encoder | 37D 金属齿轮减速电机 12V 30:1 带 64 CPR 正交编码器 | 按厂商规格页来料检验 |
| pololu-stepper-nema17-42x38 | NEMA 17 混合式双极步进电机 42×38 mm 2.8 V 1.7 A/相 | 按厂商规格页来料检验 |
| pololu-stepper-nema17-42x48 | NEMA 17 混合式单/双极步进电机 42×48 mm 4 V 1.2 A/相 | 按厂商规格页来料检验 |
| pololu-stepper-nema11-28x45 | NEMA 11 混合式双极步进电机 28×45 mm 4.5 V 0.67 A/相 | 按厂商规格页来料检验 |
| pololu-stepper-nema17-leadscrew-18cm | NEMA 17 步进电机 + 18 cm 丝杠一体式直线执行器 (导程 8 mm) | 按厂商规格页来料检验 |
| pololu-stepper-nema17-pancake-encoder | NEMA 17 扁 pancake 步进电机 带 1000 P/R 正交编码器 42×31.5 mm | 按厂商规格页来料检验 |
| pololu-glideforce-gf01-121003-2-66 | Glideforce GF01 微型直线执行器 12V 30 mm 行程 带反馈电位器 | 按厂商规格页来料检验 |
| feetech-st-3046-c001 | Feetech STS3218 级 360° 磁编码串行总线舵机 (钢齿金属壳, 无刷空心杯) | 按厂商规格页来料检验 |
| feetech-st-3036-c001 | Feetech 迷你 360° 磁编码串行总线舵机 (金属壳, 无刷空心杯) | 按厂商规格页来料检验 |
| feetech-ft-2025-c001 | Feetech MG90S 级 180° 数字舵机 (铜齿+塑料齿, 有刷空心杯) | 按厂商规格页来料检验 |
| feetech-ft-90b0-c001 | Feetech SG90 级 9 g 微型数字舵机 (塑料齿, 有刷铁芯) | 按厂商规格页来料检验 |
| feetech-ft-5425-c001 | Feetech 180° 数字舵机 25 kg·cm (钢齿金属壳, 无刷空心杯) | 按厂商规格页来料检验 |
| feetech-sm-2912-c001 | Feetech 12 V RS-485 串行总线舵机 12 kg·cm (钢齿金属壳, 无刷空心杯) | 按厂商规格页来料检验 |
| leaderdrive-lcs-mini-17-100 | Leaderdrive LCS-Mini 杯形谐波减速器 17 规格 100:1 | 按厂商规格页来料检验 |
| cn-n20-gearmotor-12v-100to1 | 国产 N20 12 V 100:1 金属齿轮减速电机 (淘宝通用款) | 按厂商规格页来料检验 |

**统计**:工艺卡 18 张 · 外购免卡 144 件(来料检验显式登记)· 缺项登记 0 条(全部显式登记)· 红项 0
