# SimSpace — 面向 Agent 调度的多保真仿真运行时

> 状态:设计讨论稿 v0.1
> 取代:上一版"模块目录"式设计(`mecha.gear.spur_pair` / `boat.hull` / `robot.arm`)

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
