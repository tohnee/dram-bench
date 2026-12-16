# 评测集代表性与交付清单

本文保留 v0.1 入库时的状态。新增数据、工具验收和排除项以 [v0.2 清单](reproduce-v2.zh.md) 为准。

审查截至 2026-12-16。来源 URL、版本、文件名与摘要见 [主清单](../data/sources.lock.json)、[行数](../results/inventory.json)、[扩展](../data/extensions.json) 与 [回放](../data/workload.json)。表内 ID 可以直接传给 `tools/assets.py`。GitHub 和 Hugging Face 常分别提供代码和数据。快照表示已获取上游文件，执行依赖和环境可能另需准备。行数按本地文件计算，不能将题目、子集、版本、语言或训练集相加作为样本量。

## 先选哪些

以工程选型为目标，优先建立五组互补证据。每组保留自己的原始分母。若只能做五项，推荐下表五行，第三至五行都应补充独立封存企业任务。

| 优先项 | 为什么入选 | 当前具备 | 必须补齐的验收 |
|---|---|---|---|
| SWE-bench Pro v2 | 跨文件定位和修复，比函数题更接近真实研发 | 公共数据、上游环境脚本与任务选择 | 多语言私有仓库、旧用例不回归、真实新需求与可维护性 |
| Terminal-Bench 4.1 | 终端规划、多步工具与故障恢复 | 版本清单和任务包 | 统一 Agent、隔离镜像、资源和工具成本 |
| DRAM 真实研发案例 | 诊断、证据与决策，直接覆盖岗位 | 72 道公开开发题与 SECOM 等代理 | 跨批次 CP/FT、WAT、FDC、HBM、失效复盘及高风险处置 |
| CVDP 与独立 RTL/DV 任务 | 同时检验编码、理解、验证和工具使用 | CVDP 原始包、VerilogEval 实测与控制器反馈实验 | 独立 testbench、突变检出、性质及对抗错误约束 |
| 企业 EDA 自动化闭环 | 专有 API、脚本、日志、约束、反复修复 | 开源脚本语料、Icarus/Yosys/ngspice 小任务 | 工具授权、真实工程、独立 sign-off、锁定 PDK 和多角 |

若只取公开数据做第一轮演练，可用 DRAM-ProBench Dev 和刷新控制器实验代替尚未取得的内部数据来打通流程。该替代不产生企业能力结论。新鲜算法窗口、规范执行、长文档检索和视觉读取作为分解项。企业覆盖率需按近期工作单分布实测，公开题数量不能替代。

[Artificial Analysis Coding Agent Index v2.1](https://artificialanalysis.ai/methodology/coding-agents-benchmarking/) 组合 FrontierCode-AA 2.0、Terminal-Bench 4.1、SWE-Atlas-QnA-AA。三项分别采用 132、66、124 个任务，每项每题三次。其 [FrontierCode-AA 2.0](https://artificialanalysis.ai/evaluations/frontiercode-2-0) 任务未公开，无法逐项完全复刻。本项目借鉴执行条件披露、能力分解和查看原始证据的交互。不得将本项目分数命名为 AA 指数。SWE-Atlas 数据公开，开放式评分应与隐藏测试分开报告。

## 第一批 25 项的逐项审查

| 序号 | 评测与职责 | 本地交付与边界 |
|---|---|---|
| 01 | Terminal-Bench，操作系统与工具 | `gh/tb20 gh/tb21 gh/tb41 gh/harbor`。历史比较保留 2.0 与 2.1。新跑按 [4.1 发布版](https://github.com/harbor-framework/terminal-bench/releases) 的 dataset.toml 选 66 项，避免把归档中的历史目录算入。2.1 为 89 项 |
| 02 | SWE-bench Pro，真实补丁 | `gh/swepro hf/swepro`。v2 默认 642，hard 51，v1 为 731。系统难度变化要分版本。运行仍需镜像 |
| 03 | SWE-bench Multilingual，多语言迁移 | `gh/swe hf/swemulti`，300。先核对组织内 Python、C++、Tcl、Rust 等语言比例，不能用公开多语言集估计 Tcl 工程覆盖 |
| 04 | LiveCodeBench，时间外算法 | `gh/live hf/lcb`。Lite 六文件共 1,055 行，竞赛时间为 2023-05-07 至 2025-04-06。可作历史回归，不能标为 2026 新题。未经信任的序列化用例须隔离处理 |
| 05 | BigCodeBench-Hard，复杂库调用 | `gh/big hf/big hf/bighard`。1,140 与 148 的子集关系。固定一个版本和库环境，避免重复计数 |
| 06 | IFBench，指令遵循 | `gh/ifbench hf/ifbench hf/ifmulti`。测试 300，另有多轮约束。测试格式与任务成功分别计分 |
| 07 | CodeIF-Bench，代码约束 | `gh/codeif`。四个文件 50、20、40、14 行。保持对话历史，检查最终功能与指令同时满足 |
| 08 | CFBench，中文复杂要求 | `gh/cf`，1,000。主张可复核的逐约束结果，主观项抽样双盲 |
| 09 | JSONSchemaBench，结构化输出 | `gh/json`。分未经约束生成、原生 schema、外部语法控制，另报可解码率与语义正确率 |
| 10 | BFCL，函数调用 | `gh/bfcl hf/bfcl`。锁定具体版本与工具子集，避免只看参数形状，核对工具副作用 |
| 11 | τ²-bench，多轮交互 | `gh/tau`。独立标注用户模拟器和模型，业务场景与硬件研发生态有差距 |
| 12 | LongBench v2，长文理解 | `gh/long hf/long`，503。记录真正提供给每个模型的上下文和费用，保持答案可比 |
| 13 | RULER，长序列控制 | `gh/ruler`，包括相应 LFS 原始对象。人造长上下文可定位退化，不能代表专业手册理解 |
| 14 | NoLiMa，弱词面线索 | `gh/nolima`。与长日志定位配对，分层报告证据位置 |
| 15 | 企业 RAG | 缺授权语料。必须同时有版本冲突、资料不足、权限隔离和引文定位题。文档真值以问题发生时的快照为准 |
| 16 | SciCode，科研计算 | `gh/sci hf/sci`，测试 65、开发 15。分主问题和子问题，检查数值容差、物理量纲、附加数据和环境 |
| 17 | BIRD 与 Spider 2.0，数据分析 | `hf/bird gh/spider`。BIRD 选 mini-dev 当期目录，每种方言 500，未重复归档历史版本。Spider 2.0 部分环境需外部仓库或服务 |
| 18 | VerilogEval V2，规格生成 | `gh/ve`。156 个参考自检，隔离 1 个接口异常，提供 155 题可选执行入口和 16 题本地成绩 |
| 19 | RTLLM，RTL 设计 | `gh/rtl`，50 份测试台。单测、综合与等价性分层，防止训练曝光 |
| 20 | CVDP，复杂设计与验证 | `gh/cvdp hf/cvdp`。v1.1.0 生成数据为 489 条非 Agent、160 条 Agent、100 条 heavy，另有理解文件 123 条。按上游支持的配置与可用仿真器选择，未宣称全部已执行 |
| 21 | 专业题库修订 | 原企业题目未提供。公开的 `data/dram72.jsonl` 来自 DRAM-ProBench v0.2.2，仅作校准。按知识点、术语、翻译组和来源簇切分 |
| 22 | CP/DRAM 事故 | `uci/secom` 为 [公开制程数据](https://archive.ics.uci.edu/dataset/179/secom)，仅作数据操作对照。真实案例需要工单、结果回填和独立复核 |
| 23 | 企业 EDA API | 未提供内部 SDK、说明、设计和执行环境。公开代理仅检验局部逻辑，需补幂等、版本迁移、异常恢复与独立产物校验 |
| 24 | 企业多仓库任务 | 缺企业私有仓库快照。可先用 `gh/deep` 的 113 个任务与 `hf/atlas` 的 124 个仓库问答做演练。交叉检查仓库、提交与变体重叠 |
| 25 | 生产负载 | 真实流量缺失。`tools/workload.py` 支持确定性合成与 [SWE-smith](https://huggingface.co/datasets/SWE-bench/SWE-smith-trajectories) 回放前缀，当前默认配置 tool 24,100、xml 26,076、ticks 25,826。未采用配置外的旧 train 文件。轨迹数、轮数和独立任务数严格区分 |

## 第二批 25 项的逐项审查

| 序号 | 评测 | 本地交付与取舍 |
|---|---|---|
| 01 | SWE-Lancer | `gh/lancer gh/lancers`。保留跳转仓库和迁移后的上游源码快照。检查任务版本与商业环境，其他项目附带的大型 LFS 对象不在本次范围 |
| 02 | FeatureBench | `gh/feature hf/feature`，full 200、fast 100、lite 30。补新功能而非单一修复 |
| 03 | GSO | `gh/gso hf/gso`，102。正确性通过后才在同硬件、同负载、重复运行下比较加速 |
| 04 | KernelBench | `gh/kernel`。GPU、编译器与精度依赖强，另设性能榜 |
| 05 | AppWorld | `gh/app`。含四个分离保存的 LFS 文件，按原始相对路径还原。多应用状态测试与企业 SDK 价值不同 |
| 06 | WorkArena++ | `gh/work`。浏览器与工作台依赖外部实例，无法仅靠源码回放 |
| 07 | TheAgentCompany | `gh/company`。适合长链协同，设置和依赖成本较高 |
| 08 | ToolSandbox | `gh/tool`。评估有状态功能调用与环境变化，核对最终状态 |
| 09 | Multi-IF | `hf/multi`。多语多轮数据，未统一适配独立评分器 |
| 10 | HELMET | `gh/helmet`。应用型长上下文，部分任务需另取基础语料 |
| 11 | BRIGHT | `gh/bright`。检索推理，不能替代标准版本和权限控制 |
| 12 | CRUD-RAG | `gh/crud`。按检索与生成分解，避免答案正确掩盖错误证据 |
| 13 | RAGChecker | `gh/rag`。诊断框架，依赖判定器和证据语料 |
| 14 | DS-1000 | `gh/ds`。数据工具与库版本回归，历史模型输出应与任务文件分离 |
| 15 | ScienceAgentBench | `gh/sab hf/science`，verified 文件 102 条。核验依赖、输入数据和运行边界 |
| 16 | MLE-bench | `gh/mle`。仅仓库快照，不含全部外部竞赛数据、账户许可和算力 |
| 17 | RTL-Repo | `gh/repo hf/repo`，test 1,174、train 2,924。长上下文补全应与仓库缺陷修复分开 |
| 18 | AutoBench | `gh/auto gh/correct`。补充测试台生成与修复，需独立缺陷集验收 |
| 19 | AnalogGym | `gh/analog`。电路和测试台快照，搭配 SGAnalog。工艺模型、商用仿真器和 PVT 验证另核 |
| 20 | EDA-Corpus | `gh/eda`。语料可用于脚本开发和检索，需冻结未泄漏的独立任务才能计分 |
| 21 | ChipVQA | `gh/chipvqa`。本地公开示例合计 75 条，模拟 44、数字 24、制造 6、物理 1。不能代表完整的 142 题或平衡的版图能力 |
| 22 | EDATracer | [论文](https://arxiv.org/abs/2608.04032) 报告 90 个问题与 18.9 GB 工程语料，未取得可复现完整包。按源文件、报告、网表与时序路径设计跨产物问题 |
| 23 | EDA-bench KiCad | `gh/kicad`。PCB 工程，独立列项，不能解释为数字 IC 的布局布线水平 |
| 24 | 企业模拟仿真 | 无授权企业网表与工艺模型。现有 RC 测量只验证脚本能否正确下发和取数 |
| 25 | 企业测试数据分析 | 缺真实生产事件与处置结果。先用 SECOM、SQL 代理校准，正式测试应采用批次外推、故障复核与实际处置代价 |

## 补充项及需要淘汰的误用

- HumanEval、IFEval 分别有 `gh/he gh/evalplus` 和 `gh/ifeval hf/ifeval`。IFEval 锁定 541 条。适合验证基础回归与协议变化。内部算法题若与 LiveCodeBench 同源，应去重后仅保留一个主指标。
- SWE-bench Verified `hf/verified` 有 500 条。保留历史基线。[OpenAI 的评审](https://openai.com/index/why-we-no-longer-evaluate-swe-bench-verified/) 指出污染和测试可靠性风险。新版本同样要做训练曝光审计。
- `gh/icl gh/ml` 为 ICLayout-Bench 和 ChiPBench 补充代码。`data/extensions.json` 中 [DRAMBench](https://github.com/normal-computing-oss/DRAMBench) 可用于 DRAM 规则建模，[Ramulator 2](https://github.com/CMU-SAFARI/ramulator2) 与 [DRAMPower](https://github.com/tukl-msd/DRAMPower) 分别提供系统仿真和功耗分析能力，[SGAnalog](https://github.com/Li-Yueting/SGAnalog) 提供模拟设计扩展。不同工具共用规格参数时，不能把它们当成两份独立真值。
- [SILICONBENCH-V1.0](https://arxiv.org/abs/2612.20526) 报告 30 个 SystemVerilog 仓库、94 项端到端工程任务。值得优先跟进。未取得并复核完整任务包，不能据论文数字增加本地题数。
- 多模态另设阅读层。通用 OCR、图表、文档问答只检验读图先决条件。电路图、shmoo、波形、版图、晶圆图要配相同信息的结构化对照，以识别 OCR、视觉关系推理与专业判断分别造成的损失。未在首版附带通用多模态全集。

## “已下载”的精确含义

核心锁定 50 份 GitHub 仓库归档、20 份 Hugging Face 数据源、一份 IFEval 目录与 SECOM，共 267 个文件。HF 按选定版本取得数据卡、测试文件和辅助材料，省略 .gitattributes，BIRD 省略过期 archive。GitHub 归档按提交保存，子模块、容器层、外部账户、在线评分器及未明列的大型 LFS 对象不包含在内。部分 LFS 原始文件在 `vault/lfs`，不会自动覆盖源码内的指针。外部数据集各自的许可证、上游可访问性与运行依赖要单独核对。

基础 20 个分卷共 6,516,877,062 字节。回放 7 卷外加 3,171,141,987 字节。合计 27 卷 9,688,019,049 字节。还原后的基础和回放源文件分别为 8,190,250,059 和 3,171,137,897 字节，合计 291 个文件。四个额外扩展单列。分卷、题库和工具均有机器可读清单，详见[复现手册](protocol.zh.md)。
