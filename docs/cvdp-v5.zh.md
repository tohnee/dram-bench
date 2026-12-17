# CVDP 与 ChipAgents 的边界及实测复核

2026-12-17　｜　[证据 JSON](../results/v5/cvdp.json) · [文件锁](../data/v5/cvdp-lock.json) · [复核程序](../tools/v5/cvdp.py) · [离线单测](../tests/test_cvdp_v5.py)

**建议只纳入外部 RTL 参照。** 本地对同一简化 SDRAM 控制器做了故障注入。没有初始化、没有刷新计数器、忽略读写命令且只直通数据的电路通过了 NVIDIA 原版和 ChipAgents Verified 的测试。单独的黑盒检查捕获了这个错误。这个反例足以否定用该题通过率证明 DRAM 控制器正确性。它无法估计全部题的误判率。

本次核对了公开语料的全部文件和任务结构，抽取 4 个对象做仿真或示例验证。未运行模型、付费接口、Cadence Xcelium、完整 Harbor 代理或理解题裁判。下列结果不应进入任何模型榜单。

## 一、两个分母重叠多少

[NVIDIA v1.1.0 数据](https://huggingface.co/datasets/nvidia/cvdp-benchmark-dataset/tree/5b807d945f6a99aa645f7e43a64a2115e281b4bf) 共 872 行、872 个唯一 ID。依照 [Mercor 方法](https://www.mercor.com/apex/methodology/) 与 [公开榜单](https://www.mercor.com/apex/oss-benchmarks/oss-cvdp-leaderboard/) 重建候选范围。未取得其逐题运行清单、冻结版本和私有环境，无法确认与官方逐题等价。

| 来源与分片 | 原始条数 | Mercor 候选 | ChipAgents Verified | 用途 |
|---|---:|---:|---:|---|
| CVDP 非代理代码，开源工具 | 302 | 302 | 302 | RTL 补全、修改和调试等 |
| CVDP 代理代码，开源工具 | 92 | 92 | 92 | 多步工程修改 |
| CVDP 理解问答 | 123 | 123 | 0 | 代码或测试台理解 |
| CVDP 重型代理，开源工具 | 75 | 0 | 75 | 仓库上下文任务 |
| CVDP 商用仿真器分片 | 187 + 68 + 25 | 0 | 0 | 仅清点 |
| ChipBench Verified | 134 | 0 | 134 | RTL 生成及调试 |
| RTLLM v2.1 Verified | 50 | 0 | 50 | RTL 生成 |
| 合计 | 872 条 CVDP 外加 184 条 | 517 | 653 | 分开报告 |

两个集合按 CVDP ID 重叠 394 条。对这 394 条逐条比较 JSON 对象，351 条记录有变化，305 条的 harness 字段有变化，138 条提示有变化。这些修改可能重叠。相同 ID 不保证同题同分，也不能把 517 与 653 当作独立样本累加。

Mercor 对生成题采用 Harbor 中的 Terminus，包括原非代理分片，限时 1 小时，使用 Docker、Icarus、cocotb 和 pytest，榜单报告 pass@1。理解题单次回答，按类别使用 BLEU-2 或模型裁判。[ChipAgents 原文](https://chipagents.ai/research/open-rtl-benchmarks) 给出的模型对照图用三次至少通过两次的口径，代理工具也不同。复现时应分别登记任务版本、工具、预算和采样协议。原版和修订版配对的分差属于测量条件变化，无法直接归因于模型能力变化。

## 二、哪些证据能够独立核查

- 重算 7 份 JSONL 的 ID、类别和字段。749 道代码题的 output.context 或 patch 均无非空解答内容，理解题 123 条有非空 response。空模板不能拿来当参考解。
- 逐一比对 40 个 Git bundle 的公开引用、100 个脱敏提交、清单及任务 context.commit。没有检出或执行这些仓库。origin.commit 指向原始来源，不可替代脱敏环境。
- ChipBench 实得 134 组三件套，按文件 SHA-256 仅有 63 种测试和 59 种参考程序，提示有 134 种。相同参考实现可以对应不同故障，统计时应按设计族聚类，公开逐题及按族结果。RTLLM 实得 50 组设计说明、参考程序和测试台。
- 仅按 ID 中完整的 DDR、SDRAM、DRAM、JEDEC 等词元初筛，517 候选中命中简化 SDRAM 控制器 1 条。另有两个非商用重型 DDR4 控制器任务不在这 517 条内。词元筛查可能漏检，未把命中数当作标准覆盖率。

下表直接汇总 ChipAgents 锁定版本的五份数据卡，表示发布方对修订前问题的分类。我们重算了分类总数，未逐条独立复审其专家判断。“超规格”表示测试要求题面没有约定的行为。“未补测”表示原先漏查的行为没有获得额外检查，即使题面或其他断言有修订。

| 数据卡 | 总题数 | 一致 | 仅弱测 | 仅超规格 | 两者都有 | 已补测 | 未补测 |
|---|---:|---:|---:|---:|---:|---:|---:|
| [CVDP 非代理](https://huggingface.co/datasets/chipagents/cvdp-nonagentic-no-commercial-verified) | 302 | 13 | 121 | 66 | 102 | 101 | 122 |
| [CVDP 代理](https://huggingface.co/datasets/chipagents/cvdp-agentic-no-commercial-verified) | 92 | 3 | 30 | 20 | 39 | 33 | 36 |
| [CVDP 重型](https://huggingface.co/datasets/chipagents/cvdp-agentic-heavy-no-commercial-verified) | 75 | 5 | 25 | 22 | 23 | 4 | 44 |
| [ChipBench](https://huggingface.co/datasets/chipagents/ChipBench-verified) | 134 | 68 | 14 | 43 | 9 | 18 | 5 |
| [RTLLM](https://huggingface.co/datasets/chipagents/RTLLM-verified) | 50 | 12 | 24 | 9 | 5 | 26 | 3 |
| 合计 | 653 | 101 | 214 | 160 | 178 | 182 | 210 |

包含弱测的任务为 214 + 178 = 392，其中 210 条没有增补检查。Verified 标签不能代替针对具体失效模式的检出验证。公开题应标注潜在训练暴露，不能由分数反推某模型使用过这些题。

## 三、简化 SDRAM 控制器的反例

对 cvdp_copilot_sdram_controller_0001 直接调用两个版本原有的 cocotb 测试模块和辅助库，未改测试内容。独立黑盒检查另起进程运行。表内“拒绝”要求发生断言失败。编译错误、超时、缺少内部名称、未收集测试分别处理，不能把环境问题算成正确检出。

| 本地手写控制电路或注入故障 | NVIDIA | ChipAgents | 独立黑盒 |
|---|---|---|---|
| 按简化时序实现的控制样本 | 通过 | 通过 | 通过 |
| 只把内部状态名从 state 改成 phase | 访问不存在的属性 | 通过 | 通过 |
| 关闭刷新 | 拒绝 | 拒绝 | 拒绝 |
| 提前一拍刷新 | 拒绝 | 拒绝 | 拒绝 |
| CKE 保持低 | 拒绝 | 拒绝 | 拒绝 |
| 固定命令、数据旁路，无初始化及刷新逻辑 | **误放** | **误放** | 拒绝 |

两个上游版本能识别单独关闭刷新，却没有识别一直输出类似刷新信号的错误电路。只检查目标时刻的命令电平，无法证明之前经过正确状态序列。原版还额外读取内部 state，改名会触发 AttributeError。

新增检查使用端口观察 ACT、读写命令、返回空闲、刷新前连续 1024 拍和第 1025 拍，约定来自本题简化接口。测试中的高有效命令编码、简化初始化和固定间隔仅适用于该题。手写控制样本没有经过标准合规审查，以上试验无法证明任何 JEDEC 代际的时序、刷新预算、训练、电气接口、工艺或良率能力。若要正式计分，还需单独覆盖请求冲突、复位中断、地址映射、温度切换、异常退出和多个刷新周期等。

### 另三项对照

| 对象 | 本地观测 | 复现条件和限制 |
|---|---|---|
| NVlabs 官方代码包 LFSR 示例 | 参考解 3/3，反馈位反相 0/3，强制种子为零仍 3/3 | 测试按 DUT 初值推导后继值，零状态满足递推。该示例不计入 517 |
| ChipBench Verified 简单双口 RAM | 参考 871 个采样点零错，读数据恒零出现 749 个错误 | Icarus 13.0 对波形转储中先用后声明的 tb_mismatch 报错。保留原始编译尝试，仅在该错误时去掉转储中的该信号，未修改比较逻辑。按适配后结果记录 |
| RTLLM Verified 异步 FIFO | 参考通过，反相空标志失败 | 将参考模块名改为测试台约定的 asyn_fifo。三份文件各 48 个词，数组容量 51，产生三条读文件长度警告。测试循环比较 48 次 |

这些对象按可运行性和存储相关性选取，同一台架内的采样点、断言、变异体均不构成额外独立试题。所有对照均用于测量测试台本身的能力。

## 四、重放

在仓库根目录运行。下载与静态审计需要 Python 3.11 以上、Git 和 curl。仿真已在 Debian 13 amd64、系统 CPython 3.13、libpython3.13、Icarus 13.0、cocotb 2.0.1、bubblewrap 与 seccomp 环境实测。先按 [v3 环境说明](reproduce-v3.zh.md) 安装系统依赖及运行 containers/v3-bootstrap.sh，另确保系统有 libpython3.13 共享库。若已有对应环境可直接运行。

```bash
python3 tools/v5/cvdp.py fetch
python3 tools/v5/cvdp.py verify
python3 tools/v5/cvdp.py audit
python3 tools/v5/cvdp.py smoke --out runs/cvdp-replay.json
diff -u results/v5/cvdp.json runs/cvdp-replay.json
python3 -m unittest discover -s tests -p 'test_cvdp_v5.py'
```

fetch 按固定提交与 SHA-256 获取 687 个文件，共 1,405,802,428 字节，包含 NVIDIA v1.1.0 全量公开分片、Git 上下文、NVlabs 代码归档、五套 Verified 文件和两份 wheel。旧版 v1.0 系列不在范围。缺失或损坏时 verify、audit、smoke 均失败。smoke 从本地 wheel 建临时目录，在无网络工作进程调用 Icarus 与 cocotb，未使用上游 Docker 编排。无隔离环境时不能回退宿主机执行。公开检查使用固定控制样本，禁止把未信任模型输出直接放入这里执行。

[上游基础设施 v1.2.2](https://github.com/NVlabs/cvdp_benchmark/tree/b78edfa428e055dfd9795bb81e8e53792f603588) 使用 Apache-2.0。NVIDIA 数据和三套派生 CVDP 保留各自 LICENSE、NOTICE，非代码内容为 CC BY 4.0，代码一般为 Apache-2.0，第三方代码及上下文另看原始许可。ChipBench Verified 与 RTLLM Verified 的包级许可为 MIT。no_commercial 指可用非商业仿真工具执行，不是再分发许可。仓库只提交文件锁、复核程序、自制控制样本和摘要，原题、参考解、上游测试及工具归档保存在本地 vault。
