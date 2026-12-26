# 运动期望仲裁报告(ADR-0071)

★ 仲裁顺序:**先查仿真 → 后查期望 → 再归因**;归因四分类 = 仿真错 / 期望错 / 设计缺口 / 未覆盖。

| 期望 | 层 | 结论 | 归因 | 说明 |
|---|---|---|---|---|
| `C1.pushed-moves` | L2 | 成立 | — | 推力够 ⇒ 小车被带走 |
| `C2.pushed-moves-too-weak` | L2 | 不成立 | 期望错 | 同一句话,推力不够 ⇒ **不成立** ⇒ 归因到「期望的适用条件」 |
| `C3.no-input-no-motion` | L1 | 成立 | — | 无输入 ⇒ 不动 |
| `C4.self-intact` | L1 | 判不了 | 未覆盖 | 散架(结构连接失效)—— **判不了** |

## 期望纪律(兄弟树 H02–H04 口径 · 只报告不判红)

- **H02 判据↔期望双向对账**:2/3 条判据有期望出处 · **无主判据 1 条**:displacement_ok
- **H03 观测量唯一写者**:1 个观测量 · 无写者 0 · 多写者 0 · 属性冒充 0
- **H04 判定口径已声明**:4 条期望缺口径声明 · C1.pushed-moves, C2.pushed-moves-too-weak, C3.no-input-no-motion, C4.self-intact

## `C1.pushed-moves` —— 推力够 ⇒ 小车被带走

- **说法**:在 push-strong 工况(推力 40 N > 静摩擦上限 μ_s·m·g = 30 N)下,小车应被推动 ⇒ moved = 1、位移约 1 m。
- **出处**:physics-law(docs/adr/0074-gravity-and-planar-motion.md §D3)—— 库仑摩擦:净推力 > 最大静摩擦 ⇒ 起动;a = (F − μ_k·N)/m ⇒ 1 s 后位移 ≈ ½at² = 1 m。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"cart_0": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过
- **适用前提**:成立(全部满足)

## `C2.pushed-moves-too-weak` —— 同一句话,推力不够 ⇒ **不成立** ⇒ 归因到「期望的适用条件」

- **说法**:同 C1 的断言(推力 ⇒ 被带走),但用在 push-weak 工况(推力 20 N < 静摩擦上限 30 N)⇒ 物理上推不动 ⇒ 这条期望**不该**在这里成立。
- **出处**:physics-law(docs/adr/0074-gravity-and-planar-motion.md §D3)—— ★ 这条是**故意的反例**:同一句断言换一个工况 ⇒ 期望不再恒真 ⇒ 归因必须落到「期望的适用条件(applies_if)写窄了」。
- **结论**:不成立
- **归因**:期望错
- **归因依据**:期望自己声明的**适用前提**不成立(push_force = 20.0 不满足 > 30.0)⇒ 这条期望不适用于本工况 ⇒ **适用条件写窄了**(不是设计没做到)
- **逐作用对象**:{"cart_0": "不成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过
- **适用前提**:**不成立**(push_force = 20.0 不满足 > 30.0)

## `C3.no-input-no-motion` —— 无输入 ⇒ 不动

- **说法**:在 push-none 工况(推力 0 N)下,小车不应被移动 ⇒ moved = 0。
- **出处**:physics-law(docs/adr/0074-gravity-and-planar-motion.md §D3)—— 静摩擦:无外力 ⇒ 净力 0 ⇒ 位置不变 ⇒ 「无输入不动」(ADR-0071 的 S2 第二条)。
- **结论**:成立
- **归因**:—
- **归因依据**:成立 ⇒ 无需归因
- **逐作用对象**:{"cart_0": "成立"}
- **健全性 determinism**:通过
- **健全性 dimension-sanity**:通过
- **健全性 baseline-regression**:通过—— 本场景没有预算轨(无 tools/budget.py)⇒ 基线回归不适用;本判决器的另外三件套(确定性/量纲/跨实现)仍然跑
- **健全性 cross-implementation**:通过

## `C4.self-intact` —— 散架(结构连接失效)—— **判不了**

- **说法**:推车不应散架(结构连接不失效)。
- **出处**:requirement(docs/adr/0071-motion-expectation-contract.md §背景)—— 用户原话里的另一半:「它散架了,说明不符合运动期望」。
- **结论**:判不了
- **归因**:未覆盖
- **未覆盖**:★ 「散架」= 结构连接失效 ⇒ 模型库**没有承载/连接失效条目**(只有应力集中 Kt 与疲劳 S-N)⇒ 缺口 `struct.connection_failure` 已登记(ADR-0074 §后果)⇒ ⇒ 本条**判不了**,不许拿「没散架」当通过。

