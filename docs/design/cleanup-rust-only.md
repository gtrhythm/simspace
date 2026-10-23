# 纯 Rust 化:清理计划

> **一句话**:仓库里**只剩 Rust**(内核 + 验收套件 + 生成器)⇒ **一个 `.py` 都不留**。
> **先补能力,再删实现** —— 顺序不能反。
>
> 依据:[`./implementation-r1.md`](./implementation-r1.md)(Rust 内核 + 语言中立验收套件)·
> [`./implementation-m2.md`](./implementation-m2.md)(批量台账)· [`../../docs/adr/0040-rust-core-and-extension-boundary.md`](../../docs/adr/0040-rust-core-and-extension-boundary.md)
> (内核 = Rust · 扩展边界 = 稳定 C ABI · **验收套件语言中立**)。
>
> **已拍板(2026-10-23)**:
> **D1 = 跑测器也改成 Rust**(仓库里彻底没有 `.py`)· **D2 = 提交后直接删**(git 历史就是归档)。

---

## §0 先说代价:删掉 Python 到底失去什么

**差分对拍没了。**

那是当前**最强的验证机制**:同一个场景 ⇒ 两套独立实现 ⇒ 整个信封逐字段比对。
100 个用例跑下来 100/100 一致 —— 它抓到的漂移(Rust 侧丢记录 · 错误信封形状不同)都是真 bug。

只留一套实现之后,**没有第二个人来告诉你"你算错了"** ⇒ 只能靠
**冻结的期望 + 逐字段的快照**把网补上。**补网是本计划的第一步,不是可选项。**

---

## §1 现在的家底(实测)

| 项 | 规模 | 去向 |
|---|---|---|
| Python 内核 `kernel/` | **17 个模块 · 5 866 行** | **删** |
| Python 测试 `tests/` | **2 385 行 · 135 条** | 128 条由验收套件接住 · 7 条白盒**移植到 Rust** |
| Python 跑测器 `conformance/run.py` | **565 行** | **移植到 Rust** |
| Python 生成器 `conformance/tools/gen_cases.py` | **2 036 行** | **移植到 Rust**(保住"用例可再生") |
| Python 夹具库 `conformance/fixtures_py.py` | **503 行** | **删**(Rust 侧 `fixtures.rs` 已有,差分对拍已证两边一致) |
| Python 适配器 `conformance/adapters/*.py` | **143 行** | **删/并入 Rust 跑测器** |
| Rust 内核 `kernel-rs/` | **19 个模块 · 11 452 行** | **保留,只加不减** |

**要移植到 Rust 的 Python ≈ 3 200 行**(跑测器 + 生成器)· **要删的 ≈ 8 900 行**(内核 + 测试 + 夹具 + 适配器)。

---

## §2 删之前必须先做的三件事(**顺序不能反**)

### 2.1 快照层 —— 替代差分对拍(**最关键**)

**为什么必须有**:现在用例的期望是**子集匹配**
(例:`{"exit_code": 0, "records_count": 20}`)⇒ 单实现下,
信封里**没被期望覆盖**的字段悄悄变了**不会红**。
(数组的**长度**是被钉住的;但**每一项里的字段**只钉了期望写到的那几个。)
差分对拍正好补上了这个洞(它比的是**整个信封**)。

**做法**:

1. 新增 `conformance/snapshots/<case-id>.json` = 该用例的**完整信封**(规范化 JSON);
2. 跑测器**逐字段**比快照(易变量沿用现有的 `VOLATILE_PATHS`:
   `summary.budget_used.wall_seconds` · `probes.performance` · `probes.hot_loop` ·
   `probes.ledger.budget_used.*.wall_seconds`);
3. `--update-snapshots` **显式**更新(改语义时人工跑一次);
4. 快照**必须人工评审** —— 它会把"当前的 bug"也一起冻进去 ⇒ 评审时与期望一起看。

**前提已实测**:100 个用例的信封**除易变量外逐字段可重复**(0 个非确定)⇒ 快照可行 ✅。

> **顺带的好处**:快照比子集匹配**更严** —— 任何字段的意外变化都会红。

### 2.2 白盒层补到 Rust(**3–5 条,不是 135 条**)

135 条 Python 测试里,**128 条已经有黑盒对应用例** ⇒ 覆盖由验收套件接住。
真正要移植的只有 7 条白盒:

| 白盒测试 | 处理 | 落在哪 |
|---|---|---|
| `test_no_fifth_slot` · `test_fifth_slot_cannot_be_written` · `test_fifth_slot_in_a_dict_is_rejected` · `test_missing_slot_is_rejected` | **Rust 侧编译期已保证**(`JudgementRecord` 只有 4 个字段)⇒ 补 1 条廉价断言(`to_slots()` 恰好 4 个键) | `kernel-rs/src/records.rs` |
| `test_colon_is_taken_at_the_first_occurrence` · `test_at_is_taken_at_the_last_occurrence` | **移植 2 条**(覆盖键的切分口径) | `kernel-rs/src/loader.rs` |
| `test_unknown_conclusion_goes_to_unjudged` | **移植 1 条**(台账分流) | `kernel-rs/src/records.rs` |

> ⚠ **这 3–5 条是下限,不是上限**。Rust 内核现在**只有 1 条单元测试** ——
> 改内部代码时**没有网**。顺带补齐:`json.rs` · `canonical.rs` · `units.rs` ·
> `predicates.rs` 这几个纯函数的边界用例(它们是差分对拍之外的"数值正确性"保险)。

### 2.3 用例生成器**移植到 Rust**(保住"用例可再生")

`conformance/tools/gen_cases.py`(2 036 行)现在是 M-2 那条纪律的载体:
**"用例不许手改 —— 用生成器重新生成"**。
删掉它 ⇒ 用例变成"冻了就没人管"的死数据 ⇒ **纪律断掉**。

**做法**:

1. M-1 定义的构造器从 `kernel/scenario.py` 搬进 Rust(`kernel-rs/src/fixtures.rs` 旁边新模块);
2. 生成器用 crate 自己的 `Json` + `jobj!` 宏写用例(内核**零第三方依赖**这条不变);
3. 重生成 ⇒ 与现有用例**解析后逐字段相同**(⚠ **不是逐字节相同** ——
   Python 的 `json.dump(indent=2)` 与 Rust 的浮点文本可能差一位 ⇒
   CI 的检查改成"重生成 ⇒ **解析后**逐字段相同");
4. 100 个用例全部重新生成 ⇒ 现有的期望(子集)与快照(金标)都保住。

> **顺带**:生成器在 Rust 里 ⇒ **`kernel/scenario.py` 的扩展实现那部分可以直接删**
> (Rust 侧 `fixtures.rs` 已有 `asm.*`/`conf.*`,差分对拍已证两边逐字段一致)。

---

## §3 执行步骤(九步,每步一道闸门)

### 里程碑 M2-C1「Rust 化验收套件 + 加网」—— **产品语义一个字不改**

| 步 | 做什么 | 闸门 |
|---|---|---|
| **0** | **先提交现状** | ⚠ 现在 `kernel/` `tests/` `conformance/` `kernel-rs/` **都还没进 git**(`git status` 是 `??`)⇒ **直接删 = 永久丢失**。先提交(含 Python)⇒ 删除变成"历史里还在" |
| **1** | **crate 重构**:`kernel-rs/src/lib.rs`(全部模块)+ `src/main.rs`(内核 CLI,变薄)+ `src/bin/`(跑测器 / 生成器) | `cargo build` 绿;**内核二进制行为不变**(同一批请求 ⇒ 同一封信封) |
| **2** | **跑测器移植到 Rust**(565 行 → Rust):载用例 · 跑内核 · 匹配(**全套指令**:`$exists` `$type` `$len` `$contains` `$gte` `$lte` `$ne` `$matches` `$any_of` + 数组的**键控/位置**两种口径)· 报告格式与现在**一致**(PASS/FAIL/GAP 分节) | 新跑测器对 Rust 内核 **100/100**;与旧 Python 跑测器**同一批用例、同一批结论** |
| **3** | **快照层**(§2.1):100 个快照 + 逐字段比 + `--update-snapshots` | 快照生成 + 跑测器绿 + 快照**人工评审**过 |
| **4** | **白盒移植 + Rust 单元测试补齐**(§2.2) | `cargo test` 绿 + 验收套件仍 100/100 |
| **5** | **生成器移植到 Rust**(§2.3) | 重生成 ⇒ **解析后**与现有 100 个用例逐字段相同 |

### 里程碑 M2-C2「删实现」

| 步 | 做什么 | 闸门 |
|---|---|---|
| **6** | **删 Python 夹具与适配器**(`conformance/fixtures_py.py` · `conformance/adapters/*.py`) | 套件对 Rust 仍 100/100;旧命令 `--adapter python_ref` **明确报错"已移除"**(不是静默消失) |
| **7** | **删 `kernel/` + `tests/`** | 套件绿 + `cargo test` 绿 + 自检绿 |
| **8** | **删旧的 Python 跑测器与生成器**(`conformance/run.py` · `conformance/tools/gen_cases.py`) | 新 Rust 跑测器接管;文档里的命令全部改掉 |
| **9** | **容器 + 文档回填**(§7) | 容器重建 + `./manage.sh verify` 绿(**有 docker 才做**;没有就照实写"未验证") |

> **不许把"删"和"改语义"放进同一次提交** —— 那样出问题时分不清是谁的锅。
> 本计划**全程不改产品语义**;真要改语义,另起一轮。

---

## §4 删完之后,验证能力的变化(诚实表)

| 能力 | 现在 | 删之后 | 补偿 |
|---|---|---|---|
| 语义回归(黑盒) | 100 用例 + 差分 | 100 用例 + **逐字段快照**(**更严**) | §2.1 |
| 白盒(内部 API) | 135 条 Python | **3–5 条 Rust** + 编译期保证 + 建议补齐的纯函数用例 | §2.2 |
| **独立第二意见** | **有**(差分对拍) | **没有** ⚠ | 快照 + 期望逐字段钉住(含错误明细)+ 评审 |
| 过程退出码 | 4 条 CLI 测试 | 跑测器**仍然断言**"进程退出码 == 信封 `exit_code`"(沿用现有 Rust 适配器的做法)⇒ **不丢** | — |
| 用例可再生 | ✅ | ✅(生成器也改成 Rust) | §2.3 |
| 产品里的 Python 依赖 | 无(C ABI 边界) | 无 | — |

> **诚实说一句**:少了一套实现 ⇒ **少了一个能发现"你也这样算错了"的机制**。
> 这是真的损失,不是"没关系"。补偿手段(快照 + 评审 + 期望钉死)能挡住**意外**的漂移,
> 挡不住**两套实现同时想错同一件事**。所以:
> **验收套件要继续当尺子,不是当橡皮擦。**

---

## §5 明确不做

| 不做 | 为什么 |
|---|---|
| **不动 `kernel-rs/include/simspace_ext.h` 的 C ABI** | 那是扩展边界,ADR-0040 钉死的 |
| **不删 `docs/archive/` 的历史文档** | 归档件是追溯用的 |
| **不在删 Python 的同时改产品语义** | 出问题分不清锅 |
| **不动 `viewer/`** | 它不是内核的一部分 |
| **不给内核加第三方依赖**(serde / serde_json 等) | ADR-0040:内核零第三方依赖。跑测器与生成器**也在这个 crate 里** ⇒ 同样不引第三方 ⇒ JSON 读写用 crate 自己的 `json.rs` |

---

## §6 风险与对策

| 风险 | 迹象 | 对策 |
|---|---|---|
| 快照把**当前的 bug** 也冻进去 | 快照与期望对不上 | 快照**必须人工评审**(与期望一起看);评审结论写进 ROADMAP 的变更记录 |
| 跑测器移植时**匹配语义走样** | 新旧跑测器结论不一致 | Step 2 的闸门就是"**同一批用例、同一批结论**";两个跑测器**并排跑一轮**再删旧的 |
| 生成器移植后**用例悄悄变了** | 重生成与现有用例对不上 | 闸门是"**解析后逐字段相同**";字节不同是允许的(浮点文本),但**字段不同不行** |
| 删完之后没人再生成用例 | 用例与代码慢慢脱节 | 生成器在 Rust 里(§2.3);**CI 里跑"重生成 ⇒ 必须无差异"** |
| Rust 内部 API 缺网 | 改内部代码心里没底 | §2.2 的 3–5 条只是**下限**;纯函数模块补齐边界用例 |
| 文档大面积写着"差分对拍" | 读者按旧口径理解 | Step 9 一次性回填(清单见 §7) |
| 有人顺手把 Python 的语义"改进"进 Rust | 没有对照物了 | 删掉 Python 之后**没有第二意见** ⇒ 语义变更必须走"改期望 + 改快照 + 写理由"的流程 |

---

## §7 文档回填清单(Step 9)

删完之后,下列位置**必须**改(否则文档就在骗人):

| 文件 | 位置 | 要改成 |
|---|---|---|
| [`../../conformance/README.md`](../../conformance/README.md) | §2 两个适配器 · §9 状态表 | 只剩 Rust 跑测器;加"快照层"说明 |
| [`../../conformance/envelope.md`](../../conformance/envelope.md) | — | 加"快照"这一层(它是验收套件的一部分) |
| [`../../conformance/tools/traceability.md`](../../conformance/tools/traceability.md) | §1 汇总 · §2 白盒条目 | 白盒 7 条改成"已移植到 Rust 单元测试";去掉"两套实现"的措辞 |
| [`../../docs/ROADMAP.md`](../../docs/ROADMAP.md) | §0 当前状态 · 变更记录 | 加 M2-C 两个里程碑;改"差分对拍"的措辞 |
| [`./overview.md`](./overview.md) | 完成度诚实表 · 实现行 | 同上 |
| [`./implementation-plan.md`](./implementation-plan.md) | §9 进度表 | 加 M2-C 行 |
| [`./implementation-r1.md`](./implementation-r1.md) · [`./implementation-m2.md`](./implementation-m2.md) | 差分对拍那几节 | **正文不改**(那是历史记录)⇒ 只在文末加一句"该轮之后差分对拍已退役,见 M2-C" |
| [`./README.md`](./README.md) | 文档地图 | 登记本文件 |
| [`../../Dockerfile`](../../Dockerfile) | 注释 · `ENV PYTHONPATH` · 挂载 | 去掉 Python 内核的痕迹;**镜像里的 Python 依赖保留**(FastAPI/uvicorn 是给将来的 API 服务的,与内核无关) |
| [`../../manage.sh`](../../manage.sh) | `verify` 分支 | 从"差分对拍"改成"跑测器 + `cargo test` + 快照比对" |
| [`../../simspace-entrypoint.sh`](../../simspace-entrypoint.sh) · [`../../supervisord-simspace.conf`](../../supervisord-simspace.conf) | 启动提示 | 去掉 `python3 -m kernel` 的说法 |
| [`./selfcheck.py`](./selfcheck.py) | 检查项 | 加"M2-C 在位"的几项(快照齐 · 无 Python 内核 · 跑测器在 Rust) |

---

## §8 里程碑与提交

| 里程碑 | 内容 | 产品语义有没有变 |
|---|---|---|
| **M2-C1「Rust 化验收套件 + 加网」** | crate 重构 · 跑测器移植 · 快照层 · 白盒移植 · 生成器移植 | **没变**(只是验证更严、工具链纯 Rust) |
| **M2-C2「删实现」** | 删 Python 内核 / 测试 / 夹具 / 适配器 / 旧跑测器 / 旧生成器 + 文档回填 | **没变** |

**每步一个提交**(Step 0 的提交除外 —— 那是"存档"性质的)。

---

## §9 一句话的执行顺序

```text
提交现状(存档)
  → crate 重构 → 跑测器(Rust)→ 快照层 → 白盒移植 → 生成器(Rust)
  → 删夹具/适配器 → 删 kernel/ + tests/ → 删旧跑测器/生成器 → 文档回填
```

**每一步都有闸门;闸门不过就不许进下一步。**
