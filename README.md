# SimSpace — 面向 Agent 调度的多保真仿真运行时

容器化的仿真运行时:Agent 用自然语言描述需求 → 拆解成模型文档 + 谓词查询 →
调度器按问题选择保真度 → 降级到求解器 → 返回**带证据的判定证书** → Agent 据此迭代。

设计文档见 [`docs/DESIGN.md`](./docs/DESIGN.md)(含"为什么这么设计"与开源版图)。

---

## 1. 运行

推荐用管理脚本(宿主机执行):

```bash
cd /data/wyc/for_docker/simspace
./manage.sh build     # 构建镜像
./manage.sh up        # 启动/重建容器(自动建目录 + 建软链接)
./manage.sh status    # 查看状态与软链接
./manage.sh logs      # 看各服务日志
./manage.sh remap     # 容器重建后重新确认软链接
```

等价的手工命令:

```bash
docker build -t simspace:latest .

mkdir -p /data/wyc/for_docker/simspace_runtime/{artifacts,scratch}
ln -sfn simspace_runtime /data/wyc/for_docker/simspace_workspace

docker run -d --name simspace --restart unless-stopped \
  --add-host host.docker.internal:host-gateway \
  -p 22240:22 -p 5940:5900 -p 6090:6080 -p 8900:8900 -p 8888:8888 \
  -v /data/wyc/for_docker/simspace_runtime:/workspace \
  -v /data/wyc/for_docker/simspace/kernel:/opt/simspace/kernel \
  -v /data/wyc/for_docker/simspace/viewer:/opt/simspace/viewer \
  -v /data/wyc/for_docker/simspace/examples:/opt/simspace/examples \
  simspace:latest
```

### 工作目录映射(宿主机 ↔ 容器 ↔ 当前容器)

| 位置 | 内容 |
|---|---|
| 宿主机 `/data/wyc/for_docker/simspace_runtime/` | = simspace 容器的工作目录 `/workspace`(artifacts/、scratch/) |
| 宿主机 `/data/wyc/for_docker/simspace_workspace` | **软链接** → `simspace_runtime`,即"容器工作目录"的入口 |
| 当前容器 `/data/wyc/for_docker/simspace_workspace/` | 同一软链接,直接可读容器内产物 |
| 宿主机 `/data/wyc/for_docker/simspace/{kernel,viewer,examples}` | 源码,热挂载进容器对应路径,改完即生效(无需重建镜像) |

映射是**双向实时的**:容器里跑一次仿真,产物立刻出现在
`/data/wyc/for_docker/simspace_workspace/artifacts/<run_id>/`。

| 端口 | 用途 |
|---|---|
| 8900 | 仿真 API + 可视化界面 `http://<host>:8900/` |
| 6080 | noVNC(浏览器直接看桌面) `http://<host>:6080/vnc.html` |
| 5900 | 原生 VNC(任意 VNC 客户端) |
| 22240 | SSH(账号 root,密码见基础镜像) |
| 8888 | Jupyter |

桌面启动后会自动以 kiosk 打开可视化界面 —— **VNC/RustDesk 接入即可直接看到仿真**,不需要手动点。

## 2. RustDesk(可配置,不内置任何策略)

容器内已装好 RustDesk 1.5.0 及其依赖,Xvfb 显示 :0 就绪。**没有内置账号/密码/服务器**,
由你的控制平面通过环境变量下发:

| 环境变量 | 说明 |
|---|---|
| `SIMSPACE_RUSTDESK_SERVER` | 自建 ID 服务器,如 `hbbs.example.com:21116` |
| `SIMSPACE_RUSTDESK_RELAY` | 自建中继,如 `hbbs.example.com:21117` |
| `SIMSPACE_RUSTDESK_KEY` | 自建服务端公钥 |
| `SIMSPACE_RUSTDESK_PASSWORD` | 无人值守密码(留空则不设置) |
| `SIMSPACE_RUSTDESK_PROXY` | 出站代理,如 `http://host.docker.internal:17890` |

身份密钥持久化在 `/workspace/scratch/id_ed25519`(宿主机挂载目录),
控制平面可用以下命令取稳定 ID 并绑定:

```bash
docker exec simspace rustdesk --get-id
```

> 注:直接手改 `RustDesk2.toml` 会让 RustDesk 报 `Bad TOML data` 并丢弃配置,
> 密码请用 `rustdesk --password <pw>` 设置(脚本里已按此实现)。

## 3. API

```bash
# 能力清单(Agent 自描述:能写什么关系、每种关系有哪些实现/保真度)
curl -s http://<host>:8900/api/v1/schema | jq .

# 静态检查(毫秒~秒级返回,不跑仿真)
curl -s -X POST http://<host>:8900/api/v1/plan \
     -H 'Content-Type: application/json' \
     -d "{\"model\": $(cat examples/gear_jam.json)}" | jq .

# 运行
curl -s -X POST http://<host>:8900/api/v1/run \
     -H 'Content-Type: application/json' \
     -d "{\"model\": $(cat examples/gear_jam.json)}" | jq .certificates
```

| 端点 | 说明 |
|---|---|
| `GET /api/v1/schema` | 关系类型/实现/保真度阶梯清单 |
| `GET /api/v1/examples` · `/api/v1/examples/{name}` | 内置场景 |
| `POST /api/v1/plan` | L1/L2/L3 静态检查 + 实现选择(毫秒级) |
| `POST /api/v1/run` | 仿真 + 证书 + 产物 |
| `GET /api/v1/runs` · `/api/v1/runs/{id}` | 历史结果 |
| `GET /api/v1/runs/{id}/trajectory` · `/scene` | 轨迹 / 降级后的程序 |
| `GET /artifacts/{path}` | 产物(CSV 曲线 / SVG 帧 / 证书 JSON / 摘要 MD) |
| `GET /docs` | OpenAPI 文档 |

可视化界面额外支持 `?run=<场景名>` 直接加载并运行(便于演示与截图)。

## 4. 内置场景

| 场景 | 内容 | 演示的机制 |
|---|---|---|
| `gear_pair` | 外啮合齿轮副 | 传动比/卡死/转矩上限;齿数与比值自洽校验 |
| `gear_jam` | 齿轮卡死工况 | 带证据的失败诊断(见证时刻 + 归因 + 建议) |
| `robot_arm` | 平面二连杆机械臂 | **运动学档**:纯 IK 判可达性,亚毫秒 |
| `robot_arm_dynamic` | 同一机械臂 | **动力学档**:跟踪残差与力矩饱和(增益按链上等效惯量整定) |
| `robot_arm_dynamic_saturated` | 同一机械臂(默认增益) | **对照组**:增益标定不当 → 甩动发散 + 力矩触顶(预期失败基线) |
| `robot_pick_cloth` | 机器人抓布 | 混合引擎:刚体 + 质点布料 + 抓取约束 + 任务轨迹 |

命令行(容器内):

```bash
docker exec simspace bash -lc "cd /opt/simspace/kernel && \
  python -m simspace.cli run /workspace/examples/gear_jam.json --out /workspace/artifacts"
```

## 4.1 回归自测(A0 基线)

改内核后**先跑这个**,它会告诉你"是我改坏的"还是"本来就这样":

```bash
cd /data/wyc/for_docker/simspace/kernel
python3 -m simspace.cli selftest            # 全部 43 个用例,退出码 0 = 全过
python3 -m simspace.cli selftest --filter negative    # 只跑负例(22 个)
python3 -m simspace.cli selftest --list               # 列出全部用例

# 容器内(权威环境)
docker exec simspace bash -lc "cd /opt/simspace/kernel && python -m simspace.cli selftest"
```

- runner 是**纯标准库**实现(不引 pytest),用例在 `kernel/tests/`,基线快照在 `kernel/tests/baseline/*.json`。
- 场景基线、22 个负例(错误码 ↔ 层)、5 条工程结论、证书三要素、单位量纲都在里面。
- 场景的预期结果表、负例清单、已知"非 bug"结论与后续 session 的注意事项见 **[`docs/BASELINE.md`](./docs/BASELINE.md)**。

## 5. 目录

```
simspace/
├── prompts/                  第一组:给 Session 的提示词(执行任务用)
│   ├── README.md             依赖图 + 公共约定(环境/不变量/交付要求)
│   ├── A0-baseline.md … A5-parallel.md   串行主链
│   └── B1/B2/B3/C1/D1/FINAL…            并行轨道
├── docs/                     第二组:全局设计文档(唯一真源,持续累积)
│   ├── README.md             索引 + 累积规约 + Git 规约
│   ├── DESIGN.md             总体设计(为什么这么设计 + 工程结论)
│   ├── ARCHITECTURE_v1.md    v1 架构提案 + 缺口表(逐项标注已实现/差异)
│   ├── BASELINE.md           行为契约:场景预期结果 / 负例清单 / 已知缺口
│   ├── ROADMAP.md            状态看板(每 session 必更)
│   └── adr/                  架构决策记录(一条一篇,编号递增,不可变)
├── DESIGN.md / ARCHITECTURE_v1.md / BASELINE.md   → 指向 docs/ 的符号链接
├── Dockerfile
├── supervisord-simspace.conf
├── simspace-entrypoint.sh
├── start-kiosk.sh         桌面 kiosk:自动打开可视化界面
├── start-rustdesk.sh      RustDesk 客户端(参数透传,无内置策略)
├── kernel/simspace/       内核
│   ├── ir.py              模型文档(稳定契约)
│   ├── units.py           量纲/单位系统
│   ├── registry.py        关系类型 + 实现晶格
│   ├── verify.py          L1 结构 / L2 接口量纲 / L3 静态物理
│   ├── select.py          目标导向实现选择 + 动态性传播
│   ├── lower.py           降级到引擎程序
│   ├── engine.py          内置求解器(planar/pbd/mixed/kinematic)
│   ├── probes.py          可观测量、见证点与饱和(触顶)提取
│   ├── certificate.py     断言引擎 + 证书 + 归因
│   ├── run.py             plan/run 编排
│   ├── cli.py             命令行(含 selftest)
│   ├── api.py             HTTP 接口
│   └── tests/             `python -m simspace.tests.run_tests` 的桥接
├── kernel/tests/          回归用例(纯标准库 runner)
│   ├── run_tests.py       入口
│   ├── harness.py         断言与工具
│   ├── cases/             43 个用例
│   └── baseline/          6 份机器可读基线快照
├── viewer/                浏览器可视化(纯 Canvas)
└── examples/              6 个场景
```
