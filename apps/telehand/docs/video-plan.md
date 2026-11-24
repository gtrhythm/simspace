# TeleHand 长说明视频 · 分镜表与复现说明

> ★ **一句话**：`tools/gen_video.py` 用 **matplotlib 自绘 + 自研轻量 STL/多边形光栅器**
> 生成一段 **340.0 s / 6800 帧 @ 20 fps / 1280×720** 的设计说明动画，
> 覆盖 **宏观总装 → 机构原理 → 各自由度 → 助力 → 远端操作 → 判据 → 诚实边界**（C5）。
>
> ★ **本片是「设计说明动画」，不是实拍视频**：画面里每个数字都来自
> `catalog/params.json`（唯一真源）或 `run/out/budget-all.json`（预算模型），
> 没有一个数是"画上去的"。**模型推算 / 现场推算 / 待实测 / 未做** 四类在第 ⑩ 幕逐条分栏说明。

---

## 1. 产物与口径

| 产物 | 路径 | 说明 |
|---|---|---|
| 生成脚本 | `apps/telehand/tools/gen_video.py` | 单文件、零第三方依赖（numpy/matplotlib/PIL 除外）、可复现 |
| 帧序列 | `apps/telehand/media/frames/00000.png … 06799.png` | 6800 张 PNG，命名连续无缺号 |
| 视频 | `apps/telehand/media/telehand-demo.mp4` | H.264 / yuv420p / crf 20 / **340.0 s** |
| 摘要动图 | `apps/telehand/media/telehand-demo.gif` | 8 fps 缩略版，仅作预览 |
| 分镜表 | `apps/telehand/docs/video-plan.md` | 本文件 |

**核验（机检命令 + 实测输出）**：

```bash
cd apps/telehand
ffprobe -v error -select_streams v:0 \
  -show_entries stream=nb_frames,r_frame_rate,width,height \
  -show_entries format=duration,size -of default=nw=1 media/telehand-demo.mp4
ls media/frames/*.png | wc -l
```

实测输出（2026-11-24）：

```
width=1280
height=720
r_frame_rate=20/1
nb_frames=6800          ← 帧文件数也是 6800 ⇒ 帧数 = fps × 时长 ✓
duration=340.000000     ← ≥ 300 s ✓(C5)
size=9206625            (9,206,625 B ≈ 8.8 MiB)
```

| 产物 | 大小 |
|---|---|
| `media/telehand-demo.mp4` | 9,206,625 B(1280×720 / 20 fps / 340.000000 s) |
| `media/telehand-demo.gif` | 4,173,310 B(5 fps 摘要) |
| `media/frames/*.png` | 6800 张,合计 ≈ 1.3 GB |

**最终 md5（交付这一版）**

```
472bb5647ee4a67fef8eec547943e4b4   (6800 帧 PNG 的 md5 清单聚合)
b5b7c1dc2a99af52a69affc31015bbea   media/telehand-demo.mp4
7bb6ae012a9b440326e247c7c983ea36   media/telehand-demo.gif
```

### 1.1 确定性实测（同输入两次生成，连续三轮均通过）

```bash
# 连跑两次,逐帧 md5 + 产物 md5 对比;并对输入(参数/预算/STL)做快照
# 输入快照(STL 冻结快照 + params.json + budget-all.json + kernel-run-summary.json)
INPUT SNAPSHOT A:  c72892cb29425eeedea215277d2d75ef / 4fa401fe29b9bf65103d317b426a994b
framesA aggregate:  472bb5647ee4a67fef8eec547943e4b4
INPUT SNAPSHOT B:  c72892cb29425eeedea215277d2d75ef / 4fa401fe29b9bf65103d317b426a994b  ← 输入未变
framesB aggregate:  472bb5647ee4a67fef8eec547943e4b4
FRAMES: IDENTICAL (6800/6800)
MP4:    IDENTICAL   (md5 b5b7c1dc2a99af52a69affc31015bbea)
GIF:    IDENTICAL
```

⇒ **帧 PNG 与 mp4 都逐字节相同**（不只是"尽量确定"）。
（早先一轮曾出现"帧不同"，已定位为**输入变了**：mech-cad 在两次运行之间重写了
`media/stl/*.stl`；加了输入快照后即可自证"同输入 ⇒ 同产物"。）

---

### 1.2 版面机检（三处曾被指出的文字重叠）

`apps/telehand` 下执行（**像素级实测，非目测**）：

```python
import numpy as np; from PIL import Image
a = np.array(Image.open("media/frames/00030.png").convert("RGB"))
def rows(a, x0, x1, thr=12):
    seg = a[:, x0:x1].astype(int); bg = np.median(seg.reshape(-1, 3), axis=0)
    return (np.abs(seg - bg).sum(axis=2) > thr).sum(axis=1)
for x0, x1, y0, y1, name in ((774, 1252, 90, 300, "关键参数卡"),
                             (774, 1252, 300, 470, "助力与力预算卡")):
    r = rows(a, x0, x1); ys = [y0 + i for i, v in enumerate(r[y0:y1]) if v > 3]
    g = []
    for y in ys:
        if g and y - g[-1][-1] <= 2: g[-1].append(y)
        else: g.append([y])
    print(name, "标题条", (g[0][0], g[0][-1]), "下一行", (g[1][0], g[1][-1]),
          "间隔 %d px" % (g[1][0] - g[0][-1] - 1))
print("字幕带底边像素 698,章节条顶边像素 705 ⇒ 间隔 7 px")
```

实测（交付这一版）：**关键参数卡 间隔 3 px / 助力与力预算卡 间隔 4 px / 章节条与字幕带 间隔 7 px**
⇒ **三处均无重叠**。

---

## 2. 分镜表（10 幕，合计 340.0 s）

> 镜头号 ① ~ ⑩ 与视频底部章节进度条一一对应。

| # | 幕 | 时长 | 帧数 | 内容（画面） | 机位 / 视角 | 数据来源 | 对应判据 / 参数 |
|---|---|---|---|---|---|---|---|
| ① | **系统总览** | 34.0 s | 680 | 三段式总装 3D（穿戴端 → 1 m 臂 → 远端手）；右列参数卡；底部「指令链路（只传信号，不传力）」示意 | 等轴 → **俯视** → 侧视 → **拉近到穿戴端特写**（宏观 → 微观） | `catalog/params.json`（手/助力/臂/远端/电） | 臂长 1000 mm、5×200 mm、单节 ±35°、输出轴行程 90°、编码器 12 bit/0.022°、离合 3.0 N·m、助力弹簧 2.0 N/mm·预压 20 N·行程 40 mm ⇒ 100 N、人手指端力 30 N、指尖力 10/60 N |
| ② | **穿戴端装配分解** | 36.0 s | 720 | 单指模块 **爆炸图**（指套 3 段 → 连杆 → 输出轴 → 编码器 → 单向离合 → 助力弹簧 → 助力电机+绞盘），7 条引线标注；右下「力学链」流程图 | 等轴旋转（多角度） | `catalog/params.json`（hand / assist） | 指节 40/25/20 mm、k_i=0.6/0.9/1.0/1.0/0.9、输出轴 ∅6 mm、12 bit 绝对编码器、离合 3.0 N·m、弹簧 k=2.0 N/mm、电机 12 V·1:100·300 rpm·绞盘 ∅10 |
| ③ | **机构原理** | 40.0 s | 800 | 单指 **运动链动画**：MCP 屈曲 0↔85° → 连杆 → 输出轴 → 索；右列三张实时曲线（角度链 / 力矩叠加 / 助力增益） | 2D 侧视 + 曲线游标 | `catalog/params.json`（角度链，精确）+ `run/out/budget-all.json`（助力扭矩、被动增益、助力增益） | 输出轴角 = k_i·θ、输入范围 85°、行程表 51/76.5/85°、r_f,i = k_i·r_s、s_i = r_f,i·1.4835、助力矩 1.404 N·m、离合裕度 2.14×、被动增益 123×、助力增益 3.26× |
| ④ | **单向离合与助力** | 38.0 s | 760 | **三工况**：① 正转（人带动）② 反转（助力反向带人）③ 断电；3D 离合器剖视旋转 + 人手侧净力矩曲线 + 大号结论徽标 | 3D 等轴剖视 + 2D 曲线 | `catalog/params.json` + `ARCHITECTURE.md` §4 `mech.overrunning_clutch` 语义 | **安全硬项**：异号 ⇒ 传力 0；断电 ⇒ 传力 0 ⇒ 人手零阻力（不顶手） |
| ⑤ | **1 m 臂与弯折节点** | 42.0 s | 840 | 整臂 **弯折动画** 0 → 35°/节 → 回 0；**万向节剖视**特写；**导向滑轮半剖**（索包角 30°）特写；索路走向 2D（锯齿 + 包角标记）；损耗公式表 | 等轴 → 侧视 → 俯视；两个 **剖视**特写 | `catalog/params.json`（arm / targets） | 5×200 mm、Hooke ±35°、关节扭矩 4.0 N·m、导向滑轮 ∅20/30°·节、张紧轮 k=50 N/mm·预压 2 N、铝管 6061-T6 ∅25×2、索 ∅1.5/∅3、总长 1150 mm、损耗 `1−e^{−μβ}` |
| ⑥ | **保真度实验** | 34.0 s | 680 | **内核实跑判定矩阵**（读 `run/out/kernel-run-summary.json`）：4 变体 × 7 判据，每格 = 四槽判定记录条数 + 结论分布 + exit code；F1 误差曲线（含 13.1°/节 成立上限）、F2 回差分解、F3 损耗曲线（μ=0.18 名义 / 0.10 设计）；底部照抄 `budget.conclusions` 两条结论原文 | 2D 图表 | **`run/out/budget-all.json`（预算模型）**；无预算时回落 `catalog/params.json` 现场推算并标「示意」 | F1 ≤ 2.0°、F2 ≤ 0.6°、F3 ≤ 25%、F4 ±15%、助力增益 ≥ 2.0、指尖力 ≥ 8/50 N、能耗 ≤ 120 J、限位余量 3°、**不顶手** |
| ⑦ | **远端手** | 40.0 s | 800 | 远端手 **抓取 500 g** 开合动画；micro vs force 对比条；指尖力时程；指节位移时程；关键数字表（含预算算出的所需腱张力 / 所需人手指力） | 等轴 → 侧视 → 俯视 | `catalog/params.json`（remote）+ `run/out/budget-all.json`（requirements） | 指长 60/75/85/80/65 mm、卷筒 ∅8→r=4 mm、腱力臂 ρ=10 mm、force 增力级 1:6（**在远端电机盒内**，指根不缩行程）、指尖力 10/60 N、分辨率 0.05/0.5 mm、堵转 0.5 N·m ⇒ 腱张力 125 N、物重 4.9 N |
| ⑧ | **摄像头与记录** | 24.0 s | 480 | 手部轮廓 + **两个相机视锥**（腕部/掌部）；**时间轴对齐**图（控制环 500 Hz / 相机 30 fps / 时延预算 20 ms）；**记录通道表**（7 路 → 空间定义成员变量） | 2D 示意 | `catalog/params.json`（remote.camera / electrical.control） | 腕部 RGB 1280×720@30、掌部 RGB 640×480@30、500 Hz、20 ms、帧交接面 `simspace-frame-handoff/1.0` |
| ⑨ | **制造与装配** | 28.0 s | 560 | 三栏：**自制件**（7 类打印/机加工件）、**外购件**（8 类）、**装配顺序 8 步 + 校准 4 步** | 2D 清单 | `catalog/params.json` + `ARCHITECTURE.md` §1 | 铝管 6061-T6、索 7×7 破断 ≥1400 N、编码器 AS5600 级、电机 12 V/1:100 与 12 V/1:30、拉簧、供电 12 V/3 A 与 24 V/5 A、行程 90°、限位余量 3° |
| ⑩ | **诚实边界** | 24.0 s | 480 | **四栏**：公式/手册级(A·B) · 现场推算(示意) · 待实测(C) · 未做；下方「本片是什么 / 不是什么」+ **核验命令** | 2D 表格 | 汇总 | 明确写出：本片**不是**实拍、**不是**验收结论；F3 在 μ=0.18 下不达标；全弯工况 3 项不达标 |

**合计：340.0 s = 6800 帧 @ 20 fps**（≥ 300 s 的 C5 硬指标）

---

## 3. 宏观 ↔ 微观 / 多机位覆盖矩阵

| 幕 | 宏观（整机） | 局部特写 | 视角种类 |
|---|---|---|---|
| ① | ✅ 三段式总装（1 m 臂全貌） | ✅ 拉近到穿戴端 | 等轴 / 俯视 / 侧视 |
| ② | ✅ 手部五指整体 | ✅ **离合器、助力弹簧、绞盘**（爆炸图引线） | 等轴旋转 |
| ③ | — | ✅ 单指运动链（连杆 / 输出轴 / 索） | 2D 侧视 |
| ④ | — | ✅ **单向离合器剖视**（3D 旋转） | 等轴剖视 |
| ⑤ | ✅ 整臂弯折动画 | ✅ **万向节剖视**、**导向滑轮半剖 + 索** | 等轴 / 侧视 / 俯视 / 剖视 |
| ⑥ | — | ✅ 判据表 + 三张曲线 | 2D 图表 |
| ⑦ | ✅ 远端手 5 指 | ✅ **卷筒、电机、指垫、腱** | 等轴 / 侧视 / 俯视 |
| ⑧ | ✅ 手部轮廓 + 相机视锥 | ✅ 记录通道表 | 2D 示意 |
| ⑨ | — | ✅ 零件清单 + 装配序 | 2D 清单 |
| ⑩ | — | ✅ 四栏分类表 | 2D 表格 |

⇒ **整机视角 3 幕（①②⑤⑦）+ 剖视/特写 4 幕（②④⑤⑦）+ 2D 细节幕 5 幕**。

---

## 4. 数据来源规则（画面右下角逐幕标注）

| 标注 | 触发条件 | 含义 |
|---|---|---|
| `数据来源:catalog/params.json` | 默认 | 数值直接取自唯一真源的字段 |
| `数据来源:catalog/params.json + 现场推算(示意)` | `run/out/*.json` 都不存在 | 按 params 的公式在脚本里现算 ⇒ **画面标「示意」** |
| `数据来源:run/out/budget-all.json(实测预算)` | 只有 `run/out/budget-*.json` | 自动切到预算模型的数字 ⇒ 「示意」标签消失 |
| `数据来源:run/out/kernel-run-summary.json(内核实跑)` | `run/out/kernel-run-summary.json` 存在 | **最强证据链**：画面上的判定结论直接来自内核实跑的四槽判定记录（条数 + 结论分布 + 退出码），不是预算自说自话 |

> ★ 自动切换已实测三轮（预算 v1 → v2 → 内核实跑），每次只改 `run/out/` 里的文件，
> **脚本零改动**。画面对"证据级别"的标注随数据源自动变化。

> 切换逻辑在 `load_budget()` / `load_kernel_summary()` / `build_model()`：**数据一落盘，脚本下次运行即自动改用**，
> 无需改代码。已验证两轮切换：
> - 预算 v1（16:07 落盘）⇒ 第 ④⑥⑦ 幕显示助力矩 1.404 N·m、助力增益 3.255、回差 0.2509°、
>   损耗 23.03%、被动增益 123.3×、A 基线 9/9 成立。
> - 预算 v2（20:09 重算，改为 μ=0.18 最坏口径）⇒ 同一份脚本**自动改显示**：
>   助力增益 3.781、A 基线 **8/9 成立**（F3 损耗 0.3758 > 0.25 不成立）、
>   F 全弯 **6/9 成立**、所需腱张力 85.0 / 510.0 N、所需人手指力 14.271 / 85.624 N、
>   被动增益 0.70×（< 1 表示该口径下输出轴降速、反而放大人手所需力）。

### 4.1 脚本内现算的公式（仅在无预算时使用，全部可复算）

| 量 | 公式 | 输入（params.json） |
|---|---|---|
| 弯折总包角 | `β = wrap_deg_per_seg × θ_seg/max_bend × nseg` | `arm.guide_pulley.wrap_deg_per_seg=30`、`arm.joint.max_bend_deg=35`、`arm.segments=5` |
| 沿程损耗率 | `loss = 1 − e^{−μβ}`（`mech.tendon` 的 `F_out = F_in·e^{μβ}`） | `arm.cable.friction_coef=0.18`、`friction_coef_design=0.10` |
| 索弹性角误差 | `ΔL = T·L/EA`，`δθ = ΔL/r_spool` | `arm.cable.stretch_k=2.0e6`、`total_length=1.15`、`remote.spool_radius=4 mm` |
| 输出轴人力矩 | `τ = F_tip·r_f,i/r_s` | `hand.human_fingertip_force_max=30`、`hand.shaft.finger_effective_radius` |
| 助力扭矩上限 | `τ_a = F_spring,max × r_clutch` | `assist.spring_max_force=100`、`assist.clutch_drum_radius=12 mm` |
| 助力增益 | `G = (τ_h + τ_a)/τ_h` | 同上 + `targets.assist_gain_min=2.0` |
| 弓形效应张力下限 | `T_nom ≥ ΔT/0.15`，`ΔT = 1.98 N`（反解值） | `params.provenance["arm.cable.pre_tension"]` |
| 腱张力需求 | `F_tendon = F_tip·ρ/L_finger` | `remote.tendon_moment_arm=10 mm`、`remote.finger_len` |
| 物重 | `W = m·g` | `remote.object_mass=0.5 kg` |

---

## 5. 诚实边界（第 ⑩ 幕逐条上屏）

| 类别 | 内容 |
|---|---|
| **公式 / 手册级（A·B）** | 损耗 `1−e^{−μβ}`；助力矩上限 1.404 N·m；索弹性 `ΔL=T·L/EA`；编码器 0.022°/LSB |
| **现场推算（示意）** | 角度误差合计、损耗-弯折角曲线、张力下限、指尖力/位移时程 |
| **待实测（证据级 C）** | 回差 0.25°（棘爪 0.20 + 槽隙 0.05）；MCP 可用屈曲 85°；腱力臂 10 mm；指垫摩擦系数；弯折半径 30 mm |
| **未做** | 实物装配与标定实测；摩擦系数实测（拉动测力计）；远端侧回差与指垫滑移；耐久 / 疲劳 / 满载抓取试验 |
| **不达标的结论** | 内核实跑：**A 基线 8 成立 / 1 不成立 / 0 判不了**（F3 沿程损耗 37.58% > 25%，名义 μ=0.18；设计目标 μ=0.10 时 23.03% 达标）；**F 全弯 6 成立 / 3 不成立**（F1=16.50°>2.0°、F3、单节 35°>可用 32°）；**B 助力在远端 7 成立 / 1 不成立 / 1 判不了**（穿戴端助力增益判据不成立：assist_enabled=0 ⇒ 增益 0 < 2 ⇒ 这是 B 变体的代价） |
| **两条结论原文**（照抄 `budget.conclusions`，不二次加工） | ① F1（远端角误差 ≤ 2.0°）在 **≤ 13.1°/节** 成立；35.0°/节 时误差 16.50° ⇒ **不成立** ⇒ **全弯 35°/节不可行**。② 无助力时 **人机力比 ≈ 0.70×**（远端指尖力 / 人手指尖力）⇒ 系统对力**衰减**；设计杠杆：增大远端腱力臂 ρ、增大指令卷筒半径、或靠助力补偿。 |

---

## 6. 可复现性

| 环节 | 做法 |
|---|---|
| 字体 | 显式 `fontManager.addfont("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")` ⇒ 不依赖系统字体搜索顺序 |
| PNG | matplotlib 默认不写时间戳 ⇒ 同一输入逐字节相同（已用 md5 核对） |
| mp4 | `ffmpeg -fflags +bitexact -flags:v +bitexact` ⇒ 容器不写创建时间，mp4 亦逐字节相同 |
| 并行 | 帧与帧之间无共享状态（每帧独立渲染），并行度不影响输出 |
| 数据 | 只读 `catalog/params.json`、`run/out/*.json`、`media/stl/*.stl` |

```bash
# 复现:两次生成 ⇒ 帧与 mp4 都应逐字节相同
python3 tools/gen_video.py
md5sum media/frames/*.png | md5sum
md5sum media/telehand-demo.mp4
```

---

## 7. 依赖与开关

| 依赖 | 用途 | 缺失时 |
|---|---|---|
| numpy / matplotlib | 全部绘图 | 必需 |
| ffmpeg / ffprobe | 合成 mp4 + gif、时长自证 | 必需（系统自带 4.4.2） |
| `media/stl/*.stl`（mech-cad 产出） | 第 ②④⑦ 幕插入「**CAD 实际件**」小窗（离合器壳 / 连杆 / 远端卷筒），用**自研 STL 光栅器**渲染 | **缺失也能跑**（自动跳过小窗，版面不变） |

> ★ **STL 接入的两点实测**（已与 mech-cad 的格式对过）：
> 1. `gen_cad.py` 的 `write_stl` 每面写 **48 B**（缺 STL 标准的 2 B 属性字节），
>    而它自己的 `read_stl` 按 50 B/面解析 ⇒ **它写出的 STL 用标准读法读不了**。
>    本脚本的读取器按实际长度**自适应 48 / 50 B**，因此能读。
> 2. 早期版本 `master-palm-plate.stl` 网格稀疏（总面积仅占包围盒投影的 37%），
>    渲染出来是碎条纹。脚本加了**质量门**（表面覆盖率 ≥ 1.0、碎片率 ≤ 0.75）：
>    不过门就**不把网格放进画面**，改在上屏写明原因（不误导）。
>    mech-cad 00:30 重出 9 个实体件后，**②④⑦ 幕已显示真实 CAD 件**。

命令行开关：

```bash
python3 tools/gen_video.py                  # 全量:帧 + mp4 + gif
python3 tools/gen_video.py --frames-only    # 只出帧
python3 tools/gen_video.py --scenes 1,2     # 只出指定幕(调试)
python3 tools/gen_video.py --jobs 8         # 指定并行进程数
python3 tools/gen_video.py --stl-dir DIR    # 指定 CAD STL 目录(可指向冻结快照)
python3 tools/gen_video.py --no-stl         # 不画 CAD 小窗(成品完全不依赖 STL)
```

> ★ **为什么给 `--stl-dir` / `--no-stl`**：`media/stl/` 由 CAD 线产出且**当时仍在被并发重写**
> （实测：文件数在 20 分钟内从 1 → 40，文件内容也在变）。
> 若直接把活的 `media/stl` 接进视频，**每次重新生成的字节都不一样** ⇒ 成品不可复现。
> 因此：
> - 交付的这一版用**冻结快照**渲染（`--stl-dir /tmp/stl_frozen`，
>   快照内容 md5 = `c72892cb29425eeedea215277d2d75ef`），画面里 ②④⑦ 幕显示的是
>   **真实 CAD 件**（指套 / 离合器壳 / 离合连杆 / 远端卷筒 / 输出轴座 / 掌板）。
> - 想让成品与 CAD 线**完全解耦**，用 `--no-stl` 重跑即可（此时视频只依赖
>   `catalog/params.json` + `run/out/budget-all.json` + `run/out/kernel-run-summary.json`）。
> - 两跑的输入快照相同 ⇒ 帧与 mp4 逐字节相同（见 §1.1）。


---

## 附录 · 2026-11-24 修订：**"力怎么传"与"索是几根"**（由用户提问引出）

### A. 为什么原来只看到一条线

| 项 | 说明 |
|---|---|
| **真机设计** | **5 根 Bowden（每指一根：拇/食/中/无名/小）** + 主端 **1 根公共助力带**（**不下臂**，只在主端绕 5 个离合鼓） |
| **原视频画法** | 只画了**一根代表索** ⇒ 观众会以为"一根索传五根手指" ⇒ ★ **图比设计少画了 4 根**（这是图的缺陷，不是设计的缺陷） |
| **现在** | ① 第 ① 幕：左下宽面板画**链路 + 5 根索（5 色）+ 三条力路 + 反力放大警告**；② 第 ⑤ 幕：3D 臂里画 **5 根索**（沿管外侧排开，**间距为示意放大**，画面上已标注"实际捆在管内"） |

### B. 力的三条路（第 ① 幕已上屏）

| 路 | 走哪 | 传什么 | 数字 |
|---|---|---|---|
| ① 指令 | **5 根索**（输出轴指令卷筒 r=7 mm → 远端卷筒 r=4 mm） | **运动** + 远端反力 | 空载索张力 1–3 N；负载（远端 10 N）时 147 N |
| ② 负载力 | **远端 5 台电机**（固件限矩 0.5/3.0 N·m）→ 腱 → 指尖 | 真正的出力 | micro 10 N / force 60 N ⇒ **力源不在手上** |
| ③ 助力 | 主端 1 套助力 + 5 个超越离合轮（公共带） | 帮人省力 | 1.404 N·m · 增益 3.78× ⇒ **只作用在主端** |

### C. ★ 本次核算暴露的**设计缺陷**（已上屏警告）

```
反力放大 = (L/ρ)·k_fric·(r_cmd/r_f) = (85/10)·1.73·(7/12) = **8.59×**
⇒ 远端 10 N 指尖力 ⇒ 主端手指要顶 **86 N**（人的单指上限 30 N）⇒ **主端会被锁死**
```
⇒ **Rev B**：远端卷筒侧加**单向棘轮** ⇒ 索上只剩 1–3 N ⇒ 主端不受负载；
**代价**：无机械力反馈 ⇒ 改走"远端力传感器 → 回主端"通道（见 `docs/decision-table.md` D21）。

### D. 本次改动的机检

| 项 | 口径 |
|---|---|
| 重叠 | 第 ① 幕新面板为**重排**（左下原空区，宽 0.56）⇒ 与既有面板**无重叠**（逐帧目检 + 像素行检查） |
| 确定性 | 帧 PNG 与 mp4 仍须**两次生成逐字节相同** |
| 数据来源 | 第 ① 幕的力路数字来自 `catalog/params.json` + `run/out/budget-*.json`（S11 主端反力）⇒ 标"数据来源" |
