# DRAM 命令时序诊断 v5

**JEDEC 覆盖未完成。** 本模块只检验模型能否按给定规则判断一串命令，逐行找出全部违规原因。配置 `DB-SYN-2R4G2B-1` 的参数和冲突处理方式均为本项目合成，未绑定任何 JEDEC 文档、器件或速度档。`official_clause_coverage=null` 表示缺少经核准的适用条款分母，`jedec_compliance=false` 表示本模块不能提供合规证明。公开题只用于诊断，禁止用其替代保密评测、DRAMBench 原生得分或芯片验证签核。

## 如何复现

在仓库根目录用 Python 3 标准库执行。导出目录须为新目录，以免旧题混入。

```bash
python3 tools/v5/timing.py audit
python3 -m unittest discover -s tests -p 'test_timing_v5.py'
python3 tools/v5/timing.py export runs/timing-input
```

每个 JSON 文件只含 `id` 和 `prompt`。调度端留存 ID，逐题向被测模型发送完整的 `prompt`，每次使用新上下文。避免暴露仓库、参考实现、其他题目或评分反馈。ID 由配置名和事件序列的 SHA-256 截取前 24 位十六进制字符生成，用于对齐记录。公开题可能已被见过，散列无法消除污染。

收集每题答案后，用实际 ID 替换下面的示例键。`violations` 只列违规行，行号从 1 开始，规则名区分大小写。合法轨迹交空列表。行和标签的顺序任意，禁止重复、未知标签、额外字段及越界行号。

```json
{
  "example_id_a": {"violations": [[2, ["tRCD", "ROW_MISS"]]]},
  "example_id_b": {"violations": []}
}
```

```bash
python3 tools/v5/timing.py grade runs/timing-answers.json > runs/timing-score.json
```

[实现](../tools/v5/timing.py)公开 `cases()`、`grade(case, answer)`、`score(answers)` 和 `audit()`。其中 `cases()` 供调度和评分使用，额外包含家族与分组信息。`score` 和导出命令会先运行审计。`grade` 命令拒绝未知 ID 和重复 JSON 键。缺答按失败计入固定分母。

## 命令模型

单条共享命令总线，2 个 rank，每个 rank 有 4 个 bank group，每组 2 个 bank，共 16 个 bank，初始全部关闭。事件为 `[cycle,command,rank,group,bank,row]`，时刻为非负整数，按输入顺序非递减。地址从 0 开始，行号范围 0–65535。`PRE` 的行号为 −1，`PREA` 和 `REFab` 的组、bank 和行号均为 −1。`RD/WR` 所附行号是控制器期望命中的行，供诊断使用，不模拟真实 CA 编码。

| 条件 | 判定 |
| --- | --- |
| 同周期已有命令获准，包括其他 rank | `CA_BUSY` |
| `ACT` 指向已打开的 bank | `ALREADY_OPEN` |
| `RD/WR/PRE` 指向关闭的 bank | `NEED_OPEN` |
| `RD/WR` 指向已打开 bank 的其他行 | `ROW_MISS` |
| `REFab` 所在 rank 仍有 bank 打开 | `NEED_CLOSED` |

每次同时检查全部适用规则，包括非相邻的已接受命令。每行同名违规只报一次。任一违规会拒绝整条命令，不改变状态、不刷新计时器、不占用总线。因此同周期可以再次尝试。获准的 `ACT` 打开目标行，`PRE` 关闭一个 bank，`PREA` 原子地关闭指定 rank 内当前打开的所有 bank。对已关闭的 bank，`PREA` 不重启预充电计时。全关时可发 `PREA`，仍须满足总线和刷新限制。本处理方式定义了可重放的调度器，不能推断芯片收到非法命令时的行为。

所有时间以时钟周期计，恰好达到下限视为满足。读延迟 `RL=11`、写延迟 `WL=8`、突发占用 `BURST=4`。同一 rank 内，S 表示不同组，L 表示同组。

| 命令关系 | 规则及参数 | 最小发令间隔 |
| --- | --- | --- |
| 同 bank ACT → RD 或 WR | tRCD | 10 |
| ACT → 该 bank 的 PRE 或 PREA | tRAS | 24 |
| 有效预充电 → 该 bank ACT 或本 rank REFab | tRP | 10 |
| 同 bank ACT → ACT | tRC | 36，独立于 tRAS + tRP |
| 同 rank 不同 bank ACT → ACT | tRRD_S / tRRD_L | 4 / 7 |
| 每个 rank 滚动连续五次 ACT 中首条 → 第五条 | tFAW | 19 |
| 同 rank RD → RD 或 WR → WR，含同 bank | tCCD_S / tCCD_L | 4 / 6 |
| 同 rank WR → RD | tWTR_S = 3 / tWTR_L = 6 | WL + BURST + tWTR，即 15 / 18 |
| 同 rank RD → WR | tRTW = 2 | RL + BURST + tRTW − WL，即 9 |
| 跨 rank，前后均为 RD 或 WR | tRTRS = 2 | 数据起点至少相隔 BURST + tRTRS = 6。发令间隔同方向 6，读转写 9，写转读 3 |
| WR → 该 bank 的 PRE 或 PREA | tWR = 12 | WL + BURST + tWR，即 24 |
| RD → 该 bank 的 PRE 或 PREA | tRTP | 6 |
| REFab → 同 rank 任意命令 | tRFC | 44 |

例如，某 bank 在第 0 拍激活、第 24 拍预充电，第 34 拍再次激活时已满足 tRP，仍违反 tRC。若第 34 拍的尝试被拒绝，第 36 拍重试即可。对这类案例，只检查相邻两条命令会漏报。

## 审计证据及得分解释

| 项目 | 固定规模 | 检验目标 |
| --- | ---: | --- |
| 计时边界 | 29 组 × 3 = 87 条 | 下限前一拍、恰好下限、后一拍 |
| 状态和总线冲突 | 5 组 × 2 = 10 条 | 各一条合法与非法对照 |
| 混合轨迹 | 12 条 | 非相邻约束、多原因、拒绝后重试、跨 rank 隔离 |
| 合计 | 109 条，389 次发令尝试 | 66 条合法、43 条非法，54 个违规行中 10 行含多种原因 |

边界和状态题的预期标签由人工设定的测试点给出，混合题逐行列出预期。主判定器 `diagnose` 向后续命令传播最早可用时刻，第二判定器 `scan` 回扫获准的历史命令。审计要求两者与固定预期全部一致。再逐一关闭 16 个计时标签和 5 个状态标签，要求每个变异体至少有一条原本仅触发该标签的轨迹被错误放行。当前这 **21 个单规则省略变异体全部检出**。这只验证特定遗漏，不能证明参数、实现或规则组合全部正确。两套实现共用假设，尚需独立专家复核。

[回归测试](../tests/test_timing_v5.py)另含固定种子的 160 × 64 次发令差分检查、时间平移、地址置换、跨 rank 数据突发边界及评分异常输入。这些自动检查不计入模型题量，`audit` 的 `model_score=null` 表示未测模型。

严格得分要求整条轨迹的违规行和标签集合均完全一致。逐题总分之外，应同时披露以下指标。

- `by_legality` 分列合法和非法轨迹。永远答“合法”即可得到 66/109（60.55%），在非法轨迹上为 0/43。
- `all_pass_groups` 统计 46 个相关案例组中全部答对的组数。相邻边界共享前缀，不能将 109 条视为独立工程样本计算选型置信度。
- `missed_trace` 仅统计格式有效且漏掉至少一个违规行的轨迹数。命中行但漏标签计入 `wrong_rules`。`invalid_or_missing` 单列格式错误和缺答，不能据此宣称零风险。
- `by_family` 分列三类任务，便于区分边界计算错误和混合场景失误。各类分数均限于本配置。

## 从公开练习走向规范验证

本模块尚未覆盖速度档和温度条件、ns 与 nCK 双重约束、刷新期限及推迟预算、分 bank 刷新、自动预充电、自刷新和低功耗切换、模式寄存器、训练、ODT、WCK、堆叠拓扑及引脚波形。也未验证模型从规范提取规则、生成 SVA 或在 RTL 仿真中定位缺陷的能力。

后续须按产品族分别锁定获授权的标准编号、修订版、勘误和适用器件配置。由两名独立评审者建立条款与条件清单，记录排除理由，逐项关联正反例、复合状态、故障注入和仿真证据。明确分母后分别公布适用规则覆盖、条件组合覆盖和变异检出率。正式评测另需隔离未公开的配置与轨迹，使用独立验证模型交叉检查，保留工具版本、随机种子、原始输出和复核记录。
