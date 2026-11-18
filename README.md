# SimSpace — 面向 Agent 的多保真仿真运行时

> **当前状态(2026-10-21)**:本仓库正处于**重构中**——
> 文档体系已收敛为**需求 + 案例**两份真源;上一轮的**实现**与**设计**已全部入 git 并归档,等待确认后删除;
> **下一轮设计讨论**将以需求与案例为输入重新推演。

## 这个系统要做什么(需求)

Agent 写模型 → 系统判定 → 返回**带证据的结论** → Agent 据此迭代。

核心要求(完整版见 [`docs/REQUIREMENTS.md`](docs/REQUIREMENTS.md)):

| # | 要求 |
|---|---|
| R1 | 交付物是一次**可复核的判定结论**,不是一次仿真 |
| R2 | 使用者是 Agent:系统对写下来的判据求值并给证据,不猜意图 |
| R3 | 表达力不设上限;表达力与可信度是两件事,不能互相冒充 |
| R4 | 信任是**分级的量**:每条结论都要能回答"信到哪一档 / 哪些没查 / 出自哪次运行" |
| R5 | 系统不替用户决定物理问题;只摆出可行候选、代价与适用范围 |
| R6 | 性能是一等约束:决定性能的是**调用粒度 + 编译资格**,不是语言名字 |
| R7 | 失败必须有界:结构化错误 + 见证点;"跑不完"与"跑完没通过"必须可区分 |

## 验收靠案例

[`docs/CASES.md`](docs/CASES.md):**43 条主案例**(规模生成 / 行为本构 / 耦合多物理 / 时间事件 / 判定 / 失败边界 / 证据复核 / Agent 交互 / 五个补充方向)
+ **27 条辅案例** + **9 条缺陷探针** + **5 条体检指标**。
每个案例必须产出四行:①机制 ②证据形态 ③裁决(原样通过 / 改设计后通过 / 明确不支持)④暴露的薄弱处。

## 目录

```
simspace/
├── docs/
│   ├── REQUIREMENTS.md   ← 需求(真源)
│   ├── CASES.md          ← 案例(真源)
│   ├── ROADMAP.md        ← 状态看板
│   ├── verification/     ← 案例的可跑证据
│   └── archive/          ← 上一轮的设计(全部归档,可删)
├── prompts/
│   ├── design/           ← 唯一的活提示词:设计讨论
│   └── archive/          ← 已消费的工作提示词
├── viewer/                     ← 容器前端资产(保留)
├── Dockerfile · manage.sh · start-*.sh
└── docs/adr/ → 见 docs/archive/design-2026-10/adr/
```

## 容器(保留,可用)

```bash
cd $PROJECT_ROOT/projects/simspace
./manage.sh build && ./manage.sh up && ./manage.sh status
./manage.sh logs
```

> ⚠ **仿真 API(8900)暂未启用**:`supervisord` 里的 `simspace-api` 程序已关掉
> (`autostart=false`)。桌面 / noVNC / RustDesk / SSH 不受影响(**已重建验证**:
> 全部 RUNNING,noVNC 6080 HTTP 200)。
> 运行时重做完成后:在 `supervisord-simspace.conf` 里把 `autostart` 改回 `true`。

### 当前容器形态

| 项 | 状态 |
|---|---|
| 挂载 | `docs/`、`prompts/`、`viewer/` → `/opt/simspace/*`;`simspace_runtime/` → `/workspace` |
| `/opt/simspace/examples` | 空占位目录(旧实现已删) |
| `/opt/simspace/{kernel-rs,conformance}` | **Rust 内核** + **验收套件**(用例 · 快照)—— 热挂载,容器里现场 `cargo build --release` 就能跑 |
| 服务 | novnc / rustdesk / x11vnc / xfce / xvfb / sshd / kiosk = RUNNING;**simspace-api = STOPPED(设计如此)** |
| 访问 | noVNC `http://<host>:6090/vnc.html` · SSH `ssh -p 22240 root@<host>` · RustDesk ID 见 `simspace_runtime/scratch/rustdesk_id.txt` |

## 下一轮:设计讨论

| | |
|---|---|
| 提示词 | [`prompts/archive/turing-complete-design.md`](prompts/archive/turing-complete-design.md)(已归档:旧框架的提示词,**已作废** —— ADR-0033 被 0034 取代) |
| 输入 | `docs/REQUIREMENTS.md` + `docs/CASES.md`(**不读 `docs/archive/`**) |
| 过程 | P0 需求对齐 → P1 设计 → **P2 逐条压 43 条主案例** → P3 扩展 → P4 收口 |
| 输出 | `docs/design/`(草图 + 决策表 + 案例矩阵 + 术语表)+ 一条新 ADR |

## 规约

- **需求与案例是唯一真源**;归档件不参与推演;
- **ADR 正文不可变**:推翻靠新 ADR + 旧的改 `Superseded by NNNN`;
- **分支 + tag**,不改历史,不 force push;
- 每 session 结束:更新 `docs/ROADMAP.md`、链接 0 断链、`selftest` 全绿(若内核还在)。
