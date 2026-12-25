# media —— TeleHand 可落地 CAD 产物

> **一句话**:本文目录里的每个文件都是 `apps/telehand/tools/gen_cad.py` 从 `catalog/params.json` **参数化生成**的,可以直接下料/打印/装配。

> 生成日期 **2026-12-25** · 打印件 **69** 种 / 切割件 **6** 种 · 自制件总质量 **703 g** · 材料成本 **¥313**(不含紧固件/电机/轴承)


## 文件清单

| 文件 | 是什么 | 材料/工艺 | 怎么用 |
|---|---|---|---|
| `stl/master-palm-plate.stl` | M01 穿戴端掌板(含 5 个输出轴塔) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 132×104×10 mm,体积 44124 mm³,约 48.5 g |
| `stl/shaft-housing.stl` | M02 输出轴座 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×49×28 mm,体积 5609 mm³,约 6.2 g |
| `stl/shaft-tower-thumb.stl` | M02-thumb 输出轴塔(容最大绳鼓) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×45×27 mm,体积 7872 mm³,约 8.7 g |
| `stl/shaft-tower-index.stl` | M02-index 输出轴塔(容最大绳鼓) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×45×27 mm,体积 7872 mm³,约 8.7 g |
| `stl/shaft-tower-middle.stl` | M02-middle 输出轴塔(容最大绳鼓) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×45×27 mm,体积 7872 mm³,约 8.7 g |
| `stl/shaft-tower-ring.stl` | M02-ring 输出轴塔(容最大绳鼓) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×45×27 mm,体积 7872 mm³,约 8.7 g |
| `stl/shaft-tower-pinky.stl` | M02-pinky 输出轴塔(容最大绳鼓) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×45×27 mm,体积 7872 mm³,约 8.7 g |
| `stl/shaft-drum-thumb.stl` | M03 输出轴卷筒(thumb) 绳鼓 r=16.67 + 指令索鼓 r=7 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 16×33×33 mm,体积 5742 mm³,约 6.3 g |
| `stl/shaft-drum-index.stl` | M03 输出轴卷筒(index) 绳鼓 r=12.22 + 指令索鼓 r=7 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 16×24×24 mm,体积 2176 mm³,约 2.4 g |
| `stl/shaft-drum-middle.stl` | M03 输出轴卷筒(middle) 绳鼓 r=12.00 + 指令索鼓 r=7 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 16×24×24 mm,体积 2027 mm³,约 2.2 g |
| `stl/shaft-drum-ring.stl` | M03 输出轴卷筒(ring) 绳鼓 r=12.00 + 指令索鼓 r=7 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 16×24×24 mm,体积 2027 mm³,约 2.2 g |
| `stl/shaft-drum-pinky.stl` | M03 输出轴卷筒(pinky) 绳鼓 r=11.67 + 指令索鼓 r=7 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 16×23×23 mm,体积 1808 mm³,约 2.0 g |
| `stl/clutch-housing.stl` | M04 超越离合器壳(棘爪式) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 7×30×30 mm,体积 2045 mm³,约 2.2 g |
| `stl/clutch-link-rod.stl` | M05 离合棘爪连杆 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 26×6×3 mm,体积 444 mm³,约 0.5 g |
| `stl/assist-housing.stl` | M06 助力壳体 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 34×118×30 mm,体积 28355 mm³,约 31.2 g |
| `stl/tensioner-seat.stl` | M07 恒力张紧器座 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 18×16×20 mm,体积 3787 mm³,约 4.2 g |
| `stl/wrist-strap.stl` | M08 腕带带体 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 253×28×3 mm,体积 13807 mm³,约 15.2 g |
| `stl/sleeve-proximal-thumb.stl` | 指套 proximal/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 30×42×32 mm,体积 36274 mm³,约 39.9 g |
| `stl/sleeve-proximal-index.stl` | 指套 proximal/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 24×42×30 mm,体积 22475 mm³,约 24.7 g |
| `stl/sleeve-proximal-middle.stl` | 指套 proximal/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 25×42×30 mm,体积 24530 mm³,约 27.0 g |
| `stl/sleeve-proximal-ring.stl` | 指套 proximal/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 24×42×30 mm,体积 22475 mm³,约 24.7 g |
| `stl/sleeve-proximal-pinky.stl` | 指套 proximal/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×42×29 mm,体积 18658 mm³,约 20.5 g |
| `stl/sleeve-middle-thumb.stl` | 指套 middle/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 30×21×26 mm,体积 20560 mm³,约 22.6 g |
| `stl/sleeve-middle-index.stl` | 指套 middle/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 24×21×21 mm,体积 12512 mm³,约 13.8 g |
| `stl/sleeve-middle-middle.stl` | 指套 middle/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 25×21×22 mm,体积 13714 mm³,约 15.1 g |
| `stl/sleeve-middle-ring.stl` | 指套 middle/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 24×21×21 mm,体积 12512 mm³,约 13.8 g |
| `stl/sleeve-middle-pinky.stl` | 指套 middle/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×21×19 mm,体积 10276 mm³,约 11.3 g |
| `stl/sleeve-distal-thumb.stl` | 指套 distal/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 30×16×26 mm,体积 15538 mm³,约 17.1 g |
| `stl/sleeve-distal-index.stl` | 指套 distal/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 24×16×21 mm,体积 9478 mm³,约 10.4 g |
| `stl/sleeve-distal-middle.stl` | 指套 distal/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 25×16×22 mm,体积 10384 mm³,约 11.4 g |
| `stl/sleeve-distal-ring.stl` | 指套 distal/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 24×16×21 mm,体积 9478 mm³,约 10.4 g |
| `stl/sleeve-distal-pinky.stl` | 指套 distal/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 22×16×19 mm,体积 7793 mm³,约 8.6 g |
| `stl/tube-clamp.stl` | A01 铝管夹持件 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 28×34×34 mm,体积 5401 mm³,约 5.9 g |
| `stl/joint-yoke.stl` | A02 万向节叉头 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 43×10×18 mm,体积 3419 mm³,约 3.8 g |
| `stl/guide-pulley-bracket.stl` | A03 导向滑轮支架 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 14×33×42 mm,体积 4387 mm³,约 4.8 g |
| `stl/arm-tensioner-seat.stl` | A04 臂节张紧轮座 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 16×12×16 mm,体积 2090 mm³,约 2.3 g |
| `stl/cable-clip.stl` | A05 节间理线卡 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 26×31×31 mm,体积 4150 mm³,约 4.6 g |
| `stl/remote-palm-plate.stl` | R01 远端掌板 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 109×108×10 mm,体积 53242 mm³,约 58.6 g |
| `stl/remote-link-prox-thumb.stl` | 远端指节连杆 prox/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 39×33×6 mm,体积 3928 mm³,约 4.3 g |
| `stl/remote-link-prox-index.stl` | 远端指节连杆 prox/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 46×36×6 mm,体积 4623 mm³,约 5.1 g |
| `stl/remote-link-prox-middle.stl` | 远端指节连杆 prox/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 50×39×6 mm,体积 5087 mm³,约 5.6 g |
| `stl/remote-link-prox-ring.stl` | 远端指节连杆 prox/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 48×37×6 mm,体积 4855 mm³,约 5.3 g |
| `stl/remote-link-prox-pinky.stl` | 远端指节连杆 prox/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 41×34×6 mm,体积 4160 mm³,约 4.6 g |
| `stl/remote-link-mid-thumb.stl` | 远端指节连杆 mid/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 34×21×6 mm,体积 2660 mm³,约 2.9 g |
| `stl/remote-link-mid-index.stl` | 远端指节连杆 mid/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 39×21×6 mm,体积 3076 mm³,约 3.4 g |
| `stl/remote-link-mid-middle.stl` | 远端指节连杆 mid/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 42×21×6 mm,体积 3353 mm³,约 3.7 g |
| `stl/remote-link-mid-ring.stl` | 远端指节连杆 mid/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 40×21×6 mm,体积 3214 mm³,约 3.5 g |
| `stl/remote-link-mid-pinky.stl` | 远端指节连杆 mid/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 35×21×6 mm,体积 2799 mm³,约 3.1 g |
| `stl/remote-link-dist-thumb.stl` | 远端指节连杆 dist/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 29×19×8 mm,体积 2441 mm³,约 2.7 g |
| `stl/remote-link-dist-index.stl` | 远端指节连杆 dist/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 33×20×8 mm,体积 2858 mm³,约 3.1 g |
| `stl/remote-link-dist-middle.stl` | 远端指节连杆 dist/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 35×22×8 mm,体积 3135 mm³,约 3.5 g |
| `stl/remote-link-dist-ring.stl` | 远端指节连杆 dist/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 34×21×8 mm,体积 2996 mm³,约 3.3 g |
| `stl/remote-link-dist-pinky.stl` | 远端指节连杆 dist/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 30×19×8 mm,体积 2580 mm³,约 2.8 g |
| `stl/remote-coupler-a-thumb.stl` | 远端耦合连杆 a/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 41×7×2 mm,体积 594 mm³,约 0.7 g |
| `stl/remote-coupler-a-index.stl` | 远端耦合连杆 a/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 48×7×2 mm,体积 711 mm³,约 0.8 g |
| `stl/remote-coupler-a-middle.stl` | 远端耦合连杆 a/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 53×7×2 mm,体积 790 mm³,约 0.9 g |
| `stl/remote-coupler-a-ring.stl` | 远端耦合连杆 a/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 51×7×2 mm,体积 750 mm³,约 0.8 g |
| `stl/remote-coupler-a-pinky.stl` | 远端耦合连杆 a/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 44×7×2 mm,体积 632 mm³,约 0.7 g |
| `stl/remote-coupler-b-thumb.stl` | 远端耦合连杆 b/thumb | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 24×7×2 mm,体积 306 mm³,约 0.3 g |
| `stl/remote-coupler-b-index.stl` | 远端耦合连杆 b/index | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 30×7×2 mm,体积 397 mm³,约 0.4 g |
| `stl/remote-coupler-b-middle.stl` | 远端耦合连杆 b/middle | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 33×7×2 mm,体积 458 mm³,约 0.5 g |
| `stl/remote-coupler-b-ring.stl` | 远端耦合连杆 b/ring | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 31×7×2 mm,体积 427 mm³,约 0.5 g |
| `stl/remote-coupler-b-pinky.stl` | 远端耦合连杆 b/pinky | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 26×7×2 mm,体积 336 mm³,约 0.4 g |
| `stl/finger-pad-soft.stl` | R27 指垫(软) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 15×13×7 mm,体积 1026 mm³,约 1.1 g |
| `stl/finger-pad-hard.stl` | R28 指垫(硬) | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 15×13×4 mm,体积 680 mm³,约 0.8 g |
| `stl/motor-box.stl` | R29 远端电机盒 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 92×46×34 mm,体积 25335 mm³,约 27.9 g |
| `stl/camera-mount-wrist.stl` | R30 腕部相机座 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 28×30×30 mm,体积 3339 mm³,约 3.7 g |
| `stl/camera-mount-palm.stl` | R31 掌部相机座 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 28×30×12 mm,体积 3056 mm³,约 3.4 g |
| `stl/tension-sensor-mount.stl` | R32 拉力传感器座 | PA-CF/TPU,FDM 打印 | 切片后直接打印;包围盒 28×18×12 mm,体积 3029 mm³,约 3.3 g |
| `dxf/master-backplate.dxf` | D01 穿戴端掌板铝背板 | 铝 6061-T6 3 mm,光纤激光切割 | 1:1 导入激光切割软件;CUT 层=切透,ENGRAVE 层=刻字 |
| `dxf/remote-backplate.dxf` | D02 远端掌板铝背板 | 铝 6061-T6 3 mm,光纤激光切割 | 1:1 导入激光切割软件;CUT 层=切透,ENGRAVE 层=刻字 |
| `dxf/arm-joint-plate.dxf` | D03 万向节叉板 | 铝 6061-T6 3 mm,光纤激光切割 | 1:1 导入激光切割软件;CUT 层=切透,ENGRAVE 层=刻字 |
| `dxf/motor-plate.dxf` | D04 远端电机安装板 | 铝 6061-T6 3 mm,光纤激光切割 | 1:1 导入激光切割软件;CUT 层=切透,ENGRAVE 层=刻字 |
| `dxf/wrist-bracket.dxf` | D05 腕带铝支架 | 铝 6061-T6 3 mm,光纤激光切割 | 1:1 导入激光切割软件;CUT 层=切透,ENGRAVE 层=刻字 |
| `dxf/assist-plate.dxf` | D06 助力模块安装板 | 铝 6061-T6 3 mm,光纤激光切割 | 1:1 导入激光切割软件;CUT 层=切透,ENGRAVE 层=刻字 |
| `assembly.svg` | 带标注总装图(俯视/侧视/弯折节点剖视/指套分解/远端手 + 尺寸链 + 件号表) | 程序生成 | 浏览器直接看;`viewBox 0 0 1860 1360` |
| `assembly.png` | 总装图位图预览(1860 px 宽) | cairosvg 渲染 | 贴文档用 |
| `README.md` | 本文件 | — | — |

## 怎么重新生成

```bash
cd /opt/simspace/apps/telehand
python3 tools/gen_cad.py            # 全量生成
python3 tools/gen_cad.py --check    # 生成 + 全量机检(尺寸对账/干涉/网格/DXF)
```

## 坐标与单位约定

- **单位一律 mm**;STL 为二进制、**Z 向上、原点在零件底面中心**。
- 穿戴端/远端手坐标:**X 横向(拇→小指)、Y 指向指尖、Z 背侧**。
- 传动臂零件坐标:**管轴沿 +X、Z 向上**。
- 打印取向:受力面平行层平面(见 `docs/manufacturing-plan.md` §2.1)。

## 依赖

Python 3.9+ · `numpy`(必需)· `cairosvg`(仅出 PNG,缺了也能跑)。无第三方几何库。

## 与其它产物的关系

| 产物 | 生成者 | 参数来源 |
|---|---|---|
| 本目录 CAD | `tools/gen_cad.py` | `catalog/params.json` |
| `catalog/parts-made.json` | `tools/gen_cad.py` | 同上 + 网格体积 |
| `docs/layout-and-fixture.md` | 手写(尺寸链) | 同上 |
| `docs/bom.csv` | 手写(外购件) | `catalog/parts-*.json` |
