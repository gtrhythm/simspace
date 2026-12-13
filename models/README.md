# models/ —— **模型库目录（框架第一等公民）**

> **状态**：现行（2026-12-08 · task-44 起从"app 模型归属地"升格）。条目真源 = 
> [`kernel-rs/src/fixtures.rs`](../kernel-rs/src/fixtures.rs) `library_manifest()`；目录登记 = 
> [`catalog.json`](./catalog.json)；检索/校验 = `python3 tools/model_catalog.py`；
> 字段口径与域清单 = [`docs/design/model-library.md`](../docs/design/model-library.md)。

## 1 · 这个目录是什么

框架正在被推进成「**机制 + 物理模型库 + 定义语言**」。本目录是**模型库目录**：
把住在 `kernel-rs/src/fixtures.rs` 里的全部 **77 条**模型条目（asm 7 / conf 31 / le 9 / mech 12 /
gear 4 / sub 3 / cs 3 / contact·law·heat·gas 各 1 / 四条 T3 挂载点）
按**物理域**组织成可查询、可组合的登记面——机制（内核 runtime/loader/records/…）与模型
（条目）在**登记层面**分开；代码搬家（内核瘦回"机制"）仍是待拍板项（见 §4）。

```bash
python3 tools/model_catalog.py --list          # 全部条目
python3 tools/model_catalog.py --domain contact # 按物理域
python3 tools/model_catalog.py --validate       # 双向核对(缺一即非零退出)
python3 tools/model_catalog.py --gaps           # 缺失物理原语清单
```

## 2 · tier 三层含义（+ fixture 档）

| tier | 含义 | 判定口径 |
|---|---|---|
| **T1** | **闭式**：代数式/判据/查表，一步算完，无状态推进 | 例：le.hertz_contact（Hertz 线接触闭式）、mech.spring（F=k(L−L0)）、各 criterion |
| **T2** | **逐帧积分**：有状态量随步推进（欧拉积分/一阶滞后/状态机），精度与步长耦合 | 例：le.laser_heat（一阶滞后）、mech.revolute（半隐式欧拉）、mech.gear_ratio（last_dir 回差状态） |
| **T3** | **需外部求解器**：闭式与逐帧都够不着，要外部数值求解（FEM/LTCA/EHL 求解器等） | **4 条挂载点**：`lubrication.ehl_film` · `impact.impact_response` · `modal.free_vibration` · `fem.structural_elastic`（**只登记 + 契约，不实现** ⇒ `supported=false` + 显式拒绝理由；见 [`docs/design/model-library/t3-mounts.md`](../docs/design/model-library/t3-mounts.md)） |
| **fixture** | **反例/夹具**：故意违约的条目，供机检与训练用，不是物理模型 | conf.* 31 条 + asm.aggregate_criterion + sub.* 三条 |

## 3 · supported=false 的登记口径

**"登记在册" ≠ "可交付"**。`supported=false` 必须带 `supported_reason`，当前 **10 条**（共 77 条）：
1. **无规格出处**（fixtures.rs 内已标"⚠ 无规格"：conf.setter_zero · conf.pair_contact · sub.* 三条）——
   纪律第 3 条的显式登记形态；
2. **反例不可交付**（asm.aggregate_criterion：故意跨作用对象读，登记供机检用）；
3. **T3 挂载点**（4 条：框架**显式拒绝**，不得静默给 0 —— 见上表）。
其余 **67 条** `supported=true`。

★ **authority 不虚填**：实测 **17 条**有独立权威（外部逐字可核的出处）⇒ **17/77 = 22.1%**
（`python3 tools/model_catalog.py --authority-report` 量）；有权威的只有 1 条是**对拍**类
（le.hertz_contact：kernel-rs/src/hertz.rs · benchmark M · Ciulli 2019 / Kang 2023），
其余是**文档/标准型**出处。★ **"有条目" ≠ "有权威"**。

## 3b · 读集/写集的字面口径（★ `null` ≠ `[]`）

| 写法 | 含义 | 例子 |
|---|---|---|
| `"reads": ["a","b"]` | 该模型**固定**读这两个量（**能力面**：它可能读的量） | `le.laser_heat` 读 `laser_power` `duty` … |
| `"reads": null` | ★ **读集由空间定义声明**（这个模型**没有固定读集**） | `conf.formula`（公式与参数表写在空间里 ⇒ 读哪些量由空间逐次声明） |
| `"reads": []` | 这个模型**一个量都不读** | `conf.setter`（通用写者：只写不读） |

⇒ ★ **`null` 与 `[]` 语义不同**，不许互相顶替。
⇒ 机检：`tools/validate/check_space_library_reads.py`（**L-11**：空间读集 ⇄ 清单读集对账；
  `null` 条目**跳过对账但必须点名**，不许静默豁免）·
  `tools/validate/check_library_truth.py`（三方一致；`null` 与 `[]` 在**归一**后等价 ⇒
  `kernel-rs/src/fixtures.rs` 的 Rust 字面量 `None` 与 `[]` 不区分这两种语义 ⇒
  **区分由清单承担**，Rust 侧保持 `Option<&[&str]>` 不动 ⇒ **C ABI 不变**）。

## 4 · 纪律（沿用 2026-12-08 立的四条，未变）

1. **新的应用物理模型写在这里（先登记进 catalog.json），不写进 `kernel-rs/`**。
2. 模型仍按**扩展 ABI** 提供（`id@version` + `kind` + `scope` + `reads/writes` + `time_scope`）⇒ **C ABI 不变**。
3. 每个条目都要有规格出处（`spec` = `§x.y`）；写不出来 ⇒ `supported=false` + 原因，**不许静默**。
4. 权威对拍（`authority`）与"发现登记"两道闸门照旧（`tools/validate/benchmark_gate.py`）；
   `tools/model_catalog.py --validate` 的**双向核对**是目录与源码不漂移的机检。

★ **待拍板**（不变）：
  - **A**：`kernel-rs/` 里的 app 模型整体搬到本目录 ⇒ 内核瘦回"机制"。
  - **B**：`kernel-rs/src/hertz.rs` 的定性 —— reference（对拍基准）还是框架级共享物理。
