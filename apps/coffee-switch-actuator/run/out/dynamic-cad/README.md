# 动态 CAD 交付包（coffee-switch-actuator）

**这是从一次真实仿真导出的、带材质/色彩/细节的动态 CAD。**

## 里面有什么

| 文件 | 是什么 | 怎么用 |
|---|---|---|
| `animation.glb` | **glTF 关键帧动画**：逐件 PBR 材质 + 逐件颜色 + 0 个细节子几何 | 任何看图器/浏览器打开即播 |
| `motion/pose_*.step` | **多姿态 STEP**：每帧一份装配（带颜色） | CAD 里逐帧看运动 |
| `motion/motion-manifest.json` | 帧 ⇄ 时间 ⇄ 位姿对照表 | 核对"动画里的位姿 == 仿真帧里的位姿" |
| `preview/frame_*.png` | **渲染器出的真实帧**（程序化材质上屏：木纹/拉丝/冲孔/螺纹） | 直接看 |
| `render/manifest.json` | **渲染器自己的输出清单**（逐件 `offset`/`anchor`/`size` + 相机 + 帧表） | 跨通道对账：拿它当**第二实现**核 CAD 的位置 |
| `manifest.json` | **出处**：空间/映射表/信封的 sha256、工具清单、各类计数 | 核对这份东西是从哪来的 |

## 怎么重新生成

`motion/pose_*.step` 是**派生件**（体积大 ⇒ 不进 git）⇒ 用同一条命令可确定性重建：

```
python3 tools/package/build_dynamic_cad.py --space apps/coffee-switch-actuator/space/cs-actuator.json --map apps/coffee-switch-actuator/catalog/visual-map.json --envelope apps/coffee-switch-actuator/run/out/cs-baseline.envelope.json --request apps/coffee-switch-actuator/run/out/cs-baseline.request.json --out ../../simspace-root/projects/simspace/apps/coffee-switch-actuator/run/out/dynamic-cad --poses 6 --frames 2 --motion-expected none --motion-why "本 app 的物理是**外部闭式算式**(budget.py)⇒ 内核侧**无逐帧时间演化**(每步同一组量)⇒ ⇒ 动态 CAD 的几何是**静态**的 ⇒ 这是口径不是缺陷 ⇒ 与 telehand(几何动)/lab(状态动)不同"
```

## 诚实边界

- ★ **「动」有两种载体**：几何（位姿/旋转）或**状态**（温度/流量/力）⇒ ⇒ 本包两者都落表 ⇒ 机检分别判 ⇒ 不把「几何没动」当成「没在动」。
- 材质/颜色/细节属**视觉层**(SP-55)⇒ 不进空间定义、不被物理函数读到。
- 预览帧是渲染器**另跑一次**内核得到的(同空间/同映射表/同种子)⇒ 与 CAD 的帧可对齐但不是同一份信封。
- 机检口径：材质存在 · 颜色≥2 种 · PBR≥2 组 · 细节子节点>0 · translation 通道在动 · STEP 带 COLOUR_RGB。
- ★ manifest 里的逐帧状态表是**采样**的(总量/保留数/规则见 state.table_sampling) ⇒ 抽样不静默丢数据：全表可由 request+space 确定性重跑复现。
