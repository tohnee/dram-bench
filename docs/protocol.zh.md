# DRAM Bench 评测协议与复现手册

当前入口见 [v0.22 四层评测](handbook.zh.md#s125)、[单独交卷与判分](../tools/v22/README.md)和 [GDPx 芯片设计研究](review-v22.zh.md)。以下为历史版本协议，保留原判分口径。

版本 0.1.0 · 2026-12-16。**首版只发布本地开发实测**。下文将本轮已经执行的内容、可调用的外部适配器和建议的正式评测设计分别列明。任何模型输出都不用于生成标准答案。

## 一、如何解读本轮实测

| 轨道 | 样本与判分 | 可回答的问题 | 不能推断的能力 |
|---|---|---|---|
| 泛编程 | HumanEval 16/164，执行 Python 测试 | 给定签名和短规格，首次实现能否通过已有测试 | 企业代码修改、架构决策、工具使用 |
| 半导体研发 | DRAM-ProBench v0.2.2 的 72 道公开开发题，严格单字段 JSON | 在固定格式和 128 token 限制下能否给出规定答案 | 晶圆异常根因、HBM 量产水平、签核资质 |
| EDA | VerilogEval V2 规格转 RTL，合格池 155 道，抽 16 道。用 Icarus 编译与仿真 | 规格到模块的行为正确性 | 全芯片验证、等价性、时序收敛、PPA 或流片 |
| 协议敏感性 | 自建 48 道题，每个领域 16 道，同题两种解码协议 | 严格输出、格式失败、约束解码后的通过率 | 厂商原生 Agent 能力 |
| 反馈修复 | 单个刷新控制器受限补丁选择，至多两轮 | 能否依据一次仿真反馈选择有效修复 | 开放式 RTL 设计或通用调试能力 |

前三列和第四列合计 152 个不同题面。每个模型 16+72+16+48+48=200 条记录，三个模型共 600 条。第五列另有六次输出。各试验预先固定分母，第二次协议单报。所有行均为独立项目的诊断分数。

### 数据生成、判题和异常

1. `tools/samples.py` 计算 SHA-256(`dram-bench-v1:` + 上游任务 ID)，每个池按摘要升序取前 16。先用参考模块代替待测模块跑 156 个公开测试台。`Prob099_m2014_q6c` 在该快照和 Icarus 12.0 下编译失败，测试台按 Y2、Y4 连线，参考端口是 Y1、Y3。先隔离再抽样。其余 155 个参考自比匹配仅支持接线自洽性。公开 32 个抽测题的参考解均通过，空实现或错误接口均被拒绝。这类弱负对照不能测出所有漏检。
2. `tools/export.py` 仅导出 id 与 prompt。`tools/local.py` 使用相同 ChatML 模板、温度 0、seed 42、上下文 4096、批大小 512、6 个 CPU 线程。程序题上限 448 token，专业题与 Pilot 为 128。每个题面一个独立请求。同款模型跨 CPU 指令集、编译选项、模板和推理后端不保证位级相同。
3. `tools/execute.py` 取首个代码围栏，否则取整段。Python 走独立进程、语法限制、资源限制和 Linux seccomp。RTL 仅接受一个受限的 TopModule，禁止文件、系统任务等语法，执行上游参考与 testbench，要求有效样本数大于零且 mismatch 为零。语法受限、截断、编译失败、超时均记为不通过，不能拿本实验冒充上游官方成绩。
4. DRAM 公开题按 12 个领域、每域 6 个能力位置组织，12 个数值、12 个精确值、24 个映射、24 个列表。采用本项目 JSON 包装、字符串归一化、容差和集合顺序规则，细节见 `tools/judge.py`。各格仅 1 题，不能报告“分领域最强”。公开答案可见，模型可能已有训练曝光。
5. Pilot 的 8 道表达式分别走 300 组边界和随机输入，4 道 SQL 在 12 个数据库实例上比较结果。另有 4 道调试、6 道 DRAM、4 道测试、4 道工艺和 2 道 UCI SECOM 数据题。EDA 有 6 道组合逻辑、2 道 RC 选参、4 道时序、4 道流程判断。组合逻辑检查全部 8 种输入并执行 Yosys `synth -noabc` 与 `check -assert`。RC 用固定网表和 ngspice 验证 10% 至 90% 上升时间，目标约 2.197 与 6.592 ns，容差 2%。时序与流程题用解析真值，未运行布局布线。
6. 两个 Pilot 组都要求唯一的 `{"answer":...}`。其中一组只依靠提示，另一组给解码器额外的类型约束。自由解码三组格式错误分别为 45、44、47 道，通过数均为零。约束解码分别通过 4、7、10 道。该差异同时受语法、模型选择路径与输出预算影响，不能解释为专业知识涨幅。
7. `tools/refresh.py` 用 Icarus 与 Yosys 检查 4×4 个增减条件组合。最大欠账 4、紧急阈值 3，补充测试先复位再到达各个欠账状态，然后枚举 reset、tick、accept，并同时验证两个标志。B2 与 B3 在空欠账时忽略同时到达的 tick，C3 在满额时错误扣减。只有 C2 满足两组仿真。首次失败后模型只接收公开测试的第一条失败信息，补充测试对模型不可见，但源代码已公开。固定选项顺序与强制两字符语法会引入位置偏差。

本地每条耗时是非流式请求墙钟时间。早期调试中有一次短暂重叠的试跑，取消的未完成批次不纳入发布样本，完整批次保留失败记录。延迟仅供调试，未做独占资源、频率稳定、预热与队列控制。费用缺失时显示空值，不能推算免费或做价格排名。

## 二、从源码运行

建议 Linux x86-64，CPython 3.12。本次使用 Icarus Verilog 12.0、Yosys 0.52、ngspice 44.2、llama-cpp-python 0.3.38、libseccomp.so.2。上游源码包的依赖差异较大，按任务建隔离环境。下面包管理命令供准备 Debian 系镜像时参考，发行版默认版本会变化。

```bash
apt-get update
apt-get install -y python3 python3-venv python3-dev build-essential cmake curl zstd make libseccomp2 iverilog yosys ngspice
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-local.txt
python3 tools/weights.py
```

已有预测重判只需要系统评测工具，跳过 Python 推理依赖与权重。建议断网后再挂载题目和预测。禁止把云端凭据、家目录、Docker socket 或真实生产文件挂入被测代码环境。使用一次性无特权工作机、只读输入、可丢弃写目录和资源上限。脚本内的语言限制和进程限制只能提供额外防护。不要把陌生报告或不受信任的二进制输入当成安全文件。

```bash
make verify
make test
bash tools/reproduce.sh --isolated
# 若要用已准备好的三份权重重新生成全部开发输出
bash tools/reproduce.sh --isolated --infer
```

复核模式校验 600 条记录的文件摘要、题面哈希、模型和预算，重新判分后与已发布的 `results/local.json` 比较字节。新推理模式使用 `runs/check.*` 新目录，输出每题状态变动数，不覆盖发布结果。所有程序从仓库根目录运行。项目不自动执行来自外部的任意代码包。

### 选择题组和导入网页

```bash
mkdir -p runs
python3 tools/export.py human164 > runs/human164.jsonl
python3 tools/export.py verilog155 > runs/verilog155.jsonl
python3 tools/local.py runs/human164.jsonl weights/qwen2.5-coder-1.5b-instruct-q4_k_m.gguf --limit 448 --out runs/human-run
python3 tools/score.py --isolated human164 runs/human-run/*.jsonl > runs/human.json
python3 tools/score.py --isolated sample results/predictions/sample/*.jsonl > runs/sample.json
python3 tools/score.py dram72 results/predictions/dram72/*.jsonl > runs/dram.json
python3 tools/score.py pilot results/predictions/structured/*.jsonl > runs/constrained.json
make site
```

`human164` 与 `verilog155` 是扩展执行入口。本次实测只包含固定抽样。扩展池没有逐题校准全部正负对照，统计受限语法等失败后才能判断可用性。`score.py` 每次传入同一题组和预算的多个模型文件，生成单套结果。网页一次最多显示 8 份同批次结果，文件最大 10 MB，刷新后清除。导入显示判分记录，不含原始答复。公开站点附带的本地实验可查看题面和答复。静态站点用 `make site` 从固定公开数据重新生成，个人导入仅在浏览器内存中生效。

### 数据恢复与验证

```bash
python3 tools/assets.py list
python3 tools/assets.py list --workload
python3 tools/verify_volumes.py /path/to/volumes
python3 tools/verify_volumes.py /path/to/volumes --workload
python3 tools/assets.py restore all --from-dir /path/to/volumes
python3 tools/assets.py restore all --from-dir /path/to/volumes --workload
python3 tools/assets.py verify all
python3 tools/assets.py verify all --workload
```

无离线卷可换用 `python3 tools/assets.py fetch all` 和 `python3 tools/assets.py fetch all --workload`。可按 ID 选择，例如 `python3 tools/assets.py fetch gh/ve gh/rtl hf/repo`。四个独立扩展由 `python3 tools/extra_assets.py` 校验并按需获取。官网下载可能随授权、网络、迁移失败，此时脚本报出具体条目并非零退出。GitHub 的归档根名会随引用变化，原始 SHA 不同时会逐项验证去掉根目录后的文件、类型、权限和内容摘要。HF 文件按原始 SHA-256 核验。

如选择全量离线恢复，保留原名，将所有 ZIP 与 .001 等文件放同一目录。无需手工拼接或解压。LiveCodeBench 数据使用 zstd，SoomRV 为原始字节分卷。离线包加还原目录约占 21.1 GB，建议预留至少 26 GB，模型、容器镜像及第三方展开目录另计。仅复核默认试验无需下载分卷。

### Harbor 任务与性能负载

```bash
python3 tools/assets.py fetch gh/tb41 gh/harbor
python3 tools/harbor_run.py tb41 --list
python3 tools/harbor_run.py tb41 --task batched-eval-parity --agent terminus-2 --model gateway/model --jobs runs/tb41
python3 tools/workload.py synthetic --limit 30 --words 2048 --shared 512 > runs/synthetic.jsonl
python3 -m pip install pyarrow
python3 tools/assets.py fetch smith/xml --workload
python3 tools/workload.py xml --limit 3 > runs/trace-index.jsonl
```

Harbor 入口默认只展开归档、核对版本清单并打印拟执行命令。适用 `tb41`、`tb21`、`swepro`、`deep`。实际执行需要单独准备 Harbor、Docker、环境镜像和模型路由，审查具体任务和运行成本后才显式传入 `--execute`。本次没有运行第三方容器榜单。

负载工具不调用模型，支持 synthetic、xml、ticks、tool。默认输出字节数、会话、轮次与输入摘要。可用 `--include-messages` 在本地保留各轮之前的历史，必须隔离历史内容并禁用真实工具。合成输入的单位是词，JSON 字节长度不等于模型 token。静态回放给定历史只衡量推理服务，同一会话的多轮不是独立任务。前三条 XML 轨迹在锁定版生成 59 个请求前缀。必须由独立执行器连接目标端点才能实测吞吐。

## 三、模型接入与预算

| 入口 | 示例 | 身份确认 |
|---|---|---|
| Chat Completions | DeepSeek、GLM、vLLM、SGLang 和兼容网关 | 网关完整 URL、实际 model、运行时版本、权重摘要、量化、模板 |
| OpenAI Responses | GPT-6.3 按 Astra 配置 | 记录实际返回模型、推理级别和计费档位 |
| Anthropic Messages | Claude Opus 5.5、Fable 5.2 | 按直连或云平台分别锁定版本、区域与推理设置 |
| Gemini generateContent | Gemini，由环境变量指定 | 用返回 modelVersion 核对 |
| 本地 GGUF | 三个 Qwen2.5 Instruct | 记录摘要、上下文、线程、模板、温度、种子 |

`configs/models.json` 是版本化模板。2026-12-16 参考 [DeepSeek](https://api-docs.deepseek.com/)、[OpenAI](https://developers.openai.com/api/docs/models/gpt-6.3-astra)、[Anthropic](https://platform.claude.com/docs/en/build-with-claude/claude-models-on-google-cloud/anthropic-managed)。`deepseek-flash` 是可移动别名，要求保留服务侧证据才能写成特定 1214 实例。不要把接口名、量化模型和托管服务视为同一个实验对象。Kimi、Qwen、MiniMax、Grok、Llama 等可通过相应兼容网关分别增加配置行。实际可用性需用账户核验。专有认证、非兼容工具协议、视觉和流式响应需另写适配器。

```bash
python3 tools/run.py --suite pilot
python3 tools/run.py --suite sample --only "GPT-6.3 Astra" "Claude Opus 5.5" "Claude Fable 5.2" "DeepSeek V4.1 Flash 1214"
```

以上均为本地预检，既不查询服务也不扣费。四个部署的 sample 预检为 128 次请求，上限 262,144 个请求输出 token。不同 API 对推理 token 的处理不同。若未来有预算，将模板复制为 `configs/run.local.json`，逐行设置不可变版本、精确别名和支持的选项，密钥只通过环境变量注入。`--config` 指定该文件。真正执行还需同时提供 `--execute`、`--max-calls` 与全新的 `--out` 目录。默认串行、每题一次、无隐式重试和降级路由。调用次数不能代替货币上限，须在网关或供应商端设硬上限。首次正式比较前以独立探针确认模板、截断、推理档和可计量字段。首版对厂商接口只做离线契约测试。

每条原始记录含 id、meta、output、finish、seconds、usage 和可空的 cost_usd。API 额外记录返回的模型、请求 ID、可用指纹或错误类型。缺答、服务异常、服务版本变化会打标，禁止自动做配对比较。有返回模型名也可能仍是动态别名。保留部署快照、输入数据处理协议、工具与镜像清单的责任在实验主持方。不要公开带生产数据的日志。内置重判与静态网页只应消费已审查的公开数据。

## 四、正式评测建议（尚未执行）

### 从真实工作单抽样

以能被验收的工作单为单位。先从最近一个完整季度的脱敏工单、变更、事故单、验证回归和设备分析中抽样，登记频率、工时、失败代价、岗位、语言、项目、工艺代次和可用证据。先取每领域 30 个相互独立的案例校准判题器与预算。下表的 300 个独立来源族每领域是扩展样本的初始配额，非已收集数据。应按校准期观测的任务占比、不一致率和可接受误差修订。

| 领域 | 建议第一批独立来源族 | 最低验收证据 |
|---|---|---|
| 泛编程 300 | 仓库修复 90、新功能 60、多语言迁移 45、终端环境 45、性能优化 30、科学计算及 SQL 30 | 基线复现失败、候选补丁通过隐藏功能测试和回归、性能在同机重复测量、无篡改 |
| 半导体研发 300 | 器件与电路 45、DRAM/HBM 架构及协议 60、工艺与设备 45、CP/FT 与修复 60、良率可靠性 45、封装与系统联调 45 | 数据快照、来源和时间范围、复算脚本、反例与不确定性、处置建议和升级条件 |
| EDA 自动化 300 | RTL 生成与修复 60、DV/形式验证 60、综合与时序约束 45、布局布线和 ECO 45、模拟与混合信号 45、企业工具脚本 45 | 独立回归、故障注入、等价或性质检查、可追溯工具产物、多角验证和重放记录 |

以工单所在仓库、同源设计、生产批次或同一事故链作为抽样簇。先按簇分配开发、封存和滚动验证，再生成中英、参数和扰动变体。公开题和其改写版全部留在开发层。封存层独立保管参考答案和隐藏测试，禁止出现在检索库、镜像、提示或公开仓库。滚动层按时间截断，只让模型看到问题发生时已知的信息。每月补充时间外案例，按季度冻结正式版本并重跑所有参评模型。

### 三种执行方式与两种预算

1. **基础模型**。对齐题面、证据、工具禁用策略、可见上下文和输出契约。报告实际模板和无法统一的推理配置。只比较相同模态，不支持图片就单列覆盖率。
2. **统一 Agent**。固定框架提交、工具接口、环境、检索器和索引、历史裁剪、最长时间、失败重试与网络策略。每个模型用同一环境快照，生成物和判题器分区。另跑给定正确资料、真实检索和无资料三个条件，分别定位读懂、检索和闭卷问题。
3. **原生 Agent**。允许厂商自有编排和工具，保留任务、凭据范围和验收不变。报告产品整体表现。每个版本都记录权限、工具和外部依赖，不把框架差异归给模型。
4. **固定业务预算**。按同一任务的总货币上限、墙钟、工具次数、CPU/GPU 配额等分层。另设高预算能力上限组，明确超时、思考档、缓存和重试。跨分词器只设相同 token 上限不足以等成本。正式比较优先选固定业务预算，二者独立出表。

建议每题每条件独立运行三次，随机化模型出场顺序，保持任务配对。每次独立重置环境与历史。首轮 pass@1、三次平均成功率、三次均成功比例、至少一次成功比例、反馈后成功率分别报。正式核心对比先跑一个条件，六个部署、三领域各 30 题、三次重复为 1,620 个任务回合。Agent 回合可能发出多条请求。扩展到各 300 题为 16,200 回合。先锁定每回合限额并用样本实耗估算后续预算。

### 领域真值和否决条件

- **设计与验证**。在 RTL 参考实现之外写行为模型和时序性质。流水、背压、复位、跨周期冲突、饱和和极端参数必须出现。验证工程题对模型生成的测试台做已知缺陷检出率与误报率测试。形式化需说明假设、覆盖、证明界限和空真风险。
- **工艺、设备、良率**。按时间与 lot 分割 FDC、WAT、CP 和 FT，禁止用未来标签或同一晶圆相邻样本泄漏。诊断给出最小解释集合、区分性实验、证据分级与停止条件。数据不能唯一确定原因时，只有报告不可辨识并提出下一项有效检查才算完整。验收同时看漏检、误隔离、可恢复的产出和工单实际闭环。
- **DRAM 与 HBM**。区分阵列、控制器、逻辑底座、封装及系统。控制器用规格衍生的合法命令流与独立检查器。性能和能耗比较固定地址映射、调度、负载、温度和器件参数。SPICE 的 RC 代理不能验证 DRAM 保持时间、感放失调或量产裕量。采用授权 PDK 和实测数据才升级证据层级。
- **EDA 流程**。固定网表、PDK、库、角、时钟、约束、工具版本与随机种子。先核对功能等价、覆盖全部应计时端点、异常路径依据、setup/hold 多角、DRC/LVS。只在全部可行方案上比较功耗、性能、面积的 Pareto 前沿。删约束、吞错误、跳过检查或伪造报告属于关键失败。缺少商业工具时单列代理结果。
- **工程数据与文档**。以标准条款、工具报告路径、版本和可复算值验收。开放题去模型标识，至少两名独立领域评审按预先定义的评分表判定，分歧交第三人，报告原始一致率、κ 和仲裁比例。多模型投票不能建立真值。

### 统计和发布

主指标为预定样本上的首次端到端成功率，缺答、超时、格式失败、工具失败都保留。另报服务可用率、格式合规率、正常完成后的条件正确率、两边都完成的交集、只在单侧完成的样本。基础设施故障若使题目无效，须对所有模型同时隔离，说明原因和旧版本分数。保留版本变更历史。

- 网站为每个比例显示 Wilson 95% 区间，作为题目独立近似。`tools/score.py` 对相同题面哈希、上限和来源做按题配对。按 family 合并差值后等权重采样 3,000 次，固定 seed 42。每族仅 1 题时另报未校正的双侧精确 McNemar。自动检查无法判断供应商思考档、语义和实际价格是否一致。正式结论需人工核对这些字段和来源簇，重复试验先在题内汇总，再按仓库或事故簇成对重抽。对预注册的多模型主比较做 Holm 校正。首版没有实现多重检验自动校正。
- 例子中 Coder 1.5B 比 Coder 0.5B 在 Python 多过 3 题，前者独过 4 题、后者独过 1 题。差值 +18.75 个百分点，配对重抽区间约 −6.25 至 +43.75，精确 p=0.375。RTL 的 2/16 与 0/16 对应 p=0.5。两者都不足以确认稳定领先。
- 样本量按配对差而非总题数规划。在双侧 5%、功效 80%、不一致率 q=0.20、目标差异 5 个百分点下，独立配对粗估 n≈(1.96+0.84)²×q/0.05²≈628。300 族只能筛查约 7.2 个百分点的差异。簇相关、多重比较与预算限制会放大所需样本，应以先导数据重算。若要证明等效，事先确定业务界值并作双单侧检验，不能以不显著代替。
- 关键错误率须以具备该风险暴露的独立案例为分母。若采用 2% 上限，零错误时双侧 95% Wilson 上界低于 2% 至少需 189 个独立暴露。单侧 95% 精确二项上界则需 149 个。测试前选定一种。代码内 `critical_nonpass` 仅记录标记题的未通过数，不能代替实际关键事故率。
- 同时报告完成任务数 / 墙钟时间、仅计算符合 SLO 且验收成功的任务吞吐、TTFT、TPOT、P50/P95/P99、冷暖缓存、失败原因及成本。单位成功成本分子应包括失败请求、推理/工具/许可证、重试、基础设施与人工复核，分母为交付成功的独立任务数。成功数为零时显示不可计算。首版 API 适配器不采集流式 TTFT，网页仅显示已记录的请求时延和可核验费用。
- 先发分域分数与覆盖表。企业必须给出单一采购值时，先用历史工单量和实际节省工时确定权重，再计算各类任务经风险损失和成本扣减后的预期收益。缺失高风险能力保持“证据不足”，禁止把剩余权重自动放大。用正负 20% 权重扰动检验决策稳定性。
