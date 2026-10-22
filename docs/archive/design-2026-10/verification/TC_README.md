# TC 验证手册:图灵完备基座的可跑原型 + 语言边界实测

> 📦 **原型代码已于 2026-10-21 删除**(`TC_POC_runtime.py` / `TC_POC_run.py` /
> `TC_BENCH_boundary.py` / `TC_POC_models/`)。本文件**保留为实测记录**
> (2026-10-21 的输出即下方"应看到"的内容),不再是可运行手册。
> 运行时重做后若要复现这些数字,按本文件的描述重建即可。

> 本目录的 `TC_*` 是 **C2′ 图灵完备重设计**(2026-10-21)的可跑证据。
> 配套:[`../turing-complete/README.md`](../archive/design-2026-10/research/turing-complete/README.md)(一页纸)·
> [`../turing-complete/substrate.md`](../archive/design-2026-10/research/turing-complete/substrate.md)(语言分层)·
> [`../turing-complete/evidence.md`](../archive/design-2026-10/research/turing-complete/evidence.md)(证据)
> 决策:[`../../adr/0031-turing-complete-substrate.md`](../archive/design-2026-10/adr/0031-turing-complete-substrate.md)
>
> **注意**:原型**没有改动内核**(`kernel/simspace/*` 一字未改),它是一个**独立的微型运行时**,
> 用来证明新基座的**机制**可行;**不**证明物理精度。

---

## 0. 文件清单

| 文件 | 类型 | 作用 |
|---|---|---|
| `TC_POC_runtime.py` | 原型运行时 | 预算(燃料/时限/深度/规模)、认证子集分析、Spec 检查、数值阶段、证书生成 |
| `TC_POC_models/simple_model.py` | 模型 | ① 认证子集内的普通模型 |
| `TC_POC_models/big_model.py` | 模型 | ② **程序生成 5 万个实体**(人手写不出来) |
| `TC_POC_models/new_type_model.py` | 模型 | ③ **程序新增关系类型 + 行为 + 观测量** |
| `TC_POC_models/nonterm_model.py` | 模型 | ④ **不终止**的程序(被预算截断) |
| `TC_POC_models/dim_error_model.py` | 模型 | ⑤ 量纲错误(被**产物**检查抓住) |
| `TC_POC_run.py` | 驱动 | 跑完五个样例并打印对照表 |
| `TC_BENCH_boundary.py` | 实测 | **语言边界实测**:Python 能不能当核心? |
| `TC_POC_results.json` / `TC_BENCH_boundary.json` | 数据 | 上次运行的原始输出 |

---

## 1. 原型:跑一遍

```bash
cd /data/wyc/for_docker/simspace/kernel
python3 ../docs/research/verification/TC_POC_run.py
```
(容器内:`docker exec simspace python /opt/simspace/docs/research/verification/TC_POC_run.py`)

**应看到**(2026-10-21 实测):
```
① 普通模型(认证子集内)
  verification_regime : certified
    程序侧检查 : certified
    产物侧检查 : certified
  规模         : {'entities': 3, 'relations': 0, 'types': 0, 'behaviors': 0, 'observers': 0}
  预算         : 用了 10 / 5000000 燃料, 最大深度 1
  证书 drop_ok        PASS     value=4.90332 threshold=6
  证书 light_ok       FAIL     value=4.90332 threshold=4

② 程序生成 5 万实体
  verification_regime : certified
  规模         : {'entities': 50000, ...}
  预算         : 用了 100010 / 5000000 燃料, 最大深度 1
  证书 scale_ok       PASS     value=50000 threshold=1000

③ 程序新增类型 + 自定义观测量
  verification_regime : certified
  规模         : {'entities': 2, 'relations': 1, 'types': 1, 'behaviors': 1, 'observers': 1}
  证书 recovery_ok    PASS     value=0.000144 threshold=0.0001
  证书 total_ok       PASS     value=0.000288 threshold=0.0001

④ 不终止的程序
  verification_regime : failed
    程序侧检查 : unchecked  ← ['第 20 行:while 循环的终止性无法静态证明']
  预算         : 用了 400000 / 400000 燃料, 最大深度 1
  致命错误     : [FUEL_EXHAUSTED] 模型程序在 build:22 处耗尽燃料
  见证点       : {'file': 'nonterm_model.py', 'line': 22, 'function': 'build', 'fuel_used': 400000, ...}

⑤ 量纲错误(产物检查)
  verification_regime : failed
    程序侧检查 : certified
    产物侧检查 : failed  ← ['参数 area 量纲错误']
  致命错误     : [SPEC_CHECK_FAILED] 参数 area 量纲错误
  证书 recovery_ok    UNKNOWN
      原因: 模型程序未成功执行(SPEC_CHECK_FAILED),无法判定该谓词
```
对照表:
```
样例                                 制度               实体    类型    行为    观测量  结论
① 普通模型(认证子集内)              certified         3     0     0      0  1 passed, 1 failed, 0 unknown
② 程序生成 5 万实体                 certified     50000     0     0      0  2 passed, 0 failed, 0 unknown
③ 程序新增类型 + 自定义观测量        certified         2     1     1      1  2 passed, 0 failed, 0 unknown
④ 不终止的程序                       failed            0     0     0      0  0 passed, 0 failed, 0 unknown
⑤ 量纲错误(产物检查)                 failed            2     1     1      0  0 passed, 0 failed, 1 unknown
```

**这五个样例证明了四件旧架构做不到的事**:
① 规模不再受"人手写得完"限制(②);② 关系类型可由程序新增(③);
③ 观测量可由程序定义(③);④ **不终止**的程序被**预算**截断并留下**精确到行**的见证点(④),
而系统**无法**事先证明它会终止 —— 这就是图灵完备的代价,原型选择**诚实暴露**它而不是掩盖。

**⑤ 还说明了一个分工**:即便程序在认证子集内,**产物**检查仍然独立生效(量纲错误被拦住 ⇒ 不进数值阶段)。

---

## 2. 实测:Python 能不能当核心?

```bash
cd /data/wyc/for_docker/simspace/kernel
python3 ../docs/research/verification/TC_BENCH_boundary.py
```

**应看到**(2026-10-21 本机实测):
```
[1] CPython 调用开销
    空函数调用            :    99 ns
    带字典取值的函数调用   :   279 ns

[2] numpy 一次调用处理 C 个元素的成本
    C =      10 :     1934.6 ns  (193.46 ns/元素)
    C =     1000 :     4585.1 ns  (  4.59 ns/元素)
    C =    100000 :   195608.5 ns  (  1.96 ns/元素)

[3] 当前**纯 Python 内核**每个积分步的成本
    刚体    5 (约束≈   9) :      42.7 µs/step  ⇒    23427 step/s
    刚体   20 (约束≈  39) :     101.1 µs/step  ⇒     9891 step/s
    刚体   80 (约束≈ 159) :     304.6 µs/step  ⇒     3283 step/s
    刚体  320 (约束≈ 639) :     999.8 µs/step  ⇒     1000 step/s

[6] 纯 Python 内核的**向量化地板**(约束投影批处理)
         9        42.7 µs/step →   6.75 µs/step   6×
        39       101.1 µs/step →   6.95 µs/step  15×
       159       304.6 µs/step →   7.74 µs/step  39×
       639       999.8 µs/step →  10.92 µs/step  92×

[6b] **核心变快之后**:每步还能负担几次解释执行的行为调用?
       159        11.79 µs/step → 负担得起  60 次,但需要 159 次 ⇒ 不够 ⇒ 必须编译/转译
       639        19.19 µs/step → 负担得起  97 次,但需要 639 次 ⇒ 不够 ⇒ 必须编译/转译
```

**由此得出的三条结论**(详见 [`../turing-complete/substrate.md`](../archive/design-2026-10/research/turing-complete/substrate.md) §1.2):
1. **核心不能用 CPython** —— 但理由是"这笔钱与用户模型无关":当前内核比实时慢 60–1000 倍,
   批处理有 6–92× 余量,原生还能再快一个量级;
2. **扩展语言应保留 Python** —— 卡住我们的是"Python 进不了快路径",而且**顺序不能反**:
   核心快 40–90 倍后,解释调用的固定税立刻变成新瓶颈(159 约束就需要 159 次/步);
3. **边界靠"调用粒度 + 编译资格"划,不靠语言名字**。

---

## 3. 已知局限(诚实记录)

| # | 局限 |
|---|---|
| L1 | 原型的数值阶段是**玩具**(自由落体 + 自由落体观测),**不验证物理精度**;它验证的是**基座机制** |
| L2 | 认证子集分析器是**玩具版**:只做少数几条保守检查(while/eval/import/自递归),**没有**终止性证明、效果系统、维度推导 |
| L3 | 转译器尚未实现:原型只做了"是否可转译"的**判定**,没做真正的转译 |
| L4 | 沙箱是**进程内**的(靠 `sys.settrace` 计燃料),生产实现需要**子进程 + 硬超时 + 内存上限** |
| L5 | 能力审计是**最小实现**(`ctx` 不给全局对象),没有越权检测钩子 |
| L6 | 原型没有接 L2 原生内核(那还是纯 Python)⇒ §2 的实测恰好量化了"换原生能拿多少" |

---

## 4. 与其它文档的关系

- 上一版 C2 的可跑样例(`C2_R1…R18`、`C2_R15_ablations.py`、`C2_R16_provides_audit.py`)
  见 [`C2_README.md`](./C2_README.md);它们的 9 个缺陷是本设计的**验收清单**
  (见 [`../turing-complete/evidence.md`](../archive/design-2026-10/research/turing-complete/evidence.md) §4)。
- 本目录的 `TC_*` 与 `C2_*` **互不干扰**:前者验证"新基座可行",后者验证"旧设计的问题清单"。
