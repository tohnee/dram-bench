# 四组等复核成本试验操作规范

2026-12-20 · [判分器](../tools/v18/arms.py) · [合成数据与反例](../tests/test_v18_arms.py) · [逐裸片队列与跨轮独立性](cohort-v17.zh.md)

**当前证据**　DDR5、HBM3、HBM4 的四组企业记录都留空。没有已签收的企业在用规则、真实资深工程师答卷或同批人机协作记录。程序测试使用临时生成的样例和测试密钥。公开 DDR4 日志上的规则和模型回放不得填入企业四组。

## 一　同样本、同复核成本指什么

同一决策时点，四组各自面对同一份完整盲化名册，决定每颗裸片放行还是扣留复核。四组只做影子判定。生产线沿原有流程运行，试验结果不改变实际放行、复测或失效分析顺序。独立质量与失效分析团队对全体对象采用统一随访规则，结案后才向他们揭示四组判定。现场常规流程仍可能让不同对象的失效更易或更难被发现，需另查失访、替换与结案率。

| 组别 | 入组证据 | 额外限制 |
|---|---|---|
| `current_rule` | 实际部署版本、有效期、负责人和运行回执 | 逐片动作与 v0.17 主计划逐项一致 |
| `senior` | 资深工程师资格原件、本人签名和会话日志 | 独立完成，不得见模型建议 |
| `model` | 冻结模型版本、签名回执、用量和首答 | 按原始部署及执行凭证核实套餐、模型和预算 |
| `assisted` | 另一名有资质的资深工程师独立签名 | 仅在模型交卷后查看该份建议，绑定同一回执，不额外推理 |

**成本分母**　每颗裸片先登记独立核定的标准复核秒数。每个产品分别锁定预算。各组扣留对象的标准秒数之和必须精确等于该产品预算，且扣留数不超过原计划的 `hold_ppm` 比例。不同产品不得互相挪用预算。示例中两项各 30 秒与一项 60 秒占用同一复核成本。费率应从决策前的工序和工时历史取得，避免用事后实际失效或处置难度确定价格。

这里匹配的是**下游标准复核工作量**。`usage` 另报判定耗时、人工投入秒数和模型 tokens。协作计时从模型启动到工程师交卷，协作展示的模型用量和模型组共享，同一请求不重复计入全试验调用总量。实际工资、算力、设备停线、等待和现场支出仍需按企业真实账单核算。各组不得通过无用复核或事后补选对象凑足预算。若原有规则无法精确消耗冻结额度，保留整轮及不合格原因，另按原规则实际开销做非配对诊断，不发布这一轮的等额比较。

**独立性**　四组在相同对象上配对，两名工程师隔离，协作与纯模型共享建议。四份记录不能当成四个独立失效事件。另轮沿用 v0.17 已封存的下一份独立名册。建议将多名工程师按资历与产品经验分层后随机分配到两个人工条件，在互不重叠的新批次上平衡任务顺序。若两组始终各只有一位工程师，差异可能来自个人经验，无法估计协作本身的因果效果。

## 二　保管机执行顺序

在受控目录外安装仓库依赖。原件目录 `ROOT` 必须位于 Git 仓库之外。各阶段摘要由外部只追加的保管记录给出。新取摘要只能校验内容，不能替代在适当时点完成的封存。评测端不接收私钥，不发起推理，不上传任何数据。

```bash
# 公开状态和程序检查
PYTHONPATH=tools python3 -S -m v18.arms
PYTHONPATH=tools python3 -m unittest discover -s tests -p 'test_v18_arms.py'

# 以下仅在已授权隔离机执行
export PYTHONPATH=tools
python3 -m v18.arms "$ROOT" "$LEDGER" "$PROTOCOL"
python3 -m v18.arms "$ROOT" "$LEDGER" "$PROTOCOL" --input "$FEATURES_PATH" "$FEATURES_PIN"
python3 -m v18.arms "$ROOT" "$LEDGER" "$PROTOCOL" "$DECISION" "$BUNDLE"
python3 -m v18.arms "$ROOT" "$LEDGER" "$PROTOCOL" "$DECISION" "$BUNDLE" \
    "$ADJUDICATION" "$QA_PUBLIC" "$FA_PUBLIC"
```

1. **登记**　先完成 [v0.17 名册](cohort-v17.zh.md)。`LEDGER` 按原规程绑定全系列留出计划。另冻结 `arms-plan.json` 的摘要 `PROTOCOL`。`schema` 统一为 `dram-shadow-arms-v18`。每轮单独登记，保留所有已启动、失败或未完成轮次的原件和顺序。
2. **送题前**　用相对路径 `FEATURES_PATH` 和原件摘要 `FEATURES_PIN` 校验 `decision/` 内逐片特征。`feature_end ≤ known_at ≤ input_hour < decision_hour`。重复、缺片、越时或多列均拒绝。命令行只显示输入摘要。隔离机保管程序通过 `v18.arms.project(root, ledger_pin, protocol_pin, {"file": path, "sha256": pin})` 在内存取得统一题面。题面含随机别名、产品族、数值特征、工时及判定条件。不得分发别名映射、历史工单、结局或服务凭证。
3. **锁定答卷**　`DECISION` 来自 v0.17 决策，`BUNDLE` 来自 `arms-bundle.json`。按原件重建题面，对照四份回执的输入摘要、版本、时间、预算、逐片判定及独立计量记录。决策校验无需读取结案文件，也不提供分数。
4. **结案**　`ADJUDICATION` 按原队列绑定独立结案、全体随访清单和工单。使用外部确认的 QA 与 FA 公钥验证 `series-review.json` 和四组附加签审 `arms-review.json`。两套都通过才出聚合诊断。下一轮的来源账本由 [v0.17 结案步骤](cohort-v17.zh.md)独占创建。另在外部为每轮登记 `PROTOCOL`、`BUNDLE`、两份签审原件和执行状态，禁止只汇总获胜轮次。

## 三　附加文件与凭证

JSON 使用 [encode](../tools/v6/seal.py) 规范编码。原件引用都含 `file` 和原始字节 `sha256`，相对路径按阶段分开。签名为 Ed25519 的十六进制表示。工时和时间均为非负整数，小时与秒起点必须相同。可执行示例见 [Trial](../tests/test_v18_arms.py)。

| 文件 | 字段与约束 |
|---|---|
| `arms-plan.json` | `schema ledger_sha256 shadow_only input_hour min_lead_hours review_source credentials max_human_seconds max_model_tokens`。要求影子模式，预警最低小时数在 1 至预测窗长度内 |
| `arms-enrolled/` 价格与名单 | `review_source` 指向 `unit budgets roster`。单位为 `review_seconds`。预算按产品登记，每行 `die alias seconds`。别名采用独立随机的 64 位十六进制串，不得重用实物代号 |
| `arms-enrolled/` 资质 | `credentials` 按四组键引用 `role principal key qualification valid_from valid_until original`。负责人代号、签名公钥必须互不重复。资格分别为 `deployed_rule`、`senior_engineer` 或 `frozen_model`。有效期覆盖登记至决策。`original` 再指向底层凭证 |
| `arms-bundle.json` | `schema protocol_sha256 decision_sha256 receipts`。末项按四组键引用已签名回执 |
| `arms-decided/` 回执 | `payload signature`。对 `encode(payload)` 签名。内容字段为 `schema role protocol_sha256 input_sha256 advice_sha256 start_second finish_second human_seconds model_tokens session actions usage_source`。`actions` 全量列出 `alias release`，真表示放行。协作组 `advice_sha256` 为完整模型回执原件摘要，其他组为 null |
| `arms-decided/` 计量 | `usage_source` 引用独立计量记录。逐项核对 `role input_sha256 advice_sha256 session start_second finish_second human_seconds model_tokens actions_sha256 review_seconds principal`。仅模型组登记推理 tokens，协作组原始记录为零，仅关联既有请求 |
| `arms-review.json` | `QA FA surveillance`。两位复核人分别对 `encode(approval(role, bundle_pin, adjudication_pin, surveillance_pin))` 签名。`surveillance` 为下列原件引用 |
| `arms-outcome/` 随访核查 | `protocol_sha256 followup_sha256 concealed_until_hour uniform_followup no_trial_intervention reviewers original`。绑定入组原协议和全员随访清单。须确认统一随访、试验无干预、隐蔽至少持续到结案统计时点。`reviewers` 含 QA、FA 身份代号。四组负责人和两位复核人须六人分离，公钥独立。`original` 指向现场核查凭证 |

## 四　漏失、误放及预警的统计口径

对每个产品单独统计，并按首次风险、复发、历史未知拆分。执行 v0.17 的时间窗，决策时刻不含，观察期右端点含。仅取窗内经确认的失效。先按裸片去重，再按批号、晶圆、载体、母事件或共同暴露的传递关联归簇。连接多个产品或多个既往状态的簇可能在不同分表出现，表间不能相加。

| 指标 | 判分口径 |
|---|---|
| 裸片漏失率 | 放行且确认为失效的裸片数除以全部已确认失效裸片数 |
| 裸片误放率 | `escape_fraction_known_released` 只用结局明确的放行裸片。`risk_interval` 分母含所有放行裸片，未明者全好与全坏分别给出两端 |
| 簇漏失率 | 同一簇中任一确认失效裸片被放行就计一次漏失。分母为含确认失效的簇数。仅放行同簇的健康成员不计漏失 |
| 簇误放区间 | 分母为至少放行一颗裸片的簇。下端计确认漏失簇，上端再纳入有未明放行成员的簇，重合只算一次 |
| 有效提前预警 | 必须截获簇内所有已确认失效裸片，并达到 `min_lead_hours`。提前量为决策时刻到该簇最早记录失效小时的差。达标分母含全部已确认失效簇 |
| 补充指标 | 仅截获簇的提前量中位数、漏失记零的每失效簇平均提前量、扣留健康裸片比例、关键失效误放数及四组六种两两不一致计数 |

`miss_sensitivity` 允许未明结局改变分子和分母。下端把有未明扣留成员的额外簇视为失效，未明放行者视为健康。上端把有未明放行成员的簇视为漏失，并将新失效簇计入分母。这些是结局赋值情景。分母为零则返回 null。提前量从统一生效时点计算，未使用事后结案时间，也未推算物理缺陷的真实起始时刻。

**证据限制**　签名和摘要只能验证提供的材料之间是否一致。身份授权、工时价格是否合理、是否存在未登记暴露、访视选择偏差、真实时间及平台账单都需要独立核查。测试程序不授予生产放行、企业验收或模型排名资格。

## 五　给两位工程师的离线答卷

[答卷工具](../tools/v18/arms_form.py)与[端到端测试](../tests/test_v18_arms_form.py)均不联网。两人各有独立账户和私有工作目录。只有保管人运行 `prepare`。工程师机器只拿到本组文件和由受信保管登记单独传递的文件摘要，不得挂载原件目录、另一组目录或结案系统。工具校验输入和分配记录，人员隔离、时间戳与文件访问权由现场控制。文件都放在仓库外。

### 保管人制卷

```bash
export PYTHONPATH=tools

# 独立组在模型交卷前即可制卷。此路径不读模型建议。
python3 -m v18.arms_form prepare senior "$ROOT" "$LEDGER" "$PROTOCOL" \
  "$FEATURES_PATH" "$FEATURES_PIN" "$SENIOR_FORM"

# 协作组须先取得本次已锁定的模型回执及其独立计量记录。
python3 -m v18.arms_form prepare assisted "$ROOT" "$LEDGER" "$PROTOCOL" \
  "$FEATURES_PATH" "$FEATURES_PIN" "$ASSISTED_FORM" \
  --model "$MODEL_RECEIPT_PATH" "$MODEL_RECEIPT_PIN"
```

两份卷共用同一题面摘要。独立组拒绝携带模型回执。协作组须先核实模型签名、输入、预算、时钟、计量及全员动作。模型回执使用规范编码，签名中引用的计量文件名仅允许 `arms-decided/log-model` 或 `arms-decided/model-usage.json`，避免路径泄露身份。协作卷保留可离线复验的签名回执，不附加模型操作者的资质原件、真实裸片号、计量原件或结案信息。每组的 `form_sha256` 由制卷命令打印，绑定本组受试人公钥指纹。保管人须分别登记、确认接收人并留存交接记录，不能由受试人自行重算预期摘要。

### 工程师填写和检查

将 `ROLE` 设置为本组的 `senior` 或 `assisted`。`FORM` 和 `PIN` 取自保管人，`ANSWERS` 与 `DRAFT` 为两个尚不存在的新文件名。全程使用现场批准的离线编辑器与计时设备。

```bash
export PYTHONPATH=tools
python3 -m v18.arms_form view "$ROLE" "$FORM" "$PIN" "$ANSWERS"
# 用离线编辑器逐条填写 ANSWERS 后，可反复检查预算
python3 -m v18.arms_form check "$ROLE" "$FORM" "$PIN" "$ANSWERS"
python3 -m v18.arms_form draft "$ROLE" "$FORM" "$PIN" "$ANSWERS" "$DRAFT"
```

- `view` 生成空白 JSON，显示匿名对象、各列值、可复核秒数、人工限时及各产品预算。协作版在本地再验模型签名后显示按 `alias` 对应的建议。所有 `release` 初始均为 `null`，不预填模型选择。
- 工程师只改每个 `release`，填 `true` 表示放行，`false` 表示扣留。保留全部别名和 `form_sha256`。`check` 显示每个产品未答数、扣留量、上限、已占秒数及剩余秒数。负数表示超支。删行、重复别名、数字代替布尔值、换卷或伪造回执都会失败。
- 所有问题明确回答且各产品符合预算时才可 `draft`。新建文件权限为 0600，不覆盖已有文件。草稿保留 `actions`、题面和建议摘要，标记 `unsigned=true`。它不能作为签名回执直接导入。现场受控系统须据此绑定真实的身份、计时、会话、用量和签名，再按第三节交卷。工具不代签、不生成计量记录、不查看结案、不反馈正确率。

若设备无法隔离、答卷超时、签名不符、答卷缺失或出现共同阅卷，登记该轮不合格。程序不能自行证明工程师身份、资历和实际未接触材料，也不能替代受控机的访问策略。
