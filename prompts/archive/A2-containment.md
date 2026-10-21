# A2 — Containment(装配树 / 层次)

> 轨道:串行主链第 2 步。依赖 A1(RuleSet)。本 session 让"布套在机械腿外面"这类**组合关系**
> 第一次能被表达,并把 `examples/puppet_leg_draft.json` 变成真正能跑的样例。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
Agent 用自然语言描述需求 → 拆解成"模型文档 + 谓词查询" → 调度器按问题选择保真度 →
降级到求解器 → 返回带证据的判定证书 → Agent 据此迭代。

## 你的任务(A2:Containment —— 层次装配)
当前 IR 只有"实体 + 关系"的平面图。"布套在机械腿外面"这种**组合关系**没有物理作用,
硬塞进 Relation 会让语义糊掉(尤其"刚性附着"与"柔性附着"必须分开)。本 session 引入
**第二种边 Containment**:parent/child/attach(rigid|compliant|free)/transform/params。
它带来三个能力:局部坐标系栈(定义子体写相对位姿)、装配树确定的求值顺序、
以及多分辨率的天然载体(下一 session A4 用)。

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录(当前容器同路径可见)。
- 项目根 /data/wyc/for_docker/simspace;内核 kernel/simspace/*.py;示例 examples/*.json;
  设计 docs/DESIGN.md;v1 提案 docs/ARCHITECTURE_v1.md(**重点 §1 层次与装配**);基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器,改完即生效;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑(权威): docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑回归: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest (必须全绿)

## 前置状态
- A0 回归基线 + selftest(**43 个用例**:6 场景快照 + 22 负例 + 5 条工程结论 + 证书 + 单位量纲);docs/BASELINE.md 是行为契约(含已知缺口表);证书已有 `saturation[]`。
- A1:已落地 RuleSet(space.rules:常量/法则/守恒策略),规则参与实现选择,
  并新增 energy_drift / momentum_drift 可观测量。
- **你的任何改动都必须让 selftest 继续全绿**。

## 不可违反的不变量
1. 新增场景不允许新增"关系类型";只允许 Entity 属性组合 / Relation 的 Implementation / Fragment。
   (注意:Containment 是**第二种边**,不是关系类型 —— 它不表达物理作用,不参与"实现晶格"选择。)
2. 所有物理量带量纲;量纲不一致在 L2 层报错。
3. Relation 接口只允许局部量,禁止全局状态查询。
4. 降级产物保留 IR→scene 可复现映射,且是规整结构。
5. IR 参数必须可张量化(标量/向量/枚举),禁止任意表达式/回调。
6. 失败必须带证据:verdict+数值+阈值+裕度+见证点+假设+归因。
7. 分层验证语义不变:L1/L2/L3;某层致命错误即停止下探。
8. 引擎现有行为不得静默改变。

## 任务清单

### 1. IR:containment 段
新增顶层 "containment": [ {id, parent, child, attach, transform, params} ]
- attach ∈ rigid | compliant | free
- transform: {origin:`[x,y]`(或 3 维), rotation: 角度(rad/deg)或四元数} —— 量纲按现有规则
- params: 与 attach 相关(rigid 无;compliant 有 stiffness/damping/gap;free 无)
- 旧的 entity.state 里写的绝对坐标,与 containment 导出的位姿**冲突时**:
  以 containment 为准,并给 L2 警告 CONTAINMENT_OVERRIDES_STATE(不要静默)

### 2. 装配树求解
- 解析 parent→child 的树:检测缺父、检测环(L1 / CONTAINMENT_CYCLE)
- 求值顺序确定(自顶向下解析局部变换)
- 局部变换累积成绝对位姿:子体的最终 x/y/theta(3D 时含姿态)由父链推导
- 没有 containment 的实体,仍可用 state 里的绝对坐标(向后兼容)

### 3. lower:containment → 下层关系展开
- attach=rigid  → 生成"固定副"(等价于一个 joint_type=2 的 rigid_joint)
- attach=compliant → 生成弹性连接(可含间隙 gap:接触前不产生力)
- attach=free → 不生成任何关系(纯组织关系)
- 展开结果要出现在 scene 里,并在 plan 的 relations_used 里标注"由 containment X 展开"

### 4. verify
L1:父/子实体存在、无环、id 唯一、parent/child 不自指
L2:attach 语义与两端 dof 匹配(例如 rigid 附着要求两端至少都是 lumped_rigid 或
    pointwise 之一且可对齐);transform 的量纲;compliant 的 stiffness/damping 量纲与值域
L3:初步可行性(例如 compliant 的刚度为 0 且有间隙 → 警告会自由漂移)

### 5. engine:支持从装配树初始化位姿
lower 产出的 scene 里,实体位姿改由 containment 推导(有 containment 的实体不再用 state 坐标)。
compliant 附着在引擎里表现为"跟随父体 + 有限刚度 + 可选间隙"。
若当前引擎难以表达柔性跟随,允许**降级近似**(例如把布套当独立柔性体 + 弹性连接),
但必须在证书的 assumptions 里写明"布套跟随为线性弹性近似"。

### 6. 语义等价性测试(关键回归)
同一个几何,两种写法:
  (a) 直接给所有实体写绝对坐标
  (b) 用 containment 层级定义
→ 仿真结果必须在容差内一致。这是 Containment 正确性的核心判据,必须有。

### 7. 样例:puppet_leg 变可运行
把 examples/puppet_leg_draft.json 改造成 examples/puppet_leg.json(可运行):
- 保留"机械腿 + 布套外皮 + 电机 + 齿轮 + 髋关节"的结构
- 用 containment 表达层次(布套挂在骨架上、齿轮装在电机里)
- 谓词改成当前引擎真能判的(如:布套随骨架运动的最大偏移、外皮接触地面的摩擦容量、
  关节力矩上限)——**不要写当前算不出来的谓词**
- 另做一个"同一模型 vs 手写绝对坐标"的等价性对照用例
若某些能力(真实柔性体、外皮与地面的接触)当前引擎不支持,允许在 assumptions 里声明限制,
并在示例 README/注释里写清"这条谓词目前是近似判定"。

### 8. /api/v1/schema 暴露 containment 语义
让 Agent 知道 attach 三种语义分别意味着什么、参数是什么。

### 9. 文档
docs/ARCHITECTURE_v1.md §1 标注"已实现"并写清差异;docs/DESIGN.md 追加一节:
"层次装配如何与保真度阶梯协同"(为 A4 铺路:Containment 树 = 可聚合单元)。

## 验收标准
1. python3 -m simspace.cli selftest 全绿(含新增的等价性测试)
2. examples/puppet_leg.json 能 plan 通过并 run 出证书(谓词结论与数值有据可依)
3. 等价性测试通过:containment 写法 vs 绝对坐标写法,结果在容差内一致
4. 负例:环、缺父、attach 与 dof 不匹配、compliant 参数量纲错 —— 命中预期层与错误码
5. 旧模型(无 containment)结果与基线快照逐位一致
6. 容器内 selftest 全绿;supervisorctl status 全 RUNNING
7. 文档四件套已更新;已提交到分支 session/a2-containment 并打 tag v0.3.0
## 交付说明
总结:Containment 落地了什么、柔性跟随做了真实现还是近似(以及为什么)、
以及"下一个 session(A3 Fragment)要注意什么"。
```

---

## 下一跳提示词

→ 见 `A3-fragment.md`(把该文件里的提示词整段投喂给下一个 Session)。
