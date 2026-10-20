# 0016. 证书结构对齐 NASA-STD-7009B + GSN + 运行时合同;并承认"保真度无标尺"

- 状态:Accepted(调研驱动的设计修正)
- 日期:2026-10-20
- 相关:ADR-0003(证书三要素)、ADR-0014(可复现 vs 证据)、ADR-0015(判定函数一等公民)、
  `docs/research/survey-2026-10-similar-systems.md` §3.6

## 背景
调研线 A 的三条发现,每一条都直接落在我们的证书上:

1. **NASA-STD-7009B(2024-03-05)**《Standard for Models and Simulations》要求
   "establishment, recording, and maintenance of M&S processes and products to enforce
   **transparency, repeatability, and traceability**",并对**结果**分级评估:
   Use / Input Pedigree / **Uncertainty Characterization** / **Results Robustness** /
   Technical Review / Use Process Management。
   https://standards.nasa.gov/standard/NASA/NASA-STD-7009
2. **GSN / SCSC 保证案例**:verdict + 证据 + 假设 的结构化论证 —— 安全工程领域 20+ 年的既有标准。
   https://scsc.uk/gsn
3. **运行时验证**已有成熟机制:**假设 → 见证点 → 判定**,
   代表作 ModelPlex(CPS 模型对物理系统的运行时校验)https://doi.org/10.1007/s10703-016-0241-z ;
   层次合同验证 https://doi.org/10.1109/SEFM.2008.28 ;
   monitor-based runtime contract https://doi.org/10.1109/SIES.2014.7087332 ;
   合同状态机(端口契约)https://doi.org/10.1145/3644033.3644381

另两条**对我们不利但必须承认**的事实:
4. ★ **"保真度"没有公认定义与度量**(FEF 2002:社区内不存在公认的 fidelity 定义与测量方法,
   https://doi.org/10.1109/SIMSYM.2001.922122)⇒ 自动选档缺少可比较的误差函数,只能拿**代价**做代理。
5. ★ **严格误差界与"换模"互斥**:goal-oriented 的后验误差界依赖伴随/可微性,
   而**换保真档会破坏可微性**(Janon et al. 2015;Vemaganti–Oden 2001)⇒
   最需要界的时候界不可用。

## 决策

1. **证书字段对齐 NASA-STD-7009B 的"结果评估因子"**,把我们的字段映射过去(便于对外解释与审计):
   | 我们的字段 | NASA-STD-7009B 对应 |
   |---|---|
   | verdict + 数值 + 阈值 + 裕度 | Use / acceptance criteria |
   | **witness** | Results Robustness(结果在什么条件下稳健) |
   | **assumptions** | Input Pedigree(输入与前提的可信度) |
   | **attribution** | Technical Review(技术评审可追溯) |
   | **accuracy / 不确定度**(ADR-0014) | **Uncertainty Characterization** |
   | provenance(引擎/求解器/配置/种子/IR 哈希) | Data Pedigree + Repeatability |
   ⇒ 我们的证书不是"自创格式",而是**对齐一个已有标准**,这是对外可信度的重要来源。

2. **采用 GSN 的论证结构作为证书的骨架**:目标 → 策略(如何判定)→ 子目标 → 证据 → 假设。
   我们现在的 `predicates → certificates` 是它的简化版;**"假设"必须在链上可回溯**。

3. **把"谓词"当"合同(contract)",把判定当"monitor"**:
   运行时验证领域已有成熟机制(合同状态机、monitor-based runtime verification)——
   我们的谓词就是合同(端口 + 阈值),证书就是 monitor 的裁决。
   ⇒ 这给"判定函数"一个**学界公认的名字与先例**,比自造"断言"更好。

4. ★ **承认"保真度"目前无标尺,并把这件事写进系统**:
   - 内部选档用的是 **tier/代价/能力**(不是误差度量)—— 命名上应区分"档位(tier)"与"保真度(fidelity)";
   - **换档必须伴随"档间差异"的显式度量**:同一场景在不同档位下跑,记录关键量的差
     ⇒ 这既是证书的一部分(结论的稳健性),也是**跨档对比的前提**。
   - 因此:**"多保真"在我们这里应被理解为"多档位 + 差异可查",而不是"误差已知"**。

5. **误差界的期望要放对**:不承诺严格后验误差界(换档即失效),承诺
   **区间/散布型置信 + 档间差异**。这与 ADR-0014 的"容差而非逐位一致"是一致的。

## 后果
- 证书要加字段:`accuracy`/`uncertainty`(ADR-0014)、`provenance`、`robustness/档间差异`;
  这些**都不是新发明**,而是对齐 NASA-STD-7009B 与 GSN ⇒ 对外可审计。
- "谓词=合同、证书=monitor"这个表述可以贯穿文档与 API,降低沟通成本。
- 我们对"保真度"的使用要**降格为"档位"**,避免做出无法兑现的承诺(误差界)。
- 新增待决策:档间差异的度量方式与展示(ROADMAP Q15/Q16)。

## 备选
- **自创证书格式**:自由,但对外无法与任何标准对话,审计要重新解释一遍。
- **照抄 NASA-STD-7009B 全部因子**:它的"能力评估因子"是给**组织流程**用的(人写文档),
  不适合逐条运行时产出 ⇒ 只借"结果评估因子"这一半。
- **承诺严格误差界**:换档即失效 ⇒ 不可兑现,属于过度承诺。
- **继续用"保真度"这个词**:读者会默认它有误差含义 ⇒ 会误信我们的数值。
