# DRAM Bench

**泛编程 · 半导体研发 · EDA 自动化**　｜　v0.1.0　｜　2026-12-16

用同一批任务对比模型，保留能复查的题目、原始回答、执行结果和分母。首版是公开开发集与本地试验。适合检查模型接入、定位失败、验证评测方法。生产决策还需要独立封存的企业任务。

[评测设计与复现](docs/protocol.zh.md) · [评测集逐项审查](docs/datasets.zh.md) · [本地数据](results/local.json) · [可离线打开的完整网页](web/index.html) · [材料来源与许可](NOTICE.md)

## 实测摘要

下表均为 CPU 上 Q4_K_M Instruct 权重，显示首次通过数。通过条件依次为 Python 单元测试、严格 JSON 专业题判分和 SystemVerilog 仿真。没有汇总排名。

| 模型 | HumanEval 抽测 | DRAM-ProBench 公开开发题 | VerilogEval V2 抽测 | Pilot 无解码约束 | 同题约束解码 |
|---|---:|---:|---:|---:|---:|
| Qwen2.5 0.5B | 9/16 | 12/72 | 0/16 | 0/48 | 4/48 |
| Qwen2.5 Coder 0.5B | 9/16 | 5/72 | 0/16 | 0/48 | 7/48 |
| Qwen2.5 Coder 1.5B | 12/16 | 20/72 | 2/16 | 0/48 | 10/48 |

共 152 个不同题面。每个模型有 200 条主实验记录，其中 48 道 Pilot 以两种解码方式各做一次。共 [600 条原始记录](results/predictions)，均保留在分母内。任务和判题条件与上游正式榜单有差异。禁止从这三个量化小模型外推其他模型的表现。

另有 [刷新控制器修复](results/repair.json) 一个固定案例，三个模型各两次选择。16 种补丁都能综合，4 种通过公开测试，仅 1 种再通过全部 40 种附加状态转移。三个模型都未完成修复。该实验与主实验分开。

## 三种使用方式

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

前两行只进行本地预检，最后一行生成网页可导入文件。`configs/models.json` 覆盖四类协议，支持增加任意数量的模型配置。首版远端适配器已用离线响应样本验证，尚无线上模型成绩。新执行需要真实部署、明确的调用限额与显式运行参数。详见[操作手册](docs/protocol.zh.md)。

## 版本边界

- 自带统一评分的题组为 `pilot`、`dram72`、`sample`、`human164`、`verilog155`。后三组含生成代码，应在隔离工作机运行。抽测与完整候选集重叠，不能累加。
- Terminal-Bench 4.1 / 2.1、SWE-bench Pro v2、DeepSWE 提供 Harbor 目录核验与任务选择入口。其余外部项目保留原生脚本或数据，接入程度见清单。
- 不含未发布题库、商业 PDK、授权标准、生产流量或外部服务凭据。独立项目，与第三方榜单无隶属关系。原创建设部分为 MIT，各数据集沿用原条款。

[English quick start](docs/quickstart.md)
