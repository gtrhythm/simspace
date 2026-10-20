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

---

## 3. 四路调研结论

(调研线 D 见下;A/B/C 待补。)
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
