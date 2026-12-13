# 激光雕刻机空间 —— 模型契约(MODEL)

> **这份文件是契约**:行为库(`le-v1`)、空间定义、判据、场景都按它写。
> 改这份 ⇒ 行为库与定义**一起改**;行为库与定义**不各自发散**。
>
> 上位文档:[`README.md`](./README.md)(怎么用 · 怎么改尺寸与功率)· [`docs/machine-design.md`](./docs/machine-design.md)(机械/电气/光学/精度预算/闭环校正/工艺)。
>
> 框架:[`../../docs/SPACE.md`](../../docs/SPACE.md)(第一性)· [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9(行为库 `le-v1` 的**规格**)。
> ★ **规格在两处**:机器的**行为**(怎么算)在 `fixtures.md` §9;机器的**装配与选型**(零件、行程、功率)在这份文件。

---

## §0 建模约定(先读这节,后面全是它的推论)

| # | 约定 | 理由 |
|---|---|---|
| **C1** | **长度一律 SI**(m),时间 s,温度 K,力 N,功率 W,能量 J,无量纲写 `null` | 框架的量纲检查按基单位走 |
| **C2** | **每个真实零件 = 一个成员**;零件的规格 = **属性**(只读);会随时间变的 = **成员变量**(写者唯一) | 框架的第一性:属性描述"不变的",变量描述"会变的" |
| **C3** | **四条轴(X/Y/Z/A)共用同一套量名与同一套行为** —— A 轴只是 `motion="rotary_screw"` 的另一个轴成员 | 框架不许"按类型分支";旋转轴不该是另一套代码 |
| **C4** | **A 轴用"参考半径处的弧长"(m)计量**(`lead` = 弧长/转,`travel` = 2π·R) | 四条轴量纲统一 ⇒ 一套量名;切向误差直接可比 |
| **C5** | **跨成员的影响挂在成员对上**:运动学与标定状态挂在 `(轴, 头)` 关系对;投影头的测量挂在 `(头, 投影头)` 关系对;材料响应挂在 `(头, 工件)` 关系对 | 框架:member 作用域的函数**读不到** pair 级的量(ADR-0044 决策一)⇒ 跨成员的影响只能落在**对级量**上 |
| **C6** | **闭环(测量 → 校正 → 运动)折进**一个行为函数 `le.axis_closed_loop` | 框架的依赖图**必须无环**(成环 = 装载期错误 `DEPENDENCY_CYCLE`);物理反馈圈在同一个空间里必然成环 ⇒ 只能合并函数并在函数内部显式做**一步延迟** |
| **C7** | **属性 = 机器的"装配与选型"**;**变量 = 机器的"状态"**;**参数覆盖(`params`/`variants`)只能改属性** | 框架:属性只读、装载期覆盖套在属性上 ⇒ **改尺寸/改功率 = 改属性 = 一行覆盖** |
| **C8b** | **支撑关系是第三对成员对** `(bench, frame)`:间隙与承压落在**对级量**上(`seat_gap` `bearing_margin` `bearing_violation` `mu_pair`)⇒ "机器坐在台面上"**可判据**(判据 `support_gap_ok` / `support_load_ok`) | 与 (轴,头)、(头,工件) 同一形状;★ **装配事实那一层仍不解接触动力学** —— 间隙与承压是**声明出来的装配事实**(底面高度/重量/承重/摩擦系数都是属性)；**★ 2026-12-05 增补(L3 接触)**：空间另声明 `settings.contact` ⇒ `le.hertz_contact@1.0` 对候选对算 **Hertz 线接触**(机架脚棱圆角 × 平面台面)⇒ 接触带宽/面积/**p_max**/τ_max 是**结果**(信封 `probes.contacts`)；★ **2026-12-05 闭合**：接触路径的扩展**能写槽**了（复用普通行为的写槽机制 ⇒ **C ABI 未变**）⇒ 接触结果落成**状态量**（`contact_p_max`/`contact_width`/`contact_tau_max`/`contact_von_mises`，对级）⇒ **判据 `contact_pressure_below_tensile_ok` 直接读得到**（实测 450.1 MPa，阈值 690 MPa 的**代理上限**）；★ 「许用接触压力」仍**无权威出处** ⇒ 该判据只说明『没超过抗拉强度量级』，**不等于**『接触安全』 |
| **C8** | **噪声是确定性伪噪声**(由 `作用对象标识 + 时刻` 的哈希导出) | 框架要求可复核:同参数 ⇒ 同一信封 ⇒ 不能用真随机 |
| **C9** | **刀路按"行程的比例"给**(0…1),由行为按该轴的 `travel` 换算成绝对位置 | 换尺寸(20 cm ↔ 50 cm)只改 `travel`,**刀路不用改** |

---

## §1 成员与关系对

### 1.1 成员(9 个)

| id | group | 是什么 | 关键属性 | 关键变量 |
|---|---|---|---|---|
| `frame` | `machine` | 铝型材机架 + 床身 | `part_role` `profile` `frame_material` `thermal_coeff` | —— |
| `head` | `machine` | 激光头(模块+准直+聚焦镜+气嘴+**相机**) | `part_role` `laser_power` `duty` `wavelength` `beam_dia` `focal_len` `cam_sigma` `cam_fov` `feed_rate` `derate_start` `derate_span` `ambient_temp` `thermal_res` `thermal_tau` `tilt_coef` `span` | `head_temp`(K) `tilt_x` `tilt_y` `tilt_meas_x` `tilt_meas_y` `beam_power`(W) |
| `projector` | `machine` | **校正投影头**(装在固定机架上) | `part_role` `proj_installed` `pattern_pitch` `feature_res` `pose_err` `proj_sigma` `frame_drift_ppm` `proj_tilt_bias` `proj_tilt_drift` | —— |
| `cal_target` | `machine` | **固定靶标**(床面上的 ArUco/棋盘格) | `part_role` `fiducial_size` `target_x` `target_y` `target_z` | —— |
| `workpiece` | `machine` | 工件 | `part_role` `material` `absorbance` `thickness` `engrave_energy` `cut_energy` `kerf_factor` | —— |
| `axis_x` | `axis` | X 轴(电机+丝杠/同步带+导轨+滑块) | 见 §1.2 | `pos_target` `cmd_vel` `prog_index` |
| `axis_y` | `axis` | Y 轴 | 同上 | 同上 |
| `axis_z` | `axis` | Z 轴 | 同上 | 同上 |
| `axis_a` | `axis` | A 轴(旋转工作台) | 同上(`motion="rotary_screw"`,`travel` = 2π·R) | 同上 |

> ★ **机器级属性挂在 `head` 上**(激光功率、占空比、环境温度、热阻/时间常数、倾斜系数、跨度):
> 框架的依赖图按**(量名, 归属模式)**建边,**同层的两个行为读写集不能相交(含读读相交)**
> ⇒ 同一个属性名只能被**同一层**的行为读 ⇒ 机器级属性由**一个**成员承载。
> ★ **热节点只有一个**(`head_temp`):机架与投影头的温升用**等效热阻/时间常数**折进同一个节点
> (集中热源代理模型 —— 见 §7 的 T3)。理由同上(三条热声明会撞层)。

### 1.2 轴的属性(4 条轴**同名同义** ⇒ 覆盖时逐条改)

| 名字 | 量纲 | 含义 | 典型值(丝杠方案) | 典型值(同步带方案) |
|---|---|---|---|---|
| `travel` | m | 行程 | 0.2 / 0.5 | 0.5 |
| `lead` | m/rev | 每转位移(丝杠导程 / 同步带) | 0.008(T8 四头) | 0.032(GT2 16 齿) |
| `steps_per_rev` | null | 电机整步/转 | 200 | 200 |
| `microsteps` | null | 细分 | 16 | 16 |
| `backlash` | m | 失动量 | 5e-5(抗间隙螺母) | 1.5e-4 |
| `pitch_err_ppm` | null | 导程误差(ppm) | 100 | 400(同步带拉伸) |
| `thermal_coeff` | null | 轴向线膨胀(1/K) | 1.15e-5(钢) | 2.3e-5(铝) |
| `axial_compliance` | m/N | 轴向柔度 | 4e-6(200 mm 跨距)/ 6.5e-5(500 mm 无支撑) | 2e-6 |
| `cut_force` | N | 切削时的轴向反力 | 2.0 | 2.0 |
| `holding_torque` | null | 保持力矩(N·m) | 0.363 | 0.363 |
| `max_speed` | m/s | 最大速度 | 0.3(4000 rpm × 8 mm/rev ⇒ 0.53 m/s,取一半) | 0.5 |
| `max_accel` | m/s^2 | 最大加速度 | 2.0 | 4.0 |
| `motion` | null(文本) | `lead_screw` / `belt` / `rotary_screw` | `lead_screw` | `belt` |
| `tilt_coupling` | null | 机架倾斜 ⇒ 落点侧向偏移的等效高度(m) | 0.15(头在工件上方的高度) | 0.15 |

> 注:框架的量纲词表只有 `m kg s K N J W Pa` + 复合表达式;**弧度与 N·m 都没有** ⇒ 这两个量用**无量纲**(`dim: null`)。取值时按 SI 数值写(N·m 直接写 0.4;m/rad 直接写 0.15)。**文档里注明单位**,别让人误读。

### 1.3 关系对(6 个)

| id | 成员对 | 语义 |
|---|---|---|
| `head_x` | (`axis_x`, `head`) | 头沿 X 轴的位姿关系(含相机观测与标定) |
| `head_y` | (`axis_y`, `head`) | 同上,Y |
| `head_z` | (`axis_z`, `head`) | 同上,Z |
| `head_a` | (`axis_a`, `head`) | 同上,A(测的是**弧长**上的切向误差) |
| `head_work` | (`head`, `workpiece`) | 材料响应(能量 → 切缝/刻深/分辨率) |
| `head_proj` | (`head`, `projector`) | ★ 投影头**测头的姿态**:读头的倾斜、把自己的测量**写回头上** |

> ★ **为什么要有 `head_proj`**:投影头装在**固定机架**上,它测的是**头**的姿态
> ⇒ 跨成员的影响 ⇒ 框架的原生归属键 = **成员对**。
> ⇒ 写侧需要框架支持"pair 作用域写 member 级量"(两片写回)—— 见 [ADR-0046](../../docs/adr/0046-ownership-miss-and-two-slice-write-back.md)。

### 1.4 对级量(每对一份)

**轴对(`head_x` … `head_a`)**:

| 名字 | 量纲 | 谁写 | 含义 |
|---|---|---|---|
| `pos_act` | m | `le.axis_closed_loop` | 实际落点(真值) |
| `pos_prev` | m | 同上 | 上一轮的实际落点 |
| `backlash_err` | m | 同上 | 当前失动量(方向性滞后) |
| `pitch_err` | m | 同上 | 导程误差(随行程累积) |
| `thermal_err` | m | 同上 | 热膨胀误差 |
| `defl_err` | m | 同上 | 受力挠曲 |
| `lost_err` | m | 同上 | 失步累计 |
| `tilt_err` | m | 同上 | 机架倾斜造成的等效落点偏差(**只作报告量**) |
| `err_total` | m | 同上 | **总误差** = `pos_act − pos_target`(雕刻落点误差) |
| `err_abs` | m | 同上 | **总误差的绝对值**(非负 ⇒ `agg:"max"` 才是"全程最大误差") |
| `cam_obs` | m | 同上 | 相机观测到的位置(含噪声与**倾斜偏置**) |
| `cal_corr` | m | 同上 | **当前生效的校正量**(上一轮算出来的) |
| `cal_new` | m | 同上 | 本轮算出来的校正量(下一轮生效) |
| `cal_resid` | m | 同上 | 标定后的残余(噪声底 + 未补偿的倾斜偏置) |
| `cal_dist` | m | 同上 | 距上次标定走过的距离(触发标定的依据之一) |
| `cal_temp` | K | 同上 | **上次标定时的头温**(触发标定的依据之二) |
| `dir_state` | null | 同上 | 当前运动方向(-1/0/+1) |

**对级属性**:

| 名字 | 量纲 | 含义 |
|---|---|---|
| `cal_interval` | m | **每走多少毫米必须重标定一次**(核心可调参数) |
| `cal_temp_delta` | K | **温升多少 K 也要重标定一次**;`<= 0` ⇒ 关掉温度触发(开环对照用) |
| `axis_role` | null | 轴对上的角色标签(给作用域谓词用) = `"axis"` |
| `work_role` | null | 头×工件对上的角色标签 = `"work"` |
| `proj_pair_role` | null | 头×投影头对上的角色标签 = `"head_projector"` |

**头×工件对上的量**:`energy_density`(J/m²)· `engrave_res`(m)· `kerf`(m)· `mark_depth`(m)。

---

## §2 行为库 `le-v1`(6 个函数 + 1 个判据)

> ★ **规格在 [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9**(逐条可复核的语义 + 精确数值);
> 实现是 [`../../kernel-rs/src/le_v1.rs`](../../kernel-rs/src/le_v1.rs);注册在 `fixtures.rs` 的 `make_registry()`。
> ★ **框架的 loader / runtime / ext / graph 只改了两处**(都是缺陷修复,见 [ADR-0046](../../docs/adr/0046-ownership-miss-and-two-slice-write-back.md)):
> ① "量不拥有该作用对象"不再被误报成定义错误;② pair 作用域写 member 级量 ⇒ 两片写回。

### 2.1 `le.gcode_motion@1.0` —— 轨迹生成(梯形速度剖面)

| 项 | 内容 |
|---|---|
| 作用域 | 成员,谓词 `in_group("axis")` ⇒ 4 条轴 |
| 读集 | `pos_target@member` `cmd_vel@member` `prog_index@member`(自读自写) · 属性 `max_speed` `max_accel` `lead` `steps_per_rev` `microsteps` `travel` |
| 写集 | `pos_target@member` `cmd_vel@member` `prog_index@member` |
| 参数表 `params` | `{"program": {"x": [ … ], "y": [ … ], "z": [ … ], "a": [ … ]}}` —— 每条轴一串**路点**;★ **路点给的是"行程的比例"(0…1)**,由 `travel` 换算成绝对位置 |
| 语义 | ① 取本轴的路点串(先试完整标识 `axis_x`,再试短名 `x`);② `prog_index` 指向当前路点;③ 梯形速度剖面:`v ← min(v + a·dt, v_max, |Δ|/dt)`(换向时先把速度拉回 0,不越过 0);④ `pos_target ← pos_target + v·dt`;⑤ 到位(`|Δ| < q/2`) ⇒ `prog_index += 1`,`v ← 0`;⑥ 路点走完 ⇒ `pos_target` 停在最后一个路点,`v ← 0` |
| 步距 | `q = lead / (steps_per_rev · microsteps)`(运动分辨率;判据与失步用它) |

> **为什么要有它**:轨迹是"外部给定的加工过程"(G 代码 / 刀路)⇒ 属于外部函数,不是框架的事。
> 用 `params` 装路点 ⇒ **换一张加工路径不用改行为库一行**。

### 2.2 `le.laser_heat@1.0` —— 激光头的热状态(+ 降额)

| 项 | 内容 |
|---|---|
| 作用域 | 成员,谓词 `eq(part_role@member, "head")` ⇒ 只有头 |
| 读集 | `head_temp@member` · 属性 `laser_power` `duty` `thermal_res` `thermal_tau` `ambient_temp` `derate_start` `derate_span` |
| 写集 | `head_temp@member` `beam_power@member` |
| 语义 | ① `P_eff = laser_power · duty`(W);② 一阶滞后:`T ← T + (dt/τ)·(T_ss − T)`,`T_ss = ambient_temp + P_eff · thermal_res`,`R_th` = `thermal_res`(K/W)、`τ` = `thermal_tau`(s);③ **热降额**:`beam_power = P_eff · derate`,`derate = 1`(当 `head_temp ≤ derate_start`)否则 `max(0, 1 − (head_temp − derate_start)/derate_span)` |

> `duty` 是**激光头的一个属性**(占空比 0…1,`laser_power` 的配套)⇒ 两者都可用参数覆盖改。
> ★ **降额的意义**:大功率时头过热 ⇒ 真正打到工件上的功率下降 ⇒ 切缝/刻深变浅
> ⇒ 功率扫描台账里能看到这条非线性(20 W → 稳态温升 ≈ 30 K ⇒ 降额开始起作用)。

### 2.3 `le.gantry_tilt@1.0` —— 机架热倾斜(真值)

| 项 | 内容 |
|---|---|
| 作用域 | 成员,谓词 `eq(part_role@member, "head")`(写的是**头**的变量) |
| 读集 | `head_temp@member` + 属性 `ambient_temp` `tilt_coef` |
| 写集 | `tilt_x@member` `tilt_y@member` |
| 语义 | `tilt_x = tilt_coef · (head_temp − ambient_temp)`;`tilt_y` 同理 |

> 物理:龙门两侧受热不均 ⇒ 头相对床面**倾斜** ⇒ 头的相机**分不清"平移"和"歪了"** ⇒ 见 §3 第七步。

### 2.4 `le.projector_pose@1.0` —— 投影头测姿态(校正链的上游)

| 项 | 内容 |
|---|---|
| 作用域 | **成员对**,谓词 `eq(proj_pair_role@pair, "head_projector")` ⇒ 头 × 投影头 |
| 读集 | 成员级(两片):头那半 `tilt_x` `tilt_y` `head_temp` `ambient_temp` `span`;投影头那半 `proj_installed` `proj_sigma` `proj_tilt_bias` `proj_tilt_drift` · 对级 `proj_pair_role@pair` |
| 写集 | 成员级 `tilt_meas_x@member` `tilt_meas_y@member` —— **写在头那半** |
| 语义 | ① **`proj_installed == 0`(没装投影头)⇒ `tilt_meas_x = tilt_meas_y = 0`**(姿态未知,机器并不知道自己歪了);② 装了 ⇒ `tilt_meas_x = tilt_x + 噪声(σ = proj_sigma) + 偏置`,`偏置 = proj_tilt_bias + proj_tilt_drift·(head_temp − ambient_temp)`;③ `tilt_y` 同理(噪声用不同盐值) |

> ★ **这一条就是"有没有投影头"的差别**:装了 ⇒ 头知道自己歪了多少 ⇒ 标定能把倾斜偏置**消掉**;
> 没装 ⇒ 偏置留在误差里。
> ⇒ 一次属性覆盖(`proj_installed`)就能做 A/B 对比(实测:拆掉投影头 ⇒ 误差从 0.058 mm 涨到 **0.12–0.15 mm** ⇒ 判据"不成立")。

### 2.5 `le.axis_closed_loop@1.0` —— **轴的闭环(运动 + 观测 + 校正)**

| 项 | 内容 |
|---|---|
| 作用域 | **成员对**(谓词 `eq(axis_role@pair, "axis")`)⇒ 头 × 每条轴 |
| 读集 | 对级:`pos_act` `pos_prev` `backlash_err` `lost_err` `cal_corr` `cal_dist` `dir_state` `cal_interval` `cal_temp_delta` `cal_temp` · 成员级(轴那半):`pos_target` `cmd_vel` + 属性 `lead` `steps_per_rev` `microsteps` `backlash` `pitch_err_ppm` `thermal_coeff` `axial_compliance` `cut_force` `holding_torque` `tilt_coupling` `travel` · 成员级(头那半):`head_temp` `tilt_x` `tilt_meas_x` + 属性 `ambient_temp` `cam_sigma` |
| 写集 | 对级:`pos_act` `pos_prev` `backlash_err` `pitch_err` `thermal_err` `defl_err` `lost_err` `tilt_err` `err_total` `err_abs` `cam_obs` `cal_corr` `cal_new` `cal_resid` `cal_dist` `dir_state` `cal_temp` |
| 语义 | 见下面的 §3(逐步) |

> ★ **这个函数是整套模型的核心**,也是**框架约束的直接后果**(C6):它把"运动—观测—校正"合成一个行为,
> 并在函数内部显式做**一步延迟**(`cal_corr` 用上一轮的值)。
> ⇒ 这与真实机器一致:**你标定一次,校正在下一次走刀时生效**。

### 2.6 `le.laser_cut@1.0` —— 材料响应(能量 → 切缝 / 刻深 / 分辨率)

| 项 | 内容 |
|---|---|
| 作用域 | **成员对**,谓词 `eq(work_role@pair, "work")` ⇒ 头 × 工件 |
| 读集 | 成员级(两片):头那半 `beam_power` `beam_dia` `feed_rate`;工件那半 `absorbance` `thickness` `engrave_energy` `cut_energy` `kerf_factor` |
| 写集 | 对级:`energy_density@pair` `engrave_res@pair` `kerf@pair` `mark_depth@pair` |
| 语义 | ① `E = beam_power · absorbance / (feed_rate · beam_dia)`(J/m²);② `engrave_res = max(beam_dia, kerf)`;③ `kerf = beam_dia · kerf_factor · sqrt(max(0, E / cut_energy))`;④ `mark_depth = thickness · min(1, E / engrave_energy)` |

> ★ 读的是 **`beam_power`**(热降额之后的光功率)而不是 `laser_power` ⇒ 材料模型用的是"真正打到工件上的功率"。
> ★ `engrave_res`(**光学/材料分辨率**)与 `err_total`(**定位误差**)是两个不同的量、两个不同的判据 —— 别混。

### 2.7 `le.abs_criterion@1.0` —— 判据:**绝对值上限**

| 项 | 内容 |
|---|---|
| 读集 | 由声明决定(取**第一个**读槽) |
| 语义 | `value = |第一个读槽的值|`;`threshold = params.threshold.value`;`margin = threshold − value`;`conclusion = 成立 if value ≤ threshold else 不成立` |
| 见证点 | `{quantity: 第一个读槽的量名, value: **绝对值**, threshold, margin, margin_saturated: false, dimension}` |

> **为什么要有它**:`conf.criterion` 判的是 `value ≤ threshold`(有符号)⇒ 负的误差会被放过。
> 误差类判据必须先取绝对值。

---

## §3 `le.axis_closed_loop` 的逐步语义(逐位可复核)

> 记号:`dt` = 子步长;`q` = 运动分辨率 = `lead / (steps_per_rev · microsteps)`;
> `ΔT` = `head_temp − ambient_temp`;`c` = `tilt_coupling`;`θ` = `tilt_x`(真值);`θ_m` = `tilt_meas_x`(投影头测到的)。

**第一步:取输入(全部先读进局部变量,再算,最后统一写)**

```
pos_target  = 轴的成员变量 pos_target
cmd_vel     = 轴的成员变量 cmd_vel
head_temp   = 头的成员变量 head_temp
tilt_x      = 头的成员变量 tilt_x
tilt_meas_x = 头的成员变量 tilt_meas_x
cal_corr_old = 对级变量 cal_corr        (上一轮生效的校正)
cal_dist_old = 对级变量 cal_dist
cal_temp_old = 对级变量 cal_temp        (上次标定时的头温)
backlash_old = 对级变量 backlash_err
lost_old     = 对级变量 lost_err
dir_old      = 对级变量 dir_state
pos_act_old  = 对级变量 pos_act
```

**第二步:驱动位置(校正加在命令上)+ 行程限位**

```
pos_drive = pos_target + cal_corr_old
if travel > 0:
    if pos_drive > travel: pos_drive = travel;  clamped = true
    if pos_drive < 0:     pos_drive = 0;      clamped = true
```
> 越界 ⇒ 轴停在那儿,而命令还在往前 ⇒ 误差一直涨 ⇒ 判据**不成立**。
> ★ **限位时不做标定回写**(见第八步):轴顶在限位上时,观测反映的是"限位"而不是"误差"
> ⇒ 拿它改校正量会让校正量**发散**。

**第三步:失动量(方向性滞后,一步一更新)**

```
d = pos_drive − pos_act_old
if |d| > 0:
    dir_new = sign(d)
    if dir_new ≠ dir_old:  backlash_new = backlash · dir_new      (换向 ⇒ 间隙重新张开)
    else:                   backlash_new = backlash_old − dir_new · min(|backlash_old|, |d|)
else:
    backlash_new = backlash_old ; dir_new = dir_old
```
> 物理:丝杠/同步带换向时,传动间隙要"走完"滑块才动 ⇒ 误差在换向瞬间跳 `±backlash`,随后被走完。
> ⇒ **误差上界 = `backlash`**(标定能消掉它,但**换向后立刻又出现** ⇒ 标定必须发生在换向之后)。

**第四步:各误差项**

```
pitch_err   = pitch_err_ppm · 1e-6 · pos_drive              (导程误差:随行程累积)
thermal_err = thermal_coeff · ΔT · pos_drive                (轴向热伸长)
defl_err    = axial_compliance · cut_force                  (受切削力挠曲)
tilt_err    = c · θ                                        (机架倾斜 ⇒ 等效落点偏差;**只作报告量**)
lost_err    = (|cut_force| · lead / (2π) > holding_torque) ? lost_old − q : lost_old
```
> `lost_err`:需要的力矩超过保持力矩 ⇒ **失步**,每个子步丢一个步距 ⇒ 误差线性增长(堵转)。

**第五步:实际落点**

```
pos_act_new = pos_drive − backlash_new − pitch_err − thermal_err − defl_err + lost_err
```
> ★ **倾斜不在这里** —— 倾斜是**观测**的偏置(第七步),不是位置的偏置。
> ⇒ 物理上:头歪了 ⇒ 相机把靶标看成偏了 `c·θ` ⇒ 机器**分不清"平移"和"歪了"**
> ⇒ 这份偏置会伪装成"位置误差"进入校正 ⇒ **必须有独立的姿态测量(投影头)才能扣掉它**。

**第六步:总误差**

```
err_total_new = pos_act_new − pos_target
err_abs_new   = |err_total_new|
```
> ★ `err_abs` 是**非负**的另一个量:框架的 `agg:"max"` 对**有符号**的值取最大
> ⇒ 拿 `err_total` 求最大会把"一直是负偏差"的情况放过 ⇒ 另写一个非负的量。

**第七步:相机观测(头的相机看固定靶标)**

```
noise  = cam_sigma · u(t, target_id)        u ∈ 约 [−1.5σ, +1.5σ] 的确定性伪噪声
cam_obs_new = pos_act_new + noise + c · θ
```
> 相机看到的是**固定靶标**:头歪了 ⇒ 靶标在像面上的位置偏了 `c·θ` ⇒ **观测里带着未知的倾斜偏置**。

**第八步:标定(距离**或**温度触发 ⇒ 校正对下一轮生效)**

```
moved = |pos_act_new − pos_act_old|
cal_dist_new = cal_dist_old + moved
temp_drift   = |head_temp − cal_temp_old|
triggered    = (not clamped) and (cal_dist_new ≥ cal_interval
                                 or (cal_temp_delta > 0 and temp_drift ≥ cal_temp_delta))
if triggered:
    observed  = cam_obs_new − c · θ_m                       (① 扣掉已知的姿态偏置)
    cal_new   = cal_corr_old − (observed − pos_target)       (② ★ 累积)
    cal_dist_new = 0 ; cal_temp_new = head_temp
    cal_resid_new = |noise| + |c · (θ − θ_m)|
else:
    cal_new = cal_corr_old ; cal_resid_new = |cam_obs_new − pos_act_new|
    cal_temp_new = cal_temp_old
cal_corr_new = cal_new
```

> ★ **"累积"这一条是"消除累积误差"能成立的关键**:
> 校正量是**命令偏移**;控制器知道它自己命令了多少 ⇒ 能反解出机械误差,并把它补进命令
> ⇒ `K_new = K_old − 观测到的偏移` ⇒ **不累积就会来回振荡**(误差停在两个值之间来回跳)。
> ★ **两个触发条件**:光有"按距离"不够 —— 机器**停下来**继续发热时,误差照样长(而距离不变)
> ⇒ 距离(导程误差的兜底)+ 温升(热漂移的兜底),这正是真机器的 SOP(见 `machine-design.md` §6.5)。
> ⇒ **累积误差的上界 ≈ (导程误差率 × `cal_interval`) + (热膨胀率 × `cal_temp_delta` × 行程) + 失动量 + 标定间隔内的其余变化**
> —— 这就是"标定间隔"与"温度阈值"这两个参数的物理意义。

**第九步:写回(统一写,写掩码必须全置位)**

```
pos_act = pos_act_new ; pos_prev = pos_act_old
backlash_err = backlash_new
pitch_err = …; thermal_err = …; defl_err = …; lost_err = …; tilt_err = …
err_total = err_total_new ; err_abs = err_abs_new
cam_obs = cam_obs_new
cal_corr = cal_corr_new ; cal_new = cal_new ; cal_resid = cal_resid_new
cal_dist = cal_dist_new ; cal_temp = cal_temp_new ; dir_state = dir_new_state
```

---

## §4 判据

| id | 实现 | 读集 | 取值口径 | 阈值(默认) | 判什么 |
|---|---|---|---|---|---|
| `accuracy_ok` | `le.abs_criterion` | `err_total`(对) | `final` / `last` | 1e-4 m(0.1 mm) | 结束时定位误差 ≤ 0.1 mm |
| `drift_bounded` | `le.abs_criterion` | `err_abs`(对) | `full` / `max` | 1e-4 m | **全程**最大误差 ≤ 0.1 mm ⇒ 证明累积误差被压住 |
| `cal_resid_ok` | `le.abs_criterion` | `cal_resid`(对) | `full` / `max` | 5e-5 m | 标定后的残余 ≤ 0.05 mm(噪声底) |
| `resolution_ok` | `le.abs_criterion` | `engrave_res`(对,`head_work`) | `final` / `last` | 1e-4 m | **雕刻分辨率** ≤ 0.1 mm(光斑/切缝口径) |
| `kerf_ok` | `le.abs_criterion` | `kerf`(对,`head_work`) | `final` / `last` | 3e-4 m | 切缝 ≤ 0.3 mm |
| `err_decomp` | `le.abs_criterion` | `backlash_err`…(对) | `full` / `max` | 1.0 m | ★ **诊断用**:把误差的各个分项取出来看(阈值给得很大 ⇒ 不做合格判断) |

> **聚合口径**:框架的 `agg` 有 `last|max|min|mean|percentile`;`window` 有 `final|full|interval`。
> "全程最大误差" ⇒ `window:"full"` + `agg:"max"`。
> ★ **判据要作用在"拥有那个量的对"上**:判据的读集是**对级**的 ⇒ 判 `head_x`…`head_a` 用轴对,
> 判 `head_work` 用头×工件对;**判到不拥有的对 ⇒ 窗口为空 ⇒ "判不了"**。

---

## §5 参数覆盖与变体(★ 用户要的那件事)

**框架原生机制**:请求里的 `params` = **装载期参数覆盖**(`"<量名>@<归属模式>:<作用对象标识>": 值`)⇒ 套在**属性**上;
`variants` = **批量运行**(每个变体一份覆盖)⇒ 结果在 `ledger` 探针里。

| 想改什么 | 覆盖哪个属性 | 例子 |
|---|---|---|
| **加工空间尺寸**(20×20×10 cm → 50×50×50 cm) | `travel@member:axis_x` `…axis_y` `…axis_z` | `{"travel@member:axis_x": 0.5, "travel@member:axis_y": 0.5, "travel@member:axis_z": 0.5}` |
| **激光功率** | `laser_power@member:head`(配套 `duty@member:head`) | `{"laser_power@member:head": 15.0}` |
| **光学档**(光斑/波长/焦距/走刀速度) | `beam_dia@member:head` `wavelength@member:head` `focal_len@member:head` `feed_rate@member:head` | `{"beam_dia@member:head": 1.5e-4}` |
| **传动方式**(丝杠 ↔ 同步带) | `lead` `backlash` `pitch_err_ppm` `thermal_coeff` `max_speed` `max_accel` `motion` | 见 [`variants/`](./variants/) |
| **细分** | `microsteps@member:axis_x` | 16 → 32 |
| **相机精度** | `cam_sigma@member:head` | 1e-5 → 2e-5 |
| **有没有投影头** | `proj_installed@member:projector` | 1 → 0 |
| **标定间隔** | `cal_interval@pair:head_x` | 0.05 → 0.01 |
| **标定的温度阈值** | `cal_temp_delta@pair:head_x` | 2 → 0(关掉 ⇒ 开环) |
| **材料** | `absorbance@member:workpiece` `engrave_energy@member:workpiece` `cut_energy@member:workpiece` | 椴木 → 亚克力 |
| **热时间常数**(仿真专用:压缩时间轴) | `thermal_tau@member:head` | 30 → 0.1(用例里用) |

> ★ **一条覆盖就能改机器** ⇒ 不需要重写定义、不需要改行为库 —— 这正是框架"参数在装载期覆盖"的用处。
> ★ **刀路不用改**:刀路给的是行程的**比例**(C9)⇒ 改 `travel` 就换了一台尺寸不同的机器。

---

## §6 场景(用例)清单

> 用例在 [`../../conformance/cases/le-laser-*.json`](../../conformance/cases/)(由生成器产出),
> 快照在 [`../../conformance/snapshots/`](../../conformance/snapshots/)。

| id | 钉住什么 |
|---|---|
| `le-laser-closed-loop` | 开着标定 + 装了投影头 ⇒ **全程**最大误差 ≤ 0.1 mm(四条轴各一条四槽记录) |
| `le-laser-without-projector-fails` | 拆掉投影头 ⇒ 倾斜偏置扣不掉 ⇒ 0.12–0.15 mm ⇒ 判据**"不成立"** |
| `le-laser-open-loop-drifts` | 大件(500 mm)+ 开环(不标定)⇒ 导程 + 热漂移累积 ⇒ 0.19–0.22 mm ⇒ 判据**"不成立"**(Z 轴仍成立:它只走 10 mm ⇒ 漂得少) |
| `le-laser-travel-override-two-machines` | 同一份定义覆盖 `travel` ⇒ 200 mm 与 500 mm **两台机器**(批量台账) |
| `le-laser-power-scan-ledger` | 变体扫描功率(2/5/10/15 W)⇒ 台账里逐行给出切缝 |
| `le-laser-resolution-fiber-0p1mm` | 1064 nm 光纤 + F#4 焦镜(光斑 0.05 mm)⇒ 雕刻分辨率 ≤ 0.1 mm |
| `le-laser-resolution-355-cannot` | 355 nm DPSS + f=80 mm(光斑 0.15 mm)⇒ 分辨率进不了 0.1 mm ⇒ **"不成立"** |
| `le-laser-rotary-axis-same-behaviour` | A 轴用**同一套**行为函数(旋转台)⇒ 切向误差判据成立 |

> ★ 这组用例把**时间轴压缩了**(步长请求 10 ms、热时间常数 0.1 s)⇒ 机制一样、跑得快、信封小。
> 真实时间尺度(60 s 机器时间)的运行见 [`run/run.sh`](./run/run.sh)。

---

## §7 已知取舍(诚实记账)

| # | 取舍 | 影响 |
|---|---|---|
| **T1** | 闭环折成一个行为函数 | 换不到"测量/校正各自独立"的证据粒度;换来**框架无环约束下的可跑** |
| **T2** | A 轴用弧长(m)计量 | 阈值要按参考半径折算;换来四条轴一套量名一套代码 |
| **T3** | **热模型 = 集中热源代理**:全机一个热节点(`head_temp`),机架/投影头的温升用等效热阻折进去 | 真实机器里机架离激光头更远、投影头有自己的热路径 ⇒ 代理偏保守;换来**不撞层**、模型可跑 |
| **T4** | 噪声是确定性伪噪声 | 不是真实的高斯过程;换来**同参数 ⇒ 同信封**(框架的可复核要求) |
| **T5** | 相机只观测"头的位置",不做图像处理 | 真实系统要解算 ArUco/棋盘格 ⇒ 观测误差会更大;这里用 `cam_sigma` 一把抓 |
| **T6** | 只有 X/Y/Z/A 参与"雕刻落点误差" | 工件自身的热变形、装夹变形没建模 |
| **T7** | 投影头的**横向**漂移(`pose_err` `frame_drift_ppm`)只作目录项,没有进模型;模型里投影头的误差是**角度**偏置(`proj_tilt_bias` `proj_tilt_drift`) | 二阶误差的大小可能偏乐观;换来"投影头的误差是**角度**量、量纲干净" |
| **T8** | 结构动力学、焦点稳定性、装夹、排烟都不在模型里 | 那些是工艺/结构问题,不是这里的误差问题(见 `machine-design.md` §8) |
