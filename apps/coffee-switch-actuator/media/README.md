# media —— 使用说明视频(设计说明动画)

> **一句话**:一段 **41 秒 / 20 fps / 960×540** 的说明动画,把"这台机器怎么工作"讲清楚。
>
> ⚠ **这是"设计说明动画",不是实拍视频**:画面里的每个数字都来自
> [`../tools/budget.py`](../tools/budget.py) 的**仿真轨迹**
> (出力上限 / 行程 / 力曲线 / 停机时间),**波形面的形状是示意**
> ——真实形状要靠标定学出来(见决策表 §6 的 Q2)。

## 文件

| 文件 | 是什么 | 大小 |
|---|---|---|
| `usage-demo.mp4` | 主视频(H.264 / yuv420p / CRF 20) | ~1 MB |
| `usage-demo.gif` | 轻量版(12 fps / 640 px,方便塞进文档或聊天) | ~2 MB |
| `frames/` | 逐帧 PNG(820 帧)—— 想改配色/文案时改 `tools/gen_video.py` 再重渲 | ~25 MB |

## 五个场景

| # | 时长 | 讲什么 | 关键画面 |
|---|---|---|---|
| ① 布局总览 | 7 s | 顶面布局:落点全在后侧、导轨越过前缘 20 mm、重件集中在后 100 mm | 俯视图 + 布局要点 |
| ② 机构原理 | 9 s | 弹性压指骑在波形面上,**蹭过峰就翻档**;旁边是波形面的阻力曲线(= 电流曲线) | 侧视剖面 + 阻力曲线 |
| ③ 三个动作 | 11 s | 开 / 关 各一个 3.5 N 的力包;**复位是一条 0 N 的平线** | 三个动作依次播 + 力曲线 |
| ④ 示教标定 | 8 s | 装机时慢扫行程,电流曲线上两个尖峰 = 两个翻档点,谷底 = 中位 | 标定曲线 + 存入 NVM 的三个坐标 |
| ⑤ 堵转保护 | 6 s | 开关卡死:电流被顶在限流值 ⇒ 判堵转 ⇒ 停;峰值力 9.0 N < 12 N | 电流曲线 + 停机读数 |

## 怎么重新生成

```bash
cd /opt/simspace/apps/coffee-switch-actuator

# 用推荐方案渲染(默认 J:同步带 + NEMA17 步进)
python3 tools/gen_video.py

# 换一个方案
python3 tools/gen_video.py --variant B-rack-n20-slide

# 只出帧(不调 ffmpeg,便于先看效果)
python3 tools/gen_video.py --frames-only
```

★ **动画不是画出来的**:`tools/gen_video.py` 直接调用 `tools/budget.py` 的
`simulate(..., trace=...)` 拿**仿真轨迹**来画 ⇒ 改了模型,视频里的力曲线与停机时间会跟着变。

## 依赖

`numpy` · `matplotlib`(Agg)· `ffmpeg` · `Noto Sans CJK`(系统中文字体)。
**不联网、不装新包** —— 仓库纪律:`tools/` 里只放脚本,内核仍是 Rust。

## 与其它产物的关系

| 产物 | 谁生成 | 能不能改参数重出 |
|---|---|---|
| 本视频 | `tools/gen_video.py` | ✅ 改 `space/cs-actuator.json` 或换变体即可 |
| CAD(STL/DXF/SVG) | `tools/gen_cad.py` | ✅ 同上(参数化) |
| BOM | `docs/bom.csv` | ⚠ 手工维护(与零件目录同步) |
| 空间定义 | `tools/build_space.py` | ✅ 参数真源 |

> ★ **视频不进 git 主仓的惯例**:二进制资产按框架纪律由清单 + sha256 管
> (见 [`../assets/manifest.json`](../assets/manifest.json) 与
> [`../../../docs/design/asset-sources-and-license-manifest.md`](../../../docs/design/asset-sources-and-license-manifest.md))。
> 本目录里的文件都是**程序化生成**的 ⇒ 许可 `CC0-1.0`。

---

## ★ 整体装配文件(一个文件打开看整机)

| 文件 | 是什么 | 怎么用 |
|---|---|---|
| `assembly-model.stl` | **整机装配**(34 120 面,1.7 MB,mm,Z 向上) | 拖进任何看图/切片软件(Windows 3D Viewer / macOS 预览 / Blender / FreeCAD / PrusaSlicer) |
| `assembly-model.obj` | 同一装配,**按零件分组 + 配色**(18 组) | 配色与本图例一致;Blender/FreeCAD 导入后每组可选中单独编辑 |
| `assembly-model.png` | 整机等轴预览(带标题与图例) | 不用装软件,直接看 |
| `assembly-model-detail.png` | **机构特写**:滑架 / 压指 / 波形面 / 抬起凸轮 | 同上 |
| `assembly-model-mounting.png` | **夹持特写**:后缘挂钩 P3 + 左缘挂扣 P4 + 顶面两个胶垫落点 P1/P2 | 同上 |
| `contact-interface.png` | ★ **接触界面剖面**(Y-Z):弹性压指 / 竖直跟随弹簧 / 侧向弹性座 / 硅胶垫 / 抬起凸轮 + 力的数值 | 同上;由 `tools/gen_contact_figure.py` 生成 |

**怎么重新生成**:`python3 tools/gen_assembly.py`(摆位来自 `docs/layout-and-fixture.md` 与 `tools/gen_cad.py` 的参数表)。

★ **预览为什么用"包络"**:分件 STL 带 CSG 重合面(内部面去不掉),渲染出来是一团 z-fighting 毛刺
⇒ **预览图用包络盒**(干净、不误导);**精确几何在分件 STL / DXF 里**(那是加工用的)。
⇒ 装配 STL/OBJ 用的是**真实分件网格**,可直接在 CAD 里看/量。
