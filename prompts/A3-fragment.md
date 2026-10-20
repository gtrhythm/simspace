# A3 — Fragment(可实例化零件库)

> 轨道:串行主链第 3 步。依赖 A2(Containment)。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
Agent 用自然语言描述需求 → 拆解成"模型文档 + 谓词查询" → 调度器按问题选择保真度 →
降级到求解器 → 返回带证据化的判定证书 → Agent 据此迭代。

## 你的任务(A3:Fragment —— 可实例化的零件库)
用户要能"从库里拿一个齿轮、一根传动轴直接用",但库条目**不能是模块类型**(否则滑回模块目录,
违反"新增场景不允许新增关系类型"的不变量)。Fragment 是**可实例化片段**:
{ id@version, params(带量纲与范围), interface(端口契约), body(自包含子模型), variants(不同保真度) },
用起来像宏,实例化时做接口与参数检查。

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录。项目根 /data/wyc/for_docker/simspace;
  内核 kernel/simspace/*.py;示例 examples/*.json;设计 docs/DESIGN.md;
  v1 提案 docs/ARCHITECTURE_v1.md(重点 §2 零件库);基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑: docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- 改内核后先跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli selftest (必须全绿)

## 前置状态
- A0 回归基线 + selftest(**43 个用例**:6 场景快照 + 22 负例 + 5 条工程结论 + 证书 + 单位量纲);docs/BASELINE.md 是行为契约(含已知缺口表);证书已有 `saturation[]`。
- A1 RuleSet(space.rules;规则参与实现选择;energy_drift/momentum_drift)。
- A2 Containment(装配树:parent/child/attach(rigid|compliant|free)/transform;
  展开为下层关系;局部坐标栈;等式性测试;puppet_leg 样例可跑)。
- **你的任何改动都必须让 selftest 继续全绿**。

## 不可违反的不变量
1. Fragment 的 body 里只能用已有的关系类型;库不得引入新关系类型。
2. 所有物理量带量纲;量纲不一致在 L2 层报错。
3. Relation 接口只允许局部量,禁止全局状态查询。
4. 降级产物保留 IR→scene 可复现映射,且是规整结构。
5. IR/Fragment 参数必须可张量化(标量/向量/枚举)—— 这条对库尤其重要:
   Fragment 将来要能被批量实例化(RL 的 1000 环境),参数不能是任意表达式。
6. 失败必须带证据:verdict+数值+阈值+裕度+见证点+假设+归因。
7. 分层验证语义不变:L1/L2/L3。
8. 引擎现有行为不得静默改变。

## 任务清单

### 1. 库目录与 Fragment schema
库放在宿主可编辑位置:/data/wyc/for_docker/simspace/lib/<vendor>/<name>@<ver>.json
(用 manage.sh 的 -v 挂进容器:/opt/simspace/lib)
Fragment schema:
  id, version, desc,
  params:   { name: {dim, min, max, default, desc, unit} }   // 量纲复用 units.py
  interface:{ inputs:[{name,kind,dim,direction,required}], outputs:[...] }
  body:     { entities:[], relations:[], containment:[] }        // 可含 containment(A2)
  variants: { name: {impl_overrides:{}, tier:int, desc} }        // 可选:不同保真度

### 2. IR:uses 段(实例化)
{"uses":[{"fragment":"lib.gear_stage@v2","as":"knee_gear","params":{...},"variant":"lumped"}]}
- 展开时机:IR 加载后立即展开(宏展开 + 命名空间),展开结果与手写模型等价
- 命名空间:as 名作为前缀避免冲突,例如 as="knee_gear" → 内部实体名 "knee_gear.gear_body"
- 展开要**可复现**:同一模型展开两次必须得到同一 scene(便于缓存与对比)

### 3. verify
L1:fragment 存在、版本匹配、库文件可解析、body 里的 id 合法
L2:必填参数齐全、参数量纲与范围正确、interface 与宿主连接匹配(端口类型/单位/方向)、variant 存在
L3:展开后的组合是否物理可行(例如两个刚体用 compliant 附着却都固定 → 警告)

### 4. 诊断增强(重要)
失败信息要指向**库里的参数**,而不是展开后的实体名。例:
  期望 "fragment lib.gear_stage@v2 的参数 z=12 低于下限 6",而不是 "gearB.teeth 无效"。
在 Diagnostic 里加 source 字段(fragment id + 参数路径)。

### 5. 库内容(先做 3 个真实零件)
- lib.gear_stage@v1      (齿数/模数/传动比/背隙/最大转矩,含 lumped 与 detailed 两个 variant)
- lib.dc_motor@v1        (额定转矩/减速比/质量/惯量)
- lib.harmonic_drive@v1  (减速比/效率/回差)
每个都要能在现有引擎里真跑起来(不要写跑不动的花架子)。

### 6. CLI 与 API
- simspace lib list / show <id> / new <template>   (new 生成骨架文件)
- /api/v1/schema 里暴露可用 fragment 清单(参数契约 + 接口),让 Agent 能自发现
- /api/v1/fragments/{id} 返回单个 fragment 详情

### 7. 等价性测试
用库重建 gear_pair / robot_arm(把现有示例改造成 uses 形式或新建对比示例),
断言与手写模型的仿真结果在容差内一致 —— 这是"库不是黑盒"的判据。

### 8. 文档
docs/ARCHITECTURE_v1.md §2 标注"已实现";docs/DESIGN.md 追加:
"零件库与'新增场景不加类型'不变量如何共存"+"库条目粒度判据(必须可拆开看)"。

## 验收标准
1. python3 -m simspace.cli selftest 全绿(含 fragment 等价性测试)
2. examples 里新增一个 uses 形式的样例并跑通
3. 3 个库零件都能被真实实例化并参与仿真
4. 负例:fragment 不存在、版本不符、参数缺失/量纲错/越界、interface 不匹配 —— 命中预期层与错误码,
   且错误信息指向库参数
5. /api/v1/schema 与 /api/v1/fragments 能列出库内容
6. 旧模型结果与基线快照逐位一致
7. 容器内 selftest 全绿;supervisorctl status 全 RUNNING
8. 文档四件套已更新;已提交到分支 session/a3-fragment 并打 tag v0.4.0
## 交付说明
总结:Fragment 机制落地了什么、库的粒度怎么定、诊断如何指向库参数、
以及"下一个 session(A4 结构视图)要注意什么"。
```

---

## 下一跳提示词

→ 见 `A4-views.md`(本 session 完成后,把该文件里的提示词整段投喂给下一个 Session)。
