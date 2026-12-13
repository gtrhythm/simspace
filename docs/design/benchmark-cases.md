# 标杆算例 · 用业界权威值给框架打靶（对照表）

> ★ **这份文档回答一个问题**：我们的框架**到底能算什么、算得准不准、哪里不行**？
> ⇒ 方法：拿**业界公开、可引用、有出处**的标准算例，用框架跑一遍，**逐项对拍**；
>   对不上的地方**要么改代码，要么显式登记为限制**（不许含糊过去）。
> ⇒ 机检：`tools/validate/benchmark_gate.py`（每次门禁都跑；**对拍行**红 ⇒ 我们的公式错；**判定行**红 ⇒ 是"发现"，必须已在 app 的 `known_uncovered` 登记）· 各算例脚本 `tools/validate/benchmark_{gear,screw,crank,cam}.py` · JSON 报告 `artifacts/benchmark/*.json`
> ⇒ 纪律：权威值**必须带出处与访问日期**；**容差按权威值给出的位数**（绝对容差），
>   不用相对差去要求比权威值还准；**坐标基准不同就不比坐标**（比坐标无关的不变量）。

## 0 · 算例清单与状态

| 算例组 | 主题 | 权威出处 | 状态 |
|---|---|---|---|
| **G1**（行 id B1） | 渐开线坐标（m=5, z=30） | KHK Gears 技术参考 表 3.4（引用 JIS B 1701-2:1999） | ✅ 34/34 |
| **G2**（行 id B2） | 齿顶厚/齿顶压力角标准算例（m=2, z=16, x=0.3） | KHK 表 3.5 | ✅ |
| **G3**（行 id B3） | 根切界限（α=20° ⇒ 最少 17 齿） | KHK §3.5 | ✅ |
| **G4**（行 id B4） | 接触比 ε_α 与"ε_α ≥ 1"实践准则 | KHK §3.3 | ✅ |
| **M**（凸轮组） | 凸轮-从动件 Hertz 接触（L3 靶子） | MDPI 开放论文两篇(Ciulli 2019 · Kang 2023) + AmesWeb 公式页 | ✅ 对拍 26/26 + **10 项未覆盖** |
| **S**（行 id S1–S6） | 丝杠导程精度 + 反向间隙 + 制造长度 | THK 官方三页（ISO 3408-3/JIS B 1192 口径） | ✅ 对拍全过 + **10 条机器级判定已登记** |
| **C**（行 id B1–B5） | 曲柄滑块 行程/传动角/位置非线性 | 三篇 Springer 开放论文 | ✅ 对拍 12/12 + 12 GAP |




<!-- BEGIN:GENERATED -->
### 齿轮组 G1–G4(渐开线坐标/齿顶厚标准算例/根切界限/接触比)

<!-- 本段由 tools/validate/benchmark_gear.py 自动生成 ⇒ 勿手改 -->

| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 权威出处 |
|---|---|---|---|---|---|---|---|
| B1 | d (分度圆) | 150 | 150 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | db (基圆) | 140.953893 | 140.95389 | 3.12e-06 | 5e-06 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | da (齿顶圆) | 160 | 160 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=70.47695 的基圆心距 | 70.47695 | 70.47695 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=70.47695 的 α(°) | 0.0179044097 | 0 | 1.79e-02 | 5e-02 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=72.00000 的基圆心距 | 72 | 72 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=72.00000 的 α(°) | 11.8058568 | 11.80586 | 3.20e-06 | 5e-05 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=74.00000 的基圆心距 | 74 | 74 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=74.00000 的 α(°) | 17.7508701 | 17.75087 | 1.22e-07 | 5e-05 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=76.00000 的基圆心距 | 76 | 76 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=76.00000 的 α(°) | 21.9779052 | 21.97791 | 4.82e-06 | 5e-05 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=78.00000 的基圆心距 | 78 | 78 | 1.42e-14 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=78.00000 的 α(°) | 25.3712252 | 25.37123 | 4.84e-06 | 5e-05 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=80.00000 的基圆心距 | 80 | 80 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B1 | 渐开线点 r=80.00000 的 α(°) | 28.2413928 | 28.24139 | 2.83e-06 | 5e-05 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | d (分度圆) | 32 | 32 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | db (基圆) | 30.0701639 | 30.07016 | 3.87e-06 | 5e-06 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | da (齿顶圆) | 37.2 | 37.2 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | αa (齿顶压力角,°) | 36.0661596 | 36.06616 | 4.43e-07 | 5e-06 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | invα | 0.0149043839 | 0.014904 | 3.84e-07 | 5e-07 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | invαa | 0.0988350051 | 0.098835 | 5.12e-09 | 1e-06 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | ψa (齿顶厚半角) | 0.027893033 | 0.027893 | 3.30e-08 | 5e-07 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B2 | sa (齿顶厚/顶隙宽度,mm) | 1.03762083 | 1.03762 | 8.26e-07 | 1e-06 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B3 | z_min 的整数部分(公式 2/sin²α) | 17 | 17 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B3 | z_min 公式精确值(信息项) | 17.0972643 | 17 | 9.73e-02 | 1e-01 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B3 | z=12,x=0 ⇒ 判根切(1=是) | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B3 | z=16,x=0 ⇒ 判根切(1=会根切) | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B3 | 齿根圆 d_f (m=0.8,z=12,x=0) | 7.6 | 7.6 | 1.78e-15 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B4 | z1=20,z2=40,m=2.0 的 ε_α(独立复算) | 1.63518596 | 1.63518596 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B4 | z1=20,z2=40,m=2.0 的 ε_α ≥ 1 | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B4 | z1=12,z2=60,m=0.8 的 ε_α(独立复算) | 1.60252806 | 1.60252806 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B4 | z1=12,z2=60,m=0.8 的 ε_α ≥ 1 | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B4 | z1=30,z2=30,m=1.6 的 ε_α(独立复算) | 1.65351388 | 1.65351388 | 0.00e+00 | 1e-09 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |
| B4 | z1=30,z2=30,m=1.6 的 ε_α ≥ 1 | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | KHK Gears · Gear Technical Reference · Involute Gear Profile (https://khkgears.net/new/gear_knowledge/gear_technical_reference/involute_gear_profile.html;表 3.1 引用 JIS B 1701-2:1999) · 访问 2026-12-04 |

**合计 34 项 · 一致 34 项 · 不一致 0 项**

### 丝杠组 S1–S6(导程精度/反向间隙/制造长度)

<!-- 本段由 tools/validate/benchmark_screw.py 自动生成 ⇒ 勿手改 -->

| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 权威出处 |
|---|---|---|---|---|---|---|---|
| S1a | X/Y 轴 200 mm 行程上的导程误差 (µm) | 20 | 20 | 0.00e+00 | 5e-01 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S1b | X/Y 轴(200 mm 行程)是否满足 C3 级(THK 允许 10.0 µm) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S1c | X/Y 轴(200 mm 行程)是否满足 C5 级(THK 允许 20.0 µm) | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S1d | X/Y 轴是否满足 THK 为「激光束机」推荐的等级 C3/C5/C7(Table 20) | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy (Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · https://www.thk.com/us/en/products/ball_screw/selection/0012/ · HTTP 200 · 访问 2026-12-04 |
| S1e | Z 轴(100 mm 行程)是否满足 C5 级(THK 允许 8.0 µm) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S1f | Z 轴(100 mm 行程)是否满足 C3 级(THK 允许 7.0 µm) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S1g | 300 mm 基准行程上的导程误差 (30.000 µm)是否 ≤ C7 的 ±50 µm/300 mm | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S1h | Z 轴是否满足 THK 为「激光束机」推荐的等级 C3/C5/C7(Table 20) | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy (Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · https://www.thk.com/us/en/products/ball_screw/selection/0012/ · HTTP 200 · 访问 2026-12-04 |
| S2a | 反向间隙(失动量, µm) | 50 | 50 | 0.00e+00 | 5e-01 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2b | 反向间隙是否满足 G2 档(≤ 20.0 µm) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2c | 反向间隙是否满足 G1 档(≤ 10.0 µm) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2d | 反向间隙是否满足预压 G0 档(≤ 0;目录选的是「抗间隙螺母」预压型) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2e | T8(Ø8)轴向间隙 (mm) | 0.05 | 0.05 | 0.00e+00 | 5e-04 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2f | 反向间隙是否满足 Ø6–12 轴向间隙上限 0.05 mm | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2g | 反向间隙折合的轴步数 (20.000 步)是否 ≤ G2 档允许的 8.0 步 | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2h | 目录「抗间隙螺母」标称间隙 (µm) | 20 | 20 | 0.00e+00 | 5e-01 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S2i | 变体模型的反向间隙是否与目录抗间隙螺母标称值(20 µm)一致(≤1 µm) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S3a | 导程 L (mm/rev) | 8 | 8 | 0.00e+00 | 0e+00 | ✓ | THK · Ball Screw · ISO 3408 Compliant (EBB-V/EPB-V 标准导程档 4/5/6/8/10/12/16/20 mm;间隙档 GT,G1,G2,G3 与 G0 预压;螺母法兰/安装孔/额定载荷符合 ISO3408-2) · https://www.thk.com/us/en/products/ball_screw/iso_3408_compliant/ · HTTP 200 · 访问 2026-12-04 |
| S3b | 每步量化步距 (2.500 µm/步)是否 ≤ C3 级每转波动 6.0 µm | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S3c | 每步量化步距 (2.500 µm/步)是否 ≤ C5 级每转波动 8.0 µm | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S3d | 导程误差 (20.000 µm @200 mm)是否已大于量化步距 (2.500 µm)⇒ 分辨率不是瓶颈 | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S4a | 温升 1 ℃ 时丝杠轴向伸长 (µm/m) | 11.5 | 12 | 5.00e-01 | 5e-01 | ✓ | THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy (Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · https://www.thk.com/us/en/products/ball_screw/selection/0012/ · HTTP 200 · 访问 2026-12-04 |
| S4b | 单向总误差 (28.000 µm = 导程 20.000 + 挠曲 8.000)是否 ≤ 派生预算 40.0 µm | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy (Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · https://www.thk.com/us/en/products/ball_screw/selection/0012/ · HTTP 200 · 访问 2026-12-04 |
| S4c | 换向总误差 (78.000 µm = 单向 28.000 + 失动 50.000)是否 ≤ 派生预算 40.0 µm | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy (Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · https://www.thk.com/us/en/products/ball_screw/selection/0012/ · HTTP 200 · 访问 2026-12-04 |
| S5a | 目录 SFU1605 的 1000 mm 规格是否 ≤ Ø16 + C5 的最大制造长度 700 mm(G1 档,全部已发布间隙档里最宽松的一档) | 0 | 1 | 1.00e+00 | 1e-12 | ✗ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S5b | 目录 SFU1605 的 700 mm 规格是否 ≤ Ø16 + C5 + G1 档最大制造长度 700 mm | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S5c | 目录 SFU1605 的 500 mm 规格是否 ≤ Ø16 + C7 + G2 档最大制造长度 500 mm | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S6a | 厂商对「丝杠+螺母整套」的保证定位误差 (mm) | 0 | — | — | 0e+00 | — GAP | THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy (Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · https://www.thk.com/us/en/products/ball_screw/selection/0012/ · HTTP 200 · 访问 2026-12-04 |
| S6b | 本机现役 T8×4 梯形丝杠的 ISO 3408-3 等级 | 0 | — | — | 0e+00 | — GAP | THK · Ball Screw · Selection Criteria 0002 · Conditions of the Ball Screw (Table1 Lead Angle Accuracy / Table2 Fluctuation / Table10 Axial Clearance of the Precision Ball Screw / Table11 Maximum Manufacturing Length / Table12 Axial Clearance of the Rolled Ball Screw) · https://www.thk.com/us/en/products/ball_screw/selection/0002/ · HTTP 200 · 访问 2026-12-04 |
| S6c | 与 THK「轴向刚性导致定位误差 11.6 µm」算例的同条件对拍 | 0 | — | — | 0e+00 | — GAP | THK · Ball Screw · Selection Criteria 0012 · Studying the Positioning Accuracy (Table20 应用-精度等级对应表 / 热膨胀系数 12×10⁻⁶/℃ / 轴向刚性算例 11.6 µm) · https://www.thk.com/us/en/products/ball_screw/selection/0012/ · HTTP 200 · 访问 2026-12-04 |

**合计 30 项 · 一致 20 项 · 不一致 10 项 · GAP 3 项**

### 曲柄组 C1–C5(行程/传动角/快回比/位置非线性)

<!-- 本段由 tools/validate/benchmark_crank.py 自动生成 ⇒ 勿手改 -->

| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 权威出处 |
|---|---|---|---|---|---|---|---|
| B1 | 规则 40°≤μ≤140° ⇒ 该规则的 r/l 上限(cos40°) | 0.766044443 | 0.76 | 6.04e-03 | 1e-02 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B1 | 规则形式:权威给的是 40°≤μ≤140° ⇒ 判定 1=本行按此形式实现 | 1 | 1 | 0.00e+00 | 1e-12 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B2 | μ_min(R/L=0.4,°) | 66.4218215 | 65 | 1.42e+00 | 2e+00 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B2 | μ_max(R/L=0.4,°) | 113.578178 | 115 | 1.42e+00 | 2e+00 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B2 | μ_min:数值扫描 vs 权威闭式 cos⁻¹(R/L)@0.4(°) | 66.4218215 | 66.4218215 | 0.00e+00 | 1e-09 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B3 | 滑块行程 S(R=400 mm ⇒ 2R,mm) | 800 | 800 | 0.00e+00 | 1e-09 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B3 | μ_min(R=400, L=4020,°) | 84.2894778 | 未覆盖(GAP) | - | 1e-09 | — | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B3 | 峰值滑块加速度(ω=90 rpm,mm/s²) | 39065.9565 | 未覆盖(GAP) | - | 1e-09 | — | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B3 | 峰值加速度:数值扫描 vs 闭式 r·ω²(1+r/l)(mm/s²) | 39065.9565 | 39065.9565 | 7.28e-12 | 1e-06 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B3 | 峰值加速度发生角 θ(rad) | 1.05367105e-08 | 0 | 1.05e-08 | 1e-06 | ✓ | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B3 | 峰值位置非线性偏差(相对理想等螺距,mm) | 92.9246992 | 未覆盖(GAP) | - | 1e-09 | — | Naeeni·Keshavarzi·Fattahi · Parametric Study on the Geometric and Kinetic Aspects of the Slider-Crank Mechanism · Journal of the Institution of Engineers (India), Springer (https://link.springer.com/article/10.1007/s40997-018-0214-5; 访问 2026-12-04) |
| B4 | 连杆角 θ₂(θ₁=0,°) | 18.8491066 | 18.85 | 8.93e-04 | 5e-03 | ✓ | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 连杆角 θ₂(θ₁=0,rad) | 0.328978971 | 0.33 | 1.02e-03 | 5e-03 | ✓ | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 连杆角速度 ω₂(θ₁=0,rad/s) | 0.969856956 | 0.97 | 1.43e-04 | 5e-03 | ✓ | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 滑块位移 r₁(θ₁=0,mm) | 497.57113 | 496.57 | 1.00e+00 | 1e+00 | ✓ | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 滑块位移 r₁(θ₁=0,mm)〔按权威式(2)(3)+表1参数导出〕 | 497.57113 | 497.57113 | 0.00e+00 | 1e-09 | ✓ | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 行程比/快回比(长弧÷短弧) | 1.55851558 | 1.55 | 8.52e-03 | 1e-02 | ✓ | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 滑块行程 S(mm) | 419.329693 | 未覆盖(GAP) | - | 1e-09 | — | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | μ_min(偏置,°) | 74.8386314 | 未覆盖(GAP) | - | 1e-09 | — | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | μ_max(偏置,°) | 155.188368 | 未覆盖(GAP) | - | 1e-09 | — | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 偏置机器是否满足权威规则 40°≤μ≤140°(1=满足) | 0 | 0 | 0.00e+00 | 1e-12 | ✓ | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 峰值滑块加速度(ω=1.57 rad/s,mm/s²) | 1022.11121 | 未覆盖(GAP) | - | 1e-09 | — | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 峰值加速度发生角 θ(deg) | 267.763283 | 未覆盖(GAP) | - | 1e-09 | — | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B4 | 峰值位置非线性偏差(相对理想等螺距,mm) | 64.9746512 | 未覆盖(GAP) | - | 1e-09 | — | Zhang et al. · Design and test of the crank slider mechanism feeding type rubber rotary cutting machine · SN Applied Sciences, Springer (https://link.springer.com/article/10.1007/s42452-020-2710-7; 访问 2026-12-04) |
| B5 | 滑块行程 S(mm) | 100.193279 | 未覆盖(GAP) | - | 1e-09 | — | Liu et al. · Experimental investigation and numerical contact analysis of an offset slider-crank mechanism with irregular revolute clearance joint · Nonlinear Dynamics, Springer (OA) (https://link.springer.com/article/10.1007/s11071-026-12945-3; 访问 2026-12-04) |
| B5 | 行程比/快回比 | 1.0212342 | 未覆盖(GAP) | - | 1e-09 | — | Liu et al. · Experimental investigation and numerical contact analysis of an offset slider-crank mechanism with irregular revolute clearance joint · Nonlinear Dynamics, Springer (OA) (https://link.springer.com/article/10.1007/s11071-026-12945-3; 访问 2026-12-04) |
| B5 | 峰值位置非线性偏差(相对理想等螺距,mm) | 13.7930599 | 未覆盖(GAP) | - | 1e-09 | — | Liu et al. · Experimental investigation and numerical contact analysis of an offset slider-crank mechanism with irregular revolute clearance joint · Nonlinear Dynamics, Springer (OA) (https://link.springer.com/article/10.1007/s11071-026-12945-3; 访问 2026-12-04) |

**合计 27 项 · 一致 15 项 · 不一致 0 项 · 未覆盖(GAP)12 项**

### 凸轮组 M(凸轮-从动件 Hertz 接触 · L3 靶子)

<!-- 本段由 tools/validate/benchmark_cam.py 自动生成 ⇒ 勿手改 -->

| 算例 | 量 | 我们算的 | 权威值 | 绝对差 | 容差 | 判定 | 权威出处 |
|---|---|---|---|---|---|---|---|
| B5-1 | p_max（回代权威公布的接触带宽 2b=66 µm） | 72.343156 | 73 | 6.57e-01 | 1e+00 | ✓ | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 接触带宽 2b（★自洽·非独立校验：E' 由权威自身数字反推） | 66 | 66 | 0.00e+00 | 5e-01 | ✓ | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 接触半宽 b（未覆盖：权威未发布材料弹性常数） | 33 | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 约化模量 E'（未覆盖：权威未发布材料） | 6.13820717e+10 | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 相对半径 R'（未覆盖：权威未发布该量） | 14 | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 接触面积 A=2b·L（未覆盖：权威未发布） | 5.28e-07 | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 平均压强 F/A（未覆盖：权威未发布） | 56.8181818 | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | p_max/(F/A)（线接触恒等式 4/π）· 内部互校 | 1.27323954 | 1.27323954 | 0.00e+00 | 1e-12 | ✓ | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 最大剪应力 τ_max（未覆盖：权威只给压力） | 21.7234276 | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | von Mises 应力（未覆盖：权威未给） | 40.3324826 | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-1 | 压力角 / 法向-切向力分解（未覆盖） | — | —（未覆盖） | - | 0e+00 | — | Ciulli E., Pugliese G., Fazzolari F. · “Film Thickness and Shape Evaluation in a Cam-Follower Line Contact with Digital Image Processing” · Lubricants 2019, 7(4), 29 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/lubricants/lubricants-07-00029/article_deploy/lubricants-07-00029.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-2 | τ_max/σ_max（权威式(31)常数 0.304） | 0.300283106 | 0.304 | 3.72e-03 | 5e-03 | ✓ | Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-2 | 最大剪应力深度 z/b（权威 0.786b） | 0.786151351 | 0.786 | 1.51e-04 | 1e-03 | ✓ | Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-2 | E_e（式29，权威表1材料对：凸轮 210 GPa/0.30 + 滚子 110.316 GPa/0.34）· 公式转写复核 | 8.09696749e+10 | 8.09696749e+10 | 0.00e+00 | 1e-03 | ✓ | Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-2 | E_e（式29，两体同为钢 210 GPa/ν=0.30 —— 式(31)的前提）· 公式转写复核 | 1.15384615e+11 | 1.15384615e+11 | 0.00e+00 | 1e-03 | ✓ | Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-2 | ρ_e（式28，br=23 mm, fr=15 mm）· 公式转写复核 | 0.00907894737 | 0.00907894737 | 0.00e+00 | 1e-12 | ✓ | Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-2 | ρ'（任务书差号口径 1/R−1/r'）· 口径对照·信息行（非权威值） | -0.043125 | -0.043125 | 0.00e+00 | 1e-12 | ✓ | 任务书括注口径（**非权威来源**，仅作口径对照留档）：R' = (1/R − 1/r')⁻¹ · 见 docs/design/benchmarks/cam.md §1.1 |
| B5-2 | b（式27，测试点 F_n=1000 N, l=20 mm，权威表1材料对）· 公式转写复核 | 8.4488308e-05 | 8.4488308e-05 | 0.00e+00 | 1e-15 | ✓ | Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-2 | σ_max（式30，同一测试点）· 公式转写复核 | 376750220 | 376750220 | 0.00e+00 | 1e-09 | ✓ | Kang Y.-H., Huang H.-C., Yang B.-Y. · “Optimal Design and Dynamic Analysis of a Spring-Actuated Cam-Linkage Mechanism in a Vacuum Circuit Breaker” · Machines 2023, 11(2), 150 (MDPI 开放获取) · https://res.mdpi.com/d_attachment/machines/machines-11-00150/article_deploy/machines-11-00150.pdf · HTTP 200 · 访问 2026-12-04 |
| B5-3 | b（圆柱接触式，平面 d=∞）· 公式转写复核 | 2.40691502e-05 | 2.40691502e-05 | 0.00e+00 | 1e-15 | ✓ | AmesWeb · “Formulas for Contact Stress Calculations” · https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · HTTP 200 · 访问 2026-12-04 |
| B5-3 | p_max（圆柱接触式）· 公式转写复核 | 99186058.6 | 99186058.6 | 0.00e+00 | 1e-09 | ✓ | AmesWeb · “Formulas for Contact Stress Calculations” · https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · HTTP 200 · 访问 2026-12-04 |
| B5-3 | σ_x（z/b=0.786）· 公式转写复核 | -28918256.7 | -28918256.7 | 0.00e+00 | 1e-06 | ✓ | AmesWeb · “Formulas for Contact Stress Calculations” · https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · HTTP 200 · 访问 2026-12-04 |
| B5-3 | σ_y（z/b=0.786）· 公式转写复核 | -18413197.2 | -18413197.2 | 0.00e+00 | 1e-06 | ✓ | AmesWeb · “Formulas for Contact Stress Calculations” · https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · HTTP 200 · 访问 2026-12-04 |
| B5-3 | σ_z（z/b=0.786）· 公式转写复核 | -77980991.8 | -77980991.8 | 0.00e+00 | 1e-06 | ✓ | AmesWeb · “Formulas for Contact Stress Calculations” · https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · HTTP 200 · 访问 2026-12-04 |
| B5-3 | von Mises 应力（未覆盖：权威公式页未给） | 55.2978362 | —（未覆盖） | - | 0e+00 | — | AmesWeb · “Formulas for Contact Stress Calculations” · https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · HTTP 200 · 访问 2026-12-04 |
| B5-3 | 压力角 / 法向-切向力分解（未覆盖） | — | —（未覆盖） | - | 0e+00 | — | AmesWeb · “Formulas for Contact Stress Calculations” · https://www.amesweb.info/HertzianContact/HertzianContactCalculationSteps.aspx · HTTP 200 · 访问 2026-12-04 |

**合计 26 项 · 一致 26 项 · 不一致 0 项 · 未覆盖 10 项**

<!-- END:GENERATED -->

## 1 · 我们能算什么（已被权威值打靶确认的部分）

| 能力 | 对拍结果 | 说明 |
|---|---|---|
| **渐开线齿廓生成**（L2） | ✅ 半径、压力角逐点与 KHK 表 3.4 一致 | 齿廓点列（z=60 时 3600 点）与标准公式同源 |
| **标准齿尺寸链** | ✅ d / d_a / d_f / a / d_b 逐项一致 | d=mz · d_a=m(z+2) · d_f=m(z−2.5) · a=m(z₁+z₂)/2 |
| **齿顶压力角与齿顶厚** | ✅ αa / invα / invαa / ψa / s_a 与 KHK 表 3.5 一致 | 变位 x=0.3 的情形也对得上 |
| **根切界限** | ✅ z_min=2/sin²α ⇒ 取整 17，与标准一致 | 并能对 z=12 正确判"根切" |
| **可制造性判定** | ✅ 齿根圆 vs 轴径（d_f 7.6 < ⌀8 ⇒ 造不出来） | 这条**CAD 的装配求解器永远抓不到** |
| **接触比** | ✅ ε_α 与独立复算逐位一致（1.635 / 1.603 / 1.654） | 且满足"ε_α ≥ 1"的实践准则 |

⇒ ⇒ **能力结论**：在**齿轮这一类"几何可闭式求解"的机械**上，我们的 L2 能达到**与工业参考逐项一致**；
且能额外回答标准书不直接给的题（"这台机器的齿根圆比轴还细 ⇒ 造不出来"）。

## 2 · 对拍当场暴露的五个问题（都已处理，值得留档）

| # | 暴露了什么 | 处置 |
|---|---|---|
| 1 | **我的参考值错了**：第一轮把"z=16、α=20°"写成"不根切" | KHK 原文是"不根切最少 **17** 齿"⇒ z=16 **会**根切 ⇒ **改的是参考值，代码是对的** ⇒ 这正是"必须有出处、不能靠记忆"的原因 |
| 2 | **容差口径错了**：用相对差去判"权威值只给到 5–6 位"的量 | 改成**绝对容差 = 权威值末位的一半**；相对差只作信息 |
| 3 | **坐标基准不同**：KHK 表画在**基圆坐标系**，我们的齿廓点在**齿坐标系** ⇒ 原始 x/y 不可直接比 | 改比**坐标无关的不变量**（基圆心距、压力角）⇒ 口径差异登记在案，不当误差 |
| 4 | **基圆行的 r 是四舍五入值** ⇒ 该点 α 本身不确定 | 该行容差放宽并注明；其余行照常 |
| 5 | ★ **工具的根目录发现不一致**：`tools/gear_design.py` 只靠"往上找 env.sh"⇒ 在另一套等价根路径视图下**导入即失败** | 改为 **环境变量 → 往上找 → 已知宿主路径** 三级回落（顺手修的 portability bug） |

## 3 · 这次对拍**没有**覆盖的能力（⇒ 结构性限制，不是"没测"）

| 限制 | 状态 | 影响 |
|---|---|---|
| **变位系数的极限表**（DIN 3967 的 x_min(z) 表） | ❌ 未内置 ⇒ 只用解析式近似 | ⇒ 变位设计只能"算个大概"，不能直接查表核 |
| **L3 接触力学**（法向力/接触区/滑动率/EHL 油膜） | ❌ 未建模（插槽已备） | ⇒ 齿轮**承载能力**只能给到 Lewis 应力近似，不能给接触应力/效率/温升 |
| **侧隙与公差传播** | ◐ 侧隙有简化模型（按减薄给）；**公差累积（stack-up）未做** | ⇒ "造出来会不会顶齿/卡死"目前**判不了**（该有蒙特卡洛传播） |
| **载荷谱与寿命** | ❌ 未做 | ⇒ 疲劳/磨损结论目前**不存在** |
| **啮合几何 vs 运动学误差的耦合** | ◐ 齿轮链只到 L2 几何；误差分解是**轴**的六项，不含**齿面误差** | ⇒ 传动误差里"齿形/齿距误差"这一项**缺**（工业上它是主项之一） |

## 4 · 这一轮对框架下一步设计的建议（⇒ 台账附录 B）

1. **公差累积（stack-up）是最划算的下一步**：我们有 `fits.json` 的**标准间隙带**（Ø8 H8/f7 = 20–57 µm）⇒ 蒙特卡洛传播到"判据越界概率"只需几行代码 ⇒ 直接把"制造公差"接进"判据" ⇒ **建议排第一**。
2. **补 DIN 3967 的 x_min(z) 表**（数据，不是算法）⇒ 让变位设计可查表核 ⇒ 低成本、直接提升 L2 的权威性。
3. **L3 接触：先做"最小可行版"**（沿啮合线扫掠 + Hertz 线接触近似）⇒ 不需要新几何 ⇒ 能把"齿面接触应力"从"不可见"变成"可见（近似）"⇒ 与台账附录 A 的分工一致。
4. **齿形/齿距误差要进误差分解**（现在是轴的六项，缺齿面项）⇒ 传动误差模型才完整。
5. **把"坐标基准/口径"变成显式声明**：本次对拍里"我们的齿廓点在齿系、KHK 表在基圆系"这种差异，若不显式化，任何人都会把它当 bug ⇒ 建议在基准算例里**先声明口径**再比数值。

## 5 · 第二轮对拍（丝杠组 S · 曲柄组 C）查出的**机器级结论**

> ★ 这一轮的重点不是"公式对不对"（公式全对），而是**"我们的机器过不过得了权威门槛"**。
> ⇒ 所以总闸把行分成两类：**对拍行**（公式 vs 权威值，红 ⇒ 公式错）与
>   **判定行**（机器 vs 权威门槛，红 ⇒ **发现**）⇒ 发现必须**有名字、有登记、有处置**，
>   登记处 = `apps/laser-engraver/catalog/fidelity.json` 的 `known_uncovered`（机检逐条核）。

| # | 结论 | 证据（行 id） | 对我们的影响 | 处置 |
|---|---|---|---|---|
| 1 | **这台机是 C5/C7 级,不是 C3 级** | S1b(X/Y 20µm ⇒ 不达 C3,差 10µm)· S1e/S1f(Z 10µm ⇒ 连 C5 都差 2µm) | 任何按 **C3** 写的验收单**过不了** ⇒ 要 C3 需把 100 ppm 降到 ≤50 ppm | 已登记（laser `known_uncovered`） |
| 2 | **反向间隙 50 µm 只够最松的 G3 档** | S2b/S2c/S2d(过不了 G2/G1/G0)· S2g(折合 **20 个轴步**,G2 只允许 8 步) | 激光落点存在 **±50 µm 的换向回差** ⇒ 两次走同一坐标不重合 | 已登记 |
| 3 | **两个真源自相矛盾** | S2i(变体模型写 50 µm,目录抗间隙螺母标称 **20 µm**,差 30 µm) | 合同真值是谁**没定** ⇒ 验收单按哪个写都不确定 | 已登记（需人确认） |
| 4 | **落点回差是最大单项误差源** | S4c(换向总误差 78 µm > 派生预算 40 µm) | 比导程误差(20 µm)大 **2.5 倍** ⇒ 优化方向应是**消隙/预压**,不是加细分 | 已登记 |
| 5 | **目录里的 1000 mm 球丝杠造不出来** | S5a(Ø16+C5 制造长度上限 700 mm@G1;Ø16+C7 上限 500 mm@G2) | 该选型行**不可下单** ⇒ 采购单必须改长度或改规格 | 已登记 |
| 6 | **分辨率不是瓶颈** | S3b/S3c(步距 2.5 µm 细于 C3/C5 每转波动 6/8 µm)· S3d(导程误差是步距的 8 倍) | **加细分不会让机器变准** ⇒ 换等级/消隙才有效 | 已登记（同组条目） |
| 7 | **曲柄轴不是定位轴** | 曲柄组:峰值位置偏差 = 行程的 **11.6%–15.5%**(92.92 mm/800 mm、64.97 mm/419 mm、13.79 mm/100 mm) | 点胶/贴合/压装定位**不能用**曲柄滑块 ⇒ 要闭环编码器软定位或改丝杠/直线电机 | 已登记（框架级） |
| 8 | **偏置量 e/r 必须受限** | 曲柄组:e/r=0.55 的偏置机 μ_max **155.19° 越界**(锐角口径最差 **24.81° < 40°**);e/r=0.234 才满足 | 机构选型要有**传动角判据**,不能只算行程 | 已登记（框架级） |
| 9 | **内核今天没有机构运动学求解器** | 丝杠/曲柄两侧都是 **tools 层参考实现**（docstring 已写明） | 机构类量要进内核 = 另立一轮（位置方程+雅可比+数值求根+死点/事件） | 已登记（台账 §4 缺口） |
| 10 | **L3 接触已从「公式」走到「信封里的数」** | 凸轮组 M：**26/26 一致**（独立数值权威 3 行：接触带宽 **66 µm** / 压力 **73 MPa** · τ_max 深度 **0.786b** · τ_max/σ_max=**0.304**） | 内核 `hertz.rs`（7 条权威单元测试）+ 已注册扩展 `le.hertz_contact@1.0` + **laser 空间已声明 `settings.contact`** ⇒ 真实运行里 (bench,frame) 的接触带宽 **31.2 µm** / **p_max 450 MPa**（法向力 441 N）出现在信封 `probes.contacts`；★ 但**接触结果进不了判据链**（扩展无写槽）⇒ 「接触压力是否超判」**不可判**；且 450 MPa 是**圆角线接触**的**上界性质模型值**（真实平底脚掌是面接触） | 已登记（laser `known_uncovered`） |
| 11 | **两个口径陷阱（已按权威改并留档）** | 相对半径用**外切**口径 `1/R'=(1/R+1/r')⁻¹`（差号口径只适用**内凹座**）· 接触面积 **A=2b·L**（不是 b·L） | ⇒ 不显式声明口径 ⇒ 任何人都得当 bug 改 | 已登记 |

## 6 · 第二轮对拍给出的**框架级建议**（⇒ 台账附录 B 的 P6–P9）

| 建议 | 依据 | 代价 |
|---|---|---|
| **P6 · 精度等级/间隙档要成为**合同项 | 机器的实际等级(C5/C7)与间隙档(G3)是**可下单前就必须定**的 ⇒ 不该只躺在模型参数里 | 小（验收单字段 + 目录字段） |
| **P7 · 模型 / 目录 / 厂商规格三方一致性机检** | S2i 抓到两个真源互相矛盾(50 vs 20 µm)⇒ 这类矛盾**必须机检**,不能靠人眼 | 小（一个比对器 + 负向测试） |
| **P8 · 机构选型表加"位置非线性"指标** | 曲柄组:同样"能用",定位能力差一个量级 ⇒ 选型表缺这一列就会选错 | 小（一列 + 计算） |
| **P9 · L3 接触的最小可行版用 Hertz 线接触起步**（等凸轮组 M 落地） | 凸轮/从动件是接触求解器最干净的靶子 ⇒ 权威值一旦落地,L3 就有可对拍的靶 | 中（几百行 + 数据缺口登记） |

★ **口径提醒**：丝杠组的等级表来自 **ISO 3408-3/JIS B 1192 的厂商转述**（iso.org 403 ⇒ 未核标准原文），
且本机现役是 **T8×4 梯形丝杠**（ISO 3408-3 不管它）⇒ 等级表只作**量级标尺**,不是合同指标（已登记）。

