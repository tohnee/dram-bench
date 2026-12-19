# 复现 DRAM Bench v0.9.0

本指南区分**检查已发布记录**、**重建输入与标签**、**原生仿真**和**新模型推理**。除单独列出的订阅测量，所有命令都不会向模型服务发送内容。请在仓库根目录启动，保留原有冻结结果，用新目录保存输出。

## 1　先做离线核对

Python 3.12 标准库即可，约几秒至几十秒。`verify9` 校验文件摘要、逐条目录、配置、可见答案、失误数、强对照和缺席状态，不声称重新训练模型或复跑原始传感器数据。

```bash
export PYTHONPATH=tools
export PYTHONDONTWRITEBYTECODE=1
mkdir -p runs/v9-reader
make verify9 test9 PYTHON=python3
python3 -m v9.checks demo
python3 -m v9.discrimination
python3 -m v9.discrimination --csv | diff - results/v9/case-loss.csv
python3 -m v9.checks export rtl
printf '["byte_masks"]\n' > runs/v9-reader/partial.json
printf '["row_crossing"]\n' > runs/v9-reader/complete.json
python3 -m v9.checks grade rtl runs/v9-reader/partial.json
python3 -m v9.checks grade rtl runs/v9-reader/complete.json
python3 -m v9.catalog | diff - data/v9/review.csv
```

- `rtl` 接受无重复测试名数组。只选 byte_masks 检出 3/4，不通过。只选 row_crossing 检出 4/4，成本 1，通过。此练习是已知故障集上的最小覆盖，不判断新 RTL 提交。
- `spec` 导出 30 个 ns/MHz 输入。提交以完整 ID 为键、最小周期数整数为值的 JSON 对象。提前判为不安全，过晚另计保守错误。
- `fv` 导出 10 条保留谓词的设计键、CSV 行号和赋值向量。配合同版本上游 CSV 的题干使用，不把参考解交给候选。提交完整 ID 到 0/1 数组的映射，按向量顺序返回。任一点错误使整条失败。禁止布尔值冒充整数。`demo` 可查看参考、恒通过和提前一拍的负对照。
- `python3 -m v9.stress prompt` 导出四 bank 契约。`python3 -m v9.stress grade plans.json` 接受按生成顺序排列的 24 个计划。每个计划为五个数组，依次表示 4 组局部行和 1 组共享列。

区分度程序分别标出未交付、观察到全对、全错、常数策略已能满分和同一提交内有差异。没有第二家前沿模型的配对结果时，跨模型区分度保留为空。

复审程序从 [历史原表](../data/v7/catalog.csv)取 102 项，合并[采集记录](../data/v9/sources.json)和[人工筛选依据](../data/v9/decisions.txt)。想重新访问来源时在新工作目录运行 `python -m v9.survey`，再用 `python -m v9.catalog --snapshot > runs/v9-reader/fresh.json`。先逐项审核网页变化，勿直接替换旧版来源证据。

## 2　重建真实数据和原生工具

使用干净工作树。首次下载与执行上游代码分开，阅览 [NOTICE](../NOTICE.md) 和[24 份锁定文件](../data/v9/assets.json)。本次使用 Darwin arm64、Python 3.12.1、Icarus Verilog 13、CMake 3.31.6、C++14/20 和 Bash。压缩包合计 1,245,053,626 字节，展开加编译约 7 GiB，另留临时空间。上游变更、镜像撤下和许可限制会影响未来重建。工具链版本会影响日志散列和计时。

### 2.1　只复算四项函数和追加实验

从空的 `vault/v9` 开始。轻量路径和 2.2 的完整路径二选一。两条路径均校验长度与 SHA-256，解包拒绝覆盖已有目录。若已有匹配环境直接运行 `make replay9`。不必重新发题。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
export PYTHONPATH=tools
python -m pip install requests==2.34.2 scipy==1.18.1
python -m v9.assets fetch --calibration-only
python -m v9.assets extract --calibration-only
make replay9 PYTHON=python
```

轻量路径只取 MCXplore、CMU Wafer 和 PHM 2016 数据镜像。控制器使用已冻结的模拟周期，重建轨迹特征与决策指标。制造任务重建训练、测试数据与标签，重新计算基线、首交有效预测、放宽预算诊断的结果和成簇区间。追加修复任务重新用 MILP 求解最优值。判断是否复现时比较最优目标，相同价值的行列组合可能不同。

### 2.2　从空目录完整回放

在一次性环境执行，机器应具备 C++ 编译器、Icarus 和对应标准库。完整依赖含本地小模型，见 [requirements-v9.txt](../requirements-v9.txt)。只跑原生仿真时不需要 llama-cpp-python，运行网表测试需安装 OpenRAM 所用的数值与机器学习依赖。网络阶段结束后再在无凭据环境运行已核验的上游工具。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
export PYTHONPATH=tools
export PYTHONDONTWRITEBYTECODE=1
python -m pip install -r requirements-v9.txt
python -m v9.assets fetch
python -m v9.assets verify
python -m v9.assets extract
python -m v9.assets build
python -m v9.latency --build
mkdir -p runs/v9-reader
for part in fv spec sram wafer_demo
do
  python -m v9.native "$part" > "runs/v9-reader/$part.json" || exit 1
  diff "results/v9/$part.json" "runs/v9-reader/$part.json" || exit 1
done
python -m v9.rtl > runs/v9-reader/rtl.json
python -m v9.controller > runs/v9-reader/controller.json
python -m v9.latency > runs/v9-reader/latency.json
for part in rtl controller latency
do
  diff "results/v9/$part.json" "runs/v9-reader/$part.json" || exit 1
done
make replay9 PYTHON=python
```

| 步骤 | 核查点 |
|---|---|
| [归档与编译](../tools/v9/assets.py) | 采用 Ramulator 2.0 固定提交，补 C++ 依赖模板语法并使用本地 yaml-cpp、spdlog、argparse。DRAMSpec 使用 Boost 头文件和 RapidJSON。第二个模拟二进制单独修改读回调，不能混用 |
| [RTL](../tools/v9/rtl.py) | 逐个核对分片与文件摘要，只在临时目录运行给定参考和故障实现。解出三个候选工程，仅计实际运行的 1.2-00044。成功须进程正常退出、有且仅有一次成功标志、无 FATAL |
| [断言、器件、网表、图像](../tools/v9/native.py) | CSV 固定散列，禁用有冲突的旁路子集。网表使用 netlist_only 模式。九个图像示例只做重复识别，不用目录里其余未核实图片作带标测试 |
| [控制器](../tools/v9/controller.py) | 两次重复要求读写请求数、周期与命中计数一致。上游轨迹 288 次仿真，合成解码 24 次仿真。单独的 [回调实验](../tools/v9/latency.py) 额外 84 次。初始窗口冲突后固定零基 48000 至 52095 |
| [制造](../tools/v9/fab.py) | 仅使用 CMU 的六个传感器通道，忽略 .ann、.box。CMP 逐晶圆和阶段分组，将 14 个传感器的均值与最大值加上阶段和记录数交给函数。ID 只用于分组和排序 |
| [实验统计](../tools/v9/statistics9.py) | 以候选减基线为差值，按晶圆或批次有放回重采样 2,000 次，种子 910730。取排序后零基 2.5% 和 97.5% 位置，单独标记超预算诊断 |

本次从锁定文件在第二个空目录重新解包编译，逐项比对 RTL、FVEval、DRAMSpec、OpenRAM、图像示例、首条原始轨迹的六策略及完整预测与区间。其余控制器原生结果来自初次逐配置双跑。完全独立的第三方重建仍有价值。

## 3　评一个新候选

脚本将输入送进有资源限制的 QuickJS 虚拟机。普通函数提交需额外安装 `quickjs==1.19.4`。macOS 使用系统沙箱，Linux 需要 bubblewrap。运行未审核的候选应使用无凭据、无外网的隔离主机。把 `prompt` 的输出给模型，只收一个声明为 `function solve(x){...}` 的纯函数。不给仓库、题库、标签或运行反馈。`grade` 默认读取本机准备好的数据。

```bash
python -m v9.pilot prompt controller
python -m v9.pilot grade controller candidate.js
python -m v9.stress prompt
python -m v9.stress grade-js repair.js
```

| 标识 | 输入与输出 | 评分单位 |
|---|---|---|
| `repair` | 2 bank，返回两组行与共享列 | 48 个输入。先验全部当前故障，再看可行、最优与权重回收 |
| `controller` | 9 条开发记录，查询特征与可用策略，返回一个整数索引 | 12 条去重评估、2 条合成解码、同一 12 条固定映射，各自计分。固定对照中不支持的映射回落到基线 0 |
| `etch` | 256 条带标开发样本，每批至多 8 个查询。返回等长风险数组 | 分数组的平均精度 AP、前 10% 复核预算召回 |
| `cmp` | 训练样本数与批量同上。返回去除率数组 | MAE 越小越好。另报 MSE 与上取整秩的绝对误差 P95 |
| `stress` | 4 bank，带可行起点、总预算和共享列 | 24 个输入。先看冻结的权重收益，再看可行率和三档最优率 |

校准阶段要求同源函数复跑输出一致。首轮执行中有任何批次返回不合格或不稳定时，整份交付不计为成功，保留异常状态。追加四 bank 试验每个输入各执行两次，独立记录无效和不稳定计划，均不得分。`python -m v9.diagnostic <本机原刻蚀回执>` 仅用于复核同一答卷的执行预算敏感性。首轮结束后才设的诊断条件不会覆盖原成绩。

### 3.1　复验原有订阅与小模型实验

[首次提交回执摘要和预测](../results/v9/pilot.json)、[追加计划](../results/v9/stress.json)与[本地模型选择](../results/v9/local.json)均可单独复算。原始订阅答卷留在仓库外。本机持有人可以将原始目录传给 `python -m v9.pilot release <目录>`，追加实验用 `python -m v9.stress release <追加回执文件>`。普通克隆者能重判公开预测，不能还原当时的远程生成过程。

显式测量入口为 `python -m v9.pilot measure-subscription <新建的仓库外目录>` 和 `python -m v9.stress measure-subscription <仓库外新文件>`。这两条命令会消耗订阅额度。仅在明确需要新实验、当前模型可用且订阅不额外收费时使用。沿用 v0.8 的准入和事件检查，无 API 付费回落。每个配置仅首交一次。不给未执行的提供方填零。

小模型换序实验独立使用 [固定权重](../tools/weights.py) 和 [本地推理入口](../tools/v6/infer.py)。准备相同的三份 GGUF，保持权重目录只含这三份。`python -m v9.pairs runs/v9-order-new` 将结果写到标准输出。每对 A/B 与 B/A 题只能合成一个观测。两次都答对才算稳健成功。选择同一位置会造成一次正确、一次错误。

### 3.2　保留下一轮输入

`python -m v9.holdout check <私有包> data/v9/reserve.json` 核对原保留包。创建新的批次时，先在仓库外创建仅评测负责人可访问的目录，再运行 `python -m v9.holdout create <新文件>`，保存标准输出为该批次的摘要。私有文件以 0600 权限写入，内容未另行加密。保密性依赖所在主机的存储和权限。模型只看 `stress prompt`，评分方执行 `python -m v9.holdout grade <私有包> <对应摘要> <候选函数>`。记录发放日期和作答者，评测后撤下该批次。

同一生成器更换随机参数只能隔离具体输入。检验对新失效机制的迁移能力，仍需独立设计者、全新机制、隔离工单和其他厂商的等预算提交。
