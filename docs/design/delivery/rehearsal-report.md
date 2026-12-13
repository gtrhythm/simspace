# 交付演练报告（rehearsal · 2026-12-02）

> **这是演练,不是交付**：全部动作在副本 `/tmp/simspace-rehearsal` 上做,真源一字未改。
> 目的：回答「三个待决事项(选型 / 紧固件签字 / 采购数据)都做了之后,交付链还剩什么坑」。

## ① 演练假设（模拟值,带标记）

| 决策 | 假设内容 | 说明 |
|---|---|---|
| D1 选型 | coffee=`J-belt-stepper40t-slide`；telehand/lab=`A-baseline`；laser=**无基线变体** | 真实选型仍待人拍板 |
| D2 紧固件签字 | 全部类 `confirmed=true` | 无候选类只填了采购规格 |
| D3 采购数据 | 单价 100.0 元 / 交期 14 天 / 备选来源 / 厂商型号 / 规格页 **全部带 `REHEARSAL` 标记** | 真实采购数据仍待填 |
| D3b 打印工时 | 2.0 h/件 | 真实工时待估 |

### 副本上的实际动作

- 决策前 `所选变体判据 C5` 退出码 1(stderr: )
-   [telehand] D1 变体=A-baseline 归属 part_ids=0(取建议值)
-   [coffee-switch-actuator] D1 变体=J-belt-stepper40t-slide 归属 part_ids=25(取建议值)
-   [lab-thermal] D1 变体=A-baseline 归属 part_ids=0(取建议值)
-   [laser-engraver] D1 变体归属:无基线变体/无归属文件 ⇒ 未归属(诚实留白)
-   [telehand] D2 签字 2 类(有候选)+ 0 类(无候选,只填了采购规格)
-   [coffee-switch-actuator] D2 签字 3 类(有候选)+ 0 类(无候选,只填了采购规格)
-   [lab-thermal] D2 签字 0 类(有候选)+ 2 类(无候选,只填了采购规格)
-   [laser-engraver] D2 签字 2 类(有候选)+ 0 类(无候选,只填了采购规格)
-   [telehand] D3 填模板 20 份 ⇒ apply 退出码 0
-   [coffee-switch-actuator] D3 填模板 39 份 ⇒ apply 退出码 0
-   [lab-thermal] D3 填模板 4 份 ⇒ apply 退出码 0
-   [laser-engraver] D3 填模板 4 份 ⇒ apply 退出码 0
-   [telehand] D3b 打印工时补 1 件
-   [coffee-switch-actuator] D3b 打印工时补 5 件
-   [lab-thermal] D3b 打印工时补 1 件
-   [laser-engraver] D3b 打印工时补 0 件
- 决策后 `所选变体判据 C5` 退出码 1(stderr: )

## ② 就绪度：决策前 → 决策后

| 设备 | 前 | 后 | 变化 |
|---|---|---|---|
| telehand | 112/112 | 112/112 | — |
| coffee-switch-actuator | 130/162 | 130/162 | — |
| lab-thermal | 15/15 | 15/15 | — |
| laser-engraver | 78/78 | 78/78 | — |

## ③ 下单前审计：哪些项被决策点亮、哪些仍红

| 设备 | 检查项 | 前 → 后 | 方向 |
|---|---|---|---|
| telehand | 紧固件连接**已确认绑定**(人签字生效) | 0/76 → 76/76 | ↑ |
| telehand | 外购件有交期 | 0/37 → 37/37 | ↑ |
| telehand | **所选变体**已记录 | 0/1 → 1/1 | ↑ |
| telehand | 变体→件归属已登记 | 新增 | 0/112 |
| telehand | 外购件有备选来源 | 0/37 → 37/37 | ↑ |
| coffee-switch-actuator | 紧固件连接**已确认绑定**(人签字生效) | 0/5 → 5/5 | ↑ |
| coffee-switch-actuator | 外购件有单价 | 125/144 → 144/144 | ↑ |
| coffee-switch-actuator | 外购件有交期 | 0/144 → 144/144 | ↑ |
| coffee-switch-actuator | **所选变体**已记录 | 0/1 → 1/1 | ↑ |
| coffee-switch-actuator | 变体→件归属已登记 | 新增 | 25/162 |
| coffee-switch-actuator | 外购件有备选来源 | 0/144 → 144/144 | ↑ |
| lab-thermal | 外购件有单价 | 0/10 → 10/10 | ↑ |
| lab-thermal | 外购件有交期 | 0/10 → 10/10 | ↑ |
| lab-thermal | **所选变体**已记录 | 0/1 → 1/1 | ↑ |
| lab-thermal | 变体→件归属已登记 | 新增 | 0/15 |
| lab-thermal | 外购件有备选来源 | 0/10 → 10/10 | ↑ |
| laser-engraver | 紧固件连接**已确认绑定**(人签字生效) | 0/12 → 12/12 | ↑ |
| laser-engraver | 外购件有单价 | 0/76 → 76/76 | ↑ |
| laser-engraver | 外购件有交期 | 12/76 → 76/76 | ↑ |
| laser-engraver | 外购件有备选来源 | 12/76 → 76/76 | ↑ |

### 决策后仍不满的项

| 设备 | 检查项 | 通过/总数 |
|---|---|---|
| telehand | 紧固件连接**真源已声明** | 0/76 |
| telehand | 紧固件连接**无候选**(需采购选型) | 0/76 |
| telehand | 装配步骤工具/扭矩**已确认** | 0/77 |
| telehand | 检验量具可在目录采购 | 0/4 |
| telehand | 变体→件归属已登记 | 0/112 |
| coffee-switch-actuator | 紧固件连接**真源已声明** | 0/5 |
| coffee-switch-actuator | 紧固件连接**无候选**(需采购选型) | 0/5 |
| coffee-switch-actuator | 装配步骤工具/扭矩**已确认** | 0/6 |
| coffee-switch-actuator | 检验量具可在目录采购 | 0/3 |
| coffee-switch-actuator | 变体→件归属已登记 | 25/162 |
| lab-thermal | 紧固件连接**已确认绑定**(人签字生效) | 0/14 |
| lab-thermal | 紧固件连接**真源已声明** | 0/14 |
| lab-thermal | 紧固件连接**有目录候选**(待确认) | 0/14 |
| lab-thermal | 装配步骤工具/扭矩**已确认** | 0/15 |
| lab-thermal | 检验量具可在目录采购 | 0/1 |
| lab-thermal | 变体→件归属已登记 | 0/15 |
| laser-engraver | 紧固件连接**真源已声明** | 0/12 |
| laser-engraver | 紧固件连接**无候选**(需采购选型) | 0/12 |
| laser-engraver | 装配步骤工具/扭矩**已确认** | 0/13 |
| laser-engraver | **所选变体**已记录 | 0/1 |

## ④ 紧固件确认：签字是否真的生效

| 设备 | 决策前 已确认/总数 | 决策后 已确认/总数 |
|---|---|---|
| telehand | 0/76 | 76/76 |
| coffee-switch-actuator | 0/5 | 5/5 |
| lab-thermal | 0/14 | 0/14 |
| laser-engraver | 0/12 | 12/12 |

## ⑤ 链路执行记录（退出码）

| 步骤 | 决策前 | 决策后 |
|---|---|---|
| 就绪度(order_readiness) | 0 | 0 |
| 扭矩建议 telehand | 0 | 0 |
| 紧固件确认生效 telehand | 0 | 0 |
| 扭矩建议 coffee-switch-actuator | 0 | 0 |
| 紧固件确认生效 coffee-switch-actuator | 0 | 0 |
| 扭矩建议 lab-thermal | 0 | 0 |
| 紧固件确认生效 lab-thermal | 0 | 0 |
| 扭矩建议 laser-engraver | 0 | 0 |
| 紧固件确认生效 laser-engraver | 0 | 0 |
| 下单前审计(preorder_audit) | 0 | 0 |
| 所选变体判据 C5 | 1 | 1 |
| 下单包构建 | 0 | 0 |
| 下单包门禁(O1–O7) | 0 | 0 |
| 采购清单 | 0 | 0 |
| 交付说明 | 0 | 0 |
| 交付总览 | 0 | 0 |

### 决策后仍红的步骤（明细）

**所选变体判据 C5**

```
== C5 · 所选变体的判据(造的那台必须过判据)==
  [telehand] ✗ A-baseline 判据 7 条 · **不成立 1 条** ⇒ 造出来过不了自己的判据
        cable_loss_ok          **10/10 条不成立**
        ⇒ **设备级缺口**(基线也不成立):cable_loss_ok
  [coffee-switch-actuator] ✓ J-belt-stepper40t-slide 判据 10 条**全过**(来源 run/out/results.json)
  [lab-thermal] ✓ A-baseline 判据 6 条**全过**(来源 run/out/kernel-run-summary.json)
  [laser-engraver] ! screw 的判据产物**无法按变体归属**(该 app 没有任何变体能对到判据产物)⇒ 暂不能据此证明实物过判据(需补变体→判据产物的映射)

结果:有红(待补判据归属 1 台 · 红项 1)
★ 判据不成立 ⇒ 该设备不能按当前选型下单制造(缺口已登记在 apps/<app>/manufacturing/gaps.md)
```

## ⑥ 实测结论

**① 三个决策对『逐件就绪度』完全无影响**（四台前后一致）：就绪度问的是「这一件能不能造」,选型/签字/采购数据**不进入**这条判据 ⇒ 「就绪度满」与「能下单」是两件事,别把前者当后者的信号。

**② 采购类项(单价/交期/备选/打印工时)全部被点亮** —— 它们是**纯数据活**:按类填 `catalog/fills/*.json` 的 defaults → `batch_fill.py --apply` ⇒ 一次生效。工程量 = 目录里外购件的行数,不是人工逐件。

**③ 紧固件签字:有目录候选的,签字 100% 生效**(telehand 76/76 · coffee 5/5 · laser 12/12);**lab 0/14** —— 它 14 条连接**目录里没有对应规格的紧固件** ⇒ 光签字不生效,必须先采购选型(工具会明确报『已签字但无 fastener_id ⇒ 未生效』,不再静默丢弃)。

**④ 变体→件归属仍基本为空**(telehand 0/112 · coffee 8/162 · lab 0/15):建议器只认得 coffee 的 J/K 两族 ⇒ **裁剪采购清单目前是纯人工活**(367 件)。

**⑤ laser 的 16 个变体全是参数改动、没有基线条目** ⇒ 「所选变体」这一格对它**无从填写** ⇒ 需要先给变体表补一条基线(default)条目。

**⑥ 「装配步骤工具/扭矩已确认」不在紧固件签字的覆盖范围内**(四台仍 0/N):紧固件绑定了 ≠ 装配步骤有工具与扭矩 ⇒ 还要人确认一步。

**⑦ 检验量具在目录里买不到**(0/4 · 0/3 · 0/1)⇒ 量具必须**外购并单独登记**,不能指望从零件目录里顺带采购。

**⑧ 选型的「哪一台」没有机器接管 ⇒ 已补上（2026-12-02）**：coffee 的**空间定义是机器族模板**（`motor_kind=dc` · `gear_ratio=30` · `pulley_r=0.0051`），J/K 是**装载期参数覆盖**（`variants/*.json`）。⇒ **空间文件不该被烤成某一台**（烤进去会污染其它变体的计算基准）——正确做法是：**把「造哪一台」记成真源**（`apps/<app>/catalog/selected_variant.json`）并让它**受机检管辖**（`tools/validate/check_selected_variant.py`：**所选变体的判据不成立 ⇒ 门禁红**）。⇒ 本轮已落地：`tools/package/select_variant.py`（记录 + 执行差分表）· `tools/package/derive_variant_parts.py`（**按模型数字**推件,不再靠关键词猜）· C5 机检（含负向测试）。⇒ **仍然要人做**：① 拍板选哪个变体 ② 传动件的具体资产要**人工重新声明并重生成**（N20 ↔ NEMA17、16T ↔ 40T：尺寸变了,资产层得跟着变）③ 变体→件归属确认。⇒ 实测：coffee 十二个变体里**只有 6 个判据全过**（A/B/F/H/I/J）⇒ 拍板范围从 12 缩到 4 种机器。

## ⑦ 本次演练暴露的机制问题（已修）

| # | 问题 | 后果 | 处置 |
|---|---|---|---|
| M1 | 下单包门禁只验**包内自洽**(CHECKSUMS + 包内 verify.json),**不验包 == 当前真源** | 真源改了、包没重建 ⇒ 门禁照样全绿(实测:lab `rack.stl` 已在真源更新,包里还是旧的) | `check_order_package.py` 新增 **O2a:重算真源哈希逐件比对** + 包内 `package.json` 比对 ⇒ 陈旧即红(已用改字节的负向测试验证会红) |
| M2 | 核验把「清单声明的**几何源文件**哈希」直接和「STL 哈希」比 | 苹果比橘子 ⇒ lab `rack` 行**恒不匹配**(声明指向资产网格 .mesh.json,核验对象是 .stl) | 拆成三条口径:① 包内副本==当前真源 ② 声明源哈希==该源文件当前值 ③ 缺文件;`build_order_package.py` + `check_order_package.py` 同步改 |
| M3 | 下单前审计的紧固件项读**真源** `fasteners.json`,而人签字生效写的是 `fastener_bindings.json` | 人已签字却显示「已确认 0/N」⇒ **假红** | 审计改读 `fastener_bindings.json`(与签字工作流同源);真源 declared 另记一行 |
| M4 | 签字「已确认但没有 fastener_id」的连接被**静默丢弃** | 人签了字却什么都没发生,看不出为什么 | `apply_fastener_confirmations.py` 统计并**明说**「已签字但无 fastener_id ⇒ 未生效(N 条)」 |
| M5 | 派生文件(`torque_plan.json` / `fastener_bindings.json`)在链里**没有刷新步骤**,审计又排在确认之前 | 审计读的是上一轮的值 ⇒ 假红 | 链序改为「先派生刷新,后审计」;`tools/check_all.sh` 顶部新增**派生刷新**门禁项 |

## ⑧ 复跑方式

```bash
python3 tools/package/rehearsal.py    # 副本在 /tmp/simspace-rehearsal;真源一字不改
```
