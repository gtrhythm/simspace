# 夹具扩展库规格 —— `conf-v1`

> **一句话**:验收套件要用"**会犯错的扩展**"(越权读 / 声明写却不写 / 崩 / 读别的对象)才能验
> **能力式供给**与**失败分类**。这类行为**两个实现都得有** ⇒ 它们的 **id / 版本 / 语义 / 精确数值**
> 写在这里。**这是规格的一部分,不是测试的私货。**
> 依据:[ADR-0040](../docs/adr/0040-rust-core-and-extension-boundary.md) §5 ·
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
| `conf.non_finite@1.0` | 读集:空 · 写集:声明的写槽 | 把**每一个**声明的写槽**全部目标**写成 `NaN`(**数值域违约**) | `NON_FINITE_VALUE` | `definition` |

> **注意**:能力式供给被突破 ⇒ **语义错误**(`definition`,退出码 **2**),**不是**资源失败、**不是**崩溃。
> 扩展自身崩溃 ⇒ `crash`(退出码 **4**)。**两者必须能分开**(铁律 8)。
>
> ⚠ **2026-10-24(M2-E · ADR-0041)**:新增 `conf.non_finite@1.0` —— 它**故意**写非有限值。
> 期望:内核把这次写**拒掉**(那次写**不生效**)+ 结构化错误 `NON_FINITE_VALUE`
> (分类 `definition` ⇒ 退出码 **2**);**状态里不许留下 NaN**(信封必须是合法 JSON)。
> 钉住它的用例:`runtime-non-finite-write-rejected`。

---

## §4 会犯错的判据

| id | 干的事 | 期望错误 | 分类 |
|---|---|---|---|
| `conf.crash_criterion@1.0` | 判据自身崩了 | `CRITERION_ERROR` | `definition` ⇒ 退出码 **2** |
| `conf.bad_criterion@1.0` | 返回不合法���结论 | `BAD_CRITERION_RESULT` | `definition` |
| `conf.no_witness@1.0` | 返回结论但**不给见证点** | `MISSING_WITNESS` | `definition` |
| `conf.witness_outside@1.0` | 见证点引用**读集外**的量 | `WITNESS_OUTSIDE_READS` | `definition` |
| `conf.foreign_criterion@1.0` | 试图读**别的作用对象**的量 | `CROSS_TARGET_READ` | `definition` |
| `conf.non_finite_result@1.0` | 见证点的裕度写成 `NaN`(返回值**不是合法 JSON**) | `NON_FINITE_RESULT` | `definition` |

> **判据错 ≠ 崩**:判据自身抛错 ⇒ 该条判为 **"判不了"**,运行状态 = `invalid`(退出码 **2**),
> **进程正常退出**(C2-B1)。扩展崩 ⇒ 运行状态 = `crash`(退出码 **4**)。
>
> ⚠ **2026-10-24(M2-E · ADR-0041)**:新增 `conf.non_finite_result@1.0` —— 它**故意**在见证点里
> 写一个裸的 `NaN`。期望:内核**拒收**这个返回值(裸 `NaN` 不是合法 JSON)⇒ 该条判为 **"判不了"**
> + 结构化错误 `NON_FINITE_RESULT`;**信封仍然是合法 JSON**。
> 钉住它的用例:`runtime-envelope-is-always-valid-json`。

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

---

## §7 散热器 + 风扇的行为库(5 个)—— 走查手册主线 B

> ⚠ **2026-10-24(走查手册轮)追加**:这一节是**追加**,不改 §1–§6 的任何既有内容。
>
> **为什么要有这一节**:走查手册的主线 B 要把"散热器 + 风扇"**真的跑起来** ⇒ 需要新的外部行为。
> 行为库是**外置的** ⇒ **框架一行没改**,只加夹具(规格的一部分)。
>
> **场景来源**:`docs/CASES.md` §8 M-1(拼接装配件)与 N-1(场作为空间对象)/ N-2(真正的连续场) ·
> 配方与结论:`docs/design/expression-matrix.md` §1(B-5 行 / N-1 行 / N-2 行)。
>
> **命名**:`conf.` 前缀 = 与 §2 的通用件同族;`asm.` 前缀 = §1 的 M-1 行为库(装配)。

### 7.0 这套行为库用到的量(声明在**定义**里,不在夹具里)

| 量 | 归属 | 谁写 | 语义 |
|---|---|---|---|
| `rpm` | 成员(属性) | —(只读) | 风扇转速(1/s) |
| `part_role` | 成员(属性) | —(只读) | 成员在成员对里的角色(`fan` / `core`) |
| `fan_flow` | 成员(变量) | `conf.fan_curve` | 风扇风量(m^3/s) |
| `fan_dp` | 成员(变量) | `conf.fan_curve` | 风扇压升(Pa) |
| `path_dp` | 成员对(变量) | `conf.channel` | 风道压降(Pa) |
| `path_flow` | 成员对(变量) | `conf.channel` | 风道流量(m^3/s) |
| `v` | 成员对(变量) | `conf.air_flow` | 风道里的风速(m/s) |
| `temp_rise` | 成员对(变量) | `conf.air_flow` | 空气温升(K) |
| `blade_load` | 成员对(变量) | `conf.fan_force` | 叶片受力(N) |
| `channel_R` | 成员对(属性) | —(只读) | 风道线性阻力(Pa·s/m^3) |
| `path_area` | 成员对(属性) | —(只读) | 风道截面积(m^2) |
| `path_length` | 成员对(属性) | —(只读) | 平流特征长度(m) |
| `air_dt` | 成员对(属性) | —(只读) | 平流时间步(s) |
| `core_heat` | 成员对(属性) | —(只读) | 芯排放出的热量(W) |
| `rho` | 成员对(属性) | —(只读) | 空气密度(kg/m^3) |
| `cp` | 成员对(属性) | —(只读) | 空气比热(J/(kg·K)) |
| `cd` | 成员对(属性) | —(只读) | 叶片阻力系数(无量纲) |
| `blade_area` | 成员对(属性) | —(只读) | 叶片受风面积(m^2) |
| `required_flow` | 成员对(属性) | —(只读) | 额定风量(设计要求,m^3/s) |

> ⚠ **属性是只读的**:上表里"属性"那几行的值只能由**定义**给出(装载期),运行期改不了
> ⇒ 运行期要变的量必须是**成员变量**且**写者唯一**。

### 7.1 `conf.fan_curve@1.0` —— 风扇曲线(转速 ⇒ 风量 / 压升)

| 项 | 内容 |
|---|---|
| 作用域 | 成员 |
| 读集 | `rpm@member` |
| 写集 | `fan_flow@member` · `fan_dp@member` |
| 语义 | `fan_flow = k_curve * rpm`;`fan_dp = k_fan * rpm * rpm` |

> **精确数值**:`k_curve = 0.01 m^3/s per (1/s)`;`k_fan = 0.02 Pa*s^2 per (1/s)^2`。
>
> **算例**(`rpm = 30`,即 1800 rpm):`fan_flow = 0.01 * 30 = 0.3` m^3/s;`fan_dp = 0.02 * 900 = 18` Pa。
> (`0.3 m^3/s` 对一只 1800 rpm 的小风机、`18 Pa` 压升 —— 量级说得通。)

### 7.2 `conf.channel@1.0` —— 风道(压差 ⇒ 流量)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `fan_dp@member` · `part_role@member` · `channel_R@pair` |
| 写集 | `path_dp@pair` · `path_flow@pair` |
| 语义 | ① 在成员对里找 `part_role == "fan"` 的那一半(取**第一个**匹配的);② `path_dp = ` 那一半的 `fan_dp`;③ `path_flow = path_dp / channel_R`;若一对里**没有** `part_role == "fan"` 的成员 ⇒ `BAD_EXTENSION_RESULT` |

> **精确数值**:`channel_R = 60 Pa*s/m^3`(由**定义**给出,不是夹具常量)。
>
> **算例**(`fan_dp = 18` Pa):`path_dp = 18` Pa;`path_flow = 18 / 60 = 0.3` m^3/s。
>
> ⚠ **为什么按 `part_role` 找、而不是"取第一个成员"**:
> 成员对按 **id 字典序**规范(`core_01` < `fan_01` ⇒ 前者是 `member_a`)——
> **"第一个成员"由名字决定,不由声明顺序决定** ⇒ 按角色找才稳。
> 这与 §1.2 `asm.preload` 找 `part_role == "plate"` 是同一个写法。
>
> ⚠ **成员对作用域里读成员级量 ⇒ 两片布局**:先所有目标的**第一个**成员,再所有目标的**第二个**成员。
> 读 `fan_dp@member` 与 `part_role@member` 各占**两片** ⇒ 夹具按 `member_offset` 取对应那一片。

### 7.3 `conf.air_flow@1.0` —— 一维平流(空气:风速 + 温升)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `path_flow@pair` · `v@pair` · `air_dt@pair` · `path_length@pair` · `path_area@pair` · `core_heat@pair` · `rho@pair` · `cp@pair` |
| 写集 | `v@pair` · `temp_rise@pair` |
| 语义 | ① `v_up = path_flow / path_area`(风道平均风速 = 上游来流);② `v ← v + air_dt * (v_up - v) / path_length`(一维平流 / 松弛);③ `temp_rise ← temp_rise + air_dt * core_heat / (rho * path_flow * cp)`(热平衡 ⇒ 温升) |

> **精确数值**:`air_dt = 0.01 s`;`path_length = 0.2 m`;`path_area = 0.02 m^2`;
> `core_heat = 400 W`;`rho = 1.2 kg/m^3`;`cp = 1005 J/(kg*K)`。
>
> **算例**(`path_flow = 0.3` m^3/s):
> ① `v_up = 0.3 / 0.02 = 15` m/s;② 每个子步 `v += 0.01 * (15 - v) / 0.2`,即 `v += 0.05 * (15 - v)`
> ⇒ 松弛因子 `0.95`;100 个子步后 `v = 15 * (1 - 0.95^100) ≈ 14.9112` m/s;
> ③ 每个子步 `temp_rise += 0.01 * 400 / (1.2 * 0.3 * 1005) = 0.0110558...` K
> ⇒ 100 个子步后 `temp_rise ≈ 1.10558` K。

### 7.4 `conf.fan_force@1.0` —— 抽风力(局部风速 ⇒ 叶片受力)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `v@pair` · `cd@pair` · `rho@pair` · `blade_area@pair` |
| 写集 | `blade_load@pair` |
| 语义 | `blade_load = cd * rho * blade_area * v * v` |

> **精确数值**:`cd = 1.2`;`rho = 1.2 kg/m^3`;`blade_area = 0.05 m^2`。
>
> **算例**(`v = 14.9112` m/s):`blade_load = 1.2 * 1.2 * 0.05 * 14.9112^2 ≈ 16.0085` N。

### 7.5 `conf.min_criterion@1.0` —— 判据:**下限**(值 ≥ 阈值 ⇒ 成立)

| 项 | 内容 |
|---|---|
| 读集 | 由声明决定(取**第一个读槽**) |
| 语义 | `value` = 第一个读槽在目标上的值;`threshold = params.threshold.value`;`margin = value - threshold`;`conclusion = 成立 if value >= threshold else 不成立` |
| 见证点 | `{quantity: 第一个读槽的量名, value, threshold, margin, margin_saturated: false}` |

> **为什么要有它**:`conf.criterion` / `asm.gap_criterion` 的比较方向都是 **`value <= threshold`**(上限)。
> 而"**总风量达标**"是**下限**(`风量 >= 额定风量`)⇒ 没有下限判据就表达不了。
>
> ⇒ 这正是"**判据是外部程序**"的用处:**加一个下限判据不需要改框架一行**。
>
> **算例**(`value = 0.3` m^3/s,`threshold = 0.25` m^3/s):`margin = 0.3 - 0.25 = 0.05`;`conclusion = 成立`。

### 7.6 这一节与提示词建议值的差异(诚实记账)

| 项 | 提示词建议 | 本节取值 | 原因 |
|---|---|---|---|
| `k_curve` | `0.01 m^3/s per rpm` | **同** `0.01 m^3/s per (1/s)` | — |
| `k_fan` | `0.02 Pa*s^2/rpm^2` | **同** `0.02 Pa*s^2 per (1/s)^2` | — |
| `R` | `0.5 Pa*s/m^3` | **`60 Pa*s/m^3`** | 用提示词的 `0.5` 时,`rpm = 30` 下风道流量 `= 18 / 0.5 = 36 m^3/s`,比风扇自己产的 `0.3 m^3/s` **大 120 倍** —— 物理上说不通。取 `60` 时 `path_flow = 0.3 = fan_flow`,**1800 rpm 正好是风扇曲线与风道阻力的联立平衡点**,数字自洽。 |
| `L` · `dt` | `0.2 m` · `0.01 s` | **同** | — |
| `C_d` · `rho` · `A` | `1.2` · `1.2 kg/m^3` · `0.05 m^2` | **同** | — |
| 夹具个数 | 至多 4 个 | **5 个**(多一个 `conf.min_criterion`) | 下限判据在现有夹具库里没有 ⇒ "总风量达标"表达不了。**框架仍然一行没改** —— 只是行为库多了一个外部程序。 |

### 7.7 钉住它们的用例

| 用例 | 钉住什么 |
|---|---|
| `app-radiator-fan-lumped` | 粗粒度:风扇曲线 + 风道阻力 ⇒ **总风量达标**(下限判据) |
| `app-radiator-fan-fine` | 细粒度:一维平流 + 抽风力 ⇒ **温升**在限值内;风速/推力在状态记录里可见 |
| `app-assembly-bolted-plates` | 拼接装配件:就位微移 → 预紧 → 接触 → 摩擦 ⇒ **逐面**看见"接触了 + 有受力 + 有摩擦" |

### 7.8 `conf.cross_heat@1.0` —— 邻座互热(声明期关系对上的跨成员影响)

> ⚠ **2026-10-25(非局部落成轮)追加**:这一节是**追加**,不改 §1–§7 的任何既有内容。
>
> **它对应的是配方①**([`../docs/USAGE.md`](../docs/USAGE.md) §8.1 的"**装载期把可能的邻居落成声明的关系对**")
> ⇒ 这一节是**把配方①从"写得出"变成"跑过了"**的那一半。
>
> **为什么要有它**:非局部(邻域 / 影响半径)在框架里**没有第三种归属键**
> ⇒ 只能落成**声明的关系对**(配方①)。这条行为就是"**关系对上的跨成员影响**"。
> 配方②(一次调用内做全局计算)**本轮不做** —— 它把**并行度压到 1** ⇒ 是 **M3 的考题**。

| 项 | 内容 |
|---|---|
| 作用域 | **成员对** |
| 读集 | `core_temp@member`(两个成员的温度)· `coupling@pair` · `cross_heat_total@pair` |
| 写集 | `cross_heat@pair` · `cross_heat_total@pair` |
| 语义 | ① `cross_heat = coupling * |core_temp[a] - core_temp[b]|`(幅度;**用绝对值** ⇒ 与成员对的排序无关)<br>② `cross_heat_total ← cross_heat_total + cross_heat`(逐对累计 —— **关系级历史**) |

> ⚠ **本夹具里没有常量** —— 数值全在**定义**里(属性 · 只读 · 装载期给定):
> `core_temp`(`core_01` 340 K · `core_02` 360 K · `core_03` 320 K)与
> `coupling`(0.5,无量纲)。
> ⇒ 换一组温度 / 耦合强度 ⇒ **只改定义 JSON**,夹具一行不改。
> (这也是"属性 = 不变的描述量"的用处:工况给定的东西不该由扩展重算。)

> **算例**(`core_temp` = 340 / 360 / 320 K,`coupling` = 0.5):
> `nbr_01 = (core_01, core_02)`:`|340 - 360| = 20` ⇒ `cross_heat = 0.5 * 20 = 10` W;
> `nbr_02 = (core_02, core_03)`:`|360 - 320| = 40` ⇒ `cross_heat = 0.5 * 40 = 20` W。
> 跑 **3 步** ⇒ `cross_heat_total` = **30 W** / **60 W**(逐对一份 —— 不是全体一份)。
>
> **物理上说得通吗**:三块芯工作在 340 / 360 / 320 K(环境约 300 K);
> 邻座温差 20 K 与 40 K,耦合强度 0.5 ⇒ 互热 10 W 与 20 W;
> 累计 3 步 ⇒ 30 W 与 60 W —— 相对每块芯自身散热的 200–600 W 量级,这是其中一小股。

> ⚠ **成员对的排序**:`nbr_01` 的两个成员按 **id 字典序**规范 ⇒ `core_01` 是第一个
> (`core_01` < `core_02`)。本夹具**用绝对值** ⇒ 顺序**不影响结果**;
> 但**别把它当规律** —— 要区分"谁热谁冷"时得另想办法
> (例如像 `asm.preload` 那样**按角色找**)。
>
> ⚠ **成员对作用域里读成员级量 = 两片**:先所有目标的**第一个**成员,再所有目标的**第二个**成员
> ⇒ 夹具按 `member_offset` 取对应那一片(与 `conf.channel` 同一个坑)。

### 7.9 钉住它的用例

| 用例 | 钉住什么 |
|---|---|
| `app-radiator-neighbor-heat` | 邻座互热:声明期落成的邻居关系对 ⇒ **逐对**一条四槽记录(2 对 = 2 条)+ **逐对**一份累计(`cross_heat_total` = 3 × `cross_heat`);状态记录里 `owner_kind = pair` · `target_id = nbr_01` / `nbr_02` |

---

## §8 声明式公式(`conf.formula` / `conf.formula_rounded`)—— **材质律作为函数**

> ★ 这一节是 **ADR-0034 §2**"材料…**作为里面的函数来存在**"的落地(X2)。
> 以前材质律(滤材压降 / 风机自由风量 / 区域收敛)**只能折成通用函数的参数**
> ⇒ 换一种材料就要**改通用函数**。
> 现在:**一条材质律 = 一条公式 + 一张参数表 + 一份量纲声明**,写在场景 JSON 里。

### 8.1 参数表

| 键 | 是什么 |
|---|---|
| `formula` | **公式文本**(语法见 §8.2) |
| `inputs` | 变量名 ⇒ **输入量**:`{quantity, mode, dim}`(`dim` 必填) |
| `constants` | 变量名 ⇒ **常量**:`{value, dim}`(`dim` 可省 ⇒ 无量纲) |
| `output` | 输出量:`{quantity, mode, dim}`(`dim` 必填) |
| 其余键 | **无量纲**常量(简写形式) |

> **函数的 `params` 原样交给扩展** ⇒ 内核**不解释公式** ⇒
> **换实现只改 `impl.id` 一行**。

### 8.2 表达式语法(只有这一份规格)

```text
expr    := term (('+' | '-') term)*
term    := unary (('*' | '/' | '%') unary)*
unary   := ('-' | '+')? power
power   := primary ('^' unary)?          -- 右结合
primary := number | ident | ident '(' expr (',' expr)* ')' | '(' expr ')'
```

| 项 | 约定 |
|---|---|
| 数字 | 十进制;**允许科学计数法**(`1.7e-3`) |
| 名字 | 字母 / 数字 / 下划线 |
| 函数 | `sqrt` `abs` `min` `max` `pow` `exp` `ln` `log10` `sin` `cos` `tan` `floor` `ceil` |
| **没有** | 赋值 · 条件 · 循环 ⇒ **公式是纯函数**(可复核、可复算) |

### 8.3 量纲规则(与 ADR-0041 / 装载期 `DIMENSION_MISMATCH` 同一套机制)

| 规则 | 说明 |
|---|---|
| 每个变量都带一个量纲 | 常量 ⇒ 无量纲;输入量 ⇒ `inputs.<名>.dim` |
| `+` / `-` | 两项量纲**必须相容**(指数向量相同) |
| `*` / `/` | 量纲相乘 / 相除 |
| `^` | 指数**必须无量纲**;底**无量纲** ⇒ 任意指数;底**带量纲** ⇒ 指数**必须是已知的整数** |
| `sqrt` | 底带量纲 ⇒ 指数必须**偶数**(否则"开不了方") |
| `exp` `ln` `log10` `sin` `cos` `tan` | 参数**必须无量纲** |
| 结果 | 必须与 `output.dim` **相容** ⇒ 不相容 ⇒ 结构化错误 `DIMENSION_MISMATCH` |

> **装载期**(`loader.rs`):`params.inputs.<名>.dim` 必须与**那个量在定义层声明的量纲**
> 是**同一个单位**(不只是相容)⇒ 单位差一个 10^k 就会算错 ⇒ 同样报 `DIMENSION_MISMATCH`。
>
> **算的时候**:值先换算成**基单位**再算,结果再换算回 `output.dim` 的单位。

### 8.4 语义与失败

| 项 | 约定 |
|---|---|
| 批处理 | **一次调用 = 整个作用域目标集**(ADR-0040)⇒ 公式对**整批目标**求值 |
| 能力式供给 | 只读**读集里声明过**的量(没有 ⇒ `UNDECLARED_READ`) |
| 写侧对账 | 声明写 X 必须真写 X(没写 ⇒ `WRITE_NOT_PERFORMED`) |
| 数值域 | 结果**必须有限**(ADR-0041)⇒ 不是有限数 ⇒ `NON_FINITE_VALUE` |
| 除数为 0 / 负数开方 | 报结构化错误,**不**静默给值 |

### 8.5 `conf.formula` vs `conf.formula_rounded`

| id | 差别 |
|---|---|
| `conf.formula` | 结果原样写出 |
| `conf.formula_rounded` | 结果**四舍五入到 3 位小数**后写出 |

> ★ 存在的意义:**证明"换实现只改 `impl.id` 一行"**(ADR-0034 §2)——
> 见证点随之改变,而信封的 `provenance.extensions` **看得出用的是哪个实现**。

### 8.6 三条真材质律(实测算例)

| 材质律 | 公式 | 输入 | 输出 | 算例 |
|---|---|---|---|---|
| ① 滤材压降 | `k * (v / v_ref) ^ n` | `v`=`face_velocity`(m/s)· `v_ref`(m/s)· `k`=`filter_k`(Pa) | `filter_dp`(Pa) | `30 × (0.9/0.6)^1.7` = **59.76905579745004** |
| ② 风机自由风量 | `phi * u_tip * A` | `u_tip`(m/s)· `A`=`blade_area`(m^2) | `fan_free_flow`(m^3/s) | `0.35 × 12 × 0.01` = **0.041999999999999996** |
| ③ 区域总压降 | `filter_dp + zeta * 0.5 * rho * v * v` | `filter_dp`(Pa)· `rho`(kg/m^3)· `v`(m/s) | `region_dp`(Pa) | `59.76905579745004 + 1.2×½×1.2×0.9²` = **60.352255797450034** |

> ★ 见证点与**手算逐位相同**(IEEE-754 双精度,两边逐位相同)。
> ③ 读 ① 的输出 ⇒ 两层 ⇒ 不触发 `LAYER_CONFLICT`。

### 8.7 钉住它们的用例

| 用例 | 钉住什么 |
|---|---|
| `app-formula-material-laws` | 三条真材质律由**声明式公式**承载;见证点与**手算逐位相同** |
| `app-formula-channel-equivalent` | 同一条风道流量律:通用函数 `conf.channel` 与公式 `conf.formula` 的见证点**逐位一致**(0.3 m^3/s) |
| `app-formula-swap-implementation` | **换实现只改 `impl.id` 一行** ⇒ 见证点从 `59.76905579745004` 变成 `59.769`;信封 `provenance.extensions` 看得出用的是哪个实现 |

---

## §9 激光雕刻机行为库 `le-v1`(走查手册主线 C)

> **一句话**:这一节是**行为库的规格** —— 机器的**行为**(运动、观测、校正、材料响应)在框架里
> 怎么算、算到什么数,写在这里;实现是 [`../kernel-rs/src/le_v1.rs`](../kernel-rs/src/le_v1.rs),
> 机器的**装配与选型**(零件、行程、功率)在
> [`../apps/laser-engraver/MODEL.md`](../apps/laser-engraver/MODEL.md)。
>
> ★ **为什么这一节在框架的规格文件里**:夹具扩展库是**规格的一部分**
> (README §8 纪律 2)—— 行为库的 id / 版本 / 作用域 / 读写集 / 语义 / 精确数值都在这里。
>
> ★ **六条基本约定**(机器的建模约定,详见 MODEL.md §0):
>
> | # | 约定 |
> |---|---|
> | C1 | 长度一律 SI(m),时间 s,温度 K,功率 W,能量 J,无量纲写 `null` |
> | C2 | 每个真实零件 = 一个**成员**;不变的规格 = **属性**,会变的 = **成员变量**(写者唯一) |
> | C3 | 四条轴(X/Y/Z/A)共用**同一套量名与同一套行为**;A 轴只是 `motion="rotary_screw"` 的另一个轴 |
> | C4 | A 轴用"参考半径处的弧长"(m)计量 ⇒ 四条轴量纲统一 |
> | C5 | 运动学与标定状态挂在 **(轴, 头) 成员对**上;跨成员的影响挂在**成员对**上(框架的原生归属键) |
> | C6 | 闭环(测量 → 校正 → 运动)折进**一个**行为函数(依赖图必须无环),内部做**一步延迟** |
> | C8 | 噪声是**确定性伪噪声**(由 `作用对象标识 + 时刻` 的哈希导出)⇒ 同参数 ⇒ 同一信封 |

### 9.1 `le.gcode_motion@1.0` —— 成员级:轨迹生成(梯形速度剖面)

| 项 | 内容 |
|---|---|
| 作用域 | 成员(谓词 `in_group("axis")`)⇒ 4 条轴 |
| 读集 | `pos_target@member` `cmd_vel@member` `prog_index@member`(自读自写)· 属性 `max_speed` `max_accel` `lead` `steps_per_rev` `microsteps` `travel` |
| 写集 | `pos_target@member` `cmd_vel@member` `prog_index@member` |
| `params` | `{"program": {"x": […], "y": […], "z": […], "a": […]}}` —— 每条轴一串**路点** |
| 语义 | ① 取本轴的路点串(先试完整标识 `axis_x`,再试短名 `x`);② ★ **路点给的是"行程的比例"(0…1)**,按本轴的 `travel` 属性换算成绝对位置;③ `prog_index` 指向当前路点;④ 梯形速度剖面:`v ← min(v + a·dt, v_max, |Δ|/dt)`(换向时先把速度拉回 0);⑤ `pos_target ← pos_target + v·dt`;⑥ 到位(`|Δ| < q/2`,`q = lead/(steps_per_rev·microsteps)`)⇒ `prog_index += 1`、`v ← 0`;⑦ 路点走完 ⇒ 停在最后一个路点、`v ← 0` |

> ★ **为什么路点用比例**:换机器尺寸(20 cm ↔ 50 cm)只改 `travel` 属性,刀路不用改。
> ★ **为什么要有这个函数**:轨迹是"外部给定的加工过程"(G 代码 / 刀路)⇒ 属于外部函数;
> 用 `params` 装路点 ⇒ **换一张加工路径不用改行为库一行**。

### 9.2 `le.laser_heat@1.0` —— 成员级:一阶滞后热状态(+ 降额)

| 项 | 内容 |
|---|---|
| 作用域 | 成员(谓词 `eq(part_role@member, "head")`)⇒ 只有头 |
| 读集 | `head_temp@member` · 属性 `laser_power` `duty` `thermal_res` `thermal_tau` `ambient_temp` `derate_start` `derate_span` |
| 写集 | `head_temp@member` `beam_power@member` |
| 语义 | ① `P_eff = laser_power · duty`(W);② `T ← T + (dt/τ)·(T_ss − T)`,`T_ss = ambient_temp + P_eff · thermal_res`;③ **热降额**:`beam_power = P_eff · derate`,`derate = 1`(当 `head_temp ≤ derate_start`)否则 `max(0, 1 − (head_temp − derate_start)/derate_span)` |

> ★ **"热节点"只有一个**:框架的依赖图要求"同层的两个行为读写集不相交"(**含读读相交**)
> ⇒ 头 / 机架 / 投影头三份热声明只要读同一个属性名就必然撞层 ⇒ 用**集中热源代理模型**:
> 全机共用头的温度节点,机架与投影头的温升用等效热阻折进同一个节点(MODEL.md 的取舍 T3)。
> ★ 头的温度同时驱动:丝杠热伸长(经 `thermal_coeff`)· 机架倾斜(经 `tilt_coef`)· 投影头自身的漂移(经 `proj_tilt_drift`)。

### 9.3 `le.gantry_tilt@1.0` —— 成员级:机架热倾斜(真值)

| 项 | 内容 |
|---|---|
| 作用域 | 成员(谓词 `eq(part_role@member, "head")`)⇒ 只有头(写的是头的变量) |
| 读集 | `head_temp@member` · 属性 `ambient_temp` `tilt_coef` |
| 写集 | `tilt_x@member` `tilt_y@member` |
| 语义 | `tilt_x = tilt_coef · (head_temp − ambient_temp)`;`tilt_y` 同理 |

> 物理:龙门两侧受热不均 ⇒ 头相对床面**倾斜** ⇒ 头的相机**分不清"平移"和"歪了"**(见 9.5)。

### 9.4 `le.projector_pose@1.0` —— 成员对级:投影头测头的姿态

| 项 | 内容 |
|---|---|
| 作用域 | **成员对**(谓词 `eq(proj_pair_role@pair, "head_projector")`)⇒ 头 × 投影头 |
| 读集(成员级 · 两片) | 头那半:`tilt_x` `tilt_y` `head_temp` `ambient_temp` `span`;投影头那半:`projector_temp`(无 ⇒ 用 `head_temp` 代理)`proj_installed` `proj_sigma` `proj_tilt_bias` `proj_tilt_drift` |
| 读集(对级) | `proj_pair_role@pair` |
| 写集(成员级) | `tilt_meas_x@member` `tilt_meas_y@member` —— **写在头那半** |
| 语义 | ① **`proj_installed == 0`(没装投影头)⇒ `tilt_meas_x = tilt_meas_y = 0`**(姿态未知,机器不知道自己歪了);② 装了 ⇒ `tilt_meas_x = tilt_x + 噪声(σ = proj_sigma) + 偏置`,`偏置 = proj_tilt_bias + proj_tilt_drift · (head_temp − ambient_temp)`;③ `tilt_y` 同理(噪声用不同的盐值) |

> ★ **这一条就是"有没有投影头"的差别**:装了 ⇒ 头知道自己歪了多少 ⇒ 标定能把倾斜偏置**消掉**;
> 没装 ⇒ 偏置留在误差里(见 9.5 第七步)。
> ★ **为什么是成员对**:投影头装在**固定机架**上,读的是头的变量、写的是头的变量 ⇒ 跨成员 ⇒ 成员对。

### 9.5 `le.axis_closed_loop@1.0` —— 成员对级:轴的闭环(运动 + 观测 + 校正)

| 项 | 内容 |
|---|---|
| 作用域 | **成员对**(谓词 `eq(axis_role@pair, "axis")`)⇒ 头 × 每条轴 |
| 读集(对级) | `pos_act` `backlash_err` `lost_err` `cal_corr` `cal_dist` `dir_state` `cal_interval` `cal_temp_delta` `cal_temp` |
| 读集(成员级) | 轴那半:`pos_target` `cmd_vel` · 属性 `lead` `steps_per_rev` `microsteps` `backlash` `pitch_err_ppm` `thermal_coeff` `axial_compliance` `cut_force` `holding_torque` `tilt_coupling` `travel`;头那半:`head_temp` `tilt_x` `tilt_meas_x` · 属性 `ambient_temp` `cam_sigma` |
| 写集(对级) | `pos_act` `pos_prev` `backlash_err` `pitch_err` `thermal_err` `defl_err` `lost_err` `tilt_err` `err_total` `err_abs` `cam_obs` `cal_corr` `cal_new` `cal_resid` `cal_dist` `dir_state` `cal_temp` |
| 步距 | `q = lead / (steps_per_rev · microsteps)` |

**逐步语义**(逐条可复核):

| 步 | 做什么 |
|---|---|
| ① 取输入 | 全部先读进局部变量,再算,最后统一写 |
| ② 驱动位置 | `pos_drive = pos_target + cal_corr_old`;**行程限位** `[0, travel]` ⇒ 顶到限位时置"限位"标志 |
| ③ 失动量 | `d = pos_drive − pos_act_old`;`d ≠ 0` 时:换向(`sign(d) ≠ dir_state`)⇒ `backlash_err = backlash · sign(d)`;同向 ⇒ `backlash_err = backlash_err − sign(d)·min(|backlash_err|, |d|)`;`d = 0` ⇒ 不变 |
| ④ 误差项 | `pitch_err = pitch_err_ppm·1e-6·pos_drive`;`thermal_err = thermal_coeff·(head_temp − ambient)·pos_drive`;`defl_err = axial_compliance·cut_force`;`tilt_err = coupling·tilt_x`(**只作报告量**);`lost_err`:需要的力矩 `|cut_force|·lead/(2π) > holding_torque` ⇒ 每个子步丢一个步距(`lost_err − q`) |
| ⑤ 实际位置 | `pos_act = pos_drive − backlash_err − pitch_err − thermal_err − defl_err + lost_err` ⇒ **倾斜不在这里**(倾斜是**观测**的偏置,见 ⑦) |
| ⑥ 总误差 | `err_total = pos_act − pos_target`;`err_abs = |err_total|`(非负 ⇒ `agg: "max"` 才是"全程最大误差") |
| ⑦ 相机观测 | `cam_obs = pos_act + 噪声(σ = cam_sigma) + coupling·tilt_x` ⇒ ★ **头歪了 ⇒ 靶标在像面上偏了 `coupling·θ` ⇒ 机器分不清"平移"和"歪了"** |
| ⑧ 标定 | 触发条件(**距离** `cal_dist ≥ cal_interval` **或** **温升** `|head_temp − cal_temp| ≥ cal_temp_delta`(`cal_temp_delta ≤ 0` ⇒ 关掉温度触发);**顶在行程限位上时不触发**);触发时:① `observed = cam_obs − coupling·tilt_meas_x`(扣掉已知的姿态偏置);② ★ **累积**:`cal_new = cal_corr_old − (observed − pos_target)`;③ `cal_dist ← 0`、`cal_temp ← head_temp`;④ `cal_resid = |噪声| + |coupling·(tilt_x − tilt_meas_x)|`;未触发时 `cal_new = cal_corr_old`、`cal_resid = |cam_obs − pos_act|` |
| ⑨ 写回 | 一次写回全部 17 个量(写掩码必须全置位) |

> ★ **"累积"这一条是"消除累积误差"能成立的关键**:
> 校正量是**命令偏移**;控制器知道它自己命令了多少 ⇒ 能反解出机械误差并补进命令
> ⇒ `K_new = K_old − 观测到的偏移` ⇒ 不累积就会**来回振荡**(误差停在两个值之间)。
> ★ **一步延迟**:第 ⑧ 步算出来的 `cal_new` **下一轮**才生效(`cal_corr`)。
> ⇒ 这与真实机器一致:**你标定一次,校正在下一次走刀时生效**。
> ★ **标定的两个触发条件**:光有"按距离"不够 —— 机器**停下来**继续发热时误差照样长。
> ⇒ 距离(导程误差的兜底)+ 温升(热漂移的兜底),这正是真机器的 SOP。
> ★ **限位时不标定**:轴顶在限位上时,观测反映的是"限位"而不是"误差"
> ⇒ 拿它改校正量会让校正量**发散**。

### 9.6 `le.laser_cut@1.0` —— 成员对级:材料响应(能量 → 切缝 / 刻深 / 分辨率)

| 项 | 内容 |
|---|---|
| 作用域 | **成员对**(谓词 `eq(work_role@pair, "work")`)⇒ 头 × 工件 |
| 读集(成员级 · 两片) | 头那半:`beam_power` `beam_dia` `feed_rate`;工件那半:`absorbance` `thickness` `engrave_energy` `cut_energy` `kerf_factor` |
| 写集(对级) | `energy_density@pair` `engrave_res@pair` `kerf@pair` `mark_depth@pair` |
| 语义 | ① `E = beam_power · absorbance / (feed_rate · beam_dia)`(J/m²);② `engrave_res = max(beam_dia, kerf)`;③ `kerf = beam_dia · kerf_factor · sqrt(max(0, E / cut_energy))`;④ `mark_depth = thickness · min(1, E / engrave_energy)` |

> ★ **读的是 `beam_power` 而不是 `laser_power`**:前者是**热降额之后**的光功率
> ⇒ 材料模型用的是"真正打到工件上的功率";且它与 `le.laser_heat` 形成真实的依赖。
> ★ `engrave_res`(**光学/材料分辨率**)与 `err_total`(**定位误差**)是两个不同的量、两个不同的判据 —— 别混。

### 9.7 `le.abs_criterion@1.0` —— 判据:绝对值上限

| 项 | 内容 |
|---|---|
| 读集 | 由声明决定(取**第一个**读槽) |
| 语义 | `value = |第一个读槽的值|`;`threshold = params.threshold.value`;`margin = threshold − value`;`conclusion = 成立 if value ≤ threshold else 不成立` |
| 见证点 | `{quantity: 第一个读槽的量名, value: **绝对值**, threshold, margin, margin_saturated: false, dimension}` |

> **为什么要有它**:`conf.criterion` 判的是 `value ≤ threshold`(**有符号**)⇒ 负的误差会被放过。
> 误差类判据必须先取绝对值。

### 9.8 精确数值(手算逐位可复核)

> 取默认机器(精细档):`travel` = 0.2 / 0.2 / 0.1 m,`lead` = 0.008 m/rev,`steps_per_rev` = 200,
> `microsteps` = 16 ⇒ **步距 `q` = 0.008/(200·16) = 2.5e-6 m**;
> `backlash` = 5e-5 m,`pitch_err_ppm` = 100,`thermal_coeff` = 1.15e-5 1/K,
> `cam_sigma` = 1e-5 m,`coupling`(= `tilt_coupling`) = 0.15 m,`cut_force` = 2 N,
> `holding_torque` = 0.363,`ambient_temp` = 293.15 K,`laser_power` = 20 W,`duty` = 1,
> `beam_dia` = 5e-5 m,`feed_rate` = 0.25 m/s,`absorbance` = 0.35,
> `engrave_energy` = 3e5 J/m²,`cut_energy` = 1.9e6 J/m²,`kerf_factor` = 1.6。
> (★ 材料阈值取自零件目录 `mat-birch-plywood` 的能量密度区间中值 —— 见
> [`../../apps/laser-engraver/catalog/audit.md`](../../apps/laser-engraver/catalog/audit.md)。)

| 量 | 手算 | 值 |
|---|---|---|
| 步距 `q` | `0.008 / (200 × 16)` | **2.5e-6** m |
| 切缝 `kerf`(20 W/250 mm/s,桦木胶合板) | `5e-5 × 1.6 × sqrt(E/1.9e6)`,`E = 20×0.35/(0.25×5e-5) = 5.6e5` | **4.343173712245095e-5** m |
| 雕刻分辨率 `engrave_res` | `max(5e-5, kerf)` | **5e-5** m(判据 ≤ 1e-4 ⇒ 成立)⇒ ★ **线宽的下限是光斑本身**,不是切缝 |
| 355 nm 档的分辨率 | `beam_dia = 1.5e-4` ⇒ `engrave_res = max(1.5e-4, kerf)` | **1.5e-4** m(判据 ≤ 1e-4 ⇒ **不成立**) |
| 失步判据 | `|cut_force|·lead/(2π) = 2×0.008/6.2832 = 2.546e-3` < `holding_torque` = 0.363 | **不失步** |
| 挠曲 `defl_err` | `axial_compliance(4e-6) × cut_force(2)` | **8e-6** m |

### 9.9 钉住它们的用例

| 用例 | 钉住什么 |
|---|---|
| `le-laser-closed-loop` | 闭环 + 投影头 ⇒ **全程**定位误差 ≤ 0.1 mm(四条轴各一条四槽记录) |
| `le-laser-without-projector-fails` | 拆掉投影头 ⇒ 倾斜偏置扣不掉 ⇒ 误差 **0.12–0.15 mm** ⇒ 判据"不成立" |
| `le-laser-open-loop-drifts` | 大件(500 mm)+ 开环(不标定)⇒ 导程 + 热漂移累积 ⇒ **0.19–0.22 mm** ⇒ 判据"不成立"(Z 轴仍成立:它只走 10 mm ⇒ 漂得少) |
| `le-laser-travel-override-two-machines` | 同一份定义覆盖 `travel` ⇒ 200 mm 与 500 mm **两台机器**(批量台账) |
| `le-laser-power-scan-ledger` | 功率扫描(2/5/10/15 W)⇒ 台账里逐档给出切缝(功率越大切缝越宽) |
| `le-laser-resolution-fiber-0p1mm` | 1064 nm 光纤 + F#4 焦镜(光斑 0.05 mm)⇒ 分辨率 ≤ 0.1 mm |
| `le-laser-resolution-355-cannot` | 355 nm DPSS + f=80 mm(光斑 0.15 mm)⇒ 分辨率进不了 0.1 mm ⇒ "不成立" |
| `le-laser-rotary-axis-same-behaviour` | A 轴(旋转工作台)用**同一套**行为函数 ⇒ 切向误差判据同样成立 |

> ★ 这组用例把**时间轴压缩了**(步长请求 10 ms、热时间常数 0.1 s)⇒ 机制一样、跑得快、信封小。
> 真实时间尺度下的运行见 [`../apps/laser-engraver/run/run.sh`](../apps/laser-engraver/run/run.sh)。
