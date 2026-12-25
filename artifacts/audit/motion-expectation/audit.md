# 「运动期望」现状审计（task-57 子任务 B · 2026-12-25 · g2-cad）

> 审计对象 = 现有检查与产物里 `motion.expected` 的**实际语义**。每条断言带 文件·行号。
> 结论先行：**现有机制只表达"动没动、动的是哪个载体"（presence/carrier），完全不表达
> "动得对不对"（方向/量级/受力因果）** —— 用户说的"推车没带走=不符合运动期望"在现有
> 口径下**必然通过**（推车散架也是"动了"⇒ E3 绿）。

## 1 · 现有 `motion.expected` 到底表达什么

### 1.1 产生侧：`tools/package/build_dynamic_cad.py`

| 出处 | 内容 | 语义 |
|---|---|---|
| build_dynamic_cad.py:165-166 | `--motion-expected` 缺省 `auto` | 期望值是**命令行旋钮**，不是从物理推导 |
| build_dynamic_cad.py:168-169 | `--motion-why`：`none` 时必须给理由，且须是**该 app fidelity 声明原话** | 理由只覆盖"**为什么不动**"，没有"应该怎么动" |
| build_dynamic_cad.py:287-292 | `motion_info = {expected, geometry(位姿表是否变), state(状态量是否变), why}` | 两个布尔=**观测**（这次运行动了没），不是期望 |
| build_dynamic_cad.py:293-295 | `auto` ⇒ `expected = geometry if 位姿变 else (state if 状态变 else none)` | ★ **auto 档用观测反推期望 ⇒ 期望≡观测（自证循环）**：散架了也是"geometry 动了" |
| build_dynamic_cad.py:296-297 | `none` ⇒ 必须给 why | 同 1.1 第二行 |
| build_dynamic_cad.py:328 | `manifest.json` 写入 `"motion": motion_info` | 交付物携带的就是上述观测+旋钮 |

### 1.2 消费侧 A：`tools/validate/check_pose_world.py`（E3）

| 出处 | 内容 | 缺口 |
|---|---|---|
| check_pose_world.py:10-11 | 文档："E3 按 motion.expected 分档：geometry ⇒ 首末姿态点集差>0；none/state ⇒ 差==0" | **唯一判据 = 顶点集合差是否>0** |
| check_pose_world.py:126-135 | 实现：`diff = len(pt_first ^ pt_last)`；geometry ⇒ diff>0；否则 diff==0 | 只判 **presence**（动了/没动）；**不判方向、量级、轨迹、受力** |
| check_pose_world.py:150-161 | --selftest 四例全是 presence 语义（动了/没动/缺成员） | 自证也只覆盖 presence ⇒ 判定器从设计上就看不到"动得对不对" |
| check_pose_world.py:213-218 | `motion_expected` 来自 manifest.motion（1.1 的产物） | 消费侧继承产生侧的全部缺口 |

### 1.3 消费侧 B：`tools/validate/check_cad_material.py`

| 出处 | 内容 | 缺口 |
|---|---|---|
| check_cad_material.py:184-194 | 读 manifest.motion 的 expected/why | 同源继承 |
| check_cad_material.py:195-211 | "动的载体"三档：geometry=几何在动 / state=N 个量在变 / none=都不动 | 载体分类，仍是 presence |
| check_cad_material.py:212-220 | `none` ⇒ why 必须在该 app `catalog/fidelity.json` 原话里 | why 只能证"静态合理"，不能证"动态正确" |

### 1.4 四台 manifest 现值（实测 2026-12-25）

| app | expected | geometry | state | why 摘要 |
|---|---|---|---|---|
| telehand | none | false | false | "基线工况 20 步内 418 个声明量逐帧全不变 ⇒ 无逐帧时间演化…静态是口径不是缺陷" |
| lab-thermal | state | false | true | （空） |
| laser-engraver | geometry | true | true | （空） |
| coffee-switch-actuator | none | false | false | "物理是外部闭式算式(budget.py) ⇒ 无逐帧时间演化…静态是口径不是缺陷" |

### 1.5 缺什么（逐条）

1. **缺"运动的方向与量级"**：E3 只判 diff>0；推车被推走 5mm 和散架飞出 500mm 都是绿。
2. **缺受力因果**：没有任何判据涉及"推力 ⇒ 位移"、"重力 ⇒ 下坠/支撑反力"。
3. **缺默认物理**：重力/摩擦/支撑在内核词汇与判据里都不存在（帧里没有 g、没有接触力可信度）。
4. **缺期望的独立来源**：auto 档期望≡观测（1.1 第四行）⇒ 永不红；显式档只声明"载体"不声明"轨迹/终态"。
5. **缺失败归因**：冲突时没有"先查仿真还是先查期望"的程序；四槽(uncovered)也未登记运动期望冲突。
6. **缺期望的可证伪性**：期望没有出处/适用条件/失效判据 ⇒ 无法判定"期望本身错了"。

## 2 · 现有可复用资产（设计草案的落点）

| 资产 | 出处 | 可复用什么 |
|---|---|---|
| 判据判比值模式 | USAGE/概览：行为算好注入 ⇒ 框架判比值 | L1/L2/L3 的期望判据沿用"外部算式 + `asm.*`/`le.*` 判据"既有模式 |
| 判定记录四槽 | 系统设计（结论/见证点/依赖/未覆盖） | 冲突归因写进第 4 槽（未覆盖/委托说明） |
| fidelity.json 原话门 | check_cad_material.py:216-220 | 期望声明的出处核验沿用同一做法 |
| 位姿表(pose rows) | build_dynamic_cad.py:189-196 | L1/L2 判据的数据源（逐帧 world_center/累计旋转） |
| state 帧 | manifest state_frames | L2 "不推⇒不动"的输入 |
