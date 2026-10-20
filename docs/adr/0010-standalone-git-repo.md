# 0010. 工程独立成 git 仓库 + 分支/标签规约

- 状态:Accepted
- 日期:2026-10-20
- 相关:docs/README.md §3, docs/ROADMAP.md

## 背景
`/data/wyc/for_docker` 是宿主的**杂物仓库**(奖学金材料、代理脚本等),
`simspace/` 之前只是它下面一个未跟踪目录 —— 也就是说**这个工程没有自己的历史**,
任何一次改动都无法回溯,"是哪次改坏的"无从查证。这与 ADR-0007(基线)的动机是同一个:
**可追溯性**。

## 决策
- `simspace/` **独立成 git 仓库**(`main` 分支),不并入宿主杂物仓库。
- 分支:每个 session 一条 `session/<轨道>-<名字>`;`main` 永远保持"每个 session 都绿"。
- 提交:一个 session 一次提交,信息写清**改了什么 + 为什么**;禁止 force push / 改历史。
- 标签:每个 session 结束打里程碑 tag(`v0.1.0` = A0 …)。
- `.gitignore` 排除:`__pycache__/`、`artifacts/`、`workspace/`、`dl/*.deb` 等。
- 宿主仓库侧加一行 `/simspace/`,避免嵌套仓库被误加。

## 后果
- 有了真正的历史与可回滚点;基线快照与提交信息互为佐证。
- 代价:宿主仓库 `git status` 里不再直接看到 simspace 的内容(通过 `/simspace/` 忽略),
  跨仓库看 diff 要分别进两个仓库。
- 注意:目录属主与操作者不同时 git 会报 `dubious ownership`,
  需要 `git config --global --add safe.directory /data/wyc/for_docker/simspace`。

## 备选
- **继续放在宿主仓库**:能一眼看全,但会把工程历史和奖学金材料混在一起,
  且宿主仓库当前有大量未跟踪文件,极易误提交。
- **不用 git,只靠文件系统快照**:无法做 diff,无法回滚,不可接受。
