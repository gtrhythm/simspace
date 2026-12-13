# 咖啡机开关执行器 · 传动方案拍板材料（2026-12-01）

> **决策点**：布局稿默认的 **K（步进 + HTD-5M 2:1 同步带 + T8×2 丝杠）不达标**，需改选型。
> 本材料给出三个候选的**实测数据**、**要改什么**、**影响面**，供一次拍板。
> 数据来源：`apps/coffee-switch-actuator/run/out/results.json`（app 自带外部算式 `tools/budget.py`）+ 变体 `variants/*.json`。
> **诚实边界**：判据与模型来自 app 的外部算式（**不是**内核仿真）⇒ 数值随模型假设变化；**真实实物的回位时间受摩擦/温度/批次影响，本材料不含实测**。

---

## 1 · 判据（app 自带 10 条）

`flip_ok`（开关翻到位）· `stroke_ok`（行程 ≥ 需求 27 mm）· `cap_safe`（出力 ≤ 0.6×断裂力）· `force_margin_ok`（最坏脱扣阻力下仍有余量）· **`action_time_ok`（一次动作 ≤ 1.5 s）** · `reset_clean`（复位残余力 ≈ 0）· `paint_ok`（胶垫压强 ≤ 漆面上限）· `grip_ok`（夹持摩擦 ≥ 机构反力）· `no_stall`（不堵转）· `i_limit_ok`。

## 2 · 候选实测（同一负载 n20、同一需求行程 27 mm）

| 方案 | 机构 | 行程可用 | 空载速 | **动作时间** | 峰值力 | 力余量 | 堵转 | 10 条判据 |
|---|---|---|---|---|---|---|---|---|
| **J-belt-stepper40t-slide**（**推荐**） | 皮带 + 40t 步进 | 30 mm | 133.3 mm/s | **0.48 s** | 3.50 N | 1.71 | 否 | **全过** |
| A-belt-n20-slide | 皮带 + n20 滑台 | 30 mm | 106.8 mm/s | 0.69 s | 3.49 N | 1.71 | 否 | **全过** |
| F-servo-rack-slide | 舵机 + 齿条 | 30 mm | 62.8 mm/s | 0.99 s | 3.50 N | 1.71 | 否 | **全过** |
| ~~K-belt2to1-screw-stepper~~（布局稿默认） | 丝杠 T8×2 + 2:1 同步带 | 30 mm | 13.3 mm/s | 1.50 s(超时) | 1.89 N | 1.71 | **是** | **不成立** |
| K2-belt2to1-screw4-stepper（整改试验） | 丝杠 T8×4 + 2:1 同步带 | 30 mm | 26.7 mm/s | 2.74 s | 3.50 N | 1.71 | 否 | **动作时间仍超** |
| ~~E-crank-n20-slide~~ | 曲柄 r8 | **13 mm** | 96.1 mm/s | 0.17 s | 1.50 N | 1.71 | **是** | **行程不足（预期出局）** |

## 3 · 为什么丝杠家族整体出局（不是"再调调参数"）

1. **K 的堵转是速度问题**：空载 13.3 mm/s ⇒ 到位 `27/13.3 = 2.02 s` > 到位超时 **1.5 s**；13.3 恰是丝杠直驱（26.7）的**一半** ⇒ 2:1 同步带把速度砍半。
2. **整改试验 K2**（保留 2:1，换 T8×4 导程翻倍）：**堵转消除**（到位 1.01 s、flip 成功）——**但总动作时间仍 2.74 s**。
3. ⇒ 瓶颈**不在驱动速度，而在固定回位相位**（`phase == "return"` 的弹簧回位，`omega_return = 0.3 × omega_free`）：丝杠家族的回位慢 ⇒ **动作时间下不来**。
   ⇒ 要么改**回位机构**（弹簧刚度/回位助力，属设计变更），要么**不用丝杠**。

## 4 · 三个候选各自要改什么（改动清单）

| 候选 | 机械改动 | 电气/控制改动 | 供应链影响 |
|---|---|---|---|
| **J（推荐）** | 传动改 **40t 步进 + 同步带**（去掉丝杠与 2:1 减速） | 步进细分/电流参数按 40t 调整 | 步进电机换 40t；去掉 T8 丝杠、去掉 2:1 同步带（**件更少**） |
| A | 传动改 **n20 滑台**（与现布局差别最小） | 保留 n20 | 保留 n20，去掉丝杠 |
| F | 传动改 **舵机 + 齿条** | 舵机 PWM/行程限位 | 加舵机与齿条；去掉丝杠 |

**三者的共同点**：都**去掉 T8 丝杠**（⇒ 螺母座/联轴器/丝杠支撑件不再需要 ⇒ BOM 减件）；都保留行程 30 mm（>27 mm 需求 3 mm 余量）。

## 5 · 影响面（改选型会动到哪些产物）

| 产物 | 受影响项 |
|---|---|
| 制造包（`manufacturing/`） | 传动件（电机/滑台/齿条/带/轮）逐件的**几何、材料、工艺、公差**要按新选型重出；工艺卡的工序与检验项同步 |
| BOM | 电机型号与规格页；删除丝杠/联轴器/螺母座行（**若选 J 或 A**，z_screw/x_screw 及其螺母座**不再需要**） |
| 空间真源 | `drive` 成员的 `geom_size_*`、材质、以及运动行为 `motor_kind/rpm/lead/gear_ratio` 的变体参数 |
| 判据 | `action_time_ok` 的余量（J 3.1× · A 2.2× · F 1.5×） |
| 已登记的缺口 | `gaps.md` G9/G8 的"待拍板"⇒ 拍板后改写为"已定：<方案> + 依据" |

## 6 · 建议

**选 J（皮带 + 40t 步进）**：动作时间 0.48 s（对 1.5 s 判据余量 **3.1×**，四台里最优）、峰值力与余量与现布局一致、且**零件更少**（去掉丝杠与减速带）。
**次选 A**（改动最小）或 **F**（若更看重低噪声/免同步带维护）。

拍板后我会做：改变体 → 重跑 `run.sh budget` 验证 10 条判据 → 同步制造包/BOM/工艺卡/登记表 → 在 `gaps.md` 记录"已定 + 依据"。

---

## 附 · 未纳入候选的原因

- **提高步进电机转速**（200 → 300 rpm）也能救 K 的到位时间，但**救不了回位相位**（动作时间仍 2.7 s）⇒ 已被 K2 的证据排除。
- **放宽 `action_time_ok` 阈值**（1.5 → 3 s）等于改判据而不是改设计 ⇒ 属"用看起来对代替算出来对"，不采纳。

---

## 7 · 执行差分表（拍板后照此改，一步到位）

### 7.1 变体参数差（实测自 `variants/*.json`）

| 参数（`@member:drive`） | K（默认·不达标） | A（n20 皮带） | **J（40t 皮带·推荐）** | F（舵机齿条） |
|---|---|---|---|---|
| `mech` | screw | belt | **belt** | rack |
| `motor_kind` | stepper | dc | **stepper** | servo |
| `gear_ratio` | 2.0 | 30.0 | **1.0** | 1.0 |
| `lead` | 0.004 | — | — | — |
| `rpm_free` | 200 | 200 | **100** | 60 |
| `tau_stall_out` | 0.62 | 0.55 | **0.363** | 0.4 |
| `eta_gear` | 0.85 | — | **0.95** | 0.85 |
| `eta_mech` | 0.4 | — | **0.75** | — |
| `i_stall` / `i_free` | 1.7 / 0.05 | 1.2 / 0.12 | **1.7 / 0.05** | 0.8 / 0.05 |
| `stroke` / `spring_k` / `preload` | 0.03 / 4000 / 1.5 | 同 | 同 | 同 |

### 7.2 BOM 增减（**全部用目录里已有的件**，不编型号）

| 方案 | 新增（目录 id） | 移除 | 说明 |
|---|---|---|---|
| **J** | `pulley-htd5m-16t`（**16 齿 · r_p=12.73 mm · 80 mm/转**）· `belt-htd5m-5mm-steel-core` · `pololu-stepper-nema17-42x38`（或 nema11）· `drv8825`（1/32 微步）或 `tmc2209-breakout-adafruit-6121` | `leadscrew-t8x2` · `nut-t8-antibacklash` · `support-bk15`（丝杠固定座） | 去掉丝杠组 ⇒ **BOM 减 3 行**。★ **带轮必须是 `pulley-htd5m-16t`,不是 `pulley-htd5m-40t`**（见下方更正） |
| **A** | `cn-n20-gearmotor-12v-100to1`（或 `pololu-20d-12v-cb-100to1`）· `pulley-gt2-16t`/`gt2-20t` + `belt-gt2-6mm`（30:1 ⇒ 需 16t+? 组合，**需按 30:1 核对轮齿比**）· `drv8871` 或 `bts7960-module` | 同上丝杠组 | ⚠ 30:1 的**轮齿组合需核对**（目录有 16t/20t/40t 几种） |
| **F** | `feetech-ft-5425-c001`（180° 25kg·cm）或 `feetech-sm-2912-c001`（12kg·cm 总线）· `rack-m1`（模数 1 齿条）· `spur-gear-m1-z20`（模数 1 / 20 齿） | 同上丝杠组 | **现有设计已用 `ball-stud-m6` 球头销** ⇒ F 改动最小 |

> **★ 更正（2026-12-01 交付演练查实）**：本表原把 J 的带轮写成 `pulley-htd5m-40t`，**是错的**。
> J 的模型参数是 `pulley_r = 0.01273 m`（⇒ 节圆半径 12.73 mm ⇒ **80 mm/转**，与 J 的 `_note`「80 mm/rev」一致）。
> 按节距算：`pitch_d = z·p/π`
> · HTD-5M **40T**（p=5）：Ø63.66 ⇒ r_p=**31.83** mm ⇒ **200 mm/转** ⇒ 与模型不符；
>   且目录条目自己的 note 已写明「**r_p=31.83 太大**，每安培只有 3.05 N，拨不动 7 N 脱扣阻力，**本项目不要用 40T**；力窗口要求 r_p ∈ [10.6, 13.8] mm」。
> · HTD-5M **16T**（p=5）：Ø25.46 ⇒ r_p=**12.73** mm ⇒ **80 mm/转** ⇒ **与模型逐位一致**，
>   目录条目 note：「★ r_p=12.73 mm ⇒ 落在力窗口要求的 r_p ∈ [10.6, 13.8] 内」（**力窗口正解**）。
> · GT2-40T（p=2）：Ø25.46 ⇒ r_p=12.73 ⇒ 80 mm/转 ⇒ 与 HTD-5M-16T **等效**（但目录里**没有** GT2-40T 条目）。
> ⇒ **J 的正确件 = `pulley-htd5m-16t` + `belt-htd5m-5mm-steel-core`**（目录里全有、节距自洽 ⇒ 选型确实便宜）；
> ⚠ 但 **模型 `_note` 写「GT2-40T」、目录实现是「HTD-5M-16T」** ⇒ 拍板时必须**二选一并统一口径**
> （改 note 写 HTD-5M-16T，或给目录补 GT2-40T 条目），否则"模型说的那台机器"≠"买回来的那台"。

### 7.3 真源改动清单（拍板后要动的文件）

| # | 文件 | 改什么 |
|---|---|---|
| 1 | `apps/coffee-switch-actuator/variants/<新方案>.json` | 按 7.1 复制/改字段（**从现有变体复制**，不手写） |
| 2 | `apps/coffee-switch-actuator/variants/index.json` | 加一行方案说明（人读） |
| 3 | `apps/coffee-switch-actuator/catalog/parts-*.json` | 按 7.2 增删 BOM 行（**带出处与规格**，外购件带厂商页） |
| 4 | `apps/coffee-switch-actuator/space/cs-actuator.json` | `drive` 成员的 `geom_size_*`（若机械尺寸变）与材质 |
| 5 | `apps/coffee-switch-actuator/manufacturing/` | 制造包/BOM/工艺卡随 ③④ 重生成（`gen_manufacturing_package.py` + `gen_mesh_parts.py`） |
| 6 | `apps/coffee-switch-actuator/manufacturing/gaps.md` | G8/G9 改为"已定：<方案> + 依据 + 实测数" |

### 7.4 验证步骤（每步都有机检）

```bash
# ① 判据：变体跑一遍，10 条判据必须全成立
cd apps/coffee-switch-actuator && python3 tools/budget.py
# ② 几何与资产：重生成 + 机检
python3 tools/gen_mesh_parts.py --app apps/coffee-switch-actuator
bash tools/check_asset_layer.sh
# ③ 制造包/工艺卡/BOM 同步
python3 tools/gen_manufacturing_package.py coffee-switch-actuator
bash tools/check_manufacturing_parts.sh
bash tools/process-cards/check_process_cards.sh
# ④ 装配与层级：重算装配/顺序/爆炸图
bash tools/validate/m5-check.sh
# ⑤ 实物闭环：制造包 ↔ 仿真 同源 + 判据通过
python3 tools/validate/check_physical_closure.py
# ⑥ 登记表与全局
bash tools/registry/check_registry.sh && python3 docs/design/selfcheck.py
```

### 7.5 回滚

旧变体与旧 BOM 行**全部保留在册** ⇒ 若新方案实测不达标，把 `variants/index.json` 的默认指回旧变体并重跑 ① 即可（**不删历史**）。

### 7.6 预期判据变化（拍板后的验收目标）

| 方案 | 动作时间（≤1.5s） | 峰值力（≤0.6×断裂力） | 力余量 | 堵转 | 10 条判据 |
|---|---|---|---|---|---|
| J | **0.48 s** | 3.50 N | 1.71 | 否 | 全过 |
| A | 0.69 s | 3.49 N | 1.71 | 否 | 全过 |
| F | 0.99 s | 3.50 N | 1.71 | 否 | 全过 |

---

## 8 · 机检化的选型（2026-12-02 · 交付演练之后新增）

> 上一版 §7 的差分表是**人写的**；现在选型这件事有**工具 + 机检**了。
> 目的：让"拍板"这一步变成**可复核的**——拍完板，机器会替你守住"造的那台必须过判据"。

### 8.1 三个工具（都在 `tools/package/`）

| 工具 | 干什么 | 关键纪律 |
|---|---|---|
| `select_variant.py list/diff/set` | 列出各变体**从产物读**的判据结论；`diff` 出**执行差分表**（空间属性改动 / 判据 / 采购影响 / 资产几何影响 / 要重跑的链）；`set` **记录**所选变体 | 决策是**人的** ⇒ `set` 必须显式 `--decided-by`；本工具**不改**空间定义与资产层（变体是装载期覆盖，烤进空间会污染其它变体的计算基准） |
| `derive_variant_parts.py` | **按模型自己的数字**推出这台要哪些件（带轮按节圆半径 · 带按节距 · 丝杠按导程 · 电机按 `motor_kind`）⇒ 写进 `catalog/variant_usage.json` 的 `suggested` | 数字推导**只写建议**，`part_ids` 仍为空 ⇒ **人工确认才算数**；推不出就如实说推不出 |
| `tools/validate/check_selected_variant.py` | **C5 机检**：所选变体必须在变体表里 · 必须有判据产物 · **判据逐条必须成立** | **未记录所选变体不算红**（待人拍板）但**必须显示**；附**负向测试**（选 K ⇒ 必红） |

### 8.2 十二个变体的判据现状（**从 `run/out/results.json` 读**，不是抄的）

| 变体 | 判据 10 条 | 可选？ |
|---|---|---|
| `A-belt-n20-slide` · `B-rack-n20-slide` · `F-servo-rack-slide` · `H-belt-n20-misfit-max` · `I-belt-n20-off` · **`J-belt-stepper40t-slide`** | **全过** | ✅ 可选 |
| `C-screw-stepper-slide` | 1 条不成立 | ❌ |
| `D-screw-n20-slide` | 2 条不成立 | ❌ |
| `E-crank-n20-slide` | 3 条不成立 | ❌ |
| `G-belt-n20-nolift` | 1 条不成立 | ❌ |
| `K-belt2to1-screw-stepper` | 3 条不成立 | ❌ |
| `K2-belt2to1-screw4-stepper` | 1 条不成立 | ❌ |

⇒ **可选集 = 6 个**（A/B/F/H/I/J），其中 H = A + 最大安装误差、I = A 的反向 ⇒ **真正不同的机器只有 A / B / F / J 四种**。
⇒ 拍板只需在这四种里选一种（J 的动作时间余量最好：A 2.2× · J 3.1×）。

### 8.3 按数字推出的件（`derive_variant_parts.py`，**不是关键词猜**）

| 变体 | 推出的关键件 | 依据 |
|---|---|---|
| **A** | `pulley-gt2-16t`（r=5.09 mm）· `belt-gt2-6mm`（节距 2 mm）· N20 直流减速电机族 | 变体 `pulley_r=0.0051 m` ⇒ r=5.10 mm；带轮节距 2 mm ⇒ 同节距的带 |
| **J** | **`pulley-htd5m-16t`**（r=12.73 mm）· `belt-htd5m-5mm-steel-core`（节距 5 mm，钢芯）· `pololu-stepper-nema17-42x38` · 驱动板（`drv8825` 额定 1.50 A ⚠ < 电机堵转 1.70 A ⇒ 需按厂商热条件复核） | 变体 `pulley_r=0.01273 m` ⇒ r=12.73 mm（落在力窗口 [10.6,13.8]）；变体说明点名 NEMA17 |
| **B** | `rack-m1` + N20 减速电机族 | `mech=rack` |
| **F** | 舵机 + `rack-m1` | `mech=rack` + `motor_kind=servo` |

⇒ ★ **这解决了上一版的一个隐患**：关键词建议曾**漏掉 J 的带轮与带**（J 的说明写「GT2-40T」，而目录里实现是 HTD-5M-16T）⇒ 按数字推才推得出来。

### 8.3b 三个候选的**并排对比**（判据 + 件清单差异，`tools/package/variant_compare.py`）

| 变体 | 判据 | 动作时间 | 相对基准**新增** | 相对基准**移除** |
|---|---|---|---|---|
| `A-belt-n20-slide`（基准） | 10 条**全过** | 0.69 s | — | — |
| `F-servo-rack-slide` | 10 条**全过** | 0.99 s | `rack-m1` | GT2 同步带 · N20 减速机族（6 选 1）· GT2-16T 带轮 |
| **`J-belt-stepper40t-slide`** | 10 条**全过** | **0.48 s** | `pulley-htd5m-16t` · `belt-htd5m-5mm-steel-core` · MGN12H 导轨/滑块 + MR126 轴承（2 选 1 组）· 自制滑架 · NEMA17 步进族（4 选 1）· 驱动板（14 选 1） | GT2 同步带 · N20 减速机族（6 选 1）· GT2-16T 带轮 |

⇒ ★ **J = 换掉整套减速传动**：去掉 N20 蜗杆减速机族与 GT2 同步带/16T 带轮，换成
NEMA17 步进 + HTD-5M-16T 带轮 + HTD-5M 钢芯带 + MGN12H 导轨组 + 自制滑架 ⇒ **动作时间 0.69 → 0.48 s**，
**件更少**（不再有减速箱），但**多出驱动板与导轨组**。
⇒ ★ 表里的"选 1"是**目录里的候选族**（驱动板 14 种、NEMA17 4 种、N20 6 种）⇒ 具体型号仍需人按交期/价格挑。

### 8.4 拍板后要做的事（一条命令 + 人工确认）

```bash
# ① 记录所选变体（决策是人做的 ⇒ 必须显式署名）
python3 tools/package/select_variant.py set --app coffee-switch-actuator \
        --variant J-belt-stepper40t-slide --decided-by "用户" --basis "动作时间 0.48 s(余量 3.1×)"

# ② 机检：造的那台判据必须全过（不记录 ⇒ 显示"待拍板"但不红）
python3 tools/validate/check_selected_variant.py

# ③ 变体→件归属：数字推导写建议,人工把 part_ids 填成真要的件
python3 tools/package/derive_variant_parts.py --app coffee-switch-actuator \
        --variant J-belt-stepper40t-slide --apply
```

### 8.5 诚实边界（本轮新增）

1. **laser 的目录条目没有 `key_specs`** ⇒ 按数字推导不出件（要补规格才能推导）⇒ laser 的变体归属只能人工。
2. **lab-thermal 没有目录 parts 文件**（件直接写在 `manufacturing/package.json` 里）⇒ 变体归属与按类补录两条路都对 lab 无效（lab 的 15 个件要人逐件填）。
3. **传动形态引起的资产几何差异**（N20 ↔ NEMA17、16T ↔ 40T 带轮）**不在变体标签里** ⇒ 选完变体后，`visual-map.json` 里 `drive_motor` / `drive_pulley` / `belt_loop` 三个资产的尺寸要**人工重新声明并重生成**（咖啡机的 visual-map 已把这条登记为"未覆盖"）。
4. **空间定义仍是机器族模板**（不是"某一台"）⇒ 判据按变体算（`tools/budget.py` 逐变体出结果），但**空间文件本身不随选型改**（烤进去会污染其它变体的计算基准）⇒ 这是**有意为之**，不是漏做。
