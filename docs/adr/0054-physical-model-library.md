# ADR-0054 · 物理模型库（框架的第一等公民）

状态:草案(2026-12-08)· 日期:2026-12-08
- 关联:docs/design/layer-contract.md §5b · docs/design/model-library.md · docs/design/goal-ledger-3.md §3g
- 用户口径(2026-12-08):**希望物理模型成为框架的第一等公民**；终局是「**物理模型库 + 定义模式**」⇒ 用简单表达构建复杂、多维的世界，做真实的高速仿真。
- 实现:models/(目录与 catalog)· kernel-rs/src/models/(库实现)· tools/model_catalog.py(检索与双向核对)· docs/design/perf-baseline.md

## 背景

今天模型条目平铺在 `kernel-rs/src/fixtures.rs`（**61** 条：le 9 / mech 12 / asm 7 / sub 3 / conf 30 反例）与 `kernel-rs/src/le_v1.rs` 里，
另有 `kernel-rs/src/hertz.rs`（接触权威参考实现）与 `kernel-rs/src/contact.rs`（接触编排）。

问题不是"物理在框架里"，而是**"库"没有形态**：

1. 无目录、无域、无标签、无版本线、无依赖声明 ⇒ **不可检索、不可组合、不可按物理域复用**；
2. **"库里有这条"与"这条在框架内可用"混为一谈** ⇒ 框架做不到的物理（EHL 油膜、冲击、互补接触、齿面接触斑积分）也会以"能调用的条目"的面目出现；
3. 每条模型缺**统一元数据**：出处（权威对拍）、规格（§x.y）、量纲、算法规格（T1/T2/T3）、支持与否；
4. **"高速"没有口径** ⇒ `advance` 与 `hot_loop` 的差（每步固定开销）没有常设基线。

## 决策

1. **模型库 = 框架的第一等公民**：新增 `models/`（目录 + `catalog.json`）与 `kernel-rs/src/models/`（实现）；
   每条条目必须登记：`id@version` · `kind` · `tier` · `domain` · `scope` · `reads` · `writes` · `time_scope` ·
   `summary` · `spec`(§x.y) · `authority`(逐字出处+容差) · `supported`(true/false+reason) · `unit` · `tags` · `depends`。
2. **域按物理域，不按设备**：10 个域（geometry / contact / friction / elastic / strength / kinematics / thermal / fluid / electromagnetic / sensing），
   另设 `fixtures` 域放 `conf.*`（**反例库，不是物理模型**）⇒ 跨设备复用才是"库"的意义。
3. **`tier` 决定它能不能进 ABI**：
   - **T1 闭式** ⇒ 可直接作为扩展条目（闭式解，一次算清）；
   - **T2 逐帧积分** ⇒ 读上一帧状态、写这一帧状态（须显式一步延迟，见 `MODEL.md` C6）；
   - **T3 需外部求解器**（EHL、冲击、互补接触、模态、有限元）⇒ **不进 ABI**，只提供挂载点 + 未覆盖声明；
   - `fixture` ⇒ 反例夹具，用于触发错误码。
4. **`supported=false` 的条目不进 ABI** ⇒ 调用方不会拿到"看起来能跑、其实判不了"的物理。
5. **出处唯一**：catalog 的 `authority`/`supported` 与 `apps/*/catalog/fidelity.json` 的覆盖表/`known_uncovered` 是**同一套记账的两个面**
   ⇒ 一个"发现"只有一处出处（L6 与 L2 对齐）。
6. **机制不动**：L0 机制、扩展 C ABI、三动作、装载两阶段**一律不变**；**不新增系统概念**；
   新模型**不新增请求通道**（仍是八通道）⇒ R1–R3 / 精确档 / 装配门禁不受影响。
7. **`hertz.rs` 的定性**：它是**库里的权威参考实现**（既作 `le.hertz_contact` 的对拍基准，也可被别的条目引用），
   在手册里写明"**库内容，不是内核机制**"。
8. **crate 结构暂不动**：模型库先以"目录 + catalog"形态成立。crate 级拆分需先抽出独立 ABI 头 crate（否则 kernel 与 models 互相依赖 ⇒ 成环）⇒ 单独一条 ADR。

## 理由

- **可检索才叫库**：域/标签/tier/依赖是"用简单表达拼复杂世界"的前提；没有它，加物理只是加行数。
- **`tier` 与 `supported` 是两条最关键的新字段**：它们让"库里有"与"框架内可用"**不是一回事** ——
  这正是今天把"框架做不到的物理"混进可调用面的根因。
- **出处唯一**防止 L6（人写的承诺）与 L2（实现）各说各话 ⇒ P-A 差集机检的思路延伸到库层。
- **机制与内容分开** ⇒ 换模型不影响 ABI；换机制不影响模型库 ⇒ 边界可长期守。

## 后果

**得到什么**
- 模型可按**物理域**检索与组合 ⇒ "用简单表达拼复杂世界"有了载体（先例：齿轮啮合 = 几何 + 运动学 + 接触 + 强度四类条目挂一个成员对）。
- **T3 与 `supported=false` 的条目不进 ABI** ⇒ 框架"做不到的物理"不再以"可调用条目"的面目出现；手册 §6 的三条不支持获得**结构化落点**。
- 出处唯一（catalog ⇄ fidelity）⇒ L6 的承诺可追责。
- `perf_probe` 常设化 ⇒ "高速"从口号变成可核对基线。

**付出什么**
- 多一份**人要维护的目录**（catalog.json）⇒ 它自己会漂 ⇒ 必须有双向核对机检（`--validate`）⇒ 否则比没有目录更危险。
- crate 结构仍是半吊子（目录级库、crate 级仍单 crate）⇒ 已知代价。
- 新增两个字段（`tier`/`supported`）⇒ 任何检查"库里有什么"的脚本都要跟着理解它们。

## 备选

1. **保持平铺、只加注释**：最省事 ⇒ 但"库"不可检索、不可组合，`supported` 无处安放 ⇒ 否决。
2. **立刻拆 crate（kernel + models 两个 crate）**：边界最干净 ⇒ 但需要先抽出独立 ABI 头 crate，否则两者互相依赖成环 ⇒ 工作量与风险都大 ⇒ **延后为单独 ADR**。
3. **把 app 模型搬出框架、只留机制**：边界最"干净" ⇒ 但**与用户口径相反**（用户要物理成为框架的第一等公民）⇒ 否决；改为"内容与契约分开"：机制与 ABI 不动，模型库在框架内可检索可组合。

## 反例与代价（诚实记账）

1. **目录级与 crate 级分离会让"库"长期半吊子** ⇒ 已知代价；随时可切（需先抽 ABI crate）。
2. **catalog 会成为新的"人写的承诺"** ⇒ 风险与 L6 同源 ⇒ 必须有**双向核对**机检（`tools/model_catalog.py --validate`：
   fixtures.rs ↔ catalog 互查），否则 catalog 会漂。
3. **T3 的物理永远"不可见"** ⇒ 这是诚实的边界（D-5 等"缺的是解法"的问题），不是缺陷。

## 复核触发条件

- 出现**第二个**需要独立 ABI crate 的使用者 ⇒ 触发 crate 级拆分评估；
- 出现**第三个**设备共用同一条库条目 ⇒ 验证 `domain` 维度确实比 app 维度更有效；
- 对拍门禁出现"公式对、结论对、但**出处对不上**"的行 ⇒ 触发 §决策 5 的记账统一复核。
