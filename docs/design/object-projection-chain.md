# 从仿真到可下单实物:投影链与关系覆盖

> **一句话**:框架只管**「量的轨迹」**这一段;往下四段各有各的真源 ⇒ ⇒ **「仿真跑通 ⇒ CAD/渲染动画自动有」成立,但前提是「这份定义跑通了」而不是「那串数字」**;而「跑通了却还有"没有"」的精确来源不是表达力不足,是**关系落在了三个落点、只有一个会被仿真求值**。
>
> 事实核对日期:**2026-12-28**。机检:`python3 tools/validate/check_joint_coverage.py`(本文 §5 的全部数字由它打出)。

---

## 1 · 五步投影链:框架管哪一步

| 步 | 产出 | 真源 | 框架管吗 |
|---|---|---|---|
| **0** | 量的轨迹 + 判定 | 空间定义(成员/函数/判据) | ✅ **框架只管这一步** |
| 1 | 件 ↔ 成员身份 | 定义里的 `attrs.part_ids` / `member_id` | ❌ 接缝(人声明) |
| 2 | 几何(网格 / CAD) | `geom_shape` · `geom_size_x/y/z` · `geometry.asset_mesh` | ❌ 装载期扩展(handbook M-2:「3D 建模在系统之外」) |
| 3 | 装配(挂接树) | `geometry.placement{parent,frame,offset}` / `design/joints.json` | ❌ 接缝 |
| 4 | 量 → 自由度绑定 | 成员 `attrs.geometry.placement.read/op` | ❌ 接缝(**物理上不可省**,见 §2) |
| 5 | 制造 / BOM / 下单包 | 件表 + 工艺卡 + 公差 | ❌ 装载期扩展 |

**边界出处**:`docs/design/handbook.md:176`(场景 M-2)——「3D 建模在系统之外(装载期扩展,产出是属性)」⇒ ⇒ **七层契约里没有「装配/几何结构」那一层,也不该加**(加了会造双真源)。

---

## 2 · 「仿真跑通 ⇒ CAD、渲染动画自动有」——成立条件

**机制(已在跑,不是承诺)**:动态 CAD 管线是**两路输入相乘** ——

| 路 | 来自哪 | 出处 |
|---|---|---|
| 形状 + 装配树 | **定义**(space file) | `tools/mesh-export/src/main.rs:10`(读 `geom_shape`·`geom_size_x/y/z`·`pose.position`)· `:72`(读 `geometry.placement` 的 `read/op`) |
| **位姿 / 时间轴** | **仿真信封快照** | `tools/package/build_dynamic_cad.py:247`(`ensure_snapshot_envelope`)→ `mesh-export --envelope`(`main.rs:74` 读 `run:probes.snapshots[].blocks`) |

⇒ 实测(2026-12-28):**五台**(telehand / coffee-switch-actuator / lab-thermal / laser-engraver / flap-plane)`run/out/dynamic-cad/` 五件套齐(`animation.glb` · `motion/pose_*.step` · `preview/frame_00000.png` · `manifest.json` · `README.md`);flap-plane 的 GLB 21.2 MB / 59 成员。**rc-plane 是六台里唯一没有的**,已按 ADR-0076 在它自己的 `catalog/fidelity.json` 显式登记「未交付(DYNAMIC-CAD)」。

**⇒ 三类东西必须分清**:

| 类 | 内容 | 判据 |
|---|---|---|
| **自动投影** | 几何尺寸 · 爆炸距离 · 重心 · 公差链 · 帧状态 · 制造包 · 下单包 | 同一份定义 ⇒ **同源** ⇒ 仿真跑通即成立 |
| **需选真源** | 装配树:定义 `placement` 一份 · CAD/XCAF 一份 | **今天存了两份** ⇒ 动态 CAD 读的是定义那份 ⇒ ⇒ 两者会漂 |
| **必须声明且不可推导** | 件 ↔ 成员身份 · 量 → 自由度 | 量→自由度**物理上不可省**(`theta_A` 驱动螺旋桨轴 vs 尾舵 = 同一转动自由度/惯量/反作用 ⇒ 内核原理上分不出) |

**⇒ 结论**:**「自动有」的前提是「映射已声明」**;而声明里**只有量→自由度是物理上不可省的**。⇒ ⇒ 框架该做的**不是加层**,而是:① 装配**一份真源** ② 覆盖度**声明一处** ③ 绑定**收到自由度级**。

**⇒ 一处诚实边界(不能说「全都能有」)**:**纯几何特征**(倒角 / 圆角 / 拔模 / 退刀槽 / 螺纹牙型 / 沉孔)**没有对应物理量** ⇒ 仿真里没有它们 ⇒ 它们的真源是**图纸 / 工艺**,不是仿真。⇒ 精确说法:**仿真能保证「物理上成立」(关系 / 承载 / 摩擦 / 间隙),保证不了「造得出来」(工艺特征 / 刀具可达 / 公差链)** —— 真实工厂里这就是 CAE 与 CAM/DFM 两套体系。

---

## 3 · ★ 关系的三个落点(实测 2026-12-28)

用户追问:「仿真跑通了 ⇒ 摩擦、配合、"不穿模"这些关系都没问题 ⇒ 螺丝孔、榫卯、过盈配合也该在里面 ⇒ **为什么会出现"没有"的情况?还是说目前的系统和我的设计不一样?**」

**⇒ 实测答案:框架完全能表达这些关系**,而且已经判了。flap-plane 的 32 条判据里就有:`joint_fit_ok`(榫卯配合过盈/间隙)· `joint_preload_ok`(预紧)· `joint_face_hold_ok`(榫面承压 + 抗滑)· `dowel_fit_ok` / `dowel_play_ok`(销孔配合 / 间隙)· `bearing_clearance_ok`(轴承间隙)· `gear_mesh_ok`(齿面承压)· `no_slip_ok` / `crown_no_slip_ok`(摩擦不滑)· `prop_clearance_ok`(桨叶不穿模)· `tip_ok` / `ground_balance_ok` / `wheel_load_ok`(不翻 / 接地 / 轮载)· `backlash_ok`(齿侧隙)。

**⇒ 但关系落在三个落点,体例不同,只有一个会被仿真求值**:

| 落点 | 在哪 | 体例 | 会被仿真求值吗 |
|---|---|---|---|
| **S1 物理侧** | 空间定义里带 `attrs.joint_id` / `joint_kind` 的成员 | 量 + 判据 | ✅ **会** |
| **S2 装配侧** | 装配关系清单(榫 / 销 / 胶 / **压配** + `members[]`) | 间接(须经 S1) |
| **S3 登记侧** | `apps/<app>/catalog/fidelity.json` 的 `relations` | **假定 + 投影口径**(`assumes` / `invariants` / `level` / `projection`) | ❌ **不会**(无量、无判据) |

**逐台实测**:

| app | S1 物理 | S2 装配 | S3 登记 | 关系类判据 | 状态 |
|---|---|---|---|---|---|
| flap-plane | **96** | **96**(仓内 + 仓外) | 0 | **11** | ✅ 三侧一致(逐条 + 逐 kind + 双副本逐字节相等) |
| telehand | 0 | 无 | **6** | 0 | ⚠️ `DOWNGRADE` —— 6 条**降级为假定** |
| coffee-switch-actuator | 0 | 无 | **3** | 0 | ⚠️ `DOWNGRADE` —— 3 条降级 |
| lab-thermal | 0 | 无 | **6** | 0 | ⚠️ `DOWNGRADE` —— 6 条降级 |
| laser-engraver | 0 | 无 | **5** | 0 | ⚠️ `DOWNGRADE` —— 5 条降级 |
| rc-plane | 0 | **9**(仓外) | 0 | 0 | ⚠️ `PHYSICS-MISSING` —— **装配侧有 9 条、物理侧 0 条** |

**★ S2 的真源有「两个位置」(实测 2026-12-28)**:
① 仓内 `apps/<app>/design/joints.json`;② **仓外源树** `/simspace-root/projects/simspace-apps/<app>/design/joints.json`
⇒ flap-plane 两处都有(仓内那份是**副本**,今天逐字节相同)⇒ rc-plane **只有仓外**(9 条:`dowel 5` · `slot_pin 2` · **`press 2` —— `press` 就是用户问的「过盈配合」」)
⇒ ⇒ **门禁第一版只扫仓内 ⇒ 漏掉了 rc-plane 的全部 9 条**(把「有 9 条」误报成「未声明」)⇒ ⇒ **门禁自己也要先审一遍**。

**flap-plane 的 S1 ⇄ S2 对账(2026-12-28 实测)**:两侧各 **96** 条 · **双向差集 = 0 / 0** · kind 计数**逐项相等**(`glue 2` · `pin 26` · `mortise 15` · `tongue_slot 53` ≡ `mortise_face 53` —— 榫槽 ≡ 榫面,同物异名)· S2 引用的成员在物理侧**缺 0**。

---

## 4 · 「没有」的精确来源(**三条**,都不是表达力问题)

1. **降级为假定(S3)** —— telehand / coffee / lab-thermal / laser-engraver 的关系写在 `fidelity.relations` 里,体例是**假定**:它们自己的 `assumes` 里明写着「啮合正常(**不判根切/干涉**)」「接触成立(**不判接触力学**)」「安装面导热忽略」「关节间隙忽略」。⇒ ⇒ **对这四台,「跑通 ⇒ 关系没问题」这句推论真的不成立** —— 但它们**诚实写了降级**,机器不会报红。
2. **同物异名,没统一口径** —— telehand **已经有** `arm_joint_1..4` 这种关系角色成员,却没打 `joint_id` ⇒ ⇒ S1 数出来是 0。⇒ 门禁若只认 `joint_id` 就会**误判「它没有关系」**。
3. **「应当存在的全集」只有 flap-plane 有** —— 其它五台没有 `design/joints.json` ⇒ ⇒ **漏项不可检测**(漏了 ⇒ 没有量、没有判据、没有红)。

**⇒ 与你的设计的差别,只有一处**:
> 你的设计 = **一个对象,一次声明,关系是它的一部分**。
> 当前系统 = **物理一份(space)+ 装配一份(joints.json)+ 登记一份(fidelity.relations)**,三份**靠人手对齐**,**没有任何机制强制它们相等**。

⇒ ⇒ **所以框架该加的不是「层」,是「对账 + 把降级变可见」。**

---

## 5 · 新门禁:关系覆盖度对账

**脚本**:`tools/validate/check_joint_coverage.py`(2026-12-28 新增)· **接入**:`tools/check_all.sh` 的「关系覆盖度对账 S1⇄S2⇄S3」· **覆盖矩阵**:`docs/design/app-gate-coverage.md` 第 49 行(清单化 · 六台全覆盖)。

**口径:先算「缺口形态」,再按形态分别处置**(登记**只对形态生效**,漂移类永不可豁免):

| 形态 | 条件 | 处置 |
|---|---|---|
| `DRIFT` | S1 与 S2 都有 ⇒ 差集≠0 或 kind 不等 | ★ **一律判红**(双真源漂移) |
| `UNDECLARED` | S1 = S2 = S3 = 0 | 须登记 `case=UNDECLARED` ⇒ 否则红 |
| `DOWNGRADE` | S1 = 0 且 S2 = 0 且 S3 > 0 | 须登记 `case=DOWNGRADE` ⇒ 否则红 |
| `PHYSICS-MISSING` | S1 = 0 且 S2 > 0 | 须登记 `case=PHYSICS-MISSING` ⇒ 否则红 |
| `ASSEMBLY-MISSING` | S1 > 0 且 S2 = 0 | 须登记 `case=ASSEMBLY-MISSING` ⇒ 否则红 |
| `NO-CRITERION` | S1 > 0 但没有关系类判据 | ★ **一律判红**(声明了却没人判) |
| `DANGLING` | 任一侧引用的成员挂不上 | ★ **一律判红** |
| `COPY-DRIFT` | 仓内副本与仓外真源逐字节不等 | ★ **一律判红** |

**显式登记机制**(沿用 ADR-0076 + 一处扩展):`apps/<app>/catalog/fidelity.json` 的
`known_boundaries` 条目 `{"code":"JOINT-COVERAGE", "case":"<形态>", "level":"缺口", "detail":"<原因>"}`
⇒ ★ **`case` 必须与实际形态一致** ⇒ 登记「降级」**不能**用来放过「物理侧没落」
⇒ ★ 有登记 ⇒ 打印「未覆盖 · 已登记」(**不判红**)⇒ ⚠ **登记 ≠ 通过**:输出行不许显示 ✓
⇒ ★ 没有登记 ⇒ 判红 ⇒ ⇒ **「我没写关系」和「关系都判过了」在输出上必须长得不一样**(★ 不许静默 0)。

**已登记(五台)**:telehand / coffee-switch-actuator / lab-thermal / laser-engraver = `case=DOWNGRADE`;rc-plane = `case=PHYSICS-MISSING`(9 条在仓外,物理侧 0 条)。

**验收(本轮已跑)**:
```
python3 tools/validate/check_joint_coverage.py     # → ✓ 关系覆盖度全绿(exit 0)
python3 docs/design/selfcheck.py                   # → 421/421 通过
python3 tools/validate/check_app_gate_coverage.py  # → 结果:无硬红(点名 0 条)
```
**负向自测(本轮已跑)**:往 `apps/flap-plane/design/joints.json` 注入一条假 joint(`j_TAMPER`)⇒ 门禁**报 4 项红并逐条点名**:
① 双副本不一致(仓内 vs 仓外)② S2 多出 1 条关系 ③ 两侧 kind 计数不等(`pin` 26→27)④ S2 引用了不存在的成员 ⇒ ⇒ 还原后 md5 与原文一致。

**本门禁管不到的(诚实边界)**:
- 「声明了」只保证它被求值与判定,**不保证「应当存在的全集」本身完备** ⇒ 完备性只能由**人**对着图纸 / 装配清单核(⇒ 属「人工真缺口」,台账 §3cr 第 5 节)。
- **纯几何特征**(倒角 / 圆角 / 拔模 / 退刀槽 / 螺纹牙型 / 沉孔)没有对应物理量 ⇒ 本门禁不管。
- 本门禁**不新增系统概念**、不改扩展 C ABI、不动三动作 / 装载两阶段 / 判定记录四槽。

---

## 6 · 已否决的提法(伪需求,留档以免重犯)

| 提法 | 裁决 | 依据 |
|---|---|---|
| 「框架缺一层装配/几何结构」 | ❌ **伪需求** | handbook M-2 边界已定;加了会造双真源(§1) |
| 「要有唯一的作者入口」 | ❌ **伪需求** | 「作者」= 写真源的动作;提法误导 ⇒ 真问题是**接缝写三处**(`part_ids` / `member_id` / `member_basis`) |
| 「『成员』一词两义 ⇒ 要拆概念」 | ❌ **伪需求** | 框架早有作用域概念(函数读/写作用域 + `env_accept` + `OwnerKey`) |
| 「装配图要进定义语言」 | ❌ **撤回** | 会造第二份装配真源(§1) |

---

## 7 · 待拍板 / 待人补

**待拍板(需人拍板才能动)**:
1. **G-1 装配真源收敛到哪侧** —— 定义 `placement` 一份 vs CAD/XCAF 一份。技术可行:`tools/validate/check_step_assembly.py` 已能用 OCCT/XCAF 读**顶层子节点数 / 叶子名 / bbox**(双轨名解析)⇒ 可做「定义 placement ⇄ CAD 装配」对账;但**五台要先补 `design/joints.json` 才有树可对**。
2. **G-4 绑定收到自由度级** —— 158 条绑定实际只对应 **6 个量名**(`x_body`×145 · `theta_E`×4 · `theta_A`×3 · `theta_C`×2 · `theta_B`×2 · `theta_W`×2)· 3 种 `op` ⇒ 验收 = flap-plane D1 判定 **32 条逐条不变**。
3. **五台把 S3 的关系升级成 S1**(带 `joint_id` 的成员 + 关系类判据)+ 补 `design/joints.json` —— **人工活**,机器推不出来(装配关系不是物理可推导的)。

**待人补(机器推不出的真缺口)**:见台账 §3cr 第 5 节(外购钢种 / 外购件型号 / 椴木密度 / 厂商交期 / 「变体谁来定」)。
