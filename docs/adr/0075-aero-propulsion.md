# ADR-0075 · 飞行推进两原语入库:`aero.prop@1.0`(桨推力/扭矩,闭式)与 `aero.drive@1.0`(电机-桨转速积分)

- 状态:Accepted
- 日期:2026-12-27
- 关联:[ADR-0074](./0074-gravity-and-planar-motion.md)(重力与平面运动 · 库条目入库体例先例)·
  [`physics-gaps.json`](../../models/physics-gaps.json)(`aero.thrust` 缺口 **本轮关闭**)·
  [`models/catalog.json`](../../models/catalog.json)(能力清单)·
  [`conformance/fixtures.md`](../../conformance/fixtures.md) §11.21(规格)·
  兄弟树 `/simspace-root/projects/simspace-apps/flap-plane/ext/aero_ext.c`(**只读来源**)
- 机器可复现:`python3 tools/validate/check_library_truth.py` ·
  `python3 tools/validate/check_space_library_reads.py` ·
  `python3 tools/validate/check_physics_coverage.py` ·
  `kernel-rs/target/release/conformance --case aero-prop-thrust --case aero-drive-spinup`

---

## 背景

兄弟树 flap-plane 的私有扩展 `aero_ext.c` 注册了 12 个 `aero.*` 条目(注册面 `entries[]`,
aero_ext.c:494-510;头注释"注册项(8 个)"**陈旧**,以注册表为准——已按实现逐个核数)。
`models/physics-gaps.json` 的 5 条"兄弟树有原型、主仓没有"的缺口里,**飞行推进**这一族
最干净的两个是:

| 条目 | 兄弟树出处 | 物理式 | 体例 |
|---|---|---|---|
| `aero.prop@1.0` | `aero_prop`(aero_ext.c:146-186;注册 :497) | 推力 `T = K_T·ω²` · 负载扭矩 `τ = K_Q·ω²`(桨系数模型 `T=C_T·ρ·n²·D⁴`、`τ=C_Q·ρ·n²·D⁵/(2π)`,n=ω/2π ⇒ 折成 ω 的二次式) | **纯闭式,无积分,零风险** |
| `aero.drive@1.0` | `aero_drive`(aero_ext.c:69-137;注册 :496) | 电机稳态直线 `I=(V−k_t·ω)/R`、`T_m=k_t·I` ⇒ 转动方程 `J·α = T_m − τ` ⇒ **半隐式欧拉**(ω 先更新、θ 用新 ω) ⇒ 能量 `E += V·I·dt` | **有状态累积**;主仓已有同体例:`gear.rotary_drive@1.0`(写 θ/ω 状态)· `mech.motor@1.0`(写 ω/current/torque)⇒ **不构成新系统概念** |

其余 `aero.*` 条目本轮**不做**(见"不做什么")。

## 决策

1. **两原语按兄弟树的物理式逐字同源入库**(实现 `kernel-rs/src/fixtures.rs`
   `simspace_fx_aero_prop` / `simspace_fx_aero_drive`,体例照同文件 `mech.push_slide`);
   读/写集按主仓命名:

   | 条目 | 读集(member) | 写集(member) |
   |---|---|---|
   | `aero.prop` | `prop_omega` [s^-1] · `prop_K_T` [N·s²] · `prop_K_Q` [N·m·s²] | `prop_thrust` [N] · `prop_torque` [N·m] |
   | `aero.drive` | `prop_theta` [1] · `prop_omega` [s^-1] · `motor_V_supply` [V] · `motor_k_t` [N·m/A] · `motor_R_w` [Ω] · `J_total` [kg·m²] · `prop_K_Q` [N·m·s²] · `energy_J` [J] | `prop_theta` · `prop_omega` · `motor_current` [A] · `motor_torque` [N·m] · `electrical_power` [W] · `energy_J` [J] |

2. **口径边界(写进规格,不许留黑箱系数)**:
   - ★ **`K_T`/`K_Q` 是外注的数值化系数,不是物理属性** —— 桨系数模型
     `T=C_T·ρ·n²·D⁴` 的 `ρ`(空气密度)与 `D`(桨径)**已被吸收进系数**
     (`K_T = C_T·ρ·D⁴/(2π)²`、`K_Q = C_Q·ρ·D⁵/(2π)³`)⇒ 换桨/换气压必须**重注系数**,
     条目本身不携带 ρ/D;
   - ★ `T_m(ω)=k_t·(V−k_t·ω)/R` 是**标准直流电机稳态转矩-转速直线**(不是瞬态模型;
     电感暂态、换向损失、温升降额都不在)——与兄弟树同口径;
   - ★ 失败口径与兄弟树逐字同源:任一输入非有限 ⇒ 红;`J ≤ 0` / `R ≤ 0` / `k_t ≤ 0` ⇒ 红。
3. **登记与覆盖**:`models/catalog.json` 两条(aero.prop:tier=T1 · domain=fluid;
   aero.drive:tier=T2 · domain=kinematics);`models/physics-coverage.json` 补"飞行推进"
   现象覆盖;`models/physics-gaps.json` 的 **`aero.thrust` 状态由「未入主仓库」改「已实现」**,
   且 5 条 `existing_implementation.status` 里凡因本轮入库而失真的表述同步更正;
   **`aero.lift` / `aero.drag` 不动**(经核兄弟树确实没有机翼升力/自由飞行阻力模型 ⇒ 缺口成立)。
4. **规格与用例**:`conformance/fixtures.md` §11.21;两条用例
   `conformance/cases/aero-prop-thrust.json`(闭式对账)与
   `conformance/cases/aero-drive-spinup.json`(单步积分对账),数值**逐条人工手算核对**(§规格表)。

## 后果

- ✅ `aero.thrust` 缺口关闭:主仓能力清单第一次有了飞行推进物理(推力/扭矩/电机-桨链);
- ✅ 兄弟树的模型**第一次**以"库条目"形态进主仓(此前只搬过真源与期望);
- ⚠ 量纲词表没有弧度 ⇒ `prop_theta` 按 SI 无量纲记 `1`(框架既有口径,units.rs 无 rad);
- ⚠ 判据族不随条目走:用例用通用判据(`conf.criterion` / `conf.min_criterion`)钉数值,
  兄弟树的 `aero.check_*` 专用判据族不引入(见下)。

## 备选

- **A(采纳)**:物理式逐字同源移植进 `fixtures.rs` —— 与库内既有条目同一写法,零 ABI 改动;
- **B(否)**:连 `aero.check_*` 判据族一起搬 —— 判据是"装判据"的语义,超出本轮范围 ⇒ 显式不做;
- **C(否)**:改成 `C_T/C_Q/ρ/D` 四参数的"物理系数"口径 —— 更物理,但兄弟树真源注入的就是
  合成系数 ⇒ 改口径就**改了语义**,违反"不改物理语义"纪律 ⇒ 拒绝(登记为未来升级路径)。

## 不做什么(显式登记)

| 不做 | 理由 |
|---|---|
| `aero.check_*` 判据族(le/ge/eq/cg/servo) | 本轮不造新判据类型;通用判据已够钉数值 ⇒ 兄弟树判据族留待后续轮 |
| `aero.surface` / `aero.rudder`(舵面 1-DOF 气动) | 与桨推进不同族(舵面气动系数 C_M 等口径未审)⇒ 留待后续轮 |
| `aero.publish` | 兄弟树的批量发布器,主仓有 `mech.publish` 同体例 ⇒ 不重复入库 |
| `aero.lift` / `aero.drag` | **仍缺**(兄弟树没有对应实现)⇒ 缺口保持 |

## 复核触发条件

- 兄弟树 `aero_ext.c` 的物理式变更(如桨系数模型换成动量理论)⇒ 本 ADR 重审;
- 主仓引入弧度量纲 ⇒ `prop_theta` 的无量纲口径要重审;
- `aero.lift` / `aero.drag` 有原型实现 ⇒ 缺口再走一轮入库。
