# 工艺卡 · bay_01(电池仓托盘)

- 材料:桦木胶合板 3 mm(180×180 幅面)
- 工艺:CO2 激光切割(切割路径 = DXF,无割缝补偿;EXP-M1 口径)
- 数量:1
- 切割文件:`sheets/bay_01.dxf`(源树冻结副本;sha256 见 catalog/cad-manifest.json)

## 关键尺寸

- 板厚:3.0 mm(自由公差 ±0.2 mm,工程经验 [估])
- 轮廓:rect(w=34.0 × h=58.0;原点 [-34.0, -50.0, 63.0])
- 矩形孔 1 处:
  - cell_slot(rect):u=1.4 v=1.15 w=29.2 h=50.7
- 圆孔 2 处:
  - dowel_clear(circle):u=4.0 v=54.5 d=3.2
  - dowel_clear(circle):u=17.0 v=54.5 d=3.2

## 检验方法

1. 切割后**卡尺核对板厚**(3.0 ±0.2 mm)与孔径(圆孔按 H7/让位口径,见 design/parts.json holes);
2. **配合件试装**:过盈/间隙按 `docs/配合表.md` 口径(源树文档;榫卯过盈 0.05~0.15 mm、销孔自由量 ≤0.20 mm);
3. 与几何门禁报告对账:`manufacturing/geom-gate/report.json`(交集体积 ≤ 允许量,B18 同口径);
4. 判据挂钩:本件尺寸进 `design/*.json` 真源 ⇒ 改尺寸必须回真源重生成(冻结副本纪律)。
