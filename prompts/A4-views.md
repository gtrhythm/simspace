# A4 — 结构视图(保真度的结构维度)

> 轨道:串行主链第 4 步。依赖 A2(Containment 装配树)与 A3(Fragment 库)。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
Agent 用自然语言描述需求 → 拆解成"模型文档 + 谓词查询" → 调度器按问题选择保真度 →
降级到求解器 → 返回带证据的判定证书 → Agent 据此迭代。

## 你的任务(A4:结构视图 —— 聚合 / 展开)
当前保真度阶梯只覆盖"同一个结构的不同实现"(如 contact 的 aabb/penalty),
不覆盖**结构本身**的展开与聚合。而现实里"这条腿"在不同层级是不同的结构:
  L0 一个黑盒刚体 / L1 机械腿+布套 / L2 加电机与齿轮组 / L3 逐齿面
本 session 引入**结构视图**:装配树(Containment)的一个子树可以被
  aggregate(聚合成单个等效刚体) 或 expand(展开成子装配),
切换视图 = 改变保真度,且是结构级的。

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录。项目根 /data/wyc/for_docker/simspace;
  内核 kernel/simspace/*.py;示例 examples/*.json;库 lib/;设计 docs/DESIGN.md;
  v1 提案 docs/ARCHITECTURE_v1.md(**重点 §5 结构视图**);基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑: docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest (必须全绿)

## 前置状态
- A0 回归基线 + selftest(**43 个用例**:6 场景快照 + 22 负例 + 5 条工程结论 + 证书 + 单位量纲);docs/BASELINE.md 是行为契约(含已知缺口表);证书已有 `saturation[]`。
- A1 RuleSet(space.rules;规则参与实现选择;energy_drift/momentum_drift)。
- A2 Containment(装配树 rigid|compliant|free;局部坐标栈;展开为下层关系;等式性测试;puppet_leg 可跑)。
- A3 Fragment(可实例化零件库 lib/;接口契约;诊断指向库参数;库重建等价性测试)。
- **你的任何改动都必须让 selftest 继续全绿**。

## 不可违反的不变量
1. 新增场景/视图都不允许新增"关系类型";只允许组合、实现、片段。
2. 所有物理量带量纲;量纲不一致在 L2 层报错。
3. Relation 接口只允许局部量,禁止全局状态查询。
4. 降级产物保留 IR→scene 可复现映射,且是规整结构(聚合视图也要满足)。
5. 参数必须可张量化。
6. 失败必须带证据:verdict+数值+阈值+裕度+见证点+假设+归因。
   **聚合是有误差的 —— 误差必须进 assumptions,并尽量给出误差界。**
7. 分层验证语义不变:L1/L2/L3。
8. 引擎现有行为不得静默改变。

## 任务清单

### 1. IR:视图声明
顶层 "views": { "<view_id>": { "aggregate": ["<containment_id>", ...], "into": "<new_entity_id>" } }
或 "expand": [...]。同时允许在 query 里指定 "fidelity_view": "<view_id>"
(query.min_fidelity 已有,视图是它的结构维度)。

### 2. 等效参数推导(聚合)
把子树聚合成单个刚体时,推导等效量:
- 质量:子树各体质量之和(含零件库实例)
- 质心:按质量加权
- 惯量:平行轴定理 + 各体自身惯量,投影到等效主轴
- 附着:子树与外部的关系(支撑/关节)要迁移到等效体上
要求:
- 推导规则写进 registry 或独立模块,并**可被用户覆盖**(声明式等效)
- 推导不出时(例如子树含柔性体、含流体域)→ 该视图**不可用**,在 plan 里说明原因

### 3. lower:视图展开/折叠
- 聚合:子树 → 一个 lumped_rigid 实体,外部 relation 重定向到它
- 展开:一个被声明为"黑盒"的实体 → 替换成子装配(来自 fragment 或 inline containment)
- 切换视图要**可复现**:同一模型在不同视图下展开两次得到同一 scene

### 4. select:视图参与目标导向选择
- 谓词需要可观测量时,先看当前视图能不能提供;不能则尝试另一视图(成本更低的优先)
- 选视图的代价要计入 plan.total_cost,并在 reason 里说明"为什么选这个视图"
- 视图与实现是**两个正交维度**:视图决定结构,实现决定算法。reason 里要分开写

### 5. 误差界(务实版)
无法给出严格界时,给**工程近似 + 声明**:
- 例如:聚合后质量/惯量守恒(精确),但关节柔性与接触被忽略(定性误差)
- 误差来源写进证书 assumptions,例如 "结构聚合:忽略子装配柔性,等效惯量误差 <X%"
- 若能从仿真里估计(例如同一模型两视图跑一次对比),给出**实测差异**作为误差证据
  (这可以直接复用 A1 的 energy_drift/momentum_drift 机制)

### 6. 新示例
- examples/views_compare.json:同一机构(比如 robot_arm 或 puppet_leg)在
  lumped 视图与 detailed 视图下各跑一次,证书里对比结果与误差声明
- 负例:声明一个不可聚合的子树(比如含 pointwise 布套)→ plan 期明确报"该视图不可用"及原因

### 7. /api/v1/schema 暴露视图语义
让 Agent 知道有哪些可用视图、代价、适用条件。

### 8. 文档
docs/ARCHITECTURE_v1.md §5 标注"已实现"并写清与提案的差异(尤其等效规则的边界);
docs/DESIGN.md 追加:"保真度的两个正交维度(结构视图 × 实现档位)"。

## 验收标准
1. python3 -m simspace.cli selftest 全绿
2. views_compare 示例跑通,两个视图的证书都能看到,assumptions 里明确写出聚合引入的误差
3. 负例:不可聚合的子树在 plan 期被正确拒绝(不是运行时崩)
4. 视图与实现的选择理由在 plan 里分开呈现
5. 旧模型结果与基线快照逐位一致
6. 容器内 selftest 全绿;supervisorctl status 全 RUNNING
7. 文档四件套已更新;已提交到分支 session/a4-views 并打 tag v0.5.0
## 交付说明
总结:结构视图落地了什么、等效规则怎么定的、误差怎么声明、
以及"下一个 session(A5 并行)要注意什么"。
```

---

## 下一跳提示词

→ 见 `A5-parallel.md`(把该文件里的提示词整段投喂给下一个 Session)。
