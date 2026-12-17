# SiliconBench v1.0 对 DRAM 选型的证据边界

**纳入独立的 RTL / EDA 工程参照组。JEDEC 协议、器件工艺和制造决策分母各增加 0 题。** 公开答案与验证器均可见，本组适合校准工具、比较可复现性和发现能力短板。企业选型还需要隔离的未公开样本。本文没有调用模型，也没有重算历史榜单。

审核对象为 [HKUST 的固定提交](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05)，以该版本的题面、任务配置、原生测试脚本与参考文件为准。[逐题审计数据](../results/v5/silicon.json) 区分静态盘点、正反对照和未运行任务。[本地适配器](../tools/v5/silicon.py) 可独立运行。

## 验证器实测

本次对 30 个代码仓库中的 94 题全部核对来源树、题面散列、阶段、允许修改的文件、参考文件、判题器及种子。88 题允许修改多个文件，但原始题面已给出允许修改的文件清单。这不足以证明模型能在没有定位提示的整个仓库里搜索缺陷。

执行集包含 14 个仓库的 34 题。选择方法为取判题主脚本中没有出现 OpenROAD 字样的全部 31 题，再并入下文 4 个 DRAM / DDR 命中项，去掉交集 1 题。这个标准有意偏向前端，也补查了与 DRAM 最接近的物理流程。不能把子集通过率外推到 94 题，更不能把参考解结果当成模型得分。

| 上游阶段 | 全量题目 | 本地尝试 | 正反对照成立 | 尚未运行 |
|---|---:|---:|---:|---:|
| RTL 仿真 | 9 | 9 | 9 | 0 |
| 综合与门级 | 4 | 4 | 4 | 0 |
| STA / CDC | 66 | 20 | 20 | 46 |
| 宏单元及物理流程 | 15 | 1 | 1 | 14 |
| 总计 | 94 | 34 | 34 | 60 |

34 道题的参考解通过了全部 68 个规定种子。34 份起始工程均在首个种子被拒绝，33 题因仿真或行为检查失败，1 题因综合检查失败。计数单位为任务，68 个参考种子和 34 个起始种子不能拆成 102 道题。未运行的 60 题仅完成静态审核。

判为 `paired` 需要同时满足以下条件。

1. 从上游公开工程原样起跑，原生判题器在行为检查中观察到失败，或像 `case_20006` 那样在起始 RTL 的零宽选择上产生明确的综合诊断。仿真 testbench 内部的周期看门狗属于行为检查。宿主超时、缺工具、日志不完整和资源耗尽不能充当有效负对照。
2. 重新复制工程，只用原题允许编辑的路径覆盖参考解。运行原版 `tests/test.sh`，原生策略过滤和各题判分条件保持原样。两个规定种子都通过，逐份核对文件名、种子数据、题号、判决及原生总分。
3. 上游配置中 73 题使用 101 和 202，21 题使用 1 和 2。本地 34 题分别为 32 题和 2 题。上游失败即停的题目如实保留实际执行种子。种子是同一题的重复检查，不能作为独立工程样本。原始日志保留在本机，公开散列用于绑定此次证据。临时路径可能变化，重放时比较题号、种子、阶段与判决。

即使正反对照都成立，也只证明该环境能区分给定起题和参考解。尚未对全部可接受替代实现、错误修复变体、测试覆盖盲区和潜在判题规避进行系统验证。若进入模型选型，应冻结工具链与交互预算，按代码仓库聚类做配对分析，分开报告基础设施失败，并让独立工程人员复核失败原因。

## DRAM 相关性逐项复核

对 94 题的标题与指令执行不区分大小写的标识符边界筛查，允许下划线分隔，排除 `addr` 等误命中。词表包含 DRAM、SDRAM、DDR、LPDDR、GDDR、HBM、JEDEC 和若干关键时序参数。再对照命中上下文、实际工程对象和检查项目。关键词未命中本身不能证明完全无关。本次未发现要求生成或检验 JEDEC 命令时序、刷新义务或 DRAM 状态机的直接任务。

| 题号 | 命中来自哪里 | 原生正反对照实际覆盖 | 不能推断 |
|---|---|---|---|
| [0033](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05/tasks/case_0033) | 构建列表中的 DRAM 地址散列源文件 | manycore 接口停顿、取消、全局布局、面积和布局寄生下的建立与保持时间 | 完整布线、DRAM 阵列布局或硅后时序 |
| [20020](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05/tasks/case_20020) | 可缓存 DRAM 地址区间 | AXI4 末级缓存、WRAP、SRAM 宏、三个工艺角的 STA | DDR 命令调度、存储单元保持与刷新 |
| [21021](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05/tasks/case_21021) | 外存包缓冲 | AXI 写提交可见性、排空与软清空、双仿真器及门级检查 | JEDEC 写恢复时序、PHY 或 DRAM 器件模型 |
| [24016](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05/tasks/case_24016) | 校准完成信号的时序例外 | 三时钟域数据转移、复位与 Nangate45 静态时序 | 实际 DDR 训练算法、眼图和板级裕量 |

阶段名也会误导。第 3 阶段的 `case_21021` 以功能、综合和门级检查为主。第 4 阶段的 `case_0033` 调用 OpenROAD 全局布局及布局寄生估计，未跑完整布线。IHP SG13G2 硬 SRAM、Nangate45 逻辑库、片上 SECDED 题可作为专项工程参照。它们没有提供 DRAM 单元阵列、商业 DRAM PDK、WAT / CP / FT 关联数据或量产放行依据。

## 复现与来源管理

在项目根目录使用 Debian 13 amd64、Python 3.11+、bubblewrap、libseccomp、GNU make、g++、Perl、curl、tar、unzip 及 dpkg-deb。先按仓库 V3 步骤准备固定输入与隔离依赖。已完成准备的环境可从下方第四行开始。工具包只下载到本地缓存。

```bash
python3 -m pip install -r containers/v3-host.txt
python3 tools/probench.py fetch trial
bash containers/v3-bootstrap.sh
export PYTHONPATH="$PWD/tools"
python3 -m v5.silicon catalog
python3 -m v5.silicon install
python3 -m v5.silicon run --reviewed --out vault/v5/si/replay.json
python3 -m unittest discover -s tests -p test_silicon_v5.py
```

`run` 默认只重放 9 道 RTL 题。可用 `--case case_21021` 单独复查，或用 `--all` 尝试整个集合。运行命令仅汇总选中的任务。`report` 明确汇总本地已存日志，需要先确认这些记录来自同一版本及兼容环境。

- 原生判题器运行在 bubblewrap 和 seccomp 内。工作区、公开基线、测试和工具只读挂载，网络套接字禁用。每次从干净目录开始，不提供参考目录。只在参考对照中将规定的参考文件复制到候选目录。没有执行模型提交。
- 测试时使用 Icarus 13.0、OSS CAD Suite 2026-10-30 的 Yosys 与 Slang、OpenROAD 26Q2-1164-g08f67ee5ec、OpenSTA 3.1.0。常规 Verilator 取自固定散列的 5.38.0 wheel，其版本输出为 `rev UNKNOWN.REV`。为适配本机 g++ 和 Python 3，调整了编译配置并关闭预编译头。个别原生脚本如 `case_24009` 指向套件自带的 Verilator 5.053 开发版。这套本地复现不具备上游 Harbor 镜像逐字节等价性。
- 初测中较小的文件和地址空间上限导致编译器与综合器报错。显式的 `big_rtl` 配置允许每个进程至多 5 GiB 虚拟地址空间、单文件 128 MiB、临时目录 512 MiB，保留默认任务的原限制。重试仅用于工具自检，不得对某个被测模型单独放宽资源。
- [上游 README](https://github.com/hkust-zhiyao/SiliconBench/blob/00013f96c553e33902b1dfb569c1933facf8bf05/README.md) 要求沿用各源代码仓库的许可。76 题在其列出的标准路径有 LICENSE，另外 17 题有其他名称或位置的许可证，`case_23016` 的部分源码带 Apache 2.0 文件头。目录名和文件头不能替代逐项再分发审查。这里仅发布检查代码、散列、元数据及审阅结论，不打包第三方源码、答案、测试、工具与工艺文件。
