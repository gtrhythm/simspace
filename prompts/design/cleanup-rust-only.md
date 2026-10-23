# 纯 Rust 化:清掉 Python 实现(验收套件也改成 Rust)

> **一句话**:把仓库里**最后一点 Python 去掉** —— 内核(`kernel/`)、测试(`tests/`)、夹具
> (`fixtures_py.py`)、适配器、**跑测器**、**生成器** ⇒ **一个 `.py` 都不留**。
> ⚠ **先补网,再删实现**:删掉差分对拍之前,必须先把"逐字段快照 + Rust 白盒测试 + Rust 生成器"补上,
> 否则**唯一的第二意见**就没了。
>
> 依据:[`docs/design/cleanup-rust-only.md`](../../docs/design/cleanup-rust-only.md)
> (**本轮的唯一真源**:九步执行 · 三件必做 · 闸门 · 回填清单)·
> [`docs/design/implementation-r1.md`](../../docs/design/implementation-r1.md)(Rust 内核 + 语言中立验收套件)·
> [`docs/design/implementation-m2.md`](../../docs/design/implementation-m2.md)(批量台账 · 100 个用例)·
> [`docs/adr/0040-rust-core-and-extension-boundary.md`](../../docs/adr/0040-rust-core-and-extension-boundary.md)
> (内核 = Rust · 扩展边界 = 稳定 C ABI · 内核零第三方依赖)·
> [`docs/adr/0037-atoms-and-aggregation.md`](../../docs/adr/0037-atoms-and-aggregation.md)
> (聚合归调用方)。
>
> **已拍板(2026-10-23,别再讨论)**:
> **D1 = 跑测器也改成 Rust**(仓库里彻底没有 `.py`)· **D2 = 提交后直接删**(git 历史就是归档)。

---

## 【0. 输入与铁律】

**输入(全部在仓库里,不要凭记忆补)**

| 读什么 | 为什么 |
|---|---|
| [`docs/design/cleanup-rust-only.md`](../../docs/design/cleanup-rust-only.md) | **本轮的施工图**:§2 三件必做 · §3 九步与闸门 · §4 验证能力变化 · §7 回填清单。**先读它** |
| [`conformance/run.py`](../../conformance/run.py)(565 行) | **要移植成 Rust 的跑测器**:匹配语义 · 指令集 · 报告格式 · 易变量清单,全部照它 |
| [`conformance/tools/gen_cases.py`](../../conformance/tools/gen_cases.py)(2 036 行) | **要移植成 Rust 的生成器**:100 个用例的定义与期望,一个不能少 |
| [`conformance/fixtures_py.py`](../../conformance/fixtures_py.py)(503 行) | 夹具扩展的 Python 版;Rust 侧 `kernel-rs/src/fixtures.rs` 已有等价实现(**差分对拍已证两边逐字段一致**) |
| [`kernel/scenario.py`](../../kernel/scenario.py) | ①M-1 定义的构造器(纯数据)⇒ 搬进 Rust;②扩展实现 ⇒ **删**(Rust 侧已有) |
| [`kernel-rs/src/`](../../kernel-rs/src/)(19 个模块) | **要改的实现**;`main.rs` 要拆成 `lib.rs` + 薄 CLI + 两个 bin |
| [`tests/test_m2.py`](../../tests/test_m2.py) 等 8 个文件(135 条) | 128 条已有黑盒用例 ⇒ 覆盖由验收套件接住;**7 条白盒**要移植(见 §3) |
| [`conformance/tools/traceability.md`](../../conformance/tools/traceability.md) | 单元测试 → 用例的**逐条对照表**;白盒 7 条在哪一行,改完要同步 |
| [`docs/design/implementation-spec.md`](../../docs/design/implementation-spec.md) §5 | 16 条不变量(本轮**不新增、不删除**) |

**铁律(违反即返工)**

1. **产品语义一个字不改** —— 本轮是**清理**,不是改设计。
   任何"顺手改一下"都要**另起一轮 + 写理由**。
2. **先补网,再删** —— 顺序是:**快照层 → 白盒移植 → 生成器移植 → 才轮到删**。
   跳步 ⇒ 单实现下没人能发现"你也这样算错了"。
3. **不许手改 `conformance/cases/*.json`** —— 用生成器重新生成;
   **闸门 = 重生成后「解析后逐字段相同」**(字节可以不同:Python 与 Rust 的浮点文本可能差一位;
   **字段不同不行**)。
4. **内核零第三方依赖**(ADR-0040)—— 跑测器与生成器**也在这个 crate 里**
   ⇒ 同样不许引 serde / serde_json ⇒ JSON 读写用 crate 自己的 `json.rs`。
5. **每步一道闸门** —— 闸门不过就**停在那一步**,不许进下一步(闸门写在 §5 的表里)。
6. **不许静默删东西** —— 删适配器后,旧命令 `--adapter python_ref` 要**明确报错**"已移除",
   不是静默消失;删掉的每一项都要在 ROADMAP 的变更记录里**点名**。
7. **差分对拍退役要写清楚** —— 它是**历史**;新写的东西不许再依赖它。
8. **不许自造词** —— 本轮不引入任何新系统概念;新模块名照现有风格(`loader.rs` · `records.rs` · …)。

---

## 【1. T0:已经拍板的事(照做,不用再讨论)】

### 1.1 crate 的新形状

```
kernel-rs/
  Cargo.toml          # 加 [lib] name = "simspace_kernel" path = "src/lib.rs"
  src/lib.rs          # 全部模块(pub mod canonical; pub mod contact; …)—— 原 main.rs 的 mod 列表搬过来
  src/main.rs         # 内核 CLI:变薄(只留参数解析 + 调 envelope::run_request)
  src/bin/conformance.rs   # 跑测器(新)
  src/bin/gen_cases.rs     # 用例生成器(新)
```

* `src/bin/*.rs` 用 `use simspace_kernel::…` 拿模块 ⇒ **lib 目标必须先拆出来**;
* **内核二进制的行为不许变**:同一批请求 ⇒ 同一封信封(Step 1 的闸门就是这条)。

### 1.2 跑测器(Rust)的命令行

| 参数 | 行为 |
|---|---|
| `conformance` (默认) | 跑全部用例,对 **Rust 内核**;逐个打印 `PASS/FAIL/GAP <id> <title>` |
| `--case <串>` | 只跑 id 里含这个串的用例 |
| `--verbose` / `-v` | 打印失配细节(现在 Python 版每行 `      · <问题>`) |
| `--json` | 机读报告(与现在同字段) |
| `--list` | 只列用例 |
| `--update-snapshots` | **显式**重写 `conformance/snapshots/*.json` |
| `--snapshots <目录>` | 快照目录(默认 `conformance/snapshots`) |

* `--adapter` / `--diff` **删掉**(只剩一套实现)⇒ 但**旧命令要给出明确报错**(铁律 6);
* **报告格式与现在一致**(PASS/FAIL/GAP 三态 · 分节 · 末尾"通过 N/N"· `GAP` 单列一节)。

### 1.3 快照长什么样

* 路径:`conformance/snapshots/<case-id>.json`;
* 内容:该用例的**完整信封**(**逐字段**,与 Python 版跑出来的**同一个信封**);
* 比对:**逐字段相等**,但**易变量跳过** —— 沿用现在 `VOLATILE_PATHS` 那四条:
  `summary.budget_used.wall_seconds` · `probes.performance` · `probes.hot_loop` ·
  `probes.ledger.budget_used.*.wall_seconds`;
* **生成方式**:`--update-snapshots`;**必须人工评审**(见主持人备注第 2 条)。

### 1.4 生成器(Rust)的要求

* 用 crate 自己的 `Json` + `jobj!` 宏写用例(内核零依赖这条不变);
* M-1 定义的构造器从 `kernel/scenario.py` 搬进 Rust(纯数据 ⇒ 照搬);
* 输出:`conformance/cases/<case-id>.json`,**键顺序与现在一致**
  (`id` · `title` · `covers` · `repeat` · `request` · `expect`);
* **闸门**:重生成 ⇒ 与现有 100 个用例**解析后逐字段相同**。

---

## 【2. T1:把 crate 拆开 + 把跑测器搬进 Rust**

### 2.1 crate 重构(Step 1)

1. `src/main.rs` 的 `mod` 列表搬进 `src/lib.rs`,改成 `pub mod`;
2. `src/main.rs` 只留参数解析 + `envelope::run_request` + 退出码;
3. `Cargo.toml` 加 `[lib] name = "simspace_kernel" path = "src/lib.rs"`;
4. `src/bin/` 下先放一个占位 bin,确认 `cargo build` / `cargo test` 都绿。

### 2.2 跑测器移植(Step 2)—— **匹配语义必须一字不差**

照 [`conformance/run.py`](../../conformance/run.py) 逐条搬:

| 要搬的东西 | 细节 |
|---|---|
| **指令集** | `$exists` · `$type` · `$len` · `$contains` · `$gte` · `$lte` · `$ne` · `$matches` · `$any_of`;`$exists: false` 表示"**不许有**这个键" |
| **对象匹配** | **子集**:期望里写了的键才比;没写的**不比** |
| **数组匹配** | 期望项**都带 `key`** ⇒ 按 `key` 配对(缺的/多的要报);否则**按位置**比,**长度必须相等** |
| **值的相等** | 数字按数值比;**布尔与数字要分开**(Python 的 `True == 1` 是陷阱) |
| **`repeat`** | 用例里带 `repeat: N` ⇒ 跑 N 遍,**逐字段相同**才算过 |
| **GAP** | 性能差距**单列一节**,**不判成通过**(目标写死在 ADR-0040,不放水) |
| **易变量** | 见 §1.3 |
| **错误明细检查** | 现在 Python 版有 `check_error_detail`(有错误信封 ⇒ 期望里必须**整个 `error` 对象七个字段**都在且**严格相等`)⇒ **一并搬过来** |

> ⚠ **这一步的闸门**:新 Rust 跑测器与旧 Python 跑测器**并排跑一轮**:
> **同一批用例、同一批 PASS/FAIL/GAP 结论、同一批失配细节**。
> 不一致 ⇒ 是移植走样了,先查清再往下走。

---

## 【3. T2:补网的三件事**

### 3.1 快照层(Step 3)

1. 生成 100 个快照(`--update-snapshots`);
2. **人工评审**:抽查每类用例的快照(尤其 **错误信封** · **台账** · **性能**),
   确认里面**没有**被冻进去的 bug;
3. 快照纳入仓库,闸门 = 跑测器(带快照比对)对 Rust 内核 **100/100**。

### 3.2 白盒移植到 Rust(Step 4)

只移植 **7 条白盒**(其余 128 条已有黑盒用例):

| 白盒测试 | 移植成 |
|---|---|
| `test_no_fifth_slot` · `test_fifth_slot_cannot_be_written` · `test_fifth_slot_in_a_dict_is_rejected` · `test_missing_slot_is_rejected` | **1 条** Rust 单元测试:`to_slots()` 的键**恰好四个**(`conclusion` · `witness` · `dependency` · `uncovered`)—— Rust 侧字段数本来就是编译期保证的,这条把它**钉成可执行的断言** |
| `test_colon_is_taken_at_the_first_occurrence` · `test_at_is_taken_at_the_last_occurrence` | **2 条**(`kernel-rs/src/loader.rs`):覆盖键的切分口径(`:` 取第一个 · `@` 取最后一个) |
| `test_unknown_conclusion_goes_to_unjudged` | **1 条**(`kernel-rs/src/records.rs`):"判不了"落进 `unjudged`、**不进** `rows` |

> 顺带(建议,不是闸门):`json.rs` · `canonical.rs` · `units.rs` · `predicates.rs`
> 这几个纯函数的边界用例 —— 它们是差分对拍之外的"数值正确性"保险。

### 3.3 生成器移植(Step 5)

见 §1.4。闸门 = 重生成 ⇒ **解析后逐字段相同**。

---

## 【4. T3:删实现 + 收口】

### 4.1 删的顺序(Step 6 → 9)

| 步 | 删什么 | 闸门 |
|---|---|---|
| 6 | `conformance/fixtures_py.py` · `conformance/adapters/*.py` | 套件对 Rust 仍 100/100;旧命令**明确报错** |
| 7 | `kernel/`(17 个模块)· `tests/`(8 个文件) | 套件绿 + `cargo test` 绿 + 自检绿 |
| 8 | `conformance/run.py` · `conformance/tools/gen_cases.py` | 新 Rust 跑测器接管;**文档里的命令全部改掉** |
| 9 | 容器 + 文档回填(清单见 [`cleanup-rust-only.md`](../../docs/design/cleanup-rust-only.md) §7) | 容器重建 + `./manage.sh verify` 绿(**有 docker 才验;没有就照实写"未验证"**) |

### 4.2 Step 0(**先做,不许跳**)

⚠ `kernel/` `tests/` `conformance/` `kernel-rs/` **现在都还没进 git**(`git status` 是 `??`)
⇒ **直接删 = 永久丢失**。
⇒ **先提交现状**(含 Python),删除才变成"历史里还在"。

### 4.3 文档回填(Step 9)

严格照 [`cleanup-rust-only.md`](../../docs/design/cleanup-rust-only.md) §7 的清单逐条改:

* `conformance/README.md` · `conformance/envelope.md` · `conformance/tools/traceability.md`
* `docs/ROADMAP.md` · `docs/design/overview.md` · `docs/design/implementation-plan.md`
* `docs/design/implementation-r1.md` · `docs/design/implementation-m2.md`
  —— **正文不改**(那是历史记录)⇒ **只在文末**加一句"该轮之后差分对拍已退役,见 M2-C";
* `docs/design/README.md`(文档地图)· `docs/README.md` · `prompts/README.md` · `prompts/design/README.md`
* `Dockerfile` · `manage.sh` · `simspace-entrypoint.sh` · `supervisord-simspace.conf`
* `docs/design/selfcheck.py` —— 加"M2-C 在位"的几项(**快照齐 · 无 Python 内核 · 跑测器在 Rust**)

> ⚠ **镜像里的 Python 依赖保留**(FastAPI / uvicorn / numpy 是给将来的 API 服务与 viewer 工具链的,
> 与内核无关)—— 只去掉**内核的** Python 痕迹。

---

## 【5. 闸门一览(每一步的门;不过就停在那一步)】

| 步 | 做什么 | 闸门 |
|---|---|---|
| **0** | **提交现状**(存档;`kernel/` `tests/` `conformance/` `kernel-rs/` 都还没进 git) | 提交在;`git status` 里不再是 `??` |
| **1** | crate 重构(`lib.rs` + 薄 CLI + 两个 bin) | `cargo build` / `cargo test` 绿;**内核二进制产出的信封与重构前逐字段相同** |
| **2** | 跑测器移植到 Rust | 新旧跑测器**并排跑**:同一批用例 · 同一批 PASS/FAIL/GAP · 同一批失配细节 |
| **3** | 快照层 | 100 个快照齐 + **人工评审**过 + 跑测器 100/100 |
| **4** | 白盒移植 + Rust 单元测试 | `cargo test` 绿(7 条白盒都有对应)+ 套件 100/100 |
| **5** | 生成器移植到 Rust | 重生成 ⇒ **解析后逐字段相同** |
| **6** | 删夹具与适配器 | 套件 100/100;旧命令**明确报错** |
| **7** | 删 `kernel/` + `tests/` | 套件绿 + `cargo test` 绿 + 自检绿 |
| **8** | 删旧跑测器与旧生成器 | 新 Rust 跑测器接管;文档里的命令全改 |
| **9** | 容器 + 文档回填 | 容器重建 + `./manage.sh verify` 绿(**有 docker 才验**) |

---

## 【6. 完成判据】

1. **仓库里没有一个 `.py`**(用 `find . -name '*.py' -not -path './target/*'` 核);
2. **验收套件**:100 个用例对 Rust 内核 **100/100**;报告格式与现在一致;
3. **快照层**:100 个快照齐;**逐字段**比对(含易变量豁免);`--update-snapshots` 可用;
4. **白盒**:7 条白盒都有 Rust 单元测试;`cargo test` 绿;
5. **生成器**:Rust 版能重生成 100 个用例;重生成 ⇒ **解析后逐字段相同**;
6. **产品语义没变**:同一批请求 ⇒ 内核二进制产出的信封与清理前**逐字段相同**
   (可用清理前的快照当基准);
7. **文档回填**完成(§4.3 清单逐条);**没有推翻任何既有 ADR**;
8. `python3 docs/design/selfcheck.py` **全绿**(**项数由脚本自核**);
9. **容器**:Rust 内核 + 验收套件在容器里都在,`./manage.sh verify` 绿
   (有 docker 才验;**没有就写明未验证,不许假装验过**);
10. **ROADMAP** 里记 M2-C 两个里程碑 + 变更记录(**点名删掉了什么**)。

---

## 【7. 不要做】

- ❌ **不要在删 Python 的同时改产品语义** —— 出问题分不清锅;语义变更另起一轮;
- ❌ **不要跳步** —— 快照层 / 白盒移植 / 生成器移植**都在删之前**;
- ❌ **不要手改 `conformance/cases/*.json`** —— 用生成器重新生成;
- ❌ **不要给内核(或跑测器)引第三方依赖** —— serde 也不行(ADR-0040);
- ❌ **不要动 `kernel-rs/include/simspace_ext.h` 的 C ABI**;
- ❌ **不要删 `docs/archive/` 的历史文档**;
- ❌ **不要动 `viewer/`**;
- ❌ **不要静默删** —— 旧命令要明确报错;删掉的每项要在 ROADMAP 点名;
- ❌ **不要用"快照比过了"当"语义对"** —— 快照会把**当前的 bug** 也冻进去(见主持人备注第 2 条);
- ❌ **不要在删完之后还留一个"参考实现"的说法** —— 文档里"差分对拍"要么注明退役,要么改掉;
- ❌ **不要自造词** —— 本轮不引入新系统概念。

---

## 附:主持人备注(五个最容易踩的坑)

1. **最大的坑:把"删实现"当成"顺手清理"** —— 这不是清理,是**换掉唯一的第二意见**。
   所以顺序是:**先补网(快照 + 白盒 + 生成器),再删**。网补不上就别删。
2. **快照会把当前的 bug 一起冻进去** —— 快照是"金标",不是"正确答案"。
   生成完**必须人工评审**:拿几类用例(错误信封 · 台账 · 性能)对着期望逐条看。
   评审结论写进 ROADMAP 的变更记录。
3. **跑测器移植最容易走样的是匹配语义** —— "对象是子集匹配"· "数组长度要相等"·
   "布尔不等于 1"· "`$exists: false` 是'不许有'"—— 这四条错了,套件会**假绿**。
   ⇒ 闸门是**新旧跑测器并排跑**,结论与失配细节必须**一字不差**。
4. **生成器移植的坑在浮点文本** —— Python 的 `json.dump` 与 Rust 的浮点格式可能差一位
   ⇒ 闸门是"**解析后**逐字段相同",**不是**逐字节相同。别为了凑字节去改用例内容。
5. **Step 0 那个提交别忘了** —— 现在 `kernel/` `tests/` `conformance/` `kernel-rs/` **都没进 git**。
   不先提交就删 ⇒ **永久丢失**,git 里也翻不回来。
