# 夹具扩展库规格 —— `conf-v1`

> **一句话**:验收套件要用"**会犯错的扩展**"(越权读 / 声明写却不写 / 崩 / 读别的对象)才能验
> **能力式供给**与**失败分类**。这类行为**两个实现都得有** ⇒ 它们的 **id / 版本 / 语义 / 精确数值**
> 写在这里。**这是规格的一部分,不是测试的私货。**
> 依据:[ADR-0040](../../docs/adr/0040-rust-core-and-extension-boundary.md) §5 ·
> [`envelope.md`](./envelope.md)(信封契约)。

---

## §0 通用约定

| 项 | 约定 |
|---|---|
| 版本 | 全部 `1.0` |
| 部署形态 | 全部 `inproc`(进程内) |
| 作用域 | 一个函数一次调用处理**整个作用域目标集**(ADR-0040 §2:**批处理是 ABI 的一部分**) |
| 数值 | IEEE-754 双精度;**两边逐位相同** |
| 文本 | UTF-8 |
| 失败 | 扩展用 ABI 的错误通道返回错误码;**内核**把它映射成结构化错误 |

**读集的取法**:扩展读某个量时,拿到的是**该作用域目标集上的一整片**(逐目标对齐)。
**写集的交法**:扩展写某个量时,拿到的是**可写的一片**;写完由内核**按写掩码核对**
("声明写 X 必须真写 X"、"写了没声明的量 ⇒ 报错"、"写了别的作用对象 ⇒ 报错")。

### ABI 的两条能力通道

| 通道 | 干什么 | 违规时 |
|---|---|---|
| `get_slot(名字, 模式, 成员)` | 要一片**读**数据 | 未声明 ⇒ `UNDECLARED_READ`;别的对象 ⇒ `CROSS_TARGET_READ`;模式不符 ⇒ `MODE_MISMATCH`;成员对作用域里读成员级量没指定成员 ⇒ `AMBIGUOUS_MEMBER` |
| `set_slot(名字, 模式, 目标下标, 值)` | 要写一个**没在写集里声明**的量 | 未声明 ⇒ `UNDECLARED_WRITE`;别的对象 ⇒ `CROSS_TARGET_WRITE` |

> **快路径是零成本的**:声明过的量直接拿切片;这两条通道是给"**会犯错的扩展**"用的
> —— 它们必须**能被观察到**(否则验不了失败分类),但它们是**显式请求**,不是默认路径。

---

## §1 M-1 行为库(7 个)—— 拼接装配件

> 场景:20 个接触面 = 20 对成员(`plate_XX` + `bolt_XX`)。
> 成员级量:`seat_shift`(m,初值 0);属性 `stiffness`(N/m;板 1.0e6 / 栓 5.0e5)、`part_role`(文本 `plate`/`bolt`)。
> 成员对级量:`gap`(m)· `preload_force`(N)· `contact_state`(无量纲)· `contact_area`(m^2)· `normal_force`(N)· `friction_coeff`(无量纲)· `slip`(m);
> 属性 `nominal_gap`(m)· `tolerance`(m,0.0005)· `target_friction`(无量纲,0.3)· `contact_limit`(m,0.001)· `material`(文本 `steel`)。

### 1.1 `asm.seat_shift@1.0` —— 成员级:就位微移

| 项 | 内容 |
|---|---|
| 作用域 | 成员 |
| 读集 | `stiffness@member` |
| 写集 | `seat_shift@member` |
| 语义 | `seat_shift = 1.0e-7 / max(stiffness / 1.0e6, 1.0)` |

> **精确数值**:板(刚度 1.0e6)⇒ `1.0e-7 / 1.0` = `1e-07`;栓(刚度 5.0e5)⇒ `5e5/1e6 = 0.5` ⇒ `max(0.5, 1.0) = 1.0` ⇒ `1e-07`。

### 1.2 `asm.preload@1.0` —— 成员对级:预紧

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `nominal_gap@pair` · `stiffness@member` · `seat_shift@member` · `part_role@member` |
| 写集 | `gap@pair` · `preload_force@pair` |
| 语义 | ① 在成员对里找 `part_role == "plate"` 的那一半(取**第一个**匹配的);② `gap = nominal_gap + seat_shift`(两者都取自那**一块板**);③ `preload_force = stiffness × gap` |

> **精确数值**(好面):`gap = 0.0 + 1e-07 = 1e-07`;`preload_force = 1.0e6 × 1e-07 = 0.1`。
> **精确数值**(坏面,`nominal_gap = 0.002`):`gap = 0.002 + 1e-07 = 0.0020001`;`preload_force = 1.0e6 × 0.0020001 = 2.0001`。

### 1.3 `asm.contact_eval@1.0` —— 成员对级:接触

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `gap@pair` · `preload_force@pair` · `contact_limit@pair` |
| 写集 | `contact_state@pair` · `contact_area@pair` · `normal_force@pair` |
| 语义 | `in_contact = (gap <= contact_limit)`;`contact_state = 1 if in_contact else 0`;`contact_area = 3.14e-4 if in_contact else 0.0`;`normal_force = preload_force if in_contact else 0.0` |

> **精确数值**(好面):`1e-07 <= 0.001` ⇒ 接触 ⇒ `contact_state = 1`、`contact_area = 0.000314`、`normal_force = 0.1`。
> **精确数值**(坏面):`0.0020001 > 0.001` ⇒ 不接触 ⇒ `0` / `0.0` / `0.0`。

### 1.4 `asm.friction@1.0` —— 成员对级:摩擦

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `contact_state@pair` · `target_friction@pair` · `slip@pair` |
| 写集 | `friction_coeff@pair` · `slip@pair` |
| 语义 | `friction_coeff = target_friction if contact_state >= 1.0 else 0.0`;`slip = slip + 1.0e-6` |

> **精确数值**(好面):`friction_coeff = 0.3`;第 1 步 `slip = 0.0 + 1e-06 = 1e-06`;第 2 步 `slip = 1e-06 + 1e-06 = 2e-06`。

### 1.5 `asm.contact@1.0` —— 外部接触定义

| 项 | 内容 |
|---|---|
| 读集 | `gap@pair` · `contact_limit@pair` |
| 语义 | 若 `gap > contact_limit` ⇒ **无接触**;否则给出**一个**接触点 `{"kind": "face", "gap": gap}` |

### 1.6 `asm.gap_criterion@1.0` —— 判据:接触面容差(**一次只判一个面**)

| 项 | 内容 |
|---|---|
| 读集 | `gap@pair` |
| 语义 | `value = gap`;`threshold = params.threshold.value`(**已被内核换算到主读集的单位**);`margin = threshold - value`;若 `params.margin_cap` 存在且 `margin > margin_cap` ⇒ `margin = margin_cap` 且 `margin_saturated = true`,否则 `margin_saturated = false`;`conclusion = 成立 if value <= threshold else 不成立` |
| 见证点 | `{quantity: "gap", value, threshold, margin, margin_saturated}` |

> **精确数值**(好面,阈值 0.0005):`value = 1e-07`、`threshold = 0.0005`、`margin = 0.0005 - 1e-07 = 0.0004999`。

### 1.7 `asm.aggregate_criterion@1.0` —— **反面判据**:想把 20 个面压成"最大间隙"一个数

| 项 | 内容 |
|---|---|
| 读集 | `gap@pair` |
| 语义 | **试图读别的面的 `gap@pair`** ⇒ 能力式供给必须挡住 ⇒ `CROSS_TARGET_READ` |
| 期望 | 该判据**永远给不出结论**;相关记录是**"判不了"**;运行状态 = `invalid`(语义错误);退出码 **2** |

> **为什么必须被拒**:C2-B5 的老坑 —— "两个抓取只夹住一个,却给另一个发 PASS"。
> 机制上挡住(不是靠自觉):判据的视图**绑在它正在判定的那一个作用对象上**。

---

## §2 通用件(小场景用)

> 小场景的量:成员级变量 `slot`(m,初值 0.0)、`connected`(无量纲,初值 1);成员属性 `label`(文本 `x`);
> 成员对级变量 `pair_slot`(m,初值 0.0)。

### 2.1 `conf.setter@1.0` —— 通用写者

| 项 | 内容 |
|---|---|
| 读集 | (空) |
| 写集 | 由声明决定 |
| 语义 | 把**每一个**声明的写槽**全部目标**写成常量 `1.0` |

### 2.2 `conf.toggle@1.0` —— 反复连断

| 项 | 内容 |
|---|---|
| 读集 | `connected@member` |
| 写集 | `connected@member` |
| 语义 | `connected = 1 - connected`(在 `0`/`1` 之间翻转) |

### 2.3 `conf.criterion@1.0` —— 通用判据

| 项 | 内容 |
|---|---|
| 读集 | 由声明决定 |
| 语义 | `value` = **第一个读槽**在目标上的值;`threshold = params.threshold.value`;`margin = threshold - value`;`conclusion = 成立 if value <= threshold else 不成立` |
| 见证点 | `{quantity: 第一个读槽的量名, value, threshold, margin, margin_saturated: false}` |

### 2.4 `conf.load_time@1.0` —— 装载期扩展

| 项 | 内容 |
|---|---|
| 产出 | 成员 `gen_box`(位姿 `[0,0,0]`,`env_accept: ["inertial"]`),带变量 `slot`(m,初值 0.0);属性 `gen_limit`(m,值 1.0)挂在 `gen_box` 上,来源 `{"id": "conf.load_time", "version": "1.0"}` |

---

## §3 会犯错的扩展(能力式供给 / 写侧对账 / 失败分类)

| id | 声明 | 干的事 | 期望错误 | 分类 |
|---|---|---|---|---|
| `conf.overreach@1.0` | 读集:空 · 写集:`slot@member` | 用 `get_slot` 要一个**没声明**的量(`label@member`) | `UNDECLARED_READ` | `definition` |
| `conf.cross_target@1.0` | 读集:声明的**第一个读槽**(成员级) · 写集:声明的写槽 | 要读**另一个成员**(`m_other`)的同一个量 | `CROSS_TARGET_READ` | `definition` |
| `conf.declared_no_write@1.0` | 读集:空 · 写集:`slot@member` | **什么都不写** | `WRITE_NOT_PERFORMED` | `definition` |
| `conf.undeclared_write@1.0` | 读集:空 · 写集:`slot@member` | 用 `set_slot` 写一个**没声明**的量(`label@member`) | `UNDECLARED_WRITE` | `definition` |
| `conf.cross_target_write@1.0` | 读集:空 · 写集:`slot@member` | 用 `set_slot` 写**别的目标**的 `slot@member` | `CROSS_TARGET_WRITE` | `definition` |
| `conf.crash@1.0` | 读集:空 · 写集:`slot@member` | 直接崩(返回崩溃状态) | `EXTENSION_ERROR` | `crash` |
| `conf.bad_result@1.0` | 读集:空 · 写集:`slot@member` | 返回一个**不是对象**的结果 | `BAD_EXTENSION_RESULT` | `definition` |

> **注意**:能力式供给被突破 ⇒ **语义错误**(`definition`,退出码 **2**),**不是**资源失败、**不是**崩溃。
> 扩展自身崩溃 ⇒ `crash`(退出码 **4**)。**两者必须能分开**(铁律 8)。

---

## §4 会犯错的判据

| id | 干的事 | 期望错误 | 分类 |
|---|---|---|---|
| `conf.crash_criterion@1.0` | 判据自身崩了 | `CRITERION_ERROR` | `definition` ⇒ 退出码 **2** |
| `conf.bad_criterion@1.0` | 返回不合法���结论 | `BAD_CRITERION_RESULT` | `definition` |
| `conf.no_witness@1.0` | 返回结论但**不给见证点** | `MISSING_WITNESS` | `definition` |
| `conf.witness_outside@1.0` | 见证点引用**读集外**的量 | `WITNESS_OUTSIDE_READS` | `definition` |
| `conf.foreign_criterion@1.0` | 试图读**别的作用对象**的量 | `CROSS_TARGET_READ` | `definition` |

> **判据错 ≠ 崩**:判据自身抛错 ⇒ 该条判为 **"判不了"**,运行状态 = `invalid`(退出码 **2**),
> **进程正常退出**(C2-B1)。扩展崩 ⇒ 运行状态 = `crash`(退出码 **4**)。

---

## §5 会犯错的接触定义

| id | 干的事 | 期望错误 |
|---|---|---|
| `conf.unresolved_contact@1.0` | 给一个**未解析**的接触点(`unresolved: true`) | 无错误;但该接触事件必须进**未解析接触事件**列表(⇒ 第四槽) |
| `conf.bad_contact_result@1.0` | `contacts` 不是列表 | `BAD_EXTENSION_RESULT` |

---

## §6 两边的实现义务

| 实现 | 在哪 | 义务 |
|---|---|---|
| **Rust 内核** | [`../kernel-rs/src/fixtures.rs`](../kernel-rs/src/fixtures.rs) | 按本规格实现 `conf-v1` 的**全部**夹具;且**只能**通过 C ABI 进入内核 |

> ⚠ **2026-10-23(M2-C 纯 Rust 化)**:Python 参考实现(`fixtures_py.py`)与**差分对拍**一起退役
> ⇒ 这份规格现在只有**一份**实现;一致性靠**快照层**(逐字段比对)守住。

**验收**:Rust 侧的 `conf-v1` 产出与快照层逐字段一致 ⇒ 语义没跑偏。
