# lab-thermal —— 实验室热学/公用台（simspace 应用）

> **一句话**：一个实验台上摆 **4 台设备 + 加热源 + 冷却源 + 循环风扇 + 排风机 + 4 支温度传感器 + 配电**，
> 判据是 **局地温升上限 · 设备间互热裕度 · 功率余量 · 排风能力 · 传感器一致性**（外加风扇叶片受力上限）。
> ★ **零新增行为**：全部用库里已有的 `conf.*` 条目 ⇒ 它同时是对框架"库函数复用"的一次检验。
>
> **上游规格**：[`docs/design/lab-digital-twin.md`](../../docs/design/lab-digital-twin.md) §10.2
> **详细文档**：[`docs/lab-thermal.md`](docs/lab-thermal.md)

---

## 0. 三句话结论（**先看这个**，2026-11-24 实测）

1. **基准工况全绿**：A 变体 **17 条判定记录全部成立**（6 条判据 × 各自的作用对象），失败项 0。
2. **每个变体都能精准打掉一条判据**：降速风扇 ⇒ 温升超限 4 条；间距收紧 ⇒ 互热超限 3 条；
   排风停机 ⇒ 排风不成立 1 条；探头漂移 ⇒ 传感器不一致 1 条；换大功率设备 ⇒ 功率余量转负 1 条（连带排风也不够 1 条）。
3. **外部算式与内核逐条对得上**：36 次内核实跑、102 条记录，**与闭式算式不一致 0 条**（容差 1e-9）
   ⇒ "算式只做算术、内核只出证据"这条纪律**没有被破坏**。

---

## 1. 怎么跑

```bash
cd /opt/simspace/apps/lab-thermal

bash run/run.sh build    # 参数真源 → 空间定义 + 6 个变体
bash run/run.sh budget   # 外部算式：热预算 + 每条判据的期望值/期望结论
bash run/run.sh check    # 生成物与真源一致（逐字节）
bash run/run.sh run      # 内核实跑：每变体 × 每判据 ⇒ 四槽判定记录 + 与预算对照
bash run/run.sh all      # build + budget + run

bash tools/check_lab_thermal.sh            # 项目级机检（L1–L4）
python3 tools/library_usage.py             # 库复用取证（--library usage 四段合并）
```

> ⚠ 内核实跑需要内核：`cargo build --release --manifest-path kernel-rs/Cargo.toml`。

---

## 2. 目录

```
apps/lab-thermal/
├── catalog/params.json      ★ 参数唯一真源（含 provenance 证据级 A/B/C/待 + 出处）
├── space/lab-thermal.json   ★ 空间定义（成员 14 · 对 13 · 函数 8 · 判据 6 · 对级属性 70）
├── variants/A–F.json        六个工况变体（装载期属性覆盖）+ index.json
├── tools/
│   ├── build_space.py       ★ 生成器（真源 → 空间定义 + 变体）
│   ├── budget.py            ★ 外部算式（闭式）+ 变体表（唯一出处）+ 派生规则（唯一出处）
│   ├── library_usage.py     ★ 库复用取证（--library usage 四段合并）
│   └── check_lab_thermal.sh ★ 项目级机检
├── run/run.sh + run/out/    预算结果、内核实跑信封、判定记录、库台账
└── docs/lab-thermal.md      ★ 功能→设备→接口→判据映射 + depth 分层 + 诚实缺口
```

---

## 3. 判据一览

| 判据 | 判什么 | 作用对象 | 库条目 |
|---|---|---|---|
| `local_temp_rise_ok` | 局地温升上限(风道出口空气温升) | 4 条风道 | `conf.air_flow` + `conf.criterion` |
| `cross_heat_ok` | 设备间互热裕度 | 3 对邻座 | `conf.cross_heat` + `conf.criterion` |
| `power_headroom_ok` | 功率余量(含同时系数) | 1 条台面回路 | `conf.formula` + `conf.min_criterion` |
| `exhaust_margin_ok` | 排风能力(排风量 − 需求) | 1 条排风管路 | `conf.channel` + `conf.formula` + `conf.min_criterion` |
| `sensor_agreement_ok` | 传感器一致性(两支探头示值之差) | 4 对探头 | `conf.formula` + `conf.criterion` |
| `blade_load_ok` | 风扇叶片受力上限(附加) | 4 条风道 | `conf.fan_force` + `conf.criterion` |

---

## 4. 与框架的关系

- **零新增系统概念**：六类词汇 / 三动作 / 四槽 / 归属键两条**一字未动**；
  **零新增库条目**、**零内核改动**（`kernel-rs/` 未被本场景碰过）。
- **库复用有据**：`--library usage` 四段 ⇒ `declared_but_unused = []`、`called_but_undeclared = []`
  ⇒ 这个场景**确实在用库**，不是自己重写一遍（见 [`docs/lab-thermal.md`](docs/lab-thermal.md) §7）。
- **纪律照抄**：真源唯一 · 外部算式只做算术 · 每条结论配机检 · 诚实缺口不藏。

---

## 5. 状态

| 项 | 状态 |
|---|---|
| L1 实例表(真实房间) | ⬜ 模板已就位([`docs/lab/README.md`](../../docs/lab/README.md))，**待填** |
| L2 场景 1 落地(`lab.thermal-env.bench`) | 🟢 **已落地**（本目录） |
| depth 0/1/2 | 🟡 depth 0 ✅ / depth 1 部分 / depth 2 部分（**为什么停在这里**见文档 §5） |
| 参数证据 | 🟡 **全是占位/估计** ⇒ 结论只对"这套参数"成立（诚实缺口 ①） |
