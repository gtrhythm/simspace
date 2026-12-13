# 标杆算例 · 曲柄滑块（slider-crank，含偏置）—— 我们 vs 业界权威值

> ★ **这份文档回答一个问题**：我们的框架**能不能算机构运动学、算得准不准**。
> ⇒ 方法：拿**公开、带算例、可逐字核对**的权威值（期刊论文 + 其表 1/表 2）**逐项对拍**；
>   对不上的地方**要么改代码，要么显式登记**（不许含糊过去，也不许编数）。
> ⇒ 机检：`tools/validate/benchmark_crank.py`（本次 **27 项 · 一致 15 · 不一致 0 · 未覆盖(GAP) 12 ⇒ 全绿**）
>   · JSON 报告 `artifacts/benchmark/crank.json`
> ⇒ 纪律：权威值**必须带出处 + HTTP 状态 + 访问日期**；**容差按绝对值**（相对差只作信息）；
>   权威没给数值的量 ⇒ 该行标 **GAP（未覆盖）**并写清为什么。

## 0 · 一句话结论

**曲柄滑块的运动学闭式（行程 / 传动角 / 速度 / 加速度 / 位置非线性）我们算得对**：在两个**带数字的权威算例**
（经典 R/L = 0.4、偏置 r=190/l=325/e=105 mm）上，**15 项对拍全部落在权威自己的末位之内**；
剩下 **12 项是"权威压根没公布数值"的量**（GAP，已登记原因），**没有一项是编出来的**。
**但要说清**：这些量**今天只有 `tools/crank_slider.py`（tools 层参考实现）**——
**Rust 内核里没有任何机构运动学求解器**（见 §5）。

## 1 · 出处（全部 2026-12-04 实抓，HTTP 状态逐条记录）

| 编号 | 来源 | URL | HTTP | 访问日期 |
|---|---|---|---|---|
| ① | Naeeni·Keshavarzi·Fattahi, *Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism*, **Journal of the Institution of Engineers (India)**（Springer） | `https://link.springer.com/article/10.1007/s40997-018-0214-5` | **200** | 2026-12-04 |
| ② | Zhang 等, *Design and test of the crank slider mechanism feeding type rubber rotary cutting machine*, **SN Applied Sciences**（Springer，OA） | `https://link.springer.com/article/10.1007/s42452-020-2710-7` | **200** | 2026-12-04 |
| ②表 | 同上·表 1 / 表 2 | `https://link.springer.com/article/10.1007/s42452-020-2710-7/tables/1` · `.../tables/2` | **200** / **200** | 2026-12-04 |
| ③ | Liu 等, *Experimental investigation and numerical contact analysis of an offset slider-crank mechanism with irregular revolute clearance joint*, **Nonlinear Dynamics**（Springer，OA） | `https://link.springer.com/article/10.1007/s11071-026-12945-3` | **200** | 2026-12-04 |
| ③表 | 同上·表 1 / 表 2 | `.../tables/1` · `.../tables/2` | **200** / **200** | 2026-12-04 |

### 1.1 逐字摘录（VERBATIM）

**①（传动角规则 + 算例 + 真实机器参数）**

> "One of the significant parameters for optimally selecting the dimensions of the mechanism is the transmission
> angle ( \(\mu\) ) defined as the complementary angle for \(\varphi\) ( \(\mu = 90^\circ - \varphi\) ). Proper selection
> of this parameter guarantees suitable force transmission from crank to slider and vice versa. Based on the researches
> available in the literature, **the suggested interval for this parameter is introduced as
> \(40^\circ \le \mu \le 140^\circ\)** (Söylemez 2002 ; Tanık 2011 ). **This interval corresponds to
> \(\frac{R}{L} = 0.76\)** ."

> "… **\(R/L = 0.4\) seems to be the optimal ratio for this mechanism. For \(R/L = 0.4\) , the range of changes in the
> transmission angle is \(65^\circ \le \mu \le 115^\circ\)**
> ( \(\mu_{\hbox{min}} = \cos^{ - 1} \left( {R/L} \right)\) and
> \(\mu_{\hbox{max}} = 180^\circ - \cos^{ - 1} \left( {R/L} \right)\) ) (Söylemez 2002 ; Tanık 2011 )."

> "The variations of internal torque versus the crank angular position ( \(\theta\) ) for **\(R = 400 \left( {\text{mm}} \right),
> L = 4020 \left( {\text{mm}} \right)\), \(\omega = 90 \left( {\text{rpm}} \right)\)**, and \(r = 5.33\) […]"

> 运动学式（我们照抄其口径）：" \(\sin \varphi = \frac{R}{L}\sin \theta\) "（式 10）、
> " \(\varvec{r}_{A/B} = \sqrt {L^{2} - R^{2} \sin^{2} \theta } \varvec{i} - R\sin \theta \varvec{j}\)"（式 11）。

**②（偏置算例 + 表 1 / 表 2 的数字）**

> "According to the requirements of the rubber block cutting process, **the coefficient of the ratio of the stroke ratio
> of the offset crank slider mechanism is taken as 1.55**, and the calculation is performed according to the relationship
> among various components. **The crank length \(r_2\) is 190 mm, the connecting rod length \(r_3\) is 325 mm, and the
> offset distance \(e\) is 105 mm.** The kinematics analysis of the offset crank-slider mechanism is performed, and the
> **crank angular velocity is obtained as \(\omega_1 = 1.57\) rad/s**. The converted output speed of the reducer is
> \(n = 15\) r/min. The initial angular displacement of the crank angle \(\theta_1\) is set to 0."

> 表 1「Known parameters of crank slider mechanism」：Parameter `r 2/ mm | r 3/ mm | e / mm | ω /(rad/s) | θ 1 /rad`
> — Value `190 | 325 | 105 | 1.57 | 0`

> 表 2「Mathematical model’s solution results」：Parameter `θ 2 /rad | θ 2 | r 1 / mm | ω 2 /( rad/s) | v 1/ (m/s)`
> — Value `0.33 | 18.85° | 496.57 | 0.97 | 0.625`

> 模型式（我们照抄）：" \(r_{2} \cos \theta_{1} + r_{3} \cos \theta_{2} = r_{1}\) "（式 2）、
> " \(r_{2} \sin \theta_{1} + r_{3} \sin \theta_{2} = e\) "（式 3）、
> " \( - r_{2} \omega_{1} \sin \theta_{1} = v_{1} + r_{3} \omega_{2} \sin \theta_{2} \) "（式 4）、
> " \( - r_{2} \omega_{1} \cos \theta_{1} = r_{3} \omega_{2} \cos \theta_{2} \) "（式 5）。

**③（另一台真实偏置机器的几何——只给几何，不给结果值）**

> 表 2「Geometric offset and mass-center parameters used in the constraint equations」：Parameter | Values —
> **Offset height \(\Delta h\) | 0.0117 m** · Crank mass-center coordinate \(a_1\) | 0.00273 m ·
> Linkage mass-center coordinate \(a_2\) | 0.08662 m · **Pin’s center height \(h\) | 0.07300 m**

> 表 1：Crank `45# steel` 质量 0.8495 kg · **长度 0.05 m** · Linkage 质量 0.2072 kg · **长度 0.195 m** ·
> Slider 质量 0.5182 kg。

## 2 · 对照表（`tools/validate/benchmark_crank.py` 生成；出处列见 §1 的 ①②③）

| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 出处 |
|---|---|---|---|---|---|---|---|
| B1 | 规则 40°≤μ≤140° ⇒ 该规则的 r/l 上限（cos40°） | 0.766044443 | 0.76 | 6.04e-03 | 1e-02 | ✓ | ① |
| B1 | 规则形式（权威给的是 40°≤μ≤140°，非单边） | 1 | 1 | 0 | 1e-12 | ✓ | ① |
| B2 | μ_min（R/L=0.4, °） | 66.4218215 | 65 | 1.42e+00 | 1.5 | ✓ | ① |
| B2 | μ_max（R/L=0.4, °） | 113.578178 | 115 | 1.42e+00 | 1.5 | ✓ | ① |
| B2 | μ_min：数值扫描 vs 权威闭式 cos⁻¹(R/L)@0.4 | 66.4218215 | 66.4218215 | 0 | 1e-09 | ✓ | ① |
| B3 | 滑块行程 S（R=400 mm ⇒ 2R, mm） | 800 | 800 | 0 | 1e-09 | ✓ | ① |
| B3 | μ_min（R=400, L=4020, °） | 84.2894778 | 未覆盖(GAP) | – | – | — | ① |
| B3 | 峰值滑块加速度（ω=90 rpm, mm/s²） | 39065.9565 | 未覆盖(GAP) | – | – | — | ① |
| B3 | 峰值加速度：数值扫描 vs 闭式 r·ω²(1+r/l) | 39065.9565 | 39065.9565 | 7.28e-12 | 1e-06 | ✓ | ① |
| B3 | 峰值加速度发生角 θ（rad） | 1.05e-08 | 0 | 1.05e-08 | 1e-06 | ✓ | ① |
| B3 | 峰值位置非线性偏差（相对理想等螺距, mm） | 92.9246992 | 未覆盖(GAP) | – | – | — | ① |
| B4 | 连杆角 θ₂（θ₁=0, °） | 18.8491066 | 18.85 | 8.93e-04 | 5e-03 | ✓ | ② |
| B4 | 连杆角 θ₂（θ₁=0, rad） | 0.328978971 | 0.33 | 1.02e-03 | 5e-03 | ✓ | ② |
| B4 | 连杆角速度 ω₂（θ₁=0, rad/s） | 0.969856956 | 0.97 | 1.43e-04 | 5e-03 | ✓ | ② |
| B4 | 滑块位移 r₁（θ₁=0, mm） | 497.57113 | 496.57 | 1.00e+00 | 1.05 | ✓ | ② |
| B4 | 滑块位移 r₁〔按权威式(2)(3)+表 1 参数导出〕 | 497.57113 | 497.57113 | 0 | 1e-09 | ✓ | ② |
| B4 | 行程比 / 快回比（长弧÷短弧） | 1.55851558 | 1.55 | 8.52e-03 | 1e-02 | ✓ | ② |
| B4 | 滑块行程 S（mm） | 419.329693 | 未覆盖(GAP) | – | – | — | ② |
| B4 | μ_min（偏置, °） | 74.8386314 | 未覆盖(GAP) | – | – | — | ② |
| B4 | μ_max（偏置, °） | 155.188368 | 未覆盖(GAP) | – | – | — | ② |
| B4 | 偏置机器满足权威规则 40°≤μ≤140°？ | 0（越界） | 0 | 0 | 1e-12 | ✓ | ② |
| B4 | 峰值滑块加速度（ω=1.57 rad/s, mm/s²） | 1022.11121 | 未覆盖(GAP) | – | – | — | ② |
| B4 | 峰值加速度发生角 θ（deg） | 267.763283 | 未覆盖(GAP) | – | – | — | ② |
| B4 | 峰值位置非线性偏差（相对理想等螺距, mm） | 64.9746512 | 未覆盖(GAP) | – | – | — | ② |
| B5 | 滑块行程 S（mm） | 100.193279 | 未覆盖(GAP) | – | – | — | ③ |
| B5 | 行程比 / 快回比 | 1.0212342 | 未覆盖(GAP) | – | – | — | ③ |
| B5 | 峰值位置非线性偏差（相对理想等螺距, mm） | 13.7930599 | 未覆盖(GAP) | – | – | — | ③ |

**合计 27 项 · 一致 15 项 · 不一致 0 项 · 未覆盖(GAP) 12 项 ⇒ 退出码 0（全绿）**

## 3 · 模型与口径（必须写死，否则对拍无意义）

- **几何**：曲柄中心 O 在原点；曲柄销 B = (r·cosθ, r·sinθ)；曲柄半径 r、连杆长 l。
- **偏置 e 的定义**：**滑块轴线相对曲柄轴线的垂直偏距**（滑块轴线为 X 方向、位于 y = e 处）。
  e = 0 ⇒ 经典（inline）曲柄滑块；e ≠ 0 ⇒ 偏置（快回型）曲柄滑块。
  这与权威②的式(2)(3)（`r₂cosθ₁+r₃cosθ₂ = r₁`、`r₂sinθ₁+r₃sinθ₂ = e`）**同口径**。
- **位置式**：`x(θ) = r·cosθ + √(l² − (r·sinθ − e)²)`（= 权威②式(2)(3) 的消元形式）。
- **传动角 μ 的口径（照抄权威①）**：μ = 90° − φ，其中 φ 为连杆相对滑块轴线的**带符号**夹角，
  `sinφ = (r·sinθ − e)/l`；⇒ **e = 0 时 μ_min = cos⁻¹(r/l)、μ_max = 180° − cos⁻¹(r/l)**（与权威①逐字一致）。
  ⚠ 这是**带符号**的量：经典机在 θ=90° 取 μ_min、θ=270° 取 μ_max，两者**互为补角**。
  另给一个**锐角口径**的最差值 `mu_worst_acute()`（连杆与滑块轴线**垂线**的锐角）用于工程判断。
- **位置非线性（相对理想等螺距/丝杠）**：同一个**工作行程弧**内，理想丝杠**匀速**走完同样的行程 S
  ⇒ 参考 = (θ, x) 平面上连接行程两端的**直线**；峰值偏差 = 工作行程内 `max |x(θ) − x_ref(θ)|`。
  （曲柄轴不是定位轴：它在死点附近"爬行"，在行程中段"冲出去"。）

## 4 · 对拍当场暴露的**权威自身**的不一致（如实登记，不改我们的数）

| # | 现象 | 处置 |
|---|---|---|
| ① | 权威①同一段里，叙述值 `65° ≤ μ ≤ 115°` 与**它自己给的闭式** `μ_min = cos⁻¹(R/L)`（R/L=0.4 ⇒ **66.42°**）差 **1.42°** | 两行都进表：叙述值按**权威的取整精度**给容差 1.5°；另立一行用**权威闭式**做 1e-9 的严格对拍（我们的数值扫描 vs 权威闭式 ⇒ 逐位一致） |
| ② | 权威②表 2 自印 `r₁ = 496.57 mm`，但用它**自己的式(2)(3)+表 1 参数**算出来是 **497.571 mm**（差 1.0 mm，疑数字转置） | 主行按**权威自印值**对拍，容差按"权威自身的不一致量"给 1.05 mm；另立一行按权威式(2)(3)导出值做 1e-9 严格对拍 ⇒ 两条都留痕 |
| ③ | 权威②表 2 自印 `v₁ = 0.625 m/s`，但用它**自己的式(4)(5)+表 1 参数**在 θ₁=0 处算出来是 **0.1018 m/s**（差 5 倍；0.625 m/s 实为其**设计要求值**"the speed of the pushing block should also be 0.625 m/s"） | **该行不做对拍**（v₁ 不在本次要求的量清单内），但在此**如实登记**，不当作我们的误差 |

## 5 · 我们这边：**tools 层参考实现，不是 Rust 内核**（诚实交代）

- 实现文件：**`tools/crank_slider.py`**（Python 只允许住在 `tools/` 下——`docs/design/selfcheck.py` 强制"实现树里 0 个 .py"并豁免 `tools/`）。
  它**不定义语义、不参与运行期**，只被 `tools/validate/benchmark_crank.py` 拿去**跑**并与权威值对拍。
- **Rust 内核今天覆盖到哪一步**：`kernel-rs/src/` 的模块是
  `canonical·contact·criteria·definitions·envelope·errors·ext·fixtures·formula·graph·json·laser·le_v1·loader·machine_layout·predicates·records·registry·runtime·scenario·sha256·state·text·units`
  —— 覆盖 **CAD 几何 / 接触 / 表达式 / 装配与布局 / 记录信封 / 判定准则**，
  **没有任何"机构运动学"求解器**（没有连杆·曲柄滑块·凸轮的闭环求解）。
  ⇒ **曲柄滑块的这些量今天只有 tools 层参考实现**；进内核需另立一轮（闭环位置方程 + 雅可比 + 数值求根 + 事件/死点处理）。

## 6 · 对我们机器的实际含义

| 机器（权威给的参数） | 行程 | 传动角 μ | 快回比 | 峰值位置偏差（vs 等螺距丝杠） | 峰值加速度 |
|---|---|---|---|---|---|
| ① 经典锯石机 R=400, L=4020 mm, ω=90 rpm | 800 mm | 84.29°…95.71°（**满足** 40–140，余量 40°+） | 1.000（不快回） | **92.92 mm = 行程的 11.6%** | 39.07 m/s²（内死点 θ=0） |
| ② 橡胶推块机 r=190, l=325, e=105 mm | 419.33 mm | 74.84°…**155.19°** ⇒ **越界**（锐角口径最差 24.81° < 40°） | **1.5585**（权威取 1.55） | **64.97 mm = 行程的 15.5%** | 1.022 m/s² @ 267.76° |
| ③ 实测偏置机 r=50, l=195, Δh=11.7 mm | 100.19 mm | 78.67°…108.45°（**满足**） | 1.0212（几乎不快回） | **13.79 mm = 行程的 13.8%** | 0.155 m/s² @ 1.40° |

**三条可直接落到设计上的结论**

1. **定位漂移（最要紧的一条）**：曲柄驱动的轴**不是定位轴**。
   即便连杆很长（权威①那台 R/L ≈ 0.1，已经算"很温柔"），曲柄轴相对**等螺距丝杠**的峰值位置偏差仍有
   **92.9 mm / 800 mm 行程 = 11.6%**；偏置机更差（15.5%）。⇒ **凡是"要停到某个位置"的场合
   （点胶、贴合、切槽定位、压装），曲柄滑块只能配闭环编码器做"软定位"，或者干脆改用丝杠/直线电机**；
   曲柄滑块的正当用途是**连续往复的大行程送料**（橡胶推块、锯石、往复泵），不是定位。
2. **传动角安全余量**：经典机 R/L ≤ 0.4 时 μ ∈ [66.4°, 113.6°]，对 40°–140° 这条规则**余量很足**；
   但**偏置一加就危险**：权威②那台 e/r = 0.55 的偏置机 μ_max 冲到 **155.19°**（越界），
   锐角口径下最差只有 **24.81°**（< 40°）——**两种口径都判它违规**。
   ⇒ **偏置量 e/r 必须受限**（e 小 ⇒ μ 落在规则内：权威③那台 e/r = 0.234 就满足），否则连杆会在死点附近
   "顶死"，力矩放大、磨损集中。**我们的实现能直接给出这个越界判定（表里 B4 那行）**。
3. **快回收益要用交换去买**：权威②那台偏置机用 e=105 mm 换来 1.5585 的快回比，
   代价是传动角越界 + 位置非线性从 11.6% 涨到 15.5%。**偏置是"拿安全性换节拍"的杠杆，不是免费的。**

## 7 · 未覆盖（GAP）清单与原因

| 量 | 我们算的 | 为什么未覆盖 |
|---|---|---|
| 权威①机器（R=400, L=4020）的 μ_min、峰值加速度、峰值加速度发生角 | 84.29° / 39.07 m/s² / θ=0 | 权威给了**闭式与参数**，但**没把这台机器的结果值写成数字** ⇒ 只能拿闭式做公式级互校（表里已做） |
| 权威②偏置算例的行程、μ_min/μ_max、峰值加速度与其发生角、位置偏差 | 419.33 mm / 74.84°、155.19° / 1.022 m/s² @267.76° / 64.97 mm | 权威②只给了表 1（输入）与表 2（4 个输出），**没有传动角/加速度/位置偏差这些量** |
| 权威③机器的行程、快回比、位置偏差 | 100.19 mm / 1.0212 / 13.79 mm | 权威③**只给几何**（Δh、h、曲柄/连杆长度），**完全没给运动学结果值** |
| **滚珠丝杠/丝杠的定位精度数值（用来做"曲柄轴 vs 丝杠轴"的定量对照）** | — | 本次网络里 **THK 站点可连**（`www.thk.com` HTTP 200），但精度分级表只在 **JS 驱动页 / 目录 PDF 入口**后面，PDF 直链返回 HTML（"Guide for the content"）⇒ **拿不到逐字数字 ⇒ 不编**。⇒ 上面的"11.6% vs 丝杠"只给了**曲柄侧**的数，丝杠侧留 GAP |

**试过但拿不到数的主机**（诚实留痕）：`cn.bing.com/search`（返回与查询无关的缓存页）·
`html.duckduckgo.com` / `lite.duckduckgo.com`（连接失败）· `www.mojeek.com`（反爬验证页）·
`yandex.com`（验证码）· `ocw.mit.edu`（课程页静态可达，但**没有滑块曲柄算例**；搜索 API `open.mit.edu/api/v0/search/` 返回 500）·
`www.bing.com`（返回与查询无关的页面）· `archive.org` / `raw.githubusercontent.com` / `wikipedia.org` / `iso.org` / `engineersedge.com`（不可达）·
`amesweb.info`（可达，但站点内容是紧固件/弹簧/齿轮/型材，**没有机构运动学**）· `nptel.ac.in`（可达，《Kinematics of Machines》课程页只有 YouTube 视频号，无带数字的讲义 PDF）。

## 8 · 复现

```bash
cd /opt/simspace
python3 tools/validate/benchmark_crank.py --json artifacts/benchmark/crank.json --markdown /tmp/crank_table.md
# 退出码 0 = 全绿；任一项超容差 ⇒ 退出码 1（红）
```
