# DRAMBench 公开时序模型复核

**结论（2026-12-17）**　公开代码可以直接用于构造和回放定时 Petri 网。它不能为本仓库提供完整的 JEDEC 符合性判定。本次复核在 6 组轨迹上确认了相对本地一致性假设的提前放行，其中 2 组涉及 DDR4 的地址作用域。判分前需由授权标准持有人复核这些假设、参数与器件适用条件。

[原始归档](../vendor/DRAMBench.tar.gz) · [锁文件及各配置预期](../data/v5/dram-lock.json) · [重放器](../tools/v5/dram_native.py) · [逐点记录](../results/v5/dram-native.json) · [回归测试](../tests/test_dram_native_v5.py)

## 公开范围与证据强度

核查时 [GitHub 默认分支 HEAD](https://api.github.com/repos/normal-computing-oss/DRAMBench/commits/HEAD) 与仓库原锁版均指向 [4ab21b55](https://github.com/normal-computing-oss/DRAMBench/tree/4ab21b554022d7965ddd722cdcf8976499a81017)，对应 DRAMpyML 1.0.0。归档和已下载依赖沿用现有固定版本。运行器检查清单、文件长度、SHA-256、归档提交号。复现不需要联网追踪浮动分支。

[上游说明](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/README.md)明确暂缓公开新标准的参考网。当前默认构造器覆盖九个系列，LPDDR2 分 S2 和 S4。这里的“系列”只计公开名称，每个名字下只使用项目自带配置。没有可用于本轮回放的 DDR5、LPDDR5/5X/6、GDDR7、HBM3/4 参考网。辅助函数里的标准名称注释不构成支持证据。

| 公开模块 | 配置 | ACT 到 RD / WR | ACT 到单 bank 预充电 | 刷新到 ACT |
| --- | --- | ---: | ---: | ---: |
| DDR2 | DDR2 | 10 / 10 | 28 | 88 |
| DDR3 | DDR3_1600 | 10 / 10 | 28 | 88 |
| DDR4 | DDR4_1866 | 13 / 13 | 32 | 243 |
| GDDR5 | GDDR5_4Gbps_x32 | 12 / 7 | 36 | 600 |
| GDDR6 | GDDR6_12Gbps_x16 | 20 / 7 | 48 | 525 |
| HBM2 | HBM2 | 15 / 11 | 29 | 259 |
| LPDDR2 S2、S4 | LPDDR2 | 10 / 10 | 28 | 170 |
| LPDDR3 | LPDDR3 | 12 / 12 | 34 | 170 |
| LPDDR4 | LPDDR4 | 29 / 29 | 70 | 286 |

表中单位是各公开模型内的整数时间步。手工按[模型公式](https://github.com/normal-computing-oss/DRAMBench/tree/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/standards)及[参数](https://github.com/normal-computing-oss/DRAMBench/tree/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/timing_params)预先填写。例如 HBM2 读写和预充电加一个 tCK，刷新恢复减一个 tCK，LPDDR4 的预充电和刷新恢复分别加减两个 tCK。上述边界只检查程序的时间原点和模型内部行为，禁止当作器件数据手册值使用。

[原生测试](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/tests/test_create_standards.py)的 10 项全部通过，只能证明可以建网且有节点和边。[原 v3 派生任务](../tools/v3/dram.py)仅在 DDR3_1600 上提出 8 段前缀、30 个后继命令问题。本轮没有修改旧题和历史分数，也没有完成从授权规格自动生成时序模型、断言、激励和覆盖率的模型评测。

## 可以重复触发的反例

本地审计提出三条待验证的假设。全体预充电必须尊重已打开 bank 的最短激活时间。自刷新进入到退出应满足锁定的驻留时间。跨 bank group 的 ACT 应满足短间隔。它们把模型的参数、命令含义和地址关系组合起来，避免只从同一个实现读取预期答案。它们仍需独立证据。

| 默认配置与操作 | 本地假设首个允许时刻 | 原生网过早允许的采样时刻 | 优先复查 |
| --- | ---: | --- | --- |
| DDR2，ACT@0 后 PREA | 28 | 1、27 | [rank 约束目标写为 PRE](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/standards/ddr2.py#L231) |
| DDR4，ACT@0 后 PREA | 32 | 1、31 | [rank 级 PREA 使用 intra_bank](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/standards/ddr4.py#L228) |
| DDR4，组 0 ACT@0 后组 1 ACT | 4 | 1、3 | [tRRD_S 使用 intra_bank](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/standards/ddr4.py#L231) |
| DDR3，SRE@0 后 SRX | 4 | 1、3 | [tCKESR 连到 SRX→SRX](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/standards/ddr3.py#L256) |
| DDR4，SRE@0 后 SRX | 7 | 1、6 | [相同连接](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/standards/ddr4.py#L287) |
| HBM2，SRE@0 后 SRX | 9 | 1、8 | [还需核对伪通道作用域](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/standards/hbm2.py#L386) |

[上游 intra_bank](https://github.com/normal-computing-oss/DRAMBench/blob/4ab21b554022d7965ddd722cdcf8976499a81017/drampyml/constraints/queries.py#L4)要求源、目标坐标完全相同。故这个条件无法把 DDR4 跨组 ACT 或 rank 级 PREA 与先前单 bank ACT 连接。DDR2、DDR4 在相同前缀下单 bank PRE 的提前请求均按预期被拒绝。六组差异的第一个见证均在全新构造的网中调用 fire_transition 再次确认，未修改上游实现。这些结果指向模型内部的约束缺口，尚不足以签发任何 JEDEC 条款的违例结论。

另有两组观察不设及格条件。DDR4 从 REF@0 空等至 1、16、1024 倍 tREFI，再查询 ACT 均获允许。这说明单次命令可发性查询本身不能证明持续刷新义务得到履行。tREFI 不能直接解释为任意相邻刷新的硬截止时间。HBM2 在伪通道 0 发 ACT 后，伪通道 1 的 ACT 在第 1 至 4 步均可发。两组均保留原始结果，后续需定义刷新积分、温度、通道和命令总线共享条件。

## 计数、独立性和防止空测

- 113 组诊断包括 108 组上游默认配置、5 组自定义拓扑。共 374 个有预期的查询点，其中 200 个按预期拒绝、162 个按预期允许、12 个提前允许。另有 7 个仅观察的查询点。每组内多个点高度相关，禁止当作 374 道独立题做显著性检验。没有 JEDEC 规范分母，报告中的覆盖率为 null。
- 每个前缀逐条实际发命令。固定前缀后，逐点查询 can_fire_transition，查询不消耗 token。检查发令后首步、边界前一步、边界时刻和后一步。另测关闭行读、重复激活、打开状态刷新、读写切换、自动预充电、掉电和 DLL 恢复。任何前缀不可达、坐标歧义、缺失命令或隔离失败都终止执行。
- DDR3 原始配置仅 2 个 bank。将副本改为 8 个，在第 0、6、11、16 步激活不同 bank，第五次在 23 拒、24 允。再于 24 发出第五次，第六次在 29 拒、30 允。29 已满足前次 ACT 后的五步限制，仍被滑动窗口阻止，排除了单靠 tRRD 通过的可能。
- DDR4 和 HBM2 默认每组仅一个 bank。另将 nbrOfBanks 改为 4，检查同组异 bank 的 DDR4 ACT、RD 和 HBM2 ACT。坐标后缀 b、g、p、r 分别指定 bank、bank group、伪通道、rank，未指定的有效轴取 0。扩展拓扑只供规则可达性测试，不增加公开标准数。
- 本地手工阈值与上游代码具有共同来源。原生测试、上游轨迹和本地一致性检查均不能充当第三方独立验收。应将有差异的规则隔离出计分，待标准版本、勘误、速度等级、密度、器件组织、模式寄存器、独立参考实现和双人裁决齐备后再发布。公开样例仅供校准，不对模型能力排名。

## 复现

从仓库根目录运行。离线核对检查原归档、工具、锁文件、预期矩阵与报告内部一致性。它不能证明实际执行，正式复核还需运行最后一条原生回放。

```bash
python3 tools/v5/dram_native.py --check
python3 -m unittest discover -s tests -p test_dram_native_v5.py -v
bash containers/v3-bootstrap.sh
python3 tools/v5/dram_native.py
```

使用现有 Debian 13 amd64 环境，需 bubblewrap、libseccomp、Python 3.13 和允许使用非特权用户命名空间的内核。初始化脚本按 [v3 依赖清单](../containers/v3-worker.txt)准备依赖。原生测试及回放经 [box.py](../tools/box.py) 在只读挂载中执行，禁用网络套接字和派生进程，不使用模型 API。默认完整回放与已存记录逐项比较，任何漂移报错。仅在审查过代码与上游变化后使用 `python3 tools/v5/dram_native.py --write` 生成新记录。报告的哈希用于检查一致性，不提供签名或来源认证。
