# v0.5 复现实验与本地证据审查手册

在 [仓库](https://github.com/tohnee/dram-bench) 根目录运行。所有控制实验和存档重判均不调用付费模型。公开分卷会泄露题面，不能再称为封存评测。不要把授权标准原文、内部测试日志、密钥、生产数据或真实工艺文件上传到公开仓库。

## 1　从干净检出核验

主控实测 CPython 3.12。下面的基本核验无需安装模型、工具链或网络依赖。

```bash
python3 tools/standard.py audit
python3 -m unittest discover -s tests -p '*_v5.py'
python3 tools/standard.py export runs/blind-v5
python3 tools/standard.py score results/v5/pilot --model "GPT-6.3 Astra Max (session, Python allowed)" > runs/regrade-v5.json
python3 tools/standard.py dpb runs/dpb-v5
```

- audit 检查 [SHA-256 清单](../results/v5/checksums.json)、匿名分卷、原始回答、两个评分器的对照、全部结构化计分、两套参考实现的 DDR4 交叉轨迹及外部项目状态。会校验存档 SV 和原生输出的绑定关系，不执行 C++ 或 HDL。散列清单本身应由受信任渠道提供，例如冻结的 Git 提交。
- 上面限定为 64 项 v0.5 单测。在有 OpenSSL 3 的 Linux 中默认通过 63 项，跳过 1 项原生监视器重放。全库还有历史 RTL 与 SPICE 用例，要求 iverilog、vvp 和 ngspice 在 PATH 中。按下文准备好工具并导出环境变量后运行 `DRAM_V5_NATIVE=1 python3 -m unittest discover -s tests`，共 167 项。不要把单测计入模型成绩。
- dpb 生成新的 DRAM-ProBench 副本，保留原验证规则并加 4 个公开任务包，实际调用项目结构验证。额外登记 7 项外部来源的复用意见。产品授权字段关闭。旧档案中的题不重新混计。[验证结果](../results/v5/probench.json)
- 所有脚本的目标路径均选未存在的新目录或文件。同名导出不会覆盖已有证据。

## 2　再测其他模型

先在评测端生成上述分卷。用 6 个无共享历史的会话，每次仅分发一个目录。每个会话从空工作目录开始，不挂载代码仓库、锁文件、答案、其他会话或隐藏验证器。固定模型快照、采样参数、推理档、上下文、允许工具、时间和成本上限并留存日志。原存档是会话级探索，无统一计量日志，新一轮同预算比较应同时重测基线。

1. T1、T2、T3 分别为 37、36、36 道时序题。F1、F2 各 16 道制造题。向每个会话提供该卷 `tasks.json`，附 [记录的英文通用要求](../data/v5/pilot.json) 中 instruction 字段，要求返回一个 JSON 对象，键为不透明题号，值为题面指定对象。题组的近邻或互为反事实的样本放在不同会话。同一会话内仍可能利用共同规则。
2. 分别将原始回答存入新目录的 `T1.json`、`T2.json`、`T3.json`、`F1.json`、`F2.json`。禁止手工修答案。整卷无法解析、重复键或未知标识会报错，保留原件按事前失效策略处理。缺答按题失败，缺整卷保留分母，禁止导入不完整的 EvalForge 比较。题目中的 critical 只描述特定低估类型，不能取代缺答率和逐题检查。
3. DV 仅给 [monitor-task.md](../data/v5/monitor-task.md)，不提供仿真反馈，接收一次 `window_monitor.sv`。候选和评分端使用不同目录。工具异常单列。具体约束和变异对照见[监视器说明](monitor-v5.zh.md)。

```bash
python3 tools/standard.py score runs/candidate --model "candidate-snapshot" > runs/candidate-report.json
python3 tools/v5/monitor.py grade runs/candidate/window_monitor.sv > runs/candidate-dv.json
```

离线打开 [web/index.html](../web/index.html)。在标准审查页导入结构化评分文件即可与存档逐族查看，数据留在浏览器中。网页按相同分卷校验题号、关联组及数量，重算布尔值。它不验模型身份，正式比较须由评测端从原始提交重判。DV 单列，不接受任意手填分数。

## 3　原生工具和数据恢复

完整系统依赖和历史数据下载见 [v3 环境说明](reproduce-v3.zh.md)。实测为 Debian 13 amd64。使用具备用户命名空间、bubblewrap、libseccomp、编译器、OpenSSL 3、开发头文件和 CPython 3.13 共享库的隔离评测机。网络仅用于预取固定源和安装可信工具。候选执行阶段不传凭据。系统包与 Python 构建工具仍需信任，复现不等同于完整的可验证供应链。高风险候选使用一次性虚拟机。

```bash
python3 -m pip install -r containers/v3-host.txt
python3 tools/probench.py fetch trial
bash containers/v3-bootstrap.sh
export BENCH_EDA="$PWD/vault/v3/tools/usr"
export PATH="$BENCH_EDA/bin:$PATH"
DRAM_V5_NATIVE=1 python3 -m unittest discover -s tests
python3 tools/v5/dram_native.py --check
python3 tools/v5/dram_native.py
python3 tools/v5/monitor.py audit | cmp - results/v5/monitor.json
python3 tools/v5/monitor.py grade results/v5/pilot/window_monitor.sv | cmp - results/v5/submission.json
python3 tools/v5/monitor.py grade results/v5/pilot/window_monitor.sv --seed 962613 | cmp - results/v5/sensitivity.json
python3 tools/standard.py evalforge runs/ef-v5.db
```

[EvalForge 回读](../results/v5/evalforge.json)从 141 份答案重判后建立五个 SuiteRun，分别为边界、状态、混合、履历和构成变化。继承 v3 SQLite 桥接格式，版本身份以 protocol 和 assignment 为准。禁用供应商，导入开销不能当推理成本。若换成其他模型，使用 `python3 tools/standard.py evalforge runs/other.db --answers runs/candidate --model candidate-snapshot`。未将 DV、外部研究分数或模拟器测试混进这五组。

| 组件 | 数据和执行 | 证据边界 |
|---|---|---|
| [DRAMBench](dram-native-v5.zh.md) | 固定源码已在 vendor，按上面指令运行 | 上游构造测试和额外诊断分开 |
| [Ramulator](ramulator-v5.zh.md) | `bash tools/v5/build_ram.sh` 后执行 `python3 tools/v5/ram_replay.py` | 可信编译后只读重放 185 个测试、预设遍历和 DDR4 局部对照 |
| [SiliconBench](silicon-v5.zh.md) | `PYTHONPATH=tools python3 -m v5.silicon install` 后按文档指定 `--reviewed` | 复现已审 34 题，`--all` 是额外尝试入口 |
| [CVDP 与 Verified](cvdp-v5.zh.md) | `python3 tools/v5/cvdp.py fetch` 后按文档 verify、audit、smoke | 687 个文件有下载锁，微型对照覆盖少量任务 |
| [物理流程对照](chip-v5.zh.md) | `python3 tools/v5/chip.py fetch` 后执行 `python3 tools/v5/chip.py run` | 原创控制，未获得官方隐藏验证器 |
| [离线首页](../web/index.html) | `python3 tools/site.py` | 只包含公开结果。核验拟展示的冻结提交后再部署 |

## 4　授权环境的条款证据接口

可先生成只含两个虚构边界条件的示例，再读取模板。两份示例记录由同一程序生成，专门演示文件格式。

```bash
python3 tools/standard.py demo runs/example-v5
python3 tools/standard.py freeze runs/example-v5
python3 tools/standard.py review runs/example-v5 --digest feaa6a105f7fe1179a59bf44218dcf8833f61aabc6b8caa4b2ea3ac0ef7e3d9e
```

### 制定计划

在独立受控目录新建 `plan.json`，模式为 `local-review`。填写标准编号、修订、勘误审阅记录、权利依据、范围，以及三个不同角色。将 source 指向受控目录内的实际规范文件并填入 SHA-256。对每一个文件填相对于目录的路径，拒绝逃逸路径、空文件或散列改变。不要包含受限制的文字或原始数据到外发报告中。

- requirements 一行一个原子义务。用 id、locator、topic、obligation、method、kind 绑定位置、要求、方法与类型。kind 支持 min、max、state、function、electrical。主张涉及多个边界时先拆分。连续测量应另行定义边沿、不确定区间及保护带。
- configs 完整记录 part、speed、organization、density、temperature、mode、voltage、clock、topology。至少声明一个具体配置，配置别名不能扩充样本。真实数据要加标识规范和去重审查。
- matrix 必须完整枚举 requirements 和 configs 的笛卡尔积。每格有 req、cfg、applies、basis。排除项必须由 reviewer 明确批准。整数格点时序还需 limit、unit、derivation。非整数限值应先按指定修订、测量网格和最小或最大方向换算，转换依据必须留档。不能把示例中的数值或整除规则直接套用到产品。
- 运行 freeze，独立渠道记录摘要，测试前锁定。此命令只计算规范化摘要，不提供时间戳服务。外部负责人须对清单完整性、排除依据和签署身份负责。

### 留存和核验

建立 `observations.json`，保存 plan_sha256 及各格 results。每一格含两个来源的 witnesses，分别记录 origin、version、run_id、file、sha256。每份见证文件重复绑定配置、义务、类别、冻结摘要和运行身份，还要有 coverage_hit、原始日志的路径与 SHA-256、每个试验点结果。禁止复用日志或见证。时序的 minus、at、plus 表示门限前、门限、门限后，各点写明整数值、单位与 accepted。最小时序要求假、真、真，最大时序要求真、真、假。状态与功能须覆盖恢复。电气 inside、outside、edge 仅适合已经定义边缘属于允许范围的离散检查，其他情形需扩展判据。

计划与结果用两把独立保管的 Ed25519 私钥分别对文件原始字节签名。文件名固定为 plan.pub、plan.sig、observations.pub、observations.sig。下例中的两个公钥指纹为 SubjectPublicKeyInfo DER 的 SHA-256，须由独立信任渠道提供。私钥不要放在工作区。

```bash
openssl pkeyutl -sign -rawin -inkey "$PLAN_KEY" -in plan.json -out plan.sig
openssl pkeyutl -sign -rawin -inkey "$OBS_KEY" -in observations.json -out observations.sig
```

在仓库根目录独立核对。

```bash
python3 tools/standard.py review "$PRIVATE_SCOPE" --digest "$FROZEN_PLAN" --pins "$PLAN_PIN" "$OBS_PIN"
```

`declared_scope_replay_complete` 仅表示申报范围内的两份结构化记录完整且判定相符。工具验证散列、签名与字段关系，无法通过字符串判断来源是否真正独立，也不重新解释原始波形或确认测量仪器校准。缺失和失败保留在分母内。所有模式的 jedec_certified、eligible_for_benchmark_gold 和 production_authorized 都固定为 false。详见[实现](../tools/v5/compliance.py)和[失败对照](../tests/test_standard_v5.py)。
