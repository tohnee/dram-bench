# Ramulator 2 与 DRAMBench 的交叉检查

2026-12-17 · 单器件发令门控 · 仅作参考模型审计

## 两套实现何时给出相反结论

从 [DRAMBench 公开版](dram-native-v5.zh.md) 提取 DDR4_1866，和 [Ramulator 源码](https://github.com/CMU-SAFARI/ramulator2/tree/7bead6cb7c4b03e095c6d4769ae3181a8e0bf6da) 的 DDR4_4Gb_x8、DDR4_1866M、单 rank 对齐。只比较相同前缀、相同候选、相同时间点、相同局部约束的轨迹。选用 nRCD 13、nRAS 32、nRRD_S 4、nCCD_S 4、nRFC 243，单位为各自的整数 CK。第一个 bank 使用 0 号组，对侧使用 1 号组，各取组内第一个 bank。模型的总 bank 数等结构存在差异，不能断言两边描述了同一实物。

| 轨迹 | 查询周期 | DRAMBench | Ramulator |
|---|---|---|---|
| ACT@0，查询同 bank RD | 1、12、13、14 | 0011 | 0011 |
| ACT@0，查询同 bank WR | 1、12、13、14 | 0011 | 0011 |
| ACT@0，查询该 bank PRE | 1、31、32、33 | 0011 | 0011 |
| ACT@0，查询全体 PRE | 1、31、32、33 | **1111** | **0011** |
| 全体 REF@0，查询 ACT | 1、242、243、244 | 0011 | 0011 |
| ACT@0，查询异组 ACT | 1、3、4、5 | **1111** | **0011** |
| 两组依次 ACT@0、8，首组 RD@32，查询异组 RD | 33、35、36、37 | 0011 | 0011 |

1 表示允许，0 表示拒绝。每个查询独立，不改变历史。四处分歧全部落在约束边界之前。两套代码来源不同，仍可能共享假设。由于先看到 DRAMBench 反例才选择对齐条件，本试验只能复核机制，不能无偏估计出错率。禁止用多数票指定真值。下一步应比对适用版本、勘误、PREA 作用域、跨组激活定义、合法前置状态和器件组织，再用第三条独立约束链复放。自刷新退出等未对齐的路径继续列为待审。[交叉探针](../tools/v5/ram_probe.py) · [DRAMBench 观察](../results/v5/dram-native.json) · [Ramulator 观察](../results/v5/ramulator.json)

## 原生回归和预设遍历

在冻结的 C++ 实现上编译 nanobind 测试接口，执行 `tests/device_timings`，185 项通过。其中 94 项来自 DDR4 PUM 专项，5 项来自 DDR5 PRAC，只有 1 项来自 LPDDR5。185 不代表 185 条标准，PUM 也不应算入通用 DDR4 必测条款。未声称运行上游全部测试。

另遍历 11 个基类，每个类的组织预设和速率预设做笛卡尔积。这个空间含有未完全参数化的配置，与有效商品、出货频率或标准规定的全部组合无对应关系。

| 模拟器类 | 可实例化组合 | 未解析组合 |
|---|---:|---:|
| DDR3 / DDR4 / DDR5 | 168 / 288 / 405 | 0 |
| LPDDR5 / LPDDR6 | 4 / 1 | 0 |
| HBM1 / HBM2 / HBM3 / HBM4 | 6 / 12 / 6 / 6 | HBM4 有 3 组 |
| GDDR6 / GDDR7 | 4 / 1 | 8 / 2 |
| 合计 | 901 | 13 |

13 组保留异常明细。GDDR6、GDDR7 涉及刷新或管理参数，HBM4 的 16000Mbps 预设涉及 nCWL、nRTW 或 nCCDR。无静默回退，无人为插值。LPDDR5X 未单独运行。

对每个可实例化组合检查五项关系。激活到读、激活到写、激活到单 bank 预充电、激活到全体预充电、全体刷新到激活。分别取最早预期门限前一 tick、门限、后一 tick，观测 C++ 的 timing_OK 和 ready。两列均为 011。总计 13,515 个探测点。占比最大的 DDR3/4/5 提供了 861 组，同一类同一代码路径高度相关。[逐配置 CSV](../results/v5/ramulator.csv)

- 先按上游命令首拍和尾拍语义转换。首拍间距为标称 tick 数加上前命令与后命令的持续时间差，差值要先换到 tick。HBM3/4 每 CK 为 2 个 tick。DDR5 ACT 与 PRE 的命令时长差会改变首拍边界。
- LPDDR5/6 分 ACT1、ACT2，以 ACT2 为时间锚。刷新检查先送 ACT1，再单独探测 ACT2。LPDDR6 使用短突发读写。只使用器件接口，不判断完整 CAS、WCK 训练或总线波形。未测命令总线冲突、持续刷新债务或控制器调度。
- 期望值部分读取模型自身的派生参数，所以这组检查验证了参数与调度行为的内部一致性。参数表即使抄错，五项检查也可能全过。只有上表 7 组有显式的跨实现比对。不同层次的结果禁止相加。

## 复现

可信源码编译和只读隔离运行分开。使用具备 Python 开发头文件、GCC 14、通用编译工具、curl、bubblewrap 和 libseccomp 的 Linux。脚本在全新目录解包，下载 CMake、nanobind、PyYAML、pytest 及两个带 SHA-256 校验的 C++ 依赖。Python 包版本固定，未锁所有传递依赖的二进制哈希。示例主控为 CPython 3.12。若重建，使用全新检出。不要复用候选提交的构建产物。

```bash
bash tools/v5/build_ram.sh
python3 tools/v5/ram_replay.py
```

第二条在只读隔离环境内执行原生 pytest 和探针，逐字比对 JSON 与 CSV。`python3 tools/standard.py audit` 可离线复核已存文件、所有组合计数和差分点，未重新编译或仿真。
