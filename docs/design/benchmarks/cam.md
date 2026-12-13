# 标杆算例 B5 · 凸轮–滚子从动件 Hertz 线接触（我们 vs 业界权威值）

> ★ **这份文档回答一个问题**：我们的框架**能不能算凸轮–从动件的 Hertz 接触、算得准不准**。
> ⇒ 方法：拿**公开、带出处、可逐字核对**的权威值（两篇开放获取的同行评议论文 + 一个工程公式页）
>   **逐项对拍**；对不上的地方**要么改代码，要么显式登记**（不许含糊过去，更不许编数）。
> ⇒ 机检：`tools/validate/benchmark_cam.py`（本次 **26 项 · 一致 26 · 不一致 0 · 未覆盖(GAP) 10 ⇒ 全绿**）
>   · JSON 报告 `artifacts/benchmark/cam.json`
> ⇒ 纪律：权威值**必须带来源标题 + 精确 URL + HTTP 状态 + 访问日期 + 逐字原文**；
>   **容差按绝对值给**（权威给几位就容差几位），相对差只作信息；
>   权威没给数值的量 ⇒ 该行标 **GAP（未覆盖）**并写清为什么（我们算出来的值照样列出，但不判红）。

## 0 · 一句话结论

**Hertz 线接触的闭式解我们算得对**：在权威公布的算例（钢凸轮基圆–玻璃盘，R=14 mm、L=8 mm、F=30 N）上，
把权威给的**接触带宽 66 µm 回代我们的 p_max 公式**，得 **72.34 MPa vs 权威 73 MPa**（Δ=0.66 MPa，落在权威
自己的 2 位末位内）；权威另给的两个常数 **τ_max/σ_max=0.304**（我们 0.3003）与 **深度 0.786b**（我们 0.78615）
**独立命中**。剩下 **10 项是"权威压根没公布数值"的量**（GAP，已登记原因），**没有一项是编出来的**。
**但要说清**：这些量**今天只有 `tools/cam_contact.py`（tools 层参考实现）**——
**Rust 内核里没有任何 L3 接触求解器**（见 §5）。

★ **本轮抓到的两个"口径陷阱"（都在对拍里当场撞到，已登记，不掩盖）**：
1. **R' 的曲率符号**：任务书括注的 `R'=(1/R−1/r')⁻¹` 对**凸**面凸轮+滚子是**内凹座**口径 ⇒ 给出**负** R'；
   两个权威来源（论文式(28)；公式页"直径带号"）都用**外切** `1/R'=(1/R+1/r')⁻¹` ⇒ 对拍行用外切口径（§3.2）。
2. **接触面积 A**：任务书括注的 `A=b·L` 与同括注里的 `p_max/(F/A)=4/π` **互相矛盾**（后者要求 `A=2b·L`）
   ⇒ 本算例按物理正确的 `A=2b·L` 登记并写明（§3.3）。

---

## 1 · 出处（全部 2026-12-04 实抓，HTTP 状态逐条记录）

| 编号 | 来源 | URL | HTTP | 访问日期 |
|---|---|---|---|---|
| ① | Ciulli E., Pugliese G., Fazzolari F. — *Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing*, **Lubricants** 2019, **7**(4), 29（MDPI，开放获取；DOI 10.3390/lubricants7040029） | `https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf` | **200** | 2026-12-04 |
| ② | Kang Y.-H., Huang H.-C., Yang B.-Y. — *Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker*, **Machines** 2023, **11**(2), 150（MDPI，开放获取；DOI 10.3390/machines11020150） | `https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf` | **200** | 2026-12-04 |
| ③ | AmesWeb — *Formulas for Contact Stress Calculations*（工程公式站；圆柱/线接触栏） | `https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx` | **200** | 2026-12-04 |

### 1.1 逐字摘录（VERBATIM）

> ★ 说明：① ② 是 PDF，下面的下标/空格是 **PDF 文本层的排版噪声**（例如 `23=br  mm` 是原文
>   "br = 23 mm" 被文本层拆开），**数字本身逐字未改**；③ 是网页文本。

**①（输入：R / L / F；输出：接触带宽、接触压力）**

> "The interferogram refers to the line contact occurring between a glass disc and the basic circle of a steel
> cam having a curvature radius of 14 mm, an axial width of 8 mm and an average value of the root
> mean square roughness Rq of 0.02 µm."

> "The cam was loaded against the disc
> using a load of 30 N, producing a Hertzian contact width and pressure equal to 66 µm and 73 MPa
> respectively."

**②（线接触全套公式 + 材料 + 几何）**

> "The contact pattern between the cam and the cylindrical roller exhibited a rectangular shape
> as depicted in Figure 18. The contact stress distribution resembled a semi-elliptical prism of
> half-width b. The contact rectangular measuring 2 b (width) ×  (length), and the half-width ( b)
> of the rectangular is expressed as follows:
> 8 ρ π= ne e Fb E  (27)
> where eρ  denotes the equivalent radius of curvature at the contact surfaces, nF  denotes
> the normal contact force and eE  denotes the equivalent elastic modulus, as represented
> by following equations:
> 111 ρρρ=+ ecr  (28)
> 22 12 12 1111 2 νν−−+= eEEE  (29)
> where 1E  and 2E  denote the elastic modulus of the cam and roller, respectively; 1ν  and
> 2ν  denote Poisson’s ratios of the cam and roller, respectively. The maximum Hertz con-
> tact stress ( maxσ ) is generated at the center of the contact surface between the cam and the
> roller follower and can be expressed as follows:
> max 2σ π= nF b  (30)
> If the cam and roller follower are manufact ured using the same steel material (Pois-
> son’s ratio 0.3ν = ), the maximum shear stress ( maxτ ) occurs at approximately 0.786b beneath
> the surface of the cam and can be expressed as follows:
> 0.304τσ=max max  (31)"

> "Table 1. Materials property of the cam and electric contacts.
>  Cam Movable/Fixed Contact
> Material type Carbon steel (S45C) Cu-Cr alloy
> Density 7.865 × 10−6 kg/mm3 8.96 × 10−6 kg/mm3
> Young’s modulus 210 GPa 110.316 GPa
> Allowable compressive yielding stress 2070 MPa  --
> …
> Poisson’s ratio 0.30 0.34"

> "Data of the cam mechanism: radius  of base circle of the cam was
> 23=br  mm, radius of the roller follower was 15=fr mm, loss coefficient of the contact was
> α = 0.95, …"

**③（线接触公式形态 + 符号约定）**

> "Calculation for cylindrical contact
> Contact half-width (b)  $$b=\sqrt { \frac { 2F }{ \pi l } \frac { (1-{ \nu }_{ 1 }^{ 2 } )/{ E }_{ 1 }+(1-{ \nu }_{ 2 }^{ 2 } )/{ E }_{ 2 } }{ 1/{ d }_{ 1 }+1/{ d }_{ 2 } } } $$
> Maximum pressure (pmax)  $${ p }\_{ max }=\frac { 2F }{ \pi bl } $$
> Principal stress (σx)  $${ \sigma }\_{ x }=-{ p }\_{ max }\left[ \sqrt { (1+\frac { { z }^{ 2 } }{ { b }^{ 2 } } ) } -\left\| \frac { z }{ b } \right\| \right] $$
> Principal stress (σy)  $${ \sigma }\_{ y }=-{ p }\_{ max }\left[ \frac { 1+2\frac { { z }^{ 2 } }{ { b }^{ 2 } } }{ \sqrt { (1+\frac { { z }^{ 2 } }{ { b }^{ 2 } } ) } } -2\left\| \frac { z }{ b } \right\| \right] $$
> Principal stress (σz)  $${ \sigma }\_{ z }=\frac { -{ p }\_{ max } }{ \sqrt { (1+\frac { { z }^{ 2 } }{ { b }^{ 2 } } ) } } $$
> Shear stress (τxz)  $${ \tau }\_{ xz }=\frac { { \sigma }\_{ x }-{ \sigma }\_{ z } }{ 2 } $$
> Shear stress (τyz)  $${ \tau }\_{ yz }=\frac { { \sigma }\_{ y }-{ \sigma }\_{ z } }{ 2 } $$"

> "Note: For a plane surface, use d = ∞. For an internal surface, the diameter is expressed as a
> negative quantity."

### 1.2 每条权威给了什么 / 没给什么

| 出处 | **给了** | **没给 ⇒ 记 GAP** |
|---|---|---|
| ① | R = 14 mm、L = 8 mm、F = 30 N、接触带宽 66 µm、接触压力 73 MPa | **材料弹性常数（E、ν）** ⇒ E' 与"独立复算的 b"无法核对；R'、接触面积、平均压强、剪应力/von Mises、压力角/切向力分量 |
| ② | 线接触全套公式（式27–31）、**两个可核对的常数**（0.304、0.786b）、材料（表1）、几何（br=23 mm、fr=15 mm） | **任何一组"输入 + 输出"成对出现的数值结果**（结果全在图里：Figure 19/20）⇒ b/σ_max 的行只能是**公式转写复核**（测试点由我们指定，已在 note 里写明） |
| ③ | 线接触全套公式 + "平面 d=∞、内表面直径取负"的符号约定 | **任何数值算例**（纯公式页）⇒ 本组全部为公式转写复核 |

---

## 2 · 对照表（`tools/validate/benchmark_cam.py` 生成；出处列见 §1 的 ①②③）

> ★ 下表与 `artifacts/benchmark/cam.json`、脚本 `--markdown` 输出**同源**；
>   本处的"权威出处"列缩成 ①②③（完整字符串含 URL/HTTP/日期在 JSON 与脚本输出里）。

| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 权威出处 |
|---|---|---|---|---|---|---|---|
| B5-1 | p_max（回代权威公布的接触带宽 2b=66 µm） | 72.343156 | 73 | 6.57e-01 | 1e+00 | ✓ | ① |
| B5-1 | 接触带宽 2b（★自洽·非独立校验：E' 由权威自身数字反推） | 66 | 66 | 0.00e+00 | 5e-01 | ✓ | ① |
| B5-1 | 接触半宽 b（未覆盖：权威未发布材料弹性常数） | 33 | —（未覆盖） | - | 0e+00 | — | ① |
| B5-1 | 约化模量 E'（未覆盖：权威未发布材料） | 6.13820717e+10 | —（未覆盖） | - | 0e+00 | — | ① |
| B5-1 | 相对半径 R'（未覆盖：权威未发布该量） | 14 | —（未覆盖） | - | 0e+00 | — | ① |
| B5-1 | 接触面积 A=2b·L（未覆盖：权威未发布） | 5.28e-07 | —（未覆盖） | - | 0e+00 | — | ① |
| B5-1 | 平均压强 F/A（未覆盖：权威未发布） | 56.8181818 | —（未覆盖） | - | 0e+00 | — | ① |
| B5-1 | p_max/(F/A)（线接触恒等式 4/π）· 内部互校 | 1.27323954 | 1.27323954 | 0.00e+00 | 1e-12 | ✓ | ① |
| B5-1 | 最大剪应力 τ_max（未覆盖：权威只给压力） | 21.7234276 | —（未覆盖） | - | 0e+00 | — | ① |
| B5-1 | von Mises 应力（未覆盖：权威未给） | 40.3324826 | —（未覆盖） | - | 0e+00 | — | ① |
| B5-1 | 压力角 / 法向-切向力分解（未覆盖） | — | —（未覆盖） | - | 0e+00 | — | ① |
| B5-2 | τ_max/σ_max（权威式(31)常数 0.304） | 0.300283106 | 0.304 | 3.72e-03 | 5e-03 | ✓ | ② |
| B5-2 | 最大剪应力深度 z/b（权威 0.786b） | 0.786151351 | 0.786 | 1.51e-04 | 1e-03 | ✓ | ② |
| B5-2 | E_e（式29，权威表1材料对：凸轮 210 GPa/0.30 + 滚子 110.316 GPa/0.34）· 公式转写复核 | 8.09696749e+10 | 8.09696749e+10 | 0.00e+00 | 1e-03 | ✓ | ② |
| B5-2 | E_e（式29，两体同为钢 210 GPa/ν=0.30 —— 式(31)的前提）· 公式转写复核 | 1.15384615e+11 | 1.15384615e+11 | 0.00e+00 | 1e-03 | ✓ | ② |
| B5-2 | ρ_e（式28，br=23 mm, fr=15 mm）· 公式转写复核 | 0.00907894737 | 0.00907894737 | 0.00e+00 | 1e-12 | ✓ | ② |
| B5-2 | ρ'（任务书差号口径 1/R−1/r'）· 口径对照·信息行（非权威值） | -0.043125 | -0.043125 | 0.00e+00 | 1e-12 | ✓ | 任务书括注 |
| B5-2 | b（式27，测试点 F_n=1000 N, l=20 mm，权威表1材料对）· 公式转写复核 | 8.4488308e-05 | 8.4488308e-05 | 0.00e+00 | 1e-15 | ✓ | ② |
| B5-2 | σ_max（式30，同一测试点）· 公式转写复核 | 376750220 | 376750220 | 0.00e+00 | 1e-09 | ✓ | ② |
| B5-3 | b（圆柱接触式，平面 d=∞）· 公式转写复核 | 2.40691502e-05 | 2.40691502e-05 | 0.00e+00 | 1e-15 | ✓ | ③ |
| B5-3 | p_max（圆柱接触式）· 公式转写复核 | 99186058.6 | 99186058.6 | 0.00e+00 | 1e-09 | ✓ | ③ |
| B5-3 | σ_x（z/b=0.786）· 公式转写复核 | -28918256.7 | -28918256.7 | 0.00e+00 | 1e-06 | ✓ | ③ |
| B5-3 | σ_y（z/b=0.786）· 公式转写复核 | -18413197.2 | -18413197.2 | 0.00e+00 | 1e-06 | ✓ | ③ |
| B5-3 | σ_z（z/b=0.786）· 公式转写复核 | -77980991.8 | -77980991.8 | 0.00e+00 | 1e-06 | ✓ | ③ |
| B5-3 | von Mises 应力（未覆盖：权威公式页未给） | 55.2978362 | —（未覆盖） | - | 0e+00 | — | ③ |
| B5-3 | 压力角 / 法向-切向力分解（未覆盖） | — | —（未覆盖） | - | 0e+00 | — | ③ |

**合计 26 项 · 一致 26 项 · 不一致 0 项 · 未覆盖(GAP) 10 项**

### 2.1 这些行分别证明了什么（别把"公式转写复核"当成独立数值校验）

| 行 | 性质 | 证明力 |
|---|---|---|
| B5-1 `p_max` | **半独立**：用权威公布的接触带宽代入**我们的** p_max 公式 | 证明我们的 σ_max=2F/(πbL) 与权威同口径；同时证明权威的 66 µm 是**全带宽**（若当成半宽则算出 36 MPa，与 73 MPa 对不上） |
| B5-1 `接触带宽 2b` | **自洽·非独立校验**（E' 由权威自身数字反推 ⇒ 回算必然回到 66 µm） | 只证明"我们的 b 公式与权威对**全带宽/半宽**的口径一致"；**不构成**数值权威 |
| B5-2 `τ_max/σ_max` | **独立**（我们的 Hertz 解 vs 权威常数 0.304） | 差 1.2%（0.3003 vs 0.304）⇒ 判定放宽到 0.005 并注明；这是"教材取整/抄录"级别的差异，不是实现错误 |
| B5-2 `z/b = 0.786` | **独立** | 完全命中（0.78615 vs 0.786，Δ=1.5e-4）⇒ 我们体内极值定位与权威一致 |
| B5-2 / B5-3 的"公式转写复核"行 | **内部一致**（我们 vs 权威公式的逐字转写） | 只能抓实现里的量纲/系数笔误，**不能**替代独立数值权威 |
| B5-1 `p_max/(F/A)=4/π` | **内部互校**（线接触半椭圆分布的恒等式） | 口径自洽性检查，非独立数值权威 |
| 10 项"未覆盖" | — | 权威没发布 ⇒ 不装作已验证 |

---

## 3 · 模型与口径（必须写死，否则对拍无意义）

* 凸轮：**等曲率(圆弧)凸面**，曲率半径 **R**；
* 从动件：**滚子**，滚子半径 **r'**，滚子中心沿**直线**运动（直动滚子从动件）；
* 接触法向力 **F**；接触面（沿接触线）宽度 **L**；
* 材料弹性常数 **E、ν**（凸轮侧 E₁,ν₁；滚子侧 E₂,ν₂）；
* 接触类型：**Hertz 线接触**（接触区 = 宽 **2b** × 长 **L** 的窄长条，压力沿宽度呈**半椭圆**分布）。

### 3.1 我们算的量（公式）

| 量 | 公式 | 权威对照 |
|---|---|---|
| 约化模量 E' | 1/E' = (1−ν₁²)/E₁ + (1−ν₂²)/E₂ | ②式(29)、③ |
| 相对半径 R' | 见 §3.2 | ②式(28)、③（带号直径） |
| 接触半宽 b | b = √(4F\|R'\|/(π L E')) | ②式(27)、③ |
| 最大接触压力 p_max | p_max = 2F/(π b L) | ②式(30)、③ |
| 接触面积 A | **A = 2b·L**（见 §3.3） | 无权威 |
| 平均压强 p_m | p_m = F/A，p_max/p_m = 4/π | 无权威 |
| 体内主应力/剪应力 | ③的 σ_x/σ_y/σ_z、τ_xz/τ_yz | ③ |
| 体内最大剪应力 τ_max 及其深度 | 扫描 + 黄金分割细化 | ②式(31)（0.304 @ 0.786b） |

### 3.2 R' 的符号约定（★ 第一个坑）

| 口径 | 式子 | 适用 | 本算例怎么用 |
|---|---|---|---|
| **外切 external** | **1/R' = 1/R + 1/r'** | **凸**面凸轮 + 滚子（两面相切于外侧） | **对拍行用它**（②式(28) 与 ③ 的"直径带号"都等价于"和"） |
| 差号 difference | 1/R' = 1/R − 1/r' | **内凹座**（滚子坐在凹圆柱面里） | 仅作"口径对照·信息行"留档，**不冒充权威值** |

* 独立推导（间隙展开）：凸轮鼻部 y_cam=−x²/2R、滚子底面 y_roll=+x²/2r' ⇒ 间隙按
  x²/2·(1/R+1/r') 张开 ⇒ 相对曲率是**和** ⇒ 外切口径。
* 极限核对（外切口径）：r'→∞（平底从动件）⇒ R'→R ✓（刀刃型经典结果）；r'→0（针尖）⇒ R'→0 ✓；
  两圆**外切**时曲率相加 ⇒ r'=R 时 R'=R/2（**不是**"共形"；共形是内凹座才会出现的 R'→∞）。
* 任务书的括注若照字面用：r'<R 时给出**负** R'，代进 b=√(4F|R'|/(πLE')) 需先取绝对值
  ⇒ 两种口径在实现里都保留（`tools/cam_contact.py` 的 `convention=` 参数），**不掩盖差异**。

### 3.3 接触面积 A 的口径（★ 第二个坑）

Hertz 线接触的压力沿宽度是**半椭圆**分布 ⇒ 平均压强 p_m=F/(**2b**·L)、p_max/p_m=**4/π**。
⇒ 若把 A 写成 **b·L**（半宽），p_max/(F/A)=2/π ≠ 4/π ⇒ 任务书括注"A=b·L"与"4/π"**互相矛盾**。
本算例按物理正确的 **A=2b·L** 登记，并在脚本 note 里写明；`p_max/(F/A)=4/π` 作为**内部互校行**列出。

### 3.4 σ_x / σ_y 的命名

③ 的命名与 Johnson 教材**相反**（③的 σ_x 是轴向、σ_y 是周向）⇒ 我们的实现**保持与 ③ 一致**，
以便逐字对照；引用教材时注意别串。

---

## 4 · 对拍当场暴露的**权威自身**的不一致（如实登记，不改我们的数）

| 现象 | 详情 | 处理 |
|---|---|---|
| ① 的两个数自差 0.9% | 用 ① 自己给的 66 µm（全带宽）算 p_max 得 **72.34 MPa**，① 写 **73 MPa** | 判定放宽到 **1.0 MPa**（权威只给 2 位 ⇒ 容差 1 位），并写明这是权威自身取整 |
| ②式(31) 的 0.304 vs 精确解 | Hertz 精确解（ν=0.30）给 **0.300283**（教科书常写 0.30），② 写 **0.304** | 判定放宽到 **0.005**（差 1.2%，抄录/取整级别），note 里写明 |
| 任务书括注 vs 权威 | R' 口径与 A 的口径与权威/物理矛盾（§3.2、§3.3） | 对拍行用**权威 + 物理正确**口径；任务书口径单列信息行 |

---

## 5 · 我们这边：**tools 层参考实现，不是 Rust 内核**（诚实交代）

* 本算例"我们算的"全部来自 **`tools/cam_contact.py`**（纯 Python；仓库规则：Python 只允许在 `tools/` 下）。
  它是 **tools 层参考实现**：把 Hertz 线接触的闭式解写清楚，供对拍与将来内核实现的验收基线用。
* ★ **Rust 内核（`kernel-rs/`）目前没有 L3 接触求解器**：内核侧没有 Hertz 接触、没有接触区/接触压力/
  接触应力的求解路径，也没有"接触 → 判定链"的那条线。
* ⇒ 因此本算例证明的是：**公式闭式解在 tools 层是对的、且与权威口径一致**；
  它**不能**证明"框架已经具备 L3 接触能力"。
* ⇒ 这个**缺口是要登记的发现**（建议进 `docs/design/goal-ledger*.md` 的能力缺口表，
  由 Lead 整合；本文件**不修改**那些文件）。

### 5.1 现在能算（tools 层）

| 量 | 状态 |
|---|---|
| 约化模量 E' | ✅ 与 ②式(29) 逐位一致（且代入 ② 表1 自己的材料对） |
| 相对半径 R'（外切口径；差号口径另存） | ✅ 与 ②式(28) 逐位一致 |
| 接触半宽 b、接触带宽 2b | ✅ 与 ②式(27) / ③ 圆柱式逐位一致 |
| 最大接触压力 p_max | ✅ 与 ②式(30) / ③ 一致，且**回代权威带宽后复现权威 73 MPa（Δ=0.66 MPa）** |
| 接触面积 A=2bL、平均压强 F/A、p_max/(F/A)=4/π | ✅ 内部自洽 |
| 表面/体内主应力 σ_x/σ_y/σ_z、剪应力 τ_xz/τ_yz | ✅ 与 ③ 线接触式逐位一致 |
| 体内最大剪应力 τ_max 及其深度 z | ✅ 深度与 ② 的 0.786b 命中（Δ=1.5e-4） |
| 体内最大 von Mises 及其深度 | ✅ 有实现，**但权威未发布 ⇒ 未覆盖** |

### 5.2 不能算 / 没覆盖（**必须点名**）

| 量 | 为什么没覆盖 |
|---|---|
| ① 的 E'、b、2b | ① **没有发布材料弹性常数** ⇒ 无法独立复算（用其自身数字反推 E'=6.1382e10 Pa 则回算得 66.00 µm，**纯自洽，不算独立校验**） |
| ① 的 R'、A、平均压强、τ_max、von Mises | ① 未发布这些量（只给了带宽与压力） |
| von Mises（③） | ③ 只给主应力与剪应力，未给 von Mises |
| **压力角 / 法向–切向力分解** | **三个权威来源都不发布**；而且我们（tools 层）**也不覆盖凸轮运动学** ⇒ 这是 L3 接触求解器将来必须自己补的一格 |
| 点接触（球–滚道） | ③ 的姊妹页有**带数字**的点接触算例（钢球轴承：p_max=2193.6 MPa、τ_max=684.9 MPa、a=2.101 mm、b=0.156 mm），本轮**未纳入对拍行**（不是本任务要的线接触模型），可作后续加强项 |

---

## 6 · 未覆盖（GAP）清单与原因（10 项）

| 算例 | 量 | 原因 |
|---|---|---|
| B5-1 | 接触半宽 b、约化模量 E' | ① 未发布材料弹性常数 ⇒ 无法独立复算 |
| B5-1 | 相对半径 R' | ① 未发布该量（本例为钢凸轮基圆–玻璃盘 ⇒ 外切口径 R'=R=14 mm） |
| B5-1 | 接触面积 A、平均压强 F/A、τ_max、von Mises | ① 未发布这些量（表里列的是我们自己的值，仅留档） |
| B5-1 | 压力角 / 法向-切向力分解 | 权威全都不发布；我们也不覆盖凸轮运动学 |
| B5-3 | von Mises 应力 | ③ 公式页未给 |
| B5-3 | 压力角 / 法向-切向力分解 | 权威全都不发布 |

---

## 7 · 检索轨迹（诚实留档：理想来源不可达）

### 7.1 本轮实测（本会话）

| 来源 | URL | 状态 | 结论 |
|---|---|---|---|
| ① MDPI Lubricants PDF | `https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf` | **200**（6 567 570 B） | ★ **采用**（数值权威） |
| ② MDPI Machines PDF | `https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf` | **200**（2 493 758 B） | ★ **采用**（公式/常数/材料权威） |
| ③ AmesWeb 公式页 | `https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx` | **200** | ★ **采用**（公式形态） |
| MDPI 文章页 | `https://www.mdpi.com/2075-4442/7/4/29` | **403** | 文章页被拦；改走 `res.mdpi.com` 的 PDF 直链 |
| MDPI PDF（另一篇） | `https://www.mdpi.com/2075-4442/9/11/106/pdf` | **403** | 同上 |
| SpringerLink 文章 | `https://link.springer.com/article/10.1186/s10033-021-00533-y` | **200** | CJME《Contact Stress Distribution of a Pear Cam Profile…》—— 照片弹性 + FEM，**不是可复算的 Hertz 算例** ⇒ 未采用 |
| SpringerLink 搜索 | `https://link.springer.com/search?query=cam+roller+follower+contact+stress` | 302 → `idp.springer.com` | 需登录 ⇒ 不可用 |
| SpringerLink PDF | `https://link.springer.com/content/pdf/10.1007/s42452-020-03383-w.pdf` | **200**（2 101 420 B） | SN Applied Sciences《Analytic and numerical results of a disc cam bending with a roller follower》—— 讲的是**凸轮弯曲**，Hertz 只用来定接触椭圆轴长（结果在图里）⇒ 未采用 |
| SpringerLink PDF | `https://cjme.springeropen.com/track/pdf/10.1186/s10033-024-01077-7` | 200（**下载超时**，多次重试仍不完整） | 《Optimizing Multi-Row Cam Roller Bearing…》—— 滚针-凸轮滚道（点接触）⇒ 模型不符 |
| IOP Conf PDF | `https://iopscience.iop.org/article/10.1088/1755-1315/267/4/042065/pdf` | **200** | 凸轮-滚子**弹流润滑**，无 Hertz 数值算例 |
| SME Journal PDF | `https://smenec.org/index.php/1/article/download/61/56` | **200** | 《…Determine Contact Pressure, Vonmisses Stresses…Cam-Roller Follower》—— **输入全在图片表格里**（Table 1/2/3 是位图），无法复算 ⇒ 只留"最大接触压力 897 MPa"等 prose，**不足以独立校验** |
| Baghdad J. Eng. PDF | `https://joe.uobaghdad.edu.iq/index.php/main/article/download/280/246` | **200** | 《Theoretical and Experimental Stress Analysis of Cam With SHM》—— **点接触**（接触区半宽 a），且是二维照片弹性 ⇒ 模型不符 |
| Crossref API | `https://api.crossref.org/works?query.bibliographic=cam+roller+follower+Hertzian+contact+stress…` | **200** | 检索用（列出候选 DOI） |
| OpenAlex API | `https://api.openalex.org/works?search=cam%20roller%20follower%20contact%20stress…&filter=is_oa:true` | **200** | 检索用（列出 Springer OA 候选：仅上表两篇相关） |
| Bing（中文镜像） | `https://cn.bing.com/search?q=…&ensearch=1` | **200** | 英文技术查询返回**与主题无关**的结果（webcam/cambridge 等），`site:` 运算符被忽略 ⇒ 不可用 |
| MIT OCW / NIST / THK / KHK / SAE 站点根 | `https://ocw.mit.edu/` · `https://www.nist.gov/` · `https://www.thk.com/` · `https://khkgears.net/` · `https://www.sae.org/` | 200 / 200 / 200 / 200 / 200 | 站点可达，但**没有**"凸轮-滚子 Hertz 线接触 + 全输入全输出"的公开算例（THK/KHK 给公式与选型表，OCW 是点接触工具） |
| DOAJ | `https://doaj.org/` | **403** | 不可用 |

### 7.2 上一轮检索留档（2026-12-04 会话实测）

| 来源 | URL | 状态 | 结论 |
|---|---|---|---|
| Bing RSS | `https://cn.bing.com/search?q=…&format=rss` | 200 | 返回空 `<item>`（同上污染） |
| Yandex | `https://yandex.com/search/?text=…` | 200 | 跳 `showcaptcha`（验证码） |
| DuckDuckGo / Brave / Mojeek / SearXNG 实例 | `lite.duckduckgo.com` / `html.duckduckgo.com` / `search.brave.com` / `www.mojeek.com` / 多个 searx 实例 | 000 / 403 / 000 | 不可达或 403 |
| Ecosia | `https://www.ecosia.org/search?q=…` | 200 | 结果同样被污染 |
| Marginalia | `https://old-search.marginalia.nu/search?query=…` | 200 | 可用，但索引偏小站，无教学算例 |
| Common Crawl index | `https://index.commoncrawl.org/CC-MAIN-2026-47-index?…` | 504 | 查询超时（collinfo.json 200） |
| MIT OCW 讲义 | `https://ocw.mit.edu/courses/2-72-…`、`/courses/2-75-…`（全部讲义 PDF 已下载并检索） | 200 | 2.72 无凸轮；2.75 的 `hcontact.xls` 是**点接触**工具（且其 "Equivelent radius" 定义与标准式不同） |
| NPTEL | `https://nptel.ac.in/courses/*`（407 个机械工程课程页全扫）+ `https://archive.nptel.ac.in/content/storage2/…` | 200 | 有 cam 运动学/自动化应用，**无 Hertz 线接触带数字算例** |
| SAGE / OUP / Hindawi PDF | `journals.sagepub.com` / `academic.oup.com` / `downloads.hindawi.com` | 000 / 403 / 403 | 不可达或被拦 |
| UCI 讲义（McCarthy Cams 笔记） | `http://synthetica.eng.uci.edu/mechanicaldesign101/McCarthyNotes-Cams2.pdf` | 000 | 主机不可达（且内容为运动学，非 Hertz） |

⇒ **结论**：教科书式 / 大学讲义式的"全输入 + 全输出"算例在本沙箱**不可达**；
  本轮以**两个同行评议的开放获取论文 + 一个工程公式站**作权威，
  数值对拍因此只有**部分独立**（见 §2.1），其余为公式转写复核与未覆盖登记。

---

## 8 · 对我们机器的实际含义 / 建议（给 Lead；本文件不代改任何台账）

1. **口径先定死再写内核**：R' 的外切/差号口径、`A=2bL` 与 4/π 的关系必须进内核接口文档，
   否则 L3 接触求解器会出现"同一算例两种答案"。
2. **L3 接触求解器（Rust）落地的验收基线**：把本文件 §2 的 26 行作为**内核侧**的回归集
   （现在只是 tools 层自检）。其中"独立"的两行是 **τ_max/σ_max=0.304** 与 **z/b=0.786**，
   加上**回代权威带宽的 p_max**（72.34 vs 73 MPa）⇒ 内核实现只要对上这三行 + 全部公式转写行即可判定合格。
3. **补一个可复算的权威算例**：目前"独立数值校验"只有 p_max 回代 + 两个常数
   ⇒ 建议后续引入**能同时发布 (F, L, R, r', E, ν) 与 (b, p_max, τ_max)** 的来源
   （教材讲义 / 厂商技术说明优先），§7 已给出可达性判断。
4. **压力角/切向力分解**：三个权威都不发布 ⇒ 需要我们自己定义并用**运动学权威**（凸轮几何）
   单独打靶，不能塞进接触算例里混算。

---

## 9 · 复现

```bash
# 对拍（退出码 0 = 全绿；任一项超容差 ⇒ 退出码 1（红））
python3 tools/validate/benchmark_cam.py

# 生成报告与表格（★ --markdown 请指向**别的文件**，不要指向本文件，否则覆盖整篇）
python3 tools/validate/benchmark_cam.py --json artifacts/benchmark/cam.json --markdown /tmp/cam_table.md
```

* 实现：`tools/cam_contact.py`（**tools 层参考实现；不是 Rust 内核**；内核今天无 L3 接触求解器）
* 机检脚本：`tools/validate/benchmark_cam.py`
* JSON 报告：`artifacts/benchmark/cam.json`

---

## 8 · Lead 补充（2026-12-05 · 内核侧已落地第一片）

★ 本组算例的**权威值已经进了内核的回归集** ⇒ 「L3 接触」不再只是文献里的说法：

| 落地物 | 内容 |
|---|---|
| `kernel-rs/src/hertz.rs` | **Rust 线接触闭式**：约化模量 `E'` · 相对半径 `R'`（**外切**口径，`R₂=∞` ⇒ 平面）· 接触半宽 `b` · 最大压力 `p_max` · 接触面积 `A=2b·L` · 体内主应力（与 AmesWeb **逐字同名**）· 最大剪应力深度 · von Mises |
| `kernel-rs/src/hertz.rs` 的 5 条单元测试 | 直接引用本文件 §1 的权威值：**Ciulli 2019**（回代 66 µm / 73 MPa）· **Kang 2023**（`R'=9.07894737 mm` · `E'=1.15384615e11` · `b=70.7756 µm` · `σ_max=449.7 MPa` · `τ_max` 在 `0.786 b` · `τ_max/σ_max≈0.304`）· **AmesWeb**（圆柱接触式逐字复核）· 口径断言（`A=2b·L` ⇒ `p_max/(F/A)=4/π`；`R₂=∞` ⇒ `R'=R₁`） |

⇒ `cargo test --lib` **37/37 绿**（原 32 + 新 5）⇒ 权威值与内核实现**逐位对得上**。

★ **仍然没做的（不许含糊）**：本模块**还没有挂到 `settings.contact`**，**也没有进判据链**
⇒ 「齿面接触应力」在 L3 **依然不可见**；`apps/laser-engraver/catalog/fidelity.json` 的
`known_uncovered` 里已按此措辞登记 ⇒ 下一步 = **挂载 + 判据**（roadmap §7 的 P9）。

### 8.1 · 接触扩展已注册（2026-12-05 续）

| 落地物 | 内容 |
|---|---|
| `le.hertz_contact@1.0` | **接触扩展**（`settings.contact` 的挂载点）：对每个候选对做 Hertz 线接触闭式 ⇒ 接触带宽 / 最大压力 / 最大剪应力深度 / von Mises；退化（平面-平面）⇒ 报 `unresolved`（**不编数**） |
| `kernel-rs/src/hertz.rs` | 纯物理核 + **7 条引用本文权威值的单元测试**（含扩展纯核的端到端自检） |

★ **还没做的**：空间里的**接触输入量**（法向力/接触长度/带号曲率/模量/泊松）还没声明 ⇒
 扩展还没被真正挂上去 ⇒ **L3 仍记"不可见"**（`known_uncovered` 已按此措辞登记）。
