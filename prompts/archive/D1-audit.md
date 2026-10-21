# D1 — 文档一致性审校 + 开源版图续查(并行,纯文档)

> 轨道:**并行**。严格边界:只写 `docs/` 与 `docs/DESIGN.md` / `docs/ARCHITECTURE_v1.md` 的**追加小节**。
> 不改内核、不改既有章节(避免与 A 主链冲突)。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师兼技术写作者。SimSpace 是一个面向 Agent 调度的
多保真仿真运行时:IR + 分层验证 + 目标导向保真度选择 + 证据化证书 + 容器化运行时。

## 你的任务(D1:文档一致性审校 + 开源版图续查)
两件事:
(1) 审校:现有文档(docs/DESIGN.md / docs/ARCHITECTURE_v1.md / README.md / docs/BASELINE.md)与**代码实际行为**
    是否一致 —— 文档漂移是这类项目最大的隐性成本。
(2) 续查:docs/DESIGN.md §9 的开源版图是本 session 早期做的,需要更新 —— 特别是
    "有没有现成项目已经做了我们想做的事"这个问题,需要给出**当前(2026)可查证的答案**。

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录。项目根 /data/wyc/for_docker/simspace;
  内核 kernel/simspace/*.py;示例 examples/*.json;设计 docs/DESIGN.md;v1 提案 docs/ARCHITECTURE_v1.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 宿主机有代理(经 clash):curl -x http://127.0.0.1:17890 可访问外网;容器内可用
  http://host.docker.internal:17890。**查资料需要用代理,直连不通。**
- 查资料优先用 GitHub API / arXiv API / 项目文档,不要凭记忆写结论。

## 严格边界
- 只允许:新增 docs/ 下的文件;在 docs/DESIGN.md / docs/ARCHITECTURE_v1.md **末尾追加**小节
- 禁止改:内核全部文件、examples/、README.md 的既有内容、docs/BASELINE.md
- Git:本工程是独立仓库;从 `main` 切分支 `session/<名字>`,完成时提交并打里程碑 tag;不 force push、不改历史(规约见 prompts/README.md §2.5)

## 任务清单

### 1. 文档—代码一致性审校
逐条核对文档里的**可验证断言**,列出"文档说 X,代码实际是 Y"的清单:
- docs/DESIGN.md §4 的分层验证表:各层实际检查了什么?错误码对得上吗?
- docs/DESIGN.md §8 的端口/服务清单:与 supervisord-simspace.conf、Dockerfile、manage.sh 是否一致?
- docs/DESIGN.md §12 的五条工程结论:是否仍然成立(特别是"块求解""增益自动标定"这两条
  涉及具体公式,要看 lower.py / engine.py 的现状)
- docs/ARCHITECTURE_v1.md §7 的实现顺序表:哪些已实现(对照 git/文件时间与代码)?
- README.md 的端口与命令:实际能跑通吗?
产出 docs/audit-2026-xx.md:一张 "断言 / 文档说法 / 代码事实 / 建议修正" 的表。

### 2. 开源版图续查(重点)
回答一个具体问题:**有没有开源项目已经做了"多保真 + 结构可变 + 目标导向选择 + 证据化诊断"这件事?**
分四类查(都要给具体仓库/论文与可查证链接):
1. 声明式多域物理(Modelica 系、SDF/USD、USD 的 LOD/聚合)
2. 多保真 / 降阶 / 目标导向模型选择(UQ 社区、goal-oriented model reduction、代理模型)
3. 程序化场景生成与域随机化(Isaac 的 procedural generation、Domain Randomization 工具链)
4. 结构搜索 / 进化形态学 / 机器人设计优化(结构本身作为变量)
另外查:
5. **机器人/装配结构的机器可读描述 + 接口契约**(能否替代我们自研的 Fragment 语义)
6. **"仿真即产物"/环境生成**方向的新工作(2024–2026)
7. 是否有项目在做 **"物理规则的运行时自定义"**(而不只是参数配置)

对每个候选给出:它解决什么、我们借鉴什么、**我们不同在哪**(尤其:它是否允许"结构本身随任务变化"
以及"物理法则可替换"这两件我们最在意的事)。

### 3. 结论页
把结论写成 docs/landscape.md,并在 docs/DESIGN.md §9 末尾追加一小节指向它。
必须诚实:如果发现某个开源项目已经覆盖了我们 80% 的设想,明确写出来并给出应对建议
(是换栈、是协作、还是仍有独特之处)。

### 4. 术语表
docs/glossary.md:把项目里所有自造术语定义清楚(IR / Relation / Entity / Fragment / Containment /
RuleSet / 实现晶格 / 保真度 / 视图 / 证书 / 见证点 / 归因 / 结构视图……),每个给一句话定义 + 一个例子。
这份表是给后来的 Session 和外部人看的,能显著降低沟通成本。

## 验收标准
1. docs/audit-*.md 的表格覆盖 ≥ 25 条可验证断言,每条都能指出代码位置
2. docs/landscape.md 覆盖上面 7 类,每类 ≥ 2 个具体候选(仓库/论文 + 链接 + 借鉴点 + 差异)
3. 必须明确回答"有没有现成项目覆盖了我们 80% 的设想"这个问题
4. docs/glossary.md 覆盖 ≥ 15 个术语,每个有定义 + 例子
5. 未改任何被禁止的文件;docs/DESIGN.md/docs/ARCHITECTURE_v1.md 只在末尾追加
6. 所有链接实际抓取验证过(不能是编的)
7. 文档四件套已更新;已提交到分支 session/d1-audit 并打 tag
## 交付说明
总结:文档漂移清单(最需要修的 5 条)、开源版图的核心结论、
以及"这件事对我们路线的影响是什么"。
```
