# SimSpace v1 实施提示词集

> 用途:把这些文件里的提示词逐个投喂给新的 Session,推进 v1 架构落地。
> A 系列**严格串行**(每份末尾自带下一跳提示词);B/C/D 系列可与 A 全程并行。

---

## 0. 依赖图

```
                    ┌──────────────── 并行轨道(全程可跑) ────────────────┐
                    │  B1 RL适配层   B2 基准回归   C1 降阶理论   D1 文档审校 │
                    └───────────────┬──────────────┬──────────┬──────────┘
                                    │              │          │
  串行主链 A:   A0 基线固化 ─► A1 RuleSet ─► A2 Containment ─► A3 Fragment
                                     │                          │
                                     └──────┬───────────────────┘
                                            ▼
                              A4 结构视图 ─► A5 并行L-1 ─► 终局(RL/批量)
```

**为什么 A 必须串行**:A1–A5 都会改 `ir.py / verify.py / lower.py / engine.py`,
这些文件是耦合的,并行改必然冲突。每个 A session 交付后自带下一跳提示词,直接粘贴即可。

**B/C/D 为什么能并行**:它们要么只写新文件,要么只写文档,与 A 的改动面不重叠。
- B1 禁止改 `ir.py / registry.py / lower.py / engine.py`(只允许新增 `task.py / observe.py / domrand.py` 与 `api.py` 新增端点)
- B2 只写 `tests/ bench/`
- C1/D1 只写文档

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
  - 内核:`kernel/simspace/*.py`(约 4600 行) — **热挂载进 simspace 容器,改完立即生效**
  - 示例:`examples/*.json` · 设计:`DESIGN.md` · v1 提案:`ARCHITECTURE_v1.md`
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

### 2.4 已知问题(交给 A0)

- **已修(本次交付时)**:上一轮给 `plan_document` 加 dt 参数时引入了一个 `NameError`,
  导致 `POST /api/v1/plan` 返回 500。已修复并验证(CLI 与 API 两侧均正常)。
  教训:**改内核后必须同时验证 CLI 与 API 两条路径**,且记得
  `docker exec simspace supervisorctl restart simspace-api`(热挂载只对新进程生效)。

- `robot_arm_dynamic` 目前 2 个 FAIL(跟踪残差 0.017 m + 力矩触顶 25 N·m)。这是**真实物理结果**还是参数没调好,A0 要判定并处理。
- `puppet_leg_draft.json` 当前**不可运行**(缺 containment/uses/rules 三段扩展)。
- 引擎的电机增益由 `lower.py` 按等效惯量自动标定;若你在 A1–A5 改了关节拓扑,记得复核标定公式。

### 2.5 交付要求(所有 session)

- 产物落到 `/data/wyc/for_docker/simspace/` 内,并在 `DESIGN.md` 或 `ARCHITECTURE_v1.md` 追加一节记录**这次改了什么、为什么**。
- 每个 session 结束前必须跑通:本地 `plan`/`run` + 容器内 `run` + `docker exec simspace supervisorctl status` 全 RUNNING。
- **不要 git commit**(除非明确要求)。

---

## 3. 文件清单

| 文件 | 轨道 | 主题 | 下一跳指向 |
|---|---|---|---|
| `A0-baseline.md` | 串行 | 基线固化:回归测试 + 修已知问题 + `selftest` | `A1-ruleset.md` |
| `A1-ruleset.md` | 串行 | RuleSet:可自定义的规则集(常量/法则/守恒策略) | `A2-containment.md` |
| `A2-containment.md` | 串行 | Containment:装配树(rigid/compliant/free)+ 局部坐标栈 | `A3-fragment.md` |
| `A3-fragment.md` | 串行 | Fragment:可实例化零件库 + 接口契约 | `A4-views.md` |
| `A4-views.md` | 串行 | 结构视图:聚合/展开(保真度的结构维度) | `A5-parallel.md` |
| `A5-parallel.md` | 串行 | 并行 L-1:冲突图 + 着色 Jacobi | `FINAL-rl-batch.md` / `C1-reduction.md` |
| `FINAL-rl-batch.md` | 可选终局 | 规整化 + 批量 + GPU 评估 + 与 RL 适配层对接 | — |
| `B1-rl-interface.md` | 并行 | RL 适配层:观测/动作/Task/域随机化(只写新文件) | 独立 |
| `B2-bench.md` | 并行 | 性能基准与回归套件(只写 tests/ bench/) | 独立 |
| `C1-reduction.md` | 并行 | 降阶误差界与聚合等效规则(纯调研文档) | 独立 |
| `D1-audit.md` | 并行 | 文档一致性审校 + 开源版图续查(纯文档) | 独立 |

每个 A 文件的最后都有「下一跳提示词」小节,指向下一个文件 —— **完成一个 session 后,
直接把那个文件里的提示词整段投喂给下一个 session 即可**,不需要人工改写。
