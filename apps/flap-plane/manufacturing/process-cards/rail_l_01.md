# 工艺卡 · rail_l_01(左侧梁)

- 材料:桦木胶合板 3 mm(180×180 幅面)
- 工艺:CO2 激光切割(切割路径 = DXF,无割缝补偿;EXP-M1 口径)
- 数量:1
- 切割文件:`sheets/rail_l_01.dxf`(源树冻结副本;sha256 见 catalog/cad-manifest.json)

## 关键尺寸

- 板厚:3.0 mm(自由公差 ±0.2 mm,工程经验 [估])
- 轮廓:tabbed_rect(w=103.0 × h=42.0;原点 [-45.0, 21.0, 60.0])
- 矩形孔 7 处:
  - window_gt_out(rect):u=34.0 v=0.0 w=6.0 h=26.5
  - window_gt_d(rect):u=64.0 v=0.0 w=7.0 h=14.5
  - mortise_motor_mount(rect):u=2.15 v=32.15 w=2.7 h=5.7
  - mortise_nose_beam(rect):u=87.15 v=6.15 w=2.7 h=5.7
  - mortise_tail_beam(rect):u=0.65 v=6.15 w=2.7 h=5.7
  - mortise_mid_wall(rect):u=42.15 v=12.05 w=2.7 h=5.7
  - c_shaft_clearance(rect):u=28.0 v=0.0 w=43.5 h=10.4
- 圆孔 1 处:
  - bore_wheel_axle(circle):u=60.0 v=38.0 d=3.0

## 检验方法

1. 切割后**卡尺核对板厚**(3.0 ±0.2 mm)与孔径(圆孔按 H7/让位口径,见 design/parts.json holes);
2. **配合件试装**:过盈/间隙按 `docs/配合表.md` 口径(源树文档;榫卯过盈 0.05~0.15 mm、销孔自由量 ≤0.20 mm);
3. 与几何门禁报告对账:`manufacturing/geom-gate/report.json`(交集体积 ≤ 允许量,B18 同口径);
4. 判据挂钩:本件尺寸进 `design/*.json` 真源 ⇒ 改尺寸必须回真源重生成(冻结副本纪律)。
