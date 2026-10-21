# 设计增量规格:判定与证据层(证书 / 观测量 / 回归基线 / 工具链)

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

> **性质**:本文件不是调研报告,是**可直接执行的设计增量规格**。每一条增量都能变成一个工单。
> **方向**:判定与证据层 —— 证书 / 观测量 / 回归基线 / 工具链。
> **产出日期**:2026-10-20
> **读者**:本领域非专家(物理引擎、编译器、测试工程都不熟)。所有术语第一次出现时用一句话解释。
>
> **不重复**:`docs/research/survey-2026-10-similar-systems.md` 已经写过的"谁解决了什么、我们缺什么"一律不重写。
> 本文只回答"**别人的具体实现长什么样 → 我们代码的哪个函数要改成什么形状**"。
> **不改**:`docs/DESIGN.md` / `docs/BASELINE.md` / `docs/adr/*` / `kernel/**` 本次一律不动。

---

## 0. 术语速查(第一次出现的地方也会再解释一次)

| 术语 | 一句话解释 |
|---|---|
| **证书 (certificate)** | 我们系统对"某个谓词成立与否"的裁决记录,含数值、阈值、裕度、见证点、证据文件、归因。落在 `kernel/simspace/certificate.py` 的 `Certificate`。 |
| **谓词 (predicate)** | 用户/Agent 提的一个可判定的命题,例如"末端误差 < 10 mm"。落在 `query.predicates[]`。 |
| **可观测量 (observable)** | 从仿真轨迹里算出来的标量,例如 `reach_error`、`applied_torque`。落在 `kernel/simspace/probes.py` 的 `compute()`。 |
| **见证点 (witness)** | 失败发生的那一刻(时刻 + 当时的状态),让 Agent 知道"在哪失败"。 |
| **容差带 (tolerance band)** | 判定时允许的数值误差区间;落在带内就不该报"通过"。 |
| **档位 (tier)** | 实现保真度的档级(0=解析、1=准静态、2=动力学、3=多物理)。⚠️ ADR-0016 已定:我们不承诺"误差已知",只承诺"档位 + 档间差异可查"。 |
| **L1/L2/L3** | 我们分层静态检查的三层:L1=结构、L2=接口/量纲、L3=静态物理可行性。见 `kernel/simspace/verify.py`。 |
| **trace(轨迹包)** | robowright 把一次运行的全部可回放信息打成的一个 zip。 |
| **codegen(用例生成)** | robowright 从 trace 反向生成一个可重跑的 pytest 回归用例。 |
| **recipe(JSON 配方)** | newton-cli 用的"JSON 即模型":一个 JSON 文件描述场景,CLI 照着执行。 |
| **schema(信封)** | newton-cli 固定的 JSON 外壳:`{"schema":"newton-cli/v1","data":...}`。 |
| **kind(观测种类)** | Newton 用来标识"这类可观测量"的字符串常量,例如 `body_qdd`、`contact_f`。 |
| **frequency(索引域)** | Newton 里指"这个数组按什么下标排":按刚体?按关节自由度?按接触行? |
| **quantity(物理量)** | 比量纲更细的物理类别:功(J)与力矩(N·m)**量纲相同但物理量不同**。 |
| **balance(平衡性)** | 一个模型里"未知数个数"与"方程个数"是否相等;不等就是欠定/超定。 |
| **结构奇异 (structurally singular)** | 方程组在结构上就解不出来(不是数值发散,是行列式恒为零)。 |

## 0.1 证据是怎么拿到的(便于复核)

| 项目 | 取证方式 | 复核锚点 |
|---|---|---|
| robowright | `git clone --depth 1` 到 `/tmp/robowright` | commit `e99d866`(2026-10-20),分支 `main`,Apache-2.0 |
| newton-cli | `git clone --depth 1` 到 `/tmp/newton-cli` | commit `8186eadd`,分支 `master`,MIT |
| Newton Solver Observables | 官方文档站 | https://newton-physics.github.io/newton/stable/concepts/solver_observables.html (Newton 1.7.0) |
| Modelica-Compliance | `git clone --depth 1` 到 `/tmp/mcompliance` | commit `9734eb10`,分支 `master`,BSD-3 |
| OpenModelica | `raw.githubusercontent.com` 拉 `OMCompiler/Compiler/Util/Error.mo` 等 | 分支 `master`,AGPL-3.0/OSMC-PL |
| fmi-cross-check | `git clone --depth 1` 到 `/tmp/fmicc` | commit `55c6704b`(2022-02-10,**仓库已归档**),分支 `master` |
| ModelicaSpecification | `git clone --depth 1` 到 `/tmp/modelspec` | commit `9a4c0f6c`(2026-10-19),分支 `master` |
| ModelicaStandardLibrary | `raw.githubusercontent.com` 拉单个 `.mo` | 分支 `master` |

下文所有 `文件:行号` 都指上面这些仓库的对应文件;URL 均可直接点击。

---

# 第一组:判定与证书语义

### 增量 1:证书给每个量带"容差带",并新增 `INDETERMINATE` 判定态

**为什么对我们有用**:ADR-0014 已经定了"证书必须声明不确定性",但把"具体形态"留空了。现在我们的证书给的是**一个点值**(`value`),Agent 无从判断这个值离阈值到底有多近、是不是在数值噪声范围内。基线里其实**已经有**每观测量一条容差(`kernel/tests/baseline/robot_arm.json` 里每个 observable 都带 `abs_tol`/`rel_tol`),但**证书里一条都没有** —— 也就是说"我们知道容差,却没有告诉 Agent"。这条增量把基线里已有的容差搬到证书里,并补上"落在容差带内 ⇒ 不得报 PASS"的判定。

- **他们的做法**:
  - robowright 对**不同物理量用不同容差**:物体位置 `tol=0.01` m、关节角 `joint_tol=0.05` rad,写在同一个快照断言里 —— `src/robowright/expect.py:346`(`to_match_state_snapshot`),比对函数 `src/robowright/snapshots.py:201`(`compare_state(actual, expected, tol, joint_tol)`)返回**逐条差异列表**而不是一个布尔。
  - FMI Cross-Check:容差带由**参考解的生产方**在 `{Model}_ref.opt` 里声明(`RelTol, 0.0001` / `AbsTol, 2` / `StepSize` / `OutputIntervalLength`),消费方按这条带自动比对 —— https://github.com/modelica/fmi-cross-check/blob/master/FMI-CROSS-CHECK-RULES.md §9.1.4("Files to submit")。
  - OpenModelica 的错误消息目录里,平衡性失败也是**计数 + 数字**而非散文:"Too few equations, under-determined system. The model has %s equation(s) and %s variable(s)." —— `OMCompiler/Compiler/Util/Error.mo:143`(`UNDERDET_EQN_SYSTEM`)。
- **我们的落点**:
  - `kernel/simspace/certificate.py` 的 `Certificate`(加 `accuracy` 字段)与 `Term`/`margin_of()`;
  - `kernel/simspace/run.py` 的 `_certificates()`(判定分支);
  - `kernel/simspace/cli.py:74`、`kernel/simspace/run.py:158` 两处 `all(c["verdict"] == "PASS")`。
- **改成什么**:
  1. `Certificate` 新增字段(带默认值,不破坏既有构造):
     ```json
     "accuracy": {
       "reach_error":   {"abs_tol": 0.001, "rel_tol": 0.0,  "source": "solver_tolerance",
                         "band": [0.000906, 0.001906]},
       "applied_torque":{"abs_tol": 0.05,  "rel_tol": 0.01, "source": "replay_spread",
                         "band": [13.86, 13.96]}
     }
     ```
     `source` 枚举固定为 `solver_tolerance | replay_spread | tier_difference | default`(最后一项 = 兜底,必须写明是兜底)。
  2. 新增判定态 `INDETERMINATE`(证书 `verdict` 字段取值集合从 `{PASS,FAIL,UNKNOWN,ERROR}` 扩为 `{PASS,FAIL,UNKNOWN,INDETERMINATE,ERROR}`)。
  3. `run.py::_certificates()` 判定伪代码:
     ```python
     band = (c.accuracy or {}).get(primary)
     if verdict is None:            c.verdict = UNKNOWN          # 量没算出来
     elif band and not (band["band"][0] <= value <= band["band"][1]):
                                   c.verdict = INDETERMINATE   # 落在容差带内,不得报 PASS
     else:                          c.verdict = PASS if verdict else FAIL
     ```
  4. `UNKNOWN` 与 `INDETERMINATE` 的区分写进 `docs/DESIGN.md`:`UNKNOWN` = 该实现集算不出这个量;`INDETERMINATE` = 算出来了但落在不确定带内。
- **代价与风险**:
  - 证书 schema 变 + `verdict` 值域扩大 ⇒ 所有判 `verdict == "PASS"` 的地方要改成"不是 FAIL/UNKNOWN/INDETERMINATE 就算通过",共 2 处(`run.py:158`、`cli.py:74`)。
  - **真风险**:容差来源一旦没有可执行的估计方法,就会退化成拍脑袋的常数 —— 这正是 ADR-0014 §后果 里点名的。**因此本增量必须先只支持 `source="default"`,并要求 `default` 值的来源在 `docs/BASELINE.md` 里逐条登记**;`replay_spread`(重放 N 次的散布)留到增量 5 的 replay 命令落地后再开。
  - 性能:零开销(纯后处理)。
- **最小试点**(当天可做):
  1. 在 `kernel/simspace/certificate.py` 给 `Certificate` 加 `accuracy: Dict[str, Dict[str, Any]] = field(default_factory=dict)`,并在 `to_json()` 里输出。
  2. 在 `kernel/simspace/run.py` 的 `_certificates()` 里加上面那段伪代码(先只认 `accuracy` 里已有的条目)。
  3. 新建 `kernel/tests/cases/test_certificate.py` 里加一条用例 `certificate_indeterminate_within_band`:
     - 跑 `examples/robot_arm.json`,拿到 `reach_ok` 证书;
     - 手工把 `cert["accuracy"]["reach_error"] = {"abs_tol": 0.01, "rel_tol": 0.0, "source": "default", "band": [0.0, 0.01]}` 注进去,重新求值 → 断言 `verdict == "INDETERMINATE"`。
     - 再断言一个 `accuracy` 缺失时 `verdict` 仍是 `PASS`(不回归)。
  4. 跑 `python3 -m simspace.cli selftest --filter certificate`。
- **不变量/基线影响**:
  - **不改既有语义**(默认 `accuracy` 为空 ⇒ 判定路径与今天逐位相同)。
  - **需要新 ADR**:`verdict` 值域变化属"证书 schema 变更"。ADR-0014 §决策 2 已经授权"引入一个新的判定状态",本增量是它的落地,因此**不与 ADR-0014 冲突**,但需要 **ADR-0017(证书容差带与 INDETERMINATE 判定态)** 记录形态;同时必须更新 `docs/BASELINE.md` §1 的"结论"列说明(取值域变大)。
  - 不涉及 `kernel/simspace/ir.py`/`registry.py`/`lower.py`/`engine.py`/`verify.py` 的 sha256 保护(docs/BASELINE.md §6.2),因为改动只在 `certificate.py`/`run.py`/`cli.py`。

---

### 增量 2:谓词从"单点比较"升级为"带时间窗口的不变量"

**为什么对我们有用**:我们今天对"全过程"的处理只有一个动作 —— 取全程最坏值(`joint_margin` = 全程最小裕度)。这导致两件坏事:(a) 一次瞬态越限被判成失败(见 `docs/DESIGN.md` §12.3 第 5 条);(b) 想知道"最终有没有稳下来"做不到,`docs/BASELINE.md` §4 把它记成了已知缺口 `joint_margin_final`。robowright 用**三个正交的模式**(`eventually` / `always` / `hold`)把这件事做成了语言的一部分,而且 `hold` 的语义("成立必须**连续保持** hold 秒")正好就是我们缺的那一维。

- **他们的做法**:
  - robowright 的核心洞见写在 `src/robowright/expect.py:1-11` 的模块 docstring 里:"A physical condition is rarely true the instant you check it - the cube is still settling, the arm is still slowing down."
  - `_run()`(`src/robowright/expect.py:91`)是统一的重试引擎:每个控制步重查谓词 → 成立后还要**连续保持 `hold` 秒** → 超时则抛 `ExpectationError`,消息里带**最后一次观测到的状态**(`last["detail"]`)。
  - `run_until()`(`src/robowright/world.py:205`)的边界语义:谓词在**第一步之前**先查一次(已经成立不花仿真时间);`hold` 期间一旦不成立,`held_since` 被清零重新计时。
  - `expect(x).always.to_...`(`src/robowright/expect.py:73`)把条件注册为**不变量**,之后每步都查,第一次不成立抛 `InvariantViolation` 并报出违规时刻 `t`(`src/robowright/world.py:226` `add_invariant`)。
  - `to_be_at_rest(lin_tol=0.01, ang_tol=0.1, hold=None)`(`src/robowright/expect.py:400`)是"静止"的定义:**线速度 < lin_tol 且角速度 < ang_tol,持续 hold 秒**;`hold` 默认 0.1 s。
- **我们的落点**:
  - `kernel/simspace/certificate.py` 的 `parse_assertion()` / `Term`(加模式解析);
  - `kernel/simspace/probes.py` 的 `compute()`(加"窗口"语义下的观测量);
  - `kernel/simspace/run.py` 的 `_certificates()`(按模式选观测量、填 `window`/`violations`);
  - `examples/*.json` 的 `query.predicates[]`(新增可选字段,不改任何现有谓词)。
- **改成什么**:
  1. 谓词 JSON 新增**三个可选字段**(缺省即今天的行为):
     ```json
     {"id": "joint_ok", "expr": "joint_margin > 0", "mode": "final"}
     {"id": "grasp_ok", "expr": "grasp_hold > 0.5", "mode": "always", "window": [0.0, 6.0]}
     {"id": "reach_ok", "expr": "reach_error < 0.01", "mode": "eventually", "hold_s": 0.05}
     ```
     - `mode` ∈ `eventually`(默认,兼容今天)| `always` | `final`;
     - `window`: `[t_from, t_to]`,默认整个仿真区间;
     - `hold_s`: 连续保持时长,默认 0。
  2. 探针侧新增可观测量(**按需计算**,只在有谓词声明对应模式时才算,避免默认开销):
     - `{metric}_violations` : int —— 窗口内不满足的**帧数**;
     - `{metric}_violations_at` : list —— 不满足的帧的 `[{t, value}]`;
     - `{metric}_last` : float —— 窗口末帧的值;
     - `{metric}_hold_frames` : int —— 最长连续成立帧数。
  3. 证书新增:
     ```json
     "window": {"from": 0.0, "to": 2.0, "mode": "final", "hold_s": 0.0},
     "violations": [{"t": 0.12, "value": -0.003}],
     "violation_count": 1
     ```
  4. `mode=final` 的实现**直接消掉 `docs/BASELINE.md` §4 的已知缺口** `joint_margin_final`:它就是 `joint_margin` 的"取窗口末帧"版本。
- **代价与风险**:
  - **默认行为零变化**:`mode` 缺省 = `eventually`,而今天的 `reach_error` 取的是**全程最小值**(`probes.py:154` `best = min`),严格说今天的语义是 `always` 而不是 `eventually`。
    ⇒ **这是一个真实的语义分歧,必须显式处理**:要么 (a) 保持默认 = 今天的"全程最小"(即默认其实是 `always`),要么 (b) 改成 `eventually` 并更新 6 份基线。
    **建议 (a)**:默认 `mode` 保持"全程最坏"以维持基线,只在谓词**显式**写 `mode` 时改变取法。这样本增量是纯加法。
  - `always` 模式会把"瞬态越限"变成失败(与今天一致),但 `final` 模式会**放宽**判定 ⇒ Agent 可能用一个更宽松的谓词骗自己。缓解:证书必须同时给出 `violation_count`,即"全程有没有越限"仍然可见(呼应 ADR-0008"信息不许被抹掉")。
  - 性能:窗口模式下探针要多扫一遍帧,`record_every` 已把帧数压到 ~300,开销可忽略。
- **最小试点**(当天可做):
  1. `kernel/simspace/probes.py`:加一个函数 `_window_observables(frames, metric, mode, window)`,对 `joint_margin` 返回 `{metric}_last` 与 `{metric}_violations`;**只在谓词声明了 mode 时调用**。
  2. `kernel/simspace/certificate.py`:`parse_assertion()` 多解析一个可选 `mode`;`run.py::_certificates()` 在 mode=`final` 时把 `value` 换成 `{metric}_last`。
  3. 新建 `kernel/tests/cases/test_conclusions.py` 里加 `conclusion_final_vs_worst_margin`:
     - 跑 `examples/robot_arm.json`,断言 `joint_margin_final >= joint_margin`(最终值不会比全程最小更差);
     - 断言不写 `mode` 时 `cert["value"]` 仍等于 `joint_margin`(不回归)。
  4. 跑 `python3 -m simspace.cli selftest --filter conclusion`。
- **不变量/基线影响**:
  - **不改既有语义**(默认取法不动 ⇒ 6 份基线快照逐位不变)。
  - **不需要动 `ir.py`**:`Predicate.raw`(`kernel/simspace/ir.py:96`)已经保留了整个谓词字典,`mode`/`window`/`hold_s` 可以直接从 `pred.raw` 读 ⇒ `docs/BASELINE.md` §6.2 的 sha256 保护不破。
  - **需要新 ADR**:`mode`/`window`/`hold_s` 是**模型文档的新字段** ⇒ 属于 IR 语义扩展,需要 **ADR-0018(谓词的时间窗口与不变量语义)**,并在 `docs/BASELINE.md` §4 把 `joint_margin_final` 从"已知缺口"改成"由 ADR-0018 覆盖,待实现"。

---

### 增量 3:证书的 `assumptions` 从自由字符串升级为"模型变更账本"

**为什么对我们有用**:这是本文里**收益最大**的一条。我们的证书里 `assumptions` 现在是 `run.py::_assumptions()` 拼出来的一串字符串(`"mu=0.35"`、`"quasistatic_init"`、`"engine_builtin:0+"`),而我们**最严重的一个已知问题恰恰不在里面**:`docs/DESIGN.md` §12.3 第 4 条说,执行器增益自动标定用的"等效惯量 I"对链式机构**偏小约两个数量级**,导致默认增益过硬、数值发散。现在我们靠"让用户覆盖增益"绕开 —— 但**证书里对此只字未提**,Agent 拿到一份 PASS 证书时,完全不知道"这个 PASS 是在一组我们自己知道偏硬的增益下得到的"。robowright 把这类事情叫 **model change**,并且给它分了四类,专门区分"事实"和"猜测"。

- **他们的做法**:
  - robowright `src/robowright/fidelity.py`:
    - `KINDS = ("sourced", "repair", "interface", "adjusted")`(`fidelity.py:39`)—— 四类:
      - `sourced`:机器人厂商规格书里有、但模型文件漏掉/写错的值(带 `source` 文档出处);
      - `repair`:不修就根本跑不起来的缺陷;
      - `interface`:为了能用统一接口驱动而做的转换(由一条对所有机器人一致的规则决定);
      - `adjusted`:**"robowright 自己选的,因为没有它测试就失败"** —— 原文:"Each is a guess about the real robot, not a fact about it."
    - `Change` 记录(`fidelity.py:47`):`kind` / `what`(短名) / `detail`(带数字的细节) / `source`(出处) / `engine`。
    - `MODES = ("published", "adjusted")`(`fidelity.py:38`):`published` 模式只应用前三类(厂商事实),`adjusted` 才应用"猜测类"。**默认是 `published`** —— 即"默认不做我们自己的调参"。
    - 每次 world 都会记 `world.model_changes`,并写进 trace、HTML 报告、`robowright info --robot`。
  - 对照:Modelica 的 `uses(...)` / `version` / `revisionId` 顶层注解(`chapters/annotations.tex:2078-2088`)是同一思路的另一个面 —— **"我用了谁、什么版本、什么提交"必须可查**。
- **我们的落点**:
  - `kernel/simspace/certificate.py` 的 `Certificate.assumptions`(`List[str]` → 结构化);
  - `kernel/simspace/run.py` 的 `_assumptions()`(生成器);
  - `kernel/simspace/lower.py` 的自动增益标定(目前把 `kp = 0.2I/dt²` 静默写进 scene,**没有留痕**)。
- **改成什么**:
  1. `assumptions` 的元素类型从 `str` 变成 `dict`(**保留旧字符串读法**:`to_json()` 输出 `assumptions` 为对象数组,同时新增 `assumptions_text` 输出等价的旧格式字符串,让旧 Agent 不炸):
     ```json
     "assumptions": [
       {"kind": "model_change", "what": "motor_gain_autotune",
        "detail": "m1: kp=142.857 kd=18.0 ki=21.43 (I=0.00286 kg·m², 用两端实体 ixx 并联等效)",
        "source": "lower.py:auto_tune", "confidence": "guess"},
       {"kind": "solver_setting", "what": "dt", "detail": "0.002 s", "source": "run.options"},
       {"kind": "physical_assumption", "what": "quasistatic_init", "detail": "初始速度视为准静态", "source": "builtin"}
     ],
     "assumptions_text": ["mu=0.35", "quasistatic_init", "engine_builtin:0+"]
     ```
  2. `kind` 固定四类,对齐 robowright:
     - `model_change` —— 我们对模型做的改动(增益标定、默认接触刚度、量纲兜底);
     - `solver_setting` —— 步长、采样率、迭代次数、种子;
     - `physical_assumption` —— 建模前提(准静态、不可拉伸、μ 恒定);
     - `source_fact` —— 来自用户/规格书的事实(与 `model_change` 区分开,对应 robowright 的 `sourced`)。
  3. **关键动作:让 `lower.py` 留痕**。自动增益标定改成:
     ```python
     # lower.py:自动标定之后
     provenance.append({
         "kind": "model_change", "what": "motor_gain_autotune",
         "detail": f"{motor_id}: kp={kp:.4g} kd={kd:.4g} ki={ki:.4g} (I={I:.6g} kg·m²)",
         "source": "lower.py:auto_tune", "confidence": "guess",
     })
     ```
     `lower()` 的返回值多带一个 `provenance: List[dict]`,由 `run.py` 透传到每张证书的 `assumptions`。
  4. `confidence` ∈ `fact | guess` —— `guess` 的条目在 `summary.md` 里单独起一节(呼应 robowright `published`/`adjusted` 两种模式:我们默认**不隐藏** `guess`,但要显式标出来)。
- **代价与风险**:
  - 证书 schema 变(`assumptions` 元素类型变)。缓解:同时输出 `assumptions_text`,旧消费方不受影响;`kernel/tests/harness.py` 的 `Ctx.certificate()` 只断言 `assumptions` 存在且非空(`harness.py:94-95`),不检查元素类型 ⇒ 用例不会红。
  - `lower.py` 在 `docs/BASELINE.md` §6.2 的**受保护文件**列表里(不允许改语义)⇒ 加 `provenance` 是**加法**但仍触碰该文件,需要 ADR 明确"只加字段,不改既有数值",并更新 sha256。
  - 风险:如果 `guess` 类条目太多,Agent 会被淹没。robowright 的做法是给每类**排序**(`fidelity.py` 的 `summary()` 按 `KINDS` 顺序分组)⇒ 我们也按 `kind` 分组输出,并在 `summary.md` 里 `guess` 单独一节。
  - 性能:零(只是记字符串)。
- **最小试点**(当天可做):
  1. `kernel/simspace/certificate.py`:`assumptions` 元素改成 dict;`to_json()` 同时输出 `assumptions_text`。
  2. `kernel/simspace/run.py::_assumptions()`:第一版只产出 `solver_setting` 与 `physical_assumption` 两类(不碰 `lower.py`)。
  3. 新建 `kernel/tests/cases/test_certificate.py` 加 `certificate_assumptions_are_structured`:断言 `cert["assumptions"]` 是对象数组、每项有 `kind`/`what`/`detail`,且 `cert["assumptions_text"]` 仍是非空字符串数组。
  4. 跑 `python3 -m simspace.cli selftest --filter certificate`。
  5. **(第二步,同一天可做)**:`lower.py` 的自动增益处加一行 `provenance.append(...)`,`examples/robot_arm_dynamic.json` 的证书里就能看到 `motor_gain_autotune` 这一条。
- **不变量/基线影响**:
  - **不改既有判定语义**(只增字段,不改 `value`/`verdict`)。
  - **需要新 ADR**:`assumptions` 元素类型变更 + `lower.py` 触碰受保护文件 ⇒ **ADR-0019(假设 = 模型变更账本)**。
  - 与 **ADR-0003**(证书三要素)不冲突:`assumptions` 字段仍在,只是从"字符串列表"变成"结构化记录";需要在 ADR-0019 里写明"三要素的语义不变,只是 assumptions 由散文变结构"。
  - 与 **ADR-0016**(证书对齐 NASA-STD-7009B)**一致**:NASA-STD-7009B 把 "Input Pedigree" 对应到 assumptions,把 "Data Pedigree" 对应到 provenance ⇒ 本增量正好补上 ADR-0014 §决策 3 要求但至今未实现的 provenance。

---

### 增量 4:判定函数统一返回一条 `Judgement` 记录(含"最后观测状态")

**为什么对我们有用**:ADR-0015 §2 定了"可观测量必须可扩展",但**判定函数本身**的形状没定。今天 `evaluate_assertion()` 返回 `(bool, failed_terms)` —— 一个裸布尔加一个 term 列表,**没有"最后观测到的状态"**。Agent 拿到的失败信息是 `attribution` 里一句规则拼出来的话(`certificate.py:216` `attribute()`),它说的是"因为 μ 不够",不是"在 t=1.83、jaw_L、法向力 2.1 N、摩擦容量 0.735 N、需求 3.0 N"。robowright 的 matcher 契约把这件事做成了**类型的一部分**:每个 matcher 返回 `(passed, detail)`,`detail` 是**人类可读的最近观测**,且是强制的。

- **他们的做法**:
  - robowright matcher 契约:`check()` 必须返回 `(ok: bool, detail: str)`。例:`to_be_at_rest` 返回 `f"{name} moving {lin:.4f} m/s, {ang:.3f} rad/s"`(`src/robowright/expect.py:412`);`to_be_near` 返回 `f"{name} at (…), target at (…), distance {d*1000:.1f} mm (tol {tol*1000:.1f} mm)"`(`expect.py:171`)。
  - 超时失败时消息是 `f"{label} failed after {w.time - t0:.2f}s (timeout {t}s)\n  {last['detail']}"`(`expect.py:145-149`)—— **带最后一次观测**。
  - `expect.extend(**matchers)`(`expect.py:739`):用户可以注册自己的 matcher,约束是 —— 名字必须以 `to_` 开头、必须是合法标识符、签名是 `(subject, **kwargs) -> (passed, detail) | bool`、注册后自动获得 `.not_` / `.always` / `timeout` / `hold` 全部语义。
  - `to_satisfy(predicate, description)`(`expect.py:524`):Playwright `expect.poll` 的对应物,允许直接传一个 Python 谓词。
  - robowright 诚实地标注了这类"用户自带代码"的 matcher 在 trace 里**不能被 codegen 复现**:`rec["code"] = True`(`expect.py:111`)。
- **我们的落点**:
  - `kernel/simspace/certificate.py` 的 `evaluate_assertion()` / `margin_of()` / `attribute()`;
  - `kernel/simspace/probes.py` 的 `compute()`(产出 `context` 的地方)。
- **改成什么**:
  1. 新增一个数据类,作为**判定结果的标准形态**:
     ```python
     @dataclass
     class Judgement:
         predicate: str
         verdict: str                 # PASS/FAIL/UNKNOWN/INDETERMINATE/ERROR
         metric: str                 # 主观测量
         value: Optional[float]
         threshold: Optional[float]
         margin: Optional[float]
         unit: str
         detail: str                 # ★ 最后一次/代表性观测的人话描述(强制非空)
         witness: Dict[str, Any]     # {t, relation/entity, ...}
         context: Dict[str, Any]     # 归因用的原始量
         violations: List[Dict[str, Any]]
     ```
  2. `evaluate_assertion()` 改签名为 `evaluate_assertion(a, obs, ctx) -> Judgement`(保留旧的 `evaluate_assertion(a, obs) -> (bool, list)` 作为薄包装,避免打断现有调用点)。
  3. `probes.py` 在算每个可观测量时,**同时产出一句 `detail`**,写法照 robowright 的"名字 + 数值 + 阈值":
     ```python
     ctx[f"{rid}_slip_margin"]["detail"] = (
         f"接触 {rid} 法向力 {max_n:.2f} N,摩擦容量 {capacity:.2f} N"
         f"(μ={mu_v:.2f}),需求 {required:.2f} N,裕度 {(capacity-required)/max(required,1e-9):.3f}"
     )
     ```
     证书新增 `"detail": "<这句话>"` 字段;`summary.md` 的"失败归因"章节把 `detail` 打头,`attribution` 跟在后面。
  4. **用户可注册判定函数**(兑现 ADR-0015 §2 的最小版本):新建 `kernel/simspace/judgment.py`
     ```python
     PREDICATE_REGISTRY: Dict[str, Callable[[Dict[str, float], Dict[str, Any]], Tuple[bool, str]]] = {}

     def register_predicate(name: str, fn, *, desc: str = "", unit: str = ""):
         if not name.startswith("to_") or not name.isidentifier():
             raise ValueError(f"判定函数名必须以 to_ 开头且是合法标识符(得到 {name!r})")
         PREDICATE_REGISTRY[name] = fn

     def evaluate_named(name, obs, ctx) -> Judgement:
         fn = PREDICATE_REGISTRY.get(name)
         if fn is None: raise KeyError(...)
         ok, detail = fn(obs, ctx)      # 契约:(passed, detail)
         ...
     ```
     谓词 JSON 里 `expr` 写成 `"to_be_assembled"` 时走注册表分支(与 `metric OP threshold` 的表达式分支二选一)。
     **明确不做**的事(照 ADR-0015 的取舍):注册表里的函数必须是**纯函数 + 只吃 `(obs, ctx)`**,不许闭包、不许读全局状态、不许开文件。
- **代价与风险**:
  - `evaluate_assertion` 签名变化 ⇒ 有调用点要改。`grep` 一下,目前只有 `run.py::_certificates()` 一个调用点,改动面很小。
  - `detail` 强制非空 ⇒ 每个可观测量都要写一句人话,`probes.py` 会变长(估计 +80 行)。这是**有意**的成本:这就是"证据化"的成本。
  - 风险:注册表引入"用户写代码"的口子,可能违反不变量 5(不可静态检查/不可跨语言)。缓解:**注册表里的函数不能是任意 Python 回调** —— 第一版只允许**声明式注册**(由内置实现 + 参数组合而成),真正开放注册留到 ADR-0013 的"律是一等公民"落地时一起做。**本增量先只做 `Judgement` + `detail`,注册表只做接口不做开放注册。**
- **最小试点**(当天可做):
  1. `kernel/simspace/certificate.py` 加 `Judgement` 数据类;`evaluate_assertion` 增加一个 `detail` 参数并返回它。
  2. `kernel/simspace/probes.py`:给 `reach_error`、`joint_margin`、`slip_margin` 三个量各产出一句 `detail`(先只做这三个,别贪多)。
  3. `kernel/simspace/run.py`:`_certificates()` 把 `detail` 填进证书。
  4. `kernel/tests/cases/test_certificate.py` 加 `certificate_has_last_observation`:断言 FAIL 证书的 `detail` 非空,且含数值(如 `"mm"` 或 `"N"`)。
- **不变量/基线影响**:
  - **不改既有语义**(`value`/`verdict`/`margin` 计算路径不变,只多一个 `detail` 字段)。
  - 证书 schema 变 ⇒ 归入 **ADR-0020(判定结果的标准形态:Judgement 与 detail)**;可与增量 1(容差带)、增量 3(变更账本)合并成同一份 ADR。
  - **注意**:`examples/*.json` 的 `query.predicates[].expr` 目前全部是表达式形式;注册表分支**第一版不启用**(只留接口 + 抛"未启用"错误),避免现在就开放用户代码口子。

---

# 第二组:回归基线与工具链

### 增量 5:把一次运行变成"可重放的证据包",并加 `simspace replay` 命令

**为什么对我们有用**:ADR-0014 §决策 6 已经写了"重放稳定性要进回归基线:同一场景重复跑 N 次,数值散布必须落在声明的不确定度内",但**至今没有任何机制**。我们今天能做的最接近的事是 `--update-baseline`(直接覆盖基线)—— 那是**改基线**,不是**测重放稳定性**。更根本的问题是:如果 Agent 拿着一份 FAIL 证书想复现"当时那个失败",我们只能重跑整个模型;而重跑 ≠ 当时那次(浮点、线程、随机源都可能变)。robowright 的解法是把"当时的输入 + 每一步的状态"都存下来,然后**重放输入、逐帧比对、报告第一个发散的步号**。

- **他们的做法**:
  - robowright trace 是一个 zip:`trace.json`(元数据 + 事件流 + 源码片段)、`steps.npz`(逐步的 `t/qpos/ctrl/obj_pos/forces` 数组)、`state0.npy`(首帧完整状态)、`contacts.json`(逐步接触对)、`frames/`(可选帧)—— 见 `src/robowright/trace.py:1-18`(模块 docstring)与 `Recorder.save()`(`trace.py:242`)。
  - 事件是**有类型的一等对象**:`Event(type, name, step, t, end_step, end_t, status, args, detail, depth, loc)`(`trace.py:55`);`type` ∈ `action|expect|invariant|fault|log|edit|step|error`。
  - trace 元数据(`Recorder.meta()`,`trace.py:204`)包含:`format` 版本号、`robowright` 版本、`backend`、`seed`、`scene`、`settings`(行为相关设置)、`model_changes`、`events`、`sources`。
  - `replay()`(`src/robowright/replay.py:75`):从 trace 重建场景 → 恢复首帧状态 → 按记录逐步回放控制量与外力 → **逐步比对**;返回 `ReplayResult`(`replay.py:23`):
    ```python
    max_qpos_error: float
    max_object_error: float
    first_divergent_step: int | None   # ★ 第一个超出容差的步
    notes: list[str]                   # 哪些没被重放、哪里不同
    @property identical -> bool         # 逐位一致
    @property matches   -> bool         # 在容差内一致
    ```
  - robowright 诚实地区分了两档:自建场景可宣称 "bit-identical";换成别的引擎重放只能说 "within tolerance"(`replay.py:38-58` 的 `summary()`)。它甚至在 `replay.py:186` 明确写:某些引擎的物理**不是逐位可重复**的,因此**不能重放**。
- **我们的落点**:
  - `kernel/simspace/run.py` 的 `write_artifacts()`(现在产出 6 个文件:`observables.csv` / `trajectory.json` / `scene.json` / `certs.json` / `scene.svg` / `summary.md`);
  - `kernel/simspace/cli.py`(加 `replay` 子命令);
  - `kernel/simspace/certificate.py` 的 `Certificate`(加 `provenance`)。
- **改成什么**:
  1. `write_artifacts()` 增加两个文件:
     - `run.json`(运行清单 / manifest):
       ```json
       {"schema": "simspace/run@1", "run_id": "ab12", "model_id": "robot_arm",
        "engine": "kinematic", "dt": 0.002, "horizon": 0.5, "record_every": 1,
        "seed": null, "scene_sha256": "9f2c…",
        "events": [{"type": "expect", "name": "reach_ok", "t": 0.0, "status": "ok",
                    "args": {"expr": "reach_error < 0.01"}, "detail": "…"}],
        "provenance": [{"kind": "solver_setting", "what": "dt", "detail": "0.002 s"}]}
       ```
       `events` 就是 robowright 的 `Event` 流:每次判定一条(谓词 id、时刻、结论、参数、最后观测)。
     - `replay.json`(重放输入):`{"schema":"simspace/replay@1","scene":"scene.json","inputs":{...}}`。
       ⚠️ 我们现在的场景是**确定性、无外部输入**的(没有力注入、没有随机源),所以 replay 的输入集合目前是空的 —— 这是**好事**,说明 replay 的可行性比 robowright 高得多。
  2. 新增 `kernel/simspace/replay.py`:
     ```python
     @dataclass
     class ReplayResult:
         steps: int
         max_abs_error: float            # 各观测量误差的最大值
         worst_metric: str
         first_divergent_t: Optional[float]   # ★ 第一个超容差的时刻
         identical: bool
         matches: bool
         notes: List[str]
     ```
     `replay(artifact_dir) -> ReplayResult`:读 `scene.json` → 用**同一套 engine 入口**重跑 → 与 `observables.csv` 逐点比对 → 用**基线里那条观测量自己的容差**(`abs_tol`/`rel_tol`)判超差。
  3. `kernel/simspace/cli.py` 新子命令:
     ```
     simspace replay <artifacts-dir> [--tol-scale 1.0]
     ```
     退出码:`0` = 在容差内一致,`3` = 出现发散(并打印 `first_divergent_t` 与最差观测量),`1` = 产物不完整。
  4. `Certificate` 新增 `provenance` 字段(兑现 ADR-0014 §决策 3):引擎、求解器、步长、采样率、种子、**场景 IR 的 sha256**。
- **代价与风险**:
  - 产物目录多两个文件,体积增加很小(`run.json` 是几 KB)。
  - `replay` 需要 engine 支持"从 `scene.json` 重建" —— 我们 `scene.json` 存的就是 `low.spec`,而 `run.py` 目前是 `lower()` 之后直接调 `simulate_*(low.spec, ...)` ⇒ **重放路径可以直接复用 `low.spec`,不需要新引擎接口**。这是我们比 robowright 简单的地方。
  - 风险:如果将来引入有随机源或外部输入的后端,`replay.json` 的 `inputs` 必须完整记录,否则重放会静默地跑出不同结果 ⇒ 必须像 robowright 那样在 `notes` 里**明说**"哪些输入没被记录"。
  - 性能:replay 是**离线**操作,不影响运行时性能。
- **最小试点**(当天可做):
  1. `kernel/simspace/run.py::write_artifacts()`:多写一个 `run.json`(先只含 `engine/dt/horizon/record_every/scene_sha256/events`,`events` 从 `certs` 派生:每个谓词一条)。
  2. `kernel/simspace/replay.py`:实现 `replay(artifact_dir)`:读 `scene.json` → `simulate_*` 重跑 → 与 `observables.csv` 比 `reach_error` / `joint_margin` 两个量(容差先硬写 `abs_tol=1e-9, rel_tol=1e-6`,与基线一致)。
  3. `kernel/simspace/cli.py`:加 `replay` 子命令,打印 `max_abs_error` / `first_divergent_t`。
  4. 手工验证:`simspace run examples/gear_pair.json --out /tmp/art && simspace replay /tmp/art/<run_id>` ⇒ 期望 `identical=true`。
- **不变量/基线影响**:
  - **不改既有语义**(只加产物与新命令)。
  - 产物目录结构变化 ⇒ `docs/BASELINE.md` §6.3 的"A0 期间改动的文件"表要补一行;`api.py` 的产物下载路由不用改(通配)。
  - **需要新 ADR**:**ADR-0021(证据包格式与可重放性)** —— 定义 `simspace/run@1` 与 `simspace/replay@1` 两个 schema,并顺带把 ADR-0014 §决策 3/§6 落地。

---

### 增量 6:从"一次失败的现场"自动生成回归用例

**为什么对我们有用**:今天我们的回归基线只覆盖**我们手写的 6 个 examples**。Agent 在真实使用中会产生大量"模型 → 失败 → 改模型"的循环,这些中间态**一个都没进基线**,所以下一次重构没人说得清"是我改坏了还是本来就这样"(这正是 ADR-0007 的动机)。robowright 解决这件事的办法很直接:失败时留 trace,`codegen` 把 trace **反向写成一个可重跑的 pytest 用例** —— 同一场景、同一 seed、同一初始位姿、同样注入的故障,然后做同样的调用。我们已经有等价物:`scene.json`(降级后的可执行程序)+ `run.json`(事件流)⇒ 完全可以反向生成一条"期望失败"的基线用例。

- **他们的做法**:
  - `codegen.generate(trace, test_name, stop_at_failure, backend, keep_failed, factory)`(`src/robowright/codegen.py:134`)把 trace 写成 plain robowright 代码。
  - 关键细节:
    - **浮点用最短精确往返**:`if isinstance(v, float): return repr(v)  # shortest exact round-trip: regenerated runs must match bit for bit`(`codegen.py:49-51`)—— 生成的用例要能**逐位**复现,就不能用 `round(x, 3)`。
    - **失败的调用变成 `pytest.raises`**:`keep_failed` 参数控制 —— True(失败现场)⇒ 变成 `pytest.raises`;False(Agent 的探索过程)⇒ 留成注释,不当断言。`codegen.py:144-145`:"a step that raised, but went on from, becomes `pytest.raises` (a failing test's trace); False leaves it out as a comment, for an agent's exploratory session whose wrong attempts should not be asserted."
    - **生成不了的东西要明说**:跑测试自己的代码(`to_satisfy` 之类)时标 `rec["code"] = True`(`expect.py:111`),codegen 写不出,就留 `# TODO: recreate this policy`(`codegen.py:71`)。
- **我们的落点**:
  - 新建 `kernel/simspace/codegen.py`;
  - `kernel/tests/cases/`(新目录 `kernel/tests/generated/`)+ `kernel/tests/run_tests.py` 的发现机制(`run_tests.py:discover()` 遍历 `cases/` 下的模块 ⇒ 新目录需要单独发现,或改成放在 `cases/` 下);
  - `kernel/tests/baseline/`(新基线)。
- **改成什么**:
  1. `simspace codegen <artifacts-dir> --out kernel/tests/cases/generated_<run_id>.py`:
     生成一个用我们 `@case(...)` 注册的用例文件,内容形如:
     ```python
     # 自动生成:由 `simspace codegen` 从 run ab12 生成。请勿手改。
     from cases import case
     from harness import Ctx, load_scenario
     from simspace.run import run_document

     @case("generated_ab12_reach_ok", timeout=120.0, tags=["generated"])
     def t_generated(t: Ctx):
         """从 run ab12 现场生成:期望 reach_ok 失败、torque_ok 失败。"""
         doc = load_scenario("robot_arm_dynamic_saturated")
         res = run_document(doc, {"horizon": 3.0, "dt": 0.002})
         certs = {c["predicate"]: c for c in res["certificates"]}
         t.eq(certs["reach_ok"]["verdict"], "FAIL", "生成用例:reach_ok 应当仍然是失败")
         t.ok(certs["reach_ok"].get("witness"), "生成用例:失败必须带见证点")
     ```
     —— 断言只锁**结论 + 见证点存在性**,不锁数值(数值由基线快照管)。这与 ADR-0007 的分工一致:**结论进用例,数值进基线**。
  2. **失败现场 ⇒ 预期失败用例**:生成器读 `run.json` 的 `events`,对每个 `status == "failed"` 的谓词,生成一条断言 `verdict == "FAIL"` 的用例,并在 docstring 里带上 `reason`(取自证书的 `attribution[0].because`)。这正是 robowright 的 `keep_failed=True` 语义。
  3. **生成不了的东西要明说**:如果某条谓词用了注册表判定函数(增量 4),生成器**不生成断言**,只写注释 `# TODO: 该谓词由用户函数判定,无法自动生成断言` —— 照抄 robowright 的诚实做法。
  4. 生成的用例文件头部必须带 `DO NOT EDIT` + 来源 `run_id` + `scene_sha256`,并在 `run_tests.py` 的发现里**排除** `generated_*.py` 除非显式 `--include-generated`(避免生成物污染主线基线)。第一版更简单:生成到 `kernel/tests/generated/`,由 `run_tests.py` 单独一个 `--filter generated` 标签跑。
- **代价与风险**:
  - 生成器本身要能重建"当时的模型"。我们 `scene.json` 存的是**降级后的 spec**,不是原始模型文档 ⇒ 生成的用例重放的是 **scene**,不是 **model**。这其实更好(scene 更小、更确定),但要**在生成文件里写清楚**"这是 scene 级回归,不是模型级回归"。
  - 风险:生成物会快速膨胀 ⇒ 必须有"生成物只进 `kernel/tests/generated/`,不进 `kernel/tests/baseline/`"的纪律,否则基线 diff 会被噪声淹没。
  - 性能:无运行时影响(纯离线)。
- **最小试点**(当天可做):
  1. `kernel/simspace/codegen.py`:只做一件事 —— 读 `artifacts/<run_id>/run.json` + `certs.json`,生成一个 `.py` 文件,内容就是上面那个模板(先用 `load_scenario` 拿模型,因为我们的 `run.json` 暂不存原始模型)。
  2. `kernel/simspace/cli.py`:加 `codegen` 子命令。
  3. 手工验证:跑 `examples/robot_arm_dynamic_saturated.json` → `simspace codegen /tmp/art/<run_id> --out /tmp/gen.py` → 打开 `/tmp/gen.py` 看它是不是一条合理的"预期失败"用例。
  4. 把它放进 `kernel/tests/cases/test_generated.py`(**手写一个固定版本**,不引入自动发现)→ 跑 `python3 -m simspace.cli selftest --filter generated`。
- **不变量/基线影响**:
  - **不改既有语义**。
  - 新增测试目录 ⇒ `docs/BASELINE.md` §6.4 的用例清单要补;用例总数会变(43 → 44+),§6.1 里的命令示例不变。
  - **需要新 ADR**:`ADR-0022(回归用例的自动生成与生成物纪律)` —— 明确"生成物不进入主线基线""生成用例只锁结论不锁数值""生成不了就明说"三条纪律。

---

### 增量 7:跨档位 / 跨实现一致性记录(参考解 + 声明容差 + 裁决 + 路径即键)

**为什么对我们有用**:ADR-0016 §决策 4 已经把话说得很直白:"换档必须伴随'档间差异'的显式度量:同一场景在不同档位下跑,记录关键量的差"。我们今天的 `fidelity` 字段只记录**选了哪个实现**(`certificate.py:147`),**不记录换档后结论变了没有**。这意味着:一个 Agent 拿到的 PASS 证书,无法回答"换成更贵的档位还 PASS 吗"。而 ADR-0014 §决策 5 又指出"差分测试(两个引擎互拍)是空白,也是我们的位置" —— 前提是"先有求解器 ABI + 稳定布局"。在还没有真后端之前,**跨档位**的一致性是能立刻做的。

- **他们的做法**:
  - FMI Cross-Check 的整体形态(https://github.com/modelica/fmi-cross-check/blob/master/FMI-CROSS-CHECK-RULES.md):
    - **参考解由生产方提交**:`{Model}_ref.csv`(参考输出,建议**最多 10 个重要变量**,必须含 StartTime/EndTime)+ `{Model}_ref.opt`(复现参考解的设置:`StartTime/StopTime/StepSize/RelTol/AbsTol/SolverType/OutputIntervalLength`)+ `{Model}_in.csv`(可选的输入信号)。§9.1.4。
    - **容差带在 `.opt` 里声明**:`RelTol, 0.0001` / `AbsTol, 2` ⇒ "The Cross-Check rules allow automatic result comparison with specified epsilon bands."(§3)
    - **消费方的结果是一个裁决文件**,不是一个数据堆:目录里放 `passed` / `rejected` / `failed` 三者之一;**"If no such file is given, the test is considered `failed`"**(§9.2.3)⇒ 沉默即失败。
    - **`rejected` 是独立于 `failed` 的第三态**:被审的是"这个 FMU 不被接受",不是"跑了但结果不同"。
    - **路径即键**:`results/{FMI_Version}/{FMI_Type}/{Platform}/{Importing_Tool}/{ver}/{Exporting_Tool}/{ver}/{Model}`(§9.2.4)—— 比对关系由目录路径编码,不需要额外的清单文件。
    - **CSV 格式有硬规则**(§10):第一列是时间且**单调递增**;变量名加双引号;第 2 行起只有数据、无单位无注释;文件 ≤ 1 MB。
  - robowright 的 `crosscheck`(`src/robowright/crosscheck.py:50`):把同一份 trace 换个引擎重放,产出 `CrossCheck`(`crosscheck.py:27`):
    ```python
    passed: bool
    error: str | None
    object_offsets: dict[str, float]   # 每个物体在两个引擎上的终点偏差
    @property agrees -> bool            # 两个引擎结论一致?
    ```
    它的总结语直接把"结论不一致"点名为"VERDICTS DIFFER: the outcome depends on the engine"。
  - ⚠️ **重要负面证据**:fmi-cross-check 仓库**至今归档**(README 顶部:"temporarily archived while we're reworking the FMI Cross-Check process"),最后一次提交 2022-02-10 ⇒ **"跨实现一致"在工业界长期做不下去**,这与 `docs/research/survey-2026-10-similar-systems.md` §4.5 的结论一致。**所以我们不要一上来就追求跨引擎一致,要按档位分别锁定。**
- **我们的落点**:
  - `kernel/tests/baseline/`(新目录形态);
  - `kernel/simspace/certificate.py` 的 `Certificate.fidelity` / 新字段 `tier_delta`;
  - `kernel/simspace/run.py` 的 `_certificates()`。
- **改成什么**:
  1. **基线目录形态**(借鉴"路径即键"):
     ```
     kernel/tests/baseline/
       robot_arm.json                     # 现有,单档位基线(不动)
       crosscheck/
         robot_arm__tier0_vs_tier2/       # 生产者档位__消费者档位
           ref.opt                        # 声明的容差带
           verdict                        # 内容: passed | failed | rejected
           compare.json                   # 逐观测量比对明细
     ```
     `verdict` 文件内容用三选一(与 FMI 一致),**缺失即 failed**。
  2. `ref.opt` 形态(直接照搬 FMI 的字段名,便于将来对外):
     ```
     # 复现参考解的设置
     Engine, kinematic
     Horizon, 0.5
     Dt, 0.002
     RelTol, 1.0e-06
     AbsTol, 1.0e-09
     Metrics, reach_error,joint_margin,applied_torque
     ```
  3. `compare.json`:
     ```json
     {"schema": "simspace/compare@1",
      "producer": {"tier": 0, "engine": "kinematic", "scene_sha256": "…"},
      "consumer": {"tier": 2, "engine": "planar"},
      "verdict": "failed",
      "metrics": [
        {"metric": "reach_error", "ref": 0.000906, "got": 0.004136,
         "abs_err": 0.00323, "band": 0.001, "within_band": false,
         "verdict": "differ"},
        {"metric": "applied_torque", "ref": 0.0, "got": 13.96,
         "abs_err": 13.96, "band": 0.05, "within_band": false,
         "verdict": "not_produced_by_producer", "note": "运动学档不产出力矩"}
      ],
      "first_divergent_metric": "reach_error"}
     ```
     ⚠️ **必须区分两种"不一致"**:`differ`(都算出来了但超差)与 `not_produced_by_producer`(生产方根本没这个量)。这直接对应 FMI 的 `failed` 与 `rejected`。
  4. 证书侧新增:
     ```json
     "tier_delta": {"against_tier": 2, "verdict": "differ",
                    "metrics": [{"metric": "reach_error", "ref": 0.000906, "got": 0.004136}]}
     ```
     ⇒ 呼应 ADR-0016 的"结论的稳健性"。
- **代价与风险**:
  - 需要一个"按不同档位重跑同一场景"的驱动。**今天的 `build_plan()` 是目标导向的**(`select.py`),换档要靠 `impl_pref` 强制 ⇒ 可行:同一模型 + 不同 `impl_pref` ⇒ 两个 `scene.json` ⇒ 跑两遍比。
  - **真风险**:跨档比较**必然**会发现差异(运动学档 0.9 mm vs 动力学档 4.1 mm),而这些差异**不是 bug**。如果把"差异"写成"失败",基线会全红。⇒ 必须采用 FMI 的三态:**只有"消费者超出生产方声明的容差带"才算 `failed`;超差本身要由生产方声明的带宽来定义**。第一版可以让 `ref.opt` 的带故意放宽,先把机制跑通。
  - 性能:离线,不影响运行时。
- **最小试点**(当天可做):
  1. `kernel/simspace/compare.py`:实现 `compare(artifacts_a, artifacts_b) -> dict`,读两个 `observables.csv`,按 `ref.opt` 的 `RelTol/AbsTol` 逐量比,产出上面的 `compare.json` 结构;三态 `passed/failed/rejected`。
  2. `kernel/simspace/cli.py`:加 `simspace compare <dirA> <dirB> [--ref-opt FILE]`。
  3. 手工验证:用 `examples/robot_arm.json`(`impl_pref` 强制 `penalty_joint` → 动力学档)与默认的 `robot_arm.json`(运动学档)各跑一次,`simspace compare` ⇒ 应当输出 `applied_torque` 是 `not_produced_by_producer`(运动学档没有力矩),`reach_error` 是 `differ`。
  4. 先**不**把它接进 `selftest`(避免第一版就红),只做手工验证 + 文档。
- **不变量/基线影响**:
  - **不改既有语义**。
  - 新增基线目录形态 ⇒ `docs/BASELINE.md` §7 目录结构图要补 `crosscheck/`;`--update-baseline` 的行为要明确"**不覆盖 `crosscheck/`**(它是比对记录,不是快照)"。
  - **需要新 ADR**:**ADR-0023(跨档位一致性记录与三态裁决)** —— 同时要把 fmi-cross-check 归档这个负面证据写进去,避免后人重蹈"追求全跨引擎一致"的覆辙。

---

### 增量 8:CLI 的机器可读契约(`--json` 信封 + 确定性退出码 + 稳定错误码)

**为什么对我们有用**:我们现在的 CLI(`kernel/simspace/cli.py`)只打印人话,退出码是 `0/1/2`(=成功/静态检查失败/有 FAIL 判定)。Agent 想知道"到底哪个谓词 FAIL、错误码是什么、期望值和实际值分别是多少",只能去解析中文输出或改用 HTTP API(`api.py`)。newton-cli 证明了另一条路:**同一个命令,加 `--json` 就给机器可读信封;退出码是契约的一部分**。而且它把"用户错/运行时错/缺依赖/超时"分成四个不同的退出码 —— 这对我们尤其重要,因为 `docs/DESIGN.md` 的整个卖点就是"**毫秒级结构化失败**",而结构化失败必须能从退出码就看出来。

- **他们的做法**:
  - newton-cli `src/newton_cli/io.py` 的模块 docstring(`io.py:5-14`)把契约写死:
    ```
    - --json mode emits {"schema":"newton-cli/v1","data":...} on stdout
    - error mode emits {"schema":"newton-cli/v1","error":{...}} on stderr
    - human mode emits free-form text on stdout / stderr
    Exit codes:
      0  ok
      2  user / argument error
      3  Newton or Warp runtime error
      4  missing optional dependency
    ```
  - 常量:`EXIT_OK=0`(`io.py:23`)、`EXIT_USER_ERROR=2`(`io.py:24`)、`EXIT_RUNTIME_ERROR=3`(`io.py:25`)、`EXIT_MISSING_DEP=4`(`io.py:26`)、`EXIT_TIMEOUT=5`(`io.py:27`)。
  - `emit(data, json_mode, human)`(`io.py:30`):JSON 模式写 stdout,人话模式写 stdout(默认 `repr(data)`)。
  - `fail(code, message, hint, json_mode, error_code)`(`io.py:48`):错误信封写 **stderr**,结构是 `{"schema":…,"error":{"code":…,"message":…,"hint":…}}`;`hint` 可选。
  - `_default_error_code(exit_code)`(`io.py:77`):把退出码映射成**稳定的字符串错误码**:`user_error` / `runtime_error` / `missing_dependency` / `timeout`。
  - 它还有更细的错误码:`error_code="recipe_error"`、`"private_module"`、`"unknown_symbol"`(`cli.py:208/228/256`)。
  - README 里的对外承诺:"Every command outputs `{"schema":"newton-cli/v1","data":...}` with `--json`. Exit codes are deterministic: 0 ok / 2 arg error / 3 runtime / 4 missing dep / 5 timeout."(https://github.com/Terry-cyx/newton-cli)
  - 它的 recipe 错误消息带**路径下标**:`op[{i}] ({op_name}): {e}`(`src/newton_cli/recipes.py:396-402`)⇒ 错误直接指向"第几个 op、哪个 op" —— 与我们的 `$.relations[gearAB].params.ratio` 路径是同一种思路。
- **我们的落点**:
  - `kernel/simspace/cli.py` 的 `main()` / `_print_plan()` / `_print_run()`;
  - `kernel/simspace/verify.py` 的 `Diagnostic.code`(我们**已经有**稳定错误码,只是没在 CLI 层暴露);
  - `kernel/simspace/api.py` 的 `/api/v1/plan` `/api/v1/run`(已经是 JSON,但**没有 schema 信封**、也没有退出码概念)。
- **改成什么**:
  1. `kernel/simspace/cli.py` 新增全局 `--json` 开关(以及每个子命令也可加),行为照 newton-cli:
     - 成功:stdout 输出 `{"schema":"simspace/cli@1","data":<结果>}`,**且人话输出仍然保留**(不传 `--json` 时行为完全不变 ⇒ 不破坏现有脚本);
     - 失败:stderr 输出 `{"schema":"simspace/cli@1","error":{"code":"…","message":"…","hint":"…"}}`。
  2. **退出码表**(写进 `docs/DESIGN.md` §7 与 README):
     | 码 | 含义 | 何时 |
     |---|---|---|
     | 0 | 全部谓词 PASS | 正常 |
     | 1 | 有谓词 FAIL / UNKNOWN / INDETERMINATE | 判定不通过 |
     | 2 | 静态检查失败(模型非法) | L1/L2/L3 报错 |
     | 3 | 求解器运行时错误 | L5 抛异常 |
     | 4 | 参数/用法错误(文件不存在、JSON 解析失败) | CLI 用法 |
     | 5 | 超时 | 场景超时 |
     | 6 | `--filter` 没匹配到用例 | 保持现状(`run_tests.py:144` 现在的 2) |
     ⚠️ **注意**:同一套 CLI 里,`simspace run` 现在用 **2** 表示"有 FAIL 判定"(`cli.py:74`),而 `simspace selftest --filter` 用 **2** 表示"没匹配到用例"(`run_tests.py:144`)—— **两个子命令的退出码 2 含义不同**,Agent 无法用统一规则判断"是模型不行还是用法不对"。本增量把 `run` 的 2 改成 1(判定不通过),把 2 留给"静态检查失败"(与 newton-cli 的 `user_error` 同义),`selftest` 的 2 改成 6。⇒ 这是一次**行为变更**,要在 ADR 里写明并同步 `docs/BASELINE.md` §0。
  3. **错误码透传**:静态检查失败时,`--json` 的 `error` 对象里带上**第一条**诊断的结构化信息:
     ```json
     {"schema":"simspace/cli@1",
      "error":{"code":"DIM_MISMATCH","message":"…","hint":"…",
               "level":"L2","path":"$.relations[gearAB].params.max_torque",
               "expected":"N*m","actual":"kg",
               "diagnostics":[{…},{…}]}}
     ```
     ⇒ Agent 一次调用就能拿到**全部**诊断,不用再调一次 HTTP。
  4. HTTP API 也套同一个信封:`/api/v1/plan` 与 `/api/v1/run` 的响应改成 `{"schema":"simspace/api@1","data":{…}}`。
     ⚠️ 这是**破坏性变更**(现有 viewer 与 `api.py` 的调用方都要跟着改)⇒ 见"不变量"一节。
- **代价与风险**:
  - CLI 改动小;HTTP API 改信封是**破坏性**的 ⇒ viewer 的 `app.js` 要跟着改。
    **降级方案**:HTTP 侧**先不换信封**,只加一个 `/api/v1/plan?format=schema` 或新端点 `/api/v1/v2/plan`,老端点保留 ⇒ 零破坏。
  - 退出码重分配是**行为变更** ⇒ 现有依赖退出码 2 的脚本会受影响。缓解:把"filter 没匹配"改成 6,把"有 FAIL 判定"从 2 改成 1,"静态检查失败"占 2(与 newton-cli 的 `user_error` 同义)。现有 `docs/BASELINE.md` §0 只在 selftest 一处提到 2 ⇒ 改动面很小。
  - 性能:零。
- **最小试点**(当天可做):
  1. `kernel/simspace/cli.py`:加 `--json`;`plan` 子命令在 `--json` 下输出 `{"schema":"simspace/cli@1","data":<plan_document 的返回>}`。
  2. 加 `simspace plan --json examples/gear_jam.json` 与一个非法模型,验证:合法 → exit 0 + data;非法 → exit 2 + stderr 上是 `{"schema":…,"error":{"code":"DIM_MISMATCH",…}}`。
  3. `kernel/tests/cases/test_negative.py` 里加一条:`_expect()` 顺便断言 `plan_document` 的诊断里第一条有 `code`/`level`/`path`(今天已有,补一条 CLI 层断言即可)。
- **不变量/基线影响**:
  - **不改判定语义**;改的是**接口形态与退出码**。
  - **需要新 ADR**:**ADR-0024(CLI/HTTP 的机器可读契约与退出码表)** —— 明确退出码表、错误码来源(`verify.py` 的 `Diagnostic.code` 是唯一真源)、以及"HTTP 是否换信封"的取舍。
  - `docs/BASELINE.md` §0 的退出码说明要同步改(2 → 2/6 的重新分配)。

---

# 第三组:观测量与求解器诊断

### 增量 9:可观测量与"仿真状态"分离,并按 kind 显式请求

**为什么对我们有用**:我们今天把**推进仿真必需的状态**和**只用于诊断的量**混在一个 `frames` 大包里:`engine.py` 的每帧里有 `bodies` / `particles` / `contacts` / `gears` / `motors` / `grasp` —— 前两个是状态,后四个是诊断量。后果有三个:(a) `probes.py` 只能"全扫一遍",没法按需只算需要的量;(b) 将来接真后端(Chrono/MuJoCo)时,后端会把状态和诊断分开给(Newton 就是这么分的),我们的 `frames` 结构接不上;(c) 采样率不同的量混在一个包里,`evidence` 里的曲线其实是**多个速率的拼接**,证书里的 `witness.t` 未必对应那个量真正被采到的时刻 —— 这正是 Newton 文档里 `is_requested()` 警告的那类坑。

- **他们的做法**:
  - Newton Solver Observables(https://newton-physics.github.io/newton/stable/concepts/solver_observables.html):
    - **总原则**:"Quantities produced by a solver but not required to advance simulation belong in `SolverBase.Observables`, separately from `State` and `Contacts`."(文档开头"Experimental"段之后的第一段)
    - **按 kind 显式请求**:`solver.observables({solver.ObservableKind.BODY_QDD, solver.ObservableKind.BODY_PARENT_F})` —— 只申请你需要的数组;"All requested arrays are allocated when `observables()` returns. **An unrequested field is `None`**;a requested field with zero capacity is an empty array."
    - **能力清单**:`solver.supported_observables` 报告当前配置的后端支持哪些;请求不支持的会在分配阶段被拒。
    - **kind 是字符串常量**:`ObservableKind` 是字符串常量集合(`"body_qdd"`、`"body_parent_f"`、`"contact_f"`、`"qfrc_actuator"`),`kind` 可以写成带限定名的形式如 `"thermal:temperature"`。
    - **每个量声明自己的"索引域"(frequency)**:文档"Contact row domains"节 —— `CONTACT_RIGID`(`rigid_contact_max` 个刚体-刚体槽位)、`CONTACT_SOFT`(`soft_contact_max` 个软-刚槽位)、`CONTACT`(两者打包)。文档明确:"The field name supplies its kind, so the string is declared only once."以及"Each field also declares its Warp dtype and **row frequency: the indexing domain, not how often it is updated**."
    - **可子集化**:`observables.select(kinds)` 创建子集,**共享底层数组对象,不复制**;被省略的字段在子集里是 `None`,但原容器不变。
    - **新鲜度警告**(极其重要):"Skipped arrays retain their previous values. `is_requested()` **does not mean those values were updated**, and mixed-rate containers do not represent a single time snapshot."
  - 我们已有的半个身位:`registry.py` 的 `Impl.provides`(`registry.py:53`)已经声明了"这个实现能产出哪些可观测量"(`"reach_error"`, `"joint_margin"`, `"torque"`, `"normal_force"`, `"slip_margin"`, …)—— 但**运行时从来没有人按它去请求**,它只是个文档。
- **我们的落点**:
  - `kernel/simspace/engine.py`(各 `simulate_*` 函数产出的 frame 结构);
  - `kernel/simspace/probes.py` 的 `compute()`;
  - `kernel/simspace/registry.py` 的 `Impl.provides` / `Impl.capabilities`;
  - `kernel/simspace/lower.py`(决定用哪个实现 ⇒ 决定能拿到哪些量)。
- **改成什么**:
  1. **frame 结构拆成两半**:
     ```python
     # engine.py 每次 record 产出
     {"t": 0.12,
      "state":   {"bodies": {...}, "particles": [...]},     # 推进仿真必需的
      "diag":    {"contacts": {...}, "gears": {...}, "motors": {...}, "grasp": {...}}}  # 只用于诊断的
     ```
     ⚠️ 这是**破坏性**的:所有读 `fr["bodies"]` / `fr["contacts"]` 的地方都要改(主要是 `probes.py` 与 `run.py` 的 `_render_svg`)。
     **降级方案(推荐第一版)**:不改 frame,只在 `probes.compute()` 的**返回值**里区分:
     ```python
     return {"observables": obs, "traces": traces, "witness": witness,
             "context": ctx, "saturation": saturation,
             "observables_meta": {name: {"kind":…, "index": "relation" | "entity" | "global" | "contact",
                                         "rate_hz":…, "produced_by": impl_id}}}
     ```
     frame 结构的真正拆分留到接真后端时(那时是**必须**的),现在先做元数据层。
  2. **可观测量的登记表**(放在 `registry.py` 或新建 `kernel/simspace/observables.py`):
     ```python
     @dataclass(frozen=True)
     class ObservableSpec:
         name: str            # "reach_error"
         kind: str            # "state_error" | "joint_margin" | "contact_force" | "actuator_torque" | …
         index: str           # "entity" | "relation" | "contact" | "global"    # ★ 索引域
         dim: Dim
         unit: str
         desc: str
     OBSERVABLES: Dict[str, ObservableSpec] = {…}
     ```
     `Impl.provides` 里的名字必须在这个表里登记(启动时自检,缺一个就报 `L1` 诊断)⇒ **能力清单从此可执行**。
  3. **按需请求**:`probes.compute()` 先算出"本次需要的可观测量集合" = 所有谓词引用的 metric ∪ 所有被选中实现的 `provides` 交集;只算这些,其余不产出 trace。
     今天的 `compute()` 是**无条件全扫**(`probes.py:29-291`),改后 `robot_arm`(运动学档)不必再算接触/齿轮/抓取 ⇒ 轻微提速 + 证据文件更小。
  4. **新鲜度元数据进证书**:`Certificate.observables_meta` 或并入 `provenance`:
     ```json
     "observables_meta": {
       "reach_error": {"kind": "state_error", "index": "entity", "unit": "m",
                       "rate_hz": 500.0, "produced_by": "analytic_constraint"}
     }
     ```
- **代价与风险**:
  - 观测量的 kind/index 表是**新增的"元数据目录"**,必须与 `Impl.provides` 保持一致 ⇒ 建议加一条自检用例(增量 9 的最小试点里就做)。
  - `Impl.provides` 自检失败 ⇒ 属于"L1 结构错误",会让今天的基线红(如果有不一致)。**先跑一遍自检再决定**;不一致就补登记(纯加法)。
  - 性能:按需计算会**减少**工作量(不是增加)。
  - 风险:kind/index 的分类是"设计口味",一旦定下来会渗透到证书与 API ⇒ 需要 ADR 固化。Newton 用 `frequency` 一个词表达"索引域",我们用 `index` 字段名对齐。
- **最小试点**(当天可做):
  1. 新建 `kernel/simspace/observables.py`,先只登记**已经在用的 8 个量**:`reach_error`、`t_reach`、`joint_margin`、`ratio_error`、`jam`、`torque_out`、`normal_force`、`slip_margin`、`applied_torque`、`grasp_hold`。
  2. 加一条自检用例 `registry_provides_are_registered`:`kernel/tests/cases/test_conclusions.py` 里遍历 `registry.RELATION_TYPES` 的每个 `Impl.provides`,断言每个名字都在 `OBSERVABLES` 里(缺就报出是哪个关系/实现)。
  3. `probes.py`:`compute()` 末尾把 `observables_meta` 一起返回,内容从 `OBSERVABLES` 表取,`produced_by` 从 `lowered.spec` 反查。
  4. `run.py`:把 `observables_meta` 挂到 `RunResult`(`res.observables_meta`)—— **先不挂进证书**,避免动基线。
  5. 跑 `python3 -m simspace.cli selftest --filter conclusion`。
- **不变量/基线影响**:
  - **不改既有语义**(观测量的**值**与**取法**都不变;只是多了一份元数据)。
  - `registry.py` 在 `docs/BASELINE.md` §6.2 的受保护列表里 ⇒ 新建 `observables.py` 避免碰它;若将来要把 `ObservableSpec` 挪进 `registry.py`,需要 ADR 授权。
  - **需要新 ADR**:**ADR-0025(可观测量目录:kind、索引域与按需请求)** —— 顺便把 ADR-0015 §决策 2("可观测量必须可扩展")的落地路径定下来。

---

### 增量 10:接触级诊断 —— 逐接触行 + 见证点指向"哪一个接触"

**为什么对我们有用**:今天的接触诊断是**聚合数**:`probes.py:210-214` 对每条 `contact` 关系扫全部帧,只留下 `max_n`(最大法向力)、`max_slip`。于是:法向力 2.1 N 这个数字,**不知道是哪一个接触点给的**;夹爪有两爪、地面有多个接触点时,归因只能写"接触面积 8.2 mm²"这种猜。robowright 的教训在 `docs/DESIGN.md` §12.6 已经出现过(靠人工看轨迹才发现残差是采样混叠);Newton 则给了一个可以直接抄的**行级接触布局**。

- **他们的做法**:
  - Newton 的 `CONTACT_F` / `observables.contact_f`:文档"Contact forces from SolverVBD"节写得很细:
    - **行布局**:"Rows `[0, rigid_contact_max)` hold the body-body contacts … **Rows `rigid_contact_max + i`** for `i < soft_contact_count` hold the rigid-soft records. Rows past either active count are zero." ⇒ 刚体接触行在前、软体接触行在后,中间有已知的偏移。
    - **方向约定**:"the force on body 0 by body 1 with its torque about body 0's center of mass, **the convention shared by every solver writing `contact_f`**" ⇒ 约定是跨后端统一的。
    - **软接触的符号规则**:"Negate the force to get the force on the soft contact point, and distribute it to the record's particles with `soft_contact_barycentric`."
    - **作用点**:"The force acts at the shape-side contact point(`soft_contact_body_pos` mapped to world space)."
    - **不是时间平均**:"All values are the solver's own contact law evaluated once at the final configuration of the step – the forces the last iteration balanced – **not time-step averages**."
    - **力矩的参考点**:刚体接触行是"绕 body 0 质心的力矩";软接触行是"绕质心(静态形状则绕世界原点)的力矩"。
  - robowright 的接触是**逐物体**的:`to_be_touching(other)`(`expect.py:426`)问的是"这个物体碰到的对象集合里有没有 X";失败消息是 `f"{name} touching {touching or 'nothing'}"` ⇒ 集合里有**谁**。
  - 我们的对照:今天 `probes.py:211` 读 `fr["contacts"][key]`,`key = f"{rel.between[0]}|{rel.between[1]}"` —— 已经是"按关系聚合",但**没有接触点坐标、没有切向力、没有穿透深度、没有接触序号**。
- **我们的落点**:
  - `kernel/simspace/probes.py` 的接触段(`compute()` 里的 `for rid, rel in rels.items(): if rel.type != "contact": continue`);
  - `kernel/simspace/certificate.py` 的 `Certificate.witness`;
  - `kernel/simspace/engine.py`(接触数据从哪来)。
- **改成什么**:
  1. **接触观测量的形态**:从"每关系一个标量"改成"每关系一个行列表 + 聚合标量"(聚合标量保留,基线不变):
     ```python
     obs[f"{rid}_normal_force"] = max_n          # 保留(基线依赖)
     obs[f"{rid}_contact_rows"] = rows           # 新增
     ctx[f"{rid}_slip_margin"]["contact_rows"] = rows
     ```
     `rows` 的每一行:
     ```json
     {"index": 3, "t": 1.83,
      "body_a": "jaw_L", "body_b": "cloth",
      "point": [0.12, 0.045],
      "n": 2.1,                      # 法向力 (N)
      "tangent": [0.03, -0.01],      # 切向力 (N)
      "torque": [0.0, 0.0],          # 绕 body_a 质心的力矩 (N·m)
      "penetration": 0.0012,         # 穿透深度 (m)
      "slip": 0.012,                 # 滑移 (m)
      "mu": 0.35}
     ```
  2. **见证点指向具体接触**:`Certificate.witness` 从现在的 `{"t":…, "relation":…}` 扩成:
     ```json
     "witness": {"t": 1.83, "relation": "gripper_cloth", "entity": "jaw_L",
                 "contact_index": 3, "point": [0.12, 0.045],
                 "n": 2.1, "slip": 0.012}
     ```
     ⇒ 归因能说"是 jaw_L 与 cloth 的第 3 号接触点,法向力 2.1 N,滑移 12 mm",而不是"接触面积 8.2 mm²"。
  3. **归因规则升级**:`certificate.py::attribute()` 的 `slip_margin` / `friction_margin` 分支,优先引用**最坏的那一行**:
     ```python
     worst = max(rows, key=lambda r: r["slip"]) if rows else None
     if worst:
         out.append({"cause": "insufficient_friction",
                     "because": f"接触点 {worst['body_a']}↔{worst['body_b']} "
                                f"(t={worst['t']:.3f}s)法向力 {worst['n']:.2f} N,"
                                f"摩擦容量 {mu*worst['n']:.2f} N < 需求 {need:.2f} N,"
                                f"滑移 {worst['slip']*1000:.1f} mm",
                     "suggest": "增大夹持力/提高摩擦系数/加大接触面积"})
     ```
  4. **约定先行**(抄 Newton 的跨后端约定,写进 `docs/DESIGN.md`):
     - `n` = 作用在 `body_a` 上的法向力(正值 = 推开);
     - `tangent` = 切向力,世界系;
     - `torque` = 绕 `body_a` 质心的力矩;
     - `point` = 接触点世界坐标;
     - 数值是**该步末态的一次求值**,不是时间平均。
- **代价与风险**:
  - `engine.py` 现在产出的接触数据可能**只有法向力**(需看 `engine.py` 的接触段)。若如此,`tangent`/`torque`/`point` 短期拿不到 ⇒ **第一版只填能拿到的字段,拿不到的置 `null` 并在 `provenance` 里说明**。这比编造数字重要。
  - 聚合标量全部保留 ⇒ **基线不变**。
  - 性能:行数 = 接触对数 × 帧数,可能让 `observables.csv` 变大(几百行 → 几千行)。缓解:行数据放**单独的产物文件** `contacts.jsonl`,`observables.csv` 只留聚合量 ⇒ 基线与现有产物形态不变。
  - 风险:Newton 那套约定是给 3D 的,我们是 2D ⇒ 力矩只有 1 维(z 轴)。约定要在 `docs/DESIGN.md` 里写清"2D 子集",不要直接抄 6 维。
- **最小试点**(当天可做):
  1. 先看 `kernel/simspace/engine.py` 的接触数据到底有什么字段(读 `engine.py` 里写 `contacts` 的地方)。
  2. `probes.py`:接触段改成同时收集 `rows`(只填 engine 给的字段,其余 `None`)。
  3. `certificate.py::attribute()`:滑移归因改成引用最坏那一行。
  4. `kernel/tests/cases/test_certificate.py` 加 `certificate_contact_witness_points_to_row`:跑 `examples/robot_pick_cloth.json`,断言 `grasp_ok`/`lift_ok` 的证书里 `witness` 有 `contact_index`(若 engine 给不出,则断言 `n` 有值)。
  5. 跑 `python3 -m simspace.cli selftest --filter certificate`。
- **不变量/基线影响**:
  - **不改既有语义**(聚合观测量一字不改 ⇒ 6 份基线逐位不变)。
  - `probes.py` 不在 `docs/BASELINE.md` §6.2 的受保护列表里(受保护的是 `ir.py`/`registry.py`/`lower.py`/`engine.py`/`verify.py`)⇒ 改 `probes.py` 安全;若为了取 `point` 要改 `engine.py` ⇒ **受保护**,需要 ADR 授权。
  - **需要新 ADR**:**ADR-0026(接触级诊断的行约定与见证点)** —— 把 2D 版的力/力矩/作用点/符号约定写死。

---

# 第四组:编译期诊断与库条目

### 增量 11:诊断消息目录化 —— 稳定 ID + 模板 + tokens + 与"层"正交的 severity

**为什么对我们有用**:我们的 `Diagnostic`(`kernel/simspace/verify.py:29`)已经有 `level`(L1/L2/L3)、`code`(`DIM_MISMATCH` 等 22 个)、`path`、`message`、`expected`、`actual`、`hint`、`fatal`。这已经比 Modelica 的自由文本强很多。**但有两处结构性缺口**:
  (a) `message` 是**已经渲染好的散文**。Agent 要做"按错误类型聚合"或"用另一种语言重述"时,只能去正则匹配中文散文。OpenModelica 把"消息模板"和"填进去的 token"**分开存**,于是同一个错误 ID 可以被重新渲染。
  (b) `level` 同时承担了"哪个阶段"和"多严重"两件事。OpenModelica 把它们拆成 `MessageType`(阶段)与 `Severity`(严重度)两个正交维度 —— 于是"某个阶段的 NOTIFICATION"(工具自动做了什么)和"某阶段的 ERROR"可以同阶段共存。
  另外,我们的 `path` 只是一个字符串(`$.relations[gearAB].params.max_torque`),**没有"出错的那一段"的范围信息**;OpenModelica 的 `SourceInfo` 带起止行列。

- **他们的做法**:
  - OpenModelica `OMCompiler/Compiler/Util/ErrorTypes.mo`:
    - `uniontype Severity`(`ErrorTypes.mo:44`):`INTERNAL | ERROR | WARNING | NOTIFICATION`。
    - `uniontype MessageType`(`ErrorTypes.mo:55`):`SYNTAX | GRAMMAR | TRANSLATION | SYMBOLIC | SIMULATION | SCRIPTING` —— 注意语义:**翻译期**(实例化/类型/作用域)与**符号期**(索引约简/平衡/结构奇异)是两个不同的阶段。
    - `type ErrorID = Integer`(`ErrorTypes.mo:72`):"Unique error id. Used to look up message string and type and severity"。
    - `type MessageTokens = list<String>`(`ErrorTypes.mo:91`):"Tokens to insert into message at positions identified by - %s for string - %n for string number n"。
  - `OMCompiler/Compiler/Util/Error.mo` 的文件头(`Error.mo:36-70`)把"怎么加一条新消息"写成了三步规范:
    1. 加一个唯一的 `ErrorID` 常量;
    2. 在消息表里加一条 `(ErrorID, MessageType, Severity, 消息模板)`;
    3. 用 `addSourceMessage` / `addMessage` 调用它。
    模板指令:`%s` 取下一个 token;`%n` 取第 n 个 token(1..9),两者互不影响。文件里给了完整例子:
    ```
    Message: '%2: This is a %s of %2 %s and %1'
    Tokens: {'test', 'error', 'directives', 'messages'}
    Result: 'error: This is a test of error messages and directives'
    ```
  - `addMessage` / `addSourceMessage`(`Error.mo:1464` / `Error.mo:1491`):**只传 ID + tokens**,消息文本/类型/严重度全部从表里查 ⇒ 消息表是唯一真源。
  - `ErrorExt.mo`(`OMCompiler/Compiler/Util/ErrorExt.mo:59`)的外部接口签名把"位置"做成了结构:`addSourceMessage(id, msg_type, msg_severity, sline, scol, eline, ecol, read_only, filename, msg, tokens)`。
  - 阶段与严重度正交的实际效果:`Error.mo:477` 的平衡性失败是 `SYMBOLIC` + `ERROR`;`Error.mo:480` 的 `NON_FORMAL_PUBLIC_FUNCTION_VAR` 是 `SYMBOLIC` + `WARNING`;而 `Error.mo:589` 的参数绑定冗余是 `SYMBOLIC` + `WARNING` 但消息里带长段解释。
- **我们的落点**:
  - `kernel/simspace/verify.py` 的 `Diagnostic` 数据类与全部 `err()` / `warn()` 调用点;
  - `kernel/simspace/run.py` 里 `plan_document` / `run_document` 把 `d.to_json()` 输出的地方;
  - `kernel/simspace/certificate.py`(证书里的 `reason` 也是自由文本)。
- **改成什么**:
  1. `Diagnostic` 新增三个字段(**全部带默认值,不改既有构造调用**):
     ```python
     severity: str = "error"          # error | warning | notice   ← 与 level 正交
     template: str = ""               # 消息模板,含 %s / %1..%9
     tokens: List[str] = field(default_factory=list)
     span: Optional[Dict[str, int]] = None   # {"line":…, "col":…, "end_line":…, "end_col":…}
     ```
     `to_json()` 里输出 `severity`(始终输出)、`template`/`tokens`(非空时输出)、`span`(非空时输出)。
  2. **消息目录**:新建 `kernel/simspace/messages.py`,把现有 22 个错误码 + 若干警告码搬成一张表:
     ```python
     MESSAGES: Dict[str, Dict[str, Any]] = {
         "DIM_MISMATCH": {
             "type": "translation", "severity": "error",
             "template": "参数 %s 的量纲是 %s,期望 %s",
             "tokens": ["$.relations[gearAB].params.max_torque", "kg", "N*m"],
             "hint": "把 '40 kg' 改成 '40 N*m'",
         },
         "OVER_CONSTRAINED": {
             "type": "symbolic", "severity": "error",
             "template": "机构过约束:平面自由度 = %s < 0", "tokens": ["-1"],
         },
         ...
     }
     ```
     `verify.py` 的 `err(code, path, message, …)` 改成 `err(code, path, tokens=[…], **kw)`,`message` **由模板渲染**;`code` 不在表里 ⇒ 渲染回退到传入的 `message`,并打一条 `INTERNAL` 警告("消息目录缺条目")—— 防止有人绕过目录。
  3. **`level` ↔ `type` 的映射**(写进 `docs/DESIGN.md`,对外用 `type` 这个中立词,`level` 保留):
     | 我们的 level | OpenModelica MessageType | 说明 |
     |---|---|---|
     | L1 | `grammar` | 结构/引用 |
     | L2 | `translation` | 接口/量纲/参数域 |
     | L3 | `symbolic` | 静态物理可行性(平衡/奇异) |
     | L5 | `simulation` | 求解器运行时 |
     | CLI 参数错 | `scripting` | 用法错误 |
  4. **`fatal` 保留**,但语义收敛:`fatal` = "这一层失败 ⇒ 不再往下跑"(我们现在的行为);`severity` = "这条消息多严重" ⇒ 两者正交,不要混用。L3 的 `NO_ACTUATION` / `UNSUPPORTED_BODY` 是 `severity="warning"` + `fatal=False`(今天就是 `warn()`)。
- **代价与风险**:
  - 22 个错误码的消息模板化是一次**手工搬运**,约 150 行;会碰 `verify.py`(**受保护文件**)。缓解:模板化是**纯重构**(渲染出来的 `message` 文本保持逐字不变 ⇒ 现有负例断言 `t.contains(blob, expect_value)` 仍然命中)。
  - `verify.py` 的 sha256 会变 ⇒ `docs/BASELINE.md` §6.2 的表格要更新,并在 ADR 里写明"文本不变,只加结构"。
  - 风险:模板里的 `%s` 顺序错了会渲染出怪句子。缓解:模板渲染加一个**自检** —— 渲染后若还有未替换的 `%s`/`%n`,抛错(而不是输出半成品)。
  - 性能:零(渲染只发生一次)。
- **最小试点**(当天可做):
  1. 新建 `kernel/simspace/messages.py`,**只搬 3 个码**:`DIM_MISMATCH`、`PARAM_OUT_OF_RANGE`、`OVER_CONSTRAINED`。
  2. `verify.py`:`Diagnostic` 加 `severity`/`template`/`tokens`;`err()` 支持 `tokens=` 参数,渲染逻辑写成 `render(code, tokens)`。
  3. 改 3 个对应的 `err()` 调用点传 `tokens=[...]`。
  4. `kernel/tests/cases/test_negative.py`:给 `negative_L2_dim_mismatch` 补断言 `d["template"]` 非空且 `d["tokens"]` 里有 `"N*m"`;再断言 `d["message"]` **文本未变**(与改动前一致)。
  5. 跑 `python3 -m simspace.cli selftest --filter negative`。
- **不变量/基线影响**:
  - **不改既有语义**(渲染文本逐字不变 ⇒ 负例与基线全绿)。
  - 触碰受保护文件 `verify.py` ⇒ 需要 **ADR-0027(诊断消息目录与 severity/level 正交)**;该 ADR 要写明"`ir.py`/`registry.py`/`lower.py`/`engine.py` 仍不动,只有 `verify.py` 做了文本不变的重构",并更新 sha256 表格。
  - 与 ADR-0001(三层验证)不冲突:`level` 保留;只是**增加**了一个正交的 `severity` 维度。

---

### 增量 12:L3 静态可行性的消息改成"计数 + 具名清单",而不是散文

**为什么对我们有用**:我们今天 L3 报"机构过约束"时,消息是 `f"机构过约束: 平面自由度 = {m} < 0"`,外加一个 `hint=detail` 里的自由描述。Agent 拿到它能知道"过约束了",但**不知道是哪几个关节、哪几个实体造成的**。OpenModelica 在同一类检查上给的是**计数 + 具名清单**,这正好补上我们 `docs/DESIGN.md` §12.6 里反复出现的那类需求:Agent 拿到 FAIL 之后要知道**改哪一个**。

- **他们的做法**:
  - OpenModelica 的平衡性与结构奇异消息(`OMCompiler/Compiler/Util/Error.mo`):
    - `UNDERDET_EQN_SYSTEM`(`Error.mo:143`):"Too few equations, under-determined system. **The model has %s equation(s) and %s variable(s).**" —— 计数。
    - `OVERDET_EQN_SYSTEM`(`Error.mo:145`):"Too many equations, over-determined system. The model has %s equation(s) and %s variable(s)." —— 计数。
    - `STRUCT_SINGULAR_SYSTEM`(`Error.mo:147`):"Model is structurally singular, error found sorting equations\n%s\nfor variables\n%s" —— **两个具名清单**(方程清单、变量清单)。
    - `IMBALANCED_EQUATIONS`(`Error.mo:477`):"An independent subset of the model has imbalanced number of equations (%s) and variables (%s).\n**variables:\n%s\nequations:\n%s**" —— 计数 + **两个具名清单**。
    - `EQUATIONS_VAR_NOT_DEFINED`(`Error.mo:480`):"**Variable %s is not referenced in any equation** (possibly after symbolic manipulations)." —— 指出**具体的那个变量**。
  - Modelica 规范里"平衡"的定义(`chapters/classes.tex:1049`):"A `model` or `block` class is **locally balanced** if for each scalar type class T, the local number of T unknowns is identical to the local T equation size for all legal values of constants and parameters." —— 关键是**局部**平衡 + **按类型**分组的计数,不是一个总数。
  - Modelica 规范里连接器的"平衡限制"(`chapters/connectors.tex:621-630`):"the number of flow variables shall be equal to the **sum of degrees of freedom** over all potential variables" ⇒ 端口的自由度是**要配平的量**。
- **我们的落点**:
  - `kernel/simspace/verify.py` 的 `_planar_mobility()`(返回 `(mobility, detail)`)与 `OVER_CONSTRAINED` / `NO_ACTUATION` 两处 `err()` / `warn()`(`verify.py:417-427`);
  - `kernel/simspace/verify.py` 的 `RATIO_TEETH_INCONSISTENT`(`verify.py:414`)。
- **改成什么**:
  1. `_planar_mobility()` 不再只返回 `(m, detail_str)`,改返回**结构化账本**:
     ```python
     @dataclass
     class Mobility:
         bodies: List[str]            # 参与计数的刚体
         dof_per_body: int            # 2(平面)
         unknowns: int                # len(bodies) * dof_per_body
         constraints: List[Dict[str, Any]]   # 每条约束贡献的自由度
         loops: List[List[str]]       # 闭合回路(贡献额外约束)
         mobility: int                # unknowns - constraints
     ```
     `constraints` 的每一项:
     ```json
     {"relation": "j1", "type": "rigid_joint", "entity": "link1",
      "kind": "revolute", "dof_removed": 1, "note": "转动副去掉 1 个自由度"}
     ```
  2. 诊断改成:
     ```json
     {"level": "L3", "code": "OVER_CONSTRAINED", "path": "$.relations",
      "severity": "error", "fatal": true,
      "template": "机构过约束:平面自由度 = %s < 0(未知数 %s,约束 %s)",
      "tokens": ["-1", "6", "7"],
      "expected": ">= 0", "actual": "-1",
      "mobility": {"bodies": ["base","link1","link2"], "dof_per_body": 2,
                   "unknowns": 6, "constraints": 7, "mobility": -1,
                   "constraints_detail": [{"relation":"j1","dof_removed":1}, …],
                   "loops": [["base","link1","link2","base"]]},
      "hint": "回路 base→link1→link2→base 多约束了 1 个自由度;检查是否有冗余约束或重复关节"}
      ```
      ⇒ Agent 现在能直接回答"是哪条约束多算了一个自由度"。
  3. 顺带把 `RATIO_TEETH_INCONSISTENT` 也改成计数式:`tokens = ["2.0", "20", "40", "0.5"]`,消息模板 `"传动比与齿数不符: |z_in/z_out| = %s/%s = %s,但 |ratio| = %s"`。
  4. **`NO_ACTUATION` 的 `hint` 也要具名**:"机构自由度为 0 且无执行器" ⇒ 列出 `actuation` 关系为空这件事 + 自由度数。
- **代价与风险**:
  - `_planar_mobility()` 要重写成"逐关系记账"而不是"先求和再减"。**这会改变 `mobility` 的计算路径** ⇒ 有可能改变某些模型的判定值 ⇒ **可能影响基线**。
    **降级方案(强烈建议)**:第一版**保留现有 `mobility` 算法不变**,只在旁边**并行**记一份账本(`constraints_detail` / `loops`),用于消息与归因。⇒ 判定值不变 ⇒ 基线不变。
  - `loops`(闭合回路)检测是图算法,今天没有。**第一版可以先不填 `loops`**(留空数组),只填 `constraints_detail`。
  - 触碰受保护文件 `verify.py` ⇒ 需要 ADR 授权(同增量 11 的 ADR 可合并)。
  - 性能:可忽略。
- **最小试点**(当天可做):
  1. `verify.py`:加一个**旁路**函数 `_mobility_ledger(model) -> dict`,只做记账,**不参与判定**。
  2. `OVER_CONSTRAINED` 的 `err()` 改为传 `tokens=[str(m), str(unknowns), str(constraints)]`,并在 `kw` 里带上 `mobility=ledger`。
  3. `kernel/tests/cases/test_negative.py`:找一个能触发 `OVER_CONSTRAINED` 的模型(或在 `robot_arm` 上多加一条 `rigid_joint` 制造过约束),断言诊断里有 `mobility.constraints_detail` 且每项有 `relation`;并断言 `actual` 与改动前一致(**不回归**)。
  4. 跑 `python3 -m simspace.cli selftest --filter negative`。
- **不变量/基线影响**:
  - **不改既有语义**(第一版只加旁路账本,`mobility` 的值与 `actual` 字段不变 ⇒ 基线不变)。
  - 触碰受保护文件 `verify.py` ⇒ 与增量 11 合并到 **ADR-0027**。
  - 与 ADR-0001(分层验证)一致:L3 的**内容**变详细,层的位置不变。

---

### 增量 13:"零件库"条目的文件形态 —— 一个零件一个文件 + 顶层元数据 + 依赖声明 + 确定性排序

**为什么对我们有用**:ADR-0011(词汇库链接器)与 ADR-0012(基元与定律)已经定了"关系类型 = 原型、库 = 实现、链接器 = ABI",但**库条目在磁盘上长什么样**没定。今天的"库"实际上散落在三处:`registry.py`(关系类型与实现候选,Python 代码)、`examples/*.json`(场景)、以及尚未存在的零件目录。Agent 要"用一个零件"(比如"一对 20:40 齿轮"),得知道去哪儿找、这个零件依赖什么、它有哪些端口和实现候选、版本是多少。Modelica 用了 30 年把这套约定稳定下来了,我们可以直接抄形态。

- **他们的做法**:
  - **存储映射**:"Modelica defines a method for locating a package by providing **a standard mapping of package names to storage places**, typically file or directory locations in the file system."(`chapters/packages.tex:20`)
  - **目录层级映射**(`chapters/packages.tex:198-240`):
    - 一个包 = 一个目录,目录里必须有 `package.mo`;`package.mo` 定义该目录对应的包(通常含文档与图形信息);
    - 直接子目录(带 `package.mo`)属于同一存储层级;
    - **一个目录不能同时有 `A/` 子目录和 `A.mo` 文件**;
    - **`package.order`**:一个文件,每行一个类/常量名,用于**固定顺序**(因为目录列举顺序不保证);若内容与实际不完全匹配,顺序由工具决定且"a warning may be given"。(`packages.tex:239-241`)
  - **库条目 = 一个类**,长类定义长这样(取 MSL 真实条目):
    - `Modelica/Mechanics/Rotational/Interfaces/Flange.mo` —— **连接器**:
      ```modelica
      connector Flange "One-dimensional rotational flange"
        SI.Angle phi "Absolute rotation angle of flange";
        flow SI.Torque tau "Cut torque in the flange";
        annotation(Documentation(info="<html>…</html>"));
      end Flange;
      ```
      ⇒ 连接器 = **一小组有类型的量 + 哪些是 flow(能流过)**,外加人话文档。
    - `Modelica/Mechanics/Rotational/Interfaces/PartialTwoFlanges.mo` —— **接口/partial**:
      ```modelica
      partial model PartialTwoFlanges "Partial model for a component with two rotational 1-dim. shaft flanges"
        Flange_a flange_a "Flange of left shaft" annotation(Placement(...));
        Flange_b flange_b "Flange of right shaft" annotation(Placement(...));
      end PartialTwoFlanges;
      ```
      ⇒ **接口单独一个文件**,部件继承它。
    - `Modelica/Mechanics/Rotational/Components/Inertia.mo` —— **部件**:
      ```modelica
      model Inertia "1D-rotational component with inertia"
        extends Rotational.Interfaces.PartialTwoFlanges;
        parameter SI.Inertia J(min=0, start=1) "Moment of inertia";
        SI.Angle phi(stateSelect=stateSelect) "Absolute rotation angle of component";
        ...
        equation
          phi = flange_a.phi;  phi = flange_b.phi;
          w = der(phi);  a = der(w);
          J*a = flange_a.tau + flange_b.tau;
        annotation(Documentation(info="<html>…</html>"), Icon(...graphics...));
      end Inertia;
      ```
      ⇒ 部件 = 继承接口 + **参数(带 min/start + 单位类型)** + 状态量 + **方程** + 文档 + 图标。
  - **量与量纲分离**:MSL 用 `SI.Inertia` / `SI.Torque` 这种**带单位的类型**做参数类型,而不是裸 `Real`。
  - **库级元数据**(`chapters/annotations.tex:2078-2088` 的表):`version` / `conversion` / `uses` / `versionDate` / `versionBuild` / `dateModified` / `revisionId`。真实例子(`Modelica/package.mo`):
    ```modelica
    package Modelica "Modelica Standard Library"
    extends Modelica.Icons.Package;
    annotation(
      preferredView="info",
      version="4.2.0 dev",
      versionDate="20xx-xx-xx",
      dateModified = "2025-05-23 15:00:00Z",
      revisionId="$Format:%h %ci$",
      uses(Complex(version="4.2.0 dev"), ModelicaServices(version="4.2.0 dev")),
      conversion(noneFromVersion="4.1.0", …),
      Icon(…), Documentation(info="<html>…</html>"));
    ```
  - **依赖的显式声明**:`uses(Complex(version="4.2.0 dev"))` ⇒ "本库用到 Complex 的哪个版本"。
- **我们的落点**:
  - `kernel/simspace/registry.py`(关系类型 + 实现候选,当前是 Python 字面量);
  - 尚未存在的**零件库目录**(ADR-0011 提到的"词汇库链接器");
  - `kernel/simspace/ir.py`(模型文档里引用零件的方式)。
- **改成什么**:
  1. **目录布局**(照 Modelica 的存储映射):
     ```
     kernel/lib/
       package.order                    # 顶层零件的确定性顺序
       mecha/
         package.order
         gear.json                      # 一个零件 = 一个文件
         bearing.json
       robot/
         package.order
         arm.json
     ```
     规则:**一个零件一个文件**;目录里若没有 `package.order`,顺序由工具决定并给 warning(Modelica 的原话,直接抄)。
  2. **零件条目的 JSON 形态**:
     ```json
     {
       "schema": "simspace/part@1",
       "id": "mecha.gear.spur_pair",
       "version": "0.1.0",
       "doc": "外啮合直齿轮副:两个齿轮 + 一个 transmission 关系",
       "requires": ["simspace.rel.transmission@1", "simspace.rel.rigid_joint@1"],
       "ports": [
         {"name": "gear_a_shaft", "kind": "motion", "dim": [0,0,0,0,0,0,0], "required": true,
          "quantity": "Angle"},
         {"name": "gear_b_shaft", "kind": "motion", "dim": [0,0,0,0,0,0,0], "required": true,
          "quantity": "Angle"}
       ],
       "params": [
         {"name": "teeth_a", "dim": [0,0,0,0,0,0,0], "min": 3, "max": 500,
          "desc": "主动轮齿数", "source": "AGMA 2001-D93 表 3-1"}
       ],
       "entities": [{"id":"gear_a","kind":"link","dof":"lumped_rigid","props":{"teeth":"20"}}],
       "relations": [{"id":"gear_ab","type":"transmission","between":["gear_a","gear_b"],
                      "params":{"ratio":"-2"}}],
       "impls": ["mesh_tooth", "analytic_ratio"],
       "order": ["mecha.gear.spur_pair", "mecha.gear.helical"]
     }
     ```
     字段与 Modelica 的对应关系(写进 `docs/DESIGN.md` 的对照表):
     | Modelica | SimSpace |
     |---|---|
     | `connector` | `ports[]` + `flow` 标记(我们的 `direction: in/out/inout`) |
     | `partial model` | 一个只含 `ports`/`params` 的条目,`entities`/`relations` 为空 |
     | `extends` | `requires[]`(显式依赖)+ `extends`(继承另一个零件) |
     | `replaceable` / `redeclare` | `impls[]`(实现候选清单,与 `registry.py` 的 `Impl` 对应) |
     | `parameter SI.Inertia J(min=0, start=1)` | `params[]` 里的 `{name, dim, min, max, source}` |
     | `equation` | `relations[]`(声明契约)+ 实现里的方程 |
     | `quantity="Current"` | `ports[].quantity`(见增量 14) |
     | `uses(Other(version="x"))` | `requires[]` 里的 `"<id>@<version>"` |
     | `version` / `revisionId` | `version` / `revision` |
     | `package.order` | `package.order` |
  3. **顶层 `package.order` 的纪律**:零件列表的顺序必须稳定 ⇒ 新增 `kernel/lib/package.order`,内容是零件 id 的一行一个。**没有它就退化为目录列举顺序 ⇒ 列表不可复现** ⇒ 这正是 Modelica 加这个文件的原因(`packages.tex:239`)。
  4. **元数据必须可查**:每个零件条目都要有 `version` 与 `doc`;`params[].source` 记规格出处(对应 robowright 的 `sourced` kind,见增量 3)。
- **代价与风险**:
  - 这是**新增一个目录与一种文件格式**,不动 `registry.py`(`registry.py` 继续是"关系类型"的真源;零件文件是"实例/组合"的真源)。**两者职责不同**:关系类型是词汇,零件是零件。
  - 风险:两套真源(关系类型在 Python,零件在 JSON)会漂移 ⇒ 必须有**链接器自检**:零件里用到的每个 `relation.type` 必须在 `registry.RELATION_TYPES` 里;每个 `impls[]` 必须是对应关系类型的 `Impl`。这是一条 L1 诊断(新错误码 `UNKNOWN_PART_RELATION` / `UNKNOWN_PART_IMPL`)。
  - 库条目**不新增关系类型**(ADR-0002 的不变量)⇒ 零件只能用既有关系类型 + 既有实现。
  - 性能:无运行时影响。
- **最小试点**(当天可做):
  1. 建 `kernel/lib/` + `kernel/lib/package.order`。
  2. 写**一个**零件 `kernel/lib/mecha/gear.json`(把 `examples/gear_pair.json` 的齿轮部分抽出来),字段照上面的形态。
  3. 写一个链接器自检函数 `kernel/simspace/link.py::check_part(part) -> List[Diagnostic]`,校验关系类型与实现候选存在。
  4. `kernel/tests/cases/test_conclusions.py` 加 `conclusion_part_links_to_registry`:加载 `kernel/lib/mecha/gear.json`,断言 `check_part` 返回空诊断;再故意把 `relations[0].type` 改成 `"hyperdrive"`,断言返回 `UNKNOWN_PART_RELATION`。
  5. 跑 `python3 -m simspace.cli selftest --filter conclusion`。
- **不变量/基线影响**:
  - **不改既有语义**(新目录、新文件格式,内核不读它们)。
  - **不违反 ADR-0002**(不加关系类型)。
  - **需要新 ADR**:**ADR-0028(零件库的存储映射与条目形态)** —— 固化"一个零件一个文件""package.order 纪律""元数据字段清单""链接器自检"。

---

### 增量 14:端口的"物理量"(quantity)与量纲分离 —— 链接器据此判兼容

**为什么对我们有用**:我们的 `PortSpec`(`kernel/simspace/registry.py:26`)有 `kind`(force/torque/motion/…)与 `dim`(7 维量纲),L2 检查量纲。**但量纲相同不等于物理量相同**:Modelica 规范明确说 —— "variables with different **quantities** may be **unit-compatible**, as seen in the example of **work and torque**"(`chapters/connectors.tex:603`)。功(J)与力矩(N·m)量纲完全一样,却是两个不同的物理量,接在一起就是建模错误。零件库一旦存在(增量 13),Agent 手写端口时必然会碰到这类错;而我们的 L2 **抓不到**。另外 Modelica 的连接集规则给了一条更硬的约束:"In a connection set, all variables having non-empty `quantity` attribute must have **the same** `quantity`"(`chapters/connectors.tex:600-605`)。我们的关系是**有类型**的(不是无因果连接),所以这条规则的等价形式是:**关系的两端端口必须同物理量**。

- **他们的做法**:
  - `quantity` 是一个**字符串属性**,挂在变量/端口上,不是类型系统的一部分(`chapters/classes.tex:1451`、`:1487`:"The `quantity`-attribute is used to impose a constraint on connection sets")。
  - 规范把它做成**可含中缀信息**的字符串:"It is also possible to include **medium-information** in the quantity to detect connections between different liquids."(`connectors.tex:604`)⇒ 一个字符串同时承载"种类"和"介质"。
  - 连接集规则(`connectors.tex:600-605`):同连接集里所有非空 `quantity` 必须相同。
  - 连接器的自由度规则(`connectors.tex:621-630`):"the number of **flow variables** shall be equal to the **sum of degrees of freedom** over all potential variables" ⇒ 端口不只有类型,还有**自由度账**。
  - MSL 的实践:端口用**带单位的类型**:`SI.Torque tau`、`SI.Angle phi`、`SI.Inertia J`(`Modelica/Mechanics/Rotational/Interfaces/Flange.mo`、`Components/Inertia.mo`)⇒ "量"与"单位"绑定在类型上。
- **我们的落点**:
  - `kernel/simspace/registry.py` 的 `PortSpec` / `ParamSpec`;
  - `kernel/simspace/verify.py` 的 L2(量纲与端口检查);
  - `kernel/simspace/units.py`(7 维量纲向量);
  - 增量 13 的零件条目 `ports[]`。
- **改成什么**:
  1. `PortSpec` 增加一个字段:
     ```python
     @dataclass(frozen=True)
     class PortSpec:
         name: str
         kind: str
         dim: Dim
         direction: str = "inout"
         required: bool = False
         desc: str = ""
         quantity: str = ""      # ★ 新增:物理量,默认空 = 不参与检查
         dof: int = 1            # ★ 新增:该端口承载的自由度数(默认 1)
     ```
  2. **物理量词表**(新建 `kernel/simspace/quantities.py`,只放十几个,刻意小):
     ```python
     QUANTITIES: Dict[str, Dict[str, Any]] = {
         "Force":    {"dim": DIM_FORCE,   "aliases": ["力"]},
         "Torque":   {"dim": DIM_TORQUE,  "aliases": ["力矩"]},
         "Energy":   {"dim": DIM_ENERGY,  "aliases": ["功", "能量"]},
         "Angle":    {"dim": DIM_ANGLE,   "aliases": ["角度"]},
         "Velocity": {"dim": DIM_VEL,     "aliases": ["速度"]},
         "Power":    {"dim": DIM_POWER,   "aliases": ["功率"]},
     }
     ```
     ⚠️ 关键点:`Energy` 与 `Torque` **量纲相同但物理量不同** ⇒ 这正是我们 L2 现在**分不出来**的。
  3. **L2 新增一条检查**:`PORT_QUANTITY_MISMATCH`:
     - 情形 A(关系内部):关系的两端端口 `quantity` 都非空且不相等 ⇒ 报错。
     - 情形 B(零件链接):零件的某个端口 `quantity` 与所链接的关系端口 `quantity` 不相等 ⇒ 报错(这是增量 13 链接器自检的一部分)。
     - 检查顺序:**先比 `quantity`,再比 `dim`**。若 `quantity` 相同但 `dim` 不同 ⇒ 词表自身有问题 ⇒ 报 `INTERNAL` 诊断(不该发生)。
     - 情形 C(历史兼容):任一侧 `quantity` 为空 ⇒ **不报错**,只发一条 `NOTICE`(见增量 11 的 severity 维度)—— 这样存量关系类型不需要立刻补 `quantity`。
  4. **`dof` 与端口自由度账**:`PortSpec.dof` 默认为 1;`rigid_joint` 的 `reaction_force`/`reaction_torque` 是 1,`contact` 的 `normal_force`/`tangential_force` 各 1。**第一版只记录,不参与判定**(真正的"端口自由度平衡"要做,得先有 DAE 层,超出本轮)。
  5. `api.py` 的 `/api/v1/schema`(`api.py:54`)输出端口时**带上 `quantity` 与 `dof`** ⇒ Agent 自助发现能力清单。
- **代价与风险**:
  - `registry.py` 是**受保护文件**(`docs/BASELINE.md` §6.2)⇒ 加字段是加法,但要 ADR 授权 + 更新 sha256。
  - **真风险:存量关系类型的 `quantity` 全是空** ⇒ 第一版必须"空即不检查",否则 22 个负例与 6 份基线可能一起变红。**先补齐存量关系的 `quantity`,再开检查**,是这个增量的正确顺序。
  - 词表要**刻意小**(十几个)。词表一大,就会退化成"第二套类型系统",与 Modelica 一样把事情搞复杂。
  - 性能:零。
- **最小试点**(当天可做):
  1. `kernel/simspace/quantities.py`:放上表(先 6 个)。
  2. `registry.py`:`PortSpec` 加 `quantity: str = ""` 与 `dof: int = 1`(**只加字段,不改任何现有值**)。
  3. **先只给 `transmission` 关系的两个端口补 `quantity`**:`torque_in`/`torque_out` → `"Torque"`,`speed_in`/`speed_out` → `"Velocity"`。
  4. `verify.py` L2:加一条检查,但**只在两端 `quantity` 都非空时比较** ⇒ 存量不受影响。
  5. `kernel/tests/cases/test_negative.py` 加 `negative_L2_port_quantity_mismatch`:构造一个 `transmission`,把 `torque_out` 的 `quantity` 改成 `"Energy"`(临时改 registry 的默认值做测试)⇒ 断言命中 `PORT_QUANTITY_MISMATCH` 且诊断里 `expected="Torque"`、`actual="Energy"`。
  6. 跑 `python3 -m simspace.cli selftest --filter negative`。
- **不变量/基线影响**:
  - **不改既有语义**(存量 `quantity` 为空 ⇒ 不触发新检查 ⇒ 22 个负例与 6 份基线不变)。
  - 触碰受保护文件 `registry.py` ⇒ 需要 **ADR-0029(端口物理量与自由度:quantity 词表与检查规则)**(可与增量 13 的 ADR-0028 合并,但建议分开:一个是"库形态",一个是"类型规则")。
  - 与 **ADR-0002**(不加关系类型)一致:加的是**端口属性**,不是新类型。
  - 与 **ADR-0012**(基元与定律)一致:端口的物理量是**原型的一部分**,与"关系类型 = 原型"的划分一致。

---

# ⑤ 按落地成本排序的 10 条(先做哪几条)

排序依据:**改动面小 → 立刻能验证 → 不碰受保护文件优先 → 不改既有语义优先**。

| # | 增量 | 落地成本 | 为什么排这个位置 |
|---|---|---|---|
| 1 | **增量 3** 假设 = 模型变更账本 | **极小**(半天) | 只改 `certificate.py` + `run.py`;直接堵住"增益标定偏差 120 倍但证书里只字未提"这个最大的证据黑洞;第二步才碰 `lower.py` |
| 2 | **增量 1** 容差带 + `INDETERMINATE` | **小**(半天) | 纯后处理;基线里已有容差,搬进证书即可;填 ADR-0014 留的空 |
| 3 | **增量 4** `Judgement` + `detail` | **小**(1 天) | 只改 `certificate.py` + `probes.py`;让证书从"结论"变成"结论 + 最近观测" |
| 4 | **增量 9** 可观测量目录(kind / 索引域 / 按需计算) | **小–中**(1 天) | 新建 `observables.py`,不碰 `registry.py`;自检用例能当天抓出 `Impl.provides` 与观测表的不一致 |
| 5 | **增量 8** CLI `--json` + 退出码表 | **小–中**(1 天) | 退出码重分配是唯一的行为变更,但影响面极小;Agent 集成收益最大 |
| 6 | **增量 2** 谓词的时间窗口 / 不变量 | **中**(1–2 天) | 消掉 `joint_margin_final` 已知缺口;但要小心"默认取法"的语义分歧,必须默认不变 |
| 7 | **增量 5** 证据包 + `simspace replay` | **中**(1–2 天) | 我们比 robowright 简单(无外部输入),但要新增两个 schema 与一个命令 |
| 8 | **增量 11** 诊断消息目录化 | **中**(2 天) | 22 个错误码要手工搬成模板;碰受保护文件 `verify.py`(文本须逐字不变) |
| 9 | **增量 12** L3 账本化 | **中**(1–2 天) | 与增量 11 同一批改;第一版只做旁路,判定值不动 |
| 10 | **增量 13 + 14** 零件库形态 + quantity | **中–大**(3–5 天) | 要建目录、链接器、自检;但它是增量 6(自动生成用例)与跨工具互操作的前置 |

**排最后的 4 条**(成本更高或依赖更前面):增量 6(自动生成用例,依赖增量 5 的 `run.json`)、增量 7(跨档一致性,依赖多个档位可跑)、增量 10(接触行级诊断,可能要碰 `engine.py` 这个受保护文件)。

**建议的第一周组合**:增量 3 → 增量 1 → 增量 4 → 增量 8。四条加起来不到 3 天,产出是:**证书开始说"我在什么前提下、用什么容差、最后一次观测到什么"**,以及 **CLI 变成 Agent 可直接消费的机器接口**。

---

# ⑥ 与已有 ADR 的冲突 / 需要新 ADR 的清单

## 6.1 与现有 ADR **不冲突**(可直接落地)

| 增量 | 相关 ADR | 为什么不冲突 |
|---|---|---|
| 1 | ADR-0014(不确定性) | ADR-0014 §决策 2 明确要求"证书要带不确定性声明""引入一个新的判定状态",并把"具体形态待实现时定"留空 ⇒ 本增量是**填空**,不是改决策 |
| 2 | ADR-0005(运动学 vs 动力学)、BASELINE §4 | 只加"取法"维度,不改变档位选择;默认取法不变 ⇒ 既有结论不变 |
| 3 | ADR-0003(证书三要素)、ADR-0016(NASA-STD-7009B) | 三要素(witness/evidence/attribution)不动;`assumptions` 从散文变结构,并**补上** ADR-0014 §决策 3 要求但至今未实现的 provenance ⇒ 与 ADR-0016 的 "Input Pedigree / Data Pedigree" 映射更一致 |
| 4 | ADR-0015(判定函数一等公民) | ADR-0015 §2 要求"可观测量可扩展"、§备选 明确"让 Agent 写 Python 回调"**只能作为调试旁路** ⇒ 本增量**只做 `Judgement` + `detail`,不开放任意回调注册**,与该取舍一致 |
| 5 | ADR-0014 §决策 3/§6 | 正是 ADR-0014 §决策 3(provenance)与 §决策 6(重放稳定性进回归基线)的落地 |
| 7 | ADR-0016 §决策 4 | 正是"换档必须伴随档间差异的显式度量"的落地;ADR-0016 §备选已写"不承诺跨实现一致",本增量按档位分别锁定,一致 |
| 8 | ADR-0015 §1 | ADR-0015 §1 把我们的定位定为"编译器 + 测试 + CI(确定性退出码)+ 物理 + 判定 API" ⇒ 退出码表是这条的补齐 |
| 9 | ADR-0015 §2、ADR-0011(实现晶格) | 把 `Impl.provides` 从"文档"变成"可执行的请求依据",与 ADR-0015 §2 同向 |
| 10 | ADR-0003、ADR-0008 | 只把 witness 从"时刻 + 关系"细化成"时刻 + 关系 + 接触行",三要素不减 |
| 11 | ADR-0001(三层验证) | `level` 保留;只**增加**一个正交的 `severity` 维度 ⇒ 三层结构不动 |
| 12 | ADR-0001 | L3 的**内容**变详细,层的位置不变 |
| 13 | ADR-0001(不加模块)、ADR-0011、ADR-0012 | 零件是"实例/组合",关系类型仍是"词汇" ⇒ ADR-0002 的不变量不破 |
| 14 | ADR-0002、ADR-0012 | 加的是**端口属性**,不是新关系类型;与"关系 = 原型"一致 |

## 6.2 **需要新 ADR**(建议编号,标题已拟好)

| 建议编号 | 标题 | 覆盖的增量 | 触发的"保护"问题 |
|---|---|---|---|
| **ADR-0017** | 证书容差带与 `INDETERMINATE` 判定态 | 1 | 证书 schema 变;`verdict` 值域扩大;需同步 `docs/BASELINE.md` §1 |
| **ADR-0018** | 谓词的时间窗口与不变量语义(`mode`/`window`/`hold_s`) | 2 | 模型文档新增可选字段(靠 `Predicate.raw` 承载,`ir.py` 不动) |
| **ADR-0019** | 假设 = 模型变更账本(`assumptions` 结构化 + `lower.py` 留痕) | 3 | `assumptions` 元素类型变;触碰受保护的 `lower.py`(只加 `provenance` 字段)⇒ 需更新 sha256 表格 |
| **ADR-0020** | 判定结果的标准形态:`Judgement` 与 `detail` | 4 | `evaluate_assertion` 签名变;证书新增 `detail` |
| **ADR-0021** | 证据包格式与可重放性(`simspace/run@1`、`simspace/replay@1`、`replay` 命令) | 5 | 产物目录结构变化;落地 ADR-0014 §决策 3/§6 |
| **ADR-0022** | 回归用例的自动生成与生成物纪律 | 6 | 测试目录结构变化;用例数变化;明确"生成物不进主线基线" |
| **ADR-0023** | 跨档位一致性记录与三态裁决(`passed`/`failed`/`rejected`) | 7 | 新基线目录形态;须写明"fmi-cross-check 已归档 ⇒ 不追求全跨引擎一致" |
| **ADR-0024** | CLI/HTTP 的机器可读契约与退出码表 | 8 | **退出码重分配是行为变更**(现状 2 = 有 FAIL,改为 2 = 静态检查失败、6 = filter 未匹配)⇒ 同步 `docs/BASELINE.md` §0 |
| **ADR-0025** | 可观测量目录:kind、索引域与按需请求 | 9 | 新增 `observables.py`;`Impl.provides` 变成可执行约束 |
| **ADR-0026** | 接触级诊断的行约定与见证点(2D 版) | 10 | 见证点结构变;可能需触碰受保护的 `engine.py` |
| **ADR-0027** | 诊断消息目录与 severity/level 正交;L3 账本化 | 11、12 | 触碰受保护的 `verify.py`(文本须逐字不变)⇒ 需更新 sha256;建议**两个增量合并成一份 ADR**,因为改的是同一批调用点 |
| **ADR-0028** | 零件库的存储映射与条目形态 | 13 | 新目录 `kernel/lib/`;链接器自检;`package.order` 纪律 |
| **ADR-0029** | 端口物理量与自由度:`quantity` 词表与检查规则 | 14 | 触碰受保护的 `registry.py`(只加字段)⇒ 需更新 sha256 |

## 6.3 **需要显式提醒的三条风险**(写进对应 ADR 的"后果"段)

1. **退出码重分配(增量 8)**是本轮唯一**破坏已有脚本**的改动。必须写进 ADR-0024,并在 `docs/BASELINE.md` §0 与 README 同步。
2. **受保护文件清单**(`docs/BASELINE.md` §6.2 的五个 sha256)会被增量 3(`lower.py`)、11/12(`verify.py`)、14(`registry.py`)触碰。
   建议在这三条 ADR 里统一写明:**"只增字段/只做文本不变的重构,既有数值与判定逐位不变"**,并**在同一批次里更新 sha256 表格 + 重跑全部 43 个用例 + 逐条核对 6 份基线快照**。
3. **`fmi-cross-check` 已归档**(最后提交 2022-02-10)这条负面证据必须写进 ADR-0023:
   "跨实现一致"在工业界长期做不下去 ⇒ 我们的目标是**按档位分别锁定**,不是追求所有后端给同一答案。
   同理,robowright 自己在 `replay.py:186` 也写明某些引擎的物理**不是逐位可重复**的 ⇒ 增量 5 的 `replay` 必须**先只对内置引擎承诺 `identical`**,对外接后端只能说 "within tolerance"。

---

## 附:本次未覆盖 / 没查到的

| 项 | 状态 |
|---|---|
| OpenModelica 编译流水线的**完整阶段顺序**(平衡→索引约简→结构奇异→代码生成)在代码里的确切调用点 | **部分没查到**。OpenModelica 仓库在 2026 年重构了目录(`Compiler/ModelicaCompiler/Source` → `OMCompiler/Compiler/FFrontEnd` 等),我用 GitHub API 按目录列举定位到了 `Util/Error.mo`、`Util/ErrorTypes.mo`、`Util/ErrorExt.mo`、`FrontEnd/DAE.mo`、`FrontEnd/CheckModel.mo`,但**没有定位到发出 `IMBALANCED_EQUATIONS` / `UNDERDET_EQN_SYSTEM` 的那个函数**(GitHub 全树 API 超时,未能逐文件搜索)。⇒ 要定位请看 `OMCompiler/Compiler/FFrontEnd/FGraph.mo` 与 `FFrontEnd/FGraphBuild.mo`(`OMCompiler/Compiler/FFrontEnd/`),或直接 grep `IMBALANCED_EQUATIONS` / `UNDERDET_EQN_SYSTEM`。**本文件引用的都是消息模板本身(已核实),不依赖调用点。** |
| robowright 的 `mcp_server.py`(给 Agent 用的 MCP 工具契约) | 本轮**未读**。若要做"Agent 直接调我们的判定 API",这一份值得单独看。 |
| newton-cli 的 `run-script` 逃生通道(Route B) | 已知存在(`README.md` "Route B"),本轮**未细读**其产物契约。ADR-0015 §备选已经把它定为"调试旁路",不需要额外设计增量。 |
| Modelica 规范里"局部平衡"的完整判定算法 | `chapters/classes.tex:1049` 给了定义(按类型分组、局部),具体算法在 OpenModelica 的 front-end(见上表)—— **未完全核实**。 |
| MSL 的 `Modelica.Units.SI` 类型体系 | 只确认了 MSL 用 `SI.Torque` / `SI.Inertia` 这类带单位类型(见 `Components/Inertia.mo`);其**完整定义**在 `Modelica/Units.mo`(96 KB),本轮未读。 |
