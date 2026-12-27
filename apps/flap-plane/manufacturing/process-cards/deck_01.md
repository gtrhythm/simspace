# 工艺卡 · deck_01(机身平台)

- 材料:桦木胶合板 3 mm(180×180 幅面)
- 工艺:CO2 激光切割(切割路径 = DXF,无割缝补偿;EXP-M1 口径)
- 数量:1
- 切割文件:`sheets/deck_01.dxf`(源树冻结副本;sha256 见 catalog/cad-manifest.json)

## 关键尺寸

- 板厚:3.0 mm(自由公差 ±0.2 mm,工程经验 [估])
- 轮廓:rect(w=90.0 × h=100.0;原点 [-45.0, -50.0, 60.0])
- 矩形孔 13 处:
  - window_gear_mid(rect):u=3.0 v=29.0 w=8.0 h=42.0
  - window_gear_out(rect):u=33.0 v=55.0 w=7.0 h=37.0
  - window_gear_e(rect):u=63.0 v=30.0 w=7.0 h=40.0
  - mortise_rail_l_1(rect):u=12.15 v=71.15 w=5.7 h=2.7
  - mortise_rail_l_3(rect):u=72.15 v=71.15 w=5.7 h=2.7
  - mortise_rail_r_1(rect):u=12.15 v=26.15 w=5.7 h=2.7
  - mortise_rail_r_2(rect):u=42.15 v=26.15 w=5.7 h=2.7
  - mortise_rail_r_3(rect):u=72.15 v=26.15 w=5.7 h=2.7
  - mortise_pylon_l_a(rect):u=73.15 v=88.65 w=5.7 h=2.7
  - mortise_pylon_l_b(rect):u=82.15 v=88.65 w=5.7 h=2.7
  - mortise_pylon_r_a(rect):u=73.15 v=8.65 w=5.7 h=2.7
  - mortise_pylon_r_b(rect):u=82.15 v=8.65 w=5.7 h=2.7
  - window_gear_bevel_drive(rect):u=76.5 v=32.0 w=7.0 h=38.0
- 圆孔 2 处:
  - dowel_batt_1(circle):u=15.0 v=54.5 d=3.0
  - dowel_batt_2(circle):u=28.0 v=54.5 d=3.0

## 检验方法

1. 切割后**卡尺核对板厚**(3.0 ±0.2 mm)与孔径(圆孔按 H7/让位口径,见 design/parts.json holes);
2. **配合件试装**:过盈/间隙按 `docs/配合表.md` 口径(源树文档;榫卯过盈 0.05~0.15 mm、销孔自由量 ≤0.20 mm);
3. 与几何门禁报告对账:`manufacturing/geom-gate/report.json`(交集体积 ≤ 允许量,B18 同口径);
4. 判据挂钩:本件尺寸进 `design/*.json` 真源 ⇒ 改尺寸必须回真源重生成(冻结副本纪律)。
