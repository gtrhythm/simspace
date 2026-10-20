# B3 — 求解器 ABI + 场景数据契约(让"外接库"和"高性能后端"成立)

> 轨道:**并行**。严格边界:**只写新文件与 `docs/`**,不改 `ir.py / registry.py / lower.py / engine.py / verify.py` 的既有语义。
> 动机:2026-10-20 的架构讨论发现——系统的"编程语言 + 外接库"形态缺的不是一个新概念,
> 而是**一条 ABI**(链接器)。本 session 把这条 ABI 写死,并用一个外部后端样例证明它可用。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
Agent 用自然语言描述需求 → 系统拆解成"模型文档 + 谓词查询" → 调度器按问题选择保真度 →
降级到求解器 → 返回带证据的判定证书 → Agent 据此迭代。

## 你的任务(B3:求解器 ABI + 场景数据契约)
当前系统的关系类型表里已经有 `Impl.solver` 字段(取值 "builtin"),但**全代码库从没读过它** ——
外部后端的接缝只是声明了,没有接上。同时 `lower.py` 把 lowering 写死成"产出 4 种内置 scene",
**没有"lowering target"的概念**。这导致两件事都做不了:
  (1) 用户想把某段计算(比如碰撞)独立出去,交给外部模块算完再接回来;
  (2) 想把数据面换成 JAX/Rust/Chrono 来提速,却只能整个重写。

本 session **只冻结契约,不换实现**:定义场景数据契约(scene schema)与求解器 ABI,
写一个**最小外部后端样例**(子进程 + JSON)证明 ABI 真的能用,并把"能力清单"格式定下来。
**不碰既有内核语义** ⇒ 不应该破坏 A0 的回归基线。

## 环境
- 你在 Docker 容器里,真正要执行的命令在宿主机上:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录(当前容器同路径可见)。
- 项目根 /data/wyc/for_docker/simspace;内核 kernel/simspace/*.py;示例 examples/*.json;
  设计文档在 docs/ 下(DESIGN.md / ARCHITECTURE_v1.md / BASELINE.md / ROADMAP.md / adr/)。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进 simspace 容器,改完即生效;API 需重启:
  docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑(权威): docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest (必须全绿)
- Python 只依赖 numpy,不要引入重依赖。

## 必读
- docs/DESIGN.md §3(降级/lowering 的设计意图:图变换 + 能力清单 + 精确错误)、§4(分层验证)
- docs/ARCHITECTURE_v1.md §2.4(降级产物要保留 IR→scene 的可复现映射、规整结构、为 GPU 批量化留路)
- docs/BASELINE.md(行为契约;你的改动不能让它变红)
- docs/adr/0004(目标导向实现选择)、0007(回归基线)
- prompts/README.md §2(公共约定:环境/不变量/交付要求/Git 规约)

## 前置状态(A0 已交付,v0.1.0)
- 43 个回归用例,`python3 -m simspace.cli selftest` 本地与容器均全绿;快照在 kernel/tests/baseline/*.json。
- `robot_arm_dynamic` 的 2 个 FAIL 已判定为**参数问题**并重整定增益(现在 2/2 PASS);
  原参数保留为 examples/robot_arm_dynamic_saturated.json 作为**预期失败基线**。
- 证书已有 saturation[](触顶诊断,即使 PASS 也必须保留)。
- 本工程是**独立 git 仓库**:从 main 切分支 session/b3-solver-abi,完成时提交并打 tag v0.1.2。

## 不可违反的不变量
1. 新增场景不允许新增"关系类型";外部求解器是**某个 relation 的实现**,不是新关系类型。
2. 所有物理量带量纲;量纲不一致在 L2 报错。
3. Relation 接口只允许局部量(force/torque/velocity/angle),禁止全局状态查询。
4. 降级产物(scene)保留 IR→scene 的可复现映射,且为规整结构(同类字段连续排列)。
5. IR 参数必须可张量化(标量/向量/枚举),禁止任意表达式/回调。
6. 失败必须带证据:verdict+数值+阈值+裕度+见证点+假设+归因(+ saturation)。
7. 分层验证语义不变:L1/L2/L3;某层致命错误即停止下探。
8. 引擎 planar/pbd/mixed/kinematic 的对外行为不得静默改变;行为变了要更新 examples/ 与基线。
9. **本 session 额外约束**:不改 ir.py / registry.py / lower.py / engine.py / verify.py / run.py / probes.py / certificate.py
   的**既有语义**;新能力一律以**新文件**提供,内核侧只允许"可选接入点"(且默认关闭时逐位一致)。

## 任务清单

### 1. 场景数据契约(scene schema)—— 写进 docs/scene_schema.md
把 `lower.py` 当前产出的 scene 形式化,写成**版本化**的规范文档,并给出**最小参考实现**:
- 顶层键:gravity / bodies / constraints / limits / motors / springs / loads / particles /
  pconstraints / obstacles / grasps / ik / mode / floor
- **规整结构(SoA)要求**:同类字段连续排列、每条记录定长、索引显式(为 vmap/批处理留路)
- 每个键的**量纲与坐标系约定**(坐标系 = 平面 XY + theta;角度一律 rad;长度 m;质量 kg;时间 s)
- **批量维约定**(为将来"一次跑 N 个场景实例"预留):字段如何加实例维、随机数种子如何传
- 明确的"reserved for future"清单(不要现在实现,但要占好位置)

### 2. 求解器 ABI —— 写进 docs/solver_abi.md,并实现 kernel/simspace/abi.py
定义后端与运行时之间的**双向**契约:
- **输入**:scene(schema v1)+ 选项(dt / horizon / record_every / 目标可观测量 / 随机种子)
- **输出**:frames / observables / 可选的诊断(饱和、能量漂移)/ **错误**(结构化:code + message + path)
- **元信息**:后端 id + 版本 + 能力清单 + **确定性声明**(deterministic / stochastic + 种子策略)
- **两种绑定**:
  (a) in-process:一个可调用对象(便于同进程 Rust/C 扩展);
  (b) 进程 + JSON(跨语言/跨机;DESIGN §3 已明确保留为互操作路径)
- **超时与取消**语义:超时算失败,不是算 UNKNOWN;错误码要能区分"后端崩溃"与"后端拒绝表达"
- **能力清单(capability manifest)格式**:后端声明能表达哪些 relation / 实现 / DOF 剖面;
  调度器据此在**毫秒级**给出精确错误(例:"该引擎无法表达带摩擦的柔性接触")

### 3. 参考外部后端样例(证明 ABI 可用)
- 新增 `kernel/simspace/backends/` 包:
  - `base.py` —— 后端基类 + 能力清单的数据结构
  - `builtin.py` —— 把现有 4 个引擎包装成"后端"(**默认路径不变**,基线必须逐位一致)
  - `subprocess_json.py` —— 进程 + JSON 绑定的实现(启动、超时、错误映射)
- 新增一个**最小外部后端**样例 `examples/backends/echo_solver.py`:
  一个"只算解析传动比"的小后端,读 scene、算 ratio、吐 frames;用它在
  `examples/gear_pair` 上跑通一次(作为**对照**,不改 gear_pair 本身的行为)
- **必须能证明**:同一次 run,builtin 后端与外部后端在**同一档**上给出**容差内一致**的结果;
  能力清单不匹配时给出**精确错误**而不是静默降级

### 4. 能力协商的接入点(默认关闭)
- 在 `select.py` / `lower.py` 留**可选**接入点:当某个 relation 的实现声明了 `solver != "builtin"`,
  走外部后端;没有声明时行为与今天**完全一致**。
- 若实现会碰 `select.py` / `lower.py`,必须满足:默认路径逐位一致(selftest 全绿),
  且改动点集中在**新增分支**,不改既有分支的逻辑。

### 5. 回归与文档
- 在 `kernel/tests/cases/` 新增用例(建议 `test_abi.py`):
  契约字段完整、外部后端样例可跑通、能力清单不匹配时错误码正确、默认路径不变
- docs/:新增 `scene_schema.md`、`solver_abi.md`;更新 `docs/ROADMAP.md`(B3 状态、Q1 决策);
  在 `docs/adr/` 写一篇 `NNNN-求解器ABI与场景契约.md`(这是本 session 的核心决策)
- docs/BASELINE.md:若新增了场景/用例,补进基线表

## 验收标准
1. `python3 -m simspace.cli selftest` **全绿且基线逐位未变**(默认路径零影响)
2. 外部后端样例能跑通,并与 builtin 在同一档上容差内一致
3. 能力清单不匹配时给出**精确错误**(错误码 + 期望/实际),不是静默降级
4. docs/scene_schema.md 与 docs/solver_abi.md 完成,含版本号与"为 GPU 批量化留路"的规整结构约定
5. 容器内 selftest 全绿;supervisorctl status 全 RUNNING
6. 文档四件套已更新;已提交到 session/b3-solver-abi 并打 tag

## 交付说明
完成后总结:ABI 冻结了哪些字段与语义、外部后端样例证明了什么、
"下一个 session(A1/A2 或 FINAL)接这个 ABI 时要注意什么"。
```

---

## 下一跳提示词

→ 本轨道独立,无强制下一跳。可与 A 主链并行;若 A1 已完成,建议紧接着跑 `FINAL-rl-batch.md`。
