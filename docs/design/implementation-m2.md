# 实现轮次 M2 —— 批量台账(参数覆盖 · 批量运行 · 批量台账)

> **一句话**:把"**同一批东西各跑一遍**"这件事做出来 ——
> **参数覆盖在装载期做**(现在参数只进出处、不改定义)⇒ 一批变体各跑各的 ⇒ 出一份**批量台账**
> ((变体 × 作用对象) → 记录引用 + 未判到项 + 预算消耗)。
> **台账是索引,不是总判断** —— "存在/不存在"归调用方在台账上组装(ADR-0037)。
>
> 依据:[`docs/REQUIREMENTS.md`](../../docs/REQUIREMENTS.md)**SP-23**(批量运行入口 + 批量台账)·
> [`docs/design/implementation-spec.md`](../../docs/design/implementation-spec.md)**A-10**(批量与台账)·
> **A-20**(批量台账是索引)· **A-13**(预算与结构化截断)·
> [`docs/design/system-anatomy.md`](../../docs/design/system-anatomy.md)**§3.6**(参数覆盖发生在装载期)·
> [`docs/adr/0036-parallel-management-positioning.md`](../../docs/adr/0036-parallel-management-positioning.md)
> (运行间并行属于"环境")· [`docs/design/implementation-r1.md`](./implementation-r1.md)(上一轮:Rust 内核 + 验收套件 + 差分对拍)。

---

## §1 这一轮的产出

| 产出 | 在哪 | 状态 |
|---|---|---|
| **装载期参数覆盖**(覆盖只改属性值 ⇒ 生成新的 Space ⇒ 读写集不变 ⇒ 依赖图可复用) | `kernel/loader.py` · `kernel-rs/src/loader.rs` | ✅ 两套实现**逐字一致** |
| **批量运行入口**(`variants`:每个变体一份 Space ⇒ 各跑各的) | `kernel/envelope.py` · `kernel-rs/src/envelope.rs` | ✅ |
| **批量台账探针 `ledger`**(行 / 未判到项 / 预算消耗 / 记录) | `kernel/records.py` · `kernel-rs/src/records.rs` | ✅ |
| **验收套件**:81 → **100 个用例**(M2 新增 20 个) | [`conformance/`](../../conformance/) | ✅ 对 Python 参考实现 **100/100** |
| **差分对拍** | `python3 conformance/run.py --diff python_ref rust_kernel` | ✅ **100/100 完全一致** |
| **单元测试**:114 → **135 条**(M2 新增 21 条) | [`tests/`](../../kernel-rs/)(M2-C 后只剩 Rust 单元测试)| ✅ 全绿 |
| **常设检查**:有错误信封的用例 ⇒ **整个 `error` 对象逐字段钉住** | `conformance/run.py` · `conformance/tools/gen_cases.py` | ✅(补上上一轮的盲区) |
| **只量子步循环的性能探针 `hot_loop`**(固定开销与算法成本分开报) | `kernel/envelope.py` · `kernel-rs/src/envelope.rs` | ✅ |

**Python 语义参考实现(`kernel/`)原样保留**(135 条单元测试仍全绿)——
它是差分对拍的一边,**不是**被删掉的中间产物。

---

## §2 T0 三个落地决定(先定,再写代码)

> 判据与要求见 [`prompts/design/implementation-m2-batch.md`](../../prompts/design/implementation-m2-batch.md)【1. T0】。
> 回填位置:[`system-anatomy.md`](./system-anatomy.md)§10 第 **6** 条(增量装载)。

### 决定一:参数覆盖**怎么写** —— **(量名, 归属键)**

| 项 | 内容 |
|---|---|
| **写法** | `"<量名>@<归属模式>:<作用对象标识>"`,例 `{"nominal_gap@pair:face_03": 0.002}` |
| 为什么这么写 | 量名 + 归属键就是**状态寻址唯一的说法**(逐量交换用的也是它)⇒ **不引入新语法** ⇒ 不用写新 ADR |
| 切分口径 | `:` 取**第一个**(作用对象标识由外部给定,可能带 `:`);`@` 取**最后一个**(量名可能带 `@`);归属模式只有 `member`/`pair` |
| 判据 | 覆盖**只改属性值**;**不改读写集** ⇒ 依赖图可复用(anatomy §3.6 第 3 条);覆盖值**进出处** |

> **为什么归属键用"外部给定的作用对象标识"而不是归属键文本**(`bolt_03+plate_03`):
> 作用对象标识**由外部给定且在批量内稳定**(A20)—— 判据的作用对象、批量台账的行、
> 覆盖的定位,**用的是同一套名字** ⇒ 调用方只需要记一套 id。

### 决定二:批量台账**长什么样**

```json
{
  "variants": [{"id": "v_base", "params": {}, "params_hash": "…", "hash": "…",
                "status": "normal", "exit_code": 0,
                "target_count": 20, "judged_count": 20, "unjudged_count": 0}],
  "rows":      [{"variant": "v_base", "target": "face_01",
                 "criterion": "gap_within_tolerance",
                 "conclusion": "成立",
                 "record_ref": {"variant": "v_base", "index": 0}}],
  "unjudged":  [{"variant": "v_base", "target": "face_07",
                 "criterion": "gap_within_tolerance",
                 "reason": "运行被截断(预算耗尽):系统没能把这次判定跑完",
                 "record_ref": null}],
  "budget_used": {"v_base": {"steps": 1, "extension_calls": 800, "wall_seconds": 0.01, "time": 0.1}},
  "records":    {"v_base": [{…判定记录(四槽)…}]}
}
```

| 项 | 决定 | 理由 |
|---|---|---|
| 行装什么 | 变体 · 作用对象 · 判据 · **结论** · 记录引用 | A-10 的形状 |
| **行的排法** | 按 **(变体 id, 作用对象 id)** 排 | 铁律 5:同一批变体跑几遍都逐行一样 ⇒ 以后并行化**只是改速度,不动输出** |
| **未判到项** | **单列**在 `unjudged` 里,**不塞进 `conclusion`** | E-1 的命门:"未找到"≠"不存在" |
| **判不了的记录** | 结论为"判不了"的记录**也落进 `unjudged`**(不进 `rows`) | 台账的 `conclusion` 只装"判到了的"两种结论;"判不了"与"未判到"同类 |
| **预算消耗** | `budget_used` 按**变体 id** 分列 | A-10:每个变体用了多少 |
| **不给总判断** | 台账里**没有**"存在/不存在/整体合格"这种字段 | ADR-0037:聚合归调用方 |
| `record_ref` | `{"variant": …, "index": …}` —— 指回 `records[变体][下标]` | 指针要**能解**,不能只是一串文本 |

> **判据核对**:行数 = 变体数 × 作用对象数(每行有结论 + 记录引用);
> "未判到"单列且**与"不成立"分开**;`record_ref` 指回该变体那条判定记录。

### 决定三:变体之间**要不要一起跑** —— **先串行跑通**

| 项 | 决定 | 理由 |
|---|---|---|
| 本轮 | **串行** | 真并行会打乱**事件流顺序** ⇒ 差分对拍会红 ⇒ 那要先有"顺序怎么定"的方案(切分,M3) |
| 输出稳定性 | 台账的行**按 (变体, 作用对象) 排** | 以后并行化**只是改速度,不动输出、不破差分** |
| 判据 | 同一批变体跑两遍 ⇒ 台账**逐行相同**(有用例:`m2-ledger-stable-across-runs`,`repeat: 2`) | 铁律 5 |

### 决定四(补):**增量装载**怎么算 —— 共享图,克隆其余

> 这条对应 [`system-anatomy.md`](./system-anatomy.md)§10 第 **6** 条("M2 再定")。

| 项 | 决定 | 理由 |
|---|---|---|
| 依赖图 | **共享**(`Arc<DependencyGraph>`;Python 侧共享同一个对象) | 覆盖不改读写集 ⇒ 图**不用重建**(anatomy §3.6 第 3 条) |
| 其余部分 | 每个变体**克隆一份 Space**,只把被覆盖的属性值换掉 | "覆盖 = 生成一份新的具体定义(新的 Space)";克隆而不是重载 ⇒ 不重跑装载期检查 |
| 每变体的固定成本 | **O(定义大小)**(实测:20 个面 ≈ 274 µs/变体) | 每个变体**本来就要一份自己的状态**(那是内在的);Space 克隆让固定成本大约**翻倍** |
| 下一步 | 把 Space 的静态部分也 `Arc` 化 ⇒ 每变体成本再降 ≈ 2× | 复杂度不变(状态布局仍然是 O(定义大小)),只是常数 |

---

## §3 T1:装载期参数覆盖

### 3.1 语义(与 `envelope.md` §2 的契约同步)

| 概念 | 语义 |
|---|---|
| `params`(请求顶层) | **装载期覆盖**:套到属性值上 ⇒ 生成新的 Space;**同时**进出处 |
| `variants[i].params` | 该变体的覆盖;与顶层 `params` **合并**(同名以变体的为准) |
| `variants[i].id` | **必须显式给**(不许自动生成 —— 否则台账的行没有稳定的名字;铁律 7) |
| 覆盖的适用范围 | **只改属性值**;覆盖成员变量 ⇒ 装载期报错 |

### 3.2 落点

| 文件 | 改了什么 |
|---|---|
| `kernel/loader.py` · `kernel-rs/src/loader.rs` | `parse_override_key` · `apply_overrides`(改属性值 ⇒ 新的 Space) |
| `kernel/state.py` · `kernel-rs/src/state.rs` | 属性初始化用的是**覆盖后**的值(状态从新的 Space 铺开) |
| `kernel/records.py` · `kernel-rs/src/records.rs` | 出处的 `params` 字段 = 生效的覆盖 ⇒ **覆盖值进出处**(G-2) |
| `kernel/envelope.py` · `kernel-rs/src/envelope.rs` | 顶层 `params` 在装载期生效;批量入口;台账探针 |
| `kernel/runtime.py` · `kernel-rs/src/runtime.rs` | 每个变体一份 `Run`(变体之间**不共享空间内的量** ⇒ 天然无冲突) |

### 3.3 失败模式(全部是**装载期**的结构化错误,退出码 2)

| 码 | 什么时候 | 为什么 |
|---|---|---|
| `OVERRIDE_BAD_KEY` | 键不是 `<量名>@<归属模式>:<作用对象标识>` | 不自造语法 |
| `OVERRIDE_UNKNOWN_QUANTITY` | 没有这个量 | 不许静默忽略 |
| `OVERRIDE_NOT_ATTRIBUTE` | 这个量是**成员变量** | 覆盖只改属性值(参数是属性) |
| `OVERRIDE_UNKNOWN_TARGET` | 作用对象标识不存在 / 归属模式对不上 | 标识必须外部给定(A20) |
| `OVERRIDE_BAD_VALUE` | 覆盖值的类型与属性现在的类型不相容 | 语义错误不伪装成别的错误 |
| `MISSING_FIELD` | 变体没有 `id` | 铁律 7 |
| `DUPLICATE_NAME` | 两个变体用了同一个 `id` | 台账的行名必须唯一 |

> **不许静默失败、静默降级**(铁律 10):覆盖落不下去 ⇒ 整个请求报结构化错误,
> **不是**"忽略这一项继续跑"。

### 3.4 属性仍然只读(不变量 2)

* 运行期写属性 ⇒ 状态库照旧报 `ATTRIBUTE_WRITE`(Python `state.py` / Rust `state.rs`);
* 覆盖**不会**把属性变成可写的成员变量 —— 装载期的写集检查照旧挡住
  (`m2-override-does-not-open-attribute-writes`);
* 覆盖**只改值**,不改"这个量是不是属性" ⇒ 覆盖不是绕过只读的旁门。

---

## §4 T2:批量运行 + 批量台账

### 4.1 批量运行

* **入口**:请求里给 `variants`(每个变体 = `id` + `params`);
* 每个变体**一份 Space**(覆盖在装载期套上去)⇒ **各跑各的**;
* 变体之间**不共享空间内的量**(ADR-0036:运行间并行属于"环境")⇒ **天然无冲突**;
* **本轮串行**(决定三);
* 顶层的单次运行**照旧**(信封的 `records`/`summary`/`provenance` 说的是顶层那次运行)——
  批量结果在 `ledger` 探针里。⇒ **批量入口不改变单次运行的结果**(回归用例 `m2-single-variant-no-override`)。

### 4.2 批量台账

| 台账里装什么 | 从哪来 |
|---|---|
| 每行:变体 · 作用对象 · 判据 · **结论** · 记录引用 | 该变体那条判定记录 |
| **未判到项**:哪些没判到 | 预算耗尽(A-13)· 判据失败 · 作用对象没跑到 |
| **预算消耗**:每个变体用了多少 | `summary.budget_used` |
| 记录本身 | 每个变体的判定记录数组(`record_ref` 指回这里) |

### 4.3 三条不许(逐条有用例钉住)

1. **不许**把"未判到"算成"不成立" ⇒ `m2-budget-exhausted-items-are-unjudged`
   (未判到项**没有** `conclusion` 字段;`rows` 为空;台账的结论计数里没有"不成立");
2. **不许**在台账里给"存在/不存在/整体合格"这种总判断 ⇒ `m2-ledger-has-no-aggregate-verdict`
   (台账顶层键**恰好**是 `budget_used / records / rows / unjudged / variants`);
3. **不许**静默丢项 ⇒ 没判到的项**必须在 `unjudged` 里列出来**。

---

## §5 T3:用例(先写用例,再写实现)

**规矩**:`conformance/cases/*.json` **不许手改** —— 用 `conformance/tools/gen_cases.py`
**重新生成**(生成器是确定性的:重生成与现有文件逐字节相同,可以直接 diff 验证)。

### 5.1 M2 的 20 个新用例(其中 19 条是 M2 专属,1 条是顺手修掉的漂移)

| # | 用例 | 钉住什么 |
|---|---|---|
| 1 | `m2-single-variant-no-override` | 批量入口**不改变**单次运行的结果(回归) |
| 2 | `m2-override-changes-conclusion` | 覆盖**真的生效**了(结论不同,不是只进出处) |
| 3 | `m2-ten-variants-twenty-faces` | 台账行数 = 变体数 × 作用对象数;每行有结论 + 记录引用 |
| 4 | `m2-budget-exhausted-items-are-unjudged` | 预算耗尽 ⇒ 落进 `unjudged`,**不进 conclusion** |
| 5 | `m2-ledger-stable-across-runs` | 同一批变体跑两遍 ⇒ 台账**逐行相同**(`repeat: 2`) |
| 6 | `m2-override-changes-provenance` | 换覆盖 ⇒ 出处必不同(G-2) |
| 7 | `m2-override-does-not-open-attribute-writes` | 覆盖了属性**也不许**在运行期写它(属性只读) |
| 8 | `m2-ledger-has-no-aggregate-verdict` | 台账里**没有**总判断字段(键集合被钉死) |
| 9 | `m2-variant-id-required` | 变体的 `id` **必须显式给** |
| 10 | `m2-override-unknown-quantity` | 覆盖不存在的量 ⇒ 装载期报错 |
| 11 | `m2-override-not-attribute` | 覆盖成员变量 ⇒ 报错 |
| 12 | `m2-top-level-params-override` | 顶层 `params` 也是装载期覆盖 ⇒ 结论真的变 |
| 13 | `m2-override-bad-key` | 键写错 ⇒ 报错(不自造语法) |
| 14 | `m2-override-unknown-target` | 覆盖不存在的作用对象 ⇒ 报错 |
| 15 | `m2-override-bad-value` | 覆盖值类型不相容 ⇒ 报错 |
| 16 | `m2-duplicate-variant-id` | 变体 id 重复 ⇒ 报错 |
| 17 | `m2-batch-unknown-criterion` | 批量里的判据不存在 ⇒ 结构化错误(不许静默跳过这一批) |
| 18 | `performance-hot-loop-only` | **只量子步循环**的探针在位(口径分开报) |
| 19 | `runtime-bad-judge-targets` | 不认识的 `targets` 口径 ⇒ 结构化错误(**顺手查出来的漂移**:Rust 侧原本返回的是"光杆"错误信封) |

### 5.2 顺手补上的盲区:**错误明细逐字段钉住**

上一轮的盲区:跑测器只断言 `error.code` ⇒ 位置 / 原因 / 建议 / 细节改了也没人发现。

**处理**:

1. `conformance/run.py` 加一条**常设检查**:用例的信封里**有错误** ⇒
   期望里必须**整个 `error` 对象逐字段**都被钉住(七个字段缺一不可),而且**严格相等**;
2. `conformance/tools/gen_cases.py` 加一张 `ERROR_DETAILS` 表(23 + 4 条旧错误 + 4 条新错误),
   把每个错误用例的**完整**错误对象写死 ⇒ 改一个字都会红。

> 这条检查直接进跑测器 ⇒ 以后新增错误用例**必须**把明细钉住,这是**机制**不是纪律。

### 5.3 用例数:81 → **100**

| 组 | 用例数 |
|---|---|
| 装载期诊断 | 21 |
| 运行期语义 | 36 |
| 依赖图与承诺 | 4 |
| M-1 竖切 | 9 |
| 产物与摘要 | 6 |
| 应用场景 | 3 |
| 归属键对不上 | 1 |
| 性能 | **2**(新增"只量子步循环") |
| **M2:批量与参数覆盖** | **17** |
| **合计** | **100** |

---

## §6 性能实测(**差距照实说,目标不放水**)

### 6.1 本轮加的东西**对热路径意味着什么**

| 加的东西 | 对热路径的影响 |
|---|---|
| 装载期参数覆盖 | **零** —— 覆盖发生在**装载期**,不在步循环里;步循环一行代码没改 |
| 批量运行 | **零** —— 批量是**另一次运行**,每个变体各跑各的;步循环一行代码没改 |
| 台账 | **零** —— 台账是**判定期之后的**产物 |
| `hot_loop` 探针 | **零** —— 它把 `advance` 的子步循环**抽成一个共用方法**,两边调用同一段代码 |

> 机械证据:`advance` 的子步循环被抽成 `run_substeps`,`advance` 与 `hot_loop` **共用**;
> 差分对拍 **100/100 一致** ⇒ 抽出来的那段**没有改语义**。

### 6.2 规模扫描(Rust 内核;每成员每步的纳秒数)

| 面数 | 成员数 | **整步**(R1 的口径) | **只量子步**(新口径) | 固定开销 / 算法成本 |
|---|---|---|---|---|
| 50 | 100 | 9 437 ns | 2 200 ns | **4.29×** |
| 200 | 400 | 6 253 ns | 1 764 ns | 3.54× |
| 1 000 | 2 000 | 6 590 ns | 1 674 ns | 3.94× |
| 5 000 | 10 000 | 8 715 ns | 2 134 ns | 4.08× |

**与上一轮(R1 §6.3)的对比**:

| 面数 | 成员数 | R1 实测 | **M2 实测** | 结论 |
|---|---|---|---|---|
| 50 | 100 | 6 930 ns | 9 437 ns | 抖动区间内(R1 自己记的抖动是 6.8–12.9 k) |
| 200 | 400 | 6 199 ns | 6 253 ns | **持平** |
| 1 000 | 2 000 | 6 787 ns | 6 590 ns | **持平** |
| 5 000 | 10 000 | 9 337 ns | 8 715 ns | **持平(略好)** |

> **结论**:M2 的三层(覆盖 · 批量 · 台账)**没有拖慢热路径** —— 它们都不在步循环里。
>
> **新口径的意义**:R1 §6.1 指出"整步"的数字**主要是每步的固定开销**(快照 · 接触 · 事件 · 历史),
> 不是算法本身的开销。现在有第二个口径(`hot_loop`):剔掉那几样之后,
> **算法本身只占整步的 1/3.5 – 1/4.3** ⇒ 差距的根因确认是**固定开销**,不是算法。

### 6.3 批量台账的开销(anatomy §3.6 第 5 条:"10⁴ 变体会很贵 ⇒ 要实测")

M-1 场景(20 个面 = 40 个成员 · 20 个成员对),Rust 内核:

| 变体数 | 口径 | 总耗时 | 每变体 |
|---|---|---|---|
| 10 | 1 步 + 判定 | 32.0 ms | 3.20 ms |
| 100 | 1 步 + 判定 | 211.9 ms | 2.12 ms |
| 1 000 | 1 步 + 判定 | 2 242.9 ms | 2.24 ms |
| 10 000 | **只装载**(steps=0) | **2.74 s** | **274 µs** |

**每变体的成本随定义规模线性长**:

| 面数 | 每变体(只装载) |
|---|---|
| 20 | 335 µs |
| 100 | 830 µs |
| 500 | 3 377 µs |

⇒ **每变体的固定成本是 O(定义大小)**。两个来源:

1. **Space 克隆**(每变体一份新的 Space)—— 约占一半;
2. **状态铺开**(每变体一份自己的状态)—— **内在的**,躲不掉(变体之间不共享空间内的量)。

⇒ **可做的优化**:把 Space 的静态部分也 `Arc` 化 ⇒ 每变体成本大约**再降一半**
(复杂度不变 —— 状态布局仍然是 O(定义大小))。这是**下一步**,不是本轮。

> **Python 参考实现**的同一口径(20 个面 / 40 个成员):
> 整步 ≈ **575 000** ns/成员/步,只量子步 ≈ **529 000** ns/成员/步
> ⇒ Rust 比 Python 快 ≈ **61×**(整步)/ **73×**(只量子步)。
> Python 的固定开销占比**小得多**(1.09×)—— 因为它的**算法本身**就慢一个数量级。

---

## §7 差分对拍(本轮最值钱的产出)

```bash
python3 conformance/run.py --diff python_ref rust_kernel
# ⇒ 差分对拍 python_ref ↔ rust_kernel:100/100 一致
```

**它查什么**:同一个场景 ⇒ 两个实现的**整个信封**逐字段比对
(状态 / 判定记录 / 摘要 / 出处 / 事件流 / 执行顺序 / 探针 / **台账**)。

**易变量**(不算漂移):`summary.budget_used.wall_seconds` · `probes.performance` ·
`probes.hot_loop` · `probes.ledger.budget_used.*.wall_seconds`
—— 计时类,天然不可比;在跑测器里显式列成 `VOLATILE_PATHS`(支持 `*` 通配)。

> ⚠ 本轮发现并修掉的两处漂移:
>
> 1. **批量失败时,Rust 侧丢了已经产出的判定记录**(`error` 信封里 `records` 为空,
>    Python 侧有 3 条)⇒ Rust 侧补上(`run_error_envelope` 带 `run.records`);
> 2. **`judge.targets` 口径不认识时,两套实现的错误信封不一样**:Python 侧返回**带产物**
>    的错误信封(时间 · 事件流 · 摘要 · 出处),Rust 侧返回**光杆**错误信封
>    ⇒ Rust 侧改用 `run_error_envelope`;并补用例 `runtime-bad-judge-targets` 钉住。
>
> 这两条正是"差分对拍是唯一的尺子"的价值:**两套实现同时跑同一场景才查得出来**。
> (第 2 条是**顺手查出来的**:它本来连用例都没有 —— Python 侧原来抛的是 `ValueError`,
> 压根没进结构化错误。)

---

## §8 16 条不变量 → 用例(逐条)

| # | 不变量(spec §5) | 用例 | 状态 |
|---|---|---|---|
| I-1 | 成员变量**写者唯一** | `load-duplicate-writer` · `load-no-writer` | ✅ |
| I-2 | 属性**只读** | `load-attribute-write` · `state-attribute-write-rejected` · **`m2-override-does-not-open-attribute-writes`** · **`m2-override-not-attribute`** | ✅ |
| I-3 | 读写集**装载期**可判定 | `load-undeclared-read` · `load-undeclared-write` · `load-predicate-read-not-declared` · `load-predicate-mode-mismatch` | ✅ |
| I-4 | 能力式供给 | `runtime-capability-undeclared-read` · `runtime-capability-cross-target-read` · `contact-must-declare-reads` | ✅ |
| I-5 | 写侧对账 | `runtime-write-not-performed` · `runtime-undeclared-write` · `runtime-cross-target-write` | ✅ |
| I-6 | 判定记录**恰好四槽** | `m1-20-faces-20-records` | ✅ |
| I-7 | 一个作用对象一条记录、**不聚合** | `m1-20-faces-20-records` · `m1-two-criteria-record-count` · `m1-aggregating-criterion-rejected` | ✅ |
| I-8 | 判定记录**不抽样** | `m1-20-faces-20-records` · `m1-two-criteria-record-count` | ✅ |
| I-9 | 第四槽**只说"系统没做什么"** | `unevaluated-criteria-listed` · `m1-products-events-snapshot-provenance` | ✅ |
| I-10 | 作用域**步内冻结** | `runtime-scope-frozen-within-step` · `runtime-topology-change-next-step` · `runtime-substep-count-does-not-grow` | ✅ |
| **I-11** | 通信点**逐量记账** | —— | ⏸ **未覆盖**(见下) |
| **I-12** | 同标签行为**同单元** | —— | ⏸ **未覆盖**(见下) |
| **I-13** | 跨机:通信点之间**本地权威** | —— | ⏸ **未覆盖**(见下) |
| I-14 | 预算耗尽 ⇒ **判不了**,不得 PASS | `m1-budget-exhausted-unknown` · **`m2-budget-exhausted-items-are-unjudged`** | ✅ |
| I-15 | 错误**带证据 + 分类** | `load-unknown-top-level-section` · `runtime-missing-step-request` · `unknown-target-structured-error` · **`m2-override-*`(4 条)** · **`m2-variant-id-required`** · **`m2-duplicate-variant-id`** | ✅ |
| I-16 | 事件流**只追加**;快照按策略 | `state-events-append-only` · `state-snapshot-follows-policy` | ✅ |

> **本轮不新增不变量**(铁律 6)。
>
> **I-11 / I-12 / I-13 为什么仍未覆盖**:它们依赖**切分器**(M3)与**通信点**(M3/M5)——
> 没有切分器就没有"跨单元交换",没有跨机就没有"本地权威"。
> **本轮只把前提守住**:覆盖**不改变读写集** ⇒ 依赖图可复用(切分的前提没被破坏);
> 同层读写集不相交、冲突对算得出来(`graph-conflicting-pairs-reported`)——
> 这三条是 M3 切分器的**输入**,不是它的**结果**。
> 硬写一条"假装覆盖了"的用例,不如**写明没覆盖**。

---

## §9 与设计是否一致

| 设计的约束 | 本轮的实现 | 一致? |
|---|---|---|
| 覆盖**只在装载期**做 | `apply_overrides` 在 `load_space` 之后、`Run::new` 之前 ⇒ 生成新的 Space | ✅ |
| 覆盖**只改属性值** | 只写 `AttrDecl.instances` / `QuantityDecl.attribute_values` | ✅ |
| 覆盖**不改读写集** ⇒ 依赖图可复用 | 读写集没动;图**共享**(`Arc` / 同一个对象) | ✅ |
| 覆盖值**进出处** | 出处的 `params` = 生效的覆盖 ⇒ `params_hash` 变 | ✅ |
| 属性**只读** | 状态库的 `ATTRIBUTE_WRITE` 照旧;装载期的写集检查照旧 | ✅ |
| 台账**是索引,不是总判断** | 台账顶层只有 5 个键;没有"存在/不存在/整体合格" | ✅ |
| **未判到 ≠ 不成立** | 未判到项单列,**没有** `conclusion` 字段 | ✅ |
| 行按 **(变体, 作用对象)** 排 | 排序键 = (变体 id, 作用对象 id) | ✅ |
| 变体之间**不共享空间内的量** | 每个变体一份 Space + 一份 Run + 一份状态 | ✅ |
| **本轮不并行** | 串行 | ✅ |
| **不新增系统概念** | 只用了已有的六类 + 三动作 + 四槽;新增的只是**请求字段**(`variants`)与**探针**(`ledger`) | ✅ |

> **没有推翻任何既有 ADR**;没有新增 ADR(覆盖的写法沿用"量名 + 归属键",不造新语法)。

---

## §10 本轮**没做**的(明确留白)

| 事项 | 为什么 | 什么时候做 |
|---|---|---|
| **真并行执行**(线程/进程) | 会打乱事件流顺序 ⇒ 差分对拍会红 | M3(切分那一轮要先解决"顺序怎么定") |
| **切分器** / **续算复核** / **跨机** | M3 / M4 / M5 的活 | 下一轮起 |
| Space 静态部分 `Arc` 化 | 每变体固定成本还有 ≈ 2× 的余量(§6.3) | 下一轮(性能第三刀的前置) |
| 变体级的 `steps` / 预算 | 变体 = `id` + `params`(提示词 §2);多给一项就是**新概念** | 不做(除非写 ADR) |
| **容器重建 + 验证** | 本轮环境**没有容器运行时**(`docker`/`podman` 都不在)⇒ 没法实测 | 有 docker 的 session:`./manage.sh build && ./manage.sh up && ./manage.sh verify` |

---

## §10.5 完成判据逐条对照(12 条)

| # | 完成判据(提示词 §6) | 本轮 | 证据 |
|---|---|---|---|
| 1 | 套件:81 → **≥ 85**;对 Rust 内核与 Python 参考实现都全绿 | ✅ **100/100 × 2** | `python3 conformance/run.py --adapter …` |
| 2 | 差分对拍逐字段一致 | ✅ **100/100** | `python3 conformance/run.py --diff python_ref rust_kernel` |
| 3 | 参数覆盖在**装载期**生效;属性仍然只读;覆盖值进出处 | ✅ | `m2-override-changes-conclusion` · `m2-override-does-not-open-attribute-writes` · `m2-override-changes-provenance` |
| 4 | 台账行数 = 变体数 × 作用对象数;每行有结论 + 记录引用;未判到项单列;预算消耗按变体分列 | ✅ | `m2-ten-variants-twenty-faces` · `m2-budget-exhausted-items-are-unjudged` |
| 5 | 未判到 ≠ 不成立(有**专门**的用例) | ✅ | `m2-budget-exhausted-items-are-unjudged` |
| 6 | 同一批变体跑两遍 ⇒ 台账逐行相同 | ✅ | `m2-ledger-stable-across-runs`(`repeat: 2`) |
| 7 | 不给总判断(有用例或代码检查钉住) | ✅ | `m2-ledger-has-no-aggregate-verdict`(顶层键集合被钉死) |
| 8 | 16 条不变量逐条有对应用例;I-11/I-12/I-13 写明为什么未覆盖 | ✅ | §8 的表 + [`../../conformance/tools/traceability.md`](../../conformance/tools/traceability.md) §3 |
| 9 | 性能:实测 + 与上一轮对比;目标不放水 | ✅ | §6(整步 6.3–9.4 µs,与 R1 持平;离 200 ns 还差 ≈ 35–45×) |
| 10 | `selfcheck.py` 全绿;`tests/run_tests.py` 全绿 | ✅ | **205/205** · **135/135** |
| 11 | 文档回填完成;没有推翻任何既有 ADR | ✅ | 见 §2 决定二/§9;**没有新 ADR**(覆盖沿用"量名 + 归属键") |
| 12 | 容器:三者都在 | ⛔ **未验证** | 本轮环境**没有容器运行时**(`docker`/`podman` 都不在)⇒ **照实写明未验证**;补测命令:`./manage.sh build && ./manage.sh up && ./manage.sh verify` |

---

## §11 怎么跑

```bash
cd simspace

# 1) 造 Rust 内核
cargo build --release --manifest-path kernel-rs/Cargo.toml

# 2) 验收套件:对 Python 参考实现(尺子自证)
python3 conformance/run.py --adapter python_ref

# 3) 验收套件:对 Rust 内核
python3 conformance/run.py --adapter rust_kernel

# 4) 差分对拍(最有价值的一条)
python3 conformance/run.py --diff python_ref rust_kernel

# 5) 单元测试(仍然全绿)
python3 tests/run_tests.py

# 6) 一键自检(以上全做 + 文档一致性)
python3 docs/design/selfcheck.py
```

---

## §12 M2-C 之后(2026-10-23)

- **差分对拍已退役**:Python 语义参考实现(`kernel/`)随 M2-C **删掉了** ⇒ **没有第二套实现**了 —— 少了一个能发现"你也这样算错了"的第二意见,**这是真的损失**。
- **它的位置由快照层接管**:`conformance/snapshots/` **100 个快照** = 每个用例的**完整信封**(逐字段的金标 + **人工评审**;易变量豁免)。
- ⚠ **本文件里的 100/100 差分数字是当时的实测**:那一轮两套实现还在;**现在没有差分了** —— 这里的数字只作**当时**的记录。
- **产品语义没变**:内核产出的信封与清理前逐字段相同(跳过易变量后 0 差异)。
- **现在怎么跑**:`cargo build --release --manifest-path kernel-rs/Cargo.toml` ⇒ `./kernel-rs/target/release/conformance`(套件 + 快照比对)· `cargo test`(Rust 单元测试 35 条)。
  ⚠ §11 的命令是**当时**的(`python3 conformance/run.py …` 已被 Rust 跑测器取代;旧参数 `--adapter` / `--diff` 现在**明确报错"已移除"**)。
- 本轮的设计说明与取舍见 [`./cleanup-rust-only.md`](./cleanup-rust-only.md)。
- ⚠ **正文一个字未改**:文中仍按**当时**的样子写着 `kernel/` · `tests/` · `conformance/run.py` · `conformance/adapters/` · `conformance/tools/gen_cases.py` ⇒ 那些文件**已随 M2-C 删除**(历史在 git 里)。
