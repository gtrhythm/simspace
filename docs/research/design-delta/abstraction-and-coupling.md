# 设计增量规格:抽象 / 组合 / 耦合 / 多速率(IR 形态与组合机制)

> ⚠️ **与 ADR-0031 / ADR-0032 的关系(2026-10-21)。** 本文件的增量大部分**仍然有效**
> (IR 形态是 Spec 的基础;证据层增量仍是 T2 的工单来源),但有三处**机制已被取代**,读的时候按这个对照:
>
> | 本文件的增量 | 现在的处置 | 依据 |
> |---|---|---|
> | 增量 3(`library`+`uses` 零件库/宏展开)· 增量 14(装配期"展开+匹配"再编译) | **机制被程序基座取代** ⇒ 降级为"**程序包规范**":保留接口契约 / 版本 / 依赖 / 命名空间这四件事,宏展开交给程序 | ADR-0031;`docs/research/turing-complete/migration.md` §3.2(A3 大幅降级)· ROADMAP Q-B |
> | 增量 8(`entity.channels` + 顶层 `laws` 的**受限声明式律体**) | **大部分被取代** ⇒ 律 = 程序;保留"Spec 里怎么声明程序产生的通道与有效属性" | 同上(A7 大部分被取代) |
> | evidence 增量 5(可重放证据包 + provenance) | **需与 ADR-0032 S-06 合并**:新形态是 `run_manifest{program_sha, spec_sha, kernel_version, lib_versions, solver_sha, seed}`(旧形态锁不住运行环境) | [ADR-0032](../../adr/0032-case-battery-verdict.md) |
>
> 另:证据层增量需与 **ADR-0032 的 S-01…S-11**(覆盖层 / 近似误差 / 数值收敛 / 判据形态 / 四项声明义务 /
> 粒度两例外 / 求解器两腿 / 失败分类 / 声明-消费对账 / 边界印在证据上)合并去重 —— **ADR-0032 是最新的证据层裁决**。

> 角色:设计借鉴专员。
> 产出:**可直接执行的工单级设计增量**,不是综述。
> 上游上下文(不要重复):`docs/research/survey-2026-10-similar-systems.md`(已有调研)、
> `docs/DESIGN.md`(总体设计;**第二部分 §14 已给出这批顶层段的规范形状 —— 见本文 §0.4 的字段级对齐表**)、
> `docs/ARCHITECTURE_v1.md`(v1 提案)、`docs/BASELINE.md`(行为契约)、
> `docs/adr/0001..0016*.md`(16 条已定决策)。
> 本文件只回答一件事:**IR 顶层段长什么样、每条增量落在哪个文件哪个函数、怎么当天验证。**

---

## 0. 读前须知

### 0.1 术语一句话表(第一次出现的术语都在这里解释一次)

| 术语 | 一句话解释 |
|---|---|
| **IR(中间表示)** | 模型的"源代码"。SimSpace 里就是一份 JSON 文档,是所有后续步骤的**唯一真源**。 |
| **保真度 / tier** | 实现的可信度与成本档位。tier 越高越准也越贵。 |
| **宏步(macro step)** | 一次"对外可见"的推进。分区之间只在宏步边界交换数据;宏步内部各分区可以自己走很多小步。 |
| **分区(partition)** | 把一个模型切成几块,每块由一个求解器负责。分区之间的**关系**就是耦合边。 |
| **耦合方案(coupling scheme)** | 分区之间"谁先算、算几轮、怎么判收敛、怎么松弛"的规则。 |
| **收敛判据** | "这次迭代的结果够不够好"的可量化规则(残差小于阈值)。 |
| **松弛(relaxation)** | 把上一轮的结果按一个系数(0~1)混进本轮,用来让显式耦合不发散。 |
| **端口(port)** | 关系两端暴露的量(力、力矩、速度……),带量纲和方向。 |
| **quantity(物理量)** | "力矩"和"能量"量纲相同但物理意义不同,quantity 就是用来区分它们的标签。 |
| **替换(replaceable)** | 库里的零件出厂时留一个"可换实现"的槽位,用户可以把它换成自己的实现。 |
| **包含 / 装配树(containment)** | "布套在机械腿外面"这种**组合关系**(不是物理作用)。 |
| **展开 / 宏展开(macro expansion)** | 把库里的零件片段按参数展开成具体的实体+关系。 |
| **多速率(multi-rate)** | 不同子系统时间尺度不同(结构快、通信慢),需要分层时间。 |
| **能力清单(capability manifest)** | 后端自报"我能表达什么、不能表达什么"的清单,用于运行前检查。 |
| **PDU(协议数据单元)** | 跨进程通信的一条消息单元,通常有固定的类型号+负载。 |
| **prefix(命名前缀)** | 实例化子模型时给内部所有名字加的前缀,避免重名。 |

### 0.2 硬约束(每条增量都必须遵守)

1. **受保护文件**:`kernel/simspace/{ir,registry,lower,engine,verify}.py` 的**既有语义不得改**;
   只允许**新增顶层段**或**加法式扩展**(新增函数/新增字段、新增分支)。
2. **不变量**:加场景**不许新增关系类型**(ADR-0002);`partitions` / `containment` / `uses`
   都是"**第二种边**",表达执行拓扑 / 组合拓扑,不参与实现晶格。
3. **默认关闭 = 逐位一致**:任何新段不存在时,A0 基线(`kernel/tests/baseline/*.json`)必须**一字不改**。
4. **IR 是真源**:任何"运行时可变"的东西(磨损、耦合迭代)都要回到 IR + 重新 lowering(ADR-0012 §4)。
5. **不改基线**:本文件不跑任何改基线的命令;所有试点都是**新增**用例/示例,不覆盖既有基线快照。

### 0.3 证据约定

外部项目一律给 **仓库路径:行号** 或 **可点击 URL**;标准给**章节号**。
所有外部仓库本次都浅克隆到 `/tmp/kilo/research/` 下核对过(2026-10-20)。

| 简称 | 仓库 / 文档 | 许可 | 本地路径 |
|---|---|---|---|
| preCICE | https://github.com/precice/precice | LGPL-3.0 | `/tmp/kilo/research/precice` |
| mosaik | **https://gitlab.com/mosaik/mosaik**(GitHub 上**没有**这个仓库,`github.com/mosaik/mosaik` 返回 404) | MIT | `/tmp/kilo/research/mosaik_gl` |
| DCPLib | https://github.com/modelica/DCPLib | BSD-3-Clause | `/tmp/kilo/research/dcplib` |
| Modelica 规范 | https://github.com/modelica/ModelicaSpecification | 免费 | `/tmp/kilo/research/modelspec` |
| OpenSim | https://github.com/opensim-org/opensim-core | Apache-2.0 | `/tmp/kilo/research/opensim` |
| MuJoCo | https://github.com/google-deepmind/mujoco | Apache-2.0 | `/tmp/kilo/research/mujoco` |
| Genesis | https://github.com/Genesis-Embodied-AI/Genesis | Apache-2.0 | `/tmp/kilo/research/genesis` |
| FMI 3.0.2 | https://github.com/modelica/fmi-standard(`docs/*.adoc`) | 规范文本 | `/tmp/kilo/research/fmi` |

> ⚠️ **一处与任务描述不一致,已核对更正**:任务写"FMI §2.4.8 `terminalKind`/`matchingRule`"。
> 实际在 FMI 3.0.2 里 **Terminals and Icons 是 §2.4.9**;`§2.4.2` = Attributes and Capability Flags、
> `§2.4.3` = Physical Units(BaseUnit)—— 后两个与任务描述一致。
> 编号依据 `fmi/docs/2_4_common_schema.adoc` 的 `====` 标题顺序(156/274/328/584/779/842/865/1672/1857/2307)。

### 0.4 与 `docs/DESIGN.md` 第二部分 §14 的对齐(必读)

**本文件写作期间,`docs/DESIGN.md` 被并发升格(commit `6b039ca`,1500 行,两部 + 附录 A–G),
其第二部分 §14「模型 IR 规范(v1)」已经给出了这批顶层段的规范形状。**

⇒ **本文件不是 §14 的替代品,而是它的"可执行细化"**:§14 说"要有什么",本文件说
"落在哪个文件的哪个函数、字段叫什么类型、默认关闭怎么证明逐位一致、当天怎么验"。

**但两边的字段名有若干出入(尤其是 `channels` / `port` / `library` / `coupling` 四处)。
凡本文件 JSON 片段与 §14 不一致之处,以本表为准;本表未列出的字段视为两方一致。**

| 段 / 字段 | DESIGN.md §14(现行) | 本文件原写法 | 裁决建议(需 ADR-0029 落定) |
|---|---|---|---|
| `space.rules.laws` 枚举 | `friction: coulomb/none/viscous`;`contact: penalty/speculative`;`integrator: semi_implicit_euler/explicit_euler` | 同,但 `integrator` 多 `rk4`、`friction` 多 `custom` | 采纳 §14 枚举;**增补 `rk4`**;`custom` 只能指向已注册律 id(封闭) |
| `space.rules.dims` | 有(`2`/`3`) | 未提 | 采纳 §14 |
| `space.rules.overrides` | 无 | 有(按 relation id 局部覆盖) | **本文件增量 1 独有** → 采纳 |
| `space.rules.conservation` 缺省 | `momentum: enforce` | `monitor` | 采纳 §14 的缺省 |
| `entities[].channels[]` 字段名 | `name`/`unit`/`init`/`domain`/`evolves_by`/`affects` | `id`/`dim`/`init`/`min`+`max`/`rate` | **统一到 §14 的 `name`/`unit`/`domain`/`evolves_by`/`affects`**;本文件另加 `rate`(fast/slow) |
| `relations[].port` 形状 | **字典**:`{port_name: {quantity, direction, matching}}` | 数组:`[{name, quantity, direction, match}]` | **采纳 §14 的字典形**(顺序无歧义、便于 diff) |
| `relations[].ports[].matching` | `matching`(默认按 quantity + direction) | `match`(`plug`/`bus`/`sequence`/`none`,抄 FMI) | 采纳 §14 的 `matching`;取值并集 = §14 默认 `by_quantity` + FMI 四规则名 |
| `library[].id` / 版本 | `id` + 独立 `version` 字段 | `id` 内嵌 `@v2` | 采纳 §14(`id` + `version`);`uses[].fragment` 用 `lib.spur_gear@1.2.0` 引用 |
| `library[].params` | 直接给值 `{"ratio": "-0.5"}` | 给带域的表 `{"ratio": {dim,min,max}}` | **两者都要**:库侧给域(schema),`uses` 侧给值(实例化) |
| `library[].interface` | 无(用 `provides`) | `interface.{inputs,outputs}` | 采纳 §14 的 `provides`;`interface` 属"接口契约"阶段,本期不做 |
| `library[].variants` | 无 | 有(`{lumped:{impl,tier}, detailed:{...}}`) | **本文件增量 3 独有**;与 §14 `class.impl_pref` 职责重叠 → 需裁决 |
| `uses[].prefix` | 无(`as` 即前缀) | 有(`prefix` 必填) | 采纳 §14:`as` 即命名空间前缀;`prefix` 可选(默认 = `as + "/"`),显式给才允许改名 |
| `uses[].variant` / `uses[].bind` | `bind` 有;`variant` 无 | `variant` 有;`bind` 无 | **两者都要**:`bind` 端口绑定(§14)+ `variant` 变体(本文件) |
| `defaults` / `class` | `defaults` 扁平;`class` 独立段 `{id, overrides, impl_pref}`;元素上 `class` 引用 | `defaults` 分层;`class` 只作元素上的字符串 | 采纳 §14:`defaults` 扁平 + `class` 独立段;元素上写 `"class": "<id>"` |
| `partitions[].solver` | 字符串 `"builtin:planar"` | 对象 `{kind, engine}` | 采纳 §14 字符串;但**将来拆出 `kind`** 以便 `remote:`/`offline:` |
| `coupling.scheme` | `sequential-explicit` 等 | preCICE 原名 `serial-explicit` | **采纳 §14**,但需注明 `sequential` 是 `serial` 的别名(preCICE 原名是 `serial-explicit`) |
| `coupling.macro_step` | `macro_step` | `time_window` | 采纳 §14 的 `macro_step`(preCICE 原名 `time-window-size`) |
| `coupling.exchanges[]` | `from`/`to`/`relation`/`port`/`unit`/`direction`/`relaxation` | `id`/`from`/`to`/`relation`/`ports[]`/`substeps`/`initialize` | 合并:`ports[]`(多量,仿 preCICE `data` 可多)+ 保留 `relaxation` + 加 `substeps`/`initialize` |
| `coupling.convergence` | 对象 `{relative, absolute}` | 数组 `[{data, measure, limit, suffices, strict}]` | **采纳本文件**(preCICE 就是按量分开的数组);§14 的对象形作简写糖 |
| `coupling.max_iter` / `acceleration` | `max_iter`;`acceleration` 字符串 | `max_iterations`;`acceleration: {kind, initial_relaxation}` | 采纳 §14 命名;`initial_relaxation` 另设 `acceleration_options` |
| `coupling.determinism` | `{seed, reproducible}` | 无 | 采纳 §14(ADR-0011 已要求种子进 `assumptions`) |
| `coupling.on_failure` | 无 | 有(`action`/`return_last_successful_time`/`fallback`) | **本文件增量 7 独有**(对齐 FMI earlyReturn)→ 采纳 |
| `partitions[].rate` | 无 | 有(int) | **本文件增量 6 独有** → 采纳 |
| `quantities` 顶层词表 | 无(§14 的 `port.quantity` 是裸字符串) | 有 | **本文件增量 9 独有**:裸字符串无法校验"同名不同义" → 采纳词表,但**词表可选**(缺失时退化为"字符串相等即匹配") |
| `unit_exports` | §17.2「对外单位交换格式」有 | 有 | 对齐 §17.2 |

> ⚠️ **三条硬约束仍然成立**(§14 也遵守):
> (1) 所有新段**可选**,缺省 = 逐位一致;(2) `containment` / `partitions` / `uses` 是**第二种边**,
> 不参与实现晶格;(3) 未知顶层段 → L1 报错(§14.10),**不静默忽略**。

---

## 增量 1:`space.rules` —— 把"规则"从 `space.gravity` 一个向量升格为可替换的法则集

- **他们的做法**
  - **Modelica**:`replaceable` / `redeclare` 是 Modelica 里"换掉某个组件实现"的原语,声明与实现分离
    (`chapters/inheritance.tex:690-696`:"A `redeclare` construct in a modifier replaces the declaration
    of a local class or component with another declaration.")。
    配套的 `constrainedby` 给出**约束类型**(接口契约),见 `chapters/inheritance.tex:877-889`:
    "In a replaceable declaration, the optional constraining-clause defines a constraining type ...
    If the constraining-clause is not present ... The type of the declaration is also used as a constraining type."
  - **preCICE**:加速器(`acceleration`)是一个**带自己参数语法的可替换槽位**,四种实现
    `constant | aitken | IQN-ILS | IQN-IMVJ`,各带 `initial-relaxation` / `max-used-iterations` /
    `time-windows-reused` / `filter` / `preconditioner`
    (`src/acceleration/config/AccelerationConfiguration.cpp:33-88`)。
    即:**"可替换"= 有限枚举 + 每个分支一套参数 + 缺省值**,不是自由脚本。
  - **Modelica 的边界**:`pure` / `impure`(`chapters/functions.tex:226-246`),
    "It is an error if an impure function call is part of a systems of equations"
    (`chapters/functions.tex:293`)⇒ **可替换的法则必须能静态判定它会不会破坏守恒/平衡**。

- **我们的落点**
  - `kernel/simspace/ir.py`:`Model` dataclass(`ir.py:109-116`)新增字段 `rules: Dict[str, Any]`;
    `load_model()`(`ir.py:139`)在解析完 `materials` 之后解析 `doc["space"]["rules"]`;
    `Model.gravity()`(`ir.py:124`)改为**先读 `space.rules.gravity`,再回落 `space.gravity`**
    (回落路径保证旧示例逐位一致)。
  - `kernel/simspace/verify.py`:新增 `verify_l2_rules(model)`,在 `verify_l2`(`verify.py:201`)末尾调用;
    产出 `L2` 诊断,码为 `UNKNOWN_LAW` / `LAW_CONFLICT` / `LAW_PARAM_OUT_OF_RANGE`。
  - `kernel/simspace/lower.py`:`lower()`(`lower.py:99`)把 `model.rules` 原样写进 `spec["rules"]`
    (**不改引擎行为**),由 `engine.py` 后续消费。

- **改成什么**
  IR 新形态(`space` 段内新增 `rules` 子段;旧写法继续有效):

  ```json
  "space": {
    "gravity": [0.0, -9.80665, 0.0],
    "rules": {
      "id": "earthlike",
      "laws": {
        "friction": "coulomb",
        "contact": "penalty",
        "integrator": "semi_implicit_euler"
      },
      "conservation": {
        "momentum": "monitor",
        "energy": "monitor"
      },
      "time": {
        "scale": 1.0,
        "reversible": false,
        "step_policy": "fixed"
      },
      "overrides": {
        "gearAB": { "laws": { "friction": "none" } }
      }
    }
  }
  ```

  字段与类型(建议落成 `kernel/simspace/rules.py` 的常量表,**不要**写进 `registry.py`):

  | 字段 | 类型 | 取值 | 说明 |
  |---|---|---|---|
  | `rules.id` | str | 任意 | 规则集名,进证书 `assumptions` |
  | `rules.laws.<name>` | str | 枚举 | `friction: coulomb/none/custom`;`contact: penalty/speculative`;`integrator: semi_implicit_euler/rk4` |
  | `rules.conservation.<name>` | str | 枚举 | `momentum`/`energy`:`enforce/monitor/violate` |
  | `rules.time.scale` | number>0 | 1.0 | 时间缩放(不是重力缩放) |
  | `rules.time.reversible` | bool | false | 时间可逆 => 允许反向积分 |
  | `rules.time.step_policy` | str | `fixed`/`adaptive` | 步长策略 |
  | `rules.overrides.<relationId>.laws.<name>` | str | 同上 | **按关系的局部覆盖**(CSS 式继承),解决"这个关节就是特例" |

  伪代码(verify 侧,新增函数,不改既有分支):

  ```python
  # kernel/simspace/rules.py(新文件)
  LAW_ENUM = {
      "friction":    {"coulomb", "none", "custom"},
      "contact":     {"penalty", "speculative"},
      "integrator":  {"semi_implicit_euler", "rk4"},
  }
  CONSERVATION_ENUM = {"enforce", "monitor", "violate"}

  def effective_laws(model) -> Dict[str, Dict[str, str]]:
      """全局 rules.laws + 按关系 id 的 overrides 合并后的最终法则表。"""
      rules = (model.space or {}).get("rules") or {}
      base = dict(rules.get("laws") or {})
      out = {}
      for rid, rel in model.relations.items():
          m = dict(base)
          ov = ((rules.get("overrides") or {}).get(rid) or {}).get("laws") or {}
          m.update(ov)
          out[rid] = m
      return out
  ```

  **为什么对我们有用**:`docs/ARCHITECTURE_v1.md` §3 要求"这个空间里没有摩擦 = 换 RuleSet,不是加实体"。
  没有这一段,Agent 只能靠删关系来表达"无摩擦",而删关系会让 L1 的 `BAD_ARITY`/悬空引用先炸。
  有了它,同一个模型可以跑两遍做**泛化性对照**,而两遍的差异进证书 `assumptions`(`run.py:235` `_assumptions`)。

- **代价与风险**
  - 复杂度:+1 顶层子段,+1 合并函数,+3 诊断码。工作量约 0.5 天。
  - 性能:零(只是把一个 dict 传下去)。
  - 受保护文件:**触碰** `ir.py`(新增字段+解析分支)、`verify.py`(新增独立函数,在 `verify_l2` 尾部调用)、
    `lower.py`(一行 `spec["rules"] = ...`)。三者都是**加法**,既有分支语义不动。
  - 风险:如果让 `laws` 自由字符串,`custom:<id>` 会退化成"任意脚本" ⇒ **必须枚举封闭**,
    `custom` 只能指向"已注册的律实现 id"(见增量 8),否则违反 ADR-0013 的"形式封闭"。
  - 风险:`overrides` 的合并顺序必须写死(全局 → 按 relation id 覆盖),否则 Agent 无法预测结果。

- **最小试点(当天可验)**
  1. 新建 `examples/rules_nofriction.json`:**复制** `examples/gear_pair.json`,
     只加上面那段 `space.rules`(laws.friction=`none`),其余一字不动。
  2. 新建 `kernel/tests/cases/test_rules.py`,注册两个用例:
     - `rules_nofriction_parses`:`load_model_file` 成功,`model.space["rules"]["laws"]["friction"] == "none"`,
       且 `rules.effective_laws(doc)["gearAB"]["friction"] == "none"`。
     - `rules_unknown_law_rejected`:把 `laws.friction` 改成 `"sticky"`,
       断言 `plan_document` 命中 `L2:UNKNOWN_LAW`,诊断 `path` 含 `$.space.rules.laws.friction`。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter rules
     python3 -m simspace.cli selftest          # 43+ 用例必须全绿
     ```
  4. 基线检查:`git diff --stat kernel/tests/baseline/` 必须为空(新段默认关闭 => 逐位一致)。

- **不变量/基线影响**
  - **默认关闭时逐位一致**:`space.rules` 缺失 => `effective_laws()` 返回 `{}` =>
    `lower.py` 写 `spec["rules"] = {}` => `engine.py` 走原路径 => A0 六份基线快照不变。
  - 不需要新 ADR(它是 ADR-0011 "词汇/库/链接器" 的直接落地);但建议补一条
    **ADR-0017「规则集与法则枚举封闭」**,把"laws 是封闭枚举"这条不变量写死(理由见上)。

---

## 增量 2:`containment` —— 第二种边:装配树(包含/附着),不进实现晶格

- **他们的做法**
  - **Modelica**:层次靠 `inner` / `outer` 前缀 + `extends`;`outer` 元素在连接时"上移"到更高层
    (`chapters/connectors.tex:607-612`:"connections to `outer` elements are 'moved up' before forming
    connection sets")。层次是**语言内建**的,不是用户自己画的边。
  - **MuJoCo**:MJCF 的 `<body>` 天然是一棵树;`<frame>` 是"只带坐标变换的节点"
    (XML Reference `body/frame`:`pos` / `quat` / `scale` / `childclass`),
    并且**编译期把变换累积到直接子节点**("During compilation the transformation they encode is
    accumulated in their direct children")=> 层次 = 树 + 累积变换。
  - **OpenSim**:`Component` 是组件树;装配分**两阶段**:先 `finalizeFromProperties()`,再
    `Component::finalizeConnections(root)`(`OpenSim/Common/Component.cpp:320-360`)——
    它遍历 `_socketsTable` / `_inputsTable` 逐个 `finalizeConnection(root)`,失败则
    `OPENSIM_THROW_FRMOBJ` 带上 socket 名/类型/路径(`Component.cpp:334-337`)。
    => **"装配前先做一遍拓扑处理"是工业级需求**,不是我们拍脑袋。
  - ⚠️ **OpenSim 的 `Presolve` 已经不存在**:在 `opensim-core` 当前 `main`
    (`git log --oneline -1` = `6e3a883`)上,`find . -iname "*presolve*"` **零命中**,
    `grep -rIn "presolve" -i` 也零命中;GitHub API 查 `v3.0.0 / v3.1.0 / v3.2.0 / v4.3 / v4.4 / 4.5`
    的 git tree 也**没有** `Presolve` 路径。
    => `docs/research/survey-2026-10-similar-systems.md` 里"OpenSim 组件+连接器+Presolve"这一条要更正:
    **Presolve 是历史物(2016-2018 的 3.x 时代),今天等价的位置是 `Component::finalizeConnections`**。
    要找历史物请去 `opensim-core` 的 3.x 分支 / 旧发行版源码包。

- **我们的落点**
  - `kernel/simspace/ir.py`:新增 `@dataclass Containment`(字段 `id/parent/child/attach/transform/params`),
    `Model` 新增 `containment: List[Containment]`;`load_model()` 解析 `doc["containment"]`(数组)。
  - `kernel/simspace/verify.py`:新增 `verify_l1_containment(model)`(在 `verify_l1`(`verify.py:90`)尾部调用),
    产出 `L1` 诊断:`CONTAINMENT_CYCLE` / `CONTAINMENT_DANGLING` / `CONTAINMENT_BAD_ATTACH` /
    `CONTAINMENT_MULTI_PARENT`。
  - `kernel/simspace/lower.py`:`lower()` 里新增"局部变换栈"计算,产出
    `spec["containment"] = [{"id":..., "parent":..., "child":..., "a":..., "b":..., "k":..., "c":...}]`。
  - **不新增关系类型**:`containment` 是第二种边(ADR-0002 §后果 已明确允许)。

- **改成什么**
  IR 新增顶层段 `containment`(数组):

  ```json
  "containment": [
    {
      "id": "c_skin_on_leg",
      "parent": "leg_frame",
      "child": "skin",
      "attach": "compliant",
      "transform": {
        "origin": [0.0, 0.0],
        "rotation": 0.0
      },
      "params": {
        "stiffness": "2.0e3 N/m",
        "damping": "50 N*s/m",
        "gap": "2 mm"
      }
    },
    {
      "id": "c_frame_on_body",
      "parent": "body",
      "child": "leg_frame",
      "attach": "rigid",
      "transform": { "origin": [0.12, 0.0], "rotation": 0.0 }
    }
  ]
  ```

  字段与类型:

  | 字段 | 类型 | 取值 | 说明 |
  |---|---|---|---|
  | `containment[].id` | str | 唯一 | 边的 id |
  | `.parent` / `.child` | str | 实体 id | **两端必须是实体**(不是关系) |
  | `.attach` | str | `rigid` / `compliant` / `free` | 三种附着语义(见下) |
  | `.transform.origin` | number[2] | `[0,0]` | 子体在**父体局部坐标系**下的位置 |
  | `.transform.rotation` | number(rad) | 0 | 局部旋转 |
  | `.params` | object | 带单位 | `rigid` 忽略;`compliant` 读 `stiffness`/`damping`/`gap` |

  三种 `attach` 的展开规则(**必须写死,否则后端行为不可预测**):

  | attach | 物理含义 | lowering 展开为 |
  |---|---|---|
  | `rigid` | 局部变换恒定,完全绑定 | 6 自由度锁死的固定副(平面里 = 2 自由度 + 1 角度) |
  | `compliant` | 通过柔性连接跟随父体 | 弹性/阻尼连接 + 间隙(用已有 `elastic` 语义,不新增关系类型) |
  | `free` | 只是几何上位于父体内部,**不产生任何约束** | 无(纯组织关系) |

  伪代码(局部坐标栈,`lower.py` 新增函数):

  ```python
  def _resolve_containment(model) -> Dict[str, dict]:
      """把 containment 树压平成每个实体的父体世界位姿。
      规则:rigid/compliant 的 transform 沿树向上累加;free 不参与坐标累加。"""
      parent_of = {c.child: c for c in model.containment}
      world = {}

      def pose_of(eid, seen):
          if eid in world:
              return world[eid]
          if eid in seen:            # 环
              raise ValueError("containment cycle")
          c = parent_of.get(eid)
          if c is None:
              world[eid] = {"x": 0.0, "y": 0.0, "theta": 0.0}
              return world[eid]
          p = pose_of(c.parent, seen | {eid})
          ox, oy = (c.transform or {}).get("origin", [0.0, 0.0])
          th = float((c.transform or {}).get("rotation", 0.0))
          world[eid] = {"x": p["x"] + ox, "y": p["y"] + oy, "theta": p["theta"] + th}
          return world[eid]

      for eid in model.entities:
          pose_of(eid, frozenset())
      return world
  ```

  **为什么对我们有用**:`docs/ARCHITECTURE_v1.md` §1 的核心论点是"布套在机械腿外面**没有物理作用**,
  是组合关系,硬塞进 Relation 会污染语义"。这一段把它变成可写的东西。
  同时 `compliant` 给了"布偶外皮"一个**唯一**的落点:它不是新关系类型,是 `containment` 的一种附着语义
  + 已有 `elastic` 关系的组合。

- **代价与风险**
  - 复杂度:中。需要"树"+"坐标累加"+"附着语义展开"。L1 必须查环(否则 lowering 死循环)。
  - 性能:一次性 O(N) 预处理,不影响内环。
  - 受保护文件:**触碰** `ir.py`(+1 dataclass / +1 顶层段解析)、`verify.py`(+1 校验函数)、
    `lower.py`(+1 坐标解算函数 + 1 行写 spec)。均为加法。
  - 风险 1:`attach: "compliant"` 若在 `lower.py` 里被展开成真的 `elastic` 关系,
    就**改变了关系图**,可能影响 `select.py` 的动态性传播 => **第一步只做 `rigid` / `free`,
    `compliant` 先只做 L1 校验 + 落进 `spec["containment"]`,不真的展开**(引擎侧消费放到下一轮)。
  - 风险 2:一个实体只能有一个父(单亲树)。要支持多父(比如布挂在两根骨架上)必须显式允许多条边 =>
    **本期禁止**(用 `CONTAINMENT_MULTI_PARENT` 报错),留待 ADR。
  - 风险 3:与 `verify.py:456` 的 `_planar_mobility()` 相互作用:containment 的 `rigid` 边**不计入**关节自由度
    (它不是 `rigid_joint`),所以平面自由度检查不受影响 —— 但**必须写进注释**,否则后来者会误加。

- **最小试点(当天可验)**
  1. 新建 `examples/containment_doll.json`:**复制** `examples/robot_pick_cloth.json`,
     在 `entities` 后加上面那段 `containment`(2 条边:`body→leg_frame` 刚体、`leg_frame→skin` 柔性),
     并在 `entities` 里加一个 `leg_frame`(`kind: "body"`,`dof: "lumped_rigid"`,`mass: "0.5 kg"`)和一个
     `skin`(`kind: "deformable"`,`dof: "pointwise"`)。注意:**关系不删、不改**。
  2. 新建 `kernel/tests/cases/test_containment.py`:
     - `containment_parses_and_resolves`:`load_model_file` 成功;
       `_resolve_containment(doc)` 返回 `skin` 的世界位姿 = `body` 位姿 + `leg_frame` 位姿(手算比对)。
     - `containment_cycle_rejected`:把 `c_frame_on_body` 的 `child` 改成 `body` => 断言
       `L1:CONTAINMENT_CYCLE`。
     - `containment_default_identical`:把 `containment` 段整个删掉再跑 `robot_pick_cloth` =>
       证书与 `kernel/tests/baseline/robot_pick_cloth.json` **逐字段相等**。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter containment
     python3 -m simspace.cli selftest --filter scenario   # 6 个场景基线仍全绿
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:`containment` 缺失 => `spec["containment"] = []` => 引擎不看它 => 基线不变。
  - 不需要新 ADR(ADR-0002 已明确"Containment 是第二种边")。但"单亲树 + `compliant` 不展开"
    这两条限制建议写进 ADR-0018「装配树的形状与展开时机」。

---

## 增量 3:`library` + `uses` —— 零件库(Fragment)与实例化,带 `prefix` 命名空间

- **他们的做法**
  - **MuJoCo `<attach>`**(最贴近"零件库实例化"的工业实现):
    * `include` 是**解析器**级别的文本粘贴;`attach` 是**模型编译器**级别的插入
      (XML Reference `body/attach`:"Unlike `include`, which is implemented in the parser and is equivalent
      to copying and pasting XML from one file into another, `attach` is implemented in the model compiler.")。
    * 属性只有四个:`model`(子模型名,可选 = 自附着)、`body` / `frame`(二选一)、`prefix`(**必填**:
      "Prefix to prepend to names of elements in the child model. This attribute is required to prevent
      name collisions with the parent or when attaching the same sub-tree multiple times.")。
    * 编译时把子树外的**引用元素**(传感器、执行器)也一起复制进父模型;
      被引用的 `defaults` 与 `assets` 也复制(`src/user/user_objects.cc:3519-3580`
      `mjCFrame::operator+=`:`// attach defaults` / `// attach referencing elements` / `subtree->NameSpace(...)`)。
    * 已知缺陷(文档明说):"Circular references are not checked for and will lead to infinite loops."
  - **Modelica `package`**:`chapters/packages.tex:20`:"Modelica defines a method for locating a package
    by providing a standard mapping of package names to storage places, typically file or directory
    locations in the file system." => **包名 → 存储位置**是一等映射,可被工具解析。
  - **Modelica `short class definition`**:`chapters/inheritance.tex:933` —— 一行式类定义
    (`replaceable model NonlinearResistor = Resistor(R=100);`)是库条目的最小写法;
    其语义定义见 `chapters/inheritance.tex:694`("the redeclare of classes uses the short-class-definition
    construct, which is a special case of normal class definitions")。

- **我们的落点**
  - `kernel/simspace/ir.py`:新增顶层段 `library`(数组)和 `uses`(数组);
    `Model` 新增 `library: List[Fragment]` / `uses: List[Use]`;`load_model()` 解析这两段。
  - **新增文件 `kernel/simspace/assemble.py`**(展开器,不动受保护文件的语义):
    `expand_library(model) -> (expanded_model, provenance)`;
    展开顺序:① 按 `uses` 顺序 ② 深度优先 ③ 每个 `use` 产生一个**实例命名空间**。
  - `kernel/simspace/verify.py`:新增 `verify_l1_library(model)`(在 `verify_l1` 尾部),
    产出 `L1`:`UNKNOWN_FRAGMENT` / `FRAGMENT_PARAM_MISSING` / `FRAGMENT_PARAM_OUT_OF_RANGE` /
    `FRAGMENT_INTERFACE_MISMATCH` / `FRAGMENT_CYCLE`。
  - `kernel/simspace/run.py`:`plan_document()`(`run.py:24`)/`run_document()`(`run.py:66`)在
    `verify()` 之前调用 `assemble.expand_library()`。

- **改成什么**
  两个新顶层段:

  ```json
  "library": [
    {
      "id": "lib.gear_stage@v2",
      "desc": "一级减速齿轮箱(输入轴 → 输出轴)",
      "params": {
        "z":         { "dim": 1,        "min": 6,     "max": 200 },
        "module_mm": { "dim": "L",      "min": 0.5,   "max": 20 },
        "ratio":     { "dim": 1,        "min": 0.01,  "max": 100 }
      },
      "interface": {
        "inputs":  [
          { "name": "shaft_in",  "kind": "torque", "dim": "M*L^2*T^-2", "direction": "in"  }
        ],
        "outputs": [
          { "name": "shaft_out", "kind": "torque", "dim": "M*L^2*T^-2", "direction": "out" }
        ]
      },
      "body": {
        "entities": [
          { "id": "in_shaft",  "kind": "body", "dof": "lumped_rigid",
            "properties": { "mass": "0.4 kg", "ixx": "1e-4 kg*m^2" } },
          { "id": "out_shaft", "kind": "body", "dof": "lumped_rigid",
            "properties": { "mass": "0.3 kg", "ixx": "5e-5 kg*m^2" } }
        ],
        "relations": [
          { "id": "gear", "type": "transmission", "between": ["in_shaft", "out_shaft"],
            "params": { "ratio": "2.0", "efficiency": "0.97" } }
        ]
      },
      "variants": {
        "lumped":   { "impl": "analytic_ratio", "tier": 0 },
        "detailed": { "impl": "mesh_tooth",    "tier": 2 }
      }
    }
  ],
  "uses": [
    {
      "fragment": "lib.gear_stage@v2",
      "as": "knee_gear",
      "prefix": "knee_gear/",
      "params": { "z": 20, "module_mm": 2.0, "ratio": 2.0 },
      "variant": "lumped"
    }
  ]
  ```

  字段与类型:

  | 字段 | 类型 | 说明 |
  |---|---|---|
  | `library[].id` | str | 唯一;建议带版本后缀 `@v2`(可演进) |
  | `library[].params.<name>.dim` | str | 量纲表达式(**复用 `units.parse_unit` 的语法**,如 `"L"`) |
  | `library[].params.<name>.min/.max` | number | 值域 => 展开时落 L2 `PARAM_OUT_OF_RANGE` |
  | `library[].interface.inputs/outputs[]` | obj | 端口契约:`name/kind/dim/direction` |
  | `library[].body` | obj | 自包含子模型:`entities` / `relations` / `containment` |
  | `library[].variants.<name>.impl` | str | **必须**是已注册实现 id(校验时查 `registry.RELATION_TYPES` 的 implementations) |
  | `uses[].fragment` | str | 指向 `library[].id` |
  | `uses[].as` | str | 实例名(在诊断里可读) |
  | `uses[].prefix` | str | **必填**;实例内部所有 id 加此前缀(仿 MuJoCo) |
  | `uses[].params` | obj | 覆盖库默认参数(库参数可给 `default`) |
  | `uses[].variant` | str | 选哪个变体;缺省 = `library[].variants` 里的最低 tier |

  展开后的 IR(**宏展开**,是普通实体+关系,和手写的一样):

  ```
  entities += [ {id: "knee_gear/in_shaft", ...}, {id: "knee_gear/out_shaft", ...} ]
  relations += [ {id: "knee_gear/gear", type: "transmission",
                 between: ["knee_gear/in_shaft", "knee_gear/out_shaft"], ...} ]
  ```

  **来源追踪(证据链的关键)**:展开时记录 `provenance[entity_id] = "knee_gear -> lib.gear_stage@v2"`,
  诊断里就能说"是**零件库里的齿轮**参数错了"而不是"gearB 参数错了"(ADR-0011 要求的来源追踪)。

- **代价与风险**
  - 复杂度:中偏高。要写:参数求值(带单位)、id 命名空间化、参数域校验、接口匹配、来源追踪。
    但**展开器是一个新文件**,不污染受保护文件。
  - 性能:一次性展开,O(库大小)。
  - 受保护文件:**触碰** `ir.py`(+2 顶层段)、`verify.py`(+1 校验函数)、`run.py`(+2 行调用)。
    `registry.py` / `lower.py` / `engine.py` **不动**(展开后的 IR 与手写 IR 无差别 => **零侵入**,这是本条最大的优点)。
  - 风险 1:接口契约的 `dim` 字符串(如 `"M*L^2*T^-2"`)必须能进 `units.parse_unit()`;
    **本期只支持 7 维量纲向量**(`units.Dim`),不支持 `rad` 指数单列 —— 需在 L2 报 `DIM_MISMATCH`。
  - 风险 2:递归自引用(库里引用自己)=> 必须查环。**照抄 MuJoCo 的教训**:MuJoCo 明说
    "Circular references are not checked for and will lead to infinite loops" —— 我们**不要**抄这个 bug,
    展开器必须有 `FRAGMENT_CYCLE` 检查 + 深度上限(建议 32,参考 `lower.py:485` 的 `guard < 32` 风格)。
  - 风险 3:`variants[].impl` 如果允许指向未注册实现,会绕过 `verify.py:142` 的 `UNKNOWN_IMPLEMENTATION` 检查
    => **展开时必须逐个查**。

- **最小试点(当天可验)**
  1. 新建 `examples/lib_gear_stage.json`:上面那段 `library` + `uses`,
     再手写一条 `transmission` 关系把它接进 `gearA`/`gearB`(或先用 `robot_arm` 风格接一个两齿轮场景)。
  2. 新建 `kernel/tests/cases/test_library.py`:
     - `library_expands_to_entities`:`assemble.expand_library()` 后,
       `"knee_gear/in_shaft" in model.entities` 且 `"knee_gear/gear" in model.relations`,
       且 `provenance["knee_gear/gear"]` 指向 `lib.gear_stage@v2`。
     - `library_param_out_of_range`:`uses[].params.z = 3`(< min 6)=> `L2:FRAGMENT_PARAM_OUT_OF_RANGE`。
     - `library_unknown_fragment`:`uses[].fragment = "lib.nope"` => `L1:UNKNOWN_FRAGMENT`。
     - `library_roundtrip_identical`:手写等价实体+关系 vs 库展开 => `lower()` 产出的 `spec` **相等**
       (逐字段 `==`)。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter library
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `uses` => 展开器空转 => 基线不变。
  - 需要新 ADR:**ADR-0019「零件库条目格式与展开时机」**,因为它锁定了
    (a) 一零件一 id 带版本 (b) 参数必须可张量化(`ARCHITECTURE_v1.md` §2.4 的硬要求)
    (c) 展开发生在 verify 之前、lowering 之后无痕 (d) 来源追踪是强制字段。


---

## 增量 4:`defaults` + `class` —— "用户替换某个实现"的语义(Modelica `replaceable` x MJCF `childclass`)

- **他们的做法**
  - **Modelica**:`replaceable X x constrainedby Y;` —— 槽位类型是 `X`,
    **约束类型**是 `Y`(接口契约);`redeclare Z x` 把槽位换成 `Z`。
    `chapters/inheritance.tex:879-889`:"the optional constraining-clause ... defines a constraining type.
    Any modifications following the constraining type name are applied both for the purpose of defining
    the actual constraining type **and** they are automatically applied in the declaration and in any
    subsequent redeclaration."
    => **替换必须仍满足原约束类型**(= 接口契约必须被验证)。
    另外 `chapters/inheritance.tex:216-226`:"Require Transitively Non-Replaceable" ——
    约束类型必须是 **transitively non-replaceable** 的,防止"替换套替换"导致约束失效。
  - **MJCF `childclass`**:XML Reference `body/frame`:`childclass` ——
    "If this attribute is present, all descendant elements that admit a defaults class will use the class
    specified here, unless they specify their own class or another frame or body with a childclass attribute
    is encountered along the chain of nested bodies and frames."
    => **默认值沿树向下继承,最近的显式声明赢**。编译期由 `spec.childclass = &classname`
    (`src/user/user_objects.cc:2289, 3592`)落地。
  - **MuJoCo `<default>` 类**:`mjCDef` 承载,attach 时会连同子模型一起复制
    (`src/user/user_objects.cc:3558-3563`:`// attach defaults`)。

- **我们的落点**
  - `kernel/simspace/ir.py`:新增顶层段 `defaults`(类名 -> 参数覆盖模板);
    `Entity` / `Relation` 的 `raw` 里新增 `class` 字段(**不新增 dataclass 字段**,用 `raw` 存,
    避免改动 `ir.py:54-88` 的既有结构)。
  - `kernel/simspace/verify.py`:新增 `verify_l1_defaults(model)`:检查类名存在、
    `class` 引用的类已定义 => `L1:UNKNOWN_CLASS`。
  - **新增 `kernel/simspace/classes.py`**:纯函数 `apply_defaults(model) -> model`,
    把 `defaults` 模板按 `class` 展开成实体的**属性/参数覆盖**(注意:**不覆盖显式写出的值**)。
  - `kernel/simspace/select.py`:`build_plan()`(`select.py:155`)前先 `apply_defaults()`;
    或更干净:在 `assemble.py` 里与库展开一起做(推荐,保持 `select.py` 不动)。

- **改成什么**
  新增顶层段 `defaults` + 实体/关系上的 `class` 字段:

  ```json
  "defaults": {
    "motorized": {
      "entity": {
        "properties": { "mass": "2.0 kg", "ixx": "0.002 kg*m^2" }
      },
      "relation": {
        "actuation": {
          "params": { "max_torque": "25 N*m" }
        }
      }
    },
    "heavy": {
      "entity": {
        "properties": { "mass": "8.0 kg" }
      }
    }
  },
  "entities": [
    { "id": "link3", "kind": "link", "class": "heavy",
      "properties": { "ixx": "0.003 kg*m^2" } }
  ],
  "relations": [
    { "id": "m3", "type": "actuation", "class": "motorized",
      "between": ["link2", "link3"],
      "params": { "control_law": "0" },
      "attrs": { "joint": "j3" } }
  ]
  ```

  合并规则(**必须写死,顺序敏感**):

  ```
  最终实体属性 = defaults[class].entity.properties  (+)  实体自身 properties
  最终关系参数 = defaults[class].relation[type].params  (+)  关系自身 params
  最终关系属性 = defaults[class].relation[type].attrs  (+)  关系自身 attrs
  ```

  其中 `(+)` = **右覆盖左**(显式写出的永远赢),与 MJCF `childclass` 的"最近的显式声明赢"一致。

  **"用户替换实现"的三种粒度**(这是本条与增量 3 的分工):

  | 用户想替换的东西 | 用哪个机制 | 例子 |
  |---|---|---|
  | 换**关系类型的实现**(如 contact 用 `penalty` 还是 `analytic_friction`) | 已有 `relations[].impl_pref`(今天就有,`ir.py:78`) | `"impl_pref": ["analytic_friction"]` |
  | 换**零件/子模型**(如齿轮箱换成另一个库条目) | 增量 3 的 `uses[].variant` | `"variant": "detailed"` |
  | 换**一组参数**(如所有电机的力矩上限) | 本条的 `defaults` + `class` | 见上 |

  => 三种粒度各有各的段,**不混用**。这一条明确划界,避免以后"三个地方都能改参数"的混乱。

- **代价与风险**
  - 复杂度:低。合并是纯 dict 合并 + 类型检查。
  - 性能:一次性。
  - 受保护文件:**触碰** `ir.py`(+1 顶层段解析,`class` 存 `raw` 不改 dataclass)、
    `verify.py`(+1 校验函数)、`assemble.py`(新文件)。`registry.py` 不动。
  - 风险 1:`defaults` 里的参数**必须过 L2 的量纲/值域检查** —— 模板里的错参数不能因为"被覆盖"而逃过检查。
    => 合并后**再**跑 L2(顺序:展开 -> 合并 -> verify),不是合并前。
  - 风险 2:类名全局唯一 + 不得与实体 id 冲突(否则 `class` 字段有歧义)。
  - 风险 3:Modelica 的"transitively non-replaceable"思想提醒我们:
    **类不能互相继承**(本期不支持类继承),否则"替换后仍满足约束"这条链会失效。
    => 本期 `defaults` **是扁平表,不支持继承**;要继承得另开 ADR。

- **最小试点(当天可验)**
  1. 复制 `examples/robot_arm.json` -> `examples/defaults_classes.json`,
     加上面那段 `defaults`,并给 `m1`/`m2` 加 `"class": "motorized"`。
  2. 新建 `kernel/tests/cases/test_defaults.py`:
     - `defaults_applied_when_class_set`:`apply_defaults()` 后 `m1.params["max_torque"].value == 25.0`。
     - `defaults_explicit_wins`:给 `m1` 显式写 `"max_torque": "6 N*m"` => 合并后仍是 6。
     - `defaults_unknown_class_rejected`:`"class": "nope"` => `L1:UNKNOWN_CLASS`。
     - `defaults_absent_identical`:删掉 `defaults` 段 => `lower()` 的 spec 与原 `robot_arm` **逐字段相等**。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter defaults
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `defaults` / 无 `class` => 合并空转 => 基线不变。
  - 需要新 ADR:**ADR-0020「类与参数模板:三种替换粒度的边界」**,
    把"关系实现用 `impl_pref`、零件用 `variant`、参数组用 `class`"这条分工写死。

---

## 增量 5:`partitions` + `coupling` —— 声明式耦合清单(照抄 preCICE 的词汇表)

- **他们的做法**
  - **preCICE**(`src/cplscheme/config/CouplingSchemeConfiguration.cpp`):
    * 方案家族 5 个:`serial-explicit` / `parallel-explicit` / `serial-implicit` / `parallel-implicit` / `multi`
      (`:51-86` 常量,`:100-131` 标签与文档串)。
    * 每个方案挂哪些子标签由 `addTypespecifcSubtags()` 决定(`:429-478`):
      显式方案只有 `participants` + `exchange`;隐式方案再加
      `acceleration` + 4 种收敛判据 + `min-iterations` + `max-iterations`。
    * `exchange` 标签(`:546-566`):属性 `data` / `mesh` / `from` / `to` / `initialize` / `substeps`
      => **交换量绑定在"边"上,且边是"参与者之间的有向对"**。
    * `time-window-size`(`:500-514`):`value` + `method` 取 `fixed` 或 `first-participant`,
      且 `first-participant` **只允许串行方案**(`:505-513` 的分支)。
    * 收敛判据 4 种(`:568-630`):`absolute-convergence-measure` / `absolute-or-relative-convergence-measure` /
      `relative-convergence-measure` / `residual-relative-convergence-measure`;
      每个判据的公共属性(`:632-648`):`data` / `mesh` / **`suffices`** / **`strict`**。
    * `min-iterations` / `max-iterations`(`:650-672`)。
    * 加速器家族(`src/acceleration/config/AccelerationConfiguration.cpp:33-88`):
      `constant` / `aitken` / `IQN-ILS` / `IQN-IMVJ`。
    * 通信通道 `m2n`(`src/m2n/config/M2NConfiguration.cpp:31-95`):
      `sockets` / `mpi-multiple-ports` / `mpi`,每个带 `exchange-directory` 属性
      (默认 `"."`,即"双方必须在同一目录启动")。
  - **preCICE 的多参与者限制**(我们必须抄下来的两条):
    * **两个隐式方案不得组合**(`CouplingSchemeConfiguration.cpp:422-426`):
      "You attempted to define a second implicit coupling-scheme for the participant \"{}\", which is not allowed.
      Please use a multi coupling-scheme for true implicit coupling of multiple participants."
    * **multi 方案必须恰好一个 controller**(`:192-197` "Only one controller per MultiCouplingScheme can be defined";
      `:378-382` "One controller per MultiCoupling needs to be defined")。
      => multi = 一个中心协调者 + N 个参与者(控制器负责推进宏步与汇总收敛)。
    * 循环依赖 => preCICE 靠"串行/并行方案"来打破;**没有**"隐式 + 环"的组合。

- **我们的落点**
  - `kernel/simspace/ir.py`:新增顶层段 `partitions`(数组)与 `coupling`(对象);
    `Model` 新增 `partitions: List[Partition]` / `coupling: Optional[Coupling]`;`load_model()` 解析。
  - `kernel/simspace/verify.py`:新增 `verify_l1_coupling(model)` / `verify_l2_coupling(model)`
    (在 `verify_l1` / `verify_l2` 尾部调用),产出:
    `L1`:`UNKNOWN_PARTITION` / `PARTITION_ENTITY_MISSING` / `COUPLING_SCHEME_UNKNOWN` /
    `COUPLING_EXCHANGE_UNKNOWN_RELATION` / `COUPLING_CYCLE` / `COUPLING_TWO_IMPLICIT` /
    `COUPLING_NO_CONTROLLER` / `COUPLING_MULTIPLE_CONTROLLERS`;
    `L2`:`COUPLING_TIME_WINDOW_DIM`(宏步量纲必须是时间)/ `COUPLING_CONVERGENCE_LIMIT_RANGE`。
  - `kernel/simspace/lower.py`:`lower()` 产出 `spec["partitions"]` 与 `spec["coupling"]`。
  - **新增 `kernel/simspace/driver.py`**(分区调度器):`run_coupled(spec, horizon, dt)`。
    `N=1` 时**直接调用现有 `engine.simulate_planar/pbd/mixed`**,保证退化路径与今天等价。

- **改成什么**
  两个新顶层段:

  ```json
  "partitions": [
    {
      "id": "struct",
      "entities": ["base", "link1", "link2", "gripper"],
      "solver": { "kind": "builtin", "engine": "planar" }
    },
    {
      "id": "skin",
      "entities": ["cloth"],
      "solver": { "kind": "builtin", "engine": "pbd" }
    }
  ],
  "coupling": {
    "scheme": "parallel-explicit",
    "controller": "struct",
    "time_window": "10 ms",
    "exchanges": [
      {
        "id": "x_grasp",
        "relation": "grasp_cloth",
        "from": "struct",
        "to": "skin",
        "ports": ["grasp_force"],
        "substeps": false,
        "initialize": true
      }
    ],
    "convergence": [
      { "data": "grasp_force", "measure": "relative", "limit": 1.0e-3, "suffices": false, "strict": false }
    ],
    "min_iterations": 1,
    "max_iterations": 10,
    "acceleration": { "kind": "constant", "initial_relaxation": 0.5 },
    "transport": { "kind": "builtin" }
  }
  ```

  字段与类型:

  | 字段 | 类型 | 取值 | 说明 |
  |---|---|---|---|
  | `partitions[].id` | str | 唯一 | 分区名 |
  | `.entities` | str[] | 实体 id | **分区是实体的切分**;每个实体必须恰好属于一个分区 |
  | `.solver.kind` | str | `builtin` / `inprocess` / `subprocess` / `offline` | ADR-0011 的四种算力位置 |
  | `.solver.engine` | str | `planar` / `pbd` / `mixed` / `kinematic` | 今天只支持 `builtin` |
  | `coupling.scheme` | str | `serial-explicit` / `parallel-explicit` / `serial-implicit` / `parallel-implicit` / `multi` | **照抄 preCICE 家族名** |
  | `coupling.controller` | str | 分区 id | `multi` 必填且**只能一个** |
  | `coupling.time_window` | 带单位串 | `"10 ms"` | **宏步长**,量纲必须是时间 |
  | `coupling.exchanges[].relation` | str | 关系 id | **跨分区的关系自动成为耦合边**;必须显式给 `from`/`to` |
  | `coupling.exchanges[].ports` | str[] | 端口名 | 交换哪些量;**复用该 relation 自己的端口**(ADR-0011:不引入新量纲语义) |
  | `coupling.exchanges[].substeps` | bool | false | 是否在宏步内部交换子步(preCICE 同名属性) |
  | `coupling.exchanges[].initialize` | bool | false | 初始化阶段是否交换(preCICE 同名属性) |
  | `coupling.convergence[].measure` | str | `absolute` / `absolute-or-relative` / `relative` / `residual-relative` | preCICE 4 种 |
  | `coupling.convergence[].suffices` | bool | false | 该判据收敛**即可**整体收敛(preCICE `suffices`) |
  | `coupling.convergence[].strict` | bool | false | 该判据不收敛**直接终止**(preCICE `strict`) |
  | `coupling.acceleration.kind` | str | `constant` / `aitken` / `iqn-ils` / `iqn-imvj` | preCICE 家族;**本期只实现 `constant`** |
  | `coupling.transport.kind` | str | `builtin` / `sockets` / `mpi` / `exchange-directory` | preCICE `m2n` 家族;本期只实现 `builtin` |

  **coupling 边自动推导规则**(必须写死):
  一个关系 `r` 的两端实体分属不同分区 => `r` 是跨分区关系 => **自动成为耦合边**;
  此时 `coupling.exchanges` 里对 `r` 的条目负责声明"换哪些量、往哪个方向"。

  **必须实现的两条 preCICE 限制**(否则会死锁):

  ```python
  # 1) 同一参与者不得挂两个隐式方案
  #    仿 preCICE CouplingSchemeConfiguration.cpp:422-426
  # 2) multi 方案必须恰好一个 controller
  #    仿 preCICE CouplingSchemeConfiguration.cpp:192-197 / 378-382
  # 3) 显式方案下,耦合边构成的图若含环 => 必须报错(CYCLE),因为显式 Jacobi 在环上会震荡
  ```

- **代价与风险**
  - 复杂度:**高**。这是本文件里最重的一条。
  - 性能:宏步边界有交换开销;`N=1` 退化路径必须零开销。
  - 受保护文件:**触碰** `ir.py`(+2 段)、`verify.py`(+2 校验函数)、`lower.py`(+2 行写 spec);
    `engine.py` **不动**(新调度器放 `driver.py`,`N=1` 时直接调 `engine.simulate_*`)。
  - 风险 1:**显式耦合对刚性参与者不稳定**(Lorentzon & Revstedt 2022 的 mass-ratio 判据,
    调研文档 §3.7 已引)。=> 本期**只支持 `parallel-explicit` / `serial-explicit`**,
    隐式方案**只声明不实现**,遇到隐式方案报 `L1:COUPLING_SCHEME_UNSUPPORTED`(致命,明确不支持)。
  - 风险 2:`coupling.exchanges[].ports` 里的端口名若不属于该 relation 的端口表 => L1 报错。
  - 风险 3:分区切分与 `select.py:73` `_propagate_dynamic` 的动态性传播**会打架**:
    传播是按"共享实体的运动链"做的,跨分区后链被切断 => 传播在分区边界**不连续**。
    => 本期规定:动态性传播**先在分区内做**,跨分区关系强制取两侧较"动态"的一侧,
    并在 `res.notes` 里写明(不静默)。

- **最小试点(当天可验)**
  1. 新建 `examples/coupled_cloth.json`:**复制** `examples/robot_pick_cloth.json`,
     拆成两个分区(`struct` = base/link1/link2/gripper,`skin` = cloth),
     加上面那段 `partitions` + `coupling`(`parallel-explicit`,`time_window: "10 ms"`,
     一条 exchange 走 `grasp_cloth` 的 `grasp_force` 端口)。
  2. 新建 `kernel/tests/cases/test_coupling.py`:
     - `coupling_single_partition_equals_baseline`:只写 `partitions`(不写 `coupling`)=>
       跑出的证书与 `kernel/tests/baseline/robot_pick_cloth.json` **逐字段相等**。
     - `coupling_two_implicit_rejected`:`scheme: "multi"` 且两个 `solver` 标 `implicit` => `L1:COUPLING_TWO_IMPLICIT`。
     - `coupling_multi_needs_controller`:`scheme: "multi"` 且无 `controller` => `L1:COUPLING_NO_CONTROLLER`。
     - `coupling_time_window_dim`:`time_window: "10 kg"` => `L2:COUPLING_TIME_WINDOW_DIM`。
     - `coupling_cycle_rejected`:两个分区之间两条反向 exchange(且方案为 `parallel-explicit`)=> `L1:COUPLING_CYCLE`。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter coupling
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `partitions` => `driver.py` 不介入,`run.py` 走老路 => 基线不变。
  - **需要新 ADR**:
    - **ADR-0021「分区与耦合清单:方案家族、宏步、交换量绑定在关系上」**
      (这是 ADR-0011 §3 的落地,要把"交换量复用关系端口、不引入新量纲语义"写死)。
    - **ADR-0022「隐式耦合本期不实现」**(显式先行,隐式留接口)—— 与调研 §5.2 的"要克制的"一致。

---

## 增量 6:多速率 —— `partition.rate` + `coupling.time_window` + `exchange.substeps`(分层时间)

- **他们的做法**
  - **mosaik 的 Tiered Time**(分层时间,内部机制):
    * 核心概念:**每个模拟器有自己的分辨率 `n`**,时间戳是 `n` 个分量的元组,叫 **tiered time**;
      同一个模拟器内部按**字典序**比较;两层之间"有无穷多个下层步"
      (docs `explanations/tiered-time.html`:"between any two steps at one level, there are infinitely
      many steps at the next level down")。
    * 关键技巧 1:**低分辨率的模拟器根本不需要知道子步**("When a time it transferred to a simulator at
      a lower resolution, the extra tiers are simply discarded")。
    * 关键技巧 2:**延迟(tiered duration)带一个"截断位"(cut-off)**,加法规则是
      "cut-off 之前的层逐层相加,cut-off 之后的层**直接覆盖**";加法**可结合但不可交换**;
      而且"不是每个有限的 tiered duration 集合都有唯一最小元" => 需要 `MinimalDurations` 容器
      (mosaik/tiered_time.py:13 `TieredDuration`、:84 `TieredTime`、:109 `MinimalDurations`)。
    * 文档还明说:**这种时间在其他共仿真框架里也存在,叫 super-dense time**。
  - **mosaik 的用户侧机制**:**simulator group**(`with world.group():`)+
    **weak connection**(`world.connect(..., weak=True)`,mosaik/scenario.py:202-261)。
    规则:组内数据流**允许成环**,只要**每条环上至少一条边是 weak**;
    弱连接在宏步内的子步里**不推进主时间**,而是推进"隐藏的第二层时间"(docs
    `tutorials/sametimeloops.html`:"mosaik will not advance the main time of the simulators.
    Instead, a hidden, second 'tier' of time will be advanced.")。嵌套组 => 每嵌一层多一个 tier。
  - **preCICE**:`time-window-size` = 宏步;`exchange` 的 `substeps` 属性决定是否在宏步内交换子步
    (`CouplingSchemeConfiguration.cpp:563`)。

- **我们的落点**
  - `kernel/simspace/ir.py`:`Partition` 新增 `rate: int`(默认 1);
    `Coupling.exchanges[].substeps` 已有(增量 5)。
  - `kernel/simspace/driver.py`:`run_coupled()` 的内层循环按 `partition.rate` 分配子步;
    **`rate` 是整数**(每宏步内该分区走几子步)—— 不引入 mosaik 的元组时间(我们只需要两层)。
  - `kernel/simspace/verify.py`:`L2` 增 `COUPLING_RATE_RANGE`(`rate >= 1` 且 `<= 1000`)。

- **改成什么**
  在增量 5 的段上追加:

  ```json
  "partitions": [
    { "id": "struct", "entities": ["base", "link1"], "rate": 1,
      "solver": { "kind": "builtin", "engine": "planar" } },
    { "id": "comms", "entities": ["ctrl"], "rate": 20,
      "solver": { "kind": "builtin", "engine": "planar" } }
  ],
  "coupling": {
    "scheme": "parallel-explicit",
    "controller": "struct",
    "time_window": "100 ms",
    "exchanges": [
      { "id": "x_cmd", "relation": "m1", "from": "struct", "to": "comms",
        "ports": ["target"], "substeps": true, "initialize": true }
    ]
  }
  ```

  字段与类型:

  | 字段 | 类型 | 默认 | 说明 |
  |---|---|---|---|
  | `partitions[].rate` | int >= 1 | 1 | **每宏步内该分区自己走的子步数**(分辨率倍率) |
  | `coupling.time_window` | 带单位串 | 必填 | 宏步长(外层时间轴的推进粒度) |
  | `coupling.exchanges[].substeps` | bool | false | 该交换量是否在宏步**内部**按子步分辨率交换 |

  展开后的时间轴(宏步 = 100 ms,`comms` 的 rate = 20 => 子步 5 ms):

  ```
  宏步 0: [struct 子步 0]              [comms 子步 0..19 (5ms 一步)]
  宏步 1: [struct 子步 0]              [comms 子步 20..39]
  ...
  ```

  **两条硬规则**(照抄 mosaik 的教训):
  1. **低分辨率分区看不到高分辨率的子步**(mosaik:"the extra tiers are simply discarded")。
     => `comms` 收不到 struct 的中间子步,只在宏步边界收到。
  2. **弱连接/子步交换的环需要显式打破**。mosaik 用 `weak` 标志;我们用
     `exchange.substeps` + `scheme` 联合表达:
     `substeps=true` 的边构成"宏步内的环" => **只允许 `parallel-explicit`**,
     且必须至少有一条边 `substeps=false`(充当"断环边")。
     这条规则落成 L1 诊断 `COUPLING_SUBCYCLE`。

  **我们为什么不做 mosaik 的完整 tiered time**(明确划界):
  mosaik 的多分量时间戳 + cut-off 加法,是为了支持**任意深度**的嵌套组;
  我们的目标是"结构(快) x 通信/退化(慢)"两层。=> **只做两层**,`rate` 是整数倍率。
  将来若要三层,再升级(那时才需要 cut-off 那套代数)。
  这条"先两层"是**有意的简化**,写在这里免得后来者以为漏了。

- **代价与风险**
  - 复杂度:中。子步循环 + 断环检查。
  - 性能:子步数 x 分区数 => 宏步内计算量上升;`time_window` 越大越省(交换次数少)但越不准。
    => `time_window` 与 `rate` 的乘积应满足 `substep_dt >= 引擎稳定步长`,否则要 L2 警告。
  - 受保护文件:**触碰** `ir.py`(+1 字段)、`verify.py`(+1 校验)、`driver.py`(新文件)。
    `engine.py` 不动。
  - 风险 1:两个分区 `rate` 不同 => 它们的**物理时间分辨率不同** => 耦合边上的量在宏步边界可能
    "时间戳不匹配" => 证据里必须写明"该结论假定 X 分区以 Y 分辨率计算" => 进证书 `assumptions`。
  - 风险 2:子步交换 + 显式耦合 = 在宏步内做 N 次 Jacobi,**没有收敛判据保护** =>
    必须在 `assumptions` 里声明"宏步内未做隐式收敛"。

- **最小试点(当天可验)**
  1. 新建 `examples/multirate.json`:**复制** `examples/robot_arm.json`,
     把 `link2` 单独拆成 `slow` 分区,`rate: 10`,`coupling.time_window: "20 ms"`,
     跨分区的 `j2` 关系声明为 exchange。
  2. 新建 `kernel/tests/cases/test_multirate.py`:
     - `multirate_runs_and_records_assumption`:跑通,断言证书 `assumptions` 里出现
       `"partition slow at rate 10"` 之类的字样。
     - `multirate_rate_range`:`rate: 0` => `L2:COUPLING_RATE_RANGE`。
     - `multirate_subcycle_rejected`:两条 `substeps=true` 的边构成环 => `L1:COUPLING_SUBCYCLE`。
     - `multirate_absent_identical`:删掉 `partitions` => 与 `robot_arm` 基线逐字段相等。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter multirate
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `partitions` => 不进 `driver.py` => 基线不变。
  - 需要新 ADR:**ADR-0023「多速率:两层时间与子步交换」**,
    把"本期只做两层、`rate` 为整数倍率、子步交换只允许显式方案"写死。

---

## 增量 7:收敛判据与失败回传 —— `coupling.convergence` / `on_failure` / 证书里的残差

- **他们的做法**
  - **FMI 3.0.2 §4.2**(`fmi/docs/4_2_co-simulation_api.adoc`):
    * `fmi3DoStep` 的通信步 `h_i = t_{i+1} - t_i`(:82-94);
    * **`lastSuccessfulTime`**(:128-130):"`lastSuccessfulTime` represents the internal time t_{i+1}
      of the FMU when `fmi3DoStep` returns, for any value of `earlyReturn`."
      且 "Even if the FMU returns from `fmi3DoStep` with `fmi3OK` and `earlyReturn = fmi3False`,
      it is allowed that the `lastSuccessfulTime` deviates from the expected
      `currentCommunicationPoint` + `communicationStepSize`."
    * **Early Return**(:112):"this is different from `earlyReturn` which only indicates that the
      `fmi3DoStep` did not complete the intended step up until `currentCommunicationPoint` +
      `communicationStepSize`" => **"没走完" 与 "出错了" 是两件事**。
    * `fmi3SetFMUState` + 重发 `fmi3DoStep` = **回滚重试**的标准做法(:67)。
  - **preCICE**(`src/cplscheme/BaseCouplingScheme.cpp:700-752`):
    * 收敛判定 = "所有判据都收敛" **或** "至少一个 `suffices` 判据收敛(且没有 `strict` 判据不收敛)";
    * `strict` 判据在 `max-iterations` 用尽时**直接终止**并给出明确文案:
      "The strict convergence measure for data \"{}\" did not converge within the maximum allowed
      iterations, which terminates the simulation."
    * 未达 `min-iterations` => 追加 " but hasn't yet reached minimal amount of iterations"。
    * 残差按数据逐条记录(`_convergenceWriter->writeData(convMeasure.logHeader(),
      convMeasure.measure->getNormResidual())`)=> **残差是按量分开的,不是一个标量**。

- **我们的落点**
  - `kernel/simspace/ir.py`:`Coupling` 新增 `on_failure` 子对象;`coupling.convergence[]` 在增量 5 已有。
  - `kernel/simspace/driver.py`:宏步循环里实现 `max_iterations` / 收敛判定 / 失败回传。
  - `kernel/simspace/certificate.py`:`Certificate` 新增 `coupling` 字段(残差、迭代数、`last_successful_time`)。
    —— `certificate.py` **不在受保护清单**里(受保护的是 ir/registry/lower/engine/verify),可加字段。
  - `kernel/simspace/run.py`:`_assumptions()`(`run.py:235`)追加耦合相关假设;
    `_render_summary()`(`run.py:355`)加"耦合诊断"章节。

- **改成什么**
  在增量 5 的 `coupling` 上追加:

  ```json
  "coupling": {
    "scheme": "serial-implicit",
    "time_window": "10 ms",
    "convergence": [
      { "data": "grasp_force", "measure": "relative", "limit": 1.0e-4, "suffices": false, "strict": false },
      { "data": "cloth_pull",  "measure": "absolute", "limit": 0.01,    "suffices": true,  "strict": false }
    ],
    "min_iterations": 1,
    "max_iterations": 20,
    "on_failure": {
      "action": "partial",
      "return_last_successful_time": true,
      "fallback": "stop"
    }
  }
  ```

  字段与类型:

  | 字段 | 类型 | 取值 | 说明 |
  |---|---|---|---|
  | `convergence[].data` | str | 端口名 | **按量分开**,不是一个总残差(preCICE 同) |
  | `convergence[].measure` | str | `absolute` / `absolute-or-relative` / `relative` / `residual-relative` | preCICE 4 种 |
  | `convergence[].limit` | number > 0 | — | 阈值 |
  | `convergence[].suffices` | bool | false | 该判据收敛即可整体收敛 |
  | `convergence[].strict` | bool | false | 该判据不收敛**强制终止**(preCICE 同) |
  | `on_failure.action` | str | `stop` / `partial` | `partial` = 交出已完成部分(FMI Early Return 语义) |
  | `on_failure.return_last_successful_time` | bool | true | 失败时回传"最后成功时刻" |
  | `on_failure.fallback` | str | `stop` / `relax` / `downgrade` | 降级:放慢宏步 / 换更粗实现 |

  **证书侧新增字段**(形状):

  ```json
  "coupling": {
    "scheme": "serial-implicit",
    "iterations": 7,
    "max_iterations": 20,
    "converged": true,
    "residuals": [
      { "data": "grasp_force", "measure": "relative", "value": 3.2e-6, "limit": 1.0e-4, "converged": true },
      { "data": "cloth_pull",  "measure": "absolute", "value": 0.004,   "limit": 0.01,   "converged": true }
    ],
    "last_successful_time": 0.07
  }
  ```

  **判定逻辑(照抄 preCICE `BaseCouplingScheme.cpp:700-752` 的结构)**:

  ```python
  def converged(measures, iters, min_iters, max_iters):
      if iters < min_iters:
          return False, " hasn't yet reached minimal amount of iterations"
      all_conv  = all(m.converged for m in measures)
      one_suff  = any(m.suffices and m.converged for m in measures)
      one_strict= any(m.strict and not m.converged for m in measures)
      if all_conv:                       return True, ""
      if one_suff and not one_strict:     return True, ""
      return False, " (strict overrules suffices)"
  # 迭代耗尽且存在 strict 不收敛 => 终止,错误文案里点名是哪个 data
  ```

- **代价与风险**
  - 复杂度:中。判据计算 + 证书字段 + summary 章节。
  - 性能:每宏步每判据一次 2-范数,相对求解成本可忽略。
  - 受保护文件:**不触碰** ir/registry/lower/engine/verify;只改 `certificate.py` / `run.py` / 新 `driver.py`
    / `ir.py`(+1 子对象,加法)。
  - 风险 1:**隐式耦合本期不实现** => `scheme: "serial-implicit"` 要么实现、要么明确报错。
    建议:本期**实现 `serial-implicit` 的单分区版本**(同一分区在宏步内重复迭代自己)——
    这其实是"同一求解器在宏步内多迭代几次",是最容易实现也最常用的隐式。
    => 修正增量 5 的说法:**隐式只支持"单分区自迭代"与"两分区 serial"**,不做全局线性求解。
  - 风险 2:残差是**按量**的 => 证书里的 `residuals[]` 必须按 `data` 排序,否则 diff 基线会抖。
  - 风险 3:`on_failure.action = "partial"` 会产生"部分结果" => 证书 `verdict` 语义要定:
    建议**不出证书**(不出判定),只出 `run_result.partial = true` + 时间点。
    => 写进 ADR,别让 Agent 拿到一个"基于残缺轨迹"的 PASS。

- **最小试点(当天可验)**
  1. 在 `examples/coupled_cloth.json`(增量 5)里加 `convergence` 与 `on_failure`。
  2. 新建 `kernel/tests/cases/test_convergence.py`:
     - `convergence_residual_in_certificate`:跑通后断言证书有 `coupling.residuals[]`,
       且每条含 `data` / `value` / `limit` / `converged`。
     - `convergence_strict_abort_reports_data`:故意把 `limit` 设成 1e-12 => 断言错误文案里
       **点名了具体 data**(仿 preCICE 的 `did not converge within the maximum allowed iterations`)。
     - `convergence_absent_identical`:无 `coupling` => 与 `robot_pick_cloth` 基线逐字段相等。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter convergence
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `coupling` => 证书**不含** `coupling` 字段(而不是含空 dict)=> 基线快照不变。
  - 需要新 ADR:**ADR-0024「收敛判据、残差证据与部分结果的语义」**
    (尤其"部分结果不出 PASS 证书"这条,直接关系到 Agent 会不会被误导)。

---

## 增量 8:开放状态通道 —— `entity.channels` + 顶层 `laws`(内部变量 z 与演化律)

- **他们的做法**
  - **Modelica**:`der(x)` 把一个变量声明为导数 => **状态是语言内建的一等公民**;
    `chapters/functions.tex:8`:函数的体是"algorithm section"或"external function specifier";
    外部函数的参数只能是"component references、标量常量表达式、数组的 size"
    (`chapters/functions.tex` 的 external function interface 段,约 :1842 起)=> **律的体不能闭包、不能任意回调**。
  - **Genesis 的真实先例(带历史的内部状态确实存在)**: `genesis/engine/states/entities.py` 的
    `MPMEntityState` 里带 `_C`(变形梯度)、`_F`、`_Jp`(塑性积分)—— 这正是 ADR-0013 说的 `z`:
    **有历史、改变材料本身、不能当几何量**。
    但它们是**硬编码在 Python 类里的**(按实体 kind 写死),**不是声明式的**,也没有单位声明、没有值域、
    不能被用户引用 ⇒ **"内部状态是真实需求"有先例,"内部状态的声明式载体"是空白**。
    另外 `genesis/engine/states/solvers.py` 的 `SolverCheckpoint` 用 `DataKind` 区分
    "**必须 checkpoint 的状态**"与"**可重算的状态**"
    (docstring:"A trajectory frame may hold the state alone, and writing it back recomputes what it leaves out.")
    => **"哪些状态必须存、哪些能重算"这个问题被真实实现区分过**,我们的通道也要回答它
    (本期用 `rate: fast/slow` + "慢通道按宏步积分"近似回答,精确版留给 ADR-0025)。
  - **我们已有的先例**:`kernel/simspace/registry.py:52` 的 `Impl.provides` 把
    "这个实现能产出哪些可观测量"写成**声明** —— 这是"产出物声明化"的既有范式,
    通道只是同一范式在**状态**侧的对称物。
  - **调研结论(已在本项目调研里,此处只引用不重复)**:`survey-2026-10-similar-systems.md` §3.7 结论 ——
    **"带历史的内部状态变量"没有任何标准把它提升为一等可交换对象**;
    在 FMI 里,损伤变量只是 FMU 内部的连续状态,跨分区只能当普通 output 传,语义要自己约定。
    => **这一段是空白**,也就是我们的机会。
  - **ADR-0013(本项目已定)**:`K`(运动学状态)/ `z`(内部状态)/ `E`(演化律)/ `C`(本构律)/ `B`(账本)五类对象;
    律必须带签名(`reads`/`writes`/`params`/`needs`/`requires`/`open_world`)与自己的报错。

- **我们的落点**
  - `kernel/simspace/ir.py`:`Entity` 新增 `channels: List[Channel]`(声明型,不改既有字段语义);
    新增顶层段 `laws`(数组)。
  - **新增 `kernel/simspace/laws.py`**:律注册表(签名 + 实现)与 `open_world` 策略求值;
    这是 ADR-0013 说的"律注册表",放新文件,`registry.py` **不动**(关系类型表与律表是两回事)。
  - `kernel/simspace/verify.py`:新增 `verify_l2_laws(model)`:
    查 `reads`/`writes` 指向的通道是否存在、量纲是否匹配、`params` 值域、`requires` 是否满足。
  - `kernel/simspace/lower.py`:`spec["channels"]` + `spec["laws"]`(声明落进 scene;**积分实现放到下一轮**)。

- **改成什么**
  实体上新增 `channels` 数组 + 顶层 `laws` 数组:

  ```json
  "entities": [
    {
      "id": "gearA",
      "kind": "body",
      "dof": "lumped_rigid",
      "channels": [
        { "id": "wear", "dim": 1, "init": 0.0, "min": 0.0, "max": 1.0, "rate": "slow" },
        { "id": "temp", "dim": "K", "init": "293.15 K", "min": "273.15 K", "max": "500 K", "rate": "fast" }
      ]
    }
  ],
  "laws": [
    {
      "id": "archard_wear",
      "kind": "evolution",
      "reads":  { "relation": "gearAB", "ports": ["torque_out"] },
      "writes":  { "entity": "gearA", "channel": "wear" },
      "params":  { "k": { "dim": "L^3/N", "min": 0.0, "default": 1.0e-15 } },
      "requires": [ { "entity": "gearA", "channel": "wear", "min": 0.0, "max": 1.0 } ],
      "open_world": "neutral",
      "impl": "archard"
    }
  ]
  ```

  字段与类型:

  | 字段 | 类型 | 说明 |
  |---|---|---|
  | `entities[].channels[].id` | str | 通道名(同一实体内唯一) |
  | `.dim` | str(量纲表达式)或 int(0=无量纲) | **必填** —— 通道必须有单位(ADR-0013) |
  | `.init` | number 或带单位串 | 初值 |
  | `.min` / `.max` | number 或带单位串 | 值域 => 越界落 L2 |
  | `.rate` | str | `fast` / `slow` —— 慢通道按**宏步**积分(ADR-0012 §4),快通道按内环积分 |
  | `laws[].id` | str | 律 id,唯一 |
  | `laws[].kind` | str | `evolution`(写 z) / `constitutive`(读两端 z 产力) |
  | `laws[].reads` | obj | 读什么:`{relation, ports}` 或 `{entity, channel}` |
  | `laws[].writes` | obj | 写什么:`{entity, channel}` |
  | `laws[].params.<name>` | obj | `{dim, min, max, default}` —— 形状与 `registry.ParamSpec` 一致 |
  | `laws[].requires` | obj[] | 前提(如 `wear` 落在 `[0,1]`),不满足 => L3 |
  | `laws[].open_world` | str | `neutral` / `error` / `skip` —— ADR-0013 §4 的三选一 |
  | `laws[].impl` | str | 已注册的律实现 id(**封闭枚举**) |

  **"部分定义"的处理**(ADR-0013 §4,必须实现):
  A 有 `wear` 通道、B 没有 => 由**这条律自己**声明的 `open_world` 决定:
  - `neutral`:B 的该通道取 `init` 默认值,律照常适用;
  - `error`:=> L2 报错(`LAW_MISSING_CHANNEL`);
  - `skip`:该关系上不生效(只有两端都声明才生效)。

- **代价与风险**
  - 复杂度:**高**(要真的积分通道)。但**声明部分可以先做**(L2 校验 + 落进 scene),积分下一轮。
  - 性能:通道数 x 实体数 => SoA 数组,零散度下可忽略。
  - 受保护文件:**触碰** `ir.py`(+1 字段 +1 顶层段)、`verify.py`(+1 校验函数)、
    `lower.py`(+2 行写 spec)。`engine.py` **本期不动**(只声明不积分)。
  - 风险 1:**通道的量纲检查必须在 L2** —— 否则"磨损深度用 kg 表示"这种错会跑到数值里才炸。
  - 风险 2:`rate: "slow"` 的通道按宏步积分 => 与增量 5/6 的 `time_window` 绑定;
    本期若 `coupling` 不存在,慢通道**不积分**(声明保留,`assumptions` 写明"未积分")。
  - 风险 3:律的 `impl` 必须封闭枚举(同增量 1 的 `laws` 枚举)=> 新律 = 新实现 id,
    不允许"用户塞一段 Python 进去"(违反 ADR-0013 的"形式封闭"与可张量化要求)。

- **最小试点(当天可验)**
  1. 新建 `examples/gear_wear_channel.json`:**复制** `examples/gear_pair.json`,
     给 `gearA` 加上面那段 `channels`,顶层加 `laws`(`impl: "archard"`)。
  2. 新建 `kernel/tests/cases/test_channels.py`:
     - `channel_dim_mismatch_rejected`:通道 `dim` 写成 `"kg"`(长度通道写质量)=> `L2:DIM_MISMATCH`。
     - `channel_range_enforced`:`init: 2.0` > `max: 1.0` => `L2:PARAM_OUT_OF_RANGE`。
     - `law_missing_channel_error_mode`:`open_world: "error"` + 另一实体无该通道 => `L2:LAW_MISSING_CHANNEL`。
     - `law_open_world_skip`:同场景改 `open_world: "skip"` => 不报错。
     - `channels_absent_identical`:删掉 `channels`/`laws` => 与 `gear_pair` 基线逐字段相等。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter channel
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `channels`/`laws` => 通道数组为空 => 引擎不变 => 基线不变。
  - 需要新 ADR:**ADR-0025「开放状态通道与律注册表」**(ADR-0013 的落地 ADR),
    把"通道必须有量纲"、"律的 `impl` 封闭枚举"、"慢通道按宏步积分"三条写死。

---

## 增量 9:端口的 `quantity` 与 `matchingRule` —— 区分"量纲相同但物理意义不同"

- **他们的做法**
  - **FMI 3.0.2 §2.4.9**(`fmi/docs/2_4_common_schema.adoc:1857` 起,`[[section-terminals]]` 在 :2012):
    * `terminalKind`(:2075-2086):"The normalized string `terminalKind` is an optional attribute ...
      It is strongly recommended to use reverse domain name notation to define a `terminalKind`.
      It is intended that the `terminalKind` is used to define domain specific member variable sequences,
      member names and order, or high level restrictions for connections."
      示例:`Modelica.Mechanics.Translational.Interfaces.Flange_a`。
    * `matchingRule`(:2025-2069):"`matchingRule` describes the rules for variable matching in a connection
      of terminals";"there are four predefined matching rules: `plug`, `bus`, `sequence`, and `none`";
      "When connecting two terminals, each terminal's `matchingRule` is evaluated independently
      for that terminal";"For hierarchical (nested) terminals, matching is performed at each level according to
      the `matchingRule` of that level."
    * => **端口匹配是"逐端独立判定"的,不是"两边一样就行"**。
  - **Modelica §connect-set quantity rule**(`chapters/connectors.tex:600-605`):
    "In a connection set, all variables having non-empty `quantity`-attribute must have the same
    `quantity`-attribute." + 非规范注:"variables with different quantities may be unit-compatible,
    as seen in the example of **work and torque**" + "It is also possible to include medium-information
    in the quantity to detect connections between different liquids."
    => **量纲一样 != 物理量一样**(力矩 vs 能量:量纲都是 `kg·m²·s⁻²`)。
  - **FMI §2.4.3** 自己也承认(:497-501):"This approach is not satisfactory for variables belonging to
    different quantities that have, however, the same `<BaseUnit>`, such as quantities `Energy` and `Torque`"。

- **我们的落点**
  - **新增 `kernel/simspace/quantities.py`**:全局 quantity 词表 + 匹配规则求值。
    —— **新建文件,`registry.py` 不动**(`registry.py` 的 `PortSpec` 已有 `kind` 字段,
    quantity 是**关系实例级**的声明,放 IR 侧而不是类型侧)。
  - `kernel/simspace/ir.py`:`Relation` 新增 `ports` 字段(加法),承载实例级端口覆盖。
  - `kernel/simspace/verify.py`:新增 `verify_l2_quantities(model)`:
    查 quantity 是否在词表内、连接集内 quantity 是否一致、方向是否互补。

- **改成什么**
  顶层新增 `quantities` 词表;关系上新增 `ports`(实例级端口覆盖):

  ```json
  "quantities": {
    "Torque":     { "dim": "M*L^2*T^-2" },
    "Energy":     { "dim": "M*L^2*T^-2" },
    "Force":      { "dim": "M*L*T^-2" },
    "Angle":      { "dim": 1 },
    "AngularVelocity": { "dim": "T^-1" }
  },
  "relations": [
    {
      "id": "j1",
      "type": "rigid_joint",
      "between": ["base", "link1"],
      "ports": [
        { "name": "reaction_torque", "quantity": "Torque", "direction": "out" },
        { "name": "relative_angle",  "quantity": "Angle", "direction": "inout" }
      ],
      "params": { "joint_type": "0" }
    }
  ]
  ```

  字段与类型:

  | 字段 | 类型 | 说明 |
  |---|---|---|
  | `quantities.<name>.dim` | str | 量纲表达式;**同量纲不同名是允许的**(Torque vs Energy) |
  | `relations[].ports[].name` | str | 必须是该关系类型端口表里的名字(否则 L1 报错) |
  | `relations[].ports[].quantity` | str | 必须在 `quantities` 词表内 |
  | `relations[].ports[].direction` | str | `in` / `out` / `inout` |
  | `relations[].ports[].match` | str | `plug` / `bus` / `sequence` / `none`(默认 `plug`)—— 抄 FMI `matchingRule` 的四个预定义规则 |

  **连接集 quantity 规则的实现**(抄 Modelica `connectors.tex:600-605`):
  两个关系 `r1`、`r2` 通过**共享实体**构成一个"连接集" => 它们的同名端口 quantity 必须一致。

  ```python
  # kernel/simspace/quantities.py(新文件)
  def check_connection_sets(model) -> List[dict]:
      """共享实体的关系构成连接集;连接集内同名端口的 quantity 必须一致。"""
      by_entity = {}
      for rid, rel in model.relations.items():
          for eid in rel.between:
              by_entity.setdefault(eid, []).append(rel)
      problems = []
      for eid, rels in by_entity.items():
          for i, a in enumerate(rels):
              for b in rels[i+1:]:
                  for pa in a.raw.get("ports") or []:
                      for pb in b.raw.get("ports") or []:
                          if pa["name"] == pb["name"] and pa.get("quantity") != pb.get("quantity"):
                              problems.append({
                                  "code": "QUANTITY_MISMATCH",
                                  "path": f"$.relations[{b.id}].ports",
                                  "entity": eid,
                                  "expected": pa.get("quantity"),
                                  "actual": pb.get("quantity"),
                              })
      return problems
  ```

  **为什么对我们有用(这是本条最实在的价值)**:
  我们的量纲系统(`units.py`,7 维)已经能查"kg 放到力矩上"这类错;
  但**力矩 vs 能量**量纲相同,今天**查不出来**。而这正是证据语义的要害:
  ADR-0012 §2 明确说"同力不同义,证据就废了"。=> quantity 是把"语义"从关系类型下沉到**连接点**的最小机制,
  正好对应 Modelica 的"quantity 只用于连接集约束"(而非全局类型系统)。

- **代价与风险**
  - 复杂度:低(纯查表 + 连接集枚举)。
  - 性能:连接集枚举 O(关系数^2),实体多时要按实体索引(代码里已按实体分组)。
  - 受保护文件:**触碰** `ir.py`(+1 顶层段 + `Relation.ports` 字段,加法)、
    `verify.py`(+1 校验函数)。`registry.py` 不动(quantity 是实例级)。
  - 风险 1:quantity 词表本身是**用户可扩展**的(全局段)=> 必须查"同名不同 dim" => `L1:QUANTITY_REDEFED`。
  - 风险 2:`ports` 是**覆盖**语义(只写你关心的端口,其余继承类型默认)=> 合并规则要写死
    (按 `name` 逐个覆盖,类型默认 quantity 为 `None` = 不参与检查)。
  - 风险 3:与 ADR-0002"不加关系类型"无冲突(quantity 是实例属性)。
  - 风险 4:**别把 quantity 做成量纲的替代品** —— 量纲查"kg 放到力矩上",quantity 查"力矩接到能量上",
    两者都要。文档里要写清分工,否则会被合并成一个"更强的类型系统"而失去 L2 的毫秒级语义。

- **最小试点(当天可验)**
  1. 新建 `examples/quantity_check.json`:**复制** `examples/gear_pair.json`,
     顶层加 `quantities`(Torque/Energy/Force),把 `gearAB` 的 `ports` 写成
     `reaction_torque -> "Torque"`,并加一条 `transmission` 关系的同名端口写 `"Energy"`。
  2. 新建 `kernel/tests/cases/test_quantities.py`:
     - `quantity_mismatch_rejected`:`L2:QUANTITY_MISMATCH`,诊断里 `expected`/`actual` 分别给出
       `"Torque"` / `"Energy"`。
     - `quantity_same_dim_allowed`:`Torque` 与 `Energy` 同量纲但连接集内不一致 => 仍然报错
       (证明我们比纯量纲检查多拦了一层)。
     - `quantity_absent_identical`:删掉 `quantities`/`ports` => 与 `gear_pair` 基线逐字段相等。
  3. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter quantity
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `quantities`/`ports` => 无检查 => 基线不变。
  - 需要新 ADR:**ADR-0026「端口 quantity 与连接集匹配规则」**,
    写清"quantity 是实例级、词表全局、只在连接集内比对、与量纲检查互补不重叠"。


---

## 增量 10:对外单位交换格式 —— 对齐 FMI `BaseUnit`(7 指数 + rad + factor/offset/relative)

- **他们的做法**
  - **FMI 3.0.2 §2.4.3 Physical Units**(`fmi/docs/2_4_common_schema.adoc:328` 起):
    * "The `Unit` definition consists of the exponents of the seven SI base units `kg`, `m`, `s`, `A`, `K`,
      `mol`, `cd`, the exponent of the SI derived unit `rad`, and optionally a `factor` and an `offset`."
    * 换算式(:356-366):
      `v_base = factor · v_unit + (0 if relativeQuantity = true else offset)`,
      其中 `factor`/`offset` 是 `<BaseUnit>` 的属性,`relativeQuantity` 是**变量的 `<TypeDefinition>`** 的属性。
    * 例子(:366 后的 NOTE):`bar -> Pa` => `factor = 1.0e5, offset = 0.0`。
    * 单位表(:381 起)列举 Torque / Energy / Pressure 的 `exponents` / `factor` / `offset`。
    * ⚠️ **rad 的特殊地位**(:507):"the `<BaseUnit>` `rad` has to be treated as `1`";
      且(:522)"If a unit computation is needed and one of the involved units has `rad` as a `<BaseUnit>`,
      then unit propagation is not possible."
  - **我们已有的**:`kernel/simspace/units.py:13` `Dim = Tuple[float, float, float, float, float, float, float]`
    —— **7 维,没有独立的 rad 指数**;`units.py:41` `dim_str()` 输出量纲串;`units.py:129` `parse_unit()` 解析。
    => 我们把 `rad` 当无量纲(与 `registry.py:87` `DIM_ANGLE = DIMENSIONLESS` 一致)。

- **我们的落点**
  - `kernel/simspace/units.py`(**不在受保护清单内**):新增
    `to_base_unit(dim: Dim, factor: float = 1.0, offset: float = 0.0) -> dict`
    与 `from_base_unit(d: dict) -> Tuple[Dim, float, float]`。
  - `kernel/simspace/ir.py`:`Material` / `Entity.properties` 旁**不新增字段**;
    改在顶层新增 `unit_exports` 段(可选,用于对外交换)。
  - `kernel/simspace/verify.py`:**不动**(纯导出格式,不需要静态检查)。

- **改成什么**
  新增顶层段 `unit_exports`(可选;不写就完全不产出):

  ```json
  "unit_exports": {
    "density":  { "kg": 1, "m": -3, "s": 0, "A": 0, "K": 0, "mol": 0, "cd": 0, "rad": 0,
                  "factor": 1.0, "offset": 0.0, "relative": false },
    "angle":    { "kg": 0, "m": 0, "s": 0, "A": 0, "K": 0, "mol": 0, "cd": 0, "rad": 1,
                  "factor": 1.0, "offset": 0.0, "relative": false },
    "temp":     { "kg": 0, "m": 0, "s": 0, "A": 0, "K": 1, "mol": 0, "cd": 0, "rad": 0,
                  "factor": 1.0, "offset": 273.15, "relative": false }
  }
  ```

  字段与类型:

  | 字段 | 类型 | 说明 |
  |---|---|---|
  | `unit_exports.<name>.kg/m/s/A/K/mol/cd` | int | 七个 SI 指数(可负) |
  | `.rad` | int | rad 指数(我们内部 rad = 无量纲 => 导出时 rad=1 且其它指数全 0) |
  | `.factor` | number | 默认 1.0 |
  | `.offset` | number | 默认 0.0 |
  | `.relative` | bool | 默认 false(FMI 的 `relativeQuantity`) |

  伪代码:

  ```python
  # kernel/simspace/units.py(新增,不改动既有函数)
  SI_KEYS = ("kg", "m", "s", "A", "K", "mol", "cd")

  def to_base_unit(dim: Dim, factor: float = 1.0, offset: float = 0.0,
                   relative: bool = False) -> dict:
      """Dim(7) -> FMI 3.0.2 <BaseUnit> 形状。rad 在我们内部是无量纲 => 恒为 0。"""
      d = {k: int(round(dim[i])) for i, k in enumerate(SI_KEYS)}
      d["rad"] = 0
      d["factor"] = factor
      d["offset"] = offset
      d["relative"] = relative
      return d

  def from_base_unit(d: dict) -> Tuple[Dim, float, float]:
      """反向:得到 (Dim, factor, offset)。rad 指数 >0 时报 DIM_MISMATCH(我们无量纲)。"""
      if int(d.get("rad", 0)) != 0:
          raise ValueError("rad 指数非零:SimSpace 内部把 rad 当无量纲")
      dim = tuple(float(d.get(k, 0)) for k in SI_KEYS)
      return dim, float(d.get("factor", 1.0)), float(d.get("offset", 0.0))
  ```

  **为什么对我们有用**:
  - 我们已经决定"对外交换格式应对齐 FMI"(调研 §3.5)。这条把它变成**可执行的函数**,
    而不是文档里的一句话。
  - `relativeQuantity` 对我们特别重要:温度是**相对量**(20 °C 与 20 K 的差一样),
    我们的 `units.parse_unit("degC")` 目前怎么处理?—— **需要核对**(见风险 1)。
  - `factor`/`offset` 让"bar / psi / degF"这类工程单位能**无损**进出。

- **代价与风险**
  - 复杂度:低(两个纯函数 + 一个可选段)。
  - 性能:零(不在热路径)。
  - 受保护文件:**不触碰** ir/registry/lower/engine/verify;只改 `units.py`(**不在受保护清单**)+ `ir.py`(+1 可选段)。
  - 风险 1:**温度的相对性**:我们的 `Dim` 只有 7 维,`K` 与 `degC` 的 offset 语义要定。
    => 本期 `unit_exports` 只做**格式导出**,不做**自动换算**;换算留给后端。
    必须在文档里写明"SimSpace 不自动做 offset 换算"。
  - 风险 2:`rad` 指数非 0 时我们**报错**(而不是当作无量纲)=> 因为 FMI 的 rad 是**独立的第 8 个基量**,
    与 Modelica 的 `unit="rad"`(字符串)不同。**明确偏离**要写进文档
    (调研 §5.3 已有一条"FMI 刻意不规定数据布局"的偏离记录,这条是第二个)。
  - 风险 3:本条**不做 FMI 往返测试**(没有 FMU 生态接入)=> 只做**往返自洽测试**
    (`to_base_unit` -> `from_base_unit` -> 原 Dim)。

- **最小试点(当天可验)**
  1. 新建 `kernel/tests/cases/test_unit_export.py`:
     - `base_unit_roundtrip`:`to_base_unit(parse_unit("2700 kg/m^3")[0])` ->
       `from_base_unit` => 与原 Dim 相等。
     - `base_unit_factor_offset`:`factor=1e5` 场景下 `from_base_unit` 返回 `(dim, 1e5, 0.0)`。
     - `base_unit_rad_rejected`:`{"rad": 1, ...}` => 抛 `ValueError`(消息含 "rad")。
  2. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter unit_export
     python3 -m simspace.cli selftest --filter units   # 既有 5 个单位用例仍全绿
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:不改任何既有单位解析路径 => 基线不变。
  - 不需要新 ADR,但建议在 ADR-0026(增量 9)里附一条"单位交换格式对齐 FMI §2.4.3,
    rad 不独立、offset 不自动换算"。

---

## 增量 11:能力清单(capability manifest)—— 后端能表达什么,运行前查

- **他们的做法**
  - **FMI 3.0.2 §2.4.2**(`fmi/docs/2_4_common_schema.adoc:274` 起):
    `canGetAndSetFMUState`(:309-315)、`providesDirectionalDerivatives`(:317-318)等,
    **每个 flag 都是布尔 + 一句能力描述**。
    ⚠️ 调研 §3.7 已指出 FMI 的 flag 是"**API 特性级**",不描述"此后端能表达哪些关系与 DOF 剖面"
    => **我们要在它之上加一层**。
  - **preCICE `m2n`**(`src/m2n/config/M2NConfiguration.cpp:31-95`):通信方式也是**声明式枚举**
    (`sockets` / `mpi-multiple-ports` / `mpi`),每个带 `exchange-directory` 属性
    (默认 `"."`;"both solvers have to be started in the same directory")。
    => **"后端怎么连"是配置的一部分,不是代码里的 if**。
  - **Genesis**:`genesis/engine/solvers/`(base/fem/kinematic/mpm/pbd/sf/sph/tool + rigid/)
    与 `genesis/engine/couplers/`(`ipc_coupler` / `legacy_coupler` / `sap_coupler`)**是两个独立目录**
    => **"求解器"与"耦合器"是两个可枚举的对象**,不是一个大枚举。
  - **MuJoCo plugin capability**:`mjpPlugin.capabilityflags` 是位域,
    `mjtPluginCapabilityBit` 枚举出 `Actuator` / `Sensor` / `Passive force` / `Signed distance field`
    四类能力(文档 `programming/extension.html`:"The `capabilityflags` member is an integer bitfield
    describing the plugin's capabilities")。

- **我们的落点**
  - **新增 `kernel/simspace/capability.py`**:`CapabilityManifest` dataclass +
    `CAPABILITY_FLAGS` 常量 + `BACKEND_MANIFESTS`(后端 -> 清单)。
  - `kernel/simspace/registry.py`:**不动**。`Impl` 已有 `capabilities: Tuple[str, ...]`(`registry.py:52`)
    与 `solver: str`(`registry.py:55`)—— **关系级**能力已有;
    本条补的是**后端级**能力(引擎/分区能不能算、能不能交换、确定性如何)。
  - `kernel/simspace/lower.py`:`lower()` 开头查一次清单,后端不支持 => 记 `res.unsupported`
    (已有结构,`lower.py:24`)而不是崩。
  - `kernel/simspace/verify.py`:**新增** `verify_l1_capabilities(model)`:分区声明的能力 vs 后端清单不符 =>
    `L1:CAPABILITY_UNSUPPORTED`。

- **改成什么**
  分区上新增 `requires`(声明**本分区需要什么**),后端清单在代码侧(`capability.py`):

  ```json
  "partitions": [
    {
      "id": "struct",
      "entities": ["base", "link1", "link2"],
      "solver": { "kind": "builtin", "engine": "planar" },
      "requires": ["dynamic", "torque", "variable_step"]
    },
    {
      "id": "skin",
      "entities": ["cloth"],
      "solver": { "kind": "builtin", "engine": "pbd" },
      "requires": ["dynamic", "friction"]
    }
  ]
  ```

  后端清单(代码侧,`kernel/simspace/capability.py`):

  ```python
  CAPABILITY_FLAGS = {
      "static":            "只做静态/解析判定,不积分",
      "dynamic":           "支持动力学积分",
      "torque":            "能产出力矩量级的可观测量",
      "friction":          "能建模库仑摩擦",
      "variable_step":     "允许运行期改变步长",
      "early_return":      "宏步内可提前返回并报告最后成功时刻(对齐 FMI earlyReturn)",
      "deterministic":     "同输入同输出逐位一致",
      "exchange_substeps": "支持宏步内按子步交换",
  }

  BACKEND_MANIFESTS = {
      "builtin:planar":     {"static", "dynamic", "torque", "deterministic"},
      "builtin:pbd":        {"static", "dynamic", "friction", "deterministic"},
      "builtin:mixed":      {"static", "dynamic", "torque", "friction", "deterministic"},
      "builtin:kinematic":  {"static", "deterministic"},
  }
  ```

  校验规则:

  ```
  对每个分区 p:
     need = set(p.requires or [])
     have = BACKEND_MANIFESTS[p.solver.engine]
     missing = need - have
     missing 非空 => L1:CAPABILITY_UNSUPPORTED(报出缺哪个 flag、哪个后端)
  ```

  —— 这条正是调研 §3.7 说的"FMI 的 flag 粒度错位,master 无法在运行前做拓扑合法性检查"的解药。

- **代价与风险**
  - 复杂度:低(一张表 + 集合差)。
  - 性能:零(一次性)。
  - 受保护文件:**触碰** `verify.py`(+1 校验函数)、`lower.py`(+2 行)。
    `registry.py` **不动**(关系级 `capabilities` 已有,后端级另开表)。
  - 风险 1:清单会**过时**(后端加了能力但表没改)=> 清单必须**跟着后端实现一起改**,
    并在 `selftest` 里加一条"清单里每个 flag 至少被一个后端声明"的**反向自检**。
  - 风险 2:不要把关系级 `capabilities`(registry)与后端级清单混在一个命名空间 =>
    放在不同模块,字段名不同(`Impl.capabilities` vs `partition.requires` / `BACKEND_MANIFESTS`)。

- **最小试点(当天可验)**
  1. 新建 `kernel/tests/cases/test_capability.py`:
     - `capability_missing_rejected`:分区 `requires: ["early_return"]` + 引擎 `planar` =>
       `L1:CAPABILITY_UNSUPPORTED`,诊断里列出缺 `early_return`。
     - `capability_manifest_selfcheck`:`BACKEND_MANIFESTS` 里所有 key 都能在
       `engine.py` 找到对应 `simulate_*` 函数名(用 `getattr` 检查)=> 防清单过时。
     - `capability_absent_identical`:分区不写 `requires` => 与基线逐字段相等。
  2. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter capability
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `requires` => 集合差为空 => 基线不变。
  - 不需要新 ADR(是 ADR-0011 "实现可插拔成为一等公民" 的落地),但建议在 ADR-0021 里附一句
    "能力清单分两级:关系级(registry.Impl.capabilities)与后端级(capability.BACKEND_MANIFESTS)"。

---

## 增量 12:求解器 / 耦合器分离 + 外部 ABI 词汇(DCPLib 的 PDU 六族与状态机)

- **他们的做法**
  - **DCPLib**(BSD-3-Clause,https://github.com/modelica/DCPLib)的 PDU 分类
    (`include/core/dcp/model/constant/DcpPduType.hpp:24-150`):
    * **STC**(状态控制):`STC_register` / `STC_deregister` / `STC_prepare` / `STC_configure` /
      `STC_initialize` / `STC_run` / **`STC_do_step`** / `STC_send_outputs` / `STC_stop` / `STC_reset`
    * **CFG**(配置):`CFG_time_res` / `CFG_steps` / `CFG_input` / `CFG_output` / `CFG_clear` /
      `CFG_target_network_information` / `CFG_source_network_information` / `CFG_parameter` /
      `CFG_tunable_parameter` / `CFG_logging` / `CFG_scope`
    * **INF**(信息):`INF_state` / `INF_error` / `INF_log`
    * **RSP**(响应):`RSP_ack` / `RSP_nack` / `RSP_state_ack` / `RSP_error_ack` / `RSP_log_ack`
    * **NTF**(通知):`NTF_state_changed` / `NTF_log`
    * **DAT**(数据):`DAT_input_output` / `DAT_parameter`
    => **六个族,每族有固定类型号**;**"控制流" 与 "数据流" 严格分开**。
  - **PDU 帧格式**(`include/core/dcp/model/pdu/DcpPdu.hpp:15,42-60`):
    `PDU_LENGTH_INDICATOR_SIZE 4` + `GET_FUN(getTypeId, DcpPduType, 0)` => **4 字节长度 + 1 字节类型号 + 负载**。
  - **slave 侧状态机**(`include/core/dcp/logic/AbstractDcpManagerSlave.hpp:87-230`):
    `receive()` 里按 PDU 类型分发:`STC_prepare -> STC_configure -> STC_initialize -> STC_run ->
    STC_do_step -> STC_stop / STC_reset`,并有 `INF_state` / `INF_error` 的查询与 `RSP_state_ack` /
    `RSP_error_ack` 的应答 => **"状态 + 错误"是一等查询对象**。

- **我们的落点**
  - **新增 `kernel/simspace/abi.py`**(词汇层,本期**只定词不实现**):
    `PduFamily` 枚举 + `PDU_TYPES` 表 + `PartitionState` 枚举。
  - `kernel/simspace/driver.py`:分区状态机用这套词(与增量 5 的 `coupling` 段对接)。
  - `kernel/simspace/ir.py`:**不动**(ABI 词汇不进入模型文档)。

- **改成什么**
  `kernel/simspace/abi.py`(新文件):

  ```python
  """外部后端 ABI 词汇(对齐 DCPLib 的 PDU 六族 + FMI 的 fmi3DoStep 语义)。
  本期只定义词,不做跨进程实现。"""

  class PduFamily:
      STC = "stc"   # 状态控制: register / prepare / configure / initialize / run / do_step / stop / reset
      CFG = "cfg"   # 配置: time_res / steps / input / output / parameter / scope / logging
      INF = "inf"   # 信息查询: state / error / log
      RSP = "rsp"   # 响应: ack / nack / state_ack / error_ack / log_ack
      NTF = "ntf"   # 通知: state_changed / log
      DAT = "dat"   # 数据: input_output / parameter

  PDU_TYPES = {
      "stc.do_step":      {"family": PduFamily.STC, "code": 0x07},
      "stc.initialize":   {"family": PduFamily.STC, "code": 0x05},
      "cfg.time_res":     {"family": PduFamily.CFG, "code": 0x20},
      "cfg.steps":        {"family": PduFamily.CFG, "code": 0x21},
      "dat.input_output": {"family": PduFamily.DAT, "code": 0xF0},
      "rsp.nack":         {"family": PduFamily.RSP, "code": 0xB1},
  }

  class PartitionState:
      ALIVE = "alive"            # 已注册,未配置
      CONFIGURED = "configured"  # 已收到宏步长/交换配置
      INITIALIZED = "initialized"
      RUNNING = "running"
      STOPPING = "stopping"
      FAILED = "failed"          # 对应 INF_error / RSP_error_ack

  # 与 FMI §4.2 对齐:do_step 失败时回传"最后成功时刻"
  LAST_SUCCESSFUL_TIME = "last_successful_time"
  ```

  **与我们的耦合段的对应**(写在 `abi.py` 的 docstring 里):

  | 我们的 IR | DCP | FMI |
  |---|---|---|
  | `partitions[]` | slave | FMU / model partition |
  | `coupling.time_window` | `CFG_time_res` + `CFG_steps` | `fmi3DoStep` 的 `communicationStepSize` |
  | `coupling.exchanges[]` | `CFG_input` / `CFG_output` | `fmi3Get/Set{VariableType}` |
  | `coupling.convergence[]` | (master 侧判定) | (master 侧判定) |
  | `on_failure.return_last_successful_time` | `RSP_error_ack` + 状态 | `lastSuccessfulTime` + `earlyReturn` |
  | `partitions[].solver.kind` | (进程/网络) | CS / ME / SE |

- **代价与风险**
  - 复杂度:低(纯常量与枚举)。**但价值在于"不造私有名词"**(调研 §5.2 最后一条:
    "分区、调度、时钟、宏步、错误码 —— 能对齐 FMI 就对齐,别造私有词汇")。
  - 性能:零。
  - 受保护文件:**不触碰任何受保护文件**。
  - 风险 1:**只定词不实现**会被质疑"空转" => 必须给出**落地路径**:
    本条的 `abi.py` 就是增量 5 的 `driver.py` 与未来 `subprocess` 后端的**共同词汇层**,
    且必须有一份 `abi.md` 说明每个词对应哪个外部标准的哪一节(本文件已给)。
  - 风险 2:DCPLib 的 PDU 是**字节级协议**;我们不要抄字节布局,只抄**分类法**。
    明确写:SimSpace 的 ABI 是 **JSON over pipe**(与调研 §12.4 "进程 + JSON 协议"一致),
    PDU 六族只用来**给 JSON 消息分类**(`{"pdu": "stc.do_step", ...}`)。

- **最小试点(当天可验)**
  1. 新建 `kernel/tests/cases/test_abi.py`:
     - `abi_families_complete`:六个族非空,且每个族的类型号在 `PDU_TYPES` 里唯一。
     - `abi_states_ordered`:`PartitionState` 的状态顺序可比较(用于断言"不能从 RUNNING 回到 ALIVE")。
     - `abi_optional`:不 import `abi` 的既有内核路径仍能跑通(证明本期零侵入)。
  2. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter abi
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:完全不改任何运行路径 => 基线不变。
  - 需要新 ADR:**ADR-0027「外部后端 ABI 词汇(对齐 DCPLib PDU 六族与 FMI CS)」**,
    把"我们只借分类法,不抄字节布局;JSON over pipe"写死。

---

## 增量 13:扩展点 —— 声明式 IR 之外的注册表(用户能往里加什么)

- **他们的做法**
  - **MuJoCo engine plugin**(文档 https://mujoco.readthedocs.io/en/stable/programming/extension.html):
    * **plugin = 纯逻辑**(一个 `mjpPlugin` 结构:函数 + 静态属性),
      **plugin instance = 运行时状态**,是 `mjOBJ_PLUGIN` 类型的**模型元素**;
      `mjModel.nplugin` 个实例,有名字,可用 `mj_name2id` 查。
    * **两种关系**:`one-to-one`(一个实例只被一个元素引用)与
      `one-to-many`(多个元素共用一个实例 —— 例如"带内部温度计的电机":
      执行器与传感器指向同一实例)。
    * **配置用 key/value**:`<config key="resistance" value="1.0"/>`,
      键值由**插件开发者**在注册时声明给 MuJoCo => **编译期就能对无效值报错**。
    * 状态分两类:**plugin state**(随物理演化的时变量,如温度)与 **plugin data**(编译期加载的只读数据,如神经网络权重)。
    * 能力位域:`mjtPluginCapabilityBit`。
    * 线程安全:plugin instance 是 thread-local。
  - **Genesis**:
    * `genesis/__init__.py:416` `register_external_module(init_fun, destroy_fun)` /
      `:425` `unregister_external_module(...)` —— **生命周期钩子**挂在 `gs.init()` / `gs.destroy()` 上。
    * `genesis/engine/scene.py:634` `add_recorder(data_func, rec_options)`;
      `Recorder` 基类的**五个方法**构成完整生命周期:
      `__init__` / `build()` / `process(data, cur_time)` / `cleanup()` / `reset(envs_idx=None)`
      (文档 `user_guide/developers/extending_genesis.html`:"The scene drives a recorder through five methods,
      so you implement them and never call them yourself")。
    * 扩展点清单:external module / Recorder / 自定义 sensor / viewer plugin。

- **我们的落点**
  - **新增 `kernel/simspace/extensions.py`**:三张注册表
    `LAW_REGISTRY`(律实现,增量 8)、`RECORDER_REGISTRY`(观测量记录器)、`BACKEND_REGISTRY`(后端,增量 11)。
  - `kernel/simspace/ir.py`:**不动**(扩展点不进模型文档;模型文档只**引用**注册表里的 id)。
  - `kernel/simspace/api.py`:**加法**暴露一个只读端点列出已注册扩展。

- **改成什么**
  `kernel/simspace/extensions.py`:

  ```python
  """扩展点注册表。IR 只引用 id,实现住在这里(可跨进程/跨语言加载)。"""

  from dataclasses import dataclass, field
  from typing import Any, Callable, Dict, List, Optional

  @dataclass(frozen=True)
  class Extension:
      id: str
      kind: str                       # "law" | "recorder" | "backend" | "sensor"
      provides: List[str] = field(default_factory=list)   # 能产出的可观测量
      config_schema: Dict[str, Dict[str, Any]] = field(default_factory=dict)
      # config_schema[name] = {"type": "float", "min": 0.0, "max": 1.0, "default": 0.5}
      desc: str = ""

  _REGISTRY: Dict[str, Extension] = {}

  def register(ext: Extension) -> Extension:
      if ext.id in _REGISTRY:
          raise ValueError(f"扩展 id 重复: {ext.id}")
      _REGISTRY[ext.id] = ext
      return ext

  def get(ext_id: str) -> Optional[Extension]:
      return _REGISTRY.get(ext_id)

  def all_by_kind(kind: str) -> List[Extension]:
      return [e for e in _REGISTRY.values() if e.kind == kind]
  ```

  **Recorder 生命周期(抄 Genesis 的五方法,但参数化)**:

  ```python
  class Recorder:
      """观测量记录器。生命周期由 runtime 驱动,实现方不自己调用。"""
      def __init__(self, options: Dict[str, Any], data_func: Callable[[], Any]):
          self.options = options
          self.data_func = data_func
      def build(self) -> None: ...            # 场景构建时调用
      def process(self, data: Any, cur_time: float) -> None: ...
      def cleanup(self) -> None: ...
      def reset(self, envs_idx: Optional[List[int]] = None) -> None: ...
  ```

  **配置校验(抄 MuJoCo 的"注册期声明键值 => 编译期报错")**:
  扩展注册时声明 `config_schema` => 运行时用扩展给的 schema 校验用户配置,
  **非法值在编译期(而非数值上)失败** => 与我们的 L2 `PARAM_OUT_OF_RANGE` 同语义。

  **"one-to-many" 的对应**(MuJoCo 的"电机 + 温度计共用一个实例"):
  => 我们的"律"应当可以被多个关系引用同一实例 => `law.id` 相同 => 实现按 `id` 缓存实例。
  这与增量 8 的"律是库条目"天然一致。

- **代价与风险**
  - 复杂度:低(一张注册表 + 一个基类)。
  - 性能:注册表查表,可忽略。
  - 受保护文件:**不触碰受保护文件**;`api.py` 加一个只读端点。
  - 风险 1:注册表是**进程内全局** => 多模型/多实例会互相污染(ADR-0013 §备选里明确拒绝了"全局单例规则")。
    => **必须按扩展 id 分实例**:同一 `law.id` 在不同模型里是不同实例(实例数据存在 scene 里,不在注册表里)。
  - 风险 2:允许用户注册实现 = 允许"塞任意代码" => 违反可张量化/可静态检查。
    => 扩展只能**注册已有签名的实现**(签名在 `LAW_REGISTRY` 的 `provides` + `config_schema` 里固定),
    且必须能被 `lower.py` 规整化(SoA)=> **本期只允许 in-process 的纯函数扩展**,
    跨进程扩展留给 ADR(与增量 12 的 ABI 对接)。
  - 风险 3:`config_schema` 校验失败要落 L2 且**指名扩展 id 与键名** => 可操作。

- **最小试点(当天可验)**
  1. 新建 `kernel/tests/cases/test_extensions.py`:
     - `extension_register_and_lookup`:注册一个假 recorder => `get("test.rec")` 非空,
       `all_by_kind("recorder")` 含它。
     - `extension_duplicate_rejected`:同 id 注册两次 => `ValueError`。
     - `extension_config_validated`:用 `config_schema` 校验 `{"rate": -1}`(min=0)=> 报错并点名键名。
     - `extension_absent_identical`:不注册任何扩展 => 场景基线逐字段相等。
  2. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter extension
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:注册表为空 => 无扩展被引用 => 基线不变。
  - 需要新 ADR:**ADR-0028「扩展点注册表与实例隔离」**,
    写清"注册表是实现目录、实例数据在 scene、扩展必须可规整化、本期只允许 in-process 纯函数"。

---

## 增量 14:装配期两阶段 —— 先"展开 + 匹配",再"编译";证书带来源

- **他们的做法**
  - **MuJoCo**:`mjCModel::Compile(const mjVFS*, mjModel**)`(`src/user/user_model.cc:5771`)
    与 `mjCModel::CompileTree(...)`(`:6236`)—— **XML(spec) -> mjModel(compiled) 是两个明确阶段**;
    编译期才做:命名空间、defaults 合并(`spec.childclass = &classname`,`user_objects.cc:2289`)、
    附着子树复制(`user_objects.cc:3519+`)、资产与引用元素复制。
    => **"IR -> scene" 的编译期是一个有明确边界的阶段**,不是散落在各处。
  - **OpenSim**:`Component::finalizeConnections(root)`(`OpenSim/Common/Component.cpp:320-360`)
    = **装配前的拓扑处理阶段**:遍历 socket/input 表逐个 `finalizeConnection(root)`,
    出错抛带路径的异常(`Component.cpp:334-337`:"Failed to connect Socket '...' of type ...
    (details: ...)");`Socket<C>::finalizeConnection`(`Component.h:4425-4470`)还会检查
    "**两端是否同一个 root**"——跨根连接直接报错。
  - **Modelica**:`extends` / `redeclare` 的**合并规则**是纯语法重写
    (`chapters/inheritance.tex:416`:"This merged modifier can be described as a purely syntactic rewriting
    to an equivalent modifier")—— 唯一例外是"没有约束类型的 replaceable redeclaration"(`:472`),
    那需要真的做类型推导 => **"哪些情况不能纯语法处理"必须显式标出来**。
  - ⚠️ 再次提醒:**OpenSim 的 `Presolve` 在当前 opensim-core 已不存在**(见增量 2 的核查记录)。

- **我们的落点**
  - **新增 `kernel/simspace/assemble.py`**:把增量 3(库展开)、增量 4(类合并)、
    增量 9(quantity 匹配)收进**一个装配阶段**。
  - `kernel/simspace/run.py`:`plan_document()`(`run.py:24`)与 `run_document()`(`run.py:66`)
    的流程改为:
    ```
    load_model -> assemble.assemble(model) -> verify(model) -> select -> lower -> engine
    ```
    (`assemble` 产出的仍是**普通 Model**,下游完全不知道它被展开过 —— 除了 `provenance`。)
  - `kernel/simspace/certificate.py`:`Certificate` 新增 `provenance` 字段(可选):
    实体/关系 -> 来源链。

- **改成什么**
  `kernel/simspace/assemble.py`(新文件)的形状:

  ```python
  """装配阶段:把"引用"变成"实体"。

  顺序(不可调换):
    1. expand_library   —— 展开 uses(宏展开 + prefix 命名空间 + 参数求值)
    2. apply_defaults   —— 合并 defaults/class
    3. match_quantities —— 连接集 quantity 检查(诊断在此产出,不改模型)
  不变式:装配后模型与"手写等价模型"在 lower() 视角下完全一致。
  """

  @dataclass
  class AssemblyResult:
      model: Model
      provenance: Dict[str, str] = field(default_factory=dict)   # entity/relation id -> 来源串
      diagnostics: List[dict] = field(default_factory=list)

  def assemble(model: Model) -> AssemblyResult:
      ...
  ```

  证书里的来源链形状:

  ```json
  "provenance": {
    "knee_gear/gear": "lib.gear_stage@v2 (uses[0], variant=lumped) -> gearAB",
    "gearAB": "handwritten"
  }
  ```

  **不可交换的顺序(写进 docstring)**:必须先展开、后合并 defaults —— 因为库条目内部也可能带 `class`。
  必须先合并、后校验 quantity —— 因为 quantity 来自 `ports`,而 `ports` 可能来自 defaults。

- **代价与风险**
  - 复杂度:中(把已分散的三件事收拢到一个阶段,主要是编排)。
  - 性能:一次性。
  - 受保护文件:**触碰** `run.py`(+2 行调用)。
    `ir.py` / `registry.py` / `lower.py` / `engine.py` / `verify.py` **都不动**。
  - 风险 1:装配阶段**改变了实体的 id 集合** => `verify.py` 的 `DANGLING_REFERENCE` 等检查
    必须在**装配之后**跑(否则库内实体被误判为悬空)=> 顺序:`assemble -> verify`。
    ⚠️ 这会改变 `plan_document` 的现有流程顺序 => **必须验证既有负例仍然命中同样的错误码**。
  - 风险 2:来源追踪字符串会成为基线的一部分 => 若未来改格式,基线 diff 会抖。
    => 建议**来源不进证书**,先只进 `plan` 输出的 `notes`;等稳定后再进证书。
  - 风险 3:"装配后 == 手写等价"这条不变式需要**一个对照用例**(见试点)。

- **最小试点(当天可验)**
  1. 新建 `kernel/tests/cases/test_assemble.py`:
     - `assemble_expanded_equals_handwritten`:把增量 3 的 `library`+`uses` 展开后,
       与"手写等价实体+关系"的模型,分别 `lower()`,断言 `spec` **逐字段相等**。
     - `assemble_order_matters`:库条目内部带 `"class": "heavy"` => 断言合并生效
       (证明顺序是"先展开后合并")。
     - `assemble_negative_still_fails`:**重跑既有负例**:
       `negative_L1_dangling_reference` 仍命中 `L1:DANGLING_REFERENCE`
       => 证明装配阶段没有削弱既有检查。
     - `assemble_provenance_present`:`plan_document` 的结果里能找到 `knee_gear/gear` 的来源串。
  2. 跑:
     ```bash
     cd /data/wyc/for_docker/simspace/kernel
     python3 -m simspace.cli selftest --filter assemble
     python3 -m simspace.cli selftest --filter negative   # 22 个负例仍全绿(关键!)
     python3 -m simspace.cli selftest                     # 43 个用例全绿
     ```

- **不变量/基线影响**
  - **默认关闭时逐位一致**:无 `library`/`uses`/`defaults` => 装配阶段空转 => 基线不变。
  - 需要新 ADR:**ADR-0019**(与增量 3 共用)"展开发生在 verify 之前"这条顺序要写死,
    否则以后有人在 verify 里加库相关检查会踩坑。

---

## ① 按落地成本排序的 10 条

排序依据:**改动量 x 依赖关系 x 风险**。A 组(1-3 天)-> B 组(1 周)-> C 组(2 周+)。

| # | 增量 | 成本 | 依赖 | 风险 | 备注 |
|---|---|---|---|---|---|
| 1 | **增量 1** `space.rules` | ★☆☆ 0.5 天 | 无 | 极低 | 纯新段 + 枚举校验;立刻能支持"无摩擦对照" |
| 2 | **增量 11** 能力清单 | ★☆☆ 0.5 天 | 无 | 极低 | 一张表 + 集合差;防"后端加了能力表没改" |
| 3 | **增量 4** `defaults` + `class` | ★☆☆ 1 天 | 增量 14 的装配框架(可先独立做) | 低 | dict 合并;补上"参数组替换"缺口 |
| 4 | **增量 9** quantity + 匹配规则 | ★★☆ 1-2 天 | 无 | 低 | 纯查表;堵住"力矩接到能量"这个今天查不出的洞 |
| 5 | **增量 10** FMI BaseUnit 导出 | ★★☆ 1-2 天 | 无 | 低 | 两个纯函数;不自动换算 |
| 6 | **增量 13** 扩展点注册表 | ★★☆ 2 天 | 无(律注册表与增量 8 合并做) | 中 | 隔离规则要一次写对 |
| 7 | **增量 2** `containment` 装配树 | ★★★ 3-5 天 | 增量 14 | 中 | 先只做 `rigid`/`free`;`compliant` 下一轮 |
| 8 | **增量 12** ABI 词汇 | ★★☆ 1 天(但要写文档) | 无 | 低 | 零侵入;价值在"不造私有名词" |
| 9 | **增量 3** `library` + `uses` | ★★★ 5 天 | 增量 14 | 中 | 库条目格式一旦发布就难改 => 值得多花时间设计 |
| 10 | **增量 7** 收敛判据 + 失败回传 | ★★★★ 1-2 周 | 增量 5 | 中高 | 证书语义变更要配 ADR |

**再往后(本轮不排期)**:
增量 14(装配两阶段,其实是 3/4/9 的公共底座,应在它们**之前**落地)、
增量 8(开放状态通道,ADR-0013 的落地)、
增量 5 + 6(分区耦合与多速率,ADR-0011/0021/0023 的落地,工程量最大)。

> **建议的落地顺序**(与上表的"成本序"不同,这是"依赖序"):
> **14 -> 4 -> 3 -> 1 -> 11 -> 9 -> 10 -> 13 -> 2 -> 12 -> 7 -> 5 -> 6 -> 8**
> (装配阶段先行,否则 3/4/9 各自造轮子;5/6 放最后,因为它们依赖 1/2/7 的词汇都定稿。)

---

## ② 与已有 ADR 冲突 / 需要新 ADR 的清单

### 2.1 需要新 ADR(共 12 条)

| ADR | 标题 | 触发的增量 | 为什么必须单独立 ADR |
|---|---|---|---|
| **ADR-0017** | 规则集与法则枚举封闭 | 1 | "laws 是封闭枚举"是新的不变量,一旦允许 `custom:<任意 id>` 就会退化成脚本 |
| **ADR-0018** | 装配树的形状与展开时机 | 2 | 单亲树、`compliant` 本期不展开 —— 两条限制必须写死,否则后端行为不可预测 |
| **ADR-0019** | 零件库条目格式与展开时机 | 3、14 | 库条目一旦发布就难改:id 带版本、参数可张量化、展开在 verify 之前 |
| **ADR-0020** | 类与参数模板:三种替换粒度的边界 | 4 | `impl_pref`(换实现)/ `variant`(换零件)/ `class`(换参数组)必须分清,否则三处都能改参数 |
| **ADR-0021** | 分区与耦合清单 | 5 | 方案家族名、宏步、交换量绑定在关系上、复用关系端口不引入新量纲 |
| **ADR-0022** | 隐式耦合本期不实现(显式先行) | 5、7 | 调研 §5.2 已判定"隐式收益窄";不做全局线性求解 |
| **ADR-0023** | 多速率:两层时间与子步交换 | 6 | 明确"只做两层、`rate` 为整数倍率"—— 避免以后误以为漏做了 mosaik 的 tiered time |
| **ADR-0024** | 收敛判据、残差证据与部分结果语义 | 7 | **"部分结果不出 PASS 证书"** 这条直接决定 Agent 会不会被误导 |
| **ADR-0025** | 开放状态通道与律注册表 | 8 | ADR-0013 的落地;通道必须有量纲、律的 `impl` 封闭枚举、慢通道按宏步积分 |
| **ADR-0026** | 端口 quantity 与连接集匹配规则 | 9、10 | quantity 是实例级、词表全局、只在连接集内比对;与量纲检查互补不重叠 |
| **ADR-0027** | 外部后端 ABI 词汇 | 12 | 只借 DCPLib 分类法不抄字节布局;JSON over pipe |
| **ADR-0028** | 扩展点注册表与实例隔离 | 13 | 注册表是实现目录、实例数据在 scene、全局单例被 ADR-0013 明确拒绝 |
| **ADR-0029** | IR 顶层段字段名对齐(`DESIGN.md` §14 vs 本文件 §0.4) | 1–9 | `channels` / `port` / `library` / `coupling` 四处字段名有出入;两边同时存在时必须有一份裁决,否则实现会各写各的 |

### 2.2 与已有 ADR **不冲突**但需要补注的(建议在原 ADR 上加一行"实现落点")

| 已有 ADR | 需要补注的内容 | 关联增量 |
|---|---|---|
| ADR-0002(不加关系类型) | `containment` / `partitions` / `uses` 都是"第二种边",**不参与实现晶格**;`rules.laws` 是全局法则不是关系类型 | 1、2、3、5 |
| ADR-0011(词汇/库/链接器三分) | 落地顺序:库 = `library`+`uses`;链接器 = `partitions`+`coupling`+`abi.py`;能力清单分**关系级**(`Impl.capabilities`)与**后端级**(`BACKEND_MANIFESTS`)两级 | 3、5、11、12 |
| ADR-0012(基元与定律) | `entity.channels` = S1 扩展;`laws` 段 = E/C 的签名载体;慢通道按宏步积分 = "退化就是一个慢分区" | 8 |
| ADR-0013(开放状态 + 律一等公民) | 律注册表落地在 `extensions.py`;`open_world` 三态(`neutral`/`error`/`skip`)必须在 L2 有对应诊断 | 8、13 |

### 2.3 明确**不冲突**的三条(常被误以为冲突)

| 容易误以为冲突的点 | 为什么不冲突 |
|---|---|
| "`partitions` 把模型切开了,是不是违反'IR 是真源'?" | 不违反。分区是**执行拓扑**,IR 仍是真源;ADR-0012 §4 的"每个宏步重新 lowering"正需要分区边界。 |
| "`defaults` 让参数可以继承,是不是又回到模块目录?" | 不违反。ADR-0002 禁止的是**新增关系类型**;`defaults` 只是参数模板,不引入新类型,且扁平表不支持继承。 |
| "引入 `coupling` 是不是自己造了一套耦合格式?" | 不违反。方案家族名、宏步、收敛判据、`suffices`/`strict` 全部对齐 preCICE;交换量复用关系端口(ADR-0011 已定),不引入新量纲语义。 |

