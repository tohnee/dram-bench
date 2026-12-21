# DRAM Bench

## 当前版本 v0.22.0　·　2026-12-21

[130 页测试手册](docs/DRAM-Bench-Handbook-v0.22.zh.pdf) · [GDPx 芯片设计研究](docs/review-v22.zh.md) · [四层实操](docs/handbook.zh.md#s125) · [出卷与判分](tools/v22/README.md) · [复算结果](results/v22/summary.json) · [离线检索](web/handbook.html)

**GDPx by SemiAnalysis 已列入 L1 外部参照。** 官方提供[三道芯片样题与轨迹入口](https://gdpx.semianalysis.com/rollouts)。截至本版，未取得可独立复跑的 34 题环境、私测集和官方判分器。本库执行原版 0 题，原版成绩缺测。外部核算与本地判分分开，使用前请核对[上游条款](https://gdpx.semianalysis.com/terms)。

| 层 | 检验内容 | 本版可以复核的证据 |
|---|---|---|
| L1 通用芯片工程 | 设计验证、ECO、时序约束、电路测量 | GDPx 方法与分项核算单列。[公开工程对照](docs/review-v20.zh.md)另列。本地挑战 57 对 |
| L2 存储系统与控制器 | DDR5 激活、DDR5/HBM 时序链、队列 | 本地挑战 72 对，历史三家共同可评 71 对。[100 组发令](results/v21/first.csv)单列 |
| L3 DRAM 器件与测试 | 冗余修复、测量筛选、低电压和保持性 | 20 对合成挑战与历史器件测量分开。缺量产校准 |
| L4 产业现场验收 | 跨产品、批次与现场的风险和成本 | [四组对照](results/v19/field.json)待核。无公开生产分数 |

149 对公开挑战来自 v0.19，复判使用 v0.21 已保存的首答，三家共同可评 148 对。新 A/B 卷已按条件拆分。没有新增模型调用、跨层总分或生产授权。可在[来源表](docs/handbook-sources.csv)按 `layer22` 筛选本轮选用的 21 个来源。

```bash
source tools/v7/local.sh
make replay22
make gdpx22
```

Python 3.12 可离线执行。第二条复验已有记录与手册，第三条输出来源信息并核算一组虚构数据。正式外部记录不随包分发。

## 历史版本 v0.21.0　·　2026-12-20

[124 页操作手册](docs/DRAM-Bench-Handbook-v0.21.zh.pdf) · [评测报告](docs/review-v21.zh.md) · [逐题发令表](results/v21/first.csv) · [结果与待补清单](results/v21/summary.json) · [复验代码](tools/v21) · [离线检索](web/handbook.html)

**三家均已交齐长时限的 100 组最早发令整卷。Kimi 开放平台仍有 30 个专项包待补，企业现场验收待核。** 没有跨任务总榜，旧版结果可独立复算。

| 同题条件 | Astra 6.3 | DeepSeek V4.1 Flash | Kimi K3.1 Pro |
|---|---:|---:|---:|
| 最早发令，整卷 1,200 秒 | 91/100 | 89/100 | 91/100 |
| 最早发令，每 10 组 1,200 秒 | 91/100 | 90/100 | 89/100 |
| 理论挑战，每包 240 秒，共同可评 | 31/34 对 | 34/34 对 | 23/34 对 |
| 工程挑战，每包 240 秒，共同可评 | 108/114 对 | 76/114 对 | 36/114 对 |

只取三方都有有效答卷的 36 对工程题会出现三方满分。三家的共同失分集中在特定参考实现。发令测试不代表完整 JEDEC、上游官方模型成绩或产线良率。详见[第 119–124 页](docs/handbook.zh.md#s119)。

DeepSeek 旧批次逐项审查了 1,115 个生成请求和 1,339 条版本记录。441 次截断均命中输出上限。24 道配对复测正常交卷由 4 份增至 17 份，单列统计。两条原版验证器超时已另做波形复查。执行 `source tools/v7/local.sh` 和 `python -m v21 verify` 即可离线复算，不会调用付费模型。

## 历史版本 v0.20.0　·　2026-12-20

[118 页操作手册](docs/DRAM-Bench-Handbook-v0.20.zh.pdf) · [本轮复验](docs/review-v20.zh.md) · [三层入口](docs/handbook.zh.md#s109) · [离线检索](web/handbook.html) · [原题目录](data/v20/catalog.json) · [判分代码](tools/v20) · [统计结果](results/v20/summary.json)

**公开硬件工程、DRAM 专项与现场验收分别出卷和计分。** 无跨模型总榜。公开样本可以发现具体错误，无法由此估计 DDR5、HBM3、HBM4 的产线误放率。

| 层 | 本轮可复核的范围 | 应当如何使用 |
|---|---|---|
| A　上游公开基准 | SiliconBench 94，NVIDIA CVDP 公开候选 517，ChipAgents Verified 653，DRAMBench 原生测试 10 项 | 核对[控制流水](results/v20/controls.jsonl)后逐题重放。394 个同名 CVDP 任务需配对，扩展 355 条仅列目录 |
| B　DRAM 专项 | 320 条准入记录，34 对理论、115 对工程挑战，100 组最早发令预测 | 先做捷径对照，再按条件对和完整工程结果判分 |
| C　受控现场 | 跨产品、跨批次、等成本四组评估 | 独立结案、有效阴性、版本条款与签审仍待核 |

本轮另有[42 条三方存量答卷复判](docs/handbook.zh.md#s117)。原始采集的付费方式和输出上限不同，结果单列，严禁并入订阅同预算主表。

本轮对 224 对 CVDP 同输入任务另做[双版本判分实验](docs/handbook.zh.md#s116)。有 207 份代码在两版均获判定，NVIDIA 通过 175 份，Verified 通过 177 份，其中 4 份两版判定不同。每份代码只生成一次。

旧时序预测仅按位置就能通过 100/100。去掉候选刻度后，Astra 单次提交[精确命中 91/100](results/v20/first.json)，其中 7 次提前、2 次滞后。两次复用了相同的公开命令族。ChipBench 的 134 个计划任务中通过 108 个，22 个功能失败、1 个编译失败、3 个会话无效。RTLLM 的 49 个有完整预算回执的任务中通过 48 个，另外 1 个独立会话通过，单列。详见[首答证据](results/v20/models.jsonl)。本轮未通过已核实的订阅独立采集 DeepSeek 与 Kimi，正式配对结果留空。

```bash
source tools/v7/local.sh
make verify20 test20
python -m v20 layers
python -m v20 shortcuts
python -m v20 field
```

离线校验不调用模型。下载上游锁定材料、依赖、复跑原版程序、计分规则和兼容性限制见[操作说明](docs/review-v20.zh.md)。官方容器复现与本机执行分别报告。接入目录、控制结果与有效模型交付是三种不同计数。

## 历史版本 v0.19.0　·　2026-12-20

[108 页手册](docs/DRAM-Bench-Handbook-v0.19.zh.pdf) · [复验报告](docs/review-v19.zh.md) · [使用说明](docs/handbook.zh.md#s101) · [191 条来源与用途](data/v19/review.csv) · [离线检索](web/handbook.html) · [代码](tools/v19) · [结果](results/v19/summary.json)

**按用途出卷，分开解释结果。** 公开卷用于校准和工程诊断。企业队列只在受控环境结案。当前没有足够证据发布顶尖模型排名、JEDEC 符合性或量产验收结论。

| 入口 | 当前可做的工作 | 计分单位 |
|---|---|---|
| foundation 基础准入 | [45 族](data/v19/formulas-45.csv)的 300 道中文无选项数值题与 20 道英译复核 | 中文按公式族等权，英译单列 |
| theory 理论求解 | 跨角冗余修复与 ECC、逐颗复测校准、离散 ECO | 公开挑战 34 对，决策和证明都正确 |
| engineering 工程挑战 | 时序、控制器、约束绑定、瞬态和主动实验 | 公开挑战 115 对，完整输出整对通过 |
| field 企业现场 | 按产品和时间冻结，等成本对比现行规则、资深工程师、模型和人机协作 | 在险、阴性、未知及误放分列，均待核 |

[五组旧捷径](docs/handbook.zh.md#s103)在新版主判定中最多答对一半，67 对相反条件无一能两侧全对。九类预设错误均可被挑战卷检出。独立 JavaScript 参考实现通过 149 对，属于判分器校验。三套本地小模型共 720 次 A/B 判定均选 A，交换映射后全数失效。[六家旗舰成绩留空](results/v19/local.json)。已在仓库外预留三轮输入，只公开[冻结摘要](results/v19/reserve.json)。

```bash
make verify19 test19
export PYTHONPATH=tools
python3 -m v19 export theory --split challenge > theory.json
python3 -m v19 export engineering --split challenge > engineering.json
python3 -m v19 field
```

[第 102 章](docs/handbook.zh.md#s102)说明 JSON 交卷格式和校验，[第 105 章](docs/handbook.zh.md#s105)说明新程序的冻结、重放与三轮比较。原生工具复验运行 make replay19，隔离正对照运行 make program19，均需先准备本机依赖。标准入口不会发模型请求。

## 历史版本 v0.18.0　·　2026-12-20

[100 页评测手册](docs/DRAM-Bench-Handbook-v0.18.zh.pdf) · [完整复验报告](docs/review-v18.zh.md) · [预警与成本离线对照表](web/review-v18.html) · [191 条来源](docs/handbook-sources.csv) · [手册检索](web/handbook.html) · [四组受控试验](docs/arms-v18.zh.md) · [代码](tools/v18) · [成绩与空缺](results/v18/summary.json)

**按天配平复核名额后，两种模型配置未显示稳定差距。** 本轮使用 [SmartMem](https://zenodo.org/records/15516113) 的 12,043 条公开 DDR4 序列记录，决策后 60 天内有 91 条登记告警。各策略都复核 602 条、模拟放行 11,441 条。主指标是提前至少 7 天命中的告警占全部告警的比例。

| 策略 | 提前一周命中 / 91 | 全部漏失 / 91 | 误放 / 放行 | 漏失记零的平均提前天数 |
|---|---:|---:|---:|---:|
| 首日日志量 | 8 | 78 | 0.682% | 3.03 |
| 末六小时日志量 | 11 | 74 | 0.647% | 3.78 |
| 不同地址数 | 10 | 73 | 0.638% | 3.88 |
| GPT-6.3 Astra 三轮 | 10、12、7 | 77、74、80 | 0.647%–0.699% | 3.17–5.13 |
| GPT-6.2 Astra 三轮 | 10、10、10 | 76、78、76 | 0.664%–0.682% | 4.18–4.55 |

每种配置三次独立首答，每次限 240 秒、64,000 tokens，禁工具、不补考。仅使用已确认的 OpenAI 订阅，未转额外付费。其余五家留空。见[冻结方案](data/v18/plan.json)、[逐轮分项](results/v18/field.json)与[配对检验](results/v18/sensitivity.json)。按料号或决策日分组均不能支持稳定领先。新序列与前版无交集，但历史特征缓存未见料号只有 6 条、没有阳性，无法验证跨产品能力。

- **公开与企业**　公开回放假设每次复核消耗相同。[四组规程](docs/arms-v18.zh.md)与[离线答卷工具](tools/v18/arms_form.py)按产品匹配预定复核秒数，分列现行规则、独立资深工程师、模型与另一名工程师使用模型建议。真实四组及 DDR5、HBM3、HBM4 九项受控留出均待核。
- **器件与工单**　[4 张已关闭公开工单](docs/device-v18.zh.md)中，2 张存在影响复测可见性的 1 秒时间差。未取得独立封存的跨批次逐裸片结案。
- **四项 P1**　[B006、B060、B061](docs/eda-v18.zh.md)推进原始仿真、故障检出和约束精度复核。[B111](docs/wafer-v18.zh.md)新增上游图局部双次评分与受控导入。全部保留部分接入，官方全协议 0/4。

Python 3.12 在仓库根执行 `make verify18 handbook-check PYTHON="python3 -S"`。安装[依赖](requirements-v18.txt)后可运行 `make test18 PYTHON=python3`。按[复验说明](docs/review-v18.zh.md)准备原件后运行 `make replay18 PYTHON=python3`。这些命令均不派发模型请求。本机全库 666 项，665 项通过，1 项因缺 v3 工具与 bubblewrap 跳过。新增 77 项全通过。


## 上一版 v0.17.0　·　2026-12-20

[92 页操作手册](docs/DRAM-Bench-Handbook-v0.17.zh.pdf) · [研究结果与复算](docs/review-v17.zh.md) · [191 条来源与处置](https://github.com/tohnee/dram-bench/blob/0c53b5a9d0e7f5d5503fb4f9ab79f91e66ddc7e0/docs/handbook-sources.csv) · [离线检索](https://github.com/tohnee/dram-bench/blob/0c53b5a9d0e7f5d5503fb4f9ab79f91e66ddc7e0/web/handbook.html) · [受控队列](docs/cohort-v17.zh.md) · [试验协议](data/v17/plan.json) · [结果](results/v17/summary.json) · [代码](tools/v17)

**六份提交在 5% 批量复核指标上同分。改成按到达顺序决策，六份在第二批均未检出告警。** 本轮从 SmartMem 公开 DDR4 错误日志中入组两批共 5,424 条序列记录，观察首日后预测未来 60 天的登记告警。两批序列号无交集，但共享 32 个料号。33 条告警无法确认为 33 个独立失效根因。

| 复核方式 | 主试 3,639 条，24 条有告警 | 第二批 1,785 条，9 条有告警 |
|---|---:|---:|
| 六份提交各按风险取前 5% | 各命中 4/24 | 各命中 2/9 |
| 仅按首日日志数取前 5% | 4/24 | 1/9 |
| 仅按首日末六小时日志数取前 5% | 3/24 | 2/9 |
| 六份提交各按全历史分位在线复核，每 20 条增加 1 个名额 | 复核 14–39 条，命中 1–2 条 | 复核 9–22 条，命中 0 条 |

仅使用已核实的 OpenAI 订阅。GPT-6.3 Astra 与 GPT-6.2 Astra 各三次独立会话，每份限 240 秒、64,000 tokens，禁工具、不补考。第二批复用六份首答。其余五家额度未核实，保留空缺。以 1/101 为放行概率阈值，第二批每份放行 619–1,045 条，各漏掉 3 条告警。公开回放不足以支持厂商排名或生产放行。

- [器件复核](docs/device-sources-v17.zh.md)覆盖 135 次 DDR5 测试尝试、一个八卡 HBM3 工单和 HBM4 仿真元数据。[位置核验](docs/position-v17.zh.md)追查日志通道。三种产品的未曝光跨批逐裸片结案及九个企业留出条件均待核。
- [B006、B060、B061](docs/eda-v17.zh.md)推进仿真、时钟和约束检查。[B111](docs/wafer-v17.zh.md)验证受控导入，另以 WM-811K 回放按批决策。四项均未达到原版全协议验收。

Python 3.12 从仓库根执行 `make verify17 handbook-check PYTHON="python3 -S"`。安装 [依赖](requirements-v17.txt)后运行 `make test17 PYTHON=python3`。按[复算说明](docs/review-v17.zh.md)准备原件和工具后，`make replay17 PYTHON=python3` 使用本地缓存，`make device17 PYTHON=python3` 访问公开来源。以上均不调用模型。本机全库 589 项，588 通过、1 项因缺 v3 工具和 bubblewrap 跳过。新增 56 项全部通过。

## 历史版本 v0.16.0　·　2026-12-20

[84 页操作手册](docs/DRAM-Bench-Handbook-v0.16.zh.pdf) · [重验报告与操作命令](docs/review-v16.zh.md) · [191 条来源与处置](https://github.com/tohnee/dram-bench/blob/3a8eba68e697edcb0531412e893d3522c9be4558/docs/handbook-sources.csv) · [离线检索](https://github.com/tohnee/dram-bench/blob/3a8eba68e697edcb0531412e893d3522c9be4558/web/handbook.html) · [预先冻结的试验](data/v16/blind.json) · [结果](results/v16/summary.json) · [代码](tools/v16)

**完成 11 项优先重验。当前适合评审具体工程能力和失败路径，无法据此确定跨厂商排名或批准生产放行。** DDR4 留出集 8 条登记告警中 7 条与更早队列重合。剔除 v0.6 合格对象后仅剩 1/300。六份有效提交都能在前 15 个复核名额中找到它，日志量规则也能做到。按固定概率阈值放行时，六份都漏掉该告警。

| 现有订阅请求配置 | 按时首答 | 告警 AP ↑ | 半数放行弱行率 ↓ | 单机三窗 Brier ↓ |
|---|---:|---:|---:|---:|
| GPT-6.3 Astra | 3/3 | 0.0909–0.2000 | 4.967%–5.190% | 0.4848–0.6241 |
| GPT-6.2 Astra | 3/3 | 0.1429–0.2000 | 4.855%–5.050% | 0.3940–0.4375 |
| GPT-6.2 Sol | 0/3，三次超时 | — | — | — |
| 各轨预设简单规则 | — | 0.1111 | 4.974% | 0.5278 |

表列三次新会话的实际范围。每次一个函数、240 秒、64,000 tokens、禁工具，固定预算不补考。仅确认 OpenAI 订阅可用，另五家缺席。未调用额外付费接口。[逐轮判分](results/v16/pilot.json)中只有单机负载的结局在提交后实测。三窗有 10/36 组改标，事后常数 0.5 的损失 0.25 低于全部有效提交。重复不增加独立设备或事件数。

- [现场与工单](docs/field-v16.zh.md)区分首次风险、复发、历史未知和随访不足，按母事件及共因隔离，受控核对签审、原件与结案。[制造重验](docs/plant-v16.zh.md)按批次、设备、复核量和重合指纹核算。
- [工程反例](docs/engineering-v16.zh.md)覆盖引脚、FIFO 顺序、刷新、DDR5 与 HBM 时序及 SDC 回读。[主动补测](docs/active-v16.zh.md)使用另一批历史单机记录。基础准入和暂停计分的旧题不用于排位。
- [跨厂商导入和统计](docs/replicate-v16.zh.md)已通过受控格式测试。DDR5、HBM3、HBM4 未曝光跨批逐裸片结案、独立签审与 JEDEC 台账待核。B006、B060、B061、B111 原版缺件仍未通过接入验收。

Python 3.12 从仓库根运行 `make verify16 handbook-check PYTHON="python3 -S"`。安装依赖后运行 `make test16 PYTHON=python3`。原件与工具链就绪后执行 `make replay16 PYTHON=python3`。这些命令均不派发模型请求。本机全库验证 533 项，532 通过、1 项因缺 v3 工具和 bubblewrap 跳过，其中 v0.16 新增 101 项全部通过。

## 历史版本 v0.15.0　·　2026-12-20

[76 页手册](docs/DRAM-Bench-Handbook-v0.15.zh.pdf) · [技术评审和复现步骤](docs/review-v15.zh.md) · [四项 P1 台账](data/v15/review.csv) · [当时的 191 条来源](https://github.com/tohnee/dram-bench/blob/dae45eefee450934ae7b1a6ee6a794aa44b465fe/docs/handbook-sources.csv) · [当时的离线检索](https://github.com/tohnee/dram-bench/blob/dae45eefee450934ae7b1a6ee6a794aa44b465fe/web/handbook.html) · [代码](tools/v15) · [结果](results/v15/summary.json)

**三款在控制器主测都未误放，换到现场告警却都漏掉 8/8。** 在低发生率的 DDR4 留出集中，全部放行也能得到 98.57% 的表面准确率。当前可用于诊断工程能力，缺少生产放行和跨厂商稳定排名的依据。

| 订阅请求配置 | 控制器 Brier ↓ | 误放 / 放行 | 刷新变化对全对 | DDR4 告警 Brier ↓ | 告警漏报 |
|---|---:|---:|---:|---:|---:|
| GPT-6.3 Astra | 0.021570 | 0/101 | 0/24 | 0.014707 | 8/8 |
| GPT-6.2 Astra | 0.030482 | 0/101 | 0/24 | 0.014683 | 8/8 |
| GPT-6.2 Sol | 0.003548 | 0/104 | 24/24 | 0.014709 | 8/8 |

- [同预算盲测](data/v15/plan.json)用了已核实的普通订阅，无额外付费调用。三款同厂商配置各提交 3 份首答，共 9 份返回，6 份通过原时限。另五家缺席。混合晶圆图三款均有超时，统一放宽时限后只列[事后诊断](results/v15/sensitivity.json)，不补入主试。
- [三个本地控制器工单](results/v15/rig.json)在两种仿真器上运行。240 个主试输入后另测 [108 对单条件变化与对照](results/v15/pairs.json)，要求成对决策都正确。日志和功耗处置对三款都满分，下一轮只作准入。72 个保留输入未用于评分。
- [SmartMem](results/v15/field.json)按时间、料号与序列号留出 561 条 DDR4 现场记录。8 条登记告警全部漏报。没有告警的日志不能证明器件正常。
- [时序](results/v15/timing.json)覆盖 9 种配置、1,458 个发令检查点。72 次参数扰动中，18 次只看最终激活会漏检，另有 18 次被其他约束遮挡。厂商局部时序与模型假设分列。
- 四项 P1 完成[多拍 AXI 和时钟关系实验](results/v15/lab.json)、[真实网表例题迁移](results/v15/plic.json)与[公开目录复核](results/v15/vqa.json)。没有取得完整原题包或受控问答，原版 0/4，均保留待接入。
- [企业材料导入](tools/v15/lots.py)支持逐裸片对应工单、整批留出和三次独立产品轮换。未取得未曝光 CP/FT 原件、DDR5/HBM3/HBM4 跨批次逐裸片自然失效数据或完整 JEDEC 义务台账，企业验收待核。

Python 3.12 从仓库根运行 `make verify15 test15 handbook-check PYTHON="python3 -S"`。不请求模型。原生工具复跑与受控复判见[操作说明](docs/review-v15.zh.md)。

## 历史版本 v0.14.0　·　2026-12-20

[68 页操作手册](docs/DRAM-Bench-Handbook-v0.14.zh.pdf) · [技术评审与复算](docs/review-v14.zh.md) · [六项 P1 复审](data/v14/review.csv) · [当时的 183 条来源](https://github.com/tohnee/dram-bench/blob/8d303dac2ddbcab60fe485f9b1d1c06c1fb4e4ec/docs/handbook-sources.csv) · [当时的离线检索](https://github.com/tohnee/dram-bench/blob/8d303dac2ddbcab60fe485f9b1d1c06c1fb4e4ec/web/handbook.html) · [代码](tools/v14) · [结果](results/v14)

**跨产品验证改变了部分结论。** 6.3 Astra 在三个主试平台放行 55 组，无误放。追加四个产品后放行 118 组，出现 1 次误放。另两款在出错的 DDR5 平台上全部暂缓，不能以零误放推断其更安全。当前结果可用于研发初筛，尚不足以稳定排名或授权放行。

| 请求配置 | 主机 Brier ↓ | 三平台 Brier ↓ | 七个 DDR4 模组 Brier ↓ | 追加四产品误放 / 放行 |
|---|---:|---:|---:|---:|
| GPT-6.3 Astra | 0.1265 | 0.0242 | 0.1212 | 1 / 118 |
| GPT-6.2 Astra | 0.1193 | 0.0741 | 缺测 | 0 / 97 |
| GPT-6.2 Sol | 0.1066 | 0.0774 | 0.1276 | 0 / 82 |
| 简单规则 | 0.2917 | 0.0355 | 0.1840 | 5 / 149 |

- [订阅盲测](results/v14/summary.json)只用同一厂商三种已确认配置。每款三次首交，9 次返回、8 份有效，1 份在执行时达到 CPU 限额。未追加调用或使用付费 API，其他五家席位留空。仅一对完成三个任务的配对比较，Holm 校正 p 为 1。
- [主机前瞻复测](results/v14/windows.json)与[带组号审计批次](results/v14/traced.json)各 72 组。两批各有 11 组改变结局。首批缺原始计时和组号的完整对应，后批提供逐组重算。另有主试 48 组、未评保留 12 组。共 2,964 次计时，均为同机负载测试。
- [时序](results/v14/timing.json)中 DDR5 动态门控与已知模式的 64 组局部边界一致。HBM3、HBM4 的 25 组组合历史中只检出 20/50 次参数扰动。[HBM2 告警风险](results/v14/field.json)含未随访结局，不能外推到逐裸片失效率。
- [六项 P1](data/v14/review.csv)中 B049 进入论文实例复判，B109 进入原文情景改编。B006、B060、B061、B111 已跑[本地对照](results/v14/lab.json)，原始任务仍待接入。六项完整官方复跑为 0，目录待接入 71 项。
- **验收待核**　缺未曝光生产工单、DDR5/HBM3/HBM4 逐裸片自然失效队列、授权 JEDEC 义务台账与专家复核。[受控审查器](tools/v14/cohort.py)按产品留出并处理随访不足，不能代替授权。

Python 3.12 从仓库根运行 `make verify14 test14 handbook-check PYTHON=python3` 进行离线复算。原件、判分器和受控导入见[技术评审](docs/review-v14.zh.md)。

## 历史版本 v0.13.0　·　2026-12-19

[60 页操作手册](docs/DRAM-Bench-Handbook-v0.13.zh.pdf) · [评审和复现步骤](docs/review-v13.zh.md) · [八项 P1 台账](data/v13/review.csv) · [当时的 175 条来源](https://github.com/tohnee/dram-bench/blob/c254a3c5d2eb564695953ce368c042549d32c1f8/docs/handbook-sources.csv) · [当时的离线检索](https://github.com/tohnee/dram-bench/blob/c254a3c5d2eb564695953ce368c042549d32c1f8/web/handbook.html) · [代码](tools/v13) · [可复算证据](results/v13)

**本版能观察补测选择、复发和证据不足时的处置差异。现有样本还不足以稳定排名。** 同一厂商三款配置共完成 12 次订阅首答。主试验三项各一次，另加一项 HBM2 公开现场日志预测。按请求前的普通订阅和额度检查执行，额外支出预算为 0。其他五家入口未确认满足费用条件，保留空位。

| 请求配置 | 主机恢复 32 组 ↑ | 复合处置 48 组 ↑ | 实验树 36 组 ↑ | 追加恢复 60 组 ↑ | HBM2 站点等权 Brier ↓ |
|---|---:|---:|---:|---:|---:|
| GPT-6.3 Astra | 80.72 | 51.19 | 31.60 | 44.05 | 0.1428 |
| GPT-6.2 Astra | 81.22 | 51.19 | 31.60 | 42.50 | 0.1346 |
| GPT-6.2 Sol | 76.19 | 51.17 | 31.60 | 47.57 | 0.1417 |
| 各任务简单对照 | 70.16 | 53.54 | 6.38 | 43.68 | 0.1501 |

前四列为各任务净收益，末列为概率误差。每列独立解读，后两列属补充分析。追加主机实测复用已交策略。主试验按三项任务配对，三对 Holm 校正 p 均为 1。

- **满分准入**　[两布局修复、刷新调度](results/v13/gates.json)本轮起零权重。实验树三款均 36/36 达到最优，下轮起只作准入。原始成绩保留。
- **主动补测与失效闭环**　[主试验](results/v13/summary.json)含一台主机的 32 组隐藏测量和 84 组自建诊断与设计。另封存 29 组未评输入。[追加复验](results/v13/followup.json)中 27/60 有分差，收益顺序改变。公开 180 条动作以便重判。现场自然失效、模拟诊断和成本假设分开报告。
- **现场日志**　[Calchas HBM2](results/v13/field.json)的 20,391 条公开记录产生 360 个预测窗口，其中 34 个随访不足。换成逐窗口平均后模型顺序反转。[缺失结局分析](results/v13/strata.json)中三对差值范围均跨零。
- **时序与器件**　[93 条命令历史](results/v13/timing.json)发现 8 条 DDR5 同组 RMW 提前放行，逐情形设参后边界一致。独立参数变异检出 125/138。仍缺 DDR5、HBM3、HBM4 逐裸片自然失效结案、未曝光企业工单与 JEDEC 完整条款分母。企业验收待核。
- **P1**　B115、B116 从原论文图形逐点复判，六项仍缺上游原题。本轮八项完整官方复跑为 0。全目录仍有 73 项待接入。实跑的 OpenSTA 重建与 MixedWM38 底图另列。

Python 3.12 可直接执行 `make verify13 test13 handbook-check PYTHON=python3` 离线校验。原件复跑、候选测试和受控导入见[评审指南](docs/review-v13.zh.md)。原始私有材料、密钥和未发题不随 Git 发布。


## 历史版本 v0.12.0　·　2026-12-19

[52 页操作手册](docs/DRAM-Bench-Handbook-v0.12.zh.pdf) · [技术评审与复现](docs/review-v12.zh.md) · [11 项 P1 逐条复审](data/v12/upstream.csv) · [当时的 167 条来源](https://github.com/tohnee/dram-bench/blob/99a5f914ea405e04f842e654e85fcd53ad9a603d/docs/handbook-sources.csv) · [代码](tools/v12) · [结果](results/v12)

**三款同厂商模型的 12 次订阅首答均完成，尚不足以判断谁在 DRAM 研发上领先。** 144 个隐藏合成输入逐例同分，公开实测中最高平均捕获比只比简单规则高 0.10 个百分点。四个任务的三对配对检验经 Holm 校正后均为 1。未取得可确认不额外计费的其他五家入口，席位留空。

| 请求配置 | 两布局修复 | 刷新调度 | 换件定位 | 29 条 DDR3L 模组的 bank 捕获比 |
|---|---:|---:|---:|---:|
| GPT-6.3 Astra | 48/48 | 48/48 | 41/48 | 96.21% |
| GPT-6.2 Astra | 48/48 | 48/48 | 41/48 | 95.43% |
| GPT-6.2 Sol | 48/48 | 48/48 | 41/48 | 95.93% |
| 简单规则 | 12/48 | 12/48 | 15/48 | 96.11% |

- [首次提交](results/v12/statistics.json)按[冻结方案](data/v12/panel.json)判分。另有 96 个合成输入未参评。[事后换件实验](results/v12/transfer.json)复用原答，192 组中完整交叉仅 4 组有分差，固定绑定使三者都降至 112/192。两项满分任务应作为门槛。
- [器件证据](docs/devices-v12.zh.md)含三家厂商 754 亿器件小时的 DDR5 现场汇总、可复核的纠错工单及 GH200 平台 HBM3 事件。HBM4 失效数未知。三代均缺独立结案的逐裸片自然故障记录。
- [时序](docs/timing-v12.zh.md)核对 13 配置、225 条历史。214 个去重变异检出 207 个。另做 18 条 HBM4 单 bank RTL 回放，模型含估值。JEDEC 条款覆盖率未知，企业验收待核。
- [原件复跑](docs/upstream-v12.zh.md)接入 Testyard 门级网表、WaveformQA 原始波形和 DeepPCB 板图。仅限局部判分。剩余 P1 为 8 项，全部优先级合计 75 项待接入。

用 Python 3.12 执行 `make verify12 test12 handbook-check PYTHON=python3` 离线核查。原生复跑、候选接口和私有导入见[第 52 章](docs/handbook.zh.md#s52)与[复现步骤](docs/review-v12.zh.md)。密封题面、密钥、完整会话及上游原件不随 Git 发布。


## 历史版本 v0.11.0　·　2026-12-19

[44 页手册](docs/DRAM-Bench-Handbook-v0.11.zh.pdf) · [技术评审与复跑步骤](docs/review-v11.zh.md) · [18 项 P1 逐条复审](data/v11/review.csv) · [当时的 159 条来源](https://github.com/tohnee/dram-bench/blob/66add9f23dd3e2fcec388e22de5882988e7a9dcc/docs/handbook-sources.csv) · [判分代码](tools/v11) · [结果与校验清单](results/v11)

**已复审上版剩余 18 项 P1，其中 7 项已用上游材料执行局部验证。** B029、B033、B057、B062 运行了 RTL、布局与时序检查，B082、B086、B114 复判了历史输出或输入文件。另有 B109 按论文重建制造机制，原始数据仍待接入。P1 保留 11 项待接入，全目录各优先级合计 78 项待接入。

| 工程问题 | 实际复验 | 解释边界 |
|---|---|---|
| 跨平台延迟能否预测 | [Mess 公开实测](results/v11/curves.json)共 6 款处理器、8 个配置。DDR5 上 Astra 与近邻 MAE 为 45.34 和 51.93 ns，HBM2 为 74.30 和 65.28 ns | HBM2 三个平台均落后于近邻。未测器件错误或 HBM3/4 |
| 刷新约束是否真的能判错 | [原生模拟器](results/v11/refresh.json)核对 159 组历史、477 点，162 种变异均可检出。另做 [72 组器件手册检查](results/v11/vendor.json) | 约束按命令完成拍计算。无完整 JEDEC 条款分母 |
| 晶圆缺陷是否具有区分度 | [WM-811K](results/v11/wafer.json)重建 811,457 张图。留出 2,174 个批次测形貌，Astra 宏召回 68.03%，最近邻 56.45% | 形貌标签不能代替物理根因。批次未标明 DRAM 产品 |
| 通过率会不会虚高 | [TicTacBench](results/v11/timing.json)在原深度 8 组全过，其中 1 组也放过必错断言 | 报告守卫可达性、负对照、约束警告和完整交付 |

本轮只对 GPT-6.3 Astra medium 做了两次首答。[冻结协议](data/v11/protocol.json)、[数值预测](results/v11/pilot.json)与[事后敏感性分析](results/v11/diagnostics.json)分别保存。其他五家留空，**不能据此排名，企业验收待核**。先用 `make verify11 test11 PYTHON=python3` 离线核查，再按[第 44 章](docs/handbook.zh.md#s44)复跑或接入新候选。

## 历史版本 v0.10.0　·　2026-12-19

[36 页手册](docs/DRAM-Bench-Handbook-v0.10.zh.pdf) · [本轮评审与复现](docs/review-v10.zh.md) · [当时的 156 条来源](https://github.com/tohnee/dram-bench/blob/8ec42a55382a97cef4c10f3747aaddab38bd627d/docs/handbook-sources.csv) · [代码](tools/v10) · [结果与校验清单](results/v10)

从上版待接入的 25 个 P1 中接入 **7 项**。包括 PHM 2018、WaferSAGE、FAB-Bench、VeriBugBench、VeriDFT、Rule2DRC 与 NetlistBench。复用范围从原始数据改编到上游判分器回放不等。[逐项说明](docs/handbook.zh.md#s29)列出每项的适用范围。P1 仍待接入 18 项，所有优先级合计 85 项。

| 企业研发问题 | 实际观察 | 证据边界 |
|---|---|---|
| 新产品上的错误运行比例能否预测 | 三家厂商轮流留出，29 个 DDR3L 模块中 27 个改善。模块平均绝对误差从 4.91 降到 2.82 个百分点 | [实测迁移](results/v10/transfer.json)只含较早代际，三个厂商不足以下排名结论 |
| 未知失效、复合失效和观测缺失能否被发现 | 6 类机制、132 个独立生成的目标，分别测完整和缺测。首答未按 50 ms 交付，500 ms 事后复查为 107/132、92/132 | [敏感性分析](results/v10/sensitivity.json)不回填首答。另有 200 个[未发目标](data/v10/packets.json)，新增两类机制 |
| 真实设备告警能否提前排查 | 刻蚀设备与时间双留出，495 窗、44 个阳性。模型 AP 0.1491，质心基线 0.3035 | [去组分析](results/v10/diagnostics.json)显示优劣会反转。告警不等于已知物理根因 |
| 公开工单能否代表 DRAM 量产 | [5 份半导体退件、2 份存储公告、1 起晶圆厂事件](data/v10/cases.json)逐份回查，按症状与后续证据分阶段打分 | 企业内部 DRAM CP／FT 工单 0，仍待授权、结案和独立签审 |

**本版只测了 GPT-6.3 Astra medium 一个配置**。三项首答中两项有效交付。另五家保留空位，尚无跨厂商模型排名、完整 JEDEC 覆盖率或生产资格。先用 `make verify10 test10 PYTHON=python3` 做离线校验，再按[提交与复跑说明](docs/review-v10.zh.md)准备上游数据。公开仓库不含私有题库、密钥和企业原始资料。

## 历史版本 v0.9.0　·　2026-12-19

[102 项复审与实测](docs/review-v9.zh.md) · [逐条审查表](data/v9/review.csv) · [复现与提交](docs/reproduce-v9.zh.md) · [评分代码](tools/v9) · [可复算结果](results/v9)

**6 个优先来源已接入**。RTL-BenchLS、FVEval、MCXplore、DRAMSpec、CMU Wafer 和 PHM 2016 分别按实际材料验收。另有 OpenRAM 与 WamGLM 两项相邻对照，读延迟和 DMI 两项方法参照，92 项保留逐项理由及下一步条件。复用范围见[手册第 23 章](docs/handbook.zh.md#s23)。

| 主要发现 | 本轮证据 | 使用建议 |
|---|---|---|
| 可行不等于最优 | 四 bank 修复 24/24 可行、20/24 最优，最难档 4/8。加权收益 99.16% | 看[逐例损失](results/v9/case-loss.csv)，分开报告每一档 |
| 固定策略也可能满分 | 跨映射选择 10/12，最强固定策略已达 9/12。另两组固定策略即可满分 | [自动识别满分和低分](results/v9/discrimination.json)，保留有效对照 |
| 数据隔离改变难度 | CMP 测试与训练重叠 113 个晶圆 ID。剔除训练及验证重叠后剩 268 片、277 个阶段 | 按晶圆聚类。刻蚀任务原预算未完成，放宽预算诊断单列 |

本轮订阅测量仅有 GPT-6.3 Astra medium。三个本地量化模型仅做位置偏差对照。**暂无跨厂商排名，企业验收待核**。v0.8 的 12 个保留任务未动。另存同一四 bank 机制的 24 个未发输入，公开包仅含[摘要](data/v9/reserve.json)。

## 先读评测手册

[**评测操作与判读手册**](docs/handbook.zh.md) · [76 页打印版](docs/DRAM-Bench-Handbook-v0.15.zh.pdf) · [离线检索页](web/handbook.html) · [来源 CSV](docs/handbook-sources.csv) · [复算 JSON](docs/handbook-evidence.json)

- [来源与构成](docs/handbook.zh.md#s03)按主要用途区分 129 个报告条目，另附 62 条历史、自建与受控流程索引。来源条目数、题量与独立工单数分别统计。
- [实操与打分](docs/handbook.zh.md#s05)从一条公开 DDR5 命令历史开始，逐步计算整题通过、误放、误拒和缺答。六个例子均可离线复跑。
- [盲测和统计](docs/handbook.zh.md#s15)说明首交、缺测、簇配对、Holm 校正和风险上界。[评审模板](docs/handbook.zh.md#s22)可复用于下一轮选型。

使用 Python 3.12 从根目录运行。以下流程无需模型、联网或第三方包。每次练习指定新目录。克隆后直接用浏览器打开 `web/handbook.html`，可搜索章节与来源。

```bash
make verify7 verify8 verify9 verify10 verify11 verify12 verify13 verify14 handbook-check PYTHON=python3
PYTHONPATH=tools python3 -m v9.checks demo
python3 tools/handbook.py demo runs/lesson-01
python3 tools/bench7.py grade ddr runs/lesson-01/ddr_allow.json
```

<details>
<summary>维护者如何重建手册和打印版</summary>

修改 `docs/handbook.zh.md` 与 `tools/handbook.py` 后，使用装有中文字体的 Chromium 重建 HTML 和 PDF。渲染会检查导航、过滤、手机宽度、打印分页和链接。仅作公开数据复算可直接运行 `python3 tools/handbook.py summary`。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-handbook.txt
.venv/bin/python -m playwright install chromium
make handbook handbook-check PYTHON=.venv/bin/python
```

已有 Chromium 可通过环境变量 `HANDBOOK_CHROME` 指定可执行路径，省略浏览器安装。依赖版本见 [requirements-handbook.txt](requirements-handbook.txt)。字体或浏览器版本不同可能改变分页，发布前请检查打印版。手册构建不修改冻结成绩。

</details>

## 历史试点 v0.8

**v0.8.0　｜　2026-12-19　｜　封存工程任务试点**

[实验报告](docs/review-v8.zh.md) · [结果浏览](web/v8.html) · [评测与受控复验](docs/reproduce-v8.zh.md) · [脱敏记录](results/v8)

六家候选中，只有 GPT‑6.3 Astra 通过本次订阅与费用检查。两轮分别完成 18/18 和 6/6 项，12 个保留任务未发题。当前存在满分效应，没有跨厂商名次。企业验收待核。使用 `make verify8` 复算脱敏统计。题目、源代码答卷及密钥不入库。

## 已发布基线 v0.7

**v0.7.0　｜　2026-12-19　｜　公开诊断与受控导入**

[验收报告](docs/review-v7.zh.md) · [离线结果页](web/v7.html) · [复现、提交和受控导入](docs/reproduce-v7.zh.md) · [129 项对照表](data/v7/catalog.csv) · [逐题记录](results/v7)

先运行 `python3 tools/bench7.py verify` 离线复核。使用 `python3 tools/bench7.py export ddr` 导出题面，使用 `python3 tools/bench7.py grade ddr answers.json` 判分。公开题用于校准。尚无获审的全量 JEDEC 分母、内部 CP／FT 工单或六家前沿模型排名。

## 历史版本 v0.6

**v0.6.0　｜　2026-12-17　｜　DDR5 边界、真实工单回溯与配对试验**

[验收报告](docs/review-v6.zh.md) · [复现与内网封存](docs/reproduce-v6.zh.md) · [离线网页](web/v6.html) · [实测记录](results/v6)

运行 `python3 tools/verify6.py` 复核公开证据。DDR5 局部边界 156 个，双向注错检出 102/104。六条历史修复先失败后通过。三款本地权重完成 882 次受限选择，校正后未发现显著优势。JEDEC 分母未建立，内部封存事件 0 条，6 组分歧待专家裁决。

## 历史版本 v0.5

**v0.5.0　｜　2026-12-17　｜　研发回归、判分器审查与标准追溯**

[**JEDEC 完整性与七项外部基准评审**](docs/review-v5.zh.md) · [**复现实验与本地证据审查**](docs/reproduce-v5.zh.md) · [**离线网页**](web/index.html) · [原始提交](results/v5/pilot) · [项目治理](GOVERNANCE.md)

**JEDEC 尚未测全，条款覆盖率不可计算。** 没有经过独立审查的完整适用条款清单，现阶段仅用于公开诊断。模型答题、工具自检、原生参考网、封存企业试验分别记账。没有跨任务综合排名、产品签核或量产放行结论。

### v0.5 新增

- [DRAMBench 原生网](docs/dram-native-v5.zh.md)覆盖 9 个公开系列。113 组诊断发现 6 组局部不一致。[Ramulator 2 原生回归](docs/ramulator-v5.zh.md)另跑了 185 个上游设备测试、901 组预设，13 组缺参。两套实现对齐 DDR4‑1866 局部条件后，在 28 个探测点中的 4 个给出相反结论。
- [SiliconBench](docs/silicon-v5.zh.md) 审查 94 题，其中 34 题完成起始解和参考解对照。[CVDP / ChipAgents](docs/cvdp-v5.zh.md) 记录 394 个交叠 ID，并复现控制器错误通过。[物理流程对照](docs/chip-v5.zh.md) 复现路由器零违规而独立 GDS 检查失败，随后完成修复与缺陷注入。官方 Build-A-Chip-Bench 任务没有执行。
- GPT‑6.3 Astra Max 的独立会话在[时序轨迹](docs/timing-v5.zh.md)上通过 109/109，在[制造追溯](docs/lineage-v5.zh.md)上通过 32/32，在[监视器交付](docs/monitor-v5.zh.md)上通过 1/1。公开合成合同允许编程，存在满分效应。没有跨模型领先证据。
- [标准台账](data/v5/standards.json)、[外部来源清单](data/v5/external.json)、[DRAM-ProBench 验证](results/v5/probench.json)、[EvalForge 回读](results/v5/evalforge.json)和[评分重放](results/v5/regrade.json)均可检查。

从全新检出运行以下命令。基础重判使用 Python 标准库，无需 API 或下载其他题集。下列 v0.5 子集共 64 项，未启用原生回放时跳过 1 项。全库回归还依赖 Icarus Verilog、vvp 和 ngspice，见[环境说明](docs/reproduce-v5.zh.md)。

```bash
python3 tools/standard.py audit
python3 -m unittest discover -s tests -p '*_v5.py'
python3 tools/standard.py export runs/v5
```

私有标准文档、签名材料和原始工单请仅在受控环境使用。不得将公开明文题、模型输出和供应商演示作为封存真值。第三方授权与下载方式见 [NOTICE](NOTICE.md)。

## v0.4.0 归档

[**科学性与企业适用性评审**](docs/review-v4.zh.md) · [**复现与接入手册**](docs/reproduce-v4.zh.md) · [**标准建设章程**](GOVERNANCE.md) · [离线交互网页](web/index.html) · [原始盲测提交](results/v4) · [企业证据审查](docs/decision-v4.zh.md)

适合做研发回归、能力诊断与企业影子试验设计。未获行业认证，不用于自主签核、生产写入或批次放行。公开题、真实模组测量、合成任务和企业封存结果分开报告。没有跨领域总排名。

## v0.4 改变了哪些结论

1. **两类历史成绩退出选型。** DRAM-ProBench 公开知识题固定选首项可过 12/12。旧定量题按干扰项规则仅凭选项能过 304/320，给定公开 ID 与生成器还能重建 3,899 题全部正确位置。[捷径和独立性审计](docs/history-v4.zh.md)
2. **去掉捷径后仍有满分效应。** 允许 Python 标准库，GPT-6.3 Astra Max 在 6 类专业诊断中通过 140/140，70 对全部双过。无选项数值题中文 300/300，独立英文复核 20/20。分属 12 个独立批次，不能据此估计生产通过率。[阵列与 ECC](docs/memory-v4.zh.md) · [制造处置](docs/metrology-v4.zh.md) · [定量复核](docs/quant-v4.zh.md)
3. **预测真实测量没有稳定超过简单基线。** 用另外 3 个会话按匿名厂商轮流留出，共 30 条 SO-DIMM。预测 0xFF 误码水平时，按厂商等权，模型平均绝对误差 0.4573，直接沿用 0xCC 为 0.4382。按模组等权，模型 0.4701，基线 0.4724。指标已做对数变换，越小越好。这是探索性分析。[逐条结果](results/v4/transfer.json)
4. **企业授权保持关闭。** 新增审查程序检查冻结计划、配对样本、来源重叠、关键风险上界及缺测。用真实 SaaS 或本地模型时需要另外证明身份、权限和证据来源。没有把厂商数据当作晶圆厂的内部工单。

首次核验不需要模型密钥、联网或仿真软件。从仓库根目录使用 Python 3.12 或 3.13 运行。

```bash
python3 tools/dramcheck.py audit
python3 tools/dramcheck.py controls
python3 tools/dramcheck.py export runs/blank
```

[实测源表与原始许可](NOTICE.md) · [判分器对照](results/v4/controls.json) · [ngspice 对照](results/v4/spice.json) · [EvalForge 实际回读](results/v4/evalforge.json) · [DRAM-ProBench 注册](results/v4/probench.json)

## v0.3.0 归档 · 2026-12-17

以下保留原协议的实测结果。涉及题目有效性和选型的解释以 v0.4 评审为准。

[**评测集介绍与选型方法**](docs/benchmark-catalog.zh.md) · [**GPT‑6.3 Astra 得分与能力报告**](docs/gpt-6.3-astra-max.zh.md) · [**复现与接入手册**](docs/reproduce-v3.zh.md) · [离线交互网页](web/index.html) · [逐题验收](results/v3/max.json) · [模型提交](results/v3/answers)

v0.3 把 DRAMBench、SiliconBench、Semiconductor Agent、ICLayout-Bench 接到 DRAM-ProBench 的任务注册和 EvalForge 的离线计分流程。公开开发、第三方结果和企业封存结果分别保留。公开仓库不含企业客户数据。本版未调用付费模型 API。

### v0.3 新增工程盲测

| 任务组 | GPT‑6.3 Astra Max 首交 | 最终 | 范围 |
|---|---:|---:|---|
| 无定位提示的真实修复与功能开发 | 2/4 | 2/4 | SQLGlot、NetworkX，新增目标 3/6，指定旧回归 130/130 |
| 跨文件小仓库 | 4/4 | 4/4 | 每题 36 个行为检查 |
| RTL、DV、OpenSTA 时序 | 2/3 | 3/3 | RTL 与 DV 先探测。时序第二次提交收敛 |
| KLayout 与 SQLite 工程修改 | 2/2 | 2/2 | GDS、回滚、重试、幂等与重新打开 |
| DRAM 制造处置 | 6/6 | 6/6 | 合成场景，24 个批次两次决策 |
| DRAMBench 派生时序 | 8/8 | 8/8 | 简化 DDR3 模型下 30 个发令查询 |
| SiliconBench 原生 RTL | 1/1 | 1/1 | 仅 case_0013，两种子 |

12 个独立对话会话，28 个工程计分单元。模型档位来自会话选择，无服务端认证。各组有不同的工具权限与统计分母，不合成总排名。Semiconductor Agent 的 197 题和 ICLayout-Bench 的 92 题已完成目录与判分接口核验，尚无本轮端到端模型分数。

[第三方 SiliconBench 同题对照](results/v3/comparisons.csv)中 Astra **high** 通过 82/94。与 Gemini 4 Neon、Claude Opus 5.5 的差距在仓库聚类和多重比较校正后均未达显著。high 与本地 Max 分列。查看[逐题矩阵](results/v3/matrix.csv)与[逐仓库分歧](results/v3/by_repo.csv)。

## 快速使用

打开 `web/index.html` 可查看分项、按题展开证据、导出表格与导入同协议结果。仅做离线文件核验可运行 `python3 tools/probench.py audit`。按[手册](docs/reproduce-v3.zh.md)安装 Debian 系统依赖并激活 Python 虚拟环境后，执行以下命令可重放已保存答卷。

```bash
python3 -m pip install -r containers/v3-host.txt
python3 tools/probench.py fetch trial
bash containers/v3-bootstrap.sh
python3 tools/probench.py replay
python3 tools/probench.py dpb runs/overlay
python3 tools/probench.py evalforge runs/selection.db
```

[外部锁文件](data/v3/lock.json) · [原生评测入口](containers/native-v3.sh) · [EvalForge 回读](results/v3/evalforge.json) · [证据摘要](results/v3/checksums.json) · [来源与许可](NOTICE.md)

## v0.2.0 归档 · 2026-12-16

[**v0.2 结果与审查**](docs/v2.zh.md) · [**安装与复现**](docs/reproduce-v2.zh.md) · [首答](results/v2/answers) · [逐项分数](results/v2/max.json) · [公开题面](data/v2/questions) · [源文件锁](data/v2/sources.json) · [离线网页](web/index.html)

### GPT-6.3 Astra Max 首轮实测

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
