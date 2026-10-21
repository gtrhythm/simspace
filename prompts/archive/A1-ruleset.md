# A1 — RuleSet(可自定义的规则集)

> 轨道:串行主链第 1 步。依赖 A0(基线固化)。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
Agent 用自然语言描述需求 → 系统拆解成"模型文档 + 谓词查询" → 调度器按问题选择保真度 →
降级到求解器 → 返回带证据的判定证书 → Agent 据此迭代。

## 你的任务(A1:RuleSet —— 让"物理规则"可自定义)
当前模型只能改重力向量(space.gravity),还不能表达"这个空间里没有摩擦""违反动量守恒"
"时间尺度不同""维度不同"。本 session 把**规则集**落地:RuleSet = 一组**可替换的法则**,
与已有的"关系实现晶格"是同一套机制(换 RuleSet = 换实现,不是加实体)。

## 环境
- 你在 Docker 容器里,真正要执行的命令在宿主机上:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录(当前容器同路径可见)。
- 项目根 /data/wyc/for_docker/simspace;内核在 kernel/simspace/*.py(约 4600 行);
  示例在 examples/*.json;设计文档 docs/DESIGN.md 与 docs/ARCHITECTURE_v1.md;基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核源码热挂载进 simspace 容器,改完立即生效;但 **API 需重启才生效**:
  docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑(权威): docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest  (基线回归,必须全绿)
- Python 只依赖 numpy,不要引入重依赖。

## 必读
先读 docs/DESIGN.md(尤其 §0 不变量、§4 分层验证、§12 工程结论)与 docs/ARCHITECTURE_v1.md §3 规则集。
特别注意 docs/DESIGN.md §12.3 的五条工程结论(运动学档 vs 动力学档、动态性传播、块求解、
增益自动标定、最终态 vs 过程极值)——回归基线必须锁住这些行为。
再读 docs/README.md(文档累积规约)与 docs/ROADMAP.md(上一轮做到哪、悬而未决的问题)。

## 前置状态(A0 已交付,v0.1.0)
- 已有回归基线:`python3 -m simspace.cli selftest`,**43 个用例**
  (6 个场景快照 + 22 个负例(错误码↔层)+ 5 条工程结论 + 证书三要素 + 单位量纲),本地与容器均全绿。
- 快照在 `kernel/tests/baseline/*.json`;docs/BASELINE.md 记录了当前行为、已知非 bug 结论与**已知缺口表**。
- `robot_arm_dynamic` 的 2 个 FAIL **已判定为参数问题**并重整定增益(现在 2/2 PASS);
  原参数保留为 `examples/robot_arm_dynamic_saturated.json` 作为**预期失败基线**——不要当 bug 修掉。
- 证书已有 `saturation[]`(触顶诊断,即使 PASS 也必须保留)。
- **你的任何改动都必须让 selftest 继续全绿**;若基线需要变更,先在 docs/BASELINE.md 里写明理由再改。
- 本工程是**独立 git 仓库**:从 `main` 切分支 `session/a1-ruleset`,完成时提交并打 tag `v0.2.0`。
  提交前必须本地 + 容器内 selftest 全绿。

## 不可违反的不变量
1. 新增场景不允许新增"关系类型";只允许 Entity 属性组合 / Relation 的 Implementation / Fragment。
2. 所有物理量带量纲(units.py 的 7 维量纲向量);量纲不一致在 L2 层报错。
3. Relation 接口只允许局部量(force/torque/velocity/angle),禁止全局状态查询。
4. 降级产物(scene)必须保留 IR→scene 的可复现映射,且是规整结构(SoA),为将来 GPU 批量化留路。
5. IR 参数必须可张量化(标量/向量/枚举),禁止任意表达式/回调。
6. 失败必须带证据:verdict + 数值 + 阈值 + 裕度 + 见证点(witness)+ 假设 + 归因(attribution)。
7. 分层验证语义不变:L1 结构 / L2 接口与量纲 / L3 静态物理可行性;某层有致命错误即停止下探。
8. 引擎 planar/pbd/mixed/kinematic 的对外行为不得静默改变。

## 任务清单

### 1. IR:space.rules 段
在模型文档的 space 段里加入 rules(RuleSet),字段(草案见 docs/ARCHITECTURE_v1.md §3.2):
  id, dims, time{scale,reversible,step_policy}, laws{friction,contact,integrator,...},
  conservation{momentum,energy}, randomization(先只留 null 占位)
- 量的表达:枚举用字符串 id;带量纲的参数用现有 Quantity 语法("120 N/m"、"-9.80665 m/s^2")
- 未提供 rules 时,行为必须与今天**完全一致**(默认 earthlike),这是兼容底线
- 旧模型里 space.gravity 保留兼容,映射为 rules.gravity

### 2. registry:法则注册表
在 registry.py 里加"法则"注册表(与关系实现同构: id / kind / 适用域 / 代价 / 描述),
至少覆盖:
  friction   : coulomb(默认) / none / viscous
  contact    : penalty(默认) / speculative
  integrator : semi_implicit_euler(默认) / explicit_euler
  conservation.momentum / .energy : enforce / monitor / violate
每个法则要写清:它影响哪些可观测量、它与哪些关系实现不兼容。

### 3. verify:规则一致性检查(L2)
- 未知法则 id → L2 / UNKNOWN_LAW
- 法则参数量纲错 → L2 / DIM_MISMATCH
- 冲突检测(警告级,不致命):
  rules.laws.friction=none 但某 contact 关系选中了依赖摩擦的实现 → 警告 FLAW_CONFLICT
  rules.conservation.energy=violate → 提示该模型不再保证能量守恒(进 assumptions)
- 规则集 id 与其内容不匹配(例如 id=lowgrav 但 gravity 是 -9.8)→ 警告,别硬报错

### 4. select + lower:规则参与实现选择
- select.py:某关系的实现候选要受 rules 影响(例如 friction=none 时 contact 的
  analytic_friction 不适用)→ 选不出可用实现时,谓词判 UNKNOWN,并在归因里说明
  "当前规则集下该谓词无法判定"
- lower.py:把 rules 传进 scene;每个关系记录"因哪条规则被排除/被选中",写进 plan 的 reason

### 5. engine:消费规则
至少实现:
  - friction=none:关闭接触切向摩擦(法向力仍生效)
  - time.scale:时间缩放(影响仿真时长与时间步)
  - integrator:显式欧拉 vs 半隐式欧拉可切换
  - conservation=monitor:输出能量/动量漂移可观测量
  - dims:先只支持 2D/3D 的声明与校验(不要求真 2.5D 物理)
所有新行为必须**默认关闭时与现状逐位一致**(用 selftest 验证)

### 6. probes:守恒漂移可观测量
新增 energy_drift / momentum_drift(相对量),并纳入证书的 assumptions。

### 7. 新示例:examples/ruleset_variants.json
同一模型在 3 个 RuleSet 下跑(earthlike / lowgrav / nofriction),谓词分别判定,
证书里必须带 ruleset id,便于对比。
再加一个"规则集矛盾"的负例示例(供回归)。

### 8. /api/v1/schema 暴露法则清单
让 Agent 能自己发现有哪些可用的规则/法则(与关系类型同一层级)。

### 9. 文档
在 docs/ARCHITECTURE_v1.md 的 §3 上标注"已实现",并写清实现与提案的差异(如果有)。
docs/DESIGN.md 追加一小节:规则集如何与"目标导向保真度选择"协同。
docs/BASELINE.md:把新场景/新负例写进基线表(并重生成快照)。
docs/ROADMAP.md:把 A1 标为完成、写清产出与下一跳。
docs/adr/:本轮若有任何架构决策(例如"规则如何与实现选择交互"),写一篇 `NNNN-*.md`。

## 验收标准
1. python3 -m simspace.cli selftest 全绿(原有基线 + 新增规则集用例)
2. 旧模型(不带 rules)结果与基线快照**逐位一致**
3. ruleset_variants 三个规则集跑出**可解释的差异**,并在证书里能看到 ruleset id 与 assumptions
4. 负例:未知法则 id、量纲错、friction=none 冲突 三类都能被 L2 抓到且错误码正确
5. /api/v1/schema 里能看到法则清单
6. 容器内 selftest 全绿;docker exec simspace supervisorctl status 全 RUNNING
7. 文档四件套已更新(docs/README.md §2.1);已提交到分支 `session/a1-ruleset` 并打 tag `v0.2.0`

## 交付说明
完成后总结:RuleSet 落地了哪些法则、哪些提案做了简化及原因、
以及"下一个 session(A2 Containment)需要注意什么"。
```

---

## 下一跳提示词

→ 见 `A2-containment.md`(本 session 完成后,把该文件里的提示词整段投喂给下一个 Session)。
