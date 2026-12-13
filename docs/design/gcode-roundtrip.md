# GCode 往返等价落地稿(轨道C · task-31)

> **状态**:已实现并通过机检(2026-11-30)。归属:[`multi-granularity-push.md`](./multi-granularity-push.md) §1 轨道C;G1 基础见 [`g1-gcode-export.md`](./g1-gcode-export.md)。
> **一句话**:GCode 不只是"能导出",而是**闭环等价的交换格式** —— 编译 → 内核运行 → 反向导出 → **再编译** ⇒ 两次运行的行为与判定记录逐字段等价(位置 ≤1 细分步 · 开光区间一致),且产物出处携带**内核签发值**(ADR-0053),消费方可独立验签。

## 1 · 实现与机检

| 件 | 路径 |
|---|---|
| 导出器(含 `--roundtrip` 往返对账模式) | [`kernel-rs/src/bin/gcode_export.rs`](../../kernel-rs/src/bin/gcode_export.rs)(v1.1) |
| 机检脚本(一条命令跑完整链) | [`apps/laser-engraver/tools/gcode-roundtrip-check.sh`](../../apps/laser-engraver/tools/gcode-roundtrip-check.sh) |
| 输入刀路夹具 | [`apps/laser-engraver/tools/fixtures/g1-square.gcode`](../../apps/laser-engraver/tools/fixtures/g1-square.gcode) |
| 验签工具 | [`kernel-rs/src/bin/kernel_verify.rs`](../../kernel-rs/src/bin/kernel_verify.rs)(ADR-0053 消费方验签路径) |
| 登记表 gcode 行 | `tools/registry/overlays/laser-engraver.json`(rationale/export_spec/verification)⇒ 生成 `artifacts/laser-engraver/projection-registry.json` |

## 2 · 方言定义(simspace le_v1 子集 · 输入与导出同一方言)

* 绝对坐标 mm;`G21` `G90`;`G0`/`G1` 每行一个**协同路点**(X/Y/Z/A 同时给;轴的行程比例 = mm/1000/travel,刀路按行程比例给,MODEL.md §0 C9);
* `M3 S<w>` / `M5`:逐路点区间的开/光观测;`M2` 结束;`;` 注释;
* 编译(`--compile`):把方言刀路写进**请求副本**的 `functions[gcode_motion].params.program`(空间定义文件一字不改),并给请求声明 `probes:["snapshots"]`(记录策略的一部分,反向导出的读集)。

## 3 · 往返等价口径

对两次运行(run1 = 初始编译;run2 = 反向导出后再编译):

1. **逐路径位置**:路点由 `prog_index` 递增事件 + `pos_target` 投影(§g1 稿);逐轴 × 逐路点比对,容差 = **该轴细分步** `q = lead/(steps_per_rev·microsteps)`;
2. **轨迹行为**:同一步号对齐的 `pos_target` 全程最大偏差 ≤ q;
3. **开光区间**:`beam_power > 0` 的连续步段列表逐段精确相等;
4. **判定记录**:四槽逐字段 —— 结构/字符串/布尔字段精确相等;数值字段 ≤ q 级容差(报告给实测最大偏差);依赖槽的读数窗口逐条比对。

实测(夹具 g1-square,4 路点 × 4 轴):逐路径 Run1/Run2 最大偏差 **0.0 m**(容差 2.5e-6 m)· 轨迹全程最大偏差 **0.0 m** · 开光区间一致 · 判定记录数值最大偏差 **0.0 m** ⇒ **PASS**(报告字段:`per_path_rows` 逐路径 input/output/误差/容差/pass + `laser_intervals` 开光区间对照 + `judgement_rows` 逐判定对照)。

## 4 · 出处链(ADR-0053 · 执行流程不可绕过)

* run 信封由内核签发 `kernel_issued`;导出 GCode 的 provenance **携带同一签发值** + `kernel_issued_status:"issued-by-kernel-run"`;
* 消费方验签路径:对信封跑 `kernel-verify <envelope.json>`(重算去签发值后的 canonical hash ⊕ 盐,与字段比对),再核对 GCode 头部携带的签发值与信封一致 ⇒ "确实出自那次内核运行";
* **无签发值 ⇒ 显式标记**:`kernel_issued:null` + `kernel_issued_status:"absent ⇒ 非内核运行产物"`,不得被当作某次运行的结果;
* 本轮修了 P12 链的一个真缺陷:信封快照块是预渲染 `Json::Raw`,落盘再解析后哈希形态变了 ⇒ 文件级验签必红。签发与验签现都在**归一形态**(`json::normalize`)上算(`kernel-rs/src/envelope.rs` 两处;`kernel_verify --selftest` 6/6 仍绿)。

## 5 · 登记表逐成员行(gcode 目标)

* 运动链 `axis_x/y/z/a + head`:**yes** · mode=`toolpath` · source=`le.gcode_motion`(行为)× 运动程序 · verification 引往返等价实测数(§3 的数字);
* 其余成员(frame/bench/camera/projector/cal_target/workpiece):**no** · code=`represented-by-other-member`,证据写明"该成员几何不进入刀路,刀路由运动链给出";
* 机检:`gcode-roundtrip-check.sh` 的 C1 断言逐行核对(登记表重新生成后 `tools/registry/check_registry.sh` R1–R7 全绿)。

## 6 · 诚实边界(做不到的写在这里)

1. **`M3 S` 是开光区间观测均值,不是真开关控制量**:le_v1 没有"激光开/关"这个量 —— 光功率由属性(`laser_power·duty·derate`)连续决定,行为库里没有 M3/M5 可写的控制位。当前方言里 `M3/M5` 投影的是**观测结果**(区间内是否 `beam_power>0`),`S` 是区间均值;要真开关,先给行为库加控制量并声明读写集(独立改动,不在本轮)。
2. **往返等价不等于物理等价**:两次运行的机器误差(背隙/热漂等)各自独立出现,等价口径是**指令层**(路点 ≤ q、区间一致、判定同),不是逐字节状态重放;判定记录数值字段给的是 q 级容差而非"逐位相同"(夹具上实测 0.0,但口径按容差声明)。
3. **导出的是指令轨迹不是实际落点**:`pos_target` 进 GCode,`pos_act`(含闭环误差)不进 —— 机器误差不能冒充刀路。
4. **签发盐不是对抗密码学**(ADR-0053 原文):防"不经内核手写形似产物",不防逆向。
5. **A 轴按弧长**:方言里 A 用 mm 表达"参考半径处的弧长"(MODEL.md §0 C4),行程 = 2πR。

## 7 · 机检清单(全过,2026-11-30 实测)

`apps/laser-engraver/tools/gcode-roundtrip-check.sh`:A1 run1 验签 · A2 反向导出+逐路径对账 · A3 签发值进出处 · A4 无签发标记 · B1 run2 验签 · B2 往返等价 PASS · C1 登记表 gcode 逐成员行 · D1 `g1-gcode-check.sh` 全绿(含判定链不变)· D2 selfcheck 全绿。
