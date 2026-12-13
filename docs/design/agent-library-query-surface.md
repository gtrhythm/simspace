# 库查询面 + 按条目实际调用台账 —— **落地方案**

> **状态**：**2026-11-24 · 框架线（framework-lib）落地** · 机检全绿(见 §7)
> **一句话**：把"库"从**代码里的注册表**变成**可查询、可声明、可对账**的一层 ——
> **描述面**(每条能干什么)· **查询面**(一个命令列全库)· **调用台账**(声明了却没用,可判定)。
>
> **上游**：[`agent-library-entry-and-declaration.md`](./agent-library-entry-and-declaration.md)(**讨论稿** · §6 的 P0/P1/P2a 施工单)
> **配套**：[`library-gap-ledger.md`](./library-gap-ledger.md)(★ 本轮用出来的缺口台账)
>
> ★ **纪律**:内核语义**零改动**;既有命令与**既有 131 条快照逐字节不变**;
> **零第三方依赖**(ADR-0040);**不新增系统概念**(六类/三动作/四槽/归属键两条不动)。

---

## §0 本轮做了哪几刀(以及没做哪几刀)

| 讨论稿的施工单 | 本轮 | 落点 |
|---|---|---|
| **P0** 能力清单(数据文件 `library/manifest.json`) | 🟡 **改成"代码里的数据表"** | `kernel-rs/src/fixtures.rs` 的 `library_manifest()` —— ★ **理由见 §2.4** |
| **P1** 查询面(`--library list\|describe\|search\|manifest`) | ✅ **全做** | `kernel-rs/src/main.rs` |
| **P2a** 调用台账(按条目分账) | ✅ **做**(落点比讨论稿更省) | `kernel-rs/src/ext.rs` 的 `ledger` + `main.rs` 的 `--library usage` |
| **P2b** 声明段(空间定义新增 `library_use`) | ❌ **没做** | 见 §6(理由:需要改 `loader.rs` 的顶层段白名单 ⇒ 超出本轮写入面) |
| **P2c** 对账器(新二进制 `library_declaration_check`) | 🟡 **改成 CLI 子命令** | `--library usage` / `--library check`(不新增二进制 ⇒ 不新增 `[[bin]]`) |
| **P3** 缺口队列(`library/gaps.jsonl`) | ❌ **没做** | 见 §6(数据源还没形成:要等 P2b 的声明段) |
| —— | ➕ **多做了一件**:`--library check`(注册表 ⇄ 清单对账) | 把"漂移"从**人肉记忆**变成**机检** |

★ **本轮的取舍原则**:**先让"看得见"落地**(描述面 + 查询面 + 调用台账),
再考虑"说得清"(声明段)—— 讨论稿 §6 自己也说"P0 → P1 是'看得见',P2 是'说得清',P3 是'补得动'"。

---

## §1 三个东西的关系(一张图)

```
        ┌─────────────────────────────────────────────┐
        │  library_manifest()  ← **描述面的唯一真源**    │
        │  (id · version · kind · summary · scope ·     │
        │   reads · writes · spec)                       │
        └───────────┬──────────────────────┬────────────┘
                    │ make_registry() 填    │ --library list/describe/search/manifest
                    ▼                      ▼
        ┌────────────────────┐   ┌──────────────────────────┐
        │  Registry           │   │  `--library check`      │
        │  Registration{      │   │  注册表 ⇄ 清单 逐条对账  │
        │    id,version,kind, │   │  (退出码 0/1)            │
        │    func, summary }  │   └──────────────────────────┘
        └───────────┬────────┘
                    │ 每次扩展调用
                    ▼
        ┌─────────────────────────────────────────────┐
        │  ext::ledger  —— **按条目分账的调用台账**      │
        │  (id, version, kind, calls, failures)        │
        └───────────┬─────────────────────────────────┘
                    │ --library usage --request <f>
                    ▼
        ┌─────────────────────────────────────────────┐
        │  声明台账(provenance.extensions)              │
        │      ×  实际调用台账(ledger)                  │
        │  ⇒ **declared_but_unused** / **called_but_undeclared** │
        └─────────────────────────────────────────────┘
```

★ **一句话**:描述面让"这条**能干什么**"**说得出来**;查询面让"库里**有什么**"**查得到**;
调用台账让"我**到底用没用**"**判得出来** —— 三件事互相独立,分别可拍板。

---

## §2 描述面:给 `Registration` 加一个字段

### 2.1 改动

```rust
#[derive(Clone)]
pub struct Registration {
    pub id: String,
    pub version: String,
    pub kind: i32,
    pub func: SimspaceExtFn,
    /// ★ **描述面**(2026-11-24 新增):一句话说明这条条目"**能干什么**"。
    pub summary: String,      // ← **追加在末尾**
}
```

### 2.2 ★ ABI 兼容性评估(讨论稿 §8"不做"清单里的"改 `Registry` 与 C ABI 的注册面")

| 面 | 变了吗 | 说明 |
|---|---|---|
| **C ABI**(`include/simspace_ext.h` 的 `SimspaceExtRegistration`) | ❌ **一字未动** | 外部 `.so` 扩展**完全不受影响** —— 描述面**不是** C ABI 的一部分 |
| **Rust 侧 `Registration` 结构** | ✅ 加了一个字段 | ★ **Rust 源码级**的破坏性变更:结构体字面量构造点必须补这个字段 ⇒ 本仓库内**两个**构造点已补齐(`fixtures.rs` 的 `make_registry()`、`registry.rs` 的外部扩展装载) |
| **既有字段的顺序与含义** | ❌ **一字未改** | `id`/`version`/`kind`/`func` 的顺序、类型、含义**全部不变**;新字段**追加在末尾** |
| **既有行为/快照** | ❌ **逐字节不变** | 既有 131 条 conformance 快照**逐字节未变**(实测) |
| **外部 `.so` 扩展的描述面** | ❌ 空串 | C ABI 里没有这一项 ⇒ 加它就是**改 C ABI** ⇒ **不做** ⇒ `--library list` 里外部扩展的描述是空的(这是**已知边界**,§6) |

⇒ **结论**:**C ABI 兼容**(外部扩展零影响);**Rust 源码级破坏**(两个构造点已补);
**运行期行为零变化**(既有信封逐字节相同)。

### 2.3 描述面写在哪(单一真源)

★ **不在 `library/manifest.json`(独立数据文件)**,而在 **`kernel-rs/src/fixtures.rs` 的 `library_manifest()`**:

```rust
pub struct LibraryEntry {
    pub id: &'static str,
    pub version: &'static str,
    pub kind: i32,
    pub summary: &'static str,       // ★ 一句话描述
    pub scope: &'static str,         // member / pair / mixed / declaration
    pub reads: Option<&'static [&'static str]>,   // None ⇒ 由空间定义声明
    pub writes: Option<&'static [&'static str]>,
    pub spec: &'static str,          // 规格出处(锚点);空串 ⇒ **无规格**(漂移)
}
```

★ **`make_registry()` 从这张表取 `summary`** ⇒ **注册表与清单不可能漂**(同一个源)。

### 2.4 ★ 为什么不做成 `library/manifest.json`(讨论稿 P0 的原方案)

| 理由 | 说明 |
|---|---|
| **① 描述面必须与注册表同生共死** | 注册表在 Rust 里(编译期固定)⇒ 清单若在数据文件里,就有**两份**要同步 ⇒ **漂移的历史就是这么来的**(讨论稿 §1.3 ⑥:注册表与规格漂了 6 条) |
| **② `--registry` 装载外部扩展时,清单也得跟着变** | 数据文件是"仓库级"的 ⇒ 外部 `.so` 的条目进不了它 ⇒ 查询面会**漏报**外部扩展 |
| **③ 内核零第三方依赖 & 零外部文件依赖** | 内核跑起来不该依赖"当前目录里有没有那个 json" |
| **④ 清单要能算指纹** | 指纹口径 = **规范化 JSON 的 SHA-256**(复用 `canonical.rs` + 自写 `sha256.rs`)⇒ 清单得**在进程内**才能稳定地算 |

⇒ **取舍**:清单**在代码里**(Rust 数据表)⇒ 代价是"扩库要改代码 + 重新编译";
**换来**"注册表 ⇄ 清单永不相漂"与"指纹可复现"。
⇒ **将来的折中**:若 Agent 侧要扩库,可再落一个 `library/manifest.json` 作为**导出格式**
(`--library manifest --json` 就是它)⇒ **数据格式不变**,只是多一个导出口子。

### 2.5 描述面覆盖了哪些条目(2026-11-24 实测)

| 项 | 值 |
|---|---|
| 注册条目总数 | **60**(`asm.`7 · `conf.`30 · `le.`8 · `sub.`3 · **`mech.`12**) |
| **有描述面** | **60 / 60** |
| 描述面**之前** | **0 / 48** ⇒ ★ **2026-11-24 之前,一个条目都说不出"能干什么"** |

---

## §3 查询面:`simspace-kernel --library …`

### 3.1 子命令

| 子命令 | 干什么 | 机读形态 |
|---|---|---|
| `--library list` | 列出库里有什么(每条一句话描述) | `--json` ⇒ 机读 |
| `--library describe <id[@版本]>` | 一条的详情(描述/适用范围/读集/写集/规格出处) | `--json` |
| `--library search <串>` | 检索(id / 描述 / 读集 / 写集 都算命中面) | `--json` |
| `--library manifest` | **机读清单**(含 `manifest_hash`) | 永远是 JSON |
| `--library check` | **注册表 ⇄ 清单 逐条对账**(退出码 0/1) | 永远是 JSON |
| `--library usage --request <文件>` | **按条目的实际调用台账** + 声明对账 | 永远是 JSON |

★ **纯增**:不带 `--request` 也能用;既有命令与既有信封**逐字节不变**。

### 3.2 用法示例(可直接复制)

```bash
# ① 库里有什么(人类可读)
$ simspace-kernel --library list | head -3
asm.seat_shift@1.0           function  成员级:就位微移(按刚度算一个纳米级偏移,让接触面先贴上)
asm.preload@1.0              function  成员对级:预紧(名义间隙 + 就位微移 ⇒ 初始接触力)
asm.contact_eval@1.0         function  成员对级:接触判定(间隙 ≤ 接触容差 ⇒ 接触/接触面积/法向力)

# ② 某一条到底能干什么
$ simspace-kernel --library describe mech.gear_ratio
mech.gear_ratio@1.0
  类型     : function
  描述     : 传动:比 + 效率 + 换向回差(状态量 last_dir 自读自写)
  适用范围 : pair
  读集     : shaft_angle_in shaft_rate_in shaft_torque_in ratio efficiency backlash last_dir
  写集     : shaft_angle_out shaft_rate_out shaft_torque_out trans_loss last_dir
  规格出处 : §11.2

# ③ 检索("空气动力学"今天**没有** ⇒ 但**不报错**)
$ simspace-kernel --library search 空气动力学 ; echo "退出码:$?"
没有命中:空气动力学
退出码:0

# ④ 机读清单 + 指纹(两次跑相同 ⇒ 可复核)
$ simspace-kernel --library manifest --json | python3 -c "import json,sys; print(json.load(sys.stdin)['manifest_hash'])"
<以 `--library manifest --json` 的 `manifest_hash` 实测为准(库在长,指纹会变)>

# ⑤ 注册表 ⇄ 清单 对账(漂移**如实列出**,退出码 0)
$ simspace-kernel --library check
{
  "registry_entries": 60,
  "manifest_entries": 60,
  "problems": [],
  "spec_drift": [
    "conf.setter_zero@1.0 —— 注册表里有,conformance/fixtures.md 里**没有条目**",
    …
  ],
  "ok": true
}
```

### 3.3 ★ 清单的格式(`simspace-library/1.0`)

```jsonc
{
  "format": "simspace-library/1.0",
  "count": 60,
  "manifest_hash": "<以 `--library manifest --json` 的 `manifest_hash` 实测为准(库在长,指纹会变)>…",     // 规范化 JSON 的 SHA-256
  "entries": [
    {
      "id": "mech.gear_ratio",
      "version": "1.0",
      "kind": 1,                      // 1=function 2=criterion 3=contact 4=load
      "kind_name": "function",
      "summary": "传动:比 + 效率 + 换向回差(状态量 last_dir 自读自写)",
      "scope": "pair",
      "reads":  ["shaft_angle_in", "…", "last_dir"],
      "writes": ["shaft_angle_out", "…", "last_dir"],
      "spec": "§11.2"                // 空串 ⇒ **无规格**(注册表与规格漂移)
    }
  ]
}
```

### 3.4 `--library check` 查什么(**机检**)

| # | 查什么 | 不满足时 |
|---|---|---|
| 1 | 注册表里每条**都在**清单里 | **FAIL**(退出码 1) |
| 2 | 清单里每条**都在**注册表里 | **FAIL** |
| 3 | `kind` 两边一致 | **FAIL** |
| 4 | 描述两边一致 | **FAIL** |
| 5 | 描述**不为空** | **FAIL** |
| 6 | 规格出处为空 ⇒ 归入 `spec_drift` | **不算 FAIL**(如实列出)⇒ 这 6 条是**已知的漂移**,见台账 §5 |

★ **第 6 条的口径**:漂移**不是错**(内核跑得起来),但**必须可见** ⇒ 单独一段列出,不混进 `problems`。

---

## §4 调用台账:按条目分账

### 4.1 落点(比讨论稿 §6 P2a 更省)

讨论稿建议"在三处调用点各记一笔"(函数 `invoke()` · 判据 `criteria.rs` · 接触 `contact.rs`")。

★ **本轮落在 `ext::invoke()` 一处** —— 因为它是**全部**扩展调用的**唯一咽喉**:
`runtime.rs:631`(函数)· `runtime.rs:762`(逐目标回退)· `criteria.rs:408`(判据)·
`contact.rs:492`(接触)· `loader.rs:493`(装载期扩展)**全都走它** ⇒ **一条调用点都不漏**。

```rust
// kernel-rs/src/ext.rs
pub mod ledger {
    static LEDGER: Mutex<Option<BTreeMap<(String, String), LedgerEntry>>> = Mutex::new(None);
    pub fn record(id: &str, version: &str, kind: i32, ok: bool) { … }
    pub fn snapshot() -> Vec<LedgerEntry> { … }
    pub fn reset() { … }
}
```

### 4.2 为什么台账**不进信封**(讨论稿 §2.3 的讲究,本轮照做)

| 落点 | 后果 | 本轮的选择 |
|---|---|---|
| 进 `provenance` 的 hash 覆盖范围 | **131 个快照全要重算** ⇒ 破坏"默认行为逐字不变" | ❌ 不进 |
| 进**判定记录** | 四槽是**结构性封闭**的(`records.rs`:编译期就不可能有第五槽) | ❌ 不进 |
| 进**信封顶层新键** | 纯增 ⇒ 老快照逐字节不变 | ⚠️ **本轮也不进** —— 理由见 §4.3 |

### 4.3 ★ 本轮的实现选择:**单独的 CLI 子命令**,不改信封

讨论稿建议"信封顶层新键 `library_usage`"(纯增,老快照不变)。**本轮没这么做**,改成
**`--library usage --request <文件>` 单独输出**。理由:

| 理由 | 说明 |
|---|---|
| **① 信封是"契约"** | `conformance/envelope.md` 是信封的规格 ⇒ 信封加键 ⇒ **要改契约 + 改 `envelope.rs`** ⇒ 超出本轮写入面(且改契约要 ADR) |
| **② 跑测器逐字段比对信封** | 信封加键 ⇒ 既有 131 条快照虽然**逐字节不变**(老定义不触发),但**新定义**会带 ⇒ 契约面在动 |
| **③ 查询面已经能回答问题** | "声明了却没用"这件事,在**运行期**问就够 ⇒ 不必落进**每一次**运行的信封 |
| **④ 可复核性不受影响** | 台账是**进程内**确定性计数 ⇒ 同一请求两次跑 ⇒ 同一台账 |

⇒ **代价**:台账**不随信封落盘**(要复现得重跑一次)⇒ §6 的诚实边界里记着。

### 4.4 输出形态(★ 四段)

```json
{
  "declared": [ {"id": "mech.overrunning_clutch", "version": "1.0"}, … ],
  "called":   [ {"id": "mech.overrunning_clutch", "version": "1.0",
                 "kind": "function", "calls": 1, "failures": 0}, … ],
  "declared_but_unused": [],      // ★ **声明了却一次没跑** ⇒ 只有这一格能判
  "called_but_undeclared": [],    // ★ 跑了却没声明(例如装载期扩展)
  "run_exit_code": 0
}
```

| 段 | 来自 | 硬度 |
|---|---|---|
| `declared` | 出处的 `extensions`(定义里声明的 `impl` 引用) | **软**(与定义同源) |
| `called` | **框架自己数的**(`ext::ledger`) | **硬**(不可伪造) |
| `declared_but_unused` | 两段对账 | ★ **"用了库"这件事,只有这一格能判** |
| `called_but_undeclared` | 两段对账 | 诊断用(如 `conf.load_time` 这类装载期扩展) |

★ **用法示例**:

```bash
$ simspace-kernel --library usage --request /tmp/req-mech-clutch-reverse.json
{
  "declared": [
    { "id": "mech.overrunning_clutch", "version": "1.0" },
    { "id": "mech.fidelity_criterion", "version": "1.0" }
  ],
  "called": [
    { "id": "mech.fidelity_criterion", "version": "1.0", "kind": "criterion", "calls": 1, "failures": 0 },
    { "id": "mech.overrunning_clutch", "version": "1.0", "kind": "function",  "calls": 1, "failures": 0 }
  ],
  "declared_but_unused": [],
  "called_but_undeclared": [],
  "run_exit_code": 0
}
```

### 4.5 ★ "声明了却没用"**长什么样**(实测)

在空间定义里加一条**作用域里没有目标**的函数(它的谓词永远不成立)⇒
它**被声明**(`provenance.extensions` 里有它)⇒ 但**一次都没被调**:

```
$ simspace-kernel --library usage --request /tmp/req-unused2.json
declared            : ['mech.gear_ratio@1.0', 'mech.spring@1.0', 'mech.ratio_criterion@1.0']
called              : ['mech.gear_ratio@1.0', 'mech.ratio_criterion@1.0']
★ declared_but_unused: ['mech.spring@1.0']        ← **判出来了**
```

⇒ ★ **这就是讨论稿 P4 说的"只有框架数得出来"的那一格**:
`provenance.extensions` 看着它"在用",**台账**说它"没跑" ⇒ **两者对不上就是没跑**。

⚠ **口径提醒**:框架**每一步都会跑全部判据**(不是只跑 `judge` 指定的那条)⇒
"多写了一条判据但忘了让它生效"**判不出来**(它确实跑了)。
**判得出来的是**:作用域落空、判据的量没人拥有、函数被短路(失败策略 `continue`)等
**"声明了但一次没执行"**的情形。

---

## §5 讨论稿 → 本轮落地的**差异表**(诚实记账)

| 讨论稿 | 本轮 | 差异的理由 |
|---|---|---|
| 清单 = `library/manifest.json`(数据文件) | 清单 = **代码里的数据表** | §2.4 的四条理由 |
| `--library scenarios`(场景树) | ❌ **没做** | 场景树要从 `docs/CASES.md` 反推 + 叠加变体 ⇒ **本轮工作面不够**;而且"分层"那一轴(讨论稿 §2.1)本身有未解的依赖环问题 ⇒ 不急 |
| `--library search` 命中"空 ⇒ 不报错" | ✅ 一致 | —— |
| 声明段 `library_use`(空间定义新增可选段) | ❌ **没做** | 要改 `loader.rs` 的顶层段白名单 ⇒ 超出本轮写入面;且它要配合"调用台账进信封"才有意义(§4.3)⇒ **一起做更好** |
| 调用台账进**信封顶层新键** | ★ 改成 **CLI 单独输出** | §4.3 的四条理由 |
| 对账器 = **新二进制** `library_declaration_check.rs` | ★ 改成 **CLI 子命令** `--library check` / `--library usage` | 不新增 `[[bin]]` ⇒ 不新增二进制 ⇒ 少一处构建面;**退出码口径不变**(0/1/2) |
| 缺口队列 `library/gaps.jsonl` | ❌ **没做** | 数据源是"声明 `none` + 有回执"⇒ 要等声明段(P2b) |
| `Registration` 加描述字段 | ✅ **做了**(追加在末尾) | §2.2 的兼容性评估 |

---

## §6 诚实边界(本轮**没做**的)

| # | 没做 | 为什么 | 什么时候做 |
|---|---|---|---|
| 1 | **声明段 `library_use`**(P2b) | 要改 `loader.rs` 顶层段白名单 ⇒ 超出本轮写入面 | 下一轮(与"台账进信封"一起) |
| 2 | **台账进信封** | 要改 `convelope.rs` + 信封契约 ⇒ 要 ADR | 与第 1 项一起 |
| 3 | **场景树** `--library scenarios` | 工作面 + 分层那轴本身未解 | 讨论稿 §2.1 的依赖环问题有结论之后 |
| 4 | **缺口队列** `library/gaps.jsonl` | 依赖第 1 项 | 同上 |
| 5 | **外部 `.so` 扩展的描述面** | C ABI 里没有这一项 ⇒ 加它就是改 C ABI ⇒ 不做 | 若要 ⇒ ADR-0043 的后续 |
| 6 | **`reads`/`writes` 的"由声明决定"条目**(`None`) | 这些是"故意违约"的夹具(§3 会犯错的扩展)与通用件 ⇒ 它们的读写集**由空间定义决定** ⇒ 清单里如实写 `null` | —— |
| 7 | **清单的"描述对不对"的 lint** | 描述是**人写的** ⇒ 会过时 ⇒ 只能保证"条目在"、保证不了"描述对" | 下一轮(可加"描述里必须出现读集里的某个量"之类的弱检查) |

---

## §7 机检(命令 · 日期 · 数字)

> ★ 日期 = **2026-11-24**。

| # | 检查 | 命令 | 结果 |
|---|---|---|---|
| 1 | 内核单测 | `cargo test --release --manifest-path kernel-rs/Cargo.toml` | **全绿**(lib 32 + conformance 6 + 各 bin) |
| 2 | 验收套件(既有快照逐字节不变) | `kernel-rs/target/release/conformance` | **144/144**(新增前 131/131) |
| 3 | 注册表 ⇄ 清单对账 | `simspace-kernel --library check` | `ok: true` · `problems: []` · `spec_drift: 6 条` |
| 4 | 清单指纹可复现 | `simspace-kernel --library manifest --json` | `<以 `--library manifest --json` 的 `manifest_hash` 实测为准(库在长,指纹会变)>`(两次跑相同) |
| 5 | 查不到**不报错** | `simspace-kernel --library search 空气动力学` | 退出码 **0** |
| 6 | 调用台账四段齐 | `simspace-kernel --library usage --request <f>` | `declared`/`called`/`declared_but_unused`/`called_but_undeclared` 齐 |
| 7 | **"声明了却没用"可判定** | 同上(加一条**作用域里没有目标**的函数) | `declared_but_unused: ["mech.spring@1.0"]` ⇒ **可判定** ✓(见 §4.5) |
| 8 | 零第三方依赖 | `grep -A2 '\[dependencies\]' kernel-rs/Cargo.toml` | 仍为空 ✓(ADR-0040) |
| 9 | 既有命令零影响 | `simspace-kernel --request <老用例> --envelope` | 与改前**逐字节相同** ✓ |
| 10 | 设计自检 | `python3 docs/design/selfcheck.py` | **388/388 全绿**(新增 13 条用例 ⇒ §12 用例索引 + 文档地图两处登记已同步 ⇒ 台账 §8.1) |

---

## §8 与其它文档的关系

| 文档 | 管什么 | 与本方案的关系 |
|---|---|---|
| [`agent-library-entry-and-declaration.md`](./agent-library-entry-and-declaration.md) | 讨论稿:三轴 · 声明协议 · 施工单 | 本方案是它的 **P0/P1/P2a 落地** + **差异表**(§5) |
| [`library-gap-ledger.md`](./library-gap-ledger.md) | TeleHand 的真实需求 ⇄ 库的缺口台账 | 本方案的**用途**证明:查询面 + 台账让"用了什么"可判定 ⇒ 台账才写得出来 |
| [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §11 | `mech-v1` 的规格 | 清单里 `spec` 字段指向的**就是它** |
| [`../../docs/adr/README.md`](../../docs/adr/README.md) | ADR 规矩 | §5/§6 里标"要 ADR"的几项 ⇒ 各出一个 ADR 候选 |

---

> **一句话收尾**：讨论稿说"缺的不是更硬的框架,而是**一层让 Agent 看得见、用得上、
> 并且必须说清楚自己用了什么的库界面**" ——
> 本轮把那一层的**前两半**落地了(**看得见** = 描述面 + 查询面;**用得上** = 调用台账),
> **后一半**("必须说清楚")还差一个**声明段** ⇒ 那要改信封契约 ⇒ 走 ADR。
