# B1 — RL 适配层(观测 / 动作 / Task / 域随机化)

> 轨道:**并行**。可在 A1 之后随时启动(需避开 `api.py` 与 A1 同期编辑)。
> 严格边界:**只允许新增文件 + api.py 新增端点**,不改 `ir.py / registry.py / lower.py / engine.py / verify.py`。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时。
当前它已经能:静态分层校验 → 目标导向选择保真度 → 降级到求解器 → 产出带证据的判定证书。
但它还不是"强化学习环境"——RL 环境是**场景固定、任务固定、观测/动作固定**;
而 SimSpace 的定位是"环境生成器/模型装配系统",RL 环境只是它一次固定实例化后的产物。

## 你的任务(B1:RL 适配层)
在不改动核心 IR/引擎的前提下,补齐"接 RL 所需要的那一层":
1. Task(任务/奖励/终止条件)—— 现在 query 只有"判定谓词",没有"打分"
2. Observation / Action 空间 —— 从模型端口导出成固定张量布局
3. 域随机化 —— 作为 RuleSet 的参数采样器(A1 已落地 RuleSet)
4. 批量化接口 —— 一个模型实例化出 N 个变体(将来上 GPU)

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录。项目根 /data/wyc/for_docker/simspace;
  内核 kernel/simspace/*.py;示例 examples/*.json;库 lib/;设计 docs/DESIGN.md;
  v1 提案 docs/ARCHITECTURE_v1.md(**重点 §6 RL 关系**);基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑: docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- Python 只依赖 numpy。

## 严格边界(违反即回滚)
- **只允许新增文件**:kernel/simspace/task.py、observe.py、domrand.py、batch.py(名字可微调)
- **只允许改 api.py**:新增端点(不得修改既有端点的行为)
- **禁止改** ir.py / registry.py / lower.py / engine.py / verify.py / units.py / select.py / probes.py / certificate.py
  —— 这些由串行主链 A1–A5 独占,并行改必然冲突
- 若你发现必须改核心才能做,不要改:写进"阻塞项"章节,交给主链 session 处理
- Git:本工程是独立仓库;从 `main` 切分支 `session/<名字>`,完成时提交并打里程碑 tag;不 force push、不改历史(规约见 prompts/README.md §2.5)

## 任务清单

### 1. Task 层(新文件 task.py)
- Task 定义:目标(达成/维持/规避)、奖励项(来自谓词或可观测量)、终止条件、时限
- 与现有 query 的关系:query 是"判定",task 是"打分";task 的奖励项**引用 query 的可观测量**
- Task 也要能产出证书(任务完成的证据 = 谓词证书)
- 关键设计:task 不得改变物理,只读可观测量(保持"规则 vs 任务"分离)

### 2. Observation / Action 空间(新文件 observe.py)
- 从模型端口 + 实体状态导出 observation:
  位置/速度/姿态(按实体排序,顺序稳定)、传感器关系输出的量、任务相关可观测量
- 固定布局:明确的拼接顺序与 dtype,写成可核对的 schema(供 RL 侧 assert shape)
- Action:从 actuation 关系的控制量导出(控制律类型、量纲、上下限)
- 缺失/不可用要**显式报错**,不要静默填 0

### 3. 域随机化(新文件 domrand.py)
- 作为 RuleSet/参数的采样器:
  randomization: { "mass": {"dist":"uniform","lo":..,"hi":..}, "friction": {"dist":"loguniform",..} }
- 支持的分布:uniform / loguniform / normal / lognormal / choice(离散)
- 采样必须**可复现**(给 seed),并把"这次随机化了哪些参数、范围多少"写进证书 assumptions
  —— 这对 sim2real 的域随机化审计很重要
- 与 A1 的 RuleSet 集成:随机化的参数要过 L2 的量纲与值域检查

### 4. 批量化接口(新文件 batch.py)
- 一个模型 + 参数扰动 → N 个变体的批量执行入口(先在 CPU 上串行/多进程,结构对齐未来 GPU)
- 规整布局:批量后的状态必须是 SoA(为将来张量化留路)—— 若做不到,明确写进阻塞项
- 统计:批量跑完给均值/方差/失败率(RL 关心的量)

### 5. API 新端点
- POST /api/v1/task      —— 跑一个带任务的模型,返回奖励分解 + 证书
- POST /api/v1/batch    —— 批量跑,返回统计
- GET  /api/v1/obs_schema/{model} —— 返回观测/动作 schema(RL 侧据此构造网络)
### 6. 示例与文档
- examples/rl_task_demo.json:一个带 Task 的场景(例如 reach + 保持时间 + 能量惩罚)
- docs/rl_adapter.md:怎么把 SimSpace 接到 RL 框架(伪代码即可,不必真接)
  必须写清:当前离"GPU 批跑"还差什么(与 A5 的清单合并)
- 在 docs/DESIGN.md 追加:"RL 适配层的边界:我们不做什么(不做策略网络/不做训练器)"

## 验收标准
1. 新增端点可用:curl 能拿到 obs_schema、task 奖励分解、batch 统计
2. examples/rl_task_demo.json 能跑出奖励分解,且奖励项能追溯到具体谓词/可观测量
3. 域随机化:给 seed 可复现;证书 assumptions 里记录了随机化参数与范围
4. 未改动任何被禁止的文件(git diff 可验证)
5. python3 -m simspace.cli selftest 仍然全绿
6. 输出一份"阻塞项"清单(必须改核心才能完成的部分),交给主链
7. 文档四件套已更新;已提交到分支 session/b1-rl-interface 并打 tag
## 交付说明
总结:RL 适配层覆盖了什么、随机化的可审计性怎么保证、
阻塞项清单、以及"接真 RL 框架还差什么"。
```
