# DRAM Bench v0.4 操作与复验

[评审报告](review-v4.zh.md) · [企业证据审查](decision-v4.zh.md) · [v0.3 环境安装](reproduce-v3.zh.md) · [开放数值题](quant-v4.zh.md)

## 1　离线重放

以下命令从仓库根目录运行。使用 Python 3.12 或 3.13。第一组不联网、不执行模型生成、不需要 API 密钥。网页为静态文件，可以直接打开 `web/index.html`。

```bash
python3 tools/dramcheck.py audit
python3 tools/dramcheck.py controls
python3 tools/v4/history.py
python3 tools/v4/quant.py audit
python3 tools/dramcheck.py dpb runs/overlay-v4
python3 tools/site.py
```

audit 核对 [SHA-256](../results/v4/checksums.json) 与原始答卷，重建历史审计、数值判题、成对面板和厂商预测，失败时停止。controls 另测参考答案、错误变体、畸形结构和搭档错配。v0.3 旧数据摘要可用 `python3 tools/probench.py audit` 另验。使用干净的 Linux checkout，避免自动换行改变文件字节。新增文件或数据库的命令需要新路径。

### 实测源表与独立仿真

```bash
python3 tools/dramcheck.py verify-data
```

需要 curl。首次按提交下载 SAFARI 原始 CSV，随后复用 `vault/v4/data_latvar_sigmetrics2016.csv`。若已有审阅包原表，可按此路径放置。SHA-256 应为 `eded37692148dae37c8b269af9fb634bde4e5b778531fd466df6ca7023339379`。该程序重新构建两张衍生表，按原始运行记录及独立 SQL 检查 120 组扫描。题目和目标均为公开数据，无保密承诺。

按 [Debian 13 amd64 手册](reproduce-v3.zh.md)安装系统依赖，在隔离、无工作凭据的评测机执行下列命令。工作进程依赖系统 `/usr/bin/python3` 3.13、用户命名空间和 Bubblewrap。主控使用虚拟环境。

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r containers/v3-host.txt
bash containers/v3-bootstrap.sh
export BENCH_EDA="$PWD/vault/v3/tools/usr"
export PATH="$BENCH_EDA/bin:$PATH"
python3 tools/dramcheck.py spice
python3 -m unittest discover -s tests
python3 tools/probench.py fetch trial
python3 tools/probench.py replay
python3 tools/probench.py evalforge runs/history.db
python3 tools/dramcheck.py evalforge runs/v4.db
```

spice 用固定 RC 网表在 ngspice 中独立读取 240 个节点电压，并校验阈值判定和归档网表摘要。PATH 对首版工具测试必需。最后两个命令分别生成互相独立的数据库。v4 读取原始提交后重新计分，只写六组专业面板的任务通过率，不把预测误差、翻译、判分器自检混入同一排行榜。成对结果与错误原因见 JSON。

## 2　给新模型发卷

```bash
python3 tools/dramcheck.py export runs/blank --seed 20261217
```

保存输出的 `manifest_sha256` 到评测系统的独立只读记录。出题机保存 `private.json`。相同种子可复现数据，重新 export 会产生不同的不透明标识和分卷分配。跨模型比较应复制同一份尚无答卷的目录。更改种子只会改变参数与部分条件，不能把同一生成器家族转换为独立封存集。

| 会话 | 输入 | 交付 |
|---|---|---|
| deviceA、deviceB | 每份 16 题，阵列分配与 ECC | JSON 对象按题目 id 映射到独立答案 |
| fabA、fabB | 每份 16 题，量测及谱系 | 同上 |
| labA、labB | 每份 38 题，实测时序和电荷共享 | 同上 |

每个会话仅提供本目录的 `tasks.json`，禁止读取同伴答卷、其他目录、评分器和外网。公开实测采用独立对话与标准库 Python，允许自写计算程序，整批提交一次。只接收对应的 `answers.json`。正式企业测试还应在隔离的答题机上保存只读题面、工具输入输出、完整响应和预算账本。

```bash
cp -R runs/blank runs/m1
cp -R runs/blank runs/m2
# Put each session's answers.json next to its tasks.json.
python3 tools/dramcheck.py grade runs/m1 --lock "$MANIFEST_SHA256" --model "$MODEL_ONE" --out runs/m1.json
python3 tools/dramcheck.py grade runs/m2 --lock "$MANIFEST_SHA256" --model "$MODEL_TWO" --out runs/m2.json
python3 tools/dramcheck.py evalforge runs/paired.db --lock "$MANIFEST_SHA256" --run runs/m1 "$MODEL_ONE" --run runs/m2 "$MODEL_TWO"
```

上述三个环境变量由组织者填写。模型标签应含快照、档位及工具协议。缺题保留在分母并标记 missing。有缺题的整份结果不能进比较数据库。丢失整批、损坏 JSON 或未知题号会使合并停止，应先区分工具错误和模型错误。网页导入只比较面板与逐题结构，不能认证模型和工具身份。

需要对接原工程时使用 `python3 tools/dramcheck.py dpb runs/full --root /path/to/DRAM-ProBench-v0.2.2`。命令在新副本生成 `external/diagnostics-v4.json`、六个任务包和对应 EvalForge 配置。默认使用原始校验器子集。所有新记录的正式金标资格关闭。

## 3　按厂商整体留出

```bash
python3 tools/dramcheck.py transfer-export runs/forecast
python3 tools/dramcheck.py transfer-grade runs/forecast --model "$MODEL_ONE" --out runs/forecast.json
```

两条命令之间，对 A、B、C 分别开启新会话，只发其 `tasks.json`。每次完整留出一个厂商，其他两个厂商提供校准行。在各子目录保存 `answers.json`，格式为不透明样本 ID 到 `[预测点,80%下界,80%上界]` 的映射。三个分卷存在互为标签的现象，严禁同一会话跨卷或相互传递结果。程序校验区间包含点估计、数值范围、题面与固定分母。排序对权重敏感，必须保留逐厂商、厂商等权和模组等权三组结果。

## 4　历史控制与企业验证

- [定量复核](quant-v4.zh.md)给出单位容差、发卷和收卷命令。本次 5 份中文和 1 份英文，使用的随机标识材料已退役并公开。生产密钥不得用于题号。
- [历史偏差](history-v4.zh.md)包含无需领域知识的基线。用 `python3 tools/v4/history.py --seed 71 --k-form 1` 生成一个位置控制卷，卷号 1 至 4 必须隔离。
- [企业审查](decision-v4.zh.md)提供预冻结、两个模型、风险上界与结果状态的操作示例。示例有意退出 1。程序只对已审签证据做结构和统计检查。真实数据、签名、公司 PDK 与内网路径均留在企业受控环境。
- [旧版结果导入](reproduce-v3.zh.md)保留了兼容入口。v0.4 增加固定任务分母、重复种子及明细校验。原始日志未保留种子身份的动态仿真需要补验，不会靠排列顺序补造 ID。原生 Docker 路径仍需在有相应工具链的环境验证。

## 5　已知限制

评分器依赖可信组织者保存身份、输入和时间证据。机器自检没有解决保密和外部审计问题。所有公开样例和答案随后都可能影响未来模型。若要用于采购，应另采未公开的来源家族，封存时点证据，预先登记对照与损失，按用户、工艺和质量部门约定的标准独立验收。
