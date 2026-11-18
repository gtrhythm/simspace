# 续做提示词 · M1-R(Rust 内核竖切)—— 交接单

> **给下一个 session 的施工说明**。上一个 session 已经把 M1-R 的主体做完并验证过;
> 这份单子写清**现状 · 已定的约定 · 还差什么 · 怎么验证**,避免重新踩坑或重新推导。
>
> ⚠ **上下文衔接**:所有结论都能在仓库里查到;下面每条都带**文件路径**与**验证命令**。
> **不要凭这份单子改语义** —— 语义以
> [`docs/design/implementation-spec.md`](../docs/design/implementation-spec.md)(16 算法 · 16 不变量)、
> [`docs/adr/0040-rust-core-and-extension-boundary.md`](../docs/adr/0040-rust-core-and-extension-boundary.md)、
> [`conformance/envelope.md`](../conformance/envelope.md)、[`conformance/fixtures.md`](../conformance/fixtures.md) 为准。

---

## 【0. 输入与铁律】

### 0.1 原始任务(照做,别改)

* 提示词:[`prompts/design/implementation-r1-rust.md`](./design/implementation-r1-rust.md)
* 完整说明(本轮的产出):[`docs/design/implementation-r1.md`](../docs/design/implementation-r1.md)

### 0.2 铁律(与原提示词一致,**违反即返工**)

1. **不新增系统概念** —— 六类 + 三动作 + 四槽,一个不多。
2. **不实现"归外部"的东西** —— 无锁/事务/跨机/聚合结论/场求解器/冲击接触求解 …
3. **16 条不变量一条都不能破** —— 每条在验收套件里都有对应用例。
4. **U-4 / U-5 不许写默认值** —— 记录策略、读账阈值**显式必填**,缺了报错。
5. **检查层不许加厚** —— 只有三类检查(装载期诊断 · 判定期记账 · 写侧对账)。
6. **验收套件先行** —— 顺序不能倒。
7. **每条结论配一个能证伪它的用例**。
8. **失败要有分类与证据** —— 语义错误不伪装成资源失败;不许静默失败/静默降级。
9. **性能是一等约束** —— 达不到就**报差距**,**不许改目标**。

---

## 【1. 现在到哪一步了(已完成并验证过)**

### 1.1 四个绿灯(都实测过)

| 检查 | 命令 | 当前结果 |
|---|---|---|
| 验收套件对 **Python 参考实现** | `python3 conformance/run.py --adapter python_ref` | ✅ **81/81** |
| 验收套件对 **Rust 内核** | `python3 conformance/run.py --adapter rust_kernel` | ✅ **81/81**(外加一条**性能差距**单独报告) |
| **差分对拍**(两套实现逐字段比信封) | `python3 conformance/run.py --diff python_ref rust_kernel` | ✅ **81/81 完全一致** |
| 上一轮的单元测试 | `python3 tests/run_tests.py` | ✅ **114/114** |
| 设计自检 | `python3 docs/design/selfcheck.py` | ✅ **184/184** |

> ⚠ **性能差距不算"绿"** —— 跑测器把它单列一节(`GAP`),**不**把用例判成通过了事,
> 也**不**把目标改小(预算仍是 ADR-0040 写死的 **200 ns/成员/步**)。

### 1.2 交付物清单(全部已落盘)

| 东西 | 路径 | 备注 |
|---|---|---|
| **语言中立验收套件** | `conformance/` | `README.md`(总览)· `envelope.md`(信封契约)· `fixtures.md`(夹具库规格)· `cases/*.json`(**81 个用例**)· `run.py`(跑测器 + 差分)· `adapters/{python_ref,rust_kernel}.py` · `fixtures_py.py`(Python 侧夹具实现)· `tools/gen_cases.py`(用例生成器)· `tools/traceability.md`(114 条对照表) |
| **Rust 内核** | `kernel-rs/` | `Cargo.toml`(零第三方依赖)· `rust-toolchain.toml`(版本钉死 1.99.1)· `include/simspace_ext.h`(**稳定 C ABI**)· `src/*.rs`(19 个模块) |
| **内核信封实现(Python 侧)** | `kernel/envelope.py` | CLI 与套件适配器**共用这一份** ⇒ 不会出现口径分叉 |
| **本轮报告** | `docs/design/implementation-r1.md` | T0 三个决定 · 套件 · Rust 内核 · 差分对拍 · 性能差距 · ADR 对齐 · 没做的 |
| **回填** | `docs/design/system-anatomy.md` §10(第 **1/2/3/5** 条)· `docs/design/implementation-plan.md` §9/§9.1 · `docs/ROADMAP.md` · `docs/design/README.md`(登记新文档)· `docs/design/overview.md`(自检项数 184) | |
| **容器** | `Dockerfile` + `manage.sh` | 加了 **rustup + 版本钉死 + 单阶段构建**;容器里 Python 与 Rust 同住;`manage.sh` 已补挂 `kernel-rs/` 与 `conformance/`,并新增 **`./manage.sh verify`**(⚠ 本轮**没有容器运行时** ⇒ 尚未实测) |

### 1.3 Rust 内核的模块地图(`kernel-rs/src/`)

```
main.rs      CLI:--request / --envelope(退出码 = 信封里的 exit_code)
envelope.rs  请求 → 信封(契约的实现)
loader.rs    装载期(五段白名单 · 命名与作用域 · 读写集完整性 · 写者唯一 · 环 ⇒ 语义错误)
graph.rs     依赖图(模式级 DAG)· 稳定拓扑序 · 层内不相交
state.rs     状态库(SoA · 按归属键分片 · 快照(预渲染文本 + 一块缓冲)· 事件流只追加 · 外部状态槽)
runtime.rs   时间步循环 · 作用域冻结(**跨步复用**)· 失败策略 · 摘要 · 出处 · 四类退出码
criteria.rs  判定求值(逐作用对象 · 三态 · 四槽)
contact.rs   接触求值(BVH 候选筛选 · 外部定义 · 不写状态)
records.rs   判定记录(恰好四槽)· 出处 · 运行级摘要
ext.rs       C ABI · 能力通道 · 写掩码对账 · **预备好的调用**(`PreparedCall`)+ 取数计划(`SlotPlan`)
fixtures.rs  conf-v1 夹具库(只能经 C ABI 进入内核)
json.rs      最小 JSON(解析/序列化/预渲染片段 Json::Raw)
canonical.rs 规范化 JSON(出处哈希的跨语言口径)
sha256.rs    SHA-256
text.rs      文本值(Arc<CStr> · 指针稳定 · 封送零分配)
units.rs     量纲代数 · 值 · py_repr(诊断文案与 Python 逐字对齐)
definitions.rs / errors.rs / predicates.rs
```

---

## 【2. 已定的约定(**别改** —— 改了差分对拍会红)】

这几条是上一轮查出来、并且**两边已经一致**的约定。改动前先想清楚。

| # | 约定 | 为什么 |
|---|---|---|
| 1 | **扩展调用 = 一次处理整个作用域**(批处理);**判据逐对象调用**;**接触按候选批处理** | ADR-0040 §2;判据必须逐对象(ADR-0037) |
| 2 | **批处理失败 ⇒ 自动退回逐目标调用** | 保住"失败集合与顺序"与逐目标调用一致的可观察语义 |
| 3 | **成员对作用域里读成员级量 ⇒ 两片布局**(先所有目标的第一个成员,再所有目标的第二个成员) | 差分对拍查出来的漂移之一;ABI 里的唯一定义 |
| 4 | **扩展调用计数按"逻辑调用次数"**(每个作用对象一次),不是按批次数 | 预算 `max_extension_calls` 的含义两边必须一样 |
| 5 | **接触批处理的产出带目标下标**(`{"target": i, "point": …}`) | 否则"没有接触的目标"会让结果错位 |
| 6 | **候选对按成员 id 字典序**排序(不是按下标) | 可复核性 |
| 7 | **越权读按"归属键"判定**(外部标识只是别名) | 身份是归属键,不是外部标识 |
| 8 | **出处哈希 = 规范化 JSON 的 SHA-256**(键排序 · 无空格 · 浮点定点 17 位) | 跨语言可比;Python 侧是 `kernel/canonical.py` |
| 9 | **诊断文案逐字对齐**(含 Python `repr` 风格的浮点/字符串) | 差分对拍能查到最后一条 prose;Rust 侧用 `units::py_repr` / `py_repr_str` |
| 10 | **差分对拍的易变量**只有两个:`summary.budget_used.wall_seconds`、`probes.performance` | 计时类天然不可比;在 `conformance/run.py` 的 `VOLATILE_PATHS` 里显式列出 |
| 11 | **性能差距单列报告**(`GAP`),不判用例失败 | 不放水,也不装作达标 |
| 12 | **Python 版不退役** | 它是差分对拍的一边(原提示词 §7 明确要求) |

---

## 【3. 本轮做完的(2026-10-22 续做 session)

### 3.1 🔴 性能差距(唯一未达标项)—— **已大幅缩小,仍未达标**

| 实现 | ns/成员/步(100 成员) | 10⁴ 成员一步 | 相对 Python |
|---|---|---|---|
| Python 参考实现 | ≈ **635 000** | ≈ **87 s** | 1×(基线) |
| Rust 内核(续做前) | ≈ 38 000 | ≈ 0.40 s | ≈ 17× |
| **Rust 内核(续做后)** | ≈ **6 900**(抖动 6.8–12.9 k) | ≈ **0.093 s** | ≈ **50–92×**(10⁴ 处 ≈ 935×) |
| **ADR-0040 的目标** | **≤ 200** | **≤ 0.002 s** | — |
| **差距** | **≈ 35–65×** | | ❌ **未达标** |

> **目标没改**(跑测器仍单列 `GAP`);分解、规模扫描与下一步见
> [`docs/design/implementation-r1.md`](../docs/design/implementation-r1.md) §6(已重写)。

**这一轮在热路径上做了什么(语义零变化,差分对拍 81/81 逐字段一致)**:

| 手段 | 落点 | 治的是 |
|---|---|---|
| **预备好的调用**(`PreparedCall`) | `kernel-rs/src/ext.rs` | 每次调用重建目标标识/成员名的 C 字符串 ⇒ 改成**作用域冻结时建一次** |
| **预编译的取数计划**(`SlotPlan`) | `kernel-rs/src/ext.rs` + `runtime.rs` | 每次调用把读/写槽收集成连续数组 ⇒ 改成"作用对象 → 状态槽下标"表,就地刷新 |
| **文本值 = `Arc<CStr>`** | `kernel-rs/src/text.rs` + `state.rs` | `String → CString → String → CString` 四次分配 ⇒ 克隆只是引用计数,封送零分配 |
| **作用域表跨步复用** | `kernel-rs/src/runtime.rs` | 目标没变就不重建 C 字符串与取数计划 |
| **"变过"用稠密标记** | `kernel-rs/src/state.rs` | 每步几十万次哈希集合插入 ⇒ 改稠密数组 |
| **快照写进一块缓冲** | `kernel-rs/src/state.rs` | 逐条建字符串 + `join` ⇒ 按块切 |
| **接触候选缓存 + 差分归并** | `kernel-rs/src/contact.rs` | 候选每步重算 + 排序每次比较都建字符串 + 集合差分 O(n²) |
| **执行顺序存下标** | `kernel-rs/src/runtime.rs` | 每步几十万条 String 克隆 ⇒ 留到出信封时才拼 |

**还剩什么**(10⁴ 成员每步 91 ms 的分解):
**接触求值 40%**(扩展返回 JSON ⇒ 解析 + 再渲染;要再压得改 ABI ⇒ 要写 ADR)·
**快照 30%** · 作用域冻结 13% · 时间步循环 17%。

### 3.2 🟡 报告里的数字 —— **已刷新**

`docs/design/implementation-r1.md` §6 已重写:口径偏差写明 + 规模扫描(100 → 10⁴ 成员)+
逐环节分解(优化前 / 优化后两张表)+ 下一步。
`conformance/README.md` §9、`docs/ROADMAP.md`、`docs/design/overview.md`、
`docs/design/implementation-plan.md` 的数字**已同步**。

### 3.3 🟡 收尾的小事 —— **已做**

* `conformance/README.md` 用例数与覆盖矩阵:已是 **81** ✓(新增 3 条**应用场景**用例:仓储货位断电轮转 · 三脚架三腿落地(**复用 M-1 行为库**,拓扑从匹配换成星形)· 一条腿没坐实 ⇒ 只有那 1 条不成立;
  另加 1 条**归属键对不上**的用例 —— 它在补一个真实漏洞:**Rust 侧少写了 `detail.owner`**(Python 有),两套实现的诊断**不一致**;已修 + 加了逐字比对的回归用例);
* `docs/design/implementation-r1.md` §3.3 覆盖矩阵:**已改成与用例生成器逐段对得上**
  (装载期 21 / 运行期 36 / 依赖图与承诺 4 / M-1 9 / 产物与摘要 6 / 应用场景 3 / 归属键 1 / 性能 1 = **81**)
  —— 原来的 21/38/10/4/1 **加起来只有 74**,与"合计 77"自相矛盾,已修(现在是 81);
  分组口径 = **用例生成器的段落**(`conformance/tools/gen_cases.py`),可逐个核对;
* `docs/ROADMAP.md` 变更日志:已加本轮的一行 ✓;
* ⚠ **容器仍未实测**:这个 session 所在环境**没有容器运行时**
  (`docker` / `podman` 都不在)⇒ **完成判据第 8 条("容器里三者都在")尚未验证**。
  但**准备工作已做完**:`manage.sh` 已补挂 `kernel-rs/` 与 `conformance/`,
  并新增 **`./manage.sh verify`**(容器里跑一遍:三者在位 → 现场编 Rust 内核 →
  两套实现跑同一请求 → 差分对拍 81/81 → 单元测试 → 设计自检)。
  **下一个有 docker 的 session 跑**:
  ```bash
  cd /data/wyc/for_docker/simspace
  ./manage.sh build && ./manage.sh up && ./manage.sh verify
  ```

### 3.4 🟢 M2 之后的事(本轮**不做**)

批量台账 · 增量装载(参数覆盖在装载期生成新定义)· 切分器(M3)· 续算复核(M4)· 跨机(M5)。

---

## 【4. 怎么验证(照抄)

### 4.1 环境(Rust 工具链已装好)

```bash
export PATH="$HOME/.cargo/bin:$PATH"
cargo --version    # 1.99.1
rustc --version
```

> 上一轮装 rustup 时走的是 **TUNA 镜像**(直连 static.rust-lang.org 超时):
> `RUSTUP_DIST_SERVER=https://mirrors.tuna.tsinghua.edu.cn/rustup`
> `RUSTUP_UPDATE_ROOT=https://mirrors.tuna.tsinghua.edu.cn/rustup/rustup`
> 仓库里 `kernel-rs/rust-toolchain.toml` 把版本**钉死**成 1.99.1 ⇒ 可重复构建。

### 4.2 四个绿灯

```bash
cd /data/wyc/for_docker/simspace

cargo build --release --manifest-path kernel-rs/Cargo.toml   # 约 30 s

python3 conformance/run.py --adapter python_ref     # 期望 81/81
python3 conformance/run.py --adapter rust_kernel    # 期望 81/81 + 一条性能差距
python3 conformance/run.py --diff python_ref rust_kernel   # 期望 81/81 一致
python3 tests/run_tests.py                           # 期望 114/114
python3 docs/design/selfcheck.py                    # 期望 184/184
```

> ⚠ **`selfcheck.py` 有一项"自检项数与实际一致"**:往 `selfcheck.py` 里加检查项,
> **必须**同步改 `docs/design/overview.md` 里的 `**N/N 通过**` 数字,否则该项 FAIL。
> (那项检查已经挪到脚本**最后**,所以它数的是全部检查项。)

### 4.3 性能实测脚本(复现 §3.1 的表)

```bash
cd /data/wyc/for_docker/simspace && python3 - <<'PY'
import json, subprocess, tempfile, os, sys
sys.path.insert(0, ".")
from kernel import scenario as m1
for faces in (50, 200, 1000, 5000):
    d = m1.make_definition(faces=faces)
    req = {"space_id": "m1-assembly", "definition": d, "steps": 1, "performance": {"repeats": 1}}
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as fh:
        json.dump(req, fh, ensure_ascii=False); path = fh.name
    out = subprocess.run(["kernel-rs/target/release/simspace-kernel", "--request", path, "--envelope"],
                         capture_output=True, text=True)
    perf = json.loads(out.stdout)["probes"]["performance"]
    print("faces=%5d members=%6d ns/member/step=%9.1f 10k=%.2fs 1M=%.1fs" % (
        faces, perf["members"], perf["ns_per_member_step"],
        perf["projected_10k_step_seconds"], perf["projected_1m_step_seconds"]))
    os.unlink(path)
PY
```

---

## 【5. 下一步怎么做(建议顺序)

1. **容器重建 + 验证**(完成判据第 8 条,**唯一还没实测的一条**):
   ```bash
   cd /data/wyc/for_docker/simspace
   ./manage.sh build && ./manage.sh up && ./manage.sh verify
   ```
   `verify` 会在容器里跑:三者在位 → 现场编 Rust 内核 → 两套实现跑同一个请求 →
   差分对拍 81/81 → 单元测试 → 设计自检。
   (本轮环境**没有容器运行时** ⇒ 只能把命令备好,留给有 docker 的 session。)
2. **性能第三刀**:**接触求值占 40%** —— 根子是**接触扩展返回 JSON**
   (每个接触点一个对象 ⇒ 解析 + 再渲染)。
   要再压 ⇒ **ABI 允许扩展返回二进制缓冲** ⇒ **这要改 ABI ⇒ 要写 ADR**(别偷偷改)。
3. **性能第四刀**:**快照占 30%** —— "full"策略逐条渲染;
   "delta"策略已有骨架,但 ADR 要求记录策略**显式必填** ⇒ 不能偷偷换默认。
4. **候选的 BVH 挂到 `Space` 上**(现在是每个 Run 建一次;跨 Run 共享要挪到装载期)。
5. **加一个"只量热循环"的探针**(不含快照/接触/事件)——
   把"固定开销"与"边际成本"分开报;**但 ADR-0040 的预算数字不许改**。
6. **每改一刀就跑一遍 §4.2 的五个命令** —— 差分对拍会当场抓出语义漂移。
7. **性能目标仍达不到就继续报差距** —— 目标**不许改小**(原提示词 §7)。
   差距分析写在 `implementation-r1.md` §6.5(下一步清单)。

---

## 【6. 不要做(会返工的)

* ❌ **不要改内核语义** —— 发现参考实现有 bug ⇒ 记下来,先与规格对齐,再改(**两边同时改**)。
* ❌ **不要把"判据逐对象一条记录"改成批处理**(批处理只用于**函数**;ADR-0037 不变)。
* ❌ **不要在 ABI 里加锁 / 等待 / 获取 / 释放 / 事务 / 聚合结论**(ADR-0038/0039)。
* ❌ **不要用 numpy / torch / pydantic 做内核依赖**(内核零第三方依赖)。
* ❌ **不要删 Python 参考实现**(差分对拍要用)。
* ❌ **不要在性能用例上放水**(目标写死在 ADR-0040;达不到就报差距)。
* ❌ **不要给行为库长成封闭词表**(ADR-0040 风险 1)。
* ❌ **不要在 `conformance/cases/*.json` 里手改** —— 用 `tools/gen_cases.py` 重新生成
  (生成后的 JSON 才是冻结产物);改完记得重新生成并跑套件。
* ❌ **不要把 `prompts/design/` 下的新文件写成没有【0. 输入与铁律】【6. 完成判据】【7. 不要做】三段的**
  —— `selfcheck.py` 会判 FAIL。

---

## 【7. 一句话现状

> **尺子已经立起来了**(语言中立的 81 个用例,对两套实现都全绿);
> **Rust 内核已经过尺子**,而且**两套实现逐字段一致**(差分对拍 81/81);
> **本轮最值钱的产出不是 Rust 代码,是"两套实现逐字段一致"这个事实**。
> **唯一未达标的是性能**:热路径重做后比 Python 快 ≈ **50–92×**(10⁴ 成员处 ≈ 935×),
> 离 ADR-0040 的 200 ns/成员/步还差 ≈ **35–65×** ——
> 差距**照实记录**在 `implementation-r1.md` §6,下一步清单在 §6.5。
> **容器那一条也还没实测**(本轮环境没有容器运行时;命令已备好:§5 第 1 条)。
