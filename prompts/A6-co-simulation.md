# A6 — 分区共仿真(把"外部求解器逐步送回空间"做成语言能力)

> 轨道:**串行主链第 6 步**。依赖 A5(并行 L-1)与 B3(求解器 ABI + 场景契约)。
> 动机:2026-10-20 的架构讨论得出结论(见 `docs/adr/0011-vocabulary-library-linker.md`):
> 系统缺的不是新概念,而是**链接器**;而"逐步送回"比"调用一次"多一层约定——**时间对齐 + 交换点**。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
Agent 用自然语言描述需求 → 系统拆解成"模型文档 + 谓词查询" → 调度器按问题选择保真度 →
降级到求解器 → 返回带证据的判定证书 → Agent 据此迭代。

## 你的任务(A6:分区共仿真 —— 让"外部求解器逐步把结果送回空间"成为语言能力)
当前 `engine.PlanarScene.step()` 拥有整个时间循环,场景是封闭整体,没有"参与者"概念。
所以"我在空间外写一个闪电求解器,每一步把它的行为放进这个空间"这种模式**今天做不到**。
本 session 把它做成**语言能力**:IR 顶层声明分区与耦合,运行时由 driver 逐分区步进并交换边界量。

关键设计(ADR-0011 已定,照做不要重新发明):
- `partitions` / `coupling` 是**第二种边**(与 Containment 同性质):表达执行拓扑,
  **不表达物理作用**,因此不参与实现晶格选择,**不违反"不加关系类型"不变量**。
- **跨分区的 relation 就是耦合边**;交换量**直接复用该 relation 自己的端口**
  (force/torque/velocity/current),**不引入任何新的量纲语义**。
- **单分区 = 今天的引擎**(N=1 退化情形)⇒ 旧模型必须逐位一致,基线不能变。
- 耦合方案(explicit/sequential/implicit)、宏步长、松弛因子**必须在模型里声明**,不是实现细节。

## 环境
- 你在 Docker 容器里,真正要执行的命令在宿主机上:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录(当前容器同路径可见)。
- 项目根 /data/wyc/for_docker/simspace;内核 kernel/simspace/*.py;示例 examples/*.json;
  设计文档在 docs/ 下(DESIGN.md / ARCHITECTURE_v1.md / BASELINE.md / ROADMAP.md / scene_schema.md /
  solver_abi.md / adr/)。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进 simspace 容器,改完即生效;API 需重启:
  docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑(权威): docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest (必须全绿)
- Python 只依赖 numpy,不要引入重依赖。

## 必读
- docs/adr/0011-vocabulary-library-linker.md(**本 session 的设计结论,照做**)
- docs/scene_schema.md 与 docs/solver_abi.md(B3 的产物,你要在其上扩展)
- docs/DESIGN.md §3(降级/lowering 的设计意图)、§4(分层验证)
- docs/ARCHITECTURE_v1.md §1(层次与装配)、§4(并行与稳定性)
- docs/BASELINE.md(行为契约);docs/ROADMAP.md(状态看板)
- prompts/README.md §2(公共约定)

## 前置状态
- A0 回归基线 + selftest(**43 个用例**:6 场景快照 + 22 负例 + 5 条工程结论 + 证书 + 单位量纲);
  docs/BASELINE.md 是行为契约(含已知缺口表);证书已有 `saturation[]`。
- A1 RuleSet / A2 Containment / A3 Fragment / A4 视图 / A5 并行 L-1 已完成(按实际进度调整)。
- B3 求解器 ABI + 场景契约已落地(否则本 session 要先补它的最小可用形态)。
- 本工程是**独立 git 仓库**:从 main 切分支 session/a6-cosimulation,完成时提交并打 tag。

## 不可违反的不变量
1. 新增场景不允许新增"关系类型";分区/耦合是**第二种边**,不是关系类型。
2. 所有物理量带量纲;交换量必须落在已有 relation 的端口上(不新增量纲语义)。
3. Relation 接口只允许局部量,禁止全局状态查询(跨分区交换也只允许端口量)。
4. 降级产物保留 IR→scene 可复现映射,且为规整结构;**分区划分也必须可复现**。
5. IR 参数必须可张量化,禁止任意表达式/回调。
6. 失败必须带证据:verdict+数值+阈值+裕度+见证点+假设+归因(+ saturation)。
   **跨分区失败时,归因必须指到"哪个分区的哪个关系"。**
7. 分层验证语义不变:L1/L2/L3;某层致命错误即停止下探。
   (建议新增:L2 检查分区声明自洽性 —— 交换量端口存在、量纲匹配、宏步是 dt 的整数倍。)
8. 引擎 planar/pbd/mixed/kinematic 的对外行为不得静默改变;行为变了要更新 examples/ 与基线。
9. **N=1 必须与今天逐位一致**(A0 基线是这条底线的守卫)。

## 任务清单

### 1. IR:partitions / coupling 段
新增顶层 `partitions`(每项:id / solver / entities / relations / params)
与 `coupling`(scheme: explicit|sequential|implicit;macro_step;exchanges[]:
from / to / relation / quantity / port / dim / relaxation)。
- **分区归属的推导规则要写死**:显式声明优先;否则由 Containment 树推导;再否则全部实体归单分区。
- 跨分区 relation = 耦合边:它的两端实体可以不在同一分区。
- 不带这些段的模型 → 走 N=1 路径,行为与今天逐位一致。

### 2. lowering:分区化
- `lower_to(target, model, plan)` 形态:每个分区各自 lower 出一个 scene(遵守 docs/scene_schema.md)。
- 跨分区 relation **不进任何分区的 scene**,而是变成 exchange 声明。
- 记录"每条 relation 因哪条耦合/规则被排除或被选中",写进 plan 的 reason(可审)。

### 3. runtime:driver(共仿真驱动器)
- 外层时间循环:每个宏步内,各分区按声明的顺序步进;然后按 exchanges 交换边界量。
- **交换必须带时间戳对齐**(各分区报告自己的 t,driver 对齐;不同步长用插值/保持,要在文档写明)。
- 稳定方案:
  - explicit:交换即用(可能发散)→ 靠 relaxation 抑制;
  - sequential:Gauss-Seidel 顺序交换(与 PGS 同族)→ 仍需 relaxation;
  - implicit:本 session **只需声明接口与求解契约**,可以先不实现(要留桩并写明)。
- **超算/离线形态**:支持 `offline` 求解器(提交 scene → 取回整段 frames),此时只能是宏步显式耦合;
  文档必须写明这个限制与稳定性要求(耦合项要比主结构"慢")。

### 4. 实现可插拔(与 B3 衔接)
- `Impl.solver` 不再是死字段:实现要声明"在哪里跑""是否需要交换""确定性如何"。
- 新增**实现即库条目**的形态:允许一个 relation 的实现来自外部模块(进程/远程),
  在 lowering 时被选中、在运行时被调用;**默认路径(in-process builtin)逐位不变**。

### 5. 证据
- 证书要能指到分区与来源(分区 id / relation id / 交换量)。
- 跨分区失败时,归因链要能追到"是哪个分区的哪个关系没满足交换条件"。
- assumptions 里写明:耦合方案、宏步长、松弛因子、每个外部求解器的确定性声明与种子。

### 6. 示例
- `examples/partitioned_lightning.json`:一个两分区模型 —— 结构分区(builtin:planar)
  + 放电分区(外部/解析后端),通过一条跨分区 relation 交换电磁力;谓词分别判定。
- 负例:交换量端口不存在 / 量纲不匹配 / 宏步不是 dt 整数倍 / 引用了不存在的分区。

### 7. 回归与文档
- kernel/tests/cases/ 新增用例(N=1 等价、分区求解顺序、交换语义、错误路径、确定性声明)。
- docs/:DESIGN.md 追加"分区共仿真"小节;ARCHITECTURE_v1.md §1 标注已实现 + 差异;
  BASELINE.md 补新场景/新负例;ROADMAP.md 更新;adr/ 写本 session 的决策。

## 验收标准
1. `python3 -m simspace.cli selftest` 全绿,**且 N=1 的基线快照逐位未变**
2. 两分区示例跑通,交换量按声明流动,谓词判定可解释
3. 跨分区失败时归因能指到分区与关系
4. L2 能抓到:交换量端口不存在 / 量纲错 / 宏步非法
5. 容器内 selftest 全绿;supervisorctl status 全 RUNNING
6. 文档四件套已更新;已提交到 session/a6-cosimulation 并打 tag

## 交付说明
完成后总结:分区共仿真落地了什么、"跨分区 relation = 耦合边"这个选择的收益与代价、
以及"下一个 session(A7? 或 FINAL)要注意什么"。
```

---

## 下一跳提示词

→ 无内置下一跳(本 session 是主链末端之一)。若还需要,可续写 `A7-implicit-coupling.md`
(隐式分区耦合:全局线性求解)或转 `FINAL-rl-batch.md`。
