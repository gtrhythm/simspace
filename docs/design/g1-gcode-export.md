# G1 · 反向 GCode 导出器(F_gcode)—— 设计与验收记录

> **状态**:已实现并通过机检(2026-11-26)。归属:[`goal-orchestration.md`](./goal-orchestration.md) §3 的 G1 行。
> **一句话**:物理跑完之后,从 **Run 产物**把"当时在加工什么"投影回 GCode —— 投影只读、声明读集、产物带出处、机检验收。

## 1 · 实现位置

| 件 | 路径 | 说明 |
|---|---|---|
| 导出器 | [`kernel-rs/src/bin/gcode_export.rs`](../../kernel-rs/src/bin/gcode_export.rs) | 三种模式:`--compile`(输入 GCode → 请求副本)· `--envelope`(Run 产物 → 反向 GCode + 对账)· `--diff-records`(判定记录逐字段比对)· `--selftest` |
| 机检脚本 | [`apps/laser-engraver/tools/g1-gcode-check.sh`](../../apps/laser-engraver/tools/g1-gcode-check.sh) | 四条验收一条命令跑完 |
| 输入刀路 | [`apps/laser-engraver/tools/fixtures/g1-square.gcode`](../../apps/laser-engraver/tools/fixtures/g1-square.gcode) | 200×200 床面上的方形回线(绝对 mm;A 轴按弧长 mm) |

零第三方依赖(ADR-0040):只用 std + 内核的 `json` 与 `canonical`;内核语义零改动(只加 `src/bin/` 一个工具)。

## 2 · 声明读集(纪律 2)

| 来源 | 读 | 不读 |
|---|---|---|
| Run 产物(`--envelope`,内核 `--envelope` 输出的 `probes.snapshots`) | `pos_target@member:axis_*` · `prog_index@member:axis_*` · `beam_power@member:head` | 刀路真值(`params.program`、`functions[].params`)· 事件流其余部分 · 判定链 |
| 定义(`--definition`,产生这次 Run 的请求/空间文件) | 属性:`travel` `lead` `steps_per_rev` `microsteps`(轴)· `material` `thickness`(工件)· `laser_power` `duty`(头) | 属性以外的任何量 |

`provenance.hash` / `params_hash` 只作**出处引用**,不当数据读。

## 3 · 投影算法

* **路点重建**:`le.gcode_motion` 的契约是"到位 ⇒ `prog_index += 1`"(MODEL.md §2.1 ⑤),且到达步 `pos_target` 恰等于路点值 ⇒ **每次 `prog_index` 递增事件就是一次"到达路点"**,取该事件前一步的 `pos_target` ÷ `travel` = 行程比例。没有到达事件的路点(步数不够/程序没跑完)⇒ 结构化报错,不猜。
* **激光事件**:`beam_power > 0` 的步构成开光区间;le_v1 的光功率由属性(`laser_power·duty·derate`)决定,是**连续观测量**,不是 GCode 控制量 ⇒ 导出的 `M3 S<w>` 里 `S` 是区间观测均值,产物里注明这一点。
* **比例语义**:刀路按行程比例给(MODEL.md §0 C9)⇒ 导出与编译都过 `travel` 换算,换行程不用改刀路。

## 4 · GCode 方言(simspace le_v1 子集)

绝对坐标 mm、`G21` `G90`;`G0`/`G1` 每行一个**协同路点**(X/Y/Z/A 同时给);`M3 S<w>`/`M5` 逐路点区间;`M2` 结束。输入与导出**同一方言** ⇒ 对账是"同一种语言互读",不是格式猜测。

## 5 · 出处(纪律 3;口径 = kernel-rs/src/canonical.rs)

产物头部 `; provenance: {…}` 注释 + `; provenance_canonical_sha256: …`,含:定义哈希(引用 Run 的 `provenance.hash`)· 导出器 id + 版本 · 导出参数(容差口径、读集、逐轴 `travel`/`q`、工件属性)。canonical 哈希用内核的 `canonical_hash` 自算;机检脚本核对"产物里的定义哈希 == Run 信封里的定义哈希",并可用任何语言的 canonical 重实现重算复核(Python 逐字对应实现在 `kernel/canonical.py`)。

## 6 · 机检验收(四条全过,2026-11-26 实测)

命令:`apps/laser-engraver/tools/g1-gcode-check.sh`(先 `cargo build --release --manifest-path kernel-rs/Cargo.toml`)。

| # | 验收 | 结果 |
|---|---|---|
| ① | le_v1 真跑 GCode → 物理 → 反向导出 → 逐路径对账 | 4 路点 × 4 轴 = 16 条路径全过;**最大位置误差 7.82e-11 m**,容差 = 细分步 `q = 2.5e-6 m`(超差余量 ~4 个数量级) |
| ② | 导出产物带 canonical 出处 | 定义哈希与 Run 信封一致;导出器版本 `1.0`;canonical 自哈希在册且可重算(独立重算比对一致) |
| ③ | `selfcheck.py` 全绿 | 通过(本设计稿不含被排除的词) |
| ④ | 判定记录与不导出时逐字段相同 | `--diff-records`:4 条判定记录 × 四槽逐字段相同(导出器是运行结束后的独立进程,判定链结构上不经过它 —— 纪律 1 的机检形态) |

对账报告样例(逐路径 JSON):`gcode_export --report` 产出,`per_path_rows` 每行 = `{axis, waypoint, input_mm, output_mm, error_m, tolerance_m, pass}`。

## 7 · 边界(诚实声明)

* 本导出器投影的是**指令轨迹**(`pos_target`)与**观测光功率**(`beam_power`);实际落点(`pos_act`,含闭环误差)在 Run 产物里有,但**不进** GCode —— 那是机器的输出不是刀路的输入,混进产物会把误差冒充成指令。
* le_v1 没有"激光开/关"这个控制量(功率由属性决定)⇒ `M3/M5` 投影的是功率区间的**观测结果**;要真开关,得先给行为库加控制量(那是另一个 goal 的事)。
* A 轴行程是 `2πR`(弧长,m),方言里用 mm 表达弧长位置,与 MODEL.md §0 C4 一致。
