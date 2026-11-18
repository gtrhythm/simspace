# DIY 激光雕刻机 · 真实零件目录

> **一句话**:这份目录是「DIY 激光雕刻机」这个空间的**数据来源** —— 每一条真实零件,
> 变成空间里的**一个成员**,零件的规格变成这个成员的**属性**(只读参数),并带着出处。
>
> - 数据文件:[`parts.json`](./parts.json)(`catalog_version` 1.0,更新于 2026-11-14,16 个类 / 76 个条目)
> - 框架侧怎么用属性、怎么用成员变量:见 [`docs/USAGE.md`](../../../docs/USAGE.md) §3.1 / §3.3
> - 框架的第一性定义(它不管物理,物理全靠外部放进来):见 [`docs/SPACE.md`](../../../docs/SPACE.md)

---

## 1. 这份目录怎么用

### 1.1 三步:零件 → 成员 → 属性

1. **挑零件**:在 `parts.json` 里按类选条目(每个类都有 ≥ 2 个档位,可换)。
2. **变成成员**:一个条目 = 空间里的**一个成员**。成员 = 身份 + 位姿 + 成员变量表 + 环境假设接受声明,
   **不带行为**(行为在 `functions` 里,见 [`docs/SPACE.md`](../../../docs/SPACE.md) §11.1)。
3. **规格变成属性**:条目 `specs` 里的每个带单位的量,变成该成员的**属性**(只读)。
   属性带 `dim`(量纲)和 `source`(出处)—— 正好对应目录里的 `specs` 键名与 `source` 字段。

一个条目落到空间里长这样(照 [`docs/USAGE.md`](../../../docs/USAGE.md) §3.1/§3.3 的字段写法):

```jsonc
{
  "members": [
    {
      "id": "screw_x_01",                                   // 成员 id
      "pose": { "position": [0.0, 0.0, 0.0] },             // 位姿(必填)
      "env_accept": ["inertial"],
      "groups": ["lead_screw", "axis_x"],
      "vars": { "x_pos": { "dim": "m", "value": 0.0 } },     // 成员变量:会变的
      "attrs": {                                           // 属性:不变的
        "lead_mm_per_rev": { "dim": "mm", "value": 8.0,     // ← 目录 specs.lead_mm_per_rev
          "source": { "id": "laser-engraver.parts", "version": "1.0" } },
        "major_diameter_mm": { "dim": "mm", "value": 8.0,
          "source": { "id": "laser-engraver.parts", "version": "1.0" } }
      }
    }
  ]
}
```

> 目录里的 `source.doc`(厂商 + 型号 + 规格页 URL)就是上面 `source.id` 该指向的东西:
> `source.id` 写 `"laser-engraver.parts"`,`version` 写 `"1.0"`,
> **厂商与 URL 留在 `parts.json` 里**(信封里能回溯到具体是哪一页、哪个型号)。

### 1.2 哪些量是「属性」,哪些量是「状态」

这是最容易搞混的一处,判据只有一条:**这个量在一次运行里会不会被函数改写?**

| 量 | 归类 | 例子(取自 `parts.json`) |
|---|---|---|
| 零件的物理规格 | **属性**(只读) | `major_diameter_mm`、`lead_mm_per_rev`、`step_angle_deg`、`holding_torque_nm`、`wavelength_nm`、`rated_power_w`、`focal_length_mm`、`resolution_px`、`pixel_size_um`、`density_kg_per_m3`、`thermal_expansion_coeff_per_K` |
| 装配/选型结果 | **属性**(只读) | `max_microstep` / `on_board_microstep`(驱动器细分)、`power_control`(`TTL/PWM/模拟`)、`belt_width_mm`、`vm_max_v`、`accuracy_grade` |
| 运行时会变的量 | **成员变量**(要唯一写者) | 电机 `step_count`、轴位置 `x_pos`/`z_pos`、当前激光功率 `laser_power`(W)、镜片温度 `lens_temp`、水冷出口温度 `chiller_outlet_temp`、排烟风量 `exhaust_flow`、气路压力 `air_pressure`、材料表面能量 `surface_energy_density`、烟尘浓度 `smoke_concentration` |
| 边界/工况 | **属性** | 目标加工深度 `target_cut_depth_mm`、允许的圆度误差 `tolerance_roundness_mm`、安全联锁阈值 `interlock_smoke_threshold` |

**纪律**(框架会直接拒收,见 [`docs/USAGE.md`](../../../docs/USAGE.md) §3.1 常见错误表):

- 属性**不可写**。想「跑起来时改一下导程」,用**装载期覆盖**(`params`),不要把属性变成变量。
- 成员变量**必须有唯一写者**,否则装载期报 `NO_WRITER` / `DUPLICATE_WRITER`。
  比如 `laser_power` 只能由一个「激光功率控制」函数写。
- 属性**不进**状态记录与快照(它是「产物的描述」,不是「状态」)。

---

## 2. 换机器尺寸:20×20×10 cm → 50×50×50 cm

换尺寸 = **换掉下面这几类条目**,其余不动。仿真里体现为「换一批属性值」或「换一组成员」。

### 2.1 决定行程(X/Y/Z 能走多远)的条目

| 决定什么 | 看哪个条目的哪个字段 | 换大的影响 |
|---|---|---|
| 机架跨距(硬上限) | `frame` 类:`alu-profile-2020/2040/4040/4080` 的 `stock_length_mm` | 型材换 4080 + 4 m 料,跨距才撑得住 50 cm |
| 丝杠能走多远 | `lead_screw` 类:`leadscrew-t8-4start` / `ballscrew-sfu1605` 的 `screw_length_mm` | 丝杠长度 = 行程上限 + 两端固定座长度 |
| 导轨能走多远 | `linear_motion` 类:`linear-rail-hgr20` / `linear-rail-mgn12h` 的 `rail_length_mm` | 导轨按 100 mm 一节拼,长度直接是行程上限 |
| 每转走多少(速度/分辨率) | `lead_screw` 的 `lead_mm_per_rev`;`belt_drive` 的 `pitch_mm` + `pulley-gt2-16t` / `pulley-gt2-20t` 的 `tooth_count` | 导程大 → 快但粗;导程小 → 慢但细(GT2-16T = 32 mm/rev,配 16 细分 ≈ 10 µm/步) |
| 电机够不够推得动 | `stepper` 类的 `holding_torque_nm`;`driver` 类的 `continuous_current_per_coil_a` | 行程变长 → 丝杠负载与皮带张力上升,扭矩要跟上 |
| 台面够不够放 | `workholding` 类的 `wh-spoilboard-mdf` / `wh-honeycomb-bed` / `wh-vacuum-table` 的 `size_mm` | 台面跟着放大 |
| 装得下装不下光源 | `laser_module` 的 `requires_water_cooling` / `requires_high_voltage_psu`,`optics` 的 `focal_length_mm` | 焦镜 f=106.4 mm ⇒ 机器高度要留够工作距离 |

### 2.2 决定精度(能做到多细)的条目

| 决定什么 | 看哪个条目的哪个字段 | 换贵的会怎样 |
|---|---|---|
| 定位分辨率 | `stepper` 的 `step_angle_deg` + `driver` 的 `max_microstep` | 1.8° × 1/256(MP6603)⇒ 0.007°/步;1/16(A4988)就粗 4 倍 |
| 反向间隙 | `lead_screw` 的 `nut-antibacklash-t8` 的 `backlash_mm`;`ballscrew-sfu1605` 的 `accuracy_grade` | 防间隙螺母(≈0.02 mm)vs 普通螺母(可能 0.1 mm 以上) |
| 导程误差 | `ballscrew-sfu1605` 的 `accuracy_grade`(C5/C7) | C5 的导程误差比 C7 小一个量级 |
| 传动柔性 | `belt_drive` 的 `belt_width_mm`(6/9/15 mm)与 `pitch_mm` | 带宽从 6 → 15 mm,打滑和伸长都变小 |
| 结构刚度/振动 | `frame` 的 `profile_size_mm`;`linear_motion` 的 `repeatability_mm` | 2020 → 4040,长行程的振动幅度明显下降 |
| 视觉分辨率 | `camera` 的 `resolution_px` + `pixel_size_um`;`optics` 的 `camera-lens-12mm` 的 `focal_length_mm` | 像素越小、镜头焦距越长 ⇒ 每个像素覆盖的毫米数越小(12 mm 镜头 + 4 µm 像素,工作距离 100 mm ⇒ 物面每像素约 0.03 mm) |
| 相机本身的几何误差 | `camera` 的 `shutter`(全局 vs 滚动)、`pixel_size_um` | 全局快门(OV9281/Blackfly S)在运动下不形变 |
| 焦点质量 | `optics` 的 `focal_length_mm` + `f_number` + `laser_module` 的 `focused_spot_diameter_mm` | 焦镜 f# 越小光斑越小,但焦深越浅、对装配更敏感 |
| 标定质量 | `calibration_target` 的 `board_size_mm`、`inner_corners`、`flatness_tolerance_mm` | 靶标做大做平 → 标定残差更小 |
| 热漂移 | `frame` 的 `thermal_expansion_coeff_per_K`;`cooling_exhaust` 的 `chiller-water-2l` 的 `outlet_temp_stability_k` | 铝型材热胀 + 未冷却的激光头 ⇒ 几百微米到毫米的漂移 |

> **一条实用经验**:换尺寸时,先固定「精度链」(电机+细分+导程/间隙+相机+镜头),
> 再放开「行程链」(型材长度/丝杠长度/导轨长度/台面尺寸)。否则会出现「行程够了但抖得没法用」。

---

## 3. 换激光功率

功率不是改一个数字就完事 —— **波长 × 功率 × 冷却 × 控制方式 × 安全等级**是一整套。

| 条目 | 波长 | 功率 | 必须配的电源/冷却 | 功率控制方式 | 适合 |
|---|---|---|---|---|---|
| `laser-co2-tube-40w` | 10.6 µm | 40 W | 高压电源 + 水冷 + 风冷 | TTL/PWM | 切割木头/亚克力,DIY 主流 |
| `laser-co2-industrial-48s` | 10.6 µm | 20–100 W | 自带电源,仍需冷却水 | 模拟 0–10 V / TTL | 工业档,免高压管路 |
| `laser-diode-808nm-1w` | 808 nm | 1 W | 风冷 | TTL/PWM | 只标记不切割,最安全最便宜 |
| `laser-dpss-355nm-5w` | 355 nm | 5 W | 水冷 + UV 滤光 | 模拟/TTL | 精细雕刻,光斑最小 |
| `laser-fiber-1064nm-20w` | 1064 nm | 20 W | 闭式冷水机 | 0–10 V 模拟 / TTL | 工业打标切割,功率密度最高 |

换功率时**必须一起动的条目**:

1. **电源**:CO2 玻璃管要高压启动电源(条目里的 `requires_high_voltage_psu: true`);
   二极管/光纤是低压大电流。电压电流一变,`driver` 的 `vm_max_v` 与 `continuous_current_per_coil_a` 都要对得上。
2. **驱动方式**:三种在目录里分别出现 ——
   - `TTL/PWM`(`laser-module` 的 `power_control` 字段):主控给一个开关/占空比,**最常见**;
   - `0–10 V 模拟`(`laser-fiber-1064nm-20w`、`laser-co2-industrial-48s`):功率连续可调,需要 DAC 或外部模拟源;
   - `模拟电流`(`laser_module` 里未展开):给发光二极管泵浦源定电流,标定最麻烦。
   ⚠ 只有 **TTL/PWM** 能直接挂在 `shield-cnc-v3` 的主轴 PWM 脚(D12)上;要 0–10 V 模拟,得加外部驱动板。
3. **冷却**:CO2 玻璃管 `requires_water_cooling: true` ⇒ 必须有 `chiller-water-2l`;光纤机同理;1 W 二极管只需风冷。
4. **安全等级**:`safety_class` 从 3B(1 W 二极管)到 4(1064 nm 不可见)跨了两级 ——
   `optics` 的保护镜、`cooling_exhaust` 的排烟、`smoke-detector` 的联锁都要跟着升档。
5. **排烟**:功率越大烟越多,`exhaust-fume-extractor` 的 `airflow_m3_per_h` 要跟着放大,
   否则烟雾报警器(`smoke-detector`)会直接触发停机。

---

## 4. 每类:换成更贵/更大的会怎样

| 类 | 一句话 |
|---|---|
| `frame` | 换更粗的型材 → 机架刚度上去了,长行程不再「晃」,但机器变重、装车变难。 |
| `linear_motion` | 换 HGR20 替 MGN12H → 承载和抗振提升一个台阶,重复定位精度仍是 ±0.01 mm 量级(刚度提升 ≠ 精度提升)。 |
| `lead_screw` | 换 SFU1605 滚珠丝杠 → 效率高、不发热、精度到 C5;代价是贵、不能自锁(掉电会溜)。 |
| `belt_drive` | 换 GT2→GT3、带宽 6→15 mm → 拉不断、打不滑,代价是同样转数走得更远、分辨率变粗。 |
| `stepper` | 换 NEMA 14 → NEMA 17(42-40/42-48) → 扭矩翻三倍,能吃住长行程的丝杠,但驱动电流和发热也上去。 |
| `driver` | 换 A4988 → DRV8825 → TB67S579FTG/MP6603 → 电流更大、细分更细、过流保护更全,高速时共振更小。 |
| `controller` | 换 Arduino Uno → ESP32 → Raspberry Pi Pico → 算力和通信上一个台阶,能带相机/网络;固件换装只改一行 `impl.id`。 |
| `laser_module` | 换 808 nm 1 W → CO2 40 W → 1064 nm 20 W → 能切的材料越来越多、越来越快,同时安全等级和排烟要求同步飙升。 |
| `optics` | 换 f=106.4 mm F#4 焦镜 → 光斑更细、切缝更窄,但焦深更浅、对准更难、必须配 1064 nm 专用防护镜。 |
| `camera` | 换 OV2640 → OV9281 → Blackfly S → 分辨率、像素尺寸、全局快门逐级提升,标定残差和运动形变小,价格也逐级跳。 |
| `projector` | 换 650 nm 激光点阵 → 405 nm UV LED → DLP4500 微投影 → 投影图案精度和速度大幅提升,标定时间从分钟级降到秒级。 |
| `calibration_target` | 换打印 ArUco → 铝刻 ArUco → 靶标从「能用」变成「长期可信」,自检靶的平面度直接进仿真。 |
| `workholding` | 换支撑板 → 蜂窝铝 → 真空吸附 → 夹持分布更均匀,薄板不再被压出凹坑、被顶起。 |
| `cooling_exhaust` | 换风冷 → 水冷 → 加工业排烟 → 镜片不再积碳、报警器不再误触发,但机器噪音和占地都上升。 |
| `material` | 从椴木换到 MDF、亚克力、碳纤维 → 单件加工难度和所需能量成倍上升,这是「功率档位」的真正落点。 |
| `fastener` | 换更硬的螺钉/热熔螺母 → 反复拆装不再滑牙,但预紧力过大反而会让薄板变形。 |

---

## 5. 出处与不确定性

这一节讲清楚:**目录里的三类值,可信度不一样**。

### 5.1 厂商标称(可直接当仿真参数用)

这些条目的数值来自**厂商自己的规格页/数据手册**,条目 `source.doc` 里给了型号 + URL + 访问日期:

- `stepper-nema17-4238` / `stepper-nema17-4248` / `stepper-nema14-3526` —— Pololu 产品页(步距角、相电流、保持力矩、轴径);
- `drv-drv8825`(TI)、`drv-tb67s579ftg`(Toshiba 数据手册,经 Pololu 转接板页)、`drv-mp6603`(MP 数据手册)、`drv-a4988`(Allegro 产品页);
- `mcu-arduino-uno-r3`(Arduino 官方文档)、`mcu-esp32-devkitc-v4`(Espressif 官方页)、`mcu-raspberry-pi-pico`(RP2040 数据手册);
- `proj-dlp4500-dmd` / `proj-dlp-lightcrafter-4500`(TI 产品页与评估板页);
- `cam-ov2640-usb` / `cam-ov9281-global-shutter`(OmniVision 官方站);
- `laser-co2-industrial-48s`(Synrad 48S 产品页)、`laser-fiber-1064nm-20w`(Raycus 产品线);
- `ballscrew-sfu1605` / `linear-rail-*`(HIWIN 规格页)、`belt-*(Mitsuboshi/Optibelt 产品页)`.

### 5.2 工程估算 / 社区经验(区间值,别当定值用)

| 字段 | 出处性质 | 用法建议 |
|---|---|---|
| `material` 类的 `engraving_energy_density_j_per_mm2` / `cutthrough_energy_density_j_per_mm2` | **工程估算**:由「功率 ÷ 进给速度 ÷ 切缝宽度」反推的量级区间,不是厂商标称 | 当**数量级**用;真要标定,拿自己的实测速度/功率回填 |
| `needs_air_assist`(材料类) | 社区经验(看切边是否焦黑/飞溅) | 当布尔先验用,允许被实测覆盖 |
| `wh-clamp-toggle` 的 `clamp_force_range_n`、`wh-vacuum-table` 的 `target_vacuum_kpa` / `pump_flow_m3_per_h` | 该类产品的**常见量级**,非具体型号 | 建模用;买定型号后回填实测 |
| `exhaust-fume-extractor` 的 `airflow_m3_per_h` | 按机型分档给出区间 | 用于判断「排烟够不够」,不用于精确压降计算 |
| `nut-antibacklash-t8` 的 `backlash_mm: 0.02` | 该类防间隙螺母的**标称消隙目标** | 装到机器上后应当实测,实际会随预压/磨损变大 |
| `belt-*` 的 `loop_length_mm` | 常用周长档位 | 实际按机器周长裁切 |
| `stepper-28byj48` 的整条 | 市场通用品,**未绑定单一厂商规格页**(见 5.4) | 只用于「5.625° + 1/64 减速」这一事实,不要用于扭矩计算 |

### 5.3 随个体差异大(必须当随机量/区间处理)

- **反向间隙**:防间隙螺母、导轨、丝杠支撑座 —— 同型号不同个体差一个量级都常见。
- **导程误差**:T8 梯形丝杠没有精度等级可言;C5/C7 的差别是「导程误差/300 mm」这一指标上的差别。
- **热膨胀**:铝型材 `thermal_expansion_coeff_per_K` 取 6063 手册值(23~23.6e-6 /K 区间),
  但**热源的布局与散热**才是真正的大头;CO2 机连续工作时机架温升可达十几度 ⇒ 亚毫米级漂移。
- **保持力矩**:步进电机标称保持力矩是**通电且不失步**的情况;实际可用扭矩还要乘效率系数(0.3~0.7)。
- **焦点光斑**:取决于焦镜实际焦距、镜片脏污、光束质量、聚焦光路是否共轴 —— 目录里的
  `focused_spot_diameter_mm` 是典型量级。
- **排烟与气路**:风量随软管长度/弯折/滤网堵塞变化;气嘴与工件的距离直接改变切缝。

### 5.4 **没有**列进来的东西,以及为什么

诚实交代比补一个假型号有用:

| 没列 | 原因 |
|---|---|
| **TB6600 的单一厂商规格页** | `drv-tb6600` **已列入**(型号真实且市场通用),但它没有单一权威规格页 —— 各 OEM 印刷版本一致、细节(连续电流标 1.5 A 还是 3 A)随模块版本不同,所以 `source.doc` 明确标注「无单一厂商规格页」,并把规格当作**带区间的市场通行值**。有权威数据手册的三只一并给上:`drv-a4988`(Allegro)/ `drv-drv8825`(TI)/ `drv-tb67s579ftg`(Toshiba)。 |
| **28BYJ-48 的厂商规格页** | 型号真实且通用,但未找到稳定的厂商产品页 URL,故该条 `source.doc` 明确标注「市场通用型号,未绑定单一厂商规格页」。 |
| **Lucid Vision / Arducam 具体型号** | 目录里的 `camera` 用 OmniVision 传感器级 + OpenMV + FLIR 三个可核对来源覆盖了「入门 / 全局快门 / 工业」三档;Arducam、Lucid 的具体型号号没核实清楚,宁缺勿造。 |
| **国产 T8 丝杠的具体厂家型号号** | T8×4 是行业通用规格写法(大径 8、单头螺距 2、四头 ⇒ 导程 8 mm/rev),目录按**规格**而非某家型号号记录,出处指向 THK 梯形丝杠规格页。 |
| **相机镜头的具体货号** | `camera-lens-12mm` 记录的是 **12 mm 机器视觉镜头这一档**(焦距/光圈/靶面覆盖),具体货号有多个(F1.4、F2.8、不同靶面),选型时从 Computar 产品表里挑;仿真只需要焦距与光圈。 |
| **自制的件**(牺牲板、蜂窝台面、真空台、UV 图案板、铝标定板) | 这些本来就是「按图纸做」的,没有厂商。目录里它们的 `source.doc` 写明「本目录自制件图纸说明」,数值是**设计目标**而非标称值。 |
| **各类夹具/螺丝的具体货号** | 用 McMaster-Carr 的**规格页**代替具体货号 —— 规格是仿真需要的,货号不是。 |

### 5.5 关于「访问」

目录里的 `accessed: 2026-11-14` 是编制日期。复核方式:
打开 `source.doc` 里的 URL,核对**型号名**和**规格表**是否仍与 `specs` 一致。
少数站点(OpenCV 文档、Edmund Optics、OmniVision、Guline)对命令行访问有防爬拦截,用浏览器打开即可。

---

## 6. 自检

```bash
cd /opt/simspace/apps/laser-engraver/catalog
python3 -c "import json; d=json.load(open('parts.json')); \
  print(d['catalog_version'], len(d['categories']), '类', \
  sum(len(c['items']) for c in d['categories']), '条目')"
```

期望输出:`1.0 16 类 76 条目`。

一条目录项的**完整性检查**(每个条目都要有):`id` / `name` / `vendor` / `model` /
`source.doc` / `source.accessed` / `specs` / `used_for` —— 缺一不可。
