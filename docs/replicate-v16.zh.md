# v0.16　多厂商独立重复的受控导入与统计

本页规定后续确认性试验的离线导入格式。它与[本轮单厂商订阅协议](../data/v16/blind.json)分开。当前仅有[合成用例](../tests/test_v16_replicate.py)，没有六厂商完成盲测的实证结果。程序不访问外部服务，不读取私钥，不执行候选代码。

## 适用范围

适用于独立保管人持有已结案二元标签的回溯性封存盲测，单次任务只含一种终点和一个冻结样本框。模型提交在解封前锁定。前瞻现场决策的标签尚未产生，应使用[现场工作流](field-v16.zh.md)，不得把事后构造的标签摘要冒充事前预注册。本入口只接受经授权在受控环境内完成的试验。请勿上传工单、原始标签、未暴露题、运行记录或签署材料。

## 冻结与复验顺序

1. 保管人在仓库外目录生成 `labels.json`，按事件顺序保存只含整数 0 或 1 的 y、保密随机 nonce 与预定 opened 解封时刻。使用文件原始字节摘要固定 labels_pin。禁止把删失、无真值或尚未定案样本直接当作 0。预先登记排除对象和失访理由，另报覆盖率。
2. 冻结 `plan.json`，在首次会话前独立登记文件摘要 PLAN_SHA256。先验证历史来源、封存队列、交付工具及预算，再依照 `replicate.schedule(plan)` 确定顺序。更换题目、模型、评分器或种子需要新协议。
3. 记录首答和失败日志，不许从多次重试中选优。受控执行侧按同一个预先锁定的判分器生成原序概率。快照 `run.json` 的原始字节摘要 RUN_SHA256 必须由保管人在解封前独立登记。评分方得到两个外部承诺和三个文件后运行[统计导入器](../tools/v16/replicate.py)。
4. 只有在原始资料、模型版本、费用凭证、标签质量及独立性经外部复核之后，才可讨论统计结果。程序检查承诺一致性与内部时序，不验证时钟真实性、平台计费及保管人身份。未经复核的结果始终保留 `rankable=false` 和 `enterprise=pending`。

```bash
PYTHONPATH=tools python -S -m v16.replicate "$ROOT" "$PLAN_SHA256" "$RUN_SHA256"
python -S -m unittest discover -s tests -p 'test_v16_replicate.py'
```

合成测试的 `setUp`、`prepare`、`evaluate` 依次展示计划、回执、预测和导入方式。以 UTF-8 JSON 保存，禁止重复键。摘要均为小写 64 位十六进制 SHA256。时间为同一 UTC 秒钟，耗时为整数毫秒。

## 文件契约

| 文件 | 字段及复核条件 |
|---|---|
| labels.json | `nonce` 为 32 字节随机数的小写十六进制表示，仅在解封后可见。`opened` 为事先约定解封时刻，`y` 与 events 严格同序等长。 |
| plan.json | `version=replicate-events-v1`、`endpoint=cluster-brier`、`alpha=0.05`、`win_assumption` 为冻结的分歧胜率假设。另给出 frozen、budget、rounds、seed、contract、scorer、labels_pin、blocked、slots、events。contract 与 scorer 分别为完整提示契约与计分环境的摘要。 |
| slots | 每项含 vendor、config、absence。OpenAI、Anthropic、Google、DeepSeek、GLM、Kimi 均有席位。配置摘要固定后端快照、推理设置和运行环境。同一厂商可含多个不同配置。无法确认既有额度时该厂商只保留一条空配置，absence 为 quota、route、unavailable 或 not-authorized。 |
| events | 每条含唯一输入摘要 input、母事件匿名摘要 parent、非空共享来源摘要列表 sources。共享来源包括共同设备事故、波及批次、复用工程或换件链。blocked 是开发集、历史使用与已曝光材料的相应摘要并集。三种标识使用一致域与跨轮映射，不能通过改名重发。 |
| run.json | plan 等于 PLAN_SHA256，sealed 为整批冻结时刻，stopped 表示整批中止，runs 为按计划顺序记录的投递清单。仅中止时可截断到连续前缀，所有配对检验置空。 |
| runs 中已请求的会话 | 必须携带 round、slot、config、plan、contract、scorer、budget、session、receipt、started、elapsed_ms、included、credits、extra_spend、fresh、tokens、status、source、ppm。session、receipt、source 为不同的会话、回执、原始交付记录摘要。source 要绑定交付上下文，单独代码相同不代表会话相同。 |
| 未请求或无效 | 未投递只留 round、slot、status，状态为 quota、missing 或 unavailable。已请求但 invalid、timeout、over_budget、aborted 时 ppm 必须为空，不能记为零。若整批中止，已发送的 aborted 只能为最后一笔。 |

每配置至少 3 轮，各轮独立新会话，随机种子确定首轮顺序后循环移位。每轮同一输入顺序和工具条件，1 次首答、无工具、240 秒、64,000 tokens 上限、额外费用 0。只允许 included 与 fresh 为真、credits 为假。超额记录必须明确标注 over_budget。有效预测 ppm 为 [0, 1,000,000] 的整数，表示概率的百万分值。取整方法应写入契约。每配置任一计划会话无效，完整成绩和涉及该配置的比较保留为空。无出席配置时返回零调用和全空成绩。

## 如何统计

- **计量单位**　同一母事件多行先算平均 Brier。共享来源传递相连的母事件再等权汇成一个分量。每轮各分量等权，跨轮保留每轮分数及范围，主差值先对同一分量的重复会话取平均，再计算左配置减右配置的差。负数表示左侧损失更低。重复会话、同一母事件的多条记录、同一批次的多份衍生材料不增加独立检验数。
- **低基率**　逐轮报告全队列逐行 AP、最高风险 5% 复核的命中、精确率、召回、未复核队列风险及切点并列范围。它们回答固定资源下的运营问题，不作为新增独立配对。
- **多重比较**　对非零分量差值做精确双侧符号检验。检验的是条件胜率是否偏离 1/2，不能代替平均效应检验。同厂不同配置只报描述值。跨厂配对按所有预设跨厂组合做 Holm 校正，未出席及未交付的组合保留空位，仍占校正家族的名额。单看显著性不足以证明经济价值。
- **功效**　`conditional_power` 按冻结的胜率假设，在首道 0.05 / 比较数阈值下精确枚举二项拒绝区。六家各一配置有 15 对，至少 10 个非零独立分量才有机会越过首门槛。若分歧胜率预设为 70%，独立非零分量数首次达到 80% 功效的点为 89，约 81.13%。这是规划例子。实际样本量还取决于分歧率、批次关联、阳性数与缺失机制。功效呈阶梯变化，不能把这一个点视为通用阈值。

受控导入不替代外部隔离审查。若共同原因没有登记，连接分量仍可能相关。少量独立分量或只有一家厂商时不做跨厂排名。
