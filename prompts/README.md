# prompts —— 只剩一个活提示词

> **目录里只有一个还没投喂的提示词**:
> [`design/turing-complete-design.md`](./design/turing-complete-design.md) —— 下一轮的设计讨论。
> 其余全部在 [`archive/`](./archive/README.md)(已消费)。

## 活提示词

| 提示词 | 是什么 | 输入 | 输出 |
|---|---|---|---|
| `design/turing-complete-design.md` | **一轮完整的设计推演**:P0 需求对齐 → P1 设计 → **P2 逐条压 43 条主案例** → P3 扩展 → P4 收口 | [`../docs/REQUIREMENTS.md`](../docs/REQUIREMENTS.md) + [`../docs/CASES.md`](../docs/CASES.md)(**不读归档**) | `docs/design/`(草图 + 决策表 + 前提处置表 + 术语表)+ 一条 ADR |

## 公共约定(下一轮 session 仍然适用)

| # | 约定 |
|---|---|
| 1 | **只做设计推演,不做实现**:不讨论改哪个文件、工时、类图、函数签名 |
| 2 | **真源 = 第一性定义(`docs/SPACE.md`)+ 场景清单(`docs/CASES.md`)+ 需求口径(`docs/REQUIREMENTS.md` §11)**;归档件只作对照材料,**不自动继承结论**;**不要重开 `docs/LESSONS.md` §6 的 8 个议题** |
| 3 | **每条结论配一个具体反例**;每条结论标来源(需求条目号或案例编号) |
| 4 | **不许收在"取决于场景"**:每个问题选一条路并说明代价 |
| 5 | **拿不准外部事实就标"待核实"**,不许凭记忆断言 |
| 6 | **ADR 正文不可变**:要推翻就写新 ADR,并把旧的"状态"改成 `Superseded by NNNN` |
| 7 | **文档路由**:需求变更 ⇒ 改 `docs/REQUIREMENTS.md`;案例变更 ⇒ 改 `docs/CASES.md`;设计产出 ⇒ 新建 `docs/design/`;**既有文档末尾追加,不改既有章节** |
| 8 | **提交**:一条分支 `session/<名字>`、一次提交、里程碑 tag;不改历史、不 force push |
| 9 | **验收**:文档链接 0 断链;若本轮有实现改动,则 `selftest` 必须全绿 |

## 环境

- 项目根:`/data/wyc/for_docker/simspace`;容器内:`/opt/simspace/{viewer,prompts,docs}`(后两者热挂载);
- ⚠ **内核已删除**(旧实现随重做清空),容器里**没有可跑的仿真服务**;
  下一轮设计若需要可跑证据,需先有实现 —— 或用宿主机 python 直接跑脚本;
- 查外部资料:宿主机有代理(经 clash)—— 容器内用 `http://host.docker.internal:17890`;优先 GitHub API / arXiv API / 官方文档。
