# ADR-0058 · T3 档与"权威只认逐字可核对的出处"

状态:草案(2026-12-11)· 日期:2026-12-11
- 关联:ADR-0054(物理模型库)· docs/design/model-library.md · docs/design/library-gap-ledger.md ·
  docs/design/model-library/t3-mounts.md · docs/design/model-library/authority-report.md
- 实现:tools/model_catalog.py(`--authority-report` · `kind` · T3 约定机检)·
  kernel-rs/src/models/t3_mounts.rs(四条 T3 挂载点的契约)· kernel-rs/src/models/authority_refs.rs(权威常量与第二份转录)
- 对拍:tools/validate/benchmark_tendon.py · benchmark_spring_preload.py · benchmark_friction.py

## 背景

2026-12-11 实测(`python3 tools/model_catalog.py --validate` + 逐条读 `models/catalog.json`):

- 目录共 **69 条**条目 ⇒ **有独立 `authority` 的只有 9 条**
  (`le.hertz_contact` · `gear.rotary_drive` · `gear.mesh_contact` · `gear.mesh_ok` ·
  `gear.contact_pressure_ok` · `contact.stiffness` · `law.material_energy` · `heat.from_power` · `gas.lumped_flow`);
- 其余 60 条里 **54 条只有内部规格出处(`spec` = §x.y)**,6 条连规格都没有(反例/夹具/明确未实现)
  ⇒ **多数物理只是"内部自洽",不是"别人可核对的值"**;
- `tier=T3` 的条目 **0 条** ⇒ EHL 油膜 / 冲击(互补接触)/ 模态 / 有限元这些
  "**框架算不了、但工程要算**"的物理**在库里没有位置**,只活在
  `docs/design/model-library.md` §3 的缺口清单里(文字描述,不可检索、不可核对、无契约)。

两个病根:

1. **"框架算不了"没有位置**。框架做不到的物理要么不写(⇒ 缺口清单里的散文),
   要么被写成 `supported=true` 的近似条目(⇒ **假装能算**)。ADR-0054 已经把
   `tier=T3` 与 `supported=false` 定成字段,但**没有条目**落进去 ⇒ 档位是空的。
2. **"有出处"与"有权威"混为一谈**。目录里 `spec` 指向内部的 §x.y(本仓库自己的规格),
   读者无法据此判断一个数**是不是别人也这么算**。⇒ "库覆盖度"目前只能按"有条目"统计,
   而"有条目"里混着大量内部自洽 ⇒ 覆盖度是**虚高**的。

## 决策

1. **"框架算不了"是一等状态(不是缺陷,是档位)**。
   新增 **4 条 `tier=T3` 条目**:`lubrication.ehl_film`(EHL 油膜/最小油膜厚度)·
   `impact.impact_response`(冲击/互补接触,手册 §6 D-5)· `modal.free_vibration`(模态/固有频率)·
   `fem.structural_elastic`(结构弹性/有限元)。
   每条**只登记 + 挂载点**,**不实现求解器**,并写全 17 字段:
   `tier:"T3"` · `supported:false` + **理由**(框架目前怎么拒绝它)· `domain` · `scope` ·
   `reads`/`writes`(**框架期望外部求解器读什么/写什么**)· `spec`(要交给哪个外部求解器)·
   `authority`(**外部求解器的标准/权威口径**,逐字可核)。
2. **T3 条目不进 C ABI、不进注册表**。它们是**挂载点**:描述面有位置、可调用面没有 ⇒
   调用方拿不到"看起来能跑、其实判不了"的物理(与 ADR-0054 §3.4 同纪律)。
   落地:契约写在 `kernel-rs/src/models/t3_mounts.rs`(四条 `MountContract`:域 / 外部求解器 /
   reads / writes / 拒绝口径),**没有**任何 `solve()`。
   机检:`tools/model_catalog.py --validate` 强制 `tier=T3 ⇒ supported=false + supported_reason + authority`,
   且"目录有、fixtures.rs 没有"对 T3 条目**豁免**(不进 ABI 的必然结果)。
   ★ **kind 的取法**:本轮取 **`kind:"primitive"`**(沿用仓库既有的"不进 C ABI ⇒ 不在注册表"的
   第二条腿机制 ⇒ **门禁零改动**);`kind:"external"` 已在 `tools/model_catalog.py` 的 `KINDS` 里
   **预留**(若将来给 T3 单开一种 kind,须同时加 `ext::SIMSPACE_CALL_EXTERNAL`(ABI 改动)+ 
   `check_library_truth.py` 的豁免 ⇒ 代价记在这里)。
3. **authority 只认逐字可核对的出处**:标准号 + 章节/式号/表号 + 原文要点,
   或论文 DOI + 式号 + 原文引句。**推导、算例输入、经验值一律不算权威**。
   权威必须能被别人**独立复核**;拿不准就降级成 derived。
4. **derived 行必须显式**:没有权威的量,在对拍脚本里写成 `reference=None` 的 **derived 行**
   (带 `source` 指到推导位置),**不许**拿一个"看起来像权威"的数填进去。
   ★ 本仓库自己的公式(如 `asm.preload` 的 `F = k·(名义间隙 + 就位微移)`)**永远是 derived**,
   不因为"我们算得对"就升级成权威。
5. **权威覆盖率必须可度量**:`python3 tools/model_catalog.py --authority-report`
   按物理域分四个桶(**有独立权威 / 只有 spec / 只有 derived / 无出处**)并**逐条列出**
   ⇒ "补权威"从"感觉"变成"有数字、可追进度"的任务。
   现状 **9/69 = 13.0%**;本轮补 `mech.tendon` · `mech.spring` · `asm.preload` · `asm.friction` 四条
   ⇒ **13/73 = 17.8%**(目标写进 `docs/design/model-library/authority-report.md`)。

## 理由

- **"拒绝"必须显式**:框架算不了的物理,调用方必须**当场知道**,而不是拿到一个 0 或一个近似值
  ⇒ `supported=false` + 理由 + 契约(读什么/写什么)比"没有这条"有用得多:
  它让外部求解器**能接进来**,也让缺口**能被检索、被统计**。
- **权威与内部自洽必须分层**:内部自洽只证明"我们的实现和我们的口径一致";
  权威才证明"这个口径和别人一样"。⇒ 把两者混在一个 `authority` 字段里,
  就没法回答"这个库到底有多少东西是别人也认的"。
- **derived 显式化不丢人**:标了 derived 的量反而**可信**(它没假装);
  隐式混装的量才可怕(读者以为它有出处)⇒ 这也是 ADR-0054 §"诚实口径"的延续。
- **可度量才可推进**:9/69 → 13/73 是一个能被 review 的增量;
  若只写"我补了几条权威",下一个人无法判断还剩多少。

## 后果

- **正面**:catalog 的**可信度分层**变得可查(权威 / 只有 spec / derived / 无出处);
  "库覆盖度"从"有条目"升级为"**有权威**";EHL/冲击/模态/FEM 第一次**在库里有位置**
  (可检索、可统计、有契约);"补权威"成为可追进度的任务。
- **代价**:
  ① 条目数与权威数必须**分开看**(73 条 ≠ 73 条可信)⇒ 任何"覆盖度"的说法都要带桶;
  ② derived 行的数量会**显性化**(短期内显得"更不权威",其实只是**不再冒充**权威);
  ③ `models/catalog.json` 是 Lead 共享文件 ⇒ 本轮**只给补丁**(见
  `docs/design/model-library/t3-mounts.md` §6),由 Lead 接线;
  ④ 对拍脚本里出现**回代口径**(权威的 k 与 F 同源 ⇒ 伸长量由 F/k 反推)时,
  必须标明"验的是公式回代,**不是**独立对拍"⇒ 报告的"权威行"不等于"独立验证"。
- **风险**:T3 条目一旦进 ABI/注册表,就变成"假装能算"⇒ 用 `supported=false` + 不注册来防。

## 备选(与否决理由)

| 备选 | 结论 | 理由 |
|---|---|---|
| **A. 全部记成 `supported=true`**(把 EHL/冲击/模态/FEM 硬塞进 T1/T2) | **否决** | 会**假装能算**:框架给不出油膜厚度/冲击响应/固有频率/FEM 应力,给出来的数是编的 ⇒ 比"没有这条"更坏(读者以为有) |
| **B. 把 T3 当 T2 硬算**(自己写粗糙求解器充数) | **否决** | 同上,只是把"假装"藏得更深;而且粗糙求解器**没有权威可对** ⇒ 违反本 ADR 决策 3 |
| **C. 不新增 `kind`,T3 全用 `primitive`** | **采纳(本轮)** | 沿用仓库既有的"不进 C ABI ⇒ 不在注册表"第二条腿机制 ⇒ 门禁零改动;代价是"挂载点"与"纯函数原语"共用一个 kind(语义略混)⇒ 已在本 ADR 决策 2 里写明,并在 `KINDS` 里预留 `external` |
| **D. 权威只允许标准号,不许论文** | **否决** | 很多物理只有公开文献口径(如绞盘律、库仑律的实测 μ);标准号一刀切会把真实可核的出处挤成 derived ⇒ 覆盖率反而虚低 |
| **E. `authority` 允许填"我们自己推导的公式"** | **否决** | 这正是今天的病根(内部自洽冒充权威)⇒ 决策 3/4 明令禁止 |

## 相关落地稿

- `docs/design/model-library/t3-mounts.md` —— 四条 T3 挂载点的契约 + catalog 补丁(diff)+ 接线清单
- `docs/design/model-library/authority-report.md` —— 权威覆盖率报告(现状/目标/逐条)
- `docs/design/model-library.md` §3 —— 缺口清单同步(T3 四条从"散文缺口"变成"库内挂载点")
