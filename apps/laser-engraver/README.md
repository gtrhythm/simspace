# 激光雕刻机(仿真空间)

> **一句话**:把一台 **DIY 激光雕刻机**放进 simspace 框架 —— 零件是真的、尺寸与功率可改、
> 精度与累积误差能被**判据**判出来。
>
> - 模型契约(成员 / 量表 / 行为 / 公式):[`MODEL.md`](./MODEL.md)
> - **BOM + 装配尺寸表**(买什么 · 切多长 · 电源多大 · 哪些是算出来的):[`docs/bom-and-dimensions.md`](./docs/bom-and-dimensions.md)
> - **零件对账报告**(模型属性 ↔ 目录,生成物):[`catalog/audit.md`](./catalog/audit.md)
> - **误差曲线视频 + 动画图**(闭环 / 拆投影头 / 开环 三条对比):[`media/`](./media/)([mp4](media/error-curves.mp4) · [SVG](media/error-curves.svg))
> - **几何**(二维装配图 DXF/SVG + 三维示意装配 STL/OBJ + 等轴预览):[`media/`](./media/)([STL](media/machine-model.stl) · [OBJ](media/machine-model.obj) · [等轴 SVG](media/machine-model.svg) · [DXF](media/machine-layout.dxf) · [二维 SVG](media/machine-layout.svg))
> - **待做清单**(零件对账 · 尺寸表/BOM · 参数表 · 扩物理 · CAD · 视频):[`TODO.md`](./TODO.md)
> - 机器设计与精度论证:[`docs/machine-design.md`](./docs/machine-design.md)
> - 真实零件目录:[`catalog/parts.json`](./catalog/parts.json) · [`catalog/README.md`](./catalog/README.md)
> - 行为库的**规格**(框架侧):[`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9

---

## §1 目录

```
apps/laser-engraver/
├── MODEL.md                 ← 契约:成员 / 量表 / 6 个行为函数 / 判据 / 公式
├── README.md                ← 本文件
├── TODO.md                  ← 待做清单(有/没有什么 · 7 条待办 · 依赖关系)
├── catalog/
│   ├── parts.json           ← 真实零件目录(型号 · 规格 · 出处)
│   └── README.md            ← 怎么用这份目录 + 不确定性
├── docs/
│   ├── machine-design.md    ← 机械/电气/光学/精度预算/闭环校正/工艺
│   ├── bom-and-dimensions.md← BOM + 装配尺寸表(数字由 machine_dim 推算)
│   └── firmware-tables.md   ← 固件可直接抄的两张表(标定触发 + 工艺参数)
├── media/                   ← 产物:误差曲线视频/动画图 + 装配几何(DXF/STL/OBJ/SVG)
├── space/                   ← 导出的空间定义 JSON(可直接喂内核)
├── variants/                ← 机器变体(小机器 / 大机器 / 丝杠 / 同步带 / 两档光学 …)
└── run/                     ← 一键跑的脚本与结果
```

> **框架侧**:行为库在 [`../../kernel-rs/src/le_v1.rs`](../../kernel-rs/src/le_v1.rs),
> 定义构造器在 [`../../kernel-rs/src/laser.rs`](../../kernel-rs/src/laser.rs),
> 规格在 [`../../conformance/fixtures.md`](../../conformance/fixtures.md) §9,
> 用例在 [`../../conformance/cases/`](../../conformance/cases/)(8 条 `le-laser-*`)。
> ★ **框架改了两处**(都是缺陷修复,已记在
> [ADR-0046](../../docs/adr/0046-ownership-miss-and-two-slice-write-back.md)):
> ① "量不拥有该作用对象"不再被误报成定义错误;② pair 作用域写 member 级量 ⇒ 两片写回。

---

## §2 跑起来

```bash
cd /opt/simspace

# 编内核(需要 Rust 1.99.1,见 kernel-rs/rust-toolchain.toml)
cargo build --release --manifest-path kernel-rs/Cargo.toml

# 跑一次(小机器 200×200×100,20 W 光纤,开投影头 + 开标定)
./apps/laser-engraver/run/run.sh small

# 跑全部变体
./apps/laser-engraver/run/run.sh all
```

| 命令 | 做什么 | 实测结果(小机器,T8 丝杠,60 s 机器时间) |
|---|---|---|
| `run.sh small` | 精细档(200×200×100 mm)· 20 W | **成立**:四条轴全程最大误差 **0.058 mm** |
| `run.sh large` | 大件档(500×500×500 mm)· 20 W | **成立**:0.058 mm(闭环把漂移吃掉了) |
| `run.sh closed-loop` | 开标定 + 开投影头 | **成立** 0.058 mm |
| `run.sh open-loop` | 小机器 **不标定** | 成立 0.080 mm(短行程 + 丝杠 ⇒ 漂得少) |
| `run.sh open-loop-large` | 大机器 **不标定** | ★ **不成立**:0.187 / 0.197 mm(导程 + 热漂移累积) |
| `run.sh no-projector` | **拆掉投影头** | ★ **不成立**:0.118 / 0.118 / 0.153 mm(姿态偏置扣不掉) |
| `run.sh belt` | 同步带传动(400 ppm) | **不成立**:0.154–0.157 mm |
| `run.sh resolution` | 雕刻分辨率(光纤档) | **成立**:`engrave_res` = **0.0500 mm** ≤ 0.1 mm(光斑就是分辨率下限) |
| `run.sh optics-355` | 355 nm + f=80 mm(光斑 0.15 mm) | ★ **不成立**:0.150 mm ⇒ 这档**做不到** 0.1 mm 线宽 |
| `run.sh kerf` | 切缝 | **成立**:0.0434 mm ≤ 0.3 mm |
| `run.sh power-scan` | 功率扫描(2/5/10/15 W)⇒ 台账 | 切缝 14 / 22 / 31 / 38 µm(功率越大切缝越宽) |
| `run.sh conformance` | 只跑验收套件里 `le-laser-` 的用例 | 8/8 通过 |

> ★ **完整信封按需保留**:信封含逐步事件流(每步 24 条)⇒ 一次 60 s 的运行就是几百 MB。
> ⇒ 默认只打印摘要;要留信封:`LE_ENGRAVER_ENVELOPE=1 ./apps/laser-engraver/run/run.sh <场景>`。

> ★ **一句话结论**:**0.1 mm 精度不是"买到精度",是"闭环守住精度"** ——
> 机械精度决定噪声底(≈0.02–0.06 mm),**标定**决定累积误差能不能被按住,
> **投影头**决定"机器知不知道自己歪了"(这一项直接决定 0.1 mm 预算够不够)。

---

## §3 ★ 怎么改机器(这是本项目的核心用法)

**框架原生机制**:请求里的 `params` = **装载期参数覆盖** ⇒ 套在**属性**上;
`variants` = **批量运行** ⇒ 每行一个变体,结果进台账。
⇒ **改尺寸 / 改功率 / 换传动 / 拆投影头,都只是改几个数字,不改定义、不改行为库。**

| 想改什么 | 改哪个属性 | 例子 |
|---|---|---|
| **加工空间尺寸** | `travel@member:axis_x` / `axis_y` / `axis_z` | `{"travel@member:axis_x": 0.5, "travel@member:axis_y": 0.5, "travel@member:axis_z": 0.5}` |
| **激光功率** | `laser_power@member:head`(配套 `duty@member:head`) | `{"laser_power@member:head": 15.0}` |
| **光学档**(能不能做到 0.1 mm 线宽) | `beam_dia@member:head` `wavelength@member:head` `focal_len@member:head` `feed_rate@member:head` | `{"beam_dia@member:head": 1.5e-4}` |
| **传动方式** | `lead` `backlash` `pitch_err_ppm` `thermal_coeff` `max_speed` `max_accel` `motion` | 见 [`variants/`](./variants/) |
| **细分** | `microsteps@member:axis_x` | 16 → 32 |
| **相机精度** | `cam_sigma@member:head` | 1e-5 → 2e-5 |
| **有没有投影头** | `proj_installed@member:projector` | 1 → 0 |
| **标定间隔** | `cal_interval@pair:head_x` | 0.05 → 0.01 |
| **标定的温度阈值** | `cal_temp_delta@pair:head_x` | 2 → 0(关掉 ⇒ 开环) |
| **材料** | `absorbance@member:workpiece` `engrave_energy@member:workpiece` `cut_energy@member:workpiece` | 椴木 → 亚克力 |
| **热时间常数**(压缩仿真时间轴) | `thermal_tau@member:head` | 30 → 0.1 |

> ★ **一条覆盖就能改机器** —— 这正是框架"参数在装载期覆盖"的用处,
> 也是本项目对"零件真实存在 + 尺寸可调"这两个要求的落地方式。
> ★ **刀路不用改**:刀路给的是**行程的比例**(MODEL.md C9)⇒ 改 `travel` 就换了一台尺寸不同的机器。

### 3.1 变体清单

| 变体 | 覆盖了什么 | 想看什么 |
|---|---|---|
| `small-200` | `travel` = 0.2 / 0.2 / 0.1 | 精细档基准 |
| `large-500` | `travel` = 0.5 / 0.5 / 0.5 | 空间变大 ⇒ 导程误差与热漂移按比例放大 ⇒ 闭环是必需品 |
| `screw` / `belt` | `lead` `backlash` `pitch_err_ppm` `thermal_coeff` | 丝杠 vs 同步带 |
| `open-loop` | `cal_interval` = 1e6 · `cal_temp_delta` = 0 | ★ 闭环 vs 开环 |
| `cal-tight` | `cal_interval` = 0.01 | 标定更勤 ⇒ 误差更小(代价:停机拍照更频繁) |
| `no-projector` | `proj_installed` = 0 | ★ 投影头能不能把姿态偏置扣掉 |
| `optics-355` | `beam_dia` = 0.15 mm · 355 nm · 5 W | ★ 这档**做不到** 0.1 mm 线宽 |
| `optics-fiber` | `beam_dia` = 0.05 mm · 1064 nm · 20 W | ★ 这档**做得到**(默认档) |
| `power-2/5/10/15` | `laser_power` | 功率 → 刻深 / 切缝 / 分辨率 |
| `power-scan.json` | 批量清单(4 个变体) | 台账:逐档一行 |

---

## §4 结果怎么读

内核吐出来的是**证据信封**(四槽判定记录 + 状态记录 + 出处)。判定记录的四槽:

| 槽 | 装什么 | 读它干什么 |
|---|---|---|
| **结论** | `成立` / `不成立` / `判不了` | 这条判据对这条轴成不成立 |
| **见证点** | 量 + 值 + 阈值 + 裕度 + 时刻 | **凭什么这么判**(值/阈值/裕度都在) |
| **依赖** | 判据 id + 参数 + 扩展 id/version + **实际读到的窗口** | 这个结论用了哪段历史 |
| **未覆盖** | 边界清单 + 未求值的判据 + 未满足的步长请求 | **系统没做什么**(仿真证不了的部分) |

判据一览(阈值 = 0.1 mm 那一档):

| 判据 | 口径 | 判什么 | 实测(小机器,闭环) |
|---|---|---|---|
| `accuracy_ok` | 结束时 | 定位误差 ≤ 0.1 mm | 成立 |
| `drift_bounded` | **全程最大** | ★ 累积误差有没有被压住 | 成立(0.058 mm) |
| `cal_resid_ok` | 全程最大 | 标定后的残余(噪声底) | 成立 |
| `resolution_ok` | 结束时 | ★ 雕刻分辨率 ≤ 0.1 mm(光斑/切缝口径) | 成立(0.0500 mm) |
| `kerf_ok` | 结束时 | 切缝宽度 | 成立(0.0434 mm) |
| `err_decomp` | 全程最大 | 诊断:误差由哪几项构成 | 诊断用 |

> **两条不同的"精度"**:`drift_bounded` 判的是**定位精度**(激光打在哪);
> `resolution_ok` 判的是**线宽/分辨率**(打出来的线有多细、多宽)——
> 后者的天花板是**光斑与景深**,不是运动精度(见 [`docs/machine-design.md`](./docs/machine-design.md) §1)。

---

## §5 模型在框架里长什么样(速览)

```
成员(9)  frame · head · projector · cal_target · workpiece
          axis_x · axis_y · axis_z · axis_a          ← 四条轴共用同一套量名与行为

关系对(6) head_x · head_y · head_z · head_a          ← 头与每条轴(运动学 + 观测 + 标定)
          head_work                                   ← 头 × 工件(材料响应)
          head_proj                                   ← 头 × 投影头(★ 姿态测量)

行为(6)  le.gcode_motion      轨迹生成(梯形速度剖面,路点装在 params 里)
         le.laser_heat        激光头的热状态(一阶滞后 + 降额)
         le.gantry_tilt       机架热倾斜(真值)
         le.projector_pose    投影头测姿态(成员对作用域)
         le.axis_closed_loop  ★ 轴的闭环:运动 + 相机观测 + 标定(一步延迟)
         le.laser_cut         材料响应:能量 → 切缝 / 刻深 / 分辨率

判据(6)  accuracy_ok · drift_bounded · cal_resid_ok · resolution_ok · kerf_ok · err_decomp
```

> ★ **为什么闭环是"一个函数"**:框架的依赖图**必须无环**(成环 = 装载期错误),
> 而"测量 → 校正 → 运动"是一个物理反馈圈 ⇒ 只能折进一个行为函数,
> 并在函数内部显式做**一步延迟**(校正用上一轮算出来的值)。
> ⇒ 这与真实机器一致:**你标定一次,校正在下一次走刀时生效**。
> 详见 [`MODEL.md`](./MODEL.md) §0 C6 / §2.5 / §3。

---

## §6 边界(这个仿真**不**能替你做的事)

| 不能 | 为什么 |
|---|---|
| 测真实光斑与模式 | 仿真用的是标称光斑直径;真实光斑要烧出来量 |
| 相机内参/畸变 | 仿真的相机是"直接读位置"的理想传感器 |
| 结构动力学与共振 | 没有振动模型 |
| 排烟、焦点稳定性、装夹 | 工艺问题 |
| 长期热稳定曲线 | 一阶滞后 + 集中热源代理模型 |

⇒ **用法**:用仿真做**选型与参数取舍**(丝杠还是同步带?标定间隔取多少?光斑能不能进 0.1 mm?),
把直觉变成带数字的判断;**别**用它替代实测。
