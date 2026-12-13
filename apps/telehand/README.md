# TeleHand —— 穿戴式遥操作机械手（simspace 应用）

> **一句话**：把手指的屈曲变成远端机械手的动作 ——
> **穿戴端（纯机械 + 电助力）→ 1 m 可弯折机械传动臂 → 远端多指机械手（增力 / 微操 / 助力电机 / 记录 / 摄像头）**。
> 全过程在 **SimSpace** 里跑：力学预算由外部算式给出，**内核负责判定与出证**。

---

## 0. 三句话结论（**先看这个**）

1. **"弯折后结构还是一样"有确切答案**：指令保真度判据 **F1 在 ≤ 13.1°/节 成立；17.5°/节 起不成立**（35°/节 时 16.25°）⇒
   机械能弯 35°/节，**可用范围要用软件标定限定**。
2. **沿程摩擦损耗超标**：名义 μ=0.18、β=150° ⇒ **37.6% > 25% 判据 ⇒ 不成立** ⇒ 需要惰性涂层 / 减包角 / 加大滑轮（见决策表 D15）。
3. **助力"只加力不夺权"**：单向超越离合 ⇒ 异向传递力矩 **0**（反号用例已钉死）⇒ 助力增益 **3.78×**。

---

## 1. 怎么跑

```bash
cd /opt/simspace/apps/telehand

bash run/run.sh build    # 参数真源 → 空间定义 + 6 个变体
bash run/run.sh budget   # 力学预算 + 判据三态 + 弯折角-误差曲线
bash run/run.sh run      # 内核实跑：每变体 × 每判据 ⇒ 四槽判定记录
bash run/run.sh all      # 三件事连跑

bash tools/check_telehand.sh          # 项目级机检（C1–C6 + 装配级清单）
python3 tools/gen_cad.py --check      # CAD 自证（STL/DXF/干涉/与 params 一致）
python3 tools/gen_video.py            # 重生成 340 s 长视频
```

---

## 2. 目录

```
apps/telehand/
├── ARCHITECTURE.md          ★ 架构契约（唯一接口；数值在 params.json）
├── PLAN.md                  ★ 里程碑看板 + 写入面分工 + 风险 + 诚实缺口
├── MODEL.md                 ★ 模型契约（成员/量/行为/判据/变体）
├── assembly-checks.json     ★ 装配级核对清单（35 条 · 没到装配级就继续深化）
├── catalog/params.json      ★ 参数唯一真源（含 provenance 证据级 A/B/C/待）
├── catalog/parts-*.json       外购件目录（机械/电机/电子）
├── catalog/visual-map.json    ★ 视觉映射表（成员↔装配件，role 五类；尺寸继承空间 geom_*）
├── docs/
│   ├── decision-table.md          ★ 决策表（20 条决策 + 被否方案 + 3 条待拍板）
│   ├── force-and-tolerance-budget.md ★ 力学预算与结论
│   ├── mechanism-design.md        机构方案
│   ├── electrical-and-control.md  电气与保护
│   ├── control-law.md              ★ 控制律(四层/弯折角修正/两级限矩/状态机)
│   ├── procurement-completeness.md ★ 采购完备化(第二来源/成本区间/专利留痕/备件)
│   ├── cost-model.md           ★ 成本模型(采购/真实消耗/工时工装/批量/降本杠杆)
│   ├── real-world-mapping.md      ★ 真实量 ↔ 框架量（证据级）
│   ├── layout-and-fixture.md      布局施工图
│   ├── manufacturing-plan.md      制造与校准计划
│   ├── procurement.md / bom.csv   可采购清单
│   └── video-plan.md              视频分镜表
├── space/telehand.json      空间定义（成员 77 · 函数 9 · 判据 7 · 对级属性 617；含成员 geom_* 几何属性与渲染向 camera 成员）
├── variants/A–F.json        六个工况变体
├── tools/{build_space,budget,gen_cad,gen_video}.py + check_telehand.sh
├── tools/cad_project/       ★ F_cad（Rust 制造级几何投影器：尺寸表/包围盒/装配对账 ⇒ artifacts/telehand/）
├── tools/p2-check.sh        ★ P2 投影化机检（出帧确定性 · visual_audit · 出处复算 · 项目级不破）
├── run/run.sh + run/out/    预算结果、内核实跑信封、判定记录
└── media/{stl,dxf,frames}/ + telehand-demo.mp4（340 s）
```

---

## 3. 与框架的关系（**这一段是本项目的另一半产出**）

| 产出 | 在哪 | 内容 |
|---|---|---|
| **`mech-v1` 行为库**（12 条） | `kernel-rs/src/fixtures.rs` · `conformance/fixtures.md` §11 | 转动副/传动比/腱/弹簧/超越离合/电机/指垫/弯折损耗 + 3 判据 + **`mech.freeze`（预算冻结通道）** |
| **库函数缺口台账** | `docs/design/library-gap-ledger.md` | 25 条真实需求逐条对账（✅15 🟡4 🔴6 ⚠1）· G1–G7 · F-1–F6 · 机制级 7 / 库条目级 5 |
| **库查询面 + 调用台账** | `kernel-rs --library list\|describe\|search\|manifest\|check\|usage` | 60 条描述面 + 按条目分账 ⇒ **"声明了却没用"可判定** |

> ★ **框架侧实测发现（6 条报错码级）**：
> `LAYER_CONFLICT`（同层**读读**也算相交 ⇒ 每个 scope 要专属角色量）·
> `EMPTY_WINDOW`（判据读属性 ⇒ 窗口无数据）· `NO_WRITER`（读成员变量 ⇒ 必须有写者）·
> `QUANTITY_NOT_OWNED`（同名对级变量必须落在不同成员）· `DUPLICATE_QUANTITY`（同名量不能既是变量又是属性）·
> `DUPLICATE_NAME`（函数 id 与成员 id 共用命名空间）。

---

## 4. 诚实边界（**先说在前面**）

| 边界 | 说明 |
|---|---|
| 本项目交付**设计与仿真**，不是已造实物 | 实物装配后的实测校核在装配清单里（35 条），**还没做** |
| 弓形余长模型（R_b=30 mm）是**工程估算** | 待实测（决定 F1 的弯折上限） |
| μ=0.18 是手册区间值 | 待实测（决定 F3 是否达标） |
| 框架当前**只能表达常数输入** | `mech.freeze` 表达的是**分档静态工况** ⇒ "助力连续反向时全程超越"这类**动态**性质今天证不了（缺口 M1） |
| 视频是**设计说明动画**，不是实拍 | 画面里每个数字都标了来源；末幕四栏标注（公式级 / 现场推算 / 待实测 / 未做） |
| 控制律未写 | 只写了供电/接线/保护/标定（见电气文档 §7） |

---

## 5. 相关文档

| 文档 | 说明 |
|---|---|
| **投影化落地稿** | [`docs/design/p2-tele-projection.md`](../../docs/design/p2-tele-projection.md) · F_render/F_cad/task-7 交付、修因记录、缺口 G-tele-1..4、四纪律自查 |

- 架构契约：[`ARCHITECTURE.md`](./ARCHITECTURE.md) · 看板：[`PLAN.md`](./PLAN.md)
- 第二条长线（实验室数字孪生）：[`docs/design/lab-digital-twin.md`](../../docs/design/lab-digital-twin.md)
- 框架总纲：[`docs/WALKTHROUGH.md`](../../docs/WALKTHROUGH.md) · [`docs/USAGE.md`](../../docs/USAGE.md)
