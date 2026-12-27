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
| `conf.declared_no_read@1.0` | 读集:`label@member` · 写集:`slot@member` | 把声明写的都写了,但**既不取读的值也不找读槽** ⇒ 读侧对账红(ADR-0061) | `READ_NOT_PERFORMED` | `definition` |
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
| 读集(成员级 · 两片) | 头那半:`tilt_x` `tilt_y` `head_temp` `ambient_temp` `span`;投影头那半:`proj_installed` `proj_sigma` `proj_tilt_bias` `proj_tilt_drift`;★ 热漂移项读的是**头那半的共享热节点 `head_temp`**(投影头自身没有温度量 —— 旧实现查 `projector_temp` ⇒ 恒回落 ambient ⇒ `proj_tilt_drift` 一项一直是 0;已按 MODEL.md §2.4 修正,见 ADR-0061) |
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
> [`../apps/laser-engraver/catalog/audit.md`](../apps/laser-engraver/catalog/audit.md)。)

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

---

## §10 视觉映射表的已知词汇(`visual-map.json`)

> ★ **为什么要登记**:视觉映射表
> ([`../apps/laser-engraver/catalog/visual-map.json`](../apps/laser-engraver/catalog/visual-map.json))
> 里有几个**枚举段**(光源的 `kind`、材质的 `texture`)。枚举值写错时,
> **渲染器会"本轮不认 ⇒ 跳过"** ⇒ 不查就**看不出来**。
> ⇒ **登记 = 有了出处**:以后新增取值要改**这份规格**,而不是改代码里的一个数组。

### 10.1 `lights[].kind`(光源种类 · SP-56)

| 取值 | 状态 | 口径 |
|---|---|---|
| `directional` | **已实现** | 方向光(唯一实现了的一种) |

| 其它取值 | 状态 | 口径 |
|---|---|---|
| 任何**不在上表**的 `kind` | **本轮不认** | 渲染器**明确跳过并提示**(不静默);**不判 FAIL**(那是应用侧的将来事) |

> ⇒ 出处:渲染器的光源收集处(`renderkit/src/bin/cprime_raster.rs` 的 `collect_lights`):
> 只有 `directional` 会进渲染,别的 `kind` 会打印"本轮不认"并跳过。
> ⇒ 机检:`kernel-rs/src/bin/visual_audit.rs` 的判据 ⑭ 会把不认的 `kind` **显式提示出来**(WARN 级)。

### 10.2 `materials[].texture`(材质纹理名 · SP-55)

| 取值 | 状态 | 口径 |
|---|---|---|
| `none` | **已实现** | 不加纹理(沿用单色) |
| `checker` | **已实现** | 程序化棋盘格 |
| `stripe` | **已实现** | 程序化条纹 |
| `gradient` | **已实现** | 程序化渐变 |
| `rings` | **已实现** | 程序化同心环 |

| 其它取值 | 状态 | 口径 |
|---|---|---|
| 任何**不在上表**的 `texture` | **本轮不认** | 渲染器侧的事 ⇒ **归外部** |

> ⚠ **`auto` 不是绑定层的取值**:`auto` 只是**命令行层**的值
> (`--texture auto` = "用绑定表里这件的纹理"),**不能**写进 `materials[].texture`。
> ⇒ 出处:纹理解析(`renderkit/src/tex.rs` 的 `Texture::parse`)
> —— 绑定层的合法取值就是上表这五个;`--texture` 的命令行取值另有 `none` / `auto` 两个。
> ⇒ **绑定表里的 `texture` 取值必须落在本表;校验在渲染器侧**(本轮不做绑定表侧的机检)——
> 但它**不是没人管**:本表就是它的出处。

### 10.3 与机检的关系(诚实记账)

| 段 | 本轮机检做了什么 | 本轮机检**没**做什么 |
|---|---|---|
| `lights[].kind` | 不认的 `kind` **显式提示**(判据 ⑭,WARN 级) | 不判 FAIL(应用侧的将来事) |
| `materials[].texture` | **无**(见上 ⇒ 归外部) | 不查"绑了个不存在的纹理名" |
| `materials[].part_id` | **查**:必须存在、不得重复(判据 ⑭) | — |
| `lights[].id` | **查**:不得重复(判据 ⑭) | — |
| `dynamics[].part_id` | **查**:必须存在(判据 ⑮) | 不查 `along` / `scale` / `reference` 的取值域 |

---

## §11 行为库 `mech-v1`(TeleHand 穿戴式操纵端)

> **一句话**:这一节是 **TeleHand 的机械行为库**的规格 —— 穿戴端的传动/助力/离合/索、
> 传动臂的弯折损耗、远端手的电机与指垫接触,在框架里**怎么算、算到什么数**,写在这里;
> 实现是 [`../kernel-rs/src/fixtures.rs`](../kernel-rs/src/fixtures.rs)(`mech.*` **15 条 = 12 函数 + 3 判据**),
> 契约是 [`../apps/telehand/ARCHITECTURE.md`](../apps/telehand/ARCHITECTURE.md) §4。
>
> ★ **为什么这一节在框架的规格文件里**:行为库的 id / 版本 / 作用域 / 读写集 / 语义 /
> **精确数值**都在这里 —— 与 `asm.*`/`conf.*`/`le.*` 同一套规矩(README §8 纪律 2)。
>
> ★ **不新增任何系统概念**:六类词汇 / 三动作 / 四槽 / 归属键两条**一字未动**;
> 新行为 = **新夹具**(新注册项 + 规格 + 用例 + 快照),照 `le.*` 先例。

### 11.0 通用约定

| 项 | 约定 |
|---|---|
| 版本 | 全部 `1.0` |
| 作用域 | **全部 `pair`(成员对级)** —— 框架的归属键只有成员级与成员对级两种 |
| 角度 | **无量纲**(`dim: null`);角速度、角加速度同理 ⇒ **单位信息只在文档里** |
| 力 / 力矩 | `N` / `N*m`;刚度 `N/m`;电流 `A`;电压 `kg*m^2/s^3/A`;电阻 `kg*m^2/s^3/A^2` |
| 数值 | IEEE-754 双精度;**两边逐位相同**;用例里的断言数**必须能被双精度精确表示** |
| 一次调用 | 处理**整个作用域目标集**(ADR-0040 §2) |

**符号约定**(三条,写进每条行为):

| 符号 | 含义 |
|---|---|
| **正 = 伸长/驱动方向** | 弹簧力正 = 拉力;力矩正 = 驱动方向;角正 = 正转 |
| **压力量取负** | 压缩弹簧 ⇒ `spring_force < 0`(把两端往回推) |
| **状态量自读自写** | `last_dir`(`mech.gear_ratio`)与 `pad_slip`(`mech.finger_pad`)是"上一次的值" ⇒ **同时**出现在读集与写集 |

**失败分类**(统一口径;**不新增错误码**):

| 码 | 何时 | 责任方 | 举例 |
|---|---|---|---|
| `UNDECLARED_READ` | 读集里少一个量 | **定义**(调用方) | 少声明 `last_dir` |
| `UNDECLARED_WRITE` | 写集里少一个量 | **定义**(调用方) | 少声明 `at_limit` |
| `BAD_RESULT` | 参数/状态非法 | **行为**(本节实现) | 惯量 ≤ 0、限位反了、效率越界、缺 `params.free_len` |
| `NON_FINITE_VALUE` | 算出来的数不是有限数(ADR-0041) | **行为** | `e^{μβ}` 溢出 |

> ★ `BAD_RESULT` 与 `UNDECLARED_*` 的区别:**前者是"行为算不了",后者是"定义写错了"** ——
> 前者由行为返回结构化错误(码/位置/原因/建议),后者由内核的写侧对账与能力通道产生。

### 11.1 `mech.revolute@1.0` —— 转动副(积分 + 限位钳位)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `joint_angle` `joint_rate` `applied_torque` `inertia` `damping` `limit_low` `limit_high` |
| 写集 | `joint_angle` `joint_rate` `joint_torque` `at_limit` |
| 失败 | `inertia ≤ 0` ⇒ `BAD_RESULT`;`limit_low > limit_high` ⇒ `BAD_RESULT` |

**逐步语义**:

| 步 | 做什么 |
|---|---|
| ① | `τ_net = applied_torque − damping · joint_rate`(阻尼力矩只影响加速度) |
| ② | `α = τ_net / inertia`(惯量必须 > 0) |
| ③ | **半隐式欧拉**:`ω' = joint_rate + α·dt`;`θ_raw = joint_angle + ω'·dt` |
| ④ | 限位:`θ' = clamp(θ_raw, limit_low, limit_high)`;**被钳 ⇒ `ω' = 0`、`at_limit = 1`** |
| ⑤ | 写回:`joint_angle ← θ'`、`joint_rate ← ω'`、`joint_torque ← applied_torque`、`at_limit` |

> **精确数值**(`applied_torque = 0.5 N·m`、`inertia = 0.01 kg·m²`、`damping = 0`、`dt = 0.01 s`、
> 限位 `[−0.5, 0.2]`):`α = 0.5/0.01 = 50 rad/s²`;第 1 步 `ω' = 0.5`、`θ = 0.005`;
> 第 2 步 `ω' = 1.0`、`θ = 0.015`;第 3 步 `ω' = 1.5`、`θ = 0.03`;……;
> **第 9 步** `ω' = 4.5`、`θ_raw = 0.225` ⇒ **钳到 0.2**、`ω' ← 0`、`at_limit = 1`;
> 第 10 步起 `θ_raw = 0.205` ⇒ 仍钳在 **0.2** ⇒ **关节停在限位上**(与真机器一致)。

### 11.2 `mech.gear_ratio@1.0` —— 传动(比 · 效率 · 换向回差)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `shaft_angle_in` `shaft_rate_in` `shaft_torque_in` `ratio` `efficiency` `backlash` `last_dir` |
| 写集 | `shaft_angle_out` `shaft_rate_out` `shaft_torque_out` `trans_loss` `last_dir` |
| 失败 | `efficiency ∉ [0, 1]` ⇒ `BAD_RESULT` |

**逐步语义**:

| 步 | 做什么 |
|---|---|
| ① | `dir = sign(shaft_rate_in)`(为 0 ⇒ 沿用 `last_dir`);`last = sign(last_dir)` |
| ② | **换向判定**:`dir ≠ 0` 且 `last ≠ 0` 且 `dir ≠ last` ⇒ **换向** |
| ③ | 换向时输出**落后一个回差**:`shaft_angle_out = shaft_angle_in·ratio − backlash·last`;否则 `= shaft_angle_in·ratio` |
| ④ | `shaft_rate_out = shaft_rate_in · ratio` |
| ⑤ | `shaft_torque_out = shaft_torque_in · ratio · efficiency` |
| ⑥ | `trans_loss = |shaft_angle_in·ratio − shaft_angle_out|`(**回差**造成的角损失,rad;≥ 0) |
| ⑦ | `last_dir ← dir`(自读自写) |

> **精确数值**(同向:`angle_in = 0.5`、`rate_in = 0.5`、`τ_in = 1`、`ratio = 2`、`η = 0.75`、
> `backlash = 0.03125`):`out = 0.5×2 = **1.0**`、`rate_out = **1.0**`、`τ_out = 1×2×0.75 = **1.5**`、
> `trans_loss = **0**`、`last_dir ← +1`。
>
> **精确数值**(换向:`rate_in = −0.5`、`last_dir` 初值 `+1`):`dir = −1 ≠ last = +1` ⇒ **换向** ⇒
> `out = 1.0 − 0.03125×1 = **0.96875**`、`trans_loss = **0.03125**`、`rate_out = **−1.0`**、
> `τ_out = **1.5**`、`last_dir ← −1`。
>
> ★ **"往返回差"的口径** = **换向步与下一正常步的输出角之差** = `backlash`(**输出侧角度**)。

### 11.3 `mech.tendon@1.0` —— 腱/索(弹性 + 绞盘效应)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `tendon_len` `tendon_stretch_k` `pulley_r` `wrap_angle` `friction_coef` |
| 写集 | `tendon_force` `tendon_torque` `guide_loss` |
| `params` | `{"free_len": <米>}`(**索的自由长度**)—— 缺 ⇒ `BAD_RESULT` |
| 失败 | `tendon_stretch_k < 0` ⇒ `BAD_RESULT`;缺 `params.free_len` ⇒ `BAD_RESULT` |

**逐步语义**:

| 步 | 做什么 |
|---|---|
| ① | `ΔL = tendon_len − params.free_len`(伸长量) |
| ② | `F_in = max(0, tendon_stretch_k · ΔL)`(索**只能拉**;松弛 ⇒ 0) |
| ③ | **绞盘效应**:`F_out = F_in · e^{μ·β}`(`β = wrap_angle` rad,`μ = friction_coef`) |
| ④ | `tendon_force = F_out`;⑤ `tendon_torque = F_out · pulley_r`;⑥ `guide_loss = F_in · (e^{μβ} − 1)` |

> **精确数值**(`free_len = 0.125 m`、`tendon_len = 0.1251220703125 m`、`k = 2.0e6 N/m`、
> `μ = 0.18`、`β = π/6 = 0.5235987755982988 rad`、`pulley_r = 0.004 m`):
> `ΔL = 0.0001220703125` ⇒ `F_in = 244.140625 N`;`μβ = 0.09424777960769379` ⇒
> `e^{μβ} = 1.0988319803457225` ⇒ `tendon_force = **268.2695264515924 N**`、
> `tendon_torque = **1.0730781058063696 N·m**`、`guide_loss = **24.128901451592405 N**`。
>
> ⚠ **合同口径与物理的一处张力**(诚实记账):本条按 **ARCHITECTURE §4 的合同**写 `F_out = F_in·e^{μβ}`
> —— 这是**绞盘(winch)的经典口径**:要把载荷 `F_in` 送到远端,**驱动侧**要出的力是 `F_out`。
> 若按"护套索传力**衰减**"的另一种读法(护套摩擦吃掉张力),应当写 `F_out = F_in·e^{−μβ}` ——
> 对**远端腱**而言后者更接近物理。⇒ 这条**契约与物理的张力**记在
> [`../docs/design/library-gap-ledger.md`](../docs/design/library-gap-ledger.md)(**不粉饰**)。

### 11.4 `mech.spring@1.0` —— 线性弹簧

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `spring_len` `free_len` `spring_k` |
| 写集 | `spring_force` |
| 失败 | `spring_k < 0` ⇒ `BAD_RESULT` |

**语义**:`spring_force = spring_k · (spring_len − free_len)`。

> **精确数值**(`spring_k = 2000 N/m`、`free_len = 0.02 m`、`spring_len = 0.01 m`):
> `F = 2000 × (0.01 − 0.02) = **−20.0 N**` —— **负号 = 压缩**(把两端往回推 20 N)。
> ⇒ 与 TeleHand 的助力弹簧对得上:`k = 2.0 N/mm`、预压 20 N ⇒ 压缩量 `20/2000 = 0.01 m` ✓;
> 行程 40 mm ⇒ 最大助力 `2000 × 0.04 + 20 = **100 N**`(ARCHITECTURE §2)✓。

### 11.5 `mech.overrunning_clutch@1.0` —— 单向(超越)离合(★ 安全项)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `shaft_torque` `assist_torque` `clutch_capacity` |
| 写集 | `clutch_torque` `clutch_state` |
| 失败 | `clutch_capacity < 0` ⇒ `BAD_RESULT` |

**逐步语义**:

| 工况 | `clutch_torque` | `clutch_state` |
|---|---|---|
| `assist_torque == 0`(无助力) | **0** | `0`(空闲) |
| **同号**(`shaft·assist > 0`)或**人手没出力**(`shaft == 0`) | `sign(assist) · min(|assist|, capacity)` | `1`(啮合) |
| ★ **异号**(人手与助力反向) | **0** | `2`(**超越**:离合打滑,**人不被顶手**) |

> **精确数值**(同向:`shaft = 2`、`assist = 3`、`capacity = 3`):`clutch_torque = **3.0 N·m**`、`state = **1**`。
> **精确数值**(**反向工况**:`shaft = −2`、`assist = 3`、`capacity = 3`):`clutch_torque = **0.0 N·m**`、`state = **2**`。
> **精确数值**(容量以上:`shaft = 2`、`assist = 5`、`capacity = 3`):`clutch_torque = **3.0 N·m**(打滑)`、`state = **1**`。
>
> ★ **安全语义**:助力只"**加力**"不"**夺权**" —— 人手反向时离合**超越** ⇒ 助力**一点都传不过去**
> ⇒ 人手零阻力(ARCHITECTURE §1.1 的"★ 助力源断电 ⇒ 人手零阻力"是同一族要求)。

### 11.6 `mech.motor@1.0` —— 直流电机(力矩-转速 + 限流 + 堵转)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `motor_omega` `motor_voltage` `motor_kv` `motor_r` `gear_ratio` `limit_current` `stall_torque` |
| 写集 | `motor_torque` `motor_current` `motor_omega_actual` `motor_stalled` |
| 失败 | `motor_kv ≤ 0` / `motor_r ≤ 0` / `limit_current ≤ 0` ⇒ `BAD_RESULT` |

**逐步语义**:

| 步 | 做什么 |
|---|---|
| ① | 反电动势 `e = motor_kv · motor_omega`(V) |
| ② | 电流 `I_raw = (motor_voltage − e) / motor_r`;**限流**:`I = clamp(I_raw, ±limit_current)` |
| ③ | 输出力矩 `motor_torque = stall_torque · (I / limit_current) · gear_ratio` |
| ④ | 实际转速 `motor_omega_actual = (motor_voltage − I·motor_r) / motor_kv` |
| ⑤ | **堵转/限流**标志 `motor_stalled = 1` 当 `|I_raw| ≥ limit_current` |

> **精确数值**(`V = 12`、`ω = 0`、`kv = 0.1`、`R = 1`、`limit = 3 A`、`stall = 0.6 N·m`、`减速比 30`):
> `e = 0` ⇒ `I_raw = 12 A` ⇒ **限流到 `I = 3 A`** ⇒ `motor_torque = 0.6×(3/3)×30 = **18.0 N·m**`、
> `motor_omega_actual = (12 − 3×1)/0.1 = **90.0 rad/s**`、`motor_stalled = **1**`。
>
> ★ **未限流时 ④ 精确还原**:`I = I_raw` ⇒ `(V − I·R)/kv = e/kv = motor_omega` ⇒ 不会自相矛盾。

### 11.7 `mech.finger_pad@1.0` —— 指垫接触 + 摩擦滑移

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `pad_gap` `pad_stiffness` `object_stiffness` **`pad_friction_coef`** `pad_slip` |
| 写集 | `pad_force` `pad_contact` `pad_slip` `pad_shear` |
| `params` | `{"tangential_load": <N, 默认 0>, "slip_rate": <m/s, 默认 0>}` |
| 失败 | `pad_stiffness ≤ 0` 或 `object_stiffness ≤ 0` ⇒ `BAD_RESULT` |

**逐步语义**:

| 步 | 做什么 |
|---|---|
| ① | 接触 `pad_contact = 1` 当 `pad_gap ≤ 0`;穿透量 `δ = max(0, −pad_gap)` |
| ② | **串联刚度** `k_eff = 1 / (1/pad_stiffness + 1/object_stiffness)` |
| ③ | `pad_force = pad_contact · k_eff · δ` |
| ④ | 切向能力 `shear_cap = pad_friction_coef · pad_force`;需求 `T = params.tangential_load` |
| ⑤ | **粘**(`T ≤ shear_cap`)⇒ `pad_shear = T`、`pad_slip` 不变;**滑**(`T > shear_cap`)⇒ `pad_shear = shear_cap`、`pad_slip += params.slip_rate · dt` |

> **精确数值**(`pad_gap = −0.001 m`、`pad_stiffness = object_stiffness = 131072 N/m`、`μ = 0.5`、
> `tangential_load = 40 N`、`slip_rate = 0.01 m/s`、`dt = 0.01 s`):
> `k_eff = **65536 N/m**` ⇒ `pad_force = 65536 × 0.001 = **65.536 N**`、
> `shear_cap = 0.5 × 65.536 = **32.768 N**` ⇒ `40 > 32.768` ⇒ **滑移**:
> `pad_shear = **32.768 N**`、`pad_slip = 0 + 0.01×0.01 = **0.0001 m**`(0.1 mm)。
>
> ⚠ **线性刚度近似的诚实边界**:真实软指垫的**接触面积随压力变化**(非线性本构)——
> 本条是**线性**近似 ⇒ 缺口记在台账(对应 G5)。
>
> ★ **为什么摩擦系数叫 `pad_friction_coef`、不叫 `friction_coef`**(两条理由都在**实测**里):
> ① **物理上不同**:橡胶指垫 ↔ 物体的摩擦 ≠ PTFE 外管 ↔ 钢内丝的摩擦(索行为用的是 `friction_coef`);
> ② **框架规矩**:同层两个行为的读写集**不能相交**(**读读也算相交** ⇒ 装载期报 `LAYER_CONFLICT`)
>    ⇒ **索行为与指垫行为不能共用同名读量**。

### 11.8 `mech.bend_loss@1.0` —— 弯折节点损耗

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `wrap_angle` `friction_coef` `tendon_force` `seg_len` |
| 写集 | `bend_loss` `bend_angle` |
| 失败 | `seg_len ≤ 0` ⇒ `BAD_RESULT` |

**语义**:① `bend_angle = wrap_angle`;② **绞盘损耗** `F_in · (e^{μβ} − 1)`(N);
③ ★ **`bend_loss` 取"单位节段长度"口径**(N/m):`bend_loss = F_in · (e^{μ·β} − 1) / seg_len`
⇒ 臂上各节点**按长度加权求和**即得整臂沿程损耗。

> **精确数值**(`μ = 0.18`、`β = π/6`、`tendon_force = 100 N`、`seg_len = 0.2 m`):
> `e^{μβ} − 1 = 0.0988319803457225` ⇒ `bend_loss = 100 × 0.0988319803457225 / 0.2 = **49.41599017286124 N/m**`、
> `bend_angle = **0.5235987755982988 rad**`。
>
> ★ **为什么要单独一条**(ARCHITECTURE §4):并进 `mech.tendon` 也能算,但**独立成条 ⇒ 可以按弯折角分组取证**
> (F3「沿程损耗 ≤ 25%」要按"最坏弯折角"这一组给结论)。

### 11.9 `mech.freeze@1.0` —— 预算冻结通道(属性 → 变量)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `angle_err_deg_in` `assist_gain_in` `backlash_deg_in` `energy_J_in` `loss_frac_in` `tension_var_in` `tip_force_N_in` |
| 写集 | `angle_err_deg` `assist_gain` `backlash_deg` `energy_J` `loss_frac` `tension_var` `tip_force_N` |
| 失败 | 无(**读缺失不是失败**) |

#### ★ 为什么需要它(★ **库机制在本项目里的用法范例**)

本项目的力学流程是:**外部算式算预算 ⇒ 冻结值进空间定义 ⇒ 内核判据判定**。
但框架有两条硬规矩把这条路堵死了(**都是实测出来的**):

| 规矩 | 报错码 | 后果 |
|---|---|---|
| 判据读的量若是**属性** ⇒ 判据窗口里没有数据 | `EMPTY_WINDOW` | 判不了 |
| 判据读的量若是**成员变量** ⇒ 必须有唯一写者 | `NO_WRITER` | 装载期就报错 |

⇒ 于是需要一条**"属性 → 变量"的搬运行为** —— 这就是本条。
★ 它同时是**"库函数机制"在本项目里的一种用法**:
**外部算式(工具侧)算出的数,经由一条库行为进入状态,再由库判据判定** ——
"库"不只装物理,也装**数据流的那一段**。

#### 语义

| 步 | 做什么 |
|---|---|
| ① | **同名对应搬运**:`<名>_in` → `<名>`(7 对) |
| ② | **逐目标**写(一次调用 = 整个作用域目标集) |
| ③ | ★ **读缺失 ⇒ 该槽写 `0.0`,不失败**(读槽没声明、或该目标上没值) |
| ④ | ★ **写槽没声明 ⇒ 跳过**(只写定义里声明了的那几个;框架的写侧对账照旧管住"声明写 X 必须真写 X") |

> **精确数值**(`angle_err_deg_in = 1.5`、`assist_gain_in = 2.5`、`backlash_deg_in = 0.4`、
> `energy_J_in = 12.5`、`loss_frac_in = 0.18`、`tension_var_in = 0.12`、`tip_force_N_in = 60`):
> 搬运后 `assist_gain = **2.5**`、`angle_err_deg = **1.5**`、`tip_force_N = **60.0**` ⇒
> 判据读 `assist_gain`(此时它**有写者** ⇒ 不再 `NO_WRITER`;它是**变量** ⇒ 窗口里**有数据** ⇒ 不再 `EMPTY_WINDOW`)。

### 11.10 `mech.range_criterion@1.0` —— 判据:区间

| 项 | 内容 |
|---|---|
| 读集 | 由声明决定(取**第一个**读槽的值) |
| `params` | `{"min": {"value": …}, "max": {"value": …}}` |
| 失败 | 缺 `min`/`max` ⇒ `BAD_RESULT`;`min > max` ⇒ `BAD_RESULT` |

**语义**:`成立` 当 `min ≤ value ≤ max`。
**见证点**:`{quantity, value, threshold, margin, margin_saturated: false}` —— 裕度口径:
区间内 = **到最近边界的距离**(≥ 0);区间外 = **越界距离**(负)。

> ⚠ 内核**只**把 `params.threshold` 换算到主读集的单位 ⇒ **`min`/`max` 必须自己写成同单位**。
> ⇒ 这是框架的一处不对称(记在台账)。

### 11.11 `mech.fidelity_criterion@1.0` —— 判据:保真度

| 项 | 内容 |
|---|---|
| 读集 | 由声明决定(取**第一个**读槽的值 = 误差) |
| `params` | `{"threshold": {"value": …, "dim": …}}` |

**语义**:`value = |第一个读槽的值|`;`成立` 当 `value ≤ threshold`;
`margin = threshold − value`。

> ⚠ **与 `le.abs_criterion` 语义重复** —— 库里**没有"语义别名/派生"的机制**
> ⇒ 同一条语义被复制了两份(记在台账:**库条目级缺口**)。

### 11.12 `mech.ratio_criterion@1.0` —— 判据:助力增益

| 项 | 内容 |
|---|---|
| 读集 | 由声明决定(取**第一个**读槽的值 = 增益) |
| `params` | `{"threshold": {"value": …, "dim": …}}` |

**语义**:`value = 第一个读槽的值`;`成立` 当 `value ≥ threshold`;`margin = value − threshold`。

> ★ 本条是**通用下限判据**(与 `conf.min_criterion` 同机制);在 TeleHand 里它判的是**助力增益**。

### 11.13 `mech.joint_command@1.0` —— 外生关节运动指令

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `cmd_angle_start` `cmd_angle_end` `cmd_t_start` `cmd_t_end` `cmd_shape` `cmd_full_deg` |
| 写集 | `joint_angle_cmd` `joint_rate_cmd` `motion_ratio` |
| 失败 | `cmd_t_end ≤ cmd_t_start` ⇒ `BAD_RESULT`;`cmd_full_deg ≤ 0` ⇒ `BAD_RESULT` |

**逐步语义**:

| 步 | 做什么 |
|---|---|
| ① | `t = view.time()`(**子步的起始时刻**——内核把当前子步的起始时间传给扩展) |
| ② | 进度:`t ≤ cmd_t_start` ⇒ `u = 0`、`du/dt = 0`;`t ≥ cmd_t_end` ⇒ `u = 1`、`du/dt = 0`;否则 `u_raw = (t − cmd_t_start) / (cmd_t_end − cmd_t_start)` |
| ③ | 形状码:`cmd_shape < 0.5` ⇒ **线性**(`u = u_raw`、`du/dt = 1/(cmd_t_end − cmd_t_start)`);`cmd_shape ≥ 0.5` ⇒ **平滑阶跃**(`u = 3u_raw² − 2u_raw³`、`du/dt = (6u_raw − 6u_raw²)/(cmd_t_end − cmd_t_start)`) |
| ④ | `joint_angle_cmd = cmd_angle_start + (cmd_angle_end − cmd_angle_start)·u`(**度**) |
| ⑤ | `joint_rate_cmd = (cmd_angle_end − cmd_angle_start)· du/dt`(**度/秒**;剖面端点外为 0) |
| ⑥ | `motion_ratio = min(\|joint_angle_cmd\| / cmd_full_deg, 1)`(**指令角占满行程的比例**,0…1) |

> **精确数值**(线性:`cmd_angle_start = 0`、`cmd_angle_end = 40`、`cmd_t_start = 0.1 s`、`cmd_t_end = 0.6 s`、
> `cmd_shape = 0`、`cmd_full_deg = 40`;取 `t = 0.35 s`):`u_raw = (0.35 − 0.1)/0.5 = 0.5` ⇒
> `joint_angle_cmd = 40 × 0.5 = **20.0 度**`、`joint_rate_cmd = 40 × (1/0.5) = **80.0 度/秒**`、
> `motion_ratio = 20/40 = **0.5**`。
> **精确数值**(平滑阶跃:同参数、`cmd_shape = 1`、`t = 0.35 s`):`u = 3×0.25 − 2×0.125 = 0.5` ⇒ 角仍是
> **20.0 度**,但 `du/dt = (6×0.5 − 6×0.25)/0.5 = 3.0` ⇒ `joint_rate_cmd = 40 × 3.0 = **120.0 度/秒**`
> (端点一阶导为 0 ⇒ 启停不跳变)。
> **精确数值**(平滑阶跃、`t = 0.225 s` ⇒ `u_raw = 0.25`):`u = 3×0.0625 − 2×0.015625 = 0.15625` ⇒
> 角 = **6.25 度**、速率 = 40 × (1.125/0.5) = **90.0 度/秒**(线性同一时刻是 10 度 / 80 度/秒 ⇒ 平滑阶跃起动更缓)。

> ★ **两条口径声明**:
> * **角度单位 = 度**:本空间的角度量纲约定是「度」(`apps/telehand/MODEL.md` §6)⇒ 模型凡是要弧度的地方
>   **自己换算**(`π/180`)——**本条不需要换算**(剖面两端都给度)。
> * **这是外生输入**:「手怎么动」由场景给定,**不**由动力学算出来 —— 人的神经肌肉系统不在本框架内
>   (登记于 [`../docs/design/library-gap-ledger.md`](../docs/design/library-gap-ledger.md) §3-G7 / §6.1-M1)。
>
> ★ **形状码**:`0` = 线性,`1` = 平滑阶跃(`3u² − 2u³`);空间生成侧的映射见
> `apps/telehand/tools/build_space.py:76`(`SHAPE_CODES = {"linear": 0.0, "smoothstep": 1.0}`)。
>
> 落地说明(参数来源 · 量纲口径 · 三条诚实边界):
> [`../docs/design/model-library/worn-motion-chain.md`](../docs/design/model-library/worn-motion-chain.md)。

### 11.14 `mech.finger_drive@1.0` —— 主端指令桥

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `joint_angle_cmd` `joint_rate_cmd` |
| 写集 | `shaft_angle_in` `shaft_rate_in` |
| 失败 | 无(写出的值必有限 ⇒ 非有限 ⇒ `NON_FINITE_VALUE`) |

**逐步语义**:

| 步 | 做什么 |
|---|---|
| ① | `shaft_angle_in = joint_angle_cmd`(**度**) |
| ② | `shaft_rate_in = joint_rate_cmd`(**度/秒**) |

> **精确数值**(拇指:`joint_angle_cmd = 20.0 度`、`joint_rate_cmd = 80.0 度/秒`):
> `shaft_angle_in = **20.0 度**`、`shaft_rate_in = **80.0 度/秒**`。

> ★ **口径(踩过的坑,写在这里免得再踩)**:
> * ★ **本条不乘传动比**:传动比 `ratio` 由**下游的 `mech.gear_ratio`** 施加一次
>   (`shaft_angle_out = shaft_angle_in · ratio`)⇒ 若本条再乘一次 ⇒ **比值被乘两遍**
>   (2026-12-26 **跨实现对拍**实测抓到:`ratio = 0.6` 的拇指 ⇒ 输出轴角少了 `0.36` 倍)⇒ ⇒ **本条是适配器,不是传动级**。
> * `ratio` 的物理含义 = `Δθ_shaft / Δθ_finger` = `r_finger / r_shaft`(绳传动:降速、力矩放大 `1/ratio`);
>   校验:`hand.shaft.travel_by_finger_deg` = 85° × ratio ⇒ 与本链自洽。
> * **角度单位 = 度**(与 `mech.joint_command@1.0` 一致)。
> * 本条只做**运动学桥**;力/能量链在 `mech.finger_load@1.0`(§11.15)。

### 11.15 `mech.finger_load@1.0` —— 主端载荷链

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `shaft_angle_out` `shaft_full_deg` `tip_force_target` `human_force_max` `finger_len` `finger_radius` `drum_radius` `link_efficiency` `cmd_drum_radius` `cable_mu` `cable_wrap_deg` `remote_mu` `remote_wrap_deg` `spool_radius` `tendon_arm` `remote_finger_len` `force_stage` |
| 写集 | `joint_torque_cmd` `rope_tension` `shaft_torque_dyn` `cmd_tension` `tendon_tension` `tip_force_dyn` `tip_force_ratio` |
| 失败 | `shaft_full_deg ≤ 0` ⇒ `BAD_RESULT`;`tip_force_target ≤ 0` ⇒ `BAD_RESULT`;`finger_radius ≤ 0` / `cmd_drum_radius ≤ 0` / `remote_finger_len ≤ 0` ⇒ `BAD_RESULT`;`link_efficiency ∉ (0, 1]` ⇒ `BAD_RESULT` |

**逐步语义**(七级链,逐字照抄 `apps/telehand/tools/budget.py` 的 S2–S9 口径):

| 步 | 做什么 | 写出 |
|---|---|---|
| ① | **人力代理**:`u = min(\|shaft_angle_out\| / shaft_full_deg, 1)`;`F_human = human_force_max · u` | —— |
| ② | `M_joint = F_human · finger_len`(MCP 关节力矩) | `joint_torque_cmd` |
| ③ | `T_rope = M_joint / finger_radius`(指节绳张力) | `rope_tension` |
| ④ | `τ_shaft = T_rope · drum_radius · link_efficiency`(绳传动:降速 ⇒ 力矩放大) | `shaft_torque_dyn` |
| ⑤ | `T_cmd = τ_shaft / cmd_drum_radius`(指令索张力) | `cmd_tension` |
| ⑥ | `T_tendon = T_cmd / (e^{μ_arm·β_arm} · e^{μ_rem·β_rem})`(绞盘**只减不增**;`β` 用弧度) | `tendon_tension` |
| ⑦ | `F_tip = T_tendon · (tendon_arm / remote_finger_len) · force_stage`(远端指尖力) | `tip_force_dyn` |
| ⑧ | `tip_force_ratio = F_tip / tip_force_target`(与目标的可比量,**档位无关** ⇒ 判据阈值可跨档复用) | `tip_force_ratio` |

> **精确数值**(拇指 · micro 档;`shaft_angle_out = 7.2 度` = §11.2 `mech.gear_ratio` 的
> `shaft_angle_in(12.0) × ratio(0.6)`):`shaft_full_deg = 51.0`、
> `human_force_max = 30 N`、`finger_len = 0.085 m`、`finger_radius = 0.01 m`、`drum_radius = 0.016667 m`、
> `link_efficiency = 0.85`、`cmd_drum_radius = 0.007 m`、`cable_mu = 0.1`、`cable_wrap_deg = 150`、
> `remote_mu = 0.15`、`remote_wrap_deg = 30`、`tendon_arm = 0.01 m`、`remote_finger_len = 0.06 m`、
> `force_stage = 1.0`、`tip_force_target = 10 N`:
> ① `u = 7.2/51 = 0.1411764705882353` ⇒ `F_human = **4.235294117647059 N**`;
> ② `M_joint = 4.235294117647059 × 0.085 = **0.36 N·m**`;
> ③ `T_rope = 0.36/0.01 = **36.0 N**`;
> ④ `τ_shaft = 36.0 × 0.016667 × 0.85 = **0.5100102 N·m**`;
> ⑤ `T_cmd = 0.5100102/0.007 = **72.8586 N**`;
> ⑥ `e^{0.1×150°} = **1.2992658676977813**`、`e^{0.15×30°} = **1.0817064238953293**` ⇒
> `T_tendon = 72.8586 / (1.2992658676977813 × 1.0817064238953293) = **51.84100157299814 N**`;
> ⑦ `F_tip = 51.84100157299814 × (0.01/0.06) × 1.0 = **8.640166928833024 N**`;
> ⑧ `tip_force_ratio = 8.640166928833024/10 = **0.8640166928833024**`。

> ★ **三条口径声明**:
> * **助力不在本条里**:助力带/离合那一级(预算 S4)是**准静态叠加**,与手的时变动作不是同一个量纲口径
>   ⇒ 本条只算「人力链」;助力增益仍由预算轨判(登记为已知缺口)。
> * **人力代理是契约,不是生理模型**:`F_human` 与角度的线性关系是**声明的人手代理**,
>   用来把「手在动」变成「链上有力」;真实的人机关系需要外部求解器(框架 T3)。
> * **摩擦只减不增**:与 `budget.py` S6/S7 同一口径(曾写成乘法导致张力反增,已修正)。
>
> ★ **诚实记账(读而不算)**:读集里的 `spool_radius`(远端卷筒半径)在本条**不参与任何算式** ——
> 预算 S8 的 `τ_spool = T_tendon · r_spool` 不在本条的七级链里;它留在读集里,是为了让空间能声明它、
> 也为了让后续接 S8 时不必改读集。
>
> 落地说明(参数来源 · 量纲口径 · 三条诚实边界):
> [`../docs/design/model-library/worn-motion-chain.md`](../docs/design/model-library/worn-motion-chain.md)。

> ★ **小节号说明(诚实记账)**:规格锚点 `§11.13` / `§11.14` / `§11.15` 由能力清单与注册表固定
> (`kernel-rs/src/fixtures.rs` 的 `library_manifest()`)⇒ 本节**末尾**原有的三条汇总小节
> (11.13 共同点 / 11.14 精确数值汇总 / 11.15 钉住它们的用例)**沿用旧号未改** ⇒ 与上面三条**重号**
> (登记项;内核 `--library check` 只按条目 id 检索,不受影响)。

### 11.16 三条判据的共同点(★ 框架侧的四槽纪律)

三条判据的产出**全部落到框架已有的四槽判定记录**(`conclusion` / `witness` / `dependency` / `uncovered`)
⇒ **没有新增槽、没有新增结论词**(只有框架既有的 `成立` / `不成立` / `判不了` 三态)。

### 11.17 精确数值汇总(手算逐位可复核)

| 条目 | 输入 | 输出(精确值) |
|---|---|---|
| `mech.spring` | `k = 2000`、`L = 0.01`、`L0 = 0.02` | `spring_force = **−20.0**` |
| `mech.revolute` | `τ = 0.5`、`I = 0.01`、`dt = 0.01`、限位 `[−0.5, 0.2]` | 第 9 步钳位 ⇒ `joint_angle = **0.2**`、`at_limit = **1**` |
| `mech.gear_ratio`(同向) | `θ = 0.5`、`ω = 0.5`、`τ = 1`、`r = 2`、`η = 0.75` | `out = **1.0**`、`rate_out = **1.0**`、`τ_out = **1.5**`、`loss = **0**` |
| `mech.gear_ratio`(换向) | 同上,`ω = −0.5`、`last_dir = +1`、`b = 0.03125` | `out = **0.96875**`、`loss = **0.03125**` |
| `mech.tendon` | `ΔL = 0.0001220703125`、`k = 2e6`、`μ = 0.18`、`β = π/6` | `F_in = **244.140625**`、`F_out = **268.2695264515924**`、`guide_loss = **24.128901451592405**` |
| `mech.overrunning_clutch`(同向) | `shaft = 2`、`assist = 3`、`cap = 3` | `clutch_torque = **3.0**`、`state = **1**` |
| `mech.overrunning_clutch`(**反向**) | `shaft = −2`、`assist = 3`、`cap = 3` | `clutch_torque = **0.0**`、`state = **2**` |
| `mech.overrunning_clutch`(超容量) | `assist = 5`、`cap = 3` | `clutch_torque = **3.0**` |
| `mech.motor` | `V = 12`、`ω = 0`、`kv = 0.1`、`R = 1`、`lim = 3`、`stall = 0.6`、`减速 30` | `I = **3.0**`、`τ_out = **18.0**`、`ω_actual = **90.0**`、`stalled = **1**` |
| `mech.finger_pad` | `gap = −0.001`、`k = 131072`(两者)、`μ = 0.5`、`T = 40` | `F = **65.536**`、`shear = **32.768**`、`slip = **0.0001**` |
| `mech.bend_loss` | `μ = 0.18`、`β = π/6`、`F = 100`、`L = 0.2` | `bend_loss = **49.41599017286124** N/m` |
| `mech.freeze` | `angle_err_deg_in = 1.5`、`assist_gain_in = 2.5`、… | `assist_gain = **2.5**`、`angle_err_deg = **1.5**`(同名搬运,读缺失 ⇒ 0) |
| `mech.ballistic` | `g = 10`、初速 `(v_x, v_y, v_z) = (3, 4, 5)`、`t = 1.0` | `flight_time = **1.0**`、`landing_x = **3.0**`、`landing_y = **4.0**`、`range_m = **5.0**`、`pos_z = **0.0**`、`vel_z = **−5.0**` |
| `mech.push_slide`(**推不动**) | `m = 10`、`g = 10`、`μ_s = 0.3`、`μ_k = 0.2`、`F = 20 N`、`dt = 0.01` × 100 步 | `normal_force = **100.0**`、`friction_force = **20.0**`、`net_force = **0.0**`、`moved = **0**`、`slide_position = **0.0**` |
| `mech.push_slide`(**被带走**) | 同上,`F = 40 N` | `slide_position = **1.01**`(解析 `½at² = 1.0` m ⇒ +1%,一阶收敛)、`slide_velocity = **2.0**`、`moved = **1**`、`net_force = **20.0**` |

### 11.18 钉住它们的用例

| 用例 | 钉住什么 |
|---|---|
| `mech-spring-assist` | 弹簧公式 + **负号 = 压缩** + 区间判据的**精确**命中(`−20.0`) |
| `mech-revolute-hits-limit` | 积分 + **限位钳位**(第 9 步顶到 `0.2`)+ 区间判据 |
| `mech-clutch-forward` | 同向传力(`3.0 N·m`) |
| ★ `mech-clutch-reverse` | ★ **反向工况**:**传 0**(`fidelity` 判据 `|τ| ≤ 0` ⇒ 成立)—— **"人被顶手"被用例钉死** |
| `mech-clutch-capacity` | 容量以上**打滑**(传 `capacity`) |
| `mech-gear-forward` | 比 + 效率(增益 `1.5`)+ 增益判据(`ratio_criterion`) |
| ★ `mech-gear-reversal` | ★ **换向回差**:`trans_loss = 0.03125` 精确命中 |
| `mech-motor-stall` | 限流(`3 A`)+ 输出力矩 + 实际转速 + 堵转标志 |
| `mech-tendon-capstan` | 弹性 + 绞盘(`F_out = F_in·e^{μβ}`)+ `params.free_len` |
| `mech-finger-pad-slip` | 串联刚度 + **摩擦滑移**(`pad_slip` 自读自写) |
| `mech-bend-loss` | 弯折节点损耗(单位节段长度口径) |
| `mech-revolute-bad-inertia` | **失败分类**:惯量 ≤ 0 ⇒ `BAD_RESULT` ⇒ 退出码 **2**(不是"不成立") |
| `mech-freeze-budget` | **预算冻结通道**:属性 → 变量 ⇒ 判据读得到(`assist_gain = 2.5` 精确命中) |
| ★ `mech-ballistic-parabola` | ★ **重力第一次进框架**:闭式抛物线 + 落点/射程(3-4-5 精确命中 `range_m = 5.0`) |
| ★ `mech-push-slide-stuck` | ★ **「推了没被带走」**:静摩擦顶住(20 N ≤ μ_s·N = 30 N)⇒ `moved = 0`、位移 `0` |
| ★ `mech-push-slide-slides` | ★ **「被带走」**:40 N > 静摩擦上限 ⇒ 起动 ⇒ 位移 `1.01 m`(解析 1.0 m,+1%) |

> ★ 这 16 条用例与 16 份快照在 `../conformance/cases/` 与 `../conformance/snapshots/`;
> **既有 131 条用例与快照逐字节不变**(新行为 = 新条目)。

---

### 11.19 `mech.ballistic@1.0` —— 自由抛体/落体(闭式,无阻力)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `gravity` `launch_vx` `launch_vy` `launch_vz` |
| 写集 | `pos_x` `pos_y` `pos_z` `vel_x` `vel_y` `vel_z` `flight_time` `landing_x` `landing_y` `range_m` |
| 失败 | `gravity ≤ 0` ⇒ `BAD_RESULT` |
| 档 | **T1 闭式**(逐帧重算同一条抛物线 ⇒ **结果与步长无关**) |

**语义**(发射点在原点、+z 向上、发射时刻 `t = 0`;`t` 取扩展视图的当前时刻):

| 步 | 做什么 | 写出 |
|---|---|---|
| ① | `pos_x = v_x0·t`、`pos_y = v_y0·t`、`pos_z = v_z0·t − ½·g·t²` | `pos_x` `pos_y` `pos_z` |
| ② | `vel_x = v_x0`、`vel_y = v_y0`、`vel_z = v_z0 − g·t` | `vel_x` `vel_y` `vel_z` |
| ③ | 回到发射平面的**飞行时间** `flight_time = 2·v_z0/g`(`v_z0 ≤ 0` ⇒ `0`:向下发射即落地) | `flight_time` |
| ④ | **落点** `landing_x = v_x0·flight_time`、`landing_y = v_y0·flight_time` | `landing_x` `landing_y` |
| ⑤ | **射程** `range_m = √(landing_x² + landing_y²)` | `range_m` |

> **精确数值**(`g = 10`、初速 `(3, 4, 5)`、末步 `t = 1.0`):
> `flight_time = 2×5/10 = **1.0**`;`landing_x = 3×1 = **3.0**`;`landing_y = 4×1 = **4.0**`;
> `range_m = √(9+16) = **5.0**`(3-4-5);`pos_z = 5×1 − ½×10×1² = **0.0**`(回到发射平面);
> `vel_z = 5 − 10 = **−5.0**`。

> ★ **三条口径声明**:
> * **只覆盖无阻力**:阻力项让质量进入 `β = k/m`,且命中时间变成**超越方程** ⇒ 不在 T1 闭式档 ⇒ 另立条目。
> * **扩展写接口是标量** ⇒ 向向量量拆成分量(`pos_x/pos_y/pos_z` · `vel_x/vel_y/vel_z` · `landing_x/landing_y`)。
> * **闭式 ⇒ 与步长无关**:同一 `t` 无论算几遍都一样 ⇒ 与 `mech.push_slide`(T2 逐帧积分)正好构成对照。

落地说明(三档口径 · 判不了的部分 · 复核命令):
[`../docs/design/model-library/gravity-and-planar-motion.md`](../docs/design/model-library/gravity-and-planar-motion.md) ·
[`../docs/adr/0074-gravity-and-planar-motion.md`](../docs/adr/0074-gravity-and-planar-motion.md)。

### 11.20 `mech.push_slide@1.0` —— 水平面推力 ⇒ 库仑摩擦滑移(静/动)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 |
| 读集 | `push_force` `mass` `mu_static` `mu_kinetic` `gravity` `slide_position` `slide_velocity` |
| 写集 | `slide_position` `slide_velocity` `moved` `net_force` `friction_force` `normal_force` |
| 失败 | `mass ≤ 0` ⇒ `BAD_RESULT`;`gravity ≤ 0` ⇒ `BAD_RESULT`;`mu_static < 0` 或 `mu_k < 0` ⇒ `BAD_RESULT`;`mu_static < mu_kinetic` ⇒ `BAD_RESULT` |
| 档 | **T2 逐帧**(半隐式欧拉 ⇒ **位移依赖步长**) |

**语义**(每步 `dt = view.step()`;x 沿推力方向;`N = m·g`):

| 步 | 做什么 | 写出 |
|---|---|---|
| ① | 法向载荷 `N = m·g`;最大静摩擦 `F_s = μ_s·N`;动摩擦 `F_k = μ_k·N` | `normal_force` |
| ② | **静止且 `|F| ≤ F_s`** ⇒ **不动**(`v = 0`、位置不变、摩擦恰好顶住外力 ⇒ 净力 0) | `slide_position` `slide_velocity` `moved = 0` `net_force = 0` `friction_force = |F|` |
| ③ | **静止且 `|F| > F_s`** ⇒ 起动:`a = sign(F)·(|F| − F_k)/m`;半隐式欧拉 `v' = v + a·dt`、`x' = x + v'·dt` | `slide_position` `slide_velocity` `moved = 1` `net_force = F − sign(F)·F_k` `friction_force = F_k` |
| ④ | **滑行中** ⇒ 动摩擦**逆着速度**:`a = (F − sign(v)·F_k)/m` ⇒ 同半隐式欧拉 | 同上 |
| ⑤ | `v'` 变号 ⇒ 回到 ② 判定(静摩擦够 ⇒ 钳到 `0` 并判为静止;不够 ⇒ 立即反向起动) | 同上 |

> **精确数值**(`m = 10 kg`、`g = 10 m/s²`、`μ_s = 0.3`、`μ_k = 0.2`、`dt = 0.01 s` × 100 步):
> * **推不动**(`F = 20 N`):`N = **100.0**`、`F_s = 30.0 ≥ 20` ⇒ 静摩擦顶住 ⇒
>   `friction_force = **20.0**`、`net_force = **0.0**`、`moved = **0**`、`slide_position = **0.0**`。
> * **被带走**(`F = 40 N`):`40 > 30` ⇒ 起动 ⇒ `a = (40 − 20)/10 = **2.0 m/s²**` ⇒
>   解析 `x(1 s) = ½·a·t² = **1.0 m**`;半隐式欧拉 100 步给 `x = Σ v_k·dt = **1.01 m**`(+1%,一阶收敛)、
>   `v = **2.0 m/s**`、`moved = **1**`、`net_force = **20.0**`、`friction_force = **20.0**`。

> ★ **四条口径声明**:
> * **滑块口径**:轮子当滑块 ⇒ 真实小车的**滚动阻力更小** ⇒ 位移是**乐观上界**。
> * **T2 ⇒ 位移依赖步长**:`dt = 0.01` 给 1.01 m、`dt = 0.001` 给 1.0001 m ⇒ 判据须用解析解对照并写明步长。
> * **静/动摩擦都要声明**:两个系数分开给(`μ_s ≥ μ_k`),不给就报错(不许默认)。
> * **只覆盖单平面、单刚体**:多点接触、滚动、结构散架**不在本条**。

> ★ **为什么这一条重要**:它是「**推车**」这个母例(ADR-0071 §背景 · 用户 2026-12-25 原话)的**物理** ⇒
> 「推力 ⇒ 有没有被带走」第一次**可以判不成立**(`mech-push-slide-stuck` 用例钉死)。

落地说明:[`../docs/design/model-library/gravity-and-planar-motion.md`](../docs/design/model-library/gravity-and-planar-motion.md) ·
[`../docs/adr/0074-gravity-and-planar-motion.md`](../docs/adr/0074-gravity-and-planar-motion.md)。

### §11.21 飞行推进两原语(`aero.prop@1.0` / `aero.drive@1.0`)

> **一句话**:桨的推力与扭矩(闭式)+ 电机-桨转速积分(半隐式欧拉)—— 兄弟树 flap-plane
> `ext/aero_ext.c` 的原型**逐字同源**入库(ADR-0075);**飞行推进第一次进主仓能力清单**。

**§11.21.1 `aero.prop@1.0`(T1 · member · 纯闭式)**

- 物理式:推力 `T = K_T·ω²`;负载扭矩 `τ = K_Q·ω²`。
  桨系数模型 `T = C_T·ρ·n²·D⁴`、`τ = C_Q·ρ·n²·D⁵/(2π)`(n = ω/2π)⇒ 折成 ω 的二次式;
  **`K_T = C_T·ρ·D⁴/(2π)²`、`K_Q = C_Q·ρ·D⁵/(2π)³` ⇒ ρ(空气密度)与 D(桨径)已被吸收进系数**。
- 读集(member):`prop_omega` [s^-1] `prop_K_T` [N·s²] `prop_K_Q` [N·m·s²];
  写集(member):`prop_thrust` [N] `prop_torque` [N·m]。
- ★ **口径**:`K_T`/`K_Q` 是**外注的数值化系数,不是物理属性** —— 换桨(换 D/C_T)或换气压
  (换 ρ)必须**重注系数**;条目本身不携带 ρ/D。失败:任一输入非有限 ⇒ 红。
- 用例 `aero-prop-thrust`(**人工手算核对**):ω = 200 s^-1、K_T = 1.25e-5 N·s²、K_Q = 2.5e-7 N·m·s²
  ⇒ ω² = 4.0e4 ⇒ **推力 T = 1.25e-5 × 4.0e4 = 0.5 N**、**扭矩 τ = 2.5e-7 × 4.0e4 = 0.01 N·m**;
  判据 `prop_thrust ≤ 0.5`(margin = 0.0)⇒ 成立。

**§11.21.2 `aero.drive@1.0`(T2 · member · 半隐式欧拉)**

- 物理式(逐步,dt = `view.step()`):
  ① 电机稳态转矩-转速直线:`I = (V − k_t·ω)/R`,`T_m = k_t·I`(标准直流电机稳态特性;
     **不是瞬态模型**:电感暂态/换向损失/温升降额都不在);
  ② 桨负载扭矩:`τ = K_Q·ω²`(与 §11.21.1 同口径);
  ③ 转动方程 + **半隐式欧拉**(ω 先更新、θ 用**新** ω):`α = (T_m − τ)/J`,
     `ω' = ω + α·dt`,`θ' = θ + ω'·dt`;
  ④ 能量累积:`P = V·I`,`E' = E + P·dt`。
- 读集(member):`prop_theta` [1](框架词表无弧度 ⇒ 无量纲)· `prop_omega` [s^-1] ·
  `motor_V_supply` [V] · `motor_k_t` [N·m/A] · `motor_R_w` [Ω] · `J_total` [kg·m²] ·
  `prop_K_Q` [N·m·s²] · `energy_J` [J];
  写集(member):`prop_theta` · `prop_omega` · `motor_current` [A] · `motor_torque` [N·m] ·
  `electrical_power` [W] · `energy_J` [J]。
- 失败:任一输入非有限,**或 `J ≤ 0` / `R ≤ 0` / `k_t ≤ 0`** ⇒ 红(与原型逐字同源)。
- ★ T2 ⇒ **ω/θ/E 依赖步长**(一阶)⇒ 判据须写明步长。
- 用例 `aero-drive-spinup`(**人工手算核对**,1 步 · dt = 0.1 s):
  初态 θ=0、ω=0、E=0;V = 6 V、k_t = 0.01 N·m/A、R = 3 Ω、J = 2e-4 kg·m²、K_Q = 2.5e-7 N·m·s²
  ⇒ ① `I = (6 − 0)/3 = 2 A`、`T_m = 0.01 × 2 = 0.02 N·m`;
  ② `τ = 2.5e-7 × 0² = 0`;
  ③ `α = 0.02 / 2e-4 = 100 s^-2` ⇒ **ω₁ = 0 + 100 × 0.1 = 10 s^-1**、**θ₁ = 0 + 10 × 0.1 = 1.0**;
  ④ `P = 6 × 2 = 12 W` ⇒ **E₁ = 0 + 12 × 0.1 = 1.2 J**;
  判据 `prop_theta ≥ 0.9`(margin = 0.1)⇒ 成立。

落地说明:[`../docs/adr/0075-aero-propulsion.md`](../docs/adr/0075-aero-propulsion.md)(来源 · 备选 · 不做什么)。

## §12 行为库 `cs-v1`(咖啡机开关执行器)

> **一句话**:这一节是**咖啡机开关执行器**三个行为(`cs.actuate@2.0` / `cs.mount@2.0` /
> `cs.supply@2.0`)的规格 —— **力学闭环**、**夹持与漆面**、**指令与电**,
> 在框架里**怎么算、算到什么数、什么时候算不出来**,写在这里。
>
> | 件 | 路径 |
> |---|---|
> | 实现 | [`../kernel-rs/src/cs_v1.rs`](../kernel-rs/src/cs_v1.rs)(三个 `simspace_fx_cs_*`) |
> | 注册 | [`../kernel-rs/src/fixtures.rs`](../kernel-rs/src/fixtures.rs)(`("cs.actuate","2.0")` 等三条) |
> | 契约 | [`../apps/coffee-switch-actuator/MODEL.md`](../apps/coffee-switch-actuator/MODEL.md) §3(行为语义)· §4(判据)· §7(诚实的边界) |
> | 落地稿 | [`../docs/design/model-library/coffee-behaviors.md`](../docs/design/model-library/coffee-behaviors.md)(做到哪一步 · **11 条显式登记的缺口** · 对拍) |
>
> ★ **为什么这一节在框架的规格文件里**:行为库的 id / 版本 / 作用域 / 读写集 / 语义 /
> **精确数值** / **失败分类**都在这里 —— 与 `asm.*`/`conf.*`/`le.*`/`mech.*` 同一套规矩
> ([`README.md`](./README.md) §8 纪律 2)。
>
> ★ **不新增任何系统概念**:六类词汇 / 三动作 / 四槽 / 归属键两条**一字未动**;
> 新行为 = **新夹具**(新注册项 + 规格 + 用例 + 快照),照 `le.*`/`mech.*` 先例。
>
> ★ **编号说明**:任务单里写的是「§10」—— 本文件的 §10(`visual-map` 词汇)与 §11(`mech-v1`)
> **已被占用** ⇒ 咖啡机这一节落在 **§12**;**既有小节编号一字未改**(不动别人的交叉引用)。
>
> ★ **本节是"照实现写的"**(2026-12-12 补写):实现先于规格(逆序)⇒ 规格按**实现的真实语义**写,
> 并把**实现没有的物理**逐条登记成缺口(§12.5)—— ★ **不许把缺口写成"支持"**。

### 12.0 通用约定

| 项 | 约定 |
|---|---|
| 版本 | 全部 **`2.0`**(与 `asm.*`/`conf.*`/`le.*`/`mech.*` 的 `1.0` 不同 —— 咖啡机这三个是第二版语义) |
| 部署形态 | 全部 `inproc`(进程内) |
| 作用域 | **全部 `pair`(成员对级)** —— 框架的归属键只有成员级与成员对级两种 |
| 谓词 | 每个行为**一个专属角色量**(MODEL.md §8.4):`actuation_role@pair = "actuation"`(对 `drive_machine`)· `mounting_role@pair = "mounting"`(对 `bracket_machine`)· `supply_role@pair = "supply"`(对 `ble_power`) |
| 时间作用域 | 三条都是 **`always`**(每个步都跑一遍) |
| 一次调用 | 处理**整个作用域目标集**(ADR-0040 §2) |
| 成员对的两片 | 成员对按 **id 字典序**规范(`cs_v1.rs:98–110`)⇒ 本库三个对**恰好都是字典序在前的一半在前**:`ble`/`bracket`/`drive` 是半 0,`power`/`machine`/`machine` 是半 1 |
| 数值 | IEEE-754 双精度;写出的每个值都必须是**有限数**(ADR-0041)⇒ 不有限 ⇒ `NON_FINITE_VALUE`,**那次写不生效** |
| 失败通道 | 行为用 ABI 的错误通道回报 ⇒ 内核把它映射成**结构化错误**(码/位置/原因/建议/细节) |

**失败分类**(统一口径;**不新增错误码**):

| 码 | 何时 | 责任方 | 出处 |
|---|---|---|---|
| `BAD_RESULT` | 参数非法(算不出来) | **行为**(本节实现) | `cs_v1.rs:250/260/270`(supply)· `408/418/428`(mount)· `996/1065/1075`(actuate) |
| `NON_FINITE_VALUE` | 算出来的数不是有限数(ADR-0041) | **行为** | `cs_v1.rs:113–123` |
| `UNDECLARED_READ` / `UNDECLARED_WRITE` | 读集/写集里少一个量 | **定义**(调用方) | `cs_v1.rs:87–96` |
| `INPUT_SOURCE_WRITE` | 行为要写**输入源** | **定义** | 装载期(ADR-0059)⇒ 见 §12.4 |

> ★ `BAD_RESULT` 与 `UNDECLARED_*` 的区别:**前者是"行为算不了",后者是"定义写错了"** ——
> 前者由行为返回结构化错误,后者由内核的写侧对账与能力通道产生。
>
> ★ **算不了 ⇒ 判据落「判不了」而不是「不成立」**:行为返回 `BAD_RESULT` ⇒ 该步的写**不生效**
> ⇒ 判据窗口里**没有数据** ⇒ 内核再报一条 `EMPTY_WINDOW` ⇒ 判定记录落 **判不了**
> (见证点 `quantity = "(未判定)"`、`value = null`)⇒ **不是**"不成立"。见 §12.4 与用例
> `cs-actuate-degenerate-illegal-param` / `cs-mount-degenerate-pad-k` / `cs-supply-degenerate-efficiency`。

### 12.1 `cs.supply@2.0` —— 成员对级(`ble` × `power`):指令与电

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 `ble_power`(谓词 `supply_role@pair = "supply"`) |
| 读集(实现**真读**) | 成员级 · 半 0(`ble`):`conn_interval_ms` `app_latency_ms` `i_sleep`;半 1(`power`):`v_in` `i_run` `t_action` `actions_per_day` `capacity_ah` `converter_eff`(`cs_v1.rs:154–189`) |
| 读集(落库定义**声明**、实现**不读**) | `supply_role` `latency` `avg_current` `battery_days` `protocol` **`i_active`** `v_logical` `v_motor` `v_logic` ⇒ ★ `i_active` 就是 **G-5** 的现场 |
| 写集(对级) | `latency` `energy_action` `avg_current` `battery_days`(`cs_v1.rs:192–208`) |
| `params` | 无 |
| 时间作用域 | `always` |
| 失败 | `converter_eff ≤ 0` ⇒ `BAD_RESULT`(`reads/converter_eff`)· `capacity_ah ≤ 0` ⇒ `BAD_RESULT`(`reads/capacity_ah`)· `i_run`/`t_action`/`actions_per_day` 任一 < 0 ⇒ `BAD_RESULT`(`reads/i_run`) |

**语义**(逐条与 MODEL.md §3.3、`tools/budget.py` 的 `supply()` 同式):

| 步 | 算式 | 出处 |
|---|---|---|
| ① | `latency = (conn_interval_ms + app_latency_ms) / 1000` [s] | `cs_v1.rs:282` |
| ② | `energy_action = v_in · i_run · t_action / converter_eff` [J] | `cs_v1.rs:284` |
| ③ | `avg_current = i_run · t_action · actions_per_day / 86400 + i_sleep` [A] | `cs_v1.rs:286` |
| ④ | `battery_days = capacity_ah / avg_current / 24` [天] | `cs_v1.rs:288` |

> ★ **精确数值**(标称参数:`conn = 30 ms`、`app = 120 ms`、`v_in = 9 V`、`i_run = 0.45 A`、
> `t_action = 0.6 s`、`actions_per_day = 12`、`capacity_ah = 2 Ah`、`converter_eff = 0.85`、
> `i_sleep = 2e-5 A`、`i_active = 0.015 A`):
> `latency = **0.15**` s · `energy_action = **2.8588235294117643**` J ·
> `avg_current = **5.874999999999999e-05**` A(58.75 µA)· `battery_days = **1418.4397163120568**` 天。
>
> ★ **G-5 已闭合(2026-12-12)**:日均电流**含** BLE 活动期项
> (`i_active · t_action · per_day / 86400` = 1.25 µA)。
> ★ **诚实边界**:那 1.25 µA 用的建模选择是"**BLE 动作期间活跃**" ——
> **不是实测占空比曲线**(真实 BLE 功耗曲线仍是已登记缺口 G-5 的残余部分)。
> ★ 旧值 `avg_current = 0.0000575` / `battery_days = 1449.2753623188407`(无活动期项)**已作废**。

### 12.2 `cs.mount@2.0` —— 成员对级(`bracket` × `machine`):夹持与漆面

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 `bracket_machine`(谓词 `mounting_role@pair = "mounting"`) |
| 读集(实现**真读**) | 成员级 · 半 0(`bracket`):`pad_count` `pad_k` `pad_area` `clamp_force` `paint_press_limit` `mu` `grip_need`(`cs_v1.rs:329–356`) |
| 读集(落库定义**声明**、实现**不读**) | `mounting_role` `pad_deflect` `pad_force` `pad_press` `grip_margin` **`geom_stop`** **`grip_need_residual`** `adj_x` `adj_z` `self_weight` `surface_paint` ⇒ ★ 后两个是 **G-2(D3)** 的现场 |
| 写集(对级) | `pad_deflect` `pad_force` `pad_press` `grip_margin`(`cs_v1.rs:359–374`) |
| `params` | 无 |
| 时间作用域 | `always` |
| 失败 | `paint_press_limit ≤ 0` ⇒ `BAD_RESULT`(`reads/paint_press_limit`)· `pad_area ≤ 0` **或** `pad_k ≤ 0` ⇒ `BAD_RESULT`(`reads/pad_area`)· `grip_need ≤ 0` ⇒ `BAD_RESULT`(`reads/grip_need`) |

**语义**(逐条与 MODEL.md §3.2、`tools/budget.py` 的 `mounting()` 同式):

| 步 | 算式 | 出处 |
|---|---|---|
| ① | `pad_force = clamp_force / max(pad_count, 1)` [N] | `cs_v1.rs:440` |
| ② | `pad_press = pad_force / pad_area` [Pa] | `cs_v1.rs:442` |
| ③ | `pad_deflect = pad_force / pad_k` [m] | `cs_v1.rs:444` |
| ④ | `grip_margin = mu · clamp_force / grip_need_residual`(★ 有几何限位档)`或 / grip_need`(保守档) | `cs_v1.rs` |

> ★ **精确数值**(标称参数:`clamp_force = 12 N`、`pad_count = 2`、`pad_area = 1.5e-4 m²`、
> `pad_k = 60 N/m`、`mu = 0.8`、`grip_need = 11.4 N`、`geom_stop = 1`、`grip_need_residual = 2.5 N`):
> `pad_force = **6.0**` N · `pad_press = **40000.0**` Pa · `pad_deflect = **0.1**` m ·
> `grip_margin = **3.8400000000000007**`。
>
> ★ **G-2(D3) 已闭合(2026-12-12)**:④ 现在**真读** `geom_stop` 与 `grip_need_residual` ⇒
> **有几何限位 ⇒ 摩擦只需兜住残余反力 2.5 N** ⇒ 余量 3.84 ≥ 1 ⇒ C8 判**成立**。
> ★ 保守档 `grip_need = 11.4 N` ⇒ `0.8421052631578948` **仍可算**(无几何限位时走这一档)，
> 但**不再是本空间的默认口径**。⇒ 旧的"两个口径结论相反"已消。
>
> ★ **缺口 G-4**:③ 只按**线性弹性**算 ⇒ 胶垫的**滞回/蠕变**没有权威数据 ⇒ 不建模。

### 12.3 `cs.actuate@2.0` —— 成员对级(`drive` × `machine`):力学闭环(一次动作的整段评估)

| 项 | 内容 |
|---|---|
| 作用域 | 成员对 `drive_machine`(谓词 `actuation_role@pair = "actuation"`) |
| 读集(实现**真读**) | 成员级 · 半 0(`drive`):文本 `mech` `motor_kind`;数值 `eta_gear` `eta_mech` `rpm_free` `tau_stall_out` `pulley_r` `pitch_r` `lead` `crank_r` `tongue_r` `stroke` `spring_k` `preload` `spring_travel_max` `park_lift` `clearance` `v_nom` `r_arm` `i_stall` `i_free` `i_limit` `inertia` `cmd_target`(`cs_v1.rs:885–923`);半 1(`machine`):`span` `detent_force` `peak_width` `slope_force` `overrun` `force_break` `misfit_dx`(`cs_v1.rs:924–939`) |
| 读集(落库定义**声明**、实现**不读**) | `actuation_role` 与 17 个自己写的对级量 · `gear_ratio` **`k_t`** `self_lock` **`span_max`** **`detent_force_max`** `offset_front` `offset_left` `bar_height` `machine_depth` `keepout_front` `misfit_dz` `misfit_tilt` ⇒ ★ `span_max`/`detent_force_max` 是 **G-1(D2)** 的现场,`k_t` 是 **G-10** 的现场 |
| 写集(对级,17 个) | `carriage_pos` `contact_force` `switch_state` `flip_margin` `peak_force` `residual_force` `stall_flag` `action_time` `damage_risk` `phase` `motor_i` `motor_omega` `stroke_needed` `stroke_available` `f_cap` `force_margin` `i_limit_set`(`cs_v1.rs:942–967`) |
| `params` | `ramp_s`(默认 **0.05** s)· `stall_hold_ms`(默认 **60** ms)· `timeout_s`(默认 **1.5** s)· `stall_omega_frac`(默认 **0.15**)(`cs_v1.rs:970–985`) |
| 时间作用域 | `always` |
| 内部积分 | `dt = 0.0002 s`、上限 `4 s`(与 `tools/budget.py` 的 `simulate()` 同口径)(`cs_v1.rs:48–51`) |
| 失败 | `mech` ∉ {`belt` `rack` `screw` `crank` `sector` `tongue`} ⇒ `BAD_RESULT`(`reads/mech`)· `stroke ≤ 0` **或** `inertia ≤ 0` ⇒ `BAD_RESULT`(`reads/stroke`)· `span ≤ 0` **或** `detent_force ≤ 0` **或** `force_break ≤ 0` ⇒ `BAD_RESULT`(`reads/span`) |

**逐步语义**(MODEL.md §3.1 的 ①–⑨;一次调用 = **一整段动作**:接近 → 越峰翻档 → 回谷底):

| 步 | 做什么 | 出处 |
|---|---|---|
| ① | **速度环 + 蠕行**:正常段半速接近;离峰还有 `peak_width` 时降到 **12%** 速度蠕行 | `cs_v1.rs:690–705` |
| ② | **波形面阻力**:`F(x) = F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)`(`d` = 到最近一个峰的距离) | `cs_v1.rs:598–604` · `707–716` |
| ③ | **电机**:直流 `τ = K_t'·(I_limit − I_free·ω/ω_free)`(摩擦地板);步进/舵机:恒扭矩 + 限流 | `cs_v1.rs:718–724` |
| ④ | **传动**:`x(θ)` 与**力臂** `m(θ)`(同步带/齿条 `m=r` · 丝杠 `m=L/2π` · 曲柄 `m=r·cosθ`) | `cs_v1.rs:541–560` · `726–732` |
| ⑤ | **出力上限**:`F_cap = min(η_gear·η_mech·τ_max/m_min, preload + k·限动簧)` | `cs_v1.rs:633–641` |
| ⑥ | **实际接触力**:`F = min(波形面阻力, 机构出力, 机械封顶)` | `cs_v1.rs:734–737` |
| ⑦ | **越峰翻档**:滑块越过峰**且**力到门槛(`≥ 0.9·detent_force`)⇒ 状态翻转 ⇒ 固件立刻回谷底 | `cs_v1.rs:751–756` |
| ⑧ | **三道保护**:限流(力上限)· 行程终点(机械限位)· 堵转/超时 | `cs_v1.rs:743–749` · `793–798` |
| ⑨ | **堵转判据**:"电流被顶在限流值上"(`I_dem ≥ 0.95·I_limit`)**而且**"滑架没在动"(`|Δx|/dt < stall_omega_frac × 指令速度`) | `cs_v1.rs:761–790` |

**派生量**(脚本没有、运行期有的):

| 量 | 口径 | 出处 |
|---|---|---|
| `stroke_needed` | `2·(span/2 + peak_width/2 + overrun + |misfit_dx|)` —— ★ 用**标称** `span` | `cs_v1.rs:643–645` |
| `i_limit_set` | 反解限流电流(把出力上限顶到力窗口中点)—— ★ 用**标称** `detent_force` | `cs_v1.rs:647–654` |
| `f_cap` | 见 ⑤ | `cs_v1.rs:636–641` |
| `force_margin` | `(f_cap − detent_force) / detent_force` | `cs_v1.rs:837–841` |
| `damage_risk` | `peak_force / force_break` | `cs_v1.rs:1089–1093` |
| `residual_force` | 抬起(`park_lift > 0`)⇒ **0**;否则 ⇒ `slope_force` | `cs_v1.rs:819–826` |
| `switch_state` | 翻档且方向为负 ⇒ **1**(关位);否则 **0** | `cs_v1.rs:828` |
| `phase` | 0 待命 · 1 动作中 · 2 完成 · 3 堵转保护 | `cs_v1.rs:849–854` |
| `motor_i` | 正常结束 ⇒ **0**(电机停);靠堵转/超时收尾 ⇒ 那一刻的**需求电流** | `cs_v1.rs:810–817` |

> ★ **精确数值**(标称参数:同步带 `pulley_r = 5.1 mm` · `rpm_free = 200` · `η_gear = 0.8` ·
> `η_mech = 0.7` · `tau_stall_out = 0.55` · `i_stall = 1.2` · `i_free = 0.12` ·
> `i_limit = 0.6` · `v_nom = 9` · `r_arm = 7.5` · `inertia = 2e-4` · `stroke = 30 mm` ·
> `spring_k = 4000` · `preload = 1.5` · `spring_travel_max = 2 mm` · `park_lift = 1 mm` ·
> `clearance = 0.5 mm` · `cmd_target = 1`;机器:`span = 18 mm` · `detent_force = 3.5 N` ·
> `peak_width = 2 mm` · `slope_force = 0.5 N` · `overrun = 1 mm` · `force_break = 20 N` ·
> `misfit_dx = 1.5 mm`):
>
> | 量 | 值 |
> |---|---|
> | `flip_margin` | **1.0**(越峰翻档成立) |
> | `f_cap` | **9.5** N(机械封顶 `preload + k·限动簧` = 1.5 + 4000×0.002) |
> | `peak_force` | **3.4929201458792503** N |
> | `action_time` | **0.6881999999999568** s |
> | `phase` / `stall_flag` / `residual_force` | **2** / **0** / **0** |
> | `damage_risk` | **0.1746460072939625** |
> | `force_margin` | **0.1875**(★ G-1 闭合后按最坏 `detent_force_max = 8 N` 算;旧值 1.7142857142857142 是按标称 3.5 N 的) |
> | `stroke_needed` / `stroke_available` | **0.027** m / **0.03** m(★ 按最坏 `span_max = 20 mm`;旧值 0.024999999999999998 是按标称 18 mm 的) |
> | `i_limit_set` | **0.19468671721861106** A(★ 按最坏 `detent_force_max`;旧值 0.12877315933200037 是按标称的) |
>
> ★ **缺口 G-1(D2) 在这两个数里看得见**:按**最坏** `span_max = 20 mm` 算,`stroke_needed` 会是
> **0.027 m** ⇒ C2 判**不成立**;按**最坏** `detent_force_max = 8 N` 算,`i_limit_set` 会是
> **0.1947 A** ⇒ C10 判**成立**。⇒ **读集里声明了这两个量,实现不用它们** ⇒ 运行期结论与
> `tools/budget.py` 的**声明组/设计流程组**不同(落地稿 §2 的 D2)。

### 12.4 判据三态与见证点要求

| 项 | 要求 |
|---|---|
| 三态 | **成立 / 不成立 / 判不了** —— 框架既有,`cs-v1` **不新增**第四个结论词 |
| 谁产结论 | 判据(`conf.criterion` 判 ≤ · `conf.min_criterion` 判 ≥)读 `cs-v1` 写出的对级量 ⇒ 四槽判定记录 |
| 见证点 | `{quantity, mode, value, threshold, margin, margin_saturated, dimension, time, target}` —— ★ **必须指向一个量**;退化时 `quantity = "(未判定)"`、`value = null` |
| ★ **方向** | MODEL.md §4 的意图:**C1/C4/C8/C10 是「≥」**(越峰成功 · 出力余量 · 夹持余量 · 限流电流)⇒ 用 `conf.min_criterion`;**C2/C3/C5/C6/C7/C9 是「≤」** ⇒ 用 `conf.criterion`。⇒ **方向搞错过一次**(落地稿 §4)⇒ **这一条写进规格** |
| ★ **退化 ⇒ 判不了** | 行为返回 `BAD_RESULT` ⇒ 写**不生效** ⇒ 判据窗口**没有数据** ⇒ 内核再报 `EMPTY_WINDOW` ⇒ 结论 **判不了**、退出码 **2** ⇒ ★ **不是**"不成立" |
| ★ **参数合法但物理上做不到 ⇒ 不成立** | 例如 `i_limit = 0`(推不动):行为**判得了** ⇒ 堵转保护(`stall_flag = 1` · `phase = 3`)⇒ 越峰判据落 **不成立**、退出码 **1** ⇒ ★ **不要**把它写成"判不了" |
| 输入源 | `actions_per_day`(使用强度假设)与 `app_latency_ms`(App 侧延迟假设)带 `kind: "input"` ⇒ 外部给定 · 只读 · **不许被写** ⇒ 任何行为写它 ⇒ **装载期** `INPUT_SOURCE_WRITE`(ADR-0059)⇒ **不是**运行期的"不成立" |

### 12.5 ★ 已知缺口(11 条 —— **不支持**什么,写清楚)

> **纪律**:算不出来的**不用假实现糊过去** —— 登记成缺口,并写清"缺什么权威/机理"。
> ★ 下面每一条**都是"不支持"**,不是"支持"(编号沿用落地稿 §3 的 G-1…G-11)。

| # | 缺口 | 缺什么 | 后果(实测) |
|---|---|---|---|
| **G-1** | **D2**:最坏跨度 `span_max` 与最坏脱扣阻力 `detent_force_max` **不在实现的读集里**(落库定义声明了,实现不读) | 读集本身(空间定义 ⇒ Lead 决策) | 行程预算与力窗口**只能按标称算** ⇒ `stroke_needed = 0.025`(不是 0.027)· `i_limit_set = 0.1288`(不是 0.1947)⇒ **连带 C2 / C10 的结论与 `tools/budget.py` 不同**(用例 `cs-actuate-stroke-nominal-span`) |
| **G-2** | **D3**:几何限位标志 `geom_stop` 与残余反力 `grip_need_residual` **不在实现的读集里** | 读集本身 | 夹持余量只能按**保守档**算 ⇒ `grip_margin = 0.842` ⇒ **C8 判不成立**(按几何限位档应是 3.84 ⇒ 成立)⇒ **口径差异**(用例 `cs-mount-grip-not-met`) |
| **G-3** | 真实 **μ(T)**(摩擦系数随温度) | 实验数据 | 夹持余量按**常温常系数**算(μ = 0.8 常量)⇒ 高温/低温工况**不覆盖** |
| **G-4** | 胶垫的**滞回/蠕变**(加载-卸载不同路径) | 实验数据 | `pad_deflect` 只按**线性弹性**算 ⇒ 卸载残留变形**不建模** |
| **G-5** | **BLE 占空比 / 真实功耗曲线**(`i_active` 声明在读集里但**没进模型**) | 真实 BLE 功耗曲线 | `avg_current` 只按"动作期摊到一天 + 睡眠电流"算 ⇒ **真实续航偏乐观** |
| **G-6** | **电池内阻 / 自放电 / 温度效应** | 电芯实测数据 | `battery_days` 只按**标称容量**算(理想)⇒ 真实续航**偏乐观** |
| **G-7** | **压指与波形面的接触力学**(摩擦、爬坡、抬起机构) | 实验/仿真权威 | 波形面阻力是**唯象曲线**(`F_slope + (F_detent − F_slope)·max(0, 1 − d/d_peak)`)⇒ **无摩擦、无爬坡** ⇒ 真实接触力**不覆盖** |
| **G-8** | **"开关卡死"(堵转演练)在空间里表达不出来** | 空间定义缺"波形面阻力无限大"的输入(脚本有 `--jam`) | ★ **精确边界**(实测):**"开关卡死"这个工况**运行期**没有输入** ⇒ 脚本的 `--jam` 演练**无对应运行期证据**;但**"驱动推不动"**(`i_limit` 不足 ⇒ 电流顶在限流上且滑架没动)**可以**表达 ⇒ **堵转闸能被触发**(用例 `cs-actuate-i-limit-infeasible`:`stall_flag = 1` · `phase = 3` · `motor_i = 1.2`) |
| **G-9** | 真实**电机特性**(力矩-转速曲线、温度、批次差) | 电机实测 | 直流机按 `τ = K_t'·(I_limit − I_free·ω/ω_free)` 的**线性摩擦地板**算 ⇒ 真实特性**不覆盖** |
| **G-10** | 属性 `k_t`(0.0125 N·m/A)是**电机侧**常数,与减速后的**输出侧不自洽**(输出侧应为 `tau_stall_out / i_stall` = 0.458 N·m/A) | 定义一致性(Lead 决策) | 行为**不用** `k_t`,改用输出侧自洽值(`cs_v1.rs:632–635`)⇒ 属性与算式的关系**待登记** |
| **G-11** | **立柱挠曲**(PA12 打印件端部挠度 8.0 mm) | 见 MODEL.md §7 第 8 条 | 压不准波形面 ⇒ **越峰角度偏差不建模** |

### 12.6 精确数值汇总(手算逐位可复核)

> ★ **2026-12-12 刷新**(G-1/G-2/G-5 真读之后):下表的数值**全部按最坏值口径 / 几何限位档 / 含 BLE 活动期项**重算。
> 旧值(`avg_current=0.0000575` · `battery_days=1449.2753623188407` · `grip_margin=0.8421052631578948` ·
> `stroke_needed=0.024999999999999998` · `i_limit_set=0.12877315933200037`)**已作废** ——
> 那是"声明了但没读"的旧口径留下的数。
> 下列值与 `conformance/snapshots/` **逐位一致**(机器证据)。

| 条目 | 输入 | 输出(精确值) |
|---|---|---|
| `cs.supply` | `conn = 30`、`app = 120`、`v_in = 9`、`i_run = 0.45`、`t_action = 0.6`、`per_day = 12`、`cap = 2`、`eff = 0.85`、`i_sleep = 2e-5`、`i_active = 0.015` | `latency = **0.15**` · `energy_action = **2.8588235294117643**` · `avg_current = **5.874999999999999e-05**`(★ 含 BLE 活动期项 `i_active·t_action·per_day/86400` = 1.25 µA)· `battery_days = **1418.4397163120568**` |
| `cs.mount` | `clamp = 12`、`count = 2`、`area = 1.5e-4`、`k = 60`、`mu = 0.8`、`need = 11.4`、`geom_stop ≥ 0.5`、`residual = 2.5` | `pad_force = **6.0**` · `pad_press = **40000.0**` · `pad_deflect = **0.1**` · `grip_margin = **3.8400000000000007**`(★ 几何限位档 `μ·clamp/grip_need_residual`;保守档 `0.8421052631578948` 已不适用) |
| `cs.actuate`(正常) | 见 §12.3 的标称参数(**按 `span_max` / `detent_force_max`**) | `flip_margin = **1.0**` · `f_cap = **9.5**` · `peak_force = **3.4929201458792503**` · `action_time = **0.6881999999999568**` · `stroke_needed = **0.027**`(★ 按最坏 `span_max`)· `i_limit_set = **0.19468671721861106**`(★ 按最坏 `detent_force_max = 8 N`)· `force_margin = **0.1875**` |
| `cs.actuate`(`i_limit = 0`) | 同上,只把 `i_limit` 覆盖成 0 | `stall_flag = **1.0**` · `phase = **3.0**` · `motor_i = **1.2**` · `f_cap = **0.0**` · `carriage_pos = **-0.015**` · `flip_margin = **0.0**` · 越峰判据 **不成立** |

### 12.7 钉住它们的用例

| 用例 | 钉住什么 | 判据三态 |
|---|---|---|
| `cs-actuate-flip-success` | 正常工况:越峰**成立** + 见证点(quantity/value/threshold/margin)+ 状态量(`f_cap` 9.5 · `peak_force` · `action_time` · `phase` 2 · `stall_flag` 0 · `residual_force` 0 …) | **成立** |
| `cs-actuate-stroke-nominal-span` | ★ **G-1(D2) 的后果**:`stroke_needed = 0.027`(按最坏 `span_max`)=> C2 **不成立**(见证点 0.027 / 阈值 0.025 / margin −0.002) | **不成立** |
| `cs-actuate-degenerate-illegal-param` | 退化:`stroke = 0` ⇒ `BAD_RESULT`(`reads/stroke`)+ `EMPTY_WINDOW` ⇒ **判不了** | **判不了** |
| `cs-actuate-i-limit-infeasible` | 边界:`i_limit = 0` ⇒ 堵转保护(`stall_flag = 1` · `phase = 3` · `motor_i = 1.2`)⇒ 越峰 **不成立** · 退出码 1 | **不成立** |
| `cs-mount-clamp-and-paint` | 正常工况:胶垫力/压强/压缩量/夹持余量四项 + 漆面判据**成立** + 见证点 | **成立** |
| `cs-mount-grip-not-met` | ★ **G-2(D3) 的后果**:几何限位档 ⇒ `grip_margin = 3.84 ≥ 1` ⇒ C8 **成立** | **成立** |
| `cs-mount-degenerate-pad-k` | 退化:`pad_k = 0` ⇒ `BAD_RESULT`(`reads/pad_area`)⇒ **判不了** | **判不了** |
| `cs-supply-closed-form` | 正常工况:四项闭式(延迟/能耗/日均电流/续航)+ 续航判据**成立** + 见证点(★ G-5:日均电流**含** BLE 活动期项) | **成立** |
| `cs-supply-degenerate-efficiency` | 退化:`converter_eff = 0` ⇒ `BAD_RESULT`(`reads/converter_eff`)⇒ **判不了** | **判不了** |
| `cs-actuate-input-source-write` | 装载期:给 `cs.actuate` 的写集塞输入源 ⇒ `INPUT_SOURCE_WRITE` | ——(装载期红,**不是**"不成立") |
| `cs-mount-input-source-write` | 装载期:同上(给 `cs.mount`)⇒ `INPUT_SOURCE_WRITE` | ——(装载期红) |
| `cs-supply-input-source-write` | 装载期:同上(给 `cs.supply`)⇒ `INPUT_SOURCE_WRITE` | ——(装载期红) |

> ★ **G-8(开关卡死)** 的新输入位 `machine.switch_jammed`(`kind:"input"` · ADR-0059)⇒
> ⑧⑨ 两道闸(堵转/超时)**运行期可触发** ⇒ 由 `cs_v1.rs` 的单测
> `jammed_switch_trips_stall_protection` 实证(卡死 ⇒ flip 0 · stall 1 · phase 3 · 残余力 0)。

> ★ 这 **12** 条用例与 **12** 份快照在 `./cases/` 与 `./snapshots/`;
> **既有 144 条用例与快照逐字节不变**(新行为 = 新条目)。
>
> ★ **用例里的空间是"缩减空间"**:落库定义
> ([`../apps/coffee-switch-actuator/space/cs-actuator.json`](../apps/coffee-switch-actuator/space/cs-actuator.json))
> 的 **16 个成员**里,只有 `drive` `machine` `bracket` `ble` `power` **5 个**参与这三个行为
> ⇒ 用例只带这 5 个成员(其余 11 个是几何件)⇒ **读集 / 写集 / 判据 / 阈值与落库定义逐条一致**,
> **数值逐位相同**(用例的期望值是手写的,再与内核实测对账 —— 对不上就不发文件)。
>
> ★ **这 12 条用例是手写的**(不是 `gen_cases` 生成的):本轮的写域不含
> [`../kernel-rs/src/bin/gen_cases.rs`](../kernel-rs/src/bin/gen_cases.rs) ⇒ **登记为偏差**,
> 待 Lead 决定是否把它们并进生成器。


## §13 判据类入库(2026-12-27 · 第三轮 B 项;兄弟树原型提升进主仓)

> ★ **判据类 vs 函数类分体例**:本节两条都是**判据**(判某个量/组条件合不合格:
> 读集 + 阈值口径 + 聚合),不是 `aero.prop` 那种函数。C ABI 零改动。

### §13.1 `mech.check_balance@1.0` —— 静力平衡判据

- **原型**:`/simspace-root/projects/simspace-apps/flap-plane/ext/mech_ext.c:821`(逐行对齐移植)。
- **物理式**:`rel = |ΣN − W| / W;成立 ⇔ rel ≤ tol`;裕度 = tol − rel。
- **读集**:`[Σ法向力(N), 总重(N), 容差(1)]` —— 都是成员变量(外部算好/publish 后判)。
- **手算核对**(用例 `mech-check-balance`):ΣN=980 N、W=1000 N、tol=0.05
  ⇒ rel = 20/1000 = **0.02** ≤ 0.05 ⇒ **成立**,margin = 0.05 − 0.02 = **0.03**;
  witness 附 sum_normal_N=980、total_weight_N=1000。
- **缺口**:对应 `physics-gaps.json` 的 `flight.stability`(「配平点存在」一半)。

### §13.2 `aero.check_cg@1.0` —— 配平判据

- **原型**:`/simspace-root/projects/simspace-apps/rc-plane/ext/aero_ext.c:375`(逐行对齐移植)。
- **物理式**:成立 ⇔ `frac ≥ min_frac` **且** `in_chord ≥ 0.5` **且** `above > 0`;
  见证裕度取**最紧**一项(在弦外 ⇒ −1;低于推力线 ⇒ −|above|)。
- **读集**:`[重心弦长比(1), 最小弦长比(1), 在弦内(1), 高于推力线(mm)]`。
- **手算核对**(用例 `aero-check-cg`):frac=0.35、min=0.25、in_chord=1、above=12 mm
  ⇒ **成立**,margin = 0.35 − 0.25 = **0.10**,cg_above_thrust_mm=12。
- **缺口**:同上(`flight.stability`)。

### §13.3 移植批次登记(诚实,滚动更新)

- §13.1/§13.2(check_balance / check_cg):2026-12-27 第一批 ✓ 用例齐。
- §13.4–§13.6(gravity / publish / hertz):2026-12-27 第二批 ✓ 用例齐(生产槽名)。
- **§13.7–§13.9(joint.demand / joint.face / joint.face_hold):移植已入库;最小用例阻塞于 loader 多 pair 同名属性接线**(face pair 注入 −1 经 read_value 读回 Ok(0.0))—— 场景级对拍在完整 flap-plane 空间上已通过(见下),最小独立用例待 loader 侧确认后补。
- **mech.dyn(468 行):2026-12-27 第三批移植 ✓,验收 = 场景级跨实现对拍(car_moves 15000 步 ⇒ 一致,见 §13.11)。**

### §13.10 `mech.dyn` 槽名 ↔ 槽序映射表(73 读;L-11 兜底:空间侧改槽名/改序 ⇒ 对账即红)

> ★ 来源:C 原型枚举 D_*(mech_ext.c)↔ 生产 declaration-c 的 mech.dyn 读声明,**逐序 1:1**;
> 49/73 名字不同但物理量一一对应(如 D_MASSTOT↔body_mass_kg、D_FL_RL↔flapl_r)⇒ 移植按索引取值,本表兜底。

### §13.10 `mech.dyn` 槽名 ↔ 槽序映射表(73 读;L-11 兜底:空间侧改槽名/改序 ⇒ 对账即红)

| 槽序 | C 原型枚举 | 生产声明(declaration-c) |
|---|---|---|
| 0 | D_THETA_A | theta_A |
| 1 | D_OMEGA_A | omega_A |
| 2 | D_THETA_B | theta_B |
| 3 | D_OMEGA_B | omega_B |
| 4 | D_THETA_C | theta_C |
| 5 | D_OMEGA_C | omega_C |
| 6 | D_THETA_E | theta_E |
| 7 | D_OMEGA_E | omega_E |
| 8 | D_THETA_W | theta_W |
| 9 | D_OMEGA_W | omega_W |
| 10 | D_XBODY | x_body |
| 11 | D_VBODY | v_body |
| 12 | D_ENERGY | energy_J |
| 13 | D_VOLT | motor_V_supply |
| 14 | D_KT | motor_k_t |
| 15 | D_RW | motor_R_w |
| 16 | D_GEARHEAD | motor_gearhead |
| 17 | D_JA | J_A |
| 18 | D_JB | J_B |
| 19 | D_JC | J_C |
| 20 | D_JE | J_E |
| 21 | D_JW | J_W |
| 22 | D_TREACT_L | flap_T_react_l |
| 23 | D_TREACT_R | flap_T_react_r |
| 24 | D_JBACK | mesh_backlash_j |
| 25 | D_KSPUR | mesh_k_spur |
| 26 | D_CSPUR | mesh_c_spur |
| 27 | D_KCFRIC | mesh_k_crown |
| 28 | D_CCFRIC | mesh_c_crown |
| 29 | D_ETAS | mesh_eff_spur |
| 30 | D_ETAC | mesh_eff_crown |
| 31 | D_RPIN | mesh_r_pin |
| 32 | D_RGEAR | mesh_r_gear |
| 33 | D_RCROWN | mesh_r_crown |
| 34 | D_RWGEAR | mesh_r_wgear |
| 35 | D_RWHEEL | wheel_R |
| 36 | D_MUROLL | mu_roll |
| 37 | D_MUGROUND | mu_ground |
| 38 | D_NLEFT | ground_N_left |
| 39 | D_NRIGHT | ground_N_right |
| 40 | D_MASSTOT | body_mass_kg |
| 41 | D_VREF | ground_slip_ref_v |
| 42 | D_FL_RL | flapl_r |
| 43 | D_FL_LL | flapl_L |
| 44 | D_FL_EL | flapl_e |
| 45 | D_FL_HYL | flapl_hy |
| 46 | D_FL_HZL | flapl_hz |
| 47 | D_JWINGL | J_wing_l |
| 48 | D_FL_RR | flapr_r |
| 49 | D_FL_LR | flapr_L |
| 50 | D_FL_ER | flapr_e |
| 51 | D_FL_HYR | flapr_hy |
| 52 | D_FL_HZR | flapr_hz |
| 53 | D_JWINGR | J_wing_r |
| 54 | D_SLIPABSMAX | slip_abs_max |
| 55 | D_FORCEPEAK | mesh_force_peak |
| 56 | D_IPEAK | motor_current_peak |
| 57 | D_KNOCK | mesh_knock_count |
| 58 | D_OMEGASTEADY | omega_e_steady |
| 59 | D_RATIOOBS | gear_ratio_obs |
| 60 | D_STEADYT | steady_time_s |
| 61 | D_TGRAV | T_wing_gravity_peak |
| 62 | D_CONTACT1 | mesh_contact_1 |
| 63 | D_CONTACT2 | mesh_contact_2 |
| 64 | D_CONTACT3 | mesh_contact_3 |
| 65 | D_CONTACT4 | mesh_contact_4 |
| 66 | D_FORCEPEAK_TOOTH | mesh_tooth_force_peak |
| 67 | D_BACKLASH_OBS | backlash_obs |
| 68 | D_KNOCKRATE | mesh_knock_rate |
| 69 | D_CDEMAND | crown_torque_demand |
| 70 | D_CSLIP | crown_slip |
| 71 | D_TMAX | crown_T_max |
| 72 | D_SLIPABSMAX_STEADY | slip_abs_max_steady |


### §13.11 `mech.dyn@1.0` —— 整车涌现动力学(2026-12-27 第三批入库)

- **原型**:mech_ext.c:228–906(468 行;逐行移植)· **scope**:member + predicate in_group massive(单 target:整车成员;5 刚体 = 该成员实例的内部状态)。
- **结构**:① 电机(V−k_t·ω_rotor)/R_w → ② 四杆翼(两圆求交解 φ;惯性反力矩 + 重力力矩 ±T_peak·sinβ,左右反相)→ ③ 四级柔性啮合(rack 坐标单边带隙 j/2;隐式后向欧拉接触求解,无条件稳定;冠级容量钳位)→ ④ 轮地(正则化库仑摩擦 tanh + 滚阻)→ ⑤ 半隐式积分(先 ω 后 θ)→ ⑥⑦ 电气/观测量 → ⑧ P-G2/P-G10d/P-G1b/P-G6b 累加器(全程运行最大 + 稳态窗 t≥2s 增量均值;起步瞬态伪值剔出判定窗)。
- **写槽 57**:基线 56 + steady 尾槽(**ABI 兼容逻辑原样移植**:按框架声明与否读/写/置写掩码)。
- **验收 = 场景级跨实现对拍**(ADR-0074 一等验证):`flap-plane-car_moves`(15000 步)
  ⇒ A(Rust 主库)vs B(原型 .so,--registry /tmp/fp-registry):
  **events / execution_order / records / summary 全部逐项一致**(cross_impl_parity,易变锚剔除口径)。
  关键见证:car_moves_ok 成立 · x_body = 0.41450983390386903(与源树旧信封逐位一致)。

### §13.12 `mech.check_le` / `mech.check_ge` / `mech.check_eq` —— 通用比较判据(2026-12-27 B② 入库)

- **原型**:mech_ext.c:753/769/785 · le:value ≤ threshold(witness sense=−1)· ge:value ≥ threshold(sense=+1)· eq:|value−threshold| ≤ 1%·|threshold|+1e-9(witness tolerance)。
- ★ **witness 形态差异(如实登记)**:C 原型无 `margin_saturated` 字段(主仓内置判据有)—— 跨实现对拍时该字段为已知差异,不属物理分歧。

### §13.4 `mech.gravity@1.0` —— 重力(2026-12-27 B② 入库)

- **原型**:mech_ext.c:702(36 行)· **物理式**:`weight_N = m[kg]·g`。
- **★ 口径偏差(登记)**:C 原型读槽为**克**(内部 ×1e-3);主仓量纲注册表无单位 "g" ⇒ 主库槽契约改为 **kg**(数值等价:模型供 kg)。
- **用例** `mech-gravity-publish`:0.5 kg × 9.81 ⇒ **weight_pub = 4.905 N(快照逐位)**;publish 通道同例验证(属性→成员变量→判据可读)。

### §13.5 `mech.publish@1.0` —— 属性发布通道(2026-12-27 B② 入库)

- **原型**:mech_ext.c:876(36 行)· 第 i 读槽 → 第 i 写槽(同名同序);被发布值必须有限;>64 槽 ⇒ BAD_RESULT。
- **用例**:同 §13.4(weight_N → weight_pub → 判据读得到 ⇒ 通道闭合)。

### §13.6 `contact.hertz@1.0` —— Hertz 点/线接触(2026-12-27 B② 入库)

- **原型**:contact-family-ext/contact_ext.c:78(143 行;零常数,输入全为注入属性)。
- **物理式**:E* = 1/[(1−ν₁²)/E₁+(1−ν₂²)/E₂];1/R* = 1/R₁+1/R₂;点接触 F=(4/3)E*√R*δ^1.5、k=2E*√(R*δ)、A=πa²、p=1.5F/A;线接触 F=(π/4)E*Lδ、k=(π/4)E*L、A=2bL、p=2F/(πbL);c=2ζ√(k·m_eff);口径系数乘在压强上。
- **手算核对**(用例 `contact-hertz-point`,钢-钢 R*=0.01 m、δ=1e-4 m):
  E* = 210e9/1.82 = 115.384615…GPa;F = (4/3)·115.384615e9·0.1·1e-6 = **15384.615 N**(快照 value=15384.615384615383,逐位 ✓);
  k = 2·115.384615e9·1e-3 = **2.3076923e8 N/m**(用例区间判据 [2.3076e8, 2.3078e8] ⇒ 成立)。

### §13.7–§13.9 `joint.demand` / `joint.face` / `joint.face_hold` —— 逐面承载链(2026-12-27 B② 入库;用例待补)

- **原型**:joint_ext.c:382/383/384(demand 91 行 · face 133 行 · face_hold 36 行;逐行对齐移植)。
- **物理式**:demand = 翼反力(−T/力臂)与曲柄当量切向力(T/r,按 θ 分解 Y/Z)按**载荷路径系数**分到各面,判定台格汇总;face = 压紧 = gap≤0 且 contact≥1,压紧力 = min(|preload|, σ_承压·面积),槽底面抗拔容量 = σ_拉脱·面积、侧面 = σ_承压·面积,滑移容量 = μ_eff·压紧力(μ_eff 取运行期摩擦,回落注入 μ),状态码 0/1/2/3;face_hold = demand ≤ cap 且 slip_dem ≤ slip_cap 且 contact ≥ 1,margin = min(两裕度)。
- **★ 用例状态:阻塞待解(诚实登记)**:单 pair 最小用例**语义上驱动不了** demand→face 数值链(pair 级量每对各一格;判定台格的 ax/lat 恒 0),两 pair 结构需要**同一量名在多个 pair 上的多实例装载与函数读槽按目标取本 pair 实例** —— 实测:face pair 上的注入属性(−1)经 `read_value` 读回 **Ok(0.0)**(加载侧把首声明实例接给了读槽)⇒ loader 的多 pair 同名属性接线需要 loader 侧确认(属性 per-pair 实例语义 / A20 owner id 与 pair uid 绑定)。**移植代码已入库且语义对齐原型;用例一经 loader 侧确认即可补**(手算:demand=4000 N ≤ cap=16000 N、slip 1000≤3000、已压紧 ⇒ 成立 margin=2000 N)。

### §13.13 rc-plane 面族(2026-12-28 · E1 第六台入列)

- **原型**:rc-plane/ext/aero_ext.c。真实现 4 + 别名注册 5(**同函数指针 ⇒ 共用实现可见,零复制**):
  · `aero.surface`(aero_ext.c:195;读 9 写 3;生产槽名 elev_*;scope=member + predicate in_group elevators)
    数学:伺服=位置弹簧 ⇒ α=[k(cmd−θ)−cω−cm·θ−fric]/J;半隐式积分;舵机负载=|cm·θ|/摇臂比+摩擦。
    `aero.rudder` = 同实现别名(生产槽名 rudder_*)。
  · `aero.surface_peak`(aero_ext.c:262;读 2 写 1):next = max(load, peak) —— 动态判据的最坏值。`aero.rudder_peak` = 同实现别名。
  · `aero.publish`(aero_ext.c:502)= mech.publish 同函数指针(i→i 发布通道)。
  · `aero.check_le`(aero_ext.c:314)/ `aero.check_ge`(:333)/ `aero.check_eq`(:352)= `mech.check_le`/`mech.check_ge`/`mech.check_eq` **同函数指针**。
  · `aero.check_servo`(aero_ext.c:507):判据 load×SF ≤ 额定;witness 带 safety_factor。
- **用例(3 条,手算逐位)**:`aero-surface-servo`(α=930 ⇒ load=0.006 N·m)· `aero-surface-peak`(max=0.02)· `aero-servo-negative`(**负控**:0.02×2=0.04>0.015 ⇒ 不成立 margin=−0.025;expect exit 1/normal)。
- **★ 多应用同名异槽解析(本节最重要的教训)**:ADR-0075 已入主库的 aero.drive/prop 用**测试空间槽名硬编码**(prop_theta/J_total/electrical_power),rc-plane 生产空间是 theta_prop/J_total_kgm2/elec_power_W ⇒ 冒烟首轮 **0/15**。修法:`need_read_any/need_write_any` 按候选名序解析(库条目读集 = 并集口径的运行期对应;**只是槽解析,零语义**)⇒ 修后 15/15 normal + 场景级对拍(rc-plane-balance vs libaero_ext.so)**一致**。
- **验收**:rc-plane 15 场景**零外部 .so** 全跑通(results.json 21 判据全成立)+ balance 全链跨实现对拍一致。
