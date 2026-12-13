# 激光雕刻机 —— 建模覆盖面清单

> **这份文档是"覆盖面清单"**,给**自己建模这台机器的人**照着对账用:
> 哪些内容**已经进了模型**、哪些**根本没进**、每一条**指回哪个文件哪个字段**。
> ★ **与 [`../MODEL.md`](../MODEL.md) 的分工**:
> `MODEL.md` 是**契约**(行为库与空间定义一起改 ⇒ 改它要同时改 `le-v1`);
> 本文件是**覆盖面盘点**(只描述现状 ⇒ 不随契约改动而漂移,可以放心拿来核)。
> 上位文档:[`../README.md`](../README.md)(怎么用)· [`./machine-design.md`](./machine-design.md)(机械/电气/光学/预算)·
> [`./bom-and-dimensions.md`](./bom-and-dimensions.md)· [`./firmware-tables.md`](./firmware-tables.md)。
> 真源:[`../../../docs/SPACE.md`](../../../docs/SPACE.md)(第一性)·
> [`../../../conformance/fixtures.md`](../../../conformance/fixtures.md) §9(行为库 `le-v1` 的规格)。
>
> **状态**:2026-11-20 · 盘点对象 = `space/le-engraver.json` + `catalog/visual-map.json` + `variants/*.json`。
> **纪律**:每一条要么指回真实文件/字段,要么明确写"**没有**";不写"以后会做"。

---

## §1 一句话定位

> **这台机器在框架里是一个"应用"** —— 空间定义 + 行为库 `le-v1` + 判据 + 变体,
> **不是框架的一部分**。

| # | 说法 | 可核的证据 |
|---|---|---|
| 1 | 框架内核对"激光"**零知识** | `grep -c laser kernel-rs/src/runtime.rs kernel-rs/src/state.rs kernel-rs/src/loader.rs` ⇒ **0 / 0 / 0** |
| 2 | 框架只认"成员 / 成员对 / 函数 / 判据"这套词汇 | 机器的激光、热、标定**全是外部函数**([`../../../docs/SPACE.md`](../../../docs/SPACE.md) §3:行为外置) |
| 3 | 行为库是**外部扩展**,注册在夹具里 | 实现 [`../../../kernel-rs/src/le_v1.rs`](../../../kernel-rs/src/le_v1.rs);规格 [`../../../conformance/fixtures.md`](../../../conformance/fixtures.md) §9 |
| 4 | 机器的"知识"全在**属性**里(只读) | 157 条成员级属性 + 14 条对级属性,来源写在 `source` 字段 |

---

## §2 成员表(10 个)

> 逐个取自 [`../space/le-engraver.json`](../space/le-engraver.json) 的 `members` 段。
> `groups` = 框架的分组(`machine` / `axis` / `sensor`);`part_role` 是**属性**(不是顶层字段)⇒ 作用域谓词读它。
> **属性 = 只读**(装配与选型);**变量 = 会变的**(写者唯一,见 §3/§4 的写集)。

| id | groups | `part_role`(属性) | 它在物理里扮演什么 | 关键属性 | 关键变量 |
|---|---|---|---|---|---|
| `frame` | machine | `frame` | 铝型材机架 + 床身:承载一切,并提供机架倾斜的来源 | `profile` `frame_material` `thermal_coeff` `geom_size_*` | **无变量** |
| `head` | machine | `head` | 激光头(模块 + 准直 + 聚焦镜 + 气嘴 + 相机):**光、热、倾斜真值**都在它身上 | `laser_power` `duty` `wavelength` `beam_dia` `focal_len` `cam_sigma` `cam_fov` `feed_rate` `derate_start` `derate_span` `ambient_temp` `thermal_res` `thermal_tau` `tilt_coef` `span` | `head_temp`(K) `tilt_x` `tilt_y` `tilt_meas_x` `tilt_meas_y` `beam_power`(W) |
| `projector` | machine | `projector` | 校正投影头(装在**固定机架**上):测头的姿态 | `proj_installed` `pattern_pitch` `feature_res` `pose_err` `proj_sigma` `frame_drift_ppm` `proj_tilt_bias` `proj_tilt_drift` | **无变量** |
| `cal_target` | machine | `target` | 固定靶标(床面上的 ArUco/棋盘格) | `fiducial_size` `target_x` `target_y` `target_z` | **无变量** |
| `workpiece` | machine | `workpiece` | 工件(板材):材料响应的另一头 | `material` `absorbance` `thickness` `engrave_energy` `cut_energy` `kerf_factor` | **无变量** |
| `axis_x` | axis | `axis` | X 轴(电机 + 丝杠/同步带 + 导轨 + 滑块) | 见 §2.1(18 条轴属性,四条轴**同名同义**) | `pos_target` `cmd_vel` `prog_index`(+ 20 条对级量,见 §3) |
| `axis_y` | axis | `axis` | Y 轴 | 同上 | 同上 |
| `axis_z` | axis | `axis` | Z 轴 | 同上 | 同上 |
| `axis_a` | axis | `axis` | A 轴(旋转工作台):`motion="rotary_screw"`,`travel` = 2π·R(弧长口径) | 同上 | 同上 |
| `camera` | machine, **sensor** | `camera` | 相机**本体 + 镜头**:观测侧(分辨率/像素尺寸/焦距/工作距离) | `resolution_x_px` `resolution_y_px` `pixel_size_um` `lens_focal_len` `work_distance` | **无变量** |

### §2.1 四条轴**共用**的属性(覆盖时逐条改,不能只改一条轴)

| 名字 | 量纲 | 含义 | 丝杠档 | 同步带档 |
|---|---|---|---|---|
| `travel` | m | 行程 | 0.2 / 0.5 | 0.5 |
| `lead` | m/rev | 每转位移 | 0.008 | 0.032 |
| `steps_per_rev` / `microsteps` | null | 电机整步 / 细分 | 200 / 16 | 200 / 16 |
| `backlash` | m | 失动量 | 5e-5 | 1.5e-4 |
| `pitch_err_ppm` | null | 导程误差(ppm) | 100 | 400 |
| `thermal_coeff` | null | 轴向线膨胀(1/K) | 1.15e-5 | 2.3e-5 |
| `axial_compliance` | m/N | 轴向柔度 | 4e-6 | 2e-6 |
| `cut_force` | N | 切削时的轴向反力 | 2.0 | 2.0 |
| `holding_torque` | null | 保持力矩(单位 N·m,量纲写 null) | 0.363 | 0.363 |
| `max_speed` / `max_accel` | m/s, m/s² | 速度 / 加速度上限 | 0.3 / 2.0 | 0.5 / 4.0 |
| `motion` | null | `lead_screw` / `belt` / `rotary_screw` | lead_screw | belt |
| `tilt_coupling` | null | 机架倾斜 ⇒ 落点侧向偏移的等效高度(m) | 0.15 | 0.15 |

> ★ **两条易踩的坑**(照着对账时先看这两条):
> ① **`camera` 成员与 `cam_sigma` 不是一回事**:`camera` 是**观测侧**的相机参数;
> `cam_sigma`(挂在 `head` 上)是**物理量**——它是相机测位的**噪声 σ**,被 `le.axis_closed_loop` 读。
> ② **`cal_target` / `projector` / `workpiece` / `frame` 都没有变量** ⇒ 它们在物理里是**静态**的;
> 它们的"状态"要么在别的成员上(头温、倾斜),要么在**对**上。

---

## §3 成员对(6 个)

> **对级量挂在对上,不是挂在成员上** —— 因为框架的 **member 作用域函数读不到 pair 级的量**
> (ADR-0044 决策一);跨成员的影响(轴↔头、头↔工件、头↔投影头)只能落在**对级量**上。
> 每对 20 / 20 / 20 / 20 / 5 / 1 条(对级变量 + 对级属性)。

| 对 id | 成员对 | 挂的量 | 为什么必须挂在对上 |
|---|---|---|---|
| `head_x` | (`axis_x`, `head`) | `pos_act` `pos_prev` `backlash_err` `pitch_err` `thermal_err` `defl_err` `lost_err` `tilt_err` `err_total` `err_abs` `cam_obs` `cal_corr` `cal_new` `cal_resid` `cal_dist` `dir_state` `cal_temp` + 属性 `axis_role` `cal_interval` `cal_temp_delta` | 落点误差是**轴与头共同**的状态(轴转多少、头偏多少)⇒ 任何一边单独都不足以定义误差 |
| `head_y` | (`axis_y`, `head`) | 同上(逐条同名同义) | 同上 |
| `head_z` | (`axis_z`, `head`) | 同上 | 同上 |
| `head_a` | (`axis_a`, `head`) | 同上(测的是**弧长上的切向误差**) | 同上;A 轴只是 `motion` 不同的另一个轴成员 |
| `head_work` | (`head`, `workpiece`) | `energy_density` `engrave_res` `kerf` `mark_depth` + 属性 `work_role` | 材料响应是**头 × 工件**共同决定的(能量密度要两头都有) |
| `head_proj` | (`head`, `projector`) | 属性 `proj_pair_role` | 投影头装在**固定机架**上,它测的是**头**的姿态 ⇒ 跨成员 ⇒ 必须是 pair |

> ★ **诚实记账**:`head_proj` 这条对目前**只有一条对级属性**(`proj_pair_role`),
> **没有对级变量** —— 投影头的测量结果**写回 `head` 的成员变量** `tilt_meas_x` / `tilt_meas_y`
> ⇒ 用到的是"**pair 作用域写 member 级量**"(两片写回,ADR-0046)。
> ★ **对账时注意**:目录里的 `camera` 成员**没有**对应的成员对
> (`head_camera` **不存在**)⇒ 相机与头之间在模型里**没有对级状态**。

---

## §4 函数表(行为库 `le-v1`,6 个)

> 逐条取自 `space/le-engraver.json` 的 `functions` 段;语义规格在
> [`../../../conformance/fixtures.md`](../../../conformance/fixtures.md) §9,逐步语义在 [`../MODEL.md`](../MODEL.md) §3。
> **全部 `time_scope = "always"`、`failure_policy = "abort"`。**

| 函数 id | `impl.id` | 作用域 | 读集 | 写集 | 它在算什么 |
|---|---|---|---|---|---|
| `gcode_motion` | `le.gcode_motion@1.0` | member · `in_group("axis")` | `pos_target` `cmd_vel` `prog_index` + 属性 `max_speed` `max_accel` `lead` `steps_per_rev` `microsteps` `travel` | `pos_target` `cmd_vel` `prog_index` | **运动学**:梯形速度剖面走 `params.program` 里的路点串(路点给的是**行程比例** 0…1) |
| `laser_heat` | `le.laser_heat@1.0` | member · `part_role == "head"` | `head_temp` + 属性 `laser_power` `duty` `thermal_res` `thermal_tau` `ambient_temp` `derate_start` `derate_span` | `head_temp` `beam_power` | **热**:一阶滞后升温 + **热降额**(超 `derate_start` 后功率线性回落) |
| `gantry_tilt` | `le.gantry_tilt@1.0` | member · `part_role == "head"` | `head_temp` + 属性 `ambient_temp` `tilt_coef` | `tilt_x` `tilt_y` | **倾斜(真值)**:机架受热 ⇒ 头相对床面倾斜 |
| `projector_pose` | `le.projector_pose@1.0` | **pair** · `proj_pair_role == "head_projector"` | 对级 `proj_pair_role` + 头那半 `tilt_x` `tilt_y` `head_temp` `span` + 投影头那半 `proj_installed` `proj_sigma` `proj_tilt_bias` `proj_tilt_drift` `ambient_temp` | **member 级** `tilt_meas_x` `tilt_meas_y`(写在**头**那半) | **投影头测姿态**:测量 = 真值 + 噪声 + 偏置;**没装投影头 ⇒ 测得 0**(机器不知道自己歪了) |
| `laser_cut` | `le.laser_cut@1.0` | **pair** · `work_role == "work"` | 对级 `work_role` + `beam_power` `beam_dia` `feed_rate` `absorbance` `thickness` `engrave_energy` `cut_energy` `kerf_factor` | **pair 级** `energy_density` `engrave_res` `kerf` `mark_depth` | **材料响应**:能量密度 → 刻深 / 切缝 / 雕刻分辨率 |
| `axis_closed_loop` | `le.axis_closed_loop@1.0` | **pair** · `axis_role == "axis"` | 对级 10 条(`pos_act` `backlash_err` `lost_err` `cal_corr` `cal_dist` `dir_state` `cal_interval` `cal_temp_delta` `cal_temp` …)+ 轴那半 `pos_target` `cmd_vel` 与 13 条轴属性 + 头那半 `head_temp` `tilt_x` `tilt_meas_x` `cam_sigma` | 对级 18 条(含误差分解 6 条与标定 5 条) | **闭环**:运动 → 观测 → 误差分解 → 标定 → 校正(**一步延迟**) |

### §4.1 每个物理机制被放在哪个函数里

| 机制 | 落在哪个函数 | 备注 |
|---|---|---|
| 运动学(梯形剖面 + 路点) | `gcode_motion` | 纯 member 作用域:轴不知道头 |
| 闭环(测量→校正→运动) | `axis_closed_loop` | ★ **合并的原因**:框架的依赖图**必须无环**(成环 = 装载期错误 `DEPENDENCY_CYCLE`);物理反馈圈在同一空间里必然成环 ⇒ 只能合并函数,并在函数内部显式做**一步延迟**(`cal_corr` 用上一轮的值) |
| 热(一阶滞后 + 热降额) | `laser_heat` | 只有一个热节点(见 §7 T3) |
| 机架倾斜 | `gantry_tilt` | 产生**真值** |
| 投影头测量 | `projector_pose` | 产生**测量值**(带噪 + 偏置) |
| 材料响应 | `laser_cut` | 能量 → 深度/线宽/分辨率 |
| 标定(触发 + 残差) | `axis_closed_loop` 内 | 触发条件:`cal_dist`(走了多远)+ `cal_temp`(升温多少) |

---

## §5 判据表(6 条,全部 `impl.id = le.abs_criterion@1.0`)

> 逐条取自 `space/le-engraver.json` 的 `criteria` 段。**阈值是默认值**,可用装载期参数覆盖。

| id | 读哪个量(对级) | 窗口 | 聚合 | 阈值 | 它回答什么问题 |
|---|---|---|---|---|---|
| `accuracy_ok` | `err_total` | `final` | `last` | 1e-4 m(0.1 mm) | **精度**:结束时落点误差 ≤ 0.1 mm? |
| `drift_bounded` | `err_abs` | `full` | `max` | 1e-4 m | **漂移**:**全程**最大误差 ≤ 0.1 mm?(累积误差被压住了吗) |
| `cal_resid_ok` | `cal_resid` | `full` | `max` | 5e-5 m(0.05 mm) | **标定残差**:标定之后还剩多少?(噪声底) |
| `resolution_ok` | `engrave_res`(`head_work`) | `final` | `last` | 1e-4 m | **分辨率**:雕刻分辨率 ≤ 0.1 mm? |
| `kerf_ok` | `kerf`(`head_work`) | `final` | `last` | 3e-4 m(0.3 mm) | **切缝**:切缝 ≤ 0.3 mm? |
| `err_decomp` | `backlash_err` `pitch_err` `thermal_err` `defl_err` `tilt_err` `lost_err` | `full` | `max` | 1.0 m | **误差分解(诊断用)**:把总误差拆成分项;阈值给得很大 ⇒ **不做合格判断**,只出数据 |

> ★ **窗口与聚合口径为什么是这个**:"**最终态**"和"**全过程**"是**两种不同的问题**。
> `accuracy_ok` 用 `final`/`last` ⇒ 只问**最后那一刻**落点准不准;
> `drift_bounded` 用 `full`/`max` ⇒ 问**全程有没有漂过头** —— 一台机器可能最后误差很小、中途却走过 0.3 mm,
> 这台机器对用户是**不合格**的,但 `accuracy_ok` 会判"成立"。
> ⇒ **"最终态"合格 ≠ "全过程"合格**;两个口径必须都在。
> ★ **判据必须作用在"拥有那个量的对"上**:读集是对级量 ⇒ 轴对用 `head_x`…`head_a`,材料对用 `head_work`;
> **判到不拥有的对 ⇒ 窗口为空 ⇒ 结论"判不了"**(不是"不成立")。
> ★ `err_total` 是**带符号**的,`err_abs` 才是非负量 ⇒ "全程最大误差"必须读 `err_abs`
> (否则 `max` 取到的可能接近 0 的负值)。

---

## §6 变体(14 个文件)

> **分工(关键)**:**成员级**覆盖走 `variants/*.json`(装载期属性覆盖,写的是 `<量名>@<归属模式>:<对象>`);
> **装配件级**几何覆盖走 [`../catalog/visual-map.json`](../catalog/visual-map.json) 的 `variants` 段(视觉层的件级尺寸)。
> 两者**不是一回事**:前者改**物理**(属性参与判定),后者只改**画出来的样子**。

| 文件 | 改了什么 | 想验证什么 |
|---|---|---|
| `small-200.json` | 基准档:`travel` X/Y = 0.2、Z = 0.1;`laser_power` 20 W;`duty` 1.0 | 精细档:200×200×100 mm 加工空间 |
| `large-500.json` | `travel` 四轴 = 0.5;外加 **成员级几何**(`geom_size_*@member:axis_x/axis_y/axis_z/frame/workpiece`) | 大件档:500×500×500 mm ⇒ 导程误差与热漂移按比例放大 ⇒ 闭环是必需品 |
| `screw.json` | `lead` 0.008 / `backlash` 5e-5 / `pitch_err_ppm` 100 / `thermal_coeff` 1.15e-5 / `max_speed` 0.3 / `max_accel` 2.0 / `motion="lead_screw"`(四条轴逐条) | 丝杠传动档 |
| `belt.json` | `lead` 0.032 / `backlash` 1.5e-4 / `pitch_err_ppm` 400 / `thermal_coeff` 2.3e-5 / `max_speed` 0.5 / `max_accel` 4.0 / `motion="belt"` | 同步带传动档(导程误差大、铝件热膨胀大) |
| `open-loop.json` | `cal_interval` = 1e6 m;`cal_temp_delta` = 0(四条轴对) | **开环对照**:永不标定 ⇒ 累积误差显形(`drift_bounded` 应"不成立") |
| `cal-tight.json` | `cal_interval` = 0.01 m(四条轴对) | 标定更勤 ⇒ 误差上界更小(代价:停机拍照更频繁) |
| `no-projector.json` | `proj_installed@member:projector` = 0 | 拆掉投影头 ⇒ 倾斜偏置扣不掉 ⇒ 误差涨到 0.12–0.15 mm |
| `optics-fiber.json` | 1064 nm / 20 W / 光斑 5e-5 m / f = 0.1064 m / 走刀 0.25 m/s | 光学档 B(默认):线宽能进 0.1 mm |
| `optics-355.json` | 355 nm / 5 W / 光斑 1.5e-4 m / f = 0.08 m / 走刀 0.15 m/s | 光学档 A:线宽**进不了** 0.1 mm(`resolution_ok` 应"不成立") |
| `power-2/5/10/15.json` | `laser_power` + `duty`(head) | 功率扫描:功率 → 能量密度 → 刻深/切缝/分辨率 |
| `power-scan.json` | **批量变体表**:2/5/10/15 W 四份 | 一次扫描出**批量台账**(不是四个文件手动跑) |

> ★ **`variants/` 里的 `.json` 有两种形状**:单个覆盖字典(`small-200.json` 等)与
> **批量变体数组**(`power-scan.json` 的 `[{"id":…, "params":{…}}, …]`)⇒ 别把它们当同一种东西读。

---

## §7 ★ 没建模的(诚实表)

> 分两类:**A = 模型里根本没有这个量**;**B = 有这个量但是粗的/代理的**。
> 每条给出:是什么 · 为什么(真缺 or 有意归外部)· 能不能用覆盖绕过去。

### §7.A 真缺(模型里**没有**这个量)

| # | 没有的东西 | 为什么 | 能不能绕过 |
|---|---|---|---|
| **A1** | **材料去除的物理**:烧蚀、熔化、汽化、渣、飞溅、羽化 | 模型里是**能量 → 深度/线宽**的**关系式**(`le.laser_cut`),不是多物理场;真做要流体+热传导+相变 | **不能**。只能用 `engrave_energy` / `cut_energy` / `kerf_factor` 三个属性**标定**结果 |
| **A2** | **排烟、除尘、气流扰动** | 会改变焦点与工件表面状态 ⇒ 需要流体场 | **不能**。属工艺/场地问题 |
| **A3** | **人机界面 / 安全联锁 / 急停** | 框架里没有"操作者"这个概念;联锁是**功能安全**,不是物理 | **不能** |
| **A4** | **装配工艺、刀具/耗材寿命** | 寿命是磨损累积,模型里没有任何磨损机制 | **不能** |
| **A5** | **工件的几何**:纹理、纤维方向、翘曲、装夹夹具 | 工件是**平的一块**(`geom_size_*` + `thickness`) | **不能** |
| **A6** | **细节几何**:螺栓、导轨 T 槽、线缆、散热鳍片、面板丝印 | 每个装配件**就是一个盒**(视觉映射表里 18 个件,每件一条 `size`) | **不能**(视觉层也画不出来) |
| **A7** | **投影头的横向漂移**:`pose_err` `frame_drift_ppm` | 只作**目录项**,没进模型;模型里投影头的误差只有**角度**偏置 | **不能** |

### §7.B 有但是粗的(代理模型)

| # | 量 | 粗在哪 | 是有意归外部还是妥协 |
|---|---|---|---|
| **B1** | **圆柱件按盒画** | 旋转台 `rotary_table` 的真实形状是圆柱,视觉上是**盒** | **妥协**(几何近似)。成员 `axis_a` 的 `geom_shape` 是 `cylinder`,但**画出来是盒** ⇒ 看图不等于看到真形状 |
| **B2** | **相机**:快门/曝光时间、卷帘快门、镜头畸变、景深 | 模型里只有 `cam_sigma` / `cam_fov`;渲染端是**理想针孔 + z 缓冲** | **有意归外部**:真实相机的成像误差用 `cam_sigma` **一把抓**(见 `../MODEL.md` §7 T5) |
| **B3** | **切削力对轴的反馈** | `cut_force` 是**属性**(给定的反力 2 N),**不是**耦合回轴的状态 | **妥协**:轴的挠曲 `defl_err` 由 `cut_force × axial_compliance` **一次算出**,不是轴被力推着动的 |
| **B4** | **导轨/丝杠的挠曲、预紧、同步带弹性伸长** | `axial_compliance` `pitch_err_ppm` 是**给定的系数**,不是结构求解出来的 | **妥协**:要真解需要有限元 —— 那是框架外的 CAD/CAE |
| **B5** | **光学**:光斑是**圆**、能量按**高斯分布**的近似;F#4 焦镜与准直镜的像差 | `beam_dia` `focal_len` `wavelength` 三个标量 | **妥协**:真实的光斑形状与像差靠目录值标定 |
| **B6** | **热**:机架与投影头的温升折进**头的单一热节点** | 全机只有 `head_temp` 一个热节点;机架/投影头用**等效热阻/时间常数**代理 | **有意**(撞层约束,见 `../MODEL.md` §7 T3):同层两个行为读写集不能相交 ⇒ 机器级量只能由一个成员承载 |
| **B7** | **噪声** | 确定性伪噪声(由作用对象标识 + 时刻的哈希导出) | **有意**:框架要求**同参数 ⇒ 同信封**(可复核) ⇒ 不能用真随机 |
| **B8** | **A 轴口径** | A 轴用**参考半径处的弧长**(m)计量,`travel` = 2π·R | **有意**:四条轴一套量名一套代码;代价是阈值要按参考半径折算 |

> ★ **对照三个真实用例的反证**(`../MODEL.md` §6):
> `le-laser-without-projector-fails`(0.12–0.15 mm)· `le-laser-open-loop-drifts`(0.19–0.22 mm)·
> `le-laser-resolution-355-cannot` ⇒ 上表里的代理项**不会**让这些判据永远"成立"——
> 它们的影响**方向明确、能被用例钉住**。但这**不等于**说代理是准的。

---

## §8 怎么自己核对(可复跑)

> 全部在**仓库根**执行;以下每条**我实测过**,输出即括号里的样子。

```bash
# ① 规模:成员 / 函数 / 判据 / 对级属性
python3 -c "import json;d=json.load(open('apps/laser-engraver/space/le-engraver.json'));print(len(d['members']),len(d['functions']),len(d['criteria']),len(d['attributes']))"
# → 10 6 6 14

# ② 属性与变量的总量(成员级)
python3 -c "import json;d=json.load(open('apps/laser-engraver/space/le-engraver.json'));print(sum(len(m.get('attrs',{})) for m in d['members']),sum(len(m.get('vars',{})) for m in d['members']))"
# → 157 90

# ③ 行为库实现集合(6 个函数 + 1 个判据实现)
python3 -c "import json;d=json.load(open('apps/laser-engraver/space/le-engraver.json'));print(sorted({f['impl']['id'] for f in d['functions']}|{c['impl']['id'] for c in d['criteria']}))"
# → ['le.abs_criterion', 'le.axis_closed_loop', 'le.gantry_tilt', 'le.gcode_motion', 'le.laser_cut', 'le.laser_heat', 'le.projector_pose']

# ④ 对级量的分布(哪几个对、每个对挂了几条)
python3 -c "import json;d=json.load(open('apps/laser-engraver/space/le-engraver.json'));p={};[p.setdefault(v['owner']['id'],[]).append(k) for m in d['members'] for k,v in m.get('vars',{}).items() if 'owner' in v]+[p.setdefault(a['owner']['id'],[]).append(a['name']) for a in d['attributes']];print({k:len(v) for k,v in p.items()})"
# → {'head_x': 20, 'head_y': 20, 'head_z': 20, 'head_a': 20, 'head_work': 5, 'head_proj': 1}

# ⑤ 变体数 / 视觉件数 / 框架对"激光"的知识
ls apps/laser-engraver/variants/*.json | wc -l            # → 14
python3 -c "import json;print(len(json.load(open('apps/laser-engraver/catalog/visual-map.json'))['parts']))"   # → 18
grep -c laser kernel-rs/src/runtime.rs kernel-rs/src/state.rs kernel-rs/src/loader.rs   # → 0 0 0
```

---

## §9 与框架的关系(一句)

| 层 | 内容 |
|---|---|
| **框架给的** | 成员 / 成员对 / 函数 / 判据 / 属性与变量 / 时间步 / 状态记录 / 判定记录四槽 / 装载期属性覆盖 / 批量台账 —— **框架不知道"激光"是什么** |
| **这台机器自己的** | 行为库 `le-v1`(`le.gcode_motion` `le.laser_heat` `le.gantry_tilt` `le.projector_pose` `le.axis_closed_loop` `le.laser_cut` + `le.abs_criterion`)· 157 条属性 · 14 条对级属性 · 6 条判据阈值 · 14 个变体 |
| **框架外的** | CAD 几何([`../media/`](../media/) 下的 dxf/obj/stl)· BOM 与目录值([`../catalog/parts.json`](../catalog/parts.json))· 材料数据库 · 工艺表(G 代码 / 刀路 / 走刀参数) |

> ★ **一句话**:**框架只提供"让这些量能被管理、能被判定"的容器**;
> 这台机器的物理**全部**在 `le-v1` 里,它的知识**全部**在属性里,它的装配**全部**在目录里。

---

## 附:对账时最常踩的五个坑

| # | 坑 | 事实 |
|---|---|---|
| 1 | 以为 `camera` 是 `head` 的一部分 | **`camera` 是独立成员**(`groups` 含 `sensor`);`head` 的属性里也有相机量(`cam_sigma` `cam_fov`)—— **两处都要看** |
| 2 | 以为有 `head_camera` 这个对 | **没有**。6 个对是 `head_x` `head_y` `head_z` `head_a` `head_work` `head_proj` |
| 3 | 以为 `MODEL.md` §1.1 的成员表是全的 | 该表标题写"**9 个**",而定义里是 **10 个**(`camera` 未列进那张表)⇒ **以 `le-engraver.json` 为准** |
| 4 | 以为圆柱就是圆柱 | 旋转台**画出来是盒**(`rotary_table` 是件级 `size` 的盒)⇒ 几何近似见 §7 B1 |
| 5 | 以为改 `variants/*.json` 就能改外形 | 成员级覆盖改**物理属性**;**装配件级**尺寸在 `visual-map.json` 的 `variants` 段 ⇒ 改外形要去那里 |
