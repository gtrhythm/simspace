# A0 — 基线固化(回归测试 + 修已知问题)

> 轨道:串行主链起点。**必须在任何架构改动之前跑完**,否则后续无法判断"是我改坏的"还是"本来就这样"。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
Agent 用自然语言描述需求 → 系统拆解成"模型文档 + 谓词查询" → 调度器按问题选择保真度 →
降级到求解器 → 返回带证据的判定证书 → Agent 据此迭代。

## 你的任务(A0 基线固化)
把当前系统的行为固化成可执行的回归基线,并修掉已知问题。**本次不做任何架构改动**——
不改 IR 语义、不加关系类型、不加文件类型。目标只有一个:让后续每一次重构都有"改动前后的可比对基准"。

## 环境
- 你在 Docker 容器里,真正要执行的命令在宿主机上:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录(当前容器同路径可见)。
- 项目根 /data/wyc/for_docker/simspace;内核在 kernel/simspace/*.py(约 4600 行);
  示例在 examples/*.json;设计文档 docs/DESIGN.md 与 docs/ARCHITECTURE_v1.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核源码热挂载进 simspace 容器,改完立即生效;但 **API 需重启才生效**:
  docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑(权威): docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 容器工作目录(宿主机可见): /data/wyc/for_docker/simspace_workspace/
- Python:本地 3.10+numpy1.21;容器内 3.11+numpy。只依赖 numpy,不要引入重依赖。

## 必读
先读 docs/DESIGN.md(尤其 §0 不变量、§4 分层验证、§12 工程结论)与 docs/ARCHITECTURE_v1.md §0 缺口表。
特别注意 docs/DESIGN.md §12.3 的五条工程结论(运动学档 vs 动力学档、动态性传播、块求解、
增益自动标定、最终态 vs 过程极值)——回归基线必须锁住这些行为。

## 任务清单

### 1. 建回归测试设施
新建 kernel/tests/,用**纯 Python 自带 runner**(不引 pytest 等外部依赖,保证容器内也能跑):
  kernel/tests/run_tests.py        # 入口: python3 -m simspace.tests.run_tests 或 python3 kernel/tests/run_tests.py
  kernel/tests/cases/              # 每个用例一个文件或一组函数
要求:
- runner 输出 "N passed, M failed",退出码非 0 表示有失败;能只跑一个用例(按名字过滤)。
- 用例之间互不依赖,单个用例超时 60s 判失败。
- 断言失败时打印**期望 vs 实际**以及能定位的上下文(例如 run_id、谓词名、观测量名)。

### 2. 场景基线快照
对现有 5 个场景(gear_pair / gear_jam / robot_arm / robot_arm_dynamic / robot_pick_cloth):
- 跑 plan:断言 L1/L2/L3 全部通过、耗时在合理量级、引擎选择符合预期
  (例:robot_arm 应为 kinematic 档,gear_pair 应为 planar 动力学档)
- 跑 run:断言**每个谓词的 verdict**、关键观测量(在合理容差内)、见证点字段存在、
  证书里有 attribution(失败用例)或 assumptions
- 把基线快照存成 kernel/tests/baseline/*.json(机器可读,便于 diff)

### 3. 负例(错误模型)用例
构造错误模型,断言命中**预期的层与错误码**,不允许"任何错误都算过":
- 未知关系类型 → L1 / UNKNOWN_RELATION_TYPE
- 悬空实体引用 → L1 / DANGLING_REFERENCE
- 缺失必填参数 → L2 / MISSING_PARAM
- 量纲错误(例 max_torque 写成 "40 kg")→ L2 / DIM_MISMATCH
- 参数越界(例 friction=9)→ L2 / PARAM_OUT_OF_RANGE
- 齿数与传动比矛盾(teeth 20/40 但 ratio 写 1.0)→ L3 / RATIO_TEETH_INCONSISTENT
- 初始角速度与传动比矛盾 → L3 / INIT_RATIO_INCONSISTENT
- 质量非正 → L3 / NONPOSITIVE_MASS
- 关节限位反了(lo >= hi)→ L3 / BAD_LIMITS
- 谓词引用不存在的关系 → L1 / DANGLING_PREDICATE_REF
每个负例都要断言:错误码正确、**层正确**、并且错误信息里有可操作的路径/期望值。

### 4. 判定并处理 robot_arm_dynamic 的 2 个 FAIL
现状:reach_ok 失败(残差 ~0.017 m,阈值 0.01)、torque_ok 失败(力矩触顶 25 N·m)。
请**先判断这是真实物理结论还是参数没调好**:
- 若为真实结论(力矩上限确实不够):**不要靠改断言阈值蒙混过关**。改为:
  (a) 保留一个"预期失败"的基线用例(标注 reason);
  (b) 另建一个能通过的变体示例(例如提高 max_torque 或缩短负载臂),证明"改物理参数能救回来";
  (c) 在 docs/DESIGN.md 里写清这组对照说明了什么。
- 若为参数问题:调整示例的物理参数(增益/转矩上限/时限)使其通过,并在提交说明里写清改了什么、为什么。
两种情况都要在 summary.md / 证书里保留"触顶"这一类诊断信息(不要把饱和信息抹掉)。

### 5. 加 `simspace selftest` 子命令
python3 -m simspace.cli selftest        # 跑全部回归,输出汇总
支持 --filter <pattern>;退出码 0=全过。
在容器内也能跑: docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli selftest"

### 6. 产出一份 docs/BASELINE.md(放在项目根)
内容:当前 5 个场景的预期结果表(谓词/结论/关键数值)、负例清单(错误码↔层)、
已知非 bug 结论(如动力学档的跟踪残差)、以及**后续 session 改代码时应该跑什么**的说明。

## 验收标准(必须全部满足)
1. cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest  → 全部通过,退出码 0
2. docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli selftest" → 同样全过
3. 5 个场景的 plan/run 结果与 baseline/*.json 一致(自测即比对)
4. 10 个以上负例命中预期层与错误码
5. git status 里**没有**对 ir.py/registry.py/lower.py/engine.py/verify.py 的语义性改动
   (只允许修 bug,且必须在说明里逐条列出)
6. docs/BASELINE.md 完成
7. 文档四件套已更新;已提交到分支 session/a0-baseline 并打 tag v0.1.0
## 交付说明
完成后用一段话总结:基线覆盖了什么、robot_arm_dynamic 的判定结论、
以及"下一个 session(A1)需要注意哪些基线约束"。
```

---

## 下一跳提示词

→ 见 `A1-ruleset.md`(把该文件里的提示词整段投喂给下一个 Session)。
