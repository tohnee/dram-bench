# v0.2 复现、隔离与外部适配

## 最快路径

已验证环境是 Debian 13 x86-64、Bubblewrap 0.12.0、libseccomp2、Git、Icarus Verilog 12、Yosys 0.52、ngspice 44.2。主控 Python 3.12.16，容器内 /usr/bin/python3 为 3.13.5，KLayout 0.30.5，pytest 8.4.2。Python 依赖使用 CPython 3.13 Linux x86-64 的锁定轮包。使用一次性、无工作凭据的 Linux 虚拟机并确认支持非特权用户命名空间。不要把商业网表、密钥或 Docker 套接字放进被测容器。

如果拿到离线交付，把 DRAM-Bench-v0.2.0.zip 和 DRAM-Bench-v0.2.0-wheels.zip 解压到同一父目录，进入 dram-bench。第一包内有本版新增 63 个上游文件和仓库核心，第二包内有 18 个核心与 57 个补充 wheel。两包均不含 Linux 系统软件、上游任务镜像、付费 SDK、生产资料或旧版大体积扩展分卷。

如果从 GitHub 开始，先准备系统软件，联网时按锁文件下载。以下命令不推理。

```bash
sudo apt-get update
sudo apt-get install -y python3 python3-pip python3-venv git curl bubblewrap libseccomp2 iverilog ngspice yosys libgl1 libglib2.0-0 libgomp1 zstd
python3 tools/external.py fetch
bash containers/bootstrap.sh core
python3 tools/external.py verify
python3 tools/freeze.py --check-bases
python3 -m unittest discover -s tests -v
python3 tools/replay.py
```

离线包跳过系统安装和 fetch，直接从 bootstrap 开始。若 vault/deps 已存在且通过 python3 tools/box.py，无需再次安装。脚本自动检查 vault/wheels，存在时禁用联网安装。只查看、重新生成网页或检查题面、答案摘要，无需 EDA 安装。

```bash
python3 tools/freeze.py
python3 tools/site.py
python3 -m http.server 8080 --bind 127.0.0.1 --directory web
```

要同时跑全部本轮正反对照、模拟器、录制回答回放，使用下列命令。检查的是当前发行版的固定判分，重新生成模型输出会产生新实验。

```bash
python3 tools/verify_v2.py
```

BENCH_VAULT 指向新增数据目录，默认 vault/v2。BENCH_DEPS 指向已安装的工作进程库，默认 vault/deps。BENCH_EDA 默认 /usr，也可以指向包含 bin、lib 和 share 的工具前缀。主控可通过独立虚拟环境安装 pyarrow==26.0.1 以读取额外 Parquet。核心回放无需 pyarrow。所有容器由主控从受信路径启动，不接受模型指定挂载或 shell 命令。

### 隔离方式

每个可执行候选启动独立 Bubblewrap 容器。只读系统与工具目录、清空继承环境、单独的用户/PID/IPC/UTS 命名空间、临时文件系统与 CPU/内存/文件大小限制。seccomp 拒绝建套接字及相关系统调用，未单独创建网络命名空间。普通叶进程禁止 fork，编译与工具编排容器允许创建受限子进程。MCQ 直接比对字母。Python 生成题还会在运行前加载更严格的限制。基础环境不可用时直接报错。对任意不可信上传物仍建议在独立 VM 上开启上层网络和资源限制。

另附可选 Dockerfile 供已有嵌套命名空间能力的运行机使用。本次宿主没有 Docker 守护进程，Dockerfile 与上游 Docker 流程未完成镜像实测。容器内仍须通过相同的 Bubblewrap 自检。若平台禁止嵌套容器，请改用上述 Linux VM 路径，不要放宽系统安全策略。

```bash
docker build -f containers/Dockerfile -t dram-eval:0.2 .
docker run --rm --network none --cpus 2 --pids-limit 128 --memory 4g --cap-drop ALL --security-opt=no-new-privileges -v "$PWD/vault/v2:/opt/bench/vault/v2:ro" dram-eval:0.2
```

## 多模型复用

```bash
python3 tools/export.py semi3899 > questions.jsonl
python3 tools/export.py layout158 > eda.jsonl
python3 tools/run.py --suite repair14 --only "GPT-6.3 Astra Max"
python3 tools/run.py --suite rtllm39 --only "DeepSeek V4.1 Flash 1214" "Claude Opus 5.5" "Claude Fable 5.2"
```

以上为导出与预检，未发请求。按 [configs/models.json](../configs/models.json) 指定自己的网关与实际部署，协议与显式调用开关见[首版手册](protocol.zh.md)。API 采集后用 python3 tools/score.py repair14 runs/your-run/*.jsonl --boxed 生成导入 JSON。采集与判分分两台运行更易管理敏感信息。会话盲测专用回放入口是 tools/replay.py，规范化首答与标准 API 请求日志结构不同。不要把两者拼到一个分母中。

## 外部适配状态

| 任务 | 交付状态 | 本轮验收 |
|---|---|---|
| SWE-bench-Live 与 SWE-rebench | 固定数据、原生脚本、RepoLaunch、题面与原生 patch 转换、report.json 汇总，以及单文件本地评测 | 两套原生输入各准备一例。独立 Linux 容器实测 14 题。原生 Docker 全量未跑 |
| Terminal-Bench 4.1、2.1，DeepSWE，SWE-bench Pro v2 | 分别准备 Harbor 源码与任务目录，提供 oracle 和结果导入 | [准备自检](../results/v2/native-staging.json) 66、89、113、642 项。未启动上游任务镜像 |
| CVDP 1.1.0 | 官方 local_export、local_import、Dockerfile.sim 适配 | 302 条不需商用仿真器的非 Agent 生成任务完成目录准备与 ID 核验。另有 187 条需商用环境，其他 Agent、理解任务保留上游入口 |
| HumanEval、VerilogEval、RTLLM | 隔离执行、单测、RTL 仿真 | 分别抽测 16、16、39 道。RTLLM 负对照为空设计，证明测试台拒绝缺失设计，不能量化突变检出率 |
| LiveCodeBench Lite | 6 个分片逐个导出和判分，不调用 pickle.loads | 1,055 个不同 ID，完整解析 25,492 个私有测试，首个第六分片样本用独立代码实际通过。标准输入按空白分词比较，函数题按 JSON 比较 |
| BigCodeBench 与 Hard | 锁定 v0.1.4，单元测试与程序正反对照 | 1,140 和 148 条均核对题面。Hard 148 条全部尝试，冻结 123 个正反对照通过项。其余 13 个参考失败、8 个模块缺失、2 个对照不确定、1 个超时、1 个资源查找错误。详见[日志](../results/v2/bighard-controls.json) |
| LongBench v2、RTL-Repo、BIRD SQLite | 上下文选择题、单行严格比对、只读 SQL 执行比较 | 导出摘要 503、1,174、500 条。BIRD 还需相应 SQLite 快照，缺失时返回 database_unavailable |
| 其余首版项目 | 保留原始数据、版本和上游脚本，见[逐项审查](datasets.zh.md) | 未全部统一判分。例如依赖工具账户的交互环境、GPU 性能、商业仿真、额外授权语料及主观评分器。不能用数据就绪替代执行状态 |

### 原生 SWE

以下阶段需要主控环境中的 pyarrow。stage 固定唯一 ID 与分母，准备 runner 和本地 JSONL。只可向被测者提供 prompts.jsonl 及相应隔离代码环境，禁止暴露 grader。每个实验使用全新目录。

```bash
python3 tools/external.py index
python3 tools/external.py stage --suite benchlive --id networkx__networkx-8013 --dir runs/live-ref
python3 tools/external.py stage --suite rebro --id tobymao__sqlglot-5233 --dir runs/rebench-ref
```

不传 predictions 时默认为金标控制。真实候选文件每行含 id 和 output，output 是完整统一差分。原生格式与 repair14 行号替换不可混用。分别在独立 Docker 工作机的专用 Python 环境进入 grader/runner，按 grader/plan.json 的 install 和 cmd 数组执行。工具也支持 stage 时附加 --execute，前提是已安装对应运行库并可访问 Docker。结果解析例子如下。

```bash
python3 tools/external.py collect --suite benchlive --dir runs/live-ref/grader/logs --id networkx__networkx-8013
```

### Harbor 与 CVDP

需要旧版 vault。没有分卷时可执行 python3 tools/assets.py fetch gh/harbor gh/tb41 gh/tb21 gh/deep gh/swepro gh/cvdp hf/cvdp。下列 stage 只准备目录。其他步骤默认打印待执行参数数组，附加 --execute 才运行。每个上游框架用自己的 venv 和隔离 Docker 工作机。

```bash
python3 tools/native.py tb41 --dir runs/tb41
python3 tools/native.py tb41 --dir runs/tb41 --step install
python3 tools/harbor_run.py tb41 --list
python3 tools/native.py cvdp --dir runs/cvdp
python3 tools/native.py cvdp --dir runs/cvdp --step install
python3 tools/native.py cvdp --dir runs/cvdp --step build
python3 tools/native.py cvdp --dir runs/cvdp --step export
python3 tools/native.py cvdp --dir runs/cvdp --step grade
```

Harbor 的 reference 步骤附加 --id 与任务名，按 ids.json 枚举选择。Candidate 使用首版 harbor_run.py，单次独立作业用 external.py collect --suite harbor 汇总，逐个传 --id。CVDP 的 responses.jsonl 依照锁定仓库 LOCAL_INFERENCE_GUIDE.md 生成，导入后保留官方原始结果。评测器本身的环境错误、非二元奖励、缺答都须单列。不得挑选最优重试。

### 扩展判分

extra_track.py 读取首版 vault，接受 long、repo、bird、big、bighard、lcb1 至 lcb6。额外数据用 assets.py fetch 加对应 hf/ 复现 ID，或从旧分卷还原。--limit 在导出和计分两端必须相同。提交文件按行给出原 id、prompt_hash 和 output。下面展示数据准备和核验。

```bash
bash containers/bootstrap.sh science
export BENCH_DEPS="$PWD/vault/science-deps"
python3 tools/extra_track.py bighard audit --qualified
python3 tools/extra_track.py bighard export --qualified > hard.jsonl
python3 tools/extra_track.py bighard calibrate > controls.json
python3 tools/extra_track.py bighard score --qualified --answers saved.jsonl
```

--qualified 只选择本版冻结清单。第三方科学库、随机性、时钟、依赖、缺失资源与限额都会影响重跑结果。BIRD 期望 --databases 下每个库位于同名子目录，文件名为库名加 .sqlite。外部诊断输出按 ID 保留，不自动进入正式主表。版本与运行环境未对齐时，禁止跨批次聚合。
