# DRAM Bench

**泛编程 · 半导体研发 · EDA 自动化**　｜　v0.2.0　｜　2026-12-16

公开题面、可重放的模型首答和独立判分。模型对比按任务和协议分开，不计算跨难度的总分。

[**v0.2 结果与审查**](docs/v2.zh.md) · [**安装与复现**](docs/reproduce-v2.zh.md) · [首答](results/v2/answers) · [逐项分数](results/v2/max.json) · [公开题面](data/v2/questions) · [源文件锁](data/v2/sources.json) · [离线网页](web/index.html)

## GPT-6.3 Astra Max 首轮实测

9 个独立对话会话，10 批输入，699 条首次回答。配置为 gpt-6.3-astra 和 max。服务端版本与逐题用量不可独立验证。本次没有发起付费 API 调用。题面批内共享上下文，仅允许读题和写首答，机械判分，未把工具反馈交给被测会话。

| 领域 | 项目 | 通过 |
|---|---|---:|
| 泛编程 | 5 个 Python 项目的已定位仓库修复 | 11/14 |
| 泛编程 | HumanEval 抽样 | 16/16 |
| 半导体 | DRAM-ProBench 公开开发题 | 71/72 |
| 半导体 | 3,899 道原创定量题中每组抽 20 题 | 320/320 |
| 半导体 | SECOM 制程数据 SQL | 8/8 |
| EDA | RTLLM 可执行子集 | 37/39 |
| EDA | VerilogEval V2 抽样 | 15/16 |
| EDA | KLayout 与 ngspice 短脚本 | 158/158 |
| EDA | SKY130 反相器尺寸选择 | 8/8 |
| 校准 | Pilot 三领域严格 JSON | 48/48 |

半导体题来自 45 个参数化模板。EDA 脚本来自 20 个题型，不能外推到商业 PyAether 工程。DRAM 唯一未过项的操作顺序正确，原判题器对未明示的 JSON 层级敏感。7 个失败项详见[判分复核](docs/v2.zh.md)。公开资料与合成任务适合方法校准，企业决策还要独立封存工程题。

SWE-bench-Live 与 SWE-rebench-leaderboard 的数据、上游脚本、14 个仓库快照及 SKY130 器件库共 63 个锁定文件。上游快照约 453 MB，按源许可与版本获取。repair14 只测带位置提示的补丁能力。官方任务镜像、无提示自主修复和维护者验收不在本轮成绩内。

在无凭据的一次性 Debian 13 环境安装系统依赖后运行以下命令。详细前置条件和不依赖 Docker 的运行方式见[复现指南](docs/reproduce-v2.zh.md)。

```bash
python3 tools/external.py fetch
bash containers/bootstrap.sh core
python3 tools/verify_v2.py
```

仅查看结果无需安装依赖，直接打开 web/index.html。离线审计可用 python3 tools/freeze.py。已交付的执行适配及未验证的外部组件逐项见[外部适配状态](docs/reproduce-v2.zh.md#外部适配状态)。

## 首版本地量化模型对照

[首版协议](docs/protocol.zh.md) · [数据集逐项审查](docs/datasets.zh.md) · [本地数据](results/local.json) · [材料来源与许可](NOTICE.md)

下表均为 CPU 上 Q4_K_M Instruct 权重，显示首次通过数。通过条件依次为 Python 单元测试、严格 JSON 专业题判分和 SystemVerilog 仿真。没有汇总排名。

| 模型 | HumanEval 抽测 | DRAM-ProBench 公开开发题 | VerilogEval V2 抽测 | Pilot 无解码约束 | 同题约束解码 |
|---|---:|---:|---:|---:|---:|
| Qwen2.5 0.5B | 9/16 | 12/72 | 0/16 | 0/48 | 4/48 |
| Qwen2.5 Coder 0.5B | 9/16 | 5/72 | 0/16 | 0/48 | 7/48 |
| Qwen2.5 Coder 1.5B | 12/16 | 20/72 | 2/16 | 0/48 | 10/48 |

共 152 个不同题面。每个模型有 200 条主实验记录，其中 48 道 Pilot 以两种解码方式各做一次。共 [600 条原始记录](results/predictions)，均保留在分母内。任务和判题条件与上游正式榜单有差异。禁止从这三个量化小模型外推其他模型的表现。

另有 [刷新控制器修复](results/repair.json) 一个固定案例，三个模型各两次选择。16 种补丁都能综合，4 种通过公开测试，仅 1 种再通过全部 40 种附加状态转移。三个模型都未完成修复。该实验与主实验分开。

## 首版本地实验的三种使用方式

**看结果**　克隆后直接打开 `web/index.html`，或在仓库执行以下命令后访问 <http://127.0.0.1:8080>。网页完全静态，切换对比组、点击柱形查题、筛失败、导出 CSV 或导入新的评分 JSON。浏览器不向模型发请求。

```bash
python3 -m http.server 8080 --bind 127.0.0.1 --directory web
```

**复核结果**　在一次性、无凭据、断网的 Linux 工作机中使用 Python 3.12、libseccomp2、Icarus Verilog、Yosys、ngspice。可先在构建镜像时安装依赖。`--isolated` 是运行者声明，不负责创建虚拟机。

```bash
make verify
bash tools/reproduce.sh --isolated
```

复核不需要权重或 API。脚本重新运行单测、正负对照、参考测试台、补丁矩阵，重算 600 条结果并逐字节比较。不同工具版本可能造成差异，详见[环境和限制](docs/protocol.zh.md)。

**重新推理**　在联网准备阶段运行下面前两行，之后离线运行最后一行。权重约 2 GB，使用固定版本与 SHA-256。目录中只放这三份目标 GGUF。每次另建本地结果目录。

```bash
python3 -m pip install -r requirements-local.txt
python3 tools/weights.py
bash tools/reproduce.sh --isolated --infer
```

## 数据和评测脚本

```bash
python3 tools/assets.py list
python3 tools/assets.py fetch gh/tb41 gh/swepro hf/swepro
python3 tools/assets.py fetch all
python3 tools/assets.py verify all
python3 tools/assets.py fetch all --workload
python3 tools/extra_assets.py
```

基础部分锁定 72 个来源、267 个文件。SWE-smith 运行负载另外锁定 24 个文件。另有 4 个扩展包。仓库内含可直接复核的核心题目和允许随包分发的快照。其余由脚本从上游按版本获取。按需下载，先核对各项目许可和运行环境。若持有离线分卷，将其原样放进同一个目录即可还原。

```bash
python3 tools/assets.py restore all --from-dir /path/to/volumes
python3 tools/assets.py restore all --workload --from-dir /path/to/volumes
python3 tools/assets.py verify all
python3 tools/assets.py verify all --workload
```

## 接入其他模型

```bash
python3 tools/run.py
python3 tools/run.py --suite sample --only "GPT-6.3 Astra" "Claude Opus 5.5" "Claude Fable 5.2" "DeepSeek V4.1 Flash 1214"
python3 tools/score.py pilot results/predictions/pilot/*.jsonl > report.json
```

前两行只进行本地预检，最后一行生成网页可导入文件。`configs/models.json` 覆盖四类协议，支持增加任意数量的模型配置。远端适配器通过离线响应样本验证。对话盲测记录与 API 协议分开。新执行需要真实部署、明确的调用限额与显式运行参数。详见[操作手册](docs/protocol.zh.md)。

## 首版归档范围

- 自带统一评分的题组为 `pilot`、`dram72`、`sample`、`human164`、`verilog155`。后三组含生成代码，应在隔离工作机运行。抽测与完整候选集重叠，不能累加。
- Terminal-Bench 4.1 / 2.1、SWE-bench Pro v2、DeepSWE 提供 Harbor 目录核验与任务选择入口。其余外部项目保留原生脚本或数据，接入程度见清单。
- 不含未发布题库、商业 PDK、授权标准、生产流量或外部服务凭据。独立项目，与第三方榜单无隶属关系。原创建设部分为 MIT，各数据集沿用原条款。

[English quick start](docs/quickstart.md)
