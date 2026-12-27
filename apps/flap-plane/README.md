# flap-plane —— 迁进主仓（第一阶段）

> **状态**：现行（2026-12-26 · task-59 承接记录，teammate g4-libs）。**尚未升为主仓"第五台 app"**（三条边界见 §7）。
> **一句话**：把兄弟树 `/simspace-root/projects/simspace-apps/flap-plane`（**只读**，一个字节未动）的
> 真源、期望与运行链迁进主仓：可行性已用**今天的主仓内核**实证（38/38 请求全绿、判定语义逐字段一致），
> 运动期望已迁成主仓统一格式并**被统一仲裁程序真判**（10 成立 / 1 未覆盖）。

## 1 · 这台车是什么

3 mm 桦木板激光切割小车：两边有翅膀、在地上跑、不飞；**全系统零胶**（除白名单 2 处工艺胶口）；
齿轮传动；18×18 cm 幅面；**一条电机同时驱动 桨 + 双翼 + 双轮**；设计坐标 **+X = 前进**、地面 Z=0；
65 件、装配约 196 g；翼扑动 27.4°、翼尖离地 73.5 mm。
（出处：源树 `design/parameters.json` · `design/parts.json` · 本仓 `design/` 同一份逐字节副本。）

## 2 · 可行性关口（最先做，已过）

**做法**（全部写操作只落 `/tmp` 与本 app 目录；源树只读；未跑 `cargo build`，内核用副本）：

```bash
cp kernel-rs/target/release/simspace-kernel /tmp/sp-kernel-feasibility   # 内核副本,避开 teammate 重建
bash apps/flap-plane/tools/feasibility_kernel_check.sh                   # 38 条全跑 + car_moves 对账
```

扩展装载：`.so` 用源树**已编好的产物**（`ext/libs/libmech_ext.so` / `libjoint_ext.so`，2026-11-23 编；
头文件来自主仓 `kernel-rs/include/simspace_ext.h` —— **今天的 ABI 与它当年用的完全一致**，无需重编；
家族库 `/simspace-root/lib/library/contact/ext/libs/*.so` 一并软链进 `/tmp` 装载目录
—— 内核 `--registry <目录>` 装载面还在（`kernel-rs/src/main.rs` · ADR-0043 纯增）。

**结果**（机读全表：[`runs/feasibility-digest.json`](./runs/feasibility-digest.json)）：

| 口径 | 数字 |
|---|---|
| 请求 | **38/38** `status=normal`、`error=null` |
| **语义逐字段一致**（判定结论 + witness 目标/量/值/阈值/裕度 + step/time，vs 源树旧 38 信封） | **38/38，不一致 = 0** |
| 字节逐位相同 | 0/38 —— **已知结构性差异**：新内核信封带 `kernel_issued`（ADR-0053 内核签发值），旧信封没有 ⇒ 字节必变、语义不变 |
| 关键判例 `car_moves` | 结论 **成立** · `x_body = 0.41450983390386903` m ≥ 0.10 · 裕度 0.314509833903869 · step 15000 · time ≈ 3.0 s —— 与源树旧信封**逐字段完全相同** |

⇒ **结论：迁移可行**。不只是"格式仍被接受"，而是**物理结论逐位没漂**。
（全量大信封 96 MB/条 **不入仓**，在 `/tmp`；仓里只留语义摘要 + 哈希 = `runs/feasibility-digest.json`。）

## 3 · 三层真源（谁生成谁，别再搞混）

| 层 | 是什么 | 在哪 | 状态 |
|---|---|---|---|
| ① **几何/参数真源** | 手写的设计真值（零件/接口/参数/派生算式） | `design/{parameters,parts,joints,cad-derived,derived}.json` | ✅ 已迁（与源树逐字节一致，`cmp` 已验；SHA-256 见 `runs/feasibility-digest.json` 同批记录） |
| ② **运行定义**（大） | 内核请求的 `definition` 段 | `models/definition-{a..e}.json`（5 份去重定义） | ⚠ **派生产物**，由源树 `lib/build_models.py`（115 KB，未迁）从 ① 生成；生成器依赖源树 `lib/` 工具链（`gear_math.py` · `parts_geom.py` · `calc_flap.py` 等）⇒ **迁生成器登记为下一步**，别写成"已迁" |
| ③ **每判据的运行输入**（薄覆盖） | `space_id`/`steps`/`judge`/`probes`/`params`/`_needs_registry` | `models-ext/<name>.request.json`（36 份）+ `models/flap-plane-fit*.request.json`（2 份） | ✅ 本轮新格式（Lead 去重方案：59 MB → ~3 MB） |

**哈希守卫（怎么用）**：每份薄覆盖带 `definition_ref` + `definition_sha256_16`
（= sha256(canonical_json(definition)) 前 16 位，canonical = `json.dumps(sort_keys=True, ensure_ascii=False, separators=(',',':'))`）。
组装器 `tools/assemble_request.py --check` 会现算定义哈希并对账；**改了定义没同步覆盖 ⇒ 拒跑**（防静默漂移）。
先例：`apps/telehand/tools/build_space.py` 的 `CATALOG_AS_OF` + `CATALOG_CONTENT_SHA256`。
派生的查看器场景文件（`*.scene.json`，38 × ~800 KB）**未迁**（源树保留；由生成器重建）。

★ **定义是源树的冻结副本，不自动跟随**：5 份 `definition-*.json` 是源树 `lib/build_models.py`
在源树最后一次生成时产物的**逐字节复制** ⇒ 若源树的生成器/真源以后改了，主仓这份**不会自动跟**。
核对口径：主仓这份以 `runs/feasibility-digest.json` 里记录的 `design_truth_sha256`（design 五件真源
的 SHA-256）与各定义的覆盖哈希守卫为准 —— 与源树不一致时以源树为准重新生成并同步哈希，不许静默漂。

## 4 · 运动期望（EXP-R1…R11）—— 已迁 + 已被统一仲裁程序真判

迁移件：[`catalog/motion-expectations.json`](./catalog/motion-expectations.json)
（格式严格照 `apps/telehand/catalog/motion-expectations.json` = `simspace-motion-expectations/1.0`，
ADR-0071 可证伪三件套：source / applies_if / falsifiers；原表语义·条件·可证伪项逐条保留，
原文对照表逐字节复制在 [`docs/运动模式期望表.md`](./docs/运动模式期望表.md) 与
[`docs/期望对账表.md`](./docs/期望对账表.md)）。

**统一仲裁程序实测**（`tools/validate/check_motion_expectations.py`，2026-12-26 起 `--registry` 透传 +
成员级观测量维度修复；口径见 `criterion_basis` 结构化字段，H04 真机检）：

| 期望 | 仲裁结论 | 归因 | 与源树最新账（对账表 + 源树 runs 信封）一致？ |
|---|---|---|---|
| EXP-R1 减速比涌现 | 成立 | — | ✅（源树 gear_ratio 信封成立） |
| EXP-R2 齿面力上限 | 成立 | — | ✅ |
| EXP-R3 角游隙半齿距 | 成立 | — | ✅ |
| EXP-R4 拍击率上限 | 成立 | — | ✅ |
| EXP-R5 稳态转速 | 成立 | — | ✅ |
| EXP-R6 不堵转 | 成立 | — | ✅ |
| EXP-R7 能耗预算 | 成立 | — | ✅ |
| EXP-R8 滑移率上限 | 成立 | — | ✅（见下方 ★ 注） |
| EXP-R9 减速箱标称 | **判不了 → 未覆盖** | 未覆盖 | ✅（源表原文即"标称注入,非观测,无独立判据"；不硬凑） |
| EXP-R10 冠级不打滑 | 成立 | — | ✅ |
| EXP-R11 车动了 | 成立 | — | ✅（x_body 0.4145 m；主控原话 EXP-R11 载于期望表） |

★ **EXP-R8 的历史账要读对（ADR-0071 `preconditions` 同源的实例）**：`docs/期望对账表.md` §3/§4.1 写"不符
（1.952/1.981，保持红）"是 **P-G10d（摩擦正则化尺度 v_ref 1e-3→3e-2 m/s）落地之前**的账；P-G10d 之后源树机检同为
**成立**（源树 `runs/flap-plane-no_slip.envelope.json`：`slip_abs_max_steady = 0.00884 ≤ 0.02`，
本轮实证）⇒ **不一致条数 = 0**。这正是"**期望的适用前提变了 ⇒ 旧账不算数**"的实例：
期望的结论挂在它声明的口径前提上（v_ref 是数值化尺度，属于期望的适用前提）⇒ 与主仓 ADR-0071 的
`preconditions` 机制同源；时间线见该表 EXP-R8 行的 P-G10d 注。

**H02 纪律报告**（不判红，迁移范围说明）：统一程序报"无主判据 22 条"
（`dowel_play_ok` · `gear_mesh_ok` · `joint_face_hold_ok` 等）—— **不是漏登记**：源树期望表覆盖
28 条判据，本轮只迁了**动态类 11 条**（EXP-R*）；静态几何/降维类（EXP-G*/S*/J*）在主仓框架里
**没有对应判据**（B13/B14 静态几何机检、asm 链过盈账等仍在源树 `check_consistency.py`）⇒ **只登记、不硬凑**。

## 5 · 摩擦口径对拍（只读对比；不改主仓 `mech.push_slide` 一行）

| | flap-plane `mech.dyn`（私有扩展 `ext/mech_ext.c`） | 主仓 `mech.push_slide@1.0`（`kernel-rs/src/fixtures.rs`） |
|---|---|---|
| 摩擦律 | **正则化库仑**：`f_ground = −μ_g·n_tot·tanh(v_slip/v_ref)`（mech_ext.c:130,479-480） | **理想静/动库仑**：`|F| ≤ μ_s·N` ⇒ 不动；否则 `a = sign(F)·(|F|−μ_k·N)/m`（fixtures.rs:4550-4568 语义注） |
| 对象 | **轮-地**：带轮转动自由度（ω_W 状态）⇒ 滑移是涌现观测量 `slip=(ω_W·R−v_body)/max(|ω_W·R|,|v_body|)`（mech_ext.c:185） | **滑块**：无轮动力学，轮子当滑块 |
| 正则化尺度 | `v_ref` 1e-3 → 3e-2 m/s（P-G10d，**数值化尺度非物理属性**；1e-3 比模型逐拍滑移摆幅 ±0.0329 m/s 小一个量级 ⇒ 摩擦每拍进饱和区 + 一拍延迟 ⇒ 2 拍极限环；3e-2 后稳态 |slip|max 0.16873 → 0.00080；出处：`design/parameters.json#/ground_slip_ref_speed_mps` 全文） | 无正则化（理想粘-滑，V_EPS=1e-12 判静止） |
| 步长依赖 | T2 逐帧；稳态类判据窗口 t∈[2,3] s 均值、步长 2e-4 s（`criterion_basis`） | T2 半隐式欧拉；文档实测 dt=0.01 ⇒ 1.01 m、dt=0.001 ⇒ 1.0001 m，一阶收敛比值 0.5000（gravity-and-planar-motion.md §4） |
| 位移语义 | 涌现积分量：基线 x_body(3 s)=0.4145 m（本轮实证） | **乐观上界**：滚动阻力 < 滑动摩擦 ⇒ 滑块口径的位移偏大（fixtures.rs「滑块口径」注） |
| 权威/对拍 | 无独立权威（μ_g=0.6 [估] 橡胶-木，parameters.json）；可失败性靠 F 系列翻转证据 | `tools/validate/benchmark_gravity.py` 19 行全绿（最大相对差 6.6e-16）；快照钉住 |

**关系结论**：两者不可互相替代——`mech.push_slide` 是"推不推得动"的**粗口径/上界**（无轮、无滑移率、
无正则化极限环），`mech.dyn` 是这台车的**细口径**（轮动力学 + 正则化 + 换向级 + 三级齿轮 + 电机 + 能量）。
若要把 flap-plane 的地面物理升为主仓库条目，正则化参数（v_ref）必须作为**显式声明的数值化尺度**进
定义层（不许冒充物理属性），并沿用 P-G10d 的"先声明后仿真"纪律。

## 6 · 候选提升清单（下一步"真正变成第五台 app"的路线图 · Lead 提供材料 · 本仓已按注册表复核）

兄弟树扩展注册了 **22 个模型 id**（2026-12-27 按各 `.c` 的 `entries[]` 注册表逐个数过，与 Lead 复核一致；
**不取头注释** —— 见下方 ★），可直接对照主仓现象/缺口（Lead 已把 `models/physics-gaps.json`
5 条缺口改精确：`aero.thrust` / `flight.stability` / `struct.connection_failure` 改判
「**有原型实现但未入主仓库**」；`aero.lift` / `aero.drag` 经核仍缺；status 一律不变——
**未入主仓 · 未进 L-11 · 无 conformance**；真仓 `d44f87d`）：

| 源文件 | 注册数 | id |
|---|---|---|
| `aero_ext.c` | **12** | `aero.drive` · `aero.prop` · `aero.surface` · `aero.rudder` · `aero.surface_peak` · `aero.rudder_peak` · `aero.publish` · `aero.check_le` · `aero.check_ge` · `aero.check_eq` · `aero.check_cg` · `aero.check_servo`（其中 `aero.check_cg` = **配平判据**） |
| `joint_ext.c` | **3** | `joint.demand` · `joint.face` · `joint.face_hold`（**56 接触面逐面承载/脱开**） |
| `mech_ext.c` | **7** | `mech.dyn` · `mech.gravity` · `mech.publish` · `mech.check_le` · `mech.check_ge` · `mech.check_eq` · `mech.check_balance` |
| **并集** | **22** | 12 + 3 + 7,无跨文件重复 |

★ **已入库的开头两个**（2026-12-27 · ADR-0075，"22 个"路线图的第一次兑现）：`aero.prop@1.0` +
`aero.drive@1.0` 已进 `models/catalog.json`（86 条）与 conformance（§11.21 · 用例
aero-prop-thrust / aero-drive-spinup），`aero.thrust` 缺口关闭；它们的 **app 级 L-11 读集对账**
由全库演示空间 [`../benchmark/experiments/propulsion/`](../../benchmark/experiments/propulsion/README.md)
承载（propulsion.space.json · 负向测试已证 L-11 能抓它的读集漂移）。

★ **文档与实现对不上时,以实现为准、并把差异写下来**（源树只读 ⇒ 只登记、不改它）：
两条头注释都是**陈旧的** —— `aero_ext.c:15` 写"注册项(8 个)"但 `entries[]` 实注册 **12** 个
（多出 `aero.publish` · `aero.rudder` · `aero.rudder_peak` · `aero.surface_peak`）；
`mech_ext.c:18` 写"8 个"实注册 **7** 个（注释里的 `statics.rolling_pose` 只是文档引用,不是注册项）。
**以注册表 `entries[]` 为准。**

⇒ **提升为库条目需走**：ADR → Rust 化进 `kernel-rs/src/`（或保留 .so 但进注册表清单）→
`models/catalog.json` 登记 → `conformance/fixtures.md` 规格 → `models/physics-coverage.json` 覆盖
（L-11 真覆盖）→ 三方一致机检。**多轮工程，本轮不做。**

## 7 · 诚实边界（★ 尚未升为第五台 app 的三条）

0. ★ **它飞不起来** —— **升力与阻力仍缺**（`aero.lift` / `aero.drag` 经核兄弟树也无实现 ⇒ 缺口成立），
   桨推力/扭矩（`aero.prop`/`aero.drive`，ADR-0075 已入库）只解决"推进"，不解决"机翼气动" ⇒
   「能判一架飞机」的物理**没有解决**，这条是本 app 所有结论的**第一前提**。
1. **模型仍是私有扩展，未入主仓库** ⇒ `tools/validate/check_space_library_reads.py`（L-11）不覆盖它
   —— 这也是本 app **不放 `space/` 目录**的原因（放进被扫目录会 `impl_not_in_catalog` 判红）；
   空间定义以 `models/definition-*.json` 形态住在 app 内（Lead 2026-12-26 落位规格）。
   ★ 例外：已入库的 `aero.prop` / `aero.drive` 的 app 级读集对账由
   [`../benchmark/experiments/propulsion/`](../../benchmark/experiments/propulsion/README.md)
   （全库演示空间）承载 —— **库级覆盖已闭合**，但那是库的演示，不是这台车的场景。
2. **八道按 `apps/*` 硬编码清单扫的门禁不审它**（缺 `catalog` 制造真源 / `visual-map` /
   `manufacturing` / `run/out`）⇒ 它现在**不是可下单制造包**。
3. **静态几何/降维类期望（EXP-G*/S*/J*）在主仓框架里没有对应判据** ⇒ 只登记在
   `docs/运动模式期望表.md`（逐字节副本），**不硬凑**；H02 报的 22 条"无主判据"即此。

另三条（工作层）：④ 生成器 `lib/build_models.py` 及其工具链**未迁**（§3 层②）；⑤ 摩擦口径对拍是
**只读对比**，主仓 `mech.push_slide` 未动；⑥ 全量信封未入仓（96 MB/条，`/tmp`），仓里只有语义摘要。

## 8 · 复跑命令

```bash
# 可行性(38 条全跑 + car_moves 对账;写 /tmp,源树零写)
cp kernel-rs/target/release/simspace-kernel /tmp/sp-kernel-feasibility
bash apps/flap-plane/tools/feasibility_kernel_check.sh

# 覆盖↔定义哈希守卫
python3 apps/flap-plane/tools/assemble_request.py --check

# 单条组装(供 --request 用)
python3 apps/flap-plane/tools/assemble_request.py flap-plane-car_moves -o /tmp/car.json

# 运动期望统一仲裁(11 条;~15 分钟)
REG=/tmp/fp-registry; mkdir -p $REG
for so in /simspace-root/projects/simspace-apps/flap-plane/ext/libs/*.so /simspace-root/lib/library/contact/ext/libs/*.so; do ln -sf "$so" "$REG/00_$(basename $so)"; done
python3 tools/validate/check_motion_expectations.py \
  --space apps/flap-plane/models/definition-c.json \
  --expectations apps/flap-plane/catalog/motion-expectations.json \
  --variants-dir /tmp/fp-none --out-dir apps/flap-plane/out \
  --app-dir apps/flap-plane --registry $REG --steps 15000
```

> **38 份信封基线（任务⑤ · 2026-12-26 已收口）**：最终内核（git `0b16848`，P0/P1a/P1b/P2/P3/P5/P7
> 落地后）重跑 38 条 ⇒ **38/38 normal · 与源树旧信封语义不一致 0 · 与上一轮字节 diff 0**
> （P1b scope_skip 改变不触及本 app 的信封）；运动期望仲裁同内核复跑 **10 成立 / 1 未覆盖，无漂移**
> （D1 红线过）。基线摘要 = [`runs/feasibility-digest.json`](./runs/feasibility-digest.json)
> （含每条新旧 SHA-256 与 kernel 版本注记）；全量信封（96 MB/条）仍不入仓。


## 10 · 制造包补齐 + 视觉资产(2026-12-27 · 第二轮:"可下单的第五台 app")

**A · 制造包**(生成器 `tools/build_manufacturing_package.py --check` 幂等守卫;体例照 telehand 同 schema):
- `package.json`(simspace-manufacturing-package/1.0,**65 行 = bom 67 行账逐件对账**:自制 45 / 外购 20,逐件 出处/材料/工艺/公差带/检验/trust_source);
- `readiness.json`(simspace-order-readiness/1.0,**54/65 就绪**;★ 11 件外购(dowel 销/fuse/轴)厂商规格目录没给 ⇒ **未就绪**,真缺口不凑数,见 material_gaps.md);
- `process-cards/` 45 张(含**关键尺寸**与**检验方法**必备节)· `sheets/` 45 张逐件切割 DXF(ezdxf 可解析)· `parts/` 空(本车无打印件 ⇒ 无 STL,几何=DXF)· `assumptions.json`(A-1…A-5 建模假定,方向图例)· `gaps.md`(G1–G6 人工登记)· `material_gaps.md`(11 件待补);
- 门禁镜像核对(C1–C5,与 tools/check_manufacturing_parts.sh 同款逻辑):**OK self=45 stl=0 sheet=45 buy=20**;BOM∩包 集合一致 · 无孤儿几何 · ezdxf 全过。门禁输入 `artifacts/flap-plane/bom.json` 已生成(交付区,不入 git)。

**C · 视觉资产**(生成器 `tools/build_assets.py --check` 内容哈希守卫;体例照 telehand simspace-asset-manifest/1.0 + simspace-mesh/1.0):
- **19/65 件精确网格**(矩形/圆环/无孔多边形的外轮廓精确挤出,mm→m 件局部;**体积对账**:网格面积 vs bom 净面积 ≤1%);
- **网格真值已收口(2026-12-27 · 真几何链路)**:45/45 自制件全有 OCCT 真几何网格;15 件外购 = **装配代理几何**(显式标注);5 件外购按四台体例不建模(not_modeled_by_convention)。旧口径"46/65 无网格"为高估(已废;
- 内容守卫:manifest 记 design/*.json 逐件 SHA + 逐资产 sha256;真源变 ⇒ 重跑生成器(AS_OF=2026-12-27)。


## 11 · 空间真源软链口径(2026-12-27 · A2)

`space/flap-plane.json` → `../models/definition-c.json`(**软链接,单一 inode ⇒ 不产生第二份真源**;
34/36 薄覆盖都指向 definition-c ⇒ 它就是空间真源)。这是为了让既有门禁的 `apps/<app>/space/*.json`
口径成立(Lead 拍板);definition-c/d/e 保持现状不动。check_objects/fidelity_guard/multi_model 等门禁
读的就是这一个文件(六层重算/粒度声明/函数 11 个均按它)。


## 12 · 网格真值与装配 STEP(2026-12-27 · Round 1:"最关键路径"收口)

- **几何解释器进仓**:`tools/geom/parts_geom.py` + `gear_math.py`(自源树 lib/ 逐行移植,零逻辑改写,
  上游 sha256 见 `tools/geom/UPSTREAM.sha256`;真源 design/*.json 与源树逐字节相同已核)。
- **真几何网格链路**:`tools/build_meshes_true.py`(解释器 → OCP 实体:轮廓面拉伸+通孔减+盲槽挖 →
  BRepMesh 三角化 ⇒ simspace-mesh/1.0)。**45/45 自制件全有真几何网格,体积对账逐件 PASS(≤1%,
  最大 Δ=0.5%,中位 0.008%)**;对账表 = `assets/mesh-reconciliation.json`(含 B-rep 体积/网格体积/
  DXF 统计/sha256)。修掉两个真 bug:① xz 平面 sign[1]=−1 的件孔位翻转(rail_l_01 曾 Δ=15.6% ⇒ 修后
  PASS);② 网格有符号体积为负 ⇒ 生成器自动翻转绕向(A9)。
- **清单口径改真**:assets/manifest.json = **60/65 有网格**(45 自制真几何 + 15 外购**装配代理几何**
  显式标注 + 5 件外购按四台体例不建模 = not_modeled_by_convention);gaps=0;逐件对账 = 
  assets/mesh-reconciliation.json。旧口径"46/65 无网格"为高估(外购代理被误记缺口)。
- **catalog 扩张**:visual-map/objects 19 → **60**(geometry_class 区分真几何/装配代理);
  check_objects:对象 60 · 红项 0。fidelity VISUAL-MAP → 已收口;gaps.md G6 → 已收口(真口径)。
- **装配 STEP 试产**:`tools/build_step_flap.py` ⇒ `manufacturing/step/flap-plane-assembly.step`
  (**60 实体 = 45 自制真几何 + 15 外购代理;5 件按体例不建模;45.9 MB** vs 源树 46.6 MB 同量级)
  —— 入不入 git 由 Lead 按体量拍板(未提交)。
