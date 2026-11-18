# 信封契约(envelope)—— 内核对外的 JSON 契约

> **一句话**:内核对外**只有这一个 JSON 契约**。**任何实现都必须产出同一个信封**;
> 套件逐字段比它,**快照层**把整个信封钉成金标。
> 依据:[ADR-0040](../docs/adr/0040-rust-core-and-extension-boundary.md) §4 ·
> [`implementation-spec.md`](../docs/design/implementation-spec.md) §3.8(产物格式固定)· §4 A-16 ·
> [`cleanup-rust-only.md`](../docs/design/cleanup-rust-only.md)(M2-C 纯 Rust 化)。

> ⚠ **2026-10-23(M2-C)**:Python 参考实现与**差分对拍**一起退役 ⇒
> "两套实现必须产出同一个信封"这条现在由**快照层**接管(§6):信封的**完整内容**被逐字段钉住。

---

## §1 CLI

```bash
# Rust 内核(唯一的实现)
simspace-kernel --request <file.json> --envelope
```

| 参数 | 语义 |
|---|---|
| `--request <file.json>` | 请求文件(§2) |
| `--envelope` | 把信封打到 stdout(**机读**);缺省时只打退出码 |

**进程的退出码 = 信封里的 `exit_code`**(四态可区分,C2-B8):`0` 成立 · `1` 不成立 · `2` 非法定义 · `3` 预算耗尽(判不了)· `4` 崩溃。

---

## §2 请求(request)

```json
{
  "space_id": "m1-assembly",
  "fixtures": "conf-v1",
  "definition": { "...": "五段定义(见 system-anatomy §3)" },
  "steps": 1,
  "dt": null,
  "params": {},
  "external_slots": {},
  "judge": {"criterion": "gap_within_tolerance", "targets": "all_pairs"},
  "contacts": false,
  "variants": [{"id": "v_base", "params": {}}],
  "probes": []
}
```

| 字段 | 必填 | 语义 |
|---|---|---|
| `space_id` | ⬜ | 空间身份(缺省 `"space"`);进出处 |
| `fixtures` | ⬜ | 夹具扩展库名;本轮只有 `"conf-v1"`(见 [`fixtures.md`](./fixtures.md))。缺省 = `conf-v1` |
| `definition` | ✅ | 五段定义 |
| `steps` | ⬜ | 推进一步的次数(缺省 0) |
| `dt` | ⬜ | 调用方的步长请求上限(缺省 = 用设置段里的) |
| `params` | ⬜ | **装载期参数覆盖**:`{"<量名>@<归属模式>:<作用对象标识>": 值}` ⇒ 套到**属性值**上 ⇒ 生成一份新的定义(新的 Space);**同时**进出处。缺省 `{}` |
| `external_slots` | ⬜ | 外部状态槽(A9:不属于空间的量) |
| `judge` | ⬜ | `{"criterion": id, "targets": …}`;`targets` 可以是 `"all_pairs"` / `"all_members"` / 显式数组 |
| `contacts` | ⬜ | `true` ⇒ 额外执行一次**求接触**(只读) |
| `variants` | ⬜ | **批量运行入口**(SP-23):每个变体 = `{"id": …, "params": {…}}`。`id` **必须显式给**(不许自动生成 —— 台账的行要有稳定的名字);`params` 是该变体的**装载期覆盖**(与顶层的 `params` 合并,同名以变体的为准)。给了 `variants` ⇒ 内核**批量运行**(每个变体一份 Space ⇒ 各跑各的)⇒ 结果在 `ledger` 探针里 |
| `probes` | ⬜ | 要额外取出的探针(§4) |

**执行顺序**:`装载 → 推进一步 ×steps → 求接触(若请求)→ 出判定(若请求)→ 出信封`。
⇒ **判定在推进一步之后**;`steps: 0` 时判定读到的是初始状态。

---

## §3 信封(envelope)

**顶层键恒定**(成功、装载期失败、运行期失败都一样)⇒ 跑测器可以无差别处理。

```json
{
  "envelope_version": "1.0",
  "status": "normal",
  "exit_code": 0,
  "space_id": "m1-assembly",
  "time": 0.1,
  "step": 1,
  "error": null,
  "records": [],
  "summary": {},
  "provenance": {},
  "events": [],
  "execution_order": [],
  "probes": {}
}
```

| 键 | 类型 | 语义 |
|---|---|---|
| `envelope_version` | string | 信封契约版本(固定 `"1.0"`) |
| `status` | string | 运行状态四选一:`normal` / `budget` / `invalid` / `crash` |
| `exit_code` | int | 0 成立 · 1 不成立 · 2 非法定义 · 3 预算耗尽 · 4 崩溃 |
| `space_id` | string | 空间身份 |
| `time` | number | 当前时刻(秒) |
| `step` | int | 已推进的宏步数 |
| `error` | object \| null | **装载期**的结构化错误(§3.2);运行期错误在 `summary.failures` 里 |
| `records` | array | **判定记录**(四槽,§3.1) |
| `summary` | object | 运行级摘要(三态计数 · 失败分类 · 预算 · 未覆盖条数 · 下一步提示) |
| `provenance` | object | 出处(§3.3) |
| `events` | array | 事件流(只追加) |
| `execution_order` | array | `[{"function": id, "target": 作用对象标识}, …]` |
| `probes` | object | 探针(§4) |

### 3.1 判定记录(恰好四槽)

```json
{
  "conclusion": "成立",
  "witness": {
    "time": 0.1, "target": "face_01", "quantity": "gap", "mode": "pair",
    "value": 1e-07, "threshold": 0.0005, "margin": 0.0004999,
    "margin_saturated": false, "dimension": "m"
  },
  "dependency": {
    "definition": "gap_within_tolerance",
    "parameters": {"threshold": {"value": 0.0005, "dim": "m"}},
    "extension": {"id": "asm.gap_criterion", "version": "1.0"},
    "window": {"gap@pair": {"mode": "pair", "entries": [{"time": 0.1, "value": 1e-07}], "count": 1}}
  },
  "uncovered": {
    "boundary": ["系统不核验物理正确性:物理模型的正确性由外部承担", "…"],
    "unevaluated_criteria": [],
    "unsatisfied_step_requests": [],
    "unresolved_contact_events": []
  }
}
```

**恰好四槽**(`conclusion` / `witness` / `dependency` / `uncovered`)—— 不许第五槽(ADR-0035 / 不变量 6)。
第四槽**只说"系统没做什么"**(不变量 9):四个列表的内容全部是"未做/不核验/未解析"这一类陈述。

**结论三态**:`"成立"` / `"不成立"` / `"判不了"`。

### 3.2 结构化错误

```json
{
  "category": "definition",
  "code": "UNKNOWN_TOP_LEVEL_SECTION",
  "location": "<root>",
  "reason": "未知的顶层段:unknown_section",
  "witness": null,
  "suggestion": "顶层只有五段:…;段内字段开放",
  "detail": {"unknown": ["unknown_section"], "allowed": ["members", "functions", "attributes", "criteria", "settings"]}
}
```

| `category` | 退出码 | 含义 |
|---|---|---|
| `definition` | 2 | **语义错误**(非法定义)—— 不得伪装成资源失败 |
| `resource` | 3 | 资源失败(预算耗尽) |
| `crash` | 4 | 崩溃(扩展/内部错误) |

### 3.3 出处(provenance)

```json
{
  "space_id": "m1-assembly",
  "definition_id": "m1-assembly",
  "extensions": [{"id": "asm.preload", "version": "1.0"}, "…"],
  "params": {},
  "seed": 20261022,
  "step_sequence": [0.1],
  "record_policy": {"mode": "full", "block_size": 16},
  "parallel": {"units": 1},
  "read_ledger": {"max_entries": 32},
  "hash": "…",
  "params_hash": "…"
}
```

* **换参数 ⇒ `params_hash` 必不同**(G-2);同参数 ⇒ 必相同。
* `hash` / `params_hash` 的**计算口径**见 §5(**两边必须逐位相同**)。

---

## §4 探针(probes)

请求里 `"probes": [...]` 列出要取的探针;结果放在信封的 `probes` 里。
探针**只读**,不改语义;每个探针对应一个**已经存在的**结构(不是新概念)。

| 探针名 | 内容 | 用来验 |
|---|---|---|
| `state_records` | 分片记录数组(按量可寻址):`{owner, owner_kind, target_id, name, mode, value, dim, writer, keep}` | 逐量交换的前提(A21)· 按归属键分片 |
| `state_shards` | `{"member_shards": n, "pair_shards": n}` | 成员级 / 成员对级**分开**分片(A1) |
| `external_slots` | 外部状态槽字典 | A9(不属于空间的量单独放) |
| `continuation` | 续算上下文:`{time, step, state: […], external_slots: {…}}` | A15(数据就位) |
| `graph` | 依赖图:`{writers, edges, layers, order}` | A-2(模式级 DAG · 稳定序) |
| `graph_conflicts` | 冲突对:`[[f1, f2, ["量@模式", …]], …]` | M3 切分的依据(前提) |
| `contacts` | 求接触结果:`{pairs, witnesses, unresolved, candidates, candidates_skipped}` | A-6(集合 · 候选数 · 未解析)· `candidates_skipped` = **几何上像候选、但定义里没声明**的对数(被明着跳过 ⇒ 不静默别名) |
| `step_plan` | 最后一步的步长方案:`{macro_step, substep_size, substeps, refusals, order}` | A-3(合并 · 拒绝) |
| `res_labels` | 函数声明的排他资源标签:`{function_id: label \| null}` | A22(标签可装载 · **不带锁语义**) |
| `load_time` | 装载期扩展产出的成员/属性 | ADR-0037(两个调用时机) |
| `performance` | 性能实测(见下) | ADR-0040(每成员每步的纳秒预算) |
| `hot_loop` | **只量子步循环**的实测(见下) | 把"每步的固定开销"与"算法本身"**分开报** |
| `ledger` | **批量台账**(见下) | A-10 · SP-23:批量与台账 |
| `variant_hashes` | 每个变体的出处哈希 | G-2(换参数 ⇒ 出处必不同) |

### `performance` 探针

请求里额外给 `"performance": {"members": N, "steps": S, "repeats": R}`:

```json
{"members": 10000, "steps": 1, "repeats": 3,
 "total_ns": 12345678, "ns_per_member_step": 123.45,
 "extension_calls": 4, "substeps": 10}
```

* **测的是热路径**:只测 `advance()`(推进一步),**不含**判定记录与信封序列化;
* `ns_per_member_step = total_ns / (members × steps × repeats)`;
* 目标(写死在 ADR-0040,不放水):**≤ 200 ns/成员/步**(对应 10⁶ 成员 × 4 函数 ≈ 0.05–0.2 s/步)。

### `hot_loop` 探针

请求里额外给 `"hot_loop": {"repeats": R}`;**测的只是子步 × 行为的调用循环**:

```json
{"members": 100, "steps": 1, "repeats": 5,
 "total_ns": 12345678, "ns_per_member_step": 123.45,
 "extension_calls": 800, "substeps": 10}
```

* **不含**:步事件 · 接触求值 · 历史记录 · 快照 —— 那几样是"**每步的固定开销**";
* 与 `performance` **共用同一段代码**(`advance` 与 `hot_loop` 调用同一个 `run_substeps`);
* 目标(写死在 ADR-0040)**不放水**:同样报 ns/成员/步,差距照样列出来。

### `ledger` 探针(批量台账)

请求里给了 `variants` ⇒ 内核**批量运行**;`ledger` 探针给出台账:

```json
{
  "variants": [{"id": "v_base", "params": {}, "params_hash": "…", "hash": "…",
                "status": "normal", "exit_code": 0,
                "target_count": 20, "judged_count": 20, "unjudged_count": 0}],
  "rows": [{"variant": "v_base", "target": "face_01",
            "criterion": "gap_within_tolerance", "conclusion": "成立",
            "record_ref": {"variant": "v_base", "index": 0}}],
  "unjudged": [{"variant": "v_base", "target": "face_07",
                "criterion": "gap_within_tolerance",
                "reason": "运行被截断(预算耗尽):系统没能把这次判定跑完",
                "record_ref": null}],
  "budget_used": {"v_base": {"steps": 1, "extension_calls": 800,
                             "wall_seconds": 0.01, "time": 0.1}},
  "records": {"v_base": [{"conclusion": "…", "witness": {}, "dependency": {}, "uncovered": {}}]}
}
```

| 键 | 语义 |
|---|---|
| `rows` | **判到了的**(变体, 作用对象):结论 + 记录引用;**按 (变体 id, 作用对象 id) 排** |
| `unjudged` | **没判到的**:单独列,**没有** `conclusion` 字段(E-1:"未找到"≠"不存在") |
| `budget_used` | 每个变体的预算消耗(**按变体 id 分列**) |
| `records` | 每个变体的判定记录(`record_ref` 指回这里) |

> ⚠ **台账是索引,不是总判断**:里面**没有**"存在/不存在/整体合格"这种字段 ——
> 跨运行的聚合**归调用方**(ADR-0037)。
> ⚠ `wall_seconds` 是计时类 ⇒ 差分对拍时属**易变量**。

---

## §5 数值与哈希口径(必须逐位相同)

### 5.1 数值

| 项 | 口径 |
|---|---|
| 标量 | IEEE-754 **双精度**(`f64`) |
| 向量 / 数组 | 连续的 `f64` 序列(长度固定) |
| 文本 | UTF-8 字符串 |
| 位姿 | 3 分量位置 + 4 分量四元数 |
| JSON 里的整数 | JSON 整数(无小数点);Python 侧 `int` / Rust 侧 `i64` |

**做同样的 IEEE-754 运算 ⇒ 结果逐位相同**。差一个 ulp = 语义漂移。

⚠ **数值域**(M2-E · [ADR-0041](../docs/adr/0041-numeric-domain-contract.md)):

| 项 | 口径 |
|---|---|
| 信封里的数 | **必须都是有限数** —— 裸的 `NaN` / `Infinity` **不是合法 JSON** ⇒ 读不回来 ⇒ 信封没有价值 |
| 扩展写出的数 | 写 NaN / ±Inf = **违约** ⇒ 内核拒收(那次写不生效)+ 结构化错误 `NON_FINITE_VALUE`(退出码 **2**) |
| 判据读到坏值 | 结论落 **判不了**(**不是"不成立"**)⇒ `NON_FINITE_HISTORY`;证据里看得出坏的是哪个量、哪个归属键 |
| 判据返回坏值 | 内核**拒收**那个返回值 ⇒ `NON_FINITE_RESULT` |

⇒ **常设机制检查**(不是一条用例):跑测器在比对之前**先扫一遍**信封文本 ——
见到裸的 `NaN` / `Infinity` **直接报错**。

### 5.2 哈希口径(出处)

`hash` 与 `params_hash` = **SHA-256**(十六进制小写)of **规范化 JSON**(canonical JSON):

规范化规则(**逐字实现**):

1. 对象键**按码点升序**排序(UTF-8 字节序 == 码点序);
2. 分隔符**不带空格**:`{"a":1,"b":[1,2]}`;
3. 字符串转义规则与 Python `json.dumps(ensure_ascii=False)` 一致:
   只转义 `"` `\` 与 `< 0x20` 的控制字符;控制字符用短写 `\b \f \n \r \t`,其余用 `\u00xx`;
   **不转义 `/`**;**非 ASCII 原样输出**(UTF-8);
4. 整数 → 十进制整数文本;
5. **浮点数 → 字符串**,内容是 `f"{x:.17f}"`(定点 17 位小数,四舍六入五成双):
   于是 `0.1` → `"0.10000000000000001"`、`1e-7` → `"0.00000010000000000"`;
   目的是**绕开两门语言各自的浮点文本格式差异**(Python `repr(1e-7)="1e-07"` vs Rust `0.0000001`);
6. `null` → `null`;`true`/`false` → `true`/`false`;
7. 数组 → `[a,b,c]`。

> `hash` 的输入 = §3.3 出处的**全部字段**(除 `hash` 与 `params_hash` 自身);
> `params_hash` 的输入 = `params` 字段。

> ⚠ **这条口径是 M1-R 期间对齐的**:Python 参考实现原来的哈希用的是 `json.dumps(sort_keys=True)` 的默认分隔符
> (带空格),跨语言不可比 ⇒ 两边**同时**改成上面的规范化口径。
> 语义没变(G-2"换参数 ⇒ 出处必不同"照样成立),只是把"怎么算"钉成了跨语言可比的规格。
> 记在 [`../../docs/design/implementation-r1.md`](../docs/design/implementation-r1.md) §4。


---

## §6 快照层(M2-C 新增 —— 逐字段的金标)

| 项 | 是什么 |
|---|---|
| 文件 | `conformance/snapshots/<用例 id>.json` = 该用例的**完整信封** |
| 形态 | **规范化**(`Raw` 片段展开)· **键按码点升序** · 漂亮打印(2 空格)⇒ 同一份内容永远写出同一个文件 |
| 比什么 | **整个信封**逐字段比(不是只比期望写到的那些键)⇒ **补上子集匹配留下的洞** |
| 豁免 | **易变量**:`VOLATILE_PATHS` = `$.summary.budget_used.wall_seconds` · `$.probes.performance` · `$.probes.hot_loop` · `$.probes.ledger.budget_used.*.wall_seconds` —— 语义无关(墙钟耗时) |
| 缺快照 | 用例**判失败**(不许静默放过) |
| 重写 | `conformance --update-snapshots`(**显式**)⇒ **必须人工评审**(快照会把 bug 一起冻进去) |

> **为什么需要它**:验收套件的期望语言是**子集匹配** ⇒ 信封里**没被期望覆盖**的字段
> 悄悄变了**不会红**。差分对拍退役(M2-C)之后没有第二套实现可比 ⇒ 快照层就是那道网。
>
> ⚠ 快照**不是"正确答案"** —— 它是"**当前行为的记录**" ⇒ 评审时要看:
> 错误信封的七个字段 · 台账的结构(没有总判断字段)· 性能探针的数值合理 · 没有 `NaN`/`Infinity` 文本。
