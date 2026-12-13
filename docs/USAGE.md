# 使用说明 —— 怎么用这套框架写定义

> **读者**:要**写定义**的人 / Agent。**不是**内核开发者(那是
> [`design/implementation-spec.md`](./design/implementation-spec.md) 的事)。
> **形态**:从例子长出来的教程,不是 API 文档 —— 每个例子都指向**一个真实的验收用例**。
>
> **一句话**:你写**一份 JSON 定义**(五段),内核把它跑起来,给你**一份证据信封**;
> 材料、精度、相互作用、求解器**全部在外面** —— 你要做的第一件事不是"框架要不要加功能",
> 而是"**这段能不能放外部**"。
>
> **想先看懂"这套设计为什么这么切"** ⇒ **先读走查手册** [`WALKTHROUGH.md`](./WALKTHROUGH.md)
> (第一性 → 词汇 → 对外接口全集 → 五段怎么写 → 行为怎么定义 → **两个主线场景走到底** →
> 能力与边界总表 → **全部用例逐条索引**)。
> **想直接照着写字段** ⇒ 留在本文件(本文件是**语法**手册;走查手册是**为什么 + 怎么造**)。
>
> 配套:[`SPACE.md`](./SPACE.md)(第一性定义)· [`CASES.md`](./CASES.md)(场景清单)·
> [`design/expression-matrix.md`](./design/expression-matrix.md)(48 条场景的对账结论:这套词汇够不够用)·
> [`design/handbook.md`](./design/handbook.md)(人话版整体设计)·
[`WALKTHROUGH.md`](./WALKTHROUGH.md)(**走查手册**:怎么造一个东西 + 全部用例索引)·
> [`../conformance/envelope.md`](../conformance/envelope.md)(信封契约)·
> [`../conformance/README.md`](../conformance/README.md)(验收套件怎么跑)。

---

## ① 编程模型一页纸

### 1.1 五件事(系统管的**全部**,和只有这些)

| # | 系统管的 | 一句话 |
|---|---|---|
| 1 | **对时间步做累积** | 每个时间步把各成员的状态按各自函数演化一次 |
| 2 | **对状态做记录** | 不只留最终状态 —— 中间状态、事件流、快照都留(可回放、可查) |
| 3 | **控制时间步的力度** | 步长、步数、节奏;谁需要更细的步子由**函数自己声明** |
| 4 | **管理并行** | 切分、调度、合并(这一轮还没做,但接口留着了) |
| 5 | **输出日志与判定** | 所有日志、所有判定结果,统一出口、机器可读 |

> **除这五件之外,系统什么都不规定。**

### 1.2 六类东西(空间里只有这六类)

| 类 | 一句话 | 关键分界 |
|---|---|---|
| **成员** | 空间里的一个"东西":身份 + 位姿 + 成员变量表 + 环境假设接受声明 | 成员**不携带行为** |
| **成员变量** | 会被函数写入、随步变化的量;归属键 = **一个成员** 或 **一对成员**;写者唯一 | 可写 |
| **属性** | 只读的描述量:材料 / 尺寸 / 参数 / 几何 / 分组标记 | 不可写 |
| **函数** | 按步被调用、**改变状态**的过程 | 改状态 |
| **判据** | 按需被调用、**不改状态**、产出三态结论与见证点的过程 | 不改状态 |
| **环境假设** | 空间级约束(比如惯性系),成员可以接受或拒绝 | 空间级 |

> ⚠ **没有"刚体 / 软体 / 原子 / 场"这类按场景命名的类** ——
> 差别由**成员自己的定义**承担(同一套机制,没有"按类型分支")。
> ⚠ **没有"关系"这一类** —— 关系 = "某个函数作用于某个成员对";关系级的历史落在**归属键 = 成员对**的成员变量上。

### 1.3 三个动作(系统对外的全部接口)

| 动作 | 你怎么用它 | 产物 |
|---|---|---|
| **推进一步** | `steps` / `step_requests` / 每个函数的 `step_req` | 状态演化 + 事件流 + 快照 |
| **求接触** | `settings.contact` + 请求里的 `contacts: true` | 接触**集合**(1:1 与 1:N 同一机制)+ 未解析事件 |
| **出判定** | 请求里的 `judge` | 判定记录(四槽) |

### 1.4 四槽证据(判定记录**恰好**四槽,不许第五槽)

| 槽 | 装什么 | 用来回答 |
|---|---|---|
| **结论** | `成立` / `不成立` / `判不了` | 这条判据对**这一个作用对象**成立吗? |
| **见证点** | 量 + 值 + 阈值 + 裕度(+ 是否触顶)+ 时刻 + 量纲 | 凭什么这么判? |
| **依赖** | 判据 id + 参数 + 扩展 id/version + **实际读到的窗口** | 这个结论依赖谁?用的哪段历史? |
| **未覆盖** | 边界清单 + 未求值的判据 + 未满足的步长请求 + 未解析的接触事件 | **系统没做什么?** |

> 第四槽**只说"系统没做什么"** —— 不替你说"物理是对的"。

### 1.5 扩展边界(C ABI):一切外来物走同一扇门

| 项 | 约定 |
|---|---|
| 形状 | **稳定 C ABI**(`kernel-rs/include/simspace_ext.h`)· 三种调用点共用一个入口函数(函数 / 判据 / 接触定义) |
| 调用粒度 | **一次调用处理整个作用域目标集**(批处理是 ABI 的一部分) |
| 能力式供给 | 内核**只把声明过的读槽**交给你 —— 没声明的量**地址上就够不到** |
| 写侧对账 | 你回报**写掩码**,内核核对("声明写 X 必须真写 X") |
| 不出现 | 锁 / 等待 / 获取 / 释放 / 事务 / 聚合结论 |
| 版本 | ABI 版本不兼容 ⇒ 必须重编译(不猜、不兼容地跑) |

### 1.6 什么归外部 —— **遇到新场景,第一个问题是"外部那部分是什么"**

> **一句话**:系统只管五件事;**材料、精度、相互作用、几何生成、求解器算法、判据的业务内容**,
> 全部由外部以"成员 / 成员变量 / 属性 / 函数"的形式放进来。

**遇到一个新场景,按这个顺序问**(这是本轮 48 条场景逐条对账得出的规矩):

1. **外部那部分是什么?** —— 求解器?生成器?抽样器?聚合器?优化器?校准器?积分器?
   **写得出来 ⇒ 这条场景不需要框架动。**
2. **现有词汇拼得出配方吗?** —— 配方 = *框架这边用什么* + *外部那部分是什么*。
   **只用现有词汇就写得出来 ⇒ A 档(词汇够用)。**
3. **外部承担不了 ⇒ 才问"词汇缺一块吗?"** —— 过三道闸
   (①组合闸:是不是只是例子没写出来?②外部闸:外部真解决不了?③频次闸:≥3 条场景撞上?)
   ⇒ 全过才允许写 ADR 候选。
4. ⚠ **不许因为"系统现在做不到 X"就给框架加功能** —— 那正是要禁的坑。
   (判例:让框架支持神经网络是**调库**;让框架**凭空长出原生神经网络设计**才是错的。)

> 49 条场景逐条问完的结果:**A 27 · B 22 · C 0** —— 框架该动的地方极少,
> 而且只在 **ABI 的契约层**(能力面 / 数值域),不是新功能。
> 逐条配方见 [`design/expression-matrix.md`](./design/expression-matrix.md)。

### 1.7 一次运行是怎么流动的(文字版)

```
   你的定义 JSON(五段)
            │
            ▼
   ① 装载(一次性)  ── 量纲 / 重名 / 环 / 写者唯一 / 属性只读 / 读写集完整 / 外部标识
            │        ✗ 出错 ⇒ 退出码 2 + 结构化错误(七个字段,一个都不少)
            ▼
   ② 推进一步 × N  ── 每步:作用域**步初冻结** → 依赖图定序 → 逐子步调用函数 → 采历史
            │        ✗ 扩展崩 ⇒ 退出码 4;预算耗尽 ⇒ 退出码 3(判不了)
            ▼
   ③ 求接触(可选)  ── 候选筛选 → 外部接触定义 → 返回**集合**;未解析的记下来
            │
            ▼
   ④ 出判定(可选)  ── 逐作用对象:四槽记录(结论/见证点/依赖/未覆盖)
            │
            ▼
   ⑤ 出信封  ── 顶层 13 个键:状态 · 退出码 · 记录 · 摘要 · 出处 · 事件流 · 执行顺序 · 探针
```

---

## ② 最小可运行例子

### 2.1 定义(逐行注释)

> 两个成员、一个函数、一个属性、一个判据 —— 这是**能跑的最小形状**。
> 形状与生成器里的 `minimal_definition` 一致(见
> [`kernel-rs/src/bin/gen_cases.rs`](../kernel-rs/src/bin/gen_cases.rs));
> **五段齐全 ⇒ 装载通过**这件事由用例 `load-all-five-sections-accepted` 钉住。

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
    { "id": "m1", "pose": { "position": [1.0, 0.0, 0.0] }, "env_accept": ["inertial"],
      "vars": { "slot": { "dim": "m", "value": 0.0 } },
      "attrs": { "label": { "dim": null, "value": "x",
                            "source": { "id": "conf.src", "version": "1.0" } } } }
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
      "owner": { "member": "m0" },                  // 归属键:一个成员,或一对成员(见 ③.1)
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

### 2.2 跑它

```bash
cd simspace
cargo build --release --manifest-path kernel-rs/Cargo.toml   # 编内核

# 请求文件:定义 + 推几步 + 判谁
cat > /tmp/demo.json <<'JSON'
{
  "space_id": "demo",
  "definition": { ...上面那段... },
  "steps": 1,
  "judge": { "criterion": "slot_ok", "targets": ["m0", "m1"] }
}
JSON

./kernel-rs/target/release/simspace-kernel --request /tmp/demo.json --envelope
```

> 进程的**退出码 = 信封里的 `exit_code`**(四态可区分):`0` 成立 · `1` 不成立 ·
> `2` 非法定义 · `3` 预算耗尽(判不了)· `4` 崩溃。

#### ★ 外部扩展:`--registry`(ADR-0043)

```bash
# 内核自带的注册表 + 外部扩展(.so)⇒ 合并成一份
./kernel-rs/target/release/simspace-kernel \
  --request /tmp/demo.json --envelope --registry /path/to/ext-dir
```

| 项 | 约定 |
|---|---|
| 目录里装什么 | 所有 `.so`(**按文件名排序** ⇒ 装载顺序可复核) |
| 扩展要导出什么 | `simspace_ext_registrations()` ⇒ 一个 `simspace_ext_registration` 数组(**以 `id == NULL` 结尾**) |
| **纯增** | 内核自带的注册项**一个不少**;外部扩展**追加** |
| **默认行为不变** | **不带** `--registry` ⇒ 信封与改前**逐字节相同** |
| 证据 | 装了哪些 ⇒ 信封 `probes.external_extensions` |

> 不带 `--registry` 时引用一个外部扩展 ⇒ 结构化错误 `EXTENSION_NOT_REGISTERED`。
> ⇒ **调用方不必再各抄一遍装配顺序**(以前只有 `fea/ext/host` 一份)。

### 2.3 看到什么(信封长什么样)

```jsonc
{
  "envelope_version": "1.0",
  "status": "normal",                  // normal | budget | invalid | crash
  "exit_code": 0,                      // 四态
  "space_id": "demo",
  "time": 0.1,                         // 当前时刻(秒)
  "step": 1,                           // 已推进的宏步数
  "error": null,                       // 装载期的结构化错误(运行期错误在 summary.failures 里)
  "records": [                         // 判定记录:**一个作用对象一条**
    {
      "conclusion": "成立",            // 三态
      "witness": {                     // 见证点:凭什么这么判
        "time": 0.1, "target": "m0", "quantity": "slot", "mode": "member",
        "value": 1.0, "threshold": 1.0, "margin": 0.0,
        "margin_saturated": false, "dimension": "m"
      },
      "dependency": {                  // 依赖:用的谁、用的哪段历史
        "definition": "slot_ok",
        "parameters": { "threshold": { "value": 1.0, "dim": "m" } },
        "extension": { "id": "conf.criterion", "version": "1.0" },
        "window": { "slot@member": { "mode": "member", "count": 1,
                                     "entries": [ { "time": 0.1, "value": 1.0 } ] } }
      },
      "uncovered": {                   // 未覆盖:**系统没做什么**
        "boundary": [ "系统不核验物理正确性:物理模型的正确性由外部承担", "…"],
        "unevaluated_criteria": [],
        "unsatisfied_step_requests": [],
        "unresolved_contact_events": []
      }
    }
    // … m1 还有一条(两个目标 ⇒ 两条记录)
  ],
  "summary": {                         // 运行级摘要:给 Agent 看的"要不要继续迭代"
    "status": "normal",
    "conclusion_counts": { "成立": 2, "不成立": 0, "判不了": 0 },
    "failure_classes": {},
    "budget_used": { "steps": 1, "extension_calls": 2, "wall_seconds": 0.0001, "time": 0.1 },
    "budget_limits": { "max_steps": 10, "max_substeps": 100 },
    "uncovered_count": 2,
    "degradations": [],
    "next_hint": "…"
  },
  "provenance": {                      // 出处:三个月后还能复核吗
    "space_id": "demo", "definition_id": "demo",
    "extensions": [ { "id": "conf.setter", "version": "1.0" } ],
    "params": {}, "seed": 1, "step_sequence": [0.1],
    "record_policy": { "mode": "full", "block_size": 8 },
    "parallel": { "units": 1 }, "read_ledger": { "max_entries": 16 },
    "hash": "…", "params_hash": "…"
  },
  "events": [ … ],                     // 只追加的事件流
  "execution_order": [ … ],            // 谁先谁后(可复核)
  "probes": { }                        // 额外要的探针(状态记录 / 台账 / 步长方案 …)
}
```

> 完整契约(每个键的精确语义)在 [`../conformance/envelope.md`](../conformance/envelope.md);
> **逐字段的信封长什么样**在 [`../conformance/snapshots/`](../conformance/snapshots/)。

---

## ③ 五段逐段怎么写

> 每段给三样东西:**一小段定义** + **一句"它在系统里意味着什么"** + **常见写错的地方**
> (错误码与例子都从**真实错误用例**里抄)。

### 3.1 `members` —— 空间里有哪些东西

```jsonc
"members": [
  {
    "id": "shoe_01",                                  // 唯一 id
    "pose": { "position": [0.1, 0.0, 0.0] },         // 位姿(必填)
    "env_accept": ["inertial"],                      // 接受哪些环境假设
    "groups": ["shoe", "plate"],                     // 分组标记(谓词 `in_group` 用它)
    "bounds": { "center": [0.1, 0.0, 0.0], "radius": 0.02 },  // 自报包围信息(求接触的候选筛选)
    "vars": { "seat_shift": { "dim": "m", "value": 0.0 } },
    "attrs": { "stiffness": { "dim": "N/m", "value": 1.0e6,
                              "source": { "id": "asm.cad", "version": "1.0" } } }
  }
]
```

**它在系统里意味着什么**:成员 = **身份 + 位姿 + 变量表 + 假设接受声明**;
**成员不携带行为**(行为在 `functions` 里)。分辨率由你定义的成员决定 —— 分子级也行,公里级也行。

**成员对级量**(关系级的状态落在这儿 —— 归属键 = **一对**成员):

```jsonc
"vars": {
  "slip": { "dim": "m", "value": 0.0,
            "owner": { "pair": ["shoe_01", "wheel_01"], "id": "contact_01" } }
}
```

* `owner.id` 是**外部给定**的作用对象标识(A20)—— 系统**不现造**。
* 同一对成员上的成员对级量**只声明一次**(挂在哪一侧都行,那一侧只是"载体")。

**常见写错的地方**:

| 写错 | 系统的表现 | 真实用例 |
|---|---|---|
| 成员没有 `pose` | 装载期报错 `MISSING_FIELD` | `load-member-without-pose` |
| 成员 id 重名 | 装载期报错 `DUPLICATE_NAME` | `load-duplicate-member-id` |
| 接受了没声明的环境假设 | 装载期报错 `UNKNOWN_ENV_ASSUMPTION` | `load-unknown-env-assumption` |
| 成员对没给外部标识 | 装载期报错 `MISSING_TARGET_ID` | `load-pair-without-external-id` |
| 成员变量**没有写者** | 装载期报错 `NO_WRITER`(不变的量请声明成属性) | `load-no-writer` |
| 成员对级量声明了两次 | 装载期报错 `DUPLICATE_QUANTITY` | `load-duplicate-pair-quantity` |

### 3.2 `functions` —— 谁在每一步改变什么

```jsonc
{
  "id": "preload",
  "impl": { "id": "asm.preload", "version": "1.0" },   // 哪段外部程序
  "scope": {
    "kind": "pair",                                     // 成员作用域 or 成员对作用域
    "predicate": { "op": "eq",
                   "read": { "name": "connected", "mode": "pair" },
                   "value": 1 }                         // 只作用在 connected == 1 的关系上
  },
  "reads":  [ { "name": "nominal_gap", "mode": "pair" },
              { "name": "stiffness", "mode": "member" } ],
  "writes": [ { "name": "gap", "mode": "pair" },
              { "name": "preload_force", "mode": "pair" } ],
  "time_scope": "always",
  "step_req": { "from": 0.0, "to": 1.0, "max_step": 0.01, "reason": "预紧需要更细的子步" },
  "failure_policy": "abort",
  "res": "file:shared"                                  // 排他资源标签(只影响切分,**不是锁**)
}
```

**它在系统里意味着什么**:函数 = **按步被调用、改变状态**的过程。
* **作用域**决定"作用在哪些对象上";**作用域在步初冻结** ⇒ 步内的拓扑变化**下一步**才生效。
* **读写集**必须在**装载期**可判定 ⇒ 它们同时就是**切分的依据**(读写集重叠者必然同单元)。
* **写者唯一**:一个量只能有一个写函数(要合并贡献就加一个汇合函数)。
* `step_req` 是**步长上限**(不是"必须这么走")⇒ 多速率靠它,不靠新机制。

**常见写错的地方**:

| 写错 | 系统的表现 | 真实用例 |
|---|---|---|
| 读集里有没声明的量 | 装载期报错 `UNDECLARED_READ` | `load-undeclared-read` |
| 写集里有没声明的量 | 装载期报错 `UNDECLARED_WRITE` | `load-undeclared-write` |
| 一个量两个写者 | 装载期报错 `DUPLICATE_WRITER` | `load-duplicate-writer` |
| 声明写属性 | 装载期报错 `ATTRIBUTE_WRITE` | `load-attribute-write` |
| 读写集成环 | 装载期报错 `DEPENDENCY_CYCLE`(**语义错误**,不伪装成资源失败) | `load-dependency-cycle` |
| 同层两个行为读写集相交 | 装载期报错 `LAYER_CONFLICT` | `load-layer-conflict` |
| 谓词读了没声明的量 | 装载期报错 `PREDICATE_READ_NOT_DECLARED` | `load-predicate-read-not-declared` |
| 谓词读的归属模式与作用域类别不符 | 装载期报错 `PREDICATE_MODE_MISMATCH` | `load-predicate-mode-mismatch` |
| **member 作用域的函数读 pair 级的量**(跨归属模式读) | 装载期报错 `FUNCTION_READ_MODE_MISMATCH`(**不许静默读成 0**) | `load-function-read-mode-mismatch` |
| 成员对作用域里写成员级量 | 运行期结构化错误 `QUANTITY_NOT_OWNED` | `runtime-write-to-wrong-owner` |

#### ★ 声明式公式:**材质律就是一条公式**(X2)

```jsonc
{
  "id": "filter_dp_law",
  "impl": { "id": "conf.formula", "version": "1.0" },
  "scope": { "kind": "pair", "predicate": { "op": "always" } },
  "reads":  [{ "name": "face_velocity", "mode": "pair" },
             { "name": "v_ref", "mode": "pair" },
             { "name": "filter_k", "mode": "pair" }],
  "writes": [{ "name": "filter_dp", "mode": "pair" }],
  "params": {
    "formula":   "k * (v / v_ref) ^ n",              // 公式
    "constants": { "n": { "value": 1.7 } },           // 常量(可带量纲)
    "inputs": {                                      // 输入量(量纲必填)
      "v":     { "quantity": "face_velocity", "mode": "pair", "dim": "m/s" },
      "v_ref": { "quantity": "v_ref",        "mode": "pair", "dim": "m/s" },
      "k":     { "quantity": "filter_k",     "mode": "pair", "dim": "Pa"  }
    },
    "output": { "quantity": "filter_dp", "mode": "pair", "dim": "Pa" }
  },
  "time_scope": "always"
}
```

| 项 | 约定 |
|---|---|
| 语法 | `+ - * / % ^` · 括号 · `sqrt abs min max pow exp ln log10 sin cos tan floor ceil` —— **没有**赋值 / 条件 / 循环 ⇒ 公式是**纯函数** |
| **量纲** | 每个变量都带量纲;沿途带着量纲算;结果与 `output.dim` **不相容** ⇒ 装载期 `DIMENSION_MISMATCH` |
| 装载期 | `inputs.<名>.dim` 必须与**那个量在定义层声明的量纲**是**同一个单位** |
| 数值域 | 结果**必须有限**(ADR-0041) |
| 批处理 | **一次调用 = 整个作用域目标集**(ADR-0040) |
| **换实现** | 改 `impl.id` **一行**就行(内核**不解释**公式)⇒ 信封 `provenance.extensions` 看得出用的是哪个实现 |

> ★ 这条路的意义(ADR-0034 §2):**材质律不用再折成通用函数的参数** ——
> 换一种材料,只改**公式与参数**,**不改通用函数**。
> 完整规格见 [`conformance/fixtures.md`](../conformance/fixtures.md) §8;
> 实测:`app-formula-material-laws` · `app-formula-channel-equivalent` · `app-formula-swap-implementation`。

### 3.3 `attributes` —— 不变的描述量

```jsonc
{
  "name": "target_friction",
  "owner": { "pair": ["shoe_01", "wheel_01"], "id": "contact_01" },
  "dim": null,                                        // 无量纲写 null
  "value": 0.3,
  "source": { "id": "asm.cad", "version": "1.0" }       // **出处**:是谁写的
}
```

**它在系统里意味着什么**:属性 = **只读**的描述量(材料 / 尺寸 / 参数 / 几何 / 分组标记)。
* 属性**不能被写**(运行期也不行)⇒ 不变量 2。
* 属性**可以**被**装载期覆盖**改值(见 ⑤.1)—— 但那仍然是属性,不会变成可写量。
* 属性**不进**状态记录与快照(它们是"产物的一部分",不是"状态的一部分")。

**常见写错的地方**:

| 写错 | 系统的表现 | 真实用例 |
|---|---|---|
| 声明函数写属性 | 装载期报错 `ATTRIBUTE_WRITE` | `load-attribute-write` |
| 覆盖之后运行期写属性 | 装载期报错 `ATTRIBUTE_WRITE` | `m2-override-does-not-open-attribute-writes` |
| 覆盖一个成员变量(不是属性) | 装载期报错 `OVERRIDE_NOT_ATTRIBUTE` | `m2-override-not-attribute` |

### 3.4 `criteria` —— 系统要回答的问题

```jsonc
{
  "id": "gap_within_tolerance",
  "impl": { "id": "asm.gap_criterion", "version": "1.0" },
  "reads": [ { "name": "gap", "mode": "pair" } ],
  "window": { "kind": "final" },        // final | full | interval{from,to}
  "agg": "max",                         // last | max | min | mean | percentile
  "params": { "threshold": { "value": 0.0005, "dim": "m" } }
}
```

**它在系统里意味着什么**:判据 = **按需被调用、不改状态**、产出**三态结论 + 见证点**的过程。
* **一个作用对象一条记录** —— 不许把 20 个面压成一个数(聚合归调用方)。
* **`window` + `agg` 是定义层的选择** —— "只看终态"和"全程最坏"**写在判据里**,
  证书第三槽会回写**实际用到的窗口**(条数、时间点、值)。
* 阈值**带量纲** ⇒ 定义层就查相容性(毫秒级)。

**常见写错的地方**:

| 写错 | 系统的表现 | 真实用例 |
|---|---|---|
| 阈值量纲与被读的量不相容 | 装载期报错 `DIMENSION_MISMATCH` | `load-dimension-mismatch` |
| 判据想把多个对象压成一个 | 运行期 `CROSS_TARGET_READ` ⇒ 该条**判不了**,其余照常 | `m1-aggregating-criterion-rejected` |
| 判据崩了 | 该条判为**判不了**,进程**正常退出**(错误是一种状态,不是结论) | `runtime-criterion-error-not-process-failure` |
| 判据返回的结论不合法 | 结构化错误 `BAD_CRITERION_RESULT` | `runtime-bad-criterion-conclusion` |
| 判据没给见证点 | 结构化错误 `MISSING_WITNESS` | `runtime-missing-witness` |
| 见证点引用读集外的量 | 结构化错误 `WITNESS_OUTSIDE_READS` | `runtime-witness-outside-reads` |
| 判定一个不存在的作用对象 | 结构化错误 `UNKNOWN_TARGET` | `unknown-target-structured-error` |
| 批量里的判据不存在 | 装载期报错 `UNKNOWN_CRITERION` | `m2-batch-unknown-criterion` |

### 3.5 `settings` —— 时间、预算、记录策略

```jsonc
"settings": {
  "frame": { "name": "assembly_frame", "units": { "length": "m", "time": "s", "mass": "kg" } },
  "env_assumptions": [ { "id": "inertial", "description": "牛顿惯性系" } ],
  "step_requests": [ { "from": 0.0, "to": 1.0, "max_step": 0.1, "reason": "调用方:装配检查" } ],
  "budget": { "max_steps": 10, "max_substeps": 100 },
  "record_policy": { "mode": "full", "block_size": 16 },
  "read_ledger": { "max_entries": 32 },
  "seed": 20261022,
  "parallel": { "units": 1 },
  "contact": { "impl": { "id": "asm.contact", "version": "1.0" },
               "reads": [ { "name": "gap", "mode": "pair" },
                          { "name": "contact_limit", "mode": "pair" } ] }
}
```

**它在系统里意味着什么**:设置段 = **空间级**的东西(坐标系 · 环境假设 · 时间轴 · 预算 · 记录策略 · 随机源 · 并行)。
* **步长请求 = 上限**:内核可以更细,**不得更粗**。
* 每个函数还可以带自己的 `step_req`;内核把**所有需求合并**成一份步长方案
  (宏步 / 子步 / 子步数),并把**拒绝**写进降级(见 ⑥)。
* `budget` / `record_policy` / `read_ledger` **必须显式给** —— U-4 / U-5 未决,**不许写默认值**。

**常见写错的地方**:

| 写错 | 系统的表现 | 真实用例 |
|---|---|---|
| 整个 `settings` 段缺失 | 装载期报错 `MISSING_SECTION` | `load-missing-settings-section` |
| 缺 `budget` | 装载期报错 `MISSING_FIELD` | `load-missing-budget` |
| 缺 `record_policy` | 装载期报错 `MISSING_FIELD` | `load-missing-record-policy` |
| 缺 `read_ledger` | 装载期报错 `MISSING_FIELD` | `load-missing-read-ledger` |
| 当前时刻没有步长请求盖住 | 运行期结构化错误 `NO_STEP_REQUEST` | `runtime-missing-step-request` |
| 接触定义没声明它读哪些量 | 装载期报错 `CONTACT_READS_EMPTY` | `contact-must-declare-reads` |
| 顶层多了一个段(不是那五段) | 装载期报错 `UNKNOWN_TOP_LEVEL_SECTION` | `load-unknown-top-level-section` |

---

## ④ 扩展怎么写

### 4.1 C ABI 的形状

```c
/* 头文件:kernel-rs/include/simspace_ext.h */
typedef struct {
    uint32_t  abi_version;      /* 必须是 SIMSPACE_ABI_VERSION(=1) */
    uint32_t  kind;              /* 1=函数 2=判据 3=接触定义 */
    double    time, step, macro_step;
    uint64_t  target_count;      /* 这次调用有多少个作用域目标 */
    const char *const *target_ids;   /* 每个目标的作用对象标识 */
    const char *const *member_a;     /* 成员对作用域:第一个成员 */
    const char *const *member_b;     /* 成员对作用域:第二个成员(否则 NULL) */
    const simspace_quantity_ref *reads;  uint64_t read_count;   /* 声明过的读集 */
    const simspace_quantity_ref *writes; uint64_t write_count;  /* 声明过的写集 */
    simspace_slot *const *read_slots;  /* 读槽数据(只读) */
    simspace_slot *const *write_slots; /* 写槽数据(可写) */
    const char *params_json;     /* 判据的参数(JSON 文本) */
} simspace_call_ctx;

typedef struct {
    int32_t   status;        /* 0 = 成功;非 0 = simspace_status */
    uint64_t  write_mask;    /* 第 i 位 = 第 i 个写槽被写了 */
    const char *result_json; /* 判据/接触的产出 */
    const char *message;     /* 错误说明(可选) */
    const char *error_json;  /* 结构化错误(可选) */
} simspace_outcome;

typedef int32_t (*simspace_ext_fn)(const simspace_call_ctx *ctx, simspace_outcome *outcome);
```

* **一次调用处理整个作用域目标集** —— 读槽是"目标数 × 宽度"的一片,不是一次一个。
* **三种调用点共用一个入口函数**;区别只在 `kind` 与产出格式:
  * 函数:产出 = 写掩码 + 诊断;
  * 判据:产出 = `{"conclusion": …, "witness": {…}}`;
  * 接触定义:产出 = `{"contacts": [ … ]}`。
* **不出现**:锁 / 等待 / 获取 / 释放 / 事务 / 聚合结论。

### 4.2 一个能跑的扩展

> 下面是夹具库里最简单的一个(把每个声明的写槽写成常量 1.0),
> 出自 [`kernel-rs/src/fixtures.rs`](../kernel-rs/src/fixtures.rs)(规格见
> [`../conformance/fixtures.md`](../conformance/fixtures.md))。

```rust
#[no_mangle]
pub unsafe extern "C" fn simspace_fx_setter(
    ctx: *const SimspaceCallCtx,
    outcome: *mut SimspaceOutcome,
) -> i32 {
    let view = ExtView::new(&*ctx);
    for index in 0..view.write_count() {          // 声明过的写槽,一个一个写
        for target in 0..view.target_count() {    // 一次调用处理整个作用域目标集
            if view.write_value(index, target, 1.0).is_err() {
                return ext::SIMSPACE_ERR_UNDECLARED_WRITE;
            }
        }
    }
    set_result(&mut *outcome, &Json::obj());
    ext::SIMSPACE_OK
}
```

* 写成功 ⇒ 写掩码由内核维护 ⇒ **写侧对账**自动通过。
* **返回非 0** ⇒ 内核把它映射成结构化错误(分类 · 码 · 位置 · 原因 · 建议 · 细节)。
* 判据型扩展还要产出 `conclusion` 与 `witness`(缺见证点会被拒)。

### 4.3 能力式供给的规则

> **内核只把"声明过的"读槽交给你。** 没声明的量,**地址上就够不到**。

| 你做的事 | 系统的表现 | 真实用例 |
|---|---|---|
| 读一个**没在读集里**的量 | 结构化错误 `UNDECLARED_READ` | `runtime-capability-undeclared-read` |
| 读**别的作用对象**的量 | 结构化错误 `CROSS_TARGET_READ` | `runtime-capability-cross-target-read` |
| 写一个**没在写集里**的量 | 结构化错误 `UNDECLARED_WRITE` | `runtime-undeclared-write` |
| 写**不属于本次作用域**的量 | 结构化错误 `CROSS_TARGET_WRITE` | `runtime-cross-target-write` |
| 声明写 X 却**没真写** X | 结构化错误 `WRITE_NOT_PERFORMED` | `runtime-write-not-performed` |
| 声明读 X 却**既不取值也不找槽** | 结构化错误 `READ_NOT_PERFORMED` | `runtime-read-not-performed` |
| 写不属于该归属键的量 | 结构化错误 `QUANTITY_NOT_OWNED` | `runtime-write-to-wrong-owner` |
| 读一个**当前作用域拿不到**的量(member 作用域读 pair 级量) | **装载期**结构化错误 `FUNCTION_READ_MODE_MISMATCH` | `load-function-read-mode-mismatch` |
| 读一个**该成员不拥有**的文本量(文本槽**两片布局**) | 读到**"不匹配"**(不是空串、不是别人的值) | `app-text-slot-two-slice-position` |

> ★ **"缺席 ≠ 0"**(ADR-0044):内核**不许**把"读不到"当成 **0** 往下传。
> 能在**装载期**判出来的 ⇒ **装载期报错**;判不出来的 ⇒ 文本槽**保持位置**、
> 指针为 NULL ⇒ 你读到的是**"不匹配"**(不是空串,更不是**别人的值**)。
> ⇒ 数值槽的"读不到 ⇒ 0"**还没改**(那是 [ADR-0044](./adr/0044-silent-wrong-value-read-modes.md)
> 记下的 **W3b 候选**,要改就是 **ABI 语义变更** ⇒ 要单独评审)。

> ⚠ **这两条通道是给"会犯错的扩展"用的** —— 它们必须**能被观察到**(否则验不了失败分类),
> 但它们是**显式请求**,不是默认路径。正常扩展直接读槽,零成本。
> ⚠ 越权访问**会被记下来**(读账)⇒ 对抗性程序留下的痕迹是可查的。

### 4.4 数值域:你写出去的每个值都必须是**有限数**

> 这是**契约**(写在 [`kernel-rs/include/simspace_ext.h`](../kernel-rs/include/simspace_ext.h) 里,
> 依据 [ADR-0041](./adr/0041-numeric-domain-contract.md)),**不是建议**。

| 项 | 约定 |
|---|---|
| 义务 | 扩展写出的**每个**值都必须满足 `isfinite`(不是 NaN、不是 ±Inf) |
| 违约 | 写 NaN / ±Inf **算违约** ⇒ 内核把那次写**拒掉**(不生效)+ 结构化错误 `NON_FINITE_VALUE`(分类 `definition` ⇒ 退出码 **2**) |
| 你自己发现数值坏了 | **返回非 0 状态**(新增的 `SIMSPACE_ERR_NON_FINITE_VALUE`)⇒ 内核照样给你结构化错误,**但责任在扩展** |
| 判据读到坏值 | 结论落 **判不了**(**不是"不成立"**)⇒ 结构化错误 `NON_FINITE_HISTORY` |
| 判据返回了坏值 | 内核**拒收**那个返回值(裸 `NaN` 不是合法 JSON)⇒ 结构化错误 `NON_FINITE_RESULT` |

```rust
// 扩展自己检查 —— 数值坏了就返回状态,不要把非有限值写出来。
let value = compute();                       // 可能是 NaN / Inf
if !value.is_finite() {
    return ext::SIMSPACE_ERR_NON_FINITE_VALUE;   // 内核给你结构化错误,责任清楚
}
view.write_value(slot, target, value)        // 写出去的一定是有限数
```

* **为什么**:非有限值会**污染整批**,而且会让整份信封**不是合法 JSON**(裸的 `NaN` 读不回来)
  ⇒ 数值故障必须**明着报**,不许静默收,也不许被悄悄换成 0。
* **不许静默改值**:内核**不会**把 NaN 换成 0 —— 它要么拒收,要么报错。
* 真实用例:`runtime-non-finite-write-rejected`(写侧)·
  `runtime-non-finite-not-swallowed-by-aggregate`(读侧:判不了,不是不成立)·
  `runtime-envelope-is-always-valid-json`(信封永远是合法 JSON)。

### 4.5 扩展的失败怎么分类(四类退出码)

| 退出码 | 含义 | 什么时候 | 真实用例 |
|---|---|---|---|
| **0** | 成立 | 跑完了,判据都成立 | `m1-20-faces-20-records` |
| **1** | 不成立 | 跑完了,但有对象不成立 | `m1-bad-face-only-one-record` |
| **2** | **非法定义 / 语义错误** | 定义有问题,或扩展**违约**(越权、谎报写入) | `load-unknown-top-level-section` · `runtime-write-not-performed` · **本轮 `app-hybrid-methods-boundary`** |
| **3** | **预算耗尽 ⇒ 判不了** | 跑不完(步数/子步/时长) | `m1-budget-exhausted-unknown` |
| **4** | **崩溃** | 扩展自己崩了 | `runtime-extension-crash` |

> **语义错误不伪装成资源失败** —— 退出码 2 与 3 严格分开:
> "跑不完"(3)**不等于**"跑完没通过"(1),也**不等于**"定义错了"(2)。

---

## ⑤ 覆盖 / 批量 / 台账

### 5.1 装载期覆盖(`params`)

```
<量名>@<归属模式>:<作用对象标识>
   │        │            └── 外部给定的作用对象标识(A20),如 contact_01
   │        └─────────────── member(成员级)或 pair(成员对级)
   └──────────────────────── 只覆盖**属性**(成员变量不行 —— 它是运行期的状态)
```

```jsonc
"params": { "nominal_gap@pair:face_01": 0.002, "limit@member:m0": 2.0 }
```

* 覆盖**在装载期生效** ⇒ 生成一份**新的定义**(新的 Space);读写集不变 ⇒ 依赖图共享。
* 覆盖值**进出处**(换覆盖 ⇒ `params_hash` 必不同)。
* ⚠ **覆盖不能打开属性写入**:覆盖只改**值**,属性**仍然只读**。
  真实用例:`m2-override-does-not-open-attribute-writes`。
* 覆盖一个**不存在的量** ⇒ 装载期报错 `OVERRIDE_UNKNOWN_QUANTITY`;
  覆盖一个**不存在的作用对象** ⇒ `OVERRIDE_UNKNOWN_TARGET`;
  覆盖**成员变量** ⇒ `OVERRIDE_NOT_ATTRIBUTE`;
  键写错(缺归属模式)⇒ `OVERRIDE_BAD_KEY`;
  值类型与属性不相容 ⇒ `OVERRIDE_BAD_VALUE`。

### 5.2 批量(`variants`)

```jsonc
"variants": [
  { "id": "mu_low",  "params": { "target_friction@pair:contact_01": 0.2 } },
  { "id": "mu_high", "params": { "target_friction@pair:contact_02": 0.5 } }
]
```

* 每个变体 = **一份独立的 Space**(各跑各的);变体的 `params` 与顶层 `params` 合并,同名以变体的为准。
* ⚠ 变体的 `id` **必须显式给** —— 台账的行要有**稳定的名字**(不许自动生成)。
  真实用例:`m2-variant-id-required`。
* 同名变体 ⇒ 装载期报错 `DUPLICATE_NAME`(真实用例:`m2-duplicate-variant-id`)。

### 5.3 台账是**索引**,不是总判断

批量跑完,`ledger` 探针给你:

```jsonc
"ledger": {
  "variants": [ { "id": "mu_high", "params": {…}, "params_hash": "…", "hash": "…",
                  "status": "normal", "exit_code": 1,
                  "target_count": 3, "judged_count": 3, "unjudged_count": 0 } ],
  "rows":     [ { "variant": "mu_high", "target": "contact_02", "criterion": "mu_not_over_design",
                  "conclusion": "不成立", "record_ref": { "variant": "mu_high", "index": 1 } } ],
  "unjudged": [ { "variant": "v_base", "target": "face_07", "criterion": "gap_within_tolerance",
                  "reason": "运行被截断(预算耗尽):系统没能把这次判定跑完",
                  "record_ref": { "variant": "v_base", "index": 6 } } ],
  "budget_used": { "mu_high": { "steps": 1, "extension_calls": 300, "wall_seconds": 0.002, "time": 0.1 } },
  "records":  { "mu_high": [ { "conclusion": "…", "witness": {}, "dependency": {}, "uncovered": {} } ] }
}
```

**怎么在台账上组装"存在 / 不存在"**(聚合**归调用方** —— ADR-0037):

| 你要的结论 | 怎么从台账上读出来 |
|---|---|
| "**存在**一组参数使它成立" | `rows` 里**有**一行满足你的条件 ⇒ 成立。**台账不给这个字段,你自己数。** |
| "**不存在**一组参数使它成立" | ⚠ **不能**从"没找到"推出!要另附**不可行性证据**(穷举域、搜索预算)。 |
| "**不知道**" | `unjudged` 非空 ⇒ 那些项**没判到** —— `unjudged` 里的项**没有** `conclusion` 字段(真实用例:`m2-budget-exhausted-items-are-unjudged`)。 |

> ⚠ 台账顶层**只有五个键**(`budget_used` / `records` / `rows` / `unjudged` / `variants`),
> **没有**"存在 / 不存在 / 整体合格"这种总判断(真实用例:`m2-ledger-has-no-aggregate-verdict`)。
> ⇒ **聚合是调用方的事**,系统只给原子事实。

---

## ⑥ 证据怎么读

### 6.1 信封 → 四槽

```
信封(顶层 13 个键,契约见 ../conformance/envelope.md)
 │
 ├─ records[] ── 一个作用对象一条 ── 恰好四槽:
 │    ├─ conclusion  结论:成立 / 不成立 / 判不了
 │    ├─ witness     见证点:哪个量 · 值 · 阈值 · 裕度(+触顶?)· 时刻 · 量纲
 │    ├─ dependency  依赖:判据 id · 参数 · 扩展 id/version · **实际读到的窗口**
 │    └─ uncovered   未覆盖:系统没做什么(边界 · 未求值的判据 · 未满足的步长请求 · 未解析的接触)
 │
 ├─ summary      运行级摘要:三态计数 · 失败分类 · 预算消耗 · 未覆盖条数 · 下一步提示
 ├─ provenance   出处:定义 · 扩展 · 参数 · 种子 · 步序 · 策略 · 并行配置 · hash
 ├─ events[]     事件流(只追加)
 ├─ execution_order[]  谁先谁后(可复核)
 └─ probes{}     你额外要的东西(状态记录 · 台账 · 步长方案 · 接触 …)
```

### 6.2 三态 + 四类退出码分别意味着什么

| 结论 | 意思 | 你该怎么读 |
|---|---|---|
| **成立** | 判据在**这个作用对象**上成立 | 看见证点确认值与阈值;看依赖确认用的是哪段历史 |
| **不成立** | 判据在**这个作用对象**上不成立 | 看见证点的**裕度**(`margin`,负数 = 差多少) |
| **判不了** | **判不了**(窗口没数据、判据崩了、预算耗尽) | ⚠ **不是"不成立"** —— 它是"不知道";去第四槽看为什么 |

| 退出码 | 运行状态 | 意思 |
|---|---|---|
| 0 | `normal` | 跑完了,全部成立 |
| 1 | `normal` | 跑完了,有对象不成立 |
| 2 | `invalid` | **定义非法**或**扩展违约** —— 语义错误 |
| 3 | `budget` | **预算耗尽 ⇒ 判不了**(不是失败,是没跑完) |
| 4 | `crash` | **崩溃**(扩展自己崩了) |

### 6.3 出处里有什么

`provenance` 锁住的是"**三个月后能不能复核**":

| 字段 | 锁住什么 |
|---|---|
| `space_id` / `definition_id` | 空间与定义的身份 |
| `extensions` | **哪几个扩展的哪个版本**算过(换求解器 = 换扩展 id ⇒ 不可比是**可见的**) |
| `params` / `params_hash` | 这次用了什么参数;**换参数 ⇒ 出处必不同** |
| `seed` | 随机源(可复现的前提) |
| `step_sequence` | 走过的步序 |
| `record_policy` / `parallel` / `read_ledger` | 记录策略与运行配置 |
| `hash` / `params_hash` | 上面这些的**指纹**(规范化 JSON 的 SHA-256) |

> 真实用例:`provenance-changes-with-params`(换参数 ⇒ 出处必不同)·
> `provenance-stable-for-same-params`(同参数 ⇒ 出处必相同)·
> `m2-override-changes-provenance`(覆盖也进出处)。

### 6.4 ⚠ **"未覆盖"比"结论"更重要**

> **一条"成立"只说明:在系统能看见的范围内,这个判据对这个对象成立。**
> **第四槽告诉你的是:这次运行**没有**替你做什么。**

第四槽的四个清单:

| 清单 | 装什么 | 怎么用 |
|---|---|---|
| `boundary` | 系统**固定不核验**的事(物理正确性、连续性、第三方几何、程序内裸数字、跨机事务性、冲击/互补接触) | 判断这个结论**能不能支撑你要做的决定** |
| `unevaluated_criteria` | **没求值**的判据 | 真实用例:`unevaluated-criteria-listed` |
| `unsatisfied_step_requests` | **没被满足**的步长请求(细分被拒等) | 真实用例:`runtime-step-request-refused-with-reason` |
| `unresolved_contact_events` | **没解析**的接触事件(比如冲击) | 真实用例:`contact-unresolved-event-recorded` |

> 第四槽**只说"系统没做什么"** —— 它**不许**出现"整体合格"这种总判断(不变量 9)。
> **读证据的顺序建议:先读第四槽,再读结论。**

---

## ⑦ 常见错误表

> 全部来自**真实的错误用例**;装载期的错误在信封的 `error` 对象里(**七个字段一个都不能少**:
> 分类 / 码 / 位置 / 原因 / 见证点 / 建议 / 细节);运行期的错误在 `summary.failures` 里。

### 7.1 装载期(退出码 2 · 分类 `definition`)

| 码 | 什么意思 | 怎么改 | 真实用例 |
|---|---|---|---|
| `UNKNOWN_TOP_LEVEL_SECTION` | 顶层多了一个不是那五段的段 | 顶层只有 `members` / `functions` / `attributes` / `criteria` / `settings`;段内字段开放 | `load-unknown-top-level-section` |
| `MISSING_SECTION` | 少了整段(比如 `settings`) | 补上那一段 | `load-missing-settings-section` |
| `MISSING_FIELD` | 段里少了必填字段(`budget` / `record_policy` / `read_ledger` / 变体 `id` / 成员的 `pose`) | 补上;**这几个不许写默认值** | `load-missing-budget` · `load-missing-record-policy` · `load-missing-read-ledger` · `load-member-without-pose` · `m2-variant-id-required` |
| `MISSING_TARGET_ID` | 成员对的归属键没带**外部给定**的标识 | 补 `owner.id`(系统不现造) | `load-pair-without-external-id` |
| `DUPLICATE_NAME` | 成员 id 重名,或变体 id 重名 | 改名字 | `load-duplicate-member-id` · `m2-duplicate-variant-id` |
| `DUPLICATE_QUANTITY` | 同一个归属键上的同一个量**声明了两次** | 成员对级量只声明一次(挂哪一侧都行) | `load-duplicate-pair-quantity` |
| `DUPLICATE_WRITER` | 一个量两个写者 | 合并成一个写者(要合并贡献就加一个汇合函数) | `load-duplicate-writer` |
| `NO_WRITER` | 成员变量没有写者 | 给它一个写者;不变的量请声明成**属性** | `load-no-writer` |
| `ATTRIBUTE_WRITE` | 声明写属性 | 属性只读,改用成员变量 | `load-attribute-write` · `m2-override-does-not-open-attribute-writes` · `state-attribute-write-rejected` |
| `UNDECLARED_READ` | 读集里有没声明的量 | 把它加进函数的 `reads` | `load-undeclared-read` |
| `UNDECLARED_WRITE` | 写集里有没声明的量 | 把它加进函数的 `writes` | `load-undeclared-write` |
| `PREDICATE_READ_NOT_DECLARED` | 谓词读了没声明的量 | 把它加进函数的 `reads` | `load-predicate-read-not-declared` |
| `PREDICATE_MODE_MISMATCH` | 谓词读的归属模式与作用域类别不符 | 成员作用域读 `member`,成员对作用域读 `pair` | `load-predicate-mode-mismatch` |
| `EXTENSION_NOT_REGISTERED` | 引用的扩展**没注册**(装载期扩展) | 用 `--registry <目录>` 把 `.so` 装上 | `load-extension-not-registered` |
| `FUNCTION_READ_MODE_MISMATCH` | **member 作用域的函数读了 pair 级的量**(跨归属模式读 ⇒ 运行期会静默读成 0) | 把作用域改成 `pair`,或改读 member 级的量 | `load-function-read-mode-mismatch` |
| `DEPENDENCY_CYCLE` | 读写集成环 | 拆掉其中一个依赖,或把两个函数合成一个 | `load-dependency-cycle` |
| `LAYER_CONFLICT` | 同层两个行为读写集相交 | 拆成两层(让一个写另一个读的量) | `load-layer-conflict` |
| `DIMENSION_MISMATCH` | 阈值与被读的量**量纲不相容** | 把单位改成相容的(毫秒级报错) | `load-dimension-mismatch` |
| `UNKNOWN_ENV_ASSUMPTION` | 成员接受了没声明的环境假设 | 先在 `settings.env_assumptions` 里声明 | `load-unknown-env-assumption` |
| `CONTACT_READS_EMPTY` | 接触定义没声明它读哪些量 | 写上 `settings.contact.reads` | `contact-must-declare-reads` |
| `OVERRIDE_UNKNOWN_QUANTITY` | 覆盖了一个不存在的量 | 核对量名与归属模式 | `m2-override-unknown-quantity` |
| `OVERRIDE_UNKNOWN_TARGET` | 覆盖了一个不存在的作用对象 | 核对作用对象标识 | `m2-override-unknown-target` |
| `OVERRIDE_NOT_ATTRIBUTE` | 覆盖了一个**成员变量** | 覆盖只改属性 | `m2-override-not-attribute` |
| `OVERRIDE_BAD_KEY` | 覆盖键写错(缺归属模式) | 用 `<量名>@<归属模式>:<作用对象标识>` | `m2-override-bad-key` |
| `OVERRIDE_BAD_VALUE` | 覆盖值的类型与属性不相容 | 换成同类型的值 | `m2-override-bad-value` |
| `UNKNOWN_CRITERION` | 批量里的判据不存在 | 核对判据 id | `m2-batch-unknown-criterion` |
| `BAD_REQUEST` | 请求本身不认得(比如 `judge.targets` 口径) | 核对请求字段 | `runtime-bad-judge-targets` |

### 7.2 运行期(退出码 2 / 3 / 4)

| 码 | 什么意思 | 怎么改 | 真实用例 |
|---|---|---|---|
| `UNDECLARED_READ` | 扩展读了它没声明的量 | 加进 `reads`(能力式供给) | `runtime-capability-undeclared-read` |
| `CROSS_TARGET_READ` | 扩展/判据读了**别的作用对象**的量 | 一次判定只针对一个作用对象;聚合归调用方 | `runtime-capability-cross-target-read` · `m1-aggregating-criterion-rejected` |
| `CROSS_TARGET_WRITE` | 扩展写了不属于本次作用域的量 | 别越界写 | `runtime-cross-target-write` |
| `UNDECLARED_WRITE` | 扩展写了没声明的量 | 加进 `writes` | `runtime-undeclared-write` |
| `WRITE_NOT_PERFORMED` | 声明写 X 却没真写 X | 补上那次写,或改声明 | `runtime-write-not-performed` · 本轮 `app-hybrid-methods-boundary` |
| `QUANTITY_NOT_OWNED` | 写的量不属于该归属键 | 核对归属键与作用域类别 | `runtime-write-to-wrong-owner` |
| `EXTENSION_ERROR` | 扩展崩了 | 修扩展;退出码是 **4**(崩溃) | `runtime-extension-crash` |
| `BAD_EXTENSION_RESULT` | 扩展返回值不是对象 | 按 ABI 的产出格式返回 | `runtime-bad-extension-result` |
| `CRITERION_ERROR` | 判据自己崩了 | 修判据;该条判**判不了**,进程正常退出 | `runtime-criterion-error-not-process-failure` |
| `BAD_CRITERION_RESULT` | 判据返回的结论不合法 | 只返回三态之一 | `runtime-bad-criterion-conclusion` |
| `MISSING_WITNESS` | 有结论没见证点 | 补见证点 | `runtime-missing-witness` |
| `WITNESS_OUTSIDE_READS` | 见证点引用了读集外的量 | 见证点只能用读集里的量 | `runtime-witness-outside-reads` |
| `NO_STEP_REQUEST` | 当前时刻没有步长请求盖住 | 在 `settings.step_requests` 里补一段,或用 `dt` | `runtime-missing-step-request` |
| `UNKNOWN_TARGET` | 判定一个不存在的作用对象 | 核对作用对象标识 | `unknown-target-structured-error` |
| `NON_FINITE_VALUE` | 扩展写了**非有限值**(NaN / ±Inf)⇒ **违约** | 扩展自己判:数值坏了就返回 `SIMSPACE_ERR_NON_FINITE_VALUE`,不要把非有限值写出来;**那次写不生效** | `runtime-non-finite-write-rejected` |
| `NON_FINITE_HISTORY` | 判据的窗口里有非有限值 ⇒ 结论落**判不了** | ⚠ **不是"不成立"**;先修好写这个量的扩展,再重判 | `runtime-non-finite-not-swallowed-by-aggregate` |
| `NON_FINITE_RESULT` | 判据的返回值里有非有限值(裸 `NaN` ⇒ 不是合法 JSON)⇒ 内核拒收 | 别把非有限值写进见证点;返回**有限**的数 | `runtime-envelope-is-always-valid-json` |

> **预算耗尽(退出码 3)没有"码"** —— 它是一个**状态**:结论是**判不了**,
> 未判到的项在台账里**单列**且**没有** `conclusion`(真实用例:`m1-budget-exhausted-unknown` ·
> `m2-budget-exhausted-items-are-unjudged`)。**它绝不该报 PASS。**

---

## ⑧ 非局部怎么办(邻域、影响半径、"附近那一圈")

> **一句话**:框架**没有"邻域"这种说法** —— 量的归属键只有**一个成员**与**一对成员**,
> 扩展在一次调用里**只拿得到当前作用对象**的量(能力式供给,ADR-0035 §4)。
> ⇒ "5 mm 影响半径"这类需求**有两条变通的路**,各有**结构性代价**。下面写清楚,自己挑。

### 8.1 两条变通(都不是"新机制",是**搬代价**)

| # | 配方 | 怎么做 | 代价(结构性,不是"有点慢") | 适合 | 状态 |
|---|---|---|---|---|---|
| **①** | **装载期把可能的邻居落成声明的关系对** | 外部生成器在**装载期**算出每个成员的 k 个邻居 ⇒ 把它们**声明成成员对级量**(`owner: {pair: [a, b], id: …}`)⇒ 关系集**静态** | ① **关系集是装载期定死的** ⇒ 运动中的接触**延迟一步**才生效(作用域步初冻结);② 规模 **O(N·k)**(声明与产物一起膨胀);③ 声明变多 ⇒ 装载期变慢 | 邻居关系**本来就固定**(装配拓扑 · 焊接 · 螺栓连接) | 【已实现】—— 用例 **`app-radiator-neighbor-heat`**(三块邻座散热芯 + 两个声明的邻居对 ⇒ 邻座互热 ⇒ **逐对**一条记录 + **逐对**一份累计) |
| **②** | **扩展在一次调用里做全局计算** | 一次调用处理**整个作用域目标集**(ADR-0040 §2)⇒ 扩展可以在自己作用域内算全局量,把结果写成**成员级**量 | ① **并行度降为 1**(每个目标都要看到全局结果 ⇒ 屏障);② **几何不进 ABI**(扩展只拿到 `member_a` / `member_b` 的**名字**,拿不到位姿与包围盒)⇒ 调用方得先把坐标**复制成状态量**;③ "切成 N 单元后台账逐行相同"这条承诺要**重新核** | 每步都要重算的**场**(温度场 · 压力场) | 【配方】—— **还没做**:它把并行度压到 1 ⇒ **M3 的考题**(不是遗漏) |

### 8.2 为什么没有第三条路

* **量的归属键只有两种**(一个成员 / 一对成员)—— "邻域"不是其中一种;
* 一次扩展调用**没有办法枚举别的成员** ⇒ 六类 / 三动作 / 四槽里**真的放不下**"附近"。
* ⇒ 要给它安一个"第四种归属键"就是**新增系统概念** ⇒ 必须先写 ADR。
  **本轮的结论:不给**(B-5 从 C 降为 A —— 配方写得出来,代价写得清楚)。
  依据:[`design/expression-matrix.md`](./design/expression-matrix.md) §3 的 ADR 候选 1(**已否决**,附理由)。

### 8.3 你该怎么判断

| 你的需求长这样 | 走哪条 |
|---|---|
| "谁和谁挨着"是**装好了就不变**的 | ① 声明期落成关系对(逐对还能留历史、逐对判) |
| "这一轮每个位置的温度取决于周围" | ② 扩展做全局计算(接受并行度降为 1) |
| "邻居**每步都在变**,而且我要逐对留历史" | ⚠ **两条都吃亏**:① 延迟一步;② 并行度 1 且没有逐对身份 ⇒ **先在外部把关系显式建模**(成员对 + 声明),或**等切分器(M3)之后**重新评估 |

> **真实用例**:`app-radiator-neighbor-heat` —— 钉住的是**配方①**那一半
> (声明期落成的邻居关系 ⇒ 邻座互热 ⇒ **逐对**一条四槽记录 + **逐对**一份累计)。
> `app-friction-memory-relation-state` 与 `app-reconnect-relation-reappears`
> 钉住的是"**关系是运行期事实**"这一半(关系级历史 · 重新出现);
> `app-friction-memory-sweep` 钉住"关系级历史 × 批量"这一半。
> ⚠ **配方② 还没有用例** —— 它仍是**矩阵里的一条配方**(`design/expression-matrix.md` §1 的 B-5 行)。

---

## ⑨ 完整例子

> 每一个都指向**真实用例 id**;用例与快照都在
> [`../conformance/cases/`](../conformance/cases/) 与
> [`../conformance/snapshots/`](../conformance/snapshots/)。

### 9.1 M-1 · 拼接装配件(20 个接触面 ⇒ 恰好 20 条记录)

| 项 | 内容 |
|---|---|
| 场景 | 20 个接触面,每个面 = 一对成员(板 + 栓)⇒ 成员对级量;函数链:就位微移 → 预紧 → 接触 → 摩擦;判据:逐面判公差 |
| 证明了什么 | **M1 + M2 + M4**:逐对象判定(20 个面 = 20 条记录,不许压成一个数)+ 关系级量落在成员对上 + 四槽固定 |
| 配方 | 框架:成员对级量 + 扩展(`asm.*`)+ 判据(逐副一条)· 外部:**无** |
| 用例 | `m1-20-faces-20-records`(20 条)· `m1-bad-face-only-one-record`(只有那 1 条不成立)· `m1-two-faces-only-one-clamped`(两个抓取只夹住一个 ⇒ 另一个必须不成立)· `m1-aggregating-criterion-rejected`(想压成一个数 ⇒ 必须被拒)· `m1-budget-exhausted-unknown`(截断 ⇒ 判不了)· `m1-products-events-snapshot-provenance`(事件流 / 快照 / 出处 / 摘要) |
| 怎么跑 | `cargo run --release --manifest-path kernel-rs/Cargo.toml --bin gen_cases` 生成,`./kernel-rs/target/release/conformance --case m1-` 看 |

### 9.2 三脚架 · 星形拓扑(**复用 M-1 的行为库,一行没改**)

| 项 | 内容 |
|---|---|
| 场景 | 三条腿落在同一块地面上 ⇒ 拓扑从"匹配"换成"**星形**"(地面被三条腿共用) |
| 证明了什么 | **M1 + M2**:**换场景 = 换定义 JSON**;同一个 `asm.*` 行为库,在新拓扑下照样跑 |
| 配方 | 框架:同样的成员对级量 + 同样的四个函数 + 换一个谓词与判据 · 外部:**无** |
| 用例 | `app-tripod-legs-on-ground`(三条腿全部成立)· `app-tripod-one-bad-leg`(**只有那 1 条**不成立) |

### 9.3 货位轮换 · 作用域冻结与拓扑变化

| 项 | 内容 |
|---|---|
| 场景 | 四个货位,外部节拍每步翻转通电标志;"预定"只在**步初断电**的货位上生效 |
| 证明了什么 | **M7**:作用域**步初冻结**(步内的拓扑变化不影响本步)· 拓扑变化**一步延迟**才生效 |
| 配方 | 框架:成员级量 + 带谓词的作用域 + 事件流 · 外部:节拍 |
| 用例 | `app-bay-isolation-rotation`(4 条记录 · 逐货位一条) |

### 9.4 本轮新增 ① · 带记忆的摩擦(关系级记忆)

| 项 | 内容 |
|---|---|
| 场景 | 三个摩擦副;累计滑移是**关系级**状态(归属键 = 成员对),逐副一条记录;再叠一个参数扫描 |
| 证明了什么 | **M1 + M2 + M6**:**关系级记忆不需要新机制**(归属键 = 成员对)+ 状态归属在产物里可见(`owner_kind=pair` · `target_id`)+ 批量台账逐副逐变体一行一条 |
| 配方 | 框架:成员对级量 `slip` + 扩展 `asm.friction` 写它 + 成员对作用域 + 判据 · 外部:**无** |
| 用例 | `app-friction-memory-relation-state`(3 个副 = 3 条记录;累计滑移末值逐字钉死)· `app-friction-memory-sweep`(换摩擦系数 ⇒ 结论真的变;台账 6 行) |

### 9.5 本轮新增 ② · 时序判据(取法是定义层的选择)

| 项 | 内容 |
|---|---|
| 场景 | 同一份状态,两种取法:"只看终态"与"全程最坏" |
| 证明了什么 | **M4**:取法**写在判据里**(`window` + `agg`),不是求值器的隐含行为;证书第三槽回写**实际用到的窗口**(条数 1 vs 3) |
| 配方 | 框架:判据的 `window` / `agg` + 第三槽回写 · 外部:**无** |
| 用例 | `app-temporal-criterion-final`(成立)· `app-temporal-criterion-worst`(**同一份定义 ⇒ 不成立**) |

### 9.6 本轮新增 ③ · 多速率(靠步长需求,不靠新机制)

| 项 | 内容 |
|---|---|
| 场景 | 快过程要求更细的子步,慢过程按宏步走;两套判据各带自己的窗口 |
| 证明了什么 | **M5**:多速率是**步长需求 + 子步**的事(宏步 0.1 ⇒ 20 个 0.005 的子步);分区方案可见 |
| 配方 | 框架:`step_req` + 子步预算 + 步长方案探针 + 每判据一个窗口 · 外部:两套动力学(此处用夹具) |
| 用例 | `app-multirate-step-plan` |

### 9.7 本轮新增 ④ · 拓扑重连(关系"重新出现")

| 项 | 内容 |
|---|---|
| 场景 | 两个关系;第 2 步关系**消失**(成员对作用域的谓词不成立),第 3 步**重新出现** |
| 证明了什么 | **M7 + M1**:"关系重新出现"是**运行期事实** —— 执行顺序逐项可见(第 2 步没有 `hold`,第 3 步又有),**没加任何新词汇** |
| 配方 | 框架:关系 = 成员对 + 成员对级量 + 带谓词的成员对作用域 + 步初冻结 · 外部:接触力学(此处用夹具) |
| 用例 | `app-reconnect-relation-reappears` |

### 9.8 本轮新增 ⑤ · 混合方法(**B 档:框架不越界**)

| 项 | 内容 |
|---|---|
| 场景 | 刚体 + 质点 + 有限元三组剖面同场;跨剖面的耦合**在外部** |
| 证明了什么 | **B 档边界**:**框架不越界** —— 外部那部分出错时,系统给的是**结构化错误**(退出码 2)+ 结论**判不了**,**不是静默通过** |
| 配方 | 框架:成员按方法分组 + 各组一个扩展 · 外部:三种求解器 + 跨剖面耦合器 |
| 用例 | `app-hybrid-methods-boundary` |

---

## ⑩ 一页速查

| 你要做什么 | 去哪 |
|---|---|
| 写第一份定义 | ②(最小例子)→ ③(五段) |
| 换个物理场景 | ③ + ⑨(照抄一个例子,换定义 JSON) |
| 写外部行为 | ④(C ABI · 能力式供给 · 失败分类) |
| 跑一批参数 | ⑤(覆盖 · 变体 · 台账) |
| 读结果 / 判断能不能信 | ⑥(四槽 · 三态 · 出处 · **未覆盖**) |
| 报错了 | ⑦(错误表) |
| 有"邻域 / 影响半径"这类非局部需求 | ⑧(非局部怎么办) |
| 想知道"框架要不要改" | [`design/expression-matrix.md`](./design/expression-matrix.md)(49 条逐条对账) |
| **想先看懂设计逻辑 / 怎么造一个东西** | [`WALKTHROUGH.md`](./WALKTHROUGH.md)(走查手册:两个主线场景走到底 + 全部用例逐条索引) |
