# 调研:类似系统与可借鉴的实现(2026-10)

> 目的:回答四个问题 —— ①我们设计的这套系统**是否已有很好的实现**?②若没有,**为什么**?
> ③有哪些类似系统?有没有综述?④**该搜什么**?别人怎么做的、缺点在哪?
>
> 方法:四个并行调研 agent(多保真与证据化 / 求解器 ABI 与共仿真 / 可扩展物理语言 / Agent 用仿真),
> 加上主线自查(arXiv API、GitHub API、FMI 3.0.2 规范原文)。
> **所有结论都带 URL;区分【有据】/【推断】/【存疑】。**

---

## 1. 检索词表(可直接拿去搜)

按"机制"搜,而不是按"系统名"搜。带 ★ 的是最该先跑的。

### 1.1 多保真 + 自动选档(我们的核心机制)
★ `multi-fidelity simulation model selection` · `variable fidelity simulation` · `adaptive fidelity simulation`
`model fidelity selection cost accuracy` · `multi-fidelity model validation uncertainty quantification`
`goal-oriented model analysis` · `goal-oriented model order reduction` · `model abstraction simulation`
`simulation abstraction reduced order modeling survey`

### 1.2 证据化 / 可复核结论
★ `simulation result provenance` · `traceable simulation results` · `simulation certificate`
`model credibility assessment NASA-STD-7009` · `SOTIF ISO 21448` · `ISO 2626 simulation`
`assumption-based simulation` · `witness point verification` · `simulation V&V evidence chain`

### 1.3 求解器 ABI / 可插拔后端
★ `Functional Mock-up Interface FMI 3.0 specification` · `FMU co-simulation master algorithm macro step`
`Open Simulation Interface CosiBus` · `High Level Architecture HLA simulation`
`solver plugin interface simulation` · `pluggable physics engine backend` · `simulation scene schema`

### 1.4 共仿真 / 分区 / 多速率
★ `partitioned co-simulation Jacobi coupling` · `loose coupling macro step stability`
`multi-rate co-simulation` · `implicit partitioned coupling` · `additive Schwarz partitioned`
`co-simulation error indicator macro step selection` · `FMU early return partial results`

### 1.5 退化 / 内变量(磨损损耗)
★ `internal variable constitutive model` · `Lemmon internal variables` · `Kachmar Cook glass model`
`continuum damage mechanics Chaboche` · `Miner fatigue rule` · `Archard wear law`
`viscoplastic internal variable multi-scale` · `degradation coupling slow fast`

### 1.6 可扩展语言 / 库范式
★ `Modelica component library` · `Modelica external functions C interface` · `FMI 3.0`
`Drasil knowledge-based modeling` · `Assimilator Modelica model composition` · `MIT Phys programming language physical computing`
★ `MLIR dialect extensibility` · `LLVM pass plugin` · `Rust trait object plugin` · `Julia multiple dispatch package`
`declarative simulation language survey` · `physical programming language`

### 1.7 规则化 / 知识化建模(和我们"用户写律"最像的一支)
★ `rule-based simulation modeling` · `knowledge-based simulation modeling NASA` · `K-based simulation`
`SimBase` · `modeling by rules CAE` · `modeling knowledge base reuse`

### 1.8 Agent 用的仿真 + 仿真器自身的可信度
★ `physics simulator for LLM agents` · `simulation-based verification LLM agent`
`Genesis physics engine robotics` · `NVIDIA Isaac Lab` · `ManiSkill` · `differentiable physics simulator`
★ `fuzzing physics engines` · `simulation engine conformance testing` · `differential testing of simulators`
`metamorphic testing physics simulation` · `digital twin traceability simulation`

### 1.9 综述与标准
★ `survey multi-fidelity simulation` · `survey modeling and simulation languages` · `survey physics simulation engines`
`survey verification and validation simulation` · `survey digital twin`
标准:FMI / Modelica / OSI(CosiBus) / HLA / SOTIF / NASA-STD-7009 / ASME V&V-20 / ISO 10303 AP242

---

## 2. 自查:最接近的三个"工业标准"先例

### 2.1 FMI 3.0.2(2024-11-27)—— 事实上就是"求解器 ABI + 分区调度"的标准
来源:https://fmi-standard.org/docs/3.0.2/ ;工具清单(200+ 工具支持):https://fmi-standard.org/tools/

- **形态**:ZIP 容器(FMU)+ **C API** + `modelDescription.xml`(变量/单位/能力标志/模型结构)。
- **三种接口类型**:Co-Simulation(CS,自带求解器)/ Model Exchange(ME,外部求解器负责积分)/
  **Scheduled Execution(SE)**。
- ★ **SE 几乎就是我们 A6 想做的东西**:把"模型分区(model partition)"暴露出来,
  由 **importer 侧的调度器**分别激活各分区;"to more exactly control timing of events and
  evaluation of model partitions across FMUs"(**Clocks** 机制)。
  → **"分区 + 交换 + 外部调度"在工业界已被标准化过**;我们不是发明,是要把它和"声明式 IR + 证据"结合。
- ★ **宏步是原生的**:CS 里 `fmi3DoStep` 的通信步长 `h_i = t_{i+1} - t_i`,并有
  **`lastSuccessfulTime`** 与 **Early Return**(求解器在这一步失败 → 返回已完成的部分与时间点)
  ⇒ 这正是我们要的"后端在宏步边界失败"的语义。
- **能力清单**:`modelDescription.xml` 里的 capability flags(能否插值、输出导数阶数等)
  ⇒ 我们"后端能力清单"的先例。
- **端口/端点**:**terminals**(语义分组变量,便于连接兼容信号)⇒ 我们"带量纲端口"的先例。
- **设计原则里几条值得抄**:Simulator independence / Processor-OS independence / Semantic versioning /
  小运行时开销 / **Hide data structure**(FMI *刻意不规定* 数据结构布局)/
  **Explicit signature**(函数签名显式,便于编译期检查)/ **Error handling**(统一错误通道)。
- **FMI 明确不覆盖的**:一般 DAE、多体专用特性、轨迹优化的参数导数。
  ⚠️ **"Hide data structure" 与我们"SoA + 批量维"的决定相反** —— 这是一个真实取舍:
  FMI 选可移植性,我们选批量化/GPU 友好。要在文档里写清我们为什么偏离。

### 2.2 Modelica / FMI 的"库"范式 —— 我们"零件库 + 实现晶格"的原型
- `modelica/ModelicaStandardLibrary` ⭐626、`lbl-srg/modelica-buildings` ⭐357、`OpenModelica/OpenModelica` ⭐1451
  ⇒ **"类型 + 可复用库"这套范式被验证过、可复制**。
- Modelica 的 **external functions**(C/Fortran 接口)= "用户把外部代码接进来"的最早工业先例。
- `modelon-community/PyFMI` ⭐227 / `ThummeTo/FMI.jl` ⭐96 / `NTNU-IHB/FMI4j` ⭐39
  ⇒ FMU 可从 Python/Julia/Java 驱动 ⇒ **跨语言 ABI 是可行的、被工程化过的**。

### 2.3 GPU/批量物理与 Agent 生态(实现层竞品)
| 项目 | ⭐ | 特点 |
|---|---|---|
| `google-deepmind/mujoco` | 15.7k | 通用物理引擎 |
| `isaac-sim/IsaacLab` | 8.4k | 多物理/渲染统一,RL 框架 |
| `NVIDIA/warp` | 7.2k | GPU 加速仿真框架 |
| `newton-physics/newton` | 5.8k | 基于 Warp 的 GPU 物理引擎 |
| `google/brax` | 3.2k | 巨型并行刚体 |
| `mani-skill/ManiSkill` | 3.4k | GPU 并行操作基准 |
| `mujocolab/mjlab` | 3.2k | Isaac Lab API + MuJoCo-Warp |
| `google-deepmind/mujoco_warp` | 1.6k | MuJoCo 的 GPU 版 |
| Genesis 生态(`genesis-nyx` ⭐141、`genesis_docker` ⭐53) | — | ⚠️ 网上流传的"统一 43+ 物理引擎"**在现行文档里查不到**(现为 8 个求解器类)⇒ 该说法【已过时/存疑】 |
| `severian42/Proteus-The-Genesis-LLM` | ⭐25 | ★ **"LLM + Genesis"实验平台** —— 与我们的定位最接近的公开尝试之一 |

### 2.4 Modelica 协会的"配套件"—— 四个与我们几乎一一对应的标准/实践

来源:https://github.com/modelica (组织仓库清单,2026-10-20 检索)

| 仓库 | ⭐ | 它是什么 | 对我们的意义 |
|---|---|---|---|
| `ModelicaSpecification` | 161 | Modelica 语言规范。README 自述:建模 **cyber-physical systems**,"supporting **acausal connection of components** governed by mathematical equations to facilitate **modeling from first principles**" | ★ **"从第一性原理建模"+"因果无关连接"** —— 我们主张的两条,在 Modelica 的自我描述里已经存在。"acausal"(连接不预设因果方向)正是我们不变量 3"只用局部量、禁全局状态查询"的另一种说法 |
| `dcp-standard` + `DCPLib` | 0 / 57 | **Distributed Co-Simulation Protocol**:master 工具 + slave(仿真器)API,`DCPLib::Ethernet` 支持 **UDP/IPv4 或 TCP**,slave 描述用 XML(`dcpx`) | ★ **"分区 + 跨机/跨进程求解器"已有现成标准可对齐**(我们的 A6/B3 应对齐它,而不是自造词汇) |
| `fmi-cross-check` | 47 | **跨工具一致性测试套件**:各工具提交自己的 FMU 与运行结果,互相比对 | ★ 我们的"基线快照 + 跨实现比对"的工业先例。⚠️ **但该仓库目前处于归档状态**("temporarily archived while we're reworking the FMI Cross-Check process")⇒ "跨实现一致"这件事在工业界长期难做,是个重要信号 |
| `Modelica-Compliance` | 29 | **语义合规测试套件**:每个用例一个模型,用 `annotation(__ModelicaAssociation(TestCase(shouldPass=true|false)))` 标注"应当成功/应当失败" | ★ **我们的"预期失败基线"(`shouldFail` 语义)有直接先例**;作者的动机也一致:"让对规范的不同解读变得具体" |
| `ssp-standard.org` | 14 | SSP:系统结构与参数化(组件接口与架构) | Fragment / 零件库的**接口契约**范式 |

(其余调研结论待补入 §3 以下各节。)


### 2.5 覆盖矩阵:SimSpace 想要的 11 项能力 × 各生态

图例:✓ 成熟 / ◐ 部分或形态不同 / ✗ 缺 / — 不适用

| 能力 | Modelica + FMI | CAE 商业(Ansys/Simulia) | FEM 多物理(LS-DYNA/Abaqus) | GPU 物理(mujoco/Isaac/Newton/Genesis) | RL 栈(MJX/Brax) | robowright | newton-cli | **SimSpace(目标)** |
|---|---|---|---|---|---|---|---|---|
| 1 声明式 IR(可 diff/版本化) | ✓ | ◐ | ◐ | ◐(MJCF/USD;Genesis 无) | ◐ | ◐ | ✓ JSON recipe | ✓ |
| 2 量纲当类型(7 维) | ✓ | ◐ | ◐ | ✗ | ✗ | ✗ | ✗ | ✓ |
| 3 分层静态验证(ms 级) | ◐ 编译期静态分析 | ◐ | ◐ | ✗ | ✗ | ◐ | ◐ | ✓ L1/L2/L3 |
| 4 **目标导向保真度选择** | ✗ | ◐ ROM(人工选) | ✗ | ✗ | ✗ | ✗ | ✗ | ✓ **目标** |
| 5 **证据化判定**(数值/阈值/裕度/witness/假设/归因) | ✗ | ✗ | ✗ | ◐ Newton observables | ◐ reward | ◐✓ trace+replay | ◐ schema 输出 | ✓ **目标** |
| 6 **用户/Agent 可定义的判定函数** | ◐ assert/方程 | ✗ | ✗ | ✗ | ✗ | ◐ expect() | ◗ | ✓ **目标** |
| 7 零件库 + 接口契约 | ✓✓ 最强 | ✓✓ | ◐ | ◐ 资产 | ◐ | ◐ | ◗ | ✓ 目标 |
| 8 可插拔求解器后端 + 能力清单 | ✓✓ FMI | ◐ | ◐ | ◐ 引擎内 | ◐ | ◐✓ 多后端 | ◐ | ✓ 目标 |
| 9 分区共仿真(宏步/跨机) | ✓✓ CS/SE/DCP | ✓✓ | ✓✓ | ✗ | ✗ | ✗ | ✗ | ✓ 目标 |
| 10 开放状态通道 + 用户律 | ◐ 方程可写 | ◐ 材料库 | ✓✓ **UMAT/VUMAT 用户材料模型** | ✗ | ✗ | ✗ | ✗ | ✓ 目标 |
| 11 批量/超算吞吐 | ◐ | ✓✓ | ✓✓ | ✓✓ | ✓✓ | ✗ | ✗ | ⚠ **不该自己做** |

**读这张表的三个结论**:
1. **分块覆盖,整体未被覆盖** —— 每一行都有成熟实现,但**没有任何一行同一列的组合是完整的**;
   尤其 4/5/6 三行(目标导向选档 + 证据化判定 + 用户可定义判定函数)**在所有列里都是空白**。
2. **"用户写本构律"最成熟的先例不在 DSL 里,而在 FEM**:
   UMAT/VUMAT(用户材料模型)+ Modelica 的方程/external function。
   ⇒ ADR-0013 的"律是一等公民"不是新发明,是**把 FEM 的成熟做法搬进声明式 IR**,并补上"律的静态检查与报错"。
3. **"可插拔后端 + 能力清单"已有两个成熟先例**(FMI、robowright 的多后端),
   而"证据语义层"**无人做** ⇒ 我们的差异化不在物理,在**判定与证据**;
   ⇒ 因此**自己写物理引擎是最不该自己做的部分**(第 11 行我们最弱、别人最强)⇒ B3(ABI)+ 外接后端是**必选项**。

---

## 3. 四路调研结论

四条线全部完成:A 多保真与证据化(§3.6)、C 可扩展物理语言(§3.5)、D Agent 用仿真(§3.4)、B 求解器 ABI 与共仿真(§3.7)。

### 3.6 多保真选档 + 证据化(调研线 A)

**核心结论**:**goal-oriented 谱系与我们概念同源**(都以"为某个输出选模型"为中心),
但只做到了**空间/网格层级**的自适应换模(atomistic↔continuum),**没有**"多保真档 + 自动调度 + 判定证书"三者合一的成熟系统。
多保真 UQ 社区有"自动选档"(但选的是统计代理或 MC 采样层级);证据化侧有 NASA/SOTIF/GSN 三套**人工**制度;**三者互不集成**。

**goal-oriented 谱系**(与我们最同源,粒度不同)
- Oden & Prudhomme 2001,goal-oriented 误差估计与自适应 FEM:https://doi.org/10.1016/S0898-1221(00)00317-5
- Vemaganti & Oden 2001,局部建模误差 + goal-oriented 自适应建模:https://doi.org/10.1016/S0045-7825(01)00217-1
- ★ Bauman, Oden, Prudhomme 2009,**Goals algorithm**(自动决定哪里用原子模型、哪里用连续模型):https://doi.org/10.1016/j.cma.2008.10.014
- Oden, Prudhomme, Bauman, Chamoin 2009,跨尺度误差控制总纲:https://doi.org/10.1093/acprof:oso/9780199233854.003.0010
- Janon, Nodet, Prieur 2015,goal-oriented 降阶误差估计:https://doi.org/10.1007/s10915-015-0127-z
- Bui-Thanh, Willcox, Ghattas 2007,goal-oriented model-constrained reduction:https://doi.org/10.1016/j.jcp.2006.10.026
- Willcox 2013《Goal-Oriented Inference》综述:https://doi.org/10.1137/130913110
- ⚠️ 本次四路检索**未能确认**"Hagedorn"署名的 goal-oriented 论文,也未确认常被引的
  *Model-aware model reduction*(Zaki–Qiu–Willcox 2015)记录 ⇒ 引用前需自行核对。

**多保真 UQ**
- Peherstorfer, Willcox, Gunzburger 2016,**Optimal Model Management**(为每个样本选保真层以最小成本):https://doi.org/10.1137/15M1046472
- Kennedy & O'Hagan 2001(把模型形式误差正规化为 **model discrepancy δ(x)**,是我们"假设/归因"最接近的数学对象):https://doi.org/10.1111/1467-9868.00294
- Dvurecenska et al. 2018,输出"**模型可接受的概率**"的验证度量(最像我们的"判定+置信"):https://doi.org/10.1098/rsos.180687
- 综述:Peherstorfer/Willcox/Gunzburger 2018 SIAM Review https://doi.org/10.1137/16M1082469;Fernández-Godino 2023 https://doi.org/10.3934/acse.2023015;MFBO 综述 2025 https://doi.org/10.2514/1.J063812

**证据化侧(全部是"制度",不是"运行时自动判决")**
- ★ **NASA-STD-7009B**(2024-03-05)《Standard for Models and Simulations》:
  "establishment, recording, and maintenance of M&S processes and products to enforce **transparency, repeatability, and traceability**";
  能力评估因子(Data Pedigree / Verification / Validation / Technical Review / Process Management)
  与**结果评估因子**(Use / Input Pedigree / **Uncertainty Characterization** / **Results Robustness** / Technical Review / Use Process Management)分级
  → https://standards.nasa.gov/standard/NASA/NASA-STD-7009
- ★ **GSN / SCSC 保证案例**:verdict + 证据 + 假设 的结构化论证 —— **是我们证书结构最接近的既有标准**(安全工程领域 20+ 年):
  https://scsc.uk/gsn ;元模型 https://doi.org/10.1016/j.jss.2019.05.013
- **SOTIF ISO 21448:2022**:https://www.evs.ee/en/iso-21448-2022 (预期功能不足 + 触发条件 + 场景论证 + 残余风险)
- ★ **运行时验证 = 假设 → 见证点 → 判定** 的成熟机制:
  ModelPlex(CPS 模型对物理系统的运行时校验)https://doi.org/10.1007/s10703-016-0241-z ;
  层次合同验证 https://doi.org/10.1109/SEFM.2008.28 ;
  monitor-based runtime contract https://doi.org/10.1109/SIES.2014.7087332 ;
  合同状态机(端口契约)https://doi.org/10.1145/3644033.3644381
  ⇒ **"谓词即合同 + monitor 判违约"是我们最该引用的学术先例**
- **Provenance**:OPM / W3C PROV https://openprovenance.org/ ;科学仿真中的 provenance https://doi.org/10.1007/11890850_5 ;Kepler https://doi.org/10.1007/978-3-642-02279-1_21
- **模型文档**(不是判定证书):Model Cards https://doi.org/10.1145/3287560.3287596

**★ 两条对我们最有杀伤力的结构性发现**
1. **"保真度"本身没有公认定义与度量**(FEF 2002:社区内不存在公认的 fidelity 定义与测量方法,
   https://doi.org/10.1109/SIMSYM.2001.922122)⇒ 自动选档缺少可比较的误差函数,只能拿**代价**做代理。
   **我们管它叫"保真度",实际用的是 tier/代价** ⇒ 这是一个需要正视的命名与度量问题(ROADMAP Q15)。
2. **严格误差界与"换模"互斥**:goal-oriented 的后验误差界依赖伴随/可微性,
   而**换保真档会破坏可微性** ⇒ 最需要界的时候界不可用,只剩概率/区间型置信。
   ⇒ 我们的"换档"必须伴随**档间差异的显式度量**,否则证书里的数值在换档后不可比(ROADMAP Q15)。

### 3.5 可扩展物理语言与库范式(调研线 C)

**直接回答"离『用户自定义状态变量 + 演化律 + 静态检查 + 结构化报错』最近的是谁"**:
**没有单一工作同时具备四要素**,现有世界是拼图:

| 要素 | 最强实现 | 缺什么 |
|---|---|---|
| 端口/关系类型化 + 守恒 | **FMI 3.0.2** 的 `Terminal`/`terminalKind`/`matchingRule`(直接引用 Modelica 连接器类型) | 只管边界,不管内部律 |
| 7 维量纲 | **FMI 3.0.2 §2.4.3**:`BaseUnit` = 七个 SI 指数(kg,m,s,A,K,mol,cd)+ rad + factor/offset | 只在 FMU **元数据**层,不进语言类型系统 |
| 用户可写新状态/新律 | **Modelica 3.7**(新 `model`+`der(x)`+新 `function`);**NASA 的 rule-based 路线(Loci)** | Modelica 的 unit 只是字符串、参数域只有运行期 `assert`;Loci 是代码合成器不是运行时 |
| 编译期结构化诊断 | **MLIR**(dialect verifier + Diagnostic Infrastructure) | 编译器领域,非物理 DSL |

**Modelica(规范最新为 3.7 / 2026-05-19,master 3.8-dev,无 4.x;https://specification.modelica.org/)**
- **package = 零件库**:规范明写"a standard mapping of package names to storage places" ⇒ **一零件一文件**;
  `protected` 做信息隐藏。https://github.com/modelica/ModelicaSpecification/blob/master/chapters/packages.tex
- **换自己的组件 = `replaceable` / `redeclare`**:https://github.com/modelica/ModelicaSpecification/blob/master/chapters/inheritance.tex
- **external functions = "用户接外部代码"的先例**:`external "C"` / `external "FORTRAN 77"`;
  关键限制:**参数只能是 component references / 标量常量表达式 / 数组的 size** ⇒ 无闭包、无任意回调
  ⇒ 与我们的不变量 5 一致。https://github.com/modelica/ModelicaSpecification/blob/master/chapters/functions.tex
- ★ **"不能读全局状态"有行业级形式化**:函数默认 `pure`,`impure` 须显式标注,
  且"impure 函数调用出现在方程组中是错误" ⇒ 我们不变量 3 的外部佐证
- ★ **量纲:Modelica 语言层没有量纲代数**:`unit` 只是**字符串属性**;无量纲检查、无量纲代数;
  只有 `quantity` 属性用于连接集上的物理量约束 ⇒ **我们的 7 维量纲类型系统是真差异化**
  (FMI 也只把它放在元数据层)
- ★ **编译期只查三样**:①平衡性("A tool shall verify the locally balanced property")
  ②索引约简(DAE→微分代数)③结构奇异性。
  **不查量纲、不查参数域**(`min/max` 默认 ±最大浮点,只有运行期 `assert(cond,"自由文本")`),
  **报错是自由文本字符串,无结构化诊断** ⇒ 我们的 L2/L3 结构化诊断是差异化
  https://github.com/modelica/ModelicaSpecification/blob/master/chapters/classes.tex

**FMI 3.0.2 的量纲格式**:"Unit definition consists of the exponents of the seven SI base units kg,m,s,A,K,mol,cd,
the exponent of rad, and optionally a factor and an offset" ⇒ **我们的对外交换格式应对齐它**
https://fmi-standard.org/docs/3.0.2/

**Drasil(McGill)**:从稳定知识库生成全部软件制品,目标是"reduce knowledge duplication and improve traceability";
知识条目 = 概念(Physics/Math/Thermodynamics/SolidMechanics…),另有 `TraceabilityGraph`/`TraceabilityMatrix`
⇒ 可借鉴"**每个零件/律带来源与溯源图**"。https://jacquescarette.github.io/Drasil/ ;
Szymczak/Smith/Carette 2016 https://doi.org/10.1145/2897676.2897680
(⚠️ "surrogacy" 一词本次未能在可访问页面中核实,标注存疑)

**Assimilator / Airbus 案例**:Fritzson 组《An Aeronautic Case Study for Requirement Formalization and
Automated Model Composition in Modelica》:"Building complex systems from models that have been developed
separately **without modifying existing code**… automating dynamic system model composition" ⇒ 我们的 Fragment 组合
https://ep.liu.se/en/conference-article.aspx?series=ecp&issue=118&Article_No=99 (DOI 10.3384/ecp15118911)

**MIT Phys / Cairn / MicroModelica**:本次容器内 ACM DL / dblp / sics.se 等多处 403,
**未能逐字核实**(标注存疑);但其"物理类型带量纲 + 嵌入式反应式"的思路值得后续单独查证。

**"扩展不改核心"的编译器范式(最关键参照)**
| 手段 | 机制 | URL |
|---|---|---|
| LLVM pass plugin | 外部 CMake 插件导出 `llvm::PassPluginLibraryInfo`,核心用 `HANDLE_EXTENSION` 注册点装载 | https://llvm.org/docs/WritingAnLLVMNewPMPass.html |
| ★ **MLIR dialect** | "Dialects are the mechanism by which to engage with and extend the MLIR ecosystem";ODS 定义 op/attr/type + **Constraints(静态约束)+ verifier + canonicalization**;另有 "Extensible dialect"(运行时注册 op) | https://mlir.llvm.org/docs/DefiningDialects/ |
| ★ **MLIR Diagnostic Infrastructure** | 结构化错误(等级/位置/notes)—— 正是我们要的那层 | https://mlir.llvm.org/docs/Diagnostics/ |
| Rust trait / Haskell typeclass / Julia multiple dispatch / TS declaration merging | 抽象行为 + 编译期实例求解 / 方法表运行时可扩展 / 合并声明扩展类型层 | rust-lang / onlinereport / docs.julialang.org / typescriptlang |

**共性【推断】**:(a) 核心暴露**稳定的扩展点/注册表**;(b) 静态检查**下沉到新增层**(trait bound、typeclass 实例、dialect verifier);
(c) 错误由**新增层**产出(MLIR diagnostic)⇒ 可结构化;(d) 关键:**扩展是编译期,不是"运行时把新公式塞进解释器"**。

**反例(封闭扩展点的代价)**:Box2D 的形状是**固定工厂函数集合**、碰撞过滤是位掩码
(`categoryBits/maskBits`,**弱类型**,非声明式关系类型);Bullet 靠 C++ 子类化 `btCollisionShape`。
⇒ 我们的关系类型必须是**声明式 + 类型化**,不能退化成位掩码或工厂函数。
https://box2d.org/documentation/ ;https://pybullet.org/

**"用户可扩展且带类型"的最好成熟例子:Blender 几何节点** —— 类型化 socket
(`NodeTreeInterfaceSocketBool/Int/Float/String/Vector/Color/Geometry/Menu`)+
`GeometryNodeSimulationInput/Output`(用户自定义模拟域)+ Python API 注册新节点组。
https://docs.blender.org/api/current/

**NASA 的 rule-based / knowledge-based 路线(与我们"用户写律"最同源的一支)**
- NASA STI:*Rule-based simulation models*(Nieten & Seraphine)—— NASA 官方把"规则化建模"当作与"过程式建模"对立的范式:
  http://hdl.handle.net/2060/19910011381 (元数据 https://openalex.org/W780951866)
- ★ **Loci**(Luke & George 2005):*Loci: a rule-based framework for parallel multi-disciplinary simulation synthesis*,
  J. Functional Programming 15(3):477–502 —— "borrows heavily from rule-based systems for relational database models",
  **用户写"规则"描述实体/关系,框架合成并行 CFD 代码**:https://doi.org/10.1017/S0956796805005514
- 【推断】Loci/规则化路线的卡点:产出是**生成代码**不是运行时;规则语言有"实体-属性"类型但
  **无量纲、无参数域、无前提证明**;规则与"连接语义/守恒"的对应是隐式的。
  ⇒ 它是我们"关系=原型 + 律可插拔"最接近的**思想来源**,但工程形态是生成器而非声明式运行时。
### 3.4 面向 Agent 的仿真 + 证据(调研线 D)

**核心结论**:**没有任何系统做到"Agent 反复提问物理工程问题 → 每次回答都带可复核证据(数值+阈值+裕度+见证点+假设+归因)"**。
引擎层已经"够好"且被 NVIDIA / DeepMind / Genesis 占满;缺的是**跨引擎统一的"证据语义层"** ——
把求解器诊断量(接触力、残差、关节力矩)提升为**带容差声明、可复算、可溯源**的判定对象。

**三个最接近的公开尝试**
| 项目 | 形态 | 距离 |
|---|---|---|
| `robowright` (github.com/JeremiahM37/robowright,0★,pre-alpha) | ★ Playwright 式的机器人测试:`expect(scene["cube"]).to_be_at_rest()`,断言自动重试直到物理追上;失败留下**可拖拽 trace + bit-for-bit replay**;自动生成回归测试;后端 MuJoCo/PyBullet/Drake/Genesis/Isaac Sim | **几乎就是我们 A0 做的事**(断言 + 回归 + trace),但对象是机器人,没有自然语言问句层、没有阈值/裕度/归因 |
| `newton-cli` (github.com/Terry-cyx/newton-cli,0★,pre-alpha) | agent-native CLI:**JSON recipe 即模型**(可 diff/版本化),`--json` 输出带 schema,确定性退出码 | **我们的 CLI + JSON 输出契约**的同类物,方向精准 |
| `PowerAgentBench-SS` (arXiv 2606.18789) | 明确定义 agent 接口 / tool contract / **evidence log**,指标含 "evidence-backed recall" | 稳态电力潮流/DC 热 N-2;是 benchmark 不是服务,无物理见证点、无假设账本 |

**引擎侧的可插拔性(实测)**
| 系统 | 能否让用户写自己的求解器 | 数据模型 | 备注 |
|---|---|---|---|
| **Newton**(NVIDIA/Warp) | ★ **可以**:继承 `SolverBase` 自写 Warp kernel | USD + ModelBuilder | ★ 最接近"证据":**Solver Observables**(`contact_f`/`body_qdd`/`body_parent_f`/`qfrc_actuator`)—— 接触/约束级的逐步诊断,天然可映射成我们的 witness point |
| MuJoCo / MJX | 引擎插件(actuator/sensor/passive force/SDF,C 写),**但不能替换积分器** | **MJCF XML → 编译成 `mjModel`**(真声明式 IR) | MJX-Warp **不支持自动微分**且"暂无计划" |
| Genesis | 求解器集**固定**(Rigid/MPM/FEM/PBD/SPH/SF/Tool/Kinematic)+ Coupler(IPC/SAP);扩展点=external module/Recorder/Sensor/viewer plugin,**没有用户自写求解器** | Python 两阶段 describe→build,**无可序列化场景 IR** | 交互调试能查看**接触点/坐标系**(最原始的"见证点") |
| Isaac Sim / Isaac Lab 3.0 | PhysX 闭源,无用户求解器 | USD Physics/PhysX schemas(声明式)+ Kit 扩展 | Isaac Lab 3.0 已多后端(Newton/OVRTX/OVPhysX/Isaac Sim) |
| Warp | 本身就是"用户写 kernel" | 无(编程框架) | |
| Brax | 四 pipeline 可换 | MJCF | ⚠️ **已弃用为物理引擎**(0.13 起只维护 `brax/training`) |

**★ 最关键的一条实测(直接冲击我们的设计)**
> arXiv 2610.00008:同一场景重放 1000 次产生 **584 个不同的 audit-chain 哈希**;作者的对策是**把接触物理关掉(mocap)**才得到字节级一致。
> ⇒ **高保真接触与字节级可复现当前互斥。**

这条同时解释了我们 A0 的一个既有决定(基线用"结论一致 + 数值容差"而不是"逐位一致"),
并且意味着:**证书不能只给点值,必须带不确定性/容差声明** —— 否则"可复核"在高保真档不成立。
(已落成 `docs/adr/0014-reproducibility-vs-evidence.md`。)

**可微 ≠ 可复核**:Genesis 官方文档自述部分接触路径无梯度、SAP coupler 不传梯度、
`requires_grad` 下禁用 hibernation、长时域梯度 "vanish or explode";
浮点非结合性 + kernel 选择导致跨机器不可复现(arXiv 2506.09501 / 2609.25624 / 2609.17380)。
⇒ **可微后端与"证据化证书"当前不兼容**(梯度最多当"提示",不能当"证据")。

**仿真器自身的可信度(少有人做)**
- `IcFuzz`(arXiv 2608.06088):首个 Isaac Sim fuzzing,LLM 语义阶段分割 + 多级变异 + 多臂 bandit,4 个月挖 11 个 bug
- 变形测试:arXiv 2602.22579(VLA 机器人)、arXiv 2608.07533(MetaSpace)
- ★ **差分测试(拿两个物理引擎互相对拍)—— 未查到专门工作**【空白】(检索到的差分测试集中在 FPGA/EDA/海洋模型)
- 标准:ASME V&V 20-2009(CFD/传热)、V&V 10(固体力学)、V&V 40(核工业风险框架)、VVUQ 1-2022(术语)、VVUQ 50(模型生命周期)、VVUQ 60(计算物理仿真软件选型问卷)
- 综述:https://en.wikipedia.org/wiki/Verification_and_validation_of_computer_simulation_models

**与"证书"沾边的邻近工作(可借鉴)**
- 仿真 + 断言 + 形式验证互证:arXiv 2208.05273
- ★ **由仿真轨迹生成屏障证书(barrier certificate)**:arXiv 1804.03973
- 仿真实验的 provenance 模式复用:arXiv 2109.06776
- WorldSolver(arXiv 2610.08720):Execution Checks / Visual Fidelity / Physical Plausibility 三维评分
- Symbolic Intermediaries(arXiv 2505.17607):把仿真数值轨迹转成符号表达式供 LLM 批判
- Agent-MD(arXiv 2608.07637):显式状态记录 + provenance-aware 续跑
- STEP AP242(ISO 10303-242):含 "Design to Manufacturing simulation" 数据交换、Kinematics、Requirements,
  **但没有"验证证据/证书"实体类**【推断】—— 说明连标准都没把"证据"当一等公民


---

### 3.7 求解器 ABI 与分区共仿真(调研线 B)

**核心结论:缺的不只是一个 API 约定,而是一层独立、可移植的「耦合清单(coupling manifest)」。**
FMI 明确声明耦合算法不在其范围内;OSI/HLA 都不解决数值耦合;只有 preCICE 的 XML 事实上做到了,
但它绑定自己的运行时与进程模型,**不与模型文档同体**。

**FMI 3.0 的关键"非目标"(逐条有据)**
| 我们要的能力 | FMI 3.0 的实际情况 |
|---|---|
| 耦合拓扑 | ★ 原文:**"The co-simulation algorithm itself is not part of the FMI standard."** 耦合图是**导入器的私有配置** ⇒ 不可移植、不可版本化、不可由模型作者书写 |
| 宏步/耦合方案 | 只有通信点 `t_i` 与通信步 `h_i`;**没有** explicit/sequential/implicit、Jacobi/GS、subiteration 上限、松弛因子、收敛判据的标准字段 |
| 能力清单 | ★ **粒度错位**:FMI 的 capability flags 是 **API 特性级**(`canGetAndSetFMUState`/`providesDirectionalDerivatives`/`canHandleVariableCommunicationStepSize`/`mightReturnEarlyFromDoStep`/`hasEventMode`…),**不描述"此后端能表达哪些关系与 DOF 剖面"** ⇒ master 无法在运行前做拓扑合法性检查或自动降级 |
| 超时/取消 | ★ **CS 无取消 API**(FMI 2.0 的 `fmi2CancelStep` 已删);抢占回调只在 SE 且只在**单个 FMU 内部** |
| 确定性/随机种子 | ★ 规范**无 seed 字段、无"是否 bit-reproducible"声明** |
| 结构化错误 | 只有 status 枚举 + `fmi3LogMessage` 文本日志 ⇒ master 无法知道"是哪个分区、哪个交换量、哪种不收敛(残差多大/迭代几次)" |
| 进程/部署 | FMI 3.0 **删除了异步模式**,明说应交由实现者用独立进程/线程替代 ⇒ 子进程/远程/超算批处理**完全不在标准内** |
| 分区 | 有 model partition + Clock,但 Clock 优先级**只在一个 FMU 内有效**,跨 FMU 排序由导入者负责;**不含端口/交换量/宏步/松弛语义** |

**OSI(ASAM OSI,V3.8.0)与 HLA(IEEE 1516)**:OSI 定"消息内容"(自动驾驶感知:ground truth/sensor data/traffic command),
HLA 定"时间受管的分布式联邦基础设施"(federation/RTI/时间管理)—— **都不定义端口交换语义、耦合方案、收敛/松弛**。
⇒ **OSI 与 FMI 互补而非竞争**;HLA 是"联邦"而非"耦合"。
https://opensimulationinterface.github.io/osi-antora-generator/asamosi/latest/specification/index.html ;https://standards.ieee.org/ieee/1516/6229/

**分区耦合的数值做法(可直接引用的判据)**
- 权威综述:Degroote et al., *Partitioned Simulation of Fluid-Structure Interaction*, Arch. Comput. Methods Eng. 2013 — https://doi.org/10.1007/s11831-013-9085-5
- Jacobi vs Gauss-Seidel 强耦合:Matthies & Steindorf 2003 — https://doi.org/10.1016/S0045-7949(02)00409-1
- 定点迭代 + 动态松弛:Küttler & Wall 2008 — https://doi.org/10.1007/s00466-008-0255-5
- ★ **稳定性判据**:Lorentzon & Revstedt, *On stability and relaxation techniques for partitioned FSI*, Eng. Rep. 4(10) e12514 (2022,开放获取) — https://doi.org/10.1002/eng2.12514
  原文要点:稳定性主要由 **mass ratio(附加质量比)** 与一个依赖**附加质量算子特征值**的结构因子决定;
  不稳定源于结构低频柔性模态 ⇒ 需 Dirichlet–Neumann 交换 + BGS + 松弛
- 宏步/微步多时间步:Brun et al., FEAD 2014 — https://doi.org/10.1016/j.finel.2014.04.005
- 多速率协同仿真分类:Hafner, SIAM J. Sci. Comput. 2022 — https://doi.org/10.11128/fbs.39

**★ preCICE = 事实标准(不是标准)**。它的 XML 就是完整的声明式耦合描述:
`<coupling-scheme:serial-explicit|parallel-explicit|serial-implicit|parallel-implicit|multi>`、
`<participants>`、`<exchange data mesh from to>`(**交换量绑定在"边"上**)、
`<time-window-size>`(=宏步)、`<max-time-windows>`、`<max-iterations>`、
`<relative-convergence-measure>`、`<acceleration:constant|aitken|IQN-ILS|IQN-IMVJ>`、
`<m2n:sockets|mpi>`(进程/跨机,甚至 exchange-directory);`multi` 明确**禁止两个隐式方案组合**、循环依赖会死锁。
https://precice.org/docs/configuration/basics/coupling/ ;https://precice.org/docs/configuration/basics/acceleration/ ;
https://precice.org/docs/configuration/xml-reference/
适配器覆盖 CalculiX / OpenFOAM / SU2 / code_aster / deal.II / FEniCS / Dune / DuMuX / Nutils / gismo
https://precice.org/docs/adapters/overview/
另:**mosaik**(Python 场景 API,声明式拓扑图 + "Tiered Time" 多时间尺度)https://mosaik.readthedocs.io/en/latest/ ;
**OpenSim**(组件+连接器;⚠️ `Presolve` 在当前 opensim-core 已不存在,等价位置是 `Component::finalizeConnections`)https://github.com/opensim-org/opensim-core

**退化/损伤作为内部状态变量(数值上就是"带历史的标量")**
- 内部变量理论本体:Bammann 1984 https://doi.org/10.1016/0020-7225(84)90105-8 ;
  Krieg, Swearengen & Jones 1987 https://doi.org/10.1007/978-94-009-3439-9_5 ;
  Rosakis et al. JMPS 2000(塑性功分配)https://doi.org/10.1016/S0022-5096(99)00048-4
- ★ **慢动力学 + 内部变量**(最贴近"快慢两尺度"):Benjamin, Favrie, Lombard & Chiavassa 2017,
  *Nonlinear waves in solids with slow dynamics: an internal-variable model* — https://doi.org/10.1098/rspa.2017.0024
- 速率/温度历史依赖的内部状态:McDowell 1998 — https://doi.org/10.21236/ada358500
- 损伤力学:Chaboche 1988/1993/1995 https://doi.org/10.1115/1.3173662 ;
  Ladevèze 1995 https://doi.org/10.1007/bf00356486 ;
  疲劳作为内部变量(CDM):Davila, Camanho & Rose 2005 https://doi.org/10.1177/0021998305046452
- Miner 疲劳法则 1945 https://doi.org/10.1115/1.4009458 ;Archard 磨损定律 1953 https://doi.org/10.1063/1.1721448
- 两尺度(宏观快/微观慢)耦合的数值策略:Redeker, Magnus & Eck, JCP 2013 https://doi.org/10.1016/j.jcp.2012.12.025 ;
  preCICE "Micro Manager"(跨尺度 adaptivity + 两级并行)https://precice.org/docs/tooling/micro-manager/adaptivity/

★ **关键判断(有强证据支撑)**:文献里"慢损伤分区 × 快结构分区"的耦合**全部是逐框架手写**
(FE² 式两尺度迭代 / preCICE Micro Manager / CDM 疲劳后处理);
**没有任何标准把"带历史的内部状态变量"提升为一等可交换对象** ——
在 FMI 里,损伤变量只是 FMU 内部的连续状态,跨分区只能当普通 output 变量传,语义要自己约定。
⇒ **这正是 ADR-0012/0013 想要的"开放状态通道"在工业界没有先例 ⇒ 是真空白,也是真机会。**

**商业工具**:多求解器循环迭代 + 收敛控制确实有(Siemens Simcenter / SIMULIA Abaqus),
但**耦合拓扑、宏步、松弛因子通常藏在 GUI/工作流配置里,不在用户的模型文档中** ⇒ 没有可移植的声明式规范。

## 4. 为什么至今没有一个"完美实现"(综合判断)

**结论:不是没人想到,而是三个要素分属三个不同的产业,组合起来的产品化动机不足;而且其中两个要素在工程上彼此冲突。**

1. **三要素分别成熟,没人同时买单**
   - 多保真/降阶:CAE 商业软件有(例:Ansys Fluent 的 **Reduced Order Models** —— 把高保真 CFD 折成 ROM 供系统设计用,
     https://www.ansys.com/products/fluids/ansys-fluent),但**封闭、逐产品集成、面向设计迭代**,不是"按问题自动选档 + 出证据"。
   - 证据化/可信度:NASA-STD-7009(模型可信度评估)、SOTIF(ISO 21448)、ISO 2626 有方法论,
     但它们是**流程与文档规范**,不是运行时自动产出的、可被 Agent 消费的结构化证书。
   - 可插拔 ABI:FMI 已是工业标准(200+ 工具),但它是为**工具集成**设计的(模型交换/变量/单位/能力标志),
     不是为"声明式 IR + 目标导向选档 + 证据"设计的。
   ⇒ 三者各自都有成熟方案,**组合起来的产品化动机不足**。

2. **"按问题自动选保真度"与"可复现/可签核"在工程上冲突**:工业界更愿意让工程师**显式选择**档位
   —— 因为要签核、要复现、要追责;自动选档在合规场景反而是风险("谁为选错负责?")。
   这解释了为什么 goal-oriented model reduction 在学术界做了二十年,产品里却少见。

3. **证据化与"快"冲突**:每条判定都带 witness / assumptions / attribution ⇒ 存储、传输、渲染都变重;
   而面向 Agent 的场景恰恰最看重"迭代快"。

4. **开源生态有断层**:物理引擎世代(GPU/JAX:mujoco / brax / warp / Isaac / ManiSkill)与
   建模语言世代(Modelica / FMI)在事实上不重叠 —— 前者没有"保真度选择"与"证据证书"的概念,
   后者没有面向 Agent 的交互接口。**把两边接起来需要同时懂两套的人,这正是稀缺之处。**

5. **"跨实现一致"在工业界也长期悬而未决**:FMI Cross-Check(各工具提交 FMU 与结果互相比对,
   https://github.com/modelica/fmi-cross-check)目前**处于归档状态**("正在重构流程")。
   连"两个主流工具对同一 FMU 给出同一结果"这件事都难做 ⇒ 我们"不同档位/不同后端给出一致结论"的
   目标应当**按档位分别锁定**,不要一上来追求跨实现一致。

6. **需求本身很新**:"给 Agent 用的仿真"这波需求(RL 环境、世界模型、仿真驱动的 Agent 验证)
   基本是 2024–2026 才成型的;此前没有足够驱动力。

**旁证(公开生态的空白)**:以 GitHub 检索 "LLM + 物理仿真平台"、"simulation-based verification LLM agent physics"、
"agent simulator structured feedback physics reasoning" 等组合,命中的基本是零星实验项目
(最接近的是 `severian42/Proteus-The-Genesis-LLM` ⭐25,自述为 "experimental platform that combines
the power of LLMs with the Genesis physics engine")——
**"面向 Agent、每次回答都带可复核证据的物理仿真"这个位置,公开实现基本是空的。**

---

## 5. 对 SimSpace 的启示:该直接借鉴什么,哪些可能是伪需求

### 5.1 该抄的(而且能对齐工业界,不是自造)
| 机制 | 抄谁 | 怎么落到 SimSpace |
|---|---|---|
| 宏步语义 + 失败点回传 | **FMI CS**:`h_i = t_{i+1}-t_i`、`lastSuccessfulTime`、**Early Return** | B3 的 ABI:后端在宏步边界失败时返回"已完成到 t"+"错误码",与工业界语义一致 |
| 分区 + 外部调度 + 时钟 | **FMI SE(Scheduled Execution)** + **Clocks** | A6 的分区共仿真**直接对齐 SE 词汇**(model partition / scheduler / clock),避免自造名词 |
| 后端能力清单 | FMI `modelDescription.xml` 的 capability flags | B3 的 capability manifest 格式照抄其字段思路 |
| 端口/端点 + 单位 | FMI `terminals` + Physical Units | 我们已有(带量纲端口),补"端口匹配规则"即可 |
| 显式签名 + 统一错误通道 | FMI 设计原则(Explicit signature / Error handling) | ADR-0013 的"律的签名 + 结构化报错"直接沿用这个风格 |
| 库范式(类型 + 可复用库) | **Modelica**(MSL ⭐626、buildings ⭐357、OpenModelica ⭐1451) | 我们的"零件库 + 实现晶格"已是同构;库条目的元数据(版本/依赖/适用域)照 Modelica package 的做法 |
| 用户写外部代码接进来 | **Modelica external functions** + **FMU**(PyFMI ⭐227 / FMI.jl ⭐96) | ADR-0011 的"实现可插拔"有成熟先例与工具链 |
| 静态分析(平衡方程/可解性) | Modelica 编译器 | 继续把 L2/L3 往"静态可判定"压;律变自由时靠**签名**守住 |

### 5.2 要克制的(可能是伪需求)
- **"完备/图灵完备"**:调研没有人在追求"表达一切物理" ⇒ 别把完备性当目标,
  坚持"**形式封闭 + 内容开放**"(ADR-0011/0013)——这是可证伪、可工程化的版本。
- **超算批处理共仿真**:FMU 的 CS/SE 生态里**没有**"远程批处理分区参与同一时间轴"的成熟实践
  ⇒ 我们的 `offline` 形态应定位为**受限/实验性**(宏步显式),别当主线投入。
- **隐式分区耦合**:代价高(全局线性求解),工程收益窄 ⇒ 先显式 + 松弛 + 宏步准则,隐式只留接口与声明。
- **"通用力"式基础原语**:会让静态检查与证据区分度一起崩塌 ⇒ 保住带语义的关系类型(ADR-0012 已记)。
- **自造名词**:分区、调度、时钟、宏步、错误码 —— 能对齐 FMI 就对齐,别造私有词汇
  (私有词汇的代价:Agent 的世界模型、外部工具、学术界都无法接上)。

### 5.3 一处明确的**有意偏离**(要写进文档)
FMI 的设计原则里明确写着 **"Hide data structure"** —— FMI *刻意不规定* 模型数据的内存布局,以求可移植。
而我们为了 GPU 批量化,**必须**把 scene 定成 SoA + 批量维(ADR-0011 §2)。
⇒ 两者不能同时满足。我们的取舍:**偏离只发生在布局层**(接口仍是 FMI 式的显式签名与显式字段),
这样"换个后端/换个语言"仍然可行,而"批量/GPU"才拿得到。

---

## 6. 补充(2026-10-21,C2 表达力论证带回来的外部对照)

> 本节只写**与 C2 案例集直接相关**的几条。
> 每条标注:**有先例 / 无先例 / 本次未能核实**。
> 完整论证见 [`expressiveness/cases.md`](./expressiveness/cases.md)与
> [`expressiveness/criterion.md`](./expressiveness/criterion.md);决策见 ADR-0030。

### 6.1 "沉默禁令"(DEC 的 D3 后半句)—— **部分有先例**

| 外部做法 | 先例 | 对我们的意义 |
|---|---|---|
| **未知属性/字段 ⇒ 报错** | MLIR 的 dialect/attribute 注册与诊断机制(§23.2 已引):**未注册的 attribute 不是"忽略",是诊断** | 我们 L1 的"未知顶层段 ⇒ 报错"是**抄 MLIR**,不是自创(缺口 N2) |
| **语言级"未知选项报错"** | LLVM/Clang 的 `-Wunknown-arguments`、Python 的 `SyntaxError: unexpected keyword argument` | 同上:用户拼错字段名必须**响亮** |
| **全函数/无部分函数(totality)检查** | 依赖类型语言(Idris 的 totality checking、Haskell 的 `-Wall`/`-Werror`)把"这里可能不终止/可能无定义"**静态标出来**,而不是让它在运行时沉默 | 这是 DEC D3/D6 最接近的学术先例:**"可能没有答案"必须被标注出来** |
| **契约与前提显式化** | 运行时验证(monitor-based runtime verification,§3.6 已引):假设 → 见证点 → 判定 | 我们 `assumptions` 的四类结构化(ADR-0014)与之同族 |

⇒ **我们补的这一条(D3 的"沉默禁令")在外部有成熟先例**,不是本次发明;
**但在本项目里还没有一条机制在执行它**(缺口 N2/N13)。

### 6.2 "运行期拓扑变化"(断裂 / 接触集改变)—— **声明式模型语言里无先例**

- **本次核实(2026-10-21)**:Modelica 规范当前 master 分支(`modelica/ModelicaSpecification`)
  的全部章节 LaTeX 源码里,**有 `connect` 方程**(§"Equation Categories"明列 `connect`-equations),
  **但没有 `disconnect`** ⇒ **运行期"断开一条连接"不在 Modelica 语言里**。
- ⇒ **无先例(声明式侧)**:没有哪种主流声明式仿真语言提供"关系集合在运行期可变"的语义。
  Modelica 处理这类问题的实际做法是**换模型**(重实例化 / `redeclare` + `when`),
  而不是让关系集合本身变化。
- **相邻但不同领域的先例**:多体动力学里的"约束激活/去激活"(Gear–Gupta–Leimkuhler 型公式、
  不连续 DAE / 事件驱动多体)处理的是**同一批约束在运行期生效与否**,
  其数学对象与我们"关系集合可变"高度相似,但**它是数值方法,不是声明式语言**。
  ⇒ **这条线索值得 C1(降阶理论)轨道跟进**,但它**不能**直接抄成 IR 段。
- ⇒ 对我们的结论(案例 6/12):**要么显式拒绝(写进准入四问),要么自造一个"关系条件生效"段**
  —— **没有"照抄标准"这条路**。这是本次论证里最"孤独"的一条。

### 6.3 "内部状态 / 慢变量"(磨损、疲劳、塑性、相变)

- **有先例(计算力学)**:内部变量理论是固体力学的老传统(损伤力学、内变量塑性、Chaboche 型硬化、
  Coleman–Mandel 一系的"计算模型 + 内部变量"框架)。
- **但我们的用法与其不同**:那些框架把内部变量**嵌在材料本构里**(由材料本构自己积分);
  我们要的是**通用**的、可由用户律声明的、可被任何关系读取的通道(ADR-0013 的 z)。
- ⇒ **先例支持"内部变量是本构的合法组成",不支持"内部变量是语言的一等公民"** ——
  后者仍是我们的原创设计,也是 A7 轨道的赌注。

### 6.4 "实现承诺它能产出什么"(能力清单)

- **有先例,但粒度不够**:FMI 3.0.2 §2.4.2 的 capability flags 是 **API 特性级**
  (`canGetAndSetFMUState`/`providesDirectionalDerivatives`/…),**不描述"此后端能表达哪些关系与 DOF 剖面、
  能产出哪些可观测量"** ⇒ master 无法在运行前做拓扑合法性检查(§23.2 已引)。
- **我们补的**(ADR-0011 §3 / design-delta 增量 11):按**关系/剖面**粒度的能力清单。
- ⚠ **本次 C2 实测出一个新事实**:我们的 `Impl.provides` 与 `probes.py` 的实际产出**差 71%** ⇒
  **我们的"能力清单"今天也是一纸空文**。⇒ 这条"我们比 FMI 强"的说法**目前只有设计,没有实现**
  (缺口 N3;体检指标 M1)。
  ⇒ **教训**:能力清单这种"承诺型元数据",必须有**一条自动检查**把它钉在实现上,
  否则它会退化成"看起来很专业的注释"。

### 6.5 "保真度/档位的可比性"与"口径唯一真源"

- **有先例**:FEF 2002(社区内不存在公认的 fidelity 定义与测量方法,§3.6 已引)、
  Janon et al. 2015 / Vemaganti–Oden 2001(后验误差界依赖可微性,换模即失效)⇒ ADR-0016 已采纳。
- **本次新增的外部对照**:多保真误差估计里的 **"参考解" (reference solution) 与 "误差指示量" (error indicator)** 两分法
  —— 工业多保真框架(如 Bayesian multilevel / 两层 Monte Carlo)普遍要求
  **"高保真模型与低保真模型在同一量上的差异必须以同一口径度量"**。
  ⇒ 这支持 C2 案例 26 的诊断:我们缺的不是"多保真",而是**口径唯一真源**规则
  (同一个量不允许有两个数)(缺口 N14)。

### 6.6 明确**没有**先例的三处(C2 的原始贡献所在)

| 位置 | 为什么没有先例 |
|---|---|
| **"可判定证据闭包"作为表达力判据** | 现有体系里,Modelica/FMI 追求**可建模性**(能写出来),运行时验证追求**可判定性**(能裁决),CAFE/CAE 追求**可签核性**(文档齐)—— **没有把三者合成一条可证伪判据**;尤其没人把"沉默失败"单列为缺陷类型 |
| **"实现承诺的可观测量必须被自动校验"**(M1) | 能力清单在 FMI 里是**声明性**的,不由第三方校验;我们把它做成**可回归指标**是新的 |
| **"同一量在系统内部只允许一个口径"**(N14) | 多保真社区讨论的是**跨模型**误差,很少讨论**同一系统内部**两个诊断量互相矛盾;我们的案例 26 是新问题 |

### 6.7 本次**未能**核实的条目(诚实记录)

- arXiv / Crossref / 官方 PDF 在本次会话的网络环境下不可达(仅 `api.github.com` 可用),
  ⇒ §6.2 里关于"约束激活/去激活"的多体动力学文献**未给出具体引用**,
  需要在 C1(降阶理论)或 D1(文档审校)轨道补齐具体出处;
- Modelica 规范 master 的具体章节号与版本号未逐条核对(只核实了"无 `disconnect`"这一事实);
- FMI 3.0.2 的 capability flags 清单沿用 §3.6 的既有结论,本次未重新逐条核对。
