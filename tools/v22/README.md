# DRAM Bench v0.22　离线使用

[研究报告](../../docs/review-v22.zh.md) · [手册](../../docs/handbook.zh.md#s125) · [字段与分组](../../data/v22/layers.json) · [来源与权利](../../NOTICE.md)

在仓库根目录使用 Python 3.12。下列复核命令无需模型、网络、EDA 软件或第三方账号。`source` 只选择路径。也可设置 `PYTHONPATH=tools` 后用 `python3`。

```bash
source tools/v7/local.sh
make replay22
python -m v22 layers
python -m v22 field
```

`verify` 递归核对 v19、v20、v21、v22 存档与输入摘要，按共同分母重建历史 primary 轮次的九个机制，并验证四种控制。[summary.json](../../results/v22/summary.json) 中 `historical_primary` 是对既有答卷的事后分析，`forms` 是新分卷的摘要。`field` 只返回公开验收状态。准备好[原生依赖](../../docs/review-v19.zh.md)后可另跑 `make native22`，调用 v19 的独立工具验证。开发和挑战材料会同时进入原生对照。两条路径都不发起推理。

## 1　GDPx by SemiAnalysis

```bash
python -m v22 reference
python -m v22 gdpx data/v22/example.json
```

第一条返回外部来源、任务分布、缺件清单与本地状态。第二条只读[虚构示例](../../data/v22/example.json)，三个供题方百分分为 90、0、60，输出 `partner_mean_percent` 为字符串 `"50.0"`。`make gdpx22` 合并这两条命令。不存在 GDPx 出题与原版判分路径。

依据 [GDPx 使用条款](https://gdpx.semianalysis.com/terms)，仅在许可范围内核对单份研究记录。必要时请先取得书面许可。仓库不下载榜单或轨迹，不接受题面、脚本和私有测试文件。原始记录与本地输出放到已忽略的目录，避免提交。可依照示例整理已获准使用的同一时点、同一配置的字段，然后执行 `python -m v22 gdpx runs/v22/reference.json`。

| 输入项 | 要求 |
|---|---|
| origin | 演示用 synthetic_example，外部核对用 external_reference |
| version、domain、updatedAt | 1.0、chip-design、快照更新日 YYYY-MM-DD |
| model | 非空 id、harness、reasoning。一个文件只能有一个配置 |
| metric、unit | 默认 score，百分分 percent，不能改用 partialScore 或 0 到 1 的分数制 |
| results | aria、arcverex、ergodex 各一条。modelId 与上方相同。tasks 和 tasksScored 分别为 10/10、10/10、14/14。score 为 0 至 100 的有限数值 |

拒绝重复键、错版、重复或缺少供题方、未知字段、不完整分母与越界值。给定的百分分采用十进制等权平均，最后四舍五入到一位小数，源数据若已舍入，临界位可能与官网不同。程序无法鉴别来源真伪、隐藏的单位错误或抄录错误，故 `source_authenticated=false`。输出带输入摘要、署名和条款链接，`local_score=null`。不得写回本地模型成绩。

## 2　按层导出与判分

下面给出 L1 的完整空白控制。替换 `layer` 为 L2 或 L3 即可运行相同流程。使用独立临时目录，不修改历史答案。

```bash
source tools/v7/local.sh
work=$(mktemp -d)
layer=L1
python -m v22 export "$layer" A > "$work/A.json"
python -m v22 export "$layer" B > "$work/B.json"
printf '{}\n' > "$work/answer-A.json"
printf '{}\n' > "$work/answer-B.json"
python -m v22 grade "$layer" \
  "$work/A.json" "$work/answer-A.json" \
  "$work/B.json" "$work/answer-B.json"
```

- 测试主持人分别保存两个原始卷。每对的两侧处在不同卷内，题目顺序独立排列。模型只接收一份试卷，在隔离的新会话里完成，禁止看到对卷、判分程序或历史记录。预登记时限、工具、模型配置和失败策略。公开题可能已进入训练集。
- 新测时将空白 JSON 换为对应答卷。以题目 id 为键，值为布尔值开头的数组，后面必须是规定的整数证据。每份文件上限 2 MiB。两份卷与对应答卷交错传入，程序逐一核对卷面及题号。无法只凭卷面摘要证明会话真的隔离。
- 逐机制读 `metrics`。`pairs` 是计划对数，`complete` 是双侧证据都完全正确的对数，`exact` 是单项证据全对数，`primary` 仅主判定正确，`invalid` 含缺失或结构错误，`wrong_release` 是主判定为假却建议放行的单项数。单侧、空答和只有布尔值均无法让完整对通过。只交空答是负对照，未实际执行的实验应报缺测。
- 正反控制运行 `python -m v22 controls`。旧版公开上游工程继续使用 [v20](../../docs/review-v20.zh.md) 的原包和判分器。受控 L4 沿用 [v19.field](../v19/field.py)，不得导出现场数据或由前三层自动晋级。

## 3　维护

先运行 `make verify22`。只有在版本规则、实现或测试已独立核查且需要更新发行物时，才运行 `python -c 'from v22.report import publish; publish()'` 重建本地摘要、控制与清单。禁止用重建覆盖历史输入差异。重新生成手册需要安装 [手册依赖](../../requirements-handbook.txt)和 Chromium，运行 `make handbook replay22`。
