# 0029. IR 顶层段的字段级裁决(两份规格并存时的唯一真源)

- 状态:Accepted
- 日期:2026-10-20
- 相关:ADR-0011(词汇/库/链接器)、ADR-0012(基元与定律)、ADR-0013(开放状态与律)、
  `docs/DESIGN.md` §14(IR 规范)、`docs/research/design-delta/abstraction-and-coupling.md` §0.4

## 背景
2026-10-20,`docs/DESIGN.md` 被升格为完整设计文档(第二部分 §14 给出 IR 顶层段的规范形状),
而**并行进行**的"设计借鉴"调研线也在 `docs/research/design-delta/abstraction-and-coupling.md`
里给出了同一批段的**可执行细化**(落到哪个文件的哪个函数、字段叫什么类型、默认关闭怎么证明逐位一致、当天怎么验)。

两边**说的是同一件事**,但有 27 处字段级出入。若不裁决,实现会各写各的 —— 这正是"两份规格"最常见的失败模式。

## 决策

1. **分工明确**:
   - `docs/DESIGN.md` §14 说**"要有什么"**(段的职责、语义、不变量);
   - `docs/research/design-delta/abstraction-and-coupling.md` 说**"怎么落"**(字段名、类型、试点、代价)。
2. **字段级以 design-delta §0.4 的对齐表为准**;该表未列出的字段视为两方一致。
3. 采纳的主要裁决(完整 27 行见对齐表):
   - **采纳 DESIGN §14 的命名**:`channels[]` 用 `name/unit/init/domain/evolves_by/affects`;
     `relations[].port` 用**字典形** `{port_name: {quantity, direction, matching}}`;
     `library` 用 `id + version`(而非 `id@v2`);`uses[].as` 即命名空间前缀(`prefix` 可选);
     `partitions[].solver` 用字符串 `"builtin:planar"`;`coupling.macro_step` / `max_iter`;
     `coupling.scheme` 用 `sequential-explicit`(并注明 `sequential` 是 preCICE 原名 `serial-explicit` 的别名)。
   - **补 DESIGN §14 未覆盖的**(本线独有):`space.rules.overrides`(按 relation 局部覆盖)、
     `coupling.convergence` **按量分开的数组**(preCICE 形态)、`coupling.on_failure`(对齐 FMI early-return)、
     `partitions[].rate`(多速率)、`entities[].channels[].rate`(fast/slow)、
     顶层 `quantities` 词表(**可选**,缺失时退化为字符串相等即匹配)、
     `library[].params` **同时**给域(schema)与值(实例化)、
     `uses[].variant`(变体)。
   - `space.rules.laws` **增补 `rk4`**;`custom` 只能指向已注册律 id(封闭)。
   - `coupling.determinism` 采纳 §14(种子进 `assumptions`,ADR-0011 已要求)。
4. **未决(留给实施时的裁决)**:§14 的 `class.impl_pref` 与本线 `library[].variants` 职责重叠
   ⇒ 统一为:**`variants` 属零件(同一零件的多种实现),`impl_pref` 属类(用户对该类实现的偏好)**,
   两者不冲突,但 `defaults`/`class` 段与 `library` 段的边界要在 A3 开工时定死。

## 附带的两处事实更正(已独立核实)
1. **OpenSim 的 `Presolve` 在当前 `opensim-core` 已不存在**:
   `OpenSim/Simulation/Model/Presolve/` 目录在 `main` 分支返回 404(同目录其它文件如 `Actuator.h` 正常),
   等价位置是 `Component::finalizeConnections`。⇒ `docs/research/survey-2026-10-similar-systems.md`
   里"OpenSim(组件+连接器+Presolve)"已更正。
2. **FMI 3.0.2 的 Terminals and Icons 是 §2.4.9**(§2.4.8 = Model Structure;
   §2.4.2 = Attributes and Capability Flags;§2.4.3 = Physical Units)。
   ⇒ 凡引用 `terminalKind`/`matchingRule` 处一律用 §2.4.9。

## 后果
- **单一真源确立**:字段级规格只存在于 design-delta §0.4 对齐表;`DESIGN.md` §14 只描述语义。
- 未来任何**并行 session**若也在写同一批段的规格,必须走同样的流程:
  **先看对齐表 → 有出入就更新对齐表并写一条 ADR → 不允许两份各写各的。**
- A1/A2/A3/A6/A7 开工前,应把对齐表里**该 session 负责的字段**摘出来,作为实现依据。

## 备选
- **只留一份规格**(删掉 design-delta 的重复部分):会丢掉"可执行细化"(落点/试点/代价),得不偿失。
- **两份并存不加对齐表**:正是本 ADR 要避免的失败模式。
- **以 design-delta 为唯一真源,DESIGN §14 降级为索引**:会让主设计文档失去自洽性(读者必须跳文件才能读懂 IR)。
