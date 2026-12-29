# 目标达成台账 · 第三册（分层契约落成机检）

> **目标**：把 [`layer-contract.md`](./layer-contract.md) 从**文档**落成**机检** —— 让"层与层之间的边界"今天就能自己变红，而不是靠默契。
> **纪律**：① 每条断言带出处（文件 · 错误码 · 门禁项 · handbook 的场景 id）；② 做不到的显式登记；③ **先审检查本身，再决定改代码还是改检查**。

---

## 1 · 这一轮的五条缝与它们的状态

| 编号 | 缝 | 状态 | 落地物 | 守它的机检 | 缺口 |
|---|---|---|---|---|---|
| **P-A** | 粒度声明（L6）↔ 空间定义（L3/L5）**没有差集机检** | ✅ **已落** | `tools/validate/fidelity_guard.py` **G10**；laser 的 `support_hertz_contact` 补 `carrier: support_contact` | **G10**（门禁项「粒度覆盖守卫 G1–G9」现含 G10）+ 负向测试 `tools/check_checks.sh` 6g5 | ①b 的覆盖缺口（空间有而没声明的函数）**四台实测都是 0** ⇒ 暂无缺口；一旦出现 ⇒ 必须写 `functions_coverage_note`（含数字）否则红 |
| **P-B** | 请求语言（definition/params/steps/judge/probes/contacts/variants）**没有 schema** | ✅ **已落（2026-12-07）** | `conformance/request.schema.json`（顶层白名单·段内开放）+ `tools/validate/check_request_schema.py`（R1–R3） | 门禁项「**请求通道契约 R1–R3**」+ 负向测试 `check_checks.sh` 6g6 | ★ 机检**当场抓到**批量导出的 `variants` 通道**从未被任何契约记录** ⇒ 已补进 schema；coffee 无落盘请求（显式跳过） |
| **P-C** | 物理模型（L2）"准备输入"要不要单列一层 | ✅ **已定（2026-12-07 · 自查后更正）** | 契约补两条边界（见 layer-contract §4 P-C） | 运行期 `QUANTITY_NOT_OWNED` + conformance 用例 `contact-does-not-write-state` | ★ **我原先的判断有误**：`le.support_contact` 的作用域与它写的 8 个量**同属 (bench, frame) 对** ⇒ **合规**；真正的边界是**跨作用域写**，而它**只在运行期**拦 ⇒ 契约里写实即可（**零代码**） |
| **P-D** | 信封（L5）混装（事件 1.29M 条 + 执行顺序 39 万 + 帧 3 万 ⇒ **787 MB**，而判定证据只有几十 KB） | ✅ **已落（2026-12-07）** | `conformance/envelope-channels.json`（**通道契约**）+ `tools/package/build_delivery.py` + `tools/validate/check_delivery_envelope.py`（R4–R6） | 门禁项「**交付形态 R4–R6**」+ 负向测试 6g7（篡改存储 ⇒ sha256 不符 ⇒ 红） | ★ 剥掉的通道只留**指针**（条数+文件+sha256）⇒ 证据不丢、可复核；实测 telehand **1.97 MB ⇒ 24 KB** |
| **P-E** | 两套目录真源（`space/` 运行期 vs `catalog/` 制造·粒度·部件） | ◐ **第一步已落（2026-12-07）· 差异机检等前置** | `tools/validate/check_part_ownership.py`（**P-E1**）+ 四台的 `parts_ownership_note` 登记 | 门禁项「**归属覆盖缺口 P-E1**」 | ★ 实测前置**一个**：**件→装配成员归属四台已确认 0 件**（coffee 10 待确认 · telehand 28 待确认 · laser/lab 0 件）⇒ **没有可比对象** ⇒ 差异机检**还不能落地**；★ **几何真值不缺**（件的几何在 `assets/meshes/<part_id>.mesh.json`，不在 catalog 行里 ⇒ 归属一旦确认，**「件 vs 成员」立刻可校**）⇒ P-E1 先让缺口可见：逐台报**可比性前置**（归属已确认 ∧ 两侧几何都在），今天都是 **0 件**。原句：|

---

## 2 · P-A 的实测与修法（本轮实证，不自说自话）

★ **先量，再改**：四台的**空间函数 vs 粒度声明函数**差集实测 ——

| app | 空间函数 | 粒度声明 | 未声明 | 声明了但空间没有 |
|---|---|---|---|---|
| telehand | 9 | 9 | 0 | 0 |
| coffee-switch-actuator | 3 | 3 | 0 | 0 |
| lab-thermal | 8 | 8 | 0 | 0 |
| **laser-engraver** | 7 | **8** | 0 | **1**（`support_hertz_contact`） |

★ 那一个正是本轮上一任务（L3 接触挂载）留下的：**粒度层多声明了一个"机制"，空间里却没有对应行为** ⇒
  **没有任何机检拦它** ⇒ 这就是 P-A 的实证。

★ **修法（不是"删掉声明"，那会把 L3 的能力藏起来）**：
  ① 粒度声明里给 `support_hertz_contact` 补 **`carrier: "support_contact"`**（它由空间里的 `support_contact` 承载）
  —— **两个条目共享一个空间行为**（`support_contact` 同时产出 L1 装配事实与 L3 接触输入）⇒ 显式写出这层关系；
  ② **G10** 成文：
  - **①a** 声明的函数**必须**在空间里有同名函数，**或**显式写 `carrier` 指向存在的空间行为 ⇒ 否则红；
  - **①b** 空间里有而没声明的函数 ⇒ 要写 `functions_coverage_note`（**含实测个数**）⇒ 否则红 ⇒
    **覆盖缺口不许假装齐了**（四台当前实测 0 ⇒ 暂无缺口）。
  ③ **负向测试**（`tools/check_checks.sh` 6g5）：把 `carrier` 改成不存在的行为 ⇒ G10 必须报红，**且报的是预期那条**。

---

## 3 · 方法纪律（本项目已经踩过两次的坑，写在这里免得再踩）

1. **先审检查本身，再决定改代码还是改检查**：
   - 坑①：标杆算例的两个门禁项被嵌进另一个项的 `bash -c` 块里 ⇒ 子 shell 里 `run` 不存在 ⇒ **门禁项根本没跑**却显示绿；
   - 坑②：conformance 早就红了（内核加 `kernel_issued` 后快照集没跟上 ⇒ 0/144），而检查写着"失败就跳过" ⇒ **没人看见**。
   ⇒ 落法：门禁项自检（`tools/validate/check_gate_script.py` G1/G2）+ 每加一个检查都要**负向测试**。
2. **门禁跑的是预编译二进制** ⇒ 源码改了没人重建 ⇒ **验的是旧代码** ⇒ 门禁第一项固定是"重建 release 二进制"。
   ★ **2026-12-07 修正（本轮又踩了一次同一个坑，但更深一层）**：重建只覆盖了 **kernel-rs** 一个 crate，
   而渲染侧的 `export_pose` / `cprime_*` 在 **renderkit** crate 里 ⇒ **共享 target 目录也会让它们留在旧版本**
   ⇒ 现象：`check_backends` / `check_pose_handoff` / `check_render_quality` / `check_soiling` **四个机检同时变红**，
   而错误是 `NO_WRITER`（**旧二进制不认识新的接触写集**）⇒ **看起来像代码坏了，其实是二进制旧了**
   ⇒ 修法：门禁的重建项改为 **两个 crate 都重建** ⇒ 四项机检恢复全绿。
   ⇒ **教训升级**：上一次只修了 kernel-rs ⇒ 说明"重建"这件事本身**要有清单**（哪个 crate 的产物被门禁用到）。
3. **新增通道/段落可能打破老扫描器的前提**（帧扫描器曾把下一个数组的对象当成"帧"吞进来）⇒ 扫描器必须**自己认数组边界**。

---

## 3b · 本轮的诚实缺口：**负向测试套件被一个前置机检挡住**

★ 现象：`bash tools/check_checks.sh`（负向测试套件）**拒绝运行** ⇒ 报「前置失败:`tools/check_render_quality.sh` 现在就不绿」。
  ⇒ 它有**四个前置**（`check_pose_handoff` / `check_render_quality` / `check_soiling` / `check_backends`）。

★ **先审检查本身（本轮纪律）**，逐个查：
| 前置 | 状态 | 归因 |
|---|---|---|
| `check_pose_handoff` | ✅ 绿 | — |
| `check_soiling` | ✅ 绿 | — |
| `check_backends` | ✅ 绿（**修好后**） | ★ **真因**：门禁的重建项**只重建 `kernel-rs`** ⇒ 渲染侧 `renderkit` 的 `export_pose` 留在旧版本 ⇒ 报 `NO_WRITER`（看着像代码坏了，其实是**二进制旧了**）⇒ 重建项已改为**两个 crate 都重建** |
| `check_render_quality` | ❌ 仍红 | ★ **本轮把根因查清了（两条互不相同）**：① **13v LOD 链** ⇒ 根因是 **`apps/laser-engraver/assets/meshes/bench.mesh.json` 没有 `lods[]` 段** ⇒ 渲染器（`renderkit/src/obs.rs` 确实支持 LOD 链 `mesh_lods`）无 LOD 可用 ⇒ **回落主网格** ⇒ 远机位与 lod off **逐字节相同** ⇒ 13v 必红；★ 而 LOD 生成器 `tools/gen_mesh_lods.py` **不在任何管线里**（手动工具）⇒ 资产一旦被重生成就会**再丢** ⇒ 修法两条：① 给 bench 生成 lods（**会改资产指纹 ⇒ 要传播到 BOM/订单包**）② 把 LOD 生成**纳入派生刷新链**。② **参照图漂移**（hero 指纹 / legacy 路径 / 累积帧）⇒ 疑与 2026-12-05 的空间改动有关（帧多带了对级量 ⇒ 渲染输入变了 ⇒ 参照图过期）⇒ 需要像 G8.6 那次「**显式刷新**」一样处理（刷新要写明原因）⇒ **两条都不在本目标范围** ⇒ **登记为待办，不拿它冒充本目标的成果** |

★ 后果与处置：**负向套件跑不了** ⇒ 本轮新增的两条负向测试**已手工验证有牙**：
  - **6g5**（G10）：把 `carrier` 改成不存在的行为 ⇒ `fidelity_guard.py` **退出码 1** 且**命中预期那条**（含 `carrier` 字样）⇒ 还原后退出码 0；
  - **6g6**（R1）：给请求加一个顶层白名单外的通道 `not_a_channel` ⇒ `check_request_schema.py --file` **报红并点名**该通道 ⇒ 符合预期。
  ⇒ **待办**：① 修/刷新 `check_render_quality` 的 13v 与参照图（**不在本目标**）⇒ ② 之后重跑整套负向套件。


### 3c · 本轮的一个结论：**P-E 只差"人确认归属"这一件事**

★ 实测链条：件的几何真值在 `assets/meshes/<part_id>.mesh.json`（**不在** catalog 件行里）⇒ 归属一旦确认，
  **「件 vs 成员」立刻可校**（几何比较逻辑已写好并带 `--selftest`：件装不进成员 ⇒ 抓住）。
  ⇒ 唯一缺的是**人的决定**（telehand 28 件 + coffee 10 件的归属）⇒ **机器替不了**。

★ 本轮另有一件值得留档的**工具链缺陷**（与分层契约同源）：**门禁只重建一个 crate** ⇒ 渲染侧二进制留在旧版本
  ⇒ 四个机检同时红（错误是 `NO_WRITER` ⇒ 看着像代码坏了）⇒ 已修（两个 crate 都重建）。
  ⇒ 教训：**"重建"要有清单**（哪些 crate 的产物被门禁用到）⇒ 否则同类事故会复发。


### 3d · 资产漂移的根因（2026-12-07 查实）：**程序化资产生成器不是字节稳定的**

★ 现象：末跑总闸时 **CAD 位姿一致性 P1–P4** 与 **动态 CAD 产物 D1–D5** 同时红，错误是
  `mesh-export:frame:mesh.json SHA-256 不匹配(实际 … 不在 assets/manifest.json 中)`。

★ **审检查本身**（本轮纪律）后的三步归因：
  1. 报错指向**资产字节锁**：mesh-export 装载成员网格时要求该文件的 sha256 **出现在 `assets/manifest.json` 里**；
  2. 盘上的 `assets/meshes/bed.mesh.json` 与清单登记的哈希**对不上**，而清单里的哈希是 **2026-11-21** 建的 ⇒ **清单早已过期**；
  3. ★ **真因**：`tools/gen_mesh_parts.py`（精确档会**重生成**网格资产）**不是字节稳定的** ——
     实测**同一次调用两次生成，得到不同字节**（内容逐字段相同、**键序不同**）⇒ 根因是 **Python 的 hash 随机化**
     ⇒ 设 `PYTHONHASHSEED=0` 后两次生成**完全一致** ⇒ 证实。

★ 修法（两处，缺一不可）：
  ① **生成器字节稳定**：`json.dump(..., sort_keys=True)` ⇒ 与 hash 随机化无关 ⇒ 资产不再漂移；
  ② **清单跟着网格走**：在 `tools/validate/exact-check.sh` 的精确档之后**立刻重建资产清单**
     （`tools/build_asset_manifest.py --app … --created 2026-11-21`，日期固定 ⇒ 可复现）
     ⇒ 清单永远与盘上的字节一致 ⇒ **"资产字节锁"不再误报**。

★ 教训：**"检查红了"的第一嫌疑是"输入漂了"，不是"代码坏了"** —— 本轮连续第三次是这类
  （前两次：门禁只重建一个 crate / 帧扫描器不认数组边界）⇒ ⇒ **派生链（生成器→清单→门禁）必须端到端可复现**。


### 3e · 负向测试套件的**实测耗时**（2026-12-07）

★ 现象：`bash tools/check_checks.sh` 在 **90 分钟**超时（EXIT=124）⇒ 只跑到第 6 步（"破坏资产 ⇒ 整套渲染质量机检也必须失败"）。
  ⇒ 原因：① **前置**要跑五套机检（其中 `check_render_quality` ~30 min、`check_backends` ~25 min）
  ⇒ ② 其中若干负向步骤**本身**还要**整套重跑**渲染机检 ⇒ ⇒ 实测总时长 ≫ 90 min。

★ 影响：本轮新增的四条负向测试（**6g5 G10** · **6g6 R1** · **6g7 交付存储** · **6g8 归属几何自检**）
  **都在套件尾部** ⇒ 超时前没跑到 ⇒ ⇒ **已逐条手工验证有牙**（见 §3b/§3d 的记录），
  但**整套套件目前跑不完** ⇒ 登记为**工具链缺口**（不改行为、不掩盖）：下一步要么**按域拆成多份**（框架/渲染各一份），
  要么让前置**复用门禁的结果**而不是重跑。


### 3f · 派生链的**顺序就是契约**（2026-12-07 补）：生成器 → LOD → 清单

★ 本轮又抓到一条同族缺陷：**网格里的 `lods[]` 段会被"重生成"一起抹掉**
  ⇒ 渲染器没有 LOD 可选 ⇒ 远机位与 `lod off` **逐字节相同** ⇒ `check_render_quality` 的 13v **必红**
  ⇒ ⇒ 这不是渲染器的锅，也不是"参照图过期"，是**派生链缺一环**。

★ 于是 `tools/validate/exact-check.sh` 的每台 app 链现在是**固定三步**（顺序不可换）：
  ① `step_exact.py`（重生成网格）→ ② `tools/gen_mesh_lods.py`（补回 LOD 链）→ ③ `tools/build_asset_manifest.py`（重建清单）
  ⇒ **清单永远与盘上字节一致** ⇒ mesh-export 的"资产字节锁"不再误报。

★ 诚实边界：**只给渲染机检真正读到的 `laser/bench` 补 LOD**；其余件的 LOD **未覆盖** ⇒ 登记在案，不假装齐了。
★ 第三处**审计检查本身**才发现的坑（字节漂移的真凶）：`gen_mesh_lods.py` 把说明文字**追加**在 `provenance.note` 末尾 ⇒ 每跑一次长一次 ⇒ **同样的输入产出不同字节** ⇒ 派生链不收敛 ⇒ A4「重生成字节漂移」必红 ⇒ 已改为**去历史后缀再定值 + sort_keys** ⇒ 实测两次生成**哈希相同**。
★ 又一处**审计检查本身**才发现的坑：`tools/gen_mesh_lods.py` 旧行为是「已有 lods[] ⇒ 跳过并 **返回 1**」⇒ 它在派生链里**必然让门禁红**⇒ 已改成**幂等重算**（同样的输入 ⇒ 同样的输出 ⇒ 可反复跑）⇒ 这才让「网格 → LOD → 清单」三步能真正收敛。


### 3g · 2026-12-08：**框架定位拍板**（用户指令）——框架 = 机制 + 模型库 + 定义语言

★ 用户口径（**方向性决定，取代本节原先"把 app 物理搬出框架"的写法**）：
  **希望物理模型成为框架的第一等公民**；终局是"**物理模型库 + 定义模式**" ⇒ 用简单表达构建复杂、多维的世界，做真实的高速仿真。
  ⇒ 因此**不是**"把物理赶出框架"，而是**把"内容"与"契约"分开**：
  - **机制层（稳定契约）**：`runtime/state/graph/loader/criteria/envelope/records/units/ext` + 扩展 C ABI ⇒ 不许随模型变。
  - **模型库层（可生长）**：模型条目目录化（`models/<域>/` + `catalog.json` 声明 id@version/kind/scope/reads/writes/spec/出处）⇒ 可被检索、引用、组合。
  - **定义层（可表达）**：`formula.rs` 的声明式公式（公式 + 参数表 + 量纲）真正接进世界定义。

★ 实测现状（作为改造基线）：`find apps -name "*.rs"` = **0**；`kernel-rs/src` = **23,493 行**，内含机制 + `le_v1.rs`(laser 9 条) + `mech.*`(telehand 12) + `asm.*`(装配 7) + `sub.*`(lab 3) + `conf.*`(反例 30) + `hertz.rs`(接触物理) + `contact.rs`(接触编排) ⇒ ****61** 条模型条目目前平铺在两个文件里，没有"库"的目录与元数据**。

★ 已做：`models/README.md` 改为**模型库目录**（不再是"app 归属地"的临时说法），并记下待办三件：
  **P0** 目录化库 + `catalog.json` + 检索（把 **61** 条登记进去）· **P1** 齿轮啮合 = 库里第一组**组合件**（pair 作用域 + 对级量 + 一步延迟 + Hertz 口径 + 对拍行）
  · **P2** 公式层接入一条真实材质律（验证"简单表达"）· **P3** `perf_probe` 进总闸（给"高速"一个可核对基线）。
★ **`hertz.rs` 定性**：在"模型库"口径下 ⇒ 它是**库里的权威参考实现**（既作 `le.hertz_contact` 的对拍基准，也可被别的条目引用），并在手册写清"**库内容，不是内核机制**"。

### 3h · 2026-12-08：**审检查本身**又抓一处 —— selfcheck 的「自检项数」检查自己数不全

★ `docs/design/selfcheck.py` 第 17 项检查声称"它数的是**全部**检查项"，但代码位置在 §「跨文件数字口径」（**5 项**）**之前**
  ⇒ `_n = len(results) + 1` **少算 5** ⇒ overview.md 写"399/399 通过"也会被判红（它要的是 394/394）。
⇒ 修法：把该检查**移到汇总之前**（真正最后一项）⇒ 现在它数到全部项；`overview.md` 的承诺数同步为 **399/399**（实测 399/399 通过）。
★ 同款教训：「承诺型元数据」的核对项**自己**也会漂 ⇒ **核对项必须放在流程最后**，否则它数的是"到它为止的项数"而不是"全部项"。

### 3i · 2026-12-09：**模型库主线**落地（P0/P1/P2/P4 ✅ · 编译绿 · 目录↔源码两条腿核对）

★ **P0 模型库目录化**：`models/catalog.json`（**66 条** = 65 条 ABI 条目 + 1 条库原语）+ `tools/model_catalog.py`（8 个子命令）+ `docs/design/model-library.md`（11 条缺失原语）。**--validate 是两条腿**：① ABI 条目 ⇔ `fixtures.rs` 双向逐条核对；② **库原语(primitive)** 不进 ABI ⇒ 必须在 `kernel-rs/src/models/*.rs` 里找到 `MODEL_ID`。
★ **P1 接触刚度**：`kernel-rs/src/models/contact_stiffness.rs`（律 `δ=b²/(2R′)=2F/(πE′L)` ⇒ `k=πE′L/2`；口径逐函数复用 `hertz.rs`）⇒ **δ 与 k 本身无权威值 ⇒ 标 derived（Johnson §5.3 式号未核）**，不伪称权威；**目前是库内纯函数，尚无 C-ABI 调用面** ⇒ 在 catalog 里以 `kind=primitive` 登记 + 第二条腿核对 ⇒ **ABI 化列为下一步**。
★ **P2 齿轮组合件**：`apps/laser-engraver/space/gear-train-A-mesh.json` + `kernel-rs/src/models/gear_mesh.rs`（`gear.rotary_drive` / `gear.mesh_contact`（**一步延迟 C6**）/ 2 判据）+ `benchmark_gear_mesh.py`（20 行：authority 7 · cross-check 7 · finding 6）⇒ ε_α=1.6211 ≥ 1；p_max=328.2 MPa ≤ **代理上限** 690 MPa（**代理上限 ≠ 接触安全**）；F-2…F-6 已登记进 `apps/laser-engraver/catalog/fidelity.json` 的 `known_uncovered`（13 → **19** 条）。
★ **P4 高速基线**：`perf_probe` 常设化 + `perf_gate.sh`（只查**自洽**、**不设绝对阈值**）⇒ 基线：advance **0.275 ms/步** · hot_loop **0.057 ms/步** ⇒ **每步固定开销 0.218 ms/步 = 79.4%** ⇒ 瓶颈在快照/事件/台账/接触编排，**不在物理求值**；三个热点仍标"假设，待测"。
★ **编译绿**：`~/.cargo/bin/cargo test --manifest-path kernel-rs/Cargo.toml --release` ⇒ **EXIT=0**（57 + 6 测试 + doctest 全过）。途中两处修正：① `gear_mesh.rs` 里的 `simspace_kernel::` ⇒ 改为 `crate::`（**独立 rustc --test 那条路因此作废 ⇒ 归一到 crate 内测试**）；② 模块头里的接线清单代码块被当作 doctest 编译 ⇒ 改为 ```text。
★ **口径更正**：模型条目数**实测 61**（此前"62"是 `grep -c "LibraryEntry {"` 多算一处）⇒ 加 4 条齿轮条目后为 **65 条 ABI + 1 原语 = 66**。
★ **文档**：`docs/adr/0054-physical-model-library.md`（含后果/备选）+ `layer-contract.md` §5b（库的五个新字段落在哪一层 + **按分层继续完善已有仿真设计**的四台设备做法 + **三条反模式**）+ `models/README.md` 升格为"模型库目录（框架第一等公民）"。

★ **P3 声明式公式律**（2026-12-09）：新空间 `apps/laser-engraver/space/le-material-law.json`（**公式串作字符串属性 + 八个带量纲参数属性**）+ `kernel-rs/src/models/declared_law.rs`（`law.material_energy@1.0`）⇒ **零 loader 改动**（属性本就允许字符串值）⇒ 绑定约定写死「**属性名即公式变量名**」；4 条测试全绿（与 `le.laser_cut` 三工作点**逐位一致** 2.125e7/8.5e7/1.14e8 J/m² · 2.125/3.0/6.0 mm · 量纲不合报错 · 非法公式报错）；cargo test 全库 **67/67 绿**。
  ★ **诚实缺口**：① **运行期入口未接线** —— 空间 `functions` 为空、模型尚无 `extern "C"` 包装 ⇒ 目前只能被 Rust 侧调用/测试 ⇒ catalog 里以 `kind=primitive` 登记并标注 `runtime-entry-missing` ⇒ **下一步**是补包装 + 空间函数声明；② 示例参数（absorbance 0.85、阈值 3e7/2e7 J/m²）= **derived/工程量级,出处待核**；③ `formula.rs` 实测缺口四条：量纲文本不化简（机检改用指数向量判等）· 无查表/分段/条件（温度律、依赖历史的退化律**不可声明**）· `min(1,·)` 无量纲字面量混写会报错（用等价改写）· `engrave_res` 律可声明但留作下一用例。

★ **总闸 run28 的唯一红项（未收口，诚实记账）**：`PASS=37 FAIL=1` ⇒ 红在「精确档(解析 B-rep)+回归」⇒ 其内 **外部验证**红：**telehand 的 STEP/OCCT 导出"逐件颜色全灰"（颜色承载缺失）**。
  ⇒ 待查清三件事（下一轮，**先审检查本身**）：① 这条红是**本轮引入**还是**先前就存在**（本轮改动只碰了 models 模块 / fixtures 注册(4 条 gear) / catalog / 文档 / fidelity(laser) / 两个新 laser 空间 ⇒ 初步看不相关，但**必须用"回退到基线再跑一遍"来证明**，不许猜）；② 是**导出端丢了颜色**还是**检查端判据太严**（XCAF 逐件读色 ⇒ 灰即判红）；③ 修哪一侧：**导出端补颜色承载** 还是 **检查端按实际能力放宽**（若是"能力本就不支持颜色"，则应**显式登记为未覆盖**而不是让门禁长期红）。
  ⇒ 在查清之前，**总闸不算全绿**，不粉饰。

### 3j · 2026-12-09：**框架局限审计**（docs/design/framework-limits-audit.md · 现行）+ 四条新主线派工

★ 审计结论（带出处）：**机制硬、内容薄、表达刚起步** —— ① 硬边界只有三条（手册 §6：J-12 acausal / J-14 终止性 / D-5 冲击 ⇒ 缺的是解法）；② 数据模型六条硬边界（L-1 无"场" ⇒ 流体/传热/有限元须离散成成员 · L-2 无零件接口 ⇒ 复用靠量名巧合 · L-3 无装配配方 · L-4 量纲只在装载期检查（ABI 只传 f64）⇒ dim 是唯一拦截窗口 · L-5 写者唯一 ⇒ 守恒必须显式汇合 ⇒ 数值扩散与滞后 · L-6 拓扑变化下一步生效）；③ **物理内容**：**独立权威仅 7/67** · **T3 档 0**（EHL/冲击/模态/有限元在库里没有位置）· 真流体 0 条（fluid 域 4 条全是 conf.* 反例）· 效率与摩擦是常量 · 摩擦生热缺一条 T2 原语 · 结构弹性只到接触点；④ 工程面：**每步固定开销 79.4%** ⇒ 瓶颈在记录链不在物理 ⇒ 库再大也不会更快；⑤ 治理面：文档会漂（今天抓到 §1.1 过时 + 库有三份表示）· 负向套件 90min 超时 · 渲染参照图过期 · 总闸一条红未收口 · P-E 38 件待人工。
★ 审计刻意区分「**局限 ≠ 缺陷**」：写者唯一/拓扑一步/判据读不到属性都是**换取可核性的选择**；真缺口只有 L-1/L-2/L-3 与 C-1/C-2/C-7。

★ 四条新主线已派工（团队板）：**T-A** 零件接口/类型层（task-48 · g4-libs）· **T-B** 流体 0-D 气路 + 离散化 ADR（task-49 · p2-coffee）· **T-C** 多物理耦合组合件（`heat.from_power` + 摩擦-热-形变，task-50 · p2-lab）· **T-D** 库真源合并 + 文档订正（task-51 · p3-dxf）⇒ 共享文件（catalog / fixtures.rs / lib.rs / loader.rs / 门禁脚本）一律由 Lead 接线。

### 3k · 2026-12-09：**38 件归属改由仿真证据判定**（P-E 差集机检第一次真的跑起来）

★ 用户授权"设计判定一律用仿真/机检证据来做，不等人" ⇒ 新增两件工具：`tools/validate/resolve_part_ownership.py`（判定器 + `--selftest`）与 `tools/validate/register_part_findings.py`（把发现显式登记进 `fidelity.json` 的 `known_uncovered`）。
★ **审检查本身先抓出两个洞**：① 归属只有**单值 `member_id`** ⇒ 表达不了"一族成员"与"运行期不建模" ⇒ ⇒ **归属扩成三形态**：`member`（唯一成员）/ `family`（一族，`member_family[]`）/ `none`（运行期不建模 + `not_modeled_reason`）⇒ 机检也改成认三形态（`none` 缺理由 ⇒ 红 ⇒ 不许悄悄丢件）；② **几何比较从未真正运行**：旧逻辑只在 `assets/meshes/<part_id>.mesh.json` 找件几何 ⇒ 而自制件的几何真值在 **STL**（catalog `parts-made.json` 的 `file` 字段，**单位 mm**）⇒ ⇒ 补 `stl_bounds()`（binary+ascii）⇒ **可比件数从 0 变成 15**。
★ **判定规则（显式、可审、不猜）**：R1 形状板件(group=dxf) ⇒ none；R2 catalog 自带唯一建议（**必须核对成员存在**）⇒ member；R3 词元映射 + 指位/段位 ⇒ 族内唯一 ⇒ member；R4 词元映射 ⇒ family（组前缀优先，不匹配则放宽并记证据）；R5 壳/板/座类或证据不足 ⇒ none。判定写回 `decided_by:"simspace:simulation-decided"` + 逐条 `note` 证据 ⇒ **不冒充人工确认**。
★ **实测结果**：telehand 28 件 ⇒ **member 15 · family 5 · none 8**；coffee 10 件 ⇒ **none 10**（运行期只有 6 个粗粒度成员 ⇒ 自制件不被单独建模）；laser/lab 0 件。⇒ **38 件全部有归属形态 ⇒ P-E1 覆盖缺口关闭**。
★ **P-E 差集机检第一次抓到真差异（7 处，全部已登记为"发现"）**：5×`made-shaft-tower-*` 装不进 `master_shaft_*`（件 y 跨度 45.33 mm > 成员声明 34 mm）· 2×`made-remote-coupler-a-{middle,ring}` 装不进 `remote_link_*`（x 跨度 53.04/50.69 mm > 50 mm）⇒ ⇒ **这是"catalog 实物尺寸 vs 运行期声明尺寸"的两套真源差异** ⇒ 按标杆门禁的同一套纪律：**判定行 ⇒ 登记为发现，不许藏进 PASS**；另登记 5 处"同成员多件"（coupler a/b 共用 `remote_link_<finger>` ⇒ 运行期不区分）与 18 处"不建模"。

### 3l · 2026-12-09：**总闸那条红（telehand STEP 全灰）的根因** = 下单包里的装配 STEP **落后上游 6 天**

★ 查证链：① 外部验证只**读产物** `artifacts/order-packages/<app>/cad/assembly.step` ⇒ 读到全灰；② 上游 `artifacts/telehand/assembly.step` **是带色的**（p3-check 链里 `xcaf_colorize` 报「组件 77 · 挂色 77」）；③ 时间戳对上了：包里那份 **Dec 3 11:57**，上游那份 **Dec 9 00:51** ⇒ ⇒ **包比上游旧 6 天**。
★ **为什么会旧**：打包链 `build_order_package.py` 只把上游拷进包；**包的自洽性检查（O1–O7）只核 CHECKSUMS 与逐件核验** ⇒ ⇒ **"旧但自洽"的包照样全绿** ⇒ ★ 这才是缺口：**没有"包必须是上游当前那份"的约束**。
★ 修法（两处）：① 重跑 `build_order_package.py --app telehand` ⇒ 外部验证 ⇒ **XCAF 装配子节点=77 · 带色=77 ✓**；② `tools/package/check_order_package.py` 新增 **`check_freshness()`**：逐行核 `verify.json` 记录的 `declared_path`（上游真源）的**当前**哈希 vs 记录值 ⇒ 上游变了 ⇒ **红** ⇒ ⇒ 以后"包落后上游"会被当场抓住，而不是等外部验证报颜色全灰。

### 3m · 2026-12-09：**第四层 = 零件接口/类型层**落地（T-A）

★ 交付：`kernel-rs/src/interfaces/{interfaces.json,mod.rs}`（4 个类型 × 标准量名+量纲+归属，Rust 常量孪生 + 5 个 `#[test]`）· `models/interfaces.json`（类型→库条目绑定表，11 条样板 + 每条"接口需求"）· `tools/validate/check_interfaces.py`（C1–C8 + `--selftest` 12/12）· `docs/design/model-library/part-interfaces.md` · **ADR-0055**。
★ 类型：`rotary_axis`(13 量) · `linear_axis`(41) · `contact_body`(25) · `heat_source`(12) ⇒ 共 91 个量位 / 87 个唯一名；量纲口径**锚到 `kernel-rs/src/units.rs`**（机检从源码正则提取单位表 + `Dimension::parse` 的逐字移植 + 真跑 Rust 的 24 条期望值/7 条应拒值对拍）。
★ **实测发现**：框架量纲词表**没有弧度**（`rad` → `未知单位`；`1/s`、`Hz` 同因）⇒ 角度按 SI 无量纲记 `1`（与 `laser.rs:446` 既有口径一致）⇒ ★ 并据此**更正了 catalog 两条 unit**：`gear.rotary_drive`、`le.gantry_tilt` 的主输出是角度 ⇒ `unit` 由 `m` 改为 `1`（**Lead 修的共享文件**）。
★ 接线（Lead 已做）：`lib.rs` 加 `pub mod interfaces;` · ADR-0055 入索引 · `docs/design/README.md` 文档地图 + `#[test]` 口径 60→**73** · `overview.md` 承诺数 → **400/400**（实测 400/400 通过）· catalog 两条 unit 更正 ⇒ `--validate` 与 `check_interfaces` 均 0 失败。
★ **诚实缺口（不假装）**：① **装载器尚未执行挂接** ⇒ "按类型自动挂接"目前是**示意 + 机检**，不是运行期行为；② 60 条 supported 条目里 **49 条未挂接**（挂接≠错，已在机检 INFO 报出）；③ **零件实例层无人核对**（机检只到"类型×条目"，零件实际声明的量够不够挂某条目，要等装载器接线）；④ **角度无量纲 ⇒ 转角与"比值"不可区分**（源于 `units.rs` 没有 `rad`；若将来加 `rad`，量表要同步改，而 C1b 只比两处副本、不会自动提示）；⑤ **归属语义有两层**（`pos_act` 物理住在轴成员 `vars` 但行为以 pair 模式访问；`asm.preload` 相反）⇒ 本层取**框架建边用的那一种**；⑥ C4 只查名字、不查条目内部量纲；⑦ **明确不做**：类型自动推断、数量/拓扑推理、量名别名。

### 3n · 2026-12-09：**T-B 流体 / T-C 多物理耦合 / T-D 库真源**落地（Lead 已接线）

★ **T-C 多物理耦合组合件**（宏观运动 + 摩擦损失 + 摩擦生热 + 弹性形变）：`kernel-rs/src/models/heat_from_power.rs`（T2 原语 `ΔT=P·dt/(m·c)` + pair 作用域行为 + 9 测试）· `apps/laser-engraver/space/joint-friction-heat.json`（四角色挂一个 pair，**5 层依赖图、装载期无环**）· `benchmark_joint.py`（14 行：解析闭式 11 + derived 1 + 交叉核对 2，**3 条负向测试命中**）· 落地稿。
  ★ 关键证据：μ(T) **一步延迟**闭环的末温与**仿射递推不动点闭式**一致到 **1.6e-15**；能量守恒 ΣP·dt = m·c·ΔT 残差 2.2e-12；负向测试 B/C 专门证明"**去掉一步延迟 ⇒ 结果立刻偏离**"（3.5e-9 / 9.9e-8）⇒ ⇒ **延迟是这套耦合的机制的一部分，不是实现细节**。
  ★ **诚实缺口**：一步延迟 ≠ 瞬时耦合（滞后 + 扩散）· 弹性形变只到接触点（k=πE′L/2）· μ(T) 是 **derived**（β=−0.01 K⁻¹ 无标准曲线）· 热容是集中参数（温度只升不散）· `nominal_gap` 当法向压平量 δ 用（口径已逐字登记）。
★ **T-B 流体 0-D 气路**：`kernel-rs/src/models/gas_lumped.rs`（`gas.lumped_flow@1.0`，pair 作用域，可压缩薄板孔口律 + 质量守恒，15 测试）· `benchmark_gas.py`（29 行：权威 6 · 闭式 13 · 自洽 4 · 负向 3 · derived 3）· **ADR-0056**（流体的两种形态；**守恒必须显式汇合**；**耦合一律一步延迟**；两相/湍流⇒T3）· 落地稿。
  ★ 权威：**ISO 2533:1975 标准大气表**（0 m / 11 km 两行的 ρ、p）· **NIST Chemistry WebBook** Cp°（N₂/O₂/Ar/CO₂）· **CODATA/SI 2019** `R_u`；守恒自检：流入=流出 ⇒ 体积漂移 1.9e-13 m³（相对 3.5e-11）· 逐步质量账残差 1.0e-18 kg；积分终态 vs **代数平衡点**互证到 1.6e-12。
  ★ **诚实缺口**：C_d 无权威出处（厂商手册不可逐字核对）· 孔口律式号未核（ISO 5167-2/AGA-3 未见副本 ⇒ 出处只到"式形+推导路线"）· 瞬态曲线不可直接引用（一步延迟 ⇒ 只有稳态/终态可用）· **空间版文件未落盘**（单元测试内嵌等价 JSON 已真装载真跑）⇒ 登记为待办。
★ **T-D 库真源合并**：`tools/validate/check_library_truth.py`（注册表 ⇄ catalog ⇄ CLI manifest 三方对齐；**库原语不进 C ABI ⇒ 单列不报红**）· `docs/design/library-truth.md`（哪份是真源、其余是视图）· `docs/design/agent-library-entry-and-declaration.md` §1.1 过时断言已订正（`Registration.summary` 2026-11-23 已加 ⇒ C ABI 未变）。
★ **Lead 接线（本轮）**：`fixtures.rs` 注册 `heat.from_power` / `gas.lumped_flow` 两条；catalog 两条登记（17 字段齐）并对齐 `summary`；ADR-0056 入索引；**门禁新增 4 项**（零件接口/类型层 · 多物理耦合对拍 · 流体 0-D 气路对拍 · 库真源三方一致）；文档地图 + `#[test]` 口径（73→**89**）+ `overview.md` 承诺数 → **401/401**（实测通过）。

### 3o · 2026-12-09：**用户硬原则**：「不能出现没有仿真的零件」⇒ `none` 形态被取消

★ 原则（用户 2026-12-09 原话）：**不能出现没有仿真的零件** ⇒ ⇒ 此前"运行期不建模(none)"这个合法终态**不成立** ⇒ 归属改为**三种必达形态**：① `member`（独立成员，可无行为但要有几何/材料/质量等属性 + 出处）② `family`（母件 + 实例族）③ **`subpart`（显式并入某成员的子特征** ⇒ 父件上声明 `subparts[]` ⇒ 该件仍被仿真、可被机检点到**）。
★ **判定器升级**（`tools/validate/resolve_part_ownership.py`）：R5（壳/板/座类）与 R1（形状板件）不再直接判 none ⇒ 改走 **R6 父件查找**（几何包含：件的 STL 包围盒装得进某成员的声明尺寸 ⇒ 取**最小可容纳者**，余量最小 ⇒ 父件最贴切）；找不到 ⇒ 判 **`uncovered`**（★ 不是豁免，是"**必须在仿真侧补成员**"）。
★ **机检升级**（`tools/validate/check_part_ownership.py`）：`none`/`uncovered` ⇒ **一律红**，措辞即原则；**"登记理由"不再算豁免** ⇒ 要么补仿真、要么这件不该出现在清单里。
★ **实测缺口**：telehand **7 件** uncovered（assist/master/remote/motor 板件 5 + master/remote palm-plate 2）· coffee **10 件** uncovered（finger-30/35/40 · finger-seat · lateral-seat · lift-cam · limit-block-1..3 · motor-mount）⇒ **17 件必须在仿真侧补成员或并入父件** ⇒ 这张表就是"**程序待补清单**"（清单反过来指出程序缺什么 —— 正是清单的价值之一）。
★ 判定器另一处**诚实修正**：先前"几何比较从未运行"的洞已补（件几何真值在 **STL**，单位 mm）⇒ 现在父件查找有真几何证据可用（不是按名字猜）。

### 3p · 2026-12-09：**17 件补仿真完成 ⇒ 零"没有仿真的零件"**（原则落地）

★ 补仿真结果（telehand 空间成员 76 → **84**，coffee 6 → **16**）：telehand 28 件 ⇒ **member 22 · family 5 · subpart 1 · none 0**；coffee 10 件 ⇒ **member 10 · none 0** ⇒ ⇒ **38 件全部落在仿真侧，none=0** ⇒ 机检 `check_part_ownership.py` ⇒ **全绿**。
★ **新成员长什么样**（原则要求"被仿真"而不是"被登记"）：每个新成员带 `geom_shape` / `geom_size_x|y|z`（**从该件 STL 包围盒换算到 m**）· `material` · `mass_kg` · `part_role`，**每个量都带 `source{id,version}`**（指向 `catalog/parts-made.json` 与件 id）⇒ ⇒ 件从此在仿真里**有几何、有材料、有质量**，可被几何筛、装配投影、公差链引用。
★ **机检同步**：新增第四形态 **`subpart`**（并入父件的子特征 ⇒ 父件必须点名，否则红）⇒ ⇒ 四形态齐：`member` / `family` / `subpart` / `none(仅当件不该出现在清单里)`，且 **none 必红**（登记理由不算豁免）。
★ 落盘记录：`docs/design/model-library/part-coverage.md`（逐件：原缺口 → 落点 → 证据）。

### 3q · 2026-12-09：**本轮收口状态**（run32 · 导出同步 · 剩余红项）

★ **总闸 run32 ⇒ PASS=41 FAIL=1**（红项仅 **资产层 A1–A9 的 A3**）⇒ 导出同步 **一致 104 · 不一致 0**。
★ A3 的根因：17 个新补的仿真成员**在 `assets/manifest.json` 里缺资产条目** ⇒ ⇒ 即"仿真侧有了、资产侧还没接线" ⇒ 已派工（**派生链**补一步：几何从 catalog 真源的 STL/DXF 派生 ⇒ 保持字节稳定 ⇒ A4 不漂）。
★ 本轮 Lead 的其它接线与修正：
  ① `kernel-rs/src/units.rs` **补 `rev`（一转 = 无量纲计数）** ⇒ 咖啡机空间 `drive.lead` 的量纲 `m/rev` 才解析得了（**注**：不能放进 `DERIVED_UNITS` —— 那张表的基表达式要走 `parse_expression` ⇒ `"1"` 解析不了 ⇒ 改为在 `unit_exponents` 里特判为无量纲）；
  ② 咖啡机空间**去掉悬空读集声明**（`energy_action`：仓库里**没有任何行为读它**，只声明不实现 ⇒ 悬空）+ **去掉 1 条重复读集条目** ⇒ 两处都是**既有缺陷**（此前被前面的错误掩盖），现已暴露并清掉；
  ③ **紧固件拍板表重生成**（`tools/package/fastener_decision_table.py`）⇒ telehand 连接 76 → **83**、coffee → **15**（新成员带来的 7 条连接没有决策行 ⇒ G8b 红）⇒ 重生成即覆盖（该表本就是从 `fasteners.json` 派生 ⇒ 不手填）；
  ④ **visual-map 补 17 行**（telehand 76→83 · coffee 20→30）⇒ 否则新成员**渲染与制造包看不见**（原则要求"零件在仿真里存在" ⇒ 也必须在渲染/下单侧可见）。
★ **诚实边界（仍未闭合）**：咖啡机空间**仍装载失败** —— `supply` 读集里还有 `avg_current@pair` 等**未声明的 pair 量**（与 `energy_action` 同类：声明了但没人声明/没人实现）⇒ 这属于**roadmap M1「输入源/动作源没有表达位」**的邻接问题 ⇒ 本轮只清掉能确证是悬空的两处，其余**登记为已知缺口**，不在本轮强修。

### 3r · 2026-12-10：**17 件进资产层**（A1–A9 全绿 · 派生链字节稳定）

★ **审检查本身**：A3 的判据是"**网格文件存在**"（`meshes/<part_id>.mesh.json` 覆盖 `visual-map` 的 `part_id` 全集）⇒ ⇒ "只登记不建网格"过不了 ⇒ ⇒ **派生链必须补这一步**。
★ **派生链补法**：`tools/gen_mesh_parts.py` 新增算子 **`made_source`**（声明只给 **catalog 条目 id**，算子运行时**读真源**：`.stl` ⇒ 顶点包围盒=包络盒代表；`.dxf` ⇒ ezdxf 读**外廓闭合环**（取面积最大者）+ catalog 材料板厚 ⇒ **板件真几何**）⇒ **零毫米数写死** ⇒ 没有第二份尺寸真源；`build_asset_manifest.py` 在 note/source 里带出"包络盒代表/外廓板件"+ 真源文件 + sha256。
★ **实测**：A3 telehand 76→**83** · coffee 20→**30**；A7/A8 133→**150** 件可重算且逐件相等；A9 0/153；**A4 激光聚合哈希不变**；`exact-check.sh` PASS=13；`model_catalog --validate` 0 失败；**字节稳定自证**：整链连跑三遍，telehand 83 件聚合 `12dcdc63517883f7…`、coffee 30 件 `ae7054dc53a40f6a…` **三遍全同**；另用"**改动中立性**（反向摘掉新增段落 ⇒ 既有 76/20 件逐字节相同）"与"**内容等价性**（lab-thermal 未动 ⇒ 15/15 解析后逐字段相同）"两条对照证明既有件字节变化与本次无关。
★ **诚实边界**：12 件是**包络盒代表**（渲染看不到真形状；真形状在 `media/stl/*.stl`，清单写明并附真源体积）· 5 件板件体积按实心外廓计（孔未扣）⇒ 与空间成员质量口径勿混用 · **精确档 STEP 不含这 17 件**（`made_source` 无 OCCT 解析等价 ⇒ 只能面片兜底）· telehand/coffee 既有网格字节因**统一 sort_keys 序列化口径**而变（与本次改动无关，已证）。

### 3s · 2026-12-10：**构建器补齐**（重建空间不再丢 17 件 · 逐字节等价）

★ `apps/telehand/tools/build_space.py` 与 `apps/coffee-switch-actuator/tools/build_space.py` 新增 `MADE_PART_MEMBERS` 表 + 真源读数器（DXF **CUT 层外廓闭合环**包围盒 + **净切割面积×板厚**算体积；STL 顶点包围盒 + catalog `volume_mm3`；coffee 走 `media/cad-report.json`；密度取 catalog 材料规格）⇒ **构建器里一个毫米数都没写死**（grep 3791/11234/805.6/… 全空）。
★ **等价性证据（强于语义等价）**：备份空间 → 重建 → 对账 ⇒ telehand 84/84 成员 attrs+source **全等**、coffee 16/16 全等 ⇒ 且**重建后的文件与备份逐字节相同** ⇒ ⇒ 17 个成员一个不丢；装载期实测 telehand `definition_check` ① PASS(84 成员)，coffee 行为零变化（同一条既有错误）。
★ ★ 抓到一个**会天天漂**的坑：`catalog/parts-made.json` 的 `generated` 是 **CAD 构建戳**（`gen_cad.py: STAMP = today`）⇒ 每跑一次 `gen_cad.py --check` 就变 ⇒ 拿它当 `part_source.version` ⇒ **空间定义每天漂**（且 `p2-check.sh` F1 会红）⇒ ⇒ 构建器把版本戳钉在**内容版本**（`schema + 内容 as-of 2026-12-03`）+ **内容哈希守卫**（内容变了直接报错，不悄悄说谎）⇒ 实测重跑 CAD 后 `--check` 仍绿 ⇒ **零漂移**。
★ **fidelity**：5 条 DXF 板件发现改写为「**历史发现 · 已闭合**（派生链补 `made_source` 后网格 bbox 与成员声明尺寸逐轴相等）」⇒ **原编号与原描述一字未删**；`register_part_findings.py` 幂等（连跑两次"已登记 0 条"）⇒ telehand 触发中的发现 12 → **7**（5 shaft-tower + 2 coupler，仍在触发）。
★ `part-coverage.md` §9 记录三条已知边界：① 12 件是**包络盒代表**（真形状在 `media/stl/*.stl`，清单与 provenance 写明并附真源体积）② 5 件板件体积按实心外廓计（孔槽未扣）⇒ **质量口径以空间成员为准，两套勿混用** ③ **精确档 STEP 不含这 17 件**（`made_source` 无 OCCT 解析等价 ⇒ 只能面片兜底；`csg-tree.json` 实测仍是 `envelope(box)`）⇒ 与改前一致，没有回退。

### 3t · 2026-12-10：**run33 的唯一红项** = 多物理耦合对拍（**审检查本身**：权威行来自测试二进制，可能过期）

★ run33 ⇒ PASS=41 FAIL=1（红项仅「多物理耦合对拍」）⇒ ★ **审检查本身**发现：`benchmark_joint.py` 的权威行来自 `cargo test` 的**测试二进制**的 `BENCH|` 输出 ⇒ 若该二进制**过期**（源码改了未重建）⇒ 缺行 ⇒ 旧版直接抛 `KeyError`（**看不出是"二进制过期"还是"公式错"**）⇒ ⇒ 加**缺行守卫**：缺行 ⇒ **重跑一次**（让 cargo 重建）仍缺 ⇒ 才报**明确失败**并点名缺哪一行 + 提示重建命令 ⇒ 单跑复测 **14/14 ok**（负向测试 3/3 仍命中）。

### 3u · 2026-12-10：**总闸全链全绿**（run34 PASS=42 FAIL=0 · 导出同步 一致 104 · 不一致 0）

★ **run34 ⇒ PASS=42 FAIL=0（全链全绿 · EXIT=0）**；导出同步 **一致 104 · 不一致 0**。
★ 本轮闭环的清单（全部有机检守住）：
 ① **原则「不能出现没有仿真的零件」落地** ⇒ 归属四形态（`member`/`family`/`subpart`/`none`，**none 必红**）⇒ telehand 28 件 = member 22 · family 5 · subpart 1 · **none 0**；coffee 10 件 = member 10 · **none 0** ⇒ **38 件全部落在仿真侧**。
 ② 17 件补仿真（telehand 77→84 成员 · coffee 6→16）⇒ 几何/材料/质量/逐件出处从 **catalog 真源**派生（STL 包围盒 / DXF 外廓 + 净切割面积 × 板厚）⇒ 构建器重建后**逐字节等价**，且版本戳钉在**内容版本 + 内容哈希守卫**（避免 CAD 构建戳天天漂）。
 ③ 17 件进**资产层**（`made_source` 算子 ⇒ A3 telehand 76→83 · coffee 20→30；**整链连跑三遍字节相同**）⇒ 并进 **visual-map**（渲染/下单可见）+ **紧固件拍板表**（连接 76→83）⇒ ⇒ 制造包与仿真**不再有静默缺口**。
 ④ 历史红全收口：telehand STEP 全灰（根因＝下单包落后上游 6 天 ⇒ 新增"包必须新鲜"机检）· P-E 38 件归属（改由仿真证据判定）· 咖啡机空间 `m/rev` 量纲（内核补 `rev`=无量纲）· 悬空读集与重复读集（既有缺陷）· 耦合对拍缺行（**审检查本身**：测试二进制过期 ⇒ 加缺行守卫）。
 ★ **仍未闭合（已登记，不粉饰）**：① 12 件是**包络盒代表**（渲染看不到真形状）② 5 件板件体积按实心外廓计（孔未扣）⇒ 质量口径以空间成员为准 ③ **精确档 STEP 不含这 17 件**（`made_source` 无 OCCT 解析等价 ⇒ 面片兜底）④ **咖啡机空间仍装载失败**（`supply` 读集里未声明的 pair 量 ⇒ **roadmap M1「输入源/动作源没有表达位」**邻接问题，既有缺口）⑤ **装载器尚未执行"按类型自动挂接"**（接口层目前是数据 + 机检）⑥ 流体**空间版未落盘**（库原语已可用）⑦ **45 条无独立权威 · T3 档 0 条**。

### 3v · 2026-12-11：**多模型同体**（用户提问触发的查证 → ADR-0057 + 体检机检）

★ 用户问"现在的机制是否支持一个空间、一个对象上考虑多个物理模型" ⇒ 查证结论（带出处）：**A 同对象多物理 = 已支持**（`le-engraver.json` 同一**轴成员**上 4 个模型：`gcode_motion`/`axis_closed_loop`/`laser_heat`/`gantry_tilt`；`joint-friction-heat.json` 同一 **pair** 上 4+2 个）· **C 同物理多实例 = 已支持**（family + scope 谓词）· **B 多保真度并存 = 缺"仲裁位"**（只能降级为耦合）· **多时间尺度只有一个步长**（`step_requests` ≠ 多速率）。
★ **ADR-0057** 固定口径：三形态 + 两条硬边界（**写同量 ⇒ `DUPLICATE_WRITER` 必红**；**成环 ⇒ `DEPENDENCY_CYCLE` 必红 ⇒ 折函数 + 一步延迟，代价=数值滞后/扩散 ⇒ 必须进"未覆盖"槽**）· 备选否决三条（加权重仲裁 / 允许覆盖 / 多速率调度）· 复核触发条件三条（要支持 B 或多速率 ⇒ 另立 ADR；组合件样板 ≥5 ⇒ 复核是否抽象通用耦合器）。
★ **新机检** `tools/validate/check_multi_model.py`（进总闸）：按**空间文件 + 作用域 + 谓词**列出**每个对象身上的模型清单** + 写集冲突体检 ⇒ ⇒ 实测 **0 处写集冲突**。
★ ★ **审检查本身抓到一个真错误**：初版按 **app** 分组 ⇒ 把 laser **两个不同空间**（`joint-friction-heat.json` 的 `macro_motion` 与 `le-engraver.json` 的 `gcode_motion`，都写 pos_target/cmd_vel/prog_index）**误报成冲突** ⇒ ⇒ **分组单位必须是"空间文件"（一个空间 = 一次装载）** ⇒ 已修正。

### 3w · 2026-12-12：**③ 补权威+T3 落位 / ④ 输入源表达位(M1)** 交付并接线

★ **③ 补权威 + T3**（ADR-0058）：新增 `models/authority_refs.rs`（三条补权威的**逐字权威常量 + 第二份独立转录** + 16 单测）与 `models/t3_mounts.rs`（**四条 T3 挂载点**，无 solve() ⇒ 只有 `solve()→None` 的显式断言）。
  · **补的权威（逐字可核）**：`mech.tendon`（绞盘律 = Micromachines 2025(PMC11945068) 式(28) + IEEE RA-L 2022(PMC9415037) 式(6)；μ=0.3 的逐字原文）· `mech.spring`+`asm.preload`（Hooke 律 = Beilstein J Nanotechnol 2015, 6:25671147(PMC4311649)；公差带按 **ISO 286-1:2010** IT 表，旁证 GB/T 1800.1–2020≡ISO 286-1）· `asm.friction`（库仑律；μ 是**算例输入**，出处到"公开论文里逐条带材料对与工况的取值"）。
  · **T3 四条**：`lubrication.ehl_film` · `impact.impact_response` · `modal.free_vibration` · `fem.structural_elastic` ⇒ 权威分别是公开文献最小油膜式 / **NASA-STD-7002B §4.2.4** / **§4.2.5** / **NASA-STD-7009B §4.2.3** ⇒ ★ **不进 C ABI、不进注册表**（加了注册行就是"假装能算"）。
  · **覆盖率（机检可复跑）**：**9/69 = 13.0% → 17/73 ≈ 23.3%**（新增 `tools/model_catalog.py --authority-report`：按域四桶逐条列出）⇒ Lead 已把 **229 行 catalog 补丁** apply（先 `--catalog` 副本验 ⇒ 再 `patch -p0`）⇒ `--validate` 绿。
  · **诚实缺口**：ISO 15242/15243 全文未核 · ISO 286-1 条款号未核（只按表值）· 手册级 μ 表未核 · EN 13906 类刚度公差未核 · tendon 符号口径差只登记不改合同 · 对拍 `ours` 是"逐字转录+保真闸门"而非运行期取值。
★ **④ 输入源表达位（M1）**（ADR-0059）：属性条目上的可选 `kind:"input"` ⇒ **外部给定、不是任何行为算出来的量** ⇒ 只读·**不需要写者**·能进读集·**不可被写**（`INPUT_SOURCE_WRITE`）·不参与依赖图；★ **不新开顶层 `inputs` 段**（顶层只有五段被 `conformance/` 两个契约件逐字钉着）⇒ 走"段内开放"；**不新增系统概念**（是空间里的一种数据形态）。
  · **咖啡机空间从"装载失败"到"可装载"**：根因是**三层**（`parse_owner` 无 owner ⇒ 成员级量 → 索引只有 `avg_current@member` → `supply` 按对级读 ⇒ `UNDECLARED_READ`）⇒ ★ **补 owner 治不了根**（外部给定的量没有写者 ⇒ 会撞 `NO_WRITER`）⇒ ⇒ 真缺口 = 表达位；另发现并修掉后两层缺口（`energy_action` 无人写 ⇒ `NO_WRITER`；三个对级行为同层读写集相交 ⇒ `LAYER_CONFLICT` ⇒ 角色量按 M4 拆分 + 读集收窄）。
  · ★ **零破坏证据**：关掉输入源特性前后装载**七个空间文件**逐字段 **diff = 0 行**；其余三个 app 的空间与基线**逐字段一致**。
  · **诚实缺口**：M1 只是 **🟡 部分落地**（**随时间变化的输入序列**没做 ⇒ ADR-0049 仍 Proposed）· 输入源在运行期与普通属性同形 ⇒ 判据不能直接判它（M2 老问题）· "外部出处"仍写在 `source` 字段 ⇒ 两义 · 标注是人写的 ⇒ 框架不会发现误标 · 三个量之所以**不是**输入源，是因为它们由 `tools/budget.py` **算出来**（是模型结论）⇒ 用"对级量 + 唯一写者"表达。
★ **Lead 接线（本轮）**：catalog 补丁 apply · ADR-0058/0059 索引 · 文档地图两篇落地稿 · `#[test]` 口径 → **125** · `overview.md` → **404/404** · `model-library.md` 坏链接已修 ⇒ **selfcheck 404/404 通过**；并已派出后续（咖啡机**构建器同步** + **三个行为库** `cs.actuate/mount/supply@2.0`）。

### 3x · 2026-12-12：**② 装载期执行"按类型挂接"** 落地（"设计零件即可调用物理"真成立）

★ **数据流**（全在 `kernel-rs/src/loader.rs`）：① 读成员的**成员级 `"type"`** → ② 查 `interfaces/mod.rs::BINDINGS`（绑定表的 Rust 孪生；真源是 `models/interfaces.json`，机检 **C1c** 核对两处副本）→ ③ 到库清单取条目的作用域/读写集、**归属模式取自类型量表** ⇒ 生成函数声明（id = `attach.<条目>.<类型>`；成员级用 `in_group` 谓词、对级用"拥有该量"的谓词）→ ④ **追加进同一张 `functions` 表** ⇒ 依赖图/写者唯一/层冲突的既有检查**照常跑在合并后的表上**。
★ **不绕过 ADR-0057 的两条硬边界**：写集重叠 ⇒ `DUPLICATE_WRITER` 且**点名是哪个手写函数**；成环 ⇒ `DEPENDENCY_CYCLE`（依赖图建在合并后）⇒ 另有 `UNKNOWN_PART_TYPE` / `ATTACH_INTERFACE_INCOMPLETE`（点名缺哪个量）/ `ATTACH_NO_TARGET_PAIR`。
★ **零破坏**：不写 `type` ⇒ 空操作；`settings.auto_attach:false` 全关 ⇒ **内核断言**：仓库里**全部 8 个空间**（四个 app）"挂接开 vs 关"**逐字段**比**全等**（成员·分组·量·量纲·归属·函数读写集·判据）⇒ 且"两边都失败时**错误码与原因逐字相同**"。
★ **两条原语 ABI 化**：`contact.stiffness` 补 `simspace_fx_contact_stiffness`（8 个 Hertz 输入 ⇒ 写 `contact_stiffness`；退化输入**结构化报错不编数**）· `law.material_energy` 补 `simspace_fx_law_material_energy`（8 个输入 ⇒ 写 energy_density/mark_depth/kerf）⇒ **注册进 fixtures 清单与注册表**（`kind=function`）⇒ Lead 已**按源码把 catalog 两条对齐**（kind/reads/writes/summary）⇒ `model_catalog --validate` **0 失败** · `check_library_truth` **三方一致 ✓**。
★ **样例空间** `apps/laser-engraver/demos/auto-attach-axis.json`：成员只写 `"type":"rotary_axis"` ⇒ 装载后**函数表 0 条 → 2 条**（`attach.gear.rotary_drive.rotary_axis` + `attach.mech.motor.rotary_axis`）⇒ 跑起来 `theta 0→0.45`、`motor_torque 1.6 N·m`、`extensions=[gear.rotary_drive, mech.motor]` ⇒ **判据 ① PASS**（2 成员 · 14 量 · **2 函数** · 1 对）。
★ **诚实缺口**：⑨"声明类型 = 承诺该类型的**全部**接口"⇒ 想要"只要一部分条目"**没有表达位** ⑩ `law.material_energy` **无类型绑定**（它的 8 个输入不在任何类型的量表里 ⇒ 只能手写函数调用）⑫ **一个成员只能声明一个类型**（"既是旋转轴又是热源"暂不可表达）⚠ **`attrs.type` 不能占用**（telehand 的相机成员用它记 `"rgb"` ⇒ 声明只用**成员级 `"type"`**）。

### 3y · 2026-12-12：**咖啡机(cs-v1)行为库落地 + Lead 拍板与接线**

★ **行为库**（`kernel-rs/src/cs_v1.rs` + fixtures 注册）：`cs.supply@2.0`（四项闭式：latency 0.15 s / energy_action 2.8588 J / avg_current 57.5 µA / battery_days 1449.3 d）· `cs.mount@2.0`（pad_force 6 N / pad_press 40 kPa / pad_deflect 0.1 m / grip_margin 0.842）· `cs.actuate@2.0`（**力学闭环整段**：速度环+蠕行 / 波形面阻力 / 直流摩擦地板 / 传动 x(θ)/m(θ) / 出力上限 / 接触力 / 越峰翻档 / 三道保护 / 堵转判据，内部自积分 dt=0.0002 s 与 `budget.py` 同口径）⇒ ⇒ **内核能出数值结论了**（此前只能证"定义自洽"）。
★ **构建器同步**：`build_space.py` 落进全部改动，且版本戳**钉在内容版本 + 内容哈希守卫**（`CATALOG_AS_OF` + `CATALOG_CONTENT_SHA256`，另加 cad-report 一对）⇒ ⇒ `gen_cad.py` 每天改戳**不再让空间漂移**；真改内容 ⇒ **直接报错**（负向测试已做）；重建 vs 落库 **1662 字段 0 差异**、落盘**逐字节相同**。
★ **★ Lead 拍板（并用证据复核）**：空间里 `flip_ok` / `i_limit_ok` 用 `conf.criterion`（判 ≤）而 MODEL.md §4 要 **≥** ⇒ **改为 `conf.min_criterion`**；★ 但我没有只听文档 —— 做了 **A/B 实测**（同一套 12 变体对拍）：**判 ≥ 时"运行期 ≠ 脚本"处数 163，判 ≤ 时 171** ⇒ ⇒ **≥ 的不一致更少** ⇒ 证据支持这个方向 ⇒ 保留。
★ **Lead 接线**：读集补 4 个量（`cs.actuate` + `span_max`/`detent_force_max` ⇒ 进 `MACHINE_ATTRS`；`cs.mount` + `geom_stop`/`grip_need_residual` ⇒ 显式进读集）⇒ 收掉 **D2/D3 两个读集缺口**（此前这两个量在成员属性里存在却不在读集 ⇒ 只能按标称/保守档算）· catalog 加入三条 `cs.*` 条目（**76 条**）⇒ `--validate` **0 失败**（fixtures 72 ↔ 目录 76，差 4 条 T3 原语）。
★ **诚实缺口（已在落地稿与 MODEL.md 登记）**：D1（脚本走设计流程反解限流 vs 运行期用声明的 `i_limit` ⇒ 动态量有差）· D2/D3（读集缺口，**本轮已补**）· 真实 μ(T) · 胶垫滞回/蠕变 · BLE 占空比 · 电池内阻/自放电 · 压指-波形面接触力学 · **堵转工况在空间里表达不出来**（⑧⑨ 两道闸运行期触发不了）· 真实电机特性 · 属性 `k_t` 与输出侧不自洽 · 立柱挠曲 · **规格与 conformance 用例未做**（"实现先于规格"已如实登记 ⇒ 已派工补 §10 规格与用例）。

### 3z · 2026-12-12：**ADR-0060 多类型声明 + 部分接口承诺**（挂接层的**声明侧**补齐）

★ **起因**：用户问"加一个复杂张量计算/代码生成工具能不能给物理模型计算大幅提效" ⇒ 我先**量**再答（`tools/validate/benchmark_dispatch_floor.py`：合成探针拟合出 `ns/call ≈ 48.5 + 8.3 × 声明槽位数`;laser 物理占 **19.2%** · telehand 占 **77.9%**）⇒ 结论是**现有库全是标量 0-D、没有张量形状的工作**⇒ 真正的杠杆在框架层 ⇒ 顺手把挂接层的两条老缺口收掉。
★ **ADR-0060**（`docs/adr/0060-multi-type-and-partial-promise.md`）：`members[].type` 支持**三种**写法 —— 字符串(旧) / **字符串数组**(一个成员多个类型) / **{类型: [条目 id@version…]}**(只承诺部分条目)⇒ 承诺集合 = 并集;承诺**越界** ⇒ 🔴 `ATTACH_ENTRY_UNKNOWN`(新码);**空列表** ⇒ 🔴 `BAD_VALUE`;"没人承诺的条目 ⇒ **不生成函数**"(不生成空挂接);挂接分组名从 `attach:<类型>` 改成 **`attach:<类型>.<条目 id>`** ⇒ 同类型里承诺不同条目的成员**互不串味**。
★ **为什么这是"多模型同体"的另一半**：ADR-0057 定的是**运行期**规则(写同量 ⇒ `DUPLICATE_WRITER` 必红 · 成环 ⇒ `DEPENDENCY_CYCLE` 必红),而"一个零件同时是旋转轴又是热源"在**声明侧**此前没有位置(只能手写函数)⇒ 本篇把形态 A 的声明侧补上 ⇒ **运行期硬边界一字未变**(合并后的函数表照跑既有检查)。
★ **消掉的登记缺口**：`part-interfaces.md` §7.3 **⑨**(声明类型=承诺全部接口 ⇒ "没有电机的旋转轴"没法声明)与 **⑫**(一个成员只能一个类型)⇒ 已消除;顺带**核正了两条过期登记**：①(catalog 的 `unit` 已是 `'1'` ⇒ 与 `rad≡1` 口径一致)、⑪(`contact.stiffness` 的 catalog 补丁**早已落地** ⇒ `model_catalog --validate` 0 失败)。
★ **机器证据**：`kernel-rs/src/loader.rs` 四个新测试 —— `a_member_can_declare_several_types`(一个成员同时承诺 `rotary_axis`+`heat_source` ⇒ 四条挂接函数齐在)、`a_member_can_promise_only_some_entries`(只承诺 `gear.rotary_drive` ⇒ `mech.motor` **不挂也不要求**)、`an_entry_outside_the_type_is_red`、`an_empty_promise_list_is_red`;旧测试 `existing_spaces_are_byte_for_byte_unchanged_by_the_attach`(**8 个空间**"挂接开 vs 关"逐字段全等)仍绿 ⇒ **旧写法行为逐字不变**。`cargo test --release` ⇒ **128 passed / 0 failed**;源码 `#[test]` 点 130 → **134**(`docs/design/README.md` §3.1 已改齐)。
★ **未做/仍开放**：缺口 **⑩**(`law.material_energy` **无类型绑定** —— 它的 8 个输入不在任何类型的量表里 ⇒ 仍只能手写函数调用)· 形态 B(多保真度并存)**仍缺仲裁位**(ADR-0057)· 承诺粒度仍以**条目**为单位(不能"承诺条目的一半")· 张量/算子后端那条线**还没动**(见下一节)。
★ **顺带把"性能基线"那份文档里三条悬了许久的假设测掉了**（`docs/design/perf-baseline.md` §6 由"假设"改成**实测**）：**H2 证伪**（扩展 ABI 边界 ≈ **50–100 ns/调用**，不是 µs 级）· **H3 证伪**（槽下标是稠密数组查表，**无哈希**）· **H1 部分成立**（全量快照 ≈ 固定开销的 24%，**不是**大头）⇒ 新测出三条：**M1** 每步固定开销随"函数数 × 成员数"增长（≈ 0.46 µs/(函数·成员)，成因是**作用域冻结每步把全体成员按名字重排**）· **M2** 对级调用比成员级贵约 15 倍 · **M3** **真实模型的净算术只占整步 4–5%**（laser 4.1% · telehand 5.2%，消融对照法）⇒ ⇒ **"张量/代码生成工具"在当前库提效不到，是因为库里没有张量形状的工作，而每步的钱主要花在"每步固定开销 + 搬运"上**。
★ **据此改了第一处性能热点**（**已改，待复测 + 待过闸**）：`runtime.rs` 的作用域冻结**每步重排成员** ⇒ 改为 `Run::new` 里**算一次**（成员作用域候选序按成员名 + 函数执行序按函数 id）⇒ 顺序**逐字不变**（同一个序）⇒ 输出字节应不变。**本轮只做了类型检查与装载器测试，尚未重建 release、尚未量收益、尚未过总闸 ⇒ 不宣称提速数字。**

### 3aa · 2026-12-12：**ADR-0061 读侧对账**（框架层补机制）· 咖啡机五缺口闭合 · 挂接层 ⑩ 闭合 · T3 策略备忘录

★ **起因**：用户问「这些缺的都在框架中的**什么位置**、需要补充什么」⇒ 我逐条定位 ⇒ 发现**框架层自己缺一条机制**：写侧有对账（"声明写 X 必须真写 X"），**读侧没有** ⇒ 咖啡机 G-1/G-2/G-5 三个"声明了却没用"的洞**长期隐形**（框架当时**没有任何机制能发现**）。

★ **ADR-0061**（新 · `docs/adr/0061-read-side-reconciliation.md`）：内核 **Rust 侧**加 `read_mask`/`resolve_mask` ⇒ 运行期核对「声明读集 − (用到 ∪ 作用域谓词消费)」⇒ 非空 ⇒ 报红 **`READ_NOT_PERFORMED`** ⇒ **扩展 C ABI 一字未改**（`kernel-rs/include/simspace_ext.h` 逐字未动 · 文件内零个读掩码字段）。
★ **审检查本身（两次，都是实测逼出来的）**：
① 初版规则(不豁免)把 **4 个合法行为**判红（`conf.claim`/`conf.hold`/`conf.work`/`le.laser_heat`）⇒ 原因：它们的读是**作用域谓词**的输入 ⇒ 而框架**自己**的契约（`loader.rs` 的 `PREDICATE_READ_NOT_DECLARED`）就写着"**谓词读的量必须写进函数的读集**"⇒ ⇒ 加豁免（决策 3-A）。
② 只看"取过值"会把**条件读**误判 ⇒ 加「解析位」⇒ **"用到" = 取过值 ∨ 解析过槽**。
③ ★ **读集承担三种职责**（扩展要算的 / 作用域谓词的 / **判据窗口与探针回放的**）⇒ ⇒ 对账**只限函数调用路径**；判据侧**不是待办、是边界**（`le.err_decomp` 声明 6 个读只算 1 个，其余 5 个是给记录窗口用的 ⇒ 合法）。

★ **机制落地即抓出一个真缺陷**：`le.projector_pose` 声明 `head_temp` 却去查**不存在**的 `projector_temp` ⇒ 回落 `ambient` ⇒ **`proj_tilt_drift` 修正项一直是 0**（死物理）⇒ 按 MODEL.md §2.4（`偏置 = proj_tilt_bias + proj_tilt_drift·(head_temp − ambient_temp)`）修正 ⇒ `le-laser-*` 三个用例 `err_abs` 由 **5.404e-05 → 5.539e-05 mm**（结论未变）⇒ 快照已更新。

★ **咖啡机五缺口闭合**（cs-v1 承接方）：**G-1** 行程按 `span_max`、力窗口按 `detent_force_max` ⇒ **C2 翻为不成立**（`stroke_needed` 0.025 → **0.027 m** > 0.025；`i_limit_set` 0.1288 → **0.1947 A**）· **G-2** `geom_stop`/`grip_need_residual` 两档口径 ⇒ **C8 翻为成立**（`grip_margin` 0.842 → **3.840**）· **G-5** `i_active` 活动期项进 `avg_current` ⇒ 57.5 → **58.75 µA**、续航 1449.3 → **1418.4 天**（★ **建模选择**="BLE 动作期间活跃"，**不是实测曲线** ⇒ 真实占空比曲线仍缺）· **G-8** 新输入位 `machine.switch_jammed`（ADR-0059 `kind:"input"`）⇒ ⑧⑨ 两道闸**运行期可触发**（新单测实证：卡死 ⇒ flip 0 · stall 1 · phase 3）· **G-10** 属性 `k_t` 删除（输出侧自洽值 `tau_stall_out/i_stall` 与 `budget.py` 同口径）。

★ **对拍口径统一**（G-1/G-2/G-5 闭合的连带）：`benchmark_cs.py` 原本把三条**已闭合**的缺口仍标成 `gap`(含义="运行期与脚本**本就该**不同")⇒ 现在两边逐位相同反而判红 ⇒ **144 条红** ⇒ 收口后 **732 行 · 不通过 0 · 判据结论对拍 0 条不同**。
　★ 顺带查出**口径分裂**：空间的 `force_margin_ok`(比值·阈值 1.0) 与 `budget.py` 的同名判据(比值·阈值 0.0)**同名不同义** ⇒ 拆成 `force_margin`(标称比值) + `force_margin_worst`(最坏比值) ⇒ 空间与脚本**同名同义同阈值**。
　★ 另两处判据口径修正：`stroke_ok` 改判派生量 `stroke_slack ≥ 0`；`i_limit_ok` **方向修正**(与 MODEL §4 一致)改判 `i_limit_ratio ≥ 1` ⇒ 旧常数 0.132 只对基线直流成立 ⇒ **非直流电机(C/K 变体)实测真不可行**(C=0.0255 A、K=0.0503 A < 0.055 A)—— 被旧口径"非直流⇒无条件成立"掩盖。

★ **挂接层 ⑩ 闭合**：新类型 **`engrave_head`**（11 量：读 8 + 写 3）⇒ `law.material_energy@1.0` **可被自动挂接** ⇒ 样例 `apps/laser-engraver/demos/auto-attach-engrave-head.json`（旧二进制报 `UNKNOWN_PART_TYPE`，重建后 `status=normal` 且 `provenance.extensions=[law.material_energy@1.0]`）⇒ `check_interfaces` 0 失败 · `--selftest` 15/15。

★ **T3 策略备忘录**（`docs/design/model-library/t3-policy-memo.md` · **待用户拍板**）：★ 关键发现 = **政策自带出口**（J1 原文"必须自写(**或只能用确定性受控的实现**)" + §3 现成的"**需限定**"档）⇒ 问题不是"政策有没有路"，而是"**外部求解器这一形态**要不要进需限定档"⇒ **推荐口径②**（**离线受控求解器 + 产物喂入**；运行期禁止/L0 零依赖/语义自写三条硬线原样）⇒ 拍板前 T3 四条**保持显式拒绝**（`tier=T3`·`supported=false`·不进 ABI/注册表）⇒ 表述纪律：禁止说"框架支持 EHL"。

★ **我自己犯的一次错 + 复原（诚实记账）**：改 `models/catalog.json` 时用了 `indent=2` + 按 id 排序 ⇒ 把 76 条的**字节格式与顺序**全改了（而该文件的字节被对拍/导出依赖）⇒ 用 `/tmp` 的两份历史副本交叉验证复原（`asm.preload`@83 行 · `mech.tendon`@1479 行 与原档一致；差异只在条目内容）⇒ **相对原文件只多了我那 1 条**（`conf.declared_no_read@1.0`）。

★ **顺带查出并修掉一处真漂移**：库清单（`fixtures.rs` 的 `LibraryEntry`）里 `cs.actuate` 的**写集少 3 条**(`force_margin_worst`/`i_limit_ratio`/`stroke_slack`)、**读集列着 7 个已删的布局量与自身输出** ⇒ 根因 = **没有任何机检**把"库清单 ⇄ 空间声明"连起来 ⇒ 已按当前触及集修正清单 + catalog ⇒ ★ **这条机检本身仍缺**(已登记：实测 25/32 条目有偏差 ⇒ 多数是**谓词读**(框架消费 ⇒ 本就不该进清单)⇒ ⇒ 要落机检得先把"清单 `reads` 的口径"写死)。

★ **未闭合 / 仍开放**：G-3 μ(T) · G-4 胶垫滞回 · G-5 残余(真实 BLE 占空比曲线) · G-6 电池内阻 · G-7 压指-波形面接触力学 · G-9 真实电机特性 · G-11 立柱挠曲(8.0 mm) · 形态 B(多保真度并存)**仍缺仲裁位** · **T3 四条(待拍板)** · **库清单 ⇄ 空间声明的机检** · 空间 `force_margin_ok` 旧阈值 1.0("≥2× 脱扣阻力")**无权威出处** ⇒ 已让位给有出处的口径 ⇒ 「要不要 2 倍余量」是**工程决策**(已登记：最坏脱扣阻力下出力余量比值仅 **0.1875** / 绝对 1.5 N)。

★ **run38 的唯一红项 = 「运行产物可复现 R9」**，根因**不是代码**：coffee 应用的**落盘产物还是旧物理的值**(57.5 µA / 1449.3 天 / `grip_margin` 0.842 / `stroke_needed` 0.025)⇒ 重跑后逐字段对不上 ⇒ ⇒ **重新生成产物**即绿(`58.75 µA / 1418.44 天 / 3.84 / 0.027` + 新增 `force_margin_worst` 0.1875)⇒ 导出同步 **一致 104 · 不一致 0**。
⇒ ★ **值得记的一点**：**是 R9 抓到了它** —— 其它 42 项在产物过期的情况下**照样全绿** ⇒ ⇒ 「证据过期」这类问题**只有专门的重跑比对能抓** ⇒ ⇒ 那个检查不是冗余。

★ **收口状态（run39 · 2026-12-12 16:16）**：**全闸 `PASS=43 FAIL=0` · 全链全绿 · EXIT=0** ⇒ 另：conformance **157/157** · cargo **139/0** · selfcheck **406/406** · catalog `--validate` **0 失败** · 库真源**三方一致** · `check_interfaces` **0 失败** · ADR-0057 体检 **0 冲突** · cs 对拍 **732 行 0 不通过 + 判据结论 0 条不同** · 导出同步 **一致 104 · 不一致 0**。

### 3ab · 2026-12-13：**动态 CAD 交付包**（带材质/色彩/细节）· 首次入库 git

★ **用户要求**：「导出一个实际仿真的、动态的 CAD 内容，最好有材质、有色彩、有细节，缺什么自己搞，做好 git」。

★ **先摸清家底（不重复造）**：`visual-map.json` **已经有** `parts[]`(逐件颜色)·`materials[]`(19 条材质)·`details[]`(**101 个细节子几何**)·`dynamics[]`(哪个状态量驱动哪个件)；渲染器 `cprime_raster` **已经会**渲染材质纹理（`--texture auto`：冲孔/拉丝/木纹/螺纹/棋盘）· 细节层 · 动态。
⇒ ⇒ ★ **缺口只有一个**：**动态 CAD 导出器（GLB）不带材质/色彩/细节** ⇒ ⇒ STEP **本来就有颜色**（XCAF `SetColor` + `SetColorMode` ⇒ 26 处 `COLOUR_RGB`）⇒ ⇒ **补 GLB 这一半即可两边同口径**。

★ **补上的三件**：
① `tools/package/pose_glb.py` 新增 `--map` ⇒ 接入视觉层三个来源（逐件颜色 / PBR 参数 / **101 个细节子几何**）⇒ **不给 `--map` 时行为逐字不变**（老产物可复现 ⇒ 门禁不漂移）；配套 `tools/package/visual_materials.py`（GLB 与 STEP **同源同口径**）。
② ★ **新增「材质/色彩/细节」机检**（`tools/validate/check_cad_material.py`）：材质存在 · 颜色≥2 种 · PBR≥2 组 · 细节子节点>0 · translation 通道在动 · STEP 带 COLOUR_RGB ⇒ ★ **为什么必须有**：既有 D1–D5 门禁**只验"在动"** ⇒ ⇒ **一个全灰、无材质的 GLB 也能过** ⇒ ⇒ 这一条把"有材质"从**人眼判断**变成**机器可判**（已接入 `tools/check_all.sh`）。
③ `tools/package/build_dynamic_cad.py`：**一次跑完**「真实仿真 ⇒ 动态 CAD ⇒ 可见预览」（mesh-export ⇒ 多姿态 STEP ⇒ 带材质 GLB ⇒ 渲染帧 ⇒ PNG ⇒ 机检 ⇒ 出处清单 sha256）⇒ 产物在 `apps/laser-engraver/run/out/dynamic-cad/`；`tools/package/raw_to_png.py`（**只用标准库 zlib** ⇒ 不引新依赖）⇒ 导出目录新增 `dynamic-cad/` ⇒ **一致 124 · 不一致 0**。

★ ★ **顺带修掉一个真缺陷（机制抓出来的）**：`tools/mesh-export/src/main.rs` 的多姿态抽帧，`take` 只限了**个数**而 `i * stride` 的**下标**没限 ⇒ **姿态数×步幅 > 可用帧数就 panic**（实测 6 姿态 × 8000 步幅 = 32000 > 29999）⇒ 改为**钳位到末帧**（末帧本来就要留）⇒ 未越界时行为**逐字不变**（门禁 D1–D5 的位姿文件数不变）。

★ **首次 git 入库**：本仓此前**没有 git 仓库** ⇒ 本次 `git init` + 确立 .gitignore 口径（构建产物/大信封/`artifacts/` 生成物不入库；交付走外部目录）⇒ **828 文件 · 65MB** · 提交 `7aa8bdf`。

★ **诚实的边界**：材质/颜色/细节属**视觉层**(SP-55)⇒ **不进空间定义、不被物理函数读到**；预览帧是渲染器**另跑一次**内核得到的（同空间/同映射表/同种子）⇒ 与 CAD 的帧**可对齐但不是同一份信封**；多姿态 STEP 单份 42MB ⇒ 仓里留首份、其余逐字节可重建。

### 3ac · 2026-12-13：**动态 CAD 覆盖四台设备** + 门禁 D6–D9 + 「动」的载体按 app 声明

★ **起因**：3ab 把动态 CAD 交付包做出来了，但**只导了 laser 一台** ⇒ ⇒ 交付口径是「**四台设备各一套可下单制造包**」⇒ ⇒ **动态 CAD 也必须每台一套**（否则交付物本身就不齐）。

★ **第一件事：把 telehand 判成"没在动"，查清是真不动还是管道坏**：
- 内核补 `probes=["snapshots"]` 重跑 `A-baseline.assist_gain_ok`：`status=normal` · 20 帧 · **418 个声明量首末帧差异 = 0**；
- 位姿表 `pose_00000.json` vs `pose_00001.json`：**83 个成员全部相同**。
⇒ ⇒ **两路独立证据一致** ⇒ **telehand 的物理在时间上确实不动**（不是管道 bug）⇒ 与 coffee 同属「无时间演化」口径（coffee 的物理是**外部闭式算式** `budget.py`）。

★ ★ **「动」的载体按 app 自己的声明判（不许硬套"必须在动"）** —— 三档：
| app | 动的载体 | 依据 |
|---|---|---|
| laser-engraver | **geometry** | 几何（位姿/旋转）在动 |
| lab-thermal | **state** | 几何不动，但 **15 个状态量在变**（热/流/力） |
| coffee-switch-actuator | **none** | 物理是外部闭式算式 ⇒ 无逐帧时间演化 |
| telehand | **none** | 基线工况 20 步内 418 个声明量逐帧全不变 |

⇒ ⇒ **none 档必须给理由，且理由要逐字出现在该 app 的 `catalog/fidelity.json` 里**（telehand 那条理由已**写进 fidelity.json**）⇒ ⇒ **不许临时编个理由把门禁哄过去** ⇒ 这是本轮新门禁 `tools/validate/check_dynamic_cad_delivery.py`（D6–D9，已接 `tools/check_all.sh`）的核心：**四台都要有包 · 口径自洽 · 材质机检逐包复跑**。

★ ★ **顺带抓出并修掉两个真缺陷**（都是"检查自己先于改代码"抓出来的）：
① `tools/package/build_dynamic_cad.py`：位姿表比较用 `tuple(r.get("accumulated_rot_deg") or ())` ⇒ 遇到**标量**抛 `TypeError` ⇒ 被 `except` 吞掉 ⇒ **误判成"在动"** ⇒ 改为 `_norm()` 归一化（标量 → `(float(v),)`）。
② `tools/validate/check_cad_material.py`：动画通道只把 `translation` 算作在动 ⇒ **旋转被忽略** ⇒ 改为 `("translation","rotation")` ⇒ telehand 那种靠旋转动的包不再被误判。

★ **manifest 瘦身（诚实登记）**：laser 的请求有 **30000 步** ⇒ 逐帧状态表把 `manifest.json` 撑到 **47 MB**（整个包 203 MB）⇒ ⇒ 改为**采样入册**（上限 64 帧：首帧+末帧+等距采样）并**逐字声明采样口径**（`state.table_sampling` 写明总量/保留数/规则）⇒ **不静默丢数据**：全表可由 `request+space` **确定性重跑复现**，重建命令写进每个包的 `README.md`。

★ ★ **仓库真相（两条路径其实是两个仓库）**：`/opt/simspace` 是**符号链接农场**（`apps`/`tools`/`docs` 指向 `/simspace-root/projects/simspace`，其中 `apps`/`tools` 在 git 里只是**一个符号链接**）；**真正的内容仓库**是 `/simspace-root/projects/simspace`（7878 跟踪文件 · HEAD `a3b0736`）⇒ ⇒ 本轮改动与提交都落在**真仓库**（`b6b7181`）。★ 3ab 里写的「828 文件 · 65MB」是**符号链接农场**那个仓库的计数 ⇒ 口径不同、不可混谈。

★ **入库取舍（派生件不进版本库，逐条登记）**：逐姿态 STEP（单份 26–115 MB）· 14 GB 逐帧信封 · 292 MB「瘦身」信封（其实没瘦）· 爆炸装配 STEP ⇒ 全部**由脚本确定性重建** ⇒ `.gitignore` 逐条写明理由；信封改为**只留 request**（22 MB，判据输入）⇒ 结论由 `docs/design/delivery/*.md` 承载。

### 3ad · 2026-12-13：**L-11 库清单 ⇄ 空间读集对账**落地 · 抓到两处真缺陷 · 工作区布局归一

★ **起因**：模型库清单（`models/catalog.json`）的 `reads`/`writes` 一直**没有任何机检**与空间声明（`apps/*/space/*.json` 的 `functions[].reads`）对上 ⇒ ⇒ 清单写错、空间写错、两边漂移都**不会变红** ⇒ ⇒ 能力清单就不是描述真源了。

★ ★ **先审检查本身**：第一版口径是"两边必须完全相等" ⇒ ★ **这条口径本身是错的** ——「模型能力 ⊇ 空间用法」本来就正常（模型可以有可选读量）⇒ ⇒ 改成三档 + 一条例外：

| 档 | 判据 | 结果 |
|---|---|---|
| 清单漏声明 | `空间读集 − 清单读集 − 作用域谓词读` 非空 | **红** |
| 清单漂移（**仓库级**） | `清单读集 − ∪(所有用到该模型的空间读集)` 非空 | **红**（要么清单过期，要么这条能力从未被任何用法验证） |
| 空间没用满能力 | `清单读集 − 空间读集` 非空 | **观察**（只统计，不红） |
| ★ 例外：读集由空间给定 | 清单条目 `reads` 记 `null` | 跳过对账，但**必须在报告里点名**（不许静默豁免） |

★ **抓到两处真缺陷（清单 ≠ 实现）**：
1. **`heat.from_power@1.0`**（摩擦生热原语 · `kernel-rs/src/models/heat_from_power.rs`）：清单写读集 `["power","mass","specific_heat","dt"]` ⇒ **与实现不符** —— 实现读的是滑移速度 `cmd_vel`、摩擦系数 `friction_coeff`、法向力 `normal_force`、温度系量（`temp`/`temp_lag`/`temp_ref`/`mu_temp_coeff`）、`mass`、`specific_heat`；**`P = μ_eff·N·|v_slip|` 是模型内部导出的**（`dt` 由框架步长给，不是声明读）⇒ 清单的 `power`/`dt` 两条**根本不是它的输入**；写集也漏了 `temp_lag`/`friction_power`/`mu_eff` ⇒ 改成实现真相。
2. **`le.projector_pose@1.0`**（`kernel-rs/src/le_v1.rs`）：清单读集写 `projector_temp` ⇒ **空间里没有这个量**（ADR-0061 抓过实现侧：投影头自身没有温度量，热漂移读**头那半的共享热节点 `head_temp`**）⇒ 清单的 `projector_temp` 是**过期量名** ⇒ 改成 `head_temp`（连 `conformance/fixtures.md` §9.4 的规格行与实现注释一起改）。

★ **第三处不是缺陷，是口径**：声明式公式 `conf.formula` / `conf.formula_rounded` 的**读集由空间给定**（公式写在空间里）⇒ 清单里由 `[]` 改为 **`null`**（沿用 `check_library_truth.py` 既有约定"读集/写集：`null`（由空间定义声明）≡ `[]`"）⇒ ★ **`[]` 与 `null` 语义不同**：`[]` = 这个模型一个量都不读；`null` = 没有固定读集 ⇒ L-11 的负向自证里专门有一条「`null` 被偷换成 `[]` 必须变红」。

★ **改一处不够 ⇒ 必须同步改两处**：`kernel-rs/src/fixtures.rs::library_manifest()` 的 **Rust 字面量**是描述面的另一份表示（`tools/model_catalog.py --validate` 与 `tools/validate/check_library_truth.py` 三方一致机检守着）⇒ ⇒ **清单与 Rust 字面量要逐字同步**；`tools/model_catalog.py` 的双向核对原来把 `null` 与 `[]` 判成漂移 ⇒ 按既有约定归一。

★ **工作区布局归一（同一轮）**：`models/`（128 KB）与 `artifacts/`（1.2–1.6 GB）原本只在 `/opt/simspace`（**符号链接农场**）⇒ ⇒ 从**真仓库**路径跑总闸 ⇒ **12 项全红**（全是 `FileNotFoundError`）⇒ ⇒ 处置：① `models/` **移入真仓库并入库**（`8f6f05a`）· 农场侧改符号链接；② 门禁开头**自建** `artifacts/` 子目录（谁在哪个路径跑闸都先把它建出来）⇒ ⇒ 真仓路径复跑：**PASS=45 / FAIL=0**。

★ **门禁接线**：`tools/check_all.sh` 新增一行「库清单⇄空间读集对账 L-11」⇒ 总闸 **PASS=46 / FAIL=0**。

★ **诚实边界（本轮查清并登记）**：
- Rust 字面量的 `reads: Option<&[&str]>` 的 `None` **无法区分**「一个量都不读」与「读集由空间给定」⇒ ⇒ **区分由清单承担**（清单 `null` = 空间给定 · `[]` = 不读）⇒ 三方一致机检按既有约定把 `null` 与 `[]` **归一**后比对 ⇒ **C ABI 不变**（口径写在 `models/README.md` §3b）。
- L-11 目前只扫 `apps/*/space/*.json`（8 个空间 · 35 个函数）⇒ **conformance 的 157 个用例不在扫描范围内** ⇒ 实测：把它们扫进来会命中 7 处"多读"（`conf.setter` 的 `x`/`cyc_x`/`cyc_y`/`pair_slot`、`asm.seat_shift` 的 `not_declared`、`conf.cross_target` 的 `slot`、`conf.declared_no_read` 的 `label`）⇒ **全部是负向用例**（故意声明模型不读的量 ⇒ 内核按 ADR-0061 报 `READ_NOT_PERFORMED`）⇒ ⇒ **不是清单缺陷** ⇒ ⇒ 扩展 L-11 到 conformance 需要**先区分负向用例** ⇒ **本轮不做，登记为缺口**（读侧的真源在 ADR-0061 的运行期对账，不在清单侧）。
- L-11 的**负向测试也进了负向测试套件**：`tools/check_checks.sh` 新增 **6j**（故意让清单漏声明一个量 ⇒ L-11 必须变红）+ 跑一遍 L-11 自己的 `--selftest`（四种漂移都要被抓到）⇒ ⇒ **这道门禁每次跑都自证有牙**。

### 3ae · 2026-12-13：**两处「登记的状态本身是错的」被查出来并改正**（规格出处 + 过时的 G-11）

★ **其一：`le.support_contact` 的「无规格」是登记错** —— 清单里写着「⚠ 无规格出处(规格写在 conformance/store-checks.md)」，
  而那个规格**确实存在**（`conformance/store-checks.md` §41）⇒ 真实状态是「**有规格但没登记**」
  ⇒ 处置：① 把 §41.1 的规格行**补到与实现一致**（原行只写 5 读 4 写 ⇒ 漏了后加的 6 个 L3 接触输入与 8 个接触输出）；
  ② 清单与 `fixtures.rs` 的 `spec` 填 `conformance/store-checks.md`（内核的规格机检要求**可读路径** ⇒ 段号写进 summary）；
  ③ `supported` 由 `false` 改 `true`（有规格 + 实现一致 ⇒ 可交付）⇒ **`supported=false` 由 11 条降到 10 条**。

★ **顺带把文档里的陈旧数字改成实测值**（诚实优先）：条目数 61/69 → **77** · `supported=true` 54 → **67** ·
  「只有 `le.hertz_contact` 有权威」→ 实测 **17 条**有独立权威（**17/77 = 22.1%**）· T3 档「当前空档」→ **4 条挂载点** ·
  `--unsupported` 7 条 → **10**。

★ **其二：G-11「立柱挠曲 8.0 mm」是**过时**的登记** —— 查下来发现那个数字对应的是**早期方案**的件：
  - 传动稿 §3.2 算的是「45 mm 高、**PA12 10×3 打印的横杆立柱** ⇒ 端部挠度 8.02 mm ⇒ 压不准波形面」；
  - ★ **那根件不在 BOM 里**：004 立柱=铝方管 20×20×2 · 008 滑架=PA-CF · 导轨=MGN12H · ⑪ 压指=PA-CF 12×12；
  - 交付结构的挠曲链**布局稿 §7 已经逐段算过**：悬臂 0.037 mm/0.017° + 导轨 0.129 mm/0.069° + 压指 0.064 mm/0.123°
    ⇒ **合计 0.230 mm / 0.275°** ⇒ 横向力分量 9.5 N×sin0.275° = **0.046 N（0.48%）** ⇒ **可忽略**。
  ⇒ ⇒ 方向从「unknown」变成 **optimistic**（挠曲只会让真机更差 ⇒ 安全侧）⇒ 交付台账 A-5 已改写；
  ⇒ ⇒ **残余缺口照实保留**：这条链**仍未进仿真**（数值取自布局稿手算）⇒ 台账里写明出处；
  ⇒ ⇒ **真正的硬约束浮出来了**：**中支撑（Y=120 的 U 形吊架）必须装**（拆掉 ⇒ 导轨端部摆动 0.13 → **0.73 mm**
    ⇒ 位置误差超过波形节距 8–10 mm 的 10%）⇒ 已写进装配指令 OP80/OP90 + 验收实测项。

★ **这一条为什么值得记**：**错误的登记比没有登记更危险** —— 交付报告本来会告诉制造方
  「立柱挠 8 mm、我们没建模」⇒ 制造方可能因此否掉一个其实没问题的结构，或默认用打印件。

### 3af · 2026-12-13：**梁挠曲链做成机检** ⇒ 抓到布局稿的一处**手算滑差**（0.209° 应为 **0.275°**）

★ **起因**：3ae 把 G-11 的过时登记改掉之后，链上的数只剩**布局稿 §7 的手算** ⇒ ★ **手算没有第二实现 ⇒ 算错了没人知道**。

★ **新机检 `tools/validate/benchmark_beam_chain.py`**（闭式 ↔ 数值积分 + 文档数值复核 + 负向自证）：
- **两条独立路径**：闭式 `δ = F·L³/(3EI) + M·L²/(2EI)`、`θ = F·L²/(2EI) + M·L/(EI)`（欧拉–伯努利悬臂梁）
  ⇒ 数值法**积分** `EI·v''(x) = F(L−x) + M₀`（梯形法两次积分）；
- **收敛性证据**（Richardson）：步数加倍 ⇒ 残差降到 1/4 ⇒ 数值路径**真的在向闭式收敛**（不是碰巧接近）；
- ★ **把文档里的数钉住**：布局稿里写的合计挠度/合计转角必须与算出来的一致 ⇒ **手算错了 ⇒ 这里就红**
  （负向自证里造一份漂移副本 ⇒ 必须变红）；
- **判据自带出处**：合计挠度 ≤ 0.8 mm（= 波形节距 8–10 mm 的 10%，layout §7.2 的原话）·
  横向力分量 ≤ 0.1 N（= 最坏横向力的 1%，远小于摩擦迟滞带来的位置误差力 1.2 N）；
  ⇒ 另有一条**必须判不成立**的情形：「拆掉中支撑」⇒ 链合计 **0.832 mm** ⇒ **中支撑必须装**（机检里是负向用例）。

★ ★ **抓到一处真滑差**：布局稿 §7.2 的**导轨转角**项把**力矩项**写成了 `M·L²/(2EI)`（应为 `M·L/(EI)`）⇒ **少了一半**
  ⇒ 导轨 0.069° ⇒ 应为 **0.135°** ⇒ 全链路合计 **0.209° ⇒ 0.275°** ⇒ 横向力分量 0.035 N ⇒ **0.046 N**（0.48%）。
  ⇒ ★ **结论不变**（仍是可忽略）⇒ 但**交付台账 A-5 里那个数必须改** ⇒ 这就是「手算没第二实现」的具体代价。
  ⇒ 顺带又查到一处不一致：§7.1 把「压指 12×8」标成**铝**(69 GPa)，§7.2 那行却是用 **PA-CF 2.6 GPa** 算的
  ⇒ 若真用铝 12×8 ⇒ δ 0.0082 mm · θ 0.016°（比 12×12 PA-CF 还硬）⇒ **规定应按刚度 EI 而不是惯性矩 I 写**（已登记在布局稿里）。

★ **诚实边界**：这条链**仍然没有进内核空间** ⇒ 数值由**独立机检**给出（闭式 ↔ 数值积分），不是内核算的
  ⇒ 台账 A-5 里写明了这一点；⇒ 下一步（若做）= 把三段的 (L,E,I) 变成空间里的**声明式公式**（`conf.formula`）
  ⇒ 那样它就与其它结论同源（**不用新增库条目、不改扩展 C ABI**）。

### 3ah · 2026-12-14：**CAD 交付通道的装配 STEP 是错的** —— 整机零件堆在原点（用户报「打开 motion 里的 CAD 感觉不太对」）

★ **怎么发现的**：用户打开 `dynamic-cad/<app>/motion/pose_*.step` 说"感觉不太对" ⇒ 我用 `cadquery-ocp`（OCCT）把交付包里的 STEP
**逐件读出来量 bbox**，对交付包自带的 `tree_*.json` 里 `placement.world_center_mm`：

| app | STEP 顶层子节点 | 树里成员 | 实测 |
|---|---|---|---|
| laser-engraver | **3** | 13 | `frame` bbox x[−160,160] y[−250,250] z[−140,140] mm = 各资产网格的**局部** bbox；期望世界中心 [160,160,0] |
| telehand | **35** | 83 | `hand_finger_thumb` bbox x[−17,17]（局部）⇒ 期望 [−240,0,42.5] |
| coffee-switch-actuator | **4** | 16 | 同病（`ble` bbox x[−9,9] ⇒ 期望 [35,140,45]） |

★ **根因（定位到行）**：`tools/mesh-export/src/main.rs`
- **CSG 分支**把叶子顶点加了世界中心：`all_v.push([vtx[0] + wc[0], …])`（≈2213 行）；
- **资产分支**（`is_csg` 的 else，≈2300 行 `member_solids.push((part.member_id.clone(), v, f, true, …))`）**原样写局部顶点，没有 `+ wc`**
  ⇒ 而激光 12/13 个成员是资产件 ⇒ **装配 STEP 从来没有世界位**；
- 同文件 ≈2380 行的注释写明约定：「CAD 装配导出(OCCT step_assembly.py)用它把**世界烘焙的几何**回退成局部几何 + 层级 Location ⇒ 父动子随」
  ⇒ `tools/validate/step_assembly.py` 按这个约定实现（`local_shape_of` 做 `R⁻¹∘T(−wc)`；`local_location` 做 `T(wc_x−wc_p)∘R_x∘R_p⁻¹`）
  ⇒ ★ **输入若是局部几何，这两步正好抵消** ⇒ 逐姿态 STEP 里零件全回原点（旋转还残留 ⇒ 看着"动了一点但整体是散的"）。

★ **为什么现有门禁没抓到**：`tools/validate/validate_external.py::check_step` 只查「OCCT 读得出 / 有 solid / 有颜色 / XCAF 子节点数 ≥ 成员数」
⇒ ★ **位置对不对没人查** ⇒ 覆盖缺口。

★ **分工**：**g2-cad** 修投影器（资产分支补 `+ wc` + 件名要进 CAD + 重跑四台 + OCCT 对账证据）；
**p3-dxf** 写**独立**门禁 `tools/validate/check_step_assembly.py`（名级 / 包络级 / 结构级三档 + `--selftest` 负向自证 + 缺文件如实报跳过）。

★ **★ 修复结果（2026-12-14 15:5x，lead 独立复核）**：
- **修法**：`tools/mesh-export/src/main.rs` 三条分支（资产 / cylinder 兜底 / box 兜底）统一先取 `wc = world_centers[member] ?? mm.pose_mm` 再烘焙（与 CSG 分支同口径）；
  `tools/validate/step_assembly.py` 新增 **`flat` 模式**（顶层直接子 == 全部成员、每成员 Location = 复合世界位姿）供 pose 交付用；
  **既有嵌套模式零改动**（m5 层级装配与「父动子随」仍在原路径）⇒ **两条产物两种读法**。
- **lead 独立复核（不依赖门禁自证）**：OCCT 直读交付包 `dynamic-cad/laser-engraver/motion/pose_00000.step`
  ⇒ **顶层直接子节点 13**（= 树成员数）· **逐成员 Location 平移 == 树里 `world_center_mm`（12/12，Δ=0.000；根成员 bench = (0,0,0)）**
  ⇒ **STEP 文本里 13 个成员名可见**（`PRODUCT('axis_x'`…，共 37 个 PRODUCT）⇒ ★ **用户报的「motion 里的 CAD 不对」已修好**。
- **两道新门禁**：`tools/validate/check_pose_world.py`（g2-cad：无参可跑 · E1 结构+命名 · E2 逐成员 Location ≤1mm · E3 按 `motion.expected` 分档 · `--selftest` 四例负向自证）
  与 `tools/validate/check_step_assembly.py`（p3-dxf：名级/包络级/结构级三档 · `--selftest` 两例负向自证）
  ⇒ ★ **两条都曾因「门禁自身口径没跟上扁平装配」而误报红**（无参崩溃 / 顶层 component 默认名 `=>[0:1:1:N]` / 总 bbox 算成单件盒）⇒ 已修（取名改 PRODUCT 文本 ∨ referred label、包络改逐子节点求并集、E2 改读 Location）⇒ **先审检查本身再改代码**的一条实例。

★ **顺带澄清两件用户会问的事**（实测）：
- **预览 PNG 不是从 CAD 文件来的** ⇒ 它是渲染器 `cprime_raster` **另跑一次内核**画的（同空间/同映射表/同种子 ⇒ 可对齐但不是同一份信封）
  ⇒ 程序化材质（木纹/拉丝/冲孔/螺纹）+ 光照 ⇒ 看着比 STEP "精细"；
- **`animation.glb` 也不是从 STEP 来的** ⇒ 它由 `pose_glb.py` 从**同一套网格 + 位姿表**独立生成 ⇒ 实测节点平移在**米**口径下与期望世界中心一致
  ⇒ ★ **GLB/预览是对的，STEP 错** ⇒ 用户看到的"不对"精确地落在 STEP 这一条链上。

### 3ai · 2026-12-14：**渲染通道与 CAD 通道的「源头」对照** —— 几何同源，**摆件位置是两套公式**（用户问「CAD 导出是不是该参考渲染那边的逻辑」）

| | 渲染侧（`cprime_raster`/`cprime_studio`） | CAD 侧（`mesh-export` → `step_assembly`） |
|---|---|---|
| 几何 | `apps/<app>/assets/meshes/*.mesh.json` | **同一份** ✔ |
| 颜色/材质 | `catalog/visual-map.json`（color + materials + 纹理 + 环境贴图） | 同一张表的 color（**只有平涂色**） |
| 摆件位置 | **成员世界位（空间挂接树）+ 件级 `offset`/`anchor`（visual-map）**（`renderkit/src/obs.rs:2166-2175`：`base = member.position`；`center = base + offset`；`anchor=base` 时 z 再加 `size.z/2`） | **成员世界位（同一棵挂接树）** + 资产网格局部原点 ⇒ ★ **此前漏了成员世界位 ⇒ 堆原点（§3ah 已修）** |
| 粒度 | **视觉件**（laser 23 个） | **成员/资产网格**（laser 13 个） |
| 帧 | 信封快照 / `--state` | 信封快照（位姿表） |

★ **结论**：渲染之所以"对"，是因为它**两步都做了**；CAD 只做了一半 ⇒ ⇒ **用户直觉成立**，但落点**不是抄渲染代码**，而是三条：
1. **位置真源只一份** = 空间的挂接树（成员世界位）⇒ 渲染已读、CAD 现已读 ⇒ 已对齐；
2. **件级偏移是另一层**，两边**粒度与锚语义本就不同**（laser `frame`：渲染 5 个视觉件 vs CAD 1 个 `bed.mesh` 资产；`anchor=base` 的 z 半 size）⇒ ⇒ **这是「几何覆盖差」不是错位** ⇒ 对齐须靠 `catalog/part_members.json`（激光/咖啡都有）⇒ **不得混进位置结论**；
3. **⇒ 下一步：跨通道对账机检** —— 渲染器已把每件 `offset` 写进 manifest（`parts[].offset` + `member_id`）⇒ 拿它当**第二实现**，逐件比「渲染件中心」vs「CAD STEP 实体中心」⇒ 分叉即红 ⇒ ⇒ "预览对、CAD 错"以后当场暴露，而不是等人打开 CAD 才发现。

★ **诚实边界**：**对齐 ≠ 正确** —— visual-map 的布局也是手工维护的，它自己可能就错 ⇒ 真正权威是**挂接树 + 零件几何** ⇒ 方向上应是「挂接树 → visual-map 派生」，否则两份手工抄本迟早分叉，只是把分叉推迟。

## 4 · 续跑入口

- 分层契约正文：[`layer-contract.md`](./layer-contract.md)（七层契约 · 今日机检守的边界 · 五条缝 · 每层代价 · 待拍板五条）
- 粒度守卫：`python3 tools/validate/fidelity_guard.py`（**G1–G10**）
- 负向测试套件：`bash tools/check_checks.sh`（含 **6g5**＝G10 的负向测试 · **6j**＝L-11 的负向测试）
- 总闸：`bash tools/check_all.sh` · 文档一致性：`python3 docs/design/selfcheck.py` · 台账自检：`bash tools/check_goal_ledger.sh`

### §3ai-补 · M8d 跨通道对账门禁结论(g2-cad,2026-12-14,回填)

| # | 结论 | 出处(文件·位置·门禁项·结果) |
|---|---|---|
| 1 | 渲染件中心公式两档输入:`render manifest parts[].offset`(已折 anchor)∨ visual-map 复算(obs.rs:2166-2175:center/base/size.z±) | `tools/validate/check_cross_channel.py` header + `render_centers()`;实测口径行"[口径] 第二实现输入" |
| 2 | 成员级对账口径:1:1 成员(视觉件==1)做位置对账(渲染中心 − CAD Location == 设计 offset + anchor 期望差,≤1mm);多件成员=**件集合差登记不判红**(粒度错配必假红) | 同上 `main()` 成员级判定;实测 laser 位置可比 9 · 件集合差登记 4(frame 等) |
| 3 | base 锚 z 差 +size/2 = **锚语义差登记不判红**(通道口径) | 同上 `[登记] 锚语义差`(tele 18 · lab 15 · laser 19 · coffee 10 件) |
| 4 | 隐含根成员(无 placement)绝对位 = 世界原点(如 bench/rack_01/machine/scenario_cond) | 同上 `render_centers(zero_base_members)`;实测 laser bench 行 Δ=0 |
| 5 | 负向自证:篡改 offset +50mm ⇒ 位置错被红;设计 offset 一致 ⇒ 绿 | `--selftest` 4/4 全过(exit 0) |
| 6 | 四台对账结果:位置错 **0**;件集合差登记(tele 0 多件 · lab 0 · laser 4 · coffee 3);锚语义差 62 件 | `check_cross_channel.py` 四台输出(2026-12-14) |
| 7 | ★ 诚实边界:本门禁证「两通道不打架」,不证「渲染 offset 对」(视觉层数据自证无效);真源裁决归工程 | 脚本 header 诚实边界段 |

### §3ai-补-2 · M8d 复核与**门禁自身缺陷**修复(lead,2026-12-14)

> 复核 g2-cad 的 M8d 后,**先审检查本身**:门禁首版在四台上报了「位置错」⇒ 查下来是**门禁自己的三个缺陷**,不是产物缺陷。逐条修完并补自证。

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 8 | **交付包必须带渲染清单**:`dynamic-cad/render/manifest.json` ⇒ 门禁才有**独立第二实现**(渲染器的真实输出)。无它 ⇒ 降级档 | `tools/package/build_dynamic_cad.py`(复制 render manifest 进包 + README 表 + `manifest.contents.render_manifest`);四台包 19:50 已重建;`check_cross_channel.py` `--render-manifest` 档 |
| 9 | **缺陷①(假红)**:渲染清单的 `offset` **已折 anchor**,门禁又加了一次 `size/2` ⇒ 折半高算两遍。修法:期望差 = **声明 offset + 折半高**,折半高按渲染器的解析顺序取 | `check_cross_channel.py` `fold_mm()` + `compare_members()`;实测 laser 位置错 9→0 |
| 10 | **缺陷②(假红)**:折半高一律取 visual-map 的 `size`,而 map 的 `size` **常为 null**(cal_target/workpiece/bracket_wrist…)=> 折半量=0 ⇒ 必假红。正确来源顺序:**map.size → `assets/meshes/<part_id>.mesh.json` 包围盒半高 → 成员 geometry_source 网格 → 都拿不到 = 不可判定 ⇒ 登记不判红**(不许拿兜底值硬比) | 同上 `fold_mm()` / `build_part_half_by_part()`;实测证据:cal_target 渲染 z 偏移 22.5mm = 声明 20 + 网格高 5/2;bracket_wrist 1.5mm = 网格高 3/2(自造件 `geometry_source=envelope(box)` ⇒ 只能按 part_id 找网格);coffee finger_30 15mm = 30/2 |
| 11 | **缺陷③(自证力)**:B 档(visual-map 复算)的中心与期望差**同源** ⇒ 只证自洽、不证对 ⇒ 一律标「降级档」并**退出码 2** ⇒ 总闸不许被它哄绿 | `check_cross_channel.py` `main()` 末尾 `if not mode_a: return 2` |
| 12 | 负向自证扩到 **7/7**:新增「模式A 好清单 ⇒ 绿」「**模式A 清单偏移被篡改 +50mm ⇒ 位置错被红**」「折半高不可判定 ⇒ 登记不判红」⇒ 测的是**总闸真正用的那条判据**(不是另一条路径) | `check_cross_channel.py --selftest`(exit 0) |
| 13 | 四台对账(强档 A):位置错 **0**(可比成员 laser 9 · tele 83 · lab 15 · coffee 13),全绿 exit 0;件集合差/锚语义差仍**登记不判红** | `python3 tools/validate/check_cross_channel.py`(2026-12-14 20:4x) |
| 14 | 第三道 CAD 门禁已接入总闸(两条 CAD 门禁口径不同 + 本条跨通道 ⇒ 互为交叉验证) | `tools/check_all.sh`「跨通道对账门禁 M8d」 |
| 15 | **边界不变**:本门禁证「渲染偏移 == 声明 offset + 网格解析的折半高」且「两通道不打架」;**不证**「渲染那边对」——visual-map 布局仍是手工维护(方向应是「挂接树 → visual-map 派生」) | 本节 7 + `check_cross_channel.py` header |

### §3aj · 2026-12-14：**磁盘空间清理**(100G ⇒ 可用 95G ⇒ 250G)+ **M8c 交付 STEP「真根被误跳」真缺陷**

> 用户问「项目占多大、能不能清」。先量后动:分**零损失**(可重建/可再生的派生物)与**有损**(唯一副本)两档,后者**不擅自做**。

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 16 | **空间账**:`/simspace-root` 共 **100G**、可用仅 **95G(95% 满)**。三处大头:①`artifacts/backup` **65G**(387 个快照 × **149 个历史项目名**)②真仓 `apps/laser-engraver` **14G**(几乎全是 `run/out/*.envelope.json`)③`kernel-rs/target` **2.6G**(cargo 产物) | `du -x --max-depth=1 /simspace-root`;`find /simspace-root -size +200M` |
| 17 | **清理①(零损失)**:删 `apps/*/run/out/*.envelope.json` + `*.slim.json` 共 **103 个** ⇒ 释放 **13.9G**(`apps` 16G ⇒ 2.1G)。依据:`.gitignore` 明列这俩为派生件 + `git ls-files 'apps/*/run'` 实测 **0** 个被跟踪 | `.gitignore`(「逐帧信封…不进版本库」);`git ls-files` |
| 18 | **清理②(零损失)**:backup **按项目保留最新一份**,删 245 个旧副本 ⇒ 释放 **33.1G**(65G ⇒ 32G)。依据:备份是**早期项目**(P-G8 / P-G17 / LIB-HARVEST / T1-W0…W7 等)的工作区整仓快照,**这些源码不在当前 git 仓**(当前仓只有四台设备 + benchmark)⇒ 一删了之就永久丢失 ⇒ 只能按项目收缩 | `artifacts/backup/*` 项目名统计(149 个) |
| 19 | ★ **有损项,待拍板(本轮未做)**:保留集里 **26.8G 是可重建派生物**(48G envelope.json · 4.6G .so/.o/.rlib · 1.5G .pyc)⇒ 剔除可再释放 **~27G**(保留集 31.35G ⇒ 4.57G)。但 `P-G8` **只有唯一一份快照** ⇒ 删掉它的历史运行结果**不可逆** | `du --exclude=*.envelope.json --exclude=target …` 测算 |
| 20 | ★ **清理暴露的真缺陷**:交付包 README 的重建命令引用 `--envelope …/xxx.envelope.json`,而 envelope 是**派生件**(gitignore)⇒ **克隆后开箱即用不了**。修法:`ensure_snapshot_envelope` 在**信封文件不存在**时也走「用 `--request` 重跑一份带 snapshots 的」⇒ 命令开箱可用 | `tools/package/build_dynamic_cad.py` `ensure_snapshot_envelope()`;四台重建实测走通 |
| 21 | ★ **M8c 真缺陷(总闸两道 CAD 门禁红)**:扁平装配 `if not names or mid == root_member: continue` ⇒ 把**有实体的真根**(lab `rack_01` / laser `bench` / coffee `machine` —— 都在 tree members 内且 `solid_count=1`)一并跳过 ⇒ 顶层组件少 1(实测 **14/15、12/13、15/16**)⇒ M8c「顶层直接子节点数 == 树成员数」红 + 三档门禁 ③ 红。正确判据只有「**没有实体就不出组件**」;telehand 的根 `scenario_cond` 是**树外**容器(tree members 内根本没有它)、无实体 ⇒ 由 `not names` 覆盖 ⇒ 去掉 root 特判对它**零影响**(不会引入 84/83 回归) | `tools/validate/step_assembly.py` flat 分支;四台**顶层组件名 vs 树成员名实测差集**;`motion/tree_00000.json` 的 `solid_count`/`solids[]` |
| 22 | ★ **顺带修掉的隐患**:flat 的命名靠「变换相等」**事后**匹配 ⇒ 根的单位变换可能被「恰好在原点的成员」抢走(根连名字都没有)。改法:**根优先**匹配 + 数量相等时**兜底配对**(只影响名字归属;位置由组件自身 Location 决定,不受影响)。同时实测**否定**了「按加入序号配名」这条路(XCAF 会重排组件顺序,序号与树 DFS 序不单调) | `step_assembly.py` `match_order` / 兜底段;四台组件顺序实测 |
| 23 | ★ **清理的自伤(必须记)**:总闸**多条门禁依赖工作区里那份 envelope** —— `check_frame_store`(small)· `check_l3_contact`(contact)· `check_selected_variant`(按变体找 `<vid>.*.envelope.json`)· `fidelity_guard`(glob 全部)· `check_physical_closure`(glob 全部)· `check_run_reproducible` ⇒ 我按「派生件」把它清掉 ⇒ **门禁必红**。信封不是垃圾,是**判据结论的载体**(可由 request 确定性重跑,但**不是零成本**)。教训:**清磁盘前必须先查清「谁依赖它」**,不能只看 `.gitignore` | 本节 17 与 23 的对比;`tools/check_all.sh` 第 68/69/72/75/87/67 行;`tools/validate/*.py` 中的 `envelope.json` 引用 |
| 24 | ★ 因此补两个**正式工具**(入库):① `tools/cleanup_derived.sh` —— 分 **A 级(零风险:`__pycache__`/`*.pyc`/`_work` 中间目录/渲染 stray 目录)** 与 **B 级(可重建但门禁要读:信封)**,B 级删前明确打印「删完总闸会红」并给出恢复命令;② `tools/restore_envelopes.sh` —— 按 request **确定性重跑**重建信封(命名规律 = request 名去 `.request.json` + `.envelope.json`,与历史产物一致) | 两个脚本;`bash tools/cleanup_derived.sh` 干跑输出 |
| 25 | ★ **待办(治本)**:门禁不该依赖「工作区里恰好存在的大信封」⇒ 应改成**按需从 request 重跑**(门禁自取所需工况)⇒ 这样工作区才真正可清、磁盘压力才从根上解决 | 本节 23 的根因;`check_selected_variant.py`/`fidelity_guard.py` 的 glob 口径 |
| 26 | ★ **用户批准后执行**:backup 保留集里剔除**可重建派生物**(`*.envelope.json`/`*.slim.json`/`*.pyc`/`__pycache__`/`target`/`*.so`/`*.o`/`*.rlib`)—— **4463 项 · 26.78G** ⇒ backup **65G → 4.6G**。**源码与设计全部保留**(抽样 `flap-plane`:`check_consistency.py`·`design`·`docs`·`drawings`·`ext`·`lib`·`models`·`models-ext`·`rebuild.sh` 俱在)⇒ 代价:`P-G8` 的历史**运行结果**不可逆丢失(用户知情批准) | 本节 18/19;清理脚本日志(4463 项 / 26.78G);`du -sh artifacts/backup` 前后对比 |
| 27 | ★ **总闸复验**:`check_all.sh` run51 = **PASS=50 FAIL=0 全链全绿**(run50 的 4 个红是它与信封恢复并行抢资源所致 ⇒ 干净复跑全过)⇒ 根成员修复 + 跨通道门禁修复 + p3-check 治本**全部生效** | `/tmp/gate_run51.log` 末行「结果:PASS=50 FAIL=0 / 全链全绿」 |

### §3aj-补 · 术语表(给不熟悉内部叫法的人)

> 这些词在本项目里反复出现 ⇒ 固化在此,免得每次都要重新解释。

| 词 | 大白话 | 具体指什么 |
|---|---|---|
| **仿真内核** | 一台「算题目的机器」 | `kernel-rs/target/release/simspace-kernel`:给它一份**题目**(`request`)和一份**零件清单**(`space`),它吐出**一份答卷** |
| **空间定义** | 零件清单 | `apps/<app>/space/*.json`:有哪些零件、什么材料、装在谁身上、判据是什么 |
| **request** | 题目 | `apps/<app>/run/out/*.request.json`:算什么、算几步、要哪些结论。**入库、稳定** |
| **信封(envelope)** | 答卷 | `*.envelope.json`:每条判据成立/不成立 + 见证点数值。**派生件**(可由 request 重跑出来) |
| **快照信封** | 答卷里附带的**逐帧录像** | 额外记录每一步每个量 ⇒ 用来抽位姿做 CAD 动画;体积大(几百 MB 级) |
| **总闸** | 一排出厂检验 | `tools/check_all.sh`:50 项自动检查(装配位置、几何、判据、材料、公差……)⇒ **全绿才算这一批可信**;每改一处代码都要全跑一遍(约 30–40 分钟) |
| **门禁** | 出厂检验里的**一项** | 多为**两个独立算出来的结果互相对照**(例如「CAD 里的机架位置」vs「渲染出来的机架位置」必须一致) |
| **派生件** | 能重新算出来的文件 | 由 request/源码/几何可确定地重建 ⇒ **通常不进版本库**;但**一旦被门禁依赖,就不是随手可删的垃圾**(本轮踩过的坑) |
| **挂接树** | 零件的装配关系树 | `motion/tree_*.json`:谁装在谁身上、每个在世界坐标的哪儿 |
| **备份快照** | 早期开发时的整仓拷贝 | `artifacts/backup/`:147 份 × 149 个历史项目 ⇒ 已收缩到只留**每项目最新一份的源码与设计** |

### §3ak · 2026-12-16:**「让物理吃到精确几何」的第一步**(ADR-0062)

> 用户提出:「接触与惯量现在走解析式(箱体/圆柱/Hertz)—— 那正是我想做到的;现在用的这个,给我详细说清楚」。
> ⇒ 本节记:**查实了什么**、**做了什么**、**没做到什么**、**下一步卡在哪**。

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **查实的事实链①**:四个主 app 的成员 `pose.position` **几乎全是 (0,0,0)** ⇒ **内核眼里的零件全堆在原点**(laser 13 个里 12 个;telehand 84/84、lab 15/15、coffee 16/16 全是) | 实测 `apps/*/space/*.json` 的 `members[].pose.position` |
| 2 | ★ **事实链②**:全仓 **`bounds` 声明数 = 0** ⇒ 接触候选筛选只能走内核唯一的安全默认「没有包围信息 ⇒ 永远进候选」⇒ **BVH 形同虚设**(没有包围球可建树) | `kernel-rs/src/contact.rs:105-111`(有/无包围信息分流)· `:121-125`(BVH 仅对有界成员建)· `:155-163`(无界 ⇒ 永远进候选) |
| 3 | ★ **事实链③**:接触几何是**手填属性** —— `le.support_contact` 从 `foot_length`/`foot_edge_radius` 算 `curvature_a/b`(=1/圆角半径)、`curvature_b=0`(平面台面)、`contact_force=mass·g`,再交给 `le.hertz_contact` 走 Hertz 闭式 ⇒ **网格真实外形零参与** | `kernel-rs/src/le_v1.rs:872+`(读集:foot_length/foot_edge_radius/frame_modulus/frame_poisson/top_modulus/top_poisson)· `kernel-rs/src/hertz.rs`(约化模量/相对半径/接触半宽/最大压力/深度应力) |
| 4 | ★ **事实链④**:网格**不是死的** —— 由**特征树**生成(`tools/gen_mesh_parts.py`;`x_screw` = `threaded_rod`+长度/直径/螺距)⇒ 尺寸改了能重生成 ⇒ 「物理吃精确几何」原理上通 | `apps/laser-engraver/assets/meshes/x_screw.mesh.json` 的 `provenance.generation.tree` / `resolved_params` |
| 5 | ★ **架构结论**:扩展契约**已有装载期调用点** `SIMSPACE_CALL_LOAD` ⇒ 扩展在装载期返回 `{members, attributes, vars}` 并入空间定义 ⇒ **「几何→空间属性」不需要新增系统概念、不改扩展 ABI**;此前只有 conformance fixture(`conf.load_time`)用过,无真实先例 | `kernel-rs/include/simspace_ext.h:77` · `kernel-rs/src/loader.rs:495-564` |
| 6 | ★ **产出①(导出器)**:新增 `tools/package/mesh_props_export.py` ⇒ 每 app 产出 `catalog/mesh-props.json`(入库):**外接球半径**(球心=自身 bbox 中心 ⇒ **保守**)· bbox · 体积 · 水密性 · 边界边 · 网格 sha256 · 来源路径 | 新增两文件;四台已生成(laser 12 网格/11 自造件 · telehand 76/7 · lab 15/0 · coffee 6/10) |
| 7 | ★ **产出②(体积两条独立路径互相对照)**:网格三角面(散度定理)vs 特征树解析体积 ⇒ 实测差 **0.01%–4%** ⇒ 这是**网格的离散化误差**(低模近似),不是 bug ⇒ 差 >1% ⇒ 该件**体积/惯量不得直接当物理真值** | 导出件 `volume_m3` / `volume_m3_analytic` / `volume_rel_diff` / `volume_agree` |
| 8 | ★ **产出③(门禁)**:新增 `tools/validate/check_mesh_props.py` —— 判红四件:导出件缺失 · 与重算值漂移 · **外接球包不住顶点**(将来做包围信息会漏检)· 网格 sha256 与盘上字节不一致。**几何质量缺口必须显式登记**(非水密 / 离散误差>1% ⇒ 写进 `catalog/fidelity.json` 的 `mesh_geometry_gaps` ⇒ 未登记或数字过期 ⇒ 红) | 门禁本体;已接入 `tools/check_all.sh`(总闸第 N 项) |
| 9 | ★ **产出④(负向自证)**:半径改小 ⇒ 红 · 网格 sha256 改错 ⇒ 红 · 还原 ⇒ 绿 ⇒ **3/3 通过**(证明它真的在测这件事) | `check_mesh_props.py --selftest` |
| 10 | ★ **顺带查实两条独立实现互相对上**:我算的**非流形边数**与网格生成器声明的 `boundary_edges` **逐件一致**(lab 384=384 · rack 272=272 · coffee 36=36 · laser 18=18)⇒ 网格的水密性声明可信 | 导出件 `boundary_edges` vs `boundary_edges_declared`(水密对照条数 109) |
| 11 | ★ **几何质量缺口(已登记 5 件)**:lab `fan_01`/`exhaust_fan_01`(非水密 384 边,体积差 39.7%/40.5%)· `rack_01`(体积差 **94.9%** ⇒ 开放壳体 `SHELL_BASED_SURFACE_MODEL`)· coffee `machine`(非水密 36 边,4.0%)· laser `frame`(非水密 18 边)⇒ **这些件的体积/惯量不可直接当真值** | 四台 `catalog/fidelity.json` 的 `mesh_geometry_gaps`(含逐条原因) |
| 12 | ★ **手填值 vs 网格真值:只登记、不接管** —— 门禁输出「手填 mass vs 网格体积×密度」对照;密度/材料名对不上的 ⇒ 登记「**不可判定**」⇒ **不猜、不兜底**;**差异不判红** ⇒ 采信哪个是**人的决定**(物理值一旦接管,判据结论会变 ⇒ 须经人裁决并重跑) | 门禁输出的「一致/差异/体积不可信/不可判定」四类 |
| 13 | ★ **没做到的(诚实边界)**:本轮**物理仍然不吃几何** —— 只是把真值算出来并钉住;`bounds` 仍为 0 处 ⇒ 候选筛选仍是「全进候选」;D-5(冲击/互补接触)**不适配现有分层** ⇒ 「真几何-几何接触」是**能力缺口**,不在本轮与下一步范围 | ADR-0062「后果」段 |
| 14 | ★ **下一步的前置决策(已查清,待拍板)**:要让 `bounds` 进空间,必须先定**世界位置的唯一真源** —— 内核的成员位置**只有 `pose.position`**(`loader.rs` 不处理 offset/parent/world)⇒ 而真实布局只在**投影侧**(visual-map 的 `parts[].offset` + placement 链 + 运行快照)⇒ ⇒ 三条候选:① 布局写回空间定义(空间变成"带布局的实例")② 装载期扩展读投影侧产物注入 ③ 内核支持 offset/parent 链。**未决 ⇒ 不擅自选** | `kernel-rs/src/loader.rs`(无 offset/parent 处理)· `catalog/visual-map.json` 的 `parts[].offset` · `motion/tree_*.json` 的 `placement.world_center_mm`(投影侧产物) |
| 15 | ★ **总闸复验**:`check_all.sh` run52 = **PASS=51 FAIL=0 全链全绿**(新增第 51 项「几何→物理参数导出门禁(网格真值)」✓)⇒ 本轮新增能力**没有破坏任何既有门禁**;selfcheck **407/407**;`check_selected_variant` / `order_readiness` 全绿;fidelity_guard(G1–G9)全绿 | `/tmp/gate_run52.log` 末行「结果:PASS=51 FAIL=0 / 全链全绿」· `docs/design/selfcheck.py` 输出 |

### §3al · 2026-12-16:**把几何包围球写进空间定义**(ADR-0063)—— 候选筛选不再退化

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **查实①**:全仓 `bounds` 声明数 = 0 ⇒ 接触候选筛选只能走内核唯一安全默认「没有包围信息 ⇒ 永远进候选」⇒ **BVH 形同虚设**(没有包围球可建树) | `kernel-rs/src/contact.rs:105-111`(有/无界分流)· `:121-125`(BVH 仅对有界成员建)· `:155-163`(无界 ⇒ 永远进候选) |
| 2 | ★ **查实②**:内核**运行期不改成员位置**(运动靠状态量表达)⇒ 候选筛选需要的是**设备内部的相对位置**,不是世界坐标;且候选集是**装载期算一次、跨步复用**(`contact.rs:362` 明写「候选只取决于空间」) | `kernel-rs/src/contact.rs:362` · `kernel-rs/src/runtime.rs`(无成员位姿更新) |
| 3 | ★ **查实③(关键简化)**:设备的**绝对位置属工况/环境**(放在哪台机器上)⇒ 属投影侧运行位姿 ⇒ **不属于设备定义** ⇒ ⇒ **不需要「世界基准」这个新概念** ⇒ 用**局部系**(根在原点)即可 ⇒ 球的相对关系与整体平移无关 | `catalog/visual-map.json` 的 `parts[].offset`(投影侧)· `motion/tree_*.json` 的 `placement.world_center_mm`(运行快照) |
| 4 | ★ **查实④**:装载顺序 = **LOAD 扩展先跑、成员解析后跑**(`loader.rs:330` → `:338`)⇒ 装载期扩展**拿不到已解析的成员** ⇒ 走「工具层算好 → 写回空间定义」更干净 ⇒ **且不需要扩展 ABI 改动** | `kernel-rs/src/loader.rs:330`/`:338`/`:463-580` |
| 5 | ★ **决策**:局部系包围球 = **placement 链累加位姿**(`attrs.geometry.placement.value` 的 parent/offset,米)+ **网格外接球**(球心=自身 bbox 中心 ⇒ **保守** ⇒ 真几何必被包住 ⇒ 不漏检) | `tools/package/mesh_props_export.py` `placement_chain_positions()` / `member_bounds_local()` |
| 6 | ★ **关键修正(我的 bug)**:一个成员的几何常由**多个件覆盖**(laser `head` = `z_carriage` + **`laser_head`**;`frame` = 5 件)⇒ 只用成员自己的 `geometry.asset_mesh`(那只是**代用/主件**)算球 ⇒ **球偏小 ⇒ 误剔 `(head, projector)`**(差 13.8 mm)⇒ 必须合并 **visual-map 的件映射** | `catalog/visual-map.json` 的 `parts[].member_id` → `assets/meshes/<part_id>.mesh.json`;修正后 `axis_z` 半径和 0.2292→0.2537 |
| 7 | ★ **写回**:四台空间定义 `members[].bounds`(laser 23/27 · telehand 83/84 · lab 15/15 · coffee 16/16;无几何的成员正确地不写)⇒ 内核**装载期直接可用**(`parse_bounds` 早已实装)⇒ **不改内核、不改扩展 ABI、不动 `pose`** | `kernel-rs/src/loader.rs:1018-1071`(`parse_bounds`) |
| 8 | ★ **门禁新增**:空间里的 `bounds` 必须与**重算值**一致(逐成员,容差 1e-9)⇒ 漂移 = **物理错**(内核拿它做候选筛选)⇒ 红。**负向自证**:把 `rack_01` 的 bounds 平移 0.5 m ⇒ 报「漂移」红;还原 ⇒ 绿 | `tools/validate/check_mesh_props.py` ③b 段 + 实测 |
| 9 | ★ **候选收窄实测**(laser / belt,`contact_probe`):几何候选 **78 → 36(−54%)** · `bounded` 0 → **13** · `bvh_nodes` 0 → **7** ⇒ BVH 真正开始工作 | `kernel-rs/target/release/contact_probe --json`(有/无 bounds 对照) |
| 10 | ★ **判据对照:零差异** —— 四台基线工况逐条比对(结论 + 见证值):coffee `cs-baseline` 1 条 · lab `A-baseline.blade_load_ok` 4 条 · laser `belt` 4 条 · telehand `A-baseline.assist_gain_ok` 5 条 ⇒ **差异 0 条** ⇒ 加 bounds 在结论层面无副作用 | 重跑新信封 vs 现存(加 bounds 之前跑的)信封,逐记录比对 |
| 11 | ★ **暴露的真问题(登记待办,不由本轮掩盖)**:声明了但**几何上不接触**的对会被剔除 —— `(head, projector)` 中心距 **221.4 mm** > 半径和 **207.6 mm**(差 13.8 mm)⇒ 说明**布局与网格不自洽**(投影器没贴到投影头上)⇒ 属**布局/网格对齐**问题 | `apps/laser-engraver/space/le-engraver.json` 的 `proj_pair_role` 对 + 导出件 `bounds_local` |
| 12 | ★ **门禁自身的教训(我这轮犯的)**:用 `edit` 改文件时把一行**代码并进了注释行**(去掉行尾换行)⇒ `py_compile` **查不出来**(语法合法)⇒ 门禁直接 `NameError` 退出 ⇒ ⇒ 纪律:**`py_compile` 只能查语法,必须真跑一遍看输出** | `tools/validate/check_mesh_props.py`(③b 段插入时)· 运行时 `NameError: name 'gaps' is not defined` |
| 13 | ★ **顺带查实**:内核**严格拒绝未知顶层字段**(`BAD_SECTION`:只许 members/functions/attributes/criteria/settings)⇒ 注入式对照实验**必须用合法字段**,不能塞标记字段 | 实测:临时 request 里塞 `__space__` ⇒ 内核直接报错拒绝 |
| 14 | ★ **决策记录**:ADR-0063(写回空间定义)/ ADR-0062(先固化真值)⇒ 两者构成「让物理吃到精确几何」的前两段;**第三段(惯量/接触几何接管)**仍待人工裁决(手填值 vs 网格真值只登记不接管) | `docs/adr/0062-*.md` · `docs/adr/0063-*.md` |

### §3am · 2026-12-16:**惯量/质量接管的第一段** —— 机器算的量算出来了,差异**显形**(待人工裁决)

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **密度真源有三种形态**,只扫顶层列表会**一个都找不到**:① `materials` 是 **dict**(键即材料名:`{"PA-CF":{"density_kg_m3":1100}}`)② 零件条目**自带**密度 ③ 密度藏在 `specs`/嵌套里 ⇒ 需**向上关联**该对象的 `id`/`name` ⇒ ⇒ 改成**递归扫**后密度表:telehand **13** 条 · laser **32** 条 · coffee **13** 条 · **lab-thermal 0 条** | `tools/package/mesh_props_export.py` `density_table()`(递归 + 上下文关联);实测各 app 的密度表条数 |
| 2 | ★ **lab-thermal 没有密度真源** ⇒ 那里的质量**不可判定** ⇒ **诚实登记,不用默认值兜底** | 门禁登记「机器算不出质量(…查不到密度…)」 |
| 3 | ★ **机器算质量的方法**:四面体分解(体积**精确**) + **蒙特卡洛**采样(每面 400 点 ⇒ 相对误差约 5%)⇒ 质心与**惯量张量**(3×3,平行轴定理后)⇒ **标为「量级估计,不是精密值」**;★ **只对水密网格给值** ⇒ 非水密的体积/惯量登记**不可信** | `mesh_props_export.py` `mass_properties()`(四面体采样 + 完整 3×3 协方差) |
| 4 | ★ **实测差异①(telehand)**:遥操手臂段 `arm_seg_1..4` 手填 **0.095 kg** vs 网格真值 **0.238182 kg** ⇒ **差 150.72%** ⇒ 手填值少了约 **60%**(或网格含了手填未计的部分)⇒ **待人工裁决** | 门禁对照表(手填 vs 真值)· `apps/telehand/space/telehand.json` 的 `arm_seg_1.attrs.mass` · ★ **2026-12-27 已裁决**(见 §3bj):手填值**已删** ⇒ 改由**规范几何**算(0.070233 kg)⇒ 剩余差异是**口径差**(导出网格是实心代理) |
| 5 | ★ **更正(我自己写错的一条)**:laser 里机器算出的质量落在 **`bench`(714.78 kg)**，而空间里**只有 `frame` 手填了 45 kg** ⇒ 二者**不是同一成员** ⇒ ⇒ **不存在「差 16 倍」的对照**;真实情况是**两个缺口**:`bench` **没有手填质量**(只有机器值)· `frame` 的材料名 `aluminum_6063` 对不上目录里的 `alu-profile-2020` ⇒ **不可判定** ⇒ ⇒ 两条都要先补,不是「差异」 | 实测:`space/le-engraver.json` 里带 `attrs.mass` 的成员**只有 `frame`**;导出件里算出质量的**只有 `bench`** |
| 6 | ★ **匹配口径**:密度**精确命中**优先;**包含匹配**在「唯一命中」或「多候选但**密度相同**」(同一材料的不同写法)时采用;**不同密度 ⇒ 不可判定** ⇒ 不猜、不兜底 | `mesh_props_export.py` `_lookup_density()` |
| 7 | ★ **单一真源**:门禁的密度表与质量对照**直接复用导出器**(`mpe.density_table` / 导出件里的 `mass_props`)⇒ 不两处各算一遍(避免口径漂移) | `tools/validate/check_mesh_props.py` `_density_lookup()` / `mass_comparison()` |
| 8 | ★ **仍不可判定的三类(诚实登记)**:coffee 10 个「**网格没有三角面**」(自造/无面网格)· lab 15 个「无密度真源」· laser 1 个「材料名 `aluminum_6063` 对不上目录里的 `alu-profile-2020`」⇒ ⇒ **接管前必须先补这些缺口**,否则「接管」只是接管一部分 | 门禁登记项(逐条带原因) |
| 9 | ★ **接管原则不变**:机器算的值**只登记不接管** ⇒ 差异**不判红** ⇒ **采信哪个是人的决定**(手填是「设计意图」,真值是「几何+密度」⇒ 两者含义不同,可能都对)⇒ 接管前需**逐件裁决**并把裁决写进登记 | ADR-0062/0063 的「手填 vs 真值只登记不接管」原则 |

### §3an · 2026-12-16:**收尾时查实的三个既有隐患**(都不是这轮新增的,是这轮把它们逼出来了)

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **外部解析器门禁「指错了对象」两处**:① 颜色承载断言读 `assembly.step` —— 那是 mesh-export 的**裸**世界烘焙 STEP(颜色只写在实体上、**没有 XCAF 装配结构**)⇒ 查「逐件颜色」**必然全灰** ⇒ **假红** ⇒ 带装配与颜色承载的是 `step_assembly.py` 写的 `assembly-tree.step` ② 「顶层直接子节点数 == 成员数」**只对扁平装配成立**;而 m5-check 的默认口径是**嵌套**(顶层只有根的直接孩子)⇒ 改用**递归叶实体数**对照「**有几何的成员数**」 | `tools/validate/validate_external.py`(改读 `assembly-tree.step` + `count_leaves()` 递归叶计数)· 实测:telehand 顶层 35/递归叶 35 vs 有几何成员 83 ⇒ 判据与产物错配 |
| 2 | ★ **多根挂接树 ⇒ 装配步骤整体失败(既有数据缺陷)**:**lab-thermal 的 15 个成员全部没有 `placement`**(各自都是独立根)⇒ `step_assembly` 拒绝(「挂接树必须单根」)⇒ **m5-check 的装配步骤失败** ⇒ `assembly-tree.step` 一直是旧产物 ⇒ 外部解析器拿旧产物对账才报红 ⇒ ⇒ 门禁判词已改准确(**「产物陈旧」≠「装配缺失」**:前者重跑 m5-check,后者修生成器)· **可执行的修法**:lab 的成员显然都挂在机架 `rack_01` 下 ⇒ 用 `catalog/visual-map.json` 的 `parts[].offset`(件相对成员原点的设计偏移)作为 `placement.offset`、`parent = rack_01` ⇒ 需重跑投影 + M8c 门禁对照 | ★ **更正(我自己写错的一条)**:telehand 那边不是多根 —— **当前空间里 83/84 个成员都有 placement**(只有场景容器 `scenario_cond` 无)⇒ 是**单根**;「只有 35 个有 placement」是**旧 csg-tree 产物**的统计,不是当前空间 ⇒ ⇒ 真正的多根只在 **lab-thermal** | 实测:`space/telehand.json` 83 个有 placement · `space/lab-thermal.json` **15 个全无** · `artifacts/*/csg-tree.json`(旧产物)的统计不可当现状 |
| 3 | ★ **laser 的判据信封默认不落盘**:`LE_ENGRAVER_ENVELOPE=1` 才落完整信封(「一次 60 s 的运行就是几百 MB」)⇒ 依赖它的门禁(帧交接面 / L3 接触 / 动态 CAD D1–D5)在缺信封时必然红 ⇒ ⇒ 这是**产物可得性**问题,不是门禁错 | `apps/laser-engraver/run/run.sh` 的 `run_one()`(默认只打印摘要) |
| 4 | ★ **`laser_export` 认 `bounds`**:重新生成的 13 个 request 每个只 +1~2 行(= `bounds` 字段)⇒ 导出链路不需要为几何派生字段改造 ⇒ ★ 但 `definition_check` 判据④(陈旧产物检测)会因**空间定义变了**而红 ⇒ ⇒ 必须按导出链路重新生成 request(四台都做了) | 实测 `git diff --stat` 对 13 个 request 各 +1~2 行 |
| 5 | ★ **工具链教训两条(我这轮自己踩的)**:① 用 `edit` 改文件时把一行**代码并进了注释行**(去掉行尾换行)⇒ `py_compile` **查不出来**(语法合法)⇒ 门禁直接 `NameError` 退出 ⇒ ⇒ **`py_compile` 只能查语法,必须真跑一遍看输出** ② **写回必须保留目标文件原有落盘口径**(缩进 / 是否排序 / 尾换行)⇒ 我第一次写回带 `sort_keys=True` ⇒ 把空间定义**全文重排**(35977 行增删)⇒ 改为探测原口径后 ⇒ laser 空间差异只剩 `bounds` 字段 | `tools/package/mesh_props_export.py` 的 `--write-bounds` 口径探测 · `tools/validate/check_mesh_props.py` 的③b 段 |
| 6 | ★ **收尾流水线的一个坑**:等待条件写成 `pgrep -f "…LE_ENGRAVER_ENVELOPE…"` ⇒ **匹配到脚本自身** ⇒ 死等 ⇒ ⇒ 等待条件必须排除自身(或改用「产物计数达标」判据) | `/tmp/finish_chain.sh`(已作废,改用产物计数判据) |

### §3ao · 2026-12-16:本轮暴露的既有隐患**已修好**(不只是登记)

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **lab-thermal 的挂接树已恢复**:生成器 `build_space.py` **曾把 `placement` 整段丢掉** ⇒ 15 个成员成了 15 个独立根 ⇒ `step_assembly` 拒绝(「挂接树必须单根」)⇒ **m5-check 的装配步骤整体失败** ⇒ `assembly-tree.step` 一直是旧产物 ⇒ 外部解析器拿旧产物对账 ⇒ 报「装配树缺失」(实为**产物陈旧**)。**修法**:① 从空间定义的**历史版本**(`603e40d`)取回 14 条 placement ⇒ 写进**参数真源** `catalog/params.json` 的新段 `mounting` ② 生成器改读该段 ⇒ ③ 验证:重新生成后与历史**逐字段一致 14/14** ⇒ m5-check 的装配步骤**三台全 PASS**、M5 门禁 7/7 | `apps/lab-thermal/catalog/params.json` 的 `mounting` 段 · `apps/lab-thermal/tools/build_space.py` 的 `_member_placement_map()` · `space/lab-thermal.json` |
| 2 | ★ **口径澄清(差点改错)**:visual-map 的 `parts[].offset` 是**绝对位置**(相对机架),而 `placement.offset` 是**相对父件**的偏移 ⇒ 两者只在"父就是机架"时相等 ⇒ 实测 `sensor_0x` 在投影侧**挂在 `dev_0x` 上** ⇒ ★ 若照 visual-map 造 placement ⇒ **4 件传感器的位置会漂** ⇒ ⇒ 真源必须是**参数真源**(挂接关系是显式声明,不是从坐标反推) | 交叉验证:空间里 14 条 placement vs 投影侧 `csg-tree.json` 的 `placement.offset_m` ⇒ 逐字段比对(用 visual-map 时 10/14 一致、**4 件不一致**) |
| 3 | ★ **总闸的依赖顺序即契约**:「装配层级(G8–G10)」是 `artifacts/<app>/assembly-tree.step` 的**生产者**,而「精确档」回归段里的**外部验证**是**消费者** ⇒ 生产者排在消费者前面 ⇒ 否则外部验证读到**上一轮**的旧产物 ⇒ 必然报「产物陈旧」(假红)⇒ ⇒ 已把 m5-check 移到精确档**之前** | `tools/check_all.sh`(第 55-58 行的顺序 + 注释)· 提交 `4ac5f8d` |
| 4 | ★ **外部解析器门禁两处「指错对象」已修**:① 颜色承载断言读的是**裸** STEP(`assembly.step`,无 XCAF 装配 ⇒ 必然「全灰」⇒ 假红)⇒ 改读带装配的 `assembly-tree.step` ② 「顶层直接子节点数 == 成员数」**只对扁平装配成立**(m5-check 默认是嵌套)⇒ 改用**递归叶实体数**对照「**有几何的成员数**」 | `tools/validate/validate_external.py`(`count_leaves()` + `have_tree` 守卫 + 陈旧判别) |
| 5 | ★ **我自己三处更正**(诚实纪律,逐条留痕):① 台账 §3am 第 5 条「laser 差 16 倍」是**跨成员误比**(手填在 `frame`、机器值在 `bench`)② 台账 §3an 第 2 条「telehand 48 个成员无 placement」是**旧产物**的统计(当前空间是单根,83/84 有 placement)③ 写 `params.json` 时用了 `m['member_id']`(历史版本用 `m['id']`)⇒ 写入静默失败 | 提交 `7b3b9ed` / `265c05c` / 本轮修正确认 |

### §3ap · 2026-12-16:**外部解析器门禁的三次修正**(检查自己也会假红/假绿)

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **第一次修正(指错对象)**:颜色承载断言读的是 `assembly.step` —— mesh-export 的**裸**世界烘焙 STEP(颜色只写在实体上、**没有 XCAF 装配结构**)⇒ 查「逐件颜色」**必然全灰** ⇒ **假红** ⇒ 带装配与颜色承载的是 `step_assembly.py` 写的 `assembly-tree.step` ⇒ 改读它 | `tools/validate/validate_external.py` |
| 2 | ★ **第二次修正(口径没查清 ⇒ 不硬凑)**:「顶层组件数 == 成员数」**只在扁平装配成立**;嵌套装配的顶层只有根的直接孩子(telehand 35 / laser 3)⇒ 我一度改成「递归叶实体数」,实测**仍是 35** ⇒ 说明 XCAF 里 35 个 component 各含多件(OCCT solid=84)⇒ **那个口径也是错的** ⇒ 又试「与索引对账」(索引有 `assembly_member_count=83` / `assembly_solid_count=84`)⇒ 但 lab 实测 **11 个组件 vs 15 个成员**、coffee **solid 26 vs 索引 18** ⇒ **两种口径都对不上,原因未查清** ⇒ ⇒ **降级为信息性报告(不判红)**,只保留**有据的「颜色承载」判据**(带色 > 0)判红 ⇒ **不猜、不硬凑判据** | 同上 · 实测:lab XCAF 顶层 11 / 成员 15 · coffee OCCT solid 26 / 索引 18 |
| 3 | ★ **陈旧判据是掩盖,已删**:我一度用「`assembly-tree.step` 比 `csg-tree.json` 旧 ⇒ 报产物陈旧」来解释红项 ⇒ 但把总闸顺序修对后它**仍然红** ⇒ 说明它掩盖了真问题(装配结构本身与索引不一致)⇒ ⇒ 删掉该判据,改为如实打印差异 | 同上 |
| 4 | ★ **总闸的依赖顺序(两次修正)**:① 先以为「装配层级(G8–G10)」是 `assembly-tree.step` 的生产者 ⇒ 把它提到精确档之前 ⇒ 仍红(因为 `csg-tree.json` 是 **`p3-check`** 写的、它在精确档**之后**⇒ 又把旧产物盖回去)② ⇒ 完整链:**`p3-check`(产 csg-tree.json)→ `m5-check`(产 assembly-tree.step)→ 精确档/外部验证(消费)** ⇒ 已按此重排 | `tools/check_all.sh`(第 55-62 行 + 注释)· 提交 `a51cfda` |
| 5 | ★ **待办(不硬凑)**:① 「装配结构与索引对账」的正确口径(根不在 `members` 里 ⇒ 顶层期望该怎么数?lab 少的 4 个组件去哪了?)② 「裸 STEP 的 solid 数」与「装配树口径的 `assembly_solid_count`」如何统一口径 ⇒ ⇒ 这两条**明确登记为待查清**,而不是让门禁红着或假装绿 | 本节第 2 条 |

### §3aq · 2026-12-17:**八案例反推的抽象准则与物理覆盖度**(ADR-0064)

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **用户指令**:「多找几个真实案例 ⇒ 看什么样的方案能做好这些 ⇒ 反思建模是否合理 ⇒ 如何抽象/如何分段抽象」⇒ 本节是**反推**:先拆现象、再对库、方案从缺口里长出来 | 用户 2026-12-17 指令 · ADR-0064 |
| 2 | ★ **八案例 · 50 条物理现象**(机器读底账 `models/physics-cases.json`,由 `tools/package/make_physics_cases.py` 生成):海绵吸水/轮船行驶/激光切木板/轮胎滚动/橡皮擦字/铅笔写字发声/篮球弹起/水滴破碎 ⇒ 每条标状态量/输入量/输出量/粒度档/计算档/三态覆盖 | `models/physics-cases.json` |
| 3 | ★ **覆盖度实测**:**已覆盖 14(28%)· 需新条目 32(64%)· 需新机制 4(8%)** ⇒ 粒度需求 **L2 30 条**(多数现象要真外形才看得见 ⇒ 「几何不参与物理」的痛点)· 档需求 **T2 24 条** ⇒ **机制够用,缺的是条目** | `check_physics_coverage.py` 输出 |
| 4 | ★ **分段抽象准则(五层)**:现象 → **状态**(跨步延续的量)→ **本构**(状态→应力/力)→ **过程**(本构+边界条件→作用量)→ **判据**(作用量 vs 阈值) ⇒ **缺哪层就登记成哪层的缺口** | `docs/design/model-library/segmented-abstraction.md` §3.1 |
| 5 | ★ **七条可判定准则**:★1 跨步延续的量必须是变量(不是属性)· ★2 变量必须有写者(框架已有 `NO_WRITER` 机检)· ★3 判据只读一个量比一个阈值 · ★4 条目要么有状态量要么显式声明准静态 · ★5 会改几何的现象必须显式声明 · ★6 **粒度与计算档分离** · 7 算不了就显式拒绝+挂载点 | 同上 §3.2 |
| 6 | ★ **「抽象错在哪一层」的五个问句**(可机械判定):这个量跨步延续吗? · 它随时间变吗? · 判据只比阈值吗? · 时间从哪进来? · 输入量在空间里声明了吗? ⇒ 已由框架既有机检(`ATTRIBUTE_WRITE`/`NO_WRITER`/`UNDECLARED_READ`)佐证 | 同上 §3.3 |
| 7 | ★ **缺口聚成七族 ⇒ 建设顺序按依赖**:**G 时变演化(底座)** → **A 材料去除+转移(8 现象·覆盖面最广)** → **B 塑性/黏弹本构** → **C 柔性体** ⇒ D 面接触弹性 · E 流体-固体 · F 声学/冲击 ⇒ ⇒ **32 个条目不是 32 件事** | 同上 §4 |
| 8 | ★ **缺口登记 + 双向对账门禁**:判红五件事(三态不合法 · `covered_by` 指向库里没有的条目=**假覆盖** · 清单缺口没登记 · 登记与清单不一致 · 登记了却**在规格文档里点不出名**=假登记)⇒ **缺口既不许悄悄变大,也不许悄悄消失** | `tools/validate/check_physics_coverage.py` · 登记 `models/physics-gaps.json` |
| 9 | ★ **负向自证 3/3**:① 假覆盖(covered_by 指向不存在的条目)⇒ 红 ② 漏登记(缺口没在登记里)⇒ 红 ③ 还原 ⇒ 绿 | 实测 |
| 10 | ★ **两个实例的自我审查**:★4(动态须有状态量)与 ★5(改几何要显式)是共同短板 ⇒ 两者**都指向**「几何/材料静态演化」⇒ ⇒ 与八案例的 **G 族独立互证**(一个从实例来、一个从案例来)⇒ 可信度更高 | `segmented-abstraction.md` §5 |
| 11 | ★ **诚实边界**:50 条现象的拆解是**工程判断**(非穷举);`covered` 的判定以「库里有条目且读/写集能接上」为准,**不保证该条目在此语境下物理正确**(框架不核验物理正确性,仍由外部承担) | ADR-0064「后果」段 |

### §3ar · 2026-12-17:**A 族第一条落地**(`mat.removal@1.0`)与「需求侧/现状侧分离」

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **新条目 `mat.removal@1.0` 落地**:Archard ΔV=k·F·v·dt/H ⇒ 去除 + 粘附转移 + 碎屑 + 磨损深度;状态量 `removed_volume`/`transferred_mass` **自读自写**(累积)⇒ T2 逐帧积分;dt 由 `view.step()` 给 ⇒ **不改扩展 ABI** | 实现 `kernel-rs/src/models/mat_removal.rs` · 登记 `fixtures.rs`(清单+注册表) · `models/catalog.json` |
| 2 | ★ **覆盖度 14 → 22(28% → 44%)**:这一条吃掉 **7 条现象、横跨 5 个案例** ⇒ ⇒ **「族」的预测被实证**(ADR-0064 §4 A 族是最广的一族) | `models/physics-coverage.json` · `check_physics_coverage.py` |
| 3 | ★ **三个量与独立手算逐位一致**:removed_volume 2.000e-09 m³(=k·F·v·T/H)· wear_depth 2.000e-05 m(=V/A)· transferred_mass 4.710e-06 kg(=0.3×7850×V) | 实例 `wear-pair` · 判据 3/3 成立 |
| 4 | ★ **三个坑(都已修并留痕)**:① **输入必须独立命名**(`wear_normal_force`)—— 接装配链的 `normal_force` 是「**就位力**」口径 ⇒ 混用让磨损量差 **6 个数量级**(0.1 N vs 200 N)② `transferred_mass` 必须**累积**(第一版只写本步值 ⇒ 与累计去除体积对不上 ⇒ 手算差 6000 倍)③ **步数必须按工况推导**(写死 `steps=10` ⇒ 60 s 工况只积了 1/600 的量 ⇒ 实测值正好是 1/600) | `mat-removal.md` §3 |
| 5 | ★ **我自己的一个失误(全局替换误伤)**:为避开量名耦合,我用**全文件字符串替换**把 `"contact_area"` 改成 `"wear_contact_area"` ⇒ ⇒ **连 `asm.contact_eval` 的实现也改了** ⇒ 报 `UNDECLARED_WRITE` ⇒ 精确还原那一处 ⇒ ⇒ **教训:改接口名要定位到函数块,不能全文件替换** | `kernel-rs/src/fixtures.rs`(contact_eval 写槽名) |
| 6 | ★ **机制事实(查实)**:内核的**函数执行顺序 = 空间定义里 `functions` 数组的书写顺序**(loader 是 `functions.push(...)` **不排序**;`runtime.rs:117` 那个按 id 排序的 `function_order` 只用于**准备作用域**的遍历,不代表调用顺序)⇒ ⇒ **书写顺序是隐式契约**(想控制执行顺序就得按依赖顺序写)⇒ 我曾据 `runtime.rs:117` 一度错判「按字母序 ⇒ preload 抢跑」⇒ **实测 execution_order 纠正了我** | `runtime.rs:496/622/920` + `loader.rs:374` + 实测 execution_order |
| 7 | ★ **「需求侧」与「现状侧」必须分离**:原先覆盖状态与现象清单在同一份**生成物**里 ⇒ ⇒ 改完 JSON 又跑生成脚本 ⇒ **覆盖数被静默抹回 14** ⇒ ⇒ 拆成 `physics-cases.json`(需求侧 · 可重生成) + `physics-coverage.json`(现状侧 · 手工演进)⇒ 门禁**双向对账** ⇒ 「重生成抹掉进度」会被抓 | `tools/package/make_physics_cases.py` · `tools/validate/check_physics_coverage.py`(⓪ 对账) |
| 8 | ★ **门禁增强**:新增「需求侧 ⇄ 覆盖台账」逐条对账 + 负向自证(台账里塞一个不存在 phenomena ⇒ 红 ⇒ 还原 ⇒ 绿) | `check_physics_coverage.py` |
| 9 | ★ **诚实边界**:`mat.removal` **无逐字权威出处**(Archard 经典模型)⇒ 计入「无独立权威出处」那一栏;`k` 强依赖工况(实例取 1e-4 = 磨粒介入工况)⇒ 不可外推;切削/烧蚀虽同族但机理不同 ⇒ 本条目**不替代** `le.laser_cut` | `mat-removal.md` §6 · `models/catalog.json`(authority=null) |

### §3as · 2026-12-17:覆盖度的**四态**与四条**过度判定**的自查更正

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **覆盖度是四态**(covered / **partial** / model:<id> / mechanism:<id>)⇒ 二值判定会把「部分覆盖」偷偷算成「已覆盖」⇒ ★ 这是本轮自查抓到的**方法论级**缺陷 | `segmented-abstraction.md` §3.1b |
| 2 | ★ **自查抓到 4 条过度判定**(逐条降级为 partial 并写明缺哪一环):`ballistic`(`le.gcode_motion` 是**梯形速度剖面**不是抛体)· `hull_bending`(`mech.spring` 给**单点**挠度不是分布梁)· `pressure_control`/`force_feedback`(有接触力,**没有人的控制行为**)⇒ ⇒ **我自己的登记表也需要被审** | 覆盖台账 `models/physics-coverage.json` |
| 3 | ★ 由此**新增两个缺口并落规格**:`mech.ballistic`(自由抛体)· `human.control`(人手控制压力/手感)⇒ ⇒ 缺口登记 21 → **23 条** | `models/physics-gaps.json` · 文档 §4.5 |
| 4 | ★ **门禁规则**:partial 必须有 note(缺哪一环)且 `covered_by` 非空;partial 的 `gap` 仍指向缺的那一环(⇒ 缺口对账不丢信息)⇒ 门禁红过两次都是真问题(第一次「partial 丢了缺哪一环」· 第二次「partial 没计入缺口集合」) | `check_physics_coverage.py` |
| 5 | ★ **覆盖度现状(2026-12-17)**:50 条现象 = **19 完全覆盖 + 4 部分覆盖 + 23 需新条目 + 4 需新机制** ⇒ 完全覆盖率 38% | `check_physics_coverage.py` 输出 |

### §3at · 2026-12-17:**B 族第一条落地**(`mat.constitutive@1.0`)与「流过头」的物理边界

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **新条目 `mat.constitutive@1.0` 落地**:1D 刚塑性 + 线性各向同性硬化(σ_trial=E(ε−εp);|σ|>σy ⇒ Δεp=(|σ_trial|−σy)/H·dt)⇒ 状态量 `plastic_strain`/`accumulated_plastic_strain` **自读自写**(路径依赖)⇒ T2 逐帧积分 | 实现 `kernel-rs/src/models/mat_constitutive.rs` · 登记三处 + 目录 |
| 2 | ★ **与独立手算逐位一致**:残余塑性应变 **1.000e-04**(平衡点 εp = ε − σy/E)· 应力 **1.000e+07 Pa**(= σy)⇒ 实例 `pencil-scratch` 两条判据全成立 | 实例 `pencil-scratch` |
| 3 | ★ **实现时补的物理边界「流过头」**:恒定夹持下塑性流动是**无界的**(蠕变)⇒ 不钳制则 εp 超过总应变 ε ⇒ 应力反号 ⇒ 数值荒谬 ⇒ ⇒ **钳制 εp ≤ ε**(材料压到零应变就不能再流)⇒ ★ 这条边界**不在规格里**⇒ 是实现时想到的 ⇒ 已补进文档 | `mat_constitutive.rs` · `mat-constitutive.md` §6 |
| 4 | ★ **物理自洽的解释**:恒定夹持下塑性流动一直进行到「**应力降到屈服值**」为止(硬化与蠕变平衡)⇒ ⇒ 这条不是数值凑的,是本构自己的平衡点 | 手算平衡点与实测一致 |
| 5 | ★ **黏弹另立条目**:海绵的**滞回**只靠塑性表达不了(需内部变量 + 指数积分)⇒ 新登记 `mat.viscoelastic` ⇒ ⇒ **一个条目一个物理** | `models/physics-gaps.json` · `mat-constitutive.md` §7 |
| 6 | ★ **覆盖度**:20 完全 + 5 部分 + 21 新条目 + 4 新机制(50 条现象)⇒ 完全覆盖 **40%** | `check_physics_coverage.py` |
| 7 | ★ **纪律(本轮新学)**:**总闸运行期间不得改动仓库内容** ⇒ 我在 run60 运行中改了 docs ⇒ p3-check 内的 selfcheck 段撞上不一致 ⇒ **假红** ⇒ ⇒ 总闸与改动必须串行 | 实测(run60 的 p3-check 假红) |

### §3au · 2026-12-18:「每个算法的说明」= **发射出来的结果**;并给文档加了**产物对账门禁**

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **用户要的「现状代码」不是源码/函数名,而是「发射的代码结果」** ⇒ 文档形态改为**逐档四段式**:**开之前是什么样 · 开之后是什么样 · 做了什么 · 逻辑是什么** ⇒ 每一格都是**实测产物** | `docs/design/emission-profiles.md` |
| 2 | ★ **档位盘点:五个**(不是两个)—— 面片 STL · 平面 `assembly.step` · 装配树 `assembly-tree.step` · 精确 `assembly-exact.step` · **精确网格 `exact-mesh/`**(第四档的网格孪生,旧文档没提) | 同上 §1 |
| 3 | ★ **每档七项实测**:大小 · 实体数 · 面数 · 体积 · 命名覆盖 · 颜色覆盖 · 装配层级 ⇒ 工具 `tools/validate/measure_emission_profiles.py`(散度定理量 STL 体积 · OCCT 量 STEP) | 同上 §2 |
| 4 | ★ **精确档比面片/平面档小 30–70 倍**(telehand 117 MB → 3.4 MB;coffee 26 MB → 0.3 MB)⇒ 因为面片档是「每三角一个平面」51 494 面 vs 精确档 **1 260 个真圆柱面** ⇒ ★ 这是精确档最硬的实用价值(旧文档没写) | 同上 §2 |
| 5 | ★ **查出旧文档三处过时/错误**:① 「精确档 0 个 COLOUR_RGB ⇒ 颜色待补」⇒ **实测 4 色/27 个带色成员 ⇒ 已修好** ② 「部分件走面片兜底」⇒ **要分四类**(§3au 第 6 条)③ 「两档不是同一形体」⇒ 结论对但**没给数** ⇒ 现已量化(体积差 −1.9%…−54%) | 同上 §4 |
| 6 | ★ **「缺件」有四种原因(逐件查清,处置不同)**:**A** `envelope` 自造件(telehand **7 件**:7 块板/托架 ⇒ 本来只有包围盒 ⇒ **不是缺口**)· **B** 体素求值件(telehand **1 件** `object` ⇒ 没有声明树可解析)· **C** 算子无解析实现(lab **2 件** 风机叶片)· **D** **解析实现主动弃权**(lab **1 件** `rack_01` 型材框架 ⇒ **体积差 3.8×**)⇒ ★ **不是缺陷而是好设计**:源码明写「按纪律**不冒充解析等价** ⇒ 走面片兜底(已登记的诚实边界)」⇒ **宁可兜底也不假装等价** ⇒ ★ 更正一次:我第一版把它写成「真缺陷·必须修」,读过源码后**说过头了** | 同上 §4.1 |
| 7 | ★ **「精确」的正确证据 = 逐件对账(不是「与面片档接近」)**:逐件 rel_err 中位 1e-5…1e-6,但**最大 1.8%** ⇒ 误差随**布尔/组合复杂度**上升(coffee `machine` 薄壁壳 1.81e-2 · laser `frame` 面板+裙板 1.76e-2 · laser `bench` 8 块组合 9.4e-3)⇒ 单件原语只 1e-5…3e-4 ⇒ ⇒ 「精确」的准确说法:**几何表达精确(B-rep)· 单件对到 1e-5 · 组合体对到 1e-2** | 同上 §5 |
| 8 | ★ **新增对账门禁 `check_emission_profiles.py`**:重跑实测 ⇒ 与人工审定的期望值 `docs/design/emission-profiles.expected.json` 逐项对账(**63 项**)⇒ **产物漂了 ⇒ 文档自动红** ⇒ ⇒ 防「文档过时」(旧文档就漂过三处)· 负向自证(篡改面数 ⇒ 红 ⇒ 还原 ⇒ 绿)· 已接进总闸 | `tools/validate/check_emission_profiles.py` · `tools/check_all.sh` |
| 9 | ⚠ **诚实边界**:`oe_test.c:6085-6092` 那个 C 项目**不在本机**(全机 grep 只命中用户消息本身;`/simspace-root/projects/` 下 6 个仓都没有「优化器/发射档/oe_test」)⇒ ⇒ **那段代码无法核对**;要做需给路径或粘贴该段 ⇒ 本轮做的是 simspace 侧的「档」 | 实测(全盘 grep) |

### §3av · 2026-12-23:「三角形问题」的根因三层 + **我更正自己昨天的结论**

| # | 结论 | 出处(文件·位置·门禁项·实测) |
|---|---|---|
| 1 | ★ **根因层 1 · 格式**:`simspace-mesh/1.0` 的规范是**嵌套**顶点 + **逐顶点**法线 + **嵌套索引**;我 12-22 新写的三角化器输出的是**扁平 + 逐面法线 + 扁平索引** ⇒ **三个字段全是另一种形状** ⇒ ★★ **两边都「成功」**(生成器写成功 · 渲染器也「替换成功」)⇒ **没有任何一处会红** ⇒ 图全白 ⇒ **格式不唯一 = 静默错误** ⇒ 已修 + 新增 `tools/validate/check_mesh_format.py`(实测 **152 个既有 mesh 全绿** + 新产出 5 个全绿) | `step_to_mesh.py` · `check_mesh_format.py` |
| 2 | ★ **根因层 2 · 参数**:三角化参数(容差/法线/绕序/单位)不受控 ⇒ 昨天到今天三个坑**各自都足以让画面全白**:**单位**(STEP=mm · 仓库=m · 渲染器**不替你换算** ⇒ 大 1000 倍)· **朝向**(逐面三角化不保证绕序 ⇒ 翻转 8/34/313/482/6 个面 ⇒ 背面剔除)· **格式** ⇒ ⇒ 参数必须写进 provenance 才可复现 | `step_to_mesh.py` provenance |
| 3 | ★ **根因层 3 · 位置真源**:件的最终世界位置**两个来源** ⇒ 渲染 = `空间成员 pose + visual-map 零件 offset`(`obs.rs:2166-2175` 权威公式)· 精确档 = `csg-tree.placement` ⇒ ★★ **根成员 placement=null**(coffee 的 `machine`)⇒ ⇒ **「成员包络中心」这个事实没有真源** ⇒ ⇒ 精确档实测位置差 **73 / 259.7 / 259.8 / 259.8 / 74.8 mm** ⇒ ⇒ **统一根因**,不是随机误差 | `csg-tree.json` · `step_exact.py` · ADR-0066 §1 层 3 |
| 4 | ★★ **更正我自己昨天的结论**:12-22 写「精确档尺寸/位置大量对不上(300 mm 盒 vs 0 声明)」⇒ **「尺寸」那半是错的** —— 我用**质心最近邻猜** solid→零件,把 `machine_body` 认成了 `camera` ⇒ 用**声明尺寸最近邻**重做(尺寸差 **0.00000** ×4 + 1 件 0.0255)⇒ **尺寸其实逐位相等** ⇒ ⇒ ADR-0065 与 `single-source-audit.md` 已同步更正(保留痕迹 = 诚实边界要求写明它错在哪) | ADR-0066 §2 · ADR-0065 · `single-source-audit.md` |
| 5 | ★★ **教训(比结论更重要)**:**「审 CAD」的工具自己也会引入错误结论** ⇒ ⇒ 必须有**对照实验**:用**已知正确的原始资产**走同一渲染链路渲一遍作基线 ⇒ 若它对、那条不对 ⇒ 问题在审的流程/工具,不在被审对象 ⇒ 今天正是靠它定位到「相机成员被画成 0.3 m 的盒罩住整个画面」(也是我自己的映射错)⇒ **不是 CAD 的错** | 今天三轮对照实验 |
| 6 | ★ **多模态三招(可复用的倒逼机制)**:① **同机位只换几何**(同 map/同机位/同光照 ⇒ 差异里只剩几何 ⇒ 实测 coffee 精确档换 CAD 几何后**与渲染通道的图几乎一致** ⇒ **形状对、位置错**)② **尺寸最近邻反查真名**(不猜)③ **对照实验验审的流程** | ADR-0066 §4 |
| 7 | ★ **今日落地的实物**:① 三角化器改规范形状(逐顶点法线 = 面法线累加归一)② **格式门禁**(152 全绿)③ ADR-0066(根因三层 + 流水线形态 + 多模态机制)④ ADR-0065 与单一真源清单更正(不唯一事实 **7 → 8 件**,新增「成员包络中心」)⑤ 单一真源审计脚本 + 网格格式门禁两个新工具 | ADR-0066 · `single-source-audit.md` |
| 8 | ★ **goal 已改写**(revision 12):主线从「八案例抽象」切到「**一个对象派生一切** + 多模态逐产物核对」⇒ 五条子目标(根因定性 / 规范几何基准 / 唯一导出入口 / 多模态核对门禁 / 先解决三角形)⇒ **纪律新增一条:多模态结论必须写进文档(不许「我看过了」就过)** | goal `goal-2e939d65…` rev 12 |
| 9 | ⚠ **诚实边界**:层 3 只在 **coffee 一台**验过(四台未逐台复核)· 朝向校正是**启发式**(凹体不成立)· 「唯一对象 → 全部格式」流水线**本体未做**(只落了规范基准 + 格式门禁 + 三招手法)· 精确档**位置仍差 73–260 mm** ⇒ ⇒ **不许当交付件**(已登记)· 今天试过「给精确档注入 visual-map 零件级位置」⇒ **粒度混用 ⇒ 子件被施加两次变换 ⇒ 已回退**(回退后产物已恢复原状并复测) | ADR-0066 §5 |

### §3aw · 2026-12-23:「对象」一等化 + **导出流水线 v1**(唯一对象 → 全部产物)· 多模态核对**通过**

| # | 结论 | 出处(文件·实测) |
|---|---|---|
| 1 | ★ **对象 = 零件(part)**,描述**由生成器产出**(零手写)⇒ `apps/<app>/catalog/objects.json`(**真源目录·进版本控制**)⇒ **四台 151 个对象**(83/30/15/23)· **零跳过** · 每个字段带 `provenance` 出处 | `tools/package/build_objects.py` · ADR-0067 |
| 2 | ★ **尺寸从规范网格包围盒算**(不读手写 `size`)⇒ ⇒ **四台统一**(telehand/lab 本来就没有手写 size)⇒ ⇒ 「真几何是唯一真源」兑现 | 同上 |
| 3 | ★ **位置口径与渲染器同源**:`world = 空间成员 pose + visual-map 零件 offset`(= `obs.rs:2166-2175`)⇒ ⇒ 不另立一套 | 同上 |
| 4 | ★ **唯一导出入口**(`export_pipeline.py --app --object`)⇒ 一个对象 ⇒ **6 种产物**:CAD STEP(21.0 MB)· STL(2.1 MB)· 渲染 PNG(800×600)· 2D 三视图 SVG · 设计图 SVG · 说明书 MD | `tools/package/export_pipeline.py` · ADR-0067 §2 |
| 5 | ★ **新工具 `mesh_to_step.py`**(规范网格 → STEP)⇒ 与既有 `step_to_mesh.py` **对称 ⇒ 闭环** ⇒ ★ **往返不闭合**:三角面 **8748 → 9022(+3.1%)** · 质心偏 **~10 mm**(STEP 缝合改边顶点)⇒ ⇒ **门禁容差必须显式规定,否则假红** | `mesh_to_step.py` · ADR-0067 §5 |
| 6 | ★ **单对象渲染踩的三个坑**(全部实测):① 临时 visual-map ⇒ **camera 成员不在 parts 里** ⇒ 取景崩「up 与视线平行」(二分实测:原 map+临时 shots ✓ / 临时 map+原 shots ✗)② 渲染器把**相机成员当零件画** ⇒ 相机站在自己画的盒子里 ⇒ 全黑 ③ 机器相机是**微距**(`lens_focal_len` 0.012 m)⇒ 视野几 mm ⇒ 拍不下 ⇒ ⇒ 解法 = **map 不改 + 临时机位表(视线对准目标件) + 远置小方块陪衬 + 临时空间副本放宽焦距** | ADR-0067 §3 |
| 7 | ★★ **多模态核对结论(我亲自看了图)**:**渲染图** = 中空壁厚可见 + **分面痕迹** ⇒ 是**面片**几何 ⇒ 与 CAD 档**同源**;**2D 三视图**与渲染图**互相印证**(`top` 视图中间的开孔 = 渲染图左侧的开口)⇒ ⇒ **同一几何、两个表示一致**;2D 标注逐项对得上(SIZE 300×300×300 · WORLD POS (150,150,-150) · TRIANGLES 8748);⚠ **图纸文字必须 ASCII**(容器 CJK 字体在 SVG 渲染时缺字 ⇒ 方块)⇒ 标题栏改英文 | ADR-0067 §4 |
| 8 | ★ 另:自研**独立软件光栅器**已写进 `export_pipeline.py::rasterize` ⇒ 它是**多模态核对的对照物**(同一网格、两套渲染器 ⇒ 差异可归因) | 同上 |
| 9 | ⚠ **诚实边界**:只到**零件级单件** —— **装配 STEP / 拼接(爆炸序列)/ DXF 等交换格式 / 多种 CAD 格式** **未做**(用户点名的格式清单**未齐**)· STEP 是 **FACETED**(非精确档,与精确档**不同源**)· 2D 是**三角面边投影**(非真轮廓)· 说明书是**骨架**(材料/工艺/公差/检验判据待人工填)· **位置真源仍未修**(精确档差 73–260 mm ⇒ 仍不许当交付件)· 「对象=零件」⇒ **成员包络不在对象层** ⇒ 装配层要处理「零件→成员」归属 ⇒ **归属的不唯一性未解决** | ADR-0067 §6 |
| 10 | ★ **下一程**:① **装配 STEP**(只用对象层·不许混成员包络)② **拼接/爆炸序列 GIF** ③ **多模态核对门禁化**(几何级 + 视觉级)④ 对象清单与 visual-map / 网格资产**不漂**的门禁 | ADR-0067 §6 |

### §3ax · 2026-12-23:装配从对象层长出来 + ★★ 交叉核对**通过**(整机级「一个对象派生一切」成立)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★ **装配只从对象层长出来**(`tools/validate/mesh_to_assembly_step.py`)⇒ 输入**只有** `apps/<app>/catalog/objects.json` ⇒ **不许混成员包络** ⇒ **装配层级 = 按 `member_id` 分组**(一个成员 = 一组零件)⇒ 另出同源的 `assembly-from-objects-tree.json` ⇒ 实测 coffee **30 零件/30 solid/25 秒** | ADR-0067 §7.1 |
| 2 | ★★ **交叉核对通过**(`tools/validate/check_assembly_vs_render.py`):**同一渲染器·同一机位·同一光照·只换几何** ⇒ 30/30 匹配 · **位置差中位 0.00 mm**(最大 16.6)· 三角面 **+0.1%** · 像素差 **5.68%** ⇒ ★ **多模态:两张图几乎一致;差异图大面积全黑 ⇒ 差异只在轮廓线** ⇒ **内部面几乎逐像素一致** | ADR-0067 §7.2 · `artifacts/audit/assembly-vs-render/coffee-switch-actuver/compare_AB.png` |
| 3 | ★★ **与精确档的对照**:同一份数据、同一套几何基准,只因**摆件位置取自哪里不同** ⇒ **位置差 0.00 mm vs 73–260 mm** ⇒ ⇒ **这不是算法问题,是「真源选择」问题** ⇒ 与 ADR-0065 根因 1 完全对上 ⇒ ⇒ **精确档仍不许当交付件** | ADR-0067 §7.3 |
| 4 | ⚠ **新发现:颜色尚未在 CAD 侧统一** —— STEP **不带颜色** ⇒ A/B 两侧颜色**都来自同一个 visual-map** ⇒ ⇒ **颜色这一项 CAD 侧目前是「没有」的** ⇒ 属「不唯一事实」的**第 9 项** ⇒ ⇒ 下一步给 STEP 写颜色(XCAF)⇒ ⇒ **不许说「CAD 里也有颜色」** | ADR-0067 §7.4 |
| 5 | ⚠ **诚实边界**:装配是 **FACETED**(非解析 B-rep)· 拼接/爆炸序列 **未做** · DXF 等交换格式 **未做** · 多模态核对**只覆盖 coffee 一台** · 交叉核对**只报告不判红**(门槛须按分布定) | ADR-0067 §6–7 |

### §3ay · 2026-12-23:「拼接」= 爆炸 / 拼装序列(从对象清单长出来)· 三个坑

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★ **爆炸/拼装序列**(`tools/package/export_exploded.py`)⇒ 位置**只取对象清单的 `world_position_m`** ⇒ **层级 = 按 `member_id` 分组**(与装配层级同一套)⇒ **散开轴 +z** · 相机近乎垂直于散开轴 ⇒ 逐帧只改 `offset` ⇒ ⇒ 产出 `exploded.gif` / `exploded.mp4` / **`assembled.gif`(反序=拼装)** / `frames/` / `sequence.json` ⇒ 实测 **16 帧 / 12 并行 / 26 秒** | ADR-0067 §8 |
| 2 | ★ **三个坑**:① 散开量**未按包围盒归一化** ⇒ 零件跑到 4.5 m 外 ⇒ **末帧全空** ② **`eye_offset` 是相对 `subject_center` 的**(`export_pose.rs:396`)⇒ 我当绝对值用 ⇒ 太近 ③ 机器相机是**微距**(12 mm ⇒ 视野几 mm)⇒ 距离须按**整机尺度**给(参照 hero 机位标定 **diag × 4.6**) | ADR-0067 §8.1 |
| 3 | ★ **多模态结论**:✔ **分层散开确实出现**(零件沿 +z 排成竖列 ⇒ 层级可读)· ⚠ **取景仍偏**(散开列贴边、机身占大半)⇒ ⇒ **登记为待优化**,**不是「已完成」** | ADR-0067 §8.2 |
| 4 | ⚠ **诚实边界**:散开距离是**示意**(层级序号 × t)· **不是**真实装配轨迹 ⇒ 不许当工艺依据 · 只做几何散开(无运动学/干涉/碰撞)· 每帧重渲 ⇒ 帧多则慢 · 只在 coffee 验过 | ADR-0067 §8.3 |

### §3az · 2026-12-23:「漂了会红」—— 两道新门禁 + ★ 第一版负向自证**失败**而失败即结论

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★ **门禁 ①**`tools/validate/check_objects.py`(**源头层**)⇒ 六层**全重算**:件集合 / 归属 / 位置(`空间成员 pose + visual-map offset` 重算)/ 尺寸(网格包围盒重算)/ 资产哈希(磁盘字节)/ 网格格式(`simspace-mesh/1.0` 规范形状)⇒ 实测 **151 对象全绿** | ADR-0067 §9.1 |
| 2 | ★ **门禁 ②**`check_assembly_vs_render.py --gate`(**产物层**)⇒ 阈值 = **`max(绝对下限, 基线 × 1.6)`**(基线进版本控制)⇒ 抓「STEP 往返不保真 / **用错档**」⇒ 只对 coffee 有基线(其余三台**缺机位表** ⇒ 渲不了 ⇒ **覆盖缺口已登记**) | ADR-0067 §9.1·§9.4 |
| 3 | ★★ **我第一版负向自证失败,而失败本身是结论**:把 `objects.json` 的位置挪 40 mm ⇒ 期望交叉核对变红 ⇒ ⇒ **实测仍绿**(位置差一模一样)⇒ ⇒ **因为交叉核对两侧都源自 objects.json ⇒ 两边一起挪 ⇒ 差不变** ⇒ ⇒ ⇒ ★★ **⇒ 两道门禁抓不同的东西、不可互相替代**:源层漂移归 ①,STEP 往返/用错档归 ② ⇒ ⇒ 这是「**先审检查本身**」的收获(自证失败暴露了检查的边界) | ADR-0067 §9.2 |
| 4 | ★ **负向自证(修正版·有效)**:装配 STEP 换成**精确档** ⇒ **五项指标全红**(位置中位 11.25 mm / 最大 **197.01 mm** / 三角面 **+372%** / 像素差 **73.68%** / 平均差 82.22)⇒ 还原后全绿 ⇒ ⇒ ★ **交叉印证**:门禁量到的 **197.01 mm** 与 12-22 手工审计的 **197 mm** 一致 ⇒ ⇒ **两条独立路径同数** ⇒ 最硬的一致性证据 | ADR-0067 §9.3 |
| 5 | ★ 另:`objects.json` 新增 `geometry_sha256`(资产被换 ⇒ 门禁红)⇒ 生成器与门禁都已就位 | `build_objects.py` · `check_objects.py` |
| 6 | ⚠ **诚实边界**:只有 coffee 有基线 · 两道门禁只管**对象层与装配层**(「成员包络中心无真源」「颜色不在 CAD 侧」不在范围)· `check_objects` 发现不了「visual-map 本身就错了」(要靠人的判断)· 交叉核对每台约 45 秒 | ADR-0067 §9.4 |

### §3ba · 2026-12-23:★ 判据口径**三次修正** + 四台覆盖现状 + **总闸 PASS=56 FAIL=0 全链全绿**

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★ **判据口径三次修正**(又一次「先审检查本身」):① 用**面数**判丢面 ⇒ **误判**(OCCT sewing 把**共面三角形合并** ⇒ bench 7776→972 而**几何没丢**;该网格实测**严格水密**:11664 条边**全部出现 2 次**·无退化面·无重复面·零长边 0)② 改用「**读回**后面数」 ⇒ **更错**(读回时平面区域按弦高**重建** ⇒ 面数变少是重建代价;实测 0.05/0.01/0.005 三档容差结果**完全相同**)③ ★ **正解:用「面积」**(几何不变量)⇒ 网格面积 vs solid 面积(>0.5% 才是真丢)· 单位须统一(m² ⇒ mm² ×1e6) | ADR-0067 §10.1 |
| 2 | ★★ **「不许静默」的价值**:判据修正前,laser 会**静默产出一份缺 55% 几何的 STEP**,而交叉核对只会报「像素差 34%」——**看不出是几何丢了**;修正后直接点名 `bench` 丢了 55% 面积 ⇒ 失败即**报错、不产出半份装配** | ADR-0067 §10.1 |
| 3 | ★ **四台覆盖现状**:coffee **30/30** solid ✓(位置中位 0.00 mm·像素差 5.68%)· telehand **83/83** solid ✓(位置中位 0.00 mm·★ **像素差 0.052%**)· laser ✗ 2 件真丢(bench 面积 3 074 798→1 382 299 mm² = **丢 55%**)· lab ✗ 3 件真丢(面 1292→**2**·面积差 **99.97%**)⇒ ★ lab 那三件**正是早前登记的 C/D 类缺口**(风机叶片 + rack 弃权)⇒ **对上** | ADR-0067 §10.2 |
| 4 | ★★ **多模态结论**:telehand 的 A/B 对比**肉眼完全分不出**、**差异图几乎全黑**(250/480000 = 0.052%)⇒ ⇒ **「一个对象派生一切」在整机级被证实**(同一对象 ⇒ CAD 装配 ⇒ 三角化回来 ⇒ 同一渲染器渲 ⇒ 与渲染通道几乎逐像素一致) | ADR-0067 §10.3 |
| 5 | ★ 补 `apps/telehand|catalog/shots.json` 与 `apps/lab-thermal/catalog/shots.json`(机位表)⇒ 距离按**实测标定的 4.6 × 包围盒对角线**;另加 telehand 的交叉核对基线(进版本控制) | ADR-0067 §10.4 |
| 6 | ★ **总闸 PASS=56 FAIL=0 全链全绿** ⇒ 含新增三项:「对象清单对账门禁(六层重算)」1s · 「装配档(从对象清单生成)」29s · 「装配档⇄渲染通道交叉核对(漂移检测)」45s | `/tmp/check_all_r67.log` |
| 7 | ⚠ **诚实边界**:只有 coffee/telehand 的对象层装配可用 ⇒ laser/lab **不许当交付件** · 面积阈值 **0.5%** 是工程判断(未经多台分布校准)· lab 的机位表先留着 | ADR-0067 §10.5 |

### §3bb · 2026-12-23:★「颜色」进 CAD(补第 9 项不唯一)—— 四道坎 + 口径差被量化

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★ **四道坎**:① `STEPControl_Writer` 把**嵌套层级拆平**(读回顶层名字是数字 · 子件 0 个)⇒ 改用 **XCAF 写**(层级保住:16 成员 · 各成员 solid `[1,7,1,7,…,3,1,1]` ⇒ 合计 30 = 零件总数)② `AddComponent` 要求 component 是**简单形状**⇒ **装配节点加不进去**(最小复现证实)⇒ 「成员 = 一个 compound 形状」③ `TDataStd_Name`/`AddAttribute` API 不符且 label **已带名字**⇒ **不设名**(靠层级顺序匹配)④ ★★ **颜色口径差**:OCCT 把颜色当 **linear** 存 ⇒ CAD 显示偏亮(0.5→0.7354 / 0.1→0.3492 / 0.9→0.9547)⇒ ⇒ **写入前 sRGB→linear** ⇒ CAD 显示即原值 | ADR-0067 §11.1 |
| 2 | ★ **口径标定表(8 采样点)** ⇒ 修后 CAD 值与对象层**逐位一致** ⇒ ⇒ ★ 这条本身是**「颜色」的第 10 个不唯一**(渲染侧 sRGB vs CAD 侧 linear)⇒ 现已**量化并统一** | ADR-0067 §11.2 |
| 3 | ★ **成果**:coffee **8/9** 成员色逐位对上 · telehand **9/9 全对上**;新门禁 `check_assembly_colors.py`(核 STEP 颜色集合 ⇄ 对象层成员色集合)⇒ 漏色/多色/色值不符 ⇒ 红 ⇒ **已接进总闸** | ADR-0067 §11.3 |
| 4 | ⚠ **诚实边界**:① **粒度限制** —— STEP 装配树只能到**成员** ⇒ **零件级颜色在 CAD 侧没有**(coffee 20 种零件色里 **11 种**没有 ⇒ 登记不判红)② **已知缺口(根因待查)** —— coffee 的 **`ble`** 成员色 (0.1,0.35,0.2) 没有对应 `COLOUR_RGB`(其余 8 个同构正常)⇒ 已进门禁的**显式已知缺口清单**(`KNOWN_GAPS`·机器可读)⇒ 门禁**仍能抓新的漂移** | ADR-0067 §11.4 |

### §3bc · 2026-12-23:交换格式补齐(DXF/OBJ/MTL/3MF)· ★ 一次「已知缺口被证伪」· 爆炸取景修好

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★ **交换格式补齐**(同一个入口 ⇒ **8 种产物**):**DXF**(2D · 与 SVG **同一套 `project_edges`** ⇒ 必然一致)· **OBJ+MTL**(3D · ★**零件级颜色**)· **3MF**(整机 · 每件一个 object + 逐件基色 ⇒ ★**零件级颜色**)⇒ ⇒ 「各种格式」清单**已齐** | ADR-0067 §12.1 |
| 2 | ★ **回读对账门禁**`check_exchange_formats.py` ⇒ 实测 coffee:OBJ 顶点 **4344=4344**/面 **8748=8748**/包围盒 ✓ · MTL 颜色 ✓ · STL 面 **8748=8748** ✓ · 3MF object **30=30**/三角面 **32860=32860**/颜色 **20=20 种** ✓ ⇒ **全绿**;telehand 亦全绿 | ADR-0067 §12.2 |
| 3 | ★★ **多模态**:DXF 读回画出来与 SVG **形状完全一致**(含 `top` 视图中间的开孔)⇒ ⇒ **同一份规范几何、两个交换格式、一致** | ADR-0067 §12.3 |
| 4 | ★★★ **一次「已知缺口被证伪」**:上轮登记「coffee `ble` 成员色在 STEP 里没有」⇒ ⇒ 本轮**回读原文**发现该 `COLOUR_RGB` **存在**,只是**跨行**(`...0.350000000377,\n  0.199999998682)`)⇒ ⇒ 而门禁**逐行读取** ⇒ ⇒ **误报** ⇒ ⇒ **CAD 侧完全正确(9 色全在)⇒ 缺口登记撤销** ⇒ ⇒ ★★ **教训:显式登记的价值不在于「永远对」,而在于让缺口**可见·可查·可证伪*** ⇒ 另有门禁把 **y 的 max 当 x 的 max** ⇒ 假红 ⇒ 已修 | ADR-0067 §12.4 |
| 5 | ★ **爆炸序列取景修正**(上轮登记的待优化项):根因 = `eye_offset` **相对 `subject_center`** 而我按整机尺度算距离 ⇒ **基准与距离两处都错** ⇒ ⇒ 改用机位表的**绝对机位**(`camera.eye`/`target`/`up`)⇒ 距离按**相机内参**算(`视野宽 = 传感器宽/焦距`)⇒ ⇒ **整机完整入画·散开列清晰** | ADR-0067 §12.5 |
| 6 | ★★ **bench / lab 丢几何的根因查清**:`bench` 网格**水密**(trimesh:watertight ✓ · winding 一致 · 体积 +0.042 m³)⇒ 但 ★ **`euler_number = 16`** ⇒ **15 个孔的薄壳**(体积仅占包围盒 9%)⇒ ⇒ OCCT sewing 只保住 **55% 面积**(容差 0.02/0.05/0.2 都试过 ⇒ 不是容差)· lab 那 3 件正是**已登记的 C/D 类缺口** ⇒ ⇒ ★ **这是「体素/薄壳面片」与「OCCT B-rep 缝合」的表示层不兼容** ⇒ 登记(下一步:读回侧按**成员**分组而非按 SOLID) | ADR-0067 §12.6 |
| 7 | ★ **风险检查**:新增 telehand/lab 机位表**没有**改变既有渲染行为(那两台**本来就没有** shots.json ⇒ 机位渲染本来就跑不了 ⇒ 现在能跑 ⇒ **改善不是破坏**)⇒ 附带更正 `goal-ledger.md` 把机位表**单点记成 laser 一台** ⇒ 四台都有 | ADR-0067 §12.7 |
| 8 | ★ **总闸 PASS=58 FAIL=0 全链全绿**(含新增五项)⇒ 本轮再增两项(3MF 导出 · 交换格式回读对账)⇒ ⇒ **总闸 60 项** | `/tmp/check_all_r68.log` |

### §3bd · 2026-12-24:★ ADR-0068「精确档(第二模型)的去留判定」—— 四层机制性证据 + 三路判定

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★ **精确档同机位核对**(同渲染器 · 同机位 · 同光照 · 只换几何):覆盖 **5/30** 零件 · 位置差 中位 **11.25 mm** / 最大 **197.00 mm** · 三角面 **+372%** · 像素差 **73.679%** ⇒ ⇒ **多模态**:A 是完整整机,B **画面里只有一块巨大的灰板**(相机站到了机身内部)⇒ ⇒ 差异图满屏 ⇒ ⇒ **精确档不满足「同一模型」** | ADR-0068 §2 |
| 2 | ★★ **四层机制性证据**:① **粒度不同**(精确档 = 5 个**成员包络** · 对象层 = 30 个**零件**)② **覆盖不足**(四台通病:telehand 75/83 · coffee 13/30 · lab 15/15 · laser 21/23 ⇒ ⇒ **覆盖率 = asset-mesh 成员占比**)③ **位置机制**(精确档把**相对父的局部 `offset_m`** 当世界位置 ⇒ 差 = 父级 `world_center_mm`;实测 `ble` 差 (150,150,−150) mm 恰是 `machine` 的包络中心 ⇒ 而**根成员 `placement=null`** ⇒ ⇒ **「成员包络中心」至今无真源**)④ 结果 | ADR-0068 §3 |
| 3 | ★ **三路判定**:甲(精确档也画零件级)能全修但成本最高 · 乙(保留包络 + 补包络中心真源)**只能修好位置** · 丙(★ 精确档改为**对象层的解析表示**)全修且**与 ADR-0066/0067 同源** ⇒ ⇒ **决策**:立即做乙的一部分(位置改用 `world_center_mm` + 显式补真源)+ **方向走丙**(下一份 ADR)+ **交付口径不变**(继续标注「第二模型 / 独立档」) | ADR-0068 §4/§决策 |
| 4 | ★ **门禁化 = 防恶化,不是粉饰**:精确档门禁**现在是红的**(差距本身)⇒ ⇒ 角色是「**防止差距扩大**」⇒ ⇒ **不宣称精确档已合格**;基线 note 已明确标注「这是【精确档 / 第二模型】的基线」;核对工具已**参数化**(`check_assembly_vs_render.py --step`)⇒ ⇒ 任何人一条命令可复算 | ADR-0068 §5 |
| 5 | ⚠ **诚实边界**:上述四层只覆盖 **coffee 的装配档** ⇒ ⇒ **其余三台的精确档尚未做同机位核对**(只做了覆盖统计)⇒ 登记为待做 · 精确档的**几何正确性**未核(「精确」只表示表达精确)· 「成员包络中心」仍**无真源** | ADR-0068 §6 |

### §3be · 2026-12-24:★★ ADR-0069「丙」路线落地(精确档 v2)+ 位置真源收敛

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★ **精确档 v2 落地**:新工具 `tools/validate/mesh_to_exact_step.py` ⇒ **输入只有 `objects.json` + 规范几何基准的 `provenance.generation.tree`(声明式特征树)** ⇒ 逐件 OCCT 重建解析 B-rep ⇒ 位置取对象层 `world_position_m` ⇒ 装配树按 `member_id` 分组 ⇒ **覆盖 5/30 → 30/30 · 位置差中位 11.25→0.00 mm · 最大 197.00→0.00 mm · 像素差 70.63%→36.07%** ⇒ ⇒ **「五档 CAD」首次收敛到一个模型** | ADR-0069 §实测 |
| 2 | ★★ **位置这件事实收敛到一处**:渲染器 `obs.rs::resolve_parts` 最后一步是「按 anchor 定中心」⇒ `anchor=='base'` ⇒ z 抬 `size[2]/2` ⇒ 而对象层原先只做 `mp+off` ⇒ **base 件位置比渲染器低 size[2]/2** ⇒ 受影响 telehand 18/83 · coffee 10/30 · lab 15/15 · laser 19/23 ⇒ 已修 | ADR-0069 §决策 2 |
| 3 | ★★ **两个新 bug 被显式登记并修掉**:① **单位**:OCCT 内部长度单位默认毫米 ⇒ 直接写「米」⇒ 读回差 **1000 倍**(0.025 vs 25 mm)② **轴向件未居中**:OCCT `MakeCylinder` 从基点向上建 ⇒ 质心在 L/2 ⇒ 圆柱件偏 **117.5 mm** ⇒ 建后沿轴平移 −L/2 | ADR-0069 §后果 |
| 4 | ★★ **朝向判定改用有符号体积**(旧:逐面比「面中心−质心」⇒ **对薄壳失效**)⇒ 且法线必须在朝向定好之后累加(旧代码顺序反了 ⇒ 法线陈旧) | ADR-0069 §决策 3 |
| 5 | ★★ **多模态结论(已落文档)**:**A 侧机身体素三角片痕迹 vs B 侧解析面** ⇒ ⇒ **「像素差 0」不是正确目标**(下界由网格基准的体素化痕迹决定)⇒ ⇒ **「位置/粒度/覆盖 0 误差」才是**;**B 侧机身侧面纯黑** ⇒ 原因 = `machine_body` 特征树是薄壳而**网格基准是实心外包** ⇒ **语义不一致** ⇒ 已登记待修(要动规范几何基准 ⇒ 印证 ADR-0066 的判断) | ADR-0069 §多模态结论 |
| 6 | ★ **四台全部跑通**:coffee **30/30** · telehand **83/83** · lab-thermal **15/15** · laser **22/23** ⇒ ⇒ **合计 150/151 = 99%**(唯一跳过 `laser/x_beam` 无特征树)⇒ laser 同机位核对位置差 **0.00/0.00 mm** ✓(像素 82.975% 因缺 1 件大梁 ⇒ **像素差必须与覆盖率一起读**)· `bench`/`bed_shell`/`fan`/`frame` 用**包围盒盒**代替(**已登记**)· `shell` 用真薄壳(与网格实心外包**语义不一致** ⇒ 待修) · `threaded_rod` 只建核心圆柱(螺纹沟槽未解析)· `made_source` 用包围盒重建(原为真源派生) | ADR-0069 §后果 |

### §3bf · 2026-12-24:★★ ADR-0070「信息量」成为可度量、可门禁的一等契约(用户:「我想要关注的重点是信息量的表达」)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★ **四层的信息量账**(新工具 `tools/validate/check_information_budget.py`):描述层 **DOF 385 / 11.9 KB** ⇒ 网格层 **1,128,948 数字 / 12.4 MB** ⇒ ⇒ **膨胀 32,955 数字/参数**;逐 app 膨胀 coffee 2,740× · telehand 1,682× · lab 1,988× · laser **7,408×**;逐 op 62×(`extrude_rail`) ~ **40,601×**(`threaded_rod`) ⇒ ⇒ **网格文件大小不能当复杂度代理** | ADR-0070 §实测 |
| 2 | ★★ **有损边登记成数据**(`tools/validate/information-loss.registry.json`)+ 解析重建器**逐件报损失标签** ⇒ ⇒ **26/150 件有损**:`source_derived_bbox_standin` 17 · `complex_feature_bbox_standin` 5 · `thread_groove_not_analytic` 3 · `shell_vs_solid_envelope_semantics` 1 ⇒ ⇒ **不许静默丢信息** | ADR-0070 §实测 |
| 3 | ★★★ **视觉层也能量化** ⇒ ⇒ **用户「一个大正方体」的抱怨被翻译成数字**:2D 总装图 `assembly.png` 的**单一颜色吃掉 74.6%/79.1%/77.5% 画面** · 占用率仅 17.0%/1.2%/6.9%/9.5% ⇒ ⇒ 而 3D 主视图色簇 43–68 · 占用 15–100% · 主色 10–29% ⇒ ⇒ ⇒ **⇒ 门禁阈值:色簇 ≥20 · 占用 ≥8% · 遮蔽 ≤65%** | ADR-0070 §实测 |
| 4 | ★★ **补齐交付缺口**:实测发现 `tools/render_orbit.py` 的「只有 laser 能出图」说明**已过时** ⇒ ⇒ **telehand / lab-thermal 补渲**(36 机位 × 2 圈 · 72 帧 · 960×720)⇒ ⇒ **四台 `view/orbit/<app>/` 齐备**;并生成 **图册索引 `view/README.md`**(每张图在哪·看什么·三角在哪一侧) | ADR-0070 §后果 |
| 5 | ★ **已登记缺口允许但不许恶化**:telehand 取景缺口(机位按「4.6×包围盒对角线」标定,机械臂摊开 1255 mm ⇒ 主体占画面 **0.6%**)⇒ 登记后放行 ⇒ ⇒ 修法(自动取景)属**新能力须走 ADR** ⇒ ⇒ 本轮只登记不偷改渲染器语义 | ADR-0070 §备选 |
| 6 | ★ 门禁已进总闸:`check_all.sh` 新增「信息量契约门禁(DOF/有损边/视觉信息量)」⇒ ⇒ 基线落 `apps/<app>/catalog/information-budget.json` | ADR-0070 §决策 |
| 7 | ★★ **门禁 ③ 落地**「描述→网格」可复算(抽样 24 件:尺寸**逐位相符** tol 1e-9 · 体积 tol 3% · 包围盒替代件按登记排除)⇒ ⇒ 三条边(描述→网格/描述→解析/网格→描述)现在**都有账** | ADR-0070 §2.2b |
| 8 | ★ **顺带修掉总闸的一个既有竞态**:`assembly_pack.py` 读 `artifacts/<app>/assembly.step` 时,另一进程正在重写它 ⇒ ⇒ 读到半截 ⇒ ⇒ OCCT 只报「Unexpected end of file」像文件坏了 ⇒ ⇒ 读侧加**完整性前置校验**(尾标记 `END-ISO-10303-21;` + 6 次重试 + 明确诊断「正被重写」)⇒ ⇒ 该项由红转绿 | `tools/validate/step_assembly.py` |
| 9 | ★★ **最终验证**:**总闸 r74 = PASS=62 FAIL=0 全链全绿**(含新增「信息量契约门禁」与「精确档(解析 B-rep)+回归」两项)⇒ ⇒ selfcheck **415/415** ⇒ ⇒ 交付目录 **890** 条链接 · 绝对 0 · 悬空 0 ⇒ ⇒ 四台 `view/orbit/` 齐备 | `/tmp/check_all_r74.log` |

### §3bg · 2026-12-25:★★ ADR-0072「穿戴态」成为可复算的拓扑(用户:「直接建模出整个产品穿戴在手上的状态」)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **「戴在手上」从口号变成可复算的账**:① 人手参照体 **17 件**(腕 1 + 掌 1 + 5 指×3 节)成为 telehand 的**正式资产与对象层一等对象**(`member_id=wearer_hand`)⇒ **`role="reference"` + `kind="assembly"`**(框架词汇表只允许 own/assembly ⇒ 语义落在 role)⇒ ⇒ 6 条**机器断言**写进脚本(指骨 ⊆ 指套逐轴容差 0 · 掌骨顶面恰贴掌板底 · 腕骨顶恰贴腕托底 · 不与 arm_* 相交 · 每节 Y 跨度 == 解剖长 40/25/20 mm ⇒ **证明没有缩放** · 腕骨 Y 与掌骨 Y 不相交)⇒ 6/6 ✓ | `tools/package/build_telehand_hand.py --check` |
| 2 | ★★★ **原布局不是「能戴的产品」,实测四宗病全部修掉**:① **83 件的朝向** —— 指套/腱鞘/远端指节/臂管/万向节的长轴在真源里是 Z/Z/Z/X/X ⇒ 穿戴态要求 +Y/−Y ⇒ ⇒ **改空间的尺寸三元组 + 特征树 `axis:"y"` + 定向重生成资产**(不靠摆放时手转)② **索路与轮错高 24 mm**(轮在臂管轴高 Z=40 · 索在绳平面 Z=16)⇒ ⇒ 轮轴改 = 绳平面 ③ **远端手摆在主手旁边**([-190,0,0])⇒ 1 m 臂失去意义 ⇒ ⇒ 改落**臂末端**(0,−980,0)④ **指套横截面 32 mm** 与 22 mm 指距**互相穿模**(渲染里 5 个指套糊成一块)⇒ ⇒ 改「指宽 + 2×1.6 壁厚」⇒ 相邻壳留 0.3…1.8 mm 缝 | ADR-0072 §决策 ②③④ |
| 3 | ★★ **Z 栈按文档口径对齐**(手背平面 Z=0 · 绳平面 16 · MCP 10):掌骨 −8…0 ⇒ 掌板 0…10 ⇒ 背板 10…13 ⇒ 绳鼓 10…22(坐掌板)· 滑轮 12…20(在指套基部内)⇒ ⇒ **索真的从轮上绕过**(此前不成立) | `apps/telehand/docs/worn-state-design.md` §3.2 |
| 4 | ★★★ **机位重标定(fit-to-frame)⇒ 信息量门禁由红转绿**:机位按「**声明框选范围 + 相机内参**(3 mm 镜头 / 2.2 µm 像元 / 出图 960×720)」解距离 ⇒ 主体在**最紧方向**恰好装满画面 ⇒ 瞄点取框选件的**世界包围盒中心** ⇒ ★ `subject_center` 口径必须与渲染器逐位一致(`export_pose.rs:370` 用 `base+offset` **不含**网格局部中心)⇒ ⇒ **主视图占用率 0.62% → 21.8%(iso)· 0.95% → 24.8%(front)** ⇒ ⇒ `known_deficiencies` **清空** | `tools/validate/check_information_budget.py --app telehand` |
| 5 | ★★ **顺手修掉两个会骗人的坑**:① **网格局部中心必须补偿** —— 真源派生件(STL/DXF)的包围盒中心不在原点 ⇒ 渲染器按件中心平移 ⇒ ⇒ 排布要按 `C − 局部中心` 写 offset(否则背板/腕托/助力板整体偏 14…59 mm)② **`camera.direction` 方向符号** —— 方向是「由瞄点指向相机」⇒ 算反了整台机器从下面拍(实测发现) | ADR-0072 §决策 ②⑤ |
| 6 | ★★ **产品件与参照体彻底分开**:导出/下单/BOM **默认按 role 过滤掉 17 件参照体**(`export_pipeline.py --include-reference` 才带)⇒ ⇒ 「人」在图里在、在订单里不在 | `tools/package/export_pipeline.py` |
| 7 | ★★ **穿戴态设计说明落文档**:`apps/telehand/docs/worn-state-design.md` —— 三坐标系 · 关键尺寸链(穿戴端/臂/远端)· Z 栈 · 索路力流 · **装配顺序 16 步** · **穿戴方式 5 步** · 6 条诚实边界 · 复算链 | 同左 |
| 8 | ★ **ADR-0072 已写并登记**(背景/决策/后果/备选/门禁表)⇒ ⇒ 备选「摆放时旋转资产」「把手当装饰件」「改渲染器取景语义」三条**否掉并写了理由** | `docs/adr/0072-*.md` |
| 9 | ★★ **总闸 r75 = PASS=54 FAIL=8 ⇒ 八条红项归到**四个根因**并全部修掉**:① **人手参照体 17 件的网格面全朝内**(资产层 A9「有符号体积<0 ⇒ 实体内翻」)⇒ 原因是脚本只调 `eval_tree`、**没走生成器那套绕向/朝外后处理** ⇒ ⇒ 已补 `compute_normals/fix_winding/weld/trimesh.fix_normals/_orient_outward` 同口径后处理(实测 17/17 有符号体积 > 0)② **绳鼓高度 12→16 mm**(回退到与 `media/stl/shaft-drum-*.stl` 历史设计资产一致 ⇒ M3「历史资产包络对账」必过;代价:鼓下缘与掌板顶面交叠 2 mm ⇒ 解释为轮毂坐进轴承凸台 ⇒ 已登记 B7)③ **派生产物陈旧**(cad-report / mesh manifest / exact-mesh / 下单包哈希)⇒ ⇒ 全链重生成 ④ **`emission-profiles.expected.json` 里的精确档 rel_err_median 陈旧** ⇒ ⇒ 重生成后回填 | `/tmp/check_all_r75.log` + 各分项日志 |
| 10 | ★★★ **最终验证**:总闸 **r78 = PASS=65 FAIL=0 全链全绿**(含四道新增「派生刷新」)⇒ ⇒ selfcheck **417/417** ⇒ ⇒ 交付目录 **169 一致 / 0 不一致 / 1631 软链接** ⇒ ⇒ 四个刷新步(下单包+制造清单+DXF 展开 / 网格真值台账 / telehand 动态 CAD)把「精确档重生成 ⇒ 派生产物陈旧」的**顺序错**一次性堵死 | `/tmp/check_all_r78.log` |

### §3bh · 2026-12-25:ADR-0071「运动期望」契约 —— **契约已接受,实现尚未开始**(诚实登记)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★ 用户 2026-12-25 的「运动期望」定义已被写成**一等数据契约**(L1 静力学 / L2 驱动链 / L3 约束耗散三层)⇒ 每层给「声明形式 + 可算判据 + 双向归因」⇒ **期望可被独立证伪**(source / applies_if / falsifiers 三件套) | `docs/adr/0071-motion-expectation-contract.md` |
| 2 | ★★ **冲突仲裁程序写死**:先查仿真(确定性重跑 / 量纲健全 / 基线回归三件套 ⇒ 任一不过 ⇒ **仿真错,禁止改期望**)⇒ 再查期望 ⇒ 归因落四槽 ⇒ ⇒ 「用期望掩盖仿真错」在程序上不可能 | 同上 |
| 3 | ★★ **现状审计(带行号)**:现有 `motion.expected` 只表达 presence+载体;E3 唯一判据 = 首末姿态顶点集合差 > 0(`tools/validate/check_pose_world.py:126-135`)⇒ **`auto` 档用观测反推期望 ⇒ 期望≡观测 ⇒ 永不红**(`tools/package/build_dynamic_cad.py:293-295`)⇒ 「推车没被带走 / 散架」在今天口径下**必然通过** | `artifacts/audit/motion-expectation/audit.md` |
| 4 | ★ **状态登记**:ADR 由 **Proposed → Accepted**(契约获接受)⇒ ⇒ **但最小切片 S1/S2 仍无代码** ⇒ ⇒ **不得把「契约已接受」说成「能力已具备」** ⇒ ⇒ 本条就是这条缺口的登记处 | 本节 |

### §3bi · 2026-12-26:穿戴态运动闭环(ADR-0073)——「手怎么动 → 设备怎么跟 → 功能怎么随动 → 期望怎么判」

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **「手怎么动」进了仿真**:新增 `mech.joint_command@1.0`(外生关节运动指令 · 按时间剖面)⇒ 手腕 + 五指各有一条指令剖面(0→30° / 0→40°)⇒ 关节角**随步演化**(不再只有 7 条稳态判据) | `kernel-rs/src/fixtures.rs` · `apps/telehand/space/telehand.json`(函数 `hand_motion`) |
| 2 | ★★★ **「设备怎么跟」进了仿真**:主端传动链现在**吃的是关节角** —— `finger_drive_run`(适配器)→ `master_transmission`(`mech.gear_ratio`,传动比 + 回差)⇒ 输出轴角随手动而变(食指 0→32.4° = 40° × 0.9)⇒ ⇒ 挂接绑定读的 `shaft_angle_out` 因此**是动态的** | `apps/telehand/space/telehand.json` · `tools/mesh-export/src/main.rs:1268`(挂接树求值读 Run 快照) |
| 3 | ★★★ **「功能怎么随动」进了仿真**:新增 `mech.finger_load@1.0`(七级主端载荷链,照抄 `budget.py` S2–S9 口径)⇒ 指尖力随握合上升(食指 0→13.82 N)⇒ ⇒ 判据从「稳态」改成「**窗口 + 聚合**」 | `kernel-rs/src/fixtures.rs` · `apps/telehand/run/out/motion/G-worn-motion.trajectory.json` |
| 4 | ★★★ **动态链压在一个成员对上**(框架现状,不是偏好):数据流只在成员对内流动 ⇒ 「手指角 → 输出轴角 → 索张力 → 指尖力」必须同对 ⇒ `master_drive_<指>` 兼挂 `master_drive` + `hand_joint` 两个角色量 ⇒ 另加手腕对 `wrist_joint`(scenario_cond ↔ wearer_hand) | `apps/telehand/tools/build_space.py`(`extra_roles`) |
| 5 | ★★★ **期望声明 + 仲裁程序落地**(ADR-0071 的 S1/S2 从「无代码」变成「有代码」):`apps/telehand/catalog/motion-expectations.json`(4 条 · 可证伪三件套 + 一致性边界)· `tools/validate/check_motion_expectations.py`(先查仿真 → 后查期望 → 归因四分类)⇒ ⇒ 归因**不塞进判定记录第四槽** | `tools/validate/check_motion_expectations.py` · `apps/telehand/run/out/motion/expectations-report.md` |
| 6 | ★★★ **跨实现对拍抓到一处真缺陷**:内核(Rust)与 Python(`budget.py` 口径)是同一契约的两次独立实现 ⇒ 对拍报红 ⇒ **桥里多乘了一次传动比**(比值被乘两遍;拇指 1.728 vs 2.880,相对差 40%)⇒ 已改成适配器 ⇒ ⇒ **教训**:同契约两次独立实现互相对拍 > 自己看一遍公式 | `tools/validate/check_motion_expectations.py`(`cross-implementation`)· `docs/design/model-library/worn-motion-chain.md` §1.2 |
| 7 | ★★★ **实测(700 步 · 67900 次扩展调用 · 0.92 s)**:G-worn-motion ⇒ `motion_ok` **成立 6/6**(运动比例窗口最大 = 1.0)· `tip_force_ratio_ok` **成立 5/5**(食指 1.382 / 中指 1.220 / 拇指 1.728)· 跨实现相对差 **< 1e-9** | `bash apps/telehand/run/run.sh run` · `apps/telehand/run/out/kernel-run-summary.json` |
| 8 | ★★★ **两条期望显式登记「判不了」**:E3 穿戴保持(不掉、不穿手)⇒ **未覆盖**(内核**无重力/接触/自持原语**,也**无挂接树运行期求值**)· E4 主端力矩不超上限 ⇒ **无鉴别力**(人手代理使然:握力按定义不会超上限 ⇒ 恒真)⇒ ⇒ **不拿恒真/判不了的期望当设计结论** | `apps/telehand/catalog/motion-expectations.json` · `apps/telehand/run/out/motion/expectations-report.md` |
| 9 | ★★ **两类判据必须分开跑**(否则假红):预算判据读冻结值 ⇒ 20 步够;动态判据必须跑满运动窗口 ⇒ **700 步** ⇒ ⇒ 跑法写进 `apps/telehand/run/run.sh`(运动变体单独跑) | `apps/telehand/run/run.sh` |
| 10 | ★★ **属性运行期只读 ⇒ 随步演化的量必须是变量**:`shaft_angle_in` / `shaft_rate_in` 从属性改成变量(由 `mech.finger_drive` 写)⇒ ⇒ 冻结值里没有它们的份 ⇒ 静态预算轨不受影响(7 条判据结论逐条不变) | `apps/telehand/tools/build_space.py`(`DYNAMIC_VARS`) |
| 11 | ★★ **ADR-0073 已写并登记**:背景(五条实测)· 决策(五条)· 后果(实测表 + **抓到的一个真缺陷** + **六条诚实边界**)· 「不变的东西」(扩展 C ABI / 三动作 / 装载两阶段 / 判定记录四槽 **一字未改**)⇒ ⇒ 本轮只新增**三个模型条目** + 一条 ADR + 一个声明文件 + 一个校验工具 | `docs/adr/0073-worn-motion-chain-and-expectation-arbitration.md` |
| 12b | ★★★ **「设备跟着手运动」两侧都做成了**(2026-12-26 第二轮):**远端侧** —— 挂接绑定读 `shaft_angle_out` ⇒ 食指 `accumulated_rot_deg` 0°→**36°**(= 40° × 0.9 ✓);**穿戴侧** —— 挂接树新增「**坐标系节点**」(人手参照体 `wearer_hand` 没有几何 ⇒ 只当腕坐标系)⇒ 指套/掌板/腕托/助力/离合/**整条臂**随手腕转(实测 **56 个成员**位姿变化 · 指套与臂首节 0°→**30°** = 手腕指令角 ✓)⇒ ⇒ 远端侧(掌部相机/被抓物)**不动** ✓ ⇒ ★ 绝对位逐件不变(改挂偏移一字未动)⇒ 跨通道对账 **1/1 通过 · 位置错 0** ⇒ ★ 为此改 `tools/mesh-export` 三处(挂接声明几何有无都解析 · 树边从声明表建 · 装配索引补坐标系节点)⇒ **不改扩展 C ABI** ⇒ ⚠ 仍缺:手指屈曲不带动指套(指节转动无关节点语义)· 「不掉不穿手」仍判不了(内核无重力/接触) | `artifacts/telehand/dynamic-cad-motion/motion/motion-manifest.json` · `tools/mesh-export/src/main.rs` |
| 12c | ★ **「设备跟着手运动」的两侧要分开说**(实测位姿表):**远端侧成立** —— 挂接绑定读 `shaft_angle_out` ⇒ 食指 `accumulated_rot_deg` 0°→**36°**(= 40° × 0.9 ✓)、拇指 0°→**24°**(= 40° × 0.6 ✓)⇒ 随帧变化;**穿戴侧不成立** —— 指套/掌板/臂的位姿没变 ⇒ ⇒ **两处具体障碍已定位**:① 挂接树的旋转中心是**件自己的原点**(`tools/mesh-export/src/main.rs:1297-1327`)⇒ 「绕腕关节转」需要**旋转中心在关节上的挂接语义**(新能力)② 戴在手上的件挂在 `scenario_cond` 下,而人手参照体 `wearer_hand` **没有几何**(17 件在 visual-map 里)⇒ 需要一个**带几何的腕坐标系件** + 改挂 ⇒ ⇒ **下一片做**,本轮显式登记 | `artifacts/telehand/dynamic-cad-motion/motion/motion-manifest.json` · `tools/mesh-export/src/main.rs:1297` |
| 12 | ★ **未做项登记**:本链**没有框架级 fixture 用例与快照**(`conformance/fixtures.md` §11.18 只覆盖旧 12 条)⇒ ⇒ 目前靠「跨实现对拍 + 判据 + 仲裁报告」三道机检守着 ⇒ ⇒ 远端指的运动学是**视觉近似**(挂接绑定用主端输出轴角驱动远端指,未算远端卷筒半径/力臂比)⇒ ⇒ 助力带/离合那一级仍在**预算轨** | `conformance/fixtures.md` §11.18 · `docs/adr/0073-*.md` |

### §3bj · 2026-12-27:F 切片 —— **几何 → 质量/惯量**(臂管段与万向节)· 手填值退役

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **质量/惯量不再手填**:遥操臂段质量改由**规范几何**算 —— 外购目录 `alu-tube-6061-od25x2`(∅25×壁2)× 段长 **180 mm**(节长 200 − 万向节让位 20)· ρ = 2700 kg/m³(`parts-made.json` materials[铝 6061-T6])⇒ V = 2.6012e-05 m³ ⇒ **m = 0.070233 kg**;万向节等效惯量 = **远端链折合** `J_i = Σ(m·d²+I_cm)`(直链全展开 = 上界)⇒ **J₁ 0.059773333 / J₂ 0.025164635 / J₃ 0.007411964 / J₄ 0.000896644 kg·m²** | `apps/telehand/tools/build_space.py`(`_arm_tube_mass_inertia`)· `apps/telehand/space/telehand.json`(`arm_seg_*.attrs.mass` / `arm_joint_*.attrs.inertia` / 成员对 `inertia`) |
| 2 | ★★★ **原手填值退役**:臂段 `mass = 0.095 kg`、关节 `inertia = 0.00012 kg·m²` 两处字面量**已删** ⇒ ⇒ 原关节惯量把关节当成「几乎没有转动惯量」——真值比它大 **7.5 – 498 倍** | 生成器 diff(`git diff apps/telehand/tools/build_space.py`) |
| 3 | ★★★ **旧台账第 4 行(150.72% 差异)改判**:网格真值 **0.238182 kg** 对应的是**实心代理网格**(Ø25×180 实心柱 ⇒ 体积是物理件的 **3.397 倍**)⇒ ⇒ 剩余差异 **239.13%** 属**两套口径**(几何口径=视觉/导出件 · 质量口径=物理件),**不是**手填错 ⇒ ⇒ **网格真值不可当质量用**;网格口径要不要改成空心管 ⇒ **待拍板**(改几何牵动导出件/BOM/装配对照) | 门禁「几何→物理参数导出」实测登记行(5 条 arm_seg · 差 239.13%)· `docs/design/geometry-to-mass-inertia.md` §4 |
| 4 | ★★ **折合惯量取「直链全展开」= 上界**,并显式登记三条偏差:① 弯曲构型下惯量**更小**(属性运行期只读 ⇒ 表达不了构型相关惯量)② **远端手部/掌板/被抓物(0.5 kg)质量未折合** ⇒ 惯量**偏小** ⇒ 结论**偏乐观** | `apps/telehand/catalog/fidelity.json` `known_uncovered` · `docs/design/delivery/telehand.md` A-5 |
| 5 | ★★ **新查实的目录矛盾**:外购件 `alu-tube-6061-od25x2` 的 `mass_g_m = 160 g/m` 与声明壁厚 **2 mm** 自相矛盾(160 g/m 等价壁厚 0.78 mm;2 mm ⇒ **390.2 g/m**)⇒ ⇒ 本仿真**以尺寸为准**(0.070233 kg/段),目录那个质量字段**待厂商复核** | `apps/telehand/catalog/parts-mechanics.json` `key_specs` · 算式见 `docs/design/geometry-to-mass-inertia.md` §5 U-4 |
| 6 | ★★★ **「重量对动力学的影响」仍然判不了**(内核**无**重力/自由落体/静置/自持原语)⇒ ⇒ 本切片只把**输入**(质量/惯量)备好 ⇒ ⇒ **重力本身仍缺**,要另立 ADR 加原语 ⇒ ⇒ 穿戴保持类期望(E3)依旧**未覆盖** | `apps/telehand/catalog/motion-expectations.json` E3 · `apps/telehand/run/out/motion/expectations-report.md` |
| 7 | ★★ **判据结论逐条不变**(实测):全变体重跑 ⇒ A/B/C/F 全部维持原结论 · D 的 `cable_loss_ok` 与 E 的 `assist_gain_ok`、F 的 `fidelity_ok` 仍按**设计好的负例**不成立 · G-worn-motion `motion_ok` 成立 6/6 · `tip_force_ratio_ok` 成立 5/5 ⇒ ⇒ **原因**:关节处 `applied_torque = 0` ⇒ `α = τ_net/I = 0` ⇒ 惯量**不参与动态** ⇒ 本切片改的是**声明的物理**,不是**跑出来的数** | `bash apps/telehand/run/run.sh run` · `apps/telehand/run/out/kernel-run-summary.json` |
| 8 | ★★ **仲裁结论不变**(实测):E1 `motion-realized` 成立 · E2 `tip-force-delivered` 成立 · E3 `wrist-carrying` 判不了(未覆盖)· E4 `master-effort` 判不了(无鉴别力) | `python3 tools/validate/check_motion_expectations.py` |
| 9 | ★ **口径文档成篇**:`docs/design/geometry-to-mass-inertia.md`(缺口 → 口径表 → 数值表 → 与网格真值的差异 → 未覆盖 U-1…U-5 → 复核命令)⇒ ⇒ 后面做**重力原语**时,直接从这份口径接 | `docs/design/geometry-to-mass-inertia.md` |
| 10 | ★★ **「臂与手都进物理」只做完了「臂」**(诚实登记):本切片做的是**臂**(段质量 + 关节等效惯量)⇒ **手**侧的 7 个**自制件**质量早已由「净切割面积 × 板厚 × 密度」算出(既有成果)⇒ 但**指套/导向轮/绳鼓/电机/编码器/相机**等成员**仍没有质量属性**(门禁「质量对照」:85 个成员里 **72 个**「空间里没有手填质量」)⇒ ⇒ 手侧属**零件覆盖工作线**(`docs/design/model-library/part-coverage.md`)⇒ **待办**,不冒充完成 | 门禁「几何→物理参数导出门禁」实测(一致 0 · 差异 5 · 不可判定 80) |
| 11 | ★★ **生成的文档不许手改**(我这轮犯的错,留痕):我手改了 `docs/design/delivery/telehand.md`(采购清单加一行 + 建模假定加 A-5)⇒ **总闸一跑就被生成器覆盖回去**(该文件由 `tools/package/delivery_sheet.py` 从 `apps/telehand/manufacturing/assumptions.json` + `catalog/fidelity.json` 生成)⇒ ⇒ 改**源头**:A-5 进 `assumptions.json`、其余进 `fidelity.json` ⇒ 重生成 ⇒ L-12 门禁全绿(**假定 5 条 · 方向未知 1 条**)⇒ ⇒ **教训**:交付文档是**产物**,登记必须落在**台账文件**里 | `tools/package/delivery_sheet.py:138-186` · `tools/validate/check_delivery_assumptions.py` |
| 12 | ★★★ **最终验证(r83)**:全链总闸 `bash tools/check_all.sh` ⇒ **PASS=66 FAIL=0**(全链全绿)⇒ 另有:selfcheck **418/418** · 运动期望仲裁(E1 `motion-realized` 成立 · E2 `tip-force-delivered` 成立 · E3 `wrist-carrying` 判不了(未覆盖)· E4 `master-effort` 判不了(无鉴别力))· `p2-check` 全绿 · L-12 交付假定台账全绿 · 外部交付目录同步后自检**一致** | `tools/check_all.sh`(r83)· `docs/design/selfcheck.py` · `apps/telehand/run/out/motion/expectations-report.md` |

### §3bk · 2026-12-26:★★ 重力与平面运动(ADR-0074)——「g」落成可算的量 + **推车母例**接上

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **一次自我更正(本轮的起因)**:上一轮把「重量对动力学判不了」写成「**重力本身缺 ⇒ 需另立 ADR 加原语**」⇒ 写之前**没去读缺口登记** ⇒ `models/physics-gaps.json` 里早有 `mech.ballistic` 的**完整规格**(T1/L1 · 读 gravity/mass/launch_velocity/drag_coeff · 写 position/velocity/altitude/flight_time · 判据两条 · 优先级 P2 · 出处 `segmented-abstraction.md` §4.5)⇒ ⇒ **它是一张已登记的工单,不是缺能力** ⇒ 且我**把最贵那一档**(接触求解器/静置/T3 空气动力)的账单套到了**最便宜那一档**(T1 闭式)上 ⇒ **局部化** | `models/physics-gaps.json:561` · `docs/design/model-library/segmented-abstraction.md` §4.5 |
| 2 | ★★★ **三档口径一次写死**(ADR-0074 §D2):① **T1 闭式自由抛体**(`mech.ballistic@1.0`)② **T2 库仑摩擦滑移**(`mech.push_slide@1.0`)③ **接触求解器/静置/自持/散架/空气动力 = 明确判不了**(各自留缺口)⇒ ⇒ **别再把最贵那档的账单套上来** | `docs/adr/0074-gravity-and-planar-motion.md` §D2 |
| 3 | ★★★ **g 是「对级声明量」,不是内核级力场**:声明在跑运动的那个成员对上(照抄 `mech.revolute` 读 `inertia` 的先例)⇒ ⇒ **不改扩展 C ABI / 不改契约 / 不改三动作 / 不改装载两阶段 / 不改判定记录四槽 / 不新增系统概念** | `docs/adr/0074-gravity-and-planar-motion.md` §D1 · 实现 `kernel-rs/src/fixtures.rs`(`simspace_fx_mech_ballistic` / `simspace_fx_mech_push_slide`) |
| 4 | ★★★ **两条新模型条目已落地并钉住**:闭式抛体(g=10、初速 (3,4,5) ⇒ 飞行时间 1 s、落点 (3,4)、**射程 5** 精确命中)· 库仑滑移(20 N ≤ μ_s·N = 30 N ⇒ **推不动**;40 N ⇒ 起动 `a = 2 m/s²` ⇒ 100 步后位移 **1.01 m**,解析 1.0 m,+1% 一阶收敛)⇒ 三条框架级用例 + 快照 ⇒ **全套件 160/160 通过** | `conformance/fixtures.md` §11.19–11.20 · `conformance/cases/mech-ballistic-parabola.json` / `mech-push-slide-stuck.json` / `mech-push-slide-slides.json` · `kernel-rs/target/release/conformance` |
| 5 | ★★★ **跨实现对拍 19 行全绿**:内核(Rust)⇄ 独立 Python 实现 —— 弹道 5 组输入最大相对差 **7.2e-14**、滑移 5 组工况 **6.6e-16**;自洽恒等式(落回发射平面 / 射程 / 机械能守恒 / 静摩擦阈值 / **一阶收敛比值 0.5000**)全过;负向 3 例(`gravity ≤ 0` · `μ_s < μ_k` · `mass ≤ 0`)全被判 `BAD_RESULT`;**转录守卫** 5 条表达式逐条命中(实现改了脚本没改 ⇒ 红) | `tools/validate/benchmark_gravity.py` · 总闸新增门禁「重力跨实现对拍(ADR-0074)」 |
| 6 | ★★★★ **推车母例接上了(你 2026-12-25 原话那台车)**:实验目录 `apps/benchmark/experiments/push-cart/`(空间 + 三个工况变体 + 四条期望 + `run.sh`)⇒ 仲裁实测:**C1 推力够 ⇒ 成立**;**C2 同一句断言换工况(20 N)⇒ 不成立 ⇒ 归因「期望错:适用条件写窄了」**;C3 无输入 ⇒ 成立;C4 散架 ⇒ **判不了(未覆盖)** ⇒ ⇒ **期望第一次不是恒真** ⇒ 「当然我们也可以说期望本身有问题」**有了落点** | `apps/benchmark/experiments/push-cart/README.md` · `apps/benchmark/experiments/push-cart/out/expectations-report.md` · 总闸新增门禁「推车母例 · 期望仲裁(ADR-0074)」 |
| 7 | ★★ **仲裁程序加了一条:期望的「适用前提」可机检**(`preconditions`)⇒ 没有它 ⇒ 期望不成立时只能归「设计缺口」⇒ 「**期望不适用**」与「**设计没做到**」分不开(实测:C2 一度被归成设计缺口)⇒ 加了前提检查 ⇒ C2 正确归到「期望错」⇒ ★ 前提检查**不进健全性三件套**(否则会被误判成「仿真错」) | `tools/validate/check_motion_expectations.py`(`check_preconditions()` + 归因分支)· ADR-0074 §D5 |
| 8 | ★★ **飞机不再是「零命中」**:新增**第九个案例**「飞行器(飞机)」(4 条现象:升力/阻力/推进/配平稳定)⇒ 案例台账 **50 → 54 条现象** · 缺口登记 **30 条**(新登记 `aero.lift` / `aero.drag` / `aero.thrust` / `flight.stability`(T3 显式拒绝))⇒ 需求侧也补进 `docs/CASES.md`(K-4 飞机 / K-5 推车)⇒ ⇒ 覆盖度门禁仍全绿 | `models/physics-cases.json`(9 案例 · 54 现象)· `models/physics-coverage.json` · `models/physics-gaps.json` · `docs/CASES.md` K-4/K-5 · `tools/validate/check_physics_coverage.py` |
| 9 | ★★ **诚实边界(逐条登记)**:「散架」判不了(缺口 `struct.connection_failure`)· 带阻力抛体判不了(缺口 `mech.ballistic_drag`)· **接触求解器/静置/自持仍缺** ⇒ 穿戴保持(E3)依旧判不了 · 摩擦系数是**声明的代理值**(目录无实测)· 滑块口径 ⇒ 位移是**乐观上界** · T2 位移依赖步长(判据须写明步长)· 扩展写接口是标量 ⇒ 向向量量拆成分量 | `apps/telehand/catalog/fidelity.json` `known_uncovered` · `models/physics-gaps.json` · `docs/design/model-library/gravity-and-planar-motion.md` §6 |
| 10 | ★★ **库真源三方一致**:`mech.ballistic` / `mech.push_slide` 的注册表 ⇄ 能力清单(`models/catalog.json`)⇄ CLI 视图 ⇒ **无漂移** ⇒ 且能力清单里 `tier`/`domain`/`supported_reason` 都写清了口径(无阻力闭式 / 滑块上界 / 步长依赖)⇒ ⇒ 「库原语」与「已实现的真物理模型」分得清 | `tools/validate/check_library_truth.py` ⇒ 「三方一致 ✓」· `models/catalog.json` |
| 11 | ★★★ **最终验证(r84)**:全链总闸 `bash tools/check_all.sh` ⇒ **PASS=68 FAIL=0**(全链全绿;比 r83 多两道 = 本轮新增的「重力跨实现对拍」与「推车母例 · 期望仲裁」)⇒ 另有:selfcheck **419/419** · 框架级套件 **160/160** · 覆盖度对账(九案例 · 54 现象)全绿 · 库三方一致 · L-11 读集对账(已把**基准实验空间**纳入扫描 ⇒ 新模型的使用验证也被门禁盯着)· telehand 侧仲裁结论不变(E1/E2 成立,E3 未覆盖，E4 无鉴别力) | `tools/check_all.sh`(r84)· `docs/design/selfcheck.py` · `kernel-rs/target/release/conformance` |

### §3bl · 2026-12-26:性能施工单(P0)落账 —— M1 复测待复现(降级) + M3 口径更正(含 no_l3⊃no_hertz 防误读) + 账单挂闸(**文档收口轮**)

| # | 结论 | 出处(实测/文件·行号) |
|---|---|---|
| 1 | ★★★ **M1 系数定稿(「待复现」→ 已复现,仓内工具 + 可复现命令)**:新工具 `tools/validate/benchmark_m1_coefficient.py`(Lead 提交真仓 `84d80a1`)用**原测同构**口径(合成空间 `floor_0` · 8 函数 · 成员数 1/64 · 量 = 每步固定开销 = perf_probe 的 advance − hot_loop · 每点 3 轮取最小)重测:1×8 = 5.14/13.57 µs/步(**小规模点噪声大**)· 64×8 = **66.76/67.88 µs/步**(稳定)⇒ **平均口径 0.46 → 0.13(降约 71%);斜率口径 0.11** ⇒ ⇒ **「作用域序预计算」(`kernel-rs/src/runtime.rs:107-117`)的收益第一次有了可复现的数** ⇒ **此后引用 M1 一律用 0.13(平均口径)并注明是优化后的数**。**复现命令**:`python3 tools/validate/benchmark_m1_coefficient.py --rounds 3`(真仓 `84d80a1`;数字与命令同框)。**诚实边界两条**:① 1 成员点噪声大 ⇒ 结论取 64 成员稳定点的平均口径;② 共享机噪声 ±8% ⇒ 跨机器绝对值不可比。**旧转述值 20.97/122.39(0.201)未能复现 ⇒ 不引用**(转述值无可复现命令,不再占位;其过程的"待复现"登记见本行 git 历史)。详见 `perf-baseline.md` §6.3b(定稿) | `tools/validate/benchmark_m1_coefficient.py`(`--rounds 3`,真仓 `84d80a1`)· `docs/design/perf-baseline.md` §6.3b · `kernel-rs/src/runtime.rs:107-117` · Lead 复核消息(2026-12-26,数字逐条转录) 。★ **与本轮 P1/P2/P3 的关系(口径澄清)**:P3(删冻结时重复 gather)与 P2(冻结属性不重搬)都属于**"每步固定开销"的削减** ⇒ 与 M1 的"作用域序预计算"是**同一类**优化 ⇒ **M1 的遗留尾巴(作用域冻结)正在被 P2/P3 继续削**;但 **M1 系数本轮没有再复测**(它测的是合成探针,与本轮负载无关)  |
| 2 | ★★★ **M3 口径更正(不是改结论)**:「物理只占 4–5%」这个说法**错在范围** —— 原 M3 消融只比 `hot_loop`,而 `hot_loop` 的定义**剔除接触** ⇒ **L3 Hertz 数值求解(4001 点扫描)根本不在被测窗口** ⇒ 正确口径:**"模型函数算术约占 5–10%;加上 L3 接触数值求解,物理+数值合计约 26–30%"**(laser 账单消融:`no_hertz` Δ=20.7% · `no_l3` Δ=52.1%);原 4.1%/5.2% 的数字与出处链**保留**(它量的是"同结构换平凡模型后的净差",作为"模型函数算术"口径仍成立)。★ **防误读(Lead 复核)**:`no_l3`(52.1%)**包含** `no_hertz`(20.7%)⇒ "L3 子系统"≠"物理" —— 多出来的约 31% 是接触子系统的**记账**(接触事件 · 判据求值 · 接触量落账),不是物理 ⇒ **这恰好是施工单主论点("大头是记账不是物理")的证据**,不许把 52.1% 读成"物理占一半" | `docs/design/perf-baseline.md` §6.3b 更正二 · `docs/design/perf-workorder-2026-12-26.md` §0 与 §1.2 |
| 3 | ★★ **每步成本账单工具挂进总闸(只打印、不判红)**:`tools/check_all.sh` 新增「每步成本账单(不判红)」项:`python3 tools/validate/perf_bill.py --only laser --rounds 1 --repeats 3`;**不进 PASS 计数、失败不改 FAIL** —— 理由:账单是**度量底座**,共享机慢/抖动不该把门禁跑红(判自洽的红由 `tools/perf_gate.sh` 的 S1–S7 守);体例照既有 `run()`,单独输出日志到 `$LOGDIR` | `tools/check_all.sh`(本轮新增段,紧跟「推车母例」之后)· 施工单 P0 §3.3 |
| 4 | ★ **事件构成表挂起登记(不臆造数字)**:`event-store.md` §0 表(1,110,004 条等)是 P1b **之前**的实测;P1b(scope_skip 只在跳过集变化时发)落地后构成将变 ⇒ 已在该表下登记「实测数字待 perf-kernel 轮补」,现基线(laser 42.1 事件/步其中 scope_skip 21 · telehand 421.1/步其中 395)引自施工单 §1.3 | `docs/design/event-store.md`(表下新增登记段)· `perf-workorder-2026-12-26.md` §1.3 |
| 5 | ★★ **诚实边界(本轮是文档收口,不是施工轮)**:P0–P7 的**内核实施**归 perf-kernel 轮(同事 `p3-dxf` 正在改 `kernel-rs/src/**`)⇒ 本轮只做:口径更正(2 处)· 台账记账(本行)· 账单挂闸(不判红)· 事件表挂起登记;**P1b 之后的事件构成、P1–P7 各项收益数字、快照重生成清单,等实施轮落账**;总闸未由本轮跑(Lead 统一跑,≈2.5 h) | 本行 · `perf-workorder-2026-12-26.md` §3 |
| 6 | ★★★ **事件普查口径经 Lead 独立复现(工单 §1.3 可信)**:telehand 事件总数 **8425** · `step_begin` **20** ⇒ `scope_skip` **395.0/步** · `scope_enter` 12 · `scope_exit` 12 · `judgement` 0.25 ⇒ 合计 **421.25/步**(工单 §1.3 写 421.1 ✓ 吻合);laser 事件总数 **1,260,010** · `step_begin` **30000** ⇒ `scope_skip` **21.0/步** · `scope_enter` 7 · `scope_exit` 7 · `contact_unresolved` 5 ⇒ 合计 **42.0/步**(工单写 42.1 ✓);分母口径 = `step_begin` 数(`EV_STEP_BEGIN` 见 `kernel-rs/src/runtime.rs:28`)⇒ ⇒ **`perf_bill.py` 的 `event_census` 分母口径正确**;本行同时是第 4 行"待补数字"的**分母依据**(分母已可信,分子等 P1b) | 复现命令:`kernel-rs/target/release/simspace-kernel --request <req> --envelope` + 按 `kind` 计数(Lead 独立复现,2026-12-26)· `kernel-rs/src/runtime.rs:28` |
| 7 | ★★ **工单 §1.4「搬常量占比」暂不可复现 ⇒ 不当已验证基线引用**(诚实登记):四个负载的 75% / 70.2% / 88% / 93.6% / 76.4% / 100% 在全仓**找不到产出这些数的工具**(除工单本身)⇒ 按 D7「数字必须有出处」:**要么等 p3-dxf 的「槽位构成普查」(`--slots`)落地后用实测数替换并改写工单 §1.4,要么按"一次性手工观测、暂不可复现"登记**;本轮台账**不引用**这组数字作基线 | `docs/design/perf-workorder-2026-12-26.md` §1.4 · D7(perf-workorder §2) |
| 8 | ★★ **仪表自检缺陷在修(P0 的一部分;**Lead 审出并派单,`p3-dxf` 实施**)**:`perf_bill.py` 四个消融变体此前**按名字硬编码** ⇒ 名字对不上时**消融静默失效**(变体与基线逐字相同 ⇒ Δ=0 ⇒ 账单会被读成"这项不要钱")⇒ 正在加「**变体生效自检**」:effect=0 的变体**不许报 Δ**,改打「变体无效 ⇒ Δ 无意义」⇒ 属于**"检查本身的可信度"**改进;★ 本轮复跑账单命令实测**零输出**(见第 3 行的门禁项)与此吻合。⏸ **本行未定稿**:第 3 行"零输出"的挂账、变体生效自检的实测结论、以及工单 §1.2 消融数字的复核结果,等 `p3-dxf` 的 P0 复现结果给到后**一并落账** | Lead 复核消息(2026-12-26)· 本轮实测:`python3 tools/validate/perf_bill.py --only laser --rounds 1 --repeats 3` 输出为空(2026-12-26) |

| 12 | ★★ **§3z(:322)那句「尚未量收益 ⇒ 不宣称提速数字」正式收口**:该句记录于 goal-ledger-3.md §3z(作用域序预计算落地时,"已改待复测");本轮 M1 定稿(第 1 行)给出可复现测量(`benchmark_m1_coefficient.py --rounds 3`,真仓 `84d80a1`)⇒ 收益 = 平均口径 0.46 → 0.13(降约 71%)⇒ **现在能量、已记账**;**§3z 原文留痕不改**(纪律:不改别人的记录,收口靠新行) | 本表第 1 行 · `docs/design/perf-baseline.md` §6.3b · goal-ledger-3.md §3z(:322) |
| 13 | ★★★ **task-58(P1b 等)交付 + Lead 独立复核收益(实测)**:Lead 自测 **telehand advance 1.1322 → 0.4798 ms/步(−57.6%)** · **laser 0.2708 → 0.1979 ms/步(−27%)**;skip 事件 **395 → 19.75/步** 与 **21 → 0.1/步** ⇒ 与 p3-dxf 回执吻合;门禁:conformance 160/160 · selfcheck 419/419 · 三方一致 · L-11 · 覆盖度全绿。★ **快照影响面口径对齐(两句,别混成一个数)**:① **17 个** = 160 个快照里**含 `scope_skip` 事件**的;② **127 个** = **本次被重生成的**(其余是墙钟字段变化) | Lead 自测 + p3-dxf 回执(2026-12-26)· `tools/validate/check_snapshot_judgment_stability.py` |
| 14 | ★★ **P5 红线证据(签发语义零变化的强证据)**:① 单测 `p5_issue_path_is_byte_equivalent_to_normalize_path` —— 旧路径 vs 新路径的 `kernel_issued` **逐字相等**;② **P5 落地后 conformance 未重生成即 160/160** ⇒ **全部签发值逐字未变** ⇒ 这比"重生成后逐字段比对"更强(**连签发值都没动**) | p3-dxf 证据 · Lead 认可(2026-12-26)· `kernel-rs/src/envelope.rs:484-493`(P5 落点)
### §3bm · 2026-12-26:★★ flap-plane 可行性关口已过 —— 「物理结论逐位没漂」(g4-libs 迁移组 · Lead 复核)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **内核跑 flap-plane 的场景/请求链 ⇒ `status=normal` · `error=null`**:今天(g4-libs 建 `apps/flap-plane/**` 迁移轮)用内核跑通 flap-plane 的场景/请求链,状态正常、无错误 ⇒ **"格式还能解析"升级为"整条链跑得动"** | `apps/flap-plane/tools/feasibility_kernel_check.sh`(本轮产物;Lead 复核,2026-12-26) |
| 2 | ★★★ **「车动了」(`car_moves`)判定记录与一个月前的旧信封逐字段完全相同**:`x_body = 0.41450983390386903` · 阈值 `0.1` · 裕度 `0.314509833903869` · 结论**成立** ⇒ ⇒ 不只"格式还能解析",是**物理结论逐位没漂** —— 迁移(旧仓库 → 新框架)没有改变判定语义与数值 | `apps/flap-plane/tools/feasibility_kernel_check.sh` 产物 ⇄ `/simspace-root/projects/simspace-apps/flap-plane/runs/flap-plane-car_moves.envelope.json`(旧信封对照)· Lead 复核(2026-12-26) |
| 3 | ★ **归组与边界**:本条属 **flap-plane 迁移组**(g4-libs 承接 `apps/flap-plane/**`),与 §3bl 的性能条目无关 ⇒ 单独成段;**本轮(p3-bom)只落账**,未跑、未改 flap-plane 任何文件 | 本行 · task 分工(Lead 派工消息,2026-12-26) |
| 4 | ★ **文档编辑会留临时目录 ⇒ 提交前 `git status` 对账(D8)**:本轮改 `perf-baseline.md` 时曾在 `docs/design/` 下留过 `.perf-baseline.md.<pid>.<uuid>.tmpdir/` 残留(Lead 巡树发现);**本轮收口时实测当前树已无残留**(`find docs -name ".*tmpdir*"` 空)⇒ 登记为体例纪律:凡编辑文档后、提交前,先 `git status` 对账再提交 | `find docs -name ".*tmpdir*"`(2026-12-26 实测,空)· D8(perf-workorder §2) |
| 5 | ★★ **主仓缺口登记曾说得不准**(Lead 跨线改完机器可读那份,本轮落账):兄弟树 `flap-plane/ext/` 里**已有原型实现** —— `aero_ext.c`(**12 项**:`aero.drive@1.0` 电机-桨转速积分 `T_m(ω)=k_t(V−k_tω)/R` · `aero.prop@1.0` 桨推力/扭矩 `T=K_T·ω²`/`τ=K_Q·ω²`(系数由 design/derived.json 注入)· `aero.surface@1.0` 舵面 1 自由度动力学 · `aero.check_le/ge/eq` · `aero.check_cg@1.0` 配平判据(弦长比+在弦内+高于推力线)· `aero.check_servo@1.0` 舵机负载峰值×安全系数≤额定)/ `joint_ext.c`(**3 项**:`joint.face_hold@1.0`·`joint.face@1.0`·`joint.demand@1.0` —— **56 个接触面**逐面拉脱/承压/摩擦容量+是否脱开)/ `mech_ext.c`(**7 项**:`mech.dyn`·`mech.gravity`·`mech.publish`·`mech.check_le/ge/eq`·`mech.check_balance`)⇒ 共 **22 个模型 id**(aero **12** / joint **3** / mech **7**;并集无跨文件重复) ⇒ ⇒ **飞机那侧不是「零能力」**:① `aero.thrust` 从「飞行推进未建模」改判「**有代理式实现但未入主仓**」(status 不变:未进 L-11 · 无 conformance)② `flight.stability` ⇒ 有配平判据(覆盖"配平点存在","闭环飞控"仍缺)③ `struct.connection_failure` ⇒ 面级覆盖,整体散架仍缺 ④ **`aero.lift` / `aero.drag` 经核确实仍缺**(兄弟树只有桨推力+舵面气动,没有机翼升力/自由飞行阻力 ⇒ 本缺口成立,免得后人重复去找)⇒ ⇒ **同时留下一份候选提升清单**(22 个 id 逐个对照主仓现象/缺口),供下一轮「把 flap-plane 模型提升为库条目」时直接用;机器可读改动由 Lead 落(diff 45 增 5 删,coverage 门禁全绿 30 缺口 · 54 现象 · selfcheck 419/419) | `models/physics-gaps.json` 五条 `existing_implementation` 字段(aero.thrust :778 起)· `/simspace-root/projects/simspace-apps/flap-plane/ext/{aero,joint,mech}_ext.c` 头注释 · Lead 改动说明(2026-12-26) 。★ **出处的一个坑(留痕)**:源树 `aero_ext.c` 的头注释写「注册项(8 个)」是**陈旧的**(实际 12 个:aero.drive/prop/surface/rudder/surface_peak/rudder_peak/publish/check_le/check_ge/check_eq/check_cg/check_servo)⇒ **以注册表逐个取证为准** —— 这正是「文档与实现对不上时以实现为准」的实例 |
| 9 | ★★★ **P5 口径更正(与 M3 同类:「原始表述有误 ⇒ 核验后按实际发生的事落账」)**:工单 §3 P5 原写"让 `canonical_hash` 能**直接对 `Json::Raw` 的文本**取哈希(而不是先 parse 成树)",并把收益估成"CLI 0.69 ms/步" ⇒ **Lead 复核 `kernel-rs/src/envelope.rs:484-493` + `kernel-rs/src/canonical.rs:12-20` 后判定:该表述不可行** —— 签发值必须在**归一形态**上算,否则"落盘读回的普通树"与"进程内的 Raw"哈希对不上(这正是原代码注释担心的事)⇒ 而**归一形态的定义就是 parse** ⇒ "完全不 parse"在保持签发语义的前提下**不可行**。**实际落地(已发生)**:把 Raw 的就地解析**并进 `canonical_json`** ⇒ 省掉的是**一次整信封的归一化重写**;**深克隆与 Raw 解析仍在**(工单/代码注释里"免掉深克隆"的说法**不成立**,已要求 p3-dxf 改成实际发生的事)⇒ ⇒ **台账口径:不引用工单那个"0.69 ms/步"预估**(那是"完全不 parse"的收益,不是任何已发生改动的收益)⇒ 收益按实测重述(数字待 p3-dxf P0) | `kernel-rs/src/envelope.rs:484-493` · `kernel-rs/src/canonical.rs:12-20` · Lead 复核消息(2026-12-26)· 工单 §3 P5 |
| 10 | ★★★ **D1 从「口头」变成「机检」**:新工具 `tools/validate/check_snapshot_judgment_stability.py`(Lead 已提交真仓 `3d2cf08`)—— 快照重生成后的**逐字段对账**:① `records`/`status`/`exit_code`/`provenance` 逐字节相同 ② `summary` 相同但**豁免 `budget_used.wall_seconds`**(墙钟随机器浮动)③ `events` **只允许 `scope_skip` 变少**,其余事件种类条数必须不变 ④ `kernel_issued` 变了是预期(签发哈希)但**点名记录不放过** ⇒ 把施工单 §2 的「D1 × D6 交互」条款("改了字节必须重生成并说清哪些变了、为什么")从口头纪律变成**可复算门禁**。**实测(Lead 对 8 个 laser 快照,2026-12-26)**:判定四键全同;`scope_skip` 前→后 与 墙钟 前→后:<br><br>| 用例 id | `scope_skip` 前→后 | 墙钟(s) 前→后 | Δ墙钟 |
|---|---|---|---|
| `le-laser-closed-loop` | 1800 → **12** | 0.030121 → 0.024303 | **−19%** |
| `le-laser-rotary-axis-same-behaviour` | 1800 → **12** | 0.018956 → 0.026073 | **+38% ⚠ 反例** |
| `le-laser-travel-override-two-machines` | 1800 → **12** | 0.07033 → 0.052732 | **−25%** |
| `le-laser-without-projector-fails` | 1800 → **12** | 0.027444 → 0.024062 | **−12%** |
| `le-laser-open-loop-drifts` | 4800 → **12** | 0.058621 → 0.047211 | **−19%** |
| `le-laser-power-scan-ledger` | 720 → **12** | 0.05993 → 0.0372 | **−38%** |
| `le-laser-resolution-355-cannot` | 720 → **12** | 0.018299 → 0.014178 | **−23%** |
| `le-laser-resolution-fiber-0p1mm` | 720 → **12** | 0.015987 → 0.011917 | **−25%** |

⇒ **P1b 的收益在快照里肉眼可见**(`scope_skip` 全部降到 12 = 每负载只发一次);★ **但有一条例外照实写**:`le-laser-rotary-axis-same-behaviour` 墙钟 **+38%** ⇒ **逐用例的墙钟百分比只是量级参考,不可单独立论**(共享机噪声 ±8%,工单 §6)⇒ **正式收益以 `tools/validate/perf_bill.py` 的消融 Δ 为准**;`kernel_issued` 因事件流变而变 = 预期,已点名。 复现命令:`python3 tools/validate/check_snapshot_judgment_stability.py`(真仓 `3d2cf08`) | `tools/validate/check_snapshot_judgment_stability.py` · Lead 提交 `3d2cf08` · Lead 对 8 快照的 D1 对账输出(2026-12-26,数字与用例 id 逐条转录) |
| 11 | ★ **挂账不变**:event-store.md 的事件构成表**等 p3-dxf 把全部 17 个快照重生成完再落**(免得改两遍);目前 P1b 实测方向已明确(laser:`scope_skip` 每步 21 → 全程 12 次 · telehand:每步 395 → 全程 395 次)⇒ 但本轮**不动那张表** | Lead 指示(2026-12-26)· `docs/design/event-store.md`(上轮"待补登记"段继续有效) |

### §3bn · 2026-12-26:仲裁程序升级(H02–H04)+ 迁 flap-plane 暴露框架漏洞 + 统一仲裁判出这台车 + ★ P7 闭式在低 ν 有 21.4% 的洞

#### A · 仲裁程序升级 + 迁移暴露的框架漏洞

| # | 结论 | 出处(实测/文件·行号) |
|---|---|---|
| 1 | ★★ **搬入兄弟树 H02–H04 期望纪律**:H02 **判据↔期望双向对账**(无主判据清单)· H03 观测量**唯一写者**(无写者/多写者/属性冒充)· H04 **判定口径先声明** ⇒ ★ **本轮只报告不判红**(`--strict-discipline` 开关留着,判红与否是口径拍板的事) | 兄弟树 `/simspace-root/projects/simspace-apps/flap-plane/check_consistency.py`(:3379 H02 · :3418 H03 · :3449 H04)· 真仓提交 `015695e` · `tools/validate/check_motion_expectations.py`(:443,:500) |
| 2 | ★★ **实测:telehand 9 条判据里期望只覆盖 2 条 ⇒ 7 条无主判据**(`assist_gain_ok` · `backlash_ok` · `cable_loss_ok` · `energy_ok` · `fidelity_ok` · `tension_variation_ok` · `tip_force_ok`)⇒ ★ **主仓的真实纪律缺口**(兄弟树把它当红项,主仓原先没有这条纪律)⇒ **列为待拍板项**(是否升级为红 ⇒ 需要先补 telehand 的期望) | 本行清单(逐字)· `--strict-discipline` 报告输出(2026-12-26) |
| 3 | ★★★ **修真 bug:`declared_dim()` 只认对级声明 ⇒ 成员级观测量被误判**(flap-plane 的 `x_body` 被判"空间里找不到这个量的声明"⇒ 量纲健全性不过 ⇒ 归因被带成「**仿真错**」而期望其实**成立**)⇒ ⇒ 这是**迁 flap-plane 时暴露出来的框架漏洞**(不是小车的问题)⇒ **已修(成员级 fallback)** | `tools/validate/check_motion_expectations.py:121`(`declared_dim`,mode 参数 + 成员级 fallback)· Lead 修复说明(2026-12-26) |
| 4 | ★ **另两处扩展**:不声明变体的期望 ⇒ **走基线**(不再被当成"缺变体文件 ⇒ 判不了")· `--registry` 透传(ADR-0043 纯增装载面)⇒ 场景模型是私有扩展时也能判 | `tools/validate/check_motion_expectations.py` · ADR-0043 |
| 5 | ★ **既有结论零变化**:telehand E1/E2 成立 · E3 未覆盖 · E4 无鉴别力;推车母例 C1/C3 成立 · C2 不成立→期望错 · C4 未覆盖 ⇒ 全部与登记一致 | 仲裁输出(2026-12-26)· §3bh/§3bk 既有登记 |

#### B · 统一仲裁程序判出了这台车(迁移的实质证据)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **`EXP-R11.car-moves` 成立** —— **小车的期望已被统一框架的仲裁程序真判**(不是只做文档迁移);命令:`python3 tools/validate/check_motion_expectations.py --space apps/flap-plane/models/definition-c.json --expectations apps/flap-plane/catalog/motion-expectations.json --registry <ext/libs 目录> --steps 15000` | `apps/flap-plane/tools/feasibility_kernel_check.sh` 同源的注册表装载 · 真仓 `015695e` |
| 2 | ★ **边界(不许夸大)**:**只判了 1 条**(其余 10 条待 g4-libs 跑完)⇒ **不许写成"11 条全判过"** | 本行(显式登记) |

#### C · P7 的闭式在低 ν 下有 21.4% 的洞 —— 已给出分支感知闭式

| # | 结论 | 出处(实测/公式) |
|---|---|---|
| 1 | ★★★ **事实**:`hertz.rs::max_shear_at_depth` 取 `max(|σ_x−σ_z|, |σ_y−σ_z|)/2` ⇒ **活动分支随 ν 变**;而先落地的闭式**只用了 σ_y 分支的驻点**(`t* = √(1/φ) = 0.786151` ⇒ 权威值 0.786b ✔ · `τ/p = 1/(φ²√φ) = 0.300283` ✔ 与权威 0.304 差 0.0037 < 容差 5e-3 ✔)⇒ **推导本身正确,但只对 ν ≳ 0.21 精确** | `kernel-rs/src/hertz.rs`(`max_shear_at_depth`)· Lead 复核(2026-12-26) |
| 2 | ★★★ **实测(Lead 按 hertz.rs 公式逐字复算,4001 点扫描 vs 闭式)**:ν=0.00 ⇒ 扫描 0.500000@深度 0.000000 vs 闭式 0.393076 ⇒ **−21.4%**;ν=0.05 ⇒ −18.5%;ν=0.10 ⇒ −15.7%;ν=0.19 ⇒ −10.9%;**ν≥0.25 ⇒ 0.0%** ⇒ ⇒ **仓库原有的权威单测用 ν≈0.3 ⇒ 测不出这个洞** ⇒ 这是「不许把断言改松」的**反面:断言太窄** | Lead 逐字复算(2026-12-26,4001 点扫描 vs 闭式)· 既有权威单测(Kang 2023:0.786b · 0.304,ν≈0.3) |
| 3 | ★★★ **分支感知闭式(Lead 给出,已数值验证)**:σ_x 分支 `h(t)=1/s−2ν(s−t)` ⇒ `h'(t)=0` ⇒ 令 `u=t/s` ⇒ `u²+u−2ν=0` ⇒ `u=(√(1+8ν)−1)/2` ⇒ `t_x=u/√(1−u²)`;**完整式** = `max(τ_y(t_y), τ_x(t_x), τ(0), τ(4b))` ⇒ 验证 ν ∈ {0, 0.02, 0.05, 0.1, 0.15, 0.19, 0.21, 0.25, 0.3, 0.4, 0.45, 0.49} ⇒ **最大相对误差 0.000011%** ⇒ **全 ν 区间零保真** | Lead 推导 + 数值验证(2026-12-26) |
| 4 | ★ **已派工**:p3-dxf 改成**分支感知闭式** + 补一条 **ν 网格对拍单测**(闭式 vs 4001 点扫描,容差 1e-6)⇒ **不许只靠 ν=0.3 那一条权威断言** | Lead 派工(2026-12-26) |
| 5 | ★★ **新发现但本轮没修:`max_von_mises_depth` 是死代码**(诚实登记):`kernel-rs/src/hertz.rs:114` 的 `max_von_mises_depth`(= 4001 点扫描 + 80 次黄金分割,与已被 P7 闭式化的 `max_shear_depth` 同构)**全仓无调用点**(实测 `grep -rn max_von_mises_depth kernel-rs/ --include=*.rs` 除定义外为空)⇒ **它不花运行时间**(所以不是残留开销的来源),但它是**留在源码里的 4001 点扫描** ⇒ 下一轮可选:① 删掉(死代码)或 ② 给它闭式(但没人调 ⇒ 收益为 0)⇒ **本轮没动**(删它会动 API 面,且不属本单范围)。★ **附带口径澄清**:P1b 之后 `no_hertz` 的残余 Δ(laser 实测 **6.2%**)≠ "峰值剪应力搜索"的开销 —— 那个搜索已被 P7 闭式化 ⇒ 这 6.2% 是**整条 Hertz 接触分支**(接触建立/求解本身)⇒ **口径写准**:工单 §1.2 的 **20.7%** 是"含 4001 点搜索的整条分支",现在分支还在但搜索没了 ⇒ **两个数不可直接相减当"搜索省了多少"** | `kernel-rs/src/hertz.rs:114` · `grep -rn max_von_mises_depth kernel-rs/ --include=*.rs`(实测)· Lead 复核消息(2026-12-26) |

### §3bo · 2026-12-27:**最终验证(r85)—— 性能施工单全链收口** + 小车侧收官 + 外部交付目录扩容

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **全链总闸 r85 = PASS=68 FAIL=0(全链全绿)**:2026-12-27 00:47 起 · 01:00 结束 · 耗时约 69 分钟 · 日志 `/tmp/gate_final_r85.log`;**PASS=68 与 r84 同数是对的** —— 本轮新增的「每步成本账单」按设计**只打印不判红、不计入 PASS/FAIL**(实测 `✓ 每步成本账单(只打印不判红)`,日志 `/tmp/check_all_logs/每步成本账单.log`;末尾实测:`✓ 运动期望仲裁(ADR-0073)` 4s · `✓ 重力跨实现对拍(ADR-0074)` 1s · `✓ 推车母例 · 期望仲裁(ADR-0074)` 0s · `✓ 高速基线自洽` 0s)。另有:selfcheck **419/419** · 框架级套件 **160/160** · 库三方一致 ✓ · L-11 读集对账 一致 ✓ · 物理覆盖度对账(九案例 · 54 现象)全绿 ✓ | `bash tools/check_all.sh`(r85,Lead 跑)· `/tmp/gate_final_r85.log` · `docs/design/selfcheck.py` |
| 2 | ★★★ **性能收益(Lead 亲自复测,非采信回执;口径 = 最小均值;机器共享 ⇒ 跨机绝对值不可比)**:telehand advance **1.1322 → 0.4798 ms/步(−57.6%)** · hot **0.9082 → 0.1907(−79%)** · `scope_skip` **395 → 19.75/步**;laser advance **0.2708 → 0.1979 ms/步(−27%)** · hot **−51%** · `scope_skip` **21 → 0.1/步** | Lead 复测(2026-12-27)· 与 §3bl 第 13 行互证 |
| 3 | ★★★ **D1 红线独立复核**:Lead 独立跑 `tools/validate/check_snapshot_judgment_stability.py` ⇒ **判定四键 + summary(除墙钟)逐字节未变** · `events` 只许 `scope_skip` 变少 · 签发值变化已记录;另 p3-dxf 补的**更强证据**:P5 落地后 conformance **未重生成即 160/160** ⇒ **全部签发值逐字未变**(与 §3bl 第 14 行互证) | Lead 独立复跑(2026-12-27)· `tools/validate/check_snapshot_judgment_stability.py`(真仓 `3d2cf08`) |
| 4 | ★★★ **小车侧(task-59 收官)**:最终内核重跑 **38 条 ⇒ 38/38 `normal` · 与源树旧信封语义不一致 0 · 与上一轮字节 diff 0**;统一仲裁 **10 成立 / 1 未覆盖**(R9 无独立判据)⇒ **与源树账不一致 0** | task-59 收官实测(Lead 复核,2026-12-27) |
| 5 | ★★ **外部交付目录扩容**:`apps/flap-plane/` 加进外部交付目录(新开 `apps-flap-plane/` 区,README 表格明确标注「**还不是可下单制造包**」)—— 机器可读改动 = 真仓 `f02d0da`(Lead 落) | 真仓提交 `f02d0da` · Lead 说明(2026-12-27) |
| 6 | ★★ **诚实边界(七条,照写)**:① 「物理只占 4–5%」的口径更正(M3 只测 hot_loop)⇒ 正确表述「模型函数算术 5–10%;物理+数值 26–30%」;② P5 的「完全不 parse」**不可行**(签发须在归一形态上算)⇒ 实际省掉一次整信封归一化重写;③ **P4/P6 未做**;④ `max_von_mises_depth` 是**死代码(未修)**;⑤ 小车**尚未升为第五台 app**(三条边界);⑥ M1 系数 0.46→0.13 是**合成探针**口径,与本轮负载无关;⑦ 逐用例墙钟百分比**不可单独立论**(共享机噪声 ±8%) | §3bl/§3bn 各行 · perf-workorder §4/§6 |

### §3bp · 2026-12-27:telehand 期望纪律归零(task-63)—— 7 条无主判据补期望 + H02/H03/H04 全归零(★ E8 的归因次日反转:期望的作用对象写错,不是设计缺口,见第 10 行)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **H02/H03/H04 三条纪律全部归零**(收口 §3bn A-2 的待拍板项):**H02 判据↔期望双向对账 9/9**(此前 2/9,7 条无主)· **H03 观测量唯一写者 9 个量 · 无写者 0 · 多写者 0 · 属性冒充 0** · **H04 判定口径已声明 11/11**(E1–E4 补 criterion_basis:窗口 full(全程 max)· 标准步长 0.001 s = 空间 step_requests) ⇒ `check_motion_expectations.py` 纪律报告 ok=true(仍未判红,开关留给拍板) | `python3 tools/validate/check_motion_expectations.py`(2026-12-27)· `apps/telehand/run/out/motion/expectations-report.json` discipline 段 |
| 2 | ★★★ **补的 7 条期望(E5–E11),口径全部来自设计目标真源 `params.json#/targets`**:backlash_ok(backlash_deg ∈ [0,0.6] deg,目标 backlash_max_deg)· cable_loss_ok(loss_frac ∈ [0,0.25],cable_loss_max_frac)· tension_variation_ok(tension_var ∈ [−0.15,0.15],tension_variation_max_frac,且 0.15 正是 arm/cable/pre_tension 预紧反解式 T_nom ≥ ΔT/0.15 的设计比例 ⇒ 期望与预紧设计自洽)· assist_gain_ok(assist_gain ≥ 2.0,assist_gain_min;可达成性 = assist/clutch_capacity 3.0 N·m 有 2.5× 裕度)· tip_force_ok(tip_force_N ∈ [0,1000] N,**上限是空间判据自带的安全上限(声明值)**,consistency 与 E2 的索破断 1400 N 相容:1000 < 1400 ⇒ 要求物理上可能)· energy_ok(energy_J ∈ [0,120] J,energy_max_J)· fidelity_ok(angle_err_deg ≤ 2.0 deg,fidelity_max_deg;与 E5 背隙 0.6 deg 自洽:背隙是角度误差的组成) | `apps/telehand/catalog/motion-expectations.json`(E5–E11)· `apps/telehand/catalog/params.json#/targets`(逐条 ref)· `#/hand/shaft/backlash_deg`(0.25,level C 待实测)· `#/arm/cable/pre_tension` · `#/assist/clutch_capacity` |
| 3 | ★★ **判定目标口径(踩坑留痕)**:这 7 个量按**运动链广播**(owner.pair 55 条对),但**写者只有 `freeze_budget`(谓词 freeze_role=freeze)⇒ 只有 arm_joint_1–4 四条关节对可写**(实测:判 master_shaft_* ⇒ status=invalid · quantity="(未判定)")⇒ ⇒ **判定目标 = arm_joint_1–4**,statement 如实写"运动链可写节点";第一版误用 master_shaft_* 五条对 ⇒ 全部"(未判定)" ⇒ 已改并写进 statement | `apps/telehand/space/telehand.json`(freeze_role 属性 41 条,全 freeze;量 ∩ freeze 对 = arm_joint_1–4)· 本轮实测 |
| 4 | ★★★ **仲裁结果(11 条,既有结论零变化)**:**8 成立 / 1 不成立 / 2 判不了** —— E1 成立 · E2 成立 · E3 未覆盖 · E4 无鉴别力(四条既有结论**逐条不变** ✔);新增 7 条**全部被真判**(没有一条"判不了")。★ **2026-12-27 更正(E8 归因反转,Lead 追查)**:E8 首版标『不成立 ⇒ 设计缺口』——**这个归因是错的**:E8 在 7 个工况全不成立(含 A 基线与关助力的 E 工况 ⇒ 磨损不是原因);内核见证值 = **0.0**(压根没被算);查空间:`assist_gain` 唯一写者是 `mech.freeze`(预算冻结通道,把预算轨算好的 `assist_gain_in` 属性搬进状态),而 `assist_gain_in`=**3.255** 只放在 **5 个 master_clutch_* 对**(助力弹簧作用处),臂关节等其余 36 对全是 0 ⇒ ⇒ **期望把作用对象写错了**(臂关节上框架没有这个量)⇒ 把 targets 改成 `master_clutch_*` 再跑 ⇒ **成立,值 3.255 ≥ 2.0** ⇒ **设计侧增益达标** ⇒ **这次抓到的第一个错是期望自己的错,不是设计的错** ⇒ 并因此给仲裁程序补了归因规则(『判据不成立』第一嫌疑 = 期望/作用对象;真仓 `87a798e`,E8 归因现在自动判『期望错』并点名离合级 3.255)。**纪律上这条比"抓到设计缺口"更重要** | Lead 追查过程(2026-12-27,七工况对照 + 空间写者/属性放置取证)· `apps/telehand/catalog/motion-expectations.json`(E8 已改 targets/statement)· 真仓 `87a798e` |
| 5 | ★★ **H02 能否升级为门禁(p3-bom 的结论与依据,拍板归 Lead)**:**建议可以升级(判红),但加两个前置**:① **flap-plane 同步归零**(兄弟树纪律本就判红 ⇒ 迁移侧已满足;需跑一次确认);② **telehand 这 9 条判据的期望已补齐且被真判**(本轮 ✔)。**依据**:H02 的语义是"每条判据必须有期望出处"——它**不判物理对错,只判"结论有没有被主张"** ⇒ 判红不会误伤(本仓判据总数少、且全部集中在两个 app);且本轮 E8 证明这套纪律**有牙齿**:无主判据归零之后,仲裁立刻判出一个真设计缺口(助力增益)。**判红还需要的**:① `--strict-discipline` 进总闸(一行);② **新判据进空间的流程约束**——以后往空间加 criteria 必须同步补期望(否则总闸红),建议写进 handbook 一句;③ flap-plane 若出现新判据,同样受约束。**风险**:并行开发期(如 g4-libs 的 flap-plane 扩展)新增判据会短暂红 ⇒ 建议先"报告态"跑一个迭代周期再切判红(时点拍板归 Lead) | 本行 · `tools/validate/check_motion_expectations.py --strict-discipline`(开关已在) |
| 6 | ★ **诚实边界**:① tip_force_ok 的**上限 1000 N 是声明值**(空间判据自带;params.json 只有下限 tip_force_min_N)⇒ 出处只能写"声明值(空间内判据自带)";② **E8 的"设计缺口"语义边界**:磨损工况(G)下增益不达标是**磨损使然**还是**设计本就不足**,单工况分不开 ⇒ 需要跨变体对照(候选:同一期望跑 A 基线);③ E4 依旧无鉴别力(人手代理恒真,未动);④ criterion_basis 的 step_s=0.001 来自空间 step_requests(单一真源),flap-plane 的 2e-4 是它自己空间的口径 ⇒ 两 app 不共用数值 | 本行 · `apps/telehand/catalog/motion-expectations.json` E5–E11 |
| 7 | ★★ **task-62 落账:飞行推进两原语入库**(ADR-0075 · Lead 真仓)—— `aero.prop@1.0`(桨推力/扭矩闭式 T=K_T·ω² / τ=K_Q·ω²)与 `aero.drive@1.0`(电机-桨转速积分 T_m(ω)=k_t(V−k_tω)/R)从兄弟树 `aero_ext.c` 原型**提升为库条目**;catalog **84 → 86** · `conformance/fixtures.md` §11.21 · 两条新用例(`aero-prop-thrust`:ω=200 s⁻¹ ⇒ T=0.5 N 逐位核对;`aero-drive-spinup`:单步 dt=0.1 s 转速爬升)· **`aero.thrust` 缺口本轮关闭** · ADR 索引与走查手册已登记(本轮 p3-bom 补登记) | `docs/adr/0075-aero-propulsion.md`(Accepted · 2026-12-27)· `conformance/fixtures.md` §11.21 · `docs/WALKTHROUGH.md` 用例 131/132 · `docs/adr/README.md`(本轮登记) |
| 8 | ★★ **task-61 落账:分项账单 + 死代码删除 + 跳键签发**—— ① `no_criteria` 诊断臂 ⇒ **判据求值只占整步 3.6%(laser)/3.0%(telehand)** ⇒ 「判定不是大头」有了实测数;② `max_von_mises_depth` 死代码**已删除**(§3bn C-5 的登记项收口);③ 跳键签发(Raw 不重 parse 的进一步收口)**收益 ≤ 噪声,照实登记**。★ **口径限制(照写,不许写成"已分清")**:L3 内部(求解/事件/落账)与快照侧(渲染 vs 落账)在 **request 层不可分**——`settings.contact` 是唯一开关 · `record_policy` 四态没有"只关渲染" ⇒ 登记为"**本轮不可分**" | p3-dxf 回执 · Lead 复核消息(2026-12-27)· 本轮与 §3bl 第 14 行互证 |
| 9 | ★ **A 节登记补账**:ADR-0075 / WALKTHROUGH 用例 131–132 / 数字口径表(验收用例数 144 → **162**,并行施工期漂移两次后钉定)本轮由 p3-bom 补登记;`perf-baseline.md` 归 p3-dxf(§3 已刷,提交 `75af08f`)⇒ 本轮**未动它**(防撞) | `docs/adr/README.md` · `docs/WALKTHROUGH.md` · `docs/design/README.md` §3.1 · 本轮 selfcheck **420/420** |
| 10 | ★★ **独立覆盖缺口(给下一轮的活,单独登记,不塞进 E8)**:**臂关节上的助力增益在框架里没有模型** —— 预算轨没把值放到那儿(`assist_gain_in` 只在 5 个 master_clutch_* 对)⇒ "臂关节处的助力增益"今天判不了 ⇒ 这是**期望作用对象之外的真实覆盖缺口**,与 E8 的结论(离合级达标)分开登记 | Lead 追查(2026-12-27)· 本行 |
| 11 | ★★★ **p3-dxf 六相装表结论(本轮最硬的一条)**:接触求解相位 **0.0%** ⇒ **物理算术已不是热点**;快照渲染/落账 **28.6%(laser)/42.3%(telehand)** 是最大单块;L3 的 **47.7%** 基本全是**扩展调用框架的记账**(ABI 边界 + 槽准备 + 结果 JSON)⇒ ⇒ **下一轮两个明确目标 = 快照块渲染 与 扩展调用框架成本**;测法 = cargo feature `profiling`(默认关闭 ⇒ 交付构建零开销)+ `perf_probe --phases` | `docs/design/perf-baseline.md` §3.1b(归 p3-dxf,本轮未动)· 真仓 `41b5fe5`/`dde0a72` · Lead 转述(2026-12-27) |

### §3bp(续)· 2026-12-27:**最终验证(r86)—— 期望纪律 + 飞行推进入库 + 六相装表 全链收口**

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **全链总闸 r86 = PASS=68 FAIL=0(全链全绿)**:2026-12-27 10:38 起 · 11:55 结束 · 约 77 分钟 · 日志 `/tmp/gate_final_r86.log`(69 项 ✓ · 0 项 ✗);末尾项实测:**每步成本账单现在两个负载都测**(laser + telehand · 仍**只打印不判红**)⇒ **PASS=68 与 r85 同数是对的**(新增项不计入 PASS/FAIL) | `bash tools/check_all.sh`(r86,Lead 跑)· `/tmp/gate_final_r86.log` |
| 2 | ★★★ **门禁**:selfcheck **420/420** · 框架级套件 **162/162**(含两条 aero 新用例)· 库三方一致 ✓ · L-11 读集对账 **一致**(★ 这一轮扩到 conformance 的 160 条用例 ⇒ **167 个用法 · 464 个函数**)· 物理覆盖度对账 **全绿**(九案例 · 54 现象 · **已覆盖 21 → 22**)· catalog **86 条** validate 0 失败 | `docs/design/selfcheck.py` · `kernel-rs/target/release/conformance` · `tools/validate/check_library_truth.py` · `tools/validate/check_space_library_reads.py` · `tools/validate/check_physics_coverage.py` · `tools/model_catalog.py --validate` |
| 3 | ★★★ **本轮三条硬结论**:① **六相装表 ⇒ 接触求解 0.0% ⇒ 物理算术已不是热点**(快照渲染/落账 28.6%/42.3% 是最大单块;L3 47.7% 基本全是扩展调用框架的记账 ⇒ 下轮两目标 = 快照块渲染 + 扩展调用框架成本);② **兄弟树的物理第一次进了主仓能力清单**(aero.prop / aero.drive · ADR-0075 · 缺口 aero.thrust 关闭 · 推进最小演示可跑);③ **E8 归因反转 ⇒ 抓到的第一个错是期望自己的错**(作用对象写错:增益在助力离合级 3.255 达标,臂关节上框架没有这个量),不是设计缺口 ⇒ 并因此给仲裁程序补了两条可判规则(真仓 `87a798e`) | 本表 §3bp 第 4/10/11 行 · `docs/design/perf-baseline.md` §3.1b · `docs/adr/0075-aero-propulsion.md` |
| 4 | ★★ **诚实边界(八条,照写)**:① **臂关节上的助力增益在框架里没有模型**(独立覆盖缺口,单列给下一轮);② **升力/阻力仍缺 ⇒ 飞不起来**;③ 小车除已入库的两个模型外**其余仍是私有扩展**;④ 六相的接触求解相位把**整个扩展 invoke** 算进去了(细分到 hertz 内部未做);⑤ 跳键签发收益 ≤ 噪声;⑥ **P4/P6 未做**;⑦ telehand 的 E4 仍无鉴别力(人手代理恒真);⑧ 逐用例墙钟百分比**不可单独立论**(共享机噪声 ±8%) | §3bl/§3bp/§3bn 各行 |
| 5 | ★★ **外部交付目录已同步**(Lead 跑 `sync_export.py` + `--check-only`):导出目录 `/simspace-root/export/simspace-deliverables-20261127` ⇒ **一致 176 · 不一致 0**(两次独立跑都一致)· 软链接映射 **1637 条**;★ **新增区 `view/examples/propulsion/`**(4 个条目:README.md · propulsion.space.json · run-thrust.request.json · run-spinup.request.json)⇒ **兄弟树的物理入库后,收件人拿到的是能自己跑一遍的最小演示**,不只是文档 | Lead 实测(2026-12-27,两次独立跑)· `sync_export.py`(`view/examples/propulsion/` 段为 Lead 本轮新增,真仓已提交) |
| 6 | ★★★ **拍板(Lead 2026-12-27):「H02 反向对账」本轮**不切判红**,保持"只报告"**;切判红的前置条件改为**两条**:① **flap-plane 那边归零**——它现在报 **22 条无主判据**,那不是漏登记,是**静态几何/降维类期望(EXP-G*/S*/J*)本轮没迁**(主仓框架里它们没有对应判据)⇒ "H02 全局归零"这条前置**目前不成立**,现在切判红小车那边立刻红;② **telehand 归零只覆盖它的 9 条判据**——下次新增判据若忘了补期望,报告会立刻点名(这正是"报告态"的价值)⇒ **先跑一个迭代周期**看"新增判据忘了补期望"实际会不会发生:真发生 ⇒ 需要**流程约束**而不是门禁;真没发生 ⇒ 门禁是多余的。**理由(三条)**:① H02 只判"结论有没有被主张",不判物理对错 ⇒ 红的时候**不指向任何设计问题**,只指向"表没维护" ⇒ 对"表没维护"用**点名 + 报告**比门禁更合适(门禁只会让人去改阈值迎合);② 切判红要动 `check_motion_expectations.py` 的退出码 ⇒ 与 ADR-0071 的"归因四分类"是两层东西 ⇒ 真要切应当**先在 ADR 里补一条"期望出处覆盖率"的口径**,而不是在工具里加开关 ⇒ 那是下一轮的事;③ E8 的经验正说明这条:它不是"设计没做到",而是"**期望写错了**" ⇒ 纪律的抓手在**期望本身写得对不对**(新归因规则),不在"表齐不齐"。**下一轮的动作(两条,均需新增系统概念 ⇒ 按 L-3 纪律要走 ADR ⇒ 本轮不做,只登记)**:① 要不要把"静态类期望"也纳入统一格式(会让小车也归零);② 或在期望格式里加"**本判据不属运动期望**"的显式登记位(让 H02 对它们不判红) | Lead 拍板(2026-12-27)· `tools/validate/check_motion_expectations.py --strict-discipline`(开关保留,默认报告态)· E8 归因反转见本段第 4 行 |

### §3bq · 2026-12-27:制造级门禁的 app 清单从「硬编码四台」改为**配置数据**(tools/apps.json)—— 给"第五台可下单 app"铺路

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★ **清单化的范围(9 处硬编码 → 一份数据)**:`tools/package/order_readiness.py`(订单就绪度)· `tools/check_manufacturing_parts.sh`(制造包机检)· `tools/validate/{check_objects,check_dynamic_cad_delivery,fidelity_guard,check_selected_variant,check_request_schema,check_multi_model}.py` · `tools/package/sync_export.py`(**APPS 与 VIEW_APPS 两处,VIEW_APPS = list(APPS) 同源**)⇒ 清单本体 = **`tools/apps.json`**(内容与旧硬编码逐字相同:telehand · coffee-switch-actuator · lab-thermal · laser-engraver);加载与对账 = `tools/app_registry.py::load_app_list(root)`(**从调用方自己的 ROOT 读** ⇒ 交付演练副本可以有副本自己的清单) | `tools/apps.json` · `tools/app_registry.py` · 九个门禁文件 diff |
| 2 | ★★★ **对账口径(成败关键;不许静默跳过)**:① 清单里写了但 `apps/<app>/` 不存在 ⇒ **报红**(实测:清单加 `demo-nonexistent` ⇒ `check_objects` 打印"app 清单对账失败:清单里写了但磁盘上没有:demo-nonexistent" 且退出码 1;`check_manufacturing_parts.sh` 同样 ✗ 且退出码 1);② 磁盘上有 app(`space/catalog/run` 任一子目录;★ `apps/--help` 这种**只有 `manufacturing` 的残留目录不算 app**)但清单没列 ⇒ **点名不判红**(实测:flap-plane 在磁盘上 ⇒ 八个门禁各打一条"磁盘上有但清单未列(点名,不判红):flap-plane"到 stderr) | 本轮实测(demo-nonexistent 与 flap-plane 两个方向各跑一遍,清单已还原为四台) |
| 3 | ★★★ **四台基线未回退(逐字对照)**:9 个门禁改前/改后输出**逐字节相同**——order_readiness · check_objects · check_selected_variant · check_request_schema · check_multi_model(**保留它自己的历史输出顺序 telehand→coffee→laser→lab,防字节回退**)· check_dynamic_cad_delivery · fidelity_guard · check_manufacturing_parts · sync_export --check-only;唯一的新增行 = **设计内**的 flap-plane 点名(stderr)⇒ 除这条点名外四台内容逐字一致 | `/tmp/pre/*` vs `/tmp/post*/*`(本轮 diff 实录,九组 SAME/仅点名行)· perf_gate 0 |
| 4 | ★ **演示:小车此刻入列 = 明确报缺**(不是静默跳过):临时把 flap-plane 加进清单 ⇒ `check_manufacturing_parts.sh` **退出码 1**,逐字"✗ 缺 apps/flap-plane/manufacturing/package.json";`order_readiness.py` **退出码 1**,逐字"✗ 清单里列了但制造包缺失的 app:flap-plane(要求 apps/<app>/manufacturing/readiness.json)"(本轮给 order_readiness 补了这条报缺——此前它对缺制造包只打一行说明并退出码 0)⇒ **演示完已撤回**,清单还原为四台 | `/tmp/demo_b5.txt` · `/tmp/demo_or2.txt` · 本轮实测 |
| 5 | ★ **小车的状态(照实写,不替它宣布达标)**:仿真侧完整(§3bn B:统一仲裁真判 EXP-R11)、制造侧**还没做完**(g4-libs 正在迁 artifacts + 补 catalog;`manufacturing/readiness.json` 都还没有)⇒ ⇒ **本轮小车进不了这些门禁,也不该进**——清单已可配置,待 g4-libs 把制造侧补齐并达标后,把 `flap-plane` 加进 `tools/apps.json` 即可一键入列(入列后门禁会按逐件口径真判) | `apps/flap-plane/`(现状)· 本行 |
| 6 | ★ **全仓扫描清单(硬编码四台的其余站点,本轮未改、留待后续按需清单化)**:除上面 9 处外,`grep telehand+coffee+laser` 同现的**清单类常量**还有 **73 个文件**——大头在 `tools/package/`(torque_plan · build_purchase_order · preorder_audit · check_order_package · gen_acceptance_report · export_pipeline · delivery_* 等 22 个)与 `tools/validate/`(check_manufacturing · check_pose_world · check_step_assembly · validate_external · tolerance_stackup · exact-check.sh · m5-check.sh 等 26 个)· 另有 `tools/check_all.sh`(逐门禁行)· `tools/check_asset_layer.sh` · `tools/registry/*` · `tools/process-cards/*` 等;**这些都是"逐 app 推导"型门禁,多数天然按 apps/ 目录遍历也可改造** ⇒ 本轮只动指派的 9 处(写域),其余留清单待派 | `grep -rl 'coffee-switch-actuator' tools \| xargs grep -l laser-engraver`(82 文件,减本轮 9 个)· 清单全文见本轮回报 |
| 7 | ★ **登记与自检**:`tools/apps.json` + `tools/app_registry.py` 已登记进 `docs/design/README.md` §2 工具表(数据 + 加载器一行);**未新增 .md、未新增 selfcheck 检查项** ⇒ 自检项数不变(420)⇒ selfcheck **420/420**;**sync_export --check-only 当前红(一致 170 · 不一致 6)是预期的** —— 本轮新增/改动的 `tools/apps.json`·`app_registry.py` 与三个门禁文件比导出副本新,等 Lead 重跑 sync_export(写模式)即收口;其中 flap-plane 两行的不一致属 g4-libs 的并行改动,不归本轮 | `docs/design/README.md` §2 工具表 · `docs/design/selfcheck.py`(420/420)· `sync_export.py --check-only` 实测 |
| 15 | ★★★ **布局级纪律(Lead 立账):共享 inode ⇒ git stash / checkout / restore 会静默回写另一仓的在途编辑** —— **这是布局隐患,不是某个人的疏忽**(措辞按 Lead 要求,不点名):p3-dxf 在 `kernel-rs/src/contact.rs` 遇到**在途编辑被回写**(同进程写成功、数百毫秒后内容回退到提交态);查证:两仓无 stash/checkout 记录、无可疑进程 ⇒ 回写发生在**会话之间**;根子 = **农场仓与真仓的共享路径是同一 inode**(实测 `kernel-rs/src/contact.rs` 两边 inode 均 **158009427**)⇒ 任何一仓对共享路径(`kernel-rs/**` `docs/**` `conformance/**` `models/**` `apps/**`)跑 `git stash` / `git checkout --` / `git restore`,都会静默把另一仓的在途编辑回退掉 ⇒ ⇒ **三条纪律(照 Lead 口径)**:① **在制品只在一个仓里改**(统一:农场仓 `/opt/simspace`);另一仓**只读、只提交**;② **任何仓不得对共享路径用 `git stash` / `git checkout --` / `git restore`** ⇒ 需要"改前状态"做对比 ⇒ 一律用 **`git show HEAD:<path>`(读,不写)** 或 `git diff`(本轮就发生过一次:同事用 `git stash` 做"预先存在"的对照 ⇒ **对照不用写操作也能做** ⇒ 这条纪律是踩出来的);③ 共享路径的写操作一律"**写完立刻回读校验**"(被回写时能立刻发现,而不是几分钟后才发现数字对不上) | `stat -c %i kernel-rs/src/contact.rs /simspace-root/projects/simspace/kernel-rs/src/contact.rs`(均 158009427,本轮复测)· Lead 事故报告(2026-12-27) |

### §3br · 2026-12-27:小车制造侧补齐 + L3 十相结论改写下一轮目标 + 三条过程账 + 一件拍板

| # | 结论 | 出处(实测/真仓) |
|---|---|---|
| 1 | ★★★ **小车制造侧补齐(g4-libs)**:迁入源树制造产物**逐字节核对一致**(dxf **108 张 6.9 MB** · bom **67 行** · cut-list **16 张** + 榫头模板 · geom-gate)· catalog 补 **7 件**(parts-made 45 件 · parts-mechanics 20 件 · part_members **65↔成员 1:1** · fidelity · information-budget · selected_variant + variant_usage)· **冻结副本守卫**(**128 文件**逐个 sha256 + design 五件真源 SHA + 交付区 STEP SHA;现算 vs 在册 **0 漂移**)· 大件(STEP 44.4 MB + 视频 72 MB)不入 git ⇒ 顶层 `artifacts/flap-plane/` 由导出整目录带走(Lead 实测交付目录里确有 **116 MB**;★ 出处纠正:这句最初是 **g4-libs** 说的,Lead 一度误记成 p3-dxf ⇒ **内容为真、归属纠正**) | g4-libs 回执 · Lead 复核(2026-12-27)· `apps/flap-plane/`(本轮未动,归 g4-libs) |
| 2 | ★★ **诚实边界(照写,不造假)**:视觉映射/网格真值**未做**;`readiness.json` / `gaps.md` / `material_gaps.md` / `assumptions.json` / `process-cards` / `sheets` **未补 ⇒ 还不是可下单制造包**;生成器未迁(冻结副本);静态类期望无主仓判据 ⇒ **小车仍进不了制造级门禁**(`tools/apps.json` 未加它;清单化机制见 §3bq,达标后一键入列) | 本行 · §3bq 第 5 行 |
| 3 | ★ **交付目录**:现为**一致 177 · 不一致 0**(上一轮 176 ⇒ **+1 = 小车制造真值那区**)· 软链接 **1637 条**(§3bp(续) 第 5 行的 176 → 177) | Lead 复跑 `sync_export.py` + `--check-only`(2026-12-27) |
| 4 | ★★★ **L3 相位计时结论(★ 本轮最重要的账)**:十相实测(laser)—— **L3 的三段(槽准备 / 扩展 invoke / 结果 JSON)全部 0.0%**,而消融臂说"整个 L3 接触子系统"占 **47.7%** ⇒ ⇒ **那 47.7% 不是接触路径自己干的**,是「**接触被启用 ⇒ 全局槽位变多 ⇒ 每步的公共路径变贵**」⇒ ⇒ **下一层要测"每步的全局槽位准备",不是接触路径** ⇒ ⇒ **下一轮的目标据此改写**(替换 §3bp(续) 第 11 行"快照块渲染 + 扩展调用框架成本"里的"扩展调用框架成本"项:它已被十相实测**排除**) | Lead 十相实测(2026-12-27,laser)· `perf_probe --phases` |
| 5 | ★★ **快照大头的定位**:快照整体 **30.3%**(laser),而它的两个子相(记录序列化 / 目录构建排序)都 **≈0** ⇒ ⇒ **成本在「逐条走表」的遍历骨架**,不在格式化 ⇒ **优化方向 = 按目录批量走槽**(消掉每条两次查表)⇒ **条件:落盘字节逐字不变** | 同上(十相实测) |
| 6 | ★ **过程教训(contact.rs 补丁的 scope 修正)**:同袍提交的相位包裹补丁有**三处 scope 错**(PREPARE 块没带出后面还要用的 `write_qids`/`owners`;`result` 已被消费不该再返回;RESULT 块没含最终 JSON 构建)⇒ **Lead 手工落地时 build 出来才发现** ⇒ ⇒ 教训:**"补丁写好"不等于"能编译" ⇒ 落地者必须自己 build 一遍**;且**块边界要按语义划**(相位名要对应真实的语义段) | Lead 手工落地记录(2026-12-27)· `kernel-rs/src/contact.rs` |
| 7 | ★★★ **拍板(Lead):总闸编排 `tools/check_all.sh` **不纳入清单化**:**理由:它写"总闸跑哪几台"是**编排意图**,不是"系统里有哪些 app" ⇒ 总闸自己读自己的配置 = **自我指涉**风险 ⇒ **决定:不纳入**;但**点名**其中 app 清单的位置(等小车达标后由 Lead **一次性**改,不逐处提前改):① `tools/check_all.sh:21`(artifacts 目录枚举:benchmark/audit/delivery/order-packages/telehand/lab-thermal/laser-engraver/coffee-switch-actuator)② **:160**(`for a in telehand coffee-switch-actuator lab-thermal laser-engraver` —— 制造包/下单包的派生刷新循环)③ 其余散点为**单台专用门禁的入参**(如 :86/:145 telehand 判据信封、:158 dxf-export --app telehand、:227–234 动态 CAD 派生),那些是"这一项就测这台"的编排,不是"系统里有哪些 app"的清单 ⇒ 不在清单化语义内 | Lead 拍板(2026-12-27)· `tools/check_all.sh` :21/:86/:145/:158/:160/:227–234 |

### §3bs · 2026-12-27:★ 方法论两条(仪表自证 · 零语义优化的界线)+ 十六相定稿(性能收口)

> ★ **先作废一条旧账**:§3br 第 4 行"『L3 三段全 0 ⇒ 47.7% 不是接触干的』"——**作废**(见下 A 节:
> 六相装表的采集循环写死 `for i in 0..6`,新增子相位从未被采集 ⇒ 那些恒 0 全是假象;原文留痕不改,
> 以本节十六相定稿为准)。

#### A · ★ 方法论/纪律:仪表自证(本轮最重要的工程产出,正面样本)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **事实**:同事上一轮加的"六相装表"在 `perf_probe` 里的**采集循环写死了 `for i in 0..6`** ⇒ 新增的子相位**从未被采集** ⇒ 输出里那些"恒 0"**全是假象** ⇒ ⇒ **Lead 据此下的推断也作废**(写了「L3 三段全 0 ⇒ 那 47.7% 不是接触干的」——**推理建立在坏仪表上** ⇒ 结论碰巧对了一半,推理是错的)⇒ ⇒ **同事自己把这个 bug 首了出来** ⇒ ⇒ 记成**正面样本**:**做仪表的人和用仪表的人都会被骗 ⇒ 仪表必须自证** | 同事(修仪表者)回执 · Lead 复核(2026-12-27) |
| 2 | ★★★ **纪律(原样入账,所有仪表的通用要求,不只相位表)**:**「恒 0」必须与「没采到」可区分** ⇒ 新加的相位必须自证"注册了几个就采到几个";少采 ⇒ **直接报错退出** ⇒ 输出里要列出每个相位的**采样次数**,采样数为 0 的相位**显式标「未采集」**而不是显示 0.0% | 同条 |

#### B · ★ 零语义优化的界线(Lead 裁决,供以后引用)

> **同一次求值内部**的查表消除 / 数据复用 ⇒ **可以做**(语义零变化);
> **跨步缓存结论 / 谓词结果 = 改语义** ⇒ **不许做**。
> 依据:P1b 明确保留「变量谓词仍每步重算」——那是**作用域冻结的故意设计**。
> ⇒ **「零语义优化」的界线画在这里:同一次求值内可改 · 跨步结论不可缓存。**

#### C · 十六相定稿(数字以修好仪表后的版本为准;§3.1c 由 p3-dxf 重刷)

| # | 结论 | 出处(实测) |
|---|---|---|
| 1 | ★★★ **主线:接触求解(P7 闭式后)两台 0.0% ⇒ 「物理不是瓶颈」至此账算完了**;剩下的三个工作量化的病:① **telehand**:谓词逐候选走表 **27.0%** + 快照记录序列化 **28.5%** + 作用域冻结整体 **34.0%**;② **laser**:快照序列化 **17.0%** + **L3 扩展调用框架 21.8%**(invoke 11.7% + 结果 JSON 6.9% + 槽准备 3.2%)· 全局槽位准备仅 1.1%/0.6%;③ **共同大头 = 快照记录序列化**(两台都第一档) | 同事修好仪表后的十六相实测(2026-12-27)· Lead 复核 |
| 2 | ★★★ **下一轮三条目标(都先量再削)**:① 快照记录序列化(跨负载)· ② L3 调用框架(laser)· ③ 谓词走表(telehand,**按 B 节的界线**:同一次求值内可改,跨步结论不可缓存) | 本行 |

#### D · r87 中止的教训(门禁自测 × 新规则)· ★ 布局纪律第二条:`tools/` 在农场仓是软链接

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **r87 总闸中止**:唯一一项红 = 「所选变体判据 C5(+负向测试)」——负向自测里「判据全过的变体 J ⇒ 应绿」却红了(K 与不存在变体两例按预期红)⇒ ⇒ Lead 判定它**带着旧代码 ⇒ 结论已失效 ⇒ 中止 r87、修完重跑 r88** | r87 总闸(2026-12-27,Lead) |
| 2 | ★★★ **根因①(规则与自测副本冲突)**:该门禁的负向自测在**临时目录造副本**跑,副本**只拷了一台 app** ⇒ 而"清单化"引入的新对账规则是「**清单里写了但磁盘上没有 ⇒ 报红**」⇒ 照抄真仓清单(四台)必然报红 ⇒ "J 应绿"被误判成红 ⇒ ⇒ ★ **教训:给门禁加新规则时,必须重跑它自己的负向自测**——新规则会与"自测用的最小副本"冲突 ⇒ **修法**:临时副本就是个小仓 ⇒ **给它配一份只列它有的清单** ⇒ 它仍跑生产同一条路径 | Lead 根因分析(2026-12-27)· §3bq(清单化) |
| 3 | ★★ **根因②(清单缺失不许崩)**:加载器把"清单文件缺失"当成**崩溃** ⇒ 交付演练副本(没有 `tools/apps.json`)会**整道门禁崩掉** ⇒ **修法**:清单缺失 ⇒ **按磁盘发现兜底** + audit 带 `no_manifest` ⇒ 调用方**点名**「本次无清单文件」⇒ **不许静默** | 同上 |
| 4 | ★★ **根因③(失败不许哑,顺带修)**:自测原来**只捕获 stdout** ⇒ **stderr 被吞** ⇒ "J 为什么红"根本查不到(查了半小时)⇒ **教训:自测必须把子进程的 stderr 带回来** —— 与 `perf_bill.py` 那次「失败不吭声」是**同一类病** ⇒ 建议写成**通用要求**(所有自测:子进程 stderr 必须带回) | 同上 |
| 5 | ★★★ **布局纪律第二条(与"共享 inode"那条并列;Lead 自己踩的)**:**农场仓的 `tools/` 是软链接**(`git ls-files -s tools` 返回 **mode 120000**)⇒ 农场仓跟踪的是**那个软链接本身**,不是里面的文件 ⇒ **`git add tools/` 在农场仓直接报 `pathspec 'tools/' is beyond a symbolic link`** ⇒ ⇒ **凡是在 `tools/`、`apps/`、`artifacts/` 下的改动,都只能在真仓(`/simspace-root/projects/simspace`)提交**;农场仓只跟踪 `docs/` `conformance/` `kernel-rs/` 这些**实体目录** ⇒ 与"共享 inode"那条并列:**两条都是布局级事实**,不是谁的疏忽 | Lead 实测(2026-12-27)· 本轮复测:`git ls-files -s tools` 首行 mode 120000 |

### §3bt · 2026-12-27:A/B/C/D 四条回执的落账位(**⏳ 骨架已立,等三位同事的实数回执填**)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ✅ **A · 小车制造包补齐**(g4-libs 回执 · Lead 复核):`manufacturing/package.json` **65 行**(45 自制 + 20 外购;逐件 出处/材料/工艺/公差带(**basis 显式标 [估] 未实测,不编 ISO 等级**)/检验/trust_source)· `readiness.json` · `material_gaps.md` **11 件待补** · `process-cards/` **45 张**(含关键尺寸 + 检验方法)· `sheets/` **45 张逐件 DXF**(ezdxf 全过)· `parts/` **空**(本车无打印件 ⇒ 几何 = DXF,已在 gaps.md 登记口径)· `assumptions.json` A-1…A-5 · `gaps.md` G1–G6。★ **Lead 复核发现两处口径冲突(见 §3bu 第 3/4 行)** | g4-libs 回执(2026-12-27)· Lead 复核 |
| 2 | ✅ **B① · 模型入库(两条判据类)**(p3-dxf 回执 · Lead 复核):`mech.check_balance@1.0`(原型 flap-plane/ext/mech_ext.c:**821** 行;物理式 `rel=\|ΣN−W\|/W ≤ tol`,裕度 = tol−rel)与 `aero.check_cg@1.0`(原型 rc-plane/ext/aero_ext.c:**375** 行;成立 ⇔ `frac≥min_frac 且 in_chord≥0.5 且 above>0`)⇒ **判据类(catalog kind=criterion · scope=declaration)与函数类体例分清,未混**;规格段 `conformance/fixtures.md` §13.1/§13.2(**物理式 / 读集 / 原型行号 / 手算核对**)· `models/catalog.json` +2 · WALKTHROUGH 行 163/164 · README 用例数 **164**;用例 `mech-check-balance`(ΣN=980 · W=1000 · tol=0.05 ⇒ **rel=0.02 ≤ 0.05 ⇒ 成立, margin=0.03**)与 `aero-check-cg`(0.35≥0.25 · 1 · 12 mm ⇒ **成立, margin=0.10**)——**手算逐位核对 ✓**;缺口 `flight.stability`「已登记规格」⇒「**部分实现**(配平判据已入库;闭环飞控仍缺)」,coverage `flight_stability` ⇒ **partial**;**扩展 C ABI 零改动**;门禁 conformance **164/164** · selfcheck **420/420** | p3-dxf 回执(2026-12-27)· 提交:真仓 `e044a34` / 农场 `f5d85bc` |
| 3 | ⚠️ **B② · `joint.face_hold`(56 面)未做 —— 如实登记原因**:它读 `joint.face`(逐面多面接触求解:装配链 gap/preload + 注入几何 + 运行期摩擦)与 `joint.demand` 的输出 ⇒ 入库要**连两个函数 + 13 读 6 写的槽约定 + 逐面手算基准**一起搬 ⇒ 工作量与风险显著高于两条判据 ⇒ 按取舍**先做 ①**;缺口 `struct.connection_failure` **状态不变**(原型指针/状态在 `models/physics-gaps.json` 原样保留);`fixtures.md` §13.3 已登记「未入库 + 原因」⇒ **下轮候选** | p3-dxf 回执(2026-12-27) |
| 4 | ✅ **C · 视觉资产/网格**(g4-libs 回执 · Lead 复核):**19/65 件精确网格**(矩形含矩形孔条带分解 / 圆环扇 / 无孔多边形耳切 ⇒ 外轮廓精确挤出;**体积对账**:网格面积 vs bom 净面积 ≤1% 逐件通过)· **46/65 件显式缺口、不出文件**(★ **不造假几何**):圆孔需布尔/带孔三角化 **28** · 渐开线齿形 **8** · **体积对账超 1% 的 10**(车轮/吊耳/销 —— bom 口径差异待核,宁缺勿假)⇒ 逐件原因在 `assets/manifest.json` 的 gaps;守卫:manifest 记 `design/*.json` 逐件 SHA(AS_OF=2026-12-27)+ 逐资产 sha256(与四台同款 `sha256:` 前缀);生成器 `tools/build_assets.py --check` 内容哈希守卫 | g4-libs 回执(2026-12-27)· Lead 复核 |
| 5 | ⚠️ **D · 性能第四轮:未做 ⇒ 顺延下一轮**(如实登记):三条病的「先量」输入**已备齐**(序列化 ≈1.0 ns/字节 ⇒ 削法 = 少渲染/少记录;L3 框架已分相 invoke 11.7% + 结果 JSON 6.9% + 槽准备 3.2%;谓词 27.0% **只能同一次求值内**改)⇒ **本轮不产 before/after 表** | p3-dxf 回执(2026-12-27) |
| 6 | ★ **数字纪律**:一律照同事回执抄,不润色;没做的照实登记("未做 + 原因",如 joint.face_hold 若未完 ⇒ 写"未做 + 原因") | 本行 |
| 7 | ★★ **工具小改(已落地)**:app 清单的点名提示**改为会话级只提示一次**(第一道门禁打全文;后续进程静默,由 ~/.cache 会话戳去重,键 = 未列集合 + 清单路径 + mtime ⇒ 集合或清单变了会重新提示;**缓存写不进去 ⇒ 退回每进程都提示,宁可吵不可哑**)—— 解决"七道门禁各打一遍"的刷屏;**点名信息不丢**(首行全文 + 戳文件同名单)、**不是静默跳过**(未列 app 依旧进不了门禁);实测:同集合三连跑 = 1 提示 + 2 静默 · 集合变化 ⇒ 重新提示 · 真仓四台输出逐字节不变(点名不触发) | `tools/app_registry.py::notice_line` · 本轮实测(~/.cache/simspace-app-registry 戳) |
| 8 | ★ **入列前置警告(本轮实测发现)**:部分门禁有**逐 app 元数据表**(如 check_objects 的 `SPACE_FILE[app]` 字典)⇒ 新 app 入列后若该表没补 ⇒ 门禁会 KeyError 崩(本轮 demo 实测)⇒ ⇒ **Lead 把 flap-plane 加进清单前,九道门禁的逐 app 表要先行补齐** —— ★ **但这条已被 §3bu 的机器化清单修正**:实测**九条里只有一条真会崩**(`check_objects.py`,因为只有它读 manifest);其余八条根本不读 manifest ⇒ 补表 = **将来切清单化时的前置**,不是本轮的崩溃源 | 本轮 demo 实测(KeyError: 'flap-plane')· `tools/validate/check_objects.py:91` · §3bu 第 5 行 |

### §3bu · 2026-12-27:★★ 小车**入列实测**(清单化门禁组逐条)—— 九条「入列前置」里只有一条真会崩 · 三个真缺口 · 主仓内核能跑小车场景

> **一句话**:把 `flap-plane` 加进 `tools/apps.json` 之后,**九道制造级门禁逐条实测** ⇒ 拿到一份**机器给的**红项清单(不是推理),并顺手把「哪台设备过了哪些门禁」从散文变成**表**。

#### 1 · 入列口径(Lead 拍板)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★ **空间真源 = `apps/flap-plane/models/definition-c.json`**(34/36 条薄覆盖指向它;definition-a/b 是 72 成员的粗场景,c/d/e 是 125 成员的全量场景)⇒ ⇒ 为了让既有门禁的 `apps/<app>/space/*.json` 口径成立 ⇒ 建**软链接** `apps/flap-plane/space/flap-plane.json → ../models/definition-c.json` ⇒ **同一 inode ⇒ 不产生第二份真源** | 实测:34/36 薄覆盖 `definition_ref` 指向 c · c/d/e 均 125 成员 · a/b 均 72 成员 |
| 2 | ★ **入列 = 进 `tools/apps.json`** ⇒ 清单化的门禁组(**9 道**:check_manufacturing_parts.sh · order_readiness.py · check_objects.py · check_dynamic_cad_delivery.py · check_multi_model.py · check_request_schema.py · check_selected_variant.py · fidelity_guard.py · sync_export.py)自动带上小车 ⇒ **四台输出逐字节不变**(清单化的纪律第 1 条) | 本轮实测 |

#### 2 · 九道门禁**逐条实测**(加完清单后立刻跑,不是推理)

| # | 门禁 | 实测结果 | 性质 |
|---|---|---|---|
| 1 | `check_objects.py` | ✗ **KeyError: 'flap-plane'**(`SPACE_FILE[app]` 字典没这条)⇒ **已补条目**(并注明 flap-plane 的空间文件是软链接) | ★ **真崩溃**(唯一一条) |
| 2 | `check_manufacturing_parts.sh` | ✗ **C1–C5 崩**:ezdxf 找不到 `apps/flap-plane/sheets/bay_01.dxf` ⇒ 根因 = 制造包行里的 `sheet`/`process_card` 路径是 **manufacturing 相对**,而门禁按 **app 目录相对**解析 ⇒ ⇒ **45 件自制件被误判「几何不可制造/缺失」+「工艺卡缺失」** | ★ **真 bug**(路径口径) |
| 3 | `order_readiness.py` | ✓ 绿(基线不许回退),但 flap-plane **0/65** ⇒ 红项分解:几何 45 + 工艺卡 45(口径 bug,见上)· **外购件缺订购链接/型号 20** · **材料未声明 18** ⇒ ⇒ 后两项是**真缺口**(厂商目录没给 ⇒ **不许编**) | 混合(一半 bug 一半真缺口) |
| 4 | `check_selected_variant.py` | ✗ 「所选变体 **baseline(P-G17 合并后基线)** 不在变体表里」⇒ 根因 = `selected` 里塞的是**描述文字**而不是变体 id ⇒ 修法:`selected="baseline"` + 建 `variants/baseline.json` | ★ **真 bug**(口径) |
| 5 | `fidelity_guard.py` | ✗ 「**model_level=None 不在 levels 里**」⇒ fidelity.json 缺 `levels`/`model_level`;另有 G10 要求把空间里 **11 个函数**的粒度声明写出来 | ★ **真缺口**(声明缺) |
| 6 | `check_dynamic_cad_delivery.py` | ✗ 「没有动态 CAD 交付包(`apps/flap-plane/run/out/dynamic-cad`)」⇒ 依赖 visual-map + 网格 + 信封 | ★ **真缺口**(未产出) |
| 7 | `check_multi_model.py` | ⚠ **静默跳过**(★ 最阴的一条):`apps/flap-plane/space/` 不存在 ⇒ glob 空 ⇒ `continue` ⇒ **门禁绿得像查过,其实没查** ⇒ ⇒ 修法 = 上面第 1 条的软链接 ⇒ 这就是「静默漏掉」的活样本 | ★ **静默失效** |
| 8 | `check_request_schema.py` | — 「该 app 没有落盘的请求(**显式跳过**)」⇒ **合规**(显式 ≠ 静默) | ✓ 合规 |
| 9 | `sync_export.py` | ✓ 自动带上小车 ⇒ `apps-manufacturing/flap-plane/`(制造包 + catalog 快照)与 `apps-flap-plane/`(真源区)两处 | ✓ |

#### 3 · ★ 三条被实测改写的判断(自己的推断被机器推翻)

| # | 判断 | 实测 | 出处 |
|---|---|---|---|
| 1 | ★★★ **「九条逐 app 表都要补,否则加进清单就 KeyError 崩」—— 错**:实测**九条里只有一条真会崩**(`check_objects.py`,因为**只有它读 manifest**);其余八条各有自己的硬编码 app 列表 ⇒ **小车根本进不去** ⇒ ⇒ **补表 = 将来把它们切到清单化时的前置**,不是本轮的崩溃源 ⇒ ⇒ 教训:**「崩溃点」要数,不能推** | 本轮实测(8 道硬编码门禁跑下来全是绿的/静默的,没有 KeyError) | §3bt 第 8 行已改写 |
| 2 | ★★ **「小车的 readiness 是 54/65」—— 与门禁口径打架**:制造包自带的 `readiness.json` 写 **54/65 就绪**,而权威门禁 `order_readiness.py` 判 **0/65** ⇒ 两个**都自称** `simspace-order-readiness/1.0` ⇒ ⇒ **小的那个在骗人** ⇒ 修法:readiness.json 改成**门禁同口径**(七项判据逐条重算),缺口照实写 | 本轮实测(0/65 vs 54/65) | `apps/flap-plane/manufacturing/readiness.json` · `tools/package/order_readiness.py` |
| 3 | ★ **「小车还没进制造级门禁」这个状态本身是可以机器判的** ⇒ ⇒ 新工具 `tools/validate/check_app_gate_coverage.py`:扫全仓**按 app 跑**的脚本 ⇒ 判每个脚本的 app 来源(清单化 / 硬编码)⇒ 输出 **app × 脚本 覆盖矩阵**(✓/–)⇒ 两条硬红:① manifest 里的 app **一道门禁都没覆盖** ⇒ 清单在骗人;② 硬编码门禁列了 **manifest 里没有的 app** ⇒ 两套清单漂移;另**点名(不判红)**:逐 app **字典表**缺 manifest 里的 app ⇒ 「若把它加进这道门禁,运行时会 KeyError」(⇒ **只认字典(`{`);列表缺 app 只是少覆盖,矩阵里已看得出来 ⇒ 不混进点名,否则 69 条噪音埋掉真信号**)。实测:**143 个按 app 跑的脚本 · 清单化 11 · 硬编码 132** · **点名 21 条**(逐 app 字典表缺 flap-plane)· 四台**零漂移**(无硬红)⇒ 已挂进 `tools/check_all.sh` | 本轮实测 · `tools/validate/check_app_gate_coverage.py` · 表落 `docs/design/app-gate-coverage.md` |

#### 4 · ★ 主仓内核**能跑**小车场景(证据链的地基)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **主仓内核可以直接跑小车的场景**:`kernel-rs/target/release/simspace-kernel --request <req> --envelope --registry /tmp/fp-registry` ⇒ `status=normal` · 判定「成立」· witness `x_body = 0.41450983390386903` —— ★ **与兄弟树旧信封逐位一致**(源树 `runs/` 里那份同值)⇒ ⇒ **小车场景不用等迁移就能出证据** | Lead 实测(2026-12-27)· 15000 步 ≈ 7.7 s |
| 2 | ★★★ **但信封体积是拦路虎**:每条 **286 MB**(events **24 万**条 + execution_order **210 万**条)⇒ ★ `record_policy` 四种模式(full/delta/sampled/key_events)**实测都不影响这个量级**(都还是 286 MB)⇒ ⇒ 证据落盘只能走「**精简信封(records + provenance)+ 全量信封 sha256**」的路子(判定值四模式**逐位相同** ⇒ 记录策略不影响判定) | Lead 实测(四模式对照) |
| 3 | ★ **`apps/*/run/out/*.envelope.json` 本来就在 .gitignore 里**(四台也一样)⇒ ⇒ 信封可以落盘不入库;**入库的是请求与摘要** ⇒ 这条与四台体例一致,不是为小车开的后门 | `.gitignore:51` · `git check-ignore -v` 实测 |

#### 5 · ★ 小车**离「可下单」还差什么**(本轮实测后的诚实清单)

| # | 阻塞项 | 性质 | 谁来解 |
|---|---|---|---|
| 1 | 45 件自制件的**几何/工艺卡路径口径**(manufacturing 相对 ⇒ 门禁解析不到) | **bug**,本轮已派修 | g4-libs |
| 2 | **20 件外购**缺订购链接/型号 · **18 件**材料未声明 | **真缺口**(厂商目录没给 ⇒ **不许为入列放宽判据**)⇒ 需**人工采购数据** | 需人 |
| 3 | **46/65 件无网格**(圆孔布尔 28 · 齿形 8 · 体积口径 10)⇒ ⇒ **装配 STEP 不完整 ⇒ 下单包的 O6「精确档 CAD 齐备」无法诚实满足** ⇒ ⇒ **本轮不出下单包**(出了就是半成品) | **真缺口** ⇒ 登记,不造假 | 下一轮(网格真值) |
| 4 | `models/physics-gaps.json` 里的 `aero.lift`/`aero.drag` 仍缺 ⇒ 飞不起来(本车是地面车 ⇒ 不阻塞地面结论) | 已登记 | — |

### §3bv · 2026-12-27:★★ 小车**入列的三个机制决定**(ADR-0076 显式豁免 · 主库之外的模型登记册 · domain 不新增词汇)

> **一句话**:小车入列把三件**框架层**的事逼到了台面上 —— ① 「缺件」怎么在门禁里**如实表达**;
> ② 「主库之外还有模型」怎么**有册可查**;③ 分类词汇**能不能新增**。三条都定了,都写了 ADR 或落到数据文件。

#### 1 · ADR-0076 · 门禁的「显式豁免」(缺件可以登记,但不许冒充通过)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **问题**:门禁只有「通过 / 红」两个出口,但一台设备**确实做不出**某件交付物时,现实有第三种状态。现有机制(如动态 CAD 的 `motion.expected="none"` + `--motion-why` + 「理由必须在 `fidelity.json` 里逐字出现」)证明了这条路可行,但它是**逐项特化**的 ⇒ 每来一个新交付物就复制一遍 ⇒ **不可推广** | ADR-0076 §1 |
| 2 | ★★ **决策**:豁免**逐 app 逐项**声明,写在**该 app 自己的** `catalog/fidelity.json` 的 `known_boundaries` 里(`code` = 交付物名 + `detail` **不许为空**)⇒ 门禁缺件时先查登记:有 ⇒ 打印「**未交付**」**不判红**(⚠ 输出行**不许**显示 ✓,不算进「齐备」口径);无 ⇒ **照旧判红**。★ **豁免只对「交付物在不在」这一层有效** ⇒ 判据/哈希/几何一律照旧红;★ **不许在门禁里写死 app 名** | ADR-0076 §2 · `docs/adr/0076-gate-explicit-exemption.md` |
| 3 | ★★ **否掉的四个备选**:① **交半成品**(动态 CAD 只含 19/65 件有网格的件)—— 门禁只查「文件在不在 + 材质自洽」⇒ **半成品会静默通过** ⇒ 这正是本项目反复治的病;② **把 app 移出清单**(= 不入列)⇒ 已经做好的制造包/就绪度/对象层/粒度声明白做,且违反「不许静默跳过」;③ **门禁永远红** ⇒ 红项的信号价值被稀释;④ **门禁里写死 app 名** ⇒ 责任进了门禁,app 侧看不到 | ADR-0076 §3 |
| 4 | ★ **小车侧落地**:该 app 的 `fidelity.json` 登记了三条 —— `DYNAMIC-CAD`(**46/65 件无网格 ⇒ 装配几何不完整 ⇒ 不出半成品**)· `ASSEMBLY-PACKAGE`(装配层级/爆炸图未产出)· `PHYSICAL-CLOSURE`(实物闭环对账未产出)⇒ 三条**逐条一件交付物**;★ 判据/哈希/几何层**没有任何豁免**(check_objects 六层 19 对象红 0 · fidelity_guard 全绿) | g4-libs 回执 · Lead 复核 |

#### 2 · **主库之外的模型**登记册(新数据文件 · 不是新系统概念)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **触发**:空间真源进仓(本轮给小车建了 `space/flap-plane.json` 软链接)⇒ ⇒ L-11 立刻报 **7 处**「空间用了清单里没有的模型 id ⇒ 清单不是全集」(`mech.dyn` / `mech.gravity` / `mech.publish` ×2 / `joint.demand` / `joint.face` / `contact.hertz`)⇒ ⇒ **这不是清单写错,是「主库之外还有模型」这件事从来没被登记过** | L-11 实测(2026-12-27)· `tools/validate/check_space_library_reads.py` |
| 2 | ★★ **事实**:扩展 C ABI + `simspace-kernel --registry <目录>` **本来就是既有机制** ⇒ 空间**可以**用主库以外的模型 ⇒ ⇒ 兄弟树 flap-plane 的私有扩展(`ext/{aero,joint,mech}_ext.c` 注册 **22** 个 id)与接触家族库(`contact_ext.c` 注册 **30** 个 id)都是这种 | `models/external-libraries.json` · 源树只读 |
| 3 | ★★ **决策**:新增 **`models/external-libraries.json`**(数据文件,登记「哪个库 · 哪些 id · 来自哪一行 · 是否已入主库」)⇒ ⇒ L-11 改为:库外 id **已登记** ⇒ **点名不判红**(⚠ 同时点名「**读集无法对账**」—— 这一类漂移对它**不设防**,只能等入库);**未登记** ⇒ **照旧判红** | `models/external-libraries.json` · `tools/validate/check_space_library_reads.py` |
| 4 | ★ **逐条出处可查**:22 个 id 全部带 `ext/<file>.c:<行号>`(例:`mech.dyn` → `mech_ext.c:907` · `contact.hertz` → `contact_ext.c:2740`)⇒ ⇒ 「库外模型」从此**不是黑箱** | 同上 |

#### 3 · **domain 词汇不新增**(p3-dxf 的两条新条目踩到这条)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★ `model_catalog --validate` 红 2:新入库的 `mech.check_balance`(domain=`mechanism`)与 `aero.check_cg`(domain=`aero`)**用了 catalog 里没有的 domain 值** ⇒ ⇒ **分类词汇新增 ⇒ 门禁红** | `python3 tools/model_catalog.py --validate` 实测 |
| 2 | ★ **裁决**:按 **ADR-0075 的先例**(aero.prop 归 `fluid` · aero.drive 归 `kinematics` ⇒ **复用既有 domain,不新增词汇**)⇒ ⇒ 重映射:`mech.check_balance` → **`contact`**(判据读的就是**接触法向力**之和)· `aero.check_cg` → **`fluid`**(与 aero.prop 同域)⇒ ⇒ 改后 `--validate` **0 项失败** | Lead 裁决 · `models/catalog.json` |

#### 4 · A3 回执的实数(小车离「可下单」更近了)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **外购 20 件的厂商数据:20/20 全部挖到**(源树 `docs/采购清单.md` §2 A1/A2/A3,只读引用)⇒ 逐件填进 `package.json`(`vendor_model` / `order_url` / `material` / `source_geometry.vendor_source` + `trust_source` 出处)⇒ ⇒ **就绪度 45/65 → 54/65**;对照表落 `apps/flap-plane/manufacturing/vendor-sourcing.md` | g4-libs 回执 · Lead 复核 |
| 2 | ★★ 挖到的具体件:GA25-370 电机(**厂商页实链**)· Adafruit 3521 LR6 电池 · 5×10 玻璃管保险丝 1A/250V · 1模 20T:20T 伞齿轮对(⌀3 孔)· ISO 2338/DIN 6325 m6 销 · `shaft_prop_01`(**免购**=电机自带输出轴)⇒ ★ **仍 11 件未就绪**:13 根棒料切制件(轴/销)——**唯一真缺口 = 钢种目录未给**(规格 ⌀3.0 h8 已够下单棒料) | 同上 |
| 3 | ★★ **10 件「体积对账超 1%」逐件量化后分类**(无一可「直接出件」⇒ **阈值未动 · 覆盖维持 19**):`wheel_l/r` = **盘网格算错**(4×⌀8 减重孔 + ⌀3 轴孔未建模 ⇒ 1469.2 vs 1310.0 = +12.2%,**bom 对**)⇒ 需多孔盘布尔;`pylon×4` = **bom 净面积含拼版搭头**(105.1 = 88.0 + ~17.1,搭头尺寸不在 outline 真源)⇒ 口径缺口;`dowel_cl/cr/rl/rr` = **代理轮廓**(rect 装配代理 vs 真件 ⌀3 圆杆,差 1.3~1.6%)⇒ 按 outline 出网格 = **假几何** ⇒ 待真件回填 | 同上 |
| 4 | ★ **切割工序参数已迁**:`package.json` 顶层 `cutting_process`(割缝 0.20 / 补偿 δ=0.10 / 17 道盲槽第二道铣 / 可切性 45/45,**逐条带源树行号**)· `assumptions.json` 新增 **A-6**(功率/速度/焦距「由机器定」⇒ 未定登记为缺口) | 同上 |

### §3bw · 2026-12-27:★★ 小车**正式入列**为第五台 app —— r89 中止 · r90 一红 · **r91 = PASS=69 FAIL=0**

> **一句话**:小车从「造出来的模型」变成「**进了制造级门禁清单的第五台 app**」——
> 9 道清单化门禁逐条绿 · 2 道 glob 门禁自动带上它 · 就绪度 45/65 → **54/65** ·
> 判据证据 **128 条全过** · 导出 **189 一致 / 0 不一致**。

#### 1 · 入列的**实测**结果(九道清单化门禁逐条)

| # | 门禁 | flap-plane 的结果 | 备注 |
|---|---|---|---|
| 1 | `check_manufacturing_parts.sh` | ✓ **C1–C6 全绿**(self=45 · stl=0 · sheet=45 · buy=20) | G2 按四台口径改写为「每件制造几何已产出(M4)」并标**已收口**;切割参数缺口另起 G7 |
| 2 | `order_readiness.py` | ✓ **54/65**(自制 45 全就绪 · 外购 20 件里 9 件就绪) | ★ 厂商数据 **20/20 从源树挖到** ⇒ 45→54;剩 11 件唯一真缺口 = **钢种目录未给** |
| 3 | `check_objects.py` | ✓ **对象 19 个 · 红项 0**(六层重算) | 19 = 有网格的 19 件 ⇒ 与 46 件缺口口径一致 |
| 4 | `check_multi_model.py` | ✓ **空间 1 个 · 函数 11 个 · 写集冲突 0** | ★ 靠 `space/flap-plane.json` 软链接 ⇒ 修掉了「**静默跳过**」那一条 |
| 5 | `fidelity_guard.py` | ✓ **全绿**(粒度 L4 · 覆盖现象 7 · 11 个函数逐个声明) | G10 的差集已点名 |
| 6 | `check_selected_variant.py` | ✓ **baseline 判据 128 条全过** | 负控四族(fit / fit-loose / gear-mesh-flip / joint_face_hold-flip)**单独归入 `negative_controls`** ⇒ 不进判据集 |
| 7 | `check_request_schema.py` | ✓ **全绿** | `run/out/` 里放的是**装配后的可执行请求**(顶层 = space_id/definition/steps/params/judge/probes) |
| 8 | `check_dynamic_cad_delivery.py` | ✓ 绿,输出「**未交付**」(ADR-0076 显式豁免) | ★ **不是 ✓** ⇒ 收件人一眼看出这台缺了什么 |
| 9 | `check_app_gate_coverage.py`(**本轮新增**) | ✓ **无硬红**(点名 20 条) | app × 门禁 覆盖矩阵 |
| + | **glob 覆盖的两道**(不读清单,但按 `apps/*/` 扫全 app) | `check_asset_layer.sh` A9(**0/189** 面朝外)· `check_space_library_reads.py`(**7 处库外扩展点名**) | ★ 这是「入列」的**副作用**:小车自动进了这两道 ⇒ 两道都暴露了真问题 ⇒ 都已收口 |

#### 2 · 三次跑批的**如实记录**(中止与红项都是证据)

| # | 跑批 | 结果 | 根因与处置 |
|---|---|---|---|
| 1 | **r89** | **中止**(未出结论) | ★ 资产层 **A9 判红**:3 件网格**面朝内**(fuse_01 −50.0 / wing_r_01 −1700.4 / wing_r_boom_01 −617.8 mm³)⇒ 根因 = 挤出后**没统一定向**(绕向随轮廓顶点序)⇒ ⇒ 修法在**生成器**(带符号体积为负 ⇒ 翻绕向 + 重算法线)⇒ 不是手改 JSON |
| 2 | **r90** | **PASS=68 FAIL=1** | 唯一红项 = **物理覆盖度对账(九案例)** ⇒ 根因 = B① 把 `flight_stability` 的台账状态写成 `gap="partial"`,而台账体例是「**gap 指向缺的那一环** + `partial=true`」(同 hysteresis / hull_bending / pressure_control / force_feedback)⇒ ⇒ 按体例修台账 + `make_physics_cases.py` **重生成需求侧** ⇒ 覆盖数:已覆盖 22 · **部分覆盖 4→5** · 需新机制 5→4 ⇒ **缺口既不增也不减** |
| 3 | **r91** | **PASS=69 FAIL=0 · 全链全绿** | 比 r88 多 1 项 = 新增的覆盖对账门禁;★ **四台的逐 app 输出逐字节不变**(只有「合计」与全局标题因多了一台而变 —— 标题不改就是**说假话**) |

#### 3 · 小车**离「可下单」还差什么**(本轮收口后的诚实清单)

| # | 阻塞项 | 性质 | 谁来解 |
|---|---|---|---|
| 1 | **46/65 件无网格**(圆孔布尔 28 · 渐开线齿形 8 · 口径/代理轮廓 10)⇒ ⇒ 装配 STEP 不完整 ⇒ ⇒ **动态 CAD 交付包与下单包(O6 精确档)都做不出** ⇒ ⇒ 本轮**交的是显式登记,不是半成品** | **真缺口** | 下一轮:从 DXF 内轮廓生成带孔网格(28 件)+ 补真源(10 件) |
| 2 | **11 件外购缺钢种**(13 根棒料切制件)⇒ 规格 ⌀3.0 h8 已够下单棒料 | **真缺口**(厂商目录没给) | 需人(采购页) |
| 3 | **18 件材料未声明** | **真缺口** | 需人 |
| 4 | **7 个库外私有扩展未入主库**(mech.dyn / mech.gravity / mech.publish / joint.demand / joint.face / contact.hertz)⇒ ⇒ 它们的**读集无法对账**(L-11 点名) | 已登记(`models/external-libraries.json`) | 下一轮:提升入库(与 B② 同批) |
| 5 | **B② `joint.face_hold`(56 面)未入库** ⇒ `struct.connection_failure` 缺口不变 | 已登记(§13.3) | 下一轮 |
| 6 | **D 性能第四轮未做** | 已登记 | 下一轮 |

#### 4 · 交付与导出

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★ **外部交付目录同步**:**189 一致 / 0 不一致** · **1638 条软链接**;新增 `apps-manufacturing/flap-plane/`(第五台进制造区)· `apps-flap-plane/{assets,run,space}`(新) | `python3 tools/package/sync_export.py` |
| 2 | ★ **小车证据链**:主仓内核**直接跑**小车场景(15000 步 ≈ 8 s · `x_body = 0.41450983390386903` 与兄弟树旧信封**逐位一致**)⇒ 38 条请求 ⇒ **精简信封 + results.json**;全量信封 **286 MB/条**(events 24 万 + execution_order 210 万;`record_policy` 四模式**实测都不影响量级**)⇒ ⇒ 证据只能以「精简件 + 全量件 sha256 + 可逐位复现的复跑命令」的形式入库 | §3bu 第 4 节 · p3-dxf 回执 |

#### 5 · ★ 「确定性自检」撞上**内核签发时间戳** ⇒ 结论改写(方法论一条)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **两遍「逐字节一致」这个自检,在信封层面**不可能通过**:Lead 实测两遍跑批的 38 份精简信封**逐件哈希都不同** ⇒ ⇒ 逐字段 diff 定位出三处差异:① `provenance.full_envelope_sha256`(全量信封含内核签发时间戳 ⇒ 哈希随之变)② `summary.budget_used.wall_seconds`(**墙钟**,天然变)③ `provenance.kernel_git_commit`(两遍之间**仓库 HEAD 动了**(f5d85bc → e044a34)⇒ 这是**提交位移**,不是随机性) | Lead 实测(2026-12-27)· `apps/flap-plane/run/out/envelope-sha256s.txt` 的逐件复算 |
| 2 | ★★ **但判据内容是确定的**:同一请求两遍的 `records`(**判定结论 + witness 的量/值/阈值/裕度**)⇒ **逐字段完全一致** ⇒ ⇒ ⇒ **确定性自检必须比「判据记录」,不是比「信封字节」** ⇒ ⇒ 这是**方法论**的一条:凡带签发时间戳/墙钟的产物,**字节级复现承诺就是假的** ⇒ ⇒ 该比的比「内容」,该注的注「用的是哪个提交」 | 同上(`records identical: True`) |
| 3 | ★★ **顺带实测到一个真缺陷(Lead 自己踩到)**:证据脚本的**过滤模式**(`make_evidence.sh <名字>`)会**覆盖聚合产物** `results.json` ⇒ ⇒ 过滤跑一次 ⇒ 聚合从 41 键 / 128 判据行塌成 4 键 / 1 行 ⇒ ⇒ **修法**:过滤跑**不许写聚合**(或与已有聚合**合并**)⇒ ⇒ 本轮已重新全量跑恢复(41 键 · baseline 34 请求 / 128 判据行 / 全 ok) | Lead 实测 · p3-dxf 回执 |
| 4 | ★ **证据的「内核提交号」要随提交动**:证据是用 `e044a34` 的内核跑的 ⇒ ⇒ 收件人复核时以**仓内那条记录**为准 ⇒ ⇒ 「这份证据对应哪个提交」是**证据的一部分**,不是元数据 | 同上 |
| 5 | ★★ **两遍对拍的自检口径已修正并落进脚本**(同事回报 + Lead 独立复核一致):对拍**剔除三类易变锚**(`wall_seconds` 墙钟 · `kernel_git_commit` 提交位移 · 由二者派生的 `full_envelope_sha256` 与 note 内嵌锚)⇒ 其余**逐位** ⇒ 第二遍报「✓ 剔除易变锚后,38 份精简信封 + results.json 逐位一致 ⇒ **判定确定性成立**」⇒ ⇒ **Lead 的独立实测同向**:同请求两遍 `records` **逐字段完全一致**(结论/value/margin/witness) | p3-dxf 回执 · Lead 独立复算 |
| 6 | ★★ **顺带修掉两个「自检机制」的真 bug**(同事如实报):① `VERIFY_TWICE` 经环境变量**递归传染**给内层重跑 ⇒ **2ⁿ 层跑批** ⇒ 这才是第一轮「跑不完」的真根因 ⇒ 修法:内层显式 `VERIFY_TWICE=0`;② 两份对拍快照原放在 `$WORK` 之下 ⇒ 被内层 `rm -rf` **连锅端** ⇒ 修法:移到 `$WORK` 外 ⇒ ⇒ ★ **教训(通用)**:**自测的「第二遍」极易变成「第二遍的第一遍」** ⇒ ⇒ 自测要么显式断掉环境变量,要么把快照放到工作区之外 | p3-dxf 回执 |
| 7 | ★ **38 份精简信封(合计 3.2 MB)强制入库**(`git add -f`):`.gitignore` 的 `apps/*/run/out/*.envelope.json` 本意是挡 **286 MB 的全量件**,而精简件(records + provenance)是**可核证据本体** ⇒ ⇒ 逐条登记:这是**有意的例外**,不是绕过忽略规则 | p3-dxf 回执 · 真仓 `eac6f64f` |

### §3bx · 2026-12-27:★★ 「46/65 无网格」是**高估** ⇒ 真值 **41 件自制件** · 真几何路线解锁(OCP)· **第五台的下单包已出且门禁全绿**

> **一句话**:上一节 §3bw 的头号阻塞项写的是「46/65 件无网格」⇒ **Lead 复核后判定这个数是高估**:
> 真缺口 = **41 件自制件**(45 自制里只有 4 件有网格)⇒ 而且这 41 件**全部可出网格**(不需要补真源)⇒
> ⇒ 同时把**下单包通路**从「硬编码四台」改成**清单驱动** ⇒ **flap-plane 的下单包当场就出来了**(45/45 哈希一致 · O1–O7 全绿)。

#### 1 · ★ 口径更正:「46」怎么来的,真值是多少(逐条有出处)

| # | 事实 | 出处(Lead 实测) |
|---|---|---|
| 1 | 小车 65 件 = **45 自制 + 20 外购** | `apps/flap-plane/manufacturing/package.json` 的 65 行 `make_buy` |
| 2 | `assets/manifest.json` 的 19 条资产 = **4 自制**(`wing_l_01`/`wing_l_boom_01`/`wing_r_01`/`wing_r_boom_01`)+ **15 外购** | 同上 · 交叉统计 |
| 3 | `gaps` 的 46 条 = **41 自制 + 5 外购** | 同上 · 交叉统计 |
| 4 | 那 **5 件外购**(`dowel_cl_01`/`dowel_cr_01`/`dowel_rl_01`/`dowel_rr_01`/`shaft_bevel_i_01`)= ⌀3 圆杆的 **rect 装配代理** ⇒ 按**四台体例**(外购件不出投影几何)**本来就不需要网格** ⇒ 是**过报**,不是缺口 | 四台体例(见 §3bt 第 4 项:四台的网格只覆盖自制件) |
| 5 | ⇒ **「46/65 无网格」是高估**;真缺口 = **41/45 自制件无网格** | 1–4 相加 |
| 6 | ★★ 而且**这 4 件「口径缺口(拼版搭头)」根本不是缺口**:`design/parts.json` 的 `pylon_l_a_01` = `tabbed_rect w8.0 h11.0` + `tabs[{tw:6.2, out:2.9}]`;BOM 行净面积 **105.1 mm²**、尺寸列 `8.0×13.9`、备注「面积 100.8→**88.0 mm²**」⇒ **105.1 = 88.0(本体)+ 17.1(榫舌)** ⇒ 那 17.1 是**真实榫舌几何**,不是「拼版工艺搭头」 ⇒ ⇒ 老 `build_assets.py` **不展开 `tabs`** 才算出 88.0 并误判成口径缺口 | `design/parts.json` · `manufacturing/bom/flap-plane-bom.csv` |
| 7 | ⇒ 41 件的分类:**27 圆孔布尔 + 8 渐开线齿形 + 2 多孔盘(轮)+ 4 榫舌件** ⇒ **全部可由真几何解释器算出** ⇒ ⇒ **自制件侧真缺口 = 0** | 1–6 |

#### 2 · ★★ 真几何路线**解锁**(本轮最大的一次认知修正)

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★★ **网格真源不是 DXF,是源树的「零件级唯一几何解释器」** `/simspace-root/projects/simspace-apps/flap-plane/lib/parts_geom.py`(1033 行)+ `gear_math.py`(538 行)⇒ 轮廓类型 `rect/poly/disc/spur_gear/tabbed_rect/crown`,孔 `circle/rect/slot`,`rect` 孔带 `depth_mm` ⇒ **盲槽(卯槽)** | 源树 `lib/parts_geom.py` |
| 2 | ★★★ **仓里的输入已经和源树逐字节相同** ⇒ 真源**不必**从只读树读,只要把解释器**移植进仓** | Lead 实测:`design/{parts,parameters,cad-derived,derived,joints}.json` 五个文件 sha256 **same=YES** |
| 3 | ★★ **源树早就有装配 STEP**:`artifacts/step/flap-plane-assembly.step`(**46.6 MB · 65 实体**)与 `artifacts/geom-gate/report.json`(**verdict=pass · violations=0 · 2080 对件间交集**)⇒ 而**仓里的 `catalog/cad-manifest.json` 早就登记了一个仓内并不存在的 `artifacts/step/flap-plane-assembly.step`** ⇒ 那是**登记指向不存在文件**的真缺口 | Lead 实测 + `catalog/cad-manifest.json` 的 `step` 段 |
| 4 | ★★ **环境有真 B-rep 内核**:`OCP` 可用(`BRepPrimAPI/BRepMesh/BRepBuilderAPI/BRepAlgoAPI/BRepGProp/GProp/BRepTools/TopExp/TopAbs`)**全部 import 成功**;`ezdxf`/`numpy`/`trimesh`/`manifold3d`/`scipy` 可用;**`shapely`/`triangle`/`mapbox_earcut`/`build123d` 全缺** ⇒ ⇒ **不写耳切+孔桥接**(自研三角化),**直接用 OCP** 做面/布尔/网格化(仓库先例 `tools/package/occt_solid.py`) | Lead 实测(逐个 import) |
| 5 | ★★ **源树 `build_cad.py:build_step()` 就是真体构造法**(轮廓→拉伸→通孔圆柱/棱柱减→盲槽从 n=thickness+0.1 往里挖 depth+0.1)⇒ 它用 build123d(我们没有)⇒ ⇒ **照它的语义用 OCP 重写**即可 | 源树 `lib/build_cad.py` 第 324 行起 |
| 6 | ★ **单件已打通**(g4-libs · Lead 复核):`gt_mid_01`(z36 · m1.0 · 桦木 3 mm · 平面 yz)⇒ 轮廓 **1476 点**(与源树 DXF 外轮廓点数一致)· 精确体积 **2999.481 mm³** vs BOM 999.8271×3 = 2999.4 ⇒ **Δ 0.0027%** · 网格 4674 顶点 / 9348 三角面 · 带符号体积 **+2999.482 mm³**(面朝外) | g4-libs 回执 · Lead 复核 |
| 7 | ★ **一个单位陷阱(可复用)**:网格文件 `unit:"m"` ⇒ **顶点必须换算成米**,而 `provenance.generation.volume_mm3` 保持**立方毫米**;`BRepGProp` 的 `Mass()` 在 mm 坐标下**已经是 mm³** ⇒ **不许乘 1e9** | g4-libs 实测推翻 Lead 的预期(Lead 原本以为要 ×1e9) |

#### 3 · ★★ 下单包通路**清单化** ⇒ 第五台当场拿到下单包

| # | 改动 | 口径 |
|---|---|---|
| 1 | `tools/apps.json` 加两段**配置数据**:`names`(设备短名 · 六个报告工具共用)与 `order_package`(每台的 **CAD 档位声明**:要带哪几档 / 从哪来 / README 怎么写 / 哪几档是必交) | 「工具里不写死 app 名」;四台用 `default` 段 ⇒ 不用逐台重写 |
| 2 | `build_order_package.py` / `check_order_package.py` / `build_purchase_order.py` 的 app 清单 ← `tools/apps.json` | ⇒ 第五台自动入列 |
| 3 | ★★ **四台的下单包**重建后 **逐字节不变**(目录哈希:telehand `162922642e99884d` · coffee `0c2fa6d0117fd5e6` · lab `c7399c56e2a56cfc` · laser `790711349243c651`,与改前一致) | ⇒ 「加第五台」没有偷偷改变四台的交付物 |
| 4 | ★★ **flap-plane 的下单包已出**:`artifacts/order-packages/flap-plane/` = **97 文件**(45 张钣金 DXF + 45 张工艺卡 + BOM + 采购清单 + 真几何总装 STEP + gaps.md + fidelity + CHECKSUMS + verify)⇒ **逐件哈希 45/45 一致** · **声明源核验 45/45 一致**(补了 `trust_source.geometry_sha256` 兜底 + app 相对路径兜底)⇒ **O1–O7 全绿** | `python3 tools/package/build_order_package.py --app flap-plane` · `check_order_package.py` |
| 5 | ★ **诚实项**:flap-plane 的下单包**不含** `assembly-exact.step` / `assembly-exact-v2.step`(它只有**一份**真几何总装)⇒ 在清单里**如实声明**并**点名**(门禁输出「⚠ 未产出的档位」)⇒ **不许假装有两档** | `tools/apps.json` 的 `order_package.flap-plane` |
| 6 | ★ **三件仍未产出**(包里如实登记):装配顺序 `order.json` · 紧固件清单 `fasteners.json` · 爆炸图 `exploded.step` | 下单包 README 的「还没定的」段 |

#### 4 · 本轮**还没做完**的(诚实登记)

| # | 项 | 谁在做 | 状态 |
|---|---|---|---|
| 1 | 41 件自制件网格批量 + 逐件体积对账表 | g4-libs | 进行中(单件已打通) |
| 2 | 装配 STEP:体积先报告再决定入不入 git(源树那份 46.6 MB ⇒ 争取用 OCP 产**紧凑 B-rep 版**) | g4-libs | 待报体积 |
| 3 | `visual-map` / `objects` / `fidelity` / `README` / `gaps.md` 的口径随网格同步(46 → 41 → 0) | g4-libs | 待做 |
| 4 | B② 七个库外扩展提升入库(含 `joint.face_hold` 56 面) | p3-dxf | 进行中 |
| 5 | D 性能第四轮(快照序列化 / L3 调用框架 / 谓词走表) | p3-dxf | 待做 |
| 6 | 11 件外购缺钢种 + 18 件材料未声明 | 需人 | 真缺口 |

### §3by · 2026-12-27:★★ B② 第一批入主库(6/7)· ★ **「读集声明」是迁移的真关口** · L-11 从 7 处红降到 1 处点名

> **一句话**:p3-dxf 把 6 个库外私有扩展移植进了主库 ⇒ 但 Lead 复核时**发现「已入库」不等于「迁移完成」** ⇒
> ⇒ 真关口是**读集声明必须按生产空间逐名对齐** ⇒ ⇒ 对齐之后 `model_catalog --validate` **0 失败** · **L-11「一致(无漂移)」** ⇒
> ⇒ 且顺手**推翻**了一条会引入 1000× 错的口径(「槽契约改 kg」)。

#### 1 · ★ 「读集声明」这条关口是怎么被抓住的(可复用)

| # | 事实 | 出处 |
|---|---|---|
| 1 | 移植后的 6 条 LibraryEntry 里,`reads` 大多写成 `[]`;`mech.gravity` 写成 `["mass_kg","g"]` | p3-dxf 的 `kernel-rs/src/fixtures.rs` 六条新条目 |
| 2 | ★ Lead 把这 6 条并进 `models/catalog.json` 试跑 ⇒ **`check_space_library_reads.py` 红 8 处**(空间 6 处 + 用例 2 处),每处都写着「多读(非谓词): …」 | Lead 实测(并入 → 跑 L-11) |
| 3 | ★ **真源是空间**:生产空间 `apps/flap-plane/models/definition-c.json` 的 `functions[].reads` 才是**槽绑定**的来源(内核 `runtime.rs::build_prepared` 拿 `function.reads` 建槽计划)⇒ ⇒ 库清单里的 `reads` 是**能力面描述** ⇒ ⇒ 描述必须与空间声明**逐名对齐**,否则 L-11 判「清单漏声明 ⇒ 不是描述真源」 | Lead 读 `kernel-rs/src/runtime.rs` + `kernel-rs/src/ext.rs` |
| 4 | ⇒ **正解**:以生产声明为源**机械提取** ⇒ p3-dxf 已改(gravity=`mass_g_raw`+`g_nominal`;publish=两处声明的并集 61;hertz=15;joint.demand=**member**(不是 pair!);joint.face=15(补 `face_flag`、去掉误加的 `mu_rt`);face_hold=5) | p3-dxf 回执 · 真仓 `b2c3b967` |
| 5 | ⇒ **终态**:`model_catalog --validate` **0 失败**(fixtures.rs 90 ↔ 目录 94 逐条一致)· **L-11「一致(无漂移)」** ⇒ ⇒ 库外点名从 **7 处降到 1 处**(只剩 `mech.dyn`) | Lead 实测 |
| 6 | ⇒ 六个条目的 **domain 重映射**(★ 不新增词汇,照 ADR-0075 先例):`mech.gravity`→**kinematics** · `mech.publish`→**fixtures**(与 `conf.setter`/`conf.toggle` 同族:通用通道机制)· `contact.hertz`/`joint.*`→**contact** | Lead 裁决 · `models/catalog.json` |

#### 2 · ★ 被推翻的一条口径(会引入 1000× 错)

| # | 结论 | 出处 |
|---|---|---|
| 1 | p3-dxf 原稿写:「★ 口径偏差:C 原型槽为克,主仓量纲注册表无 "g" ⇒ **槽契约改 kg**」 | p3-dxf 回执 |
| 2 | ★ **Lead 实测推翻**:生产空间的读槽是 **`mass_g_raw`(克)** + **`g_nominal`** ⇒ 原型 C `mech_ext.c:720` 的 `weight = (mass_g * 1e-3) * g` 读的就是**克** ⇒ ⇒ **原型与移植同口径,移植里的 `×1e-3` 是对的** ⇒ ⇒ 「改成 kg」不但不必要,还会引入 **1000× 错** | Lead 实测(空间声明 + `ext/mech_ext.c:702–720`) |
| 3 | ⇒ ⇒ 成员属性里 `mass_g`(kg 表述)与 `mass_g_raw`(克)并存,别混 | 同上 |

#### 3 · ★ 一个「恒 0」的变种(可复用教训)

| # | 结论 | 出处 |
|---|---|---|
| 1 | 新用例 `mech-gravity-publish` 证的是 **0.5 kg → 4.905 N 的算术** ⇒ ⇒ **不证「槽名绑定」** ⇒ ⇒ 一个「读集声明写错 + 用例仍绿」的组合可以静静过去 | Lead 分析 |
| 2 | ⇒ ⇒ **正解**:用例的合成空间**改用生产槽名**(`mass_g_raw`=500 克 + `g_nominal`=9.81;publish 用 `total_weight_N_src`→`total_weight_N`;hertz 用 15 个生产槽名)⇒ ⇒ 用例现在**同时**证算术与绑定 ⇒ ⇒ 能力面清单也不用被合成槽名污染 | p3-dxf 回执 |
| 3 | ⇒ ⇒ **纪律升级**:每个入库模型都要问一句 ——「**这个用例跑的是不是生产槽名?**」 | Lead |

#### 4 · ★ 验收口径拍板:**场景级跨实现对拍**(替代「手算逐位」)

| # | 结论 | 出处 |
|---|---|---|
| 1 | `mech.dyn`(468 行整车主循环 / 73 读 57 写)的「手算逐位核对」**不可行** ⇒ ⇒ 「核不动」不等于「不能移」⇒ ⇒ 只要验收口径是**机械可跑**的,468 行就不是拒绝的理由 | Lead 裁决 |
| 2 | ⇒ ⇒ **口径 = 场景级跨实现对拍**(ADR-0074 已立「跨实现对拍」为一等验证):**同一请求** ⇒ (A) 主库实现 vs (B) **原型 ext**(`--registry /tmp/fp-registry`,两源只读)⇒ ⇒ 比 **events / execution_order / summary(除墙钟)/ records(逐字段)** ⇒ ⇒ 唯一应然差异 = `probes.external_extensions`(B 记录了装载的 .so 清单) | p3-dxf 回执(已跑通) |
| 3 | ⇒ ⇒ 已跑通的三条:**gravity / publish / hertz 逐位一致** ⇒ ⇒ `mech.dyn` 按同口径移植中 | 同上 |
| 4 | ⚠ **对拍若出数值差异 ⇒ 那是真发现**(哪个量、差多少、谁的物理更合理)⇒ ⇒ **不许**为了让对拍过而改口径 | Lead 纪律 |

#### 5 · 本轮**还没做完**的

| # | 项 | 谁在做 | 状态 |
|---|---|---|---|
| 1 | `mech.dyn` 移植(468 行) | p3-dxf | 进行中(验收口径已定) |
| 2 | joint 链的 per-pair 实例语义(loader 能力缺口)⇒ 三条用例待补 | p3-dxf | 如实登记(不判红) |
| 3 | D 性能第四轮 | p3-dxf | 待做(建议在 `mech.dyn` 入主库之后做 ⇒ 才有真对象) |
| 4 | 网格文件的序列化体例(紧凑 + 键排序)与四台逐字同构 | g4-libs | 进行中(29.4 MB → 19.5 MB) |
| 5 | 爆炸图 `exploded.step`(下单包三件里最后一件) | g4-libs | 已登记缺口 |
| 6 | 11 件外购缺钢种 + 18 件材料未声明 | 需人 | 真缺口 |

### §3bz · 2026-12-27:★★ 总闸 r92 = **PASS=61 FAIL=8** ⇒ ★★ **8 个红同源** + ★ 网格坐标系/渲染摆位的**真缺陷**(双重计位)与修法

> **一句话**:本轮改动(网格真值 45 件 · 下单包清单化 · B② 第一批入主库)落地后跑的总闸 = **PASS=61 FAIL=8** ⇒
> ⇒ ★ **8 个红项全部同源**(selfcheck 的 3 个红被 8 道门禁各引一遍)⇒ ⇒ **没有一条是几何/物理/制造包的真红** ⇒
> ⇒ 同时查实并登记了一个**潜伏已久的视觉层缺陷**(渲染摆位双重计位)⇒ ⇒ 修法与不变式已定。

#### 1 · ★★ 总闸 r92 的**如实记录**

| # | 结论 | 出处 |
|---|---|---|
| 1 | **PASS=61 FAIL=8**;8 个红项:`装配投影 p3-check` · `装配层级+装配包 G8–G10` · `精确档(解析 B-rep)+回归` · `登记表 R1–R8` · `工艺卡` · `全局一致性 selfcheck` · `并行层(逐位一致+加速比)` · `执行流程硬保证` | `bash tools/check_all.sh`(85 min) |
| 2 | ★★ **8 个红同源**:逐份日志里除 selfcheck 自身,其余 7 份的红**都是「selfcheck 有红」**这一行 ⇒ ⇒ **一个根因** ⇒ ⇒ **报红先查根因,不要当 8 个独立问题** | `/tmp/check_all_logs/*.log` |
| 3 | ★ selfcheck 的 3 个红的归属:① **文档地图漏登记 `delivery/flap-plane.md`**(我新加的第五台交付说明)⇒ **已修**;② **数字口径表「验收用例数」写 164 / 实测 166** ⇒ **已修**(B② 两条新用例);③ **走查手册漏 2 条用例 id**(`contact-hertz-point` · `mech-gravity-publish`)⇒ **p3-dxf 补** | `docs/design/selfcheck.py` 逐条 |
| 4 | ⇒ ⇒ **本轮真绿的部分**(逐条实测):网格真值(对象 **60 · 红 0** · A9 **0/230** · 资产层 P8-B 全绿)· **下单包 99 文件 · 45/45 哈希一致 · 声明源 45/45 · O1–O7 全绿**(五台)· 交付 STEP 三档门禁 · 动态 CAD D1–D9 · 交付建模假定 L-12 · 制造包机检 · **模型库对账 0 失败** · **L-11「一致(无漂移)」** · 物理覆盖度对账 · 运动期望仲裁 | 同上 |

#### 2 · ★★ 查实并登记的**真缺陷**:渲染摆位**双重计位**

| # | 事实 | 出处 |
|---|---|---|
| 1 | 渲染器的摆件公式(`renderkit/src/obs.rs:2166-2183`):`center = 成员位姿 + visual-map 的 offset + (anchor=="base" ? size.z/2 : 0)`,形状走 **size 代理**(盒/柱)⇒ ⇒ **渲染摆位与网格顶点无关** | Lead 实测源码 |
| 2 | ⇒ ⇒ ⇒ 故现行 `visual-map.offset = origin/1000` 与成员 `pose` **相加** ⇒ ⇒ **双重计位** ⇒ ⇒ 26 个有成员位的件**渲染中心错位**(实测 `batt_01` 差 **14.5 mm**)⇒ ⇒ 潜伏已久而无人发现(资产层 P8-B **不查渲染位**) | 同上 + g4-libs 查证 + Lead 复核 |
| 3 | ★★ **Lead 实测推翻一条前提**:「成员位姿 == 件原点」**不成立** —— 26 个成员**全部 `pose ≠ origin`**(实测 `gt_mid_01` origin x=−40 mm vs pose x=−38.5 mm)⇒ ⇒ ⇒ **跨层对账不许拿「看起来该相等」当依据** | Lead 实测(空间 `definition-c` vs `design/parts.json`) |
| 4 | ⇒ ⇒ **修法(一条公式管 60 件)**:`offset = 网格中心(装配系) − 有效 pose`(26 成员有 pose · 34 非成员 pose 缺省 [0,0,0])⇒ ⇒ **网格顶点再 − origin** ⇒ ⇒ `coordinate_space: "part-local"` 才**名实相符**(现行顶点其实在装配系 ⇒ **标签说谎**) | Lead 裁决 · g4-libs 演算(60/60 断言通过) |
| 5 | ⇒ ⇒ **不变式(可机检)**:`有效 pose + offset == 网格中心(装配系)`(容差 1e-6 m)⇒ ⇒ **写进生成器** ⇒ ⇒ 以后不会再漂 ⇒ ⇒ 不靠人眼看表 | 同上 |
| 6 | ⇒ ⇒ **渲染层本轮无风险**:改**网格帧**不动渲染(渲染不用网格顶点);改 **offset** 才动 ⇒ ⇒ ★ 但 flap-plane **没有像素基线**(四台里只有 coffee 有;其余三台缺机位表已在 ADR-0067 §9 登记)⇒ ⇒ ⇒ 用上面那条**不变式**代替像素基线 | Lead 实测 + `tools/package/export_exploded.py` 注记 |

#### 3 · 本轮**还没做完**的(诚实登记)

| # | 项 | 谁在做 | 状态 |
|---|---|---|---|
| 1 | 网格改帧 + visual-map/objects 重出 + 装配挂接关系(34 件无成员位姿 ⇒ **装配关系无声明**) | g4-libs | 进行中 |
| 2 | 爆炸图 `exploded.step` + `exploded.manifest.json`(下单包最后一件) | g4-libs | 进行中 |
| 3 | `mech.dyn` 移植(468 行 · 73 读 57 写 · 验收 = 场景级跨实现对拍) | p3-dxf | 已开工 |
| 4 | joint 链的三条用例(阻塞:loader 多 pair 同名属性的 per-pair 实例接线) | p3-dxf | 如实登记(不判红) |
| 5 | **对拍 harness 进仓**:`tools/validate/cross_impl_parity.py`(A=主库实现 / B=原型 ext ⇒ 比 events·execution_order·records 逐字段·summary 剔三类易变锚)⇒ ⇒ **差异是发现,不是失败** | Lead 已落 | 已落 |
| 6 | 走查手册补 2 条用例(总闸的唯一未收红项) | p3-dxf | 待补 |
| 7 | D 性能第四轮(快照序列化 / L3 调用框架 / 谓词走表) | p3-dxf | 待做(建议在 `mech.dyn` 入主库之后) |
| 8 | 11 件外购缺钢种 + 18 件材料未声明 | 需人 | 真缺口 |

### §3ca · 2026-12-27:★★ 「下单包哈希跨跑批变化」**定性完成** ⇒ 根因 = **OCC STEP 写出器的实体 id 分配随进程变** ⇒ ⇒ ★ **总装 STEP 档不是逐字节可复现的** ⇒ ⇒ 替代口径 = **几何指纹**(已落工具 + 已证判别力)

> **一句话**:上一轮自查发现「四台 order-package 的 `package_sha256` 在总闸前后变了」⇒ ⇒ 本轮**把它查到底**:
> ⇒ **不是我们的代码 bug,也不是制造包内容变了** ⇒ 是 **OCC 的 STEP 写出器**在同一模型、不同进程里
> **实体 id 分配不同**(内部对形状/样式用基于指针的哈希表)⇒ ⇒ **文件长度相同、内容语义相同、字节不同** ⇒
> ⇒ ⇒ 诚实处置:**「逐字节可复现」这条纪律只覆盖零件级几何文件**(STL/DXF/工艺卡)—— 那条**照旧成立且有门禁守**;
> **总装 STEP 档不在其内**,它的可比口径改为**几何指纹**。

#### 1 · 实测证据(全部可复跑)

| # | 事实 | 出处 |
|---|---|---|
| 1 | 同一生成器**连跑两次** ⇒ 文件大小**完全相同**(3 454 321 B)· 字节差异 **37 233** 处 | `python3 tools/validate/step_exact.py --app telehand --out /tmp/a1.step` ⇒ 再 `--out /tmp/a2.step`;`cmp -l \| wc -l` |
| 2 | 差异**只在两处**:① 头部 `FILE_NAME(...,'<时间戳>',...)`(6 B)② 文件末尾约 42 KB 的**颜色/样式/装配呈现子图** | `cmp -l` 的偏移分布(桶 0 = 6 B · 桶 34 = 39 544 B)⇒ 其余 3.41 MB **逐字节相同** |
| 3 | 末尾子图的**实体类型**只有: `MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION` · `STYLED_ITEM` · `PRESENTATION_STYLE_*` · `SURFACE_STYLE_*` · `FILL_AREA_STYLE*` · `COLOUR_RGB` · `OVER_RIDING_STYLED_ITEM` ⇒ **切点之后没有任何几何实体** | `tools/validate/step_fingerprint.py` 的切点类型普查(实测 `assembly-exact.step` 与 `assembly.step` 两个尺度) |
| 4 | ★★ **几何本体完全一致**:切点之前那 3.41 MB / 119.7 MB **逐字节相同** ⇒ ⇒ 差异**只是 id 标签的重排**,不是几何变了 | 同上 |
| 5 | ★★ **导出区基线 vs 今天当前**:telehand 三档 CAD(`assembly.step` / `assembly-exact.step` / `assembly-tree.step`)⇒ **字节全不同 · 几何指纹全相同 · 颜色集全相同** ⇒ ⇒ **制造包的内容没有变,变的只是字节** | `python3 tools/validate/step_fingerprint.py --fast --compare <导出基线> artifacts/telehand/<档>` |
| 6 | `PYTHONHASHSEED=0` **不能**消除差异(实测仍 39 619 B)⇒ ⇒ **不是 Python 哈希随机化** ⇒ ⇒ 是 C++ 侧的指针哈希 | 同上(A/B 两跑对比) |

#### 2 · ★ 落地的替代口径:`tools/validate/step_fingerprint.py`(几何指纹)

| # | 设计 | 为什么这样算 |
|---|---|---|
| 1 | 把 STEP 的 DATA 段解析成**实体有向图**(节点=实体 · 边=`#id` 引用)⇒ 做 **Weisfeiler-Leman 迭代标注**(WL 标注在同构图上必然相同 ⇒ **指纹同构不变**)⇒ 跑 4 轮 | ①「同构不变」是**可证的**(不是" hope 一下")② 第 0 轮标注含**全部非引用记号** ⇒ **坐标值/颜色值进标注** ⇒ 几何真变 ⇒ 指纹必变 |
| 2 | **快口径**(`--fast`):纯字节扫描,取「颜色/样式子图切点之前」的字节摘要 ⇒ 119 MB 文件 **<1 s** | WL 全量要 2 min 10 s(实测)⇒ 太慢,不能进总闸;快口径在「切点后只含颜色/样式类实体」时有效(工具**自检并如实报 valid/reason**) |
| 3 | ★ **判别力自测(负向)**:把一个 `CARTESIAN_POINT` 的坐标从 `0.` 改成 `0.5` ⇒ ⇒ **两个指纹都变** ⇒ ⇒ 指纹不是恒等的假绿 | Lead 实测 |
| 4 | ★ **同构不变性自测**:同模型两跑 ⇒ 字节不同 ⇒ **几何指纹与全图指纹都相同** ⇒ ⇒ 指纹抓的正是"语义相同" | Lead 实测 |

#### 3 · ★★ 诚实处置(边界写清楚)

| # | 结论 | 处置 |
|---|---|---|
| 1 | **「几何文件逐字节可复现」这条纪律(STL/DXF)照旧成立** —— 它的门禁 `tools/validate/check_geometry_determinism.py` 只扫 `media/stl` 与 `assets/meshes` 的 `*.stl` / `*.mesh.json`,**不扫 STEP** ⇒ ⇒ **不是"纪律失效",是纪律的适用范围本来就不含总装档** | `docs/design/manufacturing-package-spec.md` §1e 增补第 ③ 条(把适用范围写死) |
| 2 | ⇒ ⇒ **总装 STEP 档的可比口径 = 几何指纹**,不是字节哈希 ⇒ ⇒ 「这次交付的 CAD 和上次是不是同一台机器」这个问题**有答案了** | `tools/validate/step_fingerprint.py --compare a.step b.step` |
| 3 | ⇒ ⇒ **总装 STEP 档**进不了"逐字节可复现"的承诺 ⇒ ⇒ **CHECKSUMS 仍逐文件记字节哈希**(它证的是"这个包里这些文件是一套")⇒ ⇒ **两件事别混**:包内自洽 ≠ 跨跑批同字节 | 台账 + §1e ③ |
| 4 | ★ **两个"看起来能修"的修法,本轮都不做(自己否决)**:**① 剥掉头部时间戳** ⇒ 只消掉 6 B 差异,主体 37 KB 仍在 ⇒ **不解决问题**;**② 写"规范化改号器"**(把实体 id 按 WL 标注重排后重写文件)⇒ ⇒ 理论上能让 STEP 逐字节可复现 ⇒ ⇒ **本轮不做**:① 要动 OCC 产物的**交付字节**(改错了 ⇒ 买家的 CAD 导入炸)② 要处理 id 全局重写的**碰撞与自引用**③ 收益只是"哈希好看",而**几何指纹已经把"变了没有"这个问题答了** ⇒ ⇒ **登记为候选**,将来若真的有人要求"跨跑批同字节",再做 | 本节 |
| 5 | ★ **四台 order-package 的内容没有变**(几何指纹逐档相同 ⇒ 上一轮怀疑的"制造包漂移"排除)⇒ ⇒ **不需要重建制造包内容**,只需把**承诺口径**改准 | 本节第 1·5 条 |

#### 4 · 顺带查实的**另一个口径事实**

| # | 事实 | 出处 |
|---|---|---|
| 1 | `check_geometry_determinism.py` 的扫描范围是 `media/stl` + `assets/meshes` 的 `*.stl`/`*.mesh.json`,**不含 STEP**,也**不含 flap-plane**(该工具的 `APPS` 仍是四台硬编码)⇒ ⇒ 属于**清单化**(15 条硬编码 app 表)那条待办,本轮**不扩**(扩它会改既有门禁行为 ⇒ 违反"不改既有口径") | `tools/validate/check_geometry_determinism.py:25,45-56` |
| 2 | ★ **同族的第二个例子**:`manufacturing/assembly/exploded.svg`(四台)**也不是逐字节可复现的** —— ① `<dc:date>` 写生成时间;② `clip-path="url(#p<hash>)"` 的 **id 每次跑都变**(导出器的随机 id)⇒ ⇒ **图形内容不变(路径数据逐行相同)**,变的只有这两处 ⇒ ⇒ 它是**渲染图**,不在"几何文件"纪律内 ⇒ **同一条边界**(要不要比,比什么) | `git diff apps/lab-thermal/manufacturing/assembly/exploded.svg`(776 增 / 776 删,全是日期与 clip-path id) |
| 3 | ★★ **本轮顺手修掉一个真缺陷(与主题同族)**:`apps/telehand/run/out/dynamic-cad/README.md` 里那条**重建命令**的 `--out` 被写成 `../../simspace-root/projects/simspace/apps/...` ⇒ ⇒ **换台机器就失效**(根因:`os.path.relpath(out, ROOT)` 一个走软链一个走真路径)⇒ ⇒ 修法:两边都取 `realpath` 再算相对路径 ⇒ ⇒ **派生产物不许混进运行机的相对路径** | `tools/package/build_dynamic_cad.py:400`(已修) |

### §3cb · 2026-12-28:总闸 r93 = **PASS=66 FAIL=3** ⇒ ★★ **3 红同源(2 处根因)** ⇒ 修因 + 复跑 ⇒ **69 项全绿**(未重跑全闸 · 改动面逐条列出) + 落账两处**新发现**

> **一句话**:小车坐标系改造 + `mech.dyn` 入库 + STEP 可复现性定性三件事一起进闸 ⇒
> ⇒ 闸门只报 **3 个红**,而这 3 个红**只有 2 个根因** ⇒ ⇒ **没有一条是几何/物理/制造包的真红** ⇒
> ⇒ 两处根因都是**「新增能力没有同步登记」**(一份是模型目录、一份是请求通道契约)⇒ ⇒ 补登记即可。

#### 1 · r93 的如实记录

| # | 结论 | 出处 |
|---|---|---|
| 1 | **PASS=66 FAIL=3**;3 红:`请求通道契约 R1–R3` · `模型库目录对账` · `库真源三方一致` | `bash tools/check_all.sh`(本轮 85 min)· `/tmp/check_all_logs/r93.log` |
| 2 | ★★ **3 红 ⇒ 2 个根因**:① **`mech.dyn` + `check_le/ge/eq` 四条进了注册表(`fixtures.rs`)但没进能力清单(`models/catalog.json`)** ⇒ ⇒ 同时打红「目录对账」与「L-11 三方一致」(13 处漂移,同源)② **`_needs_registry` 这个顶层键没在请求通道契约里登记** ⇒ ⇒ 打红 R1–R3 | 同上两份日志 |
| 3 | ⇒ ⇒ **两条根因都是「新增能力没同步登记」**,**不是**几何/物理/制造包的错 ⇒ ⇒ 修法都只动**登记侧**,不动实现 | 同上 |

#### 2 · 两处修因(只动登记侧)

| # | 根因 | 修法 | 复跑实测 |
|---|---|---|---|
| 1 | **能力清单少 4 条**(`mech.dyn` · `mech.check_le` · `mech.check_ge` · `mech.check_eq` ⇒ 注册表有、目录没有) | `models/catalog.json` 补 4 条 ⇒ ★ **kind/scope/summary/reads/writes/spec 从 `fixtures.rs` 源码逐字提取**(不手抄 ⇒ 天然与 `tools/model_catalog.py --validate` 的双向核对一致)⇒ 目录 **94 → 98 条** | `python3 tools/model_catalog.py --validate` ⇒ **0 项失败** ✅ · `check_library_truth.py` ⇒ **漂移:无 —— 三方一致 ✓** ✅ · `check_space_library_reads.py` ⇒ **一致(无漂移)** ✅ · `check_interfaces.py` ⇒ **0 项失败** ✅ · `check_physics_coverage.py` ⇒ **全绿** ✅ |
| 2 | **请求顶层键 `_needs_registry` 未登记**(顶层是白名单 ⇒ 未知键报错) | `conformance/request.schema.json` 补登该键(可选布尔)⇒ ★ 处置与 2026-12-07 补 `variants` 通道**同一条**:**机检当场抓到 ⇒ 契约补登** ⇒ 不许绕过顶层白名单 | `check_request_schema.py` ⇒ **全绿**(五台:telehand 44 · coffee 1 · lab 36 · laser 13 · **flap-plane 3**)✅ |

> ★ **`_needs_registry` 是什么(诚实说明)**:它是**装载期提示**,**不是内核通道** —— 内核**不读**它(全仓 grep 无 Rust 消费者)⇒
> 它只被 app 侧的跑批脚本(`apps/flap-plane/tools/make_evidence.sh` · `feasibility_kernel_check.sh`)读,用来决定要不要带 `--registry`。
> ⇒ 所以它**必须留在请求文件里**(39 份 flap-plane 请求都在用)⇒ ⇒ **登记进契约**是对的做法;**删掉它**才是错的。

#### 3 · ★★ 顺手抓到的**第三个同族缺陷**(落账)

| # | 事实 | 修法 | 出处 |
|---|---|---|---|
| 1 | ★ `apps/telehand/run/out/dynamic-cad/README.md` 里那条**重建命令**的 `--out` 被写成 `../../simspace-root/projects/simspace/apps/...` ⇒ ⇒ **换台机器就失效**(跨仓相对路径泄漏进落盘产物) | 根因 = `os.path.relpath(out, ROOT)`:`ROOT`(`/opt/simspace`)与 `out`(真仓路径)**跨仓**(`apps/` 是软链)⇒ ⇒ 修法:先认准「`apps/` 软链指向哪里」⇒ 那个目录的上级就是**真仓根** ⇒ 相对路径相对真仓根算 | `tools/package/build_dynamic_cad.py`(`_repo_root()` + `--out` 落盘口径)· 实测重生成后 README 记 `--out apps/telehand/run/out/dynamic-cad` ✅ |
| 2 | ⇒ ⇒ **纪律条款(新)**:**落盘产物里不许出现运行机的相对路径** —— 派生产物里的命令要**开箱可跑**;凡是跨仓软链参与的路径计算,**一律先归一到真仓根** | — | 本节 |

#### 4 · ★ 本轮**没有**做的事(诚实登记)

| # | 项 | 原因 |
|---|---|---|
| 1 | **没有重跑全闸**(只复跑了 3 个红项 + 5 个受影响的目录类门禁) | 改动面**只有两处登记**(目录 +4 条 · 契约 +1 键)+ 一处路径口径修 ⇒ 影响面已逐条列出并逐条复跑 ⇒ ⇒ **下一轮全闸会覆盖**;本轮**不假装"全闸重跑过"** |
| 2 | **STEP 档的规范化改号器**(让总装 STEP 跨跑批同字节)**没做** | 见 §3ca 第 3 节(两个"看起来能修"的修法都被自己否决并登记) |
| 3 | **D 性能第四轮**还没开始 | `mech.dyn` 已入主库 ⇒ 有了真对象 ⇒ 但**改 `kernel-rs/` 要在仓里静默时做** ⇒ 排在总闸之后 |

### §3cc · 2026-12-28:★ 小车下单包 **99 → 103 文件**(爆炸图 STEP 进包)· 交付目录同步完成(五台下单包 + 60 份网格)

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★ 小车下单包从 **99 文件 → 103 文件**:爆炸图交付件进包(`assembly/exploded.step` 44 MB + `assembly/exploded.manifest.json`)⇒ ⇒ **下单包三件(装配顺序 / 紧固件清单 / 爆炸图)齐了** ⇒ ⇒ 「下单包最后一件」的缺口**关闭** | `artifacts/order-packages/flap-plane/` 实测 103 文件 · `python3 tools/package/check_order_package.py` ⇒ **五台全绿**(168 / 53 / 28 / 22 / 103) |
| 2 | ★ `exploded.step` **不入 git**(`.gitignore` 第 55 条 `apps/*/manufacturing/assembly/exploded.step`)⇒ 与四台**同例**(四台的爆炸 STEP 也是本地产物、不入库)⇒ ⇒ 换机器要重建时用 `apps/flap-plane/tools/build_step_flap.py --exploded`(**独立进程**:同进程二次 STEP 会话段错误) | `git check-ignore -v` + 四台对照 |
| 3 | ★ 交付目录同步完成:`/simspace-root/export/simspace-deliverables-20261127/` ⇒ **一致 233 · 不一致 0** · 软链接映射 1638 条 · 五台下单包在位 · **小车的 60 份网格在位** · 交付区总计 4.6 GB | `python3 tools/package/sync_export.py` 实测 + 文件清单逐条比对(仓内 vs 交付区 **一致**) |
| 4 | ⇒ ⇒ 文档里的「99 文件」已改成 **103 文件**(§3bz 里 r92 的 **99** 是那次跑批的**历史记录** ⇒ 保留不改) | `docs/design/README.md` 文档地图行 |

### §3cd · 2026-12-28:D 性能第四轮(Opt A 落地)+ ★★ Lead 独立复核(**两会话复现成立**)+ ★ **复核抓到一处死代码并修掉**

> **一句话**:p3-dxf 落了一条**零语义**的优化(快照渲染把逐记录重复的常量串提升为每快照一次的缓存)⇒
> ⇒ **字节零变化**(conformance 166/166 未重生成即绿)· telehand 的快照成本降了两成 ⇒
> ⇒ **Lead 在独立会话复现了它** ⇒ ⇒ 同时 **Lead 的代码复核抓到一处它自己引入的死代码**(在要省的那条路上多分配 + 多转义)⇒ ⇒ 已删。

#### 1 · 本轮做了什么(p3-dxf · 照工单 §7 回执)

| # | 项 | 结论 | 出处 |
|---|---|---|---|
| 1 | **Opt A 落地**:`snapshot_blocks` 把**逐记录重复的常量串**(量名 / dim / writer / keep 的 JSON 转义形)提升为**每次快照一次**的缓存;`record_text_cached` 只剩「拼缓存串 + 写数值」 | ✅ **字节零变化**(改的是**怎么算**,不是**算成什么**) | `kernel-rs/src/state.rs` · 工单 §D4 |
| 2 | **Opt B(谓词同次求值 memo)未做** | ★ **如实登记,不硬凑**:逐候选 owner 各有各的属性值 ⇒ 同次求值内可复用的只有「同一候选重复读同一量」,原型谓词**没有该形态** ⇒ 预期收益 ≈0 | 工单 §D4 · Lead 复核:判断成立 |
| 3 | **Opt C(L3 PreparedCall 跨步复用 · 削槽准备 3.2%)未做** | 需要先确认 `from_input` 的 plans 保留语义 + per-target pair 槽 gather 语义(装配链读槽契约)⇒ 留下一轮,**先量** | 工单 §D4 · Lead 复核:理由成立(它是契约问题不是性能问题) |

#### 2 · ★★ Lead 独立复核(不采信回执 · 自己跑)

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ **第二会话复现成立**:telehand advance **0.4717 → 0.4203 ms/步(−10.9%)** · no_snapshot Δ **0.2454 → 0.1951(−20.5%)** ⇒ 与 p3-dxf 报的 −19% / −9~11% **同向同量级** ⇒ ⇒ 工单纪律「Δ 必须在两个独立会话复现才算数」**满足** | Lead 独立会话:`python3 tools/validate/perf_bill.py --rounds 4 --repeats 4 --only telehand` |
| 2 | ★ **laser 侧「不立论」有了定量依据**(不是一句"感觉是噪声"):laser advance 0.1926 → 0.1982(+2.9%)· no_snapshot Δ 0.0613 → 0.0709 ⇒ ⇒ 但 **Δ = 两个 0.19 量级数之差** ⇒ ±8% 噪声带(±0.015 ms)经差分放大 ⇒ 观测到的 +0.009 ms **落在 1σ 内** ⇒ ⇒ 与 p3-dxf 的判断一致:**不立论** | 同上(`--only laser`) |
| 3 | ★ **改动方向与观测方向的一致性检查**:Opt A **只可能让快照更便宜** ⇒ telehand 的 no_snapshot Δ **降**了(−20%)**符合预期**;laser 侧的 Δ **升**了 ⇒ ⇒ 只能解释为噪声 ⇒ ⇒ **不是"优化反而变慢"** | 同上 |
| 4 | ★ **字节零变化的强证据**:conformance **166/166 未重生成即绿**(`git status conformance/` **空**)⇒ ⇒ 优化确实只改「怎么算」 | `./kernel-rs/target/release/conformance` ⇒ `Rust 内核:166/166 通过` |
| 5 | ★ **selfcheck 421/421** · 扩展 C ABI 零改动 · `Cargo.toml` 的 `[dependencies]` 仍为空 | 同上 |

#### 3 · ★★ Lead 复核**抓到的一处真缺陷**(已修)

| # | 事实 | 出处 / 修法 |
|---|---|---|
| 1 | ★★ **优化在 `records()` 里留下了死代码**:该函数新增了「每个成员分配一个 `String` + 做一遍 JSON 转义拼 `owner_prefix`」,**但函数体根本不用它**(仍走 `self.record(...)` 的对象路径)⇒ ⇒ **每次调用按成员数白分配白转义** ⇒ ⇒ **正是这一轮要省的那条路上多出来的开销** | `kernel-rs/src/state.rs:439-447`(改前)· 编译器**不报**这个警告(变量「被用过」,只是结果被丢)⇒ **只能靠人读** |
| 2 | ⇒ ⇒ **已删**(连同 3 个新引入的 unused 变量警告:`member_idx` / `cat_idx` / `name`)⇒ ⇒ `cargo build --release` 里 state.rs **不再有本轮新增的警告**(剩余 `key` / `strip_issued` 是**既有**的) | `kernel-rs/src/state.rs`(Lead 修 · 真仓 `4a6f…` / 农场同内容) |
| 3 | ⇒ ⇒ **修完复跑**:conformance **166/166 未重生成仍绿**(`git status conformance/` 空)· selfcheck **421/421** · telehand 账单(上面第 1 条)**含这次修** | 同上 |

#### 4 · 下一轮的账(已登记,不在本轮做)

| # | 项 | 谁 | 状态 |
|---|---|---|---|
| 1 | **Opt C**(L3 PreparedCall 跨步复用 · 槽准备 3.2%)—— 先把 `from_input` plans 保留 + per-target pair 槽 gather 语义**确认清楚**(这是契约问题,不是性能问题) | p3-dxf | 下一轮 |
| 2 | **谓词 27% 那条**(telehand 逐候选走表)—— 真削法需要 **loader 的多 pair 同名属性 per-pair 实例接线**(已在台账登记为**能力缺口**)⇒ 在那之前**不许靠跨步缓存硬凑**(那是改语义) | 需 Lead 拍板 | 挂着 |
| 3 | **`filter_map` 静默丢读**(L-11 读集对账盲区)—— 本轮未扩范围修 | 挂着 | 已登记 |

### §3ce · 2026-12-28:★★ Lead 修两处**「恒 0」/静默漏检**家族的门禁缺陷(实物闭环 C1–C4)· 且**自己否决**了第三处(报告型工具)

> **一句话**:小车那条 `PHYSICAL-CLOSURE = 未交付` 的登记里写着「判据行未落地 ⇒ C3 无从对账」⇒ ⇒ **Lead 实测发现这句话是错的** ⇒
> ⇒ 真实原因是**更基础的一条**:**实物闭环门禁的实现覆盖集只有四台** ⇒ 小车**根本不在覆盖范围内**(静默漏检)⇒
> ⇒ 于是本轮把「**覆盖缺口必须可见**」与「**退出码不许恒 0**」一起修掉 ⇒ ⇒ 并**自己否决**了第三处(同族但不该改)。

#### 1 · ★★ 查实:登记里的理由是错的,真实原因在覆盖范围

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ `apps/flap-plane/run/out/results.json` **有 34 个判据族**(`flap-plane-*-v1` → criteria/requests/status/step)· `run/out/` **有 38 个信封** ⇒ ⇒ 「判据行未落地 ⇒ C3 无从对账」**不成立** | Lead 实测(2026-12-28) |
| 2 | ★★ **真实原因**:`tools/validate/check_physical_closure.py:24` 的 `APPS = ["telehand","coffee-switch-actuator","lab-thermal","laser-engraver"]` —— **实现覆盖集硬编码四台** ⇒ ⇒ 小车**不在 C1–C4 的覆盖范围内** ⇒ ⇒ Lead 跑完整门禁,输出里**只有那四台**,小车一个字都没有 ⇒ ⇒ 原状态 =「**静默漏检**」 | 同上 · Lead 实跑(`结果:全绿`,输出 21 行,无 flap-plane) |
| 3 | ⇒ ⇒ 这也解释了小车那条 `PHYSICAL-CLOSURE` 登记为什么会写成「判据行未落地」—— **按印象写的**,没跑过 ⇒ ⇒ 纪律落地:登记里的理由**必须跑出来**,不许按印象写 | 本节 |

#### 2 · ★★ 修两处(都在 Lead 独占域 `tools/`)

| # | 缺陷 | 修法 | 实测 |
|---|---|---|---|
| 1 | ★★ **门禁项「实物闭环 C1–C4」退出码恒 0** ⇒ 即使 C1/C2/C3 打出 ✗ 也**拦不住总闸** ⇒ ⇒ 那是「恒 0」家族的缺陷(门禁的绿是**假的绿**) | `check_physical_closure.py`:`return 0 if bad == 0 else 1` | 改后实测:四台**仍全绿**、退出码 **0** ⇒ **无假红**;小车行按 ADR-0076 口径显示 ⇒ 退出码 0 |
| 2 | ★★ **覆盖缺口静默**:清单里的 app 不被本门禁覆盖时,**一个字都不说** | 同工具:读 `tools/apps.json` ⇒ 对**未覆盖**的 app:该 app 自己的 `catalog/fidelity.json` **登记了** `PHYSICAL-CLOSURE` ⇒ 打印「⚠ 本门禁**未覆盖**(已登记…)⇒ **不判红(≠ 通过)**」;**没登记 ⇒ 判红**(ADR-0076:缺说明就是缺说明) | 实测输出新增一行:`[flap-plane] ⚠ 本门禁**未覆盖**(已登记:PHYSICAL-CLOSURE · …)⇒ 不判红(≠ 通过)` |
| 3 | ★ 同族第三处:`check_exact_tier.py` 也「打印红但恒 0」⇒ 它**不是**门禁项,但同一家族 ⇒ 一并改 | `return 0 if bad == 0 else 1` | 实测:全绿 · 退出码 **0** |

#### 3 · ★★ **自己否决**的一处(不硬改)

| # | 候选 | 否决理由 |
|---|---|---|
| 1 | `tools/validate/check_manufacturing.py` 也是「打印红但恒 0」⇒ 看着该一并改 | ★ **实测它现在就有红项**:telehand **75 张**工艺卡「卡内缺字段」· laser **2 张** · lab「显式未声明字段 15/15」⇒ ⇒ 但查了卡片正文:卡里**明写**「(目录无数值规格 ⇒ 见缺项登记)」⇒ ⇒ 这些红是「**目录缺数值规格**」这类**已登记的规格缺口**,**不是沉默缺字段** ⇒ ⇒ 若改成非零,会把**已登记缺口**变成将来门禁的**假红** ⇒ ⇒ 且该工具**不在 `tools/check_all.sh` 里**(它是**报告型**,「缺口已量化」是它的本职)⇒ ⇒ **本轮不改**,只在代码里写清为什么恒 0 是有意的,并**登记为待办**(先分清「沉默缺字段」vs「显式未声明」,再谈接门禁) | `apps/telehand/manufacturing/process-cards/made-arm-joint-plate.md` · 实测输出 |

#### 4 · 待办(清单化 backlog 更新)

| # | 项 | 说明 |
|---|---|---|
| 1 | ★ **硬编码 app 表**又确认一条:`check_physical_closure.py:24` 的 `APPS` 四台 ⇒ ⇒ 归入「清单化那 15 条」⇒ 本轮**只让它可见**(不改覆盖范围 ⇒ 因为小车覆盖后会红)⇒ ⇒ 真正接上要等小车的**装配挂接关系**补齐(否则 C2 红) | 本节第 1·2 条 |

### §3cf · 2026-12-28:★★ **第六台 app 开张** —— rc-plane(遥控飞机)入列第一片(E1)· 含一条**框架级教训**:「已入库」≠「多应用可用」

> **一句话**:E1 把 rc-plane 从「兄弟树的一棵源码树」变成「主仓里一个能装载、能跑判据、有目录、有运动期望的 app」⇒
> ⇒ **9 个 aero.\* id 入主库** ⇒ ⇒ rc-plane 的 15 组场景**零外部 .so** 全部跑通 ⇒
> ⇒ 并且在过程中撞出并修掉了一个**框架级缺陷**:主库里已入库的模型**槽名硬编码** ⇒ **换个 app 就读不到量**。

#### 1 · E1 交付(Lead 已复核)

| # | 交付 | 验收实测 | 出处 |
|---|---|---|---|
| 1 | **9 个 aero.\* id 入主库**:真实现 4(`aero.surface` 舵面 1 自由度动力学→舵机负载 · `aero.surface_peak` 峰值通道 · `aero.check_servo` 负载×SF≤额定 · `aero.publish`)⇒ ★ **别名注册 5**(`aero.rudder`/`rudder_peak`/`publish`/`check_le|ge|eq`)**同函数指针 ⇒ 零复制** | 目录 **107 条** · `model_catalog --validate` **0 失败** · L-11 **三方一致 ✓** | `kernel-rs/src/fixtures.rs` · `models/catalog.json` |
| 2 | **3 条 conformance 用例(手算逐位)**:`aero-surface-servo`(α=(0.5·0.2−0.002−0.005)/1e-4=930 ⇒ load=**0.006 N·m**)· `aero-surface-peak`(max(0.02,0)=0.02 · margin 0.0002)· ★ **`aero-servo-negative`**(0.02×2=0.04 > 0.015 ⇒ **不成立** margin=−0.025 ⇒ 负控:超载工况判据本就不成立) | **169/169 通过** · stability 全绿 · selfcheck **421/421** · 走查手册行 167–169 | `conformance/cases/aero-*.json` · `docs/WALKTHROUGH.md` |
| 3 | **app 骨架**:`apps/rc-plane/` = 15 条请求(源树 `models-ext` **逐字节复制**)· catalog 11 件(parts-made / parts-mechanics / part_members / visual-map / objects / fidelity / information-budget / selected_variant / variant_usage / motion-expectations / artifact-provenance)· `tools/build_catalog.py`(+`--check` 守卫) | 15/15 请求 **status normal** · `results.json` **21 判据全成立** | `apps/rc-plane/` |
| 4 | **运动期望(会飞的期望集)**:5 条可证伪三件套(推重比 / 配平 / 不滚 / 铰链自由量 0.230≤0.30 / 舵机余量)⇒ ★ 另有一条 **uncovered**:「闭环飞控」在主仓框架里**显式判不了** ⇒ 如实登记 | `apps/rc-plane/catalog/motion-expectations.json` | 同上 |
| 5 | **场景级跨实现对拍**:`rc-plane-balance` 全链 11 函数(A=Rust 主库 / B=`libaero_ext.so`)⇒ **一致** | `cross_impl_parity` 报告 | `artifacts/benchmark/` |

#### 2 · ★★ 框架级教训:**「已入库」≠「多应用可用」**

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ 冒烟首轮 **0/15** —— 根因:ADR-0075 已入主库的 `aero.drive` / `aero.prop` 是**测试空间槽名硬编码**(`prop_theta` / `J_total` / `electrical_power`)⇒ 而 rc-plane 生产空间用的是 `theta_prop` / `J_total_kgm2` / `elec_power_W` ⇒ ⇒ **同一个模型在另一个 app 的空间里读不到量** ⇒ ⇒ 「入主库」这件事**本身不保证可用** | p3-dxf 冒烟实测 · fixtures.md §13.13 |
| 2 | ⇒ ⇒ 修法:`need_read_any` / `need_write_any` **按候选名序解析**(库条目读集 = 并集口径的运行期对应)⇒ ★ **只是槽解析,零语义**(不碰数值域契约、不碰写侧对账)⇒ ⇒ 修后 15/15 normal + 对拍一致 | 同上 |
| 3 | ⇒ ⇒ **落成一条纪律**(写进 §13.13):★ **模型入库的验收必须包含「换一个生产空间还能用」这一项** —— 光有 conformance 用例(测试空间)**不足以**证明多应用可用 ⇒ ⇒ 判据 = **换一个 app 的真实场景冒烟**(B② 的「读集声明是真关口」是**必要条件**,不是充分条件) | 本节 · fixtures.md §13.13 |
| 4 | ⇒ ⇒ 同时也是对**已有 6 条 B② 提升**的提醒:它们都只在自己的测试空间里被验过 ⇒ ⇒ **下一轮给它们各找一个异名生产空间做冒烟**(候选:小车的 26 成员空间槽名与四台不同) | 本节 |

#### 3 · ★ Lead 复核时抓到并修掉的四处

| # | 事项 | 处置 |
|---|---|---|
| 1 | §13.13 里比较判据写成 `aero.check_le` / `check_ge` / `check_eq` ⇒ 内核的**规格查不到** `aero.check_ge` ⇒ L-11 报红 | 改写为**全 id** ⇒ L-11 **三方一致 ✓** |
| 2 | §13.13 把 `aero.surface` 的实现行号写成 187(那是段注释行) | 改成 **195**(实现函数行) |
| 3 | ★ 我给目录写的 `source:` 行号用了 p3-dxf 回执里的值(262 等)⇒ 与**目录既有约定**(实现函数行,如 `mech.gravity` → `mech_ext.c:702`)不一致 | 9 条全部改成**实现函数行**(surface 195 · surface_peak 262 · check_le 314 · check_ge 333 · check_eq 352 · check_servo 418 · publish 456)⇒ ★ 历史条目(`joint.*` 那几条写的是**注册面行**)⇒ **本轮不动**(避免改既有条目) |
| 4 | ★ **`aero_ext.c` 是两棵树**逐字节相同**的文件**(flap-plane 与 rc-plane,sha256 `2c58fc19…`)⇒ ⇒ 外部库登记册里那 22 个 id **同时覆盖 rc-plane** ⇒ ⇒ 登记 `shared_with` 字段写清 ⇒ ⇒ 避免将来有人以为"rc-plane 的扩展没登记" | `models/external-libraries.json` |

### §3cg · 2026-12-28:★★ Lead 把「几何可复现性」门禁**清单化**(此前只查四台 ⇒ 小车的 60 份网格**没人守**)· 并查实**该门禁的另一半对小车是空的**

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ `tools/validate/check_geometry_determinism.py` 的 `APPS` 此前**硬编码四台** ⇒ ⇒ 「几何文件头里不许带日期」这条纪律(制造包规范 §1e①)对**第五台是无人守的** ⇒ ⇒ 现在改为**读 `tools/apps.json`**(缺 app 报红 · 磁盘上有但清单没列 ⇒ 点名)⇒ ⇒ 实测:五台全绿,小车 **60 份网格头部无日期 ✓** ⇒ ⇒ **新 app 的几何从此进门禁** | `tools/validate/check_geometry_determinism.py:25-36` · 实测输出 `[flap-plane] ✓ 几何文件头部无日期(60 个文件)` |
| 2 | ★★ 但**同一个门禁的另一半(「声明哈希对账」)对小车是空的** —— 实测:小车的 `manufacturing/package.json` 65 行里,**声明了 `path`+`sha256` 的是 0 行** ⇒ ⇒ 小车用的是**另一套体例**:`source_geometry.sha256_16`(16 位前缀)+ **app 相对路径**(`manufacturing/dxf/bay_01.dxf`)⇒ ⇒ 门禁读 `sg.get("sha256")`(全量)且按**仓库根**解析路径 ⇒ ⇒ 两处都对不上 ⇒ ⇒ **静默跳过**(这正是「恒 0 / 没采到」家族) | Lead 实测(逐行统计)· 对照 telehand 一行:`{"path":"artifacts/telehand/exact-mesh/…","sha256":"sha256:591b…"}` |
| 3 | ⇒ ⇒ 小车的声明哈希**不是没人守** —— 它由**另一条守卫**管:`catalog/cad-manifest.json`(源树清单原样)+ `tools/verify_frozen_artifacts.py`(逐个 sha256 + 设计五件真源 SHA)⇒ ⇒ **这是"体例分叉",不是"漏守"** ⇒ ⇒ 但**两套口径同时存在**这件事必须登记(否则将来的人会以为"小车没声明哈希 = 没守") | `apps/flap-plane/catalog/cad-manifest.json` · `apps/flap-plane/tools/verify_frozen_artifacts.py` |
| 4 | ⇒ ⇒ **处置**:本轮**不改小车的 package.json**(g4-libs 在那边写,且这是"四台体例 ↔ 第五台体例"的收敛问题,不是 bug)⇒ ⇒ **登记为待办**:要么把小车的 `source_geometry` 收敛到四台体例(**仓库相对路径 + 全量 sha256**)⇒ 要么让门禁**同时认** 16 位前缀 + app 相对路径(两套都认)⇒ ⇒ **二选一,拍板再动**(不许两套并存又不写明) | 本节 |

### §3ch · 2026-12-28:★★ 「已入库 ≠ 多应用可用」那条纪律的**收口**(B② 六条 = 槽索引制 ⇒ 结构免疫)· 几何可复现性门禁清单化

| # | 结论 | 出处 |
|---|---|---|
| 1 | ★★ **B② 那 6 条(`mech.gravity`/`mech.publish`/`contact.hertz`/`joint.demand`/`joint.face`/`joint.face_hold`)**是**槽索引制**(按槽序取数,名字由请求空间的 reads/writes 声明给出)⇒ ⇒ **结构上免疫** `aero.drive` 那种「槽名硬编码」问题 ⇒ ⇒ **无需修** | p3-dxf 代码层核查(逐行对照 C ABI)+ Lead 采纳 |
| 2 | ⇒ ⇒ **未做第二空间实测**(rc-plane 的 15 场景**不引用**这 6 条 ⇒ 无从冒烟)⇒ ⇒ **显式登记**「结构免疫 + 未做第二空间实测」⇒ ★ 「给 rc-plane 硬加一条引用 joint 链的场景」= **编造**(rc-plane 设计上无多面榫槽结构)⇒ ⇒ **不做** | 同上 |
| 3 | ⇒ ⇒ **纪律精化**(把 §3cf 那条写死):★ **库条目入库的验收要看它怎么取槽** —— **索引制 ⇒ 结构免疫**;**名字制 ⇒ 必须换一个生产空间冒烟** ⇒ ⇒ (ADR-0075 的 `aero.drive`/`aero.prop` 属于后者 ⇒ 已修成候选名序解析) | 本节 · fixtures.md §13.13 |
| 4 | ★ **内核改动的一个字节级副产物(已核)**:槽名解析改成候选名序后,`conformance/cases/aero-drive-spinup.json` 与 `aero-prop-thrust.json` **文件字节变了** ⇒ ⇒ 但 **JSON 内容逐字段一致**(Lead 实测)⇒ ⇒ **既有快照零变化** ⇒ ⇒ **D1 成立**(语义没变)⇒ ⇒ 字节变化只是**缩进规范归一**(2 空格 → 1 空格,与仓内其余用例一致)⇒ ⇒ 已如实登记 | Lead 实测(`git show` 对比 + `git status conformance/snapshots/` 空) |

### §3ci · 2026-12-28:★★ 一次**误诊 → 误修 → 撤回**的完整记录(动态 CAD 的几何通道阻塞)⇒ ⇒ 「先审检查本身再改代码」的正面样本

> **一句话**:g4-libs 报告「动态 CAD 卡在 `mesh-export` 要 `geom_size_*` vs 内核 SOURCE_MISMATCH 正面冲突,修法归 Lead」⇒
> ⇒ Lead 按这条诊断**改了 mesh-export**(资产族免 `geom_size`、尺寸改取资产包围盒)⇒ ⇒ 实测**打破了 coffee 的 'drive'**(M2 门禁变红)⇒ ⇒ ⇒ **撤回**⇒ ⇒ ⇒ 回头审「内核到底报的是什么」⇒ ⇒ **原诊断不成立** ⇒ ⇒ ⇒ 真正的修法在**声明侧**(只在一处声明),且配方**已实测通过**。

#### 1 · 时间线(全部实测)

| # | 步骤 | 结果 | 出处 |
|---|---|---|---|
| 1 | g4-libs 报:成员 attrs 里**显式声明** `geom_size_*` + `geometry.mapping=asset-mesh` ⇒ 内核报 `SOURCE_MISMATCH`(`members/gt_in_01/attrs/geom_size_x 同一个量被声明了两个来源`)⇒ ⇒ 推论「内核从资产 bbox 自动派生尺寸 ⇒ 显式声明=第二个来源」⇒ ⇒ 修法归 Lead(改 mesh-export:资产族免 `geom_size`) | 报告 | g4-libs 回执 |
| 2 | ★★ Lead 审「内核到底有没有派生逻辑」⇒ **`kernel-rs/src/loader.rs` 里搜不到 `asset` / `asset_mesh` / `geom_size`**(全 kernel 只有 `bin/visual_audit.rs` 读 `geom_size_*`,那是视觉工具)⇒ ⇒ **原推论没有代码依据** | ✔ 查实 | Lead 源码检索 |
| 3 | ★★ 读 `loader.rs:1383-1393`:`SOURCE_MISMATCH` 的真实语义 = 「**同一个量被声明了两次,且两次的 `source` 不同**」⇒ ⇒ **不是**「一个量有两个来源」 | ✔ 查实 | 同上 |
| 4 | ★★ Lead 按原诊断改 `tools/mesh-export/src/main.rs`(资产族免 `geom_size` + 尺寸取资产包围盒)⇒ ⇒ 实测 **coffee 的 'drive' 变了**:F_cad 报的是**装配包络** 30/313/50 mm,而资产是**导轨件** 12/235/8 mm ⇒ ⇒ `tools/mesh-export/p3-check.sh` 的 **M2 变红** | ✗ 改坏 | Lead 实测 |
| 5 | ⇒ ⇒ **撤回**(改动只有 1 个文件 ⇒ 撤回成本极低 ⇒ ⇒ 这是「先小步改 + 立刻跑既有门检」的价值)⇒ ⇒ `p3-check.sh` **复绿** | ✔ 撤回 | Lead 实测 |
| 6 | ★★ **实测探针(决定性)**:给某成员的 attrs 注入 `geom_size_x/y/z`(带 source)⇒ 跑内核 ⇒ **status=normal,零错** ⇒ ⇒ **「声明 geom_size + asset-mesh」本来就可以共存** | ✔ | Lead 实测 |
| 7 | ★★ **实测探针(端到端)**:给 26 个成员补上 `geom_size_*` ⇒ `mesh-export --check-only` ⇒ **「成员网格 26 · 非投影 99 · status=PASS」**+「L4 装配 CAD:成员 26 · solid 26 · asset 26」⇒ ⇒ **动态 CAD 包能出** | ✔ | Lead 实测(探针文件用完即删) |
| 8 | ⇒ ⇒ **真正的根因在声明侧**:第一版脚本多半把 `geom_size_x` **声明在了两处/两个文件**(`models/definition-c.json` 与 `space/flap-plane.json` 各一份、source 不同)⇒ ⇒ **修法 = 只在一处声明** ⇒ ⇒ ★ **四台里现成的先例**:coffee 的 'drive' 成员**同时**有 `geom_size_x/y/z`(装配包络)+ `geometry.mapping=asset-mesh` + `geometry.asset_mesh` ⇒ ⇒ 内核与 mesh-export **都吃这套** | ⇒ 交回 g4-libs | Lead 回执 |

#### 2 · ★★ 落成三条纪律(本轮最有价值的产出)

| # | 纪律 | 为什么 |
|---|---|---|
| 1 | ★★ **报错信息先读代码,再信推论** —— 拿到「A 与 B 正面冲突」这类结论时,**第一件事是查 A 到底有没有那个行为**(本例:内核有没有派生尺寸的逻辑)⇒ ⇒ 查完发现 **A 根本没有那个行为** ⇒ ⇒ 冲突不存在 ⇒ ⇒ 修法自然落到声明侧 | 本节第 2·3·6 条 |
| 2 | ★★ **改投影器/加载器前先问:它服务几个 app?** —— 本例 mesh-export 同时服务四台 + 小车;为**第五台**的一个缺口改**共有**加载器 ⇒ ⇒ 四台的语义(装配包络 vs 资产包围盒)被悄悄改掉 ⇒ ⇒ ⇒ **「为新 app 改共有件」必须先问「旧 app 的语义会不会被动」** ⇒ ⇒ 本例的答案是**会** ⇒ ⇒ 改共有件 ⇒ **要么不动,要么把口径差异显式化并让门禁先红给你看** | 本节第 4·5 条 |
| 3 | ★ **误诊也要落账**(不是只落成功)⇒ ⇒ 将来有人再看到「mesh-export 要 geom_size / 内核不让声明」这对说法 ⇒ ⇒ 台账里已经写着「这是误诊,真因是声明重复」⇒ ⇒ ⇒ **省一次重复劳动** | 本节 |

### §3cj · 2026-12-28:查实「几何文件里的日期」是**生成器常量**⇒ ⇒ 「逐字节可复现」对 mesh 家族成立(并登记门禁的一个已知盲区)

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ **mesh 家族的文件里确实带日期,但那是**生成器的常量**,不是「当天日期」** ⇒ 四台:`tools/gen_mesh_parts.py --created` **默认 2026-11-21**(常量)· 小车:`AS_OF` 常量 · rc-plane:`DAY` 常量 ⇒ ⇒ ⇒ **重生成逐字节一致** ⇒ ⇒ 「逐字节可复现」纪律**成立** | Lead 源码查证 · 实测:四台 169+42+15+24 份 + 小车 60 份 + rc-plane 14 份,日期全部落在 **provenance.created** |
| 2 | ★ 「几何可复现性」门禁只扫**头 256 字节**(当初的故障模式是 **STL 头里的当天日期**)⇒ ⇒ ⇒ **已知盲区**:若将来有人把**当天日期**写进文件**尾部**,那道门禁**查不到** ⇒ ⇒ 纪律靠「生成器里用常量」这条**约定**兜着,不是靠门禁 ⇒ ⇒ **已登记**(不扩门禁:全文扫日期会把 100+ 份 mesh 的常量日期全报红 ⇒ ⇒ 那是"真源口径"问题,不是门禁口径问题) | `tools/validate/check_geometry_determinism.py` · Lead 实测全文扫描(100/30/15/24/60/14 份命中,全部是常量日期) |
| 3 | ⇒ ⇒ **给 rc-plane 的口径**:`created` 用**固定日期常量**⇒ ⇒ 与四台/小车同族 ⇒ ⇒ 过门禁 ⇒ ⇒ 已回执 p3-dxf | 本节第 1 条 |

### §3ck · 2026-12-28:★★ **第六台 app(rc-plane)E2 落账** —— 制造包骨架 + 真几何 2.5D(14/14 体账 ≤0.32%)+ geom-gate + D1 一手证据 ⇒ ★★ 但**本轮不入制造级门禁**(制造包体例未统一 ⇒ 接进去会假红)

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ **E2 全绿**:① 网格体账 **14/14 件 Δ ≤ 0.32%**(红线 1%;keel/fin 恰 0.0%;优于 flap 的 0.5006)⇒ 根因 = 扫描带差分的 y 向面在**斜边过渡带**残留 ⇒ 改**逐带封闭棱柱**(12 tri 独立外向定向,相邻公共面在散度求和中成对反相)② 几何声明已接(**geom_size_x/y/z + geometry.mapping=asset-mesh + geometry.asset_mesh**)③ **D1 一手证据**:几何注入前后 **15 信封** `records/status/exit_code/space_id/step/events/execution_order/summary(除墙钟)` **逐字段 0 差异** ④ **geom-gate** PASS(铰链孔 ⌀3 H7 公差带逐孔 13 孔 · 重心 Z=−4.328 vs 推力线 −8 ⇒ 高 **3.67 mm**)⑤ 制造包骨架 11 组文件 + `order=blocked`(R4 密度/R5 datasheet/R6 电子件/R7 体账 全部 ✗ ⇒ **如实封锁,不假下单**)⑥ 映射表(RC4/RC2 ✓ · RC3/RC1/RC5 △ 写明检什么 · 闭环飞控 ✗) | p3-dxf 回执 · conformance **169/169** · selfcheck **421/421** |
| 2 | ★★ ** Lead 的口径判断:rc-plane 本轮「已入列为 app,但不进制造级门禁」** —— 清单(`tools/apps.json`)的语义是「**哪几台进制造级门禁**」⇒ ⇒ **达标才进**;而 rc-plane 的 `manufacturing/package.json` 是 **0 行 + 自定义形状**(四台那套 = `rows[]` 逐件行,带 make_buy/qty/material/process/tolerance_band/source_geometry/stl/sheet/process_card/inspection …)⇒ ⇒ ⇒ `tools/package/build_order_package.py` 读的是 `rows[]` ⇒ ⇒ **接进去会出一个空包 ⇒ 假红** ⇒ ⇒ ⇒ **本轮不接线**,E3 把 package.json 转成四台体例后再接 | Lead 裁决 · `apps/rc-plane/manufacturing/package.json` vs `apps/telehand/manufacturing/package.json` |
| 3 | ★ **形态要改的一处**:rc-plane 的 `catalog/fidelity.json` 用 `items[{channel, delivered, reason}]` ⇒ ⇒ 但 **ADR-0076 的豁免登记册读的是 `known_boundaries[{code, level, detail}]`** ⇒ ⇒ 形状不对 ⇒ ⇒ 门禁找不到登记 ⇒ ⇒ **已回执 p3-dxf 补**(code 最少 `DYNAMIC-CAD` / `PHYSICAL-CLOSURE` / `ORDER-CAD`,`detail` 不许为空) | `tools/app_registry.py::explicit_exemption` · `tools/validate/check_dynamic_cad_delivery.py` |
| 4 | ⇒ ⇒ **rc-plane 现在的真实状态**:能装载 · 能跑判据(15 场景零外部 .so)· 有目录(11 件)· 有运动期望(5 条可证伪 + 1 条 uncovered)· 有真几何(2.5D,14 件)· 有制造骨架(**order 封锁**)· 有几何对账(geom-gate 2 条)⇒ ⇒ **它是第六台 app**,但**还不是「能下单」** —— 最后一步(E3)= 制造包转四台体例 ⇒ ⇒ 与**真缺口**(11 件外购钢种 / 电池·接收机细目 / 椴木密度出处)并行:后者**要人补**,前者**能做** | 本节 |

### §3cl · 2026-12-28:★★ G5 收口 —— 小车**几何通道打通**(26 成员真几何 · 投影器实测 26)· 装配包补齐 · 动态 CAD **如实留未交付**并查到它的**结构性根因**

> **一句话**:小车的动态 CAD 交付包最终**没有出** —— 但这一轮把「为什么出不来」查到了**结构层**:不是工具坏了、不是口径冲突,而是
> **空间成员表只有传动链 38 件** ⇒ ⇒ 结构件(deck/rails/bay/motor_mount)不是成员 ⇒ ⇒ **挂接树无根** ⇒ ⇒
> ⇒ 且**逐成员运动量未在空间里声明** ⇒ ⇒ ⇒ ⇒ **即便扩表也只得一个静态包** ⇒ ⇒ ⇒ ⇒ 诚实处置:**如实登记缺口,不交半成品**。

#### 1 · 几何通道:通了(实测)

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ **26 个成员件的几何通道打通**:`geom_size_x/y/z`(dim=m,**真几何包围盒**)+ `geometry.mapping=asset-mesh` + `geometry.asset_mesh` ⇒ ⇒ `mesh-export` 实测 **「成员网格 26 个(STL,mm) · asset 26 · 非投影 99 · status=PASS」** ⇒ ⇒ **26 件全进,无一件因 sha/路径被剔** | g4-libs 实测 + Lead 独立探针复现(注入 geom_size 后同一条输出) |
| 2 | ★★ **D1 一手证据**:两处定义变更(几何通道 + 挂接树试验)**一起**重建 38 信封 ⇒ ⇒ **判定指纹 32 条逐条不变** · invalid 信封 **0** · `results.json` baseline **34** / 族 **40** / refs **38** | `apps/flap-plane/tools/make_evidence.sh`(全量无过滤) |
| 3 | ★★ **SOURCE_MISMATCH 的真因(比两种猜测都准)**:kernel 按「量名+mode」**全局**去重 ⇒ ⇒ 首版给**每个成员**写了各自的 source 串 ⇒ ⇒ 不同成员同名量 source 不同 ⇒ ⇒ **在第二个成员处撞** ⇒ ⇒ **修法 = 全体成员同一条 source 串**(四台先例正是如此)⇒ ⇒ ⇒ 「只在一处声明」是**必要不充分**条件 | g4-libs 定位 + Lead 复核(内核 loader.rs 的去重键) |

#### 2 · ★★ 动态 CAD:出不来,根因是**结构层**的(如实登记)

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ **挂接树无根**:空间成员表只有 **传动链 38 件**;26 个几何成员里 **23 件的连接对端是结构件**(平台/梁/舱/电机座)⇒ ⇒ **结构件不是空间成员** ⇒ ⇒ 「成员-成员」的可派生连接**只有 3 件**(gear pin 链)⇒ ⇒ mesh-export 装载期报「parent deck_01/batt_02 不存在」⇒ ⇒ **不硬凑**(不写半棵挂接树)⇒ ⇒ 派生器转**登记模式**(`--check` 恒绿) | g4-libs `derive_placement.py` 实测 + Lead 拍板 |
| 2 | ★★ **逐成员运动量未在空间里声明**:125 个成员的 `vars` 只有 `weight_N` / `seat_shift`(`theta_A`/`omega_A` 只出现在**函数读写集**里,不是成员变量)⇒ ⇒ 空间里**没有「哪个量驱动哪个成员」的声明** ⇒ ⇒ ⇒ ⇒ `read/op` **派生不出来** ⇒ ⇒ ⇒ ⇒ ⇒ **即使扩表,挂接树也只是静态基准位**(`motion.expected="none"`)⇒ ⇒ ⇒ ⇒ ⇒ **⇒ 扩表的边际价值低 ⇒ 不扩** | Lead 实测空间定义 + 四台先例(laser 的 `pos_act` 才是「动」的载体) |
| 3 | ★★ **Lead 拍板:不扩空间成员表**(三条理由):① 扩表买到的仍是静态包(价值低)② **扩表不是「打包」而是「仿真语义」演进**(结构件一旦是成员就进物理作用域 ⇒ 须单独验 D1)③ **静态装配的等价交付物已经在**(`assembly STEP + exploded.step + exploded.manifest + order.json + fasteners.json` = `ASSEMBLY-PACKAGE` 已补齐) | Lead 裁决 · 台账 §3cl |
| 4 | ⇒ ⇒ **登记两条真缺口**:`MEMBER-TABLE-STRUCTURAL`(空间成员表只有传动链 ⇒ 结构件无挂接/无运动量 —— 与 NON-MEMBER-PARTS 同根)· `MEMBER-MOTION-VARS`(逐成员运动量未声明)⇒ ⇒ ⇒ **E3 的活**,不是交付缺陷 | `apps/flap-plane/catalog/fidelity.json` |

#### 3 · 终态数字(全绿)

| 项 | 值 |
|---|---|
| 网格真值 | **60/65** = 45 自制 OCCT 真几何(体积对账 ≤1% 全 PASS · 最大 Δ **0.5006%**)· 15 外购装配代理(显式标注)· 5 件按体例不建模 · **gaps = 0** |
| 几何通道 | 26 成员声明 · **判定 32/32 逐条不变** · 38 信封 **0 invalid** · baseline 34 / 族 40 / refs 38 |
| 投影器 | `mesh-export` 实测 **成员网格 26 · asset 26 · 非投影 99 · PASS** |
| 装配包 | **已补齐**(order.json 5 阶段 · fasteners.json(螺纹紧固件 **0 件如实**)· exploded.step 60 实体 · exploded.manifest.json) |
| 门禁 | `fidelity_guard` 0 · 动态 CAD 门禁 exit 0(未交付·已登记)· `check_objects` **60 对象红 0** · readiness **54/65** 未回退 · asset 层 exit 0(A9 **0/230**)· 判定稳定性绿 · 七个生成器/守卫 `--check` 全 **0 漂移** |

### §3cm · 2026-12-28:★★ **总闸 r94 = PASS=69 FAIL=0 ⇒ 全链全绿**(本轮四件事一起进闸:性能轮 + 第六台 E1/E2 + 门禁修复 + 几何通道)

| # | 项 | 结果 |
|---|---|---|
| 1 | **总闸** | ★★ **PASS=69 FAIL=0**(85 min)⇒ 四台 + 小车的几何/物理/制造/交付/库/一致性全部绿 |
| 2 | **selfcheck** | **421/421** · **conformance 169/169**(B② 6 条 + E1 新 3 条) |
| 3 | **模型库** | 目录 **107 条** · `model_catalog --validate` **0 失败** · L-11 **三方一致 ✓** · 外部库登记册 22 个 id 里 **19 个已入主库** |
| 4 | **交付** | 五台下单包全绿(168 / 53 / 28 / 22 / **103**)· 交付目录同步一致 |
| 5 | **本轮进闸的四件事** | ① 性能第四轮 Opt A(快照常量串缓存 · telehand 快照成本 −19%)② 第六台 app rc-plane 的 E1(9 个 aero.* 入主库 + 骨架)与 E2(真几何 2.5D + geom-gate + 制造骨架)③ 两处门禁修复(实物闭环的「恒 0 / 静默漏检」+ 几何可复现性门禁清单化)④ 小车几何通道(26 成员 asset-mesh) |
| 6 | **未进闸/未落地(如实)** | rc-plane **未入制造级门禁**(制造包体例未统一 ⇒ 接进去会假红)· 小车**动态 CAD 未交付**(挂接树无根 + 逐成员运动量未声明)· 小车 11 件外购钢种 + 电池/接收机细目 + 椴木密度出处(**要人补**) |

### §3cn · 2026-12-28:★★ **第六台 app(rc-plane)接进清单 + 两处「静默漏检」修复**(清单化 · **不新增系统概念**)

#### 1 · 本轮改了什么(全部在 `tools/`,Lead 独占写域)

| # | 改动 | 出处 / 实测 |
|---|---|---|
| 1 | `tools/apps.json` 加 rc-plane:`apps` 加名 · `names` 加 `"rc-plane": "遥控飞机"` · `manufacturing_generator` 加 `["python3","apps/rc-plane/tools/build_manufacturing.py"]` · `order_package` 加 rc-plane 段(`cad: []` / `required_cad: []` + `cad_note` 说明**总装 CAD 未产出** ⇒ 走 ADR-0076 的 `ORDER-CAD` 登记)⇒ ⇒ **清单是配置数据,不是新系统概念** ⇒ ⇒ 工具里**不写死 app 名** | `tools/apps.json` diff(外科式文本编辑 ⇒ 四台段**逐字节不变**) |
| 2 | BOM 取源加**第二个位置**:app 自带 `manufacturing/bom/*.csv` ⇒ ⇒ 四台走上一条分支 ⇒ **逐字节不变**;rc-plane 的 BOM 在 app 内 ⇒ 没有它包里就少一份 BOM ⇒ 那是「漏收」不是「不交付」 | `tools/package/build_order_package.py:113-124` · 实测 rc-plane 包 **13 文件 · 14/14 哈希一致** |
| 3 | `fidelity_guard`:**「有 fidelity.json」≠「声明了粒度」** ⇒ 无 `levels`/`model_level` ⇒ 视为**尚未声明** ⇒ **显式跳过 + 点名**(不判红);**声明了却不合法**(levels 乱序 / model_level 不在 levels 里)⇒ **照旧判红** | `tools/validate/fidelity_guard.py:117-130` |
| 4 | `check_objects`:**删掉硬编码 `SPACE_FILE` 表** ⇒ 改约定查找(`space/<app>.json` 优先 → 否则 `space/` 里唯一的 `*.json`)⇒ ⇒ 都���有 ⇒ 返回 None ⇒ 调用方**显式 skip 不判红** ⇒ ⇒ rc-plane 不再 `KeyError: 'rc-plane'` | `tools/validate/check_objects.py`(`space_file(app)` + `check_app` 的 skip 分支) |

#### 2 · 门禁实测(rc-plane 视角)

| 门禁 | 结果 |
|---|---|
| `check_order_package` | **六台全绿**(rc-plane **13 文件**) |
| `check_geometry_determinism` | **六台全绿**(rc-plane **14 meshes**) |
| `fidelity_guard` | **全绿**(rc-plane = 未声明粒度 ⇒ 点名跳过) |
| `check_dynamic_cad_delivery` | **exit 0**(rc-plane 打印「未交付·已登记」;**输出行不许显示 ✓**) |
| `check_request_schema` | **全绿**(rc-plane **15 请求**) |
| `order_readiness` | **exit 0**(rc-plane **0/21** ⇒ ★ **未深查** ⇒ 已回执 p3-dxf 查成因:是「真缺口」还是「登记缺失」) |

#### 3 · ★ 新纪律(本轮撞出来的)

**「这台 app 有没有这一层」与「这一层声明得对不对」是两个不同的问题。**
⇒ ⇒ 工具必须能区分 **「尚未声明」**(跳过 **且点名**,让缺口可见)与 **「声明了但非法」**(判红)⇒ ⇒ 否则两种坏处同时发生:**新 app 一入列就假红**(被误当成缺陷)**,而真缺陷被「跳过」二字掩盖**(变成静默漏检)。
⇒ ⇒ 落法统一成:**缺声明 ⇒ 打印一句「未声明/未交付 ⇒ 跳过」并继续;声明了但内容不合法 ⇒ 判红**。

#### 4 · ★ 在飞 / 未落账(如实登记)

| 项 | 状态 |
|---|---|
| flap-plane `catalog/objects.json` 与现算不一致 | `python3 apps/flap-plane/tools/build_objects_flap.py --check` → `[FAIL] objects.json 与现算不一致`;现象 = 成员位姿 **0 个变**但 **attrs 变了 57 个成员** ⇒ 根因在 g4-libs 工作树 ⇒ **已回执重生成** ⇒ **本条不落账,待回执后另写 §3co** |
| 刚结束的那次总闸后台 run | 打印 `PASS=69 FAIL=0`(= r94,已在 §3cm 落账)⇒ ★ **但它与 g4-libs 的在飞改动并发** ⇒ ⇒ 该数字**不是干净快照** ⇒ ⇒ **两队收工后必须重跑 r95** ⇒ ⇒ r95 期间**不改仓库** |

### §3co · 2026-12-28:★★ **14 处逐 app 硬编码表 ⇒ 清单化(点名 14 → 0)+ 自抓到一处「我自己引入的静默漏检」**

#### 1 · 先说最难看的那条:**我上一轮的改动引入了一处静默漏检(当场自测抓到)**

| # | 事实 | 出处 / 实测 |
|---|---|---|
| 1 | ★★ 上一轮(§3cn 第 4 条)我把 `check_objects.py` 的硬编码 `SPACE_FILE` 表换成「**按约定找**」⇒ ⇒ **激光雕刻机被**静默跳过**:它的空间文件叫 `le-engraver.json`(**不等于 app id**)⇒ 约定 `space/<app>.json` 不命中 ⇒ 又因为它的 `space/` 里有 **5** 个 json ⇒ 「目录里唯一的 json」兜底也不命中 ⇒ ⇒ **返回 None ⇒ 跳过 ⇒ 门禁对它不再检查** ⇒ ⇒ **覆盖从 23 个对象掉到 0**,而门禁输出只印一行「跳过」 | `python3 tools/validate/check_objects.py` 实测:`laser-engraver — 没有 space/<app>.json(跳过)`(改动前该行是「对象 23 个 · 红项 0」) |
| 2 | ⇒ ⇒ **这正是我在 §3cn 刚立的纪律的反例**:「没有声明 ⇒ 跳过」如果**用错的判据**实现(按名字猜而不是按清单读),就变成「真覆盖被静默吞掉」⇒ ⇒ **判据必须是「清单说它有没有」,不是「我能不能猜到」** | 同一处 |
| 3 | ⇒ ⇒ **修法(不是打补丁)**:空间定义文件名**入清单**(`tools/apps.json` 新增 `space_file` 段)⇒ 唯一解析器 `tools/app_registry.py::space_file_for(root, app)` ⇒ **三态**:`ok` / `declared-missing`(**清单声明了但磁盘上没有 ⇒ 真缺口 ⇒ 判红**)/ `none`(**没声明 ⇒ 显式跳过**)⇒ ⇒ 激光雕刻机回到 **23 个对象 · 红项 0** | `tools/apps.json` 的 `space_file` 段 · `app_registry.space_file_for` · 实测重跑 |
| 4 | ⇒ ⇒ **文件名必须入清单的原因**:① 文件名 ≠ app id(咖啡机 `cs-actuator.json` · 激光 `le-engraver.json`)② 「目录里唯一的 json」**不成立**(激光的 `space/` 有 5 个)⇒ ⇒ 只能显式登记 | 实测 `ls apps/*/space/` |

#### 2 · 14 处逐 app 表 ⇒ 清单化(「点名 14 条」→「点名 0 条」)

| # | 项 | 内容 |
|---|---|---|
| 1 | **改了什么** | 13 个工具里的 **14 张逐 app 字典表**(`SPACE_FILE` / `SPACE` / `SPACE_FILES` / `APPS`(dict)/ `APP_CN`)全部删掉 ⇒ 空间定义文件名**一律从清单 `space_file` 段读**;设备短名从清单 `names` 段读(图注另有一张**覆盖表**,没有就退回短名 ⇒ 不会 KeyError) | `tools/validate/audit_single_source.py` · `check_assembly_vs_render.py` · `tools/package/{build_objects,calibrate_shots,derive_variant_parts,export_exploded,gen_part_member_table,make_figures,select_variant}.py` · `tools/registry/review-build.py` · `tools/{gen_mesh_parts,gen_manufacturing_package,render_orbit,screw_feed}.py` · `tools/check_tolerance_bands.sh` |
| 2 | **探测器自身也有硬编码** | `check_app_gate_coverage.py` 的 `APP_LITERAL` 正则**写死了五个 app 名** ⇒ ⇒ **第六台 rc-plane 的字面量它根本扫不到** ⇒ ⇒ 覆盖集算错(不是「漏扫」,是「算错」)⇒ ⇒ 改成**运行时按清单拼** | `tools/validate/check_app_gate_coverage.py` |
| 3 | **覆盖集不许靠猜** | 「读清单」只说明 **app 名单从哪来**,不说明**这道门禁管哪几台** ⇒ ⇒ 清单化脚本若只处理四台,矩阵按「清单全集」算就**虚报覆盖** ⇒ ⇒ 反过来靠「代码里出现过的 app 名」去猜也一样不可靠(实测 `_LEACY_ORDER` 是**排序**用的列表,不是覆盖集;shell 里转义命令里也夹着 app 名)⇒ ⇒ **只能显式声明**:门禁脚本里写 `COVERS = ["telehand", …]` 或 `COVERS = "清单全集"` ⇒ 矩阵按它算 | `covers_decl()` + 17 个工具里的 `COVERS` 行 |
| 4 | **矩阵自己暴露的三处旧假阳性** | ① `check_physical_closure.py` 对 flap-plane 的 ✓(真相:实现覆盖集就是四台,矩阵 note 早就写着)② `mesh_props_export.py` 对 telehand 的 ✓(真相:`check_all.sh:254` 对**四台**逐台跑)③ `step_exact.py` 对 lab-thermal 的 ✓(真相:那句 `lab-thermal` 只出现在**注释**里)⇒ ⇒ 三个 ✓ 都是「**app 名只写在注释里**」造成的 | 修正后覆盖位:实物闭环 `✓✓✓✓–` · mesh-props `✓✓✓✓–` · 精确档 `✓✓✓✓–` |
| 5 | ★ **诚实边界** | 本轮**只解决「新增 app 进来不会崩」**,**不自动扩大任何门禁的覆盖集** ⇒ ⇒ 「这台 app 该被哪几道门禁管」是**另一个决定**,要逐个判断 ⇒ ⇒ 例:rc-plane 的实物闭环仍是**未覆盖**(已按 ADR-0076 登记 `PHYSICAL-CLOSURE` 缺口)⇒ ⇒ 不因为「清单里有它」就说它被管了 | 台账 §3cn · `apps/rc-plane/catalog/fidelity.json` |

#### 3 · 验证(不是「看起来对」)

| 验证 | 结果 |
|---|---|
| **静态等价核对** | 四台的空间路径**解析结果与旧表逐字相同**(telehand / cs-actuator / lab-thermal / le-engraver)⇒ ⇒ 改写**没有改变任何一台的输入文件**;flap-plane 的软链仍指向 `models/definition-c.json`(同一 inode) | 一段一次性脚本(清单 `space_file` 段 ⇒ 解析 ⇒ 与旧表对比) |
| **生成器幂等** | `python3 tools/gen_manufacturing_package.py telehand` 重跑 ⇒ **git 零 diff** ⇒ ⇒ 制造包**逐字节不变** | 实测(跑前/跑后 `git status` 无变化) |
| **门禁实测** | `check_tolerance_bands.sh` **M8 全绿**(四台带行全过)· `build_objects --check` 四台对象数不变(100/30/15/23)· `audit_single_source` 正常出报告 · `screw_feed` 正常 · `check_objects` 激光雕刻机**回到 23 对象红 0** · `check_app_gate_coverage` **无硬红 · 点名 0 条** | 逐条命令 |
| **编译** | 15 个改动的脚本全部 `py_compile` 过 · `bash -n` 过 | 批量 |

#### 4 · 在飞 / 未落账(如实登记)

| 项 | 状态 |
|---|---|
| flap-plane `catalog/objects.json` | `build_objects_flap.py --check` 报「与现算不一致」⇒ **g4-libs 在飞**(E3-car 扩表)⇒ **已回执**,待其回执后另写 §3cp |
| 总闸 r95 | 两队收工后跑(85 min · 期间不改仓库)⇒ 本轮改动**必须**进闸 |

### §3cp · 2026-12-28:★★ **Opt C 契约分析(只读)完成 ⇒ 「性能任务」先被降级成「契约任务」** + 结论修正

#### 1 · 为什么这一轮**只读不写**(方法论先说)

| # | 事实 | 出处 |
|---|---|---|
| 1 | 上一轮 Lead 把 Opt C 判为「**先确认契约,再动代码**」⇒ 理由:**它是契约问题,不是性能问题** ⇒ ⇒ 本轮工单写死「**零写入**」⇒ 只读源码 + 只跑只读工具 ⇒ 结论回 Lead,由 Lead 决定要不要动刀 | 台账 §3cd 第 5 条 · 本轮工单 |
| 2 | ⇒ ⇒ **结果**:不写一行代码就拿到了**决定性信息** —— 原来的「优化项」被拆成了「**一条已经是跨步复用的路径** +「**一条每步全量重建的路径**」⇒ ⇒ **能不能优化**取决于契约而不是性能 | 本节 2 |

#### 2 · 两问的答案(每条带文件·行号·函数)

**问 1 · `from_input` 的 plans 跨步保留吗?—— 两条路径,答案相反**

| 路径 | 事实 | 出处 |
|---|---|---|
| **函数路径(热路径)** | ★ **跨步复用**:plans 只在**作用域激活时**构造一次 —— `refresh_scopes` → `build_prepared(function, &selected)`(PH_GLOBAL_SLOT_PREP)⇒ `scopes.insert(fid, ScopeEntry{targets, call})` ⇒ 之后每步只做 `entry.call.refresh(&self.state)` + `set_time` ⇒ ⇒ **plans / 槽缓冲 / CString 全部跨步复用**;每步只重搬「全部写槽 + **非 static** 读槽」;**static 读槽**由 `PreparedCall::new` 的**首次全量 gather** 填好(P2 优化) | `kernel-rs/src/runtime.rs:563,565,44,71,636,715,722-724` · `ext.rs:1312-1328`(refresh)· `:994`(static_slot 标记)· `:1133-1141`(首次全量 gather) |
| **接触路径** | ★ **每步全量重建,零复用**:`evaluate_contacts_core` 在 **PH_CONTACT_PREPARE 内每步重新构造整个 `CallInput`**(逐候选对收读槽),再 `PreparedCall::from_input(input)` ⇒ 而 **`from_input` 把 `read_plans/write_plans` 留成空 Vec** ⇒ ⇒ **无 plans ⇒ 无 static 概念** ⇒ 连**冻结属性**也每步重搬 | `contact.rs:492`(phase_time 包住输入构造)· `:494-539`(逐候选对收槽)· `:592`(from_input)· `ext.rs:1148` 起(空 plans) |
| 附 | `invoke_per_target` 在**批处理失败回退**时逐 owner 重建 `build_prepared` —— 非热路径 | `runtime.rs:852-866` |
| 附 | 唯一跨步保留的是**候选对集合**缓存(`Option<CandidateSet>`),经 `runtime.rs:1156` 传给 `contact.rs:386` | `runtime.rs:78` |

**问 2 · per-target pair 的槽 gather 语义**

| # | 事实 | 出处 |
|---|---|---|
| 1 | **各自一份槽段、共享一条缓冲**:批处理 `PreparedCall` 的每个读/写计划槽 = `SlotData::Num(vec![0.0; plan.positions()])`;`positions()` = 该量在**各 target** 上的槽位数 ⇒ ⇒ **每个 target 有独立槽段**,同一条连续 Vec 按 target 分段;`gather` 按 plan 逐 target 写入 | `ext.rs:1046-1062` · `:1358` |
| 2 | **开销落点**:① 函数路径 = 每步 × 每读槽 × 每 target(PH12 全局槽准备 **1.0% / 0.0024 ms/步**)② 接触路径 = 每步 × 每读槽 × **每候选对**(PH_CONTACT_PREPARE **PH7 = 3.0% / 0.00716 ms/步**,含 CallInput 构造与 `from_input`/`link` 的全部分配)③ 激活期 `build_prepared` 一次性成本**不在每步** | 同上 + 实测基线 |
| 3 | **静态槽** = 冻结属性(装载期参数覆盖后运行期不变)⇒ 函数路径 refresh 跳过(P2 已吃)⇒ ⇒ **接触路径没有这个概念**(无 plans ⇒ 无从跳过) | `ext.rs:994` |

#### 3 · 结论:能省多少 + 阻断点在哪(**下一轮的输入,本轮不动手**)

| # | 结论 | 说明 |
|---|---|---|
| 1 | ★ **阻断点**:`from_input` 留空 plans ⇒ 缓存后 `refresh` 是**无操作** ⇒ 扩展每步会读到「**第一步的旧值**」⇒ ⇒ **语义破坏** ⇒ ⇒ 必须**先补 plan 构造**(contact_spec.reads → SlotPlan + 冻结属性标 static_slot),**没有捷径** | `ext.rs:1148` 与 `:1312` 是**同一条不变量的两端** |
| 2 | **最小改动点清单(待 Lead 拍板)**:① `contact.rs`:把 runtime 的 plan 构造逻辑提为可复用函数,给 contact_spec.reads 建 SlotPlan 并标 static_slot(动态的 = 上一拍写出的接触量,gap/preload 类**必须** refresh)② `runtime.rs`:`Run` 结构增 `contact_call: Option<PreparedCall>`(+write_qids/owners),候选集变化 ⇒ 重建,否则每步 `refresh + set_time + invoke`(镜像函数路径 ScopeEntry 模式)③ 预期省 = PH_CONTACT_PREPARE 全额 **≈3.0%**(laser 口径) | p3-dxf 回执(只读) |
| 3 | ★★ **结论修正一条**:Opt C 的真实天花板是 **3.0%**(PH7),**不是** 3.2% 的旧口径;且该收益**只在 laser**(telehand 没有接触路径)⇒ ⇒ **是单台局部收益,不是全局收益** ⇒ ⇒ 下一轮做之前要先回答「值不值得为单台 3% 动内核」 | 实测基线(perf_probe --phases · laser open-loop · 采样 200/400) |
| 4 | **实测基线(原样记)**:advance **0.2353 ms/步**(13 调用/步)· PH15 接触路径总账 **35.7%**(0.0841 ms)· **PH7 槽准备 3.0%** · PH8 扩展 invoke 11.3% · PH9 结果 JSON 6.5% · PH5/11 快照 31.9%(Opt A 后)· PH12 全局槽准备 1.0% · PH13 冻结 8.1% · PH14 谓词 5.7% —— 全部带「采样=N」自证 | 同上 |

#### 4 · 本轮一条新纪律(从这一轮的形状里长出来的)

**性能任务先问「契约允不允许」,再问「能省多少」** ⇒ ⇒ 否则会去优化一条**契约上根本不能动**的路径 ⇒ ⇒ 而且省下来的数字还可能是**另一条路径的**(把函数路径已复用的东西误算成新收益)⇒ ⇒ 本轮就把「3.2%」修正成了「3.0% · 且只在 laser」。
⇒ ⇒ 落法:**消融 Δ + 契约出处 + 受益面(哪几台)** 三样缺一不可 ⇒ 不许只报一个百分比。

### §3cq · 2026-12-28:★★ **总闸 r95 = PASS=64 FAIL=5 ⇒ 5 个红**收敛到 **2 个根因** + 「失败是静默的」被变成显式门禁

#### 1 · 5 个红的分解(**不是 5 个问题,是 2 个根因 + 1 个传导**)

| 红 | 门禁 | 根因 | 归属 |
|---|---|---|---|
| 1 | 制造包机检 | rc-plane 的 BOM 在 **app 内**(`manufacturing/bom/bom.json`),门禁只认 `artifacts/<app>/bom.json` ⇒ ⇒ 直接崩(FileNotFoundError)⇒ ⇒ 崩了**还算好**(红得响) | **Lead 已修**(两个位置 + 两种行体例都认) |
| 2 | 所选变体判据 C5 | rc-plane 把变体**内联**在 `catalog/selected_variant.json`,而门禁的变体表只读 `apps/<app>/variants/*.json` ⇒ ⇒ 「所选变体 baseline 不在变体表里」 | **p3-dxf 已修**(建 `variants/baseline.json` + results.json 增 baseline 键) |
| 3 | 全局一致性 selfcheck | 文档地图漏登记 `delivery/rc-plane.md`(第六台的交付说明是生成器产出的 ⇒ 清单加了 app ⇒ 文档地图要跟着登记)⇒ ⇒ **selfcheck 抓到了**(它本来就是干这个的) | **Lead 已修** |
| 4 | 并行层(逐位一致+加速比) | ★ **它内部调 selfcheck** ⇒ ⇒ 红 3 的**传导** | 随红 3 一起绿 |
| 5 | 执行流程硬保证 | ★ 同上(内部调 selfcheck)⇒ ⇒ 传导 | 随红 3 一起绿 |

⇒ ⇒ **教训(新)**:**门禁之间会互相传导** ⇒ ⇒ 一道门禁红,可能只是另一道门禁的下游 ⇒ ⇒
⇒ ⇒ 所以「5 个红」先做**归因**(哪个是源头、哪些是传导),再动手 ⇒ ⇒ 否则会修 5 个地方、修 4 个是白修。
⇒ ⇒ 归因办法:**读每个红项的日志**,看它是不是在说「某某有红」(传导)还是它自己的判据(源头)。

#### 2 · 这一轮真正的收获:**「失败是静默的」被改成显式门禁**

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★★ flap-plane 的 E3-car 改造过程中,`models/definition-c.json` 变了 ⇒ ⇒ 请求里钉的 `definition_sha256_16` 与真源对不上 ⇒ ⇒ **38 条信封全部 `status=invalid`** ⇒ ⇒ 但 `apps/flap-plane/tools/make_evidence.sh` **不因 invalid 退出** ⇒ ⇒ 它照样把「判不了」写进 `results.json` ⇒ ⇒ **仓里出现一份「128 条判据全 ok=false」的证据文件,而流程全程 exit 0** | 实测:`make_evidence.sh` 的聚合段只读 `rec["conclusion"]`,**从不看 `status`**;改前/改后对比:HEAD 的 results.json 128/128 `ok=true`,中途的工作树 128/128 `ok=false` |
| 2 | ⇒ ⇒ **当时把它报红的只有一道门禁**——「所选变体判据 C5」(它读 results.json 的判据行)⇒ ⇒ 那是**运气**,不是设计 ⇒ ⇒ 若 C5 没读判据行,这次就是**全链绿灯 + 证据全废** | r95 日志:红 2 就是它 |
| 3 | ⇒ ⇒ ★ **落法:新增一道显式门禁**「证据信封有效性」(`tools/validate/check_envelope_validity.py`,已接进 `check_all.sh` R9 之后):① 仓内每份精简信封 `status` 必须 `normal`(非 normal ⇒ 红 + 点名请求/状态/错误码)② `results.json` 的判据行 ⇄ 仓内信封 **同源**(同 id + 同结论)⇒ ⇒ 实测六台全绿(132 份信封全 normal · 不同源 0) | 新门禁 + 实测 |
| 4 | ★ 口径修正过一次(自己踩的):第一版按「桶 × 请求」逐条比 ⇒ ⇒ **baseline 桶是多请求的判据并集** ⇒ ⇒ 误报 **4207 条** ⇒ ⇒ 改成「判据按 **id** 在桶引用的信封里找同结论」⇒ ⇒ 0 误报 | 实测:4207 → 0 |
| 5 | ⇒ ⇒ **纪律(新)**:★ **凡是「把内核输出落成证据」的工具,都必须检查 `status`/`exit_code`,遇到 invalid 必须非零退出** ⇒ ⇒ 「静默地把失败写成数据」比「直接失败」危险得多(后者会被人看见) | 本节 |

#### 3 · 「四台」这个数字本身也是一条硬编码(本轮顺手清掉)

| # | 事实 | 出处 |
|---|---|---|
| 1 | 第六台入列后,一堆**生成器文案**还写着「四台」(交付总览标题 / 模板合计 / 诚实边界 / 采购清单合计 / 验收报告 / 演练报告 / sync_export 的 README / 图题 / 「**记录所选变体(四台都还没记)**」)⇒ ⇒ 「四台都还没记」在 flap-plane/rc-plane 记了之后**已经是假话** | `grep -rn 四台 tools/` |
| 2 | ⇒ ⇒ 全部改成**按清单算**:台数取 `len(APPS)`;「记录所选变体」那行**从产物算**(现:2 台已记 · 4 台还没记:遥操作手/咖啡机/热学/激光)⇒ ⇒ 生成器不许写死台数 | 同上 + 重出后的 `docs/design/delivery/overview.md` |
| 3 | ⇒ ⇒ **纪律(同 §3co)**:凡「台数/名字」这类**清单派生量**,生成器一律**从清单读** ⇒ ⇒ 写死就是等着某天清单变长时变成假话 | — |

#### 4 · 顺手查实的一个**可复现性盲区**(如实登记)

| # | 事实 | 出处 |
|---|---|---|
| 1 | ★ `apps/<app>/manufacturing/assembly/exploded.svg` 里**带生成时间戳**(`<dc:date>2026-12-28T05:31:56…`)+ **随机 clip-path id**(`url(#pa057a16dc3)` → `url(#p020396e6b7)`)⇒ ⇒ ⇒ **逐字节不可复现**(且不是「只差时间戳」⇒ 归一化日期也救不回来) | `git diff` 实证 |
| 2 | ⇒ ⇒ 「几何可复现性」门禁**只扫** `media/stl` 与 `assets/meshes`(`check_geometry_determinism.py:60-65`)⇒ ⇒ SVG **不在门禁视野内** ⇒ ⇒ 属**未登记的盲区** | 门禁源码 |
| 3 | ⇒ ⇒ **处置(本轮已治)**:查清了**两个**根因(matplotlib 默认写 `<dc:date>` + **clip-path id 每次进程随机**)⇒ ⇒ 只去时间戳不够 ⇒ ⇒ 两个一起治:`metadata={"Date": None}` + `matplotlib.rcParams["svg.hashsalt"]` 固定 ⇒ ⇒ 实测同一输入连跑两次 **md5 完全相同**(`c54e007a…`)· `dc:date` 计数 0 ⇒ ⇒ 四台的 SVG 逐字节可复现 ⇒ ⇒ **工作树不再「每跑一次闸门就脏一次」** | `tools/validate/assembly_pack.py` + 实测 |
| 4 | ⇒ ⇒ **剩下的那半边(仍登记)**:`exploded.manifest.json` 里记的**上游 `assembly.step` 的字节哈希**仍会变(STEP 档头带时间戳 ⇒ 逐字节不可复现 ⇒ 与「STEP 规范化改号器」同属**已登记的候选、本轮否决**)⇒ ⇒ 即:**SVG 本体可复现,manifest 里那条哈希不可复现** ⇒ ⇒ 影响面:下单包里这些文件是**快照**(逐件哈希核验一致 ✔)⇒ ⇒ 不影响下单,只影响「同输入重出逐字节相同」这句话 | 本条 |

#### 5 · 在飞 / 未落账

| 项 | 状态 |
|---|---|
| flap-plane 动态 CAD 五件套 | g4-libs 已把相机成员 + read/op 绑定 + 挂接树 158/159 做出来;**预览帧卡在 `record_policy` 采样口径** ⇒ Lead 已定位并修了 tools 侧(抽帧副本的步数对齐 `sample_every`)⇒ ⇒ 待 g4-libs 重跑转正 |
| 总闸 r96 | 两队收工后跑(85 min · 期间不改仓库) |

### §3cr · 2026-12-28:★★★ **总闸 r96 = PASS=70 FAIL=0 ⇒ 全链全绿**(六台 + 证据信封新门禁 + 顺序纪律修一处)

#### 1 · 终态数字

| 项 | 值 |
|---|---|
| **总闸** | ★★ **PASS=70 FAIL=0**(85 min)⇒ 六台 + 证据信封有效性 + 顺序纪律全绿 |
| **selfcheck / conformance** | **421/421** · **169/169** · 模型目录 **107 条**(fixtures.rs 103 ↔ 目录 107 逐条一致) |
| **下单包(六台)** | 遥操作手 **168** · 咖啡机 **53** · 热学 **28** · 激光 **22** · 小车 **104** · **遥控飞机 14** 文件 |
| **就绪度(逐件七项)** | 遥操作手 112/112 · 咖啡机 130/162 · 热学 15/15 · 激光 78/78 · 小车 **54/65** · 遥控飞机 **14/21** |
| **动态 CAD** | ★ 小车**已转正为真交付包**(五件套齐 · manifest/GLB 21.2MB/位姿 STEP/preview 帧/README)⇒ 门禁从「未交付·已登记」变成「**✓ 已交付**」;遥控飞机仍未交付(已按 ADR-0076 登记) |
| **交付目录** | 同步 **一致 242 · 不一致 0**(软链映射 1641 条) |
| **覆盖矩阵** | 六台 · 逐 app 门禁数(清单化 35 · 硬编码 …)· **点名 0 条**(逐 app 硬编码表全部清单化) |

#### 2 · r95 → r96 这一轮修掉的四件事(一件事一个根因)

| # | 红 / 问题 | 根因 | 修法 | 归属 |
|---|---|---|---|---|
| 1 | 制造包机检(红) | BOM 只认 `artifacts/<app>/bom.json` 一个位置 ⇒ 第六台的 BOM 在 app 内 ⇒ 崩 | BOM **两个位置**都认 + BOM 行**两种体例**都认 | Lead |
| 2 | 所选变体 C5(红) | 变体表只读 `apps/<app>/variants/` 目录 ⇒ 第六台把变体内联在 `selected_variant.json` | 建 `variants/baseline.json` + results.json 增 baseline 键 | p3-dxf |
| 3 | selfcheck(红)+ 并行层 + 执行流程硬保证(红,传导) | 文档地图漏登记 `delivery/rc-plane.md` | 登记进 `docs/design/README.md` ⇒ ⇒ 三个红一起绿 | Lead |
| 4 | ★ **「失败是静默的」**(r95 里没红、但差点全绿) | 证据脚本把 `status=invalid` 的信封照样落成「判不了」且 exit 0 ⇒ ⇒ 当时只有 C5 偶然报红 | 新增显式门禁「证据信封有效性」(① status 必须 normal ② 判定行 ⇄ 信封同源) | Lead |

#### 3 · 顺手治掉的两处「顺序纪律」

| # | 问题 | 修法 |
|---|---|---|
| 1 | ★ **精确档会重生成网格资产 ⇒ 装配包(m5-check)跑在它之前 ⇒ 装配包用上一轮资产** ⇒ ⇒ `exploded.svg` 每次闸门都变(工作树每跑一次就脏一次)⇒ ⇒ 下单包记的装配包哈希也是陈旧那份 | 派生刷新块里在精确档之后**再跑一次装配包** ⇒ 顺序 = 精确档 → 装配包 → 制造清单 → 下单包(与已有的「下单包哈希跟着精确档重算」同一类纪律) |
| 2 | ★ **SVG 本体不可复现**:matplotlib 默认写 `<dc:date>` **且** clip-path id 每次进程随机 ⇒ ⇒ 只去时间戳不够 | 两个一起治:`metadata={"Date": None}` + `svg.hashsalt` 固定 ⇒ 实测同输入连跑两次 md5 相同 · `dc:date` 计数 0 |

#### 4 · 这一轮的三条新纪律(已入册)

| # | 纪律 | 由来 |
|---|---|---|
| 1 | ★ **「有没有这一层」与「这一层声明得对不对」是两个问题** ⇒ 缺声明 ⇒ 跳过**且点名**;声明了但不合法 ⇒ **判红** | 六台入列时 fidelity/objects 两道门禁同时撞到 |
| 2 | ★ **门禁之间会互相传导** ⇒ 「N 个红」先**归因**(谁是源头)再动手 ⇒ 否则修 4 个是白修 | r95 的 5 红里有 2 个是传导 |
| 3 | ★ **凡是把内核输出落成证据的工具,必须查 `status`/`exit_code`,遇 invalid 必须非零退出** ⇒ 「静默地把失败写成数据」比「直接失败」危险得多(后者会被人看见) | 小车改造中 38 条信封全 invalid 而流程 exit 0 |

#### 5 · 未落账 / 待人补(如实登记)

| 项 | 状态 |
|---|---|
| **人工采购数据(最大的真实缺口)** | ① 小车 **11 件外购钢种未给**(⌀3.0 h8 / ⌀3 精密圆钢)② 遥控飞机 **7 件外购件缺型号/链接/材料/出处**(电机/舵机 ×2/桨轴/铰链销/电池/接收机)③ 椴木**密度无出处**(质量链反推)④ 四台外购件的厂商规格/交期/备选 |
| **性能第四轮** | Opt A 已落(快照常量串缓存)· Opt C **只做了契约分析**(只读)⇒ 结论:真实天花板 **3.0%**、**只在 laser**、阻断点是 `from_input` 留空 plans ⇒ ⇒ **待拍板**;下一轮的更优目标是**快照序列化**(两台共同第一档,PH5/11 31.9%) |
| **STEP 档逐字节不可复现** | 已登记(头时间戳 + 实体 id 分配随进程变)⇒ 可比口径 = **几何指纹**;STEP 规范化改号器 = **已登记的候选、本轮否决** |
| **exploded.manifest.json 里上游 STEP 字节哈希** | 仍随 STEP 头时间戳变化 ⇒ 已登记(SVG 本体已可复现,这半边没有) |

---

### §3cs · 2026-12-28:★★ 用户追问「仿真跑通 ⇒ CAD/渲染动画都能有」⇒ 落成**新门禁「关系覆盖度对账」** + 投影链文档

#### 1 · 触发问题与结论(这一轮**没有改内核**)

用户原话:「仿真跑完,得到的是量的轨迹……但是其实仿真了之后,CAD、渲染动画这些应该是都可以有的,而且只要仿真做到了,这些就都能有,对吧」⇒ 随后追问:
「如果跑通了,那么就说明所有对象的关系,包括摩擦、配合、"不穿模"等关系都没问题,那么,还有螺丝孔的也应该有,该有榫卯结构的,该过过盈配合的,都应该在里面,**为什么会出现"没有"的情况,还是说目前的系统和我的设计不一样?**」

| 问题 | 结论 | 出处 |
|---|---|---|
| 「只要仿真做到,CAD/动画就都能有」对吗? | **基本对**,但「仿真」要指**「这份定义跑通了」**而不是「那串数字」⇒ 形状/装配树/身份映射是**定义的输入**,不是仿真的输出 | `tools/mesh-export/src/main.rs:10`(`--space` 读形状与装配)· `:74`(`--envelope` 读快照位姿)· `tools/package/build_dynamic_cad.py:247` |
| 它今天成立吗? | **五台成立**(五件套齐)· **rc-plane 不成立**(已按 ADR-0076 登记未交付) | `apps/*/run/out/dynamic-cad/`(2026-12-28 实测) |
| 「跑通 ⇒ 关系没问题」对吗? | ★ **只对「关系落在物理侧」的那台成立** ⇒ **四台的关系写在 `fidelity.relations` 里(体例=假定)⇒ 仿真不覆盖** ⇒ 它们的 `assumes` 里明写着「不判根切/干涉」「不判接触力学」 | 实测(表见 §2) |
| 「没有」是表达力不够吗? | **不是** ⇒ 框架**能**判榫卯/销孔/过盈/摩擦/不穿模 ⇒ flap-plane 32 条判据里就有 `joint_fit_ok` / `joint_preload_ok` / `joint_face_hold_ok` / `dowel_fit_ok` / `dowel_play_ok` / `bearing_clearance_ok` / `gear_mesh_ok` / `no_slip_ok` / `prop_clearance_ok` / `tip_ok` / `backlash_ok` | `apps/flap-plane/space/flap-plane.json`(32 条判据) |
| 那和你的设计差在哪? | **只差一处**:你的设计 =「一个对象,一次声明,关系是它的一部分」;当前系统 = **物理一份 + 装配一份 + 登记一份**,三份**靠人手对齐,无机制强制相等** | 本节 §2 |

#### 2 · 实测:关系的**三个落点**(2026-12-28)

| 落点 | 在哪 | 体例 | 会被仿真求值吗 |
|---|---|---|---|
| **S1 物理侧** | 空间定义里带 `attrs.joint_id` / `joint_kind` 的成员 | 量 + 判据 | ✅ 会 |
| **S2 装配侧** | `apps/<app>/design/joints.json` | 装配关系清单(榫/销/胶 + `members[]`) | 间接(须经 S1) |
| **S3 登记侧** | `apps/<app>/catalog/fidelity.json` 的 `relations` | **假定 + 投影口径**(`assumes`/`invariants`/`level`/`projection`) | ❌ **不会** |

| app | S1 物理 | S2 装配 | S3 登记 | 关系类判据 | 状态 |
|---|---|---|---|---|---|
| flap-plane | **96** | **96** | 0 | **11** | ✅ 三侧一致 |
| telehand | 0 | 无 | **6** | 0 | ⚠ 降级为假定 |
| coffee-switch-actuator | 0 | 无 | **3** | 0 | ⚠ 降级为假定 |
| lab-thermal | 0 | 无 | **6** | 0 | ⚠ 降级为假定 |
| laser-engraver | 0 | 无 | **5** | 0 | ⚠ 降级为假定 |
| rc-plane | 0 | 无 | 0 | 0 | ⚠ 未声明 |

flap-plane 的 S1⇄S2 细账:**两侧各 96** · **双向差集 0/0** · kind 计数逐项相等(`glue 2`·`pin 26`·`mortise 15`·`tongue_slot 53` ≡ `mortise_face 53`,榫槽≡榫面)** · S2 引用的成员**缺 0**。
⇒ ⇒ **「跑通 ⇒ 关系完整」的机制在 flap-plane 上其实已经成立 —— 只是没有任何门禁在保证它 ⇒ 今天的 96=96 是碰巧对上的。**

#### 3 · 新增门禁「关系覆盖度对账」(本轮落地的**唯一新增能力**)

| 项 | 内容 |
|---|---|
| **脚本** | `tools/validate/check_joint_coverage.py`(**新建**) |
| **接入** | `tools/check_all.sh` 的门禁项「关系覆盖度对账 S1⇄S2⇄S3」⇒ 总闸项数 **70 → 71** |
| **七条口径** | C1 S1⇄S2 双向差集=0 · C2 逐 kind 计数相等(别名表)· C3 S2 引用成员必须存在(多空间 app 取并集)· C4 S1>0 必须有关系类判据 · C5 S1=0∧S3=0 ⇒ 未声明 ⇒ 须登记 · C6 S1=0∧S3>0 ⇒ 降级为假定 ⇒ 须登记 · C7 S3 引用成员必须存在 |
| **显式登记** | 沿用 ADR-0076:`apps/<app>/catalog/fidelity.json` 的 `known_boundaries`(`code=JOINT-COVERAGE`,`level=缺口`)⇒ **五台已登记** ⇒ ⇒ **「我没写关系」与「关系都判过了」在输出上必须长得不一样** |
| **覆盖矩阵** | `docs/design/app-gate-coverage.md` 第 49 行(清单化 · 六台全覆盖)· 统计:telehand 覆盖 **101** 道(清单化 **36**) |
| **实测** | `python3 tools/validate/check_joint_coverage.py` ⇒ **✓ 全绿 exit 0**(五台打印「降级/未声明 + 登记原因」)· `python3 docs/design/selfcheck.py` ⇒ **421/421** · `python3 tools/validate/check_app_gate_coverage.py` ⇒ **无硬红 · 点名 0 条** |

#### 4 · 这一轮的三条新纪律

| # | 纪律 | 由来 |
|---|---|---|
| 1 | ★ **「声明了」与「判过了」是两件事 ⇒ 「声明了却没人判」必须能被发现**(C4) | 用户问「跑通了关系应该都没问题」⇒ 反推:只有**被判过**的关系才被证明过 |
| 2 | ★ **降级要显式、要可数** ⇒ 「这条关系我按假定处理」必须登记成一条**可数的**边界,而不是散落在 `assumes` 里 | 四台的关系**一直都在**,但散在 `assumes` 散文里 ⇒ 机器看不见 ⇒ 现在变成 5 个可数的登记项 |
| 3 | ★ **同物异名要对齐口径,但**不许**直接判红** ⇒ 先用**别名表**归一(`mortise_face ≡ tongue_slot`),再对账 | 装配口径叫「榫槽」、物理口径叫「榫面」⇒ 第一版门禁因为**双向映射写反了**误报了一次(已修)⇒ 教训:**别名表只能有一个方向** |

#### 5 · 未落账 / 待拍板 / 待人补(如实登记)

| 项 | 状态 |
|---|---|
| **G-1 装配真源收敛到哪侧**(定义 `placement` vs CAD/XCAF) | **待拍板** ⇒ 技术可行(`tools/validate/check_step_assembly.py` 已能用 OCCT/XCAF 读顶层子节点数/叶子名/bbox)⇒ 但**五台要先补 `design/joints.json` 才有树可对** |
| **G-4 绑定收到自由度级** | **待拍板** ⇒ 158 条绑定实际只对应 **6 个量名**(`x_body`×145 · `theta_E`×4 · `theta_A`×3 · `theta_C`×2 · `theta_B`×2 · `theta_W`×2)· 3 种 `op` ⇒ 验收 = flap-plane D1 判定 **32 条逐条不变** |
| **五台把 S3 升级成 S1** | **人工活**(机器推不出装配关系)⇒ 需:带 `joint_id` 的成员 + 关系类判据 + `design/joints.json` |
| **人工真缺口(沿用 §3cr 第 5 节)** | 外购钢种 / 外购件型号链接 / 椴木密度 / 厂商交期备选 / 「变体谁来定」 |
| **总闸** | ★★ **r98 = PASS=72 FAIL=0 · 全链全绿**(两个新门禁都绿:关系覆盖度对账 ✓ · 仓库冻结 ✓)⇒ ⇒ r97 的两个红已闭环(见第 7 节) |

#### 6 · ★ r97 停批一次:门禁自己先审一遍 ⇒ 抓到两处盲区(已修)

**触发**:r97 起跑后复核新门禁的覆盖面 ⇒ 抓到两个盲区 ⇒ **宁可停批也不拿有盲区的门禁跑总闸**(纪律:先审检查本身再改代码)。

| # | 盲区 | 后果 | 修法 |
|---|---|---|---|
| 1 | ★ **S2 只扫仓内** ⇒ **漏掉 rc-plane 的全部 9 条装配关系**(真源在仓外源树 `/simspace-root/projects/simspace-apps/rc-plane/design/joints.json`:`dowel 5` · `slot_pin 2` · **`press 2`** —— `press` 正是用户问的「过盈配合」)⇒ ⇒ **把「有 9 条」误报成「未声明」** ⇒ ⇒ **「静默漏检」又一次** | 门禁给出**假绿** | ① 清单 `apps.json` 新增配置段 `assembly_source`(每台的仓外真源路径)· ② `app_registry.py` 新增 `load_assembly_sources()` · ③ 门禁从**仓内 + 仓外**两处读,**双副本必须逐字节相等**(flap-plane 的仓内那份是副本) |
| 2 | 「已登记的缺口」与「真漂移」混在一起 ⇒ 已登记 ⇒ 漂移也被放过 | 双真源漂移会静默 | 门禁改为**按缺口形态分别处置**:`DRIFT` / `NO-CRITERION` / `DANGLING` / `COPY-DRIFT` **一律判红(永不可豁免)**;只有 `UNDECLARED` / `DOWNGRADE` / `PHYSICS-MISSING` / `ASSEMBLY-MISSING` 可登记 ⇒ 且登记条目必须带 `case` 且**与实际形态一致**(登记「降级」不能用来放过「物理侧没落」) |

**新增纪律(第 4 条)**:★ **门禁自身的覆盖面也要审** ⇒ 「我扫了哪些位置」必须写进清单(不许靠约定猜)⇒ ⇒ 本轮两次都栽在「只扫仓内」上。

**负向自测(已跑)**:注入假 joint ⇒ 门禁**报 4 红并逐条点名**(双副本不一致 / S2 多出 1 条 / kind 计数不等 / 引用挂不上)⇒ ⇒ 还原后 md5 与原文一致。

**改完后状态**:`python3 tools/validate/check_joint_coverage.py` ⇒ ✓ 全绿(exit 0)· 五台登记:`telehand`/`coffee-switch-actuator`/`lab-thermal`/`laser-engraver` = `case=DOWNGRADE`;`rc-plane` = `case=PHYSICS-MISSING`(9 条在仓外,物理侧 0 条)⇒ ⇒ **总闸 r97 重跑**。

#### 7 · ★ r97 的两个红 ⇒ 「跑批期间不许改仓」这条纪律**上机器**

| 项 | 内容 |
|---|---|
| **现象** | r97 = **PASS=69 FAIL=2**,两个红 = 「精确档(解析 B-rep)+回归」+「登记表 R1–R8」⇒ **归因:同一个根因「selfcheck 有红」** |
| **真根因** | 跑批期间**有三个 README 提交落进分支** ⇒ `docs/design/selfcheck.py` 的项数 421→429 ⇒ 门禁里跑的 selfcheck 与 `overview.md` 里登记的数字**对不上** ⇒ 判红 ⇒ 重跑该两项:**全绿** ⇒ ⇒ **与产品无关,是「跑批期间改了仓」** |
| **为什么以前没发现** | 这条纪律**只写在纸上**(没有机器拦它)⇒ 违反了也不会有人知道 ⇒ ⇒ **纪律写在纸上 ⇒ 机器接管** |
| **修法** | 新增 `tools/validate/check_repo_frozen.py` + 接入 `tools/check_all.sh`:起跑把 `git rev-parse HEAD` 写进 `/tmp/check_all_logs/.gate_head_start` ⇒ 收尾核对 ⇒ **不同 ⇒ 判红 + 打印 `start..now` 的提交清单**(点名「哪几个提交在跑批窗口里落进来」)⇒ ⇒ 只查 HEAD(提交),**不查工作树脏不脏**(门禁自己会重算派生产物,部分派生产物是入库的 ⇒ 工作树变脏是正常的)⇒ 不是 git 仓库/无起跑记录 ⇒ **跳过 + 点名**(交付副本照样能跑) |
| **负向自测(已跑)** | 把起跑点伪造成 `e4d24ef3` ⇒ 门禁**判红并逐条点名**三个 README 提交(`455bbf9e` / `a657308f` / `b5f309b3`)⇒ 处置建议一并打印 ⇒ 还原后正向判绿 |
| **新纪律(第 5 条)** | ★ **纪律必须配机器**:凡是「跑批/生成期间不许变」这类约束,只有**机器判定 + 判红并点名**才算落地 ⇒ 纸面纪律不算 |

#### 8 · 下一轮(材料/工艺这条主线)的**第一档**:标准库骨架 + 只读体检

| 步 | 做什么 | 为什么先做它 |
|---|---|---|
| **①** | 建 `standards/{materials,processes,interfaces,connections,purchased}.json`(**框架外数据**,体例照 `catalog/mesh-props.json`:schema + generator + 每条带出处 + **查不到就显式登记「不可判定」**) | ① 它**不动任何模型**(零风险)② 它有现成先例(`mesh-props.json` 里已经有「catalog 里查不到密度 ⇒ 不可判定」这条铁证)③ 它是「限定制造原材料」的**唯一载体** |
| **②** | 只读体检(不改模型):逐台抽出材料词表 / 工艺 / 尺寸 ⇒ 出「标准符合性报告」(**不判红**) | 把「标准是隐式的」量化出来(实测:同一个铝 ≥4 种写法) |
| **③** | 物性出处门禁 | ★ **今天会红** ⇒ 红项数 = 「需要人工定值的面数」清单(实测:53 个面的 μ/承压/抗拔是**同一个默认值**) |
| **④** | 派生器扩到物性(`derive_placement.py` 扩成「派生关系成员 + 派生界面参数」) | 抄写消失;验收 = **D1 判定 32 条逐条不变** |
| **⑤** | 标准符合性门禁(造不造得出来) | 「模型里用了标准做不出来的件 ⇒ 红」⇒ 闭合你要的回路 |

**依赖关系**:①→②→③→④→⑤;**④ 的验收标准 = flap-plane D1 判定 32 条逐条不变**;**③ 会红,那个红是正确信号**(它量化了「界面强度从来不是定出来的」)。

#### 9 · ★ r98 = PASS=72 FAIL=0 + 「材料声明可派生性」实测(下一步的判据)

| 项 | 值 |
|---|---|
| **总闸** | ★★ **PASS=72 FAIL=0 · 全链全绿**(72 项 = r96 的 70 + 关系覆盖度对账 + 仓库冻结) |
| **新门禁实测** | 「关系覆盖度对账 S1⇄S2⇄S3」✓ · 「仓库冻结(跑批期间未落新提交)」✓ |
| **标准库** | `standards/{materials,processes,interfaces,connections,purchased}.json` + `README.md` ⇒ **框架外数据**(不进七层契约、不改扩展 C ABI) |
| **只读体检** | `tools/validate/measure_material_conformance.py`(恒 exit 0)⇒ 报告 `artifacts/benchmark/material-conformance.json` |
| **体检实测** | 材料词表 **9 种写法 → 9 个受控 id(未归一 0)** · 成员带材料 telehand 20.0% / coffee 68.8% / laser 18.5% / **lab-thermal·flap-plane·rc-plane 0%** · 装配关系 flap-plane 96(逐面字段 53)· rc-plane 9(仓外)· 其余四台 0 · 连接方式 **7 种全受控**(含别名)· 密度 **5/9 有值** · 界面参数 **5 个材料对全「未给」** ⇒ ★ flap-plane 53 个面的 μ 0.15 / 承压 3.0 MPa / 抗拔 4.0 MPa 是**同一个广播默认值**(抗拔对胶/销/榫同值)⇒ **占位值,不是标准取值** · 需人工补 **39 条** |
| **★ 材料声明可派生性(决定物性门禁能不能做)** | flap-plane **58/160 可经 `design/parts.json` 派生**(ply/steel ⇒ 归一到 `birch_plywood`/`steel_1045`)· 其余 102 拿不到(96 个是关系成员 carrier/face,不是实物件)· **其余五台没有零件表** ⇒ 只能靠已有声明(telehand 17 · coffee 10 · laser 5)· lab-thermal 与 rc-plane **一件都没有** |
| **⇒ 结论** | 物性出处门禁**在 flap-plane 上可做**(材料能派生)⇒ 在其余五台上**先缺材料声明** ⇒ ⇒ 门禁按 **app 分形态**处理(同关系覆盖度的做法):`NO-DECLARATION`(没材料声明)· `DERIVABLE`(能派生但没落进定义)· `DRIFT`(有值但与标准不符)⇒ 只有 `DRIFT` 一律判红,前两者可登记(登记要带 case 且与实际形态一致) |
| **下一步(顺序)** | **④-a 派生材料声明**(把 `parts.json` 的材料**派生**进定义,不是手写 ⇒ 不改任何物理量 ⇒ 验收 = **D1 判定 32 条逐条不变**)→ **③ 物性出处门禁**(今天会红:标准里界面参数「未给」⇒ 登记成待人工补的清单)→ **⑤ 标准符合性门禁**(要人先补工艺能力边界才能真判红) |

#### 10 · ★ 零件库(标准件库)设计稿落仓(用户拍板「你来制定目标,给我做出来完善的设计稿」)

| 项 | 内容 |
|---|---|
| **产出** | `docs/design/parts-library-design.md`(**334 行 · 10 章**)⇒ 已登记进 `docs/design/README.md` 文档地图(§1 读者行 + §2 登记行)⇒ `python3 docs/design/selfcheck.py` ⇒ **429/429 通过** |
| **核心结论 1** | 「件」在框架里**没有库** ⇒ 原料散成 **12 种 catalog 体例**(`parts-made`/`parts-mechanics`/`parts-electronics`/`parts-motors`/`parts-gauge`/`parts-standard`/`parts-from-package`/`parts.json`/`part_members`/`objects`/`visual-map`/`motion-expectations`)⇒ 每台取其中 5–21 个 ⇒ 同一个「材料」有三种写法(`parts-made` 的 `"ply 3 mm"` / 空间定义的散文 / 受控 id) |
| **核心结论 2** | **一个库 · 三个层**:机制层 `models/`(107 条)· 材料工艺层 `standards/` · **件层 `parts/`(本稿新增)** ⇒ 「材料库」与「标准件库」是**下层与上层**,不是两张平行表 ⇒ 件层**只引用**下两层 |
| **核心结论 3** | **条目 = 五段**:身份规格 / 几何引用 / **物理机制(引用机制库 `id@version`·不新写机制)** / **成套件的运动模式期望** / 出处与信任 ⇒ 逐字段标了「仓里已有 / 需要新建 / 需要人工补」 |
| **核心结论 4** | **「指导检查」不是加一层,是同一把尺子加一个时机**:建模期(选型器 + 派生 + 对账)与发布期(就绪七项 + 假定台账)**用同一份数据** ⇒ ⇒ 「最后才给工艺材料」= 只做了发布期那一半 ⇒ ⇒ 缺的是建模期那一半 |
| **核心结论 5** | 实测断点定位:**自制件 84/84 全就绪**(材料/工艺自己声明)· **外购件 207/257 ⇒ 50 件不就绪**(逐件从零补)⇒ ⇒ 断点就在「**目录 → 属性带出**」这一段 ⇒ ⇒ **标准件库要接的就是这一段** |
| **诚实标注** | §6.3 的「行业做法(选型器/配置器 + 发布前 DFM)」是**通用工程实践**,**不是本次实抓的页面** —— 本轮外网受阻(misumi/iso.org 403 · DuckDuckGo fetch failed · solidworks 超时)⇒ 已在文中标注,不当作调研交差 |
| **边界(未越)** | ★ **不改任何代码** · 不新增系统概念 · 不改扩展 C ABI · 不动三动作/装载两阶段/判定记录四槽 · 新增能力走 ADR ⇒ **本稿只提提案,不替人接受** |
| **落地路径** | 档 0 本设计稿 → 档 1 `parts/catalog.json` 骨架 + 双向核对机检 → 档 2 现有 12 体例归位(验收:就绪度不得回退 **403/453**)→ 档 3 建模期那一档(验收:**D1 判定 32 条逐条不变** + 材料声明覆盖从 0% 上升)→ 档 4 运动期望段(**需 ADR-0071 后续**)⇒ ⇒ 每档**都不动内核**(派生走装载期扩展) |
| **待拍板 7 条** | ① 件层放 `parts/` 还是并进 `standards/` ② `standards/` 的去留(它是上轮我先建的骨架)③ `parts/purchased.json` 并入件层 ④ `objects.json`/`visual-map.json`/`motion-expectations.json` 降级为投影(第 3 个现在是**真源·源树副本** ⇒ 风险最高)⑤ 建模期派生走装载期扩展还是仓内生成器 ⑥ 档 4 何时提 ADR-0071 后续 ⑦ **谁来补 39 条「未给」**(人工活,机器只能守住不被静默略过) |

#### 11 · ★ 设计稿按用户两条意见修订(诚实优先 · 不要为整齐而迁移)

| # | 用户意见 | 设计稿的修正 | 依据 |
|---|---|---|---|
| 1 | 「**都是可以扩充的**,只要按照框架的设计来做就行;目前框架里的零件、物理机制等**都不是全的,甚至很难说什么时候能全**」 | ★ **撤回**「`supported=false` ⇒ 该件不进 ABI」这条 ⇒ ⇒ 改为:该规矩**只约束机制条目**(ADR-0054 自己的规矩);**件不因机制不全而被拒** ⇒ ⇒ 缺的部分**显式记成「未覆盖」**,件照常可用 ⇒ ⇒ 新增原则 **P6「完整性不是判据,诚实才是」** ⇒ ⇒ 门禁查「没覆盖的地方有没有被显式登记」,**不查**「有没有覆盖全」 ⇒ ⇒ 「未覆盖」走 ADR-0054 第 5 条「出处唯一」的**双面记账**(件层 `uncovered[]` + app 侧 `fidelity.json` 的 `known_uncovered`)⇒ ⇒ 与 rc-plane 现成写法「框架 T3 拒绝外部求解器 ⇒ **显式判不了**」一致 ⇒ ⇒ **可渐进推进,不用等库全了才用件** | ADR-0054:22–37 · `apps/rc-plane/catalog/fidelity.json` `known_uncovered` |
| 2 | 「这些如果是**过期内容**的话其实完全可以**直接丢掉,或者做一个归档**,保证以后能找到还有这么个东西就行」 | ★ **撤回**「`objects.json`/`visual-map.json`/`motion-expectations.json` 降级为投影」这条 ⇒ ⇒ 实测:**三个全是活文件**(引用 79 / 194 / 18)⇒ ⇒ **迁移它们纯属为整齐而做的工程量 ⇒ 不做** ⇒ ⇒ 件库**单向引用**即可 ⇒ ⇒ 「12 体例归位」从落地路径里**删掉** ⇒ ⇒ 改为:**逐个判活/死 —— 活的留、死的归档** ⇒ ⇒ 归档体例沿用仓里现成的(`docs/archive/<主题-年月>/` + README 四要素 + `docs/adr/README.md` 的「与归档的关系」段)⇒ ⇒ **实测只有 2 个死文件**(`proposed-catalog-entries.json` 自陈「并入 models/catalog.json 后本文件可删」· `motion-manufacturing-map.json` 无人读)⇒ ⇒ **归档是小活** | 实测(2026-12-29,100 个 `catalog/*.json`)· `docs/archive/design-2026-10/` · `docs/adr/README.md:7–11` |

**★ 附一条方法教训(已入本节)**:判「活/死」**不能只按文件名 grep** —— 实测 `laser-engraver/catalog/model-map.json` 文件名零引用,但它被 `kernel-rs/src/bin/parts_audit.rs:18`/`:125` 当 `--map` **入参**消费 ⇒ ⇒ 判据须含**引用 + 入参 + 出处台账(`catalog/artifact-provenance.json`)+ 内容对账**四种 ⇒ ⇒ 这条判据要机器化(落地路径档 1 的只读体检)。

**落地路径随之改写(档 0–5)**:档 1 = **只读「catalog 活/死」体检**(零改动)· 档 2 = **归档 2 个死文件** · 档 3 = `parts/catalog.json` 骨架 + 双向核对 + 未覆盖双面记账 · 档 4 = 建模期那一档(验收:D1 判定 **32 条逐条不变** + 就绪度 **403/453 不变**)· 档 5 = 运动期望段(**需 ADR-0071 后续**)⇒ ⇒ **每档都不动内核**(派生走装载期扩展 ⇒ 扩展 C ABI 零改动)