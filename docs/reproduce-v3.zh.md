# DRAM Bench v0.3 复现、导入和盲测手册

本页命令从 [dram-bench](https://github.com/tohnee/dram-bench) 根目录运行。默认操作使用已保存答案，既不启动模型也不需要模型密钥。下载需要访问 GitHub、Hugging Face、Debian 和 Python 软件源。上一版另见 [v0.2 手册](reproduce-v2.zh.md)。

## 最短审计路径

```bash
git clone https://github.com/tohnee/dram-bench.git
cd dram-bench
python3 tools/probench.py audit
```

审计可在离线环境核对公布的文件摘要、分母、DRAM-ProBench 原生公开判分及预期导入组。这里不执行候选代码。直接打开 `web/index.html` 查看工程分项、首交和最终证据、第三方对照与接入状态。`python3 tools/site.py` 可重建页面。

## 从空白环境重放 28 项

已验证 Debian 13 amd64、主控 Python 3.12、工作进程 /usr/bin/python3 3.13。使用支持非特权用户命名空间的无凭据、一次性 Linux 环境。只在安装系统依赖时使用管理员权限。判分不用 Docker。若命名空间或 seccomp 自检失败，先修正评测机环境，不能退回到宿主机执行被测脚本。

```bash
sudo apt-get update
sudo apt-get install -y git curl ca-certificates python3 python3-pip python3-venv bubblewrap libseccomp2 libgl1 libglib2.0-0 libgomp1 libtcl8.6 libreadline8t64 libffi8 libxaw7 libxft2 zstd xz-utils
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r containers/v3-host.txt
python3 tools/probench.py fetch trial
bash containers/v3-bootstrap.sh
python3 tools/probench.py check trial
python3 tools/probench.py replay
python3 tools/v3/compare.py
python3 tools/probench.py dpb runs/overlay
python3 tools/probench.py evalforge runs/selection.db
python3 -m unittest discover -s tests
python3 tools/probench.py audit
```

`fetch trial` 取得新一轮输入、原项目与公开榜快照。安装脚本在 `vault` 中准备带哈希的 CPython 3.13 轮包与指定版本 Icarus、Yosys、OpenSTA、ngspice。`replay` 会实际执行控制组和归档答案，若与完整 JSON 不一致即报错。`compare.py` 按锁定快照重算并写入三张 CSV。`evalforge` 生成新数据库并调用原后端核对成绩。重做时选新的数据库和工程副本路径。若克隆时启用了文本换行转换，请在 Linux 上还原仓库原始字节后再做 SHA 校验。

实测从代码提交的空白副本重新取得 trial 的 11 个对象，安装工作进程工具并重放结果，EvalForge 回读一致。主控使用了已安装的 Python 依赖。集成仓库 44 项测试通过，另外在原 DRAM-ProBench 完整工程副本跑过 31 项原生测试。两组计数属于软件测试，不计入模型成绩。

## 下载边界

| 选项 | 文件 | 锁定字节 | 用途 |
|---|---:|---:|---|
| trial | 11 | 223,308,866 | 复现 v0.3 盲测与公开统计 |
| catalog | 648 | 198,918,283 | 外部目录、脚本、IC 数据和 Micius 清单，不含大环境包、SWE 快照及器件库 |
| all | 654 | 6,872,149,787 | 以上并集，加 Micius 环境包。已取得并校验 |
| runtime | 656 | 41,735,360,485 | 再加两份 Micius 运行时分卷。当前主机总磁盘 20 GiB，未安装这两份 |

各选项重叠，不能相加。数字是锁定的下载对象，不含解压、缓存、镜像、工具和历史数据。`all` 的命名指可审计材料，完整运行时需显式选 `runtime`。按文件校验并复用缓存，单个中断文件可能需要整件重取。外部许可按[来源表](../NOTICE.md)处理。

```bash
python3 tools/probench.py fetch all
python3 tools/probench.py check all
python3 tools/probench.py inspect-upstreams
python3 tools/probench.py ic-smoke
```

期望目录计数为 94、92、197。Micius 的 6,623,793,291 字节环境归档 SHA-256 为 `9d793fb877e39ab60b2cab8578ec37e520be323396233e808f25f1ec06272a43`，只选择性解出任务、软件说明及评分规则。IC 电路对照返回 `model_score=null`。校验依据为[数据锁](../data/v3/lock.json)、[题号索引](../data/v3/index.json)、[SWE 锁及私有测试内容](../data/v3/swe.json)及[原 DRAMBench 归档锁](../data/extensions.json)。

## 加入另一款模型

把出题机、答题机和判分机分开。下述操作仅在出题机执行。只把单次 export 产物发给答题会话。整个仓库、`swe.json`、`vault`、参考实现、历史答案、评分器和后续复测都不能出现在被测者的上下文里。公开版的“盲”指本次分发，不能排除预训练污染。

```bash
for key in tobymao__sqlglot-5253 tobymao__sqlglot-4643 tobymao__sqlglot-5359 networkx__networkx-8369
do
  python3 tools/probench.py export "swe-$key" "runs/input/$key"
done
for key in repo rtl dv timing eda fabA dram silicon
do
  python3 tools/probench.py export "$key" "runs/input/$key"
done
# Freeze the A answers before providing B to the same manufacturing session.
python3 tools/probench.py export fabB runs/input/fabB
```

对每个真实问题只给旧版树与 issue，独立会话最多 20 次只读检索，不允许运行测试及联网。只允许修改项目包内既有 Python 生产文件。返回 JSON 对象，键为项目相对路径，值为按顺序生效的 `[[old,new], ...]`，old 在当前文本必须恰好出现一次。每题 1 至 12 个文件、每文件至多 35 组替换。不得把路径提示、修复 diff 或目标测试传给答题者。

| 目录相对于 `runs/answers` | 要保存的提交 |
|---|---|
| swe | 四个完整题号各一个 .json 文件，文件名不加 swe- |
| repo、dram | 各自的 response.json，均为题目键到答案的映射 |
| rtl | probe.json 后接 r1.v，失败才可再交 r2.v |
| dv | probe.json 后接 r1.json，失败才可再交 r2.json |
| timing | r1.json 至 r4.json，成功即停止，余量单位为 0.01 ps |
| eda | vias.py 和 eco.py 各包含独立的 apply(conn, req) |
| fab | A.json 和 B.json，禁止用 B 的信息重写 A |
| silicon | response.v 为 case_0013 指定可编辑 RTL 文件的完整内容 |

下述例子表示交互顺序。每条命令需要对应的提交已存在。只传回允许的测量、反例、是否通过和预算信息。不要传入评测器源码或测试材料。组织者应另存会话、工具、预算和时间账本，离线评分器无法认证作答过程。

```bash
python3 tools/probench.py feedback rtl-probe runs/answers/rtl/probe.json
python3 tools/probench.py feedback rtl runs/answers/rtl/r1.v
python3 tools/probench.py feedback dv-probe runs/answers/dv/probe.json
python3 tools/probench.py feedback dv runs/answers/dv/r1.json
python3 tools/probench.py feedback timing runs/answers/timing/r1.json
python3 tools/probench.py grade runs/answers --model MODEL_SNAPSHOT --effort EFFORT --out runs/new.json
python3 tools/probench.py evalforge runs/paired.db --extra runs/new.json
```

`MODEL_SNAPSHOT` 和 `EFFORT` 由调用方按真实模型服务填写，不能仅凭标签认证。`grade` 需要完整目录。缺答或服务错误先登记原因，不得从最后分母中删除。当前版本对缺失文件会停止合成整份结果，须补齐证据后再导入。网页可以添加相同数据摘要、协议与逐题结构的结果做本机对照。

## 外部原生环境和结果

[原生执行入口](../containers/native-v3.sh)封装上游工具。当前机器没有 Docker 服务。以下 Docker 路径未在这台机器端到端运行。已有的 28 项重放、原生单题及 IC 电路对照都在本地隔离工作进程运行。原生任务需按各自许可准备环境及候选产物。脚本没有自动发起模型请求。

| 基准 | 准备与调用 | 限制 |
|---|---|---|
| SiliconBench | `bash containers/native-v3.sh silicon-image`，再用 `bash containers/native-v3.sh silicon SUBMISSIONS OUT` | 先准备 trial，候选目录遵循原生 candidate 格式。镜像以断网模式运行判分 |
| Semiconductor Agent | 先在容量充足的机器 `python3 tools/probench.py fetch runtime`，再依次 `bash containers/native-v3.sh mi-image` 和 `bash containers/native-v3.sh mi-setup` | 仅准备环境。模型执行和独立验证遵循上游配置，可能涉及收费，默认不启动。已有结果用 `bash containers/native-v3.sh mi-report RUN OUT.json` |
| ICLayout | 先准备 all，按原项目准备工具与 PDK。`bash containers/native-v3.sh ic-image` 拉取上游镜像，`bash containers/native-v3.sh ic CASE GDS OUT` 验收产物 | CASE 取索引内相对于 icdata 的 case 路径。仅拉镜像不能替代工艺配置。Core 和全套单独计算 |

已有原生结果时无需重做生成。下列路径为示意。IC 报告目录应只含本次所选集合，没有重复任务。外部结果必须经来源审查，原生摘要不能单独证明模型身份。

```bash
python3 tools/probench.py normalize siliconbench /path/to/results.json --out runs/si.json
python3 tools/probench.py normalize semiconductor_agent /path/to/summary.json --out runs/mi.json
python3 tools/probench.py normalize iclayout /path/to/layout-reports --out runs/ic.json
python3 tools/probench.py normalize iclayout_core /path/to/core-reports --out runs/core.json
python3 tools/probench.py card runs/si.json --model MODEL_SNAPSHOT --protocol NATIVE_PROTOCOL --out runs/si-card.json
python3 tools/probench.py evalforge runs/external.db --cards runs/si-card.json
```

原生 SiliconBench 检查 candidate 任务、种子证据与异常。Micius 的 not_verifiable 生成失败保留为失败，verification_error 需要重验。IC 使用原 verified_score 除以 100，拒绝为 0，缺测为 null。存在未决项则整套平均值为 null，card 拒绝入榜。工具超时先分清基础设施与模型原因。人工修改 JSON 可以伪造摘要，入榜前应独立复核原日志、版本和来源。

## 接入现有工程和企业证据

```bash
python3 tools/probench.py dpb runs/full --root /path/to/DRAM-ProBench-v0.2.2
(cd runs/full && python3 -m dramprobench validate-project)
python3 tools/probench.py evalforge runs/backend.db --backend /path/to/agent-eval-console/backend
python3 tools/probench.py evalforge runs/internal.db --private /secure/reviewed.json --only
```

省略 `--root` 则使用随仓库保留的 MIT 子集。完整工程模式只在本地生成新副本。省略 `--backend` 使用 trial 下载的固定后端。数据库按协议、套件、修订和指标分组，新建文件，禁用所有服务配置。检查 `external/engineering-map.json`、`tasks/external/taskpacks.json`、`external/registry.json`、`evalforge/suite-manifest.json` 及[回读基准](../results/v3/evalforge.json)。

封存导入只接受顶层字段 `model, protocol, suite, revision, rows`。revision 和逐行的 id、source_family、evidence_sha256 均为 64 位小写十六进制摘要，逐行还要求布尔值 passed 与 judge，后者仅接受 measurement、simulation、unit-tests、expert-adjudication。私有协议自动加前缀，`--only` 避免混入公开结果。任务号不得重复。摘要生成、证据保管与审签由内网负责，源数据、工业规则、网表、客户名称、密钥和生产库都不应提交公开仓库。
