# v0.7 复现与接入

所有命令从仓库根目录运行。[结果解读](review-v7.zh.md) · [提交说明](tasks-v7.zh.md) · [下载锁](../data/v7/sources.json) · [回放摘要](../results/v7/repeat.json)

## 1　离线检查

```bash
python3 tools/bench7.py verify
python3 tools/bench7.py compare results/v7/balanced
python3 tools/bench7.py export ddr > ddr-tasks.json
python3 tools/bench7.py grade ddr answers.json
```

离线页由 `PYTHONPATH=tools python3 -m v7.report` 从目录与已冻结的两次试验生成。verify 还会逐字核对离线页、附件编号和本轮 13 项的证据路径。

上述 verify 和 compare 仅用标准库，从结果重新计算配对成绩、最小驱动证明和时序诊断。verify 检查文件散列及多项一致性，不会下载或调用模型。原生工具、权重和大体量数据留在忽略目录，完整重放需准备下述依赖。对未包含源测量的文件，离线检查仅复核已存聚合，重新求取指标需执行 native。

## 2　准备本机

本次使用 Python 3.12、macOS arm64。已在当前工作区配置 .venv。可在新终端中执行以下步骤。

```bash
source tools/v7/local.sh
make test PYTHON=python
make verify PYTHON=python
make verify7 PYTHON=python
python tools/verify6.py
```

新机器可用下列命令准备 Python 环境和数据。工程师应在可丢弃、无密钥的构建环境中安装上游依赖。下载失败或散列变化时禁止把部分结果当作零分。

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements-v7.txt
source tools/v7/local.sh
python tools/bench7.py install
bash tools/v7/build-ram.sh
python -m v7.protocol
make replay7 PYTHON=python
```

外部工具还包括 git、curl、zstd、CMake、C++ 编译工具链、OpenSSL、Icarus Verilog 13.0、Verilator 5.38.0、ngspice 47、Yosys 0.72、[OpenSTA 3.2.0](https://github.com/parallaxsw/OpenSTA/tree/262b99ab371daa5ccbb8986aba4a2176a845455c)。OpenSTA 需要 Tcl、CUDD、Eigen、Bison、Flex、SWIG。原生二进制须由部署方提供或从源码构建。构建时三处相容调整分别为 Ramulator 模板调用显式标注、DRAMsim3 CPU 基类虚析构、DRAMSys 所用 DRAMPower 的布尔序列按值写出。除主归档和列出的文件外，CMake 的传递依赖没有全部做离线封存。其他平台的舍入与仿真语义须重新校准。

`install` 下载主锁中的资源、选中 CVDP 分片、ICLayout OpenRAM 输入、LiteDRAM 源码和 Micius 任务索引。Micius 仅按范围读取 32 MiB，核对前缀散列、题面及数组内容，不执行上游环境。v0.7 不分发这些依赖的完整镜像。原始附件导入使用 `python tools/bench7.py archive /path/to/Astra-6.3-Semiconductor-v2.html`，只读冻结散列对应的嵌入数据。

## 3　候选交付

```bash
PYTHON=python bash tools/v7/export-kit.sh runs/new-kit
python tools/bench7.py export dream
python tools/bench7.py grade dream predictions.json
python tools/bench7.py eco-session
python tools/bench7.py hwe 907 export runs/task-907
python tools/bench7.py hwe 907 grade submission.json
python tools/bench7.py lite export runs/task-controller
python tools/bench7.py lite extension runs/task-controller
python tools/bench7.py lite grade two-stage.json
```

只向候选提供题面目录。公开题号和生成种子已知，不能转作确认性留出集。正式评估应由外部主持人保存首次交付、按阶段发布任务并留存日志。eco-session 每行收一个 JSON，在同一进程返回测量记录，四次或成功时截止。提交来自受限的驱动与几何字段。固定工具负载和库反映参考校准环境。

**执行边界**　native 运行散列锁定的公开控制，HWE 仅提取上游测试台文本，未执行下载的 shell。候选 CVDP、HWE 或 LiteDRAM 源码只能走 [Linux 隔离执行器](../tools/box.py)。需要 bubblewrap、libseccomp 和仓库 v3/v6 所需依赖及 RD 的额外只读包。缺环境时直接拒绝启动，禁止回退到本机执行。当前 Mac 上已运行固定控制和结构化答案判分，未执行任意外来候选源码。真实面板还需隔离镜像、外部调用计量、只读证据和执行审计。

## 4　六家可比面板

```bash
python tools/bench7.py wires
python tools/bench7.py plan data/v7/plan.example.json > runs/public-plan.json
python tools/bench7.py score runs/public-plan.json "$FROZEN_SHA256" runs/observations.json
python tools/weights.py
python tools/bench7.py freeze runs/new-local
python tools/bench7.py infer runs/new-local
```

wires 仅使用内存中的样例验证请求和解码，未发出网络请求。示例配置是排程演练，六家公司为 OpenAI、Anthropic、Google、DeepSeek、智谱、月之暗面。实际部署需另存并冻结具体模型、实际快照、推理档位、区域、原生代理及价格表散列、固定代理与文档散列、联网范围、事件证据及簇 ID。禁止在计划中写入密钥。plan 的输出含计划及 sha256，另行保存散列用于 score。外部主持人或现有模型执行器负责调用、计量、验证快照与收集结果，score 做事后预算验收。没有自动购买、自动回退或代替提供商强制停费的能力。

observations.json 是以冻结 job ID 为键的受信评分记录，不接受将模型自评当验收。每条记录包含 snapshot、status（ok、failed、timeout、refusal、infra）、checks（依次为功能、非回归、强制约束、可复现、格式五个布尔值）、critical_error、seconds、cost（美元）、tokens、calls、evidence_sha256。任务 ID 绑定整轮材料、模型和代理配置。任何赛题、权限或配置变更均需重新导出计划。simulation 允许无文件演练。public 和 held-out 的非空记录需额外核对实物，传入 `--receipts "$RECEIPTS"`，每条增加 file，相对该受控目录定位 JSON。其文件字节须与 evidence_sha256 一致。文件含 job（任务 ID）、observation（去掉 file 和 evidence_sha256 后的逐次记录）与 raw_sha256。原始日志按 `<raw_sha256>.raw` 存在同目录，并逐一复算。由外部保管人核对日志来源、计量和裁判身份。文件一致性不足以证明服务商身份。held-out 的计划与回答须置于仓库外。漏答保留分母，基础设施异常单列，报告初次完整交付、三次都成功、各项风险、总支出和成功成本。缺少首轮计量或零成功时成本比留空。分领域、分代理轨配对，整簇翻转差值，全部比较作 Holm 校正。示例不开放自动排名。

小模型从权重文件按 A/B 条件取最大值，代码见 [infer.py](../tools/v6/infer.py)。当前 results/v7/pilot 是初版偏差对照，balanced 为当前诊断版。使用新的空目录复跑。共享任务、工程片段和参数源不代表独立家族。

## 5　受控导入

操作目录、密钥和输出必须位于仓库之外，权限收紧到受托人。以下均为离线命令。字段级可执行例见 [签名、工单和撤题测试](../tests/test_custody_v7.py) 及 [现场试验测试](../tests/test_panel_v7.py)。测试动态产生临时密钥，不能充任企业签名。JSON 散列均为 UTF-8、排序键、无额外空白、不转义中文、禁止非有限数。工件散列直接基于原始字节。

```bash
source tools/v7/local.sh
python -m v7.custody standard "$STD" "$PLAN_HASH" "$OWNER_PIN" "$REVIEW_PIN"
python -m v7.custody regrade "$REVIEWS" "$DESIGN_KEY" "$VERIFY_KEY" "$CHAIR_KEY"
python -m v7.custody freeze "$INBOX" "$EVENT_PLAN_HASH" "$KEYFILE" "$NEW_SEAL"
python -m v7.custody score "$SCORES" "$COMMITMENT" "$KEYFILE" "$NEW_SEAL" "$RETIRED_HASH"
python tools/bench7.py shadow "$FIELD_FILE"
```

- **标准**　沿用 [v5 矩阵与见证格式](../tools/v5/compliance.py)。计划类型 local-review，增加 rights、errata 的 file 与 sha256 对象，原子义务含 precondition、stimulus、observation、verdict。两个观察方分别保留 origin、version、run_id、三点原始 obs 和判决，核对每个工件。plan.json、observations.json 的文件字节用两把 Ed25519 密钥分别签署，外部提供公钥 DER 的 SHA-256。只返回声明范围结果，不计算标准全球覆盖率。
- **仲裁**　[六个争议](../data/v6/disputes.json)按 ID 关联 votes.json 和 predictions.json。设计与验证分别签署独立证据，分歧增加主席签名并绑定前两票。签名 payload 增加 file，相对受控目录解析。三把公钥传原始十六进制值。预测对象按模型和争议 ID 两级索引。未裁决和 exclude 不进分母。
- **工单**　INBOX/plan.json 含 scope=internal-review、cutoff、trained_through、rights、protocol、events。每事件包括 origin=ticket、step=CP 或 FT、ticket、closure、latest_input、as_of、resolved、split、critical、truth、observations、lineage、exposed。工件均为 file 和 sha256。时标统一为整数。设计、根因、批、晶圆、设备用 design、cause、lot、wafer、tool 五个脱敏键。仅可信的决策时点数值进入提示。训练与测试组交集、精确重复、逐元素接近、时间穿越、已曝光或缺结案均阻止导入。规则无法发现所有语义近重复，也无法验证未披露的模型训练截止日期。
- **封存与撤题**　KEYFILE 为 32 字节随机密钥文件，权限 0600，与输入输出分离。只发放 prompts.json，truth.enc 和终端输出的 commitment 分开保存。SCORES 下 retired.json 是需要停用的匿名 ID 数组，每轮在揭盲前固定其散列。answers.json 取 A 放行、B 隔离、abstain 转人工。缺答单列。不可用该程序授权真实放行。
- **现场**　FIELD_FILE 是包含 cutoff、previous（历史簇列表）、rows 的对象。每例四臂 rules、engineer、model、assisted，字段为 case、arm、group、operator、opened、closed、seconds、correct、critical_error、recurrence。失访保留记录并令 closed 为空值。系统核查时间、簇隔离、四臂缺失和同一操作人重复接触，报告成对成功差与工时差。随机化、人员资历分层、随访窗口与双盲审核由现场方案预先固定，当前没有企业样本。


## 6　检验离线成绩对未来工单的预测能力

```bash
python tools/bench7.py forecast "$FROZEN_PLAN" "$PLAN_SHA256" "$OBS" "$CUTOFF" --receipts "$RECEIPTS" > "$FORECAST"
python tools/bench7.py forward "$FORECAST" "$FORECAST_SHA256" "$FUTURE_ROWS"
```

预测只能从完成全部预定尝试的评分记录生成。先由受托人核验截止时间，登记 forecast 命令输出的 sha256 和时间戳，将文件与散列分处保管。预测使用每个领域、代理轨、厂家的首次完整交付率。按预先约定的时间窗，纳入截止后连续发生的未曝光新工单。前瞻数据和预测文件均存于仓库外。

FUTURE_ROWS 为 JSON 数组，每项使用 case、group、opened、closed、domain、track、model、config、correct、critical_error、recurrence。config 取计划中对应模型的配置散列，model 为厂商标识。同一事件的开单时刻、领域和簇一致。每个领域至少一例，每例六家两轨都要有记录。与既往题号、簇或时间相交的记录拒收。未获得结局时 closed 与三个布尔结果均填 null。完整成功要求正确、无严重误放且无复发。

输出按领域和代理轨分开。失访按全部失败和全部成功给出上下界。仅当两家区间严格分开时判定同向或反转，保留离线平局、现场平局和未知。若存在失访，平均绝对偏差留空。六家 15 对比较共享模型和事件，不能作为 15 次独立实验。该统计描述排序迁移和校准，不估因果效应。未来工单纳入完整性、配置执行一致性、结局真实性、外部时间戳仍须现场签审。没有企业数据时仅提供测试中的构造反例。
