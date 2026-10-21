# SimSpace — 面向 Agent 调度的多保真仿真运行时

> 状态:**v1 目标设计**(第二部分 §13–§24 + 附录)+ **M0 现状快照**(第一部分 §0–§12)
> 取代:上一版"模块目录"式设计(`mecha.gear.spur_pair` / `boat.hull` / `robot.arm`)
> 配套阅读:**为什么这么定** → `docs/adr/`;**外部证据与可执行工单** → `docs/research/`;
> **今天的行为契约** → `docs/BASELINE.md`;**进度与下一步** → `docs/ROADMAP.md`

---

## 0. 先说结论:上一版设计错在哪

上一版把系统建模成"模块目录"——`mecha.gear.spur_pair`、`boat.hull`、`robot.arm`。
这条路在齿轮/机器人/小船三个场景能跑通,但它把**三件本来独立的事焊死在同一个名字里**:

| 被焊死的东西 | 齿轮场景的例子 | 焊死的后果 |
|---|---|---|
| ① 实体(它是什么) | 齿轮、轴、壳体 | 换个说法(布、软管、柔性轴承、绳索)就要新增模块 |
| ② 语义角色(它在系统里干什么) | 传递运动+转矩、承载、被夹持 | "齿轮"其实只是"传动"这一角色的一种实现 |
| ③ 实现(拿哪个求解器算) | `runtime: chrono` | 绑定平台,无法替换/降级/升保真度 |

一旦模块名同时承担 ①②③,任何稍微复杂一点的场景就会触发**组合爆炸**:
"机器人抓一块布" 需要 `布 × 夹爪 × 接触 × 柔体`,这在模块目录里是一个**新模块名**。
模块数 ≈ 场景数,而场景数是无限的。这就是"模块化反而限制实现广度"的根因。

### 核心修正:把 ①②③ 拆开

| 拆出来的概念 | 职责 | 是否含物理定律 | 谁来选 |
|---|---|---|---|
| **Entity(实体)** | 几何 + 材料 + 状态(自由度剖面) | 否 | 用户/Agent |
| **Relation(关系)** | 类型化的连接:什么量在流动、什么被约束、守恒律、参数域 | 只声明契约,不声明算法 | 用户/Agent |
| **Implementation(实现)** | 某 Entity/Relation 在某保真度上的具体求解方式 | 是 | **调度器自动选** |

于是:

- **齿轮不再是模块**,而是
  `Entity(gear_A, lumped_rigid) + Entity(gear_B, lumped_rigid) + Relation(transmission, ratio=2, eta=0.98) + Relation(contact, 齿面)`
- **抓布不再是新模块**,而是
  `Entity(cloth, pointwise, material=cotton) + Relation(gripper_contact) + Relation(grasp) + Query(pick_success)`
- **原子级到整机级**也不再是不同模块,而是同一个 Entity 换**自由度剖面(DOF profile)**:
  `pointwise`(原子/质点) → `continuum`(场/有限元) → `lumped_rigid`(整机刚体)

### 可验证的设计不变量

> **新增一个场景,不允许新增"模块类型";只允许新增 Relation 类型 / Entity 属性组合 / Implementation。**

这条不变量是整个设计的成败判据。若某天必须新增一个 `mecha.xxx.yyy` 模块,说明抽象漏了。
按此不变量,齿轮→机器人→小船→抓布,Relation 类型总数应稳定在 **30 个量级**,而场景数无上限。

---

### 这份文档怎么读(按角色的读法)

| 你是 | 读这些 | 大约 |
|---|---|---|
| **新 Session / 新人** | §0(为什么这么设计)→ §1(空间定义)→ §13(概念总表)→ §14(IR 规范)→ §19(证据)→ §20(扩展) | 40 分钟 |
| **要改内核** | §14(IR)→ §15(验证层,改检查只能在这三层里)→ §16(选档)→ §17(场景契约/ABI)→ §22(架构) | 1 小时 |
| **要做"加风/水/闪电"这类事** | §13.4(四问判据)→ §20(扩展机制)→ §24(缺口台账) | 30 分钟 |
| **要评估"别人做过了吗"** | §23(对标矩阵 + 该抄的/不做的)→ `docs/research/survey-*.md` | 40 分钟 |
| **只想知道现在能干什么** | §12(现状)→ `docs/BASELINE.md`(预期结果与已知缺口) | 15 分钟 |

> §12 的编号被 `docs/adr/` 多处引用(§12.3 五条工程结论、§12.6 robot_arm_dynamic 判定、§12.7/§12.8 扩展性形式化),
> **保留不变**;§13 起为 v1 目标设计。

## 1. 仿真空间的定义

SimSpace **不是一组模块**,而是:

```
SimSpace = 类型化的物理模型 IR(模型文档)  +  查询语言(要回答什么)  +  调度器(怎么算)
```

用户/Agent 提交的是 **模型文档 + 查询集**;运行时负责:
选实现 → 降级(lowering)到具体求解器 → 执行 → 出**证书(certificate)**。

### 1.1 五层模型文档

```
ModelDocument
├── space      空间:坐标系、重力、环境场(温度/流场/重力/电磁)
├── materials  材料:密度/弹性/本构/摩擦,全部带单位
├── entities   实体:几何 + 材料 + DOF剖面 + 初始状态 + 端口
├── relations  关系:类型化的连接(带守恒律、参数域、实现候选)
└── query      查询:要判定的一组谓词(带阈值)
```

`query` 是**新增的关键层**。它让"模型"和"问题"解耦:
用户问"机器人能不能把布抓起来",系统不必知道"抓"是什么,只需要知道
"需要判定 `grasp_stable`、`reach_ok`、`completes_within(10s)` 这三个谓词"。

**没有 query 层,就必须靠模块名隐含语义 —— 这正是上一版组合爆炸的根源。**

### 1.2 Entity:自由度剖面(DOF profile)—— 从原子到整机的正交轴

| 剖面 | 状态量 | 典型规模 | 典型后端 | 适用 |
|---|---|---|---|---|
| `pointwise` | 每个点/原子一组状态 | 10³–10⁹ | LAMMPS / GROMACS / 自研 PBD | 原子、颗粒、绳、布 |
| `continuum` | 网格上的场 | 10⁴–10⁷ | FEniCS / Elmer / CalculiX | 弹性体、流体、热场 |
| `lumped_rigid` | 6-DOF | 10¹–10⁴ | Chrono / MuJoCo / Bullet / 自研 | 刚体、整机 |
| `lumped_scalar` | 1-DOF | 10¹–10³ | 解析 / 一阶集总 | 温度、电压、等效惯量 |
| `graph` | 1-D 网络节点 | 10²–10⁵ | 网络求解器 | 电路、管路、链 |
| `neuron` | 膜电位/脉冲 | 10³–10⁶ | Nengo / Brian2 / NEST | 神经形态 |

**关键点**:`pointwise` 与 `lumped_rigid` 不是"不同模块",而是同一 Entity 的不同剖面。
仿真空间必须支持**同一查询在多个剖面下求解,并给出降阶误差界**。
降阶(atomistic→lumped)是本系统最难、也最有价值的一块。

### 1.3 Relation:取代模块目录的小词汇表

关系类型**故意保持很小**(这是"不限制广度"的关键):

| 类型 | 语义 | 关键参数 | 实现候选(按保真度) |
|---|---|---|---|
| `rigid_joint` | 约束相对运动 | axis/limits/stiffness/damping | 解析约束 / 罚函数 / 关节力矩 |
| `contact` | 接触与摩擦 | μ / e / 接触模型 | 包围盒 / 罚函数 / 凸包 / 网格接触 |
| `transmission` | 传动(齿轮/皮带/链/丝杠) | ratio / η / backlash / max_torque | 解析传动 / 齿面接触 / FEM 齿根应力 |
| `elastic` | 弹性/阻尼连接 | k / c / 非线性 | 线性 / 非线性 / 柔性体 |
| `actuation` | 力/力矩源 + 控制律 | τ(t) / 限幅 / 带宽 | 理想源 / 带电气动态 |
| `sensor` | 观测 | 采样率 / 噪声 | 理想 / 带噪 / 带延迟 |
| `support` | 与世界固接 | 约束 | 解析 |
| `thermal_link` | 导热 | k / A | 解析 / FEM |
| `electrical_link` | 电路元件 | R/L/C | 解析 / SPICE |
| `fluid_coupling` | 流固耦合边界 | 系数/网格 | 经验 / CFD |

每种 Relation 类型声明四件事,这是**轻量协议**的全部内容:

1. **ports**:输入/输出量的类型 + 单位(如 `torque: N*m`, `angle: rad`)
2. **conservation**:守恒/约束声明(动量、能量、力矩平衡)
3. **params**:参数域(范围/单位/可选必填)
4. **implementations**:候选实现列表,每个声明 `dof_support` / `cost_model` / `capability`

注意 Relation 类型**不含**"齿轮""船体""机械臂"这类具体物 —— 它们由 Entity 的几何+材料+Relation 组合涌现出来。
这保证了"加场景"不需要"加类型"。

### 1.4 Query:谓词集

```json
{"id": "pick_success",
 "predicates": [
   {"id": "grasp_stable", "expr": "slip_margin >= 0.2"},
   {"id": "reach_ok",    "expr": "joint_margin > 0"},
   {"id": "done",        "expr": "t_completion <= 10 s"}]}
```

谓词用受限表达式 DSL 求值,每个谓词由求解器产出一个**可观测量**。
谓词是"保真度分配"的单位 —— 这是整个调度器的输入信号。

---

## 2. 保真度阶梯:调度器真正在做什么

每一个 Entity 和 Relation 都有一个**实现晶格**(类似 Modelica 的 `replaceable`/`redeclarable`,
或 MLIR 的 dialect→lowering)。调度器做的事是**目标导向的模型选择**
(goal-oriented model reduction, Peherstorfer et al. 2017):

> 给定查询集,选出**能判定这些谓词的最低成本实现组合**。

例如接触谓词 `grasp_stable`:

| 保真度 | 实现 | 成本 | 能判定的谓词 | 误差来源 |
|---|---|---|---|---|
| L0 | 包围盒相交 | µs | `no_initial_interference` | 保守(假阳性) |
| L1 | 解析法向力+库仑摩擦 | ms | `grasp_stable` (静态) | 忽略形变 |
| L2 | 罚函数接触 | s | `grasp_stable` (动态) | 罚参数 |
| L3 | 网格接触+柔体 | min | `grasp_stable` (带形变) | 网格分辨率 |

调度器从低到高逐级尝试,**先出结论再升级**:只有当低保真给出"边界情形"(margin 在容差带内)
才升级到更高保真。这就是"分层验证"的本质 —— 它是**按谓词的**,不是全局一次性的。

---

## 3. 求解器接入:降级(lowering),不是插件 API

**不要**设计成"模块要实现某个 SDK 接口"。设计成**图变换**:

```
ModelDocument(IR)
   │  verify L1/L2/L3
   ▼
Annotated IR(带单位/量纲/拓扑/可达性)
   │  goal-directed implementation selection
   ▼
Implementation Assignment(每个 Relation 绑定了一个实现)
   │  lowering pass(可融合/可简化)
   ▼
Solver Program(具体引擎的可执行形式)
   │  subprocess / in-process / HTTP
   ▼
Result(可观测量 + 证据)
```

好处:

- **IR 引擎中立**,引擎只是 lowering 的一个 target。
- lowering 可以**自动融合**:串联的 `rigid_joint + transmission` → 解析约化成单个等效关节(带误差界)。
- 每个引擎声明 **capability manifest**(能表达什么)。lowering 失败 ⇒ 立刻给出精确错误
  ("该引擎无法表达带摩擦的柔性接触"),这就是毫秒级的"接口级"反馈。
- 新增引擎 = 新增一个 lowering target,不触碰 IR。

**进程 + JSON 协议**保留为**跨引擎适配器**(不是核心协议),这样已有/外部求解器可插拔接入:

```bash
./run < input.json > output.json
```

---

## 4. 分层验证 = 类型系统 + 约束求解

把"像编译器一样分层校验"落实为可实现的机制:

| 层 | 名称 | 编译器类比 | 检查内容 | 典型耗时 | 失败产物 |
|---|---|---|---|---|---|
| L1 | IR 结构 | MLIR verifier | 必填字段、ID 唯一、引用可解析、无环 | µs–ms | 节点路径 + 期望类型 |
| L2 | 接口/量纲 | 类型检查 | 端口类型、单位、**量纲一致性**、因果方向、参数域 | ms | "期望 N·m,实际 kg·m" |
| L3 | 静态物理可行性 | 约束求解 | 质量矩阵正定、闭环 DOF、关节限位、初值在约束流形、能量界 | ms–s | 违反的约束 + 量级 |
| L4 | 廉价包络 | 区间分析/解析代理 | 能否用界直接证实/证伪谓词 | s | 界 + 是否需升级 |
| L5 | 全保真求解 | 求解器 | 按谓词分配保真度 | min–hr | 证书 + 证据 |
| L6 | 多场联合 | 耦合守恒 | 能量/质量/电荷漂移 | 随 L5 | 漂移量 + 归因 |

L2 的**量纲检查**是自动获得"单位错误毫秒级失败"的关键:
所有量都带量纲向量 `[L,M,T,I,Θ,N,J]`,量纲不匹配即编译错误(类比 Haskell/TS 的类型检查 +
`quantities`/`pint` 的量纲分析)。

L4 的**区间/包络分析**是让"便宜失败"真正发生的关键:
很多谓词可以用界直接判掉(例:最大可能夹持力 3 N < 需求 5 N ⇒ 立即判 fail,无需跑仿真)。

**部分结果原则**:谓词之间独立,L5 逐个产出证书,谁先出结果谁先返回,不必等全部跑完。

---

## 5. 证据化结果:证书(certificate)

失败不是 `pass/fail`,而是带证据的诊断。每个谓词一张证书:

```json
{
  "predicate": "grasp_stable",
  "verdict": "fail",
  "value": 0.11, "threshold": 0.2, "margin": -0.09,
  "fidelity": {"relation.contact": "pbd_contact", "entity.cloth": "pointwise"},
  "assumptions": ["quasistatic_grip", "no_tearing", "mu=0.35"],
  "witness": {"t": 1.83, "entity": "jaw_L", "state": {"normal_force": 2.1, "slip": 0.012}},
  "evidence": {"curve": "artifacts/grasp_margin.csv", "frame": "artifacts/t1.83.png",
               "log": "artifacts/solver.log", "mesh": "artifacts/cloth_final.ply"},
  "attribution": [{"cause": "insufficient_friction",
                   "because": "法向力 2.1 N < μ·需求 3.0 N,瓶颈在 jaw_L 接触面积 8.2 mm²"}]
}
```

三要素缺一不可:

1. **witness**:失败发生的**时刻与状态**(让 Agent 知道在哪失败)
2. **evidence**:曲线/帧/网格/日志(**可复核**)
3. **attribution**:归因到具体的 Entity/Relation(**可行动**)—— 这一条是 Agent 能收敛而不是瞎试的关键

`assumptions` 告诉 Agent 这个结论在什么前提下成立,超出前提时必须升级保真度重算。

---

## 6. 多模态:值类型系统

IR 中的量都是带类型的值。类型系统同时承担"多模态 I/O"和"量纲检查"两件事:

| 类型 | 例子 | 携带元数据 |
|---|---|---|
| `scalar` / `vector3` / `quaternion` / `tensor` | 位置、姿态、应力 | 单位 + 量纲 |
| `mesh` / `pointcloud` / `implicit` | 几何 | 坐标系 + 精度 |
| `field` | 温度场、流速场 | 域 + 采样网格 |
| `curve` | 时间序列 | 轴单位 + 采样率 |
| `table` | 参数表 | 列类型 |
| `image` / `video` | 渲染帧 | 分辨率 + 相机 |
| `log` / `text` | 求解器日志 | 来源 + 级别 |
| `signal` | 传感器流 | 采样率 + 量纲 |

**输出端口**与**输入端口**用同一套类型,所以"图片/几何/曲线"既是输入也是输出,
Agent 读多模态结果做判断这件事不需要额外机制。

---

## 7. Agent 闭环

```
自然语言/图片/几何
   │  Agent 产出 (ModelDocument, Query)
   ▼
POST /api/v1/plan          ← L1/L2/L3 静态检查,毫秒~秒级返回
   │  FAIL → 结构化错误(带节点路径/期望 vs 实际) → Agent 立即改
   ▼
POST /api/v1/run           ← L4/L5,按谓词分配保真度,流式返回部分证书
   │  证书 + 证据(曲线/帧/网格/日志)
   ▼
Agent 读证据 → 归因 → 调参数 / 换实现 / 升保真度 → 重跑
   │  收敛判据由 Query 自己定义
   └──────────────────────────────────────►
```

**"分层的"是谓词级的**:便宜的谓词先出结论,贵的后出;失败时已经拿到的结论不丢弃。

---

## 8. 运行时形态(Docker 容器)

单容器内多进程( supervisord 管理):

| 组件 | 端口 | 说明 |
|---|---|---|
| `simspace-kernel` (FastAPI) | 8900 | 调度器 + API + 静态检查 + 证书 |
| `viewer` (静态页 + API) | 8900 | three.js 3D 视图 + 曲线 + 证书面板 |
| `Xvfb` | — | 1920x1080x24 |
| `x11vnc` | 5940 | 原生 VNC(任意 VNC 客户端) |
| `noVNC/websockify` | 6090 | 浏览器直接看 |
| `RustDesk` | 出站 21115-21119 | 远程直接操纵桌面 |
| `sshd` | 22240 | 常规运维 |
| `jupyter` | 8888 | 交互式分析 |

- 桌面启动时自动以 kiosk 模式打开 viewer ⇒ **"打开 VNC 就能看到仿真"**,不需要手动点。
- RustDesk 客户端固定身份(预置 `id_ed25519`),重启不变;支持无人值守密码 ⇒ 可远程**操纵**。
- 求解器后端既可进程内,也可走 `subprocess + JSON` 协议接外部引擎。

**为什么要图形界面**:不是要 GUI 驱动仿真,而是 (a) 人类要看,(b) Agent 的视觉/几何输入需要渲染回显,(c) 远程排障。

---

## 9. 开源版图:谁解决了一半

| 领域 | 代表项目 | 借鉴什么 | 我们不做什么 |
|---|---|---|---|
| 声明式多域物理 | **Modelica / OpenModelica**、Simscape、Modelica SSP | 组件/连接/因果语义;`replaceable` 替换机制;层次化模型 | 不做某个域的专用标准库 |
| **IR + 降级架构** | **MLIR / LLVM**、ONNX/Triton | dialect→lowering→pass pipeline;verifier;capability 校验 | 不发明新编译器 |
| 场景组合 + LOD | **OpenUSD**、URDF/SDF、MJCF | 分层引用/组合;**原生 LOD**;purpose/subset | 不做单一格式霸权 |
| 目标导向多保真 | Peherstorfer & Willcox(UQ)、Montgomery《UQ in Scientific Computing》 | 从问题反推模型精度;误差预算 | 不只做单一保真 |
| 耦合 | **preCICE** | 分区耦合、在线/离线交换、守恒监控 | 不做耦合格式 |
| 模型交换标准 | **OSI(Open Simulation Interface)**、FMI/FMU | 第三方模型接入(作为**适配器**而非核心) | 不把 FMI 设为前提 |
| 物理后端 | Chrono、MuJoCo、Isaac、Bullet、Drake、SOFA、OpenFOAM、SU2、FEniCS、MOOSE、LAMMPS、GROMACS、HOOMD、Warp/JAX、Brax | 作为 lowering target | 不绑定任何一个 |
| 神经形态 | Nengo、Brian2、NEST、NeuroML、genSim | 神经元级→网络级; compartment 抽象 | 不限生物 |
| 可微仿真 | torchsim、JAX-MD、Diffrax | 自动微分/梯度 | 非必须 |
| Agent 工具协议 | MCP、OpenAI function calling | 工具注册与调用约定 | 自造一套 |

**结论**:没有单一开源项目覆盖"Agent 调度 + 多保真 + 多域 + 目标导向 + 证据化诊断"。
但每一个零件都有成熟先例,我们的工作是**把它们组合成一个新的整体**,而不是发明新范式。
最接近的"心智模型"是 **MLIR**:IR 是稳定契约,实现是可替换的下游,验证器提供快速反馈。

---

## 10. 路线图

| 里程碑 | 内容 | 验收 |
|---|---|---|
| **M0 骨架**(已完成) | Docker 容器(VNC/noVNC/RustDesk/sshd)+ IR schema + L1/L2/L3 静态检查 + 内置解析/运动学/2D 刚体/PBD 求解器 + 证书 + API + viewer | 齿轮/齿轮卡死/机械臂可达/动力学/抓布 5 个场景跑通全链路;noVNC 与 viewer 可看;RustDesk 可配置 |
| **M1 保真度阶梯** | 实现晶格 + 目标导向选择 + 区间包络(L4) + 自动融合降阶 | 同一查询在多档保真度下给出一致结论 + 误差界 |
| **M2 真实后端** | 接入 Chrono / MuJoCo / FEniCS(或 LAMMPS)作为 lowering target;统一进程 JSON 适配器 | 同模型切后端,结果一致(在容差内) |
| **M3 场景扩展** | 机器人抓布(柔性/接触/抓取稳定性)、小船(流体+波浪);多模态输入(照片→几何、线型图→参数) | 三个场景不新增 Relation 类型 |
| **M4 闭环** | 归因引擎 + 自动参数搜索 + 降阶误差预算 + 并行多保真采样 | Agent 端到端自主迭代收敛 |

**M3 的验收标准就是第 0 节的不变量**:机器人抓布/小船若需要新增 Relation 类型,说明抽象没做到位,回 M1 修。

---

## 11. 待讨论的开放问题

1. **降阶误差界怎么估?** pointwise→lumped 的误差目前只能经验给,需要共识方法(可借 UQ 社区的 a posteriori 误差估计)。
2. **谓词表达式 DSL 的表达力边界?** 太弱则谓词写不出来,太强则变成第二门编程语言。倾向"数值可观测量的受限组合 + 明确不支持的运算报错"。
3. **多保真之间的结果如何合并?** 同一谓词在 L1/L2 结论冲突时,谁说了算?(倾向:低保真只用于**排除**,边界情形才升级。)
4. **RustDesk 在容器里的可靠性?** 需要实测(出站代理、ID 固定、无人值守密码)。备用方案是原生 VNC + noVNC。
5. **求解器是否允许容器内自建 GPU 求解器?** V100 在手,JAX/Warp 的可微刚体是很好的"第三个后端",可以兼作 Agent 的梯度通道。

---

## 12. M0 实现现状(已跑通,含工程结论)

代码位置:`/data/wyc/for_docker/simspace/`
- `kernel/simspace/` — 内核(Python,无重依赖,仅 numpy)
- `viewer/` — 浏览器可视化(纯 Canvas,零外部 JS)
- `examples/` — 5 个可运行场景
- `Dockerfile` / `supervisord-simspace.conf` — 容器形态

### 12.1 已实现的能力

| 能力 | 状态 | 备注 |
|---|---|---|
| 模型 IR + 五层结构 | ✅ | `space/materials/entities/relations/query` |
| 量纲/单位系统 | ✅ | 7 维量纲向量,`N*m` / `kg/m^3` / `rad` / `deg` 等解析 |
| L1 结构校验 | ✅ | ID 唯一、引用可解析、关系元数、谓词依赖 |
| L2 接口/量纲校验 | ✅ | 端口/参数单位一致、值域、单位硬错**毫秒级**返回 |
| L3 静态物理可行性 | ✅ | 质量/惯量正定、关节限位、传动比与齿数自洽、初始角速度自洽、过约束检测 |
| 目标导向实现选择 | ✅ | 按谓词所需可观测量选最低成本实现;**动态性沿运动链传播** |
| 运动学档 / 动力学档 | ✅ | 同一模型可只跑运动学(可达性)或完整动力学(力矩/接触) |
| 内置引擎 | ✅ | planar(XPBD 刚体+关节+齿轮离合+接触)/ pbd(布料)/ mixed(刚体+布料+抓取)/ kinematic(纯 IK) |
| 证据化证书 | ✅ | verdict + 数值 + 阈值 + 裕度 + 见证点 + 假设 + 归因 + 产物链接 + **饱和(触顶)诊断** |
| 回归自测基线 | ✅ | `kernel/tests/`(纯标准库 runner)+ `simspace selftest`;43 个用例 + 6 份机器可读基线快照 |
| HTTP API | ✅ | `/api/v1/{schema,examples,plan,run,runs}` + 产物下载 |
| 容器 + 可视化 | ✅ | XFCE + Xvfb + x11vnc + noVNC + RustDesk(可配置) + 桌面 kiosk 自动打开 viewer |

### 12.2 场景的实测结果

| 场景 | 保真度 | 结果 | 关键证据 |
|---|---|---|---|
| `gear_pair` 齿轮副 | 动力学(t2) | 3/3 PASS | ratio_error=0,传递转矩 2.90 N·m |
| `gear_jam` 齿轮卡死 | 动力学(t2) | 2 FAIL | 见证 t=0.010 s,传递转矩触顶 1.00 N·m;实测速比 0.123 vs 声明 0.5 |
| `robot_arm` 机械臂可达 | 运动学(t0) | 2/2 PASS | reach_error=0.0009 m(纯 IK,亚毫秒) |
| `robot_arm_dynamic` 同臂动力学(重整定增益) | 动力学(t2) | 2/2 PASS | 跟踪残差 0.0041 m,峰值力矩 14.0 N·m(m2 贴 12 N·m 的顶) |
| `robot_arm_dynamic_saturated` 同臂动力学(默认增益) | 动力学(t2) | 2 FAIL(**预期**) | 跟踪残差 0.017 m + 力矩触顶 25 N·m(默认增益过硬 → 数值发散) |
| `robot_pick_cloth` 抓布 | 动力学+布料 | 3/3 PASS | 布料在 t=1.98 s 被抬升到目标高度 |

**最有价值的一组对照**:`robot_arm` vs `robot_arm_dynamic` vs `robot_arm_dynamic_saturated`。
同一个机械臂、同一套执行器上限(25 N·m)、同一个任务:
运动学档说"够得到"(0.9 mm);
动力学档(默认增益)说"够不到且力矩饱和"—— 但这**不是**物理结论,是增益标定问题(见 §12.6);
动力学档(重整定增益)说"够得到"(4.1 mm),而且 m2 仍贴着 12 N·m 的顶。
这正是"目标导向多保真"的价值 —— **不是选一个更准的模型,而是按问题选模型,并让不同档位的分歧本身成为诊断信号。**
同时也说明:**"够不够得着"不是模型的固有属性,而是 (模型 × 问题 × 档位 × 参数) 的函数**,
所以证书必须把"触顶"这类信息一起带出来(见 `saturation[]` 字段)。

### 12.3 实现过程中得到的五条工程结论

1. **"够不够得着"是几何问题,不该用动力学回答。**
   最初把可达性也放在动力学档跑,结果残差 17 mm,让人误以为机构不可达。
   把 `rigid_joint` 的运动学档做成"纯 IK + 限位判定"后,同一问题 0.9 mm / 亚毫秒给出。
   → **保真度不是越高越好,是要匹配问题的性质。**

2. **实现选择必须做"动态性传播"。**
   只按谓词选实现会出现"动力学齿轮 + 静态轴承"这种不自洽的组合。
   规则:同一运动链(共享实体)上只要有一个关系需要动力学,整链都要动力学档。

3. **链式刚体约束必须用块求解,不能拆成标量。**
   把 `C = p_a - p_b` 当 2 维块约束解(2×2 有效质量矩阵)后,三连杆不再发散;
   标量分裂在"转动锚点"耦合强时迭代发散(实测每迭代放大 2 倍)。

4. **执行器增益必须按惯量自动标定。**
   显式积分的稳定性要求 `kd < 2I/dt`;同一组增益在小惯量臂上直接发散。
   现在由 lowering 按关节等效惯量自动算 `kp = 0.2I/dt²`、`kd = 1.8√(kpI)`,用户只在需要时覆盖。
   ⚠️ **已知偏差**:这里的 `I` 取的是"两端实体 `ixx` 的并联等效值",对**链式**机构偏小约两个数量级
   (机械臂 j1 处 0.0029 kg·m² vs 链上真实等效惯量 ≈ 0.34 kg·m²)→ 默认增益过硬 → 关节甩动 + 数值发散。
   当前靠"用户覆盖增益"绕开(见 §12.6),修 auto-tune 本身属于 lowering 语义改动,留到后续 session。

5. **"最终状态"与"过程极值"要分开暴露。**
   关节裕度取全程最小值会把一次瞬态越限判成失败;因此同时提供 `joint_margin`(全程)与
   `joint_margin_final`(稳态),由查询自己选。**同一个可观测量,不同的取法,不同的结论 —— 这也要由 query 决定。**
   ⚠️ **已知缺口**:目前只实现了 `joint_margin`(全程最小值),`joint_margin_final`(稳态)**尚未实现**;
   回归基线锁住了现状(见 docs/DESIGN.md §4)。

6. **"触顶"(饱和)信息必须留在证书里,不能因为谓词通过就抹掉。**
   A0 期间发现:把参数调到"能通过"之后,执行器依然可能贴着上限跑(机械臂 m2 长期贴着 12 N·m 的顶)。
   如果证书只给"通过 + 数值",Agent 会误以为裕度充足。
   → 证书新增 `saturation[]`(对象 / 峰值力矩 / 上限 / 占用率 / 是否触顶 / 触顶帧数),
   `summary.md` 同步给出饱和章节。**判定必须带着"离极限还有多远"一起给。**

### 12.4 与原设计的偏差(诚实记录)

| 原设计 | 实际做法 | 原因 |
|---|---|---|
| 进程 + JSON 作为**主**模块协议 | 保留为**互操作**路径,内核内部用函数调用 | 内部调用不需要序列化;跨语言边界才需要 |
| 五级固定验证流水线 | 谓词级按需分配 + 动态性传播 | 固定流水线会让"够不着"这种问题也去跑动力学 |
| 显式实现晶格 | 额外引入 `dynamic` 标志(是否需要积分) | 保真度 tier 不等于"要不要跑动力学",两者要分开 |
| 多模态值类型系统 | 已建骨架(scalar/vector/mesh/field/curve/table/image/log),当前产出以 curve+image+log 为主 | 3D/视频需要真实后端才有意义 |

### 12.5 下一步(按优先级)

1. **真实后端**:接入 Chrono / MuJoCo 作为 lowering target,验证"换引擎结果一致"。
2. **降阶误差界**:pointwise→lumped 的误差估计(目前只能经验给)。
3. **谓词 DSL 的表达力边界**:当前是"可观测量 + 比较符"的一阶组合,需要明确不支持的运算。
4. **多保真结果合并**:低保真只能"排除"还是也能"证实"?
5. **第二个多体场景**(小船:流体 + 波浪 + 推进器)验证"加场景不加类型"的不变量。

### 12.6 A0 记录:robot_arm_dynamic 的 2 个 FAIL 怎么判定、怎么处理

> 完整的证据链、参数表与用例清单见项目根目录的 **`docs/DESIGN.md`**;这里只留结论。

**判定:是参数问题(控制器增益标定),不是真实物理结论。**

| 证据 | 内容 |
|---|---|
| 几何可达 | 同一模型运动学档残差 0.9 mm → 不是"够不着" |
| 力矩上限够 | 静态重力力矩约 6 N·m ≪ 25 N·m → 不是"上限确实不够" |
| 真因是发散 | 默认 `kp=0.2I/dt²` 的 `I` 偏小约 120 倍 → 关节甩动,实测 `max|ω|≈2900 rad/s`、状态以 10 步为周期振荡 → 17 mm 残差是**采样混叠**的产物 |
| 反证 A | m1 上限提到 60 N·m → `reach_ok` 立刻通过(9.2 mm)→ 阻滞确实来自力矩上限 |
| 反证 B | 目标改平滑(waypoints)→ 力矩不再触顶(15.8 N·m),残差仍是 17 mm → 残差**不是**饱和造成的 |

**处理(按"参数问题"分支,改示例参数而非断言阈值):**

- `examples/robot_arm_dynamic.json`:按链上等效惯量重整定位置环
  (m1 `kp/kd/ki = 30/18/30`,m2 `= 4/3/6`,覆盖自动标定值)
  → `reach_ok` 4.1 mm、`torque_ok` 峰值 14.0 N·m → **2/2 PASS**,`max|ω|=7.0 rad/s`。
- `examples/robot_arm_dynamic_saturated.json`(**新增**):原封不动的原参数 → **2 FAIL(预期)**,
  作为"预期失败"的基线用例锁住,基线里带 `reason`。
- 证书新增 `saturation[]`,`summary.md` 新增饱和章节 —— **触顶信息不许被抹掉**。

**这组对照说明了什么:**

同一个机械臂 + 同一套执行器上限 + 同一个任务,三档三种结论:
运动学档"够得到"(0.9 mm)/ 动力学档(默认增益)"够不到且力矩饱和"(实为增益标定问题)/
动力学档(重整定)"够得到"(4.1 mm,且 m2 仍贴 12 N·m 的顶)。
⇒ **"够不够得着"不是模型的固有属性,而是 (模型 × 问题 × 档位 × 参数) 的函数。**
⇒ 所以证书必须同时给出 数值 / 阈值 / 裕度 / 见证点 / 假设 / **饱和信息**;
Agent 只有拿到"触顶"这一条,才知道该**改参数**而不是改机构。
⇒ 也因此,**回归基线必须把"预期失败"也钉住**,否则下一次重构没人说得清"是我改坏的"还是"本来就这样"。

### 12.7 基元层与定律层:扩展性的形式化(2026-10-20 补)

前面 §12 讲的是"怎么实现",这里补一条"**怎么扩展**"的形式化结论。
详细推导见 [`docs/adr/0012-primitives-and-laws.md`](./adr/0012-primitives-and-laws.md)
与 [`docs/adr/0011-vocabulary-library-linker.md`](./adr/0011-vocabulary-library-linker.md)。

**三分**:词汇(relation type = 原型:端口 + 量纲 + 守恒) / 库(implementation = 函数体) /
链接器(ABI + 分区耦合)。C 能"加函数不动语言",靠的正是原型与实现分离。

**基元层(少而钝,长期稳定)**
| | 内容 | 今天 |
|---|---|---|
| S1 状态 | 几何 DOF + **内部(材料)状态通道**(损伤/疲劳/温度/含水率) | 几何有;**内部通道缺** |
| S2 作用 | 施力/力矩/冲量,或施加**约束**(位置级/速度级) | 有(端口 + 约束类型) |
| S3 账本 | 质量/惯量/动量/能量的账 | 声明层有(`conservation`);观测量层 A1 在补 |

**新现象的准入判据(四问)**:①耦合量能否落到已有 relation 类型的端口上(答不出才允许谈新类型)
②求解形态(一次性/逐步/整段)③算力在哪(builtin/in-process/子进程/远程批处理)
④证据形态(可观测量+见证点+假设)。
用四问检验:风、水、闪电**都不需要新关系类型**,需要的是实现(库条目)与(闪电)一个外部场施力语义。

**退化的处理(磨损/损耗)**:它不是力而是**状态演化**,且历史相关、且改变模型自身 ⇒
扩 S1 的内部状态通道 + 慢律按**宏步**积分(与分区共仿真同一套机制)+ 每个宏步**重新 lowering**
(IR 是真源,scene 是派生物 ⇒ 不变量 4 不破)+ 累计损伤进可观测量与 `assumptions`。
**边界**:覆盖连续退化;**不覆盖拓扑变化**(断裂/坍塌)—— 那属于结构视图(A4)与降阶理论(C1)。

**红线**:允许"通用律"之后,L2/L3 能查的只剩声明式那部分;**类型系统必须活下来**
(端口/量纲/守恒显式化),否则"毫秒级失败"的能力会被侵蚀。

### 12.8 第一性原理:开放状态通道 + 律是一等公民(2026-10-20 补)

§12.7 讲的是"怎么扩展",这一节讲**空间的基元到底是什么**。
推导见 [`docs/adr/0013-open-state-and-laws.md`](./adr/0013-open-state-and-laws.md)。

**目标要说准**:不是"完备的物理",而是 **形式封闭 + 内容开放**
(λ 演算语法很小却图灵完备;C 语法固定而库无限)。
承诺的是"**新物理永远是加律,不改语言**";不承诺"能表达一切物理"(硬边界见下)。

**第一性原理的骨架 = 经典热力学/本构结构**:
| 记号 | 名称 | 今天 |
|---|---|---|
| **K** | 运动学状态(位置/速度/姿态) | ✓ |
| **z** | **内部状态变量**(磨损深度/硬度/塑性应变/温度/剩余寿命…可声明单位) | ✗ **没有** |
| **E** | **状态演化律** ż=E(z,观测,参数) —— 用户可写的函数 | ✗ 硬编码 |
| **C** | **本构/耦合律** 力/约束 ← (z_A, z_B, 观测) | ~ 有雏形 |
| **B** | 平衡/作用 + 守恒账本 | ✓(账本观测量 A1 在补) |

⇒ 用户举的两个例子正好各落其位:"硬度×硬度→摩擦" = 本构律读**关系两端**的 z;
"碰撞后哪层变了" = 子实体的 z 被演化律改写(层次 = Containment/Fragment)。
**磨损不是特例,它是这套骨架的第一个非平凡实例。**

**要补两件事**:
1. **开放状态通道**:实体可声明任意内部变量(名/量纲/初值/域),引擎按 SoA 积分。
2. **律是一等公民**:每条律自带 **签名**(reads/writes/params/needs/requires/open_world)
   + **体**(in-process 或按 B3 的 ABI 外部)+ **自己的报错**
   (参数越界→L2 `PARAM_OUT_OF_RANGE`;量纲错→L2 `DIM_MISMATCH`;前提不成立→L3;
   用户自定义码进证书 attribution)。现有 `Diagnostic` 结构正好承载"函数报错",**不需新机制**。

**"部分定义"(A 有硬度、B 没有)由律自己声明策略**:`neutral`(取默认)/ `error`(缺即报错)/
`skip`(只在双方都声明该通道的关系上生效)。⇒ 开放世界被显式化,而非靠全局约定。

**可控/有反馈/可操作**:内部状态要能进观测量(可读)、初值与参数可写(Agent 动作),
传感实现补上后就是完整闭环(sensor 已注册但今天**未被 lower** ⇒ 读端是断的)。

**硬边界**:拓扑变化(断裂)不是 z 能表达的 → 结构视图;连续体场自由度要么降阶要么换 FEM 后端;
用户律不保证守恒稳定 → 只能监测(账本 drift)+ 假设声明。
**底线**:律的签名必须显式完整,否则"毫秒级失败"会退化成"数值上才发现"。

---

# 第二部分:v1 目标设计(§13–§24)

> §0–§12 是**设计沿革 + M0 现状快照**(其中 §12.3 五条工程结论、§12.6 robot_arm_dynamic 判定、§12.7/§12.8 扩展性形式化被多处引用,编号保持不变)。
> 以下 §13–§24 是**面向下一阶段的完整设计规范**:每条结论背后的"为什么"与备选见 `docs/adr/`,
> 外部证据见 `docs/research/`,行为契约见 `docs/BASELINE.md`。

## 13. 概念总表:两个正交轴,三层词汇

### 13.1 三分:词汇 / 库 / 链接器

C 能"加一个函数不动语言",靠的是**原型(声明)与实现(定义)分离**。SimSpace 的对应物:

| 层 | 对应物 | 内容 | 稳定性 | 新物理加在哪 |
|---|---|---|---|---|
| **词汇(类型)** | `RelationType` + `PortSpec` | 端口(力/力矩/速度/电流/热流)、量纲、守恒声明、参数域 | **尽量不动**(不变量 1) | 几乎没有 |
| **库(实现)** | `Impl` / `LAW` | 某关系在某档位上的具体算法;可插拔、可外接 | **持续增长** | **风 / 水 / 闪电 / 磨损在这里** |
| **链接器(ABI + 耦合)** | 场景契约 + 求解器 ABI + 耦合清单 | 外部代码如何接入、如何逐步交换 | 稳定,当前缺失 | **外部求解器在这里** |

> 现状(2026-10):**词汇已到位**(11 个关系类型,含为风/水/闪电预留的 `fluid_coupling`/`electrical_link`),
> **库不可插拔**(`Impl.solver` 字段声明了却从未被读取),**链接器缺失**。

### 13.2 基元层与定律层:第一性原理的骨架

物理里已有这个骨架(经典热力学/本构结构)。它是"能表达所有状态"的最小完备形式:

| 记号 | 名称 | 内容 | 今天 |
|---|---|---|---|
| **K** | 运动学状态 | 位置/速度/姿态(按 DOF 剖面分组) | ✓ 引擎只积分 x,y,θ,vx,vy,ω |
| **z** | **内部状态变量** | 任意、声明单位、随实体携带(磨损深度 D、硬度 H、温度、剩余寿命) | ✗ **没有** |
| **E** | **状态演化律** | ż = E(z, 观测, 参数) —— 用户可写的函数 | ✗ 硬编码 |
| **C** | **本构/耦合律** | 力/约束 ← (z_A, z_B, 观测) —— 可读**关系两端**的状态 | ~ 雏形(实现硬编码) |
| **B** | 平衡/作用 + 账本 | 力施加与守恒账本 | ✓ 声明层有(`conservation`),观测量层在补 |

两条用户直觉的落位:
- "硬度 × 硬度 → 摩擦" = **本构律读关系两端的 z**;
- "碰撞后哪一层变了" = **子实体的 z 被演化律改写**(层次 = Containment/Fragment)。

⇒ **磨损不是特例,它是这套骨架的第一个非平凡实例。**

### 13.3 两个正交轴

| 轴 | 取值 | 谁定 | 不变量 |
|---|---|---|---|
| **耦合语义** | 11 个关系类型(端口 + 量纲 + 守恒) | 词汇层,稳定 | 新增场景**不得**新增关系类型(ADR-0002) |
| **执行形态** | builtin / in-process / 子进程 / 远程批处理 | 链接层,可插拔 | 同一语义可有多处实现 |

⇒ "加风/水/闪电"动的是**执行形态**;只有当现有端口语义**确实**不足以表达某种耦合时,才动**耦合语义**。

### 13.4 新现象准入判据(四问)

任何要进这个空间的物理现象,必须能回答:

1. **耦合语义**:什么量在流动/被约束?→ 能否落到已有关系类型的端口上?
   *答不出才允许讨论新关系类型(并要论证)。*
2. **求解形态**:一次性 / 逐步 / 整段?→ 决定在 lowering 期展开,还是运行期参与。
3. **资源位置**:算力在哪?→ builtin / in-process / 子进程 / 远程批处理。
4. **证据形态**:可观测量 + 见证点 + 假设?→ 决定能否出可复核证书。

> 用四问检验:风 → `fluid_coupling.drag_force` ✓;水 → 同上 ✓;
> 闪电(电气)→ `electrical_link.current` ✓;闪电(机械)→ `actuation.applied_force` ✓
> ⇒ **都不需要新关系类型**,需要的是实现(库条目)与一个外部场施力语义。

## 14. 模型 IR 规范(v1)

### 14.1 顶层段一览

现状 5 段 → 目标 9 段。**新段全部可选**;不带新段的模型行为与今天**逐位一致**。

| 段 | 状态 | 职责 | 引入于 |
|---|---|---|---|
| `schema` | 已有 | 文档版本(`simspace/model@1`) | M0 |
| `space` | 已有 | 重力、时长、默认 dt 等**常量** | M0 |
| `space.rules` | 目标 | **法则集**:常量 + 法则 + 守恒策略(可替换) | A1 |
| `materials` | 已有 | 材料库(密度/弹性/摩擦等),按名引用 | M0 |
| `entities` | 已有(+`channels`) | 实体:几何 + 材料 + DOF 剖面 + 状态 + **内部状态通道** | M0 / A7 |
| `relations` | 已有 | 类型化连接:端口、参数域 | M0 |
| `library` + `uses` | 目标 | **零件库**(Fragment)与实例化,带命名空间前缀 | A3 |
| `containment` | 目标 | **装配树**(第二种边:包含/附着) | A2 |
| `partitions` + `coupling` | 目标 | **执行拓扑 + 耦合清单**(跨分区共仿真) | A6 |
| `defaults` + `class` | 目标 | 参数模板 + "用户替换某个实现" | A3/A4 |
| `query` | 已有 | 谓词集:要回答什么 | M0 |

### 14.2 `space` 与 `space.rules`

```jsonc
// space:常量(不随问题改变)
"space": { "gravity": [0, -9.80665, 0], "horizon": 4.0, "dt": 0.002 }

// space.rules:法则集(可替换;不带则 = earthlike,行为与今天完全一致)
"space": {
  "gravity": [0, -9.80665, 0],          // 兼容字段:映射为 rules.gravity
  "rules": {
    "id": "earthlike",                   // 与内容不符只给警告,不硬报错
    "dims": 2,                           // 2 | 3(声明与校验,暂不做 2.5D 物理)
    "time": { "scale": 1.0, "reversible": true, "step_policy": "fixed" },
    "laws": {
      "friction":    "coulomb",          // coulomb | none | viscous
      "contact":     "penalty",          // penalty | speculative
      "integrator":  "semi_implicit_euler" // semi_implicit_euler | explicit_euler
    },
    "conservation": { "momentum": "enforce", "energy": "monitor" } // enforce|monitor|violate
  }
}
```
未提供 `rules` 时行为必须与今天**完全一致**(兼容性底线)。

### 14.3 `entities` 与内部状态通道(A7)

```jsonc
"entities": [{
  "id": "tower_leg",
  "kind": "link",                      // body | link | deformable | fluid | thermal | electrical
  "dof": "lumped_rigid",               // pointwise | continuum | lumped_rigid | lumped_scalar | graph | neuron
  "geometry": { "type": "box", "size": [0.2, 0.2, 4.0] },
  "material": "steel",
  "properties": { "mass": "1200 kg", "ixx": "320 kg*m^2" },
  "state": { "x": "0 m", "y": "2 m", "theta": "0 deg" },
  "channels": [                        // ★ 内部(材料)状态通道:磨损/疲劳/温度…
    { "name": "damage",  "unit": "1",   "init": "0", "domain": [0, 1],
      "evolves_by": "law:damage_accumulation", "affects": { "stiffness_scale": "1 - damage" } },
    { "name": "fatigue", "unit": "1",   "init": "0", "domain": [0, 1] }
  ]
}]
```
- `channels` 是**开放的**:任何物理量都能声明,不必改引擎。
- `affects` 声明"这个通道如何调制有效属性"——**有效属性 = 内部状态的函数**;
  实现上不让 scene 变成可变对象,而是每个宏步**重新 lowering**(IR 是真源,scene 是派生物)。
- 缺通道时的策略由**律自己声明**:`neutral` / `error` / `skip`(见 §20.3)。

### 14.4 `relations` 与端口契约

```jsonc
"relations": [{
  "id": "gearAB",
  "type": "transmission",              // 11 个注册类型之一
  "between": ["gearA", "gearB"],
  "params": { "ratio": "-0.5", "efficiency": "0.98", "max_torque": "40 N*m" },
  "impl_pref": ["mesh_tooth"],         // 可选:偏好实现(不选则由调度器选)
  "port": {                            // 可选:端口细化(物理量 + 方向 + 配对规则)
    "transmitted_torque": { "quantity": "torque", "direction": "out", "matching": "by_quantity" }
  }
}]
```
端口三要素(借鉴 FMI `terminalKind`/`matchingRule`/Modelica `quantity`):
- `quantity`:**物理量**(torque/force/velocity/current/heat_flow)——比"量纲"更细:
  两个端口量纲相同但物理量不同(如"力"与"张力")**不应配对**;
- `direction`:`in` / `out`;
- `matching`:配对规则(默认按 quantity + direction)。

### 14.5 `library` + `uses`:零件库与实例化(A3)

```jsonc
"library": [{
  "id": "lib.spur_gear",
  "version": "1.2.0",
  "provides": { "relations": ["transmission"], "entities": ["link"] },
  "requires": { "materials": ["steel"] },
  "params": { "ratio": "-0.5", "teeth": 20 },
  "body": { "entities": [...], "relations": [...] },
  "provenance": { "source": "internal", "verified_by": ["scenario:gear_pair"] }
}],
"uses": [{
  "fragment": "lib.spur_gear@1.2.0",
  "as": "knee_gear",                  // 实例名前缀 ⇒ 命名空间
  "params": { "ratio": "-0.5" },
  "bind": { "gearA": "shaft_in", "gearB": "shaft_out" }   // 端口绑定
}]
```
- 命名空间:`as` 前缀 ⇒ 同一片段可实例化多次而不冲突(α-重命名);
- 来源可查:`provenance` 使失败归因能指到"哪个实例的哪个参数"(来源追踪)。

### 14.6 `containment`:装配树(A2)

```jsonc
"containment": [{
  "id": "leg1_on_body",
  "parent": "chassis",
  "child": "leg1",
  "attach": "rigid",                  // rigid | compliant | free
  "transform": { "origin": [0.1, 0.0, 0.0], "rotation": "0 deg" },
  "params": { "stiffness": "2.4e5 N/m", "damping": "900 N*s/m" }   // compliant 才有
}]
```
**它是第二种边,不是关系类型**:表达组合与位姿,表达不了物理作用,因此**不参与实现晶格选择**。
与 `entity.state` 的绝对坐标冲突时:以 containment 为准,并给 L2 警告 `CONTAINMENT_OVERRIDES_STATE`。

### 14.7 `partitions` + `coupling`:执行拓扑与耦合清单(A6)

```jsonc
"partitions": [
  { "id": "structure", "solver": "builtin:planar", "entities": ["tower_leg", "ground"] },
  { "id": "discharge", "solver": "remote:lpda",   "entities": ["cloud", "air"] }
],
"coupling": {
  "scheme": "sequential-explicit",    // serial-explicit | parallel-explicit | serial-implicit | parallel-implicit | multi
  "macro_step": "0.02 s",
  "exchanges": [{
    "from": "discharge", "to": "structure",
    "relation": "em_force",           // ★ 跨分区 relation 即耦合边
    "port": "force", "unit": "N", "direction": "out",
    "relaxation": 0.5
  }],
  "convergence": { "relative": "1e-3", "absolute": "1e-6" },
  "max_iter": 20,
  "acceleration": "constant",         // constant | aitken | IQN-ILS | IQN-IMVJ
  "determinism": { "seed": 42, "reproducible": "same-version" }
}
```
词汇**照抄 preCICE**(事实标准),不自造;交换量**复用关系端口**,不引入新量纲语义。

### 14.8 `query`:谓词集

```jsonc
"query": {
  "predicates": [{
    "id": "assembly_ok",
    "expr": "max_joint_margin > 0 and contact_force_max < 40 N",
    "depends_on": ["leg1_on_body"],
    "window": { "mode": "all", "tolerance": "1e-3" }   // all | final | window
  }],
  "reach": { "target": [0.3, 0.3], "tolerance": "0.01 m" }
}
```
- 算子:`< <= == != >= >`、布尔 `and`(不支持 `or`/量词 ⇒ 见 §24 已知缺口);
- `window`:**取法由查询决定** —— 全程最差(`all`,现状)/ 稳态(`final`,缺口)/ 指定窗口;
- 谓词即"合同"(contract):运行时验证领域已有成熟范式(见 §19.1)。

### 14.9 `defaults` + `class`:替换实现而不新增类型(A3/A4)

```jsonc
"defaults": { "gear": { "ratio": "-0.5", "efficiency": "0.98" } },
"class": { "id": "high_fidelity_gear", "overrides": { "gear": { "ratio": "-0.5" } },
            "impl_pref": { "gearAB": ["mesh_tooth"] } }
```
对应 Modelica `replaceable/redeclare` × MJCF `childclass`:**用户替换某个实现,而不是新增关系类型** ⇒ 不变量 1 依然成立。

### 14.10 字段级规格的唯一真源

本节说"**要有什么**"(段的职责、语义、不变量);**字段名、类型、落点、最小试点**由
[`research/design-delta/abstraction-and-coupling.md` §0.4 的对齐表](./research/design-delta/abstraction-and-coupling.md)规定
(共 27 行字段级裁决,见 ADR-0029)。
并行 session 若也要写同一批段的规格:**先看对齐表 → 有出入就更新对齐表并写一条 ADR**,
不允许两份各写各的。

### 14.11 版本与兼容

- `schema: "simspace/model@1"`;新增段**向后兼容**(旧文档缺段 = 默认值);
- 未知顶层段 → **L1 报错**(不静默忽略;否则拼装写错会给出"看起来正常"的错误结论);
- 场景产物(证书)带 `schema` 版本,便于未来演进。

## 15. 分层验证规范

### 15.1 三层的职责与边界

| 层 | 名称 | 查什么 | 典型耗时 | 失败后果 |
|---|---|---|---|---|
| **L1** | 结构 | ID 唯一、引用可解析、元数、谓词依赖、未知段/未知类型 | µs | 模型写错,不改语义 |
| **L2** | 接口与量纲 | 端口配对、**量纲一致性**、参数域、枚举合法 | ms | 接口接错/单位错 |
| **L3** | 静态物理可行性 | 质量/惯量正定、关节限位、传动比与齿数自洽、初值在约束流形 | ms | 物理不成立 |

**某层出现致命错误即停止下探**(`level_reached` 记录最后跑到的层)。

### 15.2 诊断对象结构

```jsonc
{ "level": "L2", "code": "DIM_MISMATCH", "path": "$.relations[gearAB].params.max_torque",
  "message": "参数 max_torque 的量纲是 kg,期望 m^2*kg/s^2",
  "expected": "m^2*kg/s^2", "actual": "kg",
  "hint": "写成 '40 N*m'", "severity": "error", "tokens": {"param": "max_torque"} }
```
- `code` **稳定且可枚举**(对外契约,不许改语义);
- `path` 是 JSON 路径(Agent 可直接定位);
- `expected/actual/hint` 使错误**可行动**;
- `severity` 与 `level` **正交**(层=查在哪,severity=有多严重;冲突检测用 warning)。

### 15.3 错误码表(节选,全表见附录 A)

| 层 | 码 | 触发 |
|---|---|---|
| L1 | `UNKNOWN_RELATION_TYPE` `DANGLING_REFERENCE` `DANGLING_PREDICATE_REF` `BAD_ARITY` `UNKNOWN_ENTITY_KIND` `DUPLICATE_PREDICATE` `UNKNOWN_IMPLEMENTATION` `MISSING_QUERY` `SELF_CONNECTION` `UNKNOWN_MATERIAL` `IR_PARSE_ERROR` `UNKNOWN_TOP_LEVEL_SECTION`(新) |
| L2 | `MISSING_PARAM` `DIM_MISMATCH` `PARAM_OUT_OF_RANGE` `ENTITY_KIND_MISMATCH` `PORT_QUANTITY_MISMATCH`(新) `PORT_DIRECTION_CONFLICT`(新) `UNKNOWN_LAW`(A1) `LAW_CHANNEL_MISSING`(A7) `FLAW_CONFLICT`(A1,警告) |
| L3 | `RATIO_TEETH_INCONSISTENT` `INIT_RATIO_INCONSISTENT` `NONPOSITIVE_MASS` `BAD_LIMITS` `BAD_EFFICIENCY` `BAD_RATIO` `DOFBALANCE_MISMATCH`(新,见 §24) |

### 15.4 用户律的检查(与内置关系同等对待)

律的**签名**声明:`reads` / `writes` / `params`(量纲 + 域 + 默认)/ `needs`(所需通道)/ `requires`(前提)/ `open_world`。
检查落点:
- 参数越界 → **L2 `PARAM_OUT_OF_RANGE`**;量纲不符 → **L2 `DIM_MISMATCH`**;
- 前提不成立(如 `D ∈ [0,1]` 而初值 −1)→ **L3**;
- 缺少所需通道 → 按 `open_world` 策略:`error` → L2 `LAW_CHANNEL_MISSING`;`skip` → 该关系不生效;`neutral` → 取默认值。

## 16. 保真度与"档位"

### 16.1 选择算法

```
谓词 → 解析出所需可观测量集合 M
     → 在实现晶格里筛出 provides ⊇ M 的实现
     → 按 (代价, tier) 选最便宜者
     → 若某关系无候选 ⇒ 判 UNKNOWN,并说明"升到哪一档/需要什么后端"
```

### 16.1.1 显式偏好(`impl_pref`):软偏好 + 硬需求

用户/Agent 可以在关系上写 `impl_pref: ["penalty_joint"]` 来**指定实现**(例如"给我动力学档")。
规则(2026-10-20 验证时发现并修正,见 `docs/research/verification/README.md`):
- **偏好是软的**:它只决定"在满足硬性要求的候选里先试谁";
- **需求是硬的**:硬性要求 = ①`tier ≥ min_fidelity` ②该关系上被谓词需要的可观测量必须能被产出;
  偏好的实现若满足不了,**不能**被选中(否则判定会缺量)⇒ 回落到可用实现,或判 UNKNOWN 并说明缺什么;
- 偏好的实现 id 未注册 ⇒ **L1 `UNKNOWN_IMPLEMENTATION`**,不静默忽略。

> 修正前,选档器在排序时把偏好顺序抹掉,导致"用偏好选更高保真度"完全无效,
> 而 `run.py` 的归因还在建议用户这么做 ⇒ 建议无效。已修并加 5 条选档回归用例。

### 16.2 动态性传播

同一运动链(共享实体即相邻)上只要有一个关系选了动力学实现,**整链**都要动力学档。
理由要写进 `plan.selections[].reason`,可被审;组合树(A2)落地后推广到整装图。

### 16.3 现行档位

| 档 | 引擎 | 用于 | 典型耗时 |
|---|---|---|---|
| t0 运动学 | `kinematic` | 可达性、限位 | 5 ms |
| t1 解析/静态 | `analytic_ratio` / `lumped_circuit` | 速比、电路 | 1 ms |
| t2 动力学 | `planar`(XPBD) | 刚体/齿轮/接触/执行器 | 0.1–6 s |
| t2' 柔性 | `pbd` / `mixed` | 质点布料 + 抓取 | 20–40 s |

### 16.4 诚实说明:**"保真度"目前没有标尺**

调研结论(FEF 2002:社区内不存在公认的 fidelity 定义与测量方法)⇒ 自动选档缺少可比较的误差函数,
**只能拿代价做代理**。因此:
- 内部一律称 **档位(tier)**,不称"保真度"(避免读者默认它有误差含义);
- **换档必须伴随"档间差异"的显式度量**:同一场景在两档各跑一次,记录关键量的差,
  作为证书的 `tier_delta` ⇒ 结论在换档后仍可比较;
- 不承诺严格后验误差界(误差界依赖可微性,而**换档恰恰破坏可微性**)。

### 16.5 四种判定状态

| 状态 | 含义 | 何时 |
|---|---|---|
| `PASS` / `FAIL` | 结论明确 | 判定量与其不确定带不重叠 |
| `INDETERMINATE` | 落在不确定带内 | 判定量与阈值之差 < 不确定度(ADR-0014) |
| `UNKNOWN` | 当前档位/实现不足以判定 | 缺可观测量、缺后端能力、律不适用 |

## 17. 场景契约与求解器 ABI

### 17.1 场景(scene)数据契约

`lower()` 产出的 scene 是**求解器的唯一输入**,必须是:
- **规整结构(SoA 倾向)**:同类字段连续排列、每条记录定长、索引显式 —— 为 GPU 批量化留路;
- **可复现**:IR → scene 的映射是纯函数(同一 IR + 同一选项 ⇒ 同一 scene);
- **版本化**:`scene_schema@1`,字段增删只允许向后兼容。

批量维约定(为将来"一次跑 N 个场景实例"预留):所有可批量字段在最外层多一个实例维,
随机数种子按实例派生,场景散列(IR 哈希)按实例记录。

> ⚠️ **有意偏离 FMI**:FMI 的设计原则明确写 "Hide data structure"(**刻意不规定**数据布局以求可移植)。
> 我们为了 GPU 批量化**必须**定 SoA + 批量维。偏离只发生在**布局层**,接口仍是显式签名与显式字段
> ⇒ 换后端/换语言仍然可行,批量与 GPU 才拿得到。

### 17.2 对外单位交换格式

内部用 7 维量纲向量;**对外交换**对齐 FMI 3.0.2 §2.4.3 `BaseUnit`:
七个 SI 基本量指数(kg,m,s,A,K,mol,cd)+ rad 指数 + 可选 factor/offset + `relativeQuantity` 标记。
理由:将来外接后端(FMUs、第三方库)时不必再做单位翻译层。

### 17.3 能力清单(capability manifest):两级

| 级别 | 声明什么 | 用途 |
|---|---|---|
| **关系级**(`Impl.capabilities`) | 该实现能表达哪些关系/端口组合、要求哪些 DOF 剖面、是否动态、代价与 tier | 调度器**选实现**时用 |
| **后端级**(`BACKEND_MANIFESTS`) | 该后端能跑哪些关系/实现/剖面、批处理能力、确定性、错误与超时语义 | **运行前**做拓扑合法性检查 |

> ★ **这是我们能比 FMI 做得更好的地方**:FMI 的 capability flags 是 **API 特性级**
> (`canGetAndSetFMUState`/`providesDirectionalDerivatives`/`mightReturnEarlyFromDoStep`…),
> **不描述"此后端能表达哪些关系与 DOF 剖面"** ⇒ master 无法在运行前做拓扑合法性检查或自动降级,
> 只能运行时试错。我们的两级清单让"选不出可用实现"变成**毫秒级的精确错误**。

### 17.4 ABI 契约(求解器接口)

| 项 | 约定 |
|---|---|
| 输入 | scene(schema v1)+ 选项(dt / horizon / record_every / 目标可观测量 / 种子) |
| 输出 | frames(规整)+ observables + 诊断(饱和/能量漂移)+ **结构化错误** |
| 错误 | `{code, message, path, phase, residual, iterations}`;**后端崩溃 ≠ 拒绝表达**,两者可区分 |
| 超时/取消 | deadline 到 ⇒ 结构化错误 `TIMEOUT`;取消是独立信号(不是"算错了") |
| 确定性 | 后端**必须声明** `deterministic`/`stochastic` 与种子策略;否则证书不成立 |
| 失败点 | 宏步边界失败 ⇒ 返回"已完成到 t"+"错误"(语义对齐 FMI 的 `lastSuccessfulTime` + Early Return) |

### 17.5 四种后端形态

| 形态 | 何时用 | 代价 |
|---|---|---|
| `builtin` | 默认;同进程 Python | 慢但可调试 |
| `inproc` | 同进程原生扩展(Rust/C++/pybind) | 需 ABI 稳定;调试较难 |
| `subproc` | 子进程 + JSON(跨语言/跨机) | 序列化开销;崩溃隔离 |
| `offline` | 远程批处理(超算) | **不能逐步交换** ⇒ 只能宏步显式耦合;见 §18.7 |

### 17.6 分工:**我们不做物理引擎**

调研结论明确:CAE / FEM / GPU 生态在**物理规模**上远强于我们(§23 覆盖矩阵第 11 行)。
⇒ 我们的护城河在**判定与证据**层(§19);物理求解器是**可外接的后端**。
这使 B3(场景契约 + ABI + 能力清单)成为**必选项而非可选项**。

## 18. 分区共仿真与多速率

### 18.1 为什么需要它

两个需求共用同一套机制:
- "把某段计算放到空间外,逐步送回" —— 例如外部的放电求解器;
- "退化(磨损/疲劳)与快力学耦合" —— 退化是**慢分区**(宏步),力学是**快分区**(微步)。

### 18.2 跨分区 relation = 耦合边

- 分区内部的关系照常在各自 scene 里求解;
- **跨分区的 relation 不进任何分区的 scene**,而是变成一条 exchange 声明;
- 交换量**直接复用该 relation 自己的端口**(force/torque/velocity/current),**不引入新量纲语义**。

### 18.3 时间栅格与宏步

- 所有分区共享同一时间栅格;每分区声明自己的 `rate`(时间尺度比)与 `substeps`;
- 交换发生在**宏步边界**,宏步是 dt 的整数倍(L2 校验);
- 不同步长的分区之间用"保持/插值"对齐,并在 `assumptions` 里声明。

### 18.4 收敛、加速与松弛

| 机制 | 语义 | 对应 preCICE |
|---|---|---|
| `scheme` | `serial-explicit` / `parallel-explicit` / `serial-implicit` / `parallel-implicit` / `multi` | 同名 |
| `max_iter` | 耦合迭代上限 | `max-iterations` |
| `convergence` | 相对/绝对收敛判据 | `relative-convergence-measure` |
| `acceleration` | `constant` / `aitken` / `IQN-ILS` / `IQN-IMVJ` | 同名 |
| `relaxation` | 松弛因子(显式耦合的稳定性主要靠它) | `relaxation` |
| 失败回传 | 收敛失败 ⇒ 结构化错误 + **残差与迭代次数** | (我们补的:preCICE 只报失败) |

约束:两个隐式方案不得组合;耦合图不得有循环依赖(否则死锁)—— L2 检查。

### 18.5 稳定性(可引用的判据)

显式宏步耦合的稳定裕度主要由**附加质量比(mass ratio)**与依赖**附加质量算子特征值**的结构因子决定;
不稳定通常源于结构的低频柔性模态 ⇒ 工程手段是 **Dirichlet–Neumann 交换 + BGS + 松弛**。
参考:Lorentzon & Revstedt 2022(开放获取)、Degroote et al. 2013(综述)。

⇒ 我们的 `coupling` 段应当**暴露** `mass_ratio` 之类的量或至少让用户能填松弛因子,
并在证书里记录"本次耦合的收敛判据与最终残差"。

### 18.6 退化(慢分区)的处理

1. 内部状态通道(§14.3)承载损伤/疲劳等**带历史的量**;
2. 退化律按**宏步**积分(不进 XPBD 内环);
3. 有效属性 = f(内部状态);每个宏步后**重新 lowering**(IR 是真源,scene 是派生物)⇒ 不变量 4 不破;
4. 累计损伤/剩余寿命进可观测量;"本结论假定 D=0"这类前提进 `assumptions`;
5. **边界**:覆盖连续退化;**不覆盖拓扑变化**(断裂/坍塌)—— 那属结构视图与降阶理论。

### 18.7 超算批处理(`offline`)

调研显示:FMI **删除了异步模式**,进程/远程/批处理**完全不在标准内**;跨机共仿真的事实标准是 DCP。
⇒ 我们的 `offline` 形态定位为**受限/实验性**:
- 只能是**宏步显式耦合**(批处理没有逐步交互能力);
- 物理上要求耦合项比主结构"慢"(否则显式宏步发散)—— 这是真实的物理要求,不是工程妥协;
- 作业提交/回填语义需要新造(FMI 无、DCP 无)。

## 19. 证据与证书

### 19.1 证书字段表(对齐 NASA-STD-7009B 的"结果评估因子")

| 我们的字段 | 含义 | 7009B 对应 |
|---|---|---|
| `verdict` | `PASS`/`FAIL`/`INDETERMINATE`/`UNKNOWN` | acceptance criteria |
| `value` / `threshold` / `margin` | 数值契约 | acceptance criteria |
| `accuracy` / `uncertainty` | 该量的不确定度(重放散布/求解器容差) | **Uncertainty Characterization** |
| `witness` | 见证点:哪个时刻、哪个对象、哪个量 | **Results Robustness** |
| `trace` | 因果链(事件 → 关系 → 参数 → 数值) | Results Robustness(扩展) |
| `assumptions` | 前提账本(见 §19.3) | **Input Pedigree** |
| `attribution` | 归因到具体关系/参数 | **Technical Review** |
| `provenance` | 引擎/求解器/配置/步长/种子/场景 IR 哈希 | **Data Pedigree** + Repeatability |
| `saturation` | 执行器/传动触顶 | (我们独有) |

### 19.2 判定状态与不确定带

- 判定量与其不确定带**不重叠** ⇒ `PASS`/`FAIL`;
- **重叠** ⇒ `INDETERMINATE`,必须"升保真度或缩小容差",**不得报 PASS**;
- 缺可观测量 / 缺后端能力 / 律不适用 ⇒ `UNKNOWN`,并写明"缺什么、升到哪一档能判定"。

### 19.3 `assumptions` = 模型变更账本

不只是字符串列表,而是四类结构化条目(借鉴 robowright 的 model-change 分类):

| kind | 含义 | 例 |
|---|---|---|
| `model_change` | 我们对模型做的改动 | `motor_gain_autotune`: m1 kp=142.857 (I=0.00286 kg·m²,两端 ixx 并联等效) |
| `solver_setting` | 求解设置 | dt=0.002 s、record_every、迭代次数、种子 |
| `physical_assumption` | 建模前提 | 准静态初始化、不可拉伸、μ 恒定 |
| `source_fact` | 来自用户/规格书的事实 | 厂商给的额定转矩 |

每条带 `what` / `detail` / `source` / `confidence: fact|guess`。
**关键动作**:`lower()` 的自动增益标定必须**留痕** —— 否则 Agent 拿到 PASS,
却不知道这个 PASS 是在一组我们自己知道偏硬的增益下得到的(证据黑洞)。

### 19.4 见证点 → 因果链

- `witness`:**哪个时刻、哪个对象、哪个量**(最小可用);
- `trace`:**因果链**(升级版)—— 事件 → 关系 → 参数 → 数值 → 阈值 → 差距。
  例:归因从"因为 μ 不够"升级为
  **"jaw_L↔cloth 法向力 2.1 N,摩擦容量 0.735 N < 需求 3.0 N"**。

### 19.5 可观测量分层(且可扩展)

| 层 | 例子 | 谁产出 |
|---|---|---|
| 结果级 | `ratio_error` `joint_margin` `applied_torque` `reach_error` | `probes.py`(当前硬编码) |
| 接触/约束级 | 每个接触点的法向力/切向力、父级反力 | 借鉴 Newton 的 Solver Observables |
| 状态级 | 内部通道值(损伤、疲劳) | A7 |

★ **可扩展性是硬需求**:Agent 要写"装配是否成功"这类判据,就得能引用**新的可观测量**
(装配间隙、有效接触点数、同轴度)⇒ 后端在能力清单里声明"我能产出哪些可观测量",
用户律可注册新的 ⇒ 判据的原料与判据本身一样可插拔。

### 19.6 可复现性的现实

实测(arXiv 2610.00008):同一场景重放 1000 次产生 **584 个不同的审计链哈希**;
作者靠**关掉接触物理(mocap)**才拿到字节级一致 ⇒ **高保真接触与字节级可复现当前互斥**。

⇒ 我们的选择:
- 基线判定用"**结论一致 + 数值容差**"(不是逐位一致);
- 证书必须带 `accuracy`/`uncertainty` 与 `provenance`;
- **重放稳定性进回归基线**(同一场景重复跑 N 次,散布必须落在声明的不确定度内)——
  这把"数值发散"从人工发现变成自动检测;
- 可微后端(梯度)只能当**提示**,不能当**证据**。

### 19.7 归因的层级

| 层 | 归因到 | 例 |
|---|---|---|
| 1 | 判定量 | "速比 0.123 ≠ 声明 −0.5" |
| 2 | 关系/接触 | "gearAB 打滑" |
| 3 | 参数 | "efficiency=0.98 不足以弥补 40% 滑动" |
| 4 | 模型变更 | "该结论依赖被覆盖的增益(见 assumptions)" |

## 20. 扩展机制

### 20.1 三个注册表

| 注册表 | 装什么 | 关键字段 |
|---|---|---|
| 关系实现 | 某关系的具体算法 | `id` `tier` `cost` `provides` `dof_support` `capabilities` `solver` |
| 法则(LAW) | 状态演化律/本构律 | `id` `kind` `reads` `writes` `params` `needs` `requires` `open_world` `body` |
| 零件(LIBRARY) | 可复用片段 | `id` `version` `provides` `requires` `params` `body` `provenance` |

### 20.2 律的形状:照抄 MLIR 三件套

MLIR 的做法是"扩展不改核心"的行业范式:
**原型(ODS/Attribute)→ 约束(Constraints)→ 诊断(Diagnostic)**,扩展发生在**编译期**,而不是"运行时把新公式塞进解释器"。

⇒ 我们的律:
```
律 = 声明式签名(reads/writes/params/needs/requires/open_world) + 验证器 + 体
```
- **验证器**在 L2/L3 跑(量纲、参数域、前提、通道存在性);
- **体**可以是 in-process 可调用体,或按 §17.4 的 ABI 外接;
- **体不得读全局状态**(与不变量 3 一致;Modelica 用 `purity` 做同样的事);
- **体不得是任意回调**(参数只能是组件引用/常量/数组尺寸 —— Modelica external functions 的同款限制)。

### 20.3 开放世界三态

律自己声明"所需通道缺失时怎么办":
- `neutral`:取声明的默认值(视为"无此属性"),律照常适用;
- `error`:缺失即 L2 报错(要求显式);
- `skip`:只在**双方都声明**该通道的关系上生效(类似 join 条件)。
⇒ 开放世界被**显式化**,而不是靠全局约定。

### 20.4 零件库 = 模式目录

零件库文档应当写成**模式目录**(Alexander《A Pattern Language》/ GoF / Tidwell《Interaction Patterns》的做法),
每个零件写清:
**意图(解决什么问题) / 形态(提供什么) / 代价 / 与其它模式的关系 / 什么时候不要用它**。
这既是给人看的,也是 Agent 需要的(它要按意图选零件)。

## 21. Agent 接口与闭环

### 21.1 定位:建模工具链,不是问答服务

```
Agent 写模型(代码) ──► 编译器(分层静态验证) ──► 测试(回归基线) ──► CI(确定性退出码)
        ▲                                                        │
        │                                                        ▼
        └────────── 迭代 ◄── 物理(求解器) ◄── 判定 API(证书) ◄──┘
```
**判定函数 = 模型文档里的谓词**。系统不猜 Agent 的意图,而是把 Agent 写的判据**求值并给出证据**。
因此"自然语言问句 → 判定"这一层**不是我们的核心**;核心是"声明式判据 → 可复核结论"。

### 21.2 CLI 的机器可读契约

- `--json` 输出**稳定信封**:`{"schema":"simspace/run@1","run_id":...,"status":...,"certificates":[...],"artifacts":{...}}`;
- **确定性退出码**:`0` 全通过 / `1` 有 FAIL / `2` 模型非法 / `3` 判定不确定 / `4` 求解器失败;
- **稳定错误码**(与 §15.3 同一套);
- 所有错误也要在 `--json` 里结构化返回(不只给日志文本)。

### 21.3 谓词即合同

把判定当"合同"(端口 + 阈值)、把证书当"monitor 的裁决" —— 运行时验证领域已有成熟范式
(ModelPlex、层次合同验证、monitor-based runtime verification、合同状态机)。
好处:判定语义、失效条件、监控点都有公认词汇,不必自造。

### 21.4 迭代闭环与"档间差异"

Agent 迭代时最关心"我这次改动是进步还是退步"⇒ 证书要能**跨运行比较**:
- 同一场景的新旧两次运行,关键量的差(档间差异 `tier_delta`);
- 容差与不确定度一起给出,避免把噪声当进步。

### 21.5 人在环路

人仍然可以:看证书(而不是看轨迹猜)、看 `trace`、调参数、锁定某个档位不改。
**可复核**是给人的;"可自动判定"是给 Agent 的 —— 两者共用同一份证书。

## 22. 内核架构与运行时

### 22.1 模块地图

| 文件 | 行数 | 职责 |
|---|---|---|
| `ir.py` | 260 | 模型文档 dataclass + 严格加载(IRError 带 JSON 路径) |
| `units.py` | 237 | 量纲/单位解析(`parse_unit`/`parse_quantity`) |
| `registry.py` | 401 | 关系类型表(端口/参数/守恒/实现晶格)+ 实体类型 + DOF 剖面 |
| `verify.py` | 489 | L1/L2/L3 校验(Diagnostic 带 level/code/path/expected/actual/hint) |
| `select.py` | 250 | 目标导向实现选择 + 动态性传播 |
| `lower.py` | 523 | IR → 引擎程序(IR→scene 的可复现映射) |
| `engine.py` | 1096 | 内置求解器:planar(XPBD)/pbd/mixed/kinematic |
| `probes.py` | 399 | 可观测量 + 见证点 + **饱和(触顶)**提取 |
| `certificate.py` | 287 | 断言引擎 + 证书 + 规则式归因 |
| `run.py` | 436 | plan/run 编排 + 产物落盘(CSV/JSON/SVG/MD) |
| `api.py` | 182 | HTTP 接口 |
| `cli.py` | 130 | 命令行(含 `selftest`) |
| `tests/` | ~1400 | 回归基线(43 用例 + 6 份快照) |

### 22.2 数据流

```
model.json ──▶ ir.load_model ──▶ verify(L1→L2→L3) ──▶ select(实现+档位)
                                                              │
                    lower(IR→scene) ◀────────────────────────┘
                          │
                          ▼
                    engine.simulate_*(scene) ──▶ frames
                                                      │
                     probes.compute ──▶ observables/witness/saturation
                                      │
                     certificate.assert ──▶ certificates(+归因)
                                      │
                          artifacts(CSV/JSON/SVG/MD) + summary.md
```

### 22.3 性能:现状与三条杠杆

实测(本机 / 容器):`robot_arm`(运动学)**5 ms**;`gear_pair` 40–70 ms;
`robot_arm_dynamic` 3.7–6 s;`robot_pick_cloth` 22–37 s(6 s horizon,3000 步)。
热路径问题:**引擎主体是纯 Python**(numpy 只用在 2×2 块求解上,且在"每约束×每迭代"里创建数组,开销反而更大)。

三条杠杆(按性价比):
1. **分层早停**:便宜档先答、边界才升级(运动学 vs 动力学已差 1000×);
2. **数据面向量化/JIT**(逐步 jit + vmap),顺带获得批处理;
3. **场景批处理**(SoA + 批量维 + 批量维上的 vmap)—— Agent 一次要跑几十个变体。

### 22.4 并行路线

- **L-1 步内实体组并行**(冲突图着色 + Jacobi + 欠松弛):对当前规模(4 刚体 + 144 质点)并行度低,收益有限;
- **L-3 场景实例批处理**:**对 Agent 最有价值**(一次多变体);
- 稳定性问题与 §18.5 同族。

### 22.5 容器形态

Docker + supervisord:API(8900)、noVNC、x11vnc、kiosk(自动开 viewer)、RustDesk(可配置)。
内核**热挂载**,改完立即生效;**API 需重启**才加载新代码(`supervisorctl restart simspace-api`)。

## 23. 与外部系统的关系(对标)

### 23.1 覆盖矩阵(摘要)

| 能力 | Modelica+FMI | CAE 商业 | FEM | GPU 物理 | RL 栈 | robowright | **SimSpace** |
|---|---|---|---|---|---|---|---|
| 声明式 IR | ✓ | ◐ | ◐ | ◐ | ◐ | ◐ | ✓ |
| **量纲当类型** | ✓(仅元数据) | ◐ | ◐ | ✗ | ✗ | ✗ | ✓ **差异化** |
| 分层静态验证 | ◐ | ◐ | ◐ | ✗ | ✗ | ◐ | ✓ |
| **目标导向选档** | ✗ | ◐人工 | ✗ | ✗ | ✗ | ✗ | ✓ **空白** |
| **证据化判定** | ✗ | ✗ | ✗ | ◐ | ◐ | ◐✓ | ✓ **空白** |
| **用户可定义判定函数** | ◐ | ✗ | ✗ | ✗ | ✗ | ◐ | ✓ **空白** |
| 零件库 | ✓✓ | ✓✓ | ◐ | ◐ | ◐ | ◐ | ✓ |
| 可插拔后端 + 能力清单 | ✓✓ | ◐ | ◐ | ◐ | ◐ | ◐✓ | ✓ |
| 分区共仿真 | ✓✓ | ✓✓ | ✓✓ | ✗ | ✗ | ✗ | ✓ |
| 开放状态 + 用户律 | ◐ | ◐ | ✓✓ UMAT | ✗ | ✗ | ✗ | ✓ |
| 批量/超算吞吐 | ◐ | ✓✓ | ✓✓ | ✓✓ | ✓✓ | ✗ | ⚠ **不自己做** |

### 23.2 该抄的(有先例、可对齐)

| 机制 | 抄谁 | 落到哪 |
|---|---|---|
| 宏步 + 失败点回传 | FMI CS(`lastSuccessfulTime`、Early Return) | §17.4 |
| 分区 + 外部调度 + 时钟 | FMI SE(Scheduled Execution)、Clocks | §18 |
| 跨机共仿真 | **DCP**(DCPLib:master/slave + UDP/TCP) | §17.5、§18.7 |
| 耦合词汇与收敛加速 | **preCICE** XML | §14.7、§18.4 |
| 后端能力清单(关系级) | FMI capability flags(但按**关系/剖面**粒度,比 FMI 强) | §17.3 |
| 端口物理量与配对 | FMI `terminalKind`/`matchingRule`、Modelica `quantity` | §14.4 |
| 库范式与零件形态 | Modelica package(一包一目录)、Drasil 溯源图 | §14.5、§20.4 |
| 静态分析查什么 | OpenModelica(平衡性、索引约简、结构奇异性) | §15、§24 |
| 预期失败用例 | Modelica-Compliance `TestCase(shouldPass=false)` | 基线负例格式 |
| 断言 + trace + replay | robowright | §19.4、产物 |
| agent 原生 CLI 契约 | newton-cli(`--json` + 确定性退出码) | §21.2 |
| 接触级诊断 | Newton Solver Observables | §19.5 |
| 证书字段与论证结构 | NASA-STD-7009B、GSN | §19.1 |
| 扩展不改核心的形状 | MLIR dialect(原型→约束→诊断) | §20.2 |
| 禁全局状态的形式化 | Modelica `purity` | 不变量 3 的背书 |

### 23.3 不做的(以及为什么)

| 不做 | 理由 |
|---|---|
| 自研 GPU/超算物理引擎 | 生态碾压我们(§23.1 第 11 行);我们做**调度者** |
| 自创耦合格式 | 能对齐 preCICE/FMI/DCP 就不自造(私有词汇的代价:外部接不上) |
| "通用力"式基元 | 会同时毁掉静态检查与证据区分度(ADR-0012) |
| 承诺严格后验误差界 | 换档即破坏可微性 ⇒ 不可兑现(§16.4) |
| 以"完备/图灵完备"为目标 | 不可证伪;应坚持"形式封闭 + 内容开放" |
| 关系类型表无限增长 | 不变量 1:11 个类型 + 30 量级预算;场景靠组合而非新类型 |

### 23.4 有意偏离

| 偏离 | 理由 |
|---|---|
| **定死 scene 布局(SoA + 批量维)**,而非 FMI 的 "Hide data structure" | 批量化/GPU 是硬需求;偏离只在布局层,接口仍显式 |
| **量纲进语言类型系统**(Modelica 没有、FMI 只在元数据) | 真差异化 |
| **能力清单按关系/剖面粒度**(FMI 只到 API 特性级) | 让"选不出可用实现"变成毫秒级精确错误 |
| **证书带不确定度与 provenance**(FMI/CAE 无) | 高保真下"可复核"必须显式承载不确定性 |

## 24. 已知缺口与风险(台账)

| # | 缺口 | 影响 | 台账 |
|---|---|---|---|
| G1 | `joint_margin_final`(稳态裕度)未实现 | 区分不了"瞬态越限"与"稳态越限" | `docs/BASELINE.md` §4 |
| G2 | 增益 auto-tune 用"两连杆 ixx 并联等效惯量",对链式机构偏小约两个数量级 | 默认增益过硬 → 甩动发散;当前靠用户覆盖绕开 | DESIGN §12.3 第 4 条 |
| G3 | 内部状态通道与用户律未实现(A7) | 磨损/疲劳类现象无处安放 | ADR-0012/0013 |
| G4 | 可观测量硬编码 | Agent 写不出新判据 | ADR-0015 |
| G5 | 证书无不确定度、无 provenance | 高保真下"可复核"名不副实 | ADR-0014 |
| G6 | 自由文本诊断(部分)与自由文本 `assumptions` | Agent 难以程序化消费 | ADR-0015 / design-delta 增量 3、11 |
| G7 | 谓词只支持合取,无析取/存在量词 | "存在一组参数使装配成功"表达不了 | ADR-0015(Q14) |
| G8 | 无"自由度平衡/可解性"静态检查 | 装不上的装配只能等仿真跑飞 | §15、§24(design-delta) |
| G9 | 未知顶层段被静默忽略 | 拼装写错会给出"看起来正常"的错误结论 | §14.11 |
| G10 | "保真度"无标尺,只有 tier/代价代理 | 跨档结论的可比性缺支撑 | ADR-0016(Q15) |
| G11 | `fmi-cross-check` 已归档 ⇒ 跨实现一致长期难做 | 我们的"多后端一致"要自建 | 调研 §3.7 |
| G12 | 拓扑变化(断裂/坍塌)不属内部状态 | 需结构视图 + 降阶理论 | ADR-0012 |

> 台账维护规约:修掉一条就在 `docs/BASELINE.md` §4 划掉,并在对应 ADR 的"后果"段补一行。

---

# 附录

## 附录 A. 错误码全表(与负例用例的对应)

| 层 | 错误码 | 触发方式 | 负例用例 |
|---|---|---|---|
| L1 | `UNKNOWN_RELATION_TYPE` | 关系类型不在注册表 | `negative_L1_unknown_relation_type` |
| L1 | `DANGLING_REFERENCE` | 关系引用不存在的实体 | `negative_L1_dangling_reference` |
| L1 | `DANGLING_PREDICATE_REF` | 谓词 `depends_on` 指向不存在的关系 | `negative_L1_dangling_predicate_ref` |
| L1 | `BAD_ARITY` | 参与实体数不符 | `negative_L1_bad_arity` |
| L1 | `UNKNOWN_ENTITY_KIND` | 实体 kind 未注册 | `negative_L1_unknown_entity_kind` |
| L1 | `DUPLICATE_PREDICATE` | 谓词 id 重复 | `negative_L1_duplicate_predicate` |
| L1 | `UNKNOWN_IMPLEMENTATION` | `impl_pref` 指向未注册实现 | `negative_L1_unknown_implementation` |
| L1 | `MISSING_QUERY` | 缺 `query` 段 | `negative_L1_missing_query` |
| L1 | `SELF_CONNECTION` | 关系两端同一实体 | `negative_L1_self_connection` |
| L1 | `UNKNOWN_MATERIAL` | 引用未定义材料 | `negative_L1_unknown_material` |
| L1 | `IR_PARSE_ERROR` | 文档缺 `schema` / 不可解析 | `negative_L1_ir_parse_error` |
| L2 | `MISSING_PARAM` | 必填参数缺失 | `negative_L2_missing_param` |
| L2 | `DIM_MISMATCH` | 量纲不符 | `negative_L2_dim_mismatch` |
| L2 | `PARAM_OUT_OF_RANGE` | 参数越界 | `negative_L2_param_out_of_range` |
| L2 | `ENTITY_KIND_MISMATCH` | 实体类型不被关系接受 | `negative_L2_entity_kind_mismatch` |
| L3 | `RATIO_TEETH_INCONSISTENT` | 齿数与传动比矛盾 | `negative_L3_ratio_teeth_inconsistent` |
| L3 | `INIT_RATIO_INCONSISTENT` | 初速与传动比矛盾 | `negative_L3_init_ratio_inconsistent` |
| L3 | `NONPOSITIVE_MASS` | 质量非正 | `negative_L3_nonpositive_mass` |
| L3 | `BAD_LIMITS` | 限位反了 | `negative_L3_bad_limits` |
| L3 | `BAD_EFFICIENCY` | 效率越界(≤0) | `negative_L3_bad_efficiency` |
| L3 | `BAD_RATIO` | 传动比为 0 | `negative_L3_bad_ratio` |

> 22 个负例全部断言:**错误码 + 层 + 可操作路径/期望值**,且 `plan` 与 `run` 两条路径都必须拒绝。

## 附录 B. 量纲与单位

### B.1 七维量纲向量

`(kg, m, s, A, K, mol, cd)` 的指数;示例:力 `(1,1,-2,0,0,0,0)`、力矩 `(2,1,-2,0,0,0,0)`、
速度 `(0,1,-1,0,0,0,0)`、无量纲 `(0,0,0,0,0,0,0)`。

### B.2 对外交换格式(对齐 FMI 3.0.2 §2.4.3 `BaseUnit`)

```jsonc
{ "baseUnit": { "kg": 1, "m": 1, "s": -2 },   // 七个 SI 基本量的指数
  "rad": 0,                                    // 角度指数
  "factor": 1.0, "offset": 0.0,                // 可选
  "relativeQuantity": false }                 // 相对量(比例/角度)标记
```

### B.3 常用单位换算(系统内置)

| 单位 | SI 值 |
|---|---|
| `mm` / `cm` / `km` | 1e-3 / 1e-2 / 1e3 m |
| `g` | 1e-3 kg |
| `ms` / `min` / `h` | 1e-3 / 60 / 3600 s |
| `kPa` / `MPa` | 1e3 / 1e6 Pa |
| `deg` | π/180 rad |
| `rpm` | 1/60 Hz |

## 附录 C. 关系类型与实现晶格(现行 11 个)

端口的 `kind` 就是**物理量**(force / torque / motion / signal / power)—— 比"量纲"更细,
是将来做端口配对检查的依据(见 §14.4)。

| 类型 | 端口(kind) | 必填参数 | 守恒声明 | 实现(tier, cost) |
|---|---|---|---|---|
| `rigid_joint` | reaction_force(force) · reaction_torque(torque) · relative_angle(motion) · relative_velocity(velocity) | — | 等效单自由度,只传递运动学约束,不凭空产生能量 | `analytic_constraint`(0,0.01) · `penalty_joint`(2,1.0) |
| `contact` | normal_force · tangential_force · friction_capacity(force) · penetration · slip(motion) | — | 非穿透;库仑锥 \|Ft\| ≤ μ·Fn | `aabb_test`(0,0.001) · `analytic_friction`(1,0.05) · `penalty_contact`(2,3.0) |
| `transmission` | torque_in/out(torque) · speed_in/out(velocity) · ratio_error · jam(signal) | `ratio` | P_out ≤ η·P_in;瞬时转矩平衡 | `analytic_ratio`(0,0.001) · `mesh_tooth`(2,5.0) |
| `elastic` | force(force) · extension(motion) | `stiffness` | 弹性势能守恒 | `linear_spring`(1,0.5) · `nonlinear_spring`(2,1.5) |
| `actuation` | applied_torque(torque) · applied_force(force) · target(signal) | — | 功率 = 力矩×角速度;无源执行器必须显式供能 | `ideal_source`(0,0.01) · `motor_dynamic`(2,1.0) |
| `sensor` | value(signal) | — | — | `ideal`(0,0.001) · `noisy`(1,0.1) |
| `support` | reaction(force) | — | 固定端不移动 | `fixed`(0,0.001) |
| `grasp` | grasp_force(force) · grasp_slip(motion) | — | 抓取不产生能量;滑脱时动量由接触/摩擦耗散 | `latch_grasp`(1,0.2) · `compliant_grasp`(2,1.0) |
| `thermal_link` | heat_flow(power) | — | 热流守恒 | `lumped_thermal`(0,0.01) |
| `electrical_link` | current · voltage(signal) | — | 电流守恒(KCL) | `lumped_circuit`(0,0.01) |
| `fluid_coupling` | drag_force · lift_force(force) | — | 流体对刚体的作用力矩平衡(不凭空造能量) | `linear_drag`(1,0.5) · `resolved_cfd`(3,100.0) |

**其中 4 个尚未被 `lower()` 降级**(`sensor` / `thermal_link` / `electrical_link` / `fluid_coupling`):
它们只有注册表条目与静态判定,还没有动力学实现 ⇒ 风电、闪电、传感反馈**在词汇表里已就位、在库里还没有**。

### C.1 实体类型与 DOF 剖面

| 实体 kind | 允许的 DOF 剖面 | 说明 |
|---|---|---|
| `body` | lumped_rigid | 一般刚体 |
| `link` | lumped_rigid | 连杆(与 body 同剖面,语义不同) |
| `deformable` | pointwise, continuum | 柔性体(布料/软体) |
| `fluid` | continuum | 流体 |
| `thermal` | lumped_scalar | 热网络节点 |
| `electrical` | lumped_scalar, graph | 电路节点/网络 |

DOF 剖面全集:`pointwise` · `continuum` · `lumped_rigid` · `lumped_scalar` · `graph` · `neuron`。
**目前只有 `lumped_rigid`(且是 2D 三自由度)与 `pointwise` 有执行器。**

## 附录 D. 完整示例

### D.1 模型文档(`examples/robot_arm_dynamic.json`,节选)

```jsonc
{
  "schema": "simspace/model@1",
  "meta": { "id": "robot_arm_dynamic", "desc": "机械臂的动力学档:跟踪误差与关节力矩是否超限" },
  "space": { "gravity": [0, -9.80665, 0] },
  "materials": { "steel": { "density": "7850 kg/m^3" } },
  "entities": [
    { "id": "base",  "kind": "body", "dof": "lumped_rigid",
      "geometry": { "type": "box", "size": [0.2, 0.2, 0.1] },
      "material": "steel", "properties": { "mass": "5 kg", "ixx": "0.01 kg*m^2" },
      "state": { "x": "0 m", "y": "0 m" } },
    { "id": "link1", "kind": "link", "dof": "lumped_rigid", "...": "..." }
  ],
  "relations": [
    { "id": "j1", "type": "rigid_joint", "between": ["base", "link1"],
      "params": { "joint_type": 0, "limit_lo": "-170 deg", "limit_hi": "170 deg" } },
    { "id": "m1", "type": "actuation", "between": ["base", "link1"],
      "params": { "max_torque": "25 N*m", "max_speed": "4 rad/s" },
      "attrs": { "joint": "j1", "kp": 30.0, "kd": 18.0, "ki": 30.0, "ki_max": 80.0 } }
  ],
  "query": {
    "predicates": [
      { "id": "reach_ok", "expr": "reach_error < 0.01", "depends_on": ["j1", "j2", "m1", "m2"] },
      { "id": "torque_ok", "expr": "applied_torque < 25", "depends_on": ["m1", "m2"] }
    ],
    "reach": { "target": [0.3, 0.3], "tolerance": "0.01 m" }
  }
}
```

### D.2 证书输出(`plan`+`run` 之后)

```jsonc
{
  "schema": "simspace/run@1", "run_id": "…", "status": "ok",
  "summary": "2 passed, 0 failed, 0 unknown",
  "certificates": [{
    "predicate": "reach_ok", "verdict": "PASS",
    "expr": "reach_error < 0.01", "value": 0.004135810530868224,
    "threshold": 0.01, "margin": 0.5864189469131755, "unit": "m",
    "fidelity": { "j1": "penalty_joint", "j2": "penalty_joint", "m1": "motor_dynamic", "m2": "motor_dynamic" },
    "assumptions": [ { "kind": "model_change", "what": "motor_gain_autotune",
                       "detail": "m1: kp=30 kd=18 ki=30(用户覆盖)", "source": "example:attrs", "confidence": "fact" } ],
    "witness": { "t": 2.664, "entity": "gripper", "value": 0.004135810530868224 },
    "evidence": { "curves": ["observables.csv"], "frames": ["trajectory.json"], "scene": ["scene.svg"] },
    "attribution": [],
    "saturation": [
      { "kind": "actuator", "id": "m1", "peak_torque": 13.961658751480236, "limit": 25.0,
        "duty": 0.5584663500592094, "saturated": false, "frames_at_limit": 0 },
      { "kind": "actuator", "id": "m2", "peak_torque": 12.0, "limit": 12.0,
        "duty": 1.0, "saturated": true, "frames_at_limit": 164 }
    ]
  }]
}
```

> 注意 `m2` **饱和=true**:谓词通过,但执行器贴着上限跑 —— 这条信息必须留在证书里(ADR-0008)。

## 附录 E. 术语表

| 术语 | 一句话 |
|---|---|
| IR | 模型文档(稳定契约,JSON) |
| 档位(tier) | 实现的保真度档:0 解析/运动学 → 3 场求解。**我们不用"保真度"这个词**(无标尺) |
| 场景(scene) | lowering 的产物:交给求解器的规整程序 |
| 可观测量(observable) | 从仿真里抽出的量(结果级/接触级/状态级) |
| 谓词(predicate) | 对可观测量的一阶断言;**判定函数就是它** |
| 证书(certificate) | 一次判定的完整证据:结论+数值+阈值+裕度+见证点+假设+归因+饱和 |
| 见证点(witness) | 失败发生的时刻与对象 |
| 假设(assumptions) | 结论成立的前提(结构化账本,四类) |
| 归因(attribution) | 为什么失败:指到关系/参数/模型变更 |
| 饱和(saturation) | 执行器/传动"触顶"信息,与判定解耦 |
| 内部状态变量(z) | 实体携带的、带历史的非几何量(损伤/疲劳/温度) |
| 律(law) | 用户可写的状态演化/本构函数(带签名与报错) |
| 零件/片段(Fragment) | 可实例化的可复用组件(带接口契约与来源) |
| 耦合清单(coupling manifest) | 声明式描述分区拓扑、交换量、宏步与收敛方案 |
| 能力清单(capability manifest) | 后端声明"我能表达什么/产出什么/是否确定" |

## 附录 F. 文档地图与累积规约

```
simspace/
├── docs/                ← 全局设计文档(唯一真源)
│   ├── DESIGN.md        ← 本文件:总体设计(为什么 + 是什么 + 怎么组织)
│   ├── ARCHITECTURE_v1.md  ← v1 提案与缺口表(逐项标注已实现/差异)
│   ├── BASELINE.md      ← 行为契约:场景预期结果/负例清单/已知缺口台账
│   ├── ROADMAP.md       ← 状态看板(每 session 必更)
│   ├── adr/             ← 决策记录:一条决策一篇,编号递增,正文不可变
│   ├── research/        ← 调研与设计增量(外部证据 + 可执行工单)
│   └── (bench.md / rl_adapter.md / research/ 等:各轨道预留)
├── prompts/             ← 给 Session 的提示词(一次性消费)
├── kernel/simspace/     ← 内核
├── kernel/tests/        ← 回归基线(43 用例 + 6 份快照)
├── examples/            ← 6 个场景
└── viewer/              ← 浏览器可视化
```

**每个 session 必做四件事**(详见 `docs/README.md` §2.1):
①更新 `ROADMAP.md` ②有决策就写一篇 ADR ③按"改了什么 → 更新哪篇"的路由表同步正文 ④提交并打 tag。

## 附录 G. 决策索引(ADR 一览)

| # | 标题 | 一句话 |
|---|---|---|
| 0001 | 三层验证是唯一的"编译期"通道 | L1 结构 / L2 接口量纲 / L3 静态物理,某层致命即停 |
| 0002 | 不变量:加场景不加关系类型 | 关系类型总数应稳定在 30 量级,场景数无上限 |
| 0003 | 证书三要素 | 见证点 / 证据 / 归因必须齐备 |
| 0004 | 目标导向实现选择 + 动态性传播 | 按谓词选最便宜实现;整链同步升档 |
| 0005 | 可达性用运动学档 | "够不够得着"是几何问题,别用动力学档回答 |
| 0006 | 块求解 + 增益按惯量标定 | 链式约束用块求解;增益自动标定(已知偏差见 G2) |
| 0007 | 回归基线必须钉住"预期失败" | 分不清"我改坏的"还是"本来就这样" |
| 0008 | 饱和诊断不得抹除 | 贴着上限跑 ≠ 裕度充足 |
| 0009 | 文档分两组 | `prompts/` 一次性,`docs/` 长期真源 |
| 0010 | 独立 git 仓库 | 分支 + 里程碑 tag + 禁止改历史 |
| 0011 | 词汇/库/链接器三分 + 分区共仿真 | 新物理加在库,外部求解器加在链接器 |
| 0012 | 基元层与定律层;退化的处理 | S1 状态(含内部通道)/ S2 作用 / S3 账本;磨损=慢分区 |
| 0013 | 开放状态通道 + 律是一等公民 | 形式封闭 + 内容开放;用户律带签名与报错 |
| 0014 | 可复现性 vs 证据 | 证书必须带不确定度;重放稳定性进回归 |
| 0015 | 判定函数是一等公民 | 谓词即判定函数;可观测量也必须可扩展 |
| 0016 | 证书对齐标准;承认保真度无标尺 | 对齐 NASA-STD-7009B / GSN;内部改称"档位" |
| 0029 | IR 顶层段的字段级裁决 | 字段级规格只认 design-delta §0.4 对齐表 |
| 0030 | "图灵完备"的替身 = DEC 六判据 | 表达/组合/保真/证据/扩展/可判定;**沉默是缺陷,不是特性** |
| 0031 | 模型 = 程序:重做成图灵完备 | 信任从"语言封闭"换成"证据分档";Spec 是声明核心 |
| 0032 | 对 ADR-0031 的压测裁决 | **架构保留,补 11 条规格**;43 案例 0 推翻架构 / 31 规格缺口 / 2 不支持 |

---

# 第三部分:表达力论证(§25,C2 轨道,2026-10-21 追加)

> ⚠️ **本节的"判据"部分已被 §26 推翻。**
> §25 论证的是"给'图灵完备'找一个**可判定替身**"——**那是个错的问题**;
> 正确的问题是"**把当前方案整个推翻,重做一个真的图灵完备的方案**"(§26 / ADR-0031)。
> ⇒ **DEC 六判据作废**;但 §25 的 **27 个案例、9 个缺陷、71% 契约落空**全部保留,
> 转为 §26 新基座的**验收清单**。§25 的**证据层**结论(沉默禁令 / provenance / 逐关系观测量)并入 §26.3。

> 本节是**追加**的,不修改 §0–§24。完整论证在
> [`docs/research/expressiveness/`](./research/expressiveness/):
> [`criterion.md`](./research/expressiveness/criterion.md)(判据,已作废)·
> [`cases.md`](./research/expressiveness/cases.md)(27 个案例)·
> [`gap-roadmap.md`](./research/expressiveness/gap-roadmap.md)(缺口 → 轨道)·
> [`README.md`](./research/expressiveness/README.md)(一页纸)
> 可跑证据:[`docs/research/verification/C2_README.md`](../../verification/C2_README.md)
> 决策:[ADR-0030](./adr/0030-decidable-evidence-closure.md)(**已被 ADR-0031 取代**)

## 25. 表达力判据与案例集摘要

### 25.1 替身:可判定证据闭包(DEC)

§23.3 已经写了"不以完备/图灵完备为目标(不可证伪)",但没说"用什么"。
§25 补上:**用六条可证伪的判据**。

| 记号 | 判据 | 一句话 |
|---|---|---|
| **C1** | 表达闭包 | 任何目标导向的物理问题都能写成 (模型文档, 谓词集) |
| **C2** | 组合闭包 | A、B 可表达 ⇒ A∘B 可表达,**且结论守恒** |
| **C3** | 保真闭包 | 要么被判定,要么明确判 UNKNOWN 并说清"缺什么才能判定";**任何被声明但未被消费的东西必须产生诊断(沉默禁令)** |
| **C4** | 证据闭包 | 任何判定都能被第三方复核 |
| **C5** | 扩展闭包 | 新现象 = 加实现/零件/律,**不改语言与验证层语义** |
| **C6** | 可判定性 | 每层检查有限时间给出结论(不挂起、不崩溃) |

**为什么不用"图灵完备"**:它是一个关于**可计算函数类**的全称陈述,
① 不保证答案有证据;② 与不变量 5(禁止任意回调)**直接冲突**(图灵完备要求任意程序作一等值);
③ **不可被证伪**,因而不能当工程目标;④ 在物理域"完备"是负债而不是美德(能表达一切的空间无法告诉你答案哪部分可信)。
DEC 比图灵完备**多**要求:终止性、证据性、语义忠实性、单调性、判据自身可证伪;
**少**要求:不要求能算一切、不要求无界递归、不要求"任何问题都写得出来"(由 C3 接管)、不承诺保真度有统一标尺。

### 25.2 当前评级(2026-10-21,由 27 个案例压出来的)

| # | 判据 | 评级 | 关键反例 |
|---|---|---|---|
| C1 | 表达闭包 | **部分成立** | 案例 20(物质输运:词表没有 mol/s 端口,L1 拒绝)· 案例 6(断裂:要改"关系集合静态"这条语言语义)· 案例 13(柔性绳:卡在**库**层,`elastic` 无质点实现) |
| C2 | 组合闭包 | **不成立** | 案例 26:两级减速器串联后速比误差 0 → **0.243**,而引擎自报 `2.2e-16`/`slipping=false` ⇒ 结论不守恒 |
| C3 | 保真闭包 | **部分成立** | 三处沉默:未知顶层段被忽略(案例 5/24)· 谓词取窗口被忽略(案例 24)· **存在性提问被静默当成"当前参数的合取"**(案例 21) |
| C4 | 证据闭包 | **部分成立** | 无 provenance(案例 27:两份参数不同的模型给出**逐字段相同**的证书)· 数字可能不属于它自称的关系(案例 22)· `provides` 契约 **71% 落空**(案例 23) |
| C5 | 扩展闭包 | **部分成立** | 正向:风/水/闪电/热/传感**零新增关系类型**(案例 1/2/3/7/19)。反向:案例 20(必须加类型)· 案例 21(判定语言要长量词) |
| C6 | 可判定性 | **部分成立** | 谓词解析错误**崩溃**(案例 21b)· L2 误杀可判定模型(案例 25)· 退出码无法区分 FAIL 与 UNKNOWN(案例 27) |

### 25.3 对既有结论的三条修正(敢于推翻)

1. ★ **§23.3 的"形式封闭 + 内容开放"太弱,不可证伪 ⇒ 被六条判据取代**(理念保留,验收换判据)。
2. ★ **ADR-0011 的"词汇/库/链接器"三分方向正确,但只兑现了一半**:
   "新现象落在库"成立(5 个案例零新增类型);但**既有词汇在库层的覆盖有洞** ——
   `Impl.provides` 承诺的 35 个可观测量里 **25 个(71%)在探针层没有产出**,
   4 个已注册关系类型没有任何实现路径 ⇒ **"加库"必须补上"库要声明并兑现它能产出哪些可观测量"**。
3. ★ **§16.4"保真度无标尺"的真实后果比文档写的更严重**:
   不只是"跨档不可比",而是**同一个量在系统内部有两个互相矛盾的口径**
   (引擎内部 `gear.ratio_error` 测"自己投影完的残差",证书测实际角速度,差 24 个百分点)
   ⇒ 需要一条"**口径唯一真源**"规则,否则"证据化"在组合场景里会自我矛盾。

### 25.4 五个体检指标(把判据变成仪表盘)

| # | 指标 | 今天 | 判据 |
|---|---|---|---|
| M1 | `Impl.provides` 承诺中探针层没有产出的比例 | **71%** | C4 / C3 |
| M2 | 证书缺失的 provenance 子字段数 | **7** | C4 |
| M3 | CLI 退出码可区分的判定状态数 / 4 | **2** | C6 |
| M4 | 顶层段白名单覆盖率(已实现 / §14.1 承诺) | **5/10** | C3 / C5 |
| M5 | 逐关系可观测量的归属正确率(抓取类) | **0/2** | C4 / C2 |

### 25.5 轨道顺序建议(拍板权在人;依据见 `gap-roadmap.md` §3)

```
P0(契约热修 ≈1.5 人日) → A1 → A7a(通道+律) → B3(并行启动) → A2 → A3 → A4 → A5 → A6(含 A7b) → C3(判定语言,新)
```

- **P0**:7 条已定位的缺陷(未知段被忽略 / L2 否决式 / 谓词崩溃 / 退出码歧义 / `provides` 少一个逗号 / 无 provenance / 抓取观测量塌缩),
  合计 ≈1.5 人日,**直接消灭 8 处沉默**。本次 session **只报告 + 加回归用例**,不改内核语义。
- **A7 从链尾提升到 A1 之后**(拆 A7a/A7b):**案例计数上独占 5 个**(磨损/摩擦生热/塑性/相变/疲劳,同构 ⇒ 一次落地解锁一族)。
- **B3 提前到与 A1 并行**:它是 A6/A7b/用户律的共同前置,ADR-0015 已判其为必选。

### 25.6 与本节相关的台账更新

§24 的 G1–G12 与本次新增的 18 条缺口已在 `docs/research/expressiveness/gap-roadmap.md` §1 合并去重;
其中 **G3(内部状态通道与用户律)第一次拿到案例计数(5 个)**,**G4/G5/G7/G9/G10/G12 第一次被量化或坐实**。
新增缺口编号沿用 `N*` 前缀(N1–N25),**不改动 §24 的既有编号**(旧编号在台账里指向合并后的条目)。

---

# 第四部分:图灵完备重设计(§26,C2′ 轨道,2026-10-21 追加)

> **本节推翻 §0 的两条不变量、ADR-0002、ADR-0011 的词汇层,并取代 ADR-0030。**
> 决策:[ADR-0031](./adr/0031-turing-complete-substrate.md)
> 完整设计:[`docs/research/turing-complete/`](./research/turing-complete/):
> [`README.md`](./research/turing-complete/README.md)(一页纸)·
> [`design.md`](./research/turing-complete/design.md)(架构)·
> [`substrate.md`](./research/turing-complete/substrate.md)(语言分层与运行时)·
> [`evidence.md`](./research/turing-complete/evidence.md)(证据分档)·
> [`migration.md`](./research/turing-complete/migration.md)(推翻/保留/重排)
> 可跑原型与实测:[`docs/research/verification/TC_README.md`](../../verification/TC_README.md)
> **前置**:§25 的 27 个案例与 9 个缺陷(验收清单,见 §26.3)

## 26. 新的基座:模型 = 程序,Spec = 声明核心,证据 = 制度分档

### 26.1 为什么这次真的要做图灵完备(领域论证)

§25 误把"图灵完备"当成要绕开的口号。**它不是口号,是这个域的硬需求**:

| 论证 | 内容 | 旧设计的失效点 |
|---|---|---|
| **规模** | 真实模型常常是**程序生成**的:10⁶–10⁹ 网格、10⁵ 零件的递归装配、10⁴ 参数变体 | 声明式 IR 的规模上限 = "人手写得完";`library`+`uses`(A3)是手工造的**有限宏系统**(能展开一层,不能递归/条件/按参数生成) |
| **行为** | 本构/律/观测/求解器本质是程序(带分支、带迭代、带递归的状态更新) | "声明式签名 + 受限体"**图灵不完备** ⇒ 表达不了率相关塑性、韧性、纤维缠绕 |
| **元层** | 网格生成、符号化简、单位推导、自动分区、降阶都是程序 | 每加一种就得改一次内核 ⇒ 违背"加库不动语言" |
| **选档** | 目标导向选档的候选必须能无穷多 | 候选是 `Impl` 表里的 20 项 ⇒ 天花板写死在代码里 |
| **词表的洞** | C2 案例 20:`mol/s` 无端口可承载 | 封闭的 11 类型词表**真的有洞**;ADR-0002 的"加场景不加类型"变成了"碰到洞就卡住" |

### 26.2 架构

```
  模型程序(Python,Turing 完备) ──预算内执行──► Spec(声明式,可机器检查)
        │                                        │  L1/L2/L3(今天的检查器,一字不改)
        │ 六个扩展点:类型/行为/律/观测/求解器/变换 ▼
        │                                    目标导向选档(候选 = 程序)
        ▼                                              ▼
  L0 Python(接口/编排)              L2 原生 Rust(积分/约束/场景 SoA+批量)
                                                     ▼
                                        证书(regime + provenance + 预算 + 未检查清单)
```

| 层 | 语言 | 内容 |
|---|---|---|
| **L0 编排/接口** | **Python** | Agent 交互、CLI、CI、胶水 |
| **L1 模型/扩展源码** | **Python(认证子集 + 可转译)** | 模型程序、关系行为、律、观测量、求解器、模型变换 |
| **L2 数值内核** | **原生(Rust,PyO3)** | 积分器、约束求解、场景(SoA + 批量维)、批量行为执行器 |
| **L3 外部求解器/硬件** | C/C++/CUDA(B3 ABI) | 外部 FEM/CFD/GPU |

**语言决策的依据是实测,不是口味**(`TC_BENCH_boundary.py`):
- 当前**纯 Python 内核**只有 **940–28227 step/s**(比实时慢 60–1000 倍),批处理后有 **6–92×** 余量
  ⇒ **核心换原生**的收益比"把用户代码变快"大一个数量级;
- 但**顺序不能反**:核心快 40–90 倍后,解释调用的固定税(~100 ns/次)立刻变成新瓶颈
  (159 约束时每步需要 159 次调用、只负担得起 60 次)
  ⇒ **核心原生之后,必须紧接着给用户代码一条编译/转译路径**;
- ⇒ **决定性能的是"调用粒度(macro/step/batch)+ 编译资格",不是语言名字**;
  **不新造语言**,要造的是**认证子集分析器 + 转译器**(同一份资格同时买到"可静态判定"与"进快路径")。

### 26.3 证据:信任从"语言封闭"换成"制度分档"

TC ⇒ 静态验证不再完备 ⇒ 旧设计的"毫秒级失败"只在**一个档位**成立。
证书新增一个**一等字段**:

| `verification_regime` | 程序侧 | 产物侧 | 承诺 |
|---|---|---|---|
| `certified` | 在认证子集内 | L1/L2/L3 全过 | 结论的**来源**可被第三方静态复核 |
| `partial` | 不在认证子集 | 全过 | 只承诺**产物**的性质 |
| `unchecked` | 不在认证子集 | 未检查 | 只承诺"这次运行产出了这些数" + 程序哈希 |
| `failed` | — | 检查不过 / 预算耗尽 | **没有结论**,只有结构化错误 + 见证点 |

配套:`provenance{program_sha256, spec_sha256, seed}`、`budget`、`capability_violations`、
**`unchecked`(未被检查的清单 —— 沉默禁令的正面形态)**。

> **§25 的 9 个缺陷 = 新基座的验收清单**(一一映射见
> [`research/turing-complete/evidence.md`](./research/turing-complete/evidence.md) §4)。
> 其中 C2-B9(链式约束下内部诊断与证书矛盾)只能靠 L2 原生重写真正解决。

### 26.4 不变量与 ADR 的处置

| 对象 | 处置 |
|---|---|
| 不变量 ① 加场景不加关系类型 | **推翻**(类型由程序声明) |
| 不变量 ③ 只允许局部量 | **降级为契约 + 审计**(TC 下无法彻底禁止) |
| 不变量 ⑤ 参数可张量化、禁任意回调 | **推翻**(降级为性能提示:行为有 macro/step/batch 粒度) |
| 不变量 ⑦ 时间/空间有界 | **加强**(预算成为强制机制) |
| 不变量 ②④⑥⑧ | **保留** |
| ADR-0002 / ADR-0011(词汇层) / ADR-0030 | **被 ADR-0031 取代** |
| ADR-0012/0013/0014/0015/0016 | **保留并加强** |
| ADR-0001/0003/0004/0005/0006/0007/0008/0009/0010 | **保留** |

### 26.5 兼容性:不重写

- 今天的 JSON 模型 = 新基座的 **"data-only 档"**(程序缺席,产物即文档)⇒ `regime=certified`;
- **60 个回归用例与 6 份基线快照全部继续有效**;L1/L2/L3 检查器一字不改;
- 迁移顺序:**P0(修 9 个缺陷)→ T1(模型程序运行时)→ T2(证据分档)→ L2 原生内核(并行)→ A1 → A6/B3**;
- **A3(零件库)与 A7(律)大部分被程序取代** ⇒ 建议降级;A2 视 A3 决定再定
  (依据与代价见 [`research/turing-complete/migration.md`](./research/turing-complete/migration.md) §3)。

### 26.6 可跑证据

- 原型运行时 + 五个模型样例(证明:程序生成 5 万实体 / 程序新增类型与观测量 / 不终止程序被预算截断并留见证点 / 量纲错误被产物检查拦住)
  ⇒ `docs/verification/TC_POC_run.py`(已删除,见 `git show v0.1.5:docs/verification/TC_POC_run.py`)
- 语言边界实测 ⇒ `docs/verification/TC_BENCH_boundary.py`(已删除,见 `git show v0.1.5:docs/verification/TC_BENCH_boundary.py`)
- 使用说明 ⇒ [`research/verification/TC_README.md`](../../verification/TC_README.md)

---

# 第五部分:压测裁决与规格补全(§27,设计讨论轨道,2026-10-21 追加)

> **本节不推翻 §26,只把它补成规格。**
> 决策:[ADR-0032](./adr/0032-case-battery-verdict.md)· 纪要(唯一真源):
> [`research/design-discussion/turing-design-notes.md`](./research/design-discussion/turing-design-notes.md)
> 提示词:[`prompts/design/turing-complete-design.md`](../../../prompts/design/turing-complete-design.md)

## 27.1 裁决结果

一轮**案例压测**(43 条 = A–H 组 38 条 + 本轮新增 I 组 5 条),逐条对 ADR-0031 给出"保留 / 细化 / 取代"裁决:

| 裁决 | 数量 | 占比 |
|---|---|---|
| 原样通过 | 10 | 23% |
| 改设计后通过(含"缩小需求并明说") | 31 | 72% |
| **明确不支持**(附代价) | 2 | 5% |

⇒ **没有一条案例推翻 §26 的架构**;但 31 条暴露了规格缺口,且缺口几乎全部落在
**"证书里必须多写什么"** 与 **"必须多声明什么"** 上。
⇒ **ADR-0031 是正确的草图,不是规格。** §27.2 补的就是这 11 条。

**两个明确不支持(不得被当作已支持)**:

| 案例 | 不支持 | 代价(必须写进证据) |
|---|---|---|
| D-5 | 刚性接触的互补/冲击 | v1 用 XPBD 软接触近似 ⇒ **冲击被平滑**;依赖冲击的结论必须标注该近似,否则是假 PASS |
| I-1 | 精确伴随梯度 | TC 下控制流分支使精确伴随几乎不可能 ⇒ 只提供数值伴随,其误差进不确定带;若 RL 是终局,这是路线级风险 |

## 27.2 补 11 条规格(ADR-0032)

| # | 规格 | 支撑案例 |
|---|---|---|
| **S-01** | **证据的第三维:覆盖层** —— 实现级 `coverage`(被哪些用例覆盖)+ `tier_claims`(适用范围声明);证书要写"为什么没选更贵/更适用的那个" | G-5 / H-4 |
| **S-02** | **证据的第四类来源:近似误差** —— 代理模型/线性化/粗化网格的误差进 `unchecked`,结论低一档 | C-4 |
| **S-03** | **证据的第五类来源:数值收敛** —— 分区耦合必须留残差收敛历史 | C-2 / D-3 |
| **S-04** | **判据形态三分** —— 声明式 / 有界搜索 / 不可判定;`not_found` **不等于**"不存在",必须附不可行性证据 | E-1 / E-5 / F-2 |
| **S-05** | **四项声明义务** —— 事件仲裁规则 / 耦合守恒性 / 采样策略 / 状态归属(运行期状态绝不进 Spec) | D-4 / I-2 / H-5 / B-2 |
| **S-06** | **出处完整化:`run_manifest`** —— `program_sha / spec_sha / kernel_version / lib_versions / solver_sha / seed`(原三元组锁不住运行环境) | G-1 |
| **S-07** | **粒度模型两例外** —— 行为内部子迭代要声明容差;**非局部访问必须声明且禁止进 batch 路径** | B-1 / B-5 |
| **S-08** | **求解器拆两腿** —— 程序形态(拿 `partial`,记 `solver_program_sha256`)与 ABI 形态(可信边界);**"能换"与"能查"是两种插件** | B-4 |
| **S-09** | **失败分类细化** —— 预算耗尽 / **发散**(残差单调,可提前检出)/ 规格不合法 / 数值失败 / 内存硬限;批量必须做 **NaN 哨兵 + 局部重算** | F-2..F-5 |
| **S-10** | **声明-消费对账扩到程序声明的全部扩展点**(类型/行为/律/观测/变换),不只 IR 顶层段 | I-4 / H-1 |
| **S-11** | **边界必须印在证据上** —— `certified` 不承诺物理准确度(印在证书头部);被平滑/近似/未收敛的部分一律进 `unchecked`;`failed`/`unknown` 都不许报 PASS 且退出码不同 | G-3 / D-5 / F 组 |

**附:证书摘要层** —— 证书头部给机器可读摘要
`summary{regime, unchecked_count, worst_margin, budget_used, verdict, failure_class}`;
`plan` 阶段就返回"这次会信到什么程度"(H-3)。

## 27.3 未决(继续挂着,不许当成已解决)

| # | 未决 | 影响 |
|---|---|---|
| U1 | 认证子集分析器的类型/量纲推导长什么样 | 程序里的裸数字目前无人拦 |
| U2 | Spec 的中间表示压缩(与"Spec 可全检"直接冲突) | 大规模场景仍是地雷 |
| U3 | `coverage` 的准确定义 | 第三方扩展的信任分级悬空 |
| U4 | 数值收敛维度的标定(无误差界,只有稳定性) | 耦合场景可信度无维度承载 |
| U5 | 事件仲裁规则的表达方式(不能破坏 Spec 可检查性) | 事件序敏感的结论不可复核 |
| U6 | 伴随/梯度路线 | FINAL RL 轨道的路线级风险 |
| U7 | 判据形态三者的接口与错误语义规范 | 存在性/优化判据的落地形态 |

## 27.4 对 §26 的补充说明(不改 §26 正文)

- §26.2 的"六个扩展点全部由程序提供" ⇒ 按 S-08 修正为**五个半**(求解器拆程序/ABI 两腿);
- §26.3 的 regime 四档**保留不变**,但另设三个**正交**维度(S-01/S-02/S-03)—— regime 是"制度",这三者是"内容",两者不互相冒充;
- §26.3 的 provenance 三元组 ⇒ 按 S-06 扩为 `run_manifest`;
- §26.6 的"60 个回归用例全部继续有效"**不变** —— 本轮未改任何内核语义,只补规格。
