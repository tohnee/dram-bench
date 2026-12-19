# v0.12 · 11 项 P1 原件审查与复验

2026-12-19 复核。沿用 [v0.11 清单](../data/v11/review.csv) 的未接入分母。**3 项取得可运行原件，8 项继续待接入**。这三项都是相邻工程能力，不能替代 DDR5 或 HBM 芯片失效记录。统计单位分别为板图、网表模块、波形窗口，不能把三项相加计算模型总分。

- [逐项台账](../data/v12/upstream.csv) 和 [56 个文件的 URL、长度及 SHA-256](../data/v12/upstream-assets.json)
- [逐板、逐模块和逐窗口明细](../results/v12/upstream.json) 及 [复跑入口](../tools/v12/upstream.py)

## 离线核验与完整复跑

仓库根目录下执行。离线核验只需现有项目 Python 环境。原件获取使用 requests，共 457,940,506 字节。本次网表仿真使用 Icarus Verilog 13.0 的 iverilog 和 vvp。原件留在本地 vault，复跑目录不要放入企业数据。

```bash
source tools/v7/local.sh
python -m v12.upstream --verify
python -m unittest discover -s tests -p test_upstream_v12.py -v
python -m v12.upstream --fetch
set -o pipefail
python -m v12.upstream | diff - results/v12/upstream.json
```

`--verify` 检查台账和已发布计数的一致性。最后一行重读原件并判分，成功时无差异。网络失败、散列变化、缺少仿真器都会终止对应步骤。获取、仿真和判分不调用大模型。

## 三项原始材料的能力边界

### B097 · DeepPCB 原题及历史板图

[原任务](https://github.com/arx-lab/deeppcb/tree/4489bbd3ae925bda374c02a5e19599a1fd5b5e87/tasks/ddr-length-match) 给出 FPGA 到 LPDDR4 模组插座的一个字节通道。[判据](https://github.com/arx-lab/deeppcb/blob/4489bbd3ae925bda374c02a5e19599a1fd5b5e87/verifier/ddr-length-match/instructions.md) 中有三项可直接从板图定量复核。先按 [历史成绩](https://github.com/arx-lab/deeppcb/blob/4489bbd3ae925bda374c02a5e19599a1fd5b5e87/rollouts/results.csv) 校验每份板图散列，再由[独立脚本](../tools/v12/upstream_pcb.py)读取直线段与三点圆弧中心线，过孔单独计数，长度不加孔壁。起始板缺 11 条走线，拒绝将空板判为等长。参考板三项全过。

| 上游门槛 | 复算通过 |
|---|---:|
| R1 · 11 条线最大长度差 ≤ 1.27 mm | 17/48 |
| R2 · 两条选通线长度差 ≤ 0.508 mm | 32/48 |
| R5 · 通道各线过孔数相同 | 47/48 |

144 个判断均与上游一致。三项同时通过 17 份，其中 7 份仍因 R3 差分对布线要求被原评审拒绝。上游七项全过 10 份。R3、R4、R6、R7 未独立重算，不能用长度合格推断连通性、信号完整性或实物工作正常。48 份来自同一任务，未控制历史模型预算。本轮未重调这些模型。

### B035 · Testyard 原始门级电路与 SDC

取 [Testyard benchmarks_v1.0.0](https://github.com/cad-polito-it/testyard/releases/tag/benchmarks_v1.0.0) 的 Nangate45 Rocket 网表、扫描链定义、测试协议及 SDC。[适配器](../tools/v12/upstream_scan.py) 选取全部 28 个双字 RAM 模块，涵盖 15 种宽度、5,184 个存储触发器。局部功能检查只比较网表中实际连接写数据的 2,180 个位位置。综合后未连接的 412 个位位置逐模块列入 `unconnected_W0_bits`，串行扫描仍检查整条局部链。

先按门级 SI→Q 路径核对串行深度，再用本地零延时单元模型运行读写、写禁止和移位激励。每个模块仅选择第二个字靠中间的一个已连接位，分别将数据端和扫描端固定为 0 或 1。28 个原始模块均通过，功能单测检出 56/112，扫描单测检出 56/112，联合检出 112/112。该比例仅适用于所选 112 次故障注入，未穷举故障位置，不能推断整片 ATPG 或 DRAM 阵列覆盖率。

另将原 SDC 中 REGIN、REGOUT 和 FEEDTHROUGH 的显式端口与 ChipTop 声明对照，核对 283 个 AXI 存储接口引脚。原件无异常，遗漏、方向互换和越界索引均被检出。此项止于引脚绑定，未执行时序收敛，不抵扣 B060/B061。

### B051 · WaveformQA 原始 VCD，自建握手任务

[Tenstorrent 波形包](https://huggingface.co/datasets/dcummingsTT/waveformqa/tree/b2537151d4e7df089c2118665f7e54ed4976fa13) 标注 CC BY 4.0，作者和上游项目见数据卡。13 个 VCD 中 `biriscv_tcm_soc.vcd` 与其 custom 版本逐字节相同。论文所列 [问答仓](https://github.com/tenstorrent/waveformqa) 的 API 本次返回 404，未复现官方问答分数。

[本地判分](../tools/v12/upstream_wave.py) 取 PicoRV32 custom 与 dhrystone 前 4,096 个上升沿，按每 128 拍统计取指、访存读、写和等待。以时钟沿前一刻为准，复位已解除且 valid 和 ready 同时为 1 才计传输。整窗口所有计数一致才通过。逐时刻回放与按信号二分检索得到相同记录。

| 方法 | custom | dhrystone |
|---|---:|---:|
| 正确采样 | 32/32 | 32/32 |
| 错用同一时刻更新后的信号 | 13/32 | 18/32 |
| 忽略 ready | 32/32 | 32/32 |

原样本未暴露忽略 ready 的错误。另设独立合成对照，每个请求保持到接收，分别等待 0、1、3、11 拍。无等待时两种实现相同，有等待时三组均检出错误。合成结果单列 `synthetic_ready`。64 个窗口有时间相关性，不能把它们当作 64 个独立工程事件。这是处理器访存接口波形，不提供 DRAM 命令级真值。

## 仍待接入的 8 项

以下结论只反映本轮能核实的入口。仓库 404 或检索无匹配都不能证明原件不存在。

| 来源 | 本次核查与补齐条件 |
|---|---|
| [B006 CLOSER-Bench](https://arxiv.org/abs/2607.16632) | 先导研究有预算与恢复方法。需原始中断前状态、重启日志、同版任务和成功条件。 |
| [B049 PerfReasoning](https://mast.stanford.edu/pubs/perfreasoning/) | [论文图 7](https://arxiv.org/pdf/2609.04476#page=8)仅一个 4096 阶矩阵乘算例。复算两个映射的四个标签，见下文。仍缺正式成组任务及参考标签。 |
| [B060 LLM4SDC](https://cedar.cse.cuhk.edu.hk/cedar-research-presented-at-dac-2026-llm4sdc-leveraging-multi-agent-system-for-automated-sdc-generation-and-benchmarking/) | 旧台账链接实际是 SDCoder，原集来自其引文 4。需 22 个设计的原始规格和 RTL，未将同名云计算库计入。 |
| [B061 SDCBench-X](https://arxiv.org/abs/2611.39330) | 原文 IV-E 的 100 个一般任务和 40 个低频任务需按参考 SDC 导出对象比对。未定位同版原题与约束状态。 |
| [B109 Prover–Verifier RCA](https://arxiv.org/pdf/2612.19555) | 缺原始异常观测与根因标签。[v0.11 方法重建](../tools/v11/rca.py)单列。 |
| [B111 MixedWM38-VQA](https://huggingface.co/datasets/wafervqaanon/MixedWM38-VQA) | 元数据标记 manual，未获准访问样本。需授权和按源晶圆去重后的切分。 |
| [B115 Template-Guided TCAD](https://arxiv.org/pdf/2612.25247) | 未取得同版模板、仿真环境与原始曲线。其他工作公开的代码不能替代本文参考。 |
| [B116 SHARP](https://arxiv.org/pdf/2612.26161) | [作者列明仓库](https://github.com/LiankaiZheng/DSH_Aaauto_Research)的 API 本次返回 404。需可核验仪器日志、校准记录和对应任务。 |

B049 限定图示两种映射，令缓存块维度为 m、k、n。按图示重用关系，容量为 mk + kn + mn，访问次数为 4096² × (4096/n + 4096/m + 1)。两组结果分别为 570,425,344 次与 541,184 个存储单元，68,769,808,384 次与 34,832 个存储单元。该式不适用于任意循环顺序或旁路策略。图示标签已公开，仅作算术校核，不能当成盲测成绩。
