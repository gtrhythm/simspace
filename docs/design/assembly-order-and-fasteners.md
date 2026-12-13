# M8b · 装配顺序与紧固件清单（含爆炸图）—— 落地记录

> **状态**:现行(2026-12-01 · M8b 承接记录,teammate g2-cad)。**不是真源**:挂接树真源是
> space 成员属性 `geometry.placement`;紧固件目录真源是 `catalog/parts-*.json`(外购标准件);
> 扭矩默认档真源是 `manufacturing/process-cards/*.md`(工艺卡装配工序行)。
> **一句话**:每个父子连接都有一行紧固件状态(**查不到依据 ⇒ 显式"未声明",不许编**);
> 装配顺序 = 挂接树拓扑序(先父后子,逐步带校验点);爆炸图 = 沿装配轴外推的层级 STEP + 可视预览;
> 机检 G8/G9/G10 三条实测全绿。

## 1 · 落地物(四台:telehand · lab-thermal · laser-engraver · coffee-switch-actuator)

| 件 | 说明 |
|---|---|
| `tools/validate/assembly_pack.py` | 生成器:读挂接树真源 + 目录 + 工艺卡 ⇒ 产出 ①②③(只读真源;出处 = 输入文件 SHA-256 + 生成器 id/版本) |
| `tools/validate/assembly_pack_check.py` | 门禁机检 G8/G9/G10(§4) |
| `tools/validate/step_assembly.py`(重构) | 抽出可复用 `run(..., explode_map=...)`(M5 真装配生成器;回归:重跑产物语义等价) |
| `tools/validate/m5-check.sh`(增) | 接入 M8b 生成 + G8/G9/G10(三台) |
| `apps/<app>/manufacturing/assembly/fasteners.json` | ① 紧固件清单(schema `simspace-fasteners/1.0`) |
| `apps/<app>/manufacturing/assembly/order.json` | ② 装配顺序(schema `simspace-assembly-order/1.0`) |
| `apps/<app>/manufacturing/assembly/exploded.{step,svg,png,manifest.json}` | ③ 爆炸图(schema `simspace-exploded/1.0`) |

## 2 · 紧固件清单(诚实口径)

**规则**:连接级 `status: declared` **必须可核** —— 真源文本(子成员工艺卡 ∪ 空间属性)同时出现
**父子两个成员 id(词边界)** 与 **紧固型号 token**(`M\d+×\d+` / 螺钉 / 热熔螺母 / ISO 4762 / SHCS)。
查不到 ⇒ `status: "undeclared"` + note"未声明紧固件(真源无该连接的紧固依据 —— 不许编)"。

**实测(2026-12-01)**:

| app | 连接数 | declared | undeclared | 候选池(判据 = 拍板表 catalog_fasteners,**单一实现**) |
|---|---|---|---|---|
| telehand | 76 | **0** | 76 | 2(screw-m3-m4-set 套件 · heatset-nut-m3) |
| lab-thermal | 14 | **0** | 14 | 0(全部需选型) |
| laser-engraver | 12 | **0** | 12 | 0(全部需选型;已有 fastener-shcs-m4x20 / heatinsert-m3 工艺卡与规格页可引) |
| coffee-switch-actuator | 5 | **0** | 5 | 7 |

**候选池判据单一实现**:清单的 `device_default.catalog_fasteners` 直接复用
`tools/package/fastener_decision_table.py` 的 `catalog_fasteners()`(紧固特征规格
直径/螺纹/长度/公差 · 排除耗材 · 套件特例)⇒ 两份表不可能出现两个"候选池"。
**连接级核算缺口**(拍板表逐连接列明):孔位孔径未建模 · 叠层厚度 · 载荷。

⇒ 两步拍板(`tools/package/fastener_decision_table.py` 生成 `fastener_decision.{md,json}`):
第 1 步定候选池;第 2 步逐连接拍板(螺纹规格/长度/紧固方式/沉孔通孔形式/扭矩档;
连接级核算缺口:孔位孔径未建模 · 叠层厚度 · 载荷)。机检 **G8b**:fasteners 每条连接在
fastener_decision.json 都有对应行(两表不脱节) ⇒ 四台 4/4 实测全过。

⇒ **真源现状没有任何"绑定到具体连接"的紧固声明** —— 这是诚实结果,不是缺口漏报:
目录只有**设备级**外购标准件条目(telehand `screw-m3-m4-set`/`heatset-nut-m3` · laser
`fastener-shcs-m4x20`(ISO 4762,McMaster 规格页)· `fastener-heatinsert-m3`),工艺卡只有
**整卡**扭矩默认档(M3=1.2 · M4=2.8 · M8=20 N·m)—— 都不能冒充连接级声明。
**"未声明连接"全量清单** = 三份 `fasteners.json` 的 `edges[]`(status=undeclared 的 100 行),
即后续作者(工程)要逐连接拍板的**工作清单**;设备级默认档在每份 `device_default` 段
(目录条目 + 扭矩默认档 + 来源页),工程师拍板时直接引用。

**紧固件本体进 BOM**:目录 `parts-*.json` 的 `category: "fastener"` 条目已带
`vendor_model / key_specs / source_url / source_checked`(厂商规格页 + 访问日期),
经 M3/BOM 投影管线以**外购件**身份入账;`fasteners.json` 的 `device_default.catalog_fasteners`
逐条引用之(不复制、只引用 ⇒ 单一真源)。

## 3 · 装配顺序 + 爆炸图

* **顺序** = 挂接树拓扑序(先装父后装子;同层按 id 排序 ⇒ 确定性)。每步:装什么 / 工具 / 扭矩 /
  前置步骤号 / **校验点**(挂接边对账:贴合间隙==声明值,N8b 口径 + 复合 bbox 对账)。
  连接紧固件未声明 ⇒ 工具/扭矩显式"未声明"(不冒充)。**与工艺卡(M6)对账**:成员有工艺卡 ⇒
  卡内必须含装配工序(同一件一序);三台 mismatch = 0。
* **爆炸图** = 每成员沿其装配轴(**父→子方向**,世界系)外推 `12mm × 树深`;
  `exploded.step` 为**层级装配**(NAUO + 外推 Location,复用 M5 的 OCCT 存活路径);
  `exploded.svg/png` = 包围盒**示意图**(可看件名与层次;不是渲染,manifest 显式登记);
  `exploded.manifest.json` 逐成员记录轴单位向量 / 距离 / 爆炸前后世界位姿(G10 独立重算对账)。

## 4 · 门禁机检(G8/G9/G10;2026-12-01 三台实测 9/9)

| # | 判据 | 实测 |
|---|---|---|
| G8 | 紧固件清单边集合 == 挂接树边集合(缺 ⇒ 红+列出);declared 可核(证据文件存在 + 父子词边界命中 + 型号 token);undeclared 必须 fastener=null + note 非空 | ✓ 107/107 连接全覆盖(tele 76 · lab 14 · laser 12 · coffee 5) |
| G8b | fasteners 每条连接在 fastener_decision.json 都有对应行(两表不脱节) | ✓ 四台 4/4 |
| G9 | 顺序是拓扑序(每步前置已装 · 前置==父 · 全成员覆盖 · 每步唯一);工艺卡对账 mismatch==0 | ✓(77/15/13/6 步) |
| G8b | fasteners 每条连接在 fastener_decision.json 都有对应行(两表不脱节;拍板表 O7 引用同一份数据) | ✓ 四台 4/4 |
| G10 | 爆炸图件集合 == 成员集合;每件沿声明装配轴偏移 == 声明距离(manifest 与挂接表独立重算对账);exploded.step 自由根恰 1 | ✓(76/14/12/5 成员) |

复跑:`bash tools/validate/m5-check.sh`(含 M5 门禁 7 条 + M8b 三台 + p3-check + selfcheck 回归)。

## 5 · 诚实边界

1. **declared = 0**(§2):紧固件逐连接声明目前没有任何真源依据 ⇒ 全部显式"未声明";
   下一步 = 作者工具(仿 `tools/authoring/attach_trees.py`)把工程拍板的逐连接紧固件
   写回 space 真源(新属性,如 `geometry.fastener = {model, qty, torque}`)⇒ 本清单自动翻绿。
2. **扭矩默认档是工程默认值**(工艺卡原话),不是连接级扭矩声明;默认档只覆盖 M3/M4/M8。
3. **爆炸图是层级外推**(每件沿自身装配轴平移),不做运动学真实拆卸路径(铰链/滑轨的拆卸方向 = 后续)。
4. **OCCT 深遍历段错误**:~120MB 全机层级文档的 TopoDS 深遍历在本环境两次复现崩溃 ⇒
   G10 的几何复核走数据级独立重算 + 浅读取(自由根数);未爆炸侧几何已由 m5_check G6 钉死。
5. **exploded.step 字节序不稳定**:OCCT STEP writer 的实体顺序/浮点末位在两次运行间可漂移
   (实体计数与语义相同)⇒ 本产物验收走语义门禁(G10/OCCT 读回),不走逐字节比对(Rust 侧产物才逐字节)。
6. **覆盖范围**:telehand / lab-thermal / laser-engraver / coffee-switch-actuator(有挂接树的四台)。
7. **装配位姿 = 传入快照的函数(非缺陷)**:同一空间不同快照 ⇒ 不同关节量 ⇒ 不同挂接位姿
   (Lead 2026-12-01 核实:连续两次 mesh-export 同输入的 csg-tree 哈希完全一致,导出器确定)⇒
   pack/check 必须在同一代产物内运行(m5-check.sh ①重生成 → ③b 打包 → 门禁 顺序已保证);
   跨代读旧产物会被 G10 如实判红(stale 检测是特性)。
