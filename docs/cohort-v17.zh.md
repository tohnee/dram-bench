# 跨批逐裸片队列的受控入组与结案

**企业验收待核。** 目前仅在临时目录生成合成原件、测试密钥和签审记录，验证数据约束及判分。DDR5、HBM3、HBM4 三种产品的真实受控队列均未提供。程序不确认工单真实性、来源独立性、未曝光性或可信时间，也不授予排名和生产放行资格。

## 使用顺序

在隔离机上运行 [cohort.py](../tools/v17/cohort.py)，原件目录 `$ROOT` 必须位于代码仓库之外。依次从外部只追加的保管记录中获取摘要。禁止把原件、稳定标识、台账或签名密钥上传仓库或模型服务。

```bash
source tools/v7/local.sh
python -m unittest discover -s tests -p 'test_v17_cohort.py'
python -m v17.cohort "$ROOT" "$LEDGER"
python -m v17.cohort "$ROOT" "$LEDGER" "$DECISION"
python -m v17.cohort "$ROOT" "$LEDGER" "$DECISION" "$ADJUDICATION" "$QA_PUBLIC" "$FA_PUBLIC" --stage-next
```

| 时间 | 本次可见材料 | 验证与输出 |
|---|---|---|
| 开发截止后、决策前 | `ledger.json`、`enrollment.json` 和 `enrolled/` | 复核全系列预留、当前名册、开发历史及阈值，只返回阶段和轮号 |
| 决策锁定时 | 增加 `decision.json`、`plan.json` 和 `decision/` | 逐裸片核验输入、已知时间、历史和动作。尚无成绩 |
| 观察窗结束、独立复核后 | 增加 `adjudication.json`、`series-review.json` 和 `outcome/` | 校验双签和结案证据，输出当轮聚合诊断和已完成轮数矩阵 |

第三步默认只读。`--stage-next` 在受控目录独占创建权限 0600 的 `next-ledger.json`，不会覆盖旧文件。保管方校对 `next_ledger_sha256`，确认前一摘要仍是唯一有效链头，登记新摘要后才能把新文件作为下一轮的 `ledger.json`。后轮入组需晚于前轮结案。若原件迟到、时钟交叠或中途撤回，停止该链，登记全部已曝光来源，保留缺测原因，禁止抽掉失败轮后回填。工具无法代替外部时间戳、并发写入控制或阻止保管人回滚链头。

## 受控数据契约

[合成构造器 Cut](../tests/test_v17_cohort.py) 给出逐文件可执行样例。底层沿用 [v16 受控入口](field-v16.zh.md) 的时间窗、工单投影、来源复核及分轨要求。每个原件引用都含 `file` 和 `sha256`，使用阶段目录下相对路径。摘要为原始字节 SHA-256 小写十六进制，台账文件须用 `v11.core.encode` 规范编码。系列标记 `schema` 固定为 `dram-cohort-series-v17`。三次调用的输入摘要需事前外部留存，现场从待验文件重算摘要只能检查内部一致性。

| 对象 | 必填信息与依赖 |
|---|---|
| `ledger.json` | `schema namespace exposed slots closed`。`namespace` 固定来源命名域，`exposed` 纳入旧版本、调试、公开或历史接触的来源键。首次 `closed` 为空，以后由程序追加前序摘要、两项签审摘要、结案时点和开发、测试事件键 |
| 每个 `slots` 条目 | `track products enrollment_sha256 enrolled_hour decision_hour dev test`。首轮前按顺序锁定未来所有轮的名册摘要、产品、时点及两侧物理键。键列表及产品列表升序去重。任何测试来源不得跨轮重用或进入任一开发集，开发来源允许仅在开发侧重用 |
| `enrollment.json` | `schema namespace enrolled_hour frame identities_source development_source columns hold_ppm escape_ppm miss_ppm`。`frame` 为 v16 计划去掉 `history_source decisions`，包含全员名册、授权和协议原件引用。三个阈值分别限制扣留比例、放行组件中发生误放的比例、失效组件中发生误放的比例，单位为百万分之一 |
| `identities_source` | 每行 `die keys`。`keys` 提供 `die wafer lot carrier` 的稳定来源键，每类原名和键一一对应。工单里的 `parent exposure` 也直接使用稳定键。来源端按全局原始标识分类型分配 64 位十六进制形式的保密代号，跨轮不得换盐或按显示名重算 |
| `development_source` | 每个开发裸片一行 `die stop_hour complete observations`，无工单也须列出。观测含 `hour known_at truth parent exposure`，须在训练截止前已知。结案阶段不得追加开发标签或修改开发观察终点 |
| `decision.json` | `schema ledger_sha256 enrollment_sha256 plan_sha256 features_source`。`plan.json` 为含必选历史的 v16 决策计划。只允许名册中的 `prior_failure` 随新证据变化，变更后附 `decision/` 下的新名册原件。分别按入组、决策时点的 `known_at` 重算历史 |
| `features_source` | 每个测试裸片一行 `die feature_end known_at features`，特征与原决策快照逐值相同。入组时按顺序冻结 `columns`，允许 `cells_tested ecc_corrected retest_count fail_bit_count cycles hours_in_service` 的不重复子集，限非负整数。观测结束与入库均不得晚于决策 |
| 结案与签审 | `adjudication.json` 仍绑定 `plan.json`。QA 和 FA 使用不同外部公钥，分别签署 `v16.field_control.message(role, DECISION, ADJUDICATION)`。本版签署的是封装完整台账引用的决策摘要，签名按 `QA FA` 放入 `series-review.json`，旧版仅签计划的记录不能复用 |

稳定来源键可拦截仅改本轮显示名的重用。若来源端伪造新标识、隐瞒开发接触、错记观测时间或在合法数值中夹带结案信息，仍需由独立人员核对原系统、特征查询、权限日志和时间戳。入组预检仅查当时可知材料，全部匹配关系和跨批条件在决策检查时再验证。

## 如何解释误放和低发生率

同站新批 `same-site`、跨站 `new-site`、留产品 `held-product` 分列，后者每轮以另两产品为开发侧。`completed_cuts` 按三轨与三产品报告完成轮数，未执行格为 `null`。各轮分数不直接合并。即使九格都有数据，也须审查产品、站点和批次的选择偏差。

1. 将共批、共晶圆、共模组或堆栈、共母事件及共暴露的记录传递合并。一个组件中至少一个**确认失效且被放行的同一裸片**才算误放。健康同伴放行不能单独造成误放。首次风险、复发、历史未知三层可共享组件，分层计数不能相加当作独立样本。
2. 两个终点共用上述分子。分母分别为有放行动作的组件、有确证失效的组件。对未知随访，最坏情形将尚无误放且存在未知放行的组件补为误放。若其原本已有确证失效，第二个分母不再增加。空分母返回空值。失访、换件、未知历史及零阳性均会影响独立诊断检查。
3. 调用 `v4.decision.upper_risk`，以 `0.05 / (2 × 预定产品轮次数)` 为单尾概率，报告最坏情形下的二项精确上限与零事件所需样本量。该上限以组件独立同分布为前提。例如，单一终点、单尾 5% 时，零误放仍需至少 59 个独立机会，才能把上限压到 5% 以内。实际多终点计划采用更严格的门槛。
4. 另检验每种产品的扣留预算、每匹配条件至少两个分离组件、跨产品组件重叠、关键事件误放及完整随访。全扣留不能获得低风险结论。`all_diagnostics_met` 只表示本次输入满足这些算术条件，不代表现场效度或生产授权。

每轮应另行封存模型配置、基线规则、原始决策和实际成本。此入口不自动证明模型执行、服务商独立重复或不同阈值下的性能曲线。
