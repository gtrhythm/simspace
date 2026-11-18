# 媒体产物:误差曲线(视频 + 动画图)+ 装配几何(DXF / STL / OBJ)

> **这两个产物是什么**:把仿真跑出来的**逐步误差**画成曲线,一眼看清
> **三种配置的差别** —— 这是整个项目的核心结论的可视化。
>
> **怎么重新生成**(不需要任何外部工具,只要内核 + ffmpeg):
>
> ```bash
> cd /opt/simspace
> cargo build --release --manifest-path kernel-rs/Cargo.toml
> OUT=apps/laser-engraver/media
> ./kernel-rs/target/release/le_video --out $OUT --steps 30000 --frames 300
> ffmpeg -hide_banner -loglevel error -y -framerate 30 -i $OUT/frames/frame_%04d.ppm \\
>        -c:v libx264 -pix_fmt yuv420p -crf 23 $OUT/error-curves.mp4
> rm -rf $OUT/frames        # 帧很占地方(300 张 ≈ 450 MB);mp4 只要 70 KB
> ```

| 产物 | 路径 | 大小 | 怎么用 |
|---|---|---|---|
| **动画图(SVG,带文字标注)** | [`error-curves.svg`](./error-curves.svg) | ~100 KB | 浏览器打开 ⇒ 曲线会**自己画出来**(SMIL 动画);可缩放、可嵌进文档 |
| **视频(mp4)** | [`error-curves.mp4`](./error-curves.mp4) | ~70 KB | 10 秒 · 960×540 · 30 fps;没有文字 ⇒ 颜色对照下面这张表看 |

## 曲线怎么读

| 颜色 | 配置 | 全程最大误差 | 判据结论 |
|---|---|---|---|
| 🔵 **蓝** | 闭环 + 装了投影头 | **0.058 mm** | **成立**(≤ 0.1 mm) |
| 🟠 **橙** | 闭环,**拆掉投影头** | **0.153 mm** | **不成立** |
| 🔴 **红** | **开环**(不标定)+ 大机器 500 mm | **0.197 mm** | **不成立** |
| 红色虚线 | —— | **0.1 mm** | 判定阈值 |

### 图上那些"台阶"和"尖刺"是什么

| 形状 | 是什么 | 对应现实 |
|---|---|---|
| 橙线的**台阶** | 每 50 mm 触发一次标定 ⇒ 误差被压回去一截 | 标定的效果(走 50 mm 就校正一次) |
| 橙线的**尖刺** | 换向瞬间失动量张开(0.05 mm) | 丝杠/同步带的换向间隙 |
| 红线的**平滑上升** | 导程误差 + 热膨胀**累积**(没有标定去抵消) | **这就是"累积误差"** |
| 蓝线基本平 | 标定 + 投影头把姿态偏置扣掉了 ⇒ 只剩噪声底 | **闭环守住 0.1 mm** |

> ★ **一句话**:蓝线在阈值下,另两条越线 ⇒
> **"投影头 + 周期性标定"不是锦上添花,是 0.1 mm 的必要条件。**

## 数据从哪来

- 三个配置在**进程内**各跑 30,000 步(= 60 s 机器时间),用 `snapshots` 探针取逐步状态;
- 抽的是 `err_abs@pair`(**四条轴取最大**,因为 `err_abs` 已经是绝对值 ⇒ `max` 聚合就是"全程最大误差");
- 工具:[`kernel-rs/src/bin/le_video.rs`](../../../kernel-rs/src/bin/le_video.rs);
  ⚠ 读信封里的快照块要先 `json::normalize`(块是**预渲染**的 `Json::Raw`)—— 这是个容易踩的坑。

---

# 装配几何(DXF · STL · OBJ)

> **这些是什么**:这台机器的**装配图** —— 二维(俯视 + 侧视)与三维(示意体块)。
> **尺寸不是重画的**:全部取自 [`kernel-rs/src/machine_layout.rs`](../../../kernel-rs/src/machine_layout.rs)
> ⇒ 与 [`docs/bom-and-dimensions.md`](../docs/bom-and-dimensions.md) 的表、
> `machine_dim` 的推算是**同一个数**。

```bash
cd /opt/simspace
cargo build --release --manifest-path kernel-rs/Cargo.toml
OUT=apps/laser-engraver/media
./kernel-rs/target/release/machine_dxf  --out $OUT            # 二维:DXF + SVG
./kernel-rs/target/release/machine_model --out $OUT            # 三维:STL + OBJ + 等轴 SVG
# 换一台机器(行程改一下,图跟着变)
./kernel-rs/target/release/machine_model --out $OUT --travel-x 0.2 --travel-y 0.2 --travel-z 0.1
```

| 产物 | 路径 | 大小 | 怎么用 |
|---|---|---|---|
| **二维装配图(DXF R12)** | [`machine-layout.dxf`](./machine-layout.dxf) | ~7 KB | 任何 CAD 都能打开;图层分 `OUTLINE/RAIL/SCREW/HEAD/TARGET/DIM/TEXT` |
| **二维装配图(SVG)** | [`machine-layout.svg`](./machine-layout.svg) | ~8 KB | 浏览器直接开;俯视图 + 侧视图(X–Z)+ 行程标注 |
| **三维示意装配(二进制 STL)** | [`machine-model.stl`](./machine-model.stl) | ~14 KB | 276 个三角面;FreeCAD / Blender / 切片软件都能开 |
| **三维示意装配(OBJ)** | [`machine-model.obj`](./machine-model.obj) | ~40 KB | 同样内容,文本格式(可 diff、可手改) |
| **三维等轴预览(SVG)** | [`machine-model.svg`](./machine-model.svg) | ~23 KB | 不用装任何软件就能看:线框 + 图例 |
| **三维等轴预览(PNG)** | [`machine-model.png`](./machine-model.png) | ~165 KB | 1400×950 的位图版(贴文档/发消息用) |
| **二维装配图(PNG)** | [`machine-layout.png`](./machine-layout.png) | ~39 KB | 1400×762 的位图版 |

## ⚠️ 诚实表(它**不是**什么)

| 它**不是** | 为什么 | 怎么办 |
|---|---|---|
| **STEP / 工程图** | 本机**没有 CAD 内核**(FreeCAD / OpenSCAD / Blender / OpenCascade 都没有)⇒ 手写几何正确的 B-Rep 不现实 | 在装了 CAD 的机器上把 STL 导入再参数化画 |
| **零件级装配**(孔位 / 倒角 / 螺纹 / 配合) | 现在只画了**主要体块**:床身 · 立柱 · Y/X 导轨 · 横梁 · 丝杠 · Z 立板与滑块 · 激光头 · 相机 · 投影头 · 旋转台 | 细节留给 CAD(几何外置,ADR-0031/0034) |
| **运动的 3D 动画** | 模型是**静态**的 | 运动仿真在框架里(见上面的误差曲线视频) |

## 踩过的坑(记下来,免得再踩)

| 坑 | 现象 | 修法 |
|---|---|---|
| **单位换算写重** | `mm()` 之后又 `* 1000` ⇒ 图纸宽 700 m ⇒ SVG 被压成 760×1 px 的细条 | 换算只做一次;画布像素与图纸单位分开算 |
| ★ **图片长宽比 > 200:1** | **模型接口直接报 400**(`image's aspect ratio exceeds 200:1`)⇒ 上一轮 session 就是死在这儿 | 出图后**先看尺寸**再送进模型;细长图先裁/加白边 |
| **SVG 的 viewBox 原点** | 图纸 y 向上、SVG y 向下 ⇒ 用图纸原点当 viewBox 会裁掉一半 | 先翻转,viewBox 用 `(0,0)` |
| **等轴测的 z 方向** | z 越高 ⇒ 屏幕 y 越小;映射写反 ⇒ 整个模型倒过来 | `sy = 0.5(x+y) - z`,再用 `y_screen = (sy - min_y)·scale` |
| **STL 的法线/顶点用 f64** | 文件长度翻倍、格式不合法(很多软件直接拒绝打开) | STL 一律 **f32** |

## 没有的东西(诚实表)

| 没有 | 为什么 | 怎么办 |
|---|---|---|
| **三维装配动画**(模型在运动) | 需要 CAD 渲染(本机没有 FreeCAD/OpenSCAD)⇒ 见 [T-5](../TODO.md) | 用静态 STL/OBJ + 本目录的等轴预览 |
| **刀路的三维可视化** | 同上 | SVG 里可加俯视刀路(数据是现成的) |
| **帧里的文字标注** | 没写点阵字体 | 文字版看 SVG;mp4 的颜色对照上面的表 |

---

# 由**定义**生成的视觉模型(`visual-model.*`)—— 与 `machine-model.*` 的区别

> **一句话**:`machine-model.*` 是**手写参考实现**(内核 [`machine_model.rs`](../../../kernel-rs/src/bin/machine_model.rs),
> 尺寸从 `machine_layout.rs` 取,但几何与配色写死在代码里);`visual-model.*` 是**从空间定义 + 映射表生成**的
> —— 尺寸、位置、颜色、件的角色都写在
> [`space/le-engraver.json`](../space/le-engraver.json) 与 [`catalog/visual-map.json`](../catalog/visual-map.json) 里。
> ⇒ **视觉不再是"另一份几何"**:改定义 ⇒ 图跟着变;改变体 ⇒ 图也跟着变。

```bash
cd /opt/simspace
cargo build --release --manifest-path kernel-rs/Cargo.toml
OUT=apps/laser-engraver/media
# 基准档(200/200/100 mm 的那台机)
./kernel-rs/target/release/visual_model --out $OUT \
  --space apps/laser-engraver/space/le-engraver.json \
  --map  apps/laser-engraver/catalog/visual-map.json
# 大件档(500/500/500 mm):几何 = 空间定义 × 变体
./kernel-rs/target/release/visual_model --out $OUT \
  --space apps/laser-engraver/space/le-engraver.json \
  --map  apps/laser-engraver/catalog/visual-map.json \
  --variant apps/laser-engraver/variants/visual-large-500.json
```

| 产物 | 路径 | 说明 |
|---|---|---|
| **定义生成的 STL** | [`visual-model.stl`](./visual-model.stl) | 基准档;三角网格,任何 CAD/切片软件能开 |
| **定义生成的 OBJ** | [`visual-model.obj`](./visual-model.obj) | 同上,文本格式(可 diff) |
| **定义生成的等轴 SVG** | [`visual-model.svg`](./visual-model.svg) | 线框预览;带每件的尺寸/锚点说明 |
| **大件档 STL** | [`visual-model-visual-large-500.stl`](./visual-model-visual-large-500.stl) | 500 mm 档(床身 620×620、导轨 800、丝杠 700) |
| **大件档 OBJ** | [`visual-model-visual-large-500.obj`](./visual-model-visual-large-500.obj) | 同上 |
| **大件档等轴 SVG** | [`visual-model-visual-large-500.svg`](./visual-model-visual-large-500.svg) | 同上 |

## 三条要记住的规矩

| 规矩 | 为什么 |
|---|---|
| **几何是「空间定义 × 变体」的函数** | 成员级几何随 `variants/*.json` 的属性覆盖变;装配件级几何随 `visual-map.json` 的 `variants` 段变 ⇒ 两个档的图与各自的行程一致 |
| **锚点(anchor)**:装配件的 `offset` 默认是**底面**相对成员 z=0 平面的偏移(`anchor: "base"`),不是中心 | 之前按中心算 ⇒ 床身从 z=−10 mm 起(穿到台面以下) |
| **本体件不重复画**(`kind: "own"` vs `"assembly"`) | 成员本体与装配件重叠 ⇒ 画出来自相矛盾;映射表的 `members` 段声明每个成员要不要单独画本体 |

## 诚实边界

| 它**不是** | 为什么 |
|---|---|
| STEP / 工程图 | 本机没有 CAD 内核(ADR-0031/0034:几何全部外置)⇒ 只承诺"外形" |
| 零件级装配(孔位/倒角/螺纹/配合) | 只画主要体块 |
| 运动的 3D 动画 | 模型是静态的;运动仿真在框架里(见上面的误差曲线视频) |
| 渲染级材质/光照 | 只有单色块;颜色是**确定性取值**(同一 part_id 永远是同一颜色),不是外观真源 |

## 预览图(PNG)

| 产物 | 说明 |
|---|---|
| [`visual-model.png`](./visual-model.png) | 基准档(200/200/100 mm)的**光栅预览** |
| [`visual-model-visual-large-500.png`](./visual-model-visual-large-500.png) | 大件档(500 mm)的光栅预览 |

- **重建命令**(仓库根目录):
  ```bash
  ./kernel-rs/target/release/visual_model --variant apps/laser-engraver/variants/visual-large-500.json
  python3 apps/laser-engraver/tools/preview_stl.py \
      apps/laser-engraver/media/visual-model.stl \
      apps/laser-engraver/media/visual-model.png
  ```
- ⚠ **PNG 只是预览,不是权威产物**:权威产物是 STL / OBJ / SVG(由 `visual_model` 生成);
  PNG 由 `tools/preview_stl.py`(等轴测 + 画家算法,颜色取自 OBJ 的 `o` 行注释)光栅化而来,
  **存在画家算法的遮挡误差**,不可用于测量或判定。
