# FINAL — RL 批量 + GPU(主链之后的终局 session)

> 轨道:可选终局。在 A5 之后运行。依赖 A1–A5 全部完成 + B1(RL 适配层)已落地。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时。
它的定位不是"一个 RL 环境",而是"环境生成器/模型装配系统"——RL 环境是它一次固定实例化后的产物。
主链(A0–A5)已完成:回归基线 / RuleSet / Containment 装配树 / Fragment 零件库 /
结构视图(聚合·展开)/ 时间步内按依赖并行。

## 你的任务(FINAL:批量 + GPU,让"RL 环境"真正跑得动)
RL 训练要的是:几千个环境实例并行、每步亚毫秒、梯度最好能穿过结构参数。
本 session 把这条路径打通到"可用的最小闭环":
  1. 规整化(normalized)表示:保证一个模型的 N 个变体能被 SoA 批量处理
  2. 批量执行器:CPU 多进程 → GPU 张量化的过渡层
  3. 可微性评估:判断当前引擎能否被替换为 JAX/Warp,给出最小改动面
  4. 与 B1 的 RL 适配层(Task / Observation / Action / 域随机化)对接

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录。项目根 /data/wyc/for_docker/simspace;
  内核 kernel/simspace/*.py;示例 examples/*.json;库 lib/;设计 docs/DESIGN.md;
  v1 提案 docs/ARCHITECTURE_v1.md(重点 §4.5 L-3、§6.3 RL 需要补什么);基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑: docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest (必须全绿)
- 宿主机有 2 张 Tesla V100(CUDA 12.2 驱动,535.54.03),容器内已带 CUDA 运行库。
  装 GPU 依赖时走宿主机代理:宿主机 http://127.0.0.1:17890,
  容器内 http://host.docker.internal:17890(容器需 --add-host host.docker.internal:host-gateway)。
- Python 依赖:当前只用 numpy;引入 GPU 库前先在文档里说明选择理由(jax / warp / torch 三选一,
  并说明它与"IR 可张量化"约束的契合度)。

## 前置状态
- A0 回归基线 + selftest(**43 个用例**:6 场景快照 + 22 负例 + 5 条工程结论 + 证书 + 单位量纲);docs/BASELINE.md 是行为契约(含已知缺口表);证书已有 `saturation[]`。
- A1 RuleSet;A2 Containment;A3 Fragment;A4 结构视图;A5 并行 L-1(冲突图+着色 Jacobi)
- B1 RL 适配层(Task / Observation / Action / 域随机化 / 批量接口骨架)
- B2 性能基准与预算文件(bench/budgets.json)

## 不可违反的不变量
1. 新增场景不允许新增"关系类型"。
2. 所有物理量带量纲;量纲不一致在 L2 层报错。
3. Relation 接口只允许局部量,禁止全局状态查询。
4. 降级产物保留 IR→scene 可复现映射,且是规整结构(本 session 的核心就是把它做到极致)。
5. IR 参数必须可张量化(标量/向量/枚举)—— 这条是本 session 存在的前提。
6. 失败必须带证据:verdict+数值+阈值+裕度+见证点+假设+归因。
7. 分层验证语义不变:L1/L2/L3。
8. 引擎现有行为不得静默改变;单线程 CPU 路径必须保留并与基线一致。

## 任务清单

### 1. 规整化表示(normalized scene)
- 定义一份与实现无关的规整布局:
  state  : SoA(按实体类型分块,字段连续,索引表稳定)
  params : 全部标量/向量,带偏移表
  relations: 按关系类型分组的定长槽位
- 从 IR → normalized scene 的转换必须是**确定性**的(同模型两次转换字节级一致)
- 提供 normalized scene 的 schema 文档(给 GPU 后端实现者看)

### 2. 批量执行器(CPU 先行)
- 一个模型 + 参数扰动 → N 个变体 → 批量执行
- CPU 版:多进程(标准库 multiprocessing),测吞吐(环境/秒)
- 与 B1 的 /api/v1/batch 对接
- 与 bench/budgets.json 对齐,给出新的预算建议

### 3. GPU 路径评估(不要一上来就重写引擎)
- 评估:把 planar 求解器移植到 GPU(JAX / Warp / torch)的**最小改动面**
- 关键障碍清单:
  a) Python 层的约束求解是 Gauss-Seidel/Jacobi 迭代,天然顺序 —— GPU 上要改成
     Jacobi/着色批处理或 graph 形式
  b) XPBD 的标量循环能否向量化(每个约束一个 slot,而不是每实体一个)
  c) 接触检测的邻域搜索需要空间划分
- 产出:评估文档 + **一个最小 GPU 基准原型**(哪怕只跑一个简单场景,证明可行性)
- 不要承诺全量移植;诚实给出"哪部分适合 GPU、哪部分不适合"

### 4. 可微性
- 判断梯度是否能穿过结构参数(质量、齿数、刚度)
- 如果当前 XPBD 循环不可微,给出替代路径(例如用 JAX 重写内核;或用有限差分做参数搜索)
- 产出:可微性结论 + 对"结构优化"方向的支持程度

### 5. 与 RL 适配层对接
- 端到端最小闭环:
  一个模型 → N 个随机化实例 → 批量 step → 收集 (obs, action, reward) → 落盘
- 落盘格式建议用 HDF5 或 npy(不许引入重依赖的话用 npy + json 元数据)
- 产出一个可离线读取的数据集示例(供真的接 RL 框架时用)

### 6. 诚实的能力声明
在 README 与 docs/DESIGN.md 里写清:
- 现在能做什么(GPU 批量到什么程度、吞吐多少)
- 还差什么(哪些场景不能批量、为什么)
- 哪条路是"现在做便宜、以后做很贵"的(尤其:IR 的可张量化约束、state 布局、约束求解的向量化形态)

## 验收标准
1. selftest 全绿;CPU 单实例路径与基线逐位一致
2. 批量执行器:至少 256 个实例在 CPU 上跑出吞吐数字(环境/秒),并给出扩展性曲线
3. normalized scene 有 schema 文档,且转换是确定性的(测试断言两次转换一致)
4. GPU 评估文档 + 最小原型(能跑、有数字、能复现)
5. 可微性结论明确(能/不能/如何绕过),不是模糊表述
6. 端到端闭环能产出数据集,并能离线读回
7. 容器内 selftest 全绿;supervisorctl status 全 RUNNING
8. 文档四件套已更新;已提交到分支 session/final-rl-batch 并打 tag
## 交付说明
总结:批量与 GPU 做到什么程度、吞吐数字、可微性结论、
"哪三条约束是现在不写进 IR 就将来极贵的"。
```
