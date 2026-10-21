# C2 — 案例集:26+ 个物理/仿真处境,逐条穿过四关(表达·判定·证据·扩展)

> 判据见 [`criterion.md`](./criterion.md)· 缺口与轨道见 [`gap-roadmap.md`](./gap-roadmap.md)
> 可跑证据与实测输出:[`../verification/C2_README.md`](../../../../verification/C2_README.md)
>
> **每个"今天能跑"的案例都真跑过**,命令与"应看到"输出逐字给出;跑不通的**如实标"不能"**并写清卡在哪一层。
> 日期:2026-10-21

---

## 0. 案例索引与统计

| 组 | 编号 | 主题 | 今天 |
|---|---|---|---|
| 一 · 物理处境 | 1 | 风(流固耦合) | 能(半) |
| | 2 | 水(浮力 + 附加质量 + 波浪) | 能(半) |
| | 3 | 闪电 · 电气回路 | 能(半) |
| | 4 | 闪电 · 机械侧(场施力 / 洛伦兹力) | **不能** |
| | 5 | 磨损(慢变量) | 能(半) |
| | 6 | 断裂(拓扑变化) | **不能** |
| | 7 | 温度 / 热传导 | 能(半) |
| | 8 | 摩擦生热(能量→温度→材料,跨层耦合) | **不能** |
| | 9 | 塑性变形(内变量 + 硬化) | **不能** |
| | 10 | 相变 | **不能** |
| | 11 | 疲劳(累积损伤) | **不能** |
| | 12 | 抓取与释放(拓扑重连) | 能(半) |
| | 13 | 柔性绳 | **不能**(L2 拒绝) |
| | 14 | 磁场对导电体(洛伦兹力) | **不能** |
| | 15 | 随机载荷(蒙特卡洛 + 种子) | **不能** |
| | 16 | 装配公差链 | **不能** |
| | 17 | 超算批处理(离线分区) | **不能** |
| | 18 | 用户自定义本构(UMAT 式) | **不能** |
| | 19 | 传感-反馈闭环 | 能(半) |
| 二 · 反例探针 | 20 | 【探针 A】物质/组分输运:必须新增关系类型 | **不能**(L1 拒绝) |
| | 21 | 【探针 B】存在性判定("是否存在一组参数可行") | 能(半)+崩溃 |
| | 22 | 【探针 C】逐关系证据塌缩(场景级单一量) | 能(**假 PASS**) |
| | 23 | 【探针 D】实现契约(`provides`)与探针层不一致 | 能(**plan↔run 矛盾**) |
| | 24 | 【探针 E】谓词取窗口语义被忽略 | 能(**静默**) |
| | 25 | 【探针 F】验证层的否决式检查挡住本来可判定的模型 | 能(**L2 拒绝**) |
| | 26 | 【探针 G】组合闭包:两级串联后结论不守恒 | 能(**结论翻转**) |
| 三 · 元层 | 27 | 证书的可复核性与机器可读契约(provenance / 退出码) | 能(**静默**) |

**统计**:27 个案例;**可跑 14 个**(其中 7 个跑出"与预期相反"的结果),**不可跑 13 个**;
**反例探针 7 个**(20–26),分别证伪 C1、C2、C3、C4、C5、C6 中的不同侧面。
**7 个"今天能跑但结果不对"的案例**是本次论证的主要产出。

---

# 第一组 · 物理处境

## 案例 1:风 —— 起重机臂在 25 m/s 横风下的力矩余量

- **处境**:桥式起重机,臂长 6 m、自重 120 kg;横风 25 m/s,臂架迎风投影面积 1.8 m²,阻力系数 1.2 ⇒ 风力 `F = 0.5·ρ·v²·Cd·A = 0.5×1.2×625×1.2×1.8 ≈ 810 N`。
  要判定:**回转电机力矩(额定 4000 N·m)是否够用** + **风阻力是否超限(阈值 3000 N)**。
- **表达**:
  - 段:`schema` / `space.gravity=[0,0,0]` / `materials` / `entities` / `relations` / `query`。
  - 实体:`base`(body, lumped_rigid, 50 kg)、`boom`(body, lumped_rigid, 120 kg)、`air`(fluid, continuum, ρ=1.2)。
  - 关系:`mount`(support)· `j1`(rigid_joint, 限位 ±180°)· `m1`(actuation, max_torque=4000 N·m)· **`wind`(fluid_coupling, `drag_coefficient`/`reference_area`)**。
  - **零新增关系类型** —— `fluid_coupling` 已在 11 个类型里(ADR-0011 §2 预留)。
- **判定**:谓词 `torque_ok: applied_torque < 4000`(依赖 `m1`)、`drag_ok: drag_force < 3000`(依赖 `wind`)。
  需要可观测量 `applied_torque`(由 `actuation/motor_dynamic` 提供)与 `drag_force`(由 `fluid_coupling/resolved_cfd` 声称提供)。
  档位:`m1 → motor_dynamic (tier 2)`、`j1 → penalty_joint (tier 2, 动态性传播)`、`wind → resolved_cfd (tier 3)`。
- **证据**:证书应有 `value/threshold/margin`;`torque_ok` 的 `witness` 取峰值力矩时刻;`assumptions` 必须含
  **`relation_not_dynamics:wind(fluid_coupling/resolved_cfd)`** —— 这一行是"风其实没吹"的关键留痕。
- **今天能跑吗**:**能(半)**。
  ```bash
  cd /data/wyc/for_docker/simspace/kernel
  python3 -m simspace.cli plan ../docs/research/verification/C2_R1_wind_crane.json
  python3 -m simspace.cli run  ../docs/research/verification/C2_R1_wind_crane.json --out /tmp/c2art
  ```
  **应看到**:`plan` 四行选择(`wind -> resolved_cfd tier=3`);`run` ⇒
  ```
  ✅ torque_ok        PASS     value=0.0 threshold=4000.0 margin=1.0
  ❓ drag_ok          UNKNOWN  value=None threshold=None margin=None
      原因: 可观测量缺失: ['drag_force'];当前实现集无法判定该谓词
  ```
  `certs.json` 里 `torque_ok.assumptions` = `['engine_builtin:0+', 'relation_not_dynamics:wind(fluid_coupling/resolved_cfd)', 'quasistatic_init']`。
  ⇒ **C3(保真闭包)在此成立**:风没有被假装;`drag_ok` 判 UNKNOWN 且说清"缺 drag_force 这个可观测量"。
- **它逼出了什么设计**:`fluid_coupling` 的两个实现(linear_drag tier1 / resolved_cfd tier3)都**没有引擎路径**;
  要让风可判定,需要:① `Impl.solver` 从死字段变成真的(ADR-0011 §3)· ② 风场求解器的外部后端(B3)· ③
  `drag_force`/`lift_force` 进 `probes.py`(今天 71% 的 `provides` 承诺落空,见案例 23)。
- **它证伪了哪条判据**:支持 **C5**(零新增类型)、支持 **C3**(不沉默);不触及 C1/C2/C4/C6。

## 案例 2:水 —— 800 kg 浮箱的浮力与附加质量

- **处境**:4×2×2 m 的钢制浮箱,质量 800 kg;海水 ρ=1025 kg/m³;浸没体积约 0.65 m³ ⇒ 浮力约 6.5 kN;
  附加质量(entrained water)取 250 kg。要判定:**净浮力是否向上**(`lift_force > 0`)与**附加质量是否在预算内**(`added_mass < 100 kg`)。
- **表达**:`hull`(body)+ `sea`(fluid, continuum)之间一条 `fluid_coupling`,
  `params: {drag_coefficient: 0.9, reference_area: 8 m^2, added_mass: 250 kg}` —— **`added_mass` 是词表里已声明的参数**。
- **判定**:谓词 `buoy_ok: lift_force > 0`、`added_mass_ok: added_mass < 100`。
  所需可观测量:`lift_force`(声称由 `fluid_coupling` 提供)、`added_mass`(**没有任何实现声称提供**)。
- **证据**:UNKNOWN 的 `reason` 必须点名缺失量;`attribution` 给出 `insufficient_fidelity`。
- **今天能跑吗**:**能(半)**。
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R2_buoyancy.json
  python3 -m simspace.cli run  ../docs/research/verification/C2_R2_buoyancy.json --out /tmp/c2art
  ```
  **应看到**:`plan` ⇒ `buoy -> resolved_cfd tier=3  低保真实现 resolved_cfd 缺少可观测量 ['added_mass'],谓词只能判为 UNKNOWN`
  以及"⚠ 无法判定的谓词: buoy_ok / added_mass_ok";`run` ⇒ 两条 UNKNOWN,归因 `insufficient_fidelity`。
  ⚠ 顺带暴露**选档器的措辞缺陷**:它说"**低保真**实现 resolved_cfd"(tier=3 其实是最高档)——
  `select.py` 里 `best = max(cands, key=覆盖率)` 取的是**覆盖最多**的候选,消息却写成"最高档"。
- **它逼出了什么设计**:`added_mass` 是**惰性参数** —— 词表声明了它,没有任何实现读它,也没有可观测量暴露它。
  ⇒ 需要「**参数 → 可观测量 → 有效属性**」三者的显式绑定(A7 的 `affects` 机制),
  否则"多写一个参数"会给用户"这个参数生效了"的错觉。
- **它证伪了哪条判据**:支持 **C5**;对 **C4** 是一个提醒(参数与观测量的对应关系缺失 ⇒ 证据不完整)。

## 案例 3:闪电 · 电气回路 —— 40 kV 线路的击穿电流

- **处境**:40 kV 线路,馈线电阻 0.05 Ω,等效电感 1 mH,间隙击穿电压 30 kV。
  要判定:**回路电流 < 200 A**、**间隙两端电压 < 30 kV**。
- **表达**:`source`/`line`/`gap` 三个 `electrical` 实体(dof `lumped_scalar`/`graph`),
  两条 `electrical_link`(`resistance`/`inductance`/`capacitance`)。**零新增类型**。
- **判定**:谓词 `current_ok: current < 200`、`voltage_ok: voltage < 30000`;
  所需可观测量 `current`/`voltage`(由 `electrical_link/lumped_circuit` 声称提供)。
- **证据**:UNKNOWN + `assumptions` 含 `relation_not_dynamics:feed(electrical_link/lumped_circuit)` 与 `arc(...)`。
- **今天能跑吗**:**能(半)**。
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R4_electrical_strike.json
  python3 -m simspace.cli run  ../docs/research/verification/C2_R4_electrical_strike.json --out /tmp/c2art
  ```
  **应看到**:`plan` ⇒ `feed/arc -> lumped_circuit tier=0`;`run` ⇒ 两条 UNKNOWN,
  `原因: 可观测量缺失: ['current']` / `['voltage']`。
  ⇒ **C3 在此成立**:闪电的电气侧没有被假装成"算过了"。
- **它逼出了什么设计**:瞬态放电(雪崩击穿是**非线性的**)需要一个 `transient_discharge` 实现(ADR-0012 §3 已点名),
  它必然是**外部后端**(B3)—— 因为雪崩击穿方程没有闭式解。
- **它证伪了哪条判据**:支持 **C5**、**C3**。

## 案例 4:闪电 · 机械侧 —— 洛伦兹力对导线的推斥(场施力)

- **处境**:雷电流 30 kA 流过 20 m 长的接地导体,地磁场 25 μT(纬度 30°)。
  洛伦兹力 `F = I·L×B ≈ 30000 A × 20 m × 25e-6 T = 15 N`(方向垂直于电流与地磁方向)。
  要判定:**这 15 N 的水平推力会不会把塔架推歪**(塔架抗倾覆裕度按 25 N 设计)。
- **表达**:今天的词汇里,**`actuation` 有 `applied_force` 端口,但引擎只产生力矩**(`actuation.applied_force` 端口自 ADR-0011 起就是"死端口")。
  勉强可用 `actuation` + `attrs.field` 表达,但**没有任何关系端口能承载"外部场"这一语义**:
  场是**空间的属性**,不是两个实体之间的量 ⇒ 它既不是 `contact`,也不是 `fluid_coupling`。
  ⇒ **本案例是"词汇层"的缺口,不是"库层"的缺口。**
- **判定**:需要可观测量 `applied_force`(或更准确的 `field_force`),谓词 `tip_ok: applied_force < 25`。
- **证据**:应有"本次用了哪种场模型(均匀场 / 偶极场 / 数值场)"的 `assumptions` 与不确定度。
- **今天能跑吗**:**不能**。卡在两层:
  ① **L1/L2 不缺类型**,但 `actuation.applied_force` 无实现路径 ⇒ 若写谓词,判 UNKNOWN;
  ② 更根本:**没有"场"这种空间对象**(ADR-0011 §2 已把闪电的机械侧判为"需要外部场施力语义")。
  需要 **A6(分区共仿真)+ B3(ABI)**:把场求解(比如 FDTD/ Biot–Savart)放在空间外,逐步把力送回来。
- **它逼出了什么设计**:`partitions` + `coupling`(A6),交换量复用 `actuation.applied_force` 端口 ⇒ **不新增关系类型**,
  但需要 `coupling.exchanges[]` 能绑定到 `actuation` 的**力端口**(现有对齐表只举了 `em_force` 这种例子)。
- **它证伪了哪条判据**:**削弱 C1**(写不出来)· 对 **C5** 是一个"必须靠链接器而不是词汇"的例子(正向支持)。

## 案例 5:磨损 —— 制动蹄的慢变量

- **处境**:铸铁制动蹄,接触压力 1.2 MPa、滑动速度 8 m/s,磨损系数取 Archard 磨损率
  `V' = k·p·v/k_H ≈ 0.3`,设行程 20 km ⇒ 期望磨损深度约 0.4 mm ⇒ 判据"磨损 < 0.2 mm"。
  磨损是**慢变量**:它改变摩擦系数(0.6 → 0.6·(1−wear)),进而改变制动力矩。
- **表达**(作者按 ADR-0013 写的目标形态):
  ```jsonc
  "entities": [{ "id": "shoe", "channels": [
      { "name": "wear", "unit": "1", "init": "0", "domain": [0, 1],
        "evolves_by": "law:wear_accumulation", "affects": { "friction_scale": "1 - wear" } }] }],
  "laws": [{ "id": "wear_accumulation", "kind": "evolution",
             "reads": ["normal_force", "slip"], "writes": ["wear"], ... }],
  "space": { "rules": { "laws": { "friction": "coulomb" } } },
  "library": [...], "uses": [...], "containment": [...]
  ```
- **判定**:谓词 `wear_ok: wear < 0.01`;需要可观测量 `wear`(来自内部状态通道)。
- **证据**:应含累计损伤曲线、剩余寿命、`assumptions` 里"本结论假定初始磨损为 0"。
- **今天能跑吗**:**能(半)** —— 但**这不是成功,是"沉默"**。
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R6_wear_law_ignored.json
  python3 -m simspace.cli run  ../docs/research/verification/C2_R6_wear_law_ignored.json --out /tmp/c2art
  python3 ../docs/research/verification/C2_R15_ablations.py     # A1 对照
  ```
  **应看到**:`plan` ⇒ `✅ 静态检查通过`,**零诊断**;`run` ⇒ `wear_ok UNKNOWN(可观测量缺失: ['wear'])`;
  A1 对照 ⇒
  ```
  删除 laws/library/uses/containment/space.rules 后 observables 逐位相同 : True
  plan 是否给出任何关于这些段的诊断                                 : 否(静默忽略)
  ```
  ⇒ **模型里写的 `laws`/`channels`/`rules`/`library`/`uses`/`containment` 一条都没被消费,而且没有任何一条诊断说"这些段不存在"。**
- **它逼出了什么设计**:**A7(开放状态通道 + 律是一等公民)** 是硬前置;此外 §14.11 规定的
  "未知顶层段 → L1 报错"必须先实现(G9,缺陷 C2-B3),否则作者永远不知道自己写的东西被丢了。
- **它证伪了哪条判据**:**证伪 C3(沉默失败)**;对 C1 无影响(这是"库/律"层缺失,不是词汇层)。

## 案例 6:断裂 —— 支撑杆在 0.4 s 断开(拓扑变化)

- **处境**:铝制支撑杆(截面 40×30 mm,许用载荷 120 N)吊着 25 kg 配重 ⇒ 静载 245 N > 120 N,
  预期在 0.4 s 左右超载断裂,之后**载荷路径改变**(配重落地,系统拓扑变了)。
  要判定:**支撑杆是否全程保持完整**。
- **表达**(今天唯一能写的形式):
  ```jsonc
  { "id": "strut_anchor", "type": "rigid_joint", "between": ["anchor", "strut"],
    "attrs": { "fracture_at": "0.4 s", "fracture_load": "120 N" } }
  ```
  ⇒ **但 `attrs` 只是自由字典,没有任何实现读它**。
- **判定**:谓词 `strut_intact: joint_margin > 0`。
- **证据**:应有"断裂发生的时刻 + 断裂前后的载荷路径"作为见证点与归因。
- **今天能跑吗**:**能(跑得通,但断裂被忽略)**。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R13_fracture_toggle.json --out /tmp/c2art
  python3 ../docs/research/verification/C2_R15_ablations.py     # A2 对照
  ```
  **应看到**:`strut_intact PASS value=3.141592653589793`(全程"完好");
  A2 对照 ⇒ `删掉 fracture_at/fracture_load 后 observables 逐位相同 : True`
  ⇒ **作者写的断裂时刻与断裂载荷对结果零影响**。
- **它逼出了什么设计**:这是 **G12(拓扑变化)** 的正面战场:需要"**关系集合在运行期可变**"的语言语义 ——
  即 `containment`/关系需要**条件生效**语义(类似 Modelica 的 `when` 条件方程),
  或者按 ADR-0012 §4 明确划到"结构视图(A4)+ 降阶(C1)"之外,并在准入四问里显式拒绝。
  ⇒ **今天必须做的是"显式拒绝"**:断裂属性被静默忽略,比明确报错更危险。
- **它证伪了哪条判据**:**证伪 C3(沉默)**· **证伪 C1(写不出真实语义)**· 对 **C5** 是"必须改语言"的反例(案例 20 是"必须加类型",这里是"必须改语义")。

## 案例 7:温度 / 热传导 —— 热源 → 板 → 汇的三节点链

- **处境**:1500 W 热源加热一块 800 J/K 的铝板,板与 25 °C 环境之间的等效导热系数 10 W/K。
  要判定:**板温 < 80 K**(这里用绝对温标,建模时按 K 记)、**导热热流 < 2000 W**。
- **表达**:`heater`/`plate`/`sink` 三个 `thermal` 实体(dof `lumped_scalar`)+ 两条 `thermal_link`
  (`conductance`)。**零新增类型**。
- **判定**:谓词 `temp_ok: temperature < 80`、`flux_ok: heat_flow < 2000`;
  可观测量 `temperature`/`heat_flow`(由 `thermal_link/lumped_thermal` 声称提供)。
- **证据**:应有温度曲线、热流曲线、稳态值与时间常数的见证点。
- **今天能跑吗**:**能(半)**。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R3_thermal_chain.json --out /tmp/c2art
  ```
  **应看到**:两条 UNKNOWN(`可观测量缺失: ['temperature']` / `['heat_flow']`);
  `assumptions` 含 `relation_not_dynamics:cond_heater_plate(thermal_link/lumped_thermal)` 与 `cond_plate_sink(...)`。
- **它逼出了什么设计**:热网络需要**状态量(温度)进可观测量层**,这是 A7 的通道机制;
  同时 `thermal_link` 的 `lumped_scalar` 剖面只能做集总参数,空间分布热需要 continuum 后端。
- **它证伪了哪条判据**:支持 **C5**(零新增类型)· **C3**(不沉默)。

## 案例 8:摩擦生热 —— 能量 → 温度 → 材料(跨层耦合)

- **处境**:制动盘与刹车片之间 μ=0.35、法向力 2500 N、相对速度 15 m/s ⇒ 摩擦功率 13.1 kW,
  盘热容 45 kJ/K ⇒ 若不散热,1 s 内升温 291 K(远超 200 K 的失效阈值)。
  要判定:**盘温升 < 200 K**。
- **表达**:需要**三条跨层链**:
  ① `contact` 给出摩擦功率(热流 `Q = μ·N·v`)—— 今天的 `contact` 端口只有 `normal_force`/`tangential_force`/`friction_capacity`,
     **没有"摩擦功率/热流"端口**;但物理上 `Q = F_t·v` 可以从力与速度导出 ⇒ **可以复用**,不必加端口。
  ② 热量进入盘的**内部状态通道** `temperature` ⇒ **A7**。
  ③ 温度反过来改材料 ⇒ `channels[].affects` ⇒ **A7**。
  ④ 能量账本(`space.rules.conservation.energy`)⇒ **A1**。
- **判定**:谓词 `disc_temp_ok: temperature < 473.15`;需要可观测量 `temperature`(状态通道级)。
- **证据**:应含摩擦功 → 热流的因果链、能量账本漂移(`energy_drift`)、以及"本结论假定散热系数为 X"的假设。
- **今天能跑吗**:**不能**。卡在 **A1 + A7**(两条都未实现);
  以案例 7 的 `C2_R3_thermal_chain.json` 为底座可验证:热学侧今天只能判 UNKNOWN。
- **它逼出了什么设计**:`channels[].affects` 必须能调制**关系参数**(不止是实体属性),
  并且**每个宏步重新 lowering**(ADR-0012 §4)—— 这是"跨层耦合"在 IR 层的最小落点。
- **它证伪了哪条判据**:支持 **C5**(靠律与通道,不加类型)· 对 **C2**(跨层组合)是一个尚未成立的强要求。

## 案例 9:塑性变形 —— 内变量 + 硬化

- **处境**:45 号钢试件,单轴拉伸,屈服 235 MPa,硬化模量 K=800 MPa:
  `σy(εp) = 235 + 800·εp`;受 400 MPa 名义应力 ⇒ εp = (400−235)/800 = 0.206(远超弹性极限)。
  要判定:**卸载后的残余永久变形 > 2 mm 是否发生**(试件长 100 mm)。
- **表达**:需要**两个内部变量**:塑性应变 `ep`(无量纲)与损伤/硬化相关量 `H`;
  需要一条**本构律**(读 `ep` 与载荷,写 `ep`,并通过 `affects` 改有效屈服应力)。
  ⇒ 全部落在 `entities[].channels` + 顶层 `laws`(ADR-0013),**不加关系类型**。
- **判定**:谓词 `plastic_ok: permanent_set < 0.002`;需要可观测量 `permanent_set`(由律注册,ADR-0015 §2 的"可观测量也可扩展")。
- **证据**:应含应力-应变曲线、`ep` 的演化、见证点(屈服时刻)、假设(各向同性硬化)。
- **今天能跑吗**:**不能**。卡在 **A7**(通道 + 律 + 律注册可观测量)。
  以案例 5 的 `C2_R6_wear_law_ignored.json` 为底座可验证:`channels`/`laws` 被静默忽略 ⇒ 判 UNKNOWN。
- **它逼出了什么设计**:律的 `writes` 必须能写**其他律读的状态**(耦合的演化律),
  这比 ADR-0013 的"律读关系两端的状态"多一层 ⇒ 需要一条"律的依赖顺序/代数环"规则。
- **它证伪了哪条判据**:支持 **C5**;对 **C2**(组合)提出"演化律之间的组合必须无环"的新要求。

## 案例 10:相变 —— 冰的熔化(潜热 + 性质突变)

- **处境**:1 kg 水在 273.15 K 结冰,熔化潜热 334 kJ/kg;环境 −10 °C,牛顿冷却系数 12 W/(m²·K)。
  要判定:**1 小时内是否完全冻结**。
- **表达**:需要**相分数** `phi ∈ [0,1]`(内部变量)、潜热作为能量源项、
  以及"性质随 phi 突变"(密度 1000→917,比热突变)⇒ `channels[].affects` 支持**分段/非线性**映射。
- **判定**:谓词 `frozen_ok: phase_fraction > 0.99`;可观测量 `phase_fraction`(律注册)。
- **证据**:应含"潜热释放/吸收的账"(与 `conservation.energy` 对账)、相分数演化曲线、见证点(相变起始时刻)。
- **今天能跑吗**:**不能**。卡在 **A7 + A1**(通道、律、能量账本),且 `affects` 今天的形状是字符串表达式
  (`"1 - wear"`),**不支持分段函数/相变点**。
- **它逼出了什么设计**:`affects` 需要从"标量表达式"升级为"**可注册的映射**"(与律同一套机制),
  否则相变、烧结、固化这类**非光滑**现象没法表达。
- **它证伪了哪条判据**:对 **C1**(部分)· 支持 **C5**(仍是"加律")。

## 案例 11:疲劳 —— 累积损伤(Miner 线性累积)

- **处境**:焊接接头,交变应力幅 ±120 MPa(钢的 S-N 曲线在 10⁷ 次处约 140 MPa ⇒ 寿命约 2×10⁶ 次);
  机器每分钟 600 次循环 ⇒ 寿命约 55 小时。要判定:**20 小时运行后剩余寿命 > 30%**。
- **表达**:内部变量 `damage`(Miner:`D += (σ/σ_ref)^m · N/N_ref`),律 `fatigue_accumulation`;
  `affects` 把 `damage` 映射到有效疲劳强度或直接作为剩余寿命可观测量。
  ⇒ **零新增关系类型**(与案例 5 完全同构)。
- **判定**:谓词 `life_ok: remaining_life_ratio > 0.3`;可观测量 `damage`/`remaining_life_ratio`。
- **证据**:应含 `D(t)` 曲线、循环计数、假设("S-N 曲线取自 XXX,σ_ref=140 MPa")。
- **今天能跑吗**:**不能**,与案例 5 同卡点(**A7**)。
  **但可复用性极强**:案例 5 的 `C2_R6_wear_law_ignored.json` 改几个字段即可表达疲劳 ⇒
  **这说明 A7 一旦落地,磨损/疲劳/塑性/相变/腐蚀这一整族"慢变量"问题一次性解锁(5+ 个案例)。**
- **它逼出了什么设计**:同 A7;另外需要**循环计数**这一类"非时间积分的量"(频率语义)——
  今天是"按宏步积分",但疲劳是按**循环**积分 ⇒ 需要 `channels[].rate` 支持 `per_cycle`。
- **它证伪了哪条判据**:支持 **C5**;对 **C1**(在 A7 落地后)成立。

## 案例 12:抓取与释放 —— 拓扑重连

- **处境**:夹爪夹住 150 g 棉布(6×6 质点网格,边长 12 cm),夹持阈值 0.5 N、摩擦 0.4、保持力 0.6 N;
  抬升 15 cm 后**主动释放**。要判定:**夹持期间夹住**(谓词 `hold`)与**释放后不再持有**(谓词 `release`)。
- **表达**:`grasp` 关系已存在(端口 `grasp_force`/`grasp_slip`),
  `latch_grasp`(tier 1)/ `compliant_grasp`(tier 2)两个实现都在晶格里。
  **"释放"今天写不出来**:关系是**静态列表**,没有"关系何时失效"的语义。
  作者只能写 `attrs: {release_at: "2.0 s"}` ⇒ **被静默忽略**。
- **判定**:谓词 `grasp_cloth_hold > 0.5`(逐关系)与 `grasp_hold > 0.5`(全局)。
- **证据**:应含"何时附着/脱离"的见证点与"摩擦容量 vs 需求"的因果链(§19.4 的 trace)。
- **今天能跑吗**:**能(半)** —— 且**产出了一个假 PASS**(见案例 22 的详细拆解)。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R9_two_grasps.json --out /tmp/c2art
  ```
  **应看到**:`hold_cloth PASS 1.0` · `hold_cloth2_scoped PASS 1.0` · `hold_cloth2_typed PASS 1.0`
  —— 而 `cloth2` 在 1.5 m 外,**从未被夹住**。
- **它逼出了什么设计**:"释放"= **关系集合的运行期变化**(与案例 6 同族);
  另外逐关系观测量必须**逐关系**(缺陷 C2-B5,见案例 22)。
- **它证伪了哪条判据**:**证伪 C4**(假 PASS)· 对 C1/C3 是"部分"。

## 案例 13:柔性绳 —— 悬挂绳索

- **处境**:8 段绳索(总长 0.8 m,质量 0.24 kg,轴向刚度 EA = 5000 N),一端固定在 1 m 高的锚点,
  末端挂 12 kg 配重 ⇒ 绳张力 118 N。要判定:**张力 < 500 N**。
- **表达**:`elastic` 关系(端口 `force`/`extension`,参数 `stiffness`/`damping`/`rest_length`),
  `rope` 实体 dof=`pointwise`(质点链)。**词表是够的**。
- **判定**:谓词 `tension_ok: force < 500`;需要可观测量 `force`(`elastic/linear_spring` 声称提供)。
- **证据**:张力曲线、伸长量、见证点(最大张力时刻)。
- **今天能跑吗**:**不能**,而且**卡在最不该卡的地方**:
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R7_rope_elastic.json
  ```
  **应看到**:
  ```
  ❌ 静态检查未通过
    [L2:DOF_UNSUPPORTED] $.relations[cord].impl_pref
        实现 linear_spring 不支持实体 rope 的自由度剖面
        期望: 支持 lumped_rigid   实际: pointwise
    [L2:DOF_UNSUPPORTED] $.relations[cord].impl_pref
        实现 nonlinear_spring 不支持实体 rope 的自由度剖面
        期望: 支持 lumped_rigid   实际: pointwise
  ```
  ⇒ **`elastic` 的两个实现都只支持 `lumped_rigid`;质点绳没有任何可用实现**。
  这是 ADR-0011"新现象落在**库**"这一承诺的**第一次真实检验** ⇒ **库必须覆盖 DOF 剖面,否则"加库"是空话。**
- **它逼出了什么设计**:给 `elastic` 补 `pointwise`/`continuum` 实现(质点间弹簧 + 弯曲约束),
  或明确声明"柔性绳不在本空间的能力范围内"(准入四问的"求解形态"一问要给出答案)。
- **它证伪了哪条判据**:**证伪 C1**(写不出/跑不了)· 对 **C5** 是一个"库层覆盖不足"的反例。

## 案例 14:磁场对导电体 —— 洛伦兹力(案例 4 的量化版)

- **处境**:见案例 4(15 N 推力)。补充:**趋肤效应**使有效导电截面在 25 μT / 工频下几乎不变,
  但在雷击上升沿(1 μs)下有效截面收缩 40% ⇒ 推力升到 25 N,**恰好压在塔架裕度上** ⇒ 结论对"上升沿时间常数"高度敏感。
- **表达 / 判定 / 证据**:同案例 4(需要 `applied_force` + 场模型声明 + 上升沿的时间分辨率)。
- **今天能跑吗**:**不能**(同案例 4)。
- **它逼出了什么设计**:除 A6/B3 外,还需要**多速率**(宏步/微步)—— 雷击上升沿 1 μs 与结构固有周期 0.1 s 差 5 个量级
  ⇒ `partitions[].rate` + `coupling.macro_step`(ADR-0011 §3 / design-delta 增量 6)。
- **它证伪了哪条判据**:对 **C2**(组合:快分区 × 慢分区)提出硬要求;支持 **C5**(靠链接器不加类型)。

## 案例 15:随机载荷 —— 蒙特卡洛 + 种子

- **处境**:桥面车辆随机流,服从对数正态的轴重分布(均值 45 kN、σ=0.25);桥梁第一阶频率 5.2 Hz;
  要判定:**一年一遇的动态放大系数 < 1.35**。
- **表达**:需要 ① **随机输入的声明**(分布 + 种子 + 样本数)② **批处理**(5000 条样本)
  ③ 每个样本一条 `assumptions`(种子)⇒ 需要 ADR-0011 §4 已点名的"随机性必须带种子声明,并进证书 assumptions"。
  今天 IR 里**没有任何位置可以声明分布**(`entities[].state` 是确定值)。
- **判定**:谓词 `daf_ok: dynamic_amplification < 1.35` —— 但这要求**统计量**可观测量(5000 个样本的分位数),
  而 `probes.py` 只产单次运行的时间序列量。
- **证据**:应含种子、样本数、分位数与置信区间(不确定性!)、以及"同一批种子可复现"的 provenance。
- **今天能跑吗**:**不能**。卡在:随机输入无声明位置(B1 的域随机化层 + A6 的 `coupling.determinism`)、
  统计型可观测量不存在、批量维度不存在(§17.1 预留了批量维但没实现)。
- **它逼出了什么设计**:**"不确定度"必须有第一-class 的来源**(ADR-0014 的 `uncertainty`),
  蒙特卡洛是其中一种;但另两种(重放散布、求解器容差)今天也没实现(G5)。
- **它证伪了哪条判据**:对 **C1** 与 **C4** 都是负面证据(不可表达 / 不可复核)。

## 案例 16:装配公差链 —— 20 件法兰的累积偏差

- **处境**:20 个法兰串联,每件外径 ±0.1 mm、圆跳动 ±0.05 mm ⇒ 末端累积同轴度
  按 RSS ≈ 0.1·√20 ≈ 0.45 mm,按最坏情况 2.0 mm。要判定:**末端同轴度 < 0.3 mm**(要求选配装配)。
- **表达**:需要**装配树**(`containment`: 谁装在谁上、`attach` 类型、公差带)与**零件库**(`library`/`uses`,
  带公差域),以及"选配"这一语义(在公差带内挑一组参数使末端合格)⇒ **A2 + A3 + 存在性判定(G7)**。
- **判定**:谓词 `coaxial_ok: coaxiality < 0.0003`;可观测量 `coaxiality`(新可观测量,ADR-0015 §2)。
- **证据**:应有公差链的**来源链**(哪个零件的哪个公差贡献了多少)⇒ 这正是 `provenance` 的用武之地。
- **今天能跑吗**:**不能**。三层都缺:
  ① `containment` 段不存在 ⇒ L1 不认识(若写上去会被**静默忽略**,见案例 24);
  ② `library`/`uses` 不存在 ⇒ 零件无法实例化、无法命名空间化;
  ③ **公差不是确定值** ⇒ 需要"装配 = 一组满足域约束的参数"⇒ 又回到存在性判定(G7)。
- **它逼出了什么设计**:**A2 + A3 + 存在性判定语言**(三件事缺一不可)。
  这是本次案例集中**依赖最深的**一个案例。
- **它证伪了哪条判据**:**证伪 C2**(组合闭包:今天的"组合"只是手工内联,没有装配语义)· 对 C1 负面。

## 案例 17:超算批处理 —— 离线分区

- **处境**:一台 2000 核机器上跑 100 万个参数变体的瞬态响应(单例 4 小时、总量 4×10⁶ 核时);
  要判定:**95 分位的响应是否超过限值**(需要 100 万个样本的统计)。
- **表达**:需要 `partitions` + `coupling` + `coupling.determinism.seed`,以及 **`offline` 后端形态**
  (§17.5:提交 scene → 取回整段 frames)。今天的 `Impl.solver` 字段("builtin"/"chrono"/"mujoco")**从未被读过**
  ⇒ **外部后端形态根本不存在**。
- **判定**:谓词同上;但离线分区**只能宏步显式耦合**(§18.7),因此物理上要求耦合项比主结构"慢"。
- **证据**:应有作业 ID、种子、样本集合的哈希、可复现的取回清单。
- **今天能跑吗**:**不能**。卡在 **B3(场景契约 + ABI + 能力清单)** 与 **A6**;二者都未实现。
- **它逼出了什么设计**:**B3 是必选项**(ADR-0015 后果段:物理求解器不是护城河,必须能外接)。
- **它证伪了哪条判据**:对 C1/C4 负面;支持 C5("链接器"层的扩展性设计是对的,但今天没实现)。

## 案例 18:用户自定义本构 —— UMAT 式

- **处境**:复合材料层合板,用户要自定义一个含损伤变量的本构(拉曼-霍普金斯 + 层间退化),
  写成 `umat.py` 里的一个函数,签名 `(state, props) -> stress, tangent`。
- **表达**:不变量 5 明确禁止"任意表达式/回调"⇒ **不能**直接把 Python 回调塞进 IR。
  ADR-0013/0015 的答案是:律 = **声明式签名 + 验证器 + 体**,体可以是 in-process 可调用体,但**参数必须可张量化**、
  **体不得读全局状态**。落地需要 **A7(律注册表)+ B3(外部 ABI)**。
- **判定**:谓词 `laminate_ok: sigma_11 < 250`;可观测量 `sigma_11`(律注册,ADR-0015 §2)。
- **证据**:应含律的签名校验结果(L2/L3 的量纲与域检查)、前提假设、以及"该律未经验证"的显式标记。
- **今天能跑吗**:**不能**。今天顶层 `laws` 段**不存在且被静默忽略**(案例 5/24 实测);
  若硬写,结果是 UNKNOWN 而不是"律的签名不合法"。
- **它逼出了什么设计**:**A7 + B3**,以及"用户律的信任等级"这一新概念(内建律 vs 用户律要在证书里区分)。
- **它证伪了哪条判据**:支持 **C5**(加律不改语言)—— 但也说明 **C5 的兑现依赖两件未实现的事**。

## 案例 19:传感-反馈闭环 —— 恒温控制的读端

- **处境**:一块 1.2 kg 铝板 + 400 g 加热器;热电偶读板温,控制器按读数驱动加热器;
  要判定:**传感器读数可用**(闭环能闭上)。
- **表达**:`sensor` 关系(端口 `value`,参数 `rate`/`noise`)+ `actuation`。
  **零新增类型**。但 `sensor` 的两个实现(`ideal` tier 0 / `noisy` tier 1)**都没有引擎路径**。
- **判定**:谓词 `sense_ok: value > 0.5`;可观测量 `value`。
- **证据**:应有采样率、噪声模型、读数时间戳。
- **今天能跑吗**:**能(半)**。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R5_sensor_feedback.json --out /tmp/c2art
  ```
  **应看到**:`sense_ok UNKNOWN(可观测量缺失: ['value'])`;
  `assumptions` 含 `relation_not_dynamics:thermistor(sensor/ideal)`。
- **它逼出了什么设计**:ADR-0013 §5 已经点名"**传感实现(反馈链读端)断了**",本次用案例坐实:
  闭环的**读端**没有实现 ⇒ 反馈闭环连表达都表达不出(只能写单开环)。
  另外**反馈的语义**(读端输出 → 律 → 执行器)需要一条**新的端口关系**(否则违反不变量 3 的"只允许局部量")。
- **它证伪了哪条判据**:对 C1 负面(反馈闭环节 express 不出来);对 C5 中性(类型够,实现缺)。

---

# 第二组 · 反例探针(专门用来证伪判据)

## 案例 20:【探针 A】物质 / 组分输运 —— **必须新增关系类型**

> **探针目的:找出一个"现有 11 个关系类型确实装不下"的处境,证伪 C1 并给 C5 划出边界。**

- **处境**:透析单元:进料侧盐浓度 0.2 mol/L,透过侧 0.02 mol/L;膜面积 0.25 m²、渗透系数 3.2×10⁻¹² m²/s;
  压差 0.5 MPa ⇒ 盐透过速率 ≈ 4×10⁻³ mol/s。要判定:**盐回收率 > 0.05 mol/s**。
- **表达**:流动的量是**摩尔流率**(mol/s)。现有端口全集:
  `force` `torque` `velocity` `relative_angle` `relative_velocity` `normal_force` `tangential_force`
  `friction_capacity` `penetration` `slip` `ratio_error` `jam` `torque_in/out` `speed_in/out`
  `grasp_force` `grasp_slip` `heat_flow` `current` `voltage` `drag_force` `lift_force` `reaction` `reaction_force`
  ⇒ **没有任何一个能承载 mol/s**。借用 `electrical_link.current`(A)会被量纲检查挡住;
  借用 `electrical_link` 传"摩尔流"则是**同量纲不同义**(ADR-0026 正是为此而生)⇒ **语义上也不允许**。
- **判定**:谓词 `recovery_ok: species_flux > 0.005`;需要可观测量 `species_flux`。
- **证据**:应含膜面积、渗透系数、驱动力(化学势差或压差)、通量守恒账。
- **今天能跑吗**:**不能**,而且是**响亮地不能**:
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R12_species_transport.json
  ```
  **应看到**:
  ```
  ❌ 静态检查未通过
    [L1:UNKNOWN_RELATION_TYPE] $.relations[permeation].type
        未知关系类型: mass_flow
        期望: rigid_joint, contact, transmission, elastic, actuation, sensor, support, grasp, thermal_link, electrical_link, fluid_coupling   实际: mass_flow
  ```
  ⇒ **这是本项目第一次拿到"词表真的不够用"的实例**,而它发生在**词表层**,不是库层。
- **它逼出了什么设计**:ADR-0002 的不变量("新增场景不允许新增关系类型")需要一条**例外流程**:
  当**被输运的物理量本身不是力/速度/电流/热流**时(质量、摩尔、电荷以外的标量场),
  应当有一个**受限的扩展位**(例如"标量输运关系"族,端口 = 质量流率 + 组分流率 + 驱动力),
  并规定它的**配额与命名规则**;否则空间就会以"滥用 `electrical_link`"的方式悄悄腐化。
- **它证伪了哪条判据**:**证伪 C1**(写不出来)· **给 C5 划出边界**(不是"永远不加类型",而是"加类型要有受限的族与配额")。

## 案例 21:【探针 B】存在性判定 —— "**是否存在**一组参数可行?"

> **探针目的:找出一个"结论是对的、但回答的不是被问的问题"的处境,证伪 C3(沉默)。**

- **处境**:夹爪夹一块 0.15 kg 棉布;真实问题是"**是否存在**一组(夹持力, 摩擦系数),使夹爪既不滑脱、
  又不超过电机力矩上限?" 已知在 (μ=0.4, 保持力 0.6 N) 处夹住了;但 μ=0.2 时会滑脱、μ=0.6 时电机过载。
- **表达**:判定语言今天只有**合取 + 标量比较**(`certificate.parse_assertion` 只切 `and`)。
  写法一(合取):`grasp_hold > 0.5` ⇒ 系统**安静地**在**当前参数**上求值;
  写法二(析取):`grasp_hold > 0.5 or grasp_hold < 0.1` ⇒ **解析器应当大声拒绝**。
- **判定**:存在性判定需要:参数域声明 + 搜索策略 + **不可行性证据**(比"算出来不满足"强得多)⇒ ADR-0015 §3 / ROADMAP Q14。
- **证据**:应含"搜索过的参数域、找到的可行点、或不可行性证书";今天的证书**一个都没有**。
- **今天能跑吗**:**能(半)+ 崩溃**。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R14_exists_question.json --out /tmp/c2art
  python3 -m simspace.cli run ../docs/research/verification/C2_R14b_disjunction.json --out /tmp/c2art
  ```
  **应看到**(第一条):
  ```
  ✅ feasible_now     PASS     value=1.0 threshold=0.5 margin=1.0
  ```
  **第二条 —— 进程崩溃**(不是结论):
  ```
  File ".../simspace/run.py", line 193, in _certificates
      c.verdict = ERROR
  NameError: name 'ERROR' is not defined
  ```
  ⇒ **两条合起来才是完整的破口**:
  ① 合取写法给出 **PASS**,但这个 PASS 回答的是"在当前参数下可行",不是"存在可行点";
     而证书里**没有任何字段**说明"这是在给定参数下求值的"(缺陷 C2-B6:无 provenance)。
  ② 析取写法本该"大声失败",实际是**崩溃**(缺陷 C2-B1:`run.py` 引用了未导入的常量 `ERROR`)。
- **它逼出了什么设计**:**判定语言要长出量词/析取**(G7),而且要有**不可行性证据**;
  这是一个**新的判定层能力**,不是物理能力 ⇒ 它应当单独立一条轨道(建议 **C3-判定语言**,见 gap-roadmap)。
  同时 `ERROR` 常量的导入缺失是**一行修复**,但它属于内核语义 ⇒ 本次**只报告不修**(见 C2_README §缺陷清单)。
- **它证伪了哪条判据**:**证伪 C3(沉默失败)**· **证伪 C6(崩溃)**· 对 C1 负面。

## 案例 22:【探针 C】逐关系证据塌缩 —— 场景级单一量冒充逐关系量

> **探针目的:找出一个"证书里的数字不是它自称的那个关系的数字"的处境,证伪 C4。**

- **处境**:同一只夹爪上挂**两条** `grasp` 关系:
  `grasp_cloth` 抓 0.30 m 处的棉布(应当被抓住);`grasp_cloth2` 抓 1.5 m 处的另一块布(**绝不可能被抓住**)。
  要判定:`grasp_cloth2` 的保持力是否 > 0.5。
- **表达**:`grasp` 关系 + 逐关系可观测量名 `grasp_cloth2_hold`。
  **问题在实现层**:引擎的抓取状态是**场景级单一字典**(`frame["grasp"] = {"hold":…, "attached":…}`),
  `probes.py` 把**同一个值**发给每一条 `grasp` 关系。
- **判定**:谓词 `grasp_cloth2_hold > 0.5`(不带 `depends_on` 与带 `depends_on` 各写一条)。
- **证据**:见证点应当是"哪条关系的哪次抓取";今天的证书**没有任何见证点**(`witness` 为空)。
- **今天能跑吗**:**能 —— 并且跑出假 PASS**。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R9_two_grasps.json --out /tmp/c2art
  python3 ../docs/research/verification/C2_R15_ablations.py     # A5 对照
  ```
  **应看到**:
  ```
  ✅ hold_cloth       PASS     value=1.0 threshold=0.5 margin=1.0
  ✅ hold_cloth2_scoped PASS     value=1.0 threshold=0.5 margin=1.0
  ✅ hold_cloth2_typed PASS     value=1.0 threshold=0.5 margin=1.0
  ```
  A5 对照(证明 cloth2 从未被夹住):
  ```
  夹爪抓取半径 = 0.0554 m;cloth2 质点到夹爪的最小距离 = 1.1601 m
  ⇒ cloth2 从未进入抓取半径(绝不可能被夹住): True
  grasp_cloth_hold  = 1.0
  grasp_cloth2_hold = 1.0  ← cloth2 根本没被夹住
  两个数字是否相同: True
  ```
  ⚠ 还有一个**反向**的破口:`plan` 阶段明确警告
  `⚠ 无法判定的谓词: hold_cloth2_typed: 关系 grasp_cloth2 需要能产出 ['grasp_cloth2_hold'] 的实现`,
  而 `run` 阶段**照样给了 PASS** ⇒ **plan 说"判不了",run 说"PASS"**(见案例 23)。
- **它逼出了什么设计**:抓取状态必须**逐关系**(引擎层 `frame["grasp"]` 改成 `{relation_id: {...}}`),
  并且"实现声称提供"与"探针实际产出"必须用**同一套名字**对齐(案例 23)。
- **它证伪了哪条判据**:**证伪 C4**(无法复核 —— 数字不可信)· 连带证伪 C2(逐关系组合不成立)。

## 案例 23:【探针 D】实现契约 —— `provides` 承诺 vs 探针实际产出

> **探针目的:找出一个"实现层承诺的能力其实不存在"的处境,证伪 C4 并给出一个可量化的体检指标。**

- **处境**:一个齿轮箱,判据是"输出轴转速 > 0"(`speed_out > 0`)。`transmission/mesh_tooth` 明确声明
  `provides=("ratio","ratio_error","jam","torque_out","speed_out","wear_rate")`。
  要判定:**输出轴确实在转**。
- **表达**:`transmission` 关系,`impl_pref` 不写(让选档器自己选)。
- **判定**:谓词 `speed_ok: speed_out > 0`。
- **证据**:应给出转速曲线与见证点。
- **今天能跑吗**:**能 —— 并且 plan 与 run 自相矛盾**。
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R8_speed_out_contract.json
  python3 -m simspace.cli run  ../docs/research/verification/C2_R8_speed_out_contract.json --out /tmp/c2art
  ```
  **应看到**:`plan` ⇒
  ```
  gearAB  -> mesh_tooth  tier=2  满足谓词所需可观测量 ['ratio_error', 'speed_out'] 的最低成本实现
  ```
  `run` ⇒
  ```
  ❓ speed_ok          UNKNOWN  value=None threshold=None margin=None
      原因: 可观测量缺失: ['speed_out'];当前实现集无法判定该谓词
  ```
  ⇒ **plan 说"这个实现能产出 speed_out",run 说"没有 speed_out"**。根因:
  `probes.py` 从不写 `speed_out`(它从帧里的 `bodies[*].omega` 反算速比,却不把转速暴露成可观测量)。
  **全量体检**:
  ```bash
  python3 ../docs/research/verification/C2_R16_provides_audit.py
  ```
  **应看到**:
  ```
  [4] 实现晶格承诺(20 个实现 / 35 个不重复的 provides 名)
      (a) 真的产出了(全局名):10 个
      (b) 只在'关系作用域'下产出(<rid> + 后缀),不是全局名:4 个
      (c) probes.py 里**根本没有**任何地方产出:21 个
  [5] 结论
      实现晶格承诺了 35 个可观测量,其中 25 个(71%)在探针层没有对应产出。
  ```
  另有**一字之差**的实例(缺陷 C2-B7):`registry.py` 里
  `Impl("ideal_source", 0, ("lumped_rigid",), provides=("torque_limit"), ...)` **少一个逗号** ⇒
  `provides` 是**字符串** ⇒ `set(provides)` 得到的是 11 个**字符** ⇒
  `torque_limit` **永远不可能**被认定可产出:
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R17_torque_limit_contract.json
  ```
  **应看到**:`m1 -> ideal_source tier=0  低保真实现 ideal_source 缺少可观测量 ['torque_limit']`。
- **它逼出了什么设计**:**`Impl.provides` 必须是可校验的契约**:
  ① 回归用例断言 `provides ⊆ 探针可产出集合`(体检指标 M1);
  ② 名字空间统一:要么全是全局名,要么全是 `<rid>_<量>` 作用域名(选档器要能解析作用域名);
  ③ 选档器遇到"声称提供但实际没有"的实现时,应降级为 UNKNOWN 并**指名实现**。
- **它证伪了哪条判据**:**证伪 C4**(契约不实)· **削弱 C3**(plan 的"可判定"承诺不实)· 对 C5 有条件支持。

## 案例 24:【探针 E】取窗口语义 —— 声明的判定语义 ≠ 求值的语义

> **探针目的:找出一个"模型里写的判定语义被静默替换"的处境,证伪 C3。**

- **处境**:一条 3 关节臂;判据是"**只看终态**的关节裕度 > 0"(`window.mode = "final"`)。
  动力学过程中裕度会先降到 0.82 再回升到 1.006 ⇒ "全程最小"与"终态"两个口径差 23%。
- **表达**:谓词段写 `"window": { "mode": "final", "tolerance": "1e-3" }`(DESIGN §14.8 的目标形态)。
  **今天 `ir.py` 根本不解析 `window`** ⇒ 谓词里多一个字段,**零诊断**。
- **判定**:谓词 `joint_ok_final: joint_margin > 0` 与对照组 `joint_ok_all: joint_margin > 0`。
- **证据**:证书应当写明"取法 = 终态"并给出终态裕度;今天的证书给的是**全程最小**,且**不说**。
- **今天能跑吗**:**能 —— 并且静默地给错口径**。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R10_window_ignored.json --out /tmp/c2art
  python3 ../docs/research/verification/C2_R15_ablations.py     # A3 对照
  ```
  **应看到**:`joint_ok_final PASS value=0.8190097397116913` 与 `joint_ok_all PASS value=0.8190097397116913`
  —— **两条声明不同取法的谓词给出完全相同的数**。
  A3 对照:
  ```
  全程最小裕度 = 0.8190097397116913
  末帧裕度     = 1.0060725875189882
  证书报出的值 = 0.8190097397116913  (谓词声明 window.mode='final')
  证书 value 等于全程最小值(窗口被忽略): True
  证书 value 等于末帧值  (窗口被消费): False
  ```
  ⚠ 附带的第二处沉默(缺陷 C2-B3):**未知顶层段**同样零诊断 ——
  ```bash
  python3 ../docs/research/verification/C2_R15_ablations.py     # A1 对照
  ```
  ```
  删除 laws/library/uses/containment/space.rules 后 observables 逐位相同 : True
  plan 是否给出任何关于这些段的诊断                                 : 否(静默忽略)
  plan 的诊断总数                                                 : 0
  ```
  ⇒ §14.11 规定的"未知顶层段 → L1 报错"**没有实现**;
  而 `docs/research/verification/README.md` 的 V5 条目写着"今天跑它会被 L1 拒绝(未知顶层段 → 报错,这是 §14.11 的规定行为,不是 bug)"
  —— **该文档描述与实测不符**(实测:它是因为 `DANGLING_PREDICATE_REF` 被拒,不是因为未知段被拒)。
- **它逼出了什么设计**:① `window`(取窗口)是 **DESIGN §14.8 已写进规范但未实现**的字段 ⇒
  要么实现,要么在 L1 **报错**("字段已知但本版本不支持"必须比"字段未知"更响);
  ② 未知顶层段必须 L1 报错(§14.11,缺陷 C2-B3)—— 这是**所有沉默的根**;
  ③ 证书必须写明"取法"(它是**证据**的一部分,不是实现细节)。
- **它证伪了哪条判据**:**证伪 C3(沉默失败)**· 对 C4 有次生影响(证据里的口径没写)。

## 案例 25:【探针 F】验证层的否决式检查 —— 把本来可判定的模型挡在门外

> **探针目的:找出一个"词表够、库也够、却被验证层误杀"的处境,证伪 C6 并量化验证层的假阴性。**

- **处境**:一个 3 kg 钢壳体放在 5 m³ 空气里(`air` 是 `fluid`/`continuum`),问"风阻力是否 < 100 N"。
  `fluid_coupling` 的两个实现:`linear_drag`(tier 1,只支持 `lumped_rigid`)、`resolved_cfd`(tier 3,支持 `lumped_rigid`+`continuum`)。
- **表达**:`hull`(body)+ `air`(fluid/continuum)之间一条 `fluid_coupling`,**不写 `impl_pref`**。
- **判定**:谓词 `drag_ok: drag_force < 100`。
- **证据**:应有"选了哪个实现、为什么"(选档理由)。
- **今天能跑吗**:**不能 —— 而且是被误杀的**:
  ```bash
  python3 -m simspace.cli plan ../docs/research/verification/C2_R11_l2_dof_veto.json
  ```
  **应看到**:
  ```
  ❌ 静态检查未通过
    [L2:DOF_UNSUPPORTED] $.relations[hull_air].impl_pref
        实现 linear_drag 不支持实体 air 的自由度剖面
        期望: 支持 lumped_rigid   实际: continuum
  ```
  ⇒ **L2 遍历了**所有**候选实现**,任一候选不支持该 DOF 剖面就否决整份模型 ——
  而选档器(`select.py`)本来会**正确地**筛掉 `linear_drag`、选中 `resolved_cfd`。
  **同一个模型只要补一行 `"impl_pref": ["resolved_cfd"]` 就能通过**(实测:静态检查通过)。
  ⚠ 诊断的 `path` 指向 `$.relations[hull_air].impl_pref`,而这份模型**根本没有 `impl_pref` 字段** ⇒ 路径本身也是错的。
- **它逼出了什么设计**:L2 的 DOF 检查必须从**否决式**改成**筛选式**:
  "∃ 一个候选实现支持这些实体的 DOF 剖面"(且若有 `impl_pref`,则被偏好的实现必须支持)。
  这是**验证层语义**的改动 ⇒ 按 ADR-0029 的流程,需要一条 ADR + 更新 design-delta §0.4 对齐表。
  **它同时解释了案例 1/2**:风与水的模型今天必须**手写 `impl_pref`** 才能过静态检查 ——
  这直接违反了 ADR-0011 "新现象落在库、用户不需要知道实现细节" 的承诺。
- **它证伪了哪条判据**:**证伪 C6**(该判的判不了)· 削弱 C1(词表与库都够却写不进流程)· **削弱 C5**(加库对用户不透明 ⇒ 用户被迫知道实现 id)。

## 案例 26:【探针 G】组合闭包 —— 两级串联后结论不守恒

> **探针目的:找出一个"A、B 各自可判定、A∘B 不可判定(且结论翻转)"的处境,证伪 C2。**

- **处境**:两级减速器共用一根中间轴:齿轮 A(20 齿)→ B(40 齿)→ C(20 齿),速比 −0.5 与 −2;
  电机以速度律驱动 A(目标 20 rad/s),级间负载 2 N·m 与 1 N·m,齿面间隙 0.002 rad。
  要判定:**速比误差 < 2%**。
- **表达**:一份文档里放 3 个齿轮实体 + 2 条 `transmission` + 3 条 `support` + 1 条 `actuation`。
  **零新增类型、零新增段** —— 这正是"组合"的自然写法。
- **判定**:谓词 `ratio_ok: ratio_error < 0.02`、`no_jam: jam < 0.5`、`torque_ok: torque_out < 40`。
- **证据**:应有**逐级**的速比(两级各自的残差),而不只是"全局最大误差"。
- **今天能跑吗**:**能 —— 并且结论翻转**。
  ```bash
  python3 -m simspace.cli run ../docs/research/verification/C2_R18_two_stage_composition.json --out /tmp/c2art
  ```
  **应看到**(两级串联):
  ```
  ❌ ratio_ok         FAIL     value=0.2433293512452992 threshold=0.02 margin=-11.16646756226496
      归因: transmission_ratio_mismatch — 实测速比 -0.3783 与声明 ratio -0.5000 不一致
  ✅ no_jam           PASS     value=0.0 threshold=0.5 margin=1.0
  ✅ torque_ok        PASS     value=6.074768421623449 threshold=40.0 margin=0.8481307894594139
  ```
  **单级对照(去掉第二级)**:同样三个谓词 **全 PASS**,`ratio_error = 0.0`(精确为 0)。
  ⇒ **组合把一个精确成立的结论变成了 24% 的误差。**
  ⚠ 更糟的是**引擎自己的诊断说没事**:
  ```
  gears: {"gearA|gearB": {"torque": -4.0, "slip": 0.008, "slipping": false, "ratio_error": 2.22e-16},
          "gearB|gearC": {"torque":  1.0, "slip": 0.008, "slipping": false, "ratio_error": 9.99e-16}}
  实际角速度: ω_B/ω_A = -0.4335(应为 -0.5)   ω_C/ω_B = -2.0000(正确)
  ```
  ⇒ 引擎的 `gear.ratio_error` 量的是"**该约束自己投影完之后的残差**"(`engine.py:403-406`),
  不是**最终状态**的残差;后一条约束(第二级)会把前一条的残差覆盖掉,于是内部诊断**结构性地看不见**链式违约。
  证伪实验(把 `backlash` 设为 0、去掉负载、把电机换成力矩律)显示误差随负载变化(0.10 / 0.24 / 0.82),
  **与间隙无关** ⇒ 不是打滑,是**块求解在链上的耦合缺陷**。
- **它逼出了什么设计**:
  ① **链式约束求解**必须迭代到收敛(或做块求解),不能逐约束 Gauss–Seidel 一次过;
  ② **口径唯一真源**:内部诊断与证书必须用**同一个量**,否则"证据化"在组合场景里自我矛盾(§16.4 "档间差异"的同类问题);
  ③ 逐级残差要能分别取证(现在只有一个全局 `ratio_error`)。
- **它证伪了哪条判据**:**证伪 C2(组合闭包)**· **证伪 C4(内部诊断与证书不一致)**· 对 C6 有次生影响(引擎在组合场景里给不出可信结论)。

---

# 第三组 · 元层

## 案例 27:证书的可复核性与机器可读契约

> **探针目的:检验"第三方能否复核"这条 C4 的底线,以及 Agent 能否靠退出码判断发生了什么。**

- **处境**:同一份夹持模型,两套参数:(A) μ=0.4、保持力 0.6 N;(B) μ=0.9、保持力 1.8 N。
  审阅者拿到两份证书,要判断"这份 PASS 是哪一套参数下得出的"。
- **表达**:两份模型文档;谓词 `feasible_now: grasp_hold > 0.5`。
- **判定**:两份都 PASS、值相同(1.0)。
- **证据**:证书字段全集(实测):`assumptions, attribution, evidence, expr, fidelity, margin, predicate, saturation, threshold, unit, value, verdict, witness`
  ⇒ **没有** `provenance`、没有模型哈希、没有 dt、没有种子、没有引擎版本。
- **今天能跑吗**:**能 —— 并且证明"不可复核"**。
  ```bash
  python3 ../docs/research/verification/C2_R15_ablations.py     # A4 / A6 对照
  ```
  **应看到**:
  ```
  两份证书中不同的字段: []
  差异字段里有没有 provenance / 哈希 / 步长 / 种子: False
  ```
  以及退出码:
  ```
  退出码: {'FAIL(gear_jam)': 2, 'UNKNOWN(thermal)': 2}
  DESIGN §21.2 承诺: 0 全通过 / 1 有 FAIL / 2 模型非法 / 3 判定不确定
  ⇒ 两者都是 2: True
  ```
  ⇒ **FAIL 与 UNKNOWN 在进程边界上不可区分**。只读退出码的 Agent 无法区分
  "系统证明了它不行" 与 "系统根本判不了" ⇒ 这正是 C3 想消灭的沉默,在**最外层**又出现了一次。
- **它逼出了什么设计**:
  ① 证书加 `provenance`(引擎/求解器/配置/步长/种子/**IR 哈希**/墙钟)⇒ ADR-0014 / G5 / M2;
  ② CLI 退出码按 DESIGN §21.2 实现(0/1/2/3/4),并把 `ERROR` 与 `UNKNOWN` 分开(缺陷 C2-B8);
  ③ `run.py` 补 `ERROR` 常量导入,消除崩溃(缺陷 C2-B1)。
- **它证伪了哪条判据**:**证伪 C4(不可复核)**· **证伪 C6(退出码不可区分)**。

---

## 附:案例 → 判据 反查表

| 判据 | 支持它的案例 | **证伪**它的案例 | 当前评级 |
|---|---|---|---|
| C1 表达闭包 | 1,2,3,5,7,9\*,10\*,11\*,12,15\*,16\*,17\*,18\*,19,25,26,27 | **20**(必须加类型)· **6**(拓扑改变语言)· **13**(库层无实现)· **4**(无"场"对象) | 部分成立 |
| C2 组合闭包 | 12(单抓取) | **26**(结论不守恒)· **22**(逐关系量塌缩)· **16**(无装配语义) | **不成立** |
| C3 保真闭包 | 1,2,3,5,7,19(UNKNOWN + assumptions) | **21**(存在性被静默改写)· **24**(取窗口被忽略)· **23**(plan 承诺不实) | 部分成立 |
| C4 证据闭包 | 1,2,3,12,19(字段齐) | **22**(假 PASS)· **23**(契约不实)· **26**(内部诊断矛盾)· **27**(无 provenance) | 部分成立 |
| C5 扩展闭包 | 1,2,3,7,19(零新增类型)· 5\*,9\*,11\*,18\*(加律) | **20**(必须加类型)· **6**(必须改语言)· **13**(库覆盖不足)· **21**(判定语言要长量词) | 部分成立 |
| C6 可判定性 | 1,2,3,5,7,19,26,27(都终止) | **21b**(崩溃)· **25**(误杀)· **27**(退出码不可区分) | 部分成立 |

\* = 需要 A1/A2/A3/A6/A7/B1/B3 之后才成立(今天**不能**)。
