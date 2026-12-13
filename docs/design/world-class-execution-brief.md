# 世界级路线图 · 执行纪要(goal session 的施工协议)

> **定位**:[`world-class-roadmap.md`](./world-class-roadmap.md) 说"要做成什么";**这份文件说"怎么把它一个一个做出来"**。
> 两者是同一件事的两面:**路线图是规格,这份是施工协议**。
>
> **一句话**:路线图把 8 个 goal 拆成可独立验收的单元;执行时**每个 goal 开一个 goal session**(独立上下文),
> goal session 自己可以再开子 agent 并行推进;**lead 逐个验收、逐个放行**,不允许"一个 goal 半成品就开下一个"。

---

## 1. 执行机制(谁做什么)

| 角色 | 是谁 | 干什么 |
|---|---|---|
| **lead** | 主管会话(本人) | 开 goal session · 定验收标准 · 复核机检与 diff · 放行下一个 goal · 维护任务板 |
| **goal session** | 每个 goal 一个独立上下文的子会话 | **一个 goal 的全部施工**:读源码 → 实现 → 加机检 → 跑机检 → 记档 → 回执 |
| **子 agent** | goal session 自行决定 | goal session 内部再切分并行工作(读代码/写实现/写机检/复核) |

**为什么串行**:8 个 goal 全部落在**同一份 Rust 工作区**(`renderkit`)与**同一批机检脚本**上 ⇒ 并行写会互相踩。
⇒ **一次只开一个 goal session**;goal session 内部可以自由并行(不同文件不同人)。

**为什么每个 goal 一个独立会话**:goal 之间"独立验收、独立记档"是路线图的硬要求 ⇒ 上下文必须干净 ⇒ 不复用会话。

---

## 2. 三不变(每个 goal 都必须守 · 机检自动守着)

1. **证据轨逐字节不变**:`--preset quality`(`cprime_raster`)的行为**一个字节都不许变** ⇒ 13l 参考图与全部既有基线安全。
   - 新能力一律**缺省关闭**(**缺省即不变**):不传旋钮 == 旧行为。
   - 放开并行/非确定采样**只允许**发生在**如实声明**的模式上(`--mode statistical` / `--mode free`),
     `deterministic` 必须保持单线程逐字节可复现。
2. **`docs/design/selfcheck.py` 全绿**。
3. **内核零第三方依赖**(`kernel-rs` 的 `[dependencies]` 必须为空 · ADR-0040);新依赖走既定政策:
   **先引第三方验证效果(观测侧 L1 允许),再自研重写**。

**另两条伴随纪律**(继承自已有的落地记录):

- **掩码不动**:后处理 / 采样 / 色调映射**只改 RGB**;深度与掩码一个字节不动 ⇒ 反查链不破。
  唯一允许改掩码的档是**位移**(L4-c),且须双写 + 资产体检前置。
- **诚实边界**:每个 goal 必须写清"做到了什么 / 没做到什么 / 近似在哪 / 为什么这么近似"。
  **不许把近似写成实现**;没收敛的尝试也要**留结论**(见 `conformance/store-checks.md` §50 的先例)。

---

## 3. 每个 goal session 的工作法(六步)

1. **先读**:路线图里该 goal 的段落 → `docs/design/rendering-textbook.md`(与代码同源的算法教科书)→
   相关源码(`renderkit/src/*.rs`)→ 已有记档(`conformance/store-checks.md` 最近几节)→ `docs/design/goal-ledger.md`。
   **不要重开已定的话题**(`docs/LESSONS.md` §6 的"不要再做"清单)。
2. **设计先于实现**:涉及公式 / 权重 / 能量守恒的改动,**先写推导**(公式 → 符号 → 判据),再写代码。
3. **实现**:落点尽量小、旋钮化、缺省不变;新增能力**不许**顺手改既有旋钮的语义。
4. **加机检**:新机检编号 `14a` 起(13 系列已占 `13a`–`13z`);机检必须是**可跑的脚本**
   (`tools/check_render_quality.sh` 等),**带负向测试**(把条件破坏掉 ⇒ 必须报红)。
   项数不写死在文档里(以脚本末行为准)。
5. **记档**:
   - `conformance/store-checks.md` 追加一节(**§61 起**续号):做了什么 / 实测踩到的坑 / 效果 / **诚实的边界**;
   - `docs/design/goal-ledger.md` 更新对应条目(落地物 ⇒ 守它的机检 ⇒ 缺口);
   - 若新增/修改了 `docs/design/` 下的文档,**必须**在 `docs/design/README.md` 文档地图登记(自检守着)。
6. **回执**:给 lead 一份结构化回执(见 §6),**不要**只说"做完了"。

---

## 4. 复核命令(goal session 自查 + lead 验收都用这套)

```bash
cd /opt/simspace
export PATH="$HOME/.cargo/bin:$PATH"

cargo build --release                     # 工作区根;target 目录钉在 kernel-rs/target
cargo test --release                      # 白盒(含 renderkit 单测)
python3 docs/design/selfcheck.py          # 文档与代码一致性(必须全绿)
for s in check_render_quality check_material_dsl check_pose_handoff \
         check_soiling check_backends check_checks check_goal_ledger; do
  bash tools/$s.sh
done
```

★ 全部命令**只读仓库或写临时目录**;负向测试用完即还原。
★ 二进制路径固定:`kernel-rs/target/release/cprime_raster`(证据轨)/ `cprime_studio`(展示轨)。

> ⚠ **纪律(2026-11-25 G1 验收时踩到)**:★ **`tools/check_checks.sh` 会临时改坏仓库里的文件**(改一个字节 ⇒ 断言机检必须失败),跑完再还原 ⇒
> **它绝不能与 goal session 同时跑**(goal session 正好读那个文件时,会读到被改坏的版本;goal session 正好写那个文件时,还原动作会覆盖它的成果)。
> ⇒ **lead 侧**:验收复核放在**没有 goal session 在跑**的时候做;**goal session 侧**:自己跑负向测试时,**只在自己的临时副本上做**(解引用软链:`tar -h` / `cp -rL`)。

> ★★ **版本控制的真相(G5.5 轮订正 —— lead 此前的说法是错的)**:本工作区**有 git**,在**真源路径**下:
> `git -C /simspace-root/projects/simspace …`(HEAD `a3b0736`)。
> `/opt/simspace` 是它的**符号链接视图**(顶层条目是软链)⇒ 在 `/opt/simspace` 里跑 `git rev-parse` 会**失败**(git 找不到 `.git`)—— ★ **不是"没有版本控制",只是要在真源路径上用**。
> ⇒ **改动的证据应当用 `git diff`**,树哈希(`tools/tree_hashes.py`)只是补充(它能扫到 `.gitignore` 之外的运行产物,也能给出"文件级清单"给并行会话分归属)。
> ⇒ ⚠ 但注意:HEAD 之后**还有未提交的改动**(既有会话遗留 + 本路线图各轮 + 另一条并行会话的中心—投影工作)⇒ **不能**把 `git diff` 的全部内容当成某一轮的改动。
> ⇒ ★ **软链坑(git 也有)**:拷目录必须用真源路径或 `cp -aL`;用 `cp -a` 拷软链目录会**把链接本身拷过去**,后续还原脚本会**穿过链接写回仓库本体**(G5.5 轮踩过一次,已修)。

---

## 5. 编号与落点速查

| 东西 | 规则 | 例子 |
|---|---|---|
| 新机检编号 | `14a` 起,按 goal 顺序 | G1 ⇒ `14a`,G2 ⇒ `14b` … G8 ⇒ `14h` |
| 记档节号 | `conformance/store-checks.md` 续号 | §61(G1)· §62(G2) … |
| 台账 | `docs/design/goal-ledger.md` 逐条更新 | "落地物 ⇒ 守它的机检 ⇒ 缺口" |
| 文档地图 | `docs/design/README.md` 登记每个新增 `.md` | 自检 11.15 会抓漏登记 |
| 数字口径 | 新增"跨文件数字"必须进 README §3.1 | 自检会逐项核对 |

---

## 6. goal session 给 lead 的回执格式(照这个写)

```
【G# · 目标名】状态:完成 / 部分完成 / 阻塞
1. 落地物:文件:行(新增 / 改动 / 删除)
2. 机检:新编号 + 脚本 + 末行项数;负向测试做了什么
3. 复核:自跑的命令与结果(selfcheck / cargo test / 各 check 脚本)
4. 三不变:证据轨逐字节?  自检全绿?  内核依赖为空?
5. 诚实边界:做到什么 / 没做到什么 / 近似在哪
6. 踩到的坑:实测才暴露的(写进 §61 的那种)
7. 未完成项与建议的下一步(如果有)
```

---

## 7. 执行顺序(路线图 §执行建议 的落地)

| 顺序 | goal | 放这儿的理由 |
|---|---|---|
| 1 | **G1** BVH + 多线程 | 后面所有"每像素几十条射线"的性能前提 |
| 2 | **G2** 多弹射路径追踪 + MIS | 消灭最大诚实边界(单弹射 / 无阴影代理) |
| 3 | **G3** UV + 真位移 + 各向异性过滤 | 贴图正确性,收益直接 |
| 4 | **G4** 材质族(透射 / 清漆 / SSS / 各向异性) | 透射最先,视觉收益最明显 |
| 5 | **G5** HDR + 真色彩管理 | 为 G6 bloom 与 G7 降噪铺路 |
| 6 | **G6** 相机效果(DOF / 运动模糊 / 光晕) | 依赖 G1 / G5 |
| 7 | **G7** 降噪 + 自适应采样 | 依赖 G1 / G2;把样本成本打下来 |
| 8 | **G8** 对拍 + 人评 | 收官证明 |

⇒ **一个 goal 验收通过才开下一个**;未通过 ⇒ 先补齐(或如实记为"部分完成 + 诚实边界"),不带着半成品往前走。
