# 库的真源 · 三份表示的分工、漂移责任与刷新口径

> **状态**：**真源说明**(2026-12-09)· **未新增任何系统概念** · **只把已有的三份表示分工写死**
> **一句话**：「库」有**三份**表示 —— **注册表**管**能不能调**,**能力清单**管**说的是什么**,
> **CLI 清单**只是**视图**;三者对不齐 ⇒ 机检红 ⇒ 按分工各自改。
>
> **读者**：改库的人(加行为)· 改描述的人(改 summary/分层/出处)· 拍板的人。
>
> **配套**：[`agent-library-entry-and-declaration.md`](agent-library-entry-and-declaration.md) §1.5(三份表示的分工)·
> [`agent-library-query-surface.md`](agent-library-query-surface.md)(查询面)·
> [`library-gap-ledger.md`](library-gap-ledger.md)(缺口台账)。

---

## 1. 三份表示,各管一段

| # | 表示 | 文件 | 它**唯一**决定什么 | 谁改它 | 怎么被核对 |
|---|---|---|---|---|---|
| ① | **注册表** `Registry` / `Registration` | `kernel-rs/src/ext.rs:209-225`(装配:`kernel-rs/src/fixtures.rs::make_registry()`) | **可调用性**:哪些条目**真能调**、`kind` 是什么(整数 ABI 码) | **改行为的人**(加/删扩展) | `simspace-kernel --library check` 的 `registry_detail` |
| ② | **能力清单** `simspace-model-catalog/1.0` | `models/catalog.json` | **描述与出处**:`summary`/`scope`/`reads`/`writes`/`spec` + `tier`/`domain`/`authority`/`supported`(还有 `tags`/`unit`/`depends`/`time_scope`) | **改描述/出处/分层的人** | 本文件的核对命令 |
| ③ | **CLI 清单** `--library manifest` | `kernel-rs/src/main.rs`(运行期**合成**:① 的描述表 + ② 的能力面) | **什么都不决定** —— 它是**视图** | **谁都不改**(派生物) | `tools/validate/check_library_truth.py` |

★ **为什么不是一个真源**:可调用性与描述**变更节奏不同** —— 加一个行为要动 Rust(ABI 边界),
改一句话的描述只该动一份 JSON。把两者塞进一个文件 ⇒ 改描述也要碰 ABI 边界 ⇒ 边界会被磨平。
⇒ **分两份,各自守住自己那段**,中间的缝用**机检**焊死。

### 1.1 字段从哪来(一条表里看全)

| 字段 | 来自 | 备注 |
|---|---|---|
| `id` / `version` | ① | 身份 |
| `kind`(整数)/ `kind_name` | ① | 内核按它分派(函数/判据/接触/装载) |
| `summary` | ① 的描述表(`fixtures::library_manifest()`)⇒ 注册表从那里取 | ★ 描述的**真源是 ②** ⇒ ① 的描述表要**对着 ② 校** |
| `scope` / `reads` / `writes` / `spec` | ① 的描述表 | 同上 |
| `tier` / `domain` / `authority` / `supported` / `supported_reason` | **② 独有** | 视图里**只能照抄**,不许自己编 |
| `tags` / `unit` / `depends` / `time_scope` | **② 独有** | CLI 视图**当前不带**(视图只带 ② 的能力面子集) |

### 1.2 第三类:**库原语**(`kind = "primitive"`)

* 它**不进 C ABI** ⇒ **不在注册表**是**设计如此**,**不是漂移** ⇒ 对账时**单独登记、不报红**。
* 今天 **2 条**:`contact.stiffness@1.0`(`docs/design/model-library/contact-stiffness.md`)·
  `law.material_energy@1.0`(`docs/design/model-library/declared-laws.md`)。
* ★ **但它必须真有实现**:机检会去 `kernel-rs/src/models/*.rs` 找它的 `MODEL_ID`
  (口径与 `tools/model_catalog.py` 的"第二条腿"一致)⇒ **找不到 ⇒ 报红**
  (能力清单不许声称一个没有实现的东西)。
* 机检口径:`tools/validate/check_library_truth.py` 把它们打进「登记项」段,退出码仍是 **0**。

---

## 2. 漂移了谁负责(按分工,**不是**按谁先写)

| 现象(机检报什么) | 以谁为准 | **谁去改** | 改哪儿 |
|---|---|---|---|
| `registry_only`:注册表有、能力清单没有 | **① 注册表** | 补登的人 | `models/catalog.json` 加一条(或该行为已废 ⇒ 从注册表删) |
| `catalog_only`:能力清单有、注册表没有(`kind != "primitive"`) | **① 注册表** | 补登的人 | 要么在注册表注册(行为真存在),要么改成 `kind: "primitive"`(它其实是库原语) |
| `field_mismatch` · `kind` | **① 注册表** | 改能力清单的人 | `models/catalog.json` 的 `kind` |
| `field_mismatch` · `summary`/`scope`/`reads`/`writes`/`spec` | **② 能力清单** | 改行为描述的人 | `kernel-rs/src/fixtures.rs::library_manifest()`(① 的描述表)**对着 ② 校** ⇒ 注册表的 `summary` 随之更新 |
| `view_mismatch`:CLI 视图与能力清单不一致 | **② 能力清单** | 改 CLI 的人 | `kernel-rs/src/main.rs` 的视图映射(视图**只能照抄**) |
| `primitive_in_registry`:能力清单说它是原语,可注册表里有 | **② 能力清单** | 改行为的人 | 注册表里那条**要么改成真 ABI 条目**,要么能力清单改回普通条目 |

★ **一句话**:**可调用性的账算到 ①,描述的账算到 ②,③ 只负责"照抄"**。
★ **谁都不许"两边都改一改让它对上"** —— 那叫**把漂移藏起来**。

---

## 3. 刷新与核对(命令清单)

### 3.1 改了行为(加/删一个扩展条目)

```bash
# ① 改注册表 + 描述表(kernel-rs/src/fixtures.rs)—— **ABI 边界,慢**;
#    注意:描述表里的 summary/spec 要与 ② 一致(② 是描述的真源)。
# ② 改 models/catalog.json —— 加条目(tier/domain/authority/supported 必填)。
# ③ 重建二进制(视图是运行期合成的,但描述表在二进制里)——
cd kernel-rs && cargo build --release && cd ..
# ④ 三方对齐(唯一入口)
python3 tools/validate/check_library_truth.py
```

### 3.2 只改了描述 / 分层 / 出处(不动 ABI)

```bash
# ① 改 models/catalog.json(描述的真源);
# ② 若 summary 也变了 ⇒ 同步 kernel-rs/src/fixtures.rs 的描述表(否则 ① 的描述面会漂)并重建;
cd kernel-rs && cargo build --release && cd ..
# ③ 核对
python3 tools/validate/check_library_truth.py
```

### 3.3 核对(日常门禁口径)

```bash
python3 tools/validate/check_library_truth.py            # 三方对齐;退出码 0 = 一致
python3 tools/validate/check_library_truth.py --json     # 机读报告
python3 tools/validate/check_library_truth.py --selftest # 负向自证(故意改坏 ⇒ 必须红)
```

* 二进制不在 ⇒ 脚本**自己先构建**(`cargo build --release --manifest-path kernel-rs/Cargo.toml`),
  **不改任何构建配置**。
* `--catalog <路径>` / `--kernel <路径>` ⇒ 拿别的副本对账(负向测试用)。
* 退出码:**0** = 一致 · **1** = 有漂移(红)· **2** = 环境问题(构建不了/读不到/解析不了)。

### 3.4 内核自己的对账(运行期内)

```bash
kernel-rs/target/release/simspace-kernel --library check      # 注册表 ⇄ 描述表 ⇄ 能力清单
kernel-rs/target/release/simspace-kernel --library manifest --json
```

`--library check` 的输出段落:

| 键 | 是什么 |
|---|---|
| `registry_entries` / `manifest_entries` | 两条计数(应相等) |
| `registry_detail` | **运行期注册表逐条**(`id`/`version`/`kind`/`kind_name`/`summary`)—— 外面的机检靠它对账 |
| `problems` | 注册表 ⇄ 描述表 的问题 + 规格出处实测的问题 |
| `capability_problems` | 能力清单 ⇄ 注册表/描述表 的问题 |
| `spec_drift` | 注册表里有、但 `conformance/fixtures.md` 里**没有条目**的(**如实列出**,不算红) |
| `capability_manifest` / `capability_hash` | 能力面状态块与指纹 |
| `ok` | 全绿为 `true` |

---

## 4. 指纹口径(两个指纹,**互不覆盖**)

| 指纹 | 覆盖什么 | 为什么分开 |
|---|---|---|
| `manifest_hash` | **库身份与描述面**(条目集合 + `id`/`version`/`kind`/`summary`/`scope`/`reads`/`writes`/`spec`) | 它回答「**你在哪个版本的库上想事情**」⇒ 库变了就该变;**能力面(分层/出处)**变了**库没变** ⇒ 不该让它变 |
| `capability_hash` | **能力面**(`tier`/`domain`/`authority`/`supported`/状态块) | 能力面的改动也要有个可对账的凭据 |

★ **兼容性**:2026-12-09 之前 `manifest_hash` 的口径**一字未改** ⇒ 老消费者拿到的指纹与改前**逐字相同**;
能力面**另起一个指纹** ⇒ 能力清单在不在(`capability_manifest.status = "absent"`),**库指纹都不变**。
★ **读不到能力清单 ⇒ 视图退回注册表视图并显式标注「无能力清单」** —— **不许假装有**。

---

## 5. 已登记的差异(**不报红**,但要知道)

| # | 差异 | 口径 |
|---|---|---|
| 1 | 能力清单里的 **2 条库原语**(`contact.stiffness@1.0` · `law.material_energy@1.0`)不在注册表 | **设计如此**(不进 C ABI)⇒ 单独登记 |
| 2 | `--library check` 的 `spec_drift` 有 **7 条**(注册表里有、`conformance/fixtures.md` 里没条目) | **如实列出**,不算红(规格漂移是台账的事,见 `library-gap-ledger.md`) |
| 3 | `gear.*` 四条的规格出处指向 `docs/design/model-library/gear-mesh.md`(不在 `conformance/fixtures.md` 里) | 2026-12-09 起:`--library check` 对**路径型出处**查那个文件本身(改前一律拿 `fixtures.md` 查 ⇒ **假红**) |

★ **待 Lead 处理的文档漂移(不在本轮写作用域)**:

* `docs/design/agent-library-query-surface.md:181` 与 `docs/design/library-gap-ledger.md:42,332` 记的
  `manifest_hash = 3740f31f…` **已是旧值**(条目集合变了 ⇒ 指纹就变;**这是 2026-12-09 之前就有的漂移**,不是本轮引入的)。
  ⇒ **当前值以实测为准**(库在长,别把它当定数):

  ```bash
  kernel-rs/target/release/simspace-kernel --library manifest --json \
    | python3 -c "import json,sys; print(json.load(sys.stdin)['manifest_hash'])"
  ```

  ⇒ 文档里写死的指纹**要跟着条目集合改**(本轮**没改**那两份文档:不在写作用域)。
* `docs/design/library-gap-ledger.md:331` 记 `spec_drift: 6 条`;今天是 **7 条**(`le.hertz_contact` 后加)。
* `models/catalog.json` 的 `note` 字段写「2026-12-08 实测条目数 = 61」;文件里实际条目数**已经更多**
  (2026-12-09 实测 **69 条 = 67 条 ABI + 2 条库原语**,**还在长** ⇒ 那个 `note` 已经过时)。
  ⚠ `models/catalog.json` 是 **Lead 共享文件**,本轮**未改**(改它需要 Lead 拍板口径)。

---

## 6. 边界(本轮**不做**的事)

* **不改**扩展 C ABI(`kernel-rs/src/ext.rs` 与 `include/simspace_ext.h` 逐字未动)、
  **不改**三动作、**不改**装载两阶段。
* **不改** `models/catalog.json`(Lead 共享文件)—— 机检只**读**它;负向自证只在**临时副本**上做破坏。
* **不改**任何门禁脚本(`tools/check_all.sh` 等)—— **挂门禁要 Lead 接线**(见回报)。
* **不新增系统概念** —— 本轮只把**已有的三份表示**分工写死 + 加一个机检 + 把视图补全。
