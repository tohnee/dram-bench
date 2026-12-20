# DRAM Bench v0.20.0 ｜ 外部基准接入与 DRAM 时序复验

2026-12-20 · 本轮使用公开材料。依据为[冻结目录](../data/v20/catalog.json)、[逐题控制](../results/v20/controls.jsonl)、[模型首答回执](../results/v20/models.jsonl)和[复算摘要](../results/v20/summary.json)。原始测试包和模型代码不随仓库发布。

## 核心结论

**当前可把公开硬件工程、限定条件下的 DRAM 推理、企业现场验收分开执行。尚不能发布三模型综合排名。另有 42 道三方同题的存量回顾性复判。** 本轮能检出工程失败和时序错误，尚无跨厂商独立重复的区分度证据。企业现场仍待核。

| P0 项 | 这次可检查的工作 | 未覆盖的部分 |
|---|---|---|
| A 公开工程层 | 94、517、653 三组逐项锁定，原题导出、模型提交、控制回放与异常分列。DRAMBench 原版测试单列 | 全量独立模型提交、上游服务器复现和非公开任务 |
| B DRAM 专项层 | 统一出题收卷，保留 45 公式族准入、34 对理论与 115 对工程挑战。用 100 组最早发令预测检验旧题泄漏 | 题目公开，有重复命令族，缺新标准完整参考网 |
| C 企业现场层 | 沿用四组受控导入、结案顺序、独立性与等复核成本审查。空值由程序产生 | DDR5、HBM3、HBM4 独立跨批逐裸片队列，授权标准条款及签审 |
| 横评协议 | 任务、程序、可见输入、首答、预算和批次有摘要。缺席、超时、环境与失败分开 | 未核实的模型空缺。单轮和非随机样本不作显著性主张 |

## 1　公开版本、独立性与计数

| 来源 | 本次锁定范围 | 接入与判定 |
|---|---|---|
| [SiliconBench](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05) | 30 个仓库、94 个任务 | 原始 instruction、公开树、允许编辑清单和 tests/test.sh。原 run_harbor_eval.py 分别运行 oracle、starter，校验任务 ID、奖励及通过时的种子记录 |
| [NVIDIA CVDP 数据](https://huggingface.co/datasets/nvidia/cvdp-benchmark-dataset/tree/5b807d945f6a99aa645f7e43a64a2115e281b4bf) | v1.1.0 非商业普通代码 302＋92，理解 123 | 使用 [NVlabs 运行器](https://github.com/NVlabs/cvdp_benchmark/tree/b78edfa428e055dfd9795bb81e8e53792f603588) 的输入检查、Harbor 导出和 verifier。问答用 Repository.sbj 及原始 BLEU、ROUGE 函数 |
| [ChipAgents Verified](https://chipagents.ai/research/open-rtl-benchmarks) | 原始发布的五个子集。CVDP 302＋92＋75，ChipBench 134，RTLLM 50 | 版本和文件散列见[六份数据锁](../data/v5/cvdp-lock.json)。CVDP 用修订包自带 harness。ChipBench 接 [sv-iv-analyze](https://github.com/zhongkaiyu/ChipBench/blob/d9354fb0d73390eeb5c98c3d40056ea8a43d17f7/scripts/sv-iv-analyze)。RTLLM 读取原 testbench.v 唯一通过或失败输出 |
| [DRAMBench / DRAMpyML](https://github.com/normal-computing-oss/DRAMBench/tree/4ab21b554022d7965ddd722cdcf8976499a81017) | 9 族、10 个构造器 | 上游 pytest 验证非空网，10/10。下文命令回放和首个合法周期由本库构建。未取得统一的官方模型出题、答题和总分程序 |

1,264 是主清单中的**版本化记录**。另外锁定了 NVIDIA 原版 75 道重仓库题及 280 道商业工具题，仅作扩展目录。Verified 中的 75 道重仓库题另有修订版，本轮实际进入控制流程。扩展项不计入主清单。517 是可核查公开切分重建值。没有 Mercor 逐题映射及完整评测配置，不能标为复现 Mercor 517。

两版 CVDP 普通代码 394 个同名 ID 中，351 个记录摘要不同，149 个公开输入摘要不同，305 个 harness 摘要不同。差异可来自文件、格式或实质判定，摘要差异本身不证明质量改进。配对使用共同 ID，推断时按仓库或设计聚类。同一版本内多种子、多次重放和通用／调试版本均不能随意增加独立样本量。

## 2　控制复跑与异常

| 原始批次 | 主路径 | 需要复核 |
|---|---|---|
| SiliconBench 94 | 参考解 91/94，起始工程 0/94 通过，两侧控制有效 90 项 | 参考解 3 个失败，另 1 个起始工程缺有效种子判决 |
| NVIDIA 394 | 375 个起始工程返回判决，均未通过 | 16 项双服务环境，3 项超时 |
| Verified 普通代码 394 | 375 个起始工程返回判决，均未通过 | 16 项双服务环境，3 项超时 |
| Verified 重仓库 75 | 68 个返回判决，均未通过 | 3 项带外部网络声明，4 项带子模块 |
| ChipBench、RTLLM | 正对照分别 134/134、50/50 | 本机 Icarus 11 配置，不等于新模型通过 |
| CVDP 理解 | 原文本与空文本两类控制覆盖 123/123 | 文本相似不能保证事实与电路语义正确 |

SiliconBench 原版包含 9 项 RTL 仿真、4 项综合网表、66 项 STA/CDC、15 项宏单元物理流程。case_2001 与 case_9014 的参考解触发物理流程检查，case_22005 的种子 101 仿真超时，单独重跑仍超时。case_25004 的 starter 返回 grader_error，种子记录为空。主批一律扣留这四项。单独复跑 case_25004 时有 1 个种子明确返回功能失败，补充结果不覆盖主批的异常。

普通代码在两版各有一个依赖异常，重仓库另有两个。补足公开软件包后四次均得到起始工程判决，保留旧日志摘要。主路径在 150 秒限制下得到 818/863 个判决。6 条超时另以 360 秒复核，其中两版 phase_rotation 都能结束并拒绝初始工程，另外 4 条仍超时。兼容诊断的 32 个双服务任务中，NVIDIA 有 10/16、Verified 有 1/16 未修改即通过。可能是初始项目已满足局部测试，亦可能与宿主差异有关，均排除在模型贡献解释之外。

**种子证据。** 91 个通过的 SiliconBench 参考解返回 182 条种子结果。104 条在日志文字中带编号，另有 18 条只在结构化字段中带编号。合计 122 条，均与任务配置一致。其余 60 条仅能核实条数和通过标记。锁定配置仍然存在，不能据此声称每条结果都能独立读出实际运行的种子号。本轮新增编号冲突检查，并[串行重放 13 份模型原答卷](../results/v20/si-repeat.json)。串行重验有 10 份通过，13/13 的判决与前次一致。

**控制的含义。** 代码 starter 保留公开初始项目，不补造答案。缺文件、编译失败或空实现均可能返回 0。缺少已知正确实现时，一个 0 仅说明运行器返回拒绝。参考 DUT 只用于正对照。在临时目录适配参考模块名、宏或子模块，不改变原测试台，模型答卷不会获得这些辅助代码。ChipBench 逐条交叉核对原分析器和非空样本的 mismatch 统计。RTLLM 使用原测试台，另加本库的日志判读和主动输出审查。无唯一判决、主动结束仿真或结果冲突均不发通过分。

NVIDIA 与 Verified 的 788 个普通代码条目全部通过 load_answers 输入契约测试。这里使用空文件映射验证解析器，不能证明能通过仿真。123 道理解题另做原参考文本与空文本对照，前者均过双阈值、后者 BLEU 为零。普通生成题和工程题公开包中的空输出或空补丁不充当正确解。

**兼容性限制。** 当前宿主没有 Docker 引擎。主要代码路径用原 Harbor 转换器、原测试和原 verifier 在本机执行，软件依赖和路径映射与官方容器有差异。32 个双服务任务在补充路径上把独立构建的综合服务改为本机 Yosys，替换临时脚本中的容器绝对路径。3 个仅执行 Icarus 的任务去掉未使用的外部网络声明。4 个 CVA6 任务从锁定 bundle 的指定提交导出不展开子模块的工作树。原转换器会拒绝这些输入，故以上 39 条只报兼容诊断，保留主通路缺口。未申请或使用商业许可证。

## 3　模型测试与反例

主清单共 1,264 条版本记录。Astra 尝试作答 564 次，按版本计涉及 788 条记录。其中 548 份答卷符合预算，可对应 760 条版本记录，15 次无效或中断，另 1 次为独立子代理测试。共 476 条版本记录未安排模型尝试。首阶段 340 次中，336 次具有完整单轮预算回执，另有 3 次会话无效和 1 次缺少预算回执的独立子代理测试。补充的同输入实验单独汇总。提交数不等于有判决数，不能将表中不同指标求和。下表之外，另有两次本地时序调用。

| 测试组 | 本轮实测 | 判读 |
|---|---|---|
| SiliconBench | 13 条首答通过 10 条，另 2 条行为失败，1 条策略检查失败 | 按单次公开输入长度选择，另外 81 条未做模型提交 |
| NVIDIA 内存与 FIFO | 5/8 | 包括 SDRAM 控制器、异步 FIFO、带字节使能的 RAM 等 |
| Verified 同 ID | 7/8 | 与上一行配对，不算 16 个独立设计 |
| CVDP 理解 cid006、cid008 | 63/63 有首答，55/63 同时超过两阈值，平均 BLEU-2 为 0.748871，ROUGE-2 为 0.762635 | 按原实现严格大于 0.40，专业事实需另查 |
| CVDP 理解 cid009、cid010 | 60/60 有首答，词面均值分别 0.143949、0.115672 | 本轮没有调用额外语言模型裁判，语义通过数留空 |
| ChipBench | 134 条计划，108 通过、22 功能失败、1 编译失败、3 会话无效 | 不把重连后的会话补录为干净首答 |
| RTLLM | 49 条可核验预算，48 通过，sequence_detector 编译失败 | 另 1 条 LIFObuffer 由独立子代理作答通过，缺用量和耗时，不并入同预算结果 |

[超时补测](../results/v20/timeout-probes.json)针对两版始终超时的 4 个起始项目，事后另取 4 份模型首答。两版 gcd_0023 均完成并通过，说明至少这两个验证器能接受有效程序。两版 manchester_enc_0005 在 150 秒限制内均未产生判决，仍列超时。该组选择依赖先前控制结果，单列于上表之外。

SiliconBench 同环境控制发现，初次子沙盒禁止写入共享编译缓存，导致参考解也失败。隔离复核改用每题独立的构建临时目录，未改变试题和种子。case_0045 另外处理了编译器临时路径，case_21023 并行编译达到 120 秒时限，未改原时限的单任务复核通过。13 个参考解都在对应隔离路径上得到通过，原始失败与后续核验分列。重新执行相同的模型文件，初轮未通过的 10 份首答转为通过，程序核验前后答案摘要。全程没有重请求这些答案。

[协议](../data/v20/protocol.json)限定一题一会话，首答，禁工具，240 秒，输入与输出合计最多 64,000 token。输入、耗时、首答和使用量绑定，预算超限或会话事件异常不采纳。模型会话按题重建，公开材料仍有训练污染可能。两次本地时序测试各用一次独立调用，每次整批 100 组，不计成 200 次独立推理。单题超过本地 100,000 字节输入上限的代码仓库需单列有工具的工程轮次。

本轮新增采集只使用可核实订阅的 Astra。DeepSeek V4.1 Flash、Kimi K3.1 Pro 在本轮订阅主表保留空位。模型名称或通用 API 地址不能证明当前请求走订阅。可参阅 [DeepSeek 定价](https://api-docs.deepseek.com/quick_start/pricing/) 和 [Kimi Code 订阅说明](https://www.kimi.com/en/help/kimi-code/faq)。本次没有向按量接口发起推理，也未用其他模型替代。订阅主表没有跨厂商可配对分数。跨版本的同一模型对照不属于跨模型横评。

### 工程交付的分母

ChipBench 的 134 条含 45 条生成任务与 89 条调试任务。按不含目录的题名做保守敏感性分析，剩下 49 个同名组。45 组全部成员取得二值判决，其中 34 组全过，10 组在不同变体上有过有失，1 组全部失败。4 组有编译或会话异常。同名只是设计重叠的代理变量，不能认定 49 个独立设计。代码交付时，编译失败计入未交付，功能通过率和程序成功编译后的通过率必须分列。

### 同一个 SDRAM 答案换验证器

[两份首答的交叉回放](../results/v20/cross.json)固定答案字节，在两套原始测试包上各执行一次。这里每行只有一个答案，不能据此判断两版谁更准确。

| 首答来自 | NVIDIA 原验证器 | Verified 修订验证器 |
|---|---|---|
| NVIDIA 题面 | 拒绝 | 拒绝 |
| Verified 题面 | 拒绝 | 通过 |

### 224 对完全相同的输入

[清单](../data/v20/twins.json)在这一批请求前按任务 ID 摘要排序。两版至少都要满足公开题面逐字相同、未修改工程未通过、主通路已有有效判定。排除已做过模型实测的任务，从 245 对相同输入中筛得 224 对。由 Astra 对每对任务最多作答一次，两边使用相同的原始首答。每道题至多有一份独立的会话回执。配对单位仍会受同一设计的不同版本影响。

计划 224 对，实际发起 224 次请求，212 份预算内首答，双方均给出有效判决的有 207 对。下表只计这 207 对。另有 4 对中断、8 对会话异常、1 对提交格式无效、4 对两版均超时。额外诊断不补入首阶段的内存与 FIFO 小组。

| 同一输入、同一答案 | Verified 通过 | Verified 未通过 |
|---|---:|---:|
| NVIDIA 通过 | 174 | 1 |
| NVIDIA 未通过 | 3 | 29 |

有 207 份代码在两版均获判定，NVIDIA 通过 175 份，Verified 通过 177 份，其中 4 份两版判定不同。每份代码只生成一次。 初判有 4 对分歧。调换执行顺序后，4 对重现原分歧。 [逐对记录](../results/v20/twins.jsonl)中每条数据含两版验证器摘要和同一个答案摘要，未得到答卷时保留状态。更换执行次序是技术复验，不能计为第二轮推理。

**分母敏感性。** 去掉任务模式前缀和末尾的四位变体号，再将设计名转成小写，可得 141 组，其中 48 组有多个变体。这只是对设计重合的初筛。两版判决均完整的设计组有 126 组。已有 4 组观察到分歧。以修订版单独通过数减去原版单独通过数为净差 D，缺失或未获双方判定的对数为 U。若每个未知对的贡献可以落在 −1 到 1 之间，全计划分差的保守界为 100 × (D ± U) / 224。在共同可判的子集上，修订版通过率高 0.97 个百分点。考虑 17 对未知结果，全计划分差可能落在 −6.70 至 +8.48 个百分点之间。这是缺失数据的不确定性范围，不能解释为抽样置信区间。

**案例一。** cvdp_copilot_cdc_pulse_synchronizer_0013 的两次回放中，NVIDIA 拒绝而 Verified 通过。原版测试脚本读取 rst_des_sync、rst_src_sync 两个内部对象，题面并未指定这两个名字，提交中也没有这两个信号。修订版改为用外部时钟端口等待复位，并调整采样时机。该对照可以定位测试契约差异，不能排除其他同时发生的差异，也不能证明哪份实现满足全部 CDC 约束。需要独立的接口契约和波形检查。

**案例二。** cvdp_copilot_sync_serial_communication_0014 在两轮执行中均得到原版通过、修订版拒绝。Verified 新增发送器的奇偶校验用例、错误注入包装模块及配套用例，还修改了原测试和启动程序。两道题的分差方向正好相反，汇总通过数会抵消这种差异。应核对逐题判决，避免因总分接近就认定两版可以互换。

### 三方存量答卷补充对照

**证据来源。** 从同工作区的独立采集批次读取已经落盘的 DeepSeek、Kimi 回执，按请求存在时间回顾性选取与 Astra 主批重叠的任务。[窗口与清单](../data/v20/saved-plan.json)在本次三方复判前锁定，截止 2026 年 12 月 20 日 21 时 37 分（北京时间）。42 条任务均有三方请求，未按通过状态筛选。答卷采集发生在选择前，不属于事前注册的随机盲测。本次仅离线复判，不触发新的模型费用。既有批次的实际扣费和订阅权益不由本评测证明。

**身份和预算。** 核验系统指令、完整题面、输入摘要、请求与响应绑定、完成状态、时间和用量。Kimi Code 的完成回执返回 k3.1-pro。DeepSeek 返回 deepseek-flash，按[官方变更记录](https://api-docs.deepseek.com/updates/)在该日期对应 V4.1 Flash 系列。响应未固定具体快照。原采集使用通用按量路径并设置 high 推理，代码和理解题输出上限分别为 12,288 和 4,096 token。Astra 使用 medium。共同检查一题一次、禁工具、240 秒、总计 64,000 token。原始运行条件不完全对等，因此本表禁止并入正式订阅横评。

32 个程序判定任务包括两版 CVDP 的内存与 FIFO 16 条、ChipBench 13 条、RTLLM 2 条、SiliconBench 1 条。另 10 条 CVDP 理解题按原文指标单列。[完整复判结果](../data/v20/saved-replay.json)包含逐条摘要。

| 代码与工程 | 获二值判决 | 通过 / 计划 | 在三方均可判的题上通过 |
|---|---:|---:|---:|
| GPT-6.3 Astra | 31 | 25 / 32 | 13 / 14 |
| DeepSeek V4.1 Flash | 18 | 14 / 32 | 12 / 14 |
| Kimi K3.1 Pro | 23 | 19 / 32 | 12 / 14 |

单看内存与 FIFO 的 16 条版本记录，三方依表序通过 12、4、8 条。三方都取得判决的只有 2 条，且是同一异步 FIFO 与 RAM 设计的两个版本，三家均通过。

**影响结果的主要因素。** Astra 有 1 个编译失败。DeepSeek 有 13 个代码任务因长度上限中止、1 个提交格式无效。Kimi 有 5 个超时、3 个提交格式无效、1 个编译失败。14 条共同判定中，12 条三方都通过，1 条三方都未通过，另 1 条仅 Astra 通过。只有 1 条记录对模型产生差异，不能证明稳定的区分度。

10 条理解题中，DeepSeek 有 1 条因长度中止。共同获得相似度的 9 条，按表内顺序，BLEU-2 均值为 0.516512、0.542399、0.495025，ROUGE-2 均值为 0.447623、0.438054、0.421718。不能将其解释为电路语义正确率。Astra 全部 42 条重验的判定及相似度均与首轮一致。

共同可判样本是按任务完成情况筛出的子集，容易偏向短题。计划分母展示的是实际交付结果，不能把未获得判决的项解释为功能错误。各模型的超时、未完成、格式问题和判分器异常应分别核查。重叠设计按家族报告，结果不用于正式排名。通过 `python -m v20_saved verify` 离线复算。原始回执仅可在本地按授权复跑，详见[独立复核程序](../tools/v20_saved.py)。

### 为什么满分仍不能用于排名

[上游模型回放](../results/v20/dram.json)包含 113 组，374 个对照时点和 7 个观察时点。与本地期望相比有 12 个额外放行点，分布于 6 组。需要规格仲裁，不能单凭模拟器差异认定规范错误。排除非标准拓扑、无判定和分歧后，保留 100 组、330 点。

原预测题仅凭组内位置就能得到 100/100。第一、第二个位置答拒绝，其后答允许。Astra 也得满分，不能识别它是否用了这个捷径。本库将旧题降为回归。新题保留同一命令族，平移发令前缀，去掉候选时点和可读题号，按散列重排。上游网在最后一条命令后的 1,024 拍逐拍查询，取第一个允许的绝对时点，无解写 −1。先保存[冻结标签](../data/v20/boundaries.json)，再发只有题干和公开参数的请求。

[新题首答](../results/v20/first.json)精确 91/100。30 个无解窗口全对，有解 61/70。7 个过早、2 个过晚。HBM2 为 4/9，LPDDR4 为 6/9，GDDR6 为 8/9，其余 7 个构造器本批全对。过早发令需要关注，不能换算成产线误放率。评分针对这份参考网。HBM2 与 HBM3、HBM4 不可互代。原题与新题的输入形式、计分单位不同，不能解释成能力下降 9 个百分点。

## 4　复现与继续接入

从仓库根目录运行，推荐 Python 3.12。离线复核不会发起模型请求。完整原生运行需要另行准备开源 EDA 工具、测试依赖与上游公开包。建议用隔离的工作机及无凭据账户，避免在日常开发目录运行第三方验证脚本。

```bash
source tools/v7/local.sh
python -m v20 layers
python -m v20 verify
python -m v20 field
python -m v19 verify
python -m unittest discover -s tests -p 'test_v20*.py'
```

原生复跑使用已有 v7 及后续工程依赖。NVIDIA 和 ChipBench 的 Python 包分别放置，避免两个版本的 pydantic 相互污染。NVIDIA 导入链使用 OpenAI Python 包，此处不需要凭据。各命令只向新目录或新文件输出。若本地缺少依赖，先准备下列运行环境。

```bash
uv pip install --target vault/v20/deps -r requirements-v20.txt
uv pip install --target vault/v20/cbdeps langchain==0.3.27 langchain-core==0.3.78
pip download --only-binary=:all: --no-deps -d vault/v20/wheels aes==1.2.0
python -m v20 fetch
python -m v20 audit
python -m v20 controls parser runs/replica/parser.json
for group in qa code heavy chipbench rtllm compat gitlinks timeouts isolation
do
  python -m v20 controls "$group" "runs/replica/$group.jsonl" --jobs 4
done
python -m v20 controls silicon runs/replica/si --jobs 4
python -m v20 replay-dram
python -m v20 replay-boundaries
```

本机 Darwin arm64。原生工具版本有 Icarus 13、cocotb 2.0.1、pytest 9.2.0、OpenSTA 3.1、Verilator 5.038、OSS CAD Suite 20261030、lln-openroad 26.4.post5。ChipBench 和 RTLLM 另用 Icarus 11.0，设置 DRAM_IV_DIR 指向其 bin。SILICONBENCH_TOOLS 指向[上游工具布局](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05/environments)。本机对 Verilator 的构建环境指定 Apple C++20、ar、PCH 的 -include 选项和 -O0。编译器缓存只用于工具提速。没有更改上游通过阈值或测试种子。路径、工具和平台变化均需重验正负对照。

### 交叉检查模型判分环境

在普通原始脚本上跑通参考解后，还要用与模型完全相同的受限子进程回放参考解。macOS 使用 sandbox-exec，Linux 需要 bubblewrap。禁止在缺少隔离机制时直接执行模型提交。工具环境依赖平台，不能把不同平台的结果直接合并。

本机在模型侧的隔离进程里无法使用共享编译缓存。运行 `python -m v20.mac_build vault/v20/mac-tools` 可从本机已安装的工具树生成独立的 Verilator 构建设置，把临时文件写入每道题自己的工作区。对强制使用共享临时目录的任务，设置 SILICONBENCH_TOOLS 为新树下 private-tmp 的绝对路径。运行 `python -m v20 controls isolation runs/replica/check.jsonl` 对本轮 13 个任务核查相同提交路径。必须同时检查参考解是否通过、初始项目是否失败。未确认时将模型判定置空。原始和复判的提交摘要需一致，禁止再次问模型。

### 从原题到一份本地提交

```bash
key=cvdp/cvdp_copilot_sdram_controller_0001
python -m v20 export-public "$key" runs/replica/public
python -m v20 grade-public "$key" runs/replica/answer.json
python -m v20 prepare-native "$key" runs/replica/answer.json runs/replica/docker
python -m v20 export first > runs/replica/first-question.json
python -m v20 grade first runs/replica/first-answer.json "$pin"
```

判题时，answer.json 由受测模型提供。代码为相对路径到完整文件文本的 JSON 对象，RTLLM 与 ChipBench 用 candidate.sv，理解题为 JSON 字符串。工程题隐藏参考补丁及目标路径，按实际输出文件验收。prepare-native 只写入隔离机所需的 NVIDIA 数据和答案文件、验证格式并返回 argv，必须在受控 Docker 环境运行该命令后才有原生 Docker 分数。first-answer.json 为所有不透明 ID 到整数周期的映射，pin 来自 first-question.json。其余出卷命令见[手册](handbook.zh.md#s109)。

### 只改变判分器的复验

先运行以下只读命令核对 224 对任务。出题流程会再对照完整指令，确保序列化后的模型输入完全相同。核对、复判、反序复跑和汇总均不访问模型接口。以下 home 指向仓库外的私有回执目录。复验要在本地使用经授权保存的原始首答。

```bash
python -m v20.twins plan
python -m v20.twins replay --home "$home" --out runs/replica/pairs --jobs 3
python -m v20.twins confirm --home "$home" --out runs/replica/pairs
python -m v20.twins finalize --home "$home" --out runs/replica/pairs \
  --result runs/replica/twins.jsonl
```

对一个新批次需要显式指定 subscription-only 才会采集。命令为 `python -m v20.twins subscription-only --home "$home" --jobs 4`。每次先查当前订阅，拒绝自动付费，已存在请求的题目跳过。若发现会话异常，暂停新请求，已在途请求保留。中断和未请求的项均显示在计划分母中。完整性审查会拒绝漏行、重复回执、非本题验证器、输入变动、预算异常和复判更换答案。旧版本脚本产生的 8 次无效会话与暂停时 4 次中断也保留在本轮记录中。

### 未来多厂商复验

[导入复验](../data/v20/memory-import.json)使用本轮原答卷，覆盖首批 SDRAM 题之外的 7 个共同设计、两个版本，共 14 个提交。复判有 11 个通过，3 个未通过，逐项判定全部一致。该检查只验证交接和判分，不增加独立样本数。两家缺席模型的通过数为 null，配对数组为空。

```bash
python -m v20.compare freeze data/v20/memory.json runs/replica/frozen
python -m v20.compare regrade runs/replica/frozen/plan.json runs/replica/raw.json --result runs/replica/regraded.json
```

冻结协议时一并锁定判分代码和原始控制回执。初始即通过、原始控制未给判决，以及缺同环境参考复核的 SiliconBench 题均不能进入比较。只发 visible.json 中的指令和逐题 prompt。raw.json 是首答数组。每行包含 id、model、pin、prompt（题面摘要）、answer（原始文本）、answer_sha256、tokens、seconds、turns、tools、extra_spend、subscription_only、session。重复会话、不同哈希、额外付费、超限、附带自评分数均拒绝。导入程序在本地重判，厂商身份和费用仍需独立核对。只有同一清单的双方都完整且判决类型一致，才显示配对差异。未预注册多轮、跨仓库聚类区间和评测环境复核前，不发布优劣排名。

[首答采集器](../tools/v20/panel.py)仅实现已核实的 Codex 订阅路径。显式调用 python -m v20.panel subscription-only 私有目录 批次才会尝试模型采集。批次有 pilot、bleu、qa-other、rtllm、chipbench、memory、small-silicon。私有目录应在仓库外且权限为 0700，已有请求不重做。复判由 python -m v20.receipt 私有目录 批次 新输出路径 完成。早期 LIFO 独立会话的首答单独保存在私有目录的上级目录。另有事后诊断批次 timeout-probes，其选择依赖控制结果，不得合并进预选子集。原题、标准文件、模型代码和账号数据均不应提交。仓库内清单能验证记录完整性和统计口径，无法独立证明某厂商确实生成了特定答案。

## 5　现场验收

沿用[受控规程](arms-v18.zh.md)和[现场入口](../tools/v19/field.py)。每个产品按结案事件、批次、时间和产品留出，先冻结提交，再关联后验结局。等复核成本下比较规则、资深工程师、模型、人机协作四组。报告已知阳性中的漏失、放行中的失效、提前预警、未知结局及置信区间。未提供授权的版本条款台账、独立闭环工单和签审，现场分母与各组结果均为 null。仍不具备 JEDEC 认证或生产授权效力。
