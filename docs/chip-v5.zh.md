# Build-A-Chip-Bench 接入审计与 DRAM 仲裁器物理回归

2026-12-17 核验。**官方任务执行 0/20，官方得分缺测。** 本仓库完成公开资料核验，以及一项原创、公开答案的工程回归。两者不计入模型排行。回归中同一块电路在布线器报告零违规时，独立 GDS 检查仍发现一条阱几何违规。补齐填充单元后该违规消失。

## 官方资料可支持的结论

[研究说明](https://chipagents.ai/research/build-a-chip-bench)描述从工作负载和架构设计到 RTL、验证、实现和 GDS 的任务。隐藏验证 IP 检查功能，物理门槛包括可布通性、保持时间及 DRC。通过条件要在**同一任务同一次提交**上同时成立，才有资格评估其 PPA。功能通过率乘以 GDS 通过率无法还原联合通过率。

[公开榜单](https://chipagents.ai/research/build-a-chip-bench-leaderboard)使用 OpenCode，每题上限 72 小时，分母为完整 20 题。失败题计零。我们从页面关联的[聚合数据](https://chipagents.ai/redesign/bacb-leaderboard-data.js)核对了 14 条互异记录，8 条带成本估算标记，2 条通过数为零。脚本按固定结构读取文本，不执行页面脚本。它检查题数、时限、得分与通过数上界的一致性，无法从聚合记录还原单题判分、置信区间、失败模式或跨模型配对差异。

本次核验未发现允许二次分发的完整 20 题、隐藏 VIP、逐题运行日志、评分脚本和 PPA 标定包。榜单提供联系研究团队评测自有模型的入口。公开论文表格与动态榜按各自日期和配置保存，禁止合并同名项。榜上的 Astra 6 无法据此确认是 GPT-6.3 Astra Max。需要获得任务版本、模型快照、代理及工具配置、逐题配对标识与许可后，才具备正式比较的条件。

## 独立复现的工程回归

设计是组合逻辑四 bank 请求仲裁器。每个 bank 输入请求、可用及行命中，另有两位轮转起点和一位紧急刷新阻塞。阻塞时全部禁止发放。否则按可发请求、行命中优先、从指定起点轮转的顺序，产生至多一位有效的授权。可用性由上游给出，未在电路内实现 JEDEC 时序状态机。

| 回归 | 观测 | 判定依据 |
|---|---|---|
| Python 独立参考与 Icarus RTL | 32,768 组二值输入全部一致 | 穷举 15 位输入，未知输出也判错 |
| 故意移除紧急刷新阻塞 | 11,200 组错误 | 刷新优先级错误能被检测 |
| Yosys 和 ABC 映射后门级仿真 | 32,768 组全部一致 | 由 Liberty 生成单元模型，零延迟复核 |
| OpenSTA 布线前最大路径 | 2 ns 预算余量 +1.50327 ns，0.001 ns 压力对照余量 −0.49573 ns | 典型角，输入转换 20 ps，输出负载 10 fF |
| OpenROAD 布局布线 | 62 个逻辑单元，映射面积 67.298 µm²，最终路由 DRC 为 0 | 检查放置、布通、最终违规计数及报告 |
| 未填充 GDS | KLayout 检出 1 条 WELL.4 | 布线器零违规不足以证明完整物理检查已通过 |
| 插入 260 个标准填充单元并复检放置 | 同一规则集检出 0 条 | 未更改检查规则，未使用豁免 |
| 向修复版注入 20 nm 宽的 M1 图形 | 同一规则集检出 1 条 METAL1.1 | 验证金属最小宽度检查具有检错能力 |

KLayout 分开读入 DEF 与标准单元 GDS，按数据库单位换算并合并，再回读检查顶层、40 µm × 40 µm 边界、引用单元和金属层。三次检查均使用同一份锁定的 [ORFS FreePDK45 规则](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/blob/eeab674a2d536987651b9409ca5a5002d3c259bf/flow/platforms/nangate45/drc/FreePDK45_drc.py)。调用原始规则入口，执行线程设为 1，检查 FEOL、BEOL、网格和天线四个阶段并回读报告。任何一个对照结果偏离预期，脚本都会停止并提示复查。

**能力边界。** 这是一项可重复的工具链检查，公开参考实现和变异体，独立设计样本数为 1。32,768 个向量不能充当独立工程题，也无法估算模型通过率。该组合模块没有时钟树或保持时间验证。无供电网络签核、提取后多角 STA、LVS、功耗测量或工厂规则保证。不得将零违规解释为可流片，不得将此控制项目用于评估 DRAM 器件、存储阵列、工艺或量产良率。

## 复现和来源管理

在 Debian 13 amd64 上按[已有环境手册](reproduce-v3.zh.md)准备基础依赖、虚拟环境和 bubblewrap。从仓库根目录执行以下命令。仅在具有相应库及工具使用权限的环境中执行。

```bash
python3 -m pip install -r containers/v3-host.txt
python3 tools/probench.py fetch trial
bash containers/v3-bootstrap.sh
python3 tools/v5/chip.py fetch
python3 tools/v5/chip.py run
python3 tests/test_chip_v5.py
```

- [输入锁](../data/v5/chip-lock.json)包含 3 项官方资料、10 项控制实验依赖的来源、长度和 SHA-256，以及已有 SiliconBench 三个库文件、四个工具二进制和 KLayout 版本。校验过后在隔离工作进程内运行控制项目，不调用模型接口。
- [运行脚本](../tools/v5/chip.py)的 `evidence` 命令单独核验已缓存网页。动态榜或网站内容变化时，下载会拒绝与锁不一致的字节。若缺少历史快照，可单独运行 `fetch-control` 和 `control` 重做工程实验，不依赖榜单。
- [结果](../results/v5/chip.json)绑定输入锁和脚本摘要。本地控制日志保存在 `vault/v5/chip/control.log`。临时 DEF、GDS 和规则报告在沙箱退出时销毁。若工具版本改变或布线出现差异，应复查日志及对照，不得放宽规则后沿用原版记录。
- 网站内容和榜单原文仅作本地核验。ORFS 平台目录有独立 [LICENSE](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts/blob/eeab674a2d536987651b9409ca5a5002d3c259bf/flow/platforms/nangate45/LICENSE)，DRC 规则含 GPLv3 声明。OpenROAD 包、ABC 软件包及其依赖另有各自声明。[SiliconBench 固定版本](https://github.com/hkust-zhiyao/SiliconBench/tree/00013f96c553e33902b1dfb569c1933facf8bf05/environments/pdk/Nangate45)内的 Nangate Liberty 文件头包含使用限制。项目许可不覆盖这些独立材料。仓库只分发自写代码、来源锁和派生统计，不镜像网站、库、二进制或版图。
