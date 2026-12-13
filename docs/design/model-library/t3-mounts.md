# T3 挂载点 —— "框架算不了"的四条物理(EHL 油膜 / 冲击 / 模态 / FEM)

> **状态**：现行（2026-12-11 · ADR-0058 落地稿）。**不是真源**：条目的真源是
> [`models/catalog.json`](../../../models/catalog.json)（Lead 共享文件，本轮**只给补丁**，见 §6）；
> 契约的可执行形态在 [`kernel-rs/src/models/t3_mounts.rs`](../../../kernel-rs/src/models/t3_mounts.rs)。
> **一句话**：把"框架算不了、但工程要算"的四条物理（EHL 油膜 / 冲击·互补接触 / 模态 / 有限元）
> **在库里落位**——只登记 + 挂载点（`tier=T3` · `supported=false` · 输入输出契约 · 外部求解器的权威口径），
> **不实现任何求解器**，且**不进 C ABI、不进注册表**。

## 0 · 约定（写清楚，后面四条都按它）

| 约定 | 内容 | 机检在哪 |
|---|---|---|
| **T3 = 一等状态** | `tier:"T3"` 表示"框架算不了，交给外部求解器"——**不是缺陷，是档位** | `tools/model_catalog.py --validate` 第 4 项 |
| **必须显式拒绝** | `supported:false` + `supported_reason`（框架目前怎么拒绝它）；**不许静默给 0** | 同上（`tier=T3 ⇒ supported=false + reason + authority`） |
| **挂载点不是实现** | `reads`/`writes` 写的是"**框架期望外部求解器**读什么/写什么"，不是框架自己的接口 | `kernel-rs/src/models/t3_mounts.rs`（`MountContract`） |
| **不进 C ABI / 不进注册表** | T3 条目**不在** `kernel-rs/src/fixtures.rs::library_manifest()`（描述面）**也不在** `make_registry()`（可调用面）⇒ 调用方拿不到"看起来能跑、其实判不了"的物理 | `check_library_truth.py`：按"库原语"登记（**不报红**） |
| **`kind` 的取法** | 本轮取 **`kind:"primitive"`**（沿用仓库既有的"不进 C ABI ⇒ 不在注册表"的第二条腿机制 ⇒ **门禁零改动**）；`kind:"external"` 已在 `tools/model_catalog.py` 的 `KINDS` 里**预留** | `tools/model_catalog.py`（`KINDS`） |
| **authority 怎么算权威** | 只认**逐字可核对**的出处：标准号 + 章节/式号/表号 + 原文要点，或论文 DOI + 式号 + 原文引句；**推导与算例输入不算权威** | ADR-0058 §决策 3/4 |

> ★ **为什么"拒绝"比"没有"好**：缺口清单里的散文（"EHL 未建模"）不可检索、不可统计、没有契约。
> 落成挂载点之后：① 能被 `--tier T3` / `--domain fluid` 检索；② 能被机检统计；
> ③ 外部求解器知道**该读什么、写什么**；④ 调用方**当场知道**框架算不了。

## 1 · `lubrication.ehl_film` —— EHL 油膜 / 最小油膜厚度（点接触）

| 项 | 内容 |
|---|---|
| **物理域** | `fluid`（润滑/油膜）· **scope** `pair`（接触对）· **tier** `T3` · **supported** `false` |
| **要什么外部求解器** | **EHL 求解器**（点接触最小油膜厚度）。★ **ISO 15242 / ISO 15243（EHL 油膜图表）在线未核到全文** ⇒ 不作权威行，只登记为待核（见 §7） |
| **权威（逐字）** | ① `J. Mech. Behav. Biomed. Mater. 2026`（**PMC13814368**）式 (4) 逐字：`h = 4.177·U^0.6·η0·R'^(2/3)·E'^(-7/15)·W^(2/15)`（点接触 EHL 最小油膜厚度；文中注明引 Liu et al. 2007 / Hooke 1977）；同文逐字：`h` = 润滑油膜厚度、`R'` = 约化曲率半径、`U` = 卷吸速度（滑移速度的一半）、`η0` = 大气压下粘度、`W` = 法向载荷、`E'` = 约化弹性模量<br>② `Lubricants 2019, 7(4):29`（DOI `10.3390/lubricants7040029`；Ciulli et al.）—— 油膜厚度的**数字图像实测**（本仓库 `contact.stiffness` 已引用同篇） |
| **输入契约（框架期望外部求解器读）** | `normal_force` · `contact_geometry` · `lubricant_viscosity` · `entrainment_velocity` · `reduced_modulus` · `temperature` |
| **输出契约（框架期望外部求解器写）** | `film_thickness` · `min_film_thickness` · `lambda_ratio` |
| **框架目前怎么拒绝它** | 框架没有 EHL 求解器（无油膜厚度模型、无 λ 比判据、无比热/黏度随温的耦合）⇒ **显式拒绝**（`supported=false` + 理由），**不得静默给 0**（0 会被下游读成"零油膜"） |
| **可复算算例** | 该论文的工况：接触压力 23 MPa（钢球）/ 390–660 MPa（钢球）、滑移速度 1.3–12.7 mm/s ⇒ 算得膜厚 ≈ **0.1–0.3 µm**、λ ≈ **0.21–0.26** ⇒ 外部求解器应能落在同一量级 |

## 2 · `impact.impact_response` —— 冲击 / 互补接触响应

| 项 | 内容 |
|---|---|
| **物理域** | `contact`（接触力学）· **scope** `pair` · **tier** `T3` · **supported** `false` |
| **要什么外部求解器** | **冲击 / 互补接触求解器**（显式积分或实验对标）。手册 §6 **D-5** 明确把冲击列为不支持 ⇒ 这条就是那个缺口的**位置** |
| **权威（逐字）** | `NASA-STD-7002B w/CHANGE 1`《PAYLOAD TEST REQUIREMENTS》§4.2.4（Shock (Mechanical and Pyro)）—— 公开 PDF（`standards.nasa.gov/standard/NASA/NASA-STD-7002`）：<br>· *"Shock testing is performed to verify that the hardware will function as intended after being exposed to the shock environment."*<br>· *"[PTR 10] Pyroshock testing shall be performed as specified in NASA-STD-7003, Pyroshock Test Criteria."*<br>· *"[PTR 11] The minimum probability level that shall be used to define the flight-limit shock level is P95/50."*<br>· *"[PTR 13] When the most severe shock is externally induced, a simulation of that shock shall be applied at the hardware interface."*<br>· *"[PTR 14] … the qualification level shall be 1.4 times the flight-limit level at the hardware interface, applied once in each of three axes."* |
| **输入契约** | `impact_velocity` · `contact_stiffness` · `effective_mass` · `damping_ratio` · `shock_spectrum` |
| **输出契约** | `peak_force` · `contact_impulse` · `contact_duration` · `absorbed_energy` |
| **框架目前怎么拒绝它** | 框架没有互补接触模型、没有接触-冲击耦合求解器 ⇒ **显式拒绝**；**不得用静态接触刚度（`contact.stiffness`）冒充冲击响应**（那是另一个物理量） |
| **量纲要点** | 接触冲量 `J = ∫F dt`（N·s）是**我们自己的契约**（框架内尚无实现）⇒ 落到对拍脚本里是 **derived 行**，不冒充权威 |

## 3 · `modal.free_vibration` —— 模态 / 自由振动（固有频率与振型）

| 项 | 内容 |
|---|---|
| **物理域** | `elastic`（变形/刚度；★ **域词表目前没有 dynamics/振动桶** ⇒ 登记在 elastic，并在 §7 记为词表缺口）· **scope** `member`（结构件）· **tier** `T3` · **supported** `false` |
| **要什么外部求解器** | **模态求解器**（特征方程 `det(K − ω²M) = 0`），且结果必须能被**模态试验**对照 |
| **权威（逐字）** | `NASA-STD-7002B w/CHANGE 1` §4.2.5（Modal Survey）—— 公开 PDF：<br>· *"Modal survey testing is performed to ensure that the mathematical model is sufficiently accurate for load and deflection predictions."*<br>· *"[PTR 15] Modal survey testing shall be performed for all hardware that has significant modes in the frequency range of the launch vehicle CLA"*<br>· *"Significant modes are typically defined as having modal effective mass of greater than 5% but low-mass modes that drive responses in critical areas based on the CLA results may also be considered as targets for a modal survey."*<br>· *"Requirements for modal survey testing and mathematical model verification are specified in NASA-STD-5002, Load Analyses of Spacecraft and Payloads."* |
| **输入契约** | `mass_matrix` · `stiffness_matrix` · `damping_matrix` · `boundary_conditions` · `interface_stiffness` |
| **输出契约** | `natural_frequencies` · `mode_shapes` · `modal_effective_mass` |
| **框架目前怎么拒绝它** | 框架没有质量/刚度矩阵的装配器、没有特征值求解器、也没有模态有效质量这一可比量 ⇒ **显式拒绝**；**不得用静力学刚度冒充固有频率** |
| **为什么要有"模态有效质量"** | 权威把"显著模态"的判据写成**模态有效质量 > 5%** ⇒ 外部求解器不只要给频率，还要给一个**能与试验对照**的量（否则这条挂载点没法被核对） |

## 4 · `fem.structural_elastic` —— 结构弹性 / 有限元

| 项 | 内容 |
|---|---|
| **物理域** | `elastic` · **scope** `member`（结构件）· **tier** `T3` · **supported** `false` |
| **要什么外部求解器** | **FEM 求解器**（网格 + 材料模型 → 刚度矩阵 → 线性方程组），且模型**必须被验证** |
| **权威（逐字）** | `NASA-STD-7009B`《STANDARD FOR MODELS AND SIMULATIONS》§4.2.3（M&S Verification）—— 公开 PDF（`standards.nasa.gov/standard/NASA/NASA-STD-7009`）：<br>· *"[M&S 15] The M&S shall be verified."*<br>· *"[M&S 16] A record of the domain of verification of the verified M&S shall be maintained."*<br>· 定义逐字：*"Verification: The process of determining the extent to which an M&S is compliant with its requirements and specifications as detailed in its conceptual models, mathematical models, or other constructs."*<br>· 定义逐字：*"Validation: The process of determining the degree to which a model or a simulation is an accurate representation of the real world from the perspective of the intended uses of the M&S."*<br>· §4.2.3 逐字：*"There are two distinct aspects of verification: a. Implementation (code) verification … b. Solution verification determines the M&S is working without errors and achieving accuracy goals."* |
| **输入契约** | `mesh` · `material_model` · `boundary_conditions` · `applied_loads` · `contact_interface` |
| **输出契约** | `displacements` · `stresses` · `strains` · `reaction_forces` |
| **框架目前怎么拒绝它** | 框架没有网格/材料装配器、没有单元、没有线性方程组求解器 ⇒ **显式拒绝**；**不得用单点刚度（`contact.stiffness` = πE′L/2）冒充 FEM 结果** |
| **对外部求解器的额外要求** | 权威（NASA-STD-7009B）要求 M&S **被验证**并保留**验证域记录** ⇒ 挂载点的输出必须能被**独立复算**（否则"可核对"无从谈起） |

## 5 · 门禁与机检（都可复跑）

```bash
# ① 目录自检(T3 约定 + 双向核对);补丁落地前先用 --catalog 试跑
python3 tools/model_catalog.py --validate
python3 tools/model_catalog.py --validate --catalog /tmp/catalog_new.json     # 补丁自检(不碰共享文件)

# ② 权威覆盖率(见 docs/design/model-library/authority-report.md)
python3 tools/model_catalog.py --authority-report

# ③ T3 挂载点的契约自测(Rust)
cargo test --release --manifest-path kernel-rs/Cargo.toml t3_mounts
rustc --edition 2021 --test kernel-rs/src/models/t3_mounts.rs      # 独立自测

# ④ 三方对齐(注册表 ⇄ 能力清单 ⇄ CLI 视图):T3 条目按"库原语"登记 ⇒ 不报红
python3 tools/validate/check_library_truth.py
```

★ `--catalog` 是本轮给 `tools/model_catalog.py` 加的口径：**不碰 Lead 共享文件**也能先验补丁。

## 6 · 接线清单（Lead）

**① `models/catalog.json` 补丁（本轮产出，Lead 应用）**—— 统一 diff（`models/catalog.json` ⇒ 补丁后版本）：

```diff
--- models/catalog.json
+++ models/catalog.json
@@ -74,7 +74,10 @@
    ]
   },
   {
-   "authority": null,
+   "authority": {
+    "note": "权威(公差带的标准做法):ISO 286-1:2010 标准公差 IT 表(名义尺寸 12 mm ⇒ IT7 = 18 µm)⇒ 预紧带宽 ΔF = k·Δgap;旁证 PLOS ONE 2024(PMC11271902)逐字 'GB/T 1800.1–2020 (eqv ISO 286–1: 2010)' + IT7 级;★ 预紧链公式 F=k·(名义间隙+就位微移)是**本仓库的合同口径**⇒ 脚本里登记为 derived 行,不冒充权威;★ 条款号/表号未核 ⇒ 只按表值引用",
+    "source": "tools/validate/benchmark_spring_preload.py(同一条脚本;公差带 ⇒ 刚度链的力带)"
+   },
    "depends": [],
    "domain": "contact",
    "id": "asm.preload",
@@ -138,7 +141,10 @@
    ]
   },
   {
-   "authority": null,
+   "authority": {
+    "note": "权威:库仑律 f_s=μ_s N(Micromachines 2025, PMC11945068 逐字);μ 是**算例输入**不是推导量 —— Materials 2026(PMC13805746)逐字 'A friction coefficient of 0.3 was adopted'、Adv Sci(PMC13811706)逐字 'average friction coefficient of 0.088 ± 0.009'、干摩擦带 0.81–0.98(Materials 2026, PMC13514781);★ 滑移累积步长 1e-6 与接触门控是本仓库合同口径 ⇒ derived 行",
+    "source": "tools/validate/benchmark_friction.py(13 行:权威 3 · 跨实现 3 · 自洽 2 · derived 2 · 负向 3)"
+   },
    "depends": [
     "asm.contact_eval"
    ],
@@ -1464,7 +1470,10 @@
    ]
   },
   {
-   "authority": null,
+   "authority": {
+    "note": "权威:Micromachines 2025(CC BY;PMC11945068)式(28)绞盘律 τ^k=τ^{k−1}·e^{−μθ} + IEEE RA-L 2022(PMC9415037)式(6)T(s)=T_base·e^{−λμθ(s)};μ=0.3 逐字 'a friction coefficient of 0.3 was assumed under quasi-static conditions';★ 符号口径差(我们的合同 e^{+μβ} vs 文献的走向衰减 e^{−μθ})是**合同选择**(docs/design/library-gap-ledger.md §M3)⇒ 只比量级 |ln(F_out/F_in)|=μ·θ;弹性侧与滑移代价是本仓库口径 ⇒ derived 行,不冒充权威",
+    "source": "tools/validate/benchmark_tendon.py(13 行:权威 3 · 跨实现 3 · 自洽 2 · derived 2 · 负向 3)"
+   },
    "depends": [],
    "domain": "friction",
    "id": "mech.tendon",
@@ -1497,7 +1506,10 @@
    ]
   },
   {
-   "authority": null,
+   "authority": {
+    "note": "权威:Beilstein J Nanotechnol 2015, 6:25671147(DOI 10.3762/bjnano.6.2;PMC4311649)逐字 'Assuming Hooke's law, its spring constant is [5]';k=(0.195±0.002±0.011) N/m;F=(11.8±0.4±0.3) µN;厂商标称 k=0.18 N/m;律形另有独立第二来源 Sci Rep 2018(PMC5797142)逐字 'Hooke's law represents the relation between stresses (or forces) and strains (or elongations)';★ 回代口径(Δy=F/k 由权威自身数字反推)⇒ 验的是公式回代,**不是**独立对拍",
+    "source": "tools/validate/benchmark_spring_preload.py(14 行:权威 5 · 跨实现 3 · 自洽 1 · derived 2 · 负向 3)"
+   },
    "depends": [],
    "domain": "elastic",
    "id": "mech.spring",
@@ -2053,6 +2065,162 @@
     "p_tank_lag",
     "p_line_lag"
    ]
+  },
+  {
+   "authority": {
+    "note": "★ ISO 15242/15243(EHL 油膜图表)**在线未核到全文** ⇒ 不作权威行,只登记为待核;authority 写的是**外部 EHL 求解器**必须满足的口径(最小油膜厚度式 + 一个可复现算例):外部求解器应能在该算例给出 h≈0.1–0.3 µm、λ≈0.21–0.26",
+    "source": "外部求解器口径:J. Mech. Behav. Biomed. Mater. 2026(PMC13814368)式(4)逐字 h = 4.177·U^0.6·η0·R'^(2/3)·E'^(-7/15)·W^(2/15)(点接触 EHL 最小油膜厚度;文中注明引 Liu et al. 2007 / Hooke 1977)+ Lubricants 2019, 7(4):29(DOI 10.3390/lubricants7040029;Ciulli et al.)油膜厚度的数字图像实测"
+   },
+   "depends": [],
+   "domain": "fluid",
+   "id": "lubrication.ehl_film",
+   "kind": "primitive",
+   "reads": [
+    "normal_force",
+    "contact_geometry",
+    "lubricant_viscosity",
+    "entrainment_velocity",
+    "reduced_modulus",
+    "temperature"
+   ],
+   "scope": "pair",
+   "spec": "docs/design/model-library/t3-mounts.md §1",
+   "summary": "T3 挂载点:EHL 油膜/最小油膜厚度(点接触)—— 框架不算,交给外部 EHL 求解器",
+   "supported": false,
+   "supported_reason": "框架目前没有 EHL 求解器(无油膜厚度模型、无 λ 比判据、无比热/黏度随温的耦合)⇒ 本条**只登记 + 挂载点**:声明'这条物理该由外部求解器算'与输入输出契约;框架遇此条目必须**显式拒绝**(unsupported),不得静默给 0",
+   "tags": [
+    "ehl",
+    "lubrication",
+    "film-thickness",
+    "t3",
+    "external-solver"
+   ],
+   "tier": "T3",
+   "time_scope": null,
+   "unit": "m",
+   "version": "1.0",
+   "writes": [
+    "film_thickness",
+    "min_film_thickness",
+    "lambda_ratio"
+   ]
+  },
+  {
+   "authority": {
+    "note": "逐字要点:'Shock testing is performed to verify that the hardware will function as intended after being exposed to the shock environment.'、'[PTR 14] … the qualification level shall be 1.4 times the flight-limit level at the hardware interface, applied once in each of three axes.'⇒ 冲击/互补接触这条的**外部求解器口径**是:冲击环境(量级/持续时间/三轴)+ 响应(峰值力、冲量、接触持续时间)必须能被外部求解器算出并对照试验验证",
+    "source": "外部求解器口径:NASA-STD-7002B w/CHANGE 1《PAYLOAD TEST REQUIREMENTS》§4.2.4 (Shock (Mechanical and Pyro))逐字:[PTR 10]/[PTR 11]/[PTR 13]/[PTR 14](公开 PDF:standards.nasa.gov/standard/NASA/NASA-STD-7002)"
+   },
+   "depends": [],
+   "domain": "contact",
+   "id": "impact.impact_response",
+   "kind": "primitive",
+   "reads": [
+    "impact_velocity",
+    "contact_stiffness",
+    "effective_mass",
+    "damping_ratio",
+    "shock_spectrum"
+   ],
+   "scope": "pair",
+   "spec": "docs/design/model-library/t3-mounts.md §2",
+   "summary": "T3 挂载点:冲击/互补接触响应(手册 §6 D-5 明确不支持的那一档)—— 交给外部冲击求解器",
+   "supported": false,
+   "supported_reason": "手册 §6 D-5:冲击(impact)明确**不支持**;框架没有互补接触模型、没有接触-冲击耦合求解器 ⇒ 本条**只登记 + 挂载点**:声明'这条物理该由外部求解器算'与输入输出契约;框架遇此条目必须**显式拒绝**(unsupported),不得用静态接触刚度冒充冲击响应",
+   "tags": [
+    "impact",
+    "complementary-contact",
+    "shock",
+    "d-5",
+    "t3",
+    "external-solver"
+   ],
+   "tier": "T3",
+   "time_scope": null,
+   "unit": "N",
+   "version": "1.0",
+   "writes": [
+    "peak_force",
+    "contact_impulse",
+    "contact_duration",
+    "absorbed_energy"
+   ]
+  },
+  {
+   "authority": {
+    "note": "逐字要点:'[PTR 15] Modal survey testing shall be performed for all hardware that has significant modes in the frequency range of the launch vehicle CLA'、'Significant modes are typically defined as having modal effective mass of greater than 5%'⇒ 模态这条的**外部求解器口径**是:特征方程求得的固有频率与振型必须能被**模态试验**验证(并有模态有效质量这一可比量)",
+    "source": "外部求解器口径:NASA-STD-7002B w/CHANGE 1《PAYLOAD TEST REQUIREMENTS》§4.2.5 (Modal Survey)逐字:[PTR 15]+'Modal survey testing is performed to ensure that the mathematical model is sufficiently accurate for load and deflection predictions.'(公开 PDF:standards.nasa.gov/standard/NASA/NASA-STD-7002)"
+   },
+   "depends": [],
+   "domain": "elastic",
+   "id": "modal.free_vibration",
+   "kind": "primitive",
+   "reads": [
+    "mass_matrix",
+    "stiffness_matrix",
+    "damping_matrix",
+    "boundary_conditions",
+    "interface_stiffness"
+   ],
+   "scope": "member",
+   "spec": "docs/design/model-library/t3-mounts.md §3",
+   "summary": "T3 挂载点:模态/自由振动(固有频率与振型)—— 框架不算,交给外部模态求解器",
+   "supported": false,
+   "supported_reason": "框架没有质量/刚度矩阵的装配器,没有特征值求解器,也没有模态试验的对照口径 (模态有效质量) ⇒ 本条**只登记 + 挂载点**:声明'这条物理该由外部求解器算'与输入输出契约;框架遇此条目必须**显式拒绝**(unsupported),不得用静力学刚度冒充固有频率",
+   "tags": [
+    "modal",
+    "free-vibration",
+    "natural-frequency",
+    "t3",
+    "external-solver"
+   ],
+   "tier": "T3",
+   "time_scope": null,
+   "unit": "Hz",
+   "version": "1.0",
+   "writes": [
+    "natural_frequencies",
+    "mode_shapes",
+    "modal_effective_mass"
+   ]
+  },
+  {
+   "authority": {
+    "note": "逐字要点:'[M&S 15] The M&S shall be verified.'、'[M&S 16] A record of the domain of verification of the verified M&S shall be maintained.' ⇒ 结构弹性这条的**外部求解器口径**是:有限元模型必须被验证(code verification + solution verification),并保留验证域记录(⇒ 外部求解器的输出必须能被独立复算)",
+    "source": "外部求解器口径:NASA-STD-7009B《STANDARD FOR MODELS AND SIMULATIONS》§4.2.3 (M&S Verification)逐字:[M&S 15]/[M&S 16]+ 定义逐字 'Verification: The process of determining the extent to which an M&S is compliant with its requirements and specifications as detailed in its conceptual models, mathematical models, or other constructs.' (公开 PDF:standards.nasa.gov/standard/NASA/NASA-STD-7009)"
+   },
+   "depends": [],
+   "domain": "elastic",
+   "id": "fem.structural_elastic",
+   "kind": "primitive",
+   "reads": [
+    "mesh",
+    "material_model",
+    "boundary_conditions",
+    "applied_loads",
+    "contact_interface"
+   ],
+   "scope": "member",
+   "spec": "docs/design/model-library/t3-mounts.md §4",
+   "summary": "T3 挂载点:结构弹性/有限元(位移、应力、反力)—— 框架不算,交给外部 FEM 求解器",
+   "supported": false,
+   "supported_reason": "框架没有网格/材料模型装配器、没有单元、没有线性方程组求解器 ⇒ 本条**只登记 + 挂载点**:声明'这条物理该由外部求解器算'与输入输出契约;框架遇此条目必须**显式拒绝**(unsupported),不得用单点刚度(contact.stiffness)冒充 FEM 结果",
+   "tags": [
+    "fem",
+    "structural-elastic",
+    "stiffness-matrix",
+    "t3",
+    "external-solver"
+   ],
+   "tier": "T3",
+   "time_scope": null,
+   "unit": "Pa",
+   "version": "1.0",
+   "writes": [
+    "displacements",
+    "stresses",
+    "strains",
+    "reaction_forces"
+   ]
   }
  ],
  "gaps": [
@@ -2113,6 +2281,14 @@
   }
  ],
  "note": "2026-12-09 实测条目数 = 69(le 9 / mech 12 / asm 7 / sub 3 / conf 30);任务书上的 62 为计数口径误差,以源码为准",
+ "notes": {
+  "authority_coverage": {
+   "note": "2026-12-11:补 mech.tendon · mech.spring · asm.preload · asm.friction 四条权威 + 四条 T3 挂载点(kind=external)⇒ 有独立权威 9→13;机检:python3 tools/model_catalog.py --authority-report",
+   "target": 13,
+   "total": 73,
+   "with_authority": 13
+  }
+ },
  "schema": "simspace-model-catalog/1.0",
  "source": "kernel-rs/src/fixtures.rs library_manifest()(逐字提取 id/version/kind/scope/reads/writes/summary/spec)"
 }
\ No newline at end of file
```

> ★ **上面的 diff 是完整的**（229 行；可用 `git apply` / `patch -p0` 直接打）：
> 四条 `authority` 补齐（`mech.tendon` · `mech.spring` · `asm.preload` · `asm.friction`）
> + 四条 `tier=T3` 挂载点（`lubrication.ehl_film` · `impact.impact_response` ·
> `modal.free_vibration` · `fem.structural_elastic`）。
> **打之前可以先验**（不碰共享文件）：`python3 tools/model_catalog.py --validate --catalog <补丁后的目录.json>`。
> ⚠ **不要**手工改 `kind`/`tier`/`supported` —— `--validate` 会机检（`tier=T3 ⇒ supported=false + reason + authority`）。

**② `kernel-rs/src/fixtures.rs`**：**本轮不需要改动**（T3 不进 ABI ⇒ 不在 `library_manifest()`、不在 `make_registry()`）。
⇒ ★ 因此**不要**给 T3 条目加注册行：加了它们就变成"可调用"⇒ 变成"假装能算"（ADR-0058 §决策 2）。
**③ `tools/model_catalog.py`**：已改（`KINDS` 加 `external` 预留 · `--authority-report` · `--catalog` · T3 约定机检）—— **无需 Lead 接线**。
**④ `docs/adr/README.md`**：ADR-0058 的索引行 —— **Lead 加**（本轮禁止改该文件）。
**⑤ `docs/design/README.md`**：本落地稿的索引 —— **Lead 加**（本轮禁止改该文件）。

## 7 · 四条 T3 条目的完整字段（Lead 直接贴进 `models/catalog.json` 的 `entries`）

> 四条都：`tier:"T3"` · `supported:false` · `supported_reason` 写明"框架目前怎么拒绝它" ·
> `authority` 写外部求解器的标准/权威口径 · `kind:"primitive"`（不进 C ABI/注册表）· `version:"1.0"`。
> ★ 完整 JSON（含 `summary`/`tags`/`unit`/`depends`/`time_scope`）见本轮补丁文件；
> 这里给的是**字段口径表**，供 Lead 复核：

| id | kind | tier | domain | scope | reads | writes | unit | supported | authority 要点 |
|---|---|---|---|---|---|---|---|---|---|
| `lubrication.ehl_film` | primitive | T3 | fluid | pair | normal_force · contact_geometry · lubricant_viscosity · entrainment_velocity · reduced_modulus · temperature | film_thickness · min_film_thickness · lambda_ratio | m | false | PMC13814368 式(4)（点接触 EHL 最小油膜厚度）+ Lubricants 2019 7(4):29；★ ISO 15242/15243 未核 |
| `impact.impact_response` | primitive | T3 | contact | pair | impact_velocity · contact_stiffness · effective_mass · damping_ratio · shock_spectrum | peak_force · contact_impulse · contact_duration · absorbed_energy | N | false | NASA-STD-7002B §4.2.4（PTR 10/11/13/14） |
| `modal.free_vibration` | primitive | T3 | elastic | member | mass_matrix · stiffness_matrix · damping_matrix · boundary_conditions · interface_stiffness | natural_frequencies · mode_shapes · modal_effective_mass | Hz | false | NASA-STD-7002B §4.2.5（PTR 15 + 模态有效质量 > 5% 的判据） |
| `fem.structural_elastic` | primitive | T3 | elastic | member | mesh · material_model · boundary_conditions · applied_loads · contact_interface | displacements · stresses · strains · reaction_forces | Pa | false | NASA-STD-7009B §4.2.3（M&S 15/16 + Verification/Validation 定义） |

## 8 · 诚实缺口（本轮**没有**解决）

1. **ISO 15242 / ISO 15243（EHL 油膜图表）在线未核到全文** ⇒ `lubrication.ehl_film` 的权威只到
   "公开文献口径 + 一个可复算算例"，**没有**引标准条款号；⇒ 待核项已写进 `authority.note`。
2. **EHL 求解器本身没有实现**，四条 T3 都**只是挂载点**：没有任何数值能被算出来 ⇒
   本轮**没有**"EHL 对拍"这类脚本（T3 不实现 ⇒ 无 `ours` 可打）。
3. **域词表缺 dynamics/振动桶**：`modal.free_vibration` 与 `fem.structural_elastic` 都暂登记在 `elastic`
   ⇒ `--domain elastic` 里混着"变形/刚度"与"振动/结构动力学" ⇒ 记为词表缺口（未改 `domains`）。
4. **手册级 μ 表没核到**（Machinery's Handbook / ASM Handbook / 厂商样本在线不可核）
   ⇒ `asm.friction` 的 μ 口径只到"公开论文里的**逐条带材料对与工况**的取值"，
   不声称是"手册取值范围"。
5. **"冲击"这条只有"环境口径"没有"响应口径"**：NASA-STD-7002B 给的是**冲击试验要求**，
   接触冲量 `J = ∫F dt` 是我们的契约 ⇒ 落到对拍脚本里只能是 derived 行。
