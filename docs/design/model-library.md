# 模型库目录（model catalog）—— 字段说明 · 域清单 · 缺口登记

> **状态**：现行（2026-12-11 · ADR-0058 同步：T3 档落位 + 权威覆盖率可度量）。**不是真源**：条目本身的真源是
> [`kernel-rs/src/fixtures.rs`](../../kernel-rs/src/fixtures.rs) 的 `library_manifest()`（逐字提取，不许手抄漂移）；
> 目录只是它的**登记与检索面**。
> **一句话**：把内核里 **69** 条模型条目（登记面）组织成按物理域组织的可查询目录 `models/catalog.json`，
> 配检索/校验工具 `tools/model_catalog.py`；条目数以 `--validate` 为准（**69 条**；另有 **4 条 `tier=T3` 挂载点**
> 待 Lead 打补丁后进目录 ⇒ **73 条**，见 [`model-library/t3-mounts.md`](model-library/t3-mounts.md) §6）。
> **两条新口径**（2026-12-11）：**T3 = "框架算不了"的一等状态**（挂载点，不是缺陷）·
> **"有条目" ≠ "有权威"**（覆盖率用 `--authority-report` 量，见 [`model-library/authority-report.md`](model-library/authority-report.md)）。

## 1 · 命令与输出摘要（2026-12-08 实测）

```bash
python3 tools/model_catalog.py --validate
#   [PASS] 目录 schema: 69 条,字段齐全,无重名
#   [PASS] depends: 引用存在,无自环
#   [PASS] 双向核对: fixtures.rs 67 条 ↔ 目录 69 条,逐条一致
#   == validate: 0 项失败        （退出码 0）
python3 tools/model_catalog.py --list          # 77 行 + 尾行 "== 77 条 / 共 77 条"
python3 tools/model_catalog.py --domain contact
#   asm.preload / asm.contact_eval / asm.contact / asm.gap_criterion /
#   le.support_contact / le.hertz_contact / mech.finger_pad  —— 10 条 / 共 77 条
python3 tools/model_catalog.py --tier T1 --json
python3 tools/model_catalog.py --unsupported   # 10 条,逐条给原因
python3 tools/model_catalog.py --gaps          # 11 条缺失物理原语
python3 tools/model_catalog.py --id le.hertz_contact   # 单条 JSON 详情
python3 tools/model_catalog.py --authority-report   # 权威覆盖率(2026-12-11 新增):按域分四桶 + 逐条列出
#   有独立权威 17 条(22.1%) · 只有 spec 55 条 · 只有 derived 0 条 · 无出处 5 条   ⇒ 17/77
python3 tools/model_catalog.py --validate --catalog <别的目录.json>   # 2026-12-11 新增:补丁自检(不碰共享文件)
```

**--validate 是双向核对**：① fixtures.rs 每条都在目录（缺一报红）；② 目录每条都能在
fixtures.rs 找到（多一报红）；③ 逐条比对 kind/scope/reads/writes/summary/spec 不漂移；
④ 目录自身 schema（字段齐全 / tier·domain·kind 合法 / supported=false 必须带原因）；
⑤ depends 引用存在 + 无自环。**负向测试已做**：删一条 + 改一个 summary ⇒ 2 项 FAIL、退出码 1。

## 2 · 字段说明（catalog.json 逐条 17 字段）

| 字段 | 含义 | 来源 |
|---|---|---|
| `id` / `version` | 条目身份（`id@version`） | fixtures.rs 逐字提取 |
| `kind` | function \| criterion \| contact \| load（+fixture 反例沿用原 kind）· **primitive**（库内原语/挂载点，**不进 C ABI** ⇒ 不在注册表）· **external**（T3 挂载点，2026-12-11 在 `KINDS` 里**预留**，本轮 T3 条目取 `primitive` ⇒ 门禁零改动，见 [ADR-0058./model-library/t3-mounts.md)） | 逐字提取（`SIMSPACE_CALL_*` 映射）；primitive/external 由登记判定 |
| `tier` | **T1 闭式**（代数式/判据，一步算完）· **T2 逐帧积分**（状态量随步推进：欧拉积分/滞后/状态机）· **T3 需外部求解器**（**"框架算不了"的一等状态**：2026-12-11 起有 **4 条**挂载点——`lubrication.ehl_film` · `impact.impact_response` · `modal.free_vibration` · `fem.structural_elastic`，**只登记 + 契约，不实现**，见 [`model-library/t3-mounts.md`](model-library/t3-mounts.md)）· **fixture**（反例/夹具，供机检用） | 人工判定（依据 = 条目 summary + 源码实现形态）；T3 约定由 `--validate` 机检（`tier=T3 ⇒ supported=false + reason + authority`） |
| `domain` | 10 物理域之一 + `fixtures`（反例库专用域，见 §3） | 人工判定 |
| `scope` | member \| pair \| declaration（conf.* 通用件按源码原样记 `declaration`） | 逐字提取 |
| `reads` / `writes` | 量的清单 | 逐字提取 |
| `time_scope` | 目录层一律 `null`（时间作用域由**空间定义声明**，不是模型的固有属性） | 口径 |
| `summary` | 一句话描述 | 逐字提取 |
| `spec` | 规格出处（`conformance/fixtures.md` 的 `§x.y`）；无则 `null` | 逐字提取（空串→null） |
| `authority` | **权威对拍** `{source, note}` 或 `null`（**没有对拍就 null，不编**）。★ **只认逐字可核的出处**（标准号+式号/表号，或论文 DOI+式号+原文引句）；**推导与算例输入不算权威** | 人工；2026-12-11 实测 **9/69 条**非 null（补 `mech.tendon`·`mech.spring`·`asm.preload`·`asm.friction` 四条 ⇒ **13/73**，见 [`model-library/authority-report.md`](model-library/authority-report.md)） |
| `supported` + `supported_reason` | 可交付与否；false 必须带原因（无规格 / 反例不可交付） | 人工（依据 = fixtures.rs 内"⚠ 无规格"标注 + 反例性质） |
| `unit` | 条目**主输出量**的 SI 单位（N / Pa / m / rad / K / 1 等）；夹具类记 `1` | 人工 |
| `tags` / `depends` | 检索标签 / 依赖的其它条目（引用存在性由 --validate 核对） | 人工（保守：只登记明确的） |

**诚实口径**：`tier`/`domain`/`unit`/`tags`/`depends` 是**登记判定**不是源码事实——判定依据写在这里，
有争议以 fixtures.rs 源码为准；`supported=false` 的 **10 条**：asm.aggregate_criterion（故意违约反面）、
conf.setter_zero · conf.pair_contact（⚠ 无规格）、sub.* 三条（⚠ 无规格）、四条 T3 挂载点
（框架**显式拒绝**，见 `model-library/t3-mounts.md`）。★ `le.support_contact` 的规格在
`conformance/store-checks.md §41`（已把规格行补到与实现一致）⇒ 2026-12-13 起它**有规格且可交付**
（`spec` 已填、`supported=true`）⇒ **不再算"无规格"**。**没有条目虚填 authority**：2026-12-13 实测
**17 条**非 null（其余 60 条为 `null`）⇒ 覆盖率用 `--authority-report` 量（**17/77 = 22.1%**）；
★ **"有条目" ≠ "有权威"**。

## 3 · 十一个域（10 物理域 + fixtures 反例域）与"已有什么/缺什么"

| 域 | 已有（条目） | 缺什么（→ `--gaps`，11 条原语已登记） |
|---|---|---|
| geometry 几何 | le.laser_cut（能量⇒切缝/刻深） | 齿面接触斑沿接触线积分（归 contact 记） |
| contact 接触力学 | asm.preload · asm.contact_eval · asm.contact · asm.gap_criterion · le.support_contact · le.hertz_contact · mech.finger_pad · **impact.impact_response（T3 挂载点 · 冲击/互补接触 · 手册 §6 D-5）** | 接触斑沿线积分（**EHL 油膜已由 `lubrication.ehl_film` 挂载点占位**，见 [t3-mounts.md](model-library/t3-mounts.md) §1） |
| friction 摩擦/传动损失 | asm.friction（★ 2026-12-11 补权威：库仑律 + μ 取值口径）· mech.tendon（★ 补权威：绞盘律）· mech.bend_loss | 齿面摩擦效率随工况（mech.gear_ratio 的 efficiency 是常量） |
| elastic 变形/刚度 | asm.seat_shift · mech.spring（★ 补权威：Hooke 律 + ISO 286-1 公差带）· **modal.free_vibration（T3 挂载点）** · **fem.structural_elastic（T3 挂载点）** | 轴挠曲与支承刚度（梁模型/轴承刚度） |
| strength 强度疲劳 | **无**（域空） | 应力集中系数 · 疲劳 S-N 与点蚀 |
| kinematics 运动学/传动 | le.gcode_motion · mech.revolute · mech.gear_ratio · mech.overrunning_clutch | （缺齿廓真形啮合：接触斑与 EHL 已记 contact） |
| thermal 热学 | le.laser_heat · le.gantry_tilt · conf.cross_heat | 导热/对流/辐射/接触热阻 · 相变 |
| fluid 流体/气体 | conf.fan_curve · conf.channel · conf.air_flow · conf.fan_force · **lubrication.ehl_film（T3 挂载点 · EHL 油膜/最小油膜厚度）** | （基本缺口已由 thermal/contact 覆盖登记；EHL 已由挂载点占位） |
| electromagnetic 电磁 | mech.motor（直流力矩-转速） | 步进电机细分与编码器量化 |
| sensing 传感/控制/统计 | le.projector_pose · le.axis_closed_loop · mech.freeze · 各 criterion（abs/min/range/fidelity/ratio/gap） | 蒙特卡洛（不确定性传播） |
| fixtures 反例域 | conf.* 30 条 + asm.aggregate_criterion（31 条） | ——（反例库，非物理模型；`--domain fixtures` 可列） |

## 4 · 目录条目示例（`--id le.hertz_contact` 摘录）

```json
{ "id": "le.hertz_contact", "version": "1.0", "kind": "contact", "tier": "T1",
  "domain": "contact", "scope": "pair",
  "reads": ["contact_force","contact_length","curvature_a","curvature_b",
            "modulus_a","poisson_a","modulus_b","poisson_b"], "writes": [],
  "summary": "接触扩展(L3):Hertz 线接触闭式(带宽/最大压力/最大剪应力/von Mises)…",
  "spec": null,
  "authority": { "source": "kernel-rs/src/hertz.rs(权威对拍基准,benchmark M)",
                 "note": "Ciulli 2019 Lubricants 7(4):29;Kang 2023 Machines 11(2):150 式(27)–(31)…" },
  "supported": true, "unit": "Pa", "tags": ["hertz","line-contact","L3"], "depends": [] }
```

## 5 · 边界（诚实声明）

1. `--validate` 的"逐条一致"只核对**可逐字提取的字段**；tier/domain 等**登记判定字段**没法从源码核对
   ⇒ 它们的口径就是本文 §2 的表，改判定先改登记再改这里。
2. `tier=T3` **不再是空档位**（2026-12-11 · ADR-0058）：四条"框架算不了、但工程要算"的物理
   （EHL 油膜 / 冲击·互补接触 / 模态 / FEM）以**挂载点**落位——**只登记 + 契约，不实现求解器**，
   且**不进 C ABI、不进注册表**（⇒ 调用方拿不到"看起来能跑、其实判不了"的物理）。
   契约见 [`model-library/t3-mounts.md`](model-library/t3-mounts.md)；机检见 `--validate` 第 4 项。
3. `conf.*` 的 scope 是源码里的 `declaration`（由空间定义声明），没硬映射进 member/pair/global。
4. `depends` 是保守的显式依赖（数据流上的前置条目），不是完整调用图；目录工具只核"引用存在 + 无自环"。
5. 本目录**不改扩展 C ABI、不改三动作与装载两阶段**——纯登记面。
6. ★ **"有条目" ≠ "有权威"**（2026-12-11）：目录 69 条里只有 **9 条**有独立权威（13.0%）⇒
   覆盖率用 `python3 tools/model_catalog.py --authority-report` 量（按域分四桶 + 逐条列出），
   报告见 [`model-library/authority-report.md`](model-library/authority-report.md)。
