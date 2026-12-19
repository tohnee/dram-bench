# v0.8.0 离线复验与盲测接入

[结果解释](review-v8.zh.md) · [主试验协议](../results/v8/pilot-plan.json) · [压力轮协议](../results/v8/stress-plan.json) · [判分器](../tools/v8/blind.py) · [六家导入](../tools/v8/pair.py)

## 1　公开复核

从仓库根目录运行。脱敏包不含候选源码、标准答案和未发布题面。

```bash
make verify8 PYTHON=python3
python3 tools/bench7.py verify
```

以上命令不调用模型。v8 复算任务和输入级分子分母、预算、时长、空位、跨轮关联、源文件摘要和故障对照统计。离线核验只能说明已发布记录互相一致。要实际执行原答卷需使用受控包。

本次环境为 macOS arm64、Python 3.12、quickjs 1.19.4 与 Codex CLI 0.171.0。已有虚拟环境下可执行以下操作。仅运行新版测试需 cryptography 与 quickjs，历史工具测试另见 [v0.7 指南](reproduce-v7.zh.md)。

```bash
source tools/v7/local.sh
make test8 PYTHON=python
make test PYTHON=python
```

候选函数在子进程中由 QuickJS 逐输入运行，限定内存和执行时间。macOS 在读入代码前使用沙箱，Linux 路径依赖 bubblewrap，尚未在本次试点验证 Linux 路径。受控环境应使用无凭据、无外联的独立执行主机。当前隔离不构成恶意代码防护认证。

## 2　原答卷复验

仅供受托人执行。PACKET 为密文，KEYDIR 是仓库外的本地密钥目录，PACKET_SHA256 使用独立保存的文件散列。验证期间生成仅当前账户可读的临时文件，退出时清除。对照官方记录时按已发布的版本执行，不改动冻结结果。

```bash
source tools/v7/local.sh
python -m v8.evidence "$PACKET" "$KEYDIR" "$PACKET_SHA256"
```

该命令验证文件封存、任务注册和首次提交，再检查 24 份答卷、所有正式样例与隐藏输入、6,144 次追加复验和 36 个任务的参考实现。对保留池只运行参考计算，不向候选发布。密文和密钥须分开备份，禁止放入公共版本库。

## 3　未来配对试点

首批和压力轮已经关闭。新的参与者须重新登记同步窗口，禁止把后续答卷倒填到原试验。首次配对可使用新的封存池。只有获得相应权限的主持人可以在仓库外生成或解封题目。已有的 R1 与 R2 为开发池。默认核验命令不消耗保留题。

从可信的工程团队取得新的任务时，用 [blind.seal](../tools/v8/blind.py) 在受控目录中登记。每例具备 track、family、brief、examples、checks、reference。每个 family 只计一个实例。examples 与 checks 各为输入及标准输出二元数组的列表。reference 为函数 solve 的 JavaScript 实现。发布前另用独立算法验证所有断言和变异对照。盲测计划使用实际通过审核的模型与原生环境，单一模型不能注册为配对试验。

在全新的受控目录 ROUND 编制 roster.json。必须有 OpenAI、Anthropic、Google、DeepSeek、GLM、Kimi 六个键。缺席者取 null，在场者填以下结构。实际运行需替换占位符，禁止使用浮动的 latest 别名。

```json
{
  "model": "provider-model-id",
  "snapshot": "provider-build-id",
  "harness_sha256": "<客户端与配置的64位十六进制摘要>",
  "tools": false,
  "subscription_only": true,
  "balance_fallback": false
}
```

```bash
python -m v8.pair register "$BANK" "$BANK_KEY" "$BANK_SHA256" "$ROUND"
python -m v8.pair release "$BANK" "$BANK_KEY" "$BANK_SHA256" "$ROUND" "$PLAN_SHA256"
python -m v8.pair review "$BANK" "$BANK_KEY" "$BANK_SHA256" "$ROUND" "$PLAN_SHA256" "$RECEIPTS_SHA256"
```

1. register 绑定题库密文摘要、题目输入、候选配置与预算，返回 PLAN_SHA256。交由第三方独立保存。每个计划都重新绑定任务 ID。只有实际可用且可核实额度的候选才能入组。
2. release 在 ROUND/candidate 中写入仅含题面的文件。**导出即按曝光处理。** 主持人需将该批移出未曝光池，保留变更记录。此步骤仅导出，不自动调用供应商。发布前应先完成角色隔离、凭据确认及服务端计费限制。
3. 主持人按同一题面、相同时间和 token 上限、单次提交、零工具权限执行，独立记录计量和原始回执。每次提交存为 `<job>.json`，包含 job、provider、input_sha256、model、snapshot、harness_sha256、seconds、tokens、turns、tools、extra_spend、status、source。tools 为调用次数，extra_spend 为额外支出，status 取 ok、timeout、refusal、transport 或 invalid。receipts.json 为 job 到回执文件 SHA-256 的映射，缺少的回执不伪造。其整体散列使用 UTF-8 排序键无多余空白的 JSON，参见 [可执行例](../tests/test_pair_v8.py)。
4. review 校验身份与材料，隔离执行后判分。漏交、超预算、工具异常单列。只对同轮覆盖全部任务的候选形成配对，并按六个领域整组翻转、Holm 校正，结果仅作诊断。文件摘要无法单独证明运行者身份、真实账单或未声明的服务端回退，需独立核验原始供应商记录。保留题为小样本，不可据此认证。

## 4　后续扩展的统计边界

[旧版六家两轨三重复方案](reproduce-v7.zh.md)仍为规划示例。本次限定订阅的单轮编码测试独立记账，未执行旧方案的 2,160 次尝试。若要测原生 Agent，应另冻结工具、镜像、外网权限、预算和验收，不与单函数任务共用分母。企业 CP／FT 工单、JEDEC 台账、专家签审和现场随访仍走独立受控流程。
