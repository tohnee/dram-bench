# 复现、封存与仲裁手册

从项目根目录运行，推荐 Linux x86_64、Python 3.12。先在独立检出中复现，生成器会更新 results/v6。同一份证据请保留原 Git 提交。校验清单可检测漂移，不能替代受信签名。

## 不下载额外题集的审计

```bash
python3 tools/verify6.py
python3 -m pip install cryptography==50.0.0
python3 -m unittest discover -s tests -p '*_v6.py'
export PYTHONPATH="$PWD/tools"
mkdir -p runs
python3 -m v6.link evidence runs/ddr-evidence
python3 -m v6.dashboard
```

首条命令使用标准库，从公开衍生分判和散列复核指标、证据门禁与平台回读，无法从摘要还原原始推理日志。维护者更新实测后用 `python3 tools/verify6.py --index` 重新生成清单，不能把这种操作当作旧版本验证。离线打开 [v6.html](../web/v6.html)。

## 原生环境

按[上版复现手册](reproduce-v5.zh.md)恢复 v3 工具、EvalForge、KLayout 与 bubblewrap。若尚未构建 Ramulator 2，在干净检出先运行 `bash tools/v5/build_ram.sh`。不要重复覆盖已有构建。原生回放使用只读挂载和受限进程。仅在一次性无凭据隔离环境评测不可信代码。

```bash
export PYTHONPATH="$PWD/tools"
export BENCH_EDA="$PWD/vault/v3/tools/usr"
export PATH="$BENCH_EDA/bin:$PATH"
python3 tools/verify6.py --native
DRAM_V5_NATIVE=1 python3 -m unittest discover -s tests
python3 -m v6.link dpb runs/dpb6
python3 -m v6.link ef runs/ef6.db
python3 -m v6.closure
PYTHONPATH=vault/deps /usr/bin/python3 tools/v6/recover.py
python3 -m v6.debug start runs/work
python3 -m v6.debug submit runs/work/history.sv runs/rounds.json 617
```

RTL 的题面要求在不改端口、mask=0 时修复 history 模块，输入为 1–4 条已接受历史，命令编码在源文件开头。只判 contract.json 的局部时序及合法时间平移和 bank 置换。考方单独保存日志和变换种子，最多 6 次提交。首次故障报告后只改候选 SV 并重复 submit。`python3 -m v6.debug` 是预置修复的工具自检。`python3 -m v6.ddr` 重算双向注错。时序和数据库脚本为可复现控制实验，已有模型提交接口见 [v3](reproduce-v3.zh.md)。

## 研发工单

```bash
mkdir -p vault/v6
python3 -m pip install --target vault/v6/rdlib migen==0.9.2 litex==2024.12 litex-boards==2023.12
python3 -m v6.rd fetch
python3 -m v6.rd
python3 -m v6.rd export 481 runs/checkout
python3 -m v6.rd grade 481 runs/checkout 1
python3 -m v6.rd next runs/checkout
python3 -m v6.rd grade 481 runs/checkout 2
```

fetch 检查 12 个 tarball SHA-256。第三条回放全部 6 个参考改动。从第四条开始，独立作答方只接收导出的目录。在首次 grade 前完成修复，next 仅在首次修复通过后发放追加需求，第二阶段在同一工作树继续。考方保留文件快照和日志。其他 5 个编号只有第一阶段。不要将考方仓库、编号、解决方案或上游链接交给模型。

## 非商业方法复现

仅在适用 [SmartMem 许可](https://creativecommons.org/licenses/by-nc/4.0/) 的环境执行以下流程。商业项目需另行确认授权。程序按锁定字节段读取 B 类和工单表，需支持 HTTP Range 的网络和支持稀疏文件的磁盘。不要上传 vault、weights、runs 或未脱敏日志。三个模型下载约 2 GB，推理只用本机 CPU。每次运行使用新 experiment 目录。

```bash
export PYTHONPATH="$PWD/tools"
python3 -m v6.field fetch
python3 -c 'from v6.field import cohort; print(cohort())'
python3 -m v6.seal exercise
python3 tools/weights.py
python3 -m pip install -t vault/v6/libs --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu --only-binary=:all: llama-cpp-python==0.3.38
python3 -m v6.trial
PYTHONPATH=vault/v6/libs python3 tools/v6/infer.py vault/v6/experiment
python3 -m v6.paired
```

[infer](../tools/v6/infer.py) 仅读取无标签输入及 GGUF。串行推理，输出每条的 token 数、A/B 选择与分差。评分重构样本并检查哈希、顺序和预算。CPU 内核和浮点舍入可能改变临界输出，复跑结果应单独留存。paired.json 的每条为分组、基线得分乘二、三模型各自的两次正确数和去偏得分乘二。不要用合成演示改写原始记录。

## 内网工作流

企业事件不得写进本仓库。下列命令中路径均为示例，原始票据、标准原文、真实身份、私钥和签名服务保留在企业受控域。专门的托管人管理密钥与外部承诺值。输入不能包含未获准的信号。普通数字也可能可识别，程序只检查格式，脱敏和授权必须另审。

1. **标准**。按[上版标准审查](../tools/v5/compliance.py)生成 local-review 计划和观测。必须使用授权原件散列与勘误审定、实际人员、完整适用矩阵和独立签名。v6.link evidence 仅重建公开 synthetic 样例，禁止直接改成正式计划。
2. **争议**。将[队列](../data/v6/disputes.json)的单个对象交设计、验证两人独立判断。外部预先固定三个不同 Ed25519 原始公钥的十六进制值，角色依次为 design、verification、chair。每条票据为 payload 和 signature，后者为对 `v6.seal.encode(payload)` 的签名十六进制。payload 包含 case_sha256、role、decision（A/B/exclude）、evidence_sha256、rationale。两票分歧才允许第三票，须附 reviews_sha256 绑定前两份完整票据数组。用 `python3 -m v6.seal review /secure/case.json /secure/votes.json "$DESIGN" "$DV" "$CHAIR"` 验签。签名可验证密钥持有者，身份、证据内容、利益冲突和资质需组织核验。不得以模型多数票定真值。
3. **封存**。在内网准备独立的 32 字节随机 AES 密钥文件，限属主读写。plan.json 顶层包含 scope=internal-review、cutoff（UTC 秒）、rights_sha256、protocol_sha256、events。事件须给出 origin（ticket / measurement / signed-rca / merged-patch）、artifact_sha256、groups（带类型的来源标识数组）、split（dev 或 test）、latest_input、as_of、resolved、critical 布尔值、observations 数值数组、truth（A 或 B）。协议另行定义两种行动、关键错误及信号含义。训练结案早于切点，测试决策不早于切点，要求 latest_input ≤ as_of < resolved。任何跨集合共享的批次、事故或项目族拒收。将同源标识完整录入是数据方责任。
4. **隔离**。执行 `python3 -m v6.seal freeze /secure/new-run /keys/raw32 /secure/plan.json`。用外部不可改日志保存输出承诺值。仅传递 prompts.json 与经批准的协议给隔离答题方。托管域保留 truth.enc、原始计划和密钥。预测为事件匿名 ID 到 A/B/abstain 的 JSON 对象。执行 `python3 -m v6.seal score /secure/new-run /keys/raw32 "$PIN" /secure/predictions.json`。校验承诺、认证加密、题目集合和缺答。拒答单列且不算正确，关键错误分母为关键事件总数。票据真实性、来源完整性和长期密钥管理依赖企业系统。当前不支持任意自由文本工单或自动生产动作。

[签名、泄漏、篡改和错误注入测试](../tests/test_accept_v6.py)只使用临时测试密钥。没有企业授权材料时保持未验收。
