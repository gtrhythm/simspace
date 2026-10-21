# SimSpace v1 实施提示词集

> 用途:把这些文件里的提示词逐个投喂给新的 Session,推进 v1 架构落地。
> A 系列**严格串行**(每份末尾自带下一跳提示词);B/C/D 系列可与 A 全程并行。

---

## 0. 依赖图

```
                    ┌──────────────── 并行轨道(全程可跑) ────────────────┐
                    │  B1 RL适配层  B2 基准回归  B3 求解器ABI  C1 降阶理论  │
                    │  C2 表达力论证(已归档)                       D1 文档审校 │
                    └───────────────┬──────────────┬──────────┬──────────┘
                                    │              │          │
  串行主链 A:   A0 基线固化 ─► A1 RuleSet ─► A2 Containment ─► A3 Fragment
                                      │                          │
                                      └──────┬───────────────────┘
                                             ▼
                               A4 结构视图 ─► A5 并行L-1 ─► A6 分区共仿真 ─► 终局(RL/批量)
```

**为什么 A 必须串行**:A1–A5 都会改 `ir.py / verify.py / lower.py / engine.py`,
这些文件是耦合的,并行改必然冲突。每个 A session 交付后自带下一跳提示词,直接粘贴即可。

**B/C/D 为什么能并行**:它们要么只写新文件,要么只写文档,与 A 的改动面不重叠。
- B1 禁止改 `ir.py / registry.py / lower.py / engine.py`(只允许新增 `task.py / observe.py / domrand.py` 与 `api.py` 新增端点)
- B2 只写 `tests/ bench/`
- B3 只写新文件与 `docs/`(求解器 ABI 是**契约**,不碰既有内核语义)
- A6 依赖 B3(ABI)与 A5(并行/稳定性),因此留在主链串行
- C1/D1 只写文档
- C2 只写 `docs/research/` + `docs/adr/` + 末尾追加小节(允许新增可跑样例与回归用例)
  ⚠ C2 轨道**已作废并归档**(`prompts/archive/C2-expressiveness.md`):DEC 六判据被 ADR-0031 取代,
  但它的 27 案例 / 9 缺陷仍是新基座的**验收清单**

---

## 1. 分组建议(按人力)

| 情形 | 安排 |
|---|---|
| 只有 1 个 Session | 严格按 A0→A1→A2→A3→A4→A5,每次把上一份末尾的"下一跳提示词"贴进去 |
| 有 2–3 个 Session | 1 个跑 A 主链;其余跑 B1/B2/C1/D1(在 A1 完成后启动 B1,避免与 A1 同时改 `api.py`) |
| 想先看到"玩偶" | A2 结束后 `puppet_leg.json` 就能跑;A3 后可用零件库重建 |
| 只想验证架构 | A1 + A2 就够回答"层次装配 + 自定义规则能不能撑住" |

---

## 2. 公共约定(每个 session 都适用)

### 2.1 环境

- 你在 Docker 容器里,**真正要执行的命令在宿主机上**:
  `sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'`
- 只有 `/data/wyc/for_docker` 是宿主机目录(当前容器同路径可见),其余路径属于容器。
- 项目根:`/data/wyc/for_docker/simspace`
  - **同一份文件在两处都能读到**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;
    simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`
    (内核热挂载;`prompts/` 与 `docs/` 也已挂载 ⇒ 在 simspace 容器里开的 session 能直接读提示词与设计文档)
  - 内核:`kernel/simspace/*.py`(约 4600 行) — **热挂载进 simspace 容器,改完立即生效**
  - 示例:`examples/*.json`
  - **两组文档目录**:`prompts/`(本目录,给 session 的提示词)与 `docs/`(全局设计文档,唯一真源)
    - `docs/DESIGN.md` · `docs/ARCHITECTURE_v1.md` · `docs/BASELINE.md` · `docs/ROADMAP.md` · `docs/adr/`
    - 项目根的 `DESIGN.md` / `ARCHITECTURE_v1.md` / `BASELINE.md` 是指向 `docs/` 的**符号链接**
  - 容器管理:`manage.sh {build|up|down|remap|status|logs}`
- 本地快跑:`cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json`
- 容器内跑(权威):`docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"`
- **改内核后 API 需重启**:`docker exec simspace supervisorctl restart simspace-api`
- 容器工作目录(宿主机可见):`/data/wyc/for_docker/simspace_workspace/`
- Python:本地 3.10 + numpy 1.21;容器内 3.11 + numpy(最新)。**只依赖 numpy**,不要引入重依赖。

### 2.2 不可违反的不变量(违反即回滚)

1. **新增场景不允许新增"关系类型"**;只允许:Entity 属性组合 / Relation 的 Implementation / Fragment(零件库条目)。
2. 所有物理量带量纲(`units.py` 的 7 维量纲向量);量纲不一致在 **L2** 层报错。
3. Relation 接口只允许**局部量**(force/torque/velocity/angle),**禁止全局状态查询** —— 并行友好的根本。
4. 降级产物(scene)保留 IR→scene 的**可复现映射**,且为**规整结构**(同类字段连续排列),为将来 GPU 批量化留路。
5. IR 参数必须**可张量化**(标量/向量/枚举),禁止任意表达式/回调。
6. 失败必须带证据:verdict + 数值 + 阈值 + 裕度 + **见证点** + 假设 + **归因**。
7. 分层验证语义不变:**L1 结构 / L2 接口与量纲 / L3 静态物理可行性**;某层有致命错误即停止下探。
8. 引擎 `planar/pbd/mixed/kinematic` 的对外行为不得静默改变;行为变了要更新 `examples/` 与基线。

### 2.3 当前代码地图

| 文件 | 行数 | 职责 |
|---|---|---|
| `ir.py` | 260 | 模型文档 dataclass + 严格加载(IRError 带 JSON 路径) |
| `units.py` | 237 | 量纲/单位解析(`parse_unit`/`parse_quantity`) |
| `registry.py` | 401 | 关系类型表(端口/参数/守恒/实现晶格)+ 实体类型 + DOF 剖面 |
| `verify.py` | 489 | L1/L2/L3 校验(Diagnostic 带 level/code/path/expected/actual/hint) |
| `select.py` | 250 | 目标导向实现选择 + **动态性沿运动链传播** |
| `lower.py` | 523 | IR → 引擎程序(IR→scene 的可复现映射) |
| `engine.py` | 1096 | 内置求解器:planar(XPBD)/pbd(布料)/mixed/kinematic(纯 IK) |
| `probes.py` | 328 | 可观测量 + 见证点提取 |
| `certificate.py` | 285 | 断言引擎 + 证书 + 规则式归因 |
| `run.py` | 423 | plan/run 编排 + 产物落盘(CSV/JSON/SVG/MD) |
| `api.py` | 181 | HTTP 接口 |
| `cli.py` | 103 | 命令行 |

### 2.4 已知问题与前置状态

**A0 已交付(2026-10-20,v0.1.0)**:
- 回归基线:`kernel/tests/` 43 个用例(6 场景快照 + 22 负例 + 5 条工程结论 + 证书 + 单位量纲),
  `python3 -m simspace.cli selftest` 本地/容器均全绿;基线快照在 `kernel/tests/baseline/*.json`。
- `robot_arm_dynamic` 的 2 个 FAIL **已判定为参数问题**(默认增益按两连杆 ixx 并联等效惯量标定,
  过硬 → 甩动发散),按链上等效惯量重整定增益后 **2/2 PASS**;原参数保留为
  `examples/robot_arm_dynamic_saturated.json` 作为**预期失败基线**(不要当 bug 修掉)。
- 证书新增 `saturation[]`:执行器/传动"触顶"诊断,即使谓词通过也必须保留。
- 已知缺口清单见 `docs/BASELINE.md` §4(就是 bug 台账)。

**仍待处理**:
- `puppet_leg_draft.json` 当前**不可运行**(缺 containment/uses/rules 三段扩展)。
- 引擎的电机增益由 `lower.py` 按等效惯量自动标定;若你改了关节拓扑,记得复核标定公式
  (当前 `I` 取两连杆 ixx 的并联值,对链式机构偏小约两个数量级 —— 见 `docs/ROADMAP.md` Q3)。

### 2.5 交付要求(所有 session)

**代码与产物**
- 产物落到 `/data/wyc/for_docker/simspace/` 内。
- 每个 session 结束前必须跑通:本地 `selftest` + 容器内 `selftest` 全绿,
  以及 `docker exec simspace supervisorctl status` 全 RUNNING。

**文档(每个 session 都要做,见 `docs/README.md` §2.1)**
1. 更新 `docs/ROADMAP.md`:状态、产出、下一跳。
2. 有架构决策就写一篇 `docs/adr/NNNN-*.md`(编号递增,正文不可变;不要改旧 ADR)。
3. 改了语义 → `docs/DESIGN.md` 追加小节;改了行为 → `docs/BASELINE.md` 更新并写理由;
   落地了提案项 → `docs/ARCHITECTURE_v1.md` 缺口表标注"已实现 + 差异"。

**Git(本工程是独立仓库)**
- 分支:每个 session 一条 `session/<轨道>-<名字>`(从 `main` 切出);
  `main` 永远保持"每个 session 都绿"。
- 提交:一个 session 一次提交,信息写清**改了什么 + 为什么**;不 force push、不改历史。
- 标签:session 结束打里程碑 tag(`v0.1.0`=A0 → `v0.2.0`=A1 → …)。
- 不提交 `artifacts/` `workspace/` `__pycache__/` `dl/*.deb`。
- 若报 `dubious ownership`:`git config --global --add safe.directory /data/wyc/for_docker/simspace`。

---

## 3. 文件清单

| 文件 | 轨道 | 主题 | 下一跳指向 |
|---|---|---|---|
| `A0-baseline.md` | 串行 | 基线固化:回归测试 + 修已知问题 + `selftest` | `A1-ruleset.md` |
| `A1-ruleset.md` | 串行 | RuleSet:可自定义的规则集(常量/法则/守恒策略) | `A2-containment.md` |
| `A2-containment.md` | 串行 | Containment:装配树(rigid/compliant/free)+ 局部坐标栈 | `A3-fragment.md` |
| `A3-fragment.md` | 串行 | Fragment:可实例化零件库 + 接口契约 | `A4-views.md` |
| `A4-views.md` | 串行 | 结构视图:聚合/展开(保真度的结构维度) | `A5-parallel.md` |
| `A5-parallel.md` | 串行 | 并行 L-1:冲突图 + 着色 Jacobi | `A6-co-simulation.md` |
| `A6-co-simulation.md` | 串行 | 分区共仿真:外部求解器逐步把结果送回空间(需先有 B3 的 ABI) | `FINAL-rl-batch.md` |
| `FINAL-rl-batch.md` | 可选终局 | 规整化 + 批量 + GPU 评估 + 与 RL 适配层对接 | — |
| `B1-rl-interface.md` | 并行 | RL 适配层:观测/动作/Task/域随机化(只写新文件) | 独立 |
| `B2-bench.md` | 并行 | 性能基准与回归套件(只写 tests/ bench/) | 独立 |
| `B3-solver-abi.md` | 并行 | 求解器 ABI + 场景数据契约 + 外部后端样例(只写新文件) | 独立 |
| `C1-reduction.md` | 并行 | 降阶误差界与聚合等效规则(纯调研文档) | 独立 |
| `archive/C2-expressiveness.md` | ~~并行~~ **已归档** | **表达力论证**(给"图灵完备"找可判定替身)—— 方向已被 ADR-0031 取代;27 案例 / 9 缺陷转为**验收清单** | —(勿再投喂) |
| `D1-audit.md` | 并行 | 文档一致性审校 + 开源版图续查(纯文档) | 独立 |
| `design/turing-complete-design.md` | **设计讨论** | **一个 session 的完整推演**:设计一个 Turing 完备的仿真运行时 → 用 30+ 案例压测 → 再谈扩展 | ✅ **已完成**(2026-10-21)⇒ 纪要 + **ADR-0032** |

---

## 3.1 独立的"设计讨论"(`design/`)

`design/` 与 A/B/C/D 平行,但**完全不是开发任务**:

- **一个提示词 = 一个 session = 一次完整的推演**:P0 需求对齐 → P1 设计一个 Turing 完备的
  面向 Agent 的多保真仿真运行时 → **P2 用 30+ 个案例压测这个设计** → P3 扩展 → P4 收口;
- **不从现有实现出发**:`design/README.md` 禁止"因为现在是……所以……"式的论证,
  现有实现只作反面教材;
- **被授权推翻任何前提**,包括用户自己 stated 的偏好(核心不能用 Python / 自动选档 / 图灵完备本身);
- 案例是**压测电池**,在同一个 session 里逐个压 —— 不是七场接力;
- **顺序是刻意的**:核心没压过案例,不许谈生态/批量/外部求解器。

| 提示词 | 是什么 | 产出 |
|---|---|---|
| `design/turing-complete-design.md` | 一次完整的设计推演(**已按"审 ADR-0031"的口径修订**:补丁 A 换靶子 / B 拆 A6 / C 补 I 组 5 案例 / D 加统计门槛与 ADR 流程 / E C2 提示词作废) | ✅ `docs/research/design-discussion/turing-design-notes.md`(草图 + 决策表 + **43 条案例压测表** + 术语表)+ **[ADR-0032](../docs/adr/0032-case-battery-verdict.md)** |

每个 A 文件的最后都有「下一跳提示词」小节,指向下一个文件 —— **完成一个 session 后,
直接把那个文件里的提示词整段投喂给下一个 session 即可**,不需要人工改写。

### 3.2 归档目录

| 目录 | 是什么 | 索引 |
|---|---|---|
| `prompts/archive/` | **已消费完且结论已被取代**的提示词(投喂了但方向错了 ⇒ 归档而不是留着让人重复投喂) | [`archive/README.md`](./archive/README.md) |
| `docs/research/archive/` | **整体作废**的调研/论证文档(论证过程保留,结论作废) | [`../docs/research/archive/README.md`](../docs/research/archive/README.md) |
