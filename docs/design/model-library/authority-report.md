# 权威覆盖率报告 —— 库的"可核对性"从"有条目"升级为"有权威"

> **状态**：现行（2026-12-11 · ADR-0058 落地稿）。
> **机检**：`python3 tools/model_catalog.py --authority-report`（本轮新增；`--json` 可出机读版）。
> **一句话**：`models/catalog.json` 里"有独立权威"的条目数**可度量**了 ⇒ "补权威"从"我觉得补了"
> 变成"从 9/69 到 13/73 的可追进度"。

## 1 · 口径（四个桶，互斥且穷尽）

| 桶 | 判据 | 含义 |
|---|---|---|
| **有独立权威** | `authority != null` | **外部逐字可核的出处**（标准号+式号/表号，或论文 DOI+式号+原文引句） |
| **只有 spec** | `authority == null` 且 `spec != null` | 只有**内部**规格出处（§x.y，本仓库自己的规格）⇒ **别人无法据此核对** |
| **只有 derived** | `authority == null` 且 `spec == null` 且 `supported == true` | 纯内部自洽（既无外部权威也无内部规格） |
| **无出处** | `authority == null` 且 `spec == null` 且 `supported == false` | 反例/夹具/明确未实现（"没有出处"是它的**性质**，不是缺口） |

★ **"有条目" ≠ "有权威"**：今天 69 条里只有 9 条能被外人独立复核 ⇒
**覆盖度按"有条目"统计是虚高的**。

## 2 · 数字（前 → 后）

| 时点 | 条目 | 有独立权威 | 只有 spec | 只有 derived | 无出处 | 覆盖率 |
|---|---|---|---|---|---|---|
| **本轮之前**（2026-12-11 实测） | 69 | **9** | 54 | 0 | 6 | **13.0%** |
| **本轮之后**（打上补丁后实测） | 73 | **17** | 50 | 0 | 6 | **23.3%** |

**本轮补的三条（加四条 T3 自带的外部求解器口径）**：

| 条目 | 补的权威 | 逐字出处 | 容差 | 对拍 |
|---|---|---|---|---|
| `mech.tendon` | 绞盘律（Euler–Eytelwein）**指数的量级** `\|ln(F_out/F_in)\| = μ·θ` | **Micromachines 2025**（CC BY;**PMC11945068**）式 (28) `τ^k_{a_i} = τ^{k−1}_{a_i}·e^{−μθ_{i_k}}`；**IEEE RA-L 2022**（**PMC9415037**）式 (6) `T(s) = …·T_base·e^{−λμθ(s)}` | 相对 `1e-12`（律形 ⇒ 指数必须逐位相同） | `tools/validate/benchmark_tendon.py` |
| `mech.spring` + `asm.preload` | **Hooke 定律**（力/伸长的比 = 刚度）+ **公差带的标准做法** | **Beilstein J. Nanotechnol. 2015**, 6:25671147（DOI `10.3762/bjnano.6.2`;**PMC4311649**）逐字 *"Assuming **Hooke's law**, its spring constant is [5]"*、`k=(0.195±0.002±0.011) N/m`、`F=(11.8±0.4±0.3) µN`、厂商 `k=0.18 N/m`；**ISO 286-1:2010** 标准公差 IT 表（名义尺寸 12 mm ⇒ `IT7 = 18 µm`），旁证 **PLOS ONE 2024**（**PMC11271902**）逐字 *"GB/T 1800.1–2020 (eqv ISO 286–1: 2010)"* | 回代行相对 `1e-9`；权威间一致性 `10%`（权威自述 "in agreement"）；IT 表值 `0`（逐字） | `tools/validate/benchmark_spring_preload.py` |
| `asm.friction` | **库仑律** `f_s = μ_s N` + **μ 的取值口径**（μ 是**算例输入**） | **Micromachines 2025**（**PMC11945068**）逐字 *"f_s = μ_s N"*；**Materials 2026**（**PMC13805746**）逐字 *"A friction coefficient of 0.3 was adopted"*；**Adv. Sci.**（**PMC13811706**）逐字 *"average friction coefficient of 0.088 ± 0.009"*；干摩擦带 **0.81–0.98**（**Materials 2026; PMC13514781**） | `μ` 原样输出 `0`（逐字）；判据行 `1e-12` | `tools/validate/benchmark_friction.py` |
| 四条 **T3 挂载点** | **外部求解器的标准/权威口径** | `NASA-STD-7002B` §4.2.4 / §4.2.5、`NASA-STD-7009B` §4.2.3（公开 PDF，逐字条款）、`PMC13814368` 式 (4)、`Lubricants 2019` 7(4):29 | 见 `docs/design/model-library/t3-mounts.md` §1–§4 | 挂载点**不实现** ⇒ 无对拍（诚实：无 `ours` 可打） |

★ **口径纪律**（ADR-0058 §决策 3/4）：
- **推导与算例输入不算权威** ⇒ 预紧链公式 `F = k·(名义间隙 + 就位微移)`、滑移步长 `1e-6`、
  腱的弹性侧一律登记成 **derived 行**（`reference=None`），**不冒充权威**；
- **回代口径必须标明**：Hooke 那一行的 k 与 F 同出权威（伸长量 Δy = F/k 由权威自身数字反推）
  ⇒ 验的是"公式回代"，**不是**独立对拍 ⇒ 脚本 note 里逐字标明；
- **符号口径差必须登记**：`mech.tendon` 的合同是绞盘侧 `e^{+μβ}`，两篇公开文献给的是走向衰减
  `e^{−μθ}` ⇒ 只比**量级**（符号是合同选择，见 `docs/design/library-gap-ledger.md` §M3）。

## 3 · 按物理域（打补丁后实测）

| 物理域 | 有独立权威 | 只有 spec | 只有 derived | 无出处 | 合计 |
|---|---|---|---|---|---|
| geometry | 0 | 1 | 0 | 0 | 1 |
| contact | 5 | 4 | 0 | 1 | 10 |
| friction | 2 | 1 | 0 | 0 | 3 |
| elastic | 3 | 1 | 0 | 0 | 4 |
| strength | 1 | 0 | 0 | 0 | 1 |
| kinematics | 2 | 4 | 0 | 0 | 6 |
| thermal | 2 | 3 | 0 | 0 | 5 |
| fluid | 2 | 4 | 0 | 0 | 6 |
| electromagnetic | 0 | 1 | 0 | 0 | 1 |
| sensing | 0 | 7 | 0 | 3 | 10 |
| fixtures | 0 | 24 | 0 | 2 | 26 |

★ **最该补的域**：`sensing`（10 条，0 权威）· `kinematics`（6 条，2 权威）· `thermal`/`fluid`（各 2/5–6 条）。
`fixtures` 域（26 条反例）**不算缺口**——反例的"没有出处"是它的性质。

## 4 · 目标与进度

| 目标 | 数字 | 状态 |
|---|---|---|
| 本轮目标 | 有独立权威 **≥ 13/73** | ✅ 达成（**17/73**，多出的 4 条是 T3 挂载点自带的外部求解器口径） |
| 下一轮候选 | `sensing` 域 7 条 + `kinematics` 域 4 条 ⇒ +11 ⇒ **28/73 ≈ 38%** | 未开始（**待 Lead 定优先级**） |
| 长期 | 把"只有 spec"这条大头（50 条）分批换成"有独立权威" | 未开始 |

★ **进度怎么追**：改一条 catalog 条目的 `authority` ⇒ 跑
`python3 tools/model_catalog.py --authority-report` ⇒ 数字自己会动。

## 5 · 诚实缺口（本轮**没有**核到的东西）

1. **ISO 286-1:2010 的条款号/表号未核**（只按**表值**引用 `IT7 = 18 µm`；本仓库的转录在
   `tools/validate/fit_chain.py::IT_TABLE`，由 `PLOS ONE 2024`（PMC11271902）的
   *"GB/T 1800.1–2020 (eqv ISO 286–1: 2010)"* 独立旁证等价关系）；
2. **ISO 15242 / ISO 15243（EHL 油膜）全文未核** ⇒ `lubrication.ehl_film` 只引公开文献口径；
3. **手册级 μ 表未核**（Machinery's Handbook / ASM Handbook / 厂商样本在线不可核）
   ⇒ μ 口径只到"公开论文里**逐条带材料对与工况**的取值"，**不声称**是手册取值范围；
4. **弹簧刚度本身的公差带**（如 EN 13906 系列）与厂商样本未核 ⇒ `mech.spring` 只引 Hooke 律 + 一个实测算例；
5. **`mech.tendon` 的"走向 vs 绞盘"符号差**没有权威裁决 ⇒ 只登记（§M3），不改合同；
6. **对拍里的 `ours` 是"逐字转录 + 转录保真闸门"**（脚本 grep `kernel-rs/src/fixtures.rs` 的表达式，
   漂了就红），**不是**运行期取值（实现是 `extern "C"`，脚本里没法直接调）
   ⇒ 端到端取值仍是缺口。
