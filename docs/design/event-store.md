# 事件存储 · 列式化（信封剩下的大头）

> 机检：`tools/validate/check_event_store.py`（**E1–E5**）· 工具：`tools/package/sim_events.py` · 门禁项「**事件存储 E1–E5(列式)**」
> 形状与帧存储（[`benchmark-cases.md`](./benchmark-cases.md) 旁的 `tools/package/sim_frames.py`）同思路：**字典只写一次 + 列式体 + 定长行 + schema 随文件走**。

## 0 · 为什么做这件事（先量清楚问题有多大）

| 阶段 | laser `small` 场景信封 | 说明 |
|---|---|---|
| 真源信封 | **787.6 MB** | 含 30,000 帧 + 判据记录 + **事件流** |
| 摘掉帧（`sim_frames.py --strip`） | **279.0 MB** | 帧已进 L1 帧存储 ⇒ **剩下的大头是事件流** |

事件流的实际规模（实测 `small.envelope.json`）：

| 项 | 条数 |
|---|---|
| `events` | **1,110,004**（`scope_skip` 630,000 · `scope_enter` 210,000 · `scope_exit` 210,000 · `step_begin`/`step_end` 各 30,000 · `judgement` 4） |
| `execution_order` | **390,000** |

> ⚠ **2026-12-26 登记(P1b 落地后此表会变,实测数字待补,禁止臆造)**:性能施工单
> ([`perf-workorder-2026-12-26.md`](./perf-workorder-2026-12-26.md) §P1b)把 `scope_skip`
> 改成"**只在跳过集发生变化时发**" ⇒ 每步事件数将下降 —— 现基线:laser **42.1 事件/步**
> (其中 `scope_skip` **21**)· telehand **421.1 事件/步**(其中 `scope_skip` **395**)
> (出处:perf-workorder §1.3 实测;上表 1,110,004 条是 P1b **之前**的实测)。
> P1b 之后每负载的新事件构成**等 perf-kernel 实测数字**,由该轮落表;本轮不改数字。

**为什么占这么大**：每个事件 JSON 都**重复写** `kind` / `time` / `step` / `payload` 这些字段名；
而 `scope_skip` 的 `reason` 文本、函数名、目标名**高度重复** ⇒ **列式 + 字典**能压一个量级。

## 1 · 形状（定长行 + 字典随文件走）

```
<out>/header.json    # 头：format · 列定义 · 字典(kind/function/target/reason) · 计数 · 各文件 sha256
<out>/events.bin     # 列式事件体：**定长 40 B/条**（kind/函数码/目标码/原因码/时间/步号/…）
<out>/macro.bin      # 变长旁表：step_begin/step_end 的 macro_step（f64）
<out>/targets.bin    # 变长旁表：scope_enter 的 targets 列表（目标码 u16）
<out>/extra.json     # ★ 已知列之外的 payload 形态（如 judgement 的 criterion/conclusion）⇒ **原样存 JSON**
<out>/order.bin      # 执行顺序的列式表（函数码 + 目标码，定长 4 B/条）
<out>/sidecar.json   # 关系表：码 ↔ 字面量（谁写/什么含义）
<out>/envelope.stripped.json  # 瘦身信封：events/execution_order 换成**指向本存储的引用**
```

## 2 · 实测

| 场景 | 源信封 | 事件 | 执行顺序 | 存储体积 | 比值 | 往返核对 |
|---|---|---|---|---|---|---|
| telehand `A-baseline.tip_force_ok` | 1.9 MB | 6,010 | 1,600 | **251 KB** | **7.90×** | 7,610 条**零不一致** |
| laser `small` | 787.6 MB | 1,110,004 | 390,000 | **47.2 MB** | — | 建库 2m25s |

**交付链**（laser `small`，逐步实测）：

| 步骤 | 体积 | 说明 |
|---|---|---|
| 真源信封 | **787.6 MB** | 30,000 帧 + 判据 + 事件流 |
| 摘掉帧（`sim_frames.py --strip`） | **279.0 MB** | 帧已进 L1 帧存储 |
| 事件流列式化（本工具 `--strip`） | **11.6 MB**（+ 47.2 MB 事件存储） | 事件/执行顺序 ⇒ 指向存储的引用 |
| **合计（信封 + 存储）** | **≈ 58.7 MB** | ⇒ 相对真源信封 **≈ 1/13.4** |

## 3 · 机检 E1–E5（`tools/validate/check_event_store.py`）

| 编号 | 断言 |
|---|---|
| **E1 形状** | format/列定义/**定长行宽**一致；**字典随文件走**（kind/function/target/reason 四张都在） |
| **E2 体积** | 存储体积 vs 源信封体积 ⇒ 比值 ≥ 门槛（默认 2×）⇒ 没压下来就红 |
| **E3 可逆** | 存储里的每一条事件/执行顺序 ⇒ **逐条还原**回源信封的 JSON（零不一致） |
| **E4 随机访问** | 取第 0 / 中间 / 末条 ⇒ 与源信封同序号一致（**不必整读文件**） |
| **E5 清单一致** | 各文件 sha256 与 `header.json` 相符；`sidecar.json` 条目数 = 字典总条数 |

## 4 · 口径与诚实边界

- **真源信封一字未改**；列式形态是**交换形态**（与帧存储同理）⇒ 证据不丢，只是**指向存储**。
- **事件语义一字未改**：同一批事件、同一顺序、同一字段；只改**存法**。
- ★ **字典用 u16 码**：telehand 的 `reason` 字典实测 **280 项**（`scope_skip` 的原因文本各不相同）⇒ u8 不够 ⇒ 行宽 40 B。
- ★ **未知 payload 形态**（如 `judgement` 的 `criterion`/`conclusion`）⇒ **原样存 `extra.json` 旁表**（极少）⇒ E3 的可逆核对保证它不丢。
- ★ **位置不正统**：这是 **Python 工具层**实现（与帧存储同）⇒ **Rust 版事件 writer 仍未做**（遗留缺口，台账 §4 已登记）。

## 5 · 还没做的

- **事件流下沉 Rust writer**（像帧存储那样进内核树；否则每次都要 Python 重扫 787 MB）。
- **事件流策略化**：`record_policy` 已有 `full|sampled|delta|key_events`，但目前只作用于**帧存储**；事件流本身还没有抽稀策略。
- **事件流与执行顺序合并**：现在是两张表（`events.bin` + `order.bin`），二者其实同源（一次调度的两侧）。
