# 零件接口 / 类型层 —— 让「设计一个零件就能调用物理库」成立

> **状态**：**落地稿**(2026-12-09 · task「零件接口/类型」层)。**不新增系统概念** · **不改扩展 C ABI** ·
> **不改三动作与装载两阶段**。决策见 [`../../adr/0055-part-interfaces.md`](../../adr/0055-part-interfaces.md)。
>
> **一句话**：今天库条目靠**量名字符串**与零件对话(`theta` / `pos_target` / `contact_force` …)——
> 新零件量名一变就接不上物理,复用被**命名巧合**卡死。本层给出一层**显式声明**的接口:
> **类型 = 一组标准量名 + 量纲 + 归属(member/pair)**;
> 零件声明类型 ⇒ 挂在该类型上的库条目自动成为它可用的物理 ⇒ **"设计零件"与"调用物理库"之间第一次有了可机检的接缝**。
>
> **读者**：写零件的人(Agent/人)· 扩物理库的人 · 拍板的人。

---

## 0 · 这一层解决什么(问题陈述)

| 今天 | 后果 | 本层之后 |
|---|---|---|
| 库条目的 `reads`/`writes` 是**量名字符串**(`kernel-rs/src/fixtures.rs:2016` `library_manifest()`) | 零件量名一改 ⇒ 条目接不上 ⇒ **库复用被命名巧合卡死** | 条目挂在**类型**上;类型给出**标准量名表** ⇒ 名字对不上 ⇒ **机检当场报红**,不是运行时才发现 |
| 「这个零件能不能用接触物理?」只能靠读文档猜 | 复用靠人记 | 查 `models/interfaces.json` ⇒ 一行答案 |
| 量纲散在各处(`laser.rs` 的 `var(Some("m"))` / `attr(None)`) | 新零件的量纲只能"看别人怎么写" | 类型量表里**每个量都带量纲**,量纲口径统一到 `kernel-rs/src/units.rs` |

★ **本层不是**"再加一个库目录"。`models/catalog.json` 已经回答了"**库里有什么**"(ADR-0054);
本层回答的是"**这个零件能挂哪些库条目**"—— 这是目录里**没有的第二个轴**。

---

## 1 · 落点(文件)

| 文件 | 是什么 | 谁读 |
|---|---|---|
| `kernel-rs/src/interfaces/interfaces.json` | **类型定义**:4 个类型 × (标准量名 + 量纲 + 归属) | 机检(Python) |
| `kernel-rs/src/interfaces/mod.rs` | 同一份定义的 **Rust 常量孪生**(`INTERFACES`)+ **绑定表孪生**(`BINDINGS`)+ 查表helper + 单元测试 | 内核侧(Rust)· **装载器** |
| `models/interfaces.json` | **绑定表**:类型 → 可用库条目 `id@version`(纯数据 · 真源) | 机检 + 内核侧孪生 |
| `tools/validate/check_interfaces.py` | 机检(C1–C10 + 负向测试 + `--selftest`) | 门禁 |
| `kernel-rs/src/loader.rs` | ★ **装载期执行挂接**(`attach_functions` 等) | 装载期 |
| `kernel-rs/src/models/contact_stiffness.rs` · `declared_law.rs` | ★ 两条**库原语**的 C-ABI 入口(2026-12-12 补) | 运行期 |
| `kernel-rs/src/fixtures.rs` | 库清单 + 注册表(**挂接的条目从这儿取作用域/读写集**) | 装载器 + 机检 |
| `apps/laser-engraver/demos/auto-attach-axis.json` | ★ **样例空间**(只声明类型 ⇒ 自动挂上物理) | 门禁 + 文档 |

★ **两份类型定义必须逐条一致**(`interfaces.json` ⇄ `mod.rs`)⇒ 机检 **C1b** 核对 ⇒ 不会漂。
★ **两份绑定表必须逐条一致**(`models/interfaces.json` ⇄ `mod.rs::BINDINGS`)⇒ 机检 **C1c** 核对 ⇒ 不会漂。

---

## 2 · 五个类型与它们的量表

### 2.0 三个口径(先说清,免得量表看着奇怪)

| 口径 | 是什么 | 出处 |
|---|---|---|
| **量纲** | 按 `kernel-rs/src/units.rs` 的 `Dimension::parse` 口径(基单位表 `BASE_UNITS` / 导出单位表 `DERIVED_UNITS` / 前缀表 `PREFIXES`) | `kernel-rs/src/units.rs:16-58, 79-85` |
| **角度** | 框架词表里**没有弧度** ⇒ 角度按 SI 无量纲记 `1`;角速度记 `s^-1`;含 rad 的系数按 `rad≡1` 折算(`N·m/rad ⇒ N*m`,`m/rad ⇒ m`) | `kernel-rs/src/laser.rs:446`「框架的词表里**没有弧度** ⇒ 这两个量按**无量纲**记」(**仓库已有的同款口径**,不是本层新造) |
| **归属** | `member` = 挂在**某一个成员**上;`pair` = 挂在**成员对**上(两个成员之间的界面量) | `kernel-rs/src/laser.rs:496`「框架的依赖图按**(量名, 归属模式)**建边」—— **沿用框架已有的归属模式词汇**,不是新概念 |

★ **实测记录**(本层开工时用 `rustc` 真跑 `Dimension::parse` 得到的,不是猜的):
`rad` → `未知单位 "rad"` · `deg` → 未知单位 · `1/s` → `未知单位 "1"`(`"1"` 只在整串时特殊处理)· `Hz` → 同因失败。
⇒ **本层所有量纲都写成 `units.rs` 能解析的形式**:`1` / `s^-1` / `K^-1` / `m^-1` / `N*m` / `m/N` / `kg*m^2/(A*s^3)` …

### 2.1 `rotary_axis` —— 旋转轴接口(13 个量)

绕一根轴的转动接口:转角/角速度/力矩/电流/减速比。库条目可以在这个接口上算**传动、驱动与电机**。

| 量名 | 量纲 | 归属 | 出处 |
|---|---|---|---|
| `theta` | `1` | member | kernel-rs/src/models/gear_mesh.rs:14『theta(转角,rad)』+ :237『读集:theta@member omega@member;写集:theta@member』 |
| `omega` | `s^-1` | member | kernel-rs/src/models/gear_mesh.rs:14『omega(角速度,rad/s)』+ :237(omega@member) |
| `motor_omega` | `s^-1` | pair | kernel-rs/src/fixtures.rs:3391-3394(反电动势 e = motor_kv·motor_omega)+ :3402-3444(条目在 pair 目标上读写) |
| `motor_omega_actual` | `s^-1` | pair | kernel-rs/src/fixtures.rs:3394 |
| `motor_voltage` | `kg*m^2/(A*s^3)` | pair | kernel-rs/src/fixtures.rs:3392 |
| `motor_kv` | `kg*m^2/(A*s^2)` | pair | kernel-rs/src/fixtures.rs:3391 |
| `motor_r` | `kg*m^2/(A^2*s^3)` | pair | kernel-rs/src/fixtures.rs:3392 |
| `limit_current` | `A` | pair | kernel-rs/src/fixtures.rs:3392 |
| `motor_current` | `A` | pair | kernel-rs/src/fixtures.rs:3392 |
| `stall_torque` | `N*m` | pair | kernel-rs/src/fixtures.rs:3393 |
| `motor_torque` | `N*m` | pair | kernel-rs/src/fixtures.rs:3393 |
| `gear_ratio` | `1` | pair | kernel-rs/src/fixtures.rs:3393 |
| `motor_stalled` | `1` | pair | kernel-rs/src/fixtures.rs:3432-3444(写槽)+ :2204-2208(manifest 读写集) |

### 2.2 `linear_axis` —— 直线轴接口(41 个量)

沿一根导轨/丝杠的直线运动接口:位置/速度/指令行程/导程,以及**闭环轴**要用的误差项、标定量与工艺量。

| 量名 | 量纲 | 归属 | 出处 |
|---|---|---|---|
| `pos_target` | `m` | member | kernel-rs/src/laser.rs:347(var 声明 m)+ :865(闭环行为读集 member) |
| `cmd_vel` | `m/s` | member | kernel-rs/src/laser.rs:348+ :866 |
| `prog_index` | `1` | member | kernel-rs/src/laser.rs:349(var 无量纲)+ :697(gcode_motion 读集) |
| `max_speed` | `m/s` | member | kernel-rs/src/laser.rs:363+ :698(gcode_motion 读集) |
| `max_accel` | `m/s^2` | member | kernel-rs/src/laser.rs:364+ :699(gcode_motion 读集) |
| `travel` | `m` | member | kernel-rs/src/laser.rs:353+ :882 |
| `lead` | `m` | member | kernel-rs/src/laser.rs:354+ :872;量纲佐证:kernel-rs/src/le_v1.rs:1388(needed_torque = cut_force·lead/2π ⇒ lead 是长度) |
| `steps_per_rev` | `1` | member | kernel-rs/src/laser.rs:355+ :873 |
| `microsteps` | `1` | member | kernel-rs/src/laser.rs:356+ :874 |
| `backlash` | `m` | member | kernel-rs/src/laser.rs:357+ :875 |
| `pitch_err_ppm` | `1` | member | kernel-rs/src/laser.rs:358+ :876;量纲佐证:kernel-rs/src/le_v1.rs:1381(pitch_err = pitch_ppm·1e-6·pos_drive ⇒ ppm 是无量纲比) |
| `thermal_coeff` | `K^-1` | member | kernel-rs/src/laser.rs:359(attr 无量纲)+ :386(23e-6,铝 6063)+ :877;量纲佐证:kernel-rs/src/le_v1.rs:1382(thermal_err = thermal_coeff·ΔT·pos_drive,thermal_err 是 m ⇒ thermal_coeff 是 1/K) |
| `axial_compliance` | `m/N` | member | kernel-rs/src/laser.rs:360+ :878 |
| `cut_force` | `N` | member | kernel-rs/src/laser.rs:361+ :879 |
| `holding_torque` | `N*m` | member | kernel-rs/src/laser.rs:306(0.363)+ :362+ :880;量纲佐证:kernel-rs/src/le_v1.rs:1388-1389(needed_torque = cut_force·lead/2π,与之比较 ⇒ 是力矩) |
| `tilt_coupling` | `m` | member | kernel-rs/src/laser.rs:307-308(『机架倾斜造成的等效侧向位移高度(米)』0.15)+ :366+ :881;量纲佐证:kernel-rs/src/le_v1.rs:1386(tilt_err = coupling·tilt_x,tilt_err 是 m 而 tilt_x 无量纲) |
| `part_role` | `1` | member | kernel-rs/src/laser.rs:352(axis 的 part_role)+ :864 |
| `dir_state` | `1` | pair | kernel-rs/src/laser.rs:543(var 无量纲)+ :860(行为读集 pair)+ :900(写集 pair) |
| `cam_sigma` | `m` | member | kernel-rs/src/laser.rs:415(var 声明 m)+ :871;量纲佐证:kernel-rs/src/le_v1.rs:1406-1410(噪声直接加到位置上) |
| `head_temp` | `K` | member | kernel-rs/src/laser.rs:401+ :867 |
| `ambient_temp` | `K` | member | kernel-rs/src/laser.rs:513(attr 声明 K)+ :870 |
| `tilt_x` | `1` | member | kernel-rs/src/laser.rs:402+ :446(『框架的词表里没有弧度 ⇒ 按无量纲记』)+ :868 |
| `tilt_meas_x` | `1` | member | kernel-rs/src/laser.rs:404+ :869;量纲佐证:kernel-rs/src/le_v1.rs:533(tilt_meas_x = tilt_x + 噪声(σ=proj_sigma,rad)) |
| `pos_act` | `m` | pair | kernel-rs/src/laser.rs:528(var 声明 m)+ :855(行为读集 pair)+ :885(写集 pair) |
| `pos_prev` | `m` | pair | kernel-rs/src/laser.rs:529+ :886 |
| `backlash_err` | `m` | pair | kernel-rs/src/laser.rs:530+ :856+ :887 |
| `pitch_err` | `m` | pair | kernel-rs/src/laser.rs:531+ :888;量纲佐证:kernel-rs/src/le_v1.rs:1381 |
| `thermal_err` | `m` | pair | kernel-rs/src/laser.rs:532+ :889 |
| `defl_err` | `m` | pair | kernel-rs/src/laser.rs:533+ :890;量纲佐证:kernel-rs/src/le_v1.rs:1383(defl_err = compliance·cut_force) |
| `lost_err` | `m` | pair | kernel-rs/src/laser.rs:534+ :891 |
| `tilt_err` | `m` | pair | kernel-rs/src/laser.rs:535+ :892;语义:kernel-rs/src/le_v1.rs:1384-1386 |
| `err_total` | `m` | pair | kernel-rs/src/laser.rs:536+ :893;语义:kernel-rs/src/le_v1.rs:1402 |
| `err_abs` | `m` | pair | kernel-rs/src/laser.rs:537+ :894 |
| `cam_obs` | `m` | pair | kernel-rs/src/laser.rs:538+ :895;语义:kernel-rs/src/le_v1.rs:1410 |
| `cal_corr` | `m` | pair | kernel-rs/src/laser.rs:539+ :896 |
| `cal_new` | `m` | pair | kernel-rs/src/laser.rs:540+ :897 |
| `cal_resid` | `m` | pair | kernel-rs/src/laser.rs:541+ :898 |
| `cal_dist` | `m` | pair | kernel-rs/src/laser.rs:542+ :859+ :899;语义:kernel-rs/src/le_v1.rs:1414 |
| `cal_interval` | `m` | pair | kernel-rs/src/laser.rs:68(0.05 m)+ :861;语义:kernel-rs/src/le_v1.rs:1416-1417 |
| `cal_temp` | `K` | pair | kernel-rs/src/laser.rs:547(var 声明 K)+ :863+ :901 |
| `cal_temp_delta` | `K` | pair | kernel-rs/src/laser.rs:69(2.0)+ :862;语义:kernel-rs/src/le_v1.rs:1417-1419 |

### 2.3 `contact_body` —— 接触体接口(25 个量)

两个贴合零件之间的界面接口:名义间隙/刚度/预紧力/接触状态/摩擦滑移,以及 **Hertz 线接触**与**弹簧**的输入量。

| 量名 | 量纲 | 归属 | 出处 |
|---|---|---|---|
| `nominal_gap` | `m` | pair | kernel-rs/src/fixtures.rs:149-161(gap = nominal + seat,在 pair 目标上读) |
| `seat_shift` | `m` | member | kernel-rs/src/fixtures.rs:157-161(member_offset 读) |
| `stiffness` | `N/m` | member | kernel-rs/src/fixtures.rs:153,162(member_offset 读;force = stiffness·gap) |
| `part_role` | `1` | member | kernel-rs/src/fixtures.rs:118-148(逐字节比对角色文本) |
| `gap` | `m` | pair | kernel-rs/src/fixtures.rs:161-163 |
| `preload_force` | `N` | pair | kernel-rs/src/fixtures.rs:162-166 |
| `contact_limit` | `m` | pair | kernel-rs/src/fixtures.rs:188,217 |
| `contact_state` | `1` | pair | kernel-rs/src/fixtures.rs:218 |
| `contact_area` | `m^2` | pair | kernel-rs/src/fixtures.rs:219(3.14e-4 m²) |
| `normal_force` | `N` | pair | kernel-rs/src/fixtures.rs:220 |
| `target_friction` | `1` | pair | kernel-rs/src/fixtures.rs:264-272 |
| `friction_coeff` | `1` | pair | kernel-rs/src/fixtures.rs:272-274 |
| `slip` | `m` | pair | kernel-rs/src/fixtures.rs:274(slip + 1.0e-6 每次) |
| `contact_force` | `N` | pair | kernel-rs/src/models/contact_stiffness.rs:8-11(口径公式)+ :78-116(求解函数:δ = 2F/(πE′L),k = F/δ) |
| `contact_length` | `m` | pair | kernel-rs/src/models/contact_stiffness.rs:60,89(b = √(4FR′/(πE′L))) |
| `curvature_a` | `m^-1` | pair | kernel-rs/src/models/contact_stiffness.rs:8(1/R′ = 1/R₁ + 1/R₂) |
| `curvature_b` | `m^-1` | pair | kernel-rs/src/models/contact_stiffness.rs:8 |
| `modulus_a` | `Pa` | pair | kernel-rs/src/models/contact_stiffness.rs:9(1/E′ = (1−ν₁²)/E₁ + (1−ν₂²)/E₂) |
| `modulus_b` | `Pa` | pair | kernel-rs/src/models/contact_stiffness.rs:9 |
| `poisson_a` | `1` | pair | kernel-rs/src/models/contact_stiffness.rs:9 |
| `poisson_b` | `1` | pair | kernel-rs/src/models/contact_stiffness.rs:9 |
| `spring_len` | `m` | pair | kernel-rs/src/fixtures.rs:3251-3270 |
| `free_len` | `m` | pair | kernel-rs/src/fixtures.rs:3255-3272 |
| `spring_k` | `N/m` | pair | kernel-rs/src/fixtures.rs:3242,3259-3290 |
| `spring_force` | `N` | pair | kernel-rs/src/fixtures.rs:3290 |

### 2.4 `heat_source` —— 热源接口(12 个量)

向结构注入热量的接口:输入功率/占空比/热阻/时间常数,输出温升与光束功率,并驱动机架热倾斜。

| 量名 | 量纲 | 归属 | 出处 |
|---|---|---|---|
| `laser_power` | `W` | member | kernel-rs/src/laser.rs:410(attr 声明 W)+ :511 |
| `beam_power` | `W` | member | kernel-rs/src/laser.rs:406(var 声明 W) |
| `duty` | `1` | member | kernel-rs/src/laser.rs:411(attr 无量纲)+ :512 |
| `thermal_res` | `K/W` | member | kernel-rs/src/laser.rs:293-294(1.5 K/W,20 W ⇒ 稳态温升 ≈ 30 K)+ :514 |
| `thermal_tau` | `s` | member | kernel-rs/src/laser.rs:515(attr 声明 s)+ :295(30.0) |
| `ambient_temp` | `K` | member | kernel-rs/src/laser.rs:513(attr 声明 K) |
| `head_temp` | `K` | member | kernel-rs/src/laser.rs:401(var 声明 K) |
| `derate_start` | `K` | member | kernel-rs/src/laser.rs:419(attr 声明 K,335 K) |
| `derate_span` | `K` | member | kernel-rs/src/laser.rs:420(attr 声明 K,30 K) |
| `tilt_coef` | `K^-1` | member | kernel-rs/src/laser.rs:280-282(30 K ⇒ 0.9 mrad)+ :516;语义:kernel-rs/src/le_v1.rs:465,506(tilt = coef·(T−T∞)) |
| `tilt_x` | `1` | member | kernel-rs/src/laser.rs:402+ :446;语义:kernel-rs/src/le_v1.rs:506-511 |
| `tilt_y` | `1` | member | kernel-rs/src/laser.rs:403+ :446;语义:kernel-rs/src/le_v1.rs:506-511 |

---

### 2.5 `engrave_head` —— 激光加工头接口(11 个量 · 2026-12-12 新增)

激光加工头/工件组合的**加工接口**:光束功率、材料吸收率、进给速度、光斑直径、板厚与两档能量阈值
⇒ 材料响应(能量密度/刻深/切缝)。**本轮目的:闭合挂接缺口 ⑩** —— 让 `law.material_energy@1.0`
能被自动挂接(task-53)。量名与 `law.material_energy@1.0` 的 reads/writes **逐字一致**
(`tools/validate/check_interfaces.py` C3/C4 反向检查的硬要求);量纲按
`kernel-rs/src/laser.rs` 的属性/变量声明逐字取(同一套 units.rs 口径)。

| 量 | 量纲 | 归属 | 读/写 | 出处 |
|---|---|---|---|---|
| `beam_power` | W | member | 读 | kernel-rs/src/laser.rs:406(var 声明 W);与 `heat_source` 共有,量纲一致(C6 口径) |
| `absorbance` | 1 | member | 读 | kernel-rs/src/laser.rs:486(attr 无量纲) |
| `feed_rate` | m/s | member | 读 | kernel-rs/src/laser.rs:417(attr 声明 m/s) |
| `beam_dia` | m | member | 读 | kernel-rs/src/laser.rs:414(attr 声明 m) |
| `thickness` | m | member | 读 | kernel-rs/src/laser.rs:488(attr 声明 m) |
| `engrave_energy` | J/m^2 | member | 读 | kernel-rs/src/laser.rs:489(attr 声明 J/m^2) |
| `cut_energy` | J/m^2 | member | 读 | kernel-rs/src/laser.rs:490(attr 声明 J/m^2) |
| `kerf_factor` | 1 | member | 读 | kernel-rs/src/laser.rs:491(attr 无量纲) |
| `energy_density` | J/m^2 | member | 写 | kernel-rs/src/laser.rs:610(写槽声明 J/m^2) |
| `mark_depth` | m | member | 写 | kernel-rs/src/laser.rs:613(写槽声明 m) |
| `kerf` | m | member | 写 | kernel-rs/src/laser.rs:612(写槽声明 m) |

## 3 · 样板条目与它们的**接口需求**(12 条)

绑定表在 [`../../../models/interfaces.json`](../../../models/interfaces.json);下表是**人读版**。

| 类型 | 条目 `id@version` | 条目 scope | **接口需求**(零件要提供什么) | 出处 |
|---|---|---|---|---|
| `rotary_axis` | `gear.rotary_drive@1.0` | member | 提供 `theta`(rad)、`omega`(rad/s);条目写回 `theta` | kernel-rs/src/models/gear_mesh.rs:237 |
| `rotary_axis` | `mech.motor@1.0` | pair | 提供 `motor_omega`/`motor_voltage`/`motor_kv`/`motor_r`/`gear_ratio`/`limit_current`/`stall_torque`;写回 `motor_torque`/`motor_current`/`motor_omega_actual`/`motor_stalled` | kernel-rs/src/fixtures.rs:3391-3394, :3402-3444 |
| `linear_axis` | `le.gcode_motion@1.0` | member | 提供 `pos_target`/`cmd_vel`/`prog_index`;读 `max_speed`/`max_accel`/`lead`/`steps_per_rev`/`microsteps`/`travel` | kernel-rs/src/laser.rs:693-709 |
| `linear_axis` | `le.axis_closed_loop@1.0` | pair | 提供轴位置与全部误差/标定/观测量(`pos_act`…`cal_temp_delta`);另需上下文量 `head_temp`/`tilt_x`/`tilt_meas_x`/`ambient_temp`/`cam_sigma`/`part_role` | kernel-rs/src/laser.rs:853-902 |
| `contact_body` | `asm.preload@1.0` | pair | 零件对提供 `nominal_gap`;两个成员各提供 `stiffness` 与 `seat_shift`;写回 `gap` 与 `preload_force` | kernel-rs/src/fixtures.rs:99-171 |
| `contact_body` | `asm.contact_eval@1.0` | pair | 零件对提供 `gap`/`preload_force`/`contact_limit`;写回 `contact_state`/`contact_area`/`normal_force` | kernel-rs/src/fixtures.rs:173-230 |
| `contact_body` | `asm.friction@1.0` | pair | 零件对提供 `contact_state`/`target_friction`/`slip`;写回 `friction_coeff`/`slip` | kernel-rs/src/fixtures.rs:232-281 |
| `contact_body` | `contact.stiffness@1.0`(kind=primitive) | pair | 零件对提供 `contact_force`/`contact_length`/`curvature_a`/`curvature_b`/`modulus_a`/`poisson_a`/`modulus_b`/`poisson_b` | kernel-rs/src/models/contact_stiffness.rs:78-116 |
| `contact_body` | `mech.spring@1.0` | pair | 零件对提供 `spring_len`/`free_len`/`spring_k`;写回 `spring_force` | kernel-rs/src/fixtures.rs:3245-3296 |
| `heat_source` | `le.laser_heat@1.0` | member | 提供 `laser_power`/`duty`/`thermal_res`/`thermal_tau`/`ambient_temp`/`derate_start`/`derate_span`;写回 `head_temp`/`beam_power` | kernel-rs/src/laser.rs:508-518 |
| `heat_source` | `le.gantry_tilt@1.0` | member | 提供 `head_temp`/`ambient_temp`/`tilt_coef`;写回 `tilt_x`/`tilt_y` | kernel-rs/src/le_v1.rs:459-515 |
| `engrave_head` | `law.material_energy@1.0` | member | 提供 `beam_power`(W)/`absorbance`(1)/`feed_rate`(m/s)/`beam_dia`(m)/`thickness`(m)/`engrave_energy`(J/m²)/`cut_energy`(J/m²)/`kerf_factor`(1);写回 `energy_density`(J/m²)/`mark_depth`(m)/`kerf`(m)。★ 2026-12-12 新增,闭合缺口 ⑩(task-53) | kernel-rs/src/fixtures.rs(law.material_energy 读/写集)+ kernel-rs/src/laser.rs:406-491,610-613 |

★ **接口需求是"双向"的**:上表右列是**条目**要的量;类型量表(§2)保证这些量**都有名字、都有量纲**、
⇒ 零件只要按类型把量声明齐,这个条目就自动可挂。

---

## 4 · 怎么用它写一个零件

### 4.1 零件声明(**已实现** —— 2026-12-12 装载期执行挂接)

```jsonc
{
  "members": [
    {
      "id": "spindle",
      "type": "rotary_axis",              // ★ 显式声明类型(成员级字段;不做自动推断,见 §5)
      "vars": {                            // ★ 这个零件暴露的量(名字必须来自类型量表)
        "theta":            { "value": 0.0, "dim": "1"   },  // 转角(rad ⇒ 无量纲)
        "omega":            { "value": 1.5, "dim": "s^-1" }   // 角速度(rad/s)
      },
      "attrs": {
        "part_role": "spindle"
      }
    }
  ]
}
```

> ★ **为什么是"成员级 `type`"而不是 `attrs.type`**:`attrs` 是**开放的属性命名空间** ——
> 仓库里**已经有**成员用它记别的东西(`apps/telehand/space/telehand.json` 的三个相机成员写的是
> `attrs.type = "rgb"`,那是**相机类型**,不是零件接口类型)⇒ 占用 `attrs.type` 会**破坏既有空间**
> ⇒ 声明只用**成员级 `"type"` 字段**(实测:占用 `attrs.type` 会让 telehand 空间装载失败)。

### 4.2 按类型自动挂接(**已实现**)

```
成员声明 type = "rotary_axis"
        │
        ▼  查绑定表(models/interfaces.json · 内核侧孪生 kernel-rs/src/interfaces/mod.rs::BINDINGS)
挂上  gear.rotary_drive@1.0   (scope=member)
      mech.motor@1.0           (scope=pair)
        │
        ▼  每个被挂上的条目,它的 reads/writes 必须逐个落在 rotary_axis 的量表里
     gear.rotary_drive: 读 theta ✓ omega ✓            写 theta ✓
     mech.motor:       读 motor_omega ✓ motor_voltage ✓ motor_kv ✓ motor_r ✓
                       gear_ratio ✓ limit_current ✓ stall_torque ✓
                       写 motor_torque ✓ motor_current ✓ motor_omega_actual ✓ motor_stalled ✓
        │
        ▼  不满足 ⇒ 装载期**当场报红**(不是运行时才发现)
[ATTACH_INTERFACE_INCOMPLETE] 成员 spindle 声明了类型 rotary_axis,但没有声明量 omega@member
                              ⇒ 条目 gear.rotary_drive@1.0 的接口需求不满足
```

### 4.3 零件侧要多做什么(接口需求的兑现)

| 零件声明 `type=rotary_axis` 时 | 后果 |
|---|---|
| 只声明 `theta`/`omega` | `gear.rotary_drive` **可挂**;`mech.motor` **挂不上**(它要的 7 个电机量没声明)⇒ 报红 `ATTACH_INTERFACE_INCOMPLETE` / `ATTACH_NO_TARGET_PAIR` |
| 再补上 `motor_omega`/`motor_voltage`/… 11 个电机量(挂在**成员对**上) | `mech.motor` 也**可挂** ⇒ 这就是「设计一个零件就能调用物理库」 |

★ **一句话**:类型是**接口面**的声明,库条目是**能力**的声明;两者一交,可用能力就是**交集**,而且**交不满就报红**。

---

## 4A · **装载期执行挂接**(2026-12-12 已接线 · 本节是**已实现行为**,不是示意)

> ★ **一句话**:上面 §4.2 的流程**现在真的在装载期执行** —— 零件声明类型 ⇒ 装载器**自动生成函数声明**
> ⇒ 与手写函数合并 ⇒ 冲突当场报红。**不改扩展 C ABI / 不改三动作与装载两阶段的既有语义**:
> 挂接只是**装载期多生成几条函数声明**,运行期调用协议一字未动。

### 4A.1 数据流(四步)

| 步 | 在哪儿 | 做什么 |
|---|---|---|
| ① **读声明** | `kernel-rs/src/loader.rs` · `Loader::load` | 扫成员的**成员级 `type`** 字段;类型 id 必须在接口表里(否则 `UNKNOWN_PART_TYPE`)。★ **三种写法**(ADR-0060):`"rotary_axis"` / `["rotary_axis","heat_source"]` / `{"rotary_axis":["gear.rotary_drive@1.0"]}` ⇒ 分别是**一个类型**、**多个类型**、**只承诺部分条目** |
| ② **查表** | `kernel-rs/src/interfaces/mod.rs::BINDINGS` | 类型 → 可用库条目 `id@version`(这是 `models/interfaces.json` 的 **Rust 常量孪生**;两处一致性由机检 **C1c** 核对) |
| ③ **生成声明** | `loader.rs::attach_functions` | 到库清单(`kernel-rs/src/fixtures.rs::library_manifest()`)取该条目的**作用域 / 读集 / 写集**;**归属模式**取自**类型量表** ⇒ 生成一条函数声明:<br>· id = `attach.<条目 id>.<类型 id>`(例 `attach.gear.rotary_drive.rotary_axis`)<br>· 成员级条目 ⇒ `scope.kind = member` + 谓词 `in_group "attach:<类型>.<条目 id>"`(挂接时给**承诺了该条目**的成员加一个组 ⇒ 只作用在承诺者上;★ 分组名带条目 id 是 ADR-0060 的决定 ⇒ 同类型里承诺不同条目的成员互不串味)<br>· 对级条目 ⇒ `scope.kind = pair` + 谓词 `and(ne null <每个对级读量>)`(=「**拥有这些量**的成员对才是作用对象」)<br>· ★ **没人承诺的条目 ⇒ 不生成函数**(不生成"空挂接") |
| ④ **合并 + 查冲突** | `loader.rs::load` | 生成的函数**追加进同一张 `functions` 表** ⇒ 依赖图 / 写者唯一 / 层冲突的**既有检查照常跑在合并后的表上** |

### 4A.2 冲突怎么判(**两条硬边界照常生效**,ADR-0057)

| 冲突 | 判据 | 结果 |
|---|---|---|
| **写集重叠** | 生成的函数与**手写**函数写同一个 `量@归属` | 🔴 `DUPLICATE_WRITER`(消息**点名是哪个已有函数**):<br>`自动挂接的函数(attach.gear.rotary_drive.rotary_axis · 类型 rotary_axis)与空间里手写的函数 manual_drive 写同一个量 theta@member` |
| **依赖成环** | 合并后的依赖图有环 | 🔴 `DEPENDENCY_CYCLE`(既有码;依赖图建在**合并后**的表上 ⇒ 挂接**不绕过**这条) |
| **写集不相交** | —— | ✅ **允许共存**(ADR-0057 形态 A) |

### 4A.3 怎么关(默认**不改变现有任何空间**)

| 开关 | 效果 |
|---|---|
| **不写 `type`** | 该成员**不挂任何东西** ⇒ ★ **现有四个 app 的空间全部不写 `type` ⇒ 行为逐字节不变**(实测见 §6A) |
| `"settings": {"auto_attach": false}` | **整个空间**关掉挂接(一条函数都不生成) |
| `"settings": {"auto_attach": true}` | 开着(默认)—— 但**仍然只对声明了类型的成员生效** |

### 4A.4 判据(缺一即红 —— **不做"静默少挂"**)

| 情形 | 错误码 | 说明 |
|---|---|---|
| 类型 id 不在接口表里 | `UNKNOWN_PART_TYPE` | 点名成员与类型,并列出全部已知类型 |
| 绑定表里的条目不在库清单里 / 不是函数 | `ATTACH_ENTRY_MISSING` / `ATTACH_ENTRY_KIND` | — |
| **成员级**条目:声明该类型的成员没声明它要的量 | `ATTACH_INTERFACE_INCOMPLETE` | 点名**缺哪个量**、在**哪个成员**上 |
| **对级**条目:空间里没有满足接口需求的成员对 | `ATTACH_NO_TARGET_PAIR` | 点名缺哪个量、在哪一对上 |
| 与手写函数写集重叠 | `DUPLICATE_WRITER` | 点名是哪个已有函数 |

### 4A.5 样例(可跑)

`apps/laser-engraver/demos/auto-attach-engrave-head.json`(2026-12-12 · task-53)—— 一个**只声明类型**
`engrave_head` 的成员(8 个输入量在 `attrs`、3 个输出量在 `vars`,`functions` 段是空的)⇒
装载期自动挂接 `law.material_energy@1.0`。实测(重建内核后):
`provenance.extensions = [{"id":"law.material_energy","version":"1.0"}]`,`status=normal`;
过时二进制(类型表只有 4 类型)对同一请求报 `UNKNOWN_PART_TYPE` ⇒ **装载器真的在查这张表**。

`apps/laser-engraver/demos/auto-attach-axis.json` —— 一个**只声明类型**的 `spindle` 成员
(`theta` 变量 + `omega` 属性)+ 一个电机成员对(11 个电机量)⇒ **`functions` 段是空的**。

| | 装载后 |
|---|---|
| **挂接前**(`settings.auto_attach = false`) | 函数表:**0 条** ⇒ 没有物理 |
| **挂接后**(默认) | 函数表:**2 条** ⇒ `attach.gear.rotary_drive.rotary_axis`(member)+ `attach.mech.motor.rotary_axis`(pair) |

跑起来(0.1 s 一步,轴 1.5 rad/s,电机 3 V / 0.5 Ω / kv 0.1 / 限流 5 A / 堵转 0.4 N·m / 减速比 5):

```
状态:normal  时刻:0.5  步:5     退出码:0
provenance.extensions = [{"id":"gear.rotary_drive","version":"1.0"},{"id":"mech.motor","version":"1.0"}]
theta: 0.15 → 0.30 → …            (θ ← θ + ω·dt,gear.rotary_drive)
motor_current = 4.0 A             (I = (V − e)/R = (3 − 0.1·10)/0.5)
motor_omega_actual = 10.0 rad/s   (= 指令转速 ✓)
motor_torque = 1.6 N·m            (= stall·(I/limit)·gear = 0.4·(4/5)·5)
motor_stalled = 0                 (未限流)
```

---


## 5 · **明确不支持**的部分(边界)

| 不做 | 为什么 | 证据 |
|---|---|---|
| **不做类型自动推断** | 从量名猜类型 = 把"命名巧合"从隐式变成显式假象 ⇒ 猜错时零件会**静默**挂上错的物理。**必须显式声明** | 本层 `type` 字段无默认值;缺 `type` 的成员**不挂任何条目**(而不是"猜一个") |
| **不做数量/拓扑推理** | 「我有 3 个接触面 ⇒ 自动挂 3 份接触物理」需要知道**哪 3 个**、怎么配对 ⇒ 那是拓扑推理,不是接口声明。本层只回答"**这个成员/成员对**能不能用某条目" | 绑定表是 `类型 → 条目`,**没有实例级映射** |
| **不做量的自动改名/别名** | 别名 = 又一层命名映射,正是本层要消灭的东西 | 量表里只有**标准量名** |
| **不改扩展 C ABI** | 条目的注册面、槽位语义、读写集声明一字未动 | ADR-0055 决策 3 |
| **不改装载两阶段的既有语义** | 挂接是**装载期多生成几条函数声明** ⇒ 两阶段(装载 / 运行)的分工、运行期调用协议、三动作**一字未动** | ADR-0055 决策 3 · 本轮实现 |
| **不新增系统概念** | 「类型」「接口」是**数据词汇**,不是运行机制 | ADR-0055 决策 3 |
| **不改 `models/catalog.json`** | 它是 Lead 的共享文件(ADR-0054 的目录真源) | 本层只**读**它(两条原语 ABI 化的 catalog 改动见 §7.1) |
| **不把 `unit` 登记字段当真源** | catalog 的 `unit` 是**人工登记**(model-library.md §2 明说「登记判定不是源码事实」)⇒ 本层只用它做**观察**(C8,WARN 级) | §6 C8 |
| **不占用 `attrs.type`** | `attrs` 是开放的属性命名空间(仓库里已有 `attrs.type = "rgb"` 的相机成员)⇒ 声明只用**成员级 `type`** | §4.1 |

---

## 6 · 机检:`tools/validate/check_interfaces.py`

### 6.1 检查项(每条都比**两处**,不是自己跟自己比)

| # | 检查 | 比哪两处 | 红了意味着 |
|---|---|---|---|
| **C1** | 类型定义合法 | `interfaces.json` ↔ **`kernel-rs/src/units.rs`** 的单位表 | 量名非法/重复 · 量纲按 `units.rs` 口径解析不了 · 归属不在 {member,pair} · 空壳量表 |
| **C1b** | 两处副本一致 | `interfaces.json` ↔ `kernel-rs/src/interfaces/mod.rs` | 改了 JSON 忘了改 Rust(或反之)⇒ 类型定义会漂 |
| **C1c** ★ | **绑定表两处副本一致** | `models/interfaces.json` ↔ `mod.rs::BINDINGS` | 改了绑定表忘了改 Rust 孪生 ⇒ **装载器挂的与文档说的不是一回事** |
| **C2** | 引用存在性 | `models/interfaces.json` ↔ **`models/catalog.json`** | 绑定了不存在的 `id@version` |
| **C3** | 覆盖度 | `models/interfaces.json` 内部(类型 ↔ 条目)+ ↔ catalog | 空壳类型(没条目)· 声明了却挂不到任何类型的条目 |
| **C4 ★** | **反向检查(接口需求)** | 类型量表 ↔ **catalog 条目的 `reads`/`writes`** | 条目被声明为某类型可用,但它要的量不在该类型的量表里 ⇒ **接口不成立** |
| **C5** | 归属自洽 | 类型量表的归属 ↔ catalog 的 `scope` | member 条目写 pair 归属的量 |
| **C6** | 跨类型量纲一致 | 类型 A ↔ 类型 B | 同一个量名在两个类型里量纲不一样 |
| **C7** | 可交付性 | 绑定表 ↔ catalog 的 `supported` | 把不可交付条目(ADR-0054 决策 4)挂进接口面 |
| **C8** | (WARN)登记面观察 | catalog 的 `unit` ↔ 类型量表的量纲 | 登记的主输出单位与类型量表对不上(**见 §7 缺口 ①**) |
| **C9 ★** | **空间级:挂接可行** | 空间定义 ↔ 类型量表 + 绑定表 + catalog | 空间里声明了类型的成员 ⇒ 它自动挂接的条目**必须存在**、且**接口需求**(实例级)必须满足 |
| **C10 ★** | **空间级:挂接冲突** | 空间定义 ↔ 装载器 | 自动挂上的函数与**手写**函数**写集重叠** ⇒ 报 `DUPLICATE_WRITER`(与装载器**同码同因**) |

★ **C9/C10 是装载器的机检镜像**:它们在 Python 里重算一遍挂接(声明 → 绑定表 → 条目 → 作用域/读写集 → 归属)⇒
**能提前于装载期**把"这个空间挂不上 / 会撞车"指出来 ⇒ 装载器与机检**两头红**。

★ **C1 的量纲口径不是硬编码的**:机检**从 `kernel-rs/src/units.rs` 里正则提取**
`BASE_UNITS` / `DERIVED_UNITS` / `PREFIXES` 三张表 ⇒ **不会与源码漂**;
机检里的 Python 解析器是 `Dimension::parse` 的**逐字移植**,并由 `--selftest` 用
**真跑 Rust 得到的 24 条期望值 + 7 条应拒值**逐条对拍(见 §6.3 第 0 项)。

### 6.2 正向运行(退出码 0)

```console
$ python3 tools/validate/check_interfaces.py
[INFO] 覆盖度:类型 4 个 · 挂接条目 11 条 · catalog 里 supported 且未挂接的条目 51 条(未挂接 ≠ 错)
[INFO] 挂接:空间 apps/laser-engraver/demos/auto-attach-axis.json 的类型 rotary_axis ⇒ attach.gear.rotary_drive.rotary_axis(读 2 量 · 写 1 量)
[INFO] 挂接:空间 apps/laser-engraver/demos/auto-attach-axis.json 的类型 rotary_axis ⇒ attach.mech.motor.rotary_axis(读 7 量 · 写 4 量)
[INFO] 空间级挂接:共 2 条自动挂接的函数(声明了类型的成员才有)
[PASS] 类型定义合法:量名唯一 · 量纲按 units.rs 口径可解析 · 归属合法
[PASS] 两处副本一致:kernel-rs/src/interfaces/interfaces.json ⇄ mod.rs
[PASS] 绑定表两处副本一致:models/interfaces.json ⇄ Rust BINDINGS(C1c)
[PASS] 绑定表引用:全部条目存在于 models/catalog.json
[PASS] 覆盖度:每个类型都有条目,每个被引用条目都属于类型
[PASS] 反向检查:条目 reads/writes 的量名都在该类型的量表里
[PASS] 空间级:声明了类型的成员 ⇒ 挂接条目存在且接口需求满足(C9)
[PASS] 空间级:挂接函数与手写函数无写集重叠(C10)
== check_interfaces: 0 项失败
$ echo $?
0
```

### 6.3 负向测试(**每个都红,红在预期的检查项上**)

```console
$ python3 tools/validate/check_interfaces.py --selftest
== selftest:自证检查本身有效
[PASS] 量纲口径移植:与 Rust 真值逐条一致(24 条 + 7 条应拒) ⇒ 变红于 GOLDEN
[PASS] 负向①:把 pos_target 的量纲改成不可解析的 banana ⇒ 变红于 C1
[PASS] 负向②:把 theta 的量纲改成 N(可解析,但两处副本不一致) ⇒ 变红于 C1b
[PASS] 负向③:把 heat_source 的条目删光(类型变空壳) ⇒ 变红于 C3
[PASS] 负向③b:把 cmd_vel 的量纲写成空串 ⇒ 变红于 C1
[PASS] 负向④:引用不存在的版本 gear.rotary_drive@9.9 ⇒ 变红于 C2
[PASS] 负向⑤:引用不存在的条目 mech.no_such_spring@1.0 ⇒ 变红于 C2
[PASS] 负向⑥:从 catalog.json 里删掉 mech.spring ⇒ 变红于 C2
[PASS] 负向⑦:把 le.axis_closed_loop 挂到 contact_body(它的量不在该类型量表里) ⇒ 变红于 C4
[PASS] 负向⑧:顶层声明 mech.finger_pad 但不挂到任何类型 ⇒ 变红于 C3
[PASS] 负向⑨:把 mech.spring 改成 supported=false 还挂接 ⇒ 变红于 C7
[PASS] 负向⑩:member 条目 asm.seat_shift 写 pair 归属的量 seat_shift ⇒ 变红于 C5
[PASS] 负向⑪:改 Rust BINDINGS 孪生(绑定表两处副本不一致) ⇒ 变红于 C1c
[PASS] 负向⑫:删掉样例空间 spindle 的 omega(接口需求不满足) ⇒ 变红于 C9
[PASS] 负向⑬:样例空间里手写一条也写 theta@member 的函数(与挂接撞车) ⇒ 变红于 C10
== selftest: 15/15 项通过
$ echo $?
0
```

★ **`--selftest` 的做法**:把输入文件(类型定义两处副本 + 绑定表两处副本 + catalog + **全部空间定义**)复制到临时目录
⇒ 施加一处**人为变异** ⇒ 重跑全部检查
⇒ **必须**出现非零退出、且错误信息里**必须**含预期的检查项前缀(`C1`/`C1b`/`C1c`/`C2`/`C3`/`C4`/`C5`/`C7`/`C9`/`C10`)。
⇒ **检查本身的有效性是被证出来的,不是被声称的**。

### 6.4 端到端负向(真改文件 → 真跑命令 → 真退出码 1)

| 变异 | 输出摘要 | 退出码 |
|---|---|---|
| 改量纲(`theta`: `1` → `N`,只改 JSON 一处) | `[FAIL] C1b · 类型 rotary_axis 的量表两处不一致(仅 JSON:[('theta','N','member')] · 仅 Rust:[('theta','1','member')])` | 1 |
| 改量纲(`pos_target`: `m` → `banana`) | `[FAIL] C1 · 类型 linear_axis 的量 pos_target 的量纲 'banana' 无法按 units.rs 口径解析: 未知单位 "banana"` + `[FAIL] C1b · …两处不一致…` | 1 |
| 删条目(把 `heat_source` 的条目删光) | `[FAIL] C3 · 类型 heat_source 一个条目都没有(空壳类型)` | 1 |
| 引用不存在的条目(`mech.spring@1.0` → `mech.no_such_spring@1.0`) | `[FAIL] C2 · 绑定表引用的条目 mech.no_such_spring@1.0 在 models/catalog.json 里不存在` | 1 |
| 从 catalog 里删掉被引用的条目 | `[FAIL] C2 · 绑定表引用的条目 mech.spring@1.0 在 models/catalog.json 里不存在` | 1 |
| 反向检查(把 `le.axis_closed_loop` 挂到 `contact_body`) | `[FAIL] C4 · 条目 le.axis_closed_loop@1.0 被声明为 contact_body 可用,但它的量名 'pos_act' 不在该类型的量表里`(共 38 条同类) | 1 |
| ★ **删掉样例空间 `spindle` 的 `omega`** | `[FAIL] C9 · 空间 apps/laser-engraver/demos/auto-attach-axis.json:类型 rotary_axis 的条目 gear.rotary_drive@1.0 的接口需求不满足:omega@member(成员 spindle 没声明)` | 1 |
| ★ **样例空间里手写一条也写 `theta@member` 的函数** | `[FAIL] C10 · 空间 apps/laser-engraver/demos/auto-attach-axis.json:自动挂接的函数 attach.gear.rotary_drive.rotary_axis 与手写函数 manual_drive 写同一个量 theta@member ⇒ DUPLICATE_WRITER(写者唯一)` | 1 |
| ★ **改 Rust `BINDINGS` 孪生** | `[FAIL] C1c · 绑定表两处不一致(仅 models/interfaces.json:[…] · 仅 Rust BINDINGS:[…])` | 1 |

★ **装载器与机检**对同一件事**同码同因**:C9/C10 报红 ⇒ 装载期也报红
(`ATTACH_INTERFACE_INCOMPLETE` / `DUPLICATE_WRITER`)⇒ 两头堵,不是只堵一头。

### 6.5 Rust 侧自测(在 crate 内)

```console
$ cargo test --release --manifest-path kernel-rs/Cargo.toml
   …(内核全部单测 + 挂接的 6 个新测试:样例挂上 / 开关关掉 / 冲突报红 / 接口缺量报红 / 未知类型报红 / 现有空间逐字段不变)
```

★ **独立编译**(不依赖 crate 接线)仍然可用:
`rustc --edition 2021 --crate-type lib kernel-rs/src/interfaces/mod.rs -o /tmp/libinterfaces.rlib`。

### 6.6 仓库既有门禁的状态(**开工前 vs 本层之后**,实测)

```console
# 开工前(把本层的 5 个文件挪走再跑):
$ python3 docs/design/selfcheck.py
398/399 通过 —— 1 项失败
  [FAIL] ★ 数字口径表:源码 #[test] 点 = 实测(68)   表里应写 **68**      ← ★ 这一格本来就漂(表里写 60)

# 本层之后:
$ python3 docs/design/selfcheck.py
396/400 通过 —— 4 项失败
  [FAIL] 每篇 ADR 都在索引里                     缺: ['0055-part-interfaces.md']   ← 登记项(Lead 补一行)
  [FAIL] 文档地图登记了 design/ 下的每个 .md       漏登记: ['model-library/part-interfaces.md']  ← 登记项(Lead 补一行)
  [FAIL] ★ 数字口径表:源码 #[test] 点 = 实测(73)  表里应写 **73**        ← 本层加了 5 个 #[test] ⇒ 实测 68 → 73(表里本该写 73)
  [FAIL] overview.md 记录的自检项数与实际一致(400)                      ← 项数 +1(多了一篇 ADR)⇒ 改成 **400/400 通过**
```

★ **本层没有弄红任何一条既有检查**:前两条是**新文件没被登记**(登记动作在 Lead 的共享文件里),
第三条那一格**开工前就是红的**(表里 60 / 实测 68),第四条是**项数 +1**。
⇒ 补完 §7.1 的第 4–7 项,自检回到开工前水平。

★ 本层的机检**不依赖** `docs/design/selfcheck.py`,也不改它 ⇒ **不碰门禁脚本**。

### 6A · ★ **现有空间"逐字节不变"的实测证据**(2026-12-12)

> **验收硬标准**:挂接**不得**改变任何现有空间的行为。证据不是"声称",是**内核里的断言**。

`kernel-rs/src/loader.rs` 的测试 `existing_spaces_are_byte_for_byte_unchanged_by_the_attach`:
对仓库里**全部 8 个空间定义**(四个 app)各做两遍装载 —— **挂着** 与 **关掉**(`settings.auto_attach: false`)——
然后**逐字段**比(成员 · 分组 · 量 · 量纲 · 归属 · 函数(实现/作用域/读集/写集)· 判据):

```console
$ cargo test --release --manifest-path kernel-rs/Cargo.toml --lib loader
test loader::tests::existing_spaces_are_byte_for_byte_unchanged_by_the_attach ... ok
test loader::tests::the_sample_space_gets_its_physics_attached ... ok
test loader::tests::auto_attach_can_be_switched_off ... ok
test loader::tests::attach_conflicting_with_a_handwritten_function_is_red ... ok
test loader::tests::incomplete_interface_is_red ... ok
test loader::tests::unknown_part_type_is_red ... ok
test result: ok. 15 passed; 0 failed; …
```

★ **顺带查出来的一件事实(诚实记账)**:`apps/coffee-switch-actuator/space/cs-actuator.json`
**本来就装不上**(`supply` 读 `avg_current@pair`,而空间里只声明了 `avg_current@member`)
⇒ 挂接**开着与关着报的是同一个错、同一个原因** ⇒ 挂接**没有**引入这个缺陷,也**没有**掩盖它
(测试对"两边都失败"的情形断言的是**错误码与原因逐字相同**)。

★ **为什么现有空间不受影响**:现有空间**一个成员都没写 `"type"`** ⇒ 挂接**没有触发点**;
挂接还额外加了一道**开关**(`settings.auto_attach: false`)⇒ 想要"绝对零影响"可以整个关掉。

---

## 7 · 接线点(Lead 的活)与诚实缺口

### 7.1 需要 Lead 接线的地方

| # | 接线点 | 现状 | 建议 |
|---|---|---|---|
| 1 | `kernel-rs/src/lib.rs` 加 `pub mod interfaces;` | ✅ **已接**(Lead 已加) | —— |
| 2 | `models/catalog.json` 的条目怎么"带类型" | 本层用**旁挂表** `models/interfaces.json` ⇒ **不改 catalog** | 两种走法见 §7.2 |
| 3 | 装载器怎么用这张表 | ✅ **已实现**(§4A) | —— |
| 4 | `docs/adr/README.md` 的 ADR 索引 | **未加**(不在本层写作用域) | 补一行 0055 |
| 5 | `docs/design/README.md` §2 文档地图 | **未加**(不在本层写作用域) | 补一行指向本文(`model-library/part-interfaces.md`) |
| 6 | `docs/design/README.md` §3.1 数字口径表 | 表里写「源码 `#[test]` 点 = **125**」;**本轮挂接加了 10 个 `#[test]`**(装载器 6 个 + 接口层 4 个)⇒ 实测正好 **125** ⇒ **这一格现在是绿的**(`selfcheck.py` 404/404 通过) | **不用改**(第一层那轮写的"60 → 73"已过时;实测口径见 selfcheck) |
| 7 | `docs/design/overview.md` 的自检项数 | 写着 `**399/399 通过**`;加了本层的 ADR 后**项数 +1 ⇒ 400** | 改成 `**400/400 通过**` |
| 8 | ★ **`models/catalog.json` 的两条原语**(2026-12-12 新增) | `contact.stiffness` / `law.material_energy` 在 `kernel-rs/src/fixtures.rs` 里已**注册进清单与注册表**(`kind=function`),但 catalog 侧仍写 `kind=primitive` ⇒ `tools/model_catalog.py --validate` 与 `tools/validate/check_library_truth.py` **暂时红**(7 + 14 处漂移) | **Lead 打上 §7.1.1 的补丁**(逐字给出)⇒ 两项立刻恢复绿(实测已验证:补丁后 `--validate` 0 项失败) |

★ **第 4–7 项都是"登记"动作,不改任何机制**。
★ **第 8 项是本轮唯一的"待 Lead 接线"**(共享文件 ⇒ 本层只给补丁,不改)。

#### 7.1.1 catalog 补丁(Lead 逐字照抄即可 —— 已实测验证)

`models/catalog.json` 里两条条目的字段改成下面这样(其余字段一字不动):

```jsonc
// 条目 contact.stiffness
{
  "id": "contact.stiffness",
  "version": "1.0",
  "kind": "function",                       // ← 原 "primitive"
  "summary": "接触刚度原语(库内纯函数 + C-ABI 入口):Hertz 线接触 ⇒ δ=b²/(2R′)=2F/(πE′L) ⇒ k=F/δ=πE′L/2(N/m);口径逐函数复用 kernel-rs/src/hertz.rs",
  "scope": "pair",
  "reads": ["contact_force","contact_length","curvature_a","curvature_b","modulus_a","poisson_a","modulus_b","poisson_b"],
  "writes": ["contact_stiffness"],           // ← 原 []
  "supported_reason": "权威仅覆盖 b 与 p_max;δ/k 为 derived(Johnson §5.3 式号未核)⇒ 标 derived,不伪称权威。★ 2026-12-12:补 C-ABI 入口(kernel-rs/src/models/contact_stiffness.rs::simspace_fx_contact_stiffness)⇒ kind 由 primitive 改成 function(算法内核仍是库原语,只是**现在能被挂接调用**)",
  "tags": ["hertz","contact-stiffness","library-primitive","c-abi"]
}
// 条目 law.material_energy
{
  "id": "law.material_energy",
  "version": "1.0",
  "kind": "function",                       // ← 原 "primitive"
  "summary": "声明式公式律(库内纯函数 + C-ABI 入口):公式串(空间声明)+ 参数表(带量纲属性)⇒ 求值(零 loader 改动)",
  "scope": "member",
  "reads": ["beam_power","absorbance","feed_rate","beam_dia","thickness","engrave_energy","cut_energy","kerf_factor"],   // ← 原 []
  "writes": ["energy_density","mark_depth","kerf"],                                                     // ← 原 []
  "supported_reason": "cross-check 与 le.laser_cut 逐位一致;示例参数 derived 待核。★ 2026-12-12:补 C-ABI 入口(kernel-rs/src/models/declared_law.rs::simspace_fx_law_material_energy)⇒ kind 由 primitive 改成 function(算法内核仍是库原语,只是**现在能被空间函数声明调用**)",
  "tags": ["declared-formula","material-law","definition-language","library-primitive","c-abi"]
}
```

★ **"它是库原语"这句话没丢**:两条的 `summary` / `supported_reason` / `tags` 都**明写"库内纯函数 + C-ABI 入口"**、
`tags` 仍保留 `library-primitive` ⇒ 读者看得出"算法内核在 `kernel-rs/src/models/`,只是现在**能被调用**了"。

### 7.2 `catalog.json` 的 `requires` 字段怎么合(两种走法)

| 走法 | 形态 | 代价 | 建议 |
|---|---|---|---|
| **A · 旁挂(本层现状)** | `models/interfaces.json` 独立文件,`catalog.json` 一字不动 | 两处要同步;但**零冲突风险**(catalog 是共享文件) | ✅ **本层采用**;等 catalog 有自己的 schema 演进窗口再合 |
| **B · 并进 catalog** | catalog 条目上加 `"requires": {"type": "rotary_axis"}` 或 `"types": [...]` | 要改共享文件 ⇒ 与其他并行工作冲突;且 `catalog.json` 的 schema 是 `simspace-model-catalog/1.0` ⇒ 改字段要么升版本号,要么加"可选字段"(纯增) | 等 Lead 拍板;**B 的可选字段写法是纯增**(老条目不写 `requires` ⇒ 不参与本层挂接) |

★ 两条走路都**不改** C ABI、**不改**三动作与装载两阶段。

### 7.3 诚实缺口(做不到的,显式登记)

| # | 缺口 | 说明 |
|---|---|---|
| **①** ~~**catalog 的 `unit` 与源头不一致(2 条)**~~ | ✅ **已消除**:两条的 `unit` 都已是 `'1'`(无量纲)—— `gear.rotary_drive` 的 `theta`、`le.gantry_tilt` 的 `tilt_x` 按 `rad≡1` 记 ⇒ 与 `kernel-rs/src/units.rs` 的口径一致(转角按 SI 无量纲记 `1`)。**本条登记于 2026-12-12,当时 catalog 还写着 `'m'`;现已改齐。** |
| **②** | ~~**装载器未接线**~~ | ✅ **已消除**(2026-12-12):装载器现在**真的执行**挂接(§4A)。 |
| **③** | **覆盖度只有 11 条** | catalog 里 69 条 supported 条目,**51 条还没挂到任何类型**。本层是**样板**,不是全覆盖 ⇒ "接不到任何零件的条目"目前只对**被引用**的条目报错,对**未被引用**的条目不报(只报 INFO)。 |
| **④** | ~~**没有"零件实例"的机检**~~ | ✅ **已消除**:机检 **C9**(接口需求)与 **C10**(写集冲突)就是**实例级**的。 |
| **⑤** | **角度量纲是无量纲** | 源于 `units.rs` 的单位表没有 `rad`(`kernel-rs/src/units.rs:16-33` 实测 `rad` → `未知单位 "rad"`)。⇒ 转角/倾角与"比值"在量纲上**不可区分**。这是**框架已有的口径**(`laser.rs:446`),本层沿用;若将来 `units.rs` 加 `rad`,量表需同步改(C1 会提醒:C1b 只比两处副本,`rad` 的引入要靠人同时改两处 —— **这是已知缺口**)。 |
| **⑥** | **归属的语义有两层** | `pos_act` 物理上存在**轴成员**的 `vars` 里(`laser.rs:528`),但行为以 **pair** 模式访问它(`laser.rs:855`)⇒ 本层的"归属"取**行为访问模式**(框架建边用的那个),不是"变量物理住在哪"。两种读法在 `asm.preload` 的 `stiffness`/`seat_shift` 上正好相反(`fixtures.rs:153,157` 读的是**成员**,但值写在**对**上)。**取哪一种是个口径选择**,本层选了**框架建边用的那一种**。 |
| **⑦** | **`C4` 只查名字,不查量纲是否被条目正确使用** | 条目用 `theta` 时传的是度还是弧度,机检判不了(条目内部不声明量纲)。 |
| **⑧** | **没有 `rad` 的退路** | 若某个库条目真的需要角度量纲,现在只能写成 `1` ⇒ **与无量纲量不可区分**;真要区分,得先改 `units.rs`(超出本层写作用域)。 |
| **⑨** ~~**"声明类型 = 承诺该类型的全部接口"**~~ | ✅ **已消除**(2026-12-12 · [ADR-0060](../../adr/0060-multi-type-and-partial-promise.md)):`"type": {"rotary_axis": ["gear.rotary_drive@1.0"]}` ⇒ **只承诺列出的条目** ⇒ 没有电机的旋转轴可以声明(不必凑齐 11 个电机量);承诺**不属于该类型**的条目 ⇒ 🔴 `ATTACH_ENTRY_UNKNOWN`;**空的**承诺列表 ⇒ 🔴 `BAD_VALUE`。 |
| **⑫** ~~**挂接的"类型"只有一个维度**~~ | ✅ **已消除**(2026-12-12 · [ADR-0060](../../adr/0060-multi-type-and-partial-promise.md)):`"type": ["rotary_axis","heat_source"]` ⇒ 一个成员可同时承诺**多个类型** ⇒ ADR-0057 形态 A(同对象多物理)的**声明侧**有了位置(运行期硬边界一字未变:写同量 ⇒ `DUPLICATE_WRITER` 必红 · 成环 ⇒ `DEPENDENCY_CYCLE` 必红)。★ 承诺粒度仍以**条目**为单位(不能"承诺条目的一半")—— 备选 C 的理由见 ADR-0060。 |
| **⑩** ~~**`law.material_energy` 没有类型绑定**~~ | ✅ **已消除**(2026-12-12 · task-53):新增类型 **`engrave_head`**(§2.5,11 个量:8 读 + 3 写,量名与条目 reads/writes 逐字一致),绑定表加一行 `engrave_head → law.material_energy@1.0`(两处副本 `models/interfaces.json` ⇄ `kernel-rs/src/interfaces/mod.rs::BINDINGS` 同步,C1c 核对);**真内核跑通**:过时二进制报 `UNKNOWN_PART_TYPE`,`cargo build` 后同请求 `status=normal` 且 `provenance.extensions=[law.material_energy@1.0]`;样例空间 `apps/laser-engraver/demos/auto-attach-engrave-head.json` 已进 C9/C10 扫描(`tools/validate/check_interfaces.py` 0 失败 · selftest 15/15)。 |
| **⑪** ~~**`contact.stiffness` 的 catalog 补丁未落地**~~ | ✅ **已消除**:catalog 侧 `contact.stiffness@1.0` 的 `kind=function`、`scope=pair` 已与 `kernel-rs/src/fixtures.rs` 对齐(`tools/model_catalog.py --validate` 双向核对 72 ↔ 76 条**逐条一致 · 0 项失败**)。 |

---

## 8 · 与其它文档的关系

| 文档 | 管什么 | 与本文的关系 |
|---|---|---|
| [`../../adr/0054-physical-model-library.md`](../../adr/0054-physical-model-library.md) | 模型库是**第一等公民** · catalog 的 17 个字段 | 本文是它的**第二个轴**:"库里有什么" vs "**这个零件能挂哪些**" |
| [`../agent-library-entry-and-declaration.md`](../agent-library-entry-and-declaration.md) §2.1 | **建模深度 depth 0–4**,其中 **depth 3「接口/连接」** | ★ 本文就是 **depth 3** 的落地:接口 = 类型 + 标准量表 |
| [`../../adr/0055-part-interfaces.md`](../../adr/0055-part-interfaces.md) | 本层的决策与边界 | 本文是它的落地稿 |
| [`declared-laws.md`](./declared-laws.md) · [`gear-mesh.md`](./gear-mesh.md) · [`contact-stiffness.md`](./contact-stiffness.md) | 各域的物理条目 | 它们的**接口需求**在 §3 表里被写成了量名 |
| [`../model-library.md`](../model-library.md) | catalog 的字段口径 | 本文沿用它的「登记判定 ≠ 源码事实」口径(C8 只报 WARN) |
| [`../layer-contract.md`](../layer-contract.md) | 分层契约 | 本文**不新增层**,只加一层**数据** |

---

> **一句话收尾**:这一层没有让框架多一分能力,它只是**把"零件与物理库之间的接缝"从命名巧合变成了可机检的声明**——
> 量名对不上会**当场报红**,而不是在某个场景里**静默地不生效**。
