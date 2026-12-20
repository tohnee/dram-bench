# v0.21 复算与采集

从仓库根目录执行。先看[技术报告](../../docs/review-v21.zh.md)和[主计划](../../data/v21/plan.json)。所有推理命令都需要单独执行。离线验算不会读取服务凭据。

## 1　公开数据复算

```bash
source tools/v7/local.sh
python -m v21 verify
python -m unittest discover -s tests -p 'test_v21.py'
```

- `generation.jsonl` 按 DeepSeek 原始请求去重，关联键是 id。请求和回复采用摘要，保留输入和输出用量。
- `versions.jsonl` 按版本题号计数。source 指向原始请求。extended 是原答案的延长验证记录。保留旧判定及超时。
- `caps.jsonl` 只放 24 个原题的两臂复测。base、wide 各 24 次，独立判分，不能替换 generation。
- `attempts.jsonl` 为每个模型、题包及批次记录一个位置。rejected 只存拒绝回执的摘要。用于复算的公开专项 submission 必须通过题号、数字、数组及单位检查。不会导出第三方 RTL 答卷。
- `summary.json` 的 rounds 里，delivery 取三家都能评估的交集，common 取三家都有有效答案的交集。无交集的成绩为 null。查看 pending_count 和 pending_kimi 再判断数据是否收齐。未获受理的包不能解释为答题错误。
- `first.csv` 是长时限整卷的 100 组预测。offset_tCK 和 standards_line 只给出本次复核过的共错路径。空白表示未标注。

## 2　复核原始试卷

准备 v0.20 锁定的第三方资源后，核验参考网、输入哈希和分组。生产系统材料不进入这些命令。

```bash
python -m v20 replay-boundaries
python -m v21 validate-sources
```

下面的采集示例使用全新私有目录。目录权限须为 0700，保留每次尝试的请求和回执。不得跨试验复用相同目录。每个模型、批次只启动一个写入方。已收到回复的任务不会再次生成。已写请求、未见回复的任务需先查清服务端状态。

```bash
mkdir -m 700 ../private-dram/trial-new
python -m v21.collect astra ../private-dram/trial-new --jobs 2
python -m v21.collect deepseek ../private-dram/trial-new --jobs 2 --allow-paid-api
python -m v21.collect kimi ../private-dram/trial-new --jobs 2 --allow-paid-api
```

付费接口使用 DEEPSEEK_API_KEY 和 MOONSHOT_API_KEY。Kimi 未设环境变量时读取本机 OpenCode 已配置的 moonshotai-cn。只有明确启用付费的命令才会发起 API 推理。Astra 只使用有同名模型的 Codex 订阅，保持周额度停线 95%，其他窗口 80%。不支持自动购买额度。

上例默认运行 primary，Astra 的两份历史整卷取自 v0.20。分别追加 `--extended`、`--groups`、`--specialist` 执行三家新会话的长时限整卷、分组发令和其余专项。正式另开评测时须另行冻结版本与发布目录，不能把新成绩覆盖到本轮证据。

## 3　原机断点与快照

```bash
python -m v21.resume ../private-dram/v21
python -m v21.resume ../private-dram/v21 --allow-paid-api
```

默认只查本地状态。带付费选项时先确认平台余额，优先补主批次。仅允许补发未曾派发或明确无生成的 HTTP 429。HTTP 504、客户端超时、截断都保留。若已安排本机定时检查，等待该任务执行。使用独立命令时可追加 `--watch`，余额不足后间隔 15 分钟再查。不要同时运行两个续跑器。

重新汇总时按[手册第 124 页](../../docs/handbook.zh.md#s124)执行。publish 是原机汇总命令，写入 results/v21，默认要求任务收齐。显式指定 `--quota-snapshot` 才能保存有额度缺口的阶段结果。公开复算不依赖兄弟目录。完整原机复验还需要原始账户回执、私有大工程题面、本地 EDA 环境及上游数据。

本机额外的 Docker Compose 判分使用已有的 external_run 模块和隔离虚拟机，涉及多服务及原始工作树补丁。`capgrade --with-local-vm` 依赖这套本地适配器。只有具备相同环境的主机才能复跑该步骤。发布的摘要只能核对用量、分母和原判，不足以重演外部服务。
