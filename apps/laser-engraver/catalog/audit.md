# 零件对账报告(模型属性 ↔ 零件目录)

> **生成物**:`kernel-rs/src/bin/parts_audit.rs` 自动生成(别手改)。
> 数据来源:[`model-map.json`](./model-map.json)(映射)· [`parts.json`](./parts.json)(目录)·
> 空间定义(与仿真跑的是同一份,由 `laser::laser_engraver_definition` 现场构造)。

**结论**:属性条目 54 条 —— 对得上(厂商标称)**15** · 推导/设计 **39** · ⚠ 对不上 **0**

| 属性 | 档位 | 比对 | 目录条目 | 依据 / 备注 |
|---|---|---|---|---|
| `travel` | design | 推导/设计 | `linear-rail-mgn12h` · `leadscrew-t8-4start` | 行程是这台机器的选型决定(用户给定的加工空间大小);对应件是导轨/丝杠的**长度**(见 docs/bom-and-dimensions.md) |
| `lead` | nominal | 对得上 | `leadscrew-t8-4start` | T8 四头:单头螺距 2 mm × 4 头 = 8 mm/rev |
| `steps_per_rev` | nominal | 对得上 | `stepper-nema17-4238` | 1.8° 步距角 ⇒ 200 整步/转 |
| `microsteps` | estimate | 对得上 | `drv-tb6600` | 取 1/16(常见档位);TB6600 支持到 1/256,但高细分在 T8 丝杠上信噪比变差 ⇒ 不取更高 |
| `backlash` | estimate | 推导/设计 | `nut-antibacklash-t8` | **保守取值**:目录里抗间隙螺母的标称消隙目标是 0.02 mm,模型取 5e-5 m(= 0.05 mm,约 2.5 倍)⇒ 覆盖预压漂移与磨损;方向是保守(误差上限更大) |
| `pitch_err_ppm` | estimate | 推导/设计 | `leadscrew-t8-4start` | 目录未给 T8 的导程精度;工程经验 0.01–0.05 mm / 300 mm ⇒ 33–167 ppm,取中值 **100 ppm** |
| `thermal_coeff` | nominal | 推导/设计 | `alu-profile-4040` · `leadscrew-t8-4start` | **两个不同的值,各有出处**:丝杠(钢)= 1.15e-5 1/K(手册值,轴的 `thermal_coeff`);机架(铝 6063)= 2.3e-5 1/K(目录 `alu-profile-4040.thermal_expansion_coeff_per_K`,机架成员上的同名属性)。同步带方案用铝件 ⇒ 2.3e-5 |
| `axial_compliance` | derived | 推导/设计 | `leadscrew-t8-4start` | 由丝杠挠曲算出:δ/F = L³/(48·E·I),T8 的 I = π·d⁴/64 = 2.01e-10 m⁴,E = 200 GPa;200 mm 跨距 ⇒ 4.1e-6 m/N(500 mm 无支撑 ⇒ 6.5e-5 m/N ⇒ **必须加支撑轴承**) |
| `cut_force` | estimate | 推导/设计 | `mat-birch-plywood` | 切削时的轴向反力,取 2 N(轻切削/气浮工况);浓切铝可达数十 N ⇒ 该值同时决定失步判据 |
| `holding_torque` | nominal | 对得上 | `stepper-nema17-4238` | NEMA 17 42-38 的标称保持力矩 0.363 N·m(3.7 kg·cm) |
| `max_speed` | derived | 推导/设计 | `leadscrew-t8-4start` · `stepper-nema17-4238` | 由电机转速与导程推出:T8 8 mm/rev,4000 rpm ⇒ 0.53 m/s,取**一半**(0.3 m/s)留加速度与共振余量 |
| `max_accel` | estimate | 推导/设计 | `leadscrew-t8-4start` | 2.0 m/s²(丝杠 + 负载的保守值);它只影响梯形速度剖面,**不进误差预算** |
| `motion` | design | 推导/设计 | `leadscrew-t8-4start` · `belt-gt2-6mm` · `pulley-gt2-16t` | `lead_screw` / `belt` / `rotary_screw` 是**传动方案**的标签,对应件见 variants/screw.json 与 belt.json |
| `tilt_coupling` | estimate | 推导/设计 | `alu-profile-4040` | 等效高度 0.15 m = 激光头/相机在工件上方的高度 ⇒ 倾斜 θ 造成的落点侧移 = θ·h |
| `laser_power` | nominal | 对得上 | `laser-fiber-1064nm-20w` | 1064 nm 光纤激光器的额定功率 20 W |
| `duty` | design | 推导/设计 | `laser-fiber-1064nm-20w` | 占空比(走刀/空走)⇒ 0…1;与 `laser_power` 一起构成光功率 |
| `wavelength` | nominal | 对得上 | `laser-fiber-1064nm-20w` | 1064 nm(不可见 ⇒ 必须机械快门 + 同轴红光) |
| `beam_dia` | nominal | 对得上 | `laser-fiber-1064nm-20w` · `lens-focusing-f1064-f4` | 标称焦点光斑 0.05 mm(M²=1.3 + F#4 焦镜)⇒ **线宽分辨率的天花板** |
| `focal_len` | nominal | 对得上 | `lens-focusing-f1064-f4` | F#4 焦镜 f = 106.4 mm(焦距与口径一起决定光斑与景深) |
| `cam_sigma` | derived | 推导/设计 | `cam-ov9281-global-shutter` · `camera-lens-12mm` | 由相机分辨率推出:OV9281 1280 px 宽、0.25" 传感器(6.35 mm);12 mm 镜头在 `cam_fov`=50 mm 视场下 ⇒ **39 µm/px**;亚像素质心精度取 1/4 px ⇒ **1.0e-5 m**(这是闭环的**噪声底**) |
| `cam_fov` | derived | 推导/设计 | `camera-lens-12mm` | 相机视场 50 mm(由 12 mm 镜头的工作距离定)⇒ 足以看到靶标与头的一部分 |
| `feed_rate` | design | 推导/设计 | `fw-grblhal` | 250 mm/s:GRBL v1.1 的 max_feed 是 3000 mm/min(50 mm/s)⇒ **本档需要 grblHAL/FluidNC**(目录里已列)。它决定能量密度 ⇒ 决定切缝 |
| `derate_start` | estimate | 推导/设计 | `laser-fiber-1064nm-20w` · `chiller-water-2l` | 335 K(62 °C)开始降额;目录未给该模块的降额温度 ⇒ 按水冷头的常见壳温限取 |
| `derate_span` | estimate | 推导/设计 | `laser-fiber-1064nm-20w` | 30 K 降到 0 功率(线性降额) |
| `thermal_res` | estimate | 推导/设计 | `chiller-water-2l` · `laser-fiber-1064nm-20w` | 头的等效热阻 1.5 K/W ⇒ 20 W 时稳态温升 ≈ 30 K(闭式冷水机 + 散热器);**代理模型** |
| `thermal_tau` | estimate | 推导/设计 | `chiller-water-2l` | 热时间常数 30 s(小型水冷头量级);压缩它可把仿真时间轴缩短(用例里用 0.1 s) |
| `ambient_temp` | design | 推导/设计 | — | 环境温度 293.15 K(20 °C)—— 基准常数 |
| `tilt_coef` | estimate | 推导/设计 | `alu-profile-4040` | 机架热倾斜 3e-5 rad/K ⇒ 30 K 温升 ⇒ 0.9 mrad ⇒ 头在 150 mm 高处 ⇒ 落点侧移 0.135 mm(**超过 0.1 mm 预算** ⇒ 必须有投影头) |
| `span` | derived | 推导/设计 | — | 机架跨度 = max(travel_x, travel_y)(热膨胀漂移的参考长度) |
| `proj_installed` | design | 推导/设计 | `proj-dlp-lightcrafter-4500` · `proj-uv-led-405nm` | 装不装校正投影头(0/1)—— **A/B 对照实验的开关** |
| `pattern_pitch` | design | 推导/设计 | `proj-uv-led-405nm` | 投影图案的栅距 10 mm(在 100×100 mm 的图案板上约 10×10 格) |
| `feature_res` | estimate | 推导/设计 | `proj-uv-led-405nm` | 图案特征的可分辨尺度 0.2 mm(受图案板制造与镜头 MTF 限制) |
| `pose_err` | estimate | 推导/设计 | `proj-uv-led-405nm` | 投影头**横向**安装误差 0.05 mm(目录未给;它不进模型的有效偏置,见 MODEL.md 的取舍 T7) |
| `proj_sigma` | estimate | 推导/设计 | `proj-uv-led-405nm` | 投影头测**角度**的精度 3e-5 rad(≈0.0017°)—— 标定良好的 DLT/ArUco 姿态解算在 200 mm 图案上的量级;它是闭环噪声底的一部分 |
| `proj_tilt_bias` | estimate | 推导/设计 | `proj-uv-led-405nm` | 投影头自身的角度装配偏置 2e-5 rad(≈0.0011°)⇒ 落点残差 3 µm |
| `proj_tilt_drift` | estimate | 推导/设计 | `alu-profile-4040` · `proj-uv-led-405nm` | 投影头随机架热膨胀的角度漂移 3e-6 rad/K ⇒ 30 K ⇒ 9e-5 rad ⇒ 落点残差 13 µm(**二阶误差**) |
| `fiducial_size` | nominal | 对得上 | `target-aruco-100x100` | ArUco 4x4_50 标定板的单标记边长 50 mm |
| `target_x` | design | 推导/设计 | `target-aruco-100x100` | 固定靶标在机床坐标系里的位置(床面基准) |
| `target_y` | design | 推导/设计 | `target-aruco-100x100` | 同上 |
| `target_z` | design | 推导/设计 | `target-aruco-100x100` | 同上(床面高度基准) |
| `material` | nominal | 对得上 | `mat-birch-plywood` | 默认工件材料:桦木胶合板(目录条目 `mat-birch-plywood`) |
| `absorbance` | estimate | 推导/设计 | `mat-birch-plywood` | 材料对 1064 nm 的吸收率 0.35(目录未给;木材对近红外的吸收主要靠水分,常见量级 0.2–0.5) |
| `thickness` | nominal | 对得上 | `mat-birch-plywood` | 工件厚度 3 mm(目录可选 3/5/9/12 mm) |
| `engrave_energy` | nominal | 对得上 | `mat-birch-plywood` | 雕刻(表面碳化)能量阈值,单位换算 J/mm² → J/m²(×1e6);取目录区间的**中值** 0.3 J/mm² = 3e5 J/m² |
| `cut_energy` | nominal | 对得上 | `mat-birch-plywood` | 切透能量阈值,同上换算;取目录区间中值 1.9 J/mm² = 1.9e6 J/m² |
| `kerf_factor` | estimate | 推导/设计 | `mat-birch-plywood` | 切缝相对光斑的放大系数 1.6(kerf = 光斑 × 1.6 × sqrt(E/E_cut));目录未给,是工艺经验值 |
| `profile` | nominal | 对得上 | `alu-profile-4040` | 机架型材 4040(截面 40×40 mm) |
| `frame_material` | nominal | 对得上 | `alu-profile-4040` | 6063-T5 铝合金 |
| `cal_interval` | design | 推导/设计 | — | 每走 50 mm 标定一次(导程误差的兜底)—— 固件参数,见 docs/firmware-tables.md |
| `cal_temp_delta` | design | 推导/设计 | — | 温升 2 K 标定一次(热漂移的兜底)—— 固件参数,见 docs/firmware-tables.md |
| `part_role` | design | 推导/设计 | — | 零件角色标签(框架内部):head / frame / projector / target / workpiece / axis —— **作用域谓词靠它选目标** |
| `axis_role` | design | 推导/设计 | — | 成员对角色标签(框架内部) |
| `work_role` | design | 推导/设计 | — | 成员对角色标签(框架内部) |
| `proj_pair_role` | design | 推导/设计 | — | 成员对角色标签(框架内部) |

---

> **档位**:`nominal` 厂商标称 · `derived` 由标称值推导(备注里有算式)· `estimate` 工程估算(备注里有理由与保守方向)· `design` 选型决定。
