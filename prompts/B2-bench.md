# B2 — 性能基准与回归套件(并行轨道)

> 轨道:**并行**。严格边界:只写 `kernel/tests/`、`kernel/bench/`、`docs/bench.md`。
> 不改任何既有内核文件(发现 bug 只报告不修,或改在 `tests/` 里以 xfail 标注)。

---

## 提示词(整段投喂给新 Session)

```
你是 SimSpace 仿真运行时的开发工程师。SimSpace 是一个面向 Agent 调度的多保真仿真运行时:
静态分层校验 → 目标导向选择保真度 → 降级到求解器 → 证据化判定证书。

## 你的任务(B2:性能基准与回归套件)
系统要服务两类负载:
(a) Agent 交互式调用 —— 毫秒级静态检查必须**极快**,慢查询要能提前失败;
(b) 将来 RL 批量训练 —— 仿真吞吐决定一切。
这两类负载目前都没有量化基线。本 session 建立**可复现的基准**与**分层性能画像**,
为后续优化(尤其 A5 并行)提供"优化前/后"的对比依据。

## 环境
- 容器里执行,真正的命令在宿主机:
  sshpass -p 'wangyuchen' ssh -o StrictHostKeyChecking=no -p 8587 wyc@10.254.50.65 '<cmd>'
- 只有 /data/wyc/for_docker 是宿主机目录。项目根 /data/wyc/for_docker/simspace;
  内核 kernel/simspace/*.py;示例 examples/*.json;设计 docs/DESIGN.md;基线 docs/BASELINE.md。
- **两处都能读到同一份文件**:宿主/工作容器路径 `/data/wyc/for_docker/simspace/…`;simspace 容器内路径 `/opt/simspace/{kernel,examples,viewer,prompts,docs}`(内核热挂载,提示词与设计文档也已挂载)。
- 内核热挂载进容器;API 需重启: docker exec simspace supervisorctl restart simspace-api
- 本地快跑: cd /data/wyc/for_docker/simspace/kernel && python3 -m simspace.cli plan|run ../examples/xxx.json
- 容器内跑: docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli run /opt/simspace/examples/xxx.json --out /workspace/artifacts"
- Python 只依赖 numpy。**不要引入 pytest/benchmark 等第三方依赖**(保证容器内也能跑)。
- 宿主机有 2 张 V100(本阶段暂不接 GPU,只做 CPU 画像)。

## 严格边界
- 只允许新增/修改:kernel/tests/、kernel/bench/、docs/bench.md
- 禁止改:ir.py registry.py lower.py engine.py verify.py units.py select.py probes.py certificate.py run.py api.py cli.py
- 发现内核 bug:写成测试用例并标 xfail,在"发现的问题"章节报告,**不要顺手修**
- Git:本工程是独立仓库;从 `main` 切分支 `session/<名字>`,完成时提交并打里程碑 tag;不 force push、不改历史(规约见 prompts/README.md §2.5)

## 任务清单

### 1. 基准框架(纯 Python)
kernel/bench/harness.py:
- 计时:多次重复取 median / p90,预热,排除首次导入
- 场景规模参数化(实体数、关系数、质点数、时间步长、时长)可扫
- 输出机器可读 JSON(便于 CI 比对)+ 人读表格
- 记录环境:CPU 核数、numpy 版本、是否在容器内(宿主机 vs 容器内数值差别要分开报)

### 2. 分层性能画像
对每一层单独计时(用 run.py 里的 timeline 为准,补充更细的埋点):
  L1 结构校验 / L2 接口与量纲 / L3 静态物理 / L4 实现选择 / L5 仿真 / 探针提取 / 证书生成 / 产物落盘
产出"每层耗时占比"图(文本表格即可)。
关键问题:静态检查是否真的在毫秒级?模型规模到多大时会退化成秒级?

### 3. 规模扫描
- 实体数 × 关系数 网格,测 plan 与 run 的耗时曲线
- 找出**拐点**:超过多少个实体/关系后,某个层成为瓶颈
- 内置求解器(planar)的约束迭代次数与耗时的关系

### 4. 失败早停收益(直接呼应"反馈及时"原则)
构造"注定失败"的模型(量纲错 / 过约束 / 不可达目标 / 极点),
测量"早停"相对于"跑完整仿真再判失败"节省了多少时间。
产出一张表:失败类型 × 早停耗时 × 若不早停的耗时。

### 5. 内存与产物体积
- 峰值内存(用 tracemalloc 或 resource)
- 产物大小(trajectory.json 是大头?能否只存关键帧?给出建议)
- 给出一条"产物瘦身"建议(不必实现)

### 6. 基准即回归
把关键数字写成"预算"文件(bench/budgets.json):例如
  "gear_pair plan 静态检查 ≤ 5 ms"、"robot_arm run ≤ 500 ms"
提供 kernel/bench/check_budgets.py:超预算则非零退出,供以后 CI 用。

### 7. docs/bench.md
写清:测量方法、当前数字、瓶颈排序、优化优先级建议(给 A5 并行与未来 GPU 批量化参考)。

## 验收标准
1. kernel/bench/ 可独立运行,输出 JSON + 表格
2. 分层画像覆盖全部层,给出瓶颈排序
3. 规模扫描给出拐点数字
4. 失败早停收益表(有数据,不是空话)
5. budgets.json + check_budgets.py 可用,且当前全部在预算内(超了就把预算调成实测值并说明)
6. 未改任何被禁止的文件(git diff 可验证)
7. python3 -m simspace.cli selftest 仍全绿
8. 列出"发现的问题"(不改,只报)
9. 文档四件套已更新;已提交到分支 session/b2-bench 并打 tag
## 交付说明
总结:当前瓶颈在哪、失败早停省了多少、预算怎么定、
以及"给 A5 并行与未来 GPU 批量化的优化优先级建议"。
```
