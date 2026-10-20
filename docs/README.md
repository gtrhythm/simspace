# docs/ —— SimSpace 全局设计文档

> 本目录是**全局设计文档的唯一真源**。设计文档只在这里改,不在别处复制。
> 根目录保留 `DESIGN.md` / `ARCHITECTURE_v1.md` / `BASELINE.md` 三个**符号链接**
> 指向这里(历史引用不失效,且只有一份内容,不会漂移)。

---

## 0. 两组目录,职责分明

```
simspace/
├── prompts/     ← 第一组:给 Session 的提示词(执行任务用,会过期)
└── docs/        ← 第二组:全局设计文档(长期真源,只增不删)
```

| | `prompts/` | `docs/` |
|---|---|---|
| 内容 | "下一个 session 干什么"的完整提示词 | 系统的**为什么**、**是什么**、**行为契约** |
| 生命周期 | 一次性消费(做完即归档,不改) | 持续累积(每 session 追加/修订) |
| 读者 | 新开的 Session(零上下文) | 所有 Session + 未来的自己 + 人 |
| 冲突 | 串行轨道会改同一批文件 | 只在 A 主链 session 之间累积 |

**判据**:一句话讲清"为什么这么设计"→ `docs/`;一句话讲清"接下来做什么"→ `prompts/`。

---

## 1. 文档清单

| 文档 | 讲什么 | 谁维护 | 更新时机 |
|---|---|---|---|
| [`docs/DESIGN.md`](./DESIGN.md) | **主设计文档**(1500 行):第一部分 §0–§12 = 设计沿革 + M0 现状快照;第二部分 §13–§24 = **v1 目标设计**(概念总表 / IR 规范 / 验证规范 / 档位 / 场景契约与 ABI / 分区共仿真 / 证据与证书 / 扩展机制 / Agent 接口 / 内核架构 / 对标 / 缺口台账)+ 附录 A–G | A 主链 | 语义/机制有变时改对应章节;新决策写 ADR |
| [`docs/ARCHITECTURE_v1.md`](./ARCHITECTURE_v1.md) | v1 架构提案与**缺口表**(Containment/Fragment/RuleSet/并行/RL) | A 主链 | 每落地一项,在缺口表标注"已实现 + 差异" |
| [`docs/BASELINE.md`](./BASELINE.md) | **行为契约**:场景预期结果、负例清单、已知非 bug 结论与缺口 | A 主链 | 行为变了就更新,并说明理由 |
| [`ROADMAP.md`](./ROADMAP.md) | 状态看板:每条轨道的进度、产出、下一跳 | 每个 session | **每个 session 结束前必更** |
| [`adr/`](./adr/) | 架构决策记录(ADR):一条决策一篇,不可变 | 每个 session | 有新决策就**加一篇**,不改旧的 |
| `bench.md` | 性能基准(预留 · B2) | B2 | B2 交付时 |
| `rl_adapter.md` | RL 适配层边界(预留 · B1) | B1 | B1 交付时 |
| `research/` | 降阶理论调研(预留 · C1) | C1 | C1 交付时 |

---

## 2. 累积规约(每个 session 都要守)

### 2.1 四件必做

1. **更新 `ROADMAP.md`**:把你这轮的状态改成"已完成",写清**产出**与**下一跳**。
2. **写 ADR(如果这轮有决策)**:新开 `adr/NNNN-短标题.md`,不要去改旧 ADR 的正文
   (旧 ADR 是历史;要推翻就写一篇新的并把旧的标 `Superseded by NNNN`)。
3. **同步正文文档**:改了语义 → `docs/DESIGN.md` 追加小节;改了行为 → `docs/BASELINE.md` 更新并说明;
   落地了提案项 → `docs/ARCHITECTURE_v1.md` 缺口表标注"已实现 + 与提案的差异"。
4. **提交**:见 §3。

### 2.2 什么改动必须更新哪篇文档

| 你改了什么 | 必须更新 | 理由 |
|---|---|---|
| IR 结构 / 验证层语义 | `docs/DESIGN.md` + 新 ADR | 语义变更,影响所有下游 |
| 关系类型 / 实现晶格 | `docs/DESIGN.md` §0 不变量 + `docs/ARCHITECTURE_v1.md` 缺口表 | 不变量是"加场景不加类型" |
| 引擎数值行为 | `docs/BASELINE.md` + 重生成基线快照 | 行为契约 |
| 谓词 / 可观测量 | `docs/BASELINE.md` + `docs/DESIGN.md` | 证书字段变了 |
| 目录结构 / 工具链 | `ROADMAP.md` + 新 ADR | 影响后续 session 的交接 |
| 纯 bug 修复(不改语义) | `docs/BASELINE.md` 的"已知缺口"表(把缺口划掉) | 缺口清单就是 bug 台账 |

### 2.3 写法约定

- **结论先行**:每节第一句是结论,后面才是论证。
- **数字要可复现**:写"残差 0.0041 m"要能指到基线快照里的哪个字段。
- **不写"以后再说"**:要么进 ROADMAP 的待办,要么进 ADR 说明为什么不做。
- **诚实记录偏差**:`docs/DESIGN.md` §12.4 已经开了这个头(设计与实现的差异表),继续追加。

---

## 3. Git 规约

本工程是**独立 git 仓库**(`/data/wyc/for_docker/simspace/.git`),与宿主目录里的其他工程无关。

| 约定 | 规则 |
|---|---|
| 主分支 | `main` = 永远是"每个 session 都绿的"状态 |
| 分支 | 每个 session 一个分支:`session/a1-ruleset`、`session/b2-bench`… |
| 提交 | 一个 session 一次提交(或按"内核改动 / 文档改动"分两次),信息写清**改了什么 + 为什么** |
| 标签 | 每个 session 结束打一个里程碑 tag:`v0.1.0`(A0)→ `v0.2.0`(A1)→ … |
| 禁止 | 不提交 `artifacts/` `workspace/` `__pycache__/` `dl/*.deb`;不 force push;不改历史 |
| 提交前必跑 | `python3 -m simspace.cli selftest` 全绿 + 容器内 selftest 全绿 |

> 说明:宿主机上 `git` 可能会报 `dubious ownership`——本仓库目录属主与操作者不同时,
> 需要 `git config --global --add safe.directory /data/wyc/for_docker/simspace`。

---

## 4. 新 session 怎么用这套文档

1. 读 `prompts/README.md` → 知道自己在哪条轨道、依赖什么。
2. 读 `docs/DESIGN.md` §0(不变量)与 §12(工程结论)→ 知道不能破坏什么。
3. 读 `docs/BASELINE.md` → 知道当前行为契约与已知缺口。
4. 读 `docs/ROADMAP.md` → 知道上一轮做到哪、下一步是什么。
5. 做完后按 §2.1 更新四件套,再按 §3 提交。
