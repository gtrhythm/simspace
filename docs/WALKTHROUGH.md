# 走查手册 —— 怎么造一个东西


> ★ **真源怎么组织**:见 [`design/center-projection.md`](./design/center-projection.md)(ADR-0050「唯一中心 + 一切皆投影」)—— 一个应用只有**一个中心**,其余产物都是**从中心只读映射出去的投影**。
> **这份文档讲"怎么造一个东西"**:从想法到**对象 / 关系 / 状态 / 行为 / 判定 / 证据**,
> 外加**全部验收用例的逐条展开**。
>
> **它不是 API 参考**。字段清单在 [`USAGE.md`](./USAGE.md);场景覆盖与"不支持什么"在
> [`design/handbook.md`](./design/handbook.md);第一性定义在 [`SPACE.md`](./SPACE.md)。
> 本手册回答的是那三份都不回答的第四个问题:**为什么这样切、怎么拼出一个东西、边界在哪**。
>
> **本手册里的每个例子都是跑过的**:每个例子都指向一条**真用例**
> ([`../conformance/cases/`](../conformance/cases/)),套件跑过它(§12 逐条列出)。

---

## §0 怎么读这份文档

### 0.1 你是谁、想干什么

**读者是会建模的人** —— 懂机械 / 热 / 流体,但**不**知道这套设计的词汇。

### 0.2 三种读法

| 读法 | 读哪几节 | 用时 | 读完你能 |
|---|---|---|---|
| **5 分钟** | §1 + §10 | 5 min | 说清这套东西**能干什么、不能干什么** |
| **一小时** | §1 → §6 + §10 + §12 | 60 min | 自己动手写一份定义,并读懂跑出来的证据 |
| **全文** | 全部 13 节 | 半天 | 照着做设计决策 / 评估自己的场景能不能接进来 |

### 0.3 与另外两份文档的分工(不许互相顶替)

| 文档 | 回答什么 | 本手册怎么用它 |
|---|---|---|
| [`SPACE.md`](./SPACE.md) | **为什么**会有这个系统(第一性) | **引用**(§1) |
| [`design/handbook.md`](./design/handbook.md) | 这个设计空间**覆盖了哪些场景、哪些不支持** | **引用**(§10 的"边界"取材) |
| [`USAGE.md`](./USAGE.md) | **语法**:五段怎么写 · ABI 怎么用 · 错误码表 | **引用**(§5/§6 给"为什么"与"怎么造";字段清单去看它) |
| **`WALKTHROUGH.md`(本文件)** | **怎么造一个东西** + **全部用例展开** | — |

> **一句话分工**:**USAGE 告诉你"字段叫什么",走查手册告诉你"为什么这样切、怎么拼出一个东西、边界在哪"。**

### 0.4 一份"照抄能跑"的最小完整定义

这是**最小可运行形状**:两个成员、一个函数、一个属性、一个判据。
它**不是散文** —— 它逐字等于真用例 **`judgement-does-not-write-state`** 的请求
([`../conformance/cases/judgement-does-not-write-state.json`](../conformance/cases/judgement-does-not-write-state.json)),
套件每次都跑它。

```jsonc
{
  "members": [
    {
      "id": "m0",                                   // 成员的**身份**:空间里唯一
      "pose": { "position": [0.0, 0.0, 0.0] },     // 位姿是**必填**的(采样点也得有)
      "env_accept": ["inertial"],                   // 接受哪条环境假设(必须在 settings 里声明过)
      "vars": {                                     // **成员变量**:会被函数写、随步变
        "slot": { "dim": "m", "value": 0.0 }        //   量纲 + 初值(初值就是"第 0 步的值")
      },
      "attrs": {                                    // **属性**:只读的描述量
        "label": {
          "dim": null,                              //   无量纲就写 null
          "value": "x",
          "source": { "id": "conf.src", "version": "1.0" }  //   **出处**:它是谁写的
        }
      }
    },
    {
      "id": "m1",
      "pose": { "position": [1.0, 0.0, 0.0] },
      "env_accept": ["inertial"],
      "vars": { "slot": { "dim": "m", "value": 0.0 } },
      "attrs": { "label": { "dim": null, "value": "x",
                            "source": { "id": "conf.src", "version": "1.0" } } }
    }
  ],

  "functions": [
    {
      "id": "setter",                               // 函数 id:执行顺序、事件流、出处都用它
      "impl": { "id": "conf.setter", "version": "1.0" },  // **扩展**:哪段外部程序实现它
      "scope": {                                    // 作用域:它作用在哪些对象上
        "kind": "member",                           //   "member" | "pair"
        "predicate": { "op": "always" }             //   谓词(可读状态;读的量必须在下面的 reads 里)
      },
      "reads": [],                                  // 读集:**必须声明**(能力式供给的前提)
      "writes": [ { "name": "slot", "mode": "member" } ],  // 写集:**写者唯一**
      "time_scope": "always",                       // 这个函数在哪些时间段有效
      "failure_policy": "abort"                     // 出错时:中止这一步("abort")还是继续("continue")
    }
  ],

  "attributes": [
    {
      "name": "limit",                              // 属性名
      "owner": { "member": "m0" },                  // 归属键:一个成员,或一对成员(见 §2)
      "dim": "m",
      "value": 1.0,
      "source": { "id": "conf.src", "version": "1.0" }
    }
  ],

  "criteria": [
    {
      "id": "slot_ok",                              // 判据 id
      "impl": { "id": "conf.criterion", "version": "1.0" },
      "reads": [ { "name": "slot", "mode": "member" } ],
      "window": { "kind": "final" },                // 取值口径:final | full | interval(带 from/to)
      "agg": "last",                                // 聚合:last | max | min | mean | percentile
      "params": { "threshold": { "value": 1.0, "dim": "m" } }  // 阈值**带量纲** ⇒ 装载期就查相容性
    }
  ],

  "settings": {
    "frame": { "name": "conf_frame", "units": { "length": "m" } },  // 坐标系与单位
    "env_assumptions": [ { "id": "inertial" } ],   // 空间级约束(成员只能接受这里声明过的)
    "step_requests": [                             // 调用方的步长请求(宏步)
      { "from": 0.0, "to": 1.0, "max_step": 0.1, "reason": "调用方" }
    ],
    "budget": { "max_steps": 10, "max_substeps": 100 },   // 预算:**不许有默认值**
    "record_policy": { "mode": "full", "block_size": 8 }, // 记录策略:**不许有默认值**
    "read_ledger": { "max_entries": 16 },           // 读账阈值:**不许有默认值**
    "seed": 1,                                      // 随机源种子(进出处)
    "parallel": { "units": 1 }                      // 并行单元数(这轮只有 1 真正在跑)
  }
}
```

跑它:

```bash
cargo build --release --manifest-path kernel-rs/Cargo.toml
# 把上面那段原样存成 /tmp/min.json,外面再包一层:
#   { "definition": <上面那段>, "steps": 1,
#     "judge": { "criterion": "slot_ok", "targets": ["m0","m1"] } }
./kernel-rs/target/release/simspace-kernel --request /tmp/min.json --envelope
```

你会看到:两个作用对象 ⇒ **两条**判定记录;每条**恰好四槽**(结论 / 见证点 / 依赖 / 未覆盖);
进程的退出码 = 信封里的 `exit_code`(`0` 成立 · `1` 不成立 · `2` 非法定义 · `3` 预算耗尽 · `4` 崩溃)。

---

## §1 这个系统解决什么问题、凭什么解决

### 1.1 ① 这是什么 —— 它在物理世界里对应什么

**一个空的三维空间 + 一条时间轴 + 一种证据格式。**

你把"东西"(成员)与"怎么做"(函数)放进去,它按时间推着走,把过程记下来,
最后把**逐个作用对象的结论**和**它没做什么**统一交给你。

出自 [`SPACE.md`](./SPACE.md) §1(第一性定义):空间 + 时间演化 + 扩展性。

### 1.2 ② 怎么定义 —— 三样东西的分工

| 你要什么 | 放在哪 | 谁写 |
|---|---|---|
| **空间**:东西、关系、状态 | `members` + `attributes` + `vars` | 你(定义) |
| **时间演化**:谁在每一步改变什么 | `functions` | 外部程序(扩展) |
| **证据**:怎么回答"合不合格" | `criteria` | 外部程序(扩展) |

⇒ 详见 §5(五段怎么写)与 §6(外部程序那一半)。

### 1.3 ③ 框架做了什么 —— 五件事,和只有这五件

出自 [`SPACE.md`](./SPACE.md) §2:

| # | 系统管的 | 人话 | 落点 |
|---|---|---|---|
| ① | **对时间步做累积** | 时间往前走,每一步把大家的函数按依赖顺序跑一遍 | 依赖图 + 步长方案 + 子步 |
| ② | **对状态做记录** | 中间状态、事件、判定、出处都留得住 | 状态槽 + 快照 + 事件流 + 续算上下文 |
| ③ | **控制时间步的力度** | 有人要求"这段步子再细一点",系统可以更细、不得更粗、可以拒绝并说明原因 | 步长请求 + 子步预算 + 拒绝理由 |
| ④ | **管理并行** | 活多的时候切开跑,再合回来;**说清楚为什么只能切到 N 路** | 读写集切分(切分器 = **【需 M3】**) |
| ⑤ | **输出日志与判定** | 所有结论只有一个出口,格式固定 | 四槽记录 + 信封 + 批量台账 |

**它不做的(全部外置)** —— 出自 [`SPACE.md`](./SPACE.md) §3:

| 不管 | 由谁提供 |
|---|---|
| 材料(刚体?布?流体?原子?) | **外部函数** |
| **精度 / 分辨率**(分子级 ↔ 米级 ↔ 公里级) | **由放进去的成员决定** |
| 相互作用:碰撞、摩擦、磨损、引力、面料 | **外部函数** |
| 几何与网格怎么生成 | **外部函数** |
| 求解器算法细节(积分器、约束解法) | **外部函数 / 可插拔后端** |
| 判据的业务内容(什么算通过) | **外部函数** |

### 1.4 为什么它不是"物理引擎"

三个字:**求解器在外面**。

- 它**不**替你算接触力、**不**替你解约束、**不**替你收敛;
- 它**只**保证:你声明要独占的东西不被切开;你的函数按**你声明的读写集**的拓扑序被调用;
  你的每次写都被**对账**;你的每次判定都留下**四槽**;你跑过什么、没跑过什么,**写在证据里**。
- ⇒ 所以它是"**可复核的证据生产器**",不是"物理求解器"。
  物理对不对是**外部**的事(见 §10 的"信任边界"行)。

### 1.5 ④ 边界在哪 —— 一句话

> **你写一份 JSON,外部程序算,框架给你可复核的证据。**

| 它不承诺 | 用例 / 出处 |
|---|---|
| 不核验物理正确性 | 固定写在第四槽的边界声明(每条记录都有) |
| 不给"整体合格"这种总判断 | `m2-ledger-has-no-aggregate-verdict` |
| 不替你迭代求解器 | `app-hybrid-methods-boundary`(外部违约 ⇒ 结构化错误,不是静默通过) |
| 不做冲击 / 互补接触求解 | `【不支持】` · `design/handbook.md` §6.3 |
| 不做系统级 acausal / 代数求解 | `【不支持】` · `design/handbook.md` §6.1 |
| 不静态标出"可能不终止" | `【不支持】` · `design/handbook.md` §6.2 |

---

## §2 词汇:你的说法 → 系统的六个类

### 2.1 ① 这是什么 —— 空间里只有六类东西(没有第七类)

出自 [`SPACE.md`](./SPACE.md) §11.1;分界只有**一条**:写 / 不写、改状态 / 不改状态、挂 / 不挂。

| 你说的 | 系统的类 | 在定义的哪一段 | 谁能写它 | 例子 |
|---|---|---|---|---|
| **对象 / 零件** | 成员 | `members` | 你(定义) | 板 `plate_01`、栓 `bolt_01`、风扇 `fan_01` |
| **目标 / 作用对象** | 归属键(成员 / 成员对) | `owner` / 作用域 | 你 | 接触面 = 一对成员 |
| **关系** | **成员对**(+ 成员对级量) | `owner: {pair: [...]}` | 你 | 摩擦副 = 一对成员 |
| **状态** | 成员变量(可写) / 属性(只读) | `vars` / `attributes` | 函数写变量 · 只有你写属性 | `gap@pair`(变量) · `tolerance`(属性) |
| **运动 / 行为** | **函数** | `functions` | 外部程序(扩展) | `asm.preload` |
| **提问 / 验收** | **判据** | `criteria` | 外部程序(扩展) | `asm.gap_criterion` |
| **环境 / 前提** | 环境假设 | `settings.env_assumptions` | 你 | `inertial` |

### 2.2 ② 怎么定义 —— 归属键只有两种

**归属键(owner's key)只有两种**:

| 形态 | 写法 | 放哪 | 例子 |
|---|---|---|---|
| **一个成员** | `owner: { "member": "m0" }` | 成员变量 / 属性 | 风扇的转速 `rpm@member` |
| **一对成员** | `owner: { "pair": ["a","b"], "id": "外部给的标识" }` | 成员变量 / 属性 | 接触面 `face_01`、风道 `air_path_01` |

三条硬规矩:

1. **成员对级的量只声明一次**(挂在哪一侧都行,那一侧只是"载体")——
   声明两次 ⇒ `load-duplicate-pair-quantity`。
2. **`owner.id` 是外部给定的作用对象标识**,系统**不现造** —— 缺了 ⇒ `load-pair-without-external-id`。
3. **成员对按 id 字典序规范** ⇒ "第一个成员"由**名字**决定,不由声明顺序决定
   (`core_01` < `fan_01` ⇒ 前者是 `member_a`)。

### 2.3 ③ 框架做了什么 —— 把"关系级历史"落到一个地方

> **关键句:框架里没有"关系"这种类** —— 关系 = 某个函数作用在某**一对成员**上;
> 关系级的历史落在**归属键 = 成员对**的成员变量上。

⇒ 这句话在 §7 有实物(20 个摩擦副的累计滑移落在 20 个**成员对**上,
见 `app-assembly-bolted-plates` 与 `app-friction-memory-relation-state`)。

它替你做的事:把"成对历史"**单独分片**(`state-pair-level-in-own-shard`),
让逐量交换有前提(`state-records-addressable-per-quantity`)。

### 2.4 ④ 边界在哪

| 边界 | 撞上时 | 用例 |
|---|---|---|
| 归属键**只有两种**;"邻域"不是其中一种 | 非局部需求只能走 §6.5 的**两条变通** | `app-friction-memory-sweep` |
| **属性只读**,扩展也不许写 | 装载期就挡住 | `load-attribute-write` / `state-attribute-write-rejected` |
| **写者唯一** | 想要合并贡献 ⇒ 自己加一个汇合函数 | `load-duplicate-writer` |
| 成员变量**必须有写者** | 不变的量应当声明成**属性** | `load-no-writer` |

---

## §3 一次运行的骨架

### 3.1 ① 这是什么 —— 装配 → 推进一步 → 求接触 → 出判定 → 出信封

```
   装载(定义进来)         准备(参数 · 预算 · 记录策略)
        │                        │
        ▼                        ▼
  ┌───────────────── 每一步(时间步循环)──────────────────┐
  │ ① 合并步长请求 → 本步的细分方案(宏步 / 子步 / 拒绝理由)│
  │ ② 冻结作用域(作用对象集合定下;拓扑变化下一步才生效)    │
  │ ③ 按读写集拓扑序调用函数(写侧对账:谁写的、写没写)      │
  │ ④ 采历史(按记录策略)                                  │
  └───────────────────────────┬──────────────────────────┘
                              ▼
                    求接触(若请求):候选筛选 → 外部接触定义 → 接触对集合
                              ▼
                    出判定(判据 × 作用对象 → 四槽记录)
                              ▼
                    出信封(13 键固定形状 + 出处 + 事件流)
```

### 3.2 ② 怎么定义 —— 每一步的入口在哪

| 步 | 入口 | 产出 |
|---|---|---|
| 装载 | 请求里的 `definition` | 一份 **Space**(成员 / 量 / 函数 / 判据 / 设置) |
| 准备 | 请求里的 `params` / `variants` / `dt` | 覆盖后的定义 / 变体列表 |
| 推进一步 | 请求里的 `steps` | 状态演化 + 事件流 + 快照 |
| 求接触 | 请求里的 `contacts: true` + `settings.contact` | 接触集合 + 未解析事件 |
| 出判定 | 请求里的 `judge` | 四槽记录 |
| 出信封 | —— | 13 键信封 |

### 3.3 ③ 框架做了什么 —— 逐步表

| 步 | 框架**做**了什么 | 框架**不做**什么 | 出错时什么表现 | 用例 |
|---|---|---|---|---|
| **装载** | 五段校验 · 写者唯一 · 属性只读 · 读写集可判定 · 依赖图(模式级) | 不核验物理正确性 · 不核验第三方几何 | 结构化错误(七字段)· 退出码 **2** | `load-*` |
| **推进一步** | 步长方案合并 · 作用域步初冻结 · 依赖定序 · 逐子步调用 · **写侧对账** · 数值域检查 · 采历史 · 预算 | 不替外部求解器迭代 · 不判收敛 | 降级(带拒绝理由)/ 判不了(退出码 **3**) | `runtime-*` |
| **求接触** | 候选筛选(用成员**自报**的包围信息)· 只给**声明过的**读槽 · 归入未解析事件 | 不解接触力学 · 不求冲击 · 不静默别名到未声明的对 | 未解析事件进第四槽 | `contact-*` |
| **出判定** | 逐作用对象一条**四槽**记录 · 见证点 · 第三槽回写**实际用到的窗口** | 不给总判断 · 不判"整体合格" · 不抽样 | 判不了 + 未覆盖清单 | `m1-*` / `app-*` |
| **出信封** | 固定 13 键 · 出处(哈希)· 事件流只追加 | —— | —— | `provenance-*` / `state-*` |

### 3.4 ④ 边界在哪 —— 三个必须知道的"延迟/降级"

| 机制 | 代价 | 用例 |
|---|---|---|
| **作用域步初冻结** | 步内的拓扑变化**下一步**才生效 | `runtime-scope-frozen-within-step` / `runtime-topology-change-next-step` |
| **步长请求是上限,不是命令** | 外部请求的区间没盖住本步 ⇒ **拒绝并说明理由** | `runtime-step-request-refused-with-reason` / `runtime-step-request-is-upper-bound` |
| **预算耗尽 ⇒ 判不了** | 截断**不是**"跑完没通过" | `m1-budget-exhausted-unknown` / `m2-budget-exhausted-items-are-unjudged` |

---

## §4 对外的全部接口(全集)

### 4.1 请求 —— 11 个字段

出自 [`../conformance/envelope.md`](../conformance/envelope.md) §2。

| 字段 | 必填 | 语义 |
|---|---|---|
| `space_id` | ⬜ | 空间身份(缺省 `"space"`);进出处 |
| `fixtures` | ⬜ | 夹具扩展库名(本轮只有 `"conf-v1"`);缺省 = `conf-v1` |
| `definition` | ✅ | 五段定义 |
| `steps` | ⬜ | 推进一步的次数(缺省 0) |
| `dt` | ⬜ | 调用方的步长请求上限 |
| `params` | ⬜ | **装载期参数覆盖**:`{"<量名>@<归属模式>:<作用对象标识>": 值}` ⇒ 套到**属性值**上 ⇒ 一份新定义;同时进出处 |
| `external_slots` | ⬜ | 外部状态槽(**不属于空间**) |
| `judge` | ⬜ | `{"criterion": id, "targets": "all_pairs" \| "all_members" \| [ids]}` |
| `contacts` | ⬜ | `true` ⇒ 额外执行一次**求接触**(只读) |
| `variants` | ⬜ | **批量运行入口**;每个变体 = `{"id": …, "params": {…}}`;`id` **必须显式给** |
| `probes` | ⬜ | 要额外取出的探针(§4.5) |

**执行顺序**:装载 → 推进一步 ×`steps` → 求接触(若请求)→ 出判定(若请求)→ 出信封。
⇒ **判定在推进一步之后**;`steps: 0` 时判定读到的是初始状态。

### 4.2 信封 —— 顶层恒定 13 键

成功、装载期失败、运行期失败**都一样** ⇒ 跑测器可以无差别处理。

| # | 键 | 语义 |
|---|---|---|
| 1 | `envelope_version` | 信封契约版本(固定 `"1.0"`) |
| 2 | `status` | 运行状态四选一:`normal` / `budget` / `invalid` / `crash` |
| 3 | `exit_code` | 0 成立 · 1 不成立 · 2 非法定义 · 3 预算耗尽 · 4 崩溃 |
| 4 | `space_id` | 空间身份 |
| 5 | `time` | 当前时刻(秒) |
| 6 | `step` | 已推进的宏步数 |
| 7 | `error` | **装载期**的结构化错误(七字段);运行期错误在 `summary.failures` 里 |
| 8 | `records` | **判定记录**(四槽) |
| 9 | `summary` | 运行级摘要(三态计数 · 失败分类 · 预算 · 未覆盖条数 · 下一步提示) |
| 10 | `provenance` | 出处 |
| 11 | `events` | 事件流(只追加) |
| 12 | `execution_order` | `[{"function": id, "target": 作用对象标识}, …]` |
| 13 | `probes` | 探针 |

### 4.3 四槽 —— 判定记录**恰好**四槽(不许第五槽)

| 槽 | 内容 | 人话 |
|---|---|---|
| ① `conclusion` | `成立` / `不成立` / `判不了` | "没跑完"与"跑完没通过"分得开 |
| ② `witness` | 时刻 · 对象 · 量值 · 阈值 · 裕度(含是否触顶) · 量纲 | "凭什么这么说"的那一下 |
| ③ `dependency` | 用到的定义 · 参数 · 扩展身份 · **实际读到的数据窗口** | "这次站在什么上面" |
| ④ `uncovered` | 固定边界声明 + 没求值的判据 + 没满足的步长请求 + 未解析的接触事件 | **只准说"系统没做什么"** |

**三态**(精确字符串):`成立` / `不成立` / `判不了`。

**第四槽的四个清单**:`boundary` · `unevaluated_criteria` · `unsatisfied_step_requests` · `unresolved_contact_events`。
⇒ `unevaluated_criteria` 的例子:主线 B 细粒度那条跑完后,第四槽明写
`["airflow_ok", "thrust_ok"]` —— **"这次没判那两条"是可见的**(见 §8.1)。

### 4.4 退出码四态 + 失败分类三档

| 退出码 | 含义 | 什么时候 |
|---|---|---|
| **0** | 成立 | 跑完了,判据都成立 |
| **1** | 不成立 | 跑完了,但有对象不成立 |
| **2** | 非法定义 / 语义错误 | 定义有问题,或扩展**违约**(越权、谎报写入) |
| **3** | 预算耗尽 ⇒ **判不了** | 跑不完(步数 / 子步 / 时长) |
| **4** | 崩溃 | 扩展自己崩了 |

失败分类:`definition`(退出码 2)· `resource`(退出码 3)· `crash`(退出码 4)。

> **语义错误不伪装成资源失败**:"跑不完"(3) ≠ "跑完没通过"(1) ≠ "定义错了"(2)。
> 判据自身抛错 ⇒ 该条判 **"判不了"**、进程**正常退出**(退出码 2)⇒ `runtime-criterion-error-not-process-failure`;
> 扩展自身崩 ⇒ 退出码 **4** ⇒ `runtime-extension-crash`。

**结构化错误七个字段**(一个都不能少):`category` · `code` · `location` · `reason` · `witness` · `suggestion` · `detail`。

### 4.5 扩展 ABI —— 三种调用点

**一个入口函数,三种 `kind`**:

| `kind` | 名称 | 产出 |
|---|---|---|
| 1 | **函数**(function) | 写掩码 + 诊断 |
| 2 | **判据**(criterion) | `{"conclusion": …, "witness": {…}}` |
| 3 | **接触定义**(contact definition) | `{"contacts": [ … ]}` |

| 项 | 约定 |
|---|---|
| 调用粒度 | 一次调用处理**整个作用域目标集**(批处理是 ABI 的一部分) |
| 读槽 | 声明过的量直接拿切片(零成本);未声明的用能力通道要 ⇒ `UNDECLARED_READ` |
| 写槽 | 写完由内核**按写掩码核对**:"声明写 X 必须真写 X" ⇒ `WRITE_NOT_PERFORMED` |
| 错误通道 | 扩展返回非 0 ⇒ 内核映射成结构化错误 |
| 数值域 | 写出的每个值必须**有限**;写 NaN/Inf ⇒ **违约** ⇒ 那次写**不生效** + `NON_FINITE_VALUE`(退出码 2) |
| 版本 | ABI 版本不兼容 ⇒ 必须重编译(不猜、不兼容地跑) |

头文件:[`../kernel-rs/include/simspace_ext.h`](../kernel-rs/include/simspace_ext.h)。

### 4.6 部署形态

| 形态 | 状态 |
|---|---|
| 进程内 | 【已实现】—— 内置夹具库 `conf-v1` 就是这一档 |
| 进程间 | 【归外部】—— 同一套 ABI,装载与调用归调用方 |
| 跨机 | 【需 M5】—— 代理是**普通函数**;一致性只到**通信点**;**无事务性 / 无回滚 / 无跨机全局顺序** |

⇒ **扩展集是开放的**:行为库**不是**封闭词表(§11)。

### 4.7 探针(实现里有的那些)

| 探针 | 内容 | 用来验 |
|---|---|---|
| `state_records` | 分片记录(按量可寻址):`{owner, owner_kind, target_id, name, mode, value, dim, writer, keep}` | 逐量交换的前提 · 按归属键分片 |
| `state_shards` | `{"member_shards": n, "pair_shards": n}` | 成员级 / 成员对级**分开**分片 |
| `external_slots` | 外部状态槽字典 | 外部状态槽**不属于空间** |
| `continuation` | 续算上下文 | 续算的数据就位 |
| `graph` | 依赖图:`{writers, edges, layers, order}` | 模式级 DAG · 稳定序 |
| `graph_conflicts` | 冲突对 | 切分的**依据**(前提) |
| `contacts` | `{pairs, witnesses, unresolved, candidates, candidates_skipped}` | 接触集合 · 候选数 · 未解析 · **不静默别名** |
| `step_plan` | 最后一步的步长方案:`{macro_step, substep_size, substeps, refusals, order}` | 合并 · 拒绝 |
| `res_labels` | 排他资源标签 | 标签可装载 · **不带锁语义** |
| `definition_index` | 成员 / 属性索引 | 定义层结构 |
| `judgement_digest` | 判定的摘要(判定前后对比) | **判定不改状态** |
| `performance` | 每成员每步的纳秒实测 | ADR-0040 的预算(不放水) |
| `hot_loop` | **只量子步循环**的实测 | 把"每步固定开销"与"算法本身"**分开报** |
| `variant_hashes` | 每个变体的出处哈希 | 换参数 ⇒ 出处必不同 |
| `ledger` | **批量台账** | 逐项判定 + 未判到项 + 预算消耗 |

> ⚠ [`../conformance/envelope.md`](../conformance/envelope.md) §4 还列了一个 `load_time` 探针,
> **实现里没有**(请求它会得到 `unknown probe: load_time`)。见 §13。

---

## §5 怎么定义一个模型(五段,逐步)

> 五段是:**`members` → `functions` → `attributes` → `criteria` → `settings`**。
> 顶层**只允许**这五段(多一个 ⇒ `load-unknown-top-level-section`);
> **段内字段是开放的**。
> `settings` **必填**(缺了 ⇒ `load-missing-settings-section`);其余四段缺了 ⇒ 降级为空列表。

### 5.1 `members` —— 空间里有哪些东西

| 问 | 答 |
|---|---|
| **① 这是什么** | 空间里的**占据者**:身份 + 位姿 + 自己的变量表 + "我接受哪些环境假设"的声明 |
| **② 怎么定义** | `members[]`:`id` · `pose`(**必填**)· `env_accept` · `groups` · `bounds`(自报包围信息)· `vars`(成员变量表)· `attrs`(成员内属性) |
| **③ 框架做了什么** | 建索引 · 校验身份唯一 · 校验位姿在 · 校验接受的环境假设**已声明** · 校验变量**有唯一写者** · 校验属性**无写者** |
| **④ 边界在哪** | 它**不携带行为**(行为在 `functions`);它**不是**"刚体 / 软体 / 原子"这种类型 —— 没有这类词(`groups` 只是**分组标记**) |

**常见写错 → 系统怎么表现**:

| 写错 | 系统表现 | 用例 |
|---|---|---|
| 忘了 `pose` | 装载期 `MISSING_FIELD` | `load-member-without-pose` |
| `id` 重名 | 装载期 `DUPLICATE_NAME` | `load-duplicate-member-id` |
| 接受了没声明的环境假设 | 装载期 `UNKNOWN_ENV_ASSUMPTION` | `load-unknown-env-assumption` |
| 成员变量**没有写者** | 装载期 `NO_WRITER` | `load-no-writer` |
| 成员对量**声明了两次** | 装载期 `DUPLICATE_QUANTITY` | `load-duplicate-pair-quantity` |
| 成员对**没给外部标识** | 装载期 `MISSING_TARGET_ID` | `load-pair-without-external-id` |

### 5.2 `functions` —— 谁在每一步改变什么

| 问 | 答 |
|---|---|
| **① 这是什么** | 按步被调用、**改变状态**的过程 |
| **② 怎么定义** | `functions[]`:`id` · `impl`(哪段外部程序)· `scope`(`kind` + `predicate`)· `reads` · `writes` · `time_scope` · `step_req` · `failure_policy` · `res`(排他资源标签) |
| **③ 框架做了什么** | 读你的**读写集**建**模式级依赖图** ⇒ 定序(写者在前)· 同层按名字稳定排 · **作用域步初冻结** · 逐子步调用 · **写侧对账** · 数值域检查 · 记执行顺序 |
| **④ 边界在哪** | 它**不改判定**(那是判据的事)· 它**不决定步长**(步长请求是上限,不是命令)· 它**不能写属性** |

**常见写错 → 系统怎么表现**:

| 写错 | 系统表现 | 用例 |
|---|---|---|
| 读写集**没声明**全 | 装载期 `UNDECLARED_READ` / `UNDECLARED_WRITE` | `load-undeclared-read` / `load-undeclared-write` |
| 谓词读了没声明的量 | 装载期 `PREDICATE_READ_NOT_DECLARED` | `load-predicate-read-not-declared` |
| 谓词读的归属模式与作用域类别不符 | 装载期 `PREDICATE_MODE_MISMATCH` | `load-predicate-mode-mismatch` |
| **member 作用域的函数读 pair 级的量**(跨归属模式读) | 装载期 `FUNCTION_READ_MODE_MISMATCH`(**不许静默读成 0**) | `load-function-read-mode-mismatch` |
| 文本槽"两片布局"里**某个成员没有**那个文本属性 | **保持位置**(不压缩)⇒ 扩展读到**"不匹配"**,**不会**读到别人的值 | `app-text-slot-two-slice-position` |
| 公式的**量纲算不通**(输入/输出量纲不相容) | **装载期** `DIMENSION_MISMATCH`(不是运行期才炸) | `app-formula-material-laws` · `conformance/fixtures.md` §8.3 |
| 两个函数读写集**成环** | 装载期 `DEPENDENCY_CYCLE`(语义错误,**不**伪装成资源失败) | `load-dependency-cycle` |
| 同层两个行为读写集相交 | 装载期 `LAYER_CONFLICT` | `load-layer-conflict` |
| 一个量两个写者 | 装载期 `DUPLICATE_WRITER` | `load-duplicate-writer` |
| 声明写属性 | 装载期 `ATTRIBUTE_WRITE` | `load-attribute-write` |
| 装载期扩展**没注册** | 装载期 `EXTENSION_NOT_REGISTERED`(不是跑到运行期才"判不了") | `load-extension-not-registered` |
| 步长请求的区间没盖住本步 | **拒绝并写明理由**(进 `degradations` 与第四槽) | `runtime-step-request-refused-with-reason` |
| 子步数超预算 | **拒绝并写明理由** | `runtime-substep-budget-refusal-visible` |

### 5.3 `attributes` —— 不变的描述量

| 问 | 答 |
|---|---|
| **① 这是什么** | 只读的描述:材料 / 尺寸 / 参数 / 几何 / 分组标记 / 公差 |
| **② 怎么定义** | `attributes[]`:`name` · `owner`(成员 **或** 成员对 + `id`)· `dim` · `value` · `source`(**出处**:它是谁写的) |
| **③ 框架做了什么** | 索引 · 校验归属键存在 · 校验**无写者**(属性只读)· 把 `source` 记进出处 |
| **④ 边界在哪** | 它**不能被运行期改** —— 运行期要变的量必须是**成员变量**且**写者唯一**;装载期**覆盖**也只改属性值(`m2-override-not-attribute` 挡住覆盖成员变量) |

### 5.4 `criteria` —— 系统要回答的问题

| 问 | 答 |
|---|---|
| **① 这是什么** | 按需被调用、**不改状态**、产出**三态**结论与**见证点**的过程 |
| **② 怎么定义** | `criteria[]`:`id` · `impl` · `reads` · `window`(`final` / `full` / `interval`)· `agg`(`last` / `max` / `min` / `mean` / `percentile`)· `params` |
| **③ 框架做了什么** | 逐**作用对象**调一次判据(视图**绑在**那一个对象上)· 把**实际用到的窗口**回写进第三槽 · 把没求值的判据列进第四槽 |
| **④ 边界在哪** | 它**只判一个作用对象** —— 想聚合 ⇒ 会被 `CROSS_TARGET_READ` 挡住(`m1-aggregating-criterion-rejected`);聚合**归调用方**(`m2-ledger-has-no-aggregate-verdict`) |

**取法是定义层的选择,不是求值器的隐含行为** —— 同一份状态,`final` 与 `full` 给不同结论:
`app-temporal-criterion-final` vs `app-temporal-criterion-worst`。

### 5.5 `settings` —— 时间、预算、记录策略

| 问 | 答 |
|---|---|
| **① 这是什么** | 空间级的时间轴、预算、记录策略、接触定义、坐标系与环境假设 |
| **② 怎么定义** | `frame` · `env_assumptions` · `step_requests` · `budget` · `record_policy` · `read_ledger` · `seed` · `parallel` · `contact` · `load_time` |
| **③ 框架做了什么** | 合并步长请求 ⇒ 宏步/子步方案 · 拒绝超预算的细分 · 按策略采快照 · 按接触定义求接触 |
| **④ 边界在哪** | `budget` / `record_policy` / `read_ledger` **不许有默认值**(U-4 / U-5 未决)—— 缺任一个 ⇒ `MISSING_FIELD`;`contact` 必须声明它读哪些量 ⇒ `contact-must-declare-reads` |

---

## §6 怎么定义行为(外部程序那一半)

### 6.1 ① 这是什么 —— 函数 = 外部程序

| 问 | 答 |
|---|---|
| **① 这是什么** | 物理上"某个过程在某个作用对象上发生" |
| **② 怎么定义** | `functions[].impl = { id, version }` —— **指向一段外部程序**;你声明它的作用域与读写集,程序负责算 |
| **③ 框架做了什么** | 装载期把它挂进依赖图 · 运行期按拓扑序调用 · **对账**它写了什么 · 把它的身份(id/version)记进**出处** |
| **④ 边界在哪** | 它**拿不到**没声明的量(能力式供给)· 它**不能**碰别的作用对象 · 它**不能**写属性 · 它**不能**写非有限值 |

### 6.2 ② 怎么定义 —— 一次调用处理整个作用域目标集

ABI 的粒度是**一次调用处理整个作用域目标集**(不是逐目标调用):
读槽拿到的是"目标数 × 宽度"的一片。

| 作用域类别 | 归属模式相同的量 | 归属模式不同的量 |
|---|---|---|
| `member` | 每个目标一个值 | 成员对级的量**拿不到** |
| `pair` | 每个目标一个值 | **成员级**的量 ⇒ **两片**:先所有目标的第一个成员,再所有目标的第二个成员 |

### 6.3 ③ 框架做了什么 —— 写侧对账

| 扩展做的事 | 系统的表现 | 用例 |
|---|---|---|
| 声明写 X 却**没写** X | `WRITE_NOT_PERFORMED`(退出码 2) | `runtime-write-not-performed` |
| 声明读 X 却**既不取值也不找槽** | `READ_NOT_PERFORMED`(退出码 2) | `runtime-read-not-performed` |
| 写了**没声明**的量 | `UNDECLARED_WRITE` | `runtime-undeclared-write` |
| 写了**不属于本次作用域**的量 | `CROSS_TARGET_WRITE` | `runtime-cross-target-write` |
| 写了**不属于该归属键**的量 | `QUANTITY_NOT_OWNED` | `runtime-write-to-wrong-owner` |
| 读**没声明**的量 | `UNDECLARED_READ` | `runtime-capability-undeclared-read` |
| 读**别的作用对象**的量 | `CROSS_TARGET_READ` | `runtime-capability-cross-target-read` |

> **写侧对账的另一半是"读也要声明"** —— 装载期就把读集缺漏挡住(`load-undeclared-read`)。

### 6.4 ③ 框架做了什么 —— 数值域(ADR-0041)

| 情形 | 系统的表现 | 用例 |
|---|---|---|
| 扩展写出 NaN / ±Inf | **违约** ⇒ 那次写**不生效** + `NON_FINITE_VALUE`(退出码 2) | `runtime-non-finite-write-rejected` |
| 判据窗口里**本来就有**坏值 | 结论落 **判不了**(**不是"不成立"**)⇒ `NON_FINITE_HISTORY` | `runtime-non-finite-not-swallowed-by-aggregate` |
| 判据**返回**坏值(裸 `NaN` 不是合法 JSON) | 内核**拒收** ⇒ `NON_FINITE_RESULT`;**信封仍然是合法 JSON** | `runtime-envelope-is-always-valid-json` |

> 内核**不会**把 NaN 悄悄换成 0 —— 要么拒收,要么报错。

### 6.5 ④ 边界在哪 —— 能力式供给与非局部的两条变通

**扩展在一次调用里只拿得到当前作用对象的量** ⇒ "5 mm 影响半径"这类需求**有两条变通**
(完整写法见 [`USAGE.md` §8](./USAGE.md)):

| 配方 | 怎么做 | 代价 | 状态 |
|---|---|---|---|
| **① 装载期落成声明的关系对** | 外部生成器算出邻居 ⇒ 声明成成员对级量 | 关系集**装载期定死** ⇒ 运动中的接触**延迟一步**;规模 O(N·k) | 【已实现】—— **用例 `app-radiator-neighbor-heat`**(三块邻座芯 + 两个声明的邻居对 ⇒ 逐对互热 + 逐对历史) |
| **② 扩展在一次调用里做全局计算** | 一次调用处理整个作用域目标集 ⇒ 自己算全局量 | **并行度降为 1**;几何**不进 ABI**(得先把坐标复制成状态量) | 【配方】—— **本轮不做**:它把并行度压到 1 ⇒ **M3 的考题**(不是遗漏) |

**为什么没有第三条路**:归属键只有两种;"邻域"不是其中一种 ⇒ 必须先写 ADR
(`design/expression-matrix.md` §3 的 ADR 候选 1,**已否决**)⇒ **【不支持】"邻域"作为归属键**。

⇒ **配方① 从"写得出来"变成"跑过了"**:主线 B 的**变体三**(`app-radiator-neighbor-heat`)
把"附近"落成**声明的关系对**,影响落在成员对上 ⇒ **逐对一条四槽记录** + **逐对一份累计**。
详见 §8.3 的变体三。

⇒ **配方② 仍然是【配方】** —— 它的代价是**结构性的**(并行度 1 · 几何不进 ABI),
而且**"切成 N 单元后台账逐行相同"这条承诺要重新核** ⇒ 属于 **M3** 的范围。
**不要**把"两条变通都写出来了"说成"非局部已完全支持"。

### 6.6 怎么接进来 —— 三个层次

| 层次 | 做什么 | 状态 |
|---|---|---|
| **加一个行为** | 写一段外部程序 ⇒ 在夹具库登记(id / 版本 / 读集 / 写集 / 语义 / **精确数值**)⇒ 定义引用它 | 【已实现】—— **不需要改框架** |
| **换语言** | 任何能说 C ABI 的语言 | 【归外部】 |
| **换部署形态** | 进程内 → 进程间 → 跨机 | 【归外部】/【需 M5】 |

⇒ 具体怎么登记见 [`../conformance/fixtures.md`](../conformance/fixtures.md)(**规格的一部分,不是测试的私货**)。
本轮新登记的五个:`conf.fan_curve` · `conf.channel` · `conf.air_flow` · `conf.fan_force` · `conf.min_criterion`。
**非局部落成轮**又登记一个:`conf.cross_heat`(邻座互热 · 规格见 fixtures.md §7.8 · 用法见 §8.6)。

---

## §7 主线 A:拼接装配件(走到底)

> **用户的话**:"我设计一个**拼接装配件**:不但要把装配图画出来,还要能在系统里**用函数的方式**让它们**确保吻合**、
> **把摩擦**什么的**拼到一起**,该接触的都接触了,同时有**受力**、有**摩擦**。"

这条主线的用例:**`app-assembly-bolted-plates`**(跑过)· 加上 M-1 竖切那 6 条
(`m1-20-faces-20-records` 等)与复用同一套行为库的三脚架两条。

### 7.1 ① 我要造的东西是什么(对象 · 关系 · 状态 · 属性 · 环境)

| 物理上的东西 | 在系统里 | 归属键 | 谁写 |
|---|---|---|---|
| 板 | 成员 `plate_01` … `plate_20` | 成员 | — |
| 栓 | 成员 `bolt_01` … `bolt_20` | 成员 | — |
| **接触面**(板 ↔ 栓) | **成员对** | **成员对** + 外部标识 `face_01` … `face_20` | — |
| 缝隙 `gap` | 成员变量 | 成员对 | `asm.preload` |
| 预紧力 `preload_force` | 成员变量 | 成员对 | `asm.preload` |
| 接触状态 `contact_state` | 成员变量 | 成员对 | `asm.contact_eval` |
| 接触面积 `contact_area` | 成员变量 | 成员对 | `asm.contact_eval` |
| 法向力 `normal_force` | 成员变量 | 成员对 | `asm.contact_eval` |
| 摩擦系数 `friction_coeff` | 成员变量 | 成员对 | `asm.friction` |
| **累计滑移** `slip` | 成员变量 | **成员对** | `asm.friction` |
| 就位微移 `seat_shift` | 成员变量 | 成员 | `asm.seat_shift` |
| 刚度 `stiffness` · 角色 `part_role` | **属性**(只读) | 成员 | 你(CAD 来源) |
| 名义间隙 `nominal_gap` · 公差 `tolerance` · 接触限 `contact_limit` · 目标摩擦 `target_friction` · 材料 `material` | **属性**(只读) | 成员对 | 你 |
| 环境假设 | `inertial`(牛顿惯性系) | 空间级 | 你 |

> **关键**:装配语义(**基准 / 公差链 / 过盈顺序**)在**外部**;系统里只有"名义间隙 + 公差"的最简模型。
> 换真实模型 = 换扩展,**系统不会因此获得"装配"这个概念**。

### 7.2 ② 行为怎么定义(函数链)

| 序 | 函数 | 作用域 | 读什么 | 写什么 | **为什么是这个顺序** |
|---|---|---|---|---|---|
| 1 | `seat_shift` | 成员 | `stiffness@member` | `seat_shift@member` | 先算出"零件坐进去多少" |
| 2 | `preload` | 成员对 | `nominal_gap@pair` · `stiffness@member` · `seat_shift@member` · `part_role@member` | `gap@pair` · `preload_force@pair` | 有了就位量才谈得上预紧 |
| 3 | `contact_eval` | 成员对 | `gap@pair` · `preload_force@pair` · `contact_limit@pair` | `contact_state@pair` · `contact_area@pair` · `normal_force@pair` | 有缝隙才有"接触没接触" |
| 4 | `friction` | 成员对 | `contact_state@pair` · `target_friction@pair` · `slip@pair` | `friction_coeff@pair` · `slip@pair` | **只有接触了才有摩擦** |

> ⚠ **这个顺序不是你写的,是框架算的**:依赖图按**读写集**(模式级)定序,
> 写者在前、读者在后;同层按**函数名**稳定排 ⇒ 两次运行顺序一样
> (`m1-execution-order-follows-dependency` / `m1-two-runs-same-execution-order` / `same-layer-sorted-by-name`)。
> 跑一次看到的执行顺序(`app-assembly-bolted-plates` 的 `execution_order`):
> `seat_shift → preload → contact_eval → friction`。

### 7.3 ③ 怎么判"吻合"(接触集合 → 逐面判据 → 三态 + 见证点)

**两层**:

1. **求接触**(可选,`contacts: true`):内核用成员**自报**的 `bounds` 做**候选筛选**,
   再调外部接触定义(`asm.contact`)拿到接触点集合;**未解析**的接触事件进第四槽
   (`contact-returns-a-set` / `contact-unresolved-event-recorded` / `contact-self-reported-bounds-filter`)。
2. **出判定**:判据 `gap_within_tolerance` **逐面**判一次 ⇒ 20 个面 = **20 条记录**。

**怎么读一条记录**(主线 A 的见证点,逐字取自跑出来的信封):

```jsonc
{
  "conclusion": "成立",
  "witness": {
    "time": 0.2, "target": "face_01",
    "quantity": "gap", "mode": "pair",
    "value": 1e-07,          // 实际缝隙
    "threshold": 0.0005,     // 公差
    "margin": 0.0004999000000000001,   // 裕度 = 阈值 - 实际
    "margin_saturated": false,
    "dimension": "m"
  },
  "dependency": {
    "definition": "gap_within_tolerance",
    "parameters": { "threshold": { "value": 0.0005, "dim": "m" } },
    "extension": { "id": "asm.gap_criterion", "version": "1.0" },
    "window": { "gap@pair": { "mode": "pair",
                              "entries": [ { "time": 0.2, "value": 1e-07 } ],
                              "count": 1 } }     // ← 第三槽回写**实际用到的窗口**
  },
  "uncovered": {
    "boundary": [ …6 条固定边界声明… ],
    "unevaluated_criteria": [ "friction_within_design" ],  // ← 本次没判的那条
    "unsatisfied_step_requests": [],
    "unresolved_contact_events": []
  }
}
```

### 7.4 ④ 跑一次会看到什么 —— "接触了 + 有受力 + 有摩擦"逐面可见

**判定记录**:`records` = 20 条(20 个面),每条一个作用对象(`face_01` … `face_20`),
`conclusion` 全是 `成立`(公差 0.0005 m,实际 1e-07 m)。

**状态记录**(`state_records` 探针)—— **这才是"接触了 + 有受力 + 有摩擦"的逐面证据**:

| 量 | 归属键 | face_01 的值 | 意思 |
|---|---|---|---|
| `contact_state` | 成员对 | `1.0` | **接触了** |
| `contact_area` | 成员对 | `0.000314` m² | 接触面积 |
| `normal_force` | 成员对 | `0.09999999999999999` N | **有受力**(法向) |
| `preload_force` | 成员对 | `0.09999999999999999` N | 预紧力 |
| `friction_coeff` | 成员对 | `0.3` | **有摩擦**(接触才有) |
| `slip` | 成员对 | `2.0000000000000005e-05` m | **累计滑移**(记忆型) |
| `gap` | 成员对 | `1e-07` m | 缝隙 |
| `seat_shift` | 成员 | `1e-07` m | 就位微移(成员级) |

⇒ 每一行的 `owner_kind` 都是 `pair`(除 `seat_shift`),`target_id` 是 `face_01`
⇒ **"状态归属 = 成员对"是逐面可见的**,不是推断出来的。

### 7.5 ⑤ 覆盖什么、不覆盖什么

| 覆盖 / 不覆盖 | 状态 | 出处 |
|---|---|---|
| **准静态接触集合**:能不能接触、接触面多宽、法向力多大 | 【已实现】 | `contact-returns-a-set` · `app-assembly-bolted-plates` |
| **摩擦是记忆型的**:累计滑移落在成员对上,跨步累积 | 【已实现】 | `app-friction-memory-relation-state` |
| **装配语义**(基准 / 公差链 / 过盈顺序) | 【归外部】 | 换扩展即可;系统**零支持** |
| **"整体合格"**(20 个面压成一个结论) | 【不支持】——系统**只给原子事实** | 聚合归调用方 · `m2-ledger-has-no-aggregate-verdict` |
| **冲击 / 互补接触求解** | 【不支持】 | `design/handbook.md` §6.3(三条里**唯一会主动骗人**的) |
| **CAD 几何错了** | 【不支持】——系统只记出处,不核验第三方几何 | 第四槽固定边界声明 |
| **关系消失 / 重连** | 【已实现】——但有**一步延迟** | `app-reconnect-relation-reappears` · `runtime-topology-change-next-step` |

### 7.6 ⑥ 这条主线覆盖的用例(逐条)

| 用例 id | 它在这条主线里钉住了什么 |
|---|---|
| `app-assembly-bolted-plates` | **主线本身**:20 条记录 + 逐面接触/受力/摩擦 + 归属键 = 成员对 |
| `m1-20-faces-20-records` | 20 个面 ⇒ **恰好 20 条**四槽记录(不多不少) |
| `m1-bad-face-only-one-record` | 一个面超差 ⇒ **只有那 1 条**不成立 |
| `m1-two-faces-only-one-clamped` | 两个面里只夹住一个 ⇒ 只报那一个 |
| `m1-aggregating-criterion-rejected` | 想把 20 个面压成一个数 ⇒ **能力式供给挡住** |
| `m1-two-criteria-record-count` | 记录条数 = **判据数 × 作用对象数** |
| `m1-budget-exhausted-unknown` | 预算耗尽 ⇒ **判不了**,不是"没通过" |
| `m1-products-events-snapshot-provenance` | 一次运行产出**事件流 / 快照 / 出处 / 摘要** |
| `m1-execution-order-follows-dependency` | 执行顺序由**读写集**决定 |
| `m1-two-runs-same-execution-order` | 两次跑**顺序逐项相同** |
| `same-layer-sorted-by-name` | 同层按**名字**排序 ⇒ 顺序可复核 |
| `app-tripod-legs-on-ground` | **复用同一套行为库**,只换定义 JSON(拓扑:匹配 → 星形) |
| `app-tripod-one-bad-leg` | 三条腿里一条没坐实 ⇒ **只有那 1 条**不成立 |
| `app-friction-memory-relation-state` | 累计滑移是**关系级**状态(归属键 = 成员对) |
| `app-friction-memory-sweep` | 关系级历史 **× 批量**(台账逐副逐变体) |
| `app-reconnect-relation-reappears` | 关系**消失之后又重新出现**(运行期事实) |
| `contact-returns-a-set` | 接触定义返回**集合**(不是成对布尔) |
| `contact-self-reported-bounds-filter` | 候选筛选用**自报**包围信息 |
| `contact-unresolved-event-recorded` | 未解析的接触事件进**第四槽** |
| `contact-undeclared-pair-candidate-not-aliased` | 几何上像候选、但**没声明**的对**不进候选** |
| `contact-does-not-write-state` | **求接触不改状态** |
| `contact-must-declare-reads` | 接触定义**必须声明**它读哪些量 |
| `state-pair-level-in-own-shard` | 成员对级的量**单独分片** |
| `state-records-addressable-per-quantity` | 分片记录**按量可寻址** |
| `state-sharded-by-owner` | 状态**按归属键分片** |
| `runtime-write-to-wrong-owner` | 成员对作用域里写**成员级**量 ⇒ 归属键对不上 |
| `runtime-capability-cross-target-read` | 扩展/判据读**别的作用对象**的量 ⇒ 挡住 |
| `runtime-write-not-performed` | 声明写 X 却没写 ⇒ 写侧对账报错 |
| `runtime-undeclared-write` | 写没声明的量 ⇒ 挡住 |
| `runtime-cross-target-write` | 写不属于本次作用域的量 ⇒ 挡住 |
| `load-duplicate-pair-quantity` | 成员对量声明两次 ⇒ 装载期挡住 |
| `load-pair-without-external-id` | 成员对**没给外部标识** ⇒ 装载期挡住 |

---

## §8 主线 B:散热器 + 风扇(**三变体**对照)

> **用户的话**:"再比如拼一个符合需求的**散热器**,里面还有**风扇**:一种逻辑是把**风扇结构**与**流体结构**都建出来,
> 用函数抽取风力、模拟流体状态;另一种是**不仿真风扇**,把风扇作为**一个整体**装进去,空气流体也**粗略抽象**一下 ——
> 这种逻辑的重点不是流体本身,而是**装配件的功能**与**通道上的逻辑**。"

**三个变体各自演示一个维度**:

| 变体 | 演示的**那一个维度** | 用例 |
|---|---|---|
| **变体一(细)** | **流场**(风扇结构 + 空气的一维平流) | `app-radiator-fan-fine` |
| **变体二(粗)** | **整体抽象**(风扇当一个成员 · 风道当一对成员) | `app-radiator-fan-lumped` |
| **变体三** | **非局部**(多块芯之间的相互影响) | `app-radiator-neighbor-heat` |

⇒ 三个变体**不重复**:变体一/二讲"**一件东西内部**",变体三讲"**几件东西之间**"。

### 8.0 先划清:这件事上框架管什么、不管什么

| 框架管 | 框架不管 |
|---|---|
| 作用对象的集合与作用域(风扇 / 芯 / 风道这一对) | 风机的真实特性曲线(那是 `conf.fan_curve` 这个**外部程序**) |
| 函数链的**顺序**(由读写集定序) | 流场的连续性(**连续是外部函数的主张**,系统不核验) |
| 每个量的**归属**(成员级 / 成员对级) | 流场的分辨率(由成员定义承担) |
| 逐作用对象一条**四槽**判定记录 | "整体散热够不够"这种**总判断**(聚合归调用方) |
| 数值域(不许 NaN 悄悄混过去) | 风扇曲线 × 风道阻力的**代数平衡点**(子步 ≠ 迭代,见 §8.4) |

### 8.1 变体一(细):风扇结构 + 空气流场

**用例:`app-radiator-fan-fine`**(跑过)。

| 层次 | 具体 |
|---|---|
| **对象** | 成员 `fan_01`(风扇结构)· 成员 `core_01`(芯);**成员对** `air_path_01 = (fan_01, core_01)`(风道) |
| **状态** | 成员级:`fan_flow`(m³/s)· `fan_dp`(Pa);成员对级:`path_dp`(Pa)· `path_flow`(m³/s)· `v`(m/s)· `temp_rise`(K)· `blade_load`(N) |
| **属性(只读)** | 成员属性 3 个:`rpm`(s⁻¹)· `part_role` ×2;成员对属性 9 个:`channel_R`(Pa·s/m³)· `path_area`(m²)· `path_length`(m)· `air_dt`(s)· `core_heat`(W)· `rho`(kg/m³)· `cp`(J/(kg·K))· `cd`· `blade_area`(m²) |
| **函数链** | `fan_curve`(成员)→ `channel`(成员对)→ `air_flow`(成员对)→ `fan_force`(成员对) |
| **判定** | `temp_rise_ok`(温升 ≤ 2.0 K)· `airflow_ok`(风量 ≥ 0.25 m³/s)· `thrust_ok`(推力 ≤ 20 N) |

**跑一次会看到什么**(逐字取自快照):

| 见证点 | 值 | 意思 |
|---|---|---|
| `quantity` | `temp_rise` | 本次判的是温升 |
| `value` | `1.1055831951354314` K | 100 个子步后的温升 |
| `threshold` | `2.0` K | 限值 |
| `margin` | `0.8944168048645686` K | 余量 |
| 第四槽 `unevaluated_criteria` | `["airflow_ok", "thrust_ok"]` | **这次没判的那两条**,明写出来 |

**状态记录里同时看得见**(这正是"细粒度"的含义):

| 量 | 值 | 算式 |
|---|---|---|
| `fan_flow@fan_01` | `0.3` m³/s | `k_curve × rpm` = 0.01 × 30 |
| `fan_dp@fan_01` | `18.0` Pa | `k_fan × rpm²` = 0.02 × 900 |
| `path_flow@core_01+fan_01` | `0.3` m³/s | `path_dp / channel_R` = 18 / 60 |
| `path_dp@core_01+fan_01` | `18.0` Pa | 风道压降 |
| `v@core_01+fan_01` | `14.91119206169499` m/s | 一维平流:`v ← v + dt(v_up − v)/L` |
| `temp_rise@core_01+fan_01` | `1.1055831951354314` K | 热平衡:`dT/dt = Q/(ρ·flow·cp)` |
| `blade_load@core_01+fan_01` | `16.008742706454406` N | 抽力:`F = C_d·ρ·A·v²` |

**这些数字"物理上说得通"吗**:
30 rev/s(= 1800 rpm)的风机 ⇒ 风量 0.30 m³/s、压升 18 Pa;
风道阻力 60 Pa·s/m³ ⇒ 恰好也过 0.30 m³/s(**1800 rpm 正好是联立平衡点**);
0.02 m² 的截面 ⇒ 平均风速 15 m/s;芯排 400 W、质量流 0.36 kg/s ⇒ 温升 1.11 K;
15 m/s 打在 0.05 m² 叶面上、`C_d` = 1.2 ⇒ 推力 16 N。量级都站得住。

### 8.2 变体二(粗):风扇 = 整体,风道 = 一对成员

**用例:`app-radiator-fan-lumped`**(跑过)。

| 层次 | 变体一(细) | 变体二(粗) |
|---|---|---|
| **成员** | `fan_01` · `core_01` | `fan_01` · `core_01`(同) |
| **成员对** | `air_path_01`(风道) | `air_path_01`(同) |
| **成员级状态** | `fan_flow` · `fan_dp` | 同 |
| **成员对级状态** | `path_dp` · `path_flow` · **`v`** · **`temp_rise`** · **`blade_load`** | `path_dp` · `path_flow`(**没有流场**) |
| **属性** | 成员 3 + 成员对 **9**(含流场参数) | 成员 3 + 成员对 **1**(`channel_R`) |
| **函数链** | 4 个:`fan_curve → channel → air_flow → fan_force` | **2 个**:`fan_curve → channel` |
| **判定** | 3 条 | **1 条**:`airflow_ok`(总风量达标) |
| **步数** | 10 步 × 10 子步 = 100 子步 | **1 步** |

**跑一次会看到什么**:见证点 `quantity = path_flow`、`value = 0.3`、`threshold = 0.25`、
`margin = 0.04999999999999999` ⇒ **成立**;退出码 `0`。

> ⚠ **"总风量达标"是下限判定**(`value ≥ threshold`),而 `conf.criterion` / `asm.gap_criterion`
> 的比较方向是**上限**(`value ≤ threshold`)⇒ 本轮为此**新登记了一个下限判据**
> `conf.min_criterion`(规格见 [`../conformance/fixtures.md`](../conformance/fixtures.md) §7.5)。
> **框架仍然一行没改** —— 这正是"判据是外部程序"的用处(§6.6)。

### 8.3 三变体对照表

| 维度 | 变体一(细) | 变体二(粗) | 变体三(非局部) | 怎么选 |
|---|---|---|---|---|
| **对象数** | 2 成员 + 1 成员对 | 2 成员 + 1 成员对 | **3 成员 + 2 成员对** | 要不要看**几件东西之间**的影响 |
| **状态量** | 2 成员级 + 5 成员对级 | 2 成员级 + 2 成员对级 | **0 成员级 + 2 成员对级**(每对两份) | 要不要看**流场内部**(风速/温升) |
| **函数链** | 4 个 | 2 个 | **1 个**(`cross_heat`) | 行为多 ⇒ 依赖图层数多 ⇒ 顺序更绕 |
| **证据细度** | 逐量的流场 + 推力 + 温升 | 只有总风量与压降 | **逐对**的互热幅度 + **逐对**的累计 | 要**解释为什么凉** vs 只关心**凉不凉** vs 只关心**互相烤着多少** |
| **步数 / 成本** | 10 步 × 10 子步 = 400 次扩展调用 | 1 步 = 2 次扩展调用 | 3 步 = 6 次扩展调用 | 细粒度贵一个量级 |
| **声明量** | 12 个属性 | 1 个属性 | **5 个属性**(3 个成员属性 `core_temp` + 2 个成员对属性 `coupling`) | 维护成本 |
| **声明数**(O(N·k)) | 1 个成员对(风道) | 1 个成员对(风道) | **2 个成员对(邻居关系)** —— 1 芯 = 0 对 · **3 芯链 = 2 对** · 3 芯全连通 = 3 对 · **N 芯链 = N−1 对** | 邻居多不多 ⇒ 声明就多不多 |
| **代价** | "连续性是外部声明"这个**必须自己承担的信任** | 看不到流场内部 | **关系集静态** ⇒ 运动中的接触**延迟一步**(本用例**没有证明**这一条) | —— |
| **声明者** | 细粒度要**声明"流场是连续的"** —— 而**系统不核验** | 粗粒度不需要这个声明 | 要**声明"谁和谁相邻"** —— 而**系统不核验**(那是装载期给定的) | 拿不准连续性 ⇒ 粗粒度更诚实;拿不准邻接 ⇒ 先在外部算 |
| **矩阵行号** | N-1(场作为空间对象)= **行 44**;N-2(真正的连续场)= **行 45** | 同上 | **B-5(非局部)= 行 9** · N-4 = **行 47** | [`design/expression-matrix.md`](./design/expression-matrix.md) §1 |

> ⇒ **本手册不替你选**。三个变体的**代价**都写在上面:细粒度给你流场证据,也给你
> "连续性是外部声明"这个**必须自己承担的信任**(第四槽会明写"系统不核验连续性");
> 变体三给你"**逐对**有身份、可留历史、可逐对判",也把"邻居关系**装载期定死**"
> 这个代价一起给了你。

### 8.4 共同边界

| 边界 | 状态 | 撞上时的表现 | 出处 |
|---|---|---|---|
| **连续场归外部** | 【归外部】 | "连续"是**外部函数的主张**;主张的身份进**依赖槽**,系统未核验的部分进**未覆盖槽** | N-2(行 45)· `design/handbook.md` §4.5 |
| **非局部只能走两条变通** | ① 【已实现】· ② 【配方】 | ① **装载期把邻居落成声明的关系对** ⇒ 用例 `app-radiator-neighbor-heat`(逐对一条记录 + 逐对一份累计);② **一次调用内做全局计算** ⇒ **并行度降为 1** ⇒ 仍是**配方**(M3 的考题) | B-5(行 9)· `USAGE.md` §8 · §6.5 |
| **关系集静态 ⇒ 延迟一步** | 【已实现】(**代价**) | 邻居关系是**定义**里的一对成员,**不是运行期事实** ⇒ 运动中的接触**延迟一步**才生效。⚠ **本用例没有证明这一条**(内核里没有运动)—— 与 `app-reconnect-relation-reappears`(**运行期关系**)对照读 | N-3(行 46)· `runtime-topology-change-next-step` |
| **代数平衡点不是时间子步** | 【不支持】(框架不做) | 框架**没有代数迭代器** —— 子步是**时间细分**,不是**求根**。风扇曲线 × 风道阻力的联立平衡点 ⇒ 放在**扩展的一次调用里**(外部自己迭代) | `design/handbook.md` §6.1(J-12 acausal) |
| **拓扑变化一步延迟** | 【已实现】 | 步内的作用域**冻结**;关系消失/重连**下一步**才生效 | N-3(行 46)· `app-reconnect-relation-reappears` |
| **"整体够不够凉"** | 【不支持】 | 系统只给**原子事实**(逐作用对象记录 + 台账);聚合归调用方 | `m2-ledger-has-no-aggregate-verdict` |
| **跨机** | 【需 M5】 | 一致性只到**通信点**;无事务性 / 无回滚 / 无跨机全局顺序 | N-5(行 48) |

### 8.5 这条主线覆盖的用例(逐条)

| 用例 id | 它在这条主线里钉住了什么 |
|---|---|
| `app-radiator-fan-lumped` | **主线 B · 粗粒度**:总风量达标(下限判据)+ 成员级/成员对级状态归属 |
| `app-radiator-fan-fine` | **主线 B · 细粒度**:一维平流 + 抽风力 ⇒ 温升判定;第四槽列出未判的判据 |
| `app-radiator-neighbor-heat` | **主线 B · 变体三(非局部)**:声明期落成的邻居关系 ⇒ **逐对**互热 + **逐对**累计(详见 §8.6) |
| `app-friction-memory-relation-state` | 关系级状态(归属键 = 成员对)在产物里可见 |
| `app-friction-memory-sweep` | 关系级历史 **× 批量** |
| `app-reconnect-relation-reappears` | 关系重新出现是**运行期事实**(一步延迟) |
| `app-multirate-step-plan` | 步长需求 ⇒ 内核据此**细分子步**(细粒度那条的 `step_req` 就是这么用的) |
| `app-temporal-criterion-final` | 取法写在定义里(只看终态) |
| `app-temporal-criterion-worst` | 取法写在定义里(全程最坏)—— 同一份状态,换个取法结论就不同 |
| `runtime-scope-frozen-within-step` | 作用域步内冻结 |
| `runtime-topology-change-next-step` | 拓扑变化**下一步**才生效 |
| `runtime-step-request-is-upper-bound` | 步长请求是**上限**,不是命令 |
| `runtime-step-request-refused-with-reason` | 区间没盖住 ⇒ **拒绝并写明理由** |
| `runtime-substep-budget-refusal-visible` | 子步数超预算 ⇒ **拒绝并写明理由** |
| `runtime-substep-count-does-not-grow` | 拓扑变化**不会**让子步数爆炸 |
| `runtime-capability-cross-target-read` | 扩展读别的作用对象 ⇒ 挡住 |
| `runtime-write-to-wrong-owner` | 归属键对不上 ⇒ 结构化错误 |
| `runtime-non-finite-write-rejected` | 写出非有限值 ⇒ 违约,那次写不生效 |
| `runtime-non-finite-not-swallowed-by-aggregate` | 判据读到坏值 ⇒ **判不了**,不是"不成立" |
| `runtime-envelope-is-always-valid-json` | 信封永远是合法 JSON |
| `runtime-margin-saturated` | 裕度**触顶**是可见的(`margin_saturated`) |
| `runtime-dimension-conversion-same-unit` | 同量纲不同单位 ⇒ 换算后一致 |
| `runtime-undeclared-dimension-marked` | 没声明量纲 ⇒ 证据里标"未声明量纲" |
| `unevaluated-criteria-listed` | 第四槽要**列出未求值的判据** |
| `state-pair-level-in-own-shard` | 成员对级的量单独分片 |
| `state-records-addressable-per-quantity` | 分片记录按量可寻址 |
| `state-sharded-by-owner` | 状态按归属键分片 |

### 8.6 变体三(非局部):邻座互热 —— **三块芯之间的相互影响**

**用例:`app-radiator-neighbor-heat`**(跑过)。

> **它演示的是哪一个维度**:**非局部** —— 一块芯的热量受**别的芯**影响。
> **不重复**变体一/二(那两个讲"一件东西内部":流场 / 整体抽象)。
>
> ⚠ **它对应的是"配方①"**([`USAGE.md` §8.1](./USAGE.md)):把"**附近那一圈**"在**装载期**
> 落成**声明的关系对**。这是 B-5 那两条变通里的**第一条** —— 现在它**跑过了**,不再是纸上的配方。

#### 8.6.1 ① 我要造的东西是什么(对象 · 关系 · 状态 · 属性 · 环境)

| 物理上的东西 | 在系统里 | 归属键 | 谁写 |
|---|---|---|---|
| 散热芯 | 成员 `core_01` · `core_02` · `core_03` | 成员 | — |
| **邻座关系**(★ 声明期落成) | **成员对** `nbr_01 = (core_01, core_02)` · `nbr_02 = (core_02, core_03)` | **成员对** + 外部标识 `nbr_01` / `nbr_02` | — |
| 芯的工作温度 `core_temp` | **属性**(只读) | 成员 | —(**工况给定**) |
| 邻座耦合强度 `coupling` | **属性**(只读) | 成员对 | —(**工况给定**) |
| 邻座互热幅度 `cross_heat` | 成员变量 | **成员对** | `conf.cross_heat` |
| 邻座互热累计 `cross_heat_total` | 成员变量 | **成员对** | `conf.cross_heat` |

**★ 这个变体要钉住的三件事**:

| # | 钉住什么 | 怎么被看见 |
|---|---|---|
| **1** | **"附近"变成了声明的一对成员** | 状态记录里 `cross_heat@core_01+core_02` · `owner_kind = "pair"` · `target_id = "nbr_01"` |
| **2** | **影响落在成员对上** ⇒ 逐对有身份、可留历史、可逐对判 | `cross_heat_total` **逐对一份**(30 W / 60 W,不是全体一份)· 判定**逐对一条记录**(2 条) |
| **3** | **关系集是装载期定死的**(静态,不是运行期事实) | 关系是**定义**里的一对成员;与 `app-reconnect-relation-reappears`(**运行期关系**)对照读;声明数 = 邻居数 ⇒ **O(N·k)** |

> ⚠ **为什么 `core_temp` 是属性而不是变量**:它在本变体里**不变**(工况给定,不是被算出来的量)
> ⇒ 属性是"不变的描述量"、**只读**、**不需要写者** ⇒ **少一个夹具**。
> ⚠ **别为了"看起来动态"给 `core_temp` 硬造一个成员级函数** —— 那一维由变体一/二演示过了。

#### 8.6.2 ② 行为怎么定义(函数链)

| 序 | 函数 | 作用域 | 读什么 | 写什么 | 语义 |
|---|---|---|---|---|---|
| 1 | `cross_heat`(`conf.cross_heat`) | **成员对** | `core_temp@member`(两个成员的温度)· `coupling@pair` · `cross_heat_total@pair` | `cross_heat@pair` · `cross_heat_total@pair` | ① `cross_heat = coupling · |core_temp[a] − core_temp[b]|` ② `cross_heat_total ← cross_heat_total + cross_heat` |

> ⚠ **成员对作用域里读成员级量 = 两片**(先所有目标的第一个成员,再所有目标的第二个成员)
> —— 这是"成员对作用域里读成员级量"的**唯一定义**。
> ⚠ **成员对按 id 字典序规范** ⇒ `core_01` 是 `nbr_01` 的第一个成员。
> 本夹具**用绝对值** ⇒ 顺序**不影响结果**;但**别把它当规律**。

#### 8.6.3 ③ 怎么判"互热在限值内"(逐对判 · 三态 + 见证点)

判据 `cross_heat_within_limit`(`conf.criterion`,**上限**比较 `value ≤ threshold`),
`threshold = 25 W`,**只判一个作用对象** ⇒ **两个邻居对 = 两条记录**(框架**不聚合**)。

#### 8.6.4 ④ 跑一次会看到什么(逐字取自快照)

**判定记录**:`records` = **2 条**(`nbr_01` · `nbr_02`),`conclusion` 全是 `成立`。

| 作用对象 | `quantity` | `value` | `threshold` | `margin` | `dimension` |
|---|---|---|---|---|---|
| `nbr_01` | `cross_heat` | **10** W | 25 W | **15** W | `W` |
| `nbr_02` | `cross_heat` | **20** W | 25 W | **5** W | `W` |

**状态记录**(`state_records` 探针)—— **这才是"影响落在成员对上"的逐对证据**:

| 量 | 归属键 | `owner_kind` | `target_id` | 值 |
|---|---|---|---|---|
| `cross_heat` | `core_01+core_02` | **pair** | `nbr_01` | **10** W |
| `cross_heat_total` | `core_01+core_02` | **pair** | `nbr_01` | **30** W(= 3 × 10) |
| `cross_heat` | `core_02+core_03` | **pair** | `nbr_02` | **20** W |
| `cross_heat_total` | `core_02+core_03` | **pair** | `nbr_02` | **60** W(= 3 × 20) |

⇒ **每条记录都带着它那一对成员的标识**(`target_id`)⇒ **逐对有身份、可留历史、可逐对判**。

**这些数字"物理上说得通"吗**:三块芯工作在 340 / 360 / 320 K(环境约 300 K);
邻座温差 20 K 与 40 K,耦合强度 0.5 ⇒ 互热 **10 W** 与 **20 W**;
累计 3 步 ⇒ **30 W** 与 **60 W**。相对每块芯自身散热的 200–600 W 量级,这是其中一小股 —— 量级站得住。

#### 8.6.5 ⑤ 覆盖什么、不覆盖什么

| 覆盖 / 不覆盖 | 状态 | 出处 |
|---|---|---|
| **"附近"落成声明的关系对** ⇒ 影响逐对落到成员对上 | 【已实现】 | `app-radiator-neighbor-heat` |
| **逐对留历史**(累计量挂在成员对上) | 【已实现】 | 同上(`cross_heat_total` = 30 W / 60 W) |
| **逐对判**(2 对 = 2 条记录,不聚合) | 【已实现】 | 同上 |
| **关系集是装载期定死的** | 【已实现】(**代价**) | 关系在**定义**里;不是运行期事实 |
| ⚠ **"运动中的接触延迟一步"** | **未被本用例证明** | 本内核里**没有运动**(位姿固定)⇒ 这条代价**只是声明**,不是实测 |
| **运动中的接触**(邻居会变) | 【配方】 | 邻居会变 ⇒ 关系集要变 ⇒ 配方① 要吃"**延迟一步**"的代价,配方② 要吃"**并行度 1**"的代价 ⇒ **两条都吃亏** ⇒ 见 §6.5 · [`USAGE.md` §8.3](./USAGE.md) |
| **逐对的几何**(哪两个芯挨着) | 【归外部】 | 邻接关系是**装载期**给定的;系统**不核验**它 |
| **"邻域"作为归属键** | 【不支持】 | ADR 候选 1 **已否决**(`design/expression-matrix.md` §3) |
| **配方②**(一次调用内做全局计算) | 【配方】 | **并行度降为 1** ⇒ **M3 的考题**;本轮**故意不做** |

---

## §9 全部判断过程中,框架到底做了什么(逐步表)

> 回答"在各种判断过程中框架发挥了什么作用"。

| 阶段 | 框架**做**了什么 | 框架**不做**什么 | 出错时什么表现 | 用例 |
|---|---|---|---|---|
| **装载** | 五段校验 · 写者唯一 · 属性只读 · 读写集可判定 · 量纲相容 · 依赖图(模式级) | 不核验物理正确性 · 不核验第三方几何 | 结构化错误(七字段)· 退出码 **2** | `load-*` |
| **推进一步** | 作用域步初冻结 · 依赖定序 · 写侧对账 · 数值域检查 · 采历史 · 预算 | 不替外部求解器迭代 · 不判收敛 · 不判"整体合格" | 降级 / 判不了(退出码 **3**) | `runtime-*` |
| **求接触** | 候选筛选(自报包围球)· 只给声明过的读槽 · 归入未解析事件 | 不解接触力学 · 不求冲击 · 不静默别名到未声明的对 | 未解析事件进第四槽 | `contact-*` |
| **出判定** | 逐对象一条四槽 · 见证点 · 第三槽回写实际窗口 | 不给总判断 · 不抽样 · 不跨对象读 | 判不了 + 未覆盖清单 | `m1-*` / `app-*` |
| **出信封** | 固定 13 键形状 · 出处(哈希)· 事件流只追加 · 台账(索引) | —— | —— | `provenance-*` / `state-*` / `m2-*` |

**一句话总结**:框架在**判断**里做的全部事情是 ——
**把"谁对谁做了什么"记清楚,把"这次没做什么"也说清楚**;
它**从不**替外部程序判断物理对错。

---

## §10 能力与边界总表(按"你想做的事"查)

> 档位口径(**A / B / C**)来自 [`design/expression-matrix.md`](./design/expression-matrix.md) §0:
> **A = 词汇够用**(只用现有词汇就写得出来)· **B = 归外部**(那部分是外部程序,框架只管接口与证据)
> · **C = 词汇真缺一块** —— **本轮为 0**(M2-E 已收口)。
> "矩阵行号"指该表 §1 主表的**行号**(1..48)。

| 你想做的事 | 档 | 用哪一段机制 | 代价 | 边界 | 矩阵行号 + 用例 id |
|---|---|---|---|---|---|
| **拼装**:让零件就位、预紧、接触 | A | `functions` 四段链 + `settings.step_requests` | 无额外代价 | 装配语义(基准/公差链)**归外部** | 行 6(B-2)· `app-assembly-bolted-plates` |
| **接触**:哪些面碰上了 | A | `settings.contact` + `members[].bounds` | 候选筛选靠**自报**包围信息 | 不解接触力学;不求冲击 | 行 15(D-2)· `contact-returns-a-set` |
| **摩擦**(带记忆) | A | 成员对级量 `slip` + `asm.friction` | 关系级历史**按成对数增长** | 摩擦副消失后历史怎么办 ⇒ 外部 | 行 6(B-2)· `app-friction-memory-relation-state` |
| **受力**:法向力/预紧力 | A | 成员对级量 `normal_force` / `preload_force` | 无 | 力的**模型**归外部 | 行 6(B-2)· `app-assembly-bolted-plates` |
| **逐面判定**:20 个面 20 条记录 | A | `criteria` + `judge.targets` | 记录数 = 判据数 × 作用对象数 | 不抽样、不聚合 | 行 22(E-4)· `m1-20-faces-20-records` |
| **"整体合格"** | B | —— | 聚合**归调用方** | 系统**不产**总判断 | 行 19(E-1)· `m2-ledger-has-no-aggregate-verdict` |
| **场**:把流场/磁场当空间对象 | A | 场 = 成员 + 属性 + 成员变量 + 外部函数 | **并行度 ≈ 1** | 场施力是**非局部** | 行 44(N-1)· `app-radiator-fan-fine` |
| **流体**:真正的连续场 | B | 分辨率由成员定义承担;插值核 / 网格生成在外部 | 声明量 | **连续性是外部主张**,系统不核验 | 行 45(N-2)· `app-radiator-fan-fine`(配方) |
| **风扇当整体**(粗粒度) | A | 成员 + 曲线扩展 + 成员对(风道) | 声明量小 | 平衡点**不是**时间子步 | 行 44(N-1)· `app-radiator-fan-lumped` |
| **非局部**(邻域 / 影响半径)· **配方①** | A | **装载期把邻居落成声明的关系对**(§6.5 · §8.6) | **关系集静态** ⇒ 运动中的接触**延迟一步**;声明 **O(N·k)** | **没有第三条路**(要写 ADR,已否决) | 行 9(B-5)· `app-radiator-neighbor-heat` |
| **非局部**· **配方②** | A(**配方**) | 扩展在**一次调用内**做全局计算 | **并行度降为 1**;几何**不进 ABI** | "切成 N 单元后台账逐行相同"要**重新核** ⇒ **M3 的考题** | 行 9(B-5)· ——(配方) |
| **拓扑变化 / 重连** | A | 作用域谓词 + 步初冻结 | **一步延迟** | 量**不被删除**,存续由写者决定 | 行 46(N-3)· `app-reconnect-relation-reappears` |
| **多速率**(快慢两套时间) | A | `step_req` + 子步预算 + 两套判据各带窗口 | 拒绝会写明理由 | 步长是**上限**,不是命令 | 行 16(D-3)· `app-multirate-step-plan` |
| **批量 / 参数扫描** | A | `params` + `variants` + `ledger` 探针 | 台账体积 | 台账是**索引**,不是总判断 | 行 3(A-3)· `m2-ten-variants-twenty-faces` |
| **覆盖**(装载期改参数) | A | `params`(`<量名>@<归属模式>:<作用对象标识>`) | 只改**属性** | 覆盖成员变量 ⇒ `OVERRIDE_NOT_ATTRIBUTE` | 行 3(A-3)· `m2-override-changes-conclusion` |
| **复核 / 出处** | A | `provenance`(哈希 · 参数哈希 · 扩展身份) | 出处体积 | 复现口径是"**结论一致 + 容差**" | 行 29(G-1)· `provenance-changes-with-params` |
| **续算** | A | `continuation` 探针 | —— | 事件流**只追加** | 行 43(I-5)· `state-events-append-only` |
| **量纲** | A | 定义层 `dim` + 阈值带量纲 | 程序内的裸数字**拦不住** | 证据里标"未声明量纲" | 行 34(H-1)· `runtime-undeclared-dimension-marked` |
| **数值健全**(NaN/Inf) | A | ADR-0041 数值域契约 | 坏值 ⇒ 判不了 | 判据读到坏值 ⇒ **判不了**,不是不成立 | 行 27(F-4)· `runtime-non-finite-write-rejected` |
| **事件密集** | A | 只追加的事件流 + 事件数进摘要 | 事件流体积 | 仲裁顺序只保证**可复核** | 行 17(D-4)· `state-events-append-only` |
| **存在性**("有没有一组参数使它既不滑又不过载") | B | 台账(索引 + 未判到项) | 逐项判 | **不可行性证明给不了** | 行 19(E-1)· `m2-budget-exhausted-items-are-unjudged` |
| **统计性**(95 分位) | B | 种子进出处 + 批量跑 | 抽样误差 | 分位数是估计量 | 行 20(E-2)· `provenance-changes-with-params` |
| **优化目标** | B | 只出证据 | 外部优化器 | 系统**不给**最优解 | 行 23(E-5)· ——(配方) |
| **超大模型 / 超大产物**(10⁵ 成员级) | B | 记录策略可调 | 产物体积 · 搬运成本 | "全量记录"**不是默认** | 行 1(A-1)· `m1-budget-exhausted-unknown` |
| **神经代理 / 自带积分器** | B | 代理/积分器 = **一个扩展** | 出处记它的 id/version | 误差是**物理近似误差** | 行 13(C-4) / 行 8(B-4)· `app-hybrid-methods-boundary` |
| **跨机大 N** | B | 代理是普通函数 + 通信点交付 | **需 M5** | 无事务性 / 无回滚 / 无跨机全局顺序 | 行 48(N-5)· ——(配方) |
| **并行**(真并行跑) | —— | **需 M3**(切分器) | —— | 本轮 `parallel.units = 1` 真正在跑 | —— |
| **冲击 / 互补接触** | —— | **不支持** | —— | 会**主动骗人**(假 PASS) | 行 18(D-5)· `contact-unresolved-event-recorded` |
| **系统级 acausal / 代数求解** | —— | **不支持** | —— | 越界(求解器算法在外部) | —— |
| **静态标出"可能不终止"** | —— | **不支持** | —— | 只能在运行期被预算截断 | 行 26(F-3)· `runtime-extension-crash` |

---

## §11 怎么扩展(往哪扩 · 怎么扩 · 撞墙在哪)

### 11.1 往外扩(推荐路径):新行为 ⇒ 新夹具 ⇒ 定义引用它

**不需要改框架**。本轮就是这么干的:

```
① 在 conformance/fixtures.md 登记(id · 版本 · 读集 · 写集 · 语义 · **精确数值**)
② 在 kernel-rs/src/fixtures.rs 实现(只能通过 C ABI 进入内核)
③ 在定义里引用它(functions[].impl / criteria[].impl)
④ 写一条用例把它钉住
```

⇒ 本轮登记的五个:`conf.fan_curve` · `conf.channel` · `conf.air_flow` · `conf.fan_force` · `conf.min_criterion`。
**非局部落成轮**再登记一个:`conf.cross_heat`(见 §8.6)—— 行为库**变多**,框架仍然**一行没改**。

### 11.2 往里扩:什么时候才需要动框架

**三道闸**(全过才准提 ADR)—— 出自 [`design/expression-matrix.md`](./design/expression-matrix.md) §0:

| 闸 | 问题 | 不过 ⇒ |
|---|---|---|
| ① **组合闸** | 六类 / 三动作 / 四槽 + 扩展边界的**组合**真的表达不出来吗?还是只是**配方没写出来**? | 只是例子没写 ⇒ **A** |
| ② **外部闸** | 外部函数/扩展真的解决不了吗? | 能 ⇒ **B** |
| ③ **频次闸** | ≥ 3 条场景撞上它吗? | 只有 1 条 ⇒ 多半是那一条特殊 ⇒ 归调用方/文档 |

**动框架要写新 ADR**;**既有 ADR 正文不可变**。

### 11.3 撞墙在哪

| 墙 | 表现 | 状态 |
|---|---|---|
| **能力式供给**:扩展只拿得到当前作用对象的量 | 非局部只能走两条变通 | ① 声明期落成关系对 = 【已实现】(`app-radiator-neighbor-heat`)· ② 一次调用内全局计算 = 【配方】(**并行度 1** ⇒ M3)· "邻域"作归属键 = 【不支持】 |
| **归属键只有两种**(一个成员 / 一对成员) | "组"要调用方自己枚举 | 【已实现】 |
| **六类 / 三动作 / 四槽是封闭的** | 加"第七类"要写 ADR | 【不支持】(本轮 C = 0) |
| **数值域已写死**(写出的值必须有限) | 写 NaN ⇒ 违约 | 【已实现】(ADR-0041) |
| **没有代数迭代器**(子步 ≠ 迭代) | 平衡点要外部自己迭代 | 【不支持】 |
| **没有冲击 / 互补求解** | 冲击会被常规步进**抹平** ⇒ 假 PASS | 【不支持】 |

### 11.4 开放的部分

| 开放的 | 说明 |
|---|---|
| **扩展集** | 进程内 / 进程间 / 跨机同一套 ABI ⇒ 行为库**不是**封闭词表 |
| **外部程序的语言** | 任何能说 C ABI 的语言 |
| **证据形状** | 稳定:信封 13 键 + 四槽 + 三态 + 四类退出码 |

---

## §12 全部用例索引(逐条)

> **156 条**,一条不漏。格式:**id** · **它证明了什么**(钉住了哪个机制)· **对应不变量 / 承诺** ·
> **失败时系统怎样**(分类 · 退出码)· **手册章节**。
> 不变量编号 `I-n` 见 [`implementation-spec.md`](./design/implementation-spec.md) §5;
> 承诺编号 `#n` 见 [`implementation-plan.md`](./design/implementation-plan.md) §5;
> 逐条的映射见 [`../conformance/tools/traceability.md`](../conformance/tools/traceability.md) §3。
> **"失败时系统怎样"** 一栏里,`—` 表示这条用例**钉住的是成功路径**(失败形态见同簇的其它用例)。

| # | 用例 id | 它证明了什么 | 不变量 / 承诺 | 失败时系统怎样 | 章节 |
|---|---|---|---|---|---|
| 1 | `load-all-five-sections-accepted` | 五段齐全 ⇒ 装载通过 | I-15 | — | §5 |
| 2 | `load-unknown-top-level-section` | 顶层多一个不是那五段的段 ⇒ 装载期就报错 | I-15 | `definition` · 退出码 2 | §5 |
| 3 | `load-missing-settings-section` | 少了整段(`settings`)⇒ 装载期报错 | I-15 | `definition` · 2 | §5 |
| 4 | `load-missing-budget` | 预算**不许有默认值** ⇒ 缺了即报错 | I-15 | `definition` · 2 | §5 |
| 5 | `load-missing-record-policy` | U-4:记录策略**显式必填** | I-15 | `definition` · 2 | §5 |
| 6 | `load-missing-read-ledger` | U-5:读账阈值**显式必填** | I-15 | `definition` · 2 | §5 |
| 7 | `load-dimension-mismatch` | 阈值与被读的量**量纲不相容** ⇒ 装载期报错 | I-15 · #10 | `definition` · 2 | §5 |
| 8 | `load-dependency-cycle` | 读写集**成环** ⇒ 语义错误(不伪装成资源失败) | I-15 | `definition` · 2 | §5 · §9 |
| 9 | `load-layer-conflict` | 同层两个行为读写集**相交** ⇒ 拆层 | I-3 · #1 | `definition` · 2 | §5 · §9 |
| 10 | `load-duplicate-member-id` | 成员 id **重名** | I-15 | `definition` · 2 | §5 |
| 11 | `load-duplicate-pair-quantity` | 同一归属键上的同一个量**声明了两次** | I-15 | `definition` · 2 | §5 · §7 |
| 12 | `load-duplicate-writer` | 一个量**两个写者** ⇒ 要合并就自己加汇合函数 | I-1 · #1 | `definition` · 2 | §5 · §9 |
| 13 | `load-no-writer` | 成员变量**没有写者** ⇒ 不变的量应当声明成属性 | I-1 | `definition` · 2 | §5 |
| 14 | `load-attribute-write` | 声明**写属性** ⇒ 装载期挡住 | I-2 | `definition` · 2 | §5 |
| 15 | `load-undeclared-read` | 读集里有**没声明**的量 | I-3 | `definition` · 2 | §5 |
| 16 | `load-undeclared-write` | 写集里有**没声明**的量 | I-3 | `definition` · 2 | §5 |
| 17 | `load-predicate-read-not-declared` | 谓词读了**没声明**的量 | I-3 | `definition` · 2 | §5 |
| 18 | `load-predicate-mode-mismatch` | 谓词读的归属模式与作用域类别**不符** | I-3 | `definition` · 2 | §5 |
| 19 | `load-member-without-pose` | 成员**没给位姿** | I-15 | `definition` · 2 | §5 |
| 20 | `load-pair-without-external-id` | 成员对**没给外部标识**(系统不现造) | I-7 | `definition` · 2 | §5 · §7 |
| 21 | `load-unknown-env-assumption` | 成员接受了**没声明**的环境假设 | I-15 | `definition` · 2 | §5 |
| 22 | `load-time-extension-produces-definition` | **装载期扩展**能产出成员/属性(两个调用时机) | I-15 | — | §5 · §6 |
| 23 | `m1-20-faces-20-records` | 20 个接触面 ⇒ **恰好 20 条**四槽记录 | I-6 · I-7 · I-8 · #3 · #7 | — | §7 |
| 24 | `m1-bad-face-only-one-record` | 一个面超差 ⇒ **只有那 1 条**不成立 | I-7 · #3 | 退出码 1 | §7 |
| 25 | `m1-two-faces-only-one-clamped` | 两个面里只夹住一个 ⇒ 只报那一个 | #3 | 退出码 1 | §7 |
| 26 | `m1-two-criteria-record-count` | 记录条数 = **判据数 × 作用对象数** | I-7 · I-8 · #3 | — | §7 |
| 27 | `m1-aggregating-criterion-rejected` | 想把 20 个面**压成一个数** ⇒ 能力式供给挡住 | I-7 · #2 · #3 | `definition` · 2 | §7 |
| 28 | `m1-budget-exhausted-unknown` | 预算耗尽 ⇒ **判不了**(不是"没通过") | I-14 · #5 | `resource` · 3 | §7 · §9 |
| 29 | `m1-execution-order-follows-dependency` | 执行顺序由**读写集**决定(写者在前) | I-15 · #1 | — | §7 · §9 |
| 30 | `m1-two-runs-same-execution-order` | 两次跑**顺序逐项相同** | I-15 | — | §7 · §9 |
| 31 | `m1-products-events-snapshot-provenance` | 一次运行产出**事件流 / 快照 / 出处 / 摘要** | I-16 | — | §7 · §9 |
| 32 | `same-layer-sorted-by-name` | 同层按**名字**排序 ⇒ 顺序可复核 | I-15 | — | §7 · §9 |
| 33 | `runtime-capability-undeclared-read` | 扩展读了它**没声明**的量 | I-4 · I-15 · #2 | `definition` · 2 | §6 |
| 34 | `runtime-capability-cross-target-read` | 扩展读**别的作用对象**的量 | I-4 · #2 | `definition` · 2 | §6 · §7 |
| 35 | `runtime-undeclared-write` | 扩展写了**没声明**的量 | I-5 | `definition` · 2 | §6 |
| 36 | `runtime-cross-target-write` | 扩展写了**不属于本次作用域**的量 | I-5 | `definition` · 2 | §6 |
| 37 | `runtime-write-not-performed` | 声明写 X 却**没真写** X ⇒ 写侧对账 | I-5 | `definition` · 2 | §6 |
| 38 | `runtime-write-to-wrong-owner` | 成员对作用域里写**成员级**量 ⇒ 归属键对不上 | I-15 | `definition` · 2 | §6 · §7 |
| 39 | `runtime-bad-extension-result` | 扩展返回值**不是对象** | I-15 | `definition` · 2 | §6 |
| 40 | `runtime-extension-crash` | 扩展**崩了** ⇒ 崩溃分类(≠ 语义错误) | I-15 · #5 | `crash` · 4 | §4 · §6 |
| 41 | `runtime-failure-policy-continue` | `failure_policy = continue` ⇒ 出错后**继续**跑 | I-15 | 退出码 4 | §5 |
| 42 | `runtime-criterion-error-not-process-failure` | 判据自身抛错 ⇒ 该条**判不了**,进程**正常退出** | I-15 · #5 | `definition` · 2 | §4 · §6 |
| 43 | `runtime-bad-criterion-conclusion` | 判据返回的结论**不合法** | I-15 | `definition` · 2 | §5 |
| 44 | `runtime-missing-witness` | 有结论**没见证点** | I-15 | `definition` · 2 | §5 |
| 45 | `runtime-witness-outside-reads` | 见证点引用**读集外**的量 | I-15 | `definition` · 2 | §5 |
| 46 | `runtime-margin-saturated` | 裕度**触顶**是可见的(`margin_saturated`) | I-15 | — | §8 |
| 47 | `runtime-missing-step-request` | 当前时刻**没有步长请求**盖住 | I-15 | `definition` · 2 | §5 |
| 48 | `runtime-step-request-is-upper-bound` | 步长请求是**上限**,不是命令 | I-10 | — | §8 |
| 49 | `runtime-step-request-refused-with-reason` | 请求区间没盖住本步 ⇒ **拒绝并写明理由** | I-15 | 降级(退出码 0 + 理由) | §3 · §8 |
| 50 | `runtime-substep-budget-refusal-visible` | 子步数超预算 ⇒ **拒绝并写明理由** | I-15 | 降级 | §3 · §8 |
| 51 | `runtime-substep-count-does-not-grow` | 拓扑变化**不会**让子步数爆炸 | I-10 · #6 | — | §8 |
| 52 | `runtime-scope-frozen-within-step` | 作用域**步内冻结** | I-10 · #6 | — | §3 · §8 |
| 53 | `runtime-topology-change-next-step` | 步内的拓扑变化**下一步**才生效 | I-10 · #6 | — | §3 · §8 |
| 54 | `runtime-bad-judge-targets` | 请求本身**不认得**(`judge.targets` 口径) | I-15 | `definition` · 2 | §4 |
| 55 | `runtime-non-finite-write-rejected` | 扩展写**非有限值** ⇒ 违约 ⇒ 那次写**不生效** | I-15 | `definition` · 2 | §6 · §8 |
| 56 | `runtime-non-finite-not-swallowed-by-aggregate` | 判据窗口里有非有限值 ⇒ **判不了**(不是"不成立") | I-5 · I-15 | `definition` · 2 | §6 · §8 |
| 57 | `runtime-envelope-is-always-valid-json` | 信封**永远是合法 JSON**(裸 NaN 不是) | I-15 | `definition` · 2 | §6 · §8 |
| 58 | `runtime-dimension-conversion-same-unit` | 同量纲不同单位 ⇒ 换算后一致 | #10 | — | §8 |
| 59 | `runtime-undeclared-dimension-marked` | 没声明量纲 ⇒ 证据里标"未声明量纲" | #10 | — | §8 · §10 |
| 60 | `unknown-target-structured-error` | 判定一个**不存在**的作用对象 ⇒ 结构化错误 | I-15 | `definition` · 2 | §4 · §5 |
| 61 | `contact-returns-a-set` | 接触定义返回**集合**(不是成对布尔) | I-15 | — | §7 |
| 62 | `contact-self-reported-bounds-filter` | 候选筛选用成员**自报**的包围信息 | I-15 | — | §7 |
| 63 | `contact-candidate-without-bounds` | 没自报包围信息 ⇒ **不当候选** | I-15 | — | §7 |
| 64 | `contact-undeclared-pair-candidate-not-aliased` | 几何上像候选、但**没声明**的对**不进候选**(不静默别名) | I-15 | — | §7 |
| 65 | `contact-unresolved-event-recorded` | **未解析**的接触事件进**第四槽** | I-15 | — | §7 · §10 |
| 66 | `contact-does-not-write-state` | **求接触不改状态** | I-15 | — | §7 |
| 67 | `contact-must-declare-reads` | 接触定义**必须声明**它读哪些量 | I-4 | `definition` · 2 | §7 |
| 68 | `judgement-does-not-write-state` | **判定不改状态**(§0 那份最小定义) | I-15 | — | §0 · §5 |
| 69 | `state-sharded-by-owner` | 状态**按归属键分片** | I-15 · #8 | — | §4 · §7 |
| 70 | `state-pair-level-in-own-shard` | 成员对级的量**单独分片** | #8 | — | §7 · §8 |
| 71 | `state-records-addressable-per-quantity` | 分片记录**按量可寻址** | #8 | — | §7 · §8 |
| 72 | `state-external-slots-not-part-of-space` | 外部状态槽**不属于空间** | I-15 | — | §4 |
| 73 | `state-attribute-write-rejected` | 属性能被写 ⇒ **扩展也不行**(装载期就挡住) | I-2 | `definition` · 2 | §5 |
| 74 | `state-events-append-only` | 事件流**只追加**(回放/续算不可靠就完了) | I-16 | — | §4 · §8 |
| 75 | `state-snapshot-follows-policy` | 快照**按记录策略**来(U-4:策略必须显式必填且真的生效) | I-16 | — | §4 |
| 76 | `state-sampled-policy-schedule` | 抽样策略**只在计划内**快照 | I-16 | — | §4 |
| 77 | `provenance-changes-with-params` | 换参数 ⇒ 出处**必不同** | #9 | — | §4 · §10 |
| 78 | `provenance-stable-for-same-params` | 同参数 ⇒ 出处**必相同** | #9 | — | §4 |
| 79 | `graph-mode-level-survives-pair-instances` | 依赖图是**模式级** ⇒ 换实例不产生新边 | I-3 · #1 | — | §5 · §9 |
| 80 | `graph-same-layer-disjoint-read-write-sets` | 同层两个行为读写集**不相交** ⇒ 同层可并行(M3 的上界) | I-3 · #1 | — | §9 |
| 81 | `graph-conflicting-pairs-reported` | 冲突对**被报出来**(切分的依据) | #1 | — | §4 · §9 |
| 82 | `promise-exclusive-resource-label-accepted` | 排他资源标签**能被装载**(不带锁语义) | #7 | — | §4 · §11 |
| 83 | `unevaluated-criteria-listed` | 第四槽要**列出未求值的判据** | I-9 | — | §8 · §9 |
| 84 | `m2-top-level-params-override` | 顶层 `params` 覆盖**只改属性值** | I-15 | — | §5 · §10 |
| 85 | `m2-override-changes-conclusion` | 覆盖**真的改了结论** | I-15 | — | §10 |
| 86 | `m2-override-changes-provenance` | 覆盖 ⇒ 出处**必不同** | I-15 · #9 | — | §4 · §10 |
| 87 | `m2-override-not-attribute` | 覆盖一个**成员变量** ⇒ 拒绝 | I-2 | `definition` · 2 | §5 |
| 88 | `m2-override-does-not-open-attribute-writes` | 覆盖**不开**属性写权限 | I-2 | `definition` · 2 | §5 |
| 89 | `m2-override-unknown-quantity` | 覆盖了**不存在的量** | I-15 | `definition` · 2 | §5 |
| 90 | `m2-override-unknown-target` | 覆盖了**不存在的作用对象** | I-15 | `definition` · 2 | §5 |
| 91 | `m2-override-bad-key` | 覆盖键写错(缺归属模式) | I-15 | `definition` · 2 | §5 |
| 92 | `m2-override-bad-value` | 覆盖值与属性**类型不相容** | I-15 | `definition` · 2 | §5 |
| 93 | `m2-single-variant-no-override` | 单变体不覆盖 ⇒ 与顶层一致 | I-15 | — | §5 |
| 94 | `m2-ten-variants-twenty-faces` | 10 个变体 × 20 个面 ⇒ 台账**逐行** | I-15 | — | §10 |
| 95 | `m2-variant-id-required` | 变体 **id 必须显式给**(台账的行要有稳定名字) | I-15 | `definition` · 2 | §4 |
| 96 | `m2-duplicate-variant-id` | 变体 id **重名** | I-15 | `definition` · 2 | §4 |
| 97 | `m2-ledger-has-no-aggregate-verdict` | 台账**没有**总判断字段(聚合归调用方) | I-15 | — | §7 · §8 · §10 |
| 98 | `m2-ledger-stable-across-runs` | 台账**跨运行稳定**(可复核) | I-15 | — | §4 |
| 99 | `m2-budget-exhausted-items-are-unjudged` | 预算耗尽 ⇒ 未判到项**单列**且**没有**结论 | I-15 | `resource` · 3 | §3 · §10 |
| 100 | `m2-batch-unknown-criterion` | 批量里的判据**不存在** | I-15 | `definition` · 2 | §4 |
| 101 | `app-friction-memory-relation-state` | 累计滑移是**关系级**状态(归属键 = 成员对) | I-7 · I-8 · #3 | — | §7 · §8 |
| 102 | `app-friction-memory-sweep` | 关系级历史 **× 批量**(台账逐副逐变体) | I-7 · I-8 · #9 | — | §7 · §8 · §10 |
| 103 | `app-temporal-criterion-final` | 取法写在定义里(`window=final`)⇒ 证书回写实际窗口 | I-6 · I-9 | — | §8 |
| 104 | `app-temporal-criterion-worst` | 同一份状态、换个取法(`full`+`max`)⇒ **结论不同** | I-6 · I-9 | 退出码 1 | §8 |
| 105 | `app-multirate-step-plan` | 快过程声明更细的步长需求 ⇒ 内核据此**细分子步** | I-10 | — | §8 |
| 106 | `app-reconnect-relation-reappears` | 关系**消失之后又重新出现**(运行期事实) | I-7 · I-10 · #6 | — | §7 · §8 |
| 107 | `app-hybrid-methods-boundary` | 跨剖面耦合在**外部**;外部违约 ⇒ **结构化错误**,不是静默通过 | I-5 · I-15 | `definition` · 2 | §9 · §10 |
| 108 | `app-bay-isolation-rotation` | 作用域**步内冻结** + 拓扑变化**一步延迟**(换领域再验一次) | I-7 · I-8 · I-10 · #3 · #6 | — | §3 · §7 |
| 109 | `app-tripod-legs-on-ground` | **复用 M-1 行为库,一行没改**,只换定义 JSON(拓扑:匹配 → 星形) | I-7 · I-8 · #3 | — | §7 |
| 110 | `app-tripod-one-bad-leg` | 三条腿里**一条**没坐实 ⇒ 只有那 1 条不成立 | I-7 · #3 | 退出码 1 | §7 |
| 111 | **`app-assembly-bolted-plates`** | **主线 A**:逐面"接触了 + 有受力 + 有摩擦" + 归属键 = 成员对 | I-7 · I-8 · #3 | — | §7 |
| 112 | **`app-radiator-fan-lumped`** | **主线 B · 粗**:总风量达标(下限判据) | I-7 · I-8 · #3 | — | §8 |
| 113 | **`app-radiator-fan-fine`** | **主线 B · 细**:一维平流 + 抽风力 ⇒ 温升判定 | I-7 · I-8 · #3 | — | §8 |
| 114 | `performance-ns-per-member-step` | 每成员每步的**实测**纳秒(预算写死在 ADR-0040,**不放水**) | —— | 差距被记录,不是失败 | §13 |
| 115 | `performance-hot-loop-only` | **只量子步循环**的实测(把固定开销与算法本身分开报) | —— | —— | §13 |
| 116 | **`app-radiator-neighbor-heat`** | **主线 B · 变体三(非局部)**:声明期落成的邻居关系 ⇒ **逐对**互热 + **逐对**累计(归属键 = 成员对) | I-7 · I-8 · #3 | — | §8.6 |
| 117 | `load-function-read-mode-mismatch` | **跨归属模式读**(member 作用域读 pair 级量)⇒ **装载期**报错(不许静默读成 0) | I-3 · I-4 | `definition` · 2 | §5 |
| 118 | `app-text-slot-two-slice-position` | 文本槽"两片布局"**保持位置** ⇒ 缺席的那一半**不挪位**(扩展不会读到**别人的值**) | I-4 | — | §6.2 |
| 119 | `load-extension-not-registered` | 装载期扩展**没注册** ⇒ **装载期**报错 | I-15 | `definition` · 2 | §5 · §6 |
| 120 | `app-formula-material-laws` | **声明式公式**承载三条真材质律(滤材压降 · 风机自由风量 · 区域收敛)—— 见证点与**手算逐位相同** | I-4 · I-15 | — | §8 |
| 121 | `app-formula-channel-equivalent` | 同一条风道流量律:通用函数 `conf.channel` 与公式 `conf.formula` 的见证点**逐位一致** | I-4 · I-15 | — | §8 |
| 122 | `app-formula-swap-implementation` | **换实现只改 `impl.id` 一行** ⇒ 见证点随之改变(信封 `provenance.extensions` 看得出用的是哪个实现) | I-4 · I-15 | — | §8 |
| 123 | `runtime-write-member-in-pair-scope` | 成员对作用域里写**成员级**量、而这一对的成员**拥有**它 ⇒ **写到那一半**(两片写回)⇒ 不是错误(ADR-0046 决策二) | I-15 | — | §6 |
| 124 | `le-laser-closed-loop` | **激光雕刻机**:闭环标定 + 投影头 ⇒ **全程**定位误差 ≤ 0.1 mm(四条轴各一条四槽记录) | I-6 · I-7 · I-8 | — | §8 |
| 125 | `le-laser-without-projector-fails` | 拆掉校正投影头 ⇒ 倾斜偏置扣不掉 ⇒ 误差超 0.1 mm ⇒ 判据"不成立" | I-6 · I-7 · I-8 | `定义`不成立 · 退出码 1 | §8 |
| 126 | `le-laser-open-loop-drifts` | 大件(500 mm)+ **开环**(不标定)⇒ 导程 + 热漂移累积 ⇒ 超 0.1 mm ⇒ 判据"不成立" | I-6 · I-7 · I-8 | `定义`不成立 · 退出码 1 | §8 |
| 127 | `le-laser-travel-override-two-machines` | 同一份定义覆盖 `travel` ⇒ 200 mm 与 500 mm **两台机器**(批量台账) | I-6 · I-7 · I-8 | — | §8 |
| 128 | `le-laser-power-scan-ledger` | 功率扫描(2/5/10/15 W)⇒ 台账里逐档给出切缝 | I-6 · I-7 | — | §8 |
| 129 | `le-laser-resolution-fiber-0p1mm` | 1064 nm 光纤 + F#4 焦镜(光斑 0.05 mm)⇒ 雕刻分辨率 ≤ 0.1 mm | I-6 · I-7 | — | §8 |
| 130 | `le-laser-resolution-355-cannot` | 355 nm DPSS + f=80 mm(光斑 0.15 mm)⇒ 分辨率进不了 0.1 mm ⇒ "不成立" | I-6 · I-7 | `定义`不成立 · 退出码 1 | §8 |
| 131 | `aero-prop-thrust` | **桨推力/扭矩闭式**:ω=200 s⁻¹、K_T=1.25e-5 N·s²、K_Q=2.5e-7 N·m·s² ⇒ T=0.5 N、τ=0.01 N·m 逐位核对(ADR-0075) | — | — | §11.21 |
| 132 | `aero-drive-spinup` | **电机-桨转速积分**(单步 dt=0.1 s):V=6 V、k_t=0.01 N·m/A、R=3 Ω、J=2e-4 kg·m²、K_Q=2.5e-7 ⇒ 转速从 0 按闭环式爬升(ADR-0075) | — | — | §11.21 |
| 131 | `le-laser-rotary-axis-same-behaviour` | A 轴(旋转工作台)用**同一套**行为函数 ⇒ 切向误差判据同样成立 | I-6 · I-7 · I-8 | — | §8 |
| 132 | `mech-spring-assist` | **助力弹簧**:`mech.spring` ⇒ `F = k(L−L0)`;压缩 10 mm ⇒ −20 N(负号 = 压缩方向) | I-1 · I-6 | — | §11 |
| 133 | `mech-revolute-hits-limit` | **转动副**:`mech.revolute` ⇒ 恒定力矩加速 ⇒ 顶到限位 ⇒ 钳位(`joint_angle` 落在限位区间内) | I-1 · I-6 | — | §11 |
| 134 | `mech-clutch-forward` | **单向离合**(同向):人手与助力同号 ⇒ 传力 3.0 N·m(≤ 容量),`clutch_state = 1` | I-1 · I-6 | — | §11 |
| 135 | `mech-clutch-reverse` | ★ **单向离合**(反向工况):人手与助力**异号** ⇒ **传 0**(人不被顶手) | I-1 · I-6 | — | §11 |
| 136 | `mech-clutch-capacity` | **单向离合**(容量以上):助力 5 N·m > 容量 3 N·m ⇒ 只传 3 N·m(打滑) | I-1 · I-6 | — | §11 |
| 137 | `mech-gear-forward` | **传动**(同向):`ratio = 2`、`η = 0.75` ⇒ 输出力矩 1.5 N·m;**无回差**(`trans_loss = 0`) | I-1 · I-5 · I-6 | — | §11 |
| 138 | `mech-gear-reversal` | ★ **传动**(换向):上一次正向、这一次反向 ⇒ 输出**落后一个回差**(0.03125 rad) | I-1 · I-5 · I-6 | — | §11 |
| 139 | `mech-motor-stall` | **电机**:12 V 堵转 ⇒ 电流被限到 3 A ⇒ 输出力矩 18 N·m(0.6 × 30)、实际转速 90 rad/s | I-1 · I-6 | — | §11 |
| 140 | `mech-tendon-capstan` | **腱/索**:弹性 244.140625 N + 绞盘(μ = 0.18、β = π/6)⇒ 张力被放大到 ~268 N | I-1 · I-6 | — | §11 |
| 141 | `mech-finger-pad-slip` | **指垫**:穿透 1 mm(串联刚度 65536 N/m)⇒ 65.536 N;切向需求 40 N > 摩擦上限 32.768 N ⇒ **滑移** 0.1 mm | I-1 · I-6 | — | §11 |
| 142 | `mech-bend-loss` | **弯折节点**:μ = 0.18、β = π/6、张力 100 N、节段 0.2 m ⇒ 单位长度损耗 ≈ 49.4 N/m | I-1 · I-6 | — | §11 |
| 143 | `mech-revolute-bad-inertia` | **转动副**(失败分类):惯量 ≤ 0 ⇒ 结构化错误 `BAD_RESULT`(不是『不成立』) | I-15 | `定义`语义错误 · 退出码 2 | §11 |
| 144 | `mech-freeze-budget` | **预算冻结通道**:`mech.freeze` ⇒ 外部算好的预算从『属性』搬进『状态』⇒ 判据能读(有写者) | I-1 · I-2 · I-6 | — | §11 |
| 145 | `cs-actuate-flip-success` | **咖啡机开关执行器**(`cs.actuate@2.0`):一次动作的整段评估 ⇒ 越峰翻档**成立**(flip_margin = 1)· 出力上限 9.5 N · 峰值力 3.4929 N · 动作时间 0.6882 s · 无堵转 | I-6 · I-7 · I-8 · #3 | — | §11 |
| 146 | `cs-actuate-stroke-nominal-span` | ★ **缺口 D2 的后果**:行程预算按**标称** `span` 算 ⇒ `stroke_needed = 0.025 m` ⇒ C2 判**成立**(按最坏 `span_max` 算应是 0.027 ⇒ 不成立) | I-6 · I-7 | — | §11 · §13 |
| 147 | `cs-actuate-degenerate-illegal-param` | **退化**:`stroke = 0` ⇒ 行为返回 `BAD_RESULT` ⇒ 判据落 **判不了**(不是『不成立』) | I-15 | `定义`语义错误 · 退出码 2 | §11 · §13 |
| 148 | `cs-actuate-i-limit-infeasible` | **边界**:限流电流不可行(`i_limit = 0`)⇒ 堵转保护(`stall_flag = 1` · `phase = 3`)⇒ 越峰判**不成立**(模型判得了 ⇒ 不是『判不了』) | I-6 · I-7 | 退出码 1 | §11 · §13 |
| 149 | `cs-mount-clamp-and-paint` | **咖啡机开关执行器**(`cs.mount@2.0`):胶垫力 6.0 N · 压强 40 kPa(≤ 0.2 MPa ⇒ 漆面**成立**)· 压缩量 0.1 m · 夹持余量 0.8421 | I-6 · I-7 · I-8 | — | §11 |
| 150 | `cs-mount-grip-not-met` | ★ **缺口 D3 的后果**:夹持余量按**保守档**算 ⇒ 0.842 < 1 ⇒ C8 判**不成立**(按几何限位档应是 3.84 ⇒ 成立) | I-6 · I-7 | 退出码 1 | §11 · §13 |
| 151 | `cs-mount-degenerate-pad-k` | **退化**:胶垫刚度非法(`pad_k = 0`)⇒ 行为返回 `BAD_RESULT` ⇒ 判据落 **判不了** | I-15 | `定义`语义错误 · 退出码 2 | §11 · §13 |
| 152 | `cs-supply-closed-form` | **咖啡机开关执行器**(`cs.supply@2.0`):延迟 0.15 s · 单次能耗 2.8588 J · 日均电流 57.5 µA · 续航 1449.3 天 ⇒ 续航**成立**(★ G-5:日均电流里**没有** BLE 占空比项) | I-6 · I-7 · I-8 | — | §11 · §13 |
| 153 | `cs-supply-degenerate-efficiency` | **退化**:变换效率非法(`converter_eff = 0`)⇒ 行为返回 `BAD_RESULT` ⇒ 判据落 **判不了** | I-15 | `定义`语义错误 · 退出码 2 | §11 · §13 |
| 154 | `cs-actuate-input-source-write` | **输入源不可被写**(ADR-0059):给 `cs.actuate` 的写集塞输入源 ⇒ **装载期**红 `INPUT_SOURCE_WRITE` | I-4 · I-15 | `定义`语义错误 · 退出码 2 | §11 · §13 |
| 155 | `cs-mount-input-source-write` | **输入源不可被写**:给 `cs.mount` 的写集塞输入源 ⇒ **装载期**红 `INPUT_SOURCE_WRITE` | I-4 · I-15 | `定义`语义错误 · 退出码 2 | §11 · §13 |
| 157 | `mech-ballistic-parabola` | ★ **重力**(第一次进框架):`mech.ballistic` ⇒ g=10、初速 (3,4,5) ⇒ 飞行时间 **1 s**、落点 (3,4)、**射程 5**(3-4-5 精确命中) | I-1 · I-6 | — | §11 |
| 158 | `mech-push-slide-stuck` | ★ **推不动**(推车母例):静摩擦顶住(20 N ≤ μ_s·N = 30 N)⇒ 位移 **0**、`moved = 0` ⇒ 「推了没被带走」 | I-1 · I-6 | — | §11 |
| 159 | `mech-push-slide-slides` | ★ **被带走**(推车母例):40 N > 静摩擦上限 ⇒ 起动 a = 2 m/s² ⇒ 100 步 × 0.01 s ⇒ 位移 **1.01 m**(解析 1.0 m,+1%) | I-1 · I-6 | — | §11 |
| 156 | `cs-supply-input-source-write` | **输入源不可被写**:给 `cs.supply` 的写集塞输入源 ⇒ **装载期**红 `INPUT_SOURCE_WRITE` | I-4 · I-15 | `定义`语义错误 · 退出码 2 | §11 · §13 |

> ⇒ **机检**:遍历 `conformance/cases/*.json`,**每个 id 都必须出现在本节**(覆盖率 100%);
> 同时**手册里引用的 id 都必须真实存在**(反向机检)。两件事都由
> [`design/selfcheck.py`](./design/selfcheck.py) 自动核。

---

## §13 诚实表(这一节不许删)

### 13.1 未覆盖的 3 条不变量

| 不变量 | 为什么没覆盖 | 现在守住了什么 |
|---|---|---|
| **I-11** 通信点**逐量记账** | 跨单元交换要**切分器**(M3) | 前提:状态**按量可寻址**(`state-records-addressable-per-quantity`) |
| **I-12** 同标签行为**同单元** | 同上(M3) | 前提:标签**能被装载**且**不带锁语义**(`promise-exclusive-resource-label-accepted`) |
| **I-13** 跨机:通信点之间**本地权威** | 跨机 = **M5** | —— |

### 13.2 验不了的 2 条承诺

| 承诺 | 为什么验不了 | 本轮验了什么 |
|---|---|---|
| **#7** 排他资源标签"不被切开" | 要**切分器**才有"切开"这件事(M3) | 标签能被装载、能进记录、**不带锁语义** |
| **#8** 通信点跨单元交换 | 单单元运行里**没有跨单元交换**(M3/M5) | 前提:状态按量可寻址 + 交换回执逐量 |

### 13.3 性能差距(**不放水**)

ADR-0040 写死的目标是 **≤ 200 ns/成员/步**;**实测超出它**。
跑测器每次都把这个差距**打出来**(不静默、不放水):

```
⚠ 性能差距:performance-ns-per-member-step:实测 10204.3 ns/成员/步 > 预算 200.0 ns/成员/步
```

差距分析见 [`design/implementation-r1.md`](./design/implementation-r1.md) §6。
⇒ **这不是"跑得够快"** —— 本轮**没有**为性能做任何优化。

### 13.4 本轮新增的债

| # | 债 | 性质 |
|---|---|---|
| 1 | **新登记了 5 个夹具**(`conf.fan_curve` · `conf.channel` · `conf.air_flow` · `conf.fan_force` · `conf.min_criterion`)⇒ 提示词给的上限是 4 个 | 多出的那个是**下限判据**:现有判据库只支持**上限**比较,没有它,"总风量达标"表达不了。**框架仍然一行没改** |
| 2 | **新加了 3 条用例**(主线 A 一条 + 主线 B 粗/细两条)⇒ 提示词给的上限是 2 条 | §6 完成判据第 4 条要求"主线 B **两变体都有**",两条主线 + 两个变体 ⇒ 3 条 |
| 3 | `conf.channel` 的风道阻力取 **60 Pa·s/m³**,不是提示词建议的 `0.5` | 用 `0.5` 时风道流量比风扇产的风量大 120 倍 ⇒ 物理上说不通;取 `60` 时 **1800 rpm 正好是联立平衡点** |
| 4 | [`../conformance/envelope.md`](../conformance/envelope.md) §4 仍列着 `load_time` 探针,**实现里没有**(请求它得到 `unknown probe: load_time`) | 本轮**没动**(超出本轮范围:只允许改新夹具与新主线用例) |
| 5 | **一对多节点的一维平流链在这个 ABI 里表达不出来** | 成员对作用域**能读**两个成员的成员级量,但**只能写成员对级量** ⇒ 链式传递要么落成成员级(写不了),要么归外部(扩展自己做全局计算,并行度降为 1)⇒ 本手册 §8 的"细"粒度用的是**一对成员 + 一个流场量**的写法 |
| 6 | **配方②(扩展在一次调用内做全局计算)仍然是【配方】** —— **有意的取舍,不是遗漏** | 它把**并行度压到 1**(每个目标都要看到全局结果 ⇒ 屏障)⇒ 那正是 **M3 的考题**;而且"切成 N 单元后台账逐行相同"这条承诺要**重新核**。本轮**故意不做** ⇒ 手册 §6.5 / §8.4 / §10 三处都标着【配方】 |
| 7 | **提示词要求把 `core_temp@core_01`(member)钉进状态记录 —— 钉不住** | `core_temp` 按同一份提示词的 §1.3 是**属性**(只读 · 工况给定);而**属性不进状态分片**(`state.rs` 的 `record_catalogue` 跳过 `is_attribute`)⇒ 本用例改钉**两条 pair 归属键**的 `cross_heat` / `cross_heat_total` 与 `target_id`(`nbr_01` / `nbr_02`)⇒ **"影响落在成员对上"照样钉住**,但"member / pair 并列可见"这一条**本轮没有** |
| 8 | **"运动中的接触延迟一步"这条代价未被本用例证明** | 本内核里**没有运动**(位姿固定)⇒ 延迟一步只是**声明**出来的代价,不是实测;与运行期关系的 `app-reconnect-relation-reappears` 对照着读(手册 §8.4 / §8.6.5) |

### 13.5 本手册里哪些内容是"配方"而不是"已跑过的用例"

| 位置 | 它是 | 标记 |
|---|---|---|
| §6.5 的**配方②**(扩展在一次调用内做全局计算) | 矩阵里的**配方**(B-5 行) | 【配方】 |
| §8.4 的"连续场归外部" | 矩阵里的**配方**(N-2 行) | 【配方】 |
| §10 里标 **B** 档的行(如"统计性""优化目标""跨机大 N") | 矩阵里的**配方** —— 那些场景**要一个真的外部程序**才能演示 | 【配方】 |
| §10 里标"**需 M3 / 需 M5**"的行 | **设计上能做,现在还没做** | 【需 M3】/【需 M5】 |
| §10 里标"**不支持**"的行 | 明确不做 | 【不支持】 |
| §8.1 / §8.2 的两段算例数字 | **跑过的**(快照里逐字取) | 【已实现】 |
| §8.6 的算例数字(10 W / 20 W · 30 W / 60 W) | **跑过的**(快照里逐字取) | 【已实现】 |

⇒ **一句话**:凡是说"能"的地方,要么指向一条**真用例**(§12 逐条列全),
要么明确标成 **【配方】/【需 M3】/【需 M4】/【需 M5】/【不支持】**。
**没有**"设计上能做、其实还没做"的裸断言。
⇒ **本轮的变化**:非局部的**配方①**从这一张表里**移出去了** —— 它现在有**用例**
(`app-radiator-neighbor-heat`);**配方② 留下**,因为它把并行度压到 1 ⇒ 属于 **M3**。

| 163 | `mech-check-balance` | **判据类入库**:`mech.check_balance@1.0`(兄弟树 flap-plane 原型 §13.1)⇒ ΣN=980 N、W=1000 N、容差 0.05 ⇒ rel=0.02 ≤ 0.05 ⇒ **成立**(margin=0.03,手算逐位核对) | — | — | §13.1 |
| 164 | `aero-check-cg` | **判据类入库**:`aero.check_cg@1.0`(兄弟树 rc-plane 原型 §13.2)⇒ frac=0.35 ≥ 0.25 且在弦内且高于推力线 12 mm ⇒ **成立**(margin=0.10,手算逐位核对) | — | — | §13.2 |

| 165 | `mech-gravity-publish` | **判据类入库·槽名绑定**:`mech.gravity`(mass_g_raw=500 克×1e-3×9.81 ⇒ weight_N=**4.905 N** 逐位)+ `mech.publish`(weight_N→total_weight_N 通道闭合)⇒ 判据成立(§13.4/§13.5;★ 用例跑的是**生产槽名** ⇒ 同时证算术与槽绑定——本轮「恒 0 变种」的正面记录) | — | — | §13.4–13.5 |
| 166 | `contact-hertz-point` | **判据类入库**:`contact.hertz` 点接触过盈驱动(R*=0.01 m、δ=1e-4 m、钢-钢)⇒ F=**(4/3)E*√R*·δ^1.5 = 15384.615 N** 快照逐位;k=2.3076923e8 N/m 区间判据成立(§13.6;15 生产槽名含 mesh_face_flag 经 scope predicate 进作用域) | — | — | §13.6 |

| 167 | `aero-surface-servo` | **E1 · aero 面族**:`aero.surface@1.0` 舵面 1 自由度动力学(生产槽名 elev_*):α=(k(cmd−θ)−cω−cmθ−fric)/J ⇒ 手算 α=930 ⇒ ω₁=93、θ₁=9.4、load=|cm·θ|/摇臂比+摩擦=**0.006 N·m** 快照逐位(§13.13;判据 aero.check_ge 成立) | — | — | §13.13 |
| 168 | `aero-surface-peak` | **E1 · aero 面族**:`aero.surface_peak@1.0` 轨迹峰值 next=max(load,peak) ⇒ 手算 0.02 N·m 快照逐位(check_eq ±1% 成立,margin=0.0002) | — | — | §13.13 |
| 169 | `aero-servo-negative` | **E1 负控**:`aero.check_servo@1.0` 载荷 0.02×SF 2 = 0.04 > 额定 0.015 ⇒ **不成立**(margin=−0.025,手算逐位;超载工况判据本就不成立 = 设计意图 ⇒ exit 1/normal) | — | — | §13.13 |
