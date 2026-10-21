# A5 — 并行 L-1(时间步内按依赖并行)

> 轨道:串行主链第 5 步(最后一环)。依赖 A4。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时。

## 你的任务(A5:并行 L-1 —— 一个时间步内按依赖并行)
当前内置求解器是单线程 PGS(Gauss-Seidel),严格串行,零并行基础设施。
但你之前的设计决定"关系只通过局部量通信"(force/torque/velocity/angle,禁止全局状态查询),
正是并行友好的根本:只要两个实体组之间没有共享关系,它们就能完全独立求解。
本 session 实现:
  1. 从 IR 抽出冲突图(实体为节点,共享 relation 的实体之间连边)
  2. 贪心着色,同色节点之间无冲突 → 可同时求解
  3. 把 Gauss-Seidel 迭代改成按颜色的 Jacobi(带欠松弛补偿收敛变慢)
  4. 线程池执行 + 基准对比

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录。项目根 /data/wyc/for_docker/simspace;
  内核 kernel/simspace/*.py;示例 examples/*.json;库 lib/;设计 docs/DESIGN.md;
  v1 提案 docs/ARCHITECTURE_v1.md(重点 §4 并行);基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑: docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest (必须全绿)

## 前置状态
- A0 回归基线 + selftest(**43 个用例**:6 场景快照 + 22 负例 + 5 条工程结论 + 证书 + 单位量纲);docs/BASELINE.md 是行为契约(含已知缺口表);证书已有 `saturation[]`。
- A1 RuleSet;A2 Containment(装配树);A3 Fragment(零件库);A4 结构视图(聚合/展开)。
- **你的任何改动都必须让 selftest 继续全绿**;若并行导致数值差异(收敛方式变了),
  必须在 docs/BASELINE.md 里把基线从"逐位一致"调整为"容差一致",并说明原因。

## 不可违反的不变量
1. 新增场景不允许新增"关系类型"。
2. 所有物理量带量纲;量纲不一致在 L2 层报错。
3. Relation 接口只允许局部量 —— **并行绝不允许引入跨组共享状态或全局锁**。
4. 降级产物保留 IR→scene 可复现映射,且是规整结构。
5. 参数必须可张量化。
6. 失败必须带证据(含见证点与归因)。
7. 分层验证语义不变:L1/L2/L3。
8. 引擎现有行为不得静默改变;**单线程路径必须保留**(并行开关关闭时行为一致)。

## 任务清单

### 1. 冲突图与着色
- 从 lower 产出的 scene 推导:实体集合、关系集合、每个关系涉及的实体
- 冲突图:两个实体若被同一 relation 涉及(或共享同一关系实例)则冲突
- 贪心着色(最少冲突优先),产出颜色数 = 并行度(报告实际颜色数)
- 把着色结果写进 plan(让用户看到并行度)

### 2. 并行求解
- 把引擎的 GS 迭代改成按颜色 Jacobi:
  - 每个颜色内的约束在**自己的数据副本**上求解(避免写冲突),然后合并
  - 合并策略:位置修正相加(质量加权),速度层面再做一次冲突消解
  - 迭代次数补偿(GS 收敛快,JC 慢)——用欠松弛因子
- 线程池:优先用标准库 concurrent.futures(不引第三方依赖)
- 提供开关:engine spec 里 "parallel": true/false,默认 false(保持现有行为)

### 3. 一致性验证(关键)
- 同一场景单线程 vs 多线程,结果必须在容差内一致(残差随迭代次数收敛)
- 回归基线从"逐位一致"放宽到"容差一致"时,要在 docs/BASELINE.md 写明并给出容差依据
- 构造一个**确实可并行**的用例(多个互不耦合的子机构),验证加速比

### 4. 基准
- bench/ 里给出:单线程/多线程的耗时、加速比、颜色数、线程数扫描
- 在 examples 里挑一个规模够大的场景(可加一个"多机构并行"示例)做基准
- 诚实报告:什么规模下并行才划算(开销在哪)

### 5. 为 L-3 铺路(批量)
- 保证 scene 的规整结构在并行路径下**仍是规整的**(为将来 GPU 批量化)
- 记录下"要支持 1000 场景批跑,当前 IR 还差什么"的清单(给 RL 轨道用)

### 6. 文档
docs/ARCHITECTURE_v1.md §4 标注"已实现"并写实测加速比与适用规模;
docs/DESIGN.md 追加:"为什么并行友好来自'局部接口'这个设计决定"。

## 验收标准
1. python3 -m simspace.cli selftest 全绿(数值差异在声明容差内)
2. 单线程开关关闭时,结果与基线**逐位一致**
3. 单/多线程结果在容差内一致,且给出容差依据
4. 有一个真实加速的可并行用例 + 基准数据(加速比、适用规模)
5. 颜色数与冲突图可从 plan 里看到
6. 容器内 selftest 全绿;supervisorctl status 全 RUNNING
7. 文档四件套已更新;已提交到分支 session/a5-parallel 并打 tag v0.6.0
## 交付说明
总结:并行做到什么程度、加速比与适用规模、一致性怎么保证、
以及"下一阶段(RL 批量 + GPU)还差什么"。
```

---

## 下一跳提示词

主链到此结束。后续方向二选一:

- **走 RL 路线** → 见 `FINAL-rl-batch.md`(把模型变成可批量训的 RL 环境)
- **走科学计算路线** → 见 `C1-reduction.md`(给聚合视图补误差界)与 `B2-bench.md`(继续压性能)
