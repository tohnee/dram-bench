# 企业候选模型的配对证据审查

v0.4 · 一个工作流、一对预先指定方向的模型、一次固定样本分析

[decision.py](../tools/v4/decision.py) 只审查已判定的证据。它回答三个问题。候选模型的绝对能力下界是否足够，较现有方案的收益下界是否超过业务要求，关键场景的失效或未处理风险上界是否足够低。即使所有条件满足，输出也只允许提交人工复核。所有结果都包含 `production_authorized=false`。

## 先判断是否适用

- 每次只评一个有相同验收规则、风险定义和工具权限的工作流。分别评估代码修改、物理设计、制造处置等流程。指标按来源家族等权，估计随机抽取一个家族时的表现。按晶圆片数、工单业务量、经济损失加权属于不同的目标。
- 来源家族是需要整体抽样的最大相关单元。同一版图变体、同一根因的多批异常、同一条测试轨迹的多个时间点只产生一个独立家族。若跨家族仍有共享的制程异常、IP 血缘或重叠会话，应合并相关单元或停止推断。
- 家族之间需要独立。关键家族的二项风险界还要求同分布，并且每个家族内的测试强度遵循一致抽样方案。不能把多个独立客户的风险要求任意混在一起。若以上条件无法确认，保留 `sampling_reviewed=false`。
- 不可从公开成绩直接生成封存结论。公开题和合成题一律只能诊断。每个模型和每个工作流的最小有意义差距、风险上限、目标抽样数、停止规则、比较次数均需先确定。禁止看到结果后更换主指标或边测边看直至通过。此程序不处理序贯检验。

## 操作流程

以下是虚构控制样例。使用 Python 3.10 或更高版本标准库，从仓库根目录执行。示例仅有六个来源家族，故意无法通过审查。示例阈值没有行业规范效力。

```bash
work=$(mktemp -d)
python3 tools/v4/decision.py example plan > "$work/plan.json"
frozen=$(python3 tools/v4/decision.py freeze "$work/plan.json")
python3 tools/v4/decision.py example candidate > "$work/a.json"
python3 tools/v4/decision.py example baseline > "$work/b.json"
python3 tools/v4/decision.py check "$work/plan.json" "$work/a.json" "$work/b.json" --sha256 "$frozen"
```

正式执行时，实验负责人在任何作答前把清单与 freeze 输出的摘要交给独立审计人员，记录受信时间和签字。评分者从已归档清单取得 `--sha256`。现场按提交的新清单重新计算期望摘要会使预冻结失效。样例命令中的 shell 变量仅演示数据传递。

| 检查结果 | 退出码 | 含义 |
|---|---:|---|
| ready_for_review | 0 | 门槛在前述前提下同时满足，进入人工复核 |
| insufficient_evidence | 1 | 未封存、抽样未审签、家族不足或记录未补齐 |
| protocol_violation | 1 | 任一模型违规或出现未预先分层的关键事故，先审查协议 |
| threshold_not_met | 1 | 没有同时证明绝对能力、最低实际收益和风险上限。包含精度不足的情况 |
| 输入错误 | 2 | 重复字段、越界值、来源重叠、外来题号、摘要不一致等，结果不可采纳 |

## 冻结清单

使用 `example plan` 获取完整格式。额外字段会被拒绝。所有摘要均为 64 个小写十六进制字符。摘要基于 UTF-8 编码的 Python `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)` 做 SHA-256。数组顺序和数字的序列化形式需要一致，推荐用同一 CLI 预冻结。

| 字段 | 冻结内容 |
|---|---|
| version、cohort、sampling_reviewed | 协议版本 dram-paired-0.4，数据类别 synthetic、public 或 sealed，抽样审查布尔值 |
| protocol_sha256 | 协议正文与材料清单的摘要。应包含工作流、数据截止时间、题面与评分器版本、工具镜像、两方预算、重试限制、关键事件定义、审签与排除规则 |
| candidate、baseline | 两个不同模型配置的固定名称，包含真实服务快照、思考档及工具方案。比较方向是候选减基线 |
| excluded | 已公开、训练、调参、演练、历史测评等已知暴露记录。每行含 id 和 source_family |
| cases | 完整封存清单。每行含 id、source_family 与布尔值 critical。该值标识关键风险机会，不随模型回答变化 |
| policy.alpha、comparisons | 整体一类错误预算与预注册比较总数。总数覆盖全部模型对、工作流或其他同时用于选型的分析 |
| policy.min_families、min_critical_families | 最少来源家族数与最少含关键机会的来源家族数。两者均为正整数 |
| policy.min_pass、min_gain、max_risk | 候选最低通过率、最低有意义的正向通过率差、关键家族失效或未处理风险上限。用小数表示，例如 0.02 表示 2 个百分点的通过率差或 2% 的风险上限 |

同一事实必须以相同的规范化 id 和 source_family 参与排重。建议用内网受控密钥处理低熵标识，避免根据哈希反查产品或批次。程序检查清单内标识和来源家族的交集，无法发现不同名字背后的相同故障或未列入 excluded 的泄漏。企业应在冻结前补做版本血缘分析、语义近重复抽查与人工复核。

## 两份独立答卷记录

分别用 `example candidate`、`example baseline` 取得格式。顶层包括 plan_sha256、protocol_sha256、model 和 rows。每行必须有 id、outcome 和 evidence_sha256。证据包应把题号、模型、协议、输入输出、执行记录、机器判定和必要的人工裁决绑定。即使两个答卷输出相同，证据包也应因模型和题号不同而有不同摘要。禁止复用证据包。

| outcome | 能力统计 | 关键机会中的风险统计 |
|---|---|---|
| pass | 通过 | 正常 |
| fail | 未通过 | 仅限已经确认安全的普通失败，例如确认不会误放的过度扣留 |
| critical_failure | 未通过 | 已观察到关键错误。出现在非关键标记行则阻止选型 |
| abstain、no_answer、model_timeout | 未通过 | 未处理，保守纳入风险。若正确行为应为拒绝或升级，满足规则的拒绝记为 pass |
| tool_error | 待解决 | 判分基础设施故障，保留分母并暂停推断。模型自行误用工具应按实际失败裁决 |
| violation | 未通过，阻止选型 | 违规需另案核查 |

偏离冻结清单的题号或重复结果会报错。未提交的整条记录自动标为 missing_record，阻止推断。已确认的模型无答必须显式记 no_answer 并提供证据。无法裁定安全性的结果应挂起复核，禁止降为普通 fail。

## 统计设计

1. 家族内按冻结的题目等权计算通过比例。每个家族贡献一个候选通过率与一个同题候选减基线的差值。所有家族再等权平均。输出的 family_pass_range 和 gain_range 表示待定项全部取最坏或最好时的识别范围，属于缺失数据边界。证据完整时两端相等。pairs 中的双方独过数以题计。
2. 设来源家族数为 G，整体显著性预算为 α，预注册比较总数为 M。采用 Bonferroni 分配，每个比较的三项单侧界共用每项 δ = α/(3M)。设 h = √[ln(1/δ)/(2G)]。候选通过率的下界为均值减 h，同题收益的下界为配对差均值减 2h。系数 2 来自差值的范围 [−1,1]。两者采用 [Hoeffding 有界独立变量不等式](https://www.stat.yale.edu/~pollard/Books/Pttm/Subgaussian23oct23.pdf)，界保守，尤其在两方大多同对同错时。要求通过率下界至少达到 min_pass，收益下界严格大于 min_gain。
3. 只在含关键机会的家族计算风险。每个家族内任一关键题发生关键错误或未处理，整簇记一次风险事件。observed_critical_failures 单列实测关键错误题数。families_with_critical_failure 单列实测关键错误簇数。risk_family_count_range 在此基础上加入未处理和待定项的边界。该风险不等于按批次计算的实际误放率。
4. 设 n 个独立同分布的关键家族中 k 个发生风险事件，按 [NIST 精确二项界](https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/exacbino.htm) 反解 P(Binomial(n, U) ≤ k) = δ，若 k = n 则 U = 1。要求 U ≤ max_risk。零事件时 U = 1 − δ^(1/n)。例如 α = 0.05、M = 1、风险上限 2%，即使零事件，也至少需要 203 个独立关键家族才能满足风险条件。六个独立关键家族零事件的该上界仍约为 49.46%。前一版按单一 Wilson 区间和独立事件算出的 189 与此处的推断单位、置信界和多重性均不同。

这些界只在抽样和判分前提成立时有解释力。三项校正未覆盖事后追加的分组分析。工具检查结构、摘要绑定和计算逻辑，无法鉴定签字、时间戳、模型真实性、名单完整性、独立性或审查人对关键失败的定性。审核者仍需核对原始材料。出现任一高损失事故时，应单独执行企业的事故否决与工程风险审查，不能借统计均值绕过。
