# 标杆算例 S1–S6 · 丝杠(滚珠丝杠)进给精度 / 轴向反向间隙

> **一句话**:把 **THK 官方公布的 ISO 3408-3(JIS B 1192)精度等级表**与**螺母轴向间隙表**,
> 变成这台激光雕刻机 `screw` 变体的**真验收判据**,并把我们的误差模型逐项对拍上去。
>
> - 脚本:`tools/validate/benchmark_screw.py` · 计算层:`tools/screw_feed.py`
> - 报告产物:`artifacts/benchmark/screw.json`
> - 访问日期:**2026-12-04**(三个 URL 当天均 **HTTP 200**)

---

## 0. 为什么要做这件事

框架的能力主张不能靠"我觉得对"。丝杠/导程这一层过去只有**我们自己的数字**
(`pitch_err_ppm=100` / `backlash=5e-5 m` / `lead=8 mm/rev`),**没有任何外部锚点**,
于是"100 ppm 够不够好""50 µm 反向间隙算大算小"变成无口径的争论。

本算例做的事只有一件:**去权威那里取可核对的数字**,然后问两个问题:

1. 我们算出来的量,和权威公布的量差多少?
2. 把权威的限值当验收线,**这台机器哪条过、哪条不过、差多少?**

---

## 1. 「我们这一侧」的数据与口径(全部取自仓库真源,不编数)

| 量 | 值 | 来源 |
|---|---|---|
| 导程 L | **8 mm/rev**(T8×4,四头 × 2 mm 螺距) | `variants/screw.json` `lead@member:axis_*` = 0.008 m;`catalog/parts.json` → `leadscrew-t8-4start` |
| 步数 | 200 步/rev × 16 细分 = 3200 步/rev | `space/le-engraver.json` → `attrs.steps_per_rev` / `attrs.microsteps` |
| 运动分辨率 q | **2.5 µm/步** | q = L/(步数×细分数)(与内核 `le_v1.rs` 同式) |
| 行程 | X/Y **200 mm**,Z **100 mm**(A 轴 314.16 mm) | `attrs.travel` |
| 导程误差 | **100 ppm** | `variants/screw.json` `pitch_err_ppm@member:axis_*` |
| 反向间隙(失动量) | **50 µm**(0.05 mm) | `variants/screw.json` `backlash@member:axis_*` = 5e-5 m |
| 热膨胀系数 | **11.5 ppm/K** | `thermal_coeff@member:axis_*` = 1.15e-5 /K |
| 轴向柔度 / 切削力 | 4 µm/N × 2 N ⇒ 挠曲 **8 µm** | `axial_compliance` / `cut_force` |
| 目录零件 | 抗间隙螺母 `nut-antibacklash-t8` 标称 **0.02 mm**;备选球丝杠 `ballscrew-sfu1605` Ø16 / C5·C7 / 300–1000 mm | `catalog/parts.json` |

★ **「我们算的」是 tools 层参考实现,不是 Rust 内核**:`tools/screw_feed.py` 把
`kernel-rs/src/le_v1.rs` 的 §「第四步:各误差项 / 第五步:实际位置」用 Python 复写
(`pitch_err = ppm·1e-6·x`;`thermal_err = α·ΔT·x`;`defl_err = 柔度·切削力`;
`q = lead/(steps·microsteps)`),**不参与运行期、不定义语义**。

★ **内核今天覆盖了什么(实测自 `kernel-rs/src/le_v1.rs`)**:读
`lead / steps_per_rev / microsteps / backlash / pitch_err_ppm / thermal_coeff /
axial_compliance / cut_force / holding_torque / travel`,写
`pos_act / backlash_err / pitch_err / thermal_err / defl_err / lost_err / err_total / err_abs`;
**内核不查 ISO 3408-3 等级表、不判间隙档、没有导程误差自学习**(只有按
`cal_interval` / `cal_temp_delta` 触发的整体校正量)⇒ **等级/间隙档的判定正是本算例补的那一块**。

★ **参考长度的口径(必须写明)**:THK Table 1 按**有效螺纹长度**分档;C7–C10 按**每 300 mm 行程**给值。
本算例用**各轴的工作行程**当参考长度(X/Y = 200 mm ⇒ 落 100–200 mm 档;Z = 100 mm ⇒ 落 ≤100 mm 档),
用 **300 mm** 基准判 C7/C8/C10。目录里 T8 丝杠最短规格 300 mm ⇒ 有效螺纹长度约 200–250 mm,
与该口径同量级 ⇒ 该口径**不偏乐观**(取更小的一档 ⇒ 允许值更小)。

★ **为什么 `pitch_err_ppm × 行程` 可以和 THK 的「代表行程误差」直接对拍**:
内核 `le_v1.rs` 的 `pitch_err = pitch_err_ppm · 1e-6 · pos_drive` 是**沿行程线性累积**的,
与 THK「Representative travel distance error(代表行程误差)」的物理含义**同口径**
(都是"走过的行程 vs 名义行程"的系统偏差);THK 的另一列「Fluctuation(波动)」是**逐转起伏**,
本算例另作一行处理(S3d:波动/每转波动 与 量化步距的比较)。
⚠ **但两者不是同一个东西**:THK 的等级是**丝杠零件**的等级,我们的 `pitch_err_ppm` 是**模型给的参数**,
没有供应商质保书背书 ⇒ 本算例只能证明"**这个模型值落在哪一档**",不能证明"**这台机器的丝杠就是这一档**"。

---

## 2. 权威出处(URL + HTTP 状态 + 访问日期 + 逐字片段)

### 2.1 出处 A —— THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw

- **URL**:`https://www.thk.com/us/en/products/ball_screw/selection/0002/`
- **HTTP 状态**:**200**(`text/html; charset=utf-8`,88 854 bytes) · **访问日期 2026-12-04**

逐字片段:

```
The lead angle accuracy of the ball screw is controlled in accordance with the JIS standard JIS B 1192 (ISO 3408).
Accuracy grades C0 to C5 are defined in the linearity and the directional property, and C7 to C10 in the travel distance error in relation to 300 mm.

Table1 Lead Angle Accuracy (Permissible Value)
Unit: μm
Note: Unit of effective thread length: mm

Accuracy grades | C0 | C1 | C2 | C3 | C5 | C7 | C8 | C10
Effective thread length | Representative travel distance error | Fluctuation | (×5 等级 C0…C5) | Travel distance error (×3 等级 C7/C8/C10)
Above | Or less | …
-     | 100 | 3   | 3 | 3.5 | 5 | 5   | 5 | 7  | 8 | 8  | 18 | 18 | ±50/300mm  | ±100/300mm | ±210/300mm
100   | 200 | 3.5 | 3 | 4.5 | 5 | 7   | 7 | 10 | 8 | 20 | 18 | ±50/300mm  | ±100/300mm | ±210/300mm
200   | 315 | 4   | 3.5 | 6 | 5 | 8   | 7 | 12 | 8 | 23 | 18 | ±50/300mm  | ±100/300mm | ±210/300mm

Table2 Fluctuation in Thread Length of 300 mm and in One Revolution (permissible value)
Unit: μm
Accuracy grades | C0 | C1 | C2 | C3 | C5 | C7 | C8 | C10
Fluctuation/300 | 3.5 | 5 | 7 | 8 | 18 | - | - | -
Fluctuation/2 π | 3 | 4 | 5 | 6 | 8 | - | - | -

Table10 Axial Clearance of the Precision Ball Screw
Unit: μm
Clearance symbol | G0 | GT | G1 | G2 | G3
Axial Clearance | 0 or less | 0 to 0.005 | 0 to 0.01 | 0 to 0.02 | 0 to 0.05

Table11 Maximum Manufacturing Length of Precision Ball Screws by Axial Clearance and Accuracy Grade
Unit: μm            ← ★ 见 §2.5 的单位说明
Screw shaft outer diameter | Clearance GT (C0 | C1 | C2･C3 | C5) | Clearance G1 (C0 | C1 | C2･C3 | C5) | Clearance G2 (C0 | C1 | C2 | C3 | C5 | C7)
16 | 500 | 500 | 400 | 400 | 500 | 500 | 500 | 500 | 620 | 700 | 700 | 700 | 600 | 500

Table 12: Manufacturing Limit Lengths of Precision Ball Screws with Axial Clearances (ISO Standard-Compliant Ball Screws)
Unit: mm
Shaft diameter | GT clearance (C3, Cp3 | C5, Cp5, Ct5) | G1 clearance (C3, Cp3 | C5, Cp5, Ct5) | G2 clearance (C3, Cp3 | C5, Cp5, Ct5 | C7, Cp7)
16 | 500 | 400 | 500 | 700 | 600 | 500

Table12 Axial Clearance of the Rolled Ball Screw
Unit: μm            ← ★ 见 §2.5 的单位说明
Screw shaft outer diameter | Axial clearance (maximum)
6 to 12 | 0.05
14 to 28 | 0.1
30 to 32 | 0.14
36 to 45 | 0.17
50 | 0.2
```

### 2.2 出处 B —— THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy

- **URL**:`https://www.thk.com/us/en/products/ball_screw/selection/0012/`
- **HTTP 状态**:**200**(`text/html; charset=utf-8`,65 890 bytes) · **访问日期 2026-12-04**

逐字片段:

```
The causes of error in the positioning accuracy include the lead angle accuracy, the axial clearance and the axial rigidity of the feed screw system.
The axial clearance is not a factor of positioning accuracy in single-directional feed. However, it will cause a backlash when the feed direction is inversed or the axial load is inversed.

Table20 Examples of selecting the accuracy grades by the Application
Applications | Shaft | C0 | C1 | C2 | C3 | C5 | C7 | C8 | C10
Laser beam machine | X |   |   |   | ● | ● | ● |   |
Laser beam machine | Z |   |   |   | ● | ● | ● |   |

Thermal expansion coefficient (12×10-6/℃)
Thus, if the temperature of the screw shaft increases by 1℃, the screw shaft is elongated by 12 μm per meter.
(General-purpose machine;dedicated machie …) (-0.02mm to -0.06 mm/m)

Example: Positioning error due to the axial rigidity of the feed screw system during a vertical transfer
[Conditions]
Transferred weight: 1,000 N; table weight: 500 N
Ball Screw used: model BNF2512-2.5 (screw-shaft thread minor diameter d 1 = 21.9 mm)
Stroke length: 600 mm (L=100 mm to 700 mm)
Therefore, the positioning error due to the axial rigidity of the feed screw system is 11.6 μm.
```

### 2.3 出处 C —— THK · Ball Screw · ISO 3408 Compliant

- **URL**:`https://www.thk.com/us/en/products/ball_screw/iso_3408_compliant/`
- **HTTP 状态**:**200**(`text/html; charset=utf-8`,78 718 bytes) · **访问日期 2026-12-04**

逐字片段:

```
The nut flange shape, mounting holes and rated load are compliant with ISO3408-2.
EBB-V
GT,G1,G2,G3 clearance
G0：Preloaded
Lead（mm）
4
5
6
8
10
12
16
20
```

### 2.4 试过但**没有**取到数值的源(如实记录)

| URL | HTTP 状态 | 结果 |
|---|---|---|
| `https://catalog-na.thk.com/General-Catalog-Ball-Screw/A15-1/`(THK 电子总目录) | **000**(DNS 解析到 199.96.58.157,但 TCP 连接超时) | 取不到 ⇒ 改用 THK 主站的选择流程页 |
| `https://www.nsk.com/products/linear/ball-screws/` | 200 | 页面为 JS 渲染,静态 HTML 里**没有任何数值表** ⇒ 不作数 |
| `https://www.ossel01.nsk.com/premechcat_en/ballscrew.aspx`(NSK Pre-Mech Catalog) | 200 | 同上,JS 渲染,静态 HTML 无表 |
| `https://www.hiwin.tw/products/ballscrew/ballscrew_list.aspx` | 200 | 只有产品列表,**无精度/间隙表** |
| `https://www.sfk.com.tw/` | 200 | 模板站(仅 `aboutus.html`),**无技术表** |
| `https://sfcog.com/` | 200 | 实为美国 Sapulpa 的一间教会网站,**并非丝杠厂商** |
| `https://tech.thk.com/index_en.php`(THK 技术支援站) | 200 | 产品页需登录(`form action="login.php"`)⇒ 取不到 |
| `https://www.boschrexroth.com/en/dc/products/linear-motion-technology/` | **404** | 路径猜测失败,未取到 |
| `https://www.iso.org/standard/28727.html`(ISO 3408-3 原文) | **403** | 访问被拒 ⇒ **只能用厂商转述表**(THK/JIS B 1192) |

### 2.5 ★ 单位说明(必须写进脚注,否则数字会被误读)

THK 这两页的表题写的是 **"Unit: μm"**,但表里的数值
(`0.005 / 0.01 / 0.02 / 0.05`、`0.05 / 0.1 / 0.14 / 0.17 / 0.2`、`500 / 700 / 620`)**只可能是 mm**
(= 5/10/20/50 µm;= 50/100/140/170/200 µm;= 制造长度 500–700 mm):若按 µm 读,
滚珠丝杠的轴向间隙上限会是 0.05 µm(50 纳米),而最大制造长度会只有 0.5 mm —— 两者都与任何滚珠丝杠实物不符;
而**同一批表里的 "Table 12 … (ISO Standard-Compliant Ball Screws) Unit: mm"** 用的正是 mm 写法
(500/700/600 mm 这类制造长度)。⇒ 本算例按 **mm** 读这三张表(Table 10 间隙档、Table 11 制造长度、
Table 12 轧制丝杠轴向间隙),并在每条引用处保留 THK 的原始表题与逐字数值。
(**THK 原文的表题单位标注本身有误,不是我们抄错。**)

---

## 3. 对拍表(量 | 我们算的 | 权威值 | 绝对差 | 判定)

> 判定口径:**绝对差 ≤ 权威值自己的末位**(µm 整数 ⇒ 容差 0.5 µm;mm 三位小数 ⇒ 0.0005 mm);
> 相对差只作信息。权威给的是**上限/要求**的行(等级、间隙档、最大长度)转成**布尔判据**
> (1 = 满足),与 `tools/validate/benchmark_gear.py` 的「z=16 ⇒ 判根切(1=会根切)」同构。
> 合计 **30 项 · 通过 20 项 · 不通过 10 项 · GAP 3 项** ⇒ 脚本退出码 **1(红)**。

| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 判定 | 差在哪 |
|---|---|---|---|---|---|---|
| S1a | X/Y 轴 200 mm 行程上的导程误差 (µm) | 20.000 | 20 | 0 | ✓ | 恰好等于 C5 允许值 |
| S1b | X/Y 轴是否满足 **C3**(允许 10 µm) | 0 | 1 | 1 | ✗ | **差 10 µm** |
| S1c | X/Y 轴是否满足 **C5**(允许 20 µm) | 1 | 1 | 0 | ✓ | 恰好卡在限值 |
| S1d | X/Y 轴是否满足 THK 给「激光束机」的等级 C3/C5/C7 | 1 | 1 | 0 | ✓ | 靠 C5 达标 |
| S1e | Z 轴(100 mm)是否满足 **C5**(允许 8 µm) | 0 | 1 | 1 | ✗ | **差 2 µm** |
| S1f | Z 轴(100 mm)是否满足 **C3**(允许 7 µm) | 0 | 1 | 1 | ✗ | **差 3 µm** |
| S1g | 300 mm 基准导程误差 30.000 µm ≤ C7 的 ±50 µm/300 mm | 1 | 1 | 0 | ✓ | 满足 |
| S1h | Z 轴是否满足 THK 给「激光束机」的等级 C3/C5/C7 | 1 | 1 | 0 | ✓ | 靠 C7 达标 |
| S2a | 反向间隙(失动量, µm) | 50.000 | 50 | 0 | ✓ | 恰好等于 G3 上限 |
| S2b | 反向间隙是否满足 **G2**(≤ 20 µm) | 0 | 1 | 1 | ✗ | **差 30 µm** |
| S2c | 反向间隙是否满足 **G1**(≤ 10 µm) | 0 | 1 | 1 | ✗ | **差 40 µm** |
| S2d | 反向间隙是否满足**预压 G0**(≤ 0) | 0 | 1 | 1 | ✗ | **差 50 µm** |
| S2e | T8(Ø8)轴向间隙 (mm) | 0.050 | 0.05 | 0 | ✓ | 恰好卡在上限 |
| S2f | 反向间隙是否满足 Ø6–12 上限 0.05 mm | 1 | 1 | 0 | ✓ | 满足 |
| S2g | 反向间隙折合 **20.000 步** ≤ G2 允许的 8.0 步 | 0 | 1 | 1 | ✗ | **差 12 步** |
| S2h | 目录抗间隙螺母标称间隙 (µm) | 20.000 | 20 | 0 | ✓ | 恰在 G2 上限 |
| S2i | 变体模型反向间隙是否与目录标称值(20 µm)一致 | 0 | 1 | 1 | ✗ | **差 30 µm** |
| S3a | 导程 L (mm/rev) | 8.000 | 8 | 0 | ✓ | 命中权威标准导程档 |
| S3b | 量化步距 2.500 µm/步 ≤ C3 每转波动 6 µm | 1 | 1 | 0 | ✓ | 满足 |
| S3c | 量化步距 2.500 µm/步 ≤ C5 每转波动 8 µm | 1 | 1 | 0 | ✓ | 满足 |
| S3d | 导程误差 20 µm > 量化步距 2.5 µm(分辨率不是瓶颈) | 1 | 1 | 0 | ✓ | 满足 |
| S4a | 温升 1 ℃ 的丝杠轴向伸长 (µm/m) | 11.500 | 12 | 0.5 | ✓ | 恰好在末位内 |
| S4b | 单向总误差 28.000 µm ≤ 派生预算 40 µm | 1 | 1 | 0 | ✓ | 满足 |
| S4c | 换向总误差 78.000 µm ≤ 派生预算 40 µm | 0 | 1 | 1 | ✗ | **差 38 µm** |
| S5a | 目录 SFU1605 的 1000 mm ≤ Ø16+C5 最大制造长度 700 mm | 0 | 1 | 1 | ✗ | **超 300 mm** |
| S5b | 目录 SFU1605 的 700 mm ≤ Ø16+C5+G1 上限 700 mm | 1 | 1 | 0 | ✓ | 恰好 |
| S5c | 目录 SFU1605 的 500 mm ≤ Ø16+C7+G2 上限 500 mm | 1 | 1 | 0 | ✓ | 恰好 |
| S6a | 厂商对「丝杠+螺母整套」的保证定位误差 (mm) | — | — | — | — GAP | 权威未发布单一数值 |
| S6b | 本机现役 T8×4 梯形丝杠的 ISO 3408-3 等级 | — | — | — | — GAP | ISO 3408-3 不管梯形丝杠 |
| S6c | 与 THK「轴向刚性 11.6 µm」算例的同条件对拍 | — | — | — | — GAP | 条件不可比 |

> 完整的机器可读版本(含每行的 `rel_diff` / `tol` / `note` / `source`)在
> `artifacts/benchmark/screw.json`;复现:
> `python3 tools/validate/benchmark_screw.py --json artifacts/benchmark/screw.json --markdown <表.md>`
> (退出码 1 = 有不通过项,这是**预期结果**,见 §4)。

---

## 4. 机器级后果(哪些判据过、哪些不过、差多少)

### 4.1 导程精度(lead accuracy)

- **X/Y 轴(行程 200 mm)**:我们 `pitch_err_ppm = 100` ⇒ 200 mm 上累积 **20 µm**。
  THK Table 1 在 100–200 mm 档:C3 允许 **10 µm**、C5 允许 **20 µm**。
  ⇒ **恰好达到 C5,不满足 C3(差 10 µm)**。
- **Z 轴(行程 100 mm)**:⇒ 100 mm 上累积 **10 µm**。THK 在 ≤100 mm 档:C3 允许 **7 µm**、C5 允许 **8 µm**。
  ⇒ **不满足 C5(差 2 µm),也不满足 C3(差 3 µm)**。
- **按 300 mm 基准**:30 µm ≤ C7 的 ±50 µm/300 mm ⇒ 满足轧制级 C7。
- **THK 给「激光束机」的推荐等级是 C3 / C5 / C7**(Table 20)⇒ 机器**落在推荐集合内**,
  但**只在 C5/C7 一侧**(X/Y 靠 C5、Z 靠 C7),**没有达到 C3**。
  ⇒ **结论:这台机器是"C5 级机器",不是"C3 级机器";任何按 C3 写的验收单它都过不了。**

### 4.2 轴向反向间隙(反向失动量)

- 模型值 **50 µm**,恰好等于 THK **G3 档**上限(0.05 mm),也恰好等于 Ø6–12 轧制滚珠丝杠的轴向间隙上限。
- ⇒ **只够 G3(最松的一档)**:过不了 G2(≤20 µm,**差 30 µm**)、过不了 G1(≤10 µm,**差 40 µm**),
  更过不了**预压 G0(≤0)**。
- 折合步数:**50 µm ÷ 2.5 µm/步 = 20 个轴步**的换向偏差;G2 档只允许 **8 步** ⇒ **差 12 步**。
  落到激光落点上就是 **±50 µm 的落点回差**(换向瞬间)。
- ★ **内部不一致**:目录里这台机选的是 **抗间隙(预压)螺母** `nut-antibacklash-t8`,
  标称 **0.02 mm = 20 µm**(正好落在 THK 的 G2 上限),
  **但变体模型写的是 50 µm** ⇒ **模型比零件规格保守 2.5 倍,差 30 µm**。
  ⇒ 两种可能:① 模型的 50 µm 是"抗间隙螺母用旧了/预压失效"的保守取值;
  ② 零件规格本身够 G2、模型却把它按 G3 用。**需要人确认** ⇒ 见 §5 的 GAP-4。

### 4.3 分辨率 vs 精度

- 量化步距 **2.5 µm/步**;THK 的每转波动 C3 = 6 µm、C5 = 8 µm ⇒ 步距**细于**所有等级的每转波动。
- 而导程误差(20 µm)比步距大 **8 倍** ⇒ **瓶颈不是分辨率,是导程精度 + 反向间隙**。
  ⇒ 结论:**加细分不会让这台机器变准**;要变准只能换等级(C3 需把 100 ppm 降到 ≤ 50 ppm @200 mm)
  或减小反向间隙(换预压螺母/消隙)。

### 4.4 整机(丝杠+螺母)定位误差

THK 明确:「The causes of error in the positioning accuracy include the lead angle accuracy,
the axial clearance and the axial rigidity of the feed screw system.」
按这个分解,我们的合成预算:

- **单向**(导程 20 µm + 挠曲 8 µm)= **28 µm**;派生预算(C5 导程 20 µm + G2 间隙 20 µm)= 40 µm ⇒ **满足**。
- **换向**(单向 28 µm + 失动 50 µm)= **78 µm** ⇒ **超派生预算 38 µm**。
  ⇒ **落点重复性(回差 50 µm)是这台机最大的单项误差源**,比导程误差大 2.5 倍。

### 4.5 换球丝杠(SFU1605)时的选型限制

目录 `ballscrew-sfu1605`(Ø16 / C5·C7 / 300·500·700·1000 mm)对照 THK/ISO 的
「外径 × 间隙档 × 精度等级 → 最大制造长度」:

- **1000 mm 规格不可用**:Ø16 在 C5 下的最大制造长度是 **700 mm**(G1 档),C7 下只有 **500 mm**(G2 档)
  ⇒ 1000 mm 在**任何**已发布组合下都做不出来 ⇒ **超 300 mm**。
- **700 mm 只在 C5 + G1 档成立**;若要 C7 或 G2 间隙则超长。
- **500 mm 恰好卡在 C7 + G2 的上限** ⇒ 可用,但已是 C7 的最长规格。

### 4.6 合格线怎么写(建议给验收单的写法)

| 验收项 | 建议判据(来自 THK) | 本机现状 | 结论 |
|---|---|---|---|
| X/Y 导程精度 | ≤ C5 @200 mm(20 µm) | 20 µm | 恰好通过 |
| Z 导程精度 | ≤ C5 @100 mm(8 µm) | 10 µm | **不通过(差 2 µm)** |
| 整机等级 | 不低于 THK 激光束机推荐档 C3/C5/C7 之一 | C5(X/Y)/C7(Z) | 通过,但**不是 C3** |
| 反向间隙 | ≤ G2(20 µm) | 50 µm | **不通过(差 30 µm)** |
| 反向间隙 | ≤ 预压 G0(0) | 50 µm | **不通过(差 50 µm)** |
| 反向间隙(按轧制上限) | ≤ Ø6–12 上限 0.05 mm | 0.05 mm | 恰好通过 |
| 模型/零件一致性 | 与目录标称值一致(≤1 µm) | 差 30 µm | **不通过** |
| 球丝杠选型长度 | Ø16+C5 ≤ 700 mm;Ø16+C7 ≤ 500 mm | 目录列到 1000 mm | **不通过** |

---

## 5. GAP(未覆盖)—— 如实标注,没有编数

| # | 缺什么 | 为什么缺 |
|---|---|---|
| GAP-1(S6a) | 厂商对「丝杠+螺母**整套**」的**单一保证定位误差** | THK 只把定位误差**分解**为导程精度 + 轴向间隙 + 轴向刚性,分别给允许值,**没有发布整套的保证值** ⇒ 无同口径数字可对拍 |
| GAP-2(S6b) | 本机现役 **T8×4 梯形丝杠**自己的等级 | ISO 3408-3(JIS B 1192)管的是**滚珠丝杠**;Tr8×4 梯形丝杠**不受其管辖**,权威没有它的等级 ⇒ §3 的等级表只能当**同口径量级标尺**,不是 T8 的合同指标(要变成合同指标,须改用 Tr 螺纹标准或采购带等级证明的球丝杠) |
| GAP-3(S6c) | 与 THK「轴向刚性 → 定位误差 **11.6 µm**」算例的**同条件**对拍 | THK 算例条件是「转移重 1,000 N + 台面 500 N、BNF2512-2.5、行程 600 mm」,与本机(cut_force 2 N、T8、行程 200 mm)**不可比** ⇒ 只作量级参照,不对拍 |
| GAP-4 | **模型 50 µm vs 目录 20 µm** 的取舍 | 不是"权威缺数",而是**我们自己**的模型值与零件规格不一致(§4.2)⇒ 需要人确认哪个是真值;在确认前,本算例以**模型值 50 µm** 参与判定(更保守) |
| GAP-5 | **ISO 3408-3 原文** | `iso.org` 本次访问 **HTTP 403** ⇒ 只能用厂商转述表(THK/JIS B 1192);转述表本身带 ISO 编号,可接受,但**未逐字核到标准原文** |
| GAP-6 | 丝杠**有效螺纹长度**的机读真值 | 空间真源只有 `travel`,没有"丝杠有效螺纹长度"字段 ⇒ §1 的参考长度口径用**工作行程**代替(已声明;取更小的档 ⇒ 偏保守) |

---

## 6. 复现

```bash
# 只跑本算例(不跑全仓 gate;不改共享文件)
python3 tools/validate/benchmark_screw.py
python3 tools/validate/benchmark_screw.py --json artifacts/benchmark/screw.json --markdown /tmp/screw_table.md
echo $?     # 1 = 有不通过项(本算例的预期结果:机器达不到权威定的 C3/G2 判据)

# 看机器真值(不写任何文件)
python3 tools/screw_feed.py
```

**写范围**:本算例只动 `tools/validate/benchmark_screw.py`、`tools/screw_feed.py`、
`docs/design/benchmarks/screw.md`、`artifacts/benchmark/screw.json`;
**没有**改 `docs/design/benchmark-cases.md`、`docs/design/README.md`、`docs/design/goal-ledger*.md`、
`apps/**`、`tools/check_all.sh`、`tools/validate/benchmark_gear.py`、`artifacts/benchmark/gear.json`。
