# v0.17　时钟约束与总线读通路复验

2026-12-20 · [原生观测](../results/v17/eda.json) · [两份新来源的版本与校验值](../data/v17/eda_sources.json) · [审计程序](../tools/v17/eda.py)

**结论**　三个项目中，B060 已接入作者的原始设计，B061 已接入上游判分组件，B006 验证了公开 IP 的另一个通路。三个完整论文协议均未复现，不计正式排名、模型首答或独立产线事件。新增的两条时序对抗测试共用同一 OpenHBM PMU。

## B060　SDCBench 原始材料与可计分部分

[香港中文大学 CEDAR 的 DAC 2026 说明](https://cedar.cse.cuhk.edu.hk/cedar-research-presented-at-dac-2026-llm4sdc-leveraging-multi-agent-system-for-automated-sdc-generation-and-benchmarking/)列出了论文作者与任务。作者发布的 [PiyiHan/LLM4DC](https://github.com/PiyiHan/LLM4DC/tree/ec662d83d0139566861eb98afc7213d1bbd24ebb) 仓库名中少一个 S。其 README 与论文题目一致，[SDCoder 的基线程序](https://github.com/zanehpn/SDC_automation/blob/e996846d83680c2ce0b9e3e9e2c73e553aa49110/scripts/eval_dc_compare_v1710.py)也引用相同提交前缀 `ec662d83d013`，并分别读取 `_generated.sdc` 和 `_generated_m.sdc`。两份是上游候选约束，不能当作已独立验证的真值。

在 `bench_crg/iwls_crg_m` 下找到 24 份匹配名称的规格。两套 DES 目录重复，经核对 RTL、规格和测试平台逐文件散列后保留 22 套，合计 281 个 Verilog 源文件。逐项文件指纹保存在 `iwls`。采用公开的 [SDCoder v1709](https://github.com/zanehpn/SDC_automation/blob/e996846d83680c2ce0b9e3e9e2c73e553aa49110/ecat/sdc_rtl_truth_v1709.py) 的 `truth` 与 `reward`，在原 RTL 上用 Yosys 运行 400 周期。时钟对象来自候选 SDC 中出现的显式端口、网络及引脚名称。没有完整原始对象清单、统一绝对频率口径或商业工具链验证。

| 实测项 | 结果 | 解释 |
|---|---:|---|
| 独立时钟与复位模块 | 22/22 | 观测输出周期后反构正对照。包括周期性使能信号，不能推断所有输出都应定义为时钟 |
| 重复命名、错误分频 | 各检出 22/22 | 重复声明主时钟时例外奖励下降，改为 999 分频时周期奖励下降 |
| 完整顶层可读波形 | 21/22 | USB PHY 顶层未获得波形，保留缺测 |
| 至少检查一个分频比 | 两版分别为 5、19 套 | 只有覆盖率时，程序可能回退到满额比例分。不能把未比较当作比较正确 |
| 有比例实测且两项奖励均为 1 | 两版分别为 1、15 套 | 仅报告时钟与例外检查，未计整份脚本的加载成功率 |
| Icarus 单独编译顶层和同时加入原测试平台 | 16/22、0/22 | 采用 Verilog 2005、SystemVerilog 2012 两档。含复杂断言的原始平台在当前工具上未编译通过，未删去断言后补报成功 |

**内存控制器复核**　[原始 mc_top](https://github.com/PiyiHan/LLM4DC/tree/ec662d83d0139566861eb98afc7213d1bbd24ebb/bench_crg/iwls_crg_m/mem_ctrl) 的存储与 Wishbone 时钟分别为主时钟 2 倍、4 倍周期。把后者改成 3 倍，覆盖仍是 100%，匹配比例由 2/2 变为 1/2，RTL 奖励由 1 降为 0.78125。另用 Nangate45 映射和局部约束以 10 ns 主周期复查，OpenSTA 读回 20/40 ns 与 20/30 ns。两次寄存器统计相同。映射出现异步复位锁存器替代提示，不能声称全端点覆盖、PPA 或签核达标。

原脚本中容器工具路径替换为本地工具，Darwin 无法设置原 Linux 地址空间上限，子进程改用 90 秒 CPU 限额。USB PHY 的 Yosys 单次调用上限 8 秒，其余 90 秒。被中断且无有效波形的顶层不产生候选分。Icarus 编译与 Yosys 仿真是两项独立检查。


### B060 本地时钟切换反例

用 [OpenHBM 固定提交](../data/v12/timing-openhbm.json)中的电源管理单元，分别选择两个同频错相的时钟。Icarus 分别施加 12 次交替脉冲，观察活动计数的增长时刻。Yosys 映射后用 MUX2_X1 接入两个时钟，OpenSTA 读回 35 个寄存器所用的时钟、源端口、选择条件及边沿。每种静态模式均测试两个等价声明，另测父时钟错误、反相、选择信号错误、无关联时钟和分频错误。10 个错误中 8 个通过周期与覆盖检查，加入上述条件后全部拒绝。没有测动态切换毛刺，也没有验证整个 HBM 设备。

## B061　实际执行作者判分组件

[SDCoder 论文](https://arxiv.org/pdf/2611.39330)对应的[仓库](https://github.com/zanehpn/SDC_automation/tree/e996846d83680c2ce0b9e3e9e2c73e553aa49110)提供构造与判分源码，README 明示未附数据集。原始 100 个通用任务、40 个稀有任务及对应网表和参考状态未取得。本文未复现作者的模型结果或端到端容器环境。

[适配器](../tools/v17/eda_source.py)在校验散列后，在独立进程从原 `score_sdc_state_canonical_v1739.py` 提取未修改的 `merge_fp` 函数。原命令行入口导入时会立即读取缺失的 `inputs.jsonl`，所以只加载所需函数。将本地 OpenSTA 的导出记录送交作者 `ecat.sdc_complex.parse_snapshot` 与 `compare_fields`。每个端点用 Yosys 映射的 Q 网名定位 D 引脚，不假定内部编号。35 个寄存器各自施加三种违背本地单周期约定的约束。

| 注入变更 | 个数 | 全局最差 min/max 均不变 | 逐端点观察 |
|---|---:|---:|---|
| 切断到 D 引脚的路径 | 35 | 33 | 目标点 min/max 路径均消失 |
| 只设两周期 setup | 35 | 0 | setup 裕量增加 4 ns，hold 减少 4 ns |
| 配套两周期 setup 和一周期 hold | 35 | 34 | setup 裕量增加 4 ns，hold 不变 |

另外有四个对照。原约束、调序和数值等价写法、将同一复位例外拆成 setup 与 hold 共三个对照通过。只保留 setup 例外时，所有寄存器路径裕量均不变，状态比对拒绝。合计 109 次原生运行，106 个已知错误全部被拒。67/105 仅描述按这三种类型和本设计均匀注入时的漏检，不能作为真实误放概率。

## B006　PULP AXI 双事务读回

复查 [CLOSER-Bench 论文](https://arxiv.org/pdf/2607.16632)、GitHub 项目名及 README 与 Hugging Face 数据集索引，未取得可识别的作者任务包、隐藏记分板与原始故障版本。公开索引可能遗漏未按论文名发布的工程。沿用[已有 PULP AXI 与 common_cells 归档](../data/v14/primary-assets.json)，本轮在 [Verilator 读通路](../data/v17/eda_read.sv)上运行原始 `axi_dw_upsizer`，以及插桩零故障对照和七个本地故障。每套覆盖 128 个场景，共 1,152 次运行。每个场景包含一或两笔请求。

- 64 位一侧发起 INCR 读，128 位一侧供数。起始低半或高半，长度 2、3、8、15，停顿 0 或 2 拍，末次宽字正常或错误。按单事务、双事务顺序返回、逆序返回及交替返回分别检查。
- [独立判分](../tools/v17/eda_axi.py)按字节地址推算有效通路，逐拍比较请求、数据、ID、响应、用户位、末拍标志、背压稳定性和结束计数。只观察成交数据的检查检出 2/7 个错误；完整检查检出 7/7。单事务检出 5/7，双事务顺序返回检出 6/7，后两类各检出 7/7。无故障和插桩零故障对照均为 128/128。
- `read` 存每个场景两类观测的摘要，按 `cases()` 枚举顺序记录。离线重算预期轨迹并逐项检查摘要相等性，原生运行重建实际轨迹。突发长度、ID 数量和故障位置均有限，同一次设计的重复运行不能计作独立企业事故。

## 复验

从仓库根目录执行。离线入口仅用 Python 标准库，按公开记录检查上游分母、判分条件、负对照、波形和端点差异；它不启动 EDA，也不替代原件重跑。原生复验沿用 [v0.15 工具与缓存](review-v15.zh.md)，需要 Verilator、Yosys 与 ABC、Icarus、OpenSTA、Nangate45、OpenHBM、PULP AXI 和 common_cells。额外两个源码包不随库分发。`fetch` 按提交与 SHA-256 下载至 `vault/v17/eda`，该步需要 requests。所有候选 SDC 只作文本分析，OpenSTA 只执行本地构造的固定脚本。

```bash
source tools/v7/local.sh
python -S -m v17.eda verify
python -S -m unittest discover -s tests -p 'test_v17_eda.py'
python -m v17.eda fetch
mkdir -p runs/v17
python -m v17.eda native > runs/v17/eda.json
diff -u results/v17/eda.json runs/v17/eda.json
```

工具更换可能改变编译支持、单元编号、取整与超时情况。遇到差异，先记录工具版本和首次失败点，保留旧版快照，不能直接覆盖旧成绩。
