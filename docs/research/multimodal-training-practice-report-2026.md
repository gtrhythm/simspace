# 多模态（VLM）训练实践现状调研 —— 2025Q4/2026 视角

> 撰写时间：2026-11-18。所有结论均标注来源 URL。标注 **[官方文档]** = 实验室自身技术报告/博客；**[论文]** = 学术论文（多数由实验室发布）；**[二手/未经确认]** = 第三方博客或未能核实的内容。
>
> **方法学限制（重要）**：本次调研可稳定访问的站点包括 arxiv.org / export.arxiv.org、qwenlm.github.io、developer.nvidia.com、www.nvidia.com、deepmind.google、about.fb.com、simonwillison.net。**openai.com（403）、anthropic.com、huggingface.co、github.com、ai.meta.com、qwen.ai（JS 渲染）、blog.google 在本次会话中不可访问**，arxiv 的 HTML 全文（/html/…）多次 30s 超时。因此：OpenAI、Anthropic 的多模态训练流水线细节、Llama 4 官方模型卡、Gemma 4 技术报告、Qwen3-VL 官方博客正文 **无法在本次会话中直接核实**，凡涉及处均已明确标注。

---

## 1. 训练流水线的阶段结构（预训练 → mid-training → SFT → 偏好优化 → 蒸馏）

**Google DeepMind**
- Gemini Robotics 建立在 Gemini 2.0 之上，产出两个模型：VLA 通用体 **Gemini Robotics**，以及 **Gemini Robotics-ER（Embodied Reasoning）**，后者把 Gemini 的多模态推理延展到物理世界，支持目标检测、指点、轨迹与抓取预测、多视角对应、3D 包围盒预测；可从"少至 100 次示范"学习新短程任务，并适配全新机器人本体。**[官方文档/论文]** https://arxiv.org/abs/2503.20020
- 2026 年产品面：DeepMind 官网已列出 **Gemini 4 Hydrogen（2026 年 11 月）**、**Gemini Omni**、**Genie 4**（"Generate and explore interactive worlds"）、**Gemini Robotics（"The intelligence layer to power any kind of robot"）**、**SIMA 2**（"在虚拟 3D 世界中游戏、推理、学习"）、**Gemini Robotics ER 2（可试用）**。**[官方文档]** https://deepmind.google/ https://deepmind.google/models/genie/ https://deepmind.google/models/gemini-robotics/
- ⚠️ 这些 2026 年 Gemini 4 / Genie 4 的**训练数据与阶段细节未公开披露**（官网页面主要描述能力，未给出数据配方）。

**Meta**
- **V-JEPA 2** 是目前公开最清晰的三段式多模态/物理训练范式：① **action-free JEPA 预训练**，在**超过 100 万小时**的互联网视频+图像上做自监督联合嵌入预测；② **与 LLM 对齐**（训练 VQA 头）→ 8B 规模在 PerceptionTest 84.0、TempCompass 76.9 上达到 SOTA；③ **post-train 出 latent action-conditioned 世界模型 V-JEPA 2-AC**，仅用 DROID 数据集 **不到 62 小时**无标注机器人视频，即可零样本在两间实验室的 Franka 臂上做抓取/放置规划（无需该环境数据、无任务特定训练、无奖励）。 **[官方文档/论文]** https://arxiv.org/abs/2506.09985
- VGGT（Meta, CVPR 2025）：前馈网络直接从 1 张到数百张视图推断相机参数、点图、深度图、3D 点轨迹，1 秒内重建；作为预训练 backbone 增强下游任务（形变点追踪、前馈新视角合成）。 **[论文]** https://arxiv.org/abs/2503.11651

**NVIDIA**
- **Cosmos 3** 是"omni-model 世界基础模型"：**Mixture-of-Transformers(MoT)** 架构——多模态输入先过自回归 transformer 做推理产生离散 token（文本），再引导扩散 transformer 生成连续模态（图像/视频/音频/**动作**）；文本用 next-token 解码，其余模态（含动作）用迭代去噪。三个尺寸：**4B Cosmos 3 Edge、16B Cosmos 3 Nano、64B Cosmos 3 Super**。 **[官方文档]** https://developer.nvidia.com/blog/beyond-vlas-how-world-action-models-reshape-robot-manipulation/
- **Cosmos 3 Policy DROID**：从 Cosmos 3 Nano(16B)/Edge(4B) post-train 出策略模型，**同时输出动作轨迹与"如果执行这些动作摄像头会看到什么"的未来视频**；post-training 不裁剪 omni 架构。**[官方文档]** 同上
- **NVIDIA Cosmos Framework** 公开的 post-training 方法栈：LoRA / 全参 SFT；**DPO（离线偏好）、GRPO（在线 RL + 规则或模型奖励 + vLLM rollout）、PPO（actor-critic，含仿真中 embodied policy 的 RL）、OPD（on-policy 蒸馏自冻结 teacher）、DiffusionNFT（扩散世界模型的在线 RL）**。**[官方文档]** https://developer.nvidia.com/blog/build-world-models-for-interactive-simulation-with-nvidia-cosmos/
- **GR00T N1.6**（3B）：以 **Cosmos-Reason-2B VLM 变体**（原生分辨率）作为推理感知 backbone + **2 倍大的 diffusion transformer（32 层）** + state-relative 动作预测；用 **world model 把高层指令分解成逐步动作计划**。**[官方文档]** https://developer.nvidia.com/blog/building-generalist-humanoid-capabilities-with-nvidia-isaac-gr00t-n1-6-using-a-sim-to-real-workflow/
- **Nemotron 3.5 Super**（120B 总参/12B 激活，多模态）：**大规模蒸馏 + 长上下文训练 + Indic 继续预训练 + agentic 软件工程 mid-training**；后训练含 **SFT + RLVR + RLHF**，Super 另有 **专门的 teacher training 与多 teacher on-policy 蒸馏（MOPD）**，把文本基座模型转成能对文本/图像/视频/交互工具环境推理的多模态 agent。**[官方文档/论文]** https://arxiv.org/abs/2610.38095

**Qwen / Alibaba**
- **Qwen2.5-VL**：**从零训练原生动态分辨率 ViT**，引入 Window Attention 降低计算；**动态分辨率处理 + 绝对时间编码（absolute time encoding）**，可处理数小时视频并做秒级事件定位；不做传统归一化，"原生感知空间尺度与时间动态"。 **[论文/官方]** https://arxiv.org/abs/2502.13923 ；博客 https://qwenlm.github.io/blog/qwen2.5-vl/
- **Qwen3-VL**：原生支持 **256K token 交错上下文**（文本+图像+视频）；dense（2B/4B/8B/32B）与 MoE（30B-A3B/235B-A22B）；三项架构升级：**交错 MRoPE**（时空建模）、**DeepStack**（多层 ViT 特征强化视觉-语言对齐）、**视频的文本时间戳对齐**（从 T-RoPE 演化为显式文本时间戳，便于精确时序定位）。 **[论文]** https://arxiv.org/abs/2511.21631
- **Qwen3-VL-Embedding/Reranker**：**多阶段训练范式**——大规模对比式预训练 → 重排序模型蒸馏；支持 32k token、30+ 语言。 **[论文]** https://arxiv.org/abs/2601.04720

**Shanghai AI Lab / InternVL**
- **InternVL3**：**原生多模态预训练范式**——不是把文本 LLM 事后适配为 MLLM，而是在**单一预训练阶段同时从多模态数据与纯文本语料**中习得多模态与语言能力；引入 **V2PE（可变视觉位置编码）** 扩展多模态上下文；后训练用 **SFT + MPO（mixed preference optimization）**；并含 test-time scaling。InternVL3-78B 在 **MMMU 72.2**，宣称将开源训练数据与权重。 **[论文]** https://arxiv.org/abs/2504.10479
- **InternVL3.5**（最大 **241B-A28B**）：**Cascade RL**——先离线 RL 稳定收敛、再在线 RL 精修对齐的粗到细两阶段；**ViR（Visual Resolution Router）** 动态调整视觉 token 分辨率；**DvD** 视觉编码器与语言模型跨 GPU 解耦部署；相对 InternVL3 整体推理 +16.0%、推理加速 **4.05×**；新增 GUI 交互与 **embodied agency** 能力。 **[论文]** https://arxiv.org/abs/2508.18265
- **Mono-InternVL / Mono-InternVL-1.5**：单体内嵌式（把视觉编码与语言解码合一），**EViP / EViP++（Endogenous Visual Pre-training）**——在冻结的预训练 LLM 中嵌入新的视觉参数空间，从"噪声数据→高质量数据"的渐进式学习中挖掘视觉知识；1.5 版相对模块化基线 InternVL-1.5 降低首 token 延迟最多 69%。 **[论文]** https://arxiv.org/abs/2410.08202 https://arxiv.org/abs/2507.12566
- **InternVL-X**：PVTC 投影器 + LVTC 层级 token 压缩 + RVTC 高分辨率动态切片，用 **≤20% 视觉 token** 达到 7 项公开 benchmark SOTA、12 项任务平均 +2.34%。 **[论文]** https://arxiv.org/abs/2503.21307

**AI2 / Molmo**
- **Molmo & PixMo**：核心主张是"最强的开源权重模型严重依赖专有 VLM 的合成数据，本质上是在把闭源 VLM 蒸馏进开源模型"，因此社区缺失从头构建 VLM 的基础知识。PixMo 三类**全部由人类采集、不使用外部 VLM**：高质量长描述 caption（预训练用）、自由形式图像问答（微调用）、**2D pointing 数据**；模型采用**多阶段训练课程**。72B 版本超过 Claude 3.5 Sonnet、Gemini 1.5 Pro/Flash，在人工评测中仅次于 GPT-4o。 **[论文]** https://arxiv.org/abs/2409.17146

**Google Gemma**
- **Gemma 3**（1B–27B，多模态，≥128K 上下文）：**用蒸馏（distillation）训练**，并采用"新的 post-training 配方"显著提升数学、对话、指令遵循与多语能力；架构上提高 local/global attention 比例以压制 KV cache。Gemma3-4B-IT 达到 Gemma2-27B-IT 水平，Gemma3-27B-IT 可比 Gemini-1.5-Pro。 **[论文]** https://arxiv.org/abs/2503.19786

**ByteDance Seed**
- **Seed1.5-VL**：532M 视觉编码器 + **20B 激活参数的 MoE LLM**；在 60 项公开 benchmark 中 38 项达 SOTA；GUI 控制与游戏等 agent 任务上超过 OpenAI CUA 与 Claude 3.7；报告"模型设计、数据构建、**各训练阶段**"的完整经验。 **[论文]** https://arxiv.org/abs/2505.07062
- **Seed1.5-Thinking**：MoE，20B 激活/200B 总参，以 RL 强化推理（AIME 2024 86.7、Codeforces 55.0、GPQA 77.3），非推理任务上超过 DeepSeek R1 约 8% 胜率。 **[论文]** https://arxiv.org/abs/2504.13914

**OpenAI / Anthropic**
- ⚠️ **未找到官方公开的多模态训练流水线文档**（本次会话内 anthropic.com、openai.com 不可访问；即使可访问，两家也历来不披露 VLM 预训练数据配方）。第三方（非官方）信息显示 2026 年前沿模型命名包括 OpenAI **GPT-6.2 Astra / GPT-6.2 Sol**、Anthropic **Claude Fable 5.2 / Mythos 5.2**、Google **Gemini 4 Carbon**、Meta **Muse Ember**。**[二手/未经官方核实]** https://simonwillison.net/

---

## 2. 数据规模化：scaling law、合成数据、视频、文档/OCR、AI 生成数据与拒绝采样

**公开的"数据规模"数字（可引用）**
| 模型 | 公开数据规模 |
|---|---|
| V-JEPA 2 (Meta) | **>100 万小时**互联网视频 + 图像；动作后训练仅用 **<62 小时** DROID 无标注机器人视频 |
| Cosmos 3 (NVIDIA) | **约 7.67 亿张图像、3.48 亿条真实世界动态视频、800 万条动作样本**（机器人操作、自动驾驶、相机运动、第一人称运动） |
| Nemotron 3.5 Super (NVIDIA) | 继续预训练约 **1.27 万亿 token**（Indic 适配）；另有 3.5B E4B Bolt 等小模型蒸馏自 Gemma-4-E4B-it |
| InternVL3 / 3.5 | 宣布开源训练数据与权重；原生多模态预训练 + 纯文本混合 |
| Qwen3-VL | 256K 交错上下文；2B→235B-A22B 全尺寸族 |
| GR00T N1.6 | **数千小时**新的多平台遥操作数据（humanoid/移动操作/双臂）+ 仿真数据 |

**视频数据**
- Qwen2.5-VL 支持 **1 小时以上**视频理解与"定位相关片段"事件捕捉；Qwen3-VL 用文本时间戳做精确时序 grounding。**[官方]** https://qwenlm.github.io/blog/qwen2.5-vl/
- V-JEPA 2 是"以视频为主要模态的预训练"，并在动作条件化后用于**规划**；Cosmos 3 把视频作为世界动态主干。

**文档 / OCR / 版面**
- Qwen2.5-VL 升级多场景、多语言、多方向 OCR 与文本定位，并设计了专有的 **QwenVL HTML** 文档解析格式（带 bbox 的 HTML 布局），覆盖杂志、论文、网页、移动端截图；对发票、表单、表格支持结构化输出。**[官方]** https://qwenlm.github.io/blog/qwen2.5-vl/
- Seed1.5-VL、InternVL3.5 等把文档/图表理解作为重点评估方向。

**合成数据 / 拒绝采样 / RL**
- Qwen 团队公开 **GSPO（Group Sequence Policy Optimization）**：观察到 GRPO 在长训练中严重不稳定并导致不可逆的模型崩塌，改为序列级重要性比值以支持 RL 的规模化。**[官方]** https://qwenlm.github.io/blog/gspo/
- NVIDIA Cosmos Framework 把 **DPO/GRPO/PPO/OPD/DiffusionNFT** 作为标准 post-training 组件；"DiffusionNFT"是针对扩散世界模型的在线 RL。**[官方]** 见上链接
- Nemotron 3.5 Super：SFT + **RLVR + RLHF** + **多 teacher on-policy 蒸馏（MOPD）**；另有一篇报告直接在 **Nemotron 3.5 Super（120B/12B 激活）** 上用 RL（CISPO、rank-32 LoRA、**无监督阶段**）在五个专家任务集上训练，收益如 IFBench +4.5、**GDP_pdf 10.4%→24.2%**、SWE-bench Pro V2 86.9%→92.1%、Terminal-Bench 2.1 63.9%→70.3%、**Chartography 39.4%→50.6%**。**[论文]** https://arxiv.org/abs/2611.22161
- **物理 AI 侧的合成数据**（见第 4、5 节）：Cosmos 生成 RGB+LiDAR 合成观测；GR00T/COMPASS 生成纯仿真导航数据实现 zero-shot sim2real。
- Cosmos 3 官方明确指出：Omni checkpoint（多域动作数据）相比 base checkpoint，把 DROID 策略的 **RoboLab 成功率从 28.1% 提升到 36.8%**，用以证明收益来自架构/数据先验而非单纯规模。**[官方]**

---

## 3. 多模态后训练细节与基准偏好

**偏好数据/算法**
- InternVL3：**MPO（mixed preference optimization）** 混合偏好优化（与 SFT 组合）。**[论文]**
- InternVL3.5：**Cascade RL**（离线 RL → 在线 RL），MMMU、MathVista 明显提升。
- Qwen：GSPO（在线 RL 的稳定性改造）。
- NVIDIA：DPO/GRPO/PPO/OPD/DiffusionNFT 全套开源。
- 基准上的"图表/文档专项 RL"：Nemotron 3.5 Super 的 chart adapter 与 document adapter（后者在无 API 工具条件下 AutomationBench 仍 +8.0）。

**多图 / 长视频 / 空间推理 / GUI**
- Qwen3-VL：单图、多图、视频任务统一；256K 交错上下文；**DeepStack 融合多层 ViT 特征**。
- **MM-Spatial**（Apple/作者含 Erik Daxberger 等）：用大规模 3D 场景数据 **CA-VQA**（Cubify Anything VQA）做 SFT + 新基准，涵盖空间关系预测、度量尺寸/距离估计、3D grounding；加入**度量深度与多视角输入**进一步提升 3D 理解，且仅靠数据即可让通用 MLLM 的深度感知达到专用单目深度模型水平。**[论文]** https://arxiv.org/abs/2503.13111
- **Gemini Robotics-ER**：3D 包围盒、轨迹与抓取预测、多视角对应。
- **Qwen3-VL-Seg**：开放世界指代分割，把 MLLM 预测框当作结构先验解码为像素级掩码（+17M 参数，约 base 的 0.4%）；训练集 **SA1B-ORS**（SA-1B 派生的 SA1B-CoRS + SA1B-DeRS），评测用 **ORS-Bench**（含 OOD 子集）。**[论文]** https://arxiv.org/abs/2605.07141
- **RoboMonitor**（第三方，但方法论有代表性）：在 **25 小时多相机机器人轨迹**上做**动作条件未来特征预测 + 逆动力学 + masked-present 预测**预训练，再迁移到因果监控器；52 条标注 episode 达到 93.1% 平均阶段准确率，**优于同监督的 Qwen3-VL 与 Robometer**（后者需 100 episode 才达到同等阶段准确率）。**[论文]** https://arxiv.org/abs/2609.30715
- 图像编辑/理解联合：**Qwen-Image-Edit** 同时把输入图喂给 **Qwen2.5-VL（语义控制）+ VAE Encoder（外观控制）**；**Qwen-Image** 为 20B MMDiT 图像基础模型，擅长多行排版/段落级语义/细粒度文字渲染。**[官方]** https://qwenlm.github.io/blog/qwen-image/ https://qwenlm.github.io/blog/qwen-image-edit/
- **InternVL-U**：4B 统一多模态模型（理解+推理+生成+编辑），MMDiT 生成头 + 推理中心的数据合成管线（CoT 驱动的文本渲染/科学推理高语义密度数据）。**[论文]** https://arxiv.org/abs/2603.09877

**常被强调的基准**
- 通用/大学水平：MMMU（InternVL3-78B **72.2**，开源 SOTA）、MMMU-Pro、MathVista/MathVision（Qwen3-VL、InternVL3.5）、MM-Spatial 自建 3D 基准与 CA-VQA、ORS-Bench、Video-MME 类长视频（Qwen3-VL 256K）。
- 视频理解/预测：PerceptionTest **84.0**、TempCompass **76.9**、Something-Something v2 **77.3** top-1、Epic-Kitchens-100 动作预判 **39.7 recall@5**（V-JEPA 2）。
- 文档/图表/OCR：OCRBench、ChartQA、GDP_pdf（10.4→24.2）、Chartography（39.4→50.6）、AutomationBench。
- GUI/桌面：ScreenSpot 类与 GUI agent（InternVL3.5 新增 GUI 交互；Qwen2.5-VL 作为"视觉 agent"操控电脑与手机）。
- 机器人：RoboLab（28.1→36.8%）、DROID、BEHAVIOR-1K。

---

## 4. 2025–2026 转向"世界模型 / 物理 AI / 机器人接地"

**NVIDIA（最系统）**
- **Cosmos** 从"世界基础模型平台"（含视频 curation pipeline、预训练 WFM、后训练示例、视频 tokenizer）演化为 **Cosmos 3 omni-model**（MoT 架构，文本+图像+视频+音频+动作统一）。早期论文：https://arxiv.org/abs/2501.03575 ；官方：https://developer.nvidia.com/blog/build-world-models-for-interactive-simulation-with-nvidia-cosmos/
- **WAM（World Action Model）范式**：NVIDIA 研究（Jim Fan 提出"VLAs are dead, long live World Action Models"，见 eventual.ai 博客）主张用**视频世界模型**替代 VLM backbone 构成策略模型；**DreamZero**（arXiv 2602.15922）：以预训练**视频扩散 backbone** 为基础的 WAM，**14B 自回归视频扩散模型实现 7Hz 实时闭环控制**；相比 SOTA VLA 在真实机器人上**新任务/新环境泛化提升 2× 以上**；跨本体迁移：仅用 10–20 分钟其他机器人/人的**纯视频演示**即可使未见任务相对提升 **>42%**；**30 分钟 play data** 即可适配全新本体并保留零样本泛化。**[论文]** https://arxiv.org/abs/2602.15922
- 具身产品线：**GR00T N1.6**（VLA + world model 做指令分解）、**Isaac GR00T WholeBodyControl**、**Alpamayo**（自动驾驶闭环 post-training）、**Omniverse NuRec**（多传感器神经重建）、**Omniverse RTX Sensor Simulation**、**Halos for Robotics**（功能安全）、**SOMA Retargeter**（人类动作→机器人）、**Isaac Lab – Arena**（仿真评测）。**[官方]** https://developer.nvidia.com/blog/tag/physical-ai/
- 医疗外科：Cosmos3-H-Embodied-Nano 在 **Open-H-Embodiment** 上后训练，**直接从"手术视频 + 机器人运动学"学习视觉动力学**，替代显式建模几何/组织形变/物理交互的物理模型；Cosmos3-H-Dreams 为其蒸馏出的因果少步模型，用于闭环仿真。**[官方]**

**Google DeepMind**
- **Genie**（世界模型产品线，现为 Genie 4，定位"生成并探索可交互世界"）、**SIMA 2**（"在虚拟 3D 世界中与你会玩、会推理、会学习"的 agent）、**Gemini Robotics / Gemini Robotics ER 2**。**[官方]** https://deepmind.google/models/genie/ https://deepmind.google/models/gemini-robotics/
- ⚠️ Genie 3/4 与 Gemini 4 Hydrogen 的**训练数据规模与配方未公开**。

**Meta**
- **V-JEPA 2**：JEPA 式**潜空间预测**（latent prediction）而非像素预测，action-free 预训练 + 少量交互数据的 action-conditioned latent 模型，是"视觉+物理"最明确公开的范例之一。**[论文]**
- **VGGT**：前馈式 3D 重建（pixel→3D 路线）的代表作，输出相机/深度/点图/3D 轨迹。**[论文]**

**学术界/社区（与实验室路线对应）**
- NaVILA（NVIDIA）：两段式 VLA——先生成带空间信息的中层语言动作（如"向前移动 75cm"），再交由视觉运动 RL 策略执行。**[论文]** https://arxiv.org/abs/2412.04453
- MM-Spatial：3D 数据直接用于通用 MLLM 的 SFT。

---

## 5. 实验室是否公开描述"视觉 + 物理/因果接地"预训练

**明确公开的（官方文档）**
1. **仿真数据直接进入多模态策略预训练**：GR00T N1.6 的训练数据同时包含**仿真**（BEHAVIOR、RoboCasa、为 GR-1 定制的仿真环境）与**真实**（Fourier GR-1、Unitree G1、YAM 双臂、Agibot、DROID）；官方给出各数据集贡献占比饼图。**[官方]**
2. **纯合成数据 zero-shot sim2real**：COMPASS 在 Isaac Lab 中生成大规模合成导航轨迹（模仿学习 + residual RL + 策略蒸馏），把 GR00T 从 VLA 微调成点对点导航策略，**无需任何任务特定真机数据**即可 zero-shot 迁移到新物理环境。
3. **全身 RL 在仿真中产生底层运动智能**：GR00T-WholeBodyControl 在 Isaac Lab / Isaac Sim 训练并压测，zero-shot 迁移到真机 humanoid。
4. **生成式模型闭环充当"物理世界数字孪生"**：Cosmos 3 Nano 的 Transfer-Auto / Sim-Auto / Sim-Transfer / Sim-Bimanual 生成**同步 RGB + LiDAR** 观测、HD-map rangemap 控制、WSM 场景控制，可直接把生成的观测喂给策略形成闭环（AlpaSim + Sim-Auto）；Transfer-Auto 一次去噪生成多路 clip，支持 30fps、480p/720p、最多 400 帧，参考运行产出 7 路 720p 视频（297 帧）与 99 次 LiDAR 扫掠。
5. **动作条件的世界模型后训练**：V-JEPA 2-AC（<62h DROID）、DreamZero（联合预测视频与动作）、Cosmos 3 Policy DROID（同时输出动作与未来视频）。
6. **从真实物理过程直接学动力学（外科）**：Cosmos3-H-Embodied-Nano 用手术视频+运动学取代显式物理模型。

**尚未公开 / 未见先例（重要负面结论）**
- **没有任何一家前沿实验室公开披露在通用 VLM 的预训练阶段加入 CAD 模型、物理引擎渲染数据、传感器原始数据或动作条件视频**。动作/物理数据目前**只出现在"世界模型/策略模型"这一独立分支**（Cosmos、GR00T、DreamZero、V-JEPA 2-AC），或作为**后训练/微调**数据，而非主干 VLM 预训练语料。
- 实验室自述的"物理/3D"能力提升（如 MM-Spatial、VGGT）大多来自**SFT 数据**或**独立的 3D 专家模型**，而非把几何/物理先验写进通用多模态主干。
- Cosmos 官方也坦承 VLM backbone"优化的是描述图像，而不是建模场景如何演化"，因此物理泛化不足，需要用视频世界模型替换 backbone（NVIDIA 官方表述）。

---

## 6. Notable 开源模型与其公开配方

| 模型 | 阶段 / 数据 / 分辨率处理 | 是否含 3D / 视频 / 动作数据 |
|---|---|---|
| **Qwen2.5-VL**（3B/7B/72B，base+instruct） | 原生动态分辨率 ViT 从零训练 + Window Attention；动态分辨率 + 绝对时间编码；1 小时+长视频、秒级事件定位；QwenVL HTML 文档格式；可作视觉 agent 操控电脑/手机 | 视频 ✅；无 3D/动作 |
| **Qwen3-VL**（2B/4B/8B/32B；30B-A3B、235B-A22B） | 256K 交错上下文；交错 MRoPE；DeepStack 多层 ViT 融合；视频文本时间戳对齐 | 视频 ✅；无动作/3D |
| **Qwen3-VL-Embedding / Reranker**（2B/8B） | 对比式预训练 → reranker 蒸馏；Matryoshka 维度；32k token | — |
| **Qwen-Image / Qwen-Image-Edit**（20B MMDiT） | 原生文字渲染；编辑时并联 Qwen2.5-VL（语义）+ VAE（外观） | — |
| **InternVL3**（1B–78B） | **单阶段原生多模态预训练**（多模态 + 纯文本混合）；V2PE 可变视觉位置编码；SFT + MPO；开源训练数据与权重；MMMU 72.2 | 无显式 3D/动作 |
| **InternVL3.5**（至 241B-A28B） | Cascade RL（离线→在线）；ViR 视觉分辨率路由；DvD 部署解耦；GUI + embodied agency；推理 +16%、4.05× 加速 | 具身后端 ✅（embodied agency） |
| **Mono-InternVL / 1.5** | 单体内嵌；EViP/EViP++ 在冻结 LLM 中嵌入视觉参数空间的渐进预训练；首 token 延迟 -69% | 否 |
| **InternVL-X** | PVTC/LVTC/RVTC；≤20% 视觉 token | 否 |
| **InternVL-U**（4B） | 统一理解+生成+编辑；MMDiT 生成头；CoT 驱动的语义密集型数据合成 | — |
| **Molmo / PixMo** | **不用任何外部 VLM**；人类采集的长 caption（预训练）、自由形式图像 QA（SFT）、2D pointing；多阶段课程；72B 超 Claude 3.5 Sonnet / Gemini 1.5 | 仅静态图像，无视频/3D/动作 |
| **Gemma 3**（1B–27B） | **蒸馏**训练 + 新 post-training 配方；≥128K 上下文；local/global attention 比例调整 | 否 |
| **Llama 4** | ⚠️ 官方模型卡（llama.com）在本次会话不可访问，配方细节**未核实** | 未核实 |
| **DeepSeek-VL2**（Tiny 1.0B / Small 2.8B / 4.5B 激活） | MoE；**动态 tiling** 视觉编码处理不同长宽比高分辨率图；MLA 压缩 KV cache；改进的视觉语言数据集；覆盖 VQA/OCR/文档表格图表/grounding | 否 |
| **Seed1.5-VL**（532M 视觉 + MoE 20B 激活） | 强调"数据构建 + 各训练阶段"经验；60 项公开 benchmark 中 38 项 SOTA；GUI/游戏 agent 强 | 未披露 3D/动作 |
| **NVIDIA Cosmos 3**（4B/16B/64B） | MoT omni-model；767M 图 + 348M 真实动态视频 + 8M 动作样本；可 post-train 成策略（DROID） | 视频 ✅ **动作 ✅** **LiDAR/仿真 ✅** |
| **NVIDIA GR00T N1.6**（3B） | Cosmos-Reason-2B backbone + 32 层 diffusion transformer；仿真+真机混合；全身 RL + COMPASS 合成导航 | 动作 ✅ 仿真 ✅ |
| **NVIDIA Nemotron 3.5 Super / Bolt** | 蒸馏 + 长上下文 + 继续预训练 + agentic mid-training + SFT + RLVR/RLHF + MOPD 多教师 on-policy 蒸馏；文本基座→多模态 agent | 多模态（文/图/视频）✅；无 3D |
| **NVIDIA Alpamayo / Omniverse NuRec / Halos** | AV 闭环 post-training、神经重建、功能安全栈 | 仿真/传感器 ✅ |

---

## 对"视觉数据与物理数据对接"这一问题的启示

**已经解决的部分**
1. **"视觉数据 → 物理先验"的迁移机制已经被证明可行且有量化收益**：NVIDIA 的对照实验显示，同一 recipe/数据/算力下，从"多域动作数据训练的 omni checkpoint"出发比从 base checkpoint 出发，DROID 策略 RoboLab 成功率 **28.1% → 36.8%**；V-JEPA 2 用 **<62 小时**无标注机器人视频后训练即实现跨实验室 zero-shot 抓放；DreamZero 用 10–20 分钟视频演示带来 **>42%** 的未见任务相对提升。
2. **合成数据 + 仿真闭环已是工程标准**：GR00T N1.6 明示"仿真 + 真机"混合；COMPASS 纯合成数据实现 zero-shot sim2real；Cosmos 3 直接生成同步 RGB+LiDAR 观测喂给策略形成闭环仿真，甚至在外科领域用"从手术视频与运动学学动力学"替代显式物理模型。
3. **动作/世界模型与 VLM 已分化为两条技术路线**：NVIDIA 明确主张 "VLAs are dead, long live World Action Models"，即用视频世界模型替换 VLM backbone；V-JEPA 2 走 JEPA 潜空间预测 + latent action 路线；DeepMind 用 Genie/SIMA 与 Gemini Robotics 双线并进。**"从更强的 teacher 蒸馏"在多模态侧已高度制度化**：Gemma 3 蒸馏、Qwen3-VL-Embedding 蒸馏、Nemotron 3.5 Super 的 MOPD 多教师 on-policy 蒸馏、OPD/DiffusionNFT 等都进入了公开工具链。
4. **几何/3D 感知可以仅靠数据注入通用 MLLM**：MM-Spatial 用 CA-VQA（SFT）+ 度量深度/多视角输入，达到接近专用深度模型的深度感知；VGGT 展示了前馈 pixel→3D 的可行性。

**尚未解决 / 空白**
1. **通用多模态主干预训练与物理数据仍是分离的**：截至可核实材料，没有实验室公开披露在 VLM 主干预训练阶段引入 CAD、刚体/流体物理引擎渲染、真实传感器流或动作条件视频。物理/动作数据目前只存在于"世界模型/策略"分支和后训练阶段——即**物理 grounding 尚未成为多模态预训练的通用配方**，而只是若干专门产品线。
2. **"物理先验"的度量与归因仍不清晰**：Cosmos 的 28.1→36.8% 是目前少见的干净对照，但整体上物理泛化的评测（跨场景/跨物体/新本体成功率）与语义评测（MMMU/MathVista）仍是两套割裂的体系，缺少统一的"视觉-物理联合 scaling law"。
3. **合成数据的自举风险与物理真实性**：大规模以生成模型产出的观测充当训练/仿真数据（Cosmos 闭环、纯仿真导航）存在误差累积与"在生成器上达标、在真实世界失效"的风险；目前只有 zero-shot sim2real 这类间接证据。
4. **数据规模的公开度极不对称**：NVIDIA/Meta/Qwen/InternVL 等在 2025–2026 至少公开了数据量级的某些侧面（1M 小时视频、767M 图、8M 动作样本、256K 上下文），而 OpenAI、Anthropic 以及闭源前沿模型**完全不公开预训练数据配方**；"scaling law for VLM" 至今没有像语言模型那样的公开可复现曲线（本次调研未找到任何实验室发布带数据量-性能曲线的 VLM scaling law 报告）。
5. **多模态偏好数据的公开程度低**：MPO、Cascade RL、DPO/GRPO 的**算法**公开，但多模态偏好对（尤其是图像编辑、图表、空间推理、多图输入、人工偏好标注的采集协议）在各实验室均未公开数据集与构造细节（Molmo/PixMo 是少见的例外）。

**结论性判断**：视觉与物理数据的对接在 2025–2026 已经从"研究想法"变为**工程范式（后训练 + 世界模型 + 仿真合成）**，但它主要以**独立产品线**的形式存在，尚未整合进通用多模态主干预训练；把"视觉-物理联合"变成可 scaling、可公开复现的预训练阶段，仍是这一领域最主要的未解问题。
