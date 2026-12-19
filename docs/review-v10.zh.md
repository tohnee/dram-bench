# DRAM Bench v0.10.0　跨产品诊断与制造证据复验

**2026-12-19 · 工程审查记录与复现协议**　适用范围为公开校准与离线受控复验。基线为 [v0.9 主分支记录](https://github.com/tohnee/dram-bench/commit/1e794361b5c7d120bf96631485c77c75688363c0)。手册阅读入口在[第 29–36 章](handbook.zh.md#s29)。

## 一、结论与决策

【已证实事实】原复审表的 25 个待接入 P1 中，本次接入 7 个来源。另有两组 CMU 公开测量与规格数据、一组厂商公开报告、两个私有合成包。三次函数实测使用同一个模型配置，两个按主协议有效交付。一个仅在放宽本地执行预算后可分析。无跨模型配对。

【方法判断】上游回放适于审查判分器，跨产品误差和设备预警适于筛选候选，复合故障与新机制适于验证失效边界。各轨测量对象不同，不生成大一统分数。未把历史客户质量退件换算成企业内部 DRAM 工单。

【待检验假设】复合、缺测和未知机制可能更能区分未来模型。需要多模型、同预算、独立命题和前瞻现场数据。当前不能把单模型相对工程脚本的差异解释为顶尖模型排名。

## 二、接入选择与出处

优先级依据依次为是否有真实工程对象、是否能按独立单元隔离、判错能否复验、是否与历史轨道重复。按这些条件先选设备与晶圆，再补控制器、DFT、版图、网表和证据检索。选择记录属于本项目工程判断。下列材料以本轮复验使用的[具体修订、原件长度和 SHA-256](../data/v10/assets.json)为准。全部于 2026-12-19 核对，许可和入口以后可能变化。

| 项目与一手来源 | 本地执行 | 解释限制 |
|---|---|---|
| [B121 PHM Society 2018](https://phmsociety.org/wp-content/uploads/2018/05/PHM-Data-Challenge-2018-vFinal-v2_0.pdf) | [原训练流](../tools/v10/phm.py)读取 82,189,440 行，合并同机同一时刻告警。按设备前缀分组、时序外推与下一窗判别 | 设备维护时点不能定位物理失效起始。训练部分改编，不报告官方榜分 |
| [B110 WaferSAGE](https://huggingface.co/datasets/Niraya666/WaferSAGE-Wafermap-VQA-Dataset) | [原图适配](../tools/v10/wafer.py)读取 15,253 行，只用源图标签。像素旋转与镜像规范化，SHA-256 对 5 取模为 0 的整组留出 | 原图仅 2,000 张。自动问答文本不作为根因金标。没有批号，不能证明跨工厂迁移 |
| [B107 FAB-Bench](https://github.com/futurefab-cn/fab-bench) | [检索判分](../tools/v10/fab.py)读取 QAs，原证据 342 处，空白归一化后 341 段。移除章节标题、题号和答案，仅用题干对证据检索。k1=1.2，b=0.75 | 属于标注段落候选库。BM25 前 6 段找齐 154/200，全题平均召回 86.925%。未测完整 RAG |
| [B026 VeriBugBench](https://github.com/wndif/VeriBugBench) | [Icarus 任务](../tools/v10/rtl.py)按项目配置的 110 个保留突变，分别运行原始和增强测试台。两次无突变波形要一致 | 只代表一个母设计。原始归档 oracle 与本机基线不同，按各测试台本机参考逐时刻比较 |
| [B034 VeriDFT / VeriRAG](https://github.com/HarminChee/VeriRAG) | [Yosys 复核](../tools/v10/dft.py)按 317 份测试清单取原参考修复，核验单比特 test_i 选择器的 A、B、S、Y，再交换支路重新展开 | 只证明局部结构与反例，不证明完整功能等价、故障覆盖率或 DFT 签核 |
| [B053 Rule2DRC 工具](https://github.com/snu-mllab/Rule2DRC)与[数据](https://huggingface.co/datasets/jusjinuk/Rule2DRC) | [KLayout 适配](../tools/v10/drc.py)逐份核对 13,921 个 GDS 散列。只把显式单层宽度、间隔规则移植到 Python，60/1,000 条规则对应 239 份版图 | 两类标签均有且原始判决全部一致才计算变异检出。附加三点测试专门针对阈值偏移，不计作独立题 |
| [B088 NetlistBench](https://github.com/WoshiMayou/NetlistBench) | [原判分器](../tools/v10/netlist.py)检查 24 个任务组。2,342 份参考解全部接受，同数未改网表、相反判断或空识别结果全部拒绝 | 原仓库随附 DeepSeek 示例 40/48，逐例判定 48/48 一致。没有新增该供应商调用，也未验证 DRAM 模拟电路波形 |

### 还有哪些 P1

按[原表](../data/v9/review.csv)和[新增映射](../data/v10/upgrade.json)差集复算。以下 18 条仍待接入，B067、B068 仍仅是方法对照，均不抵扣原始集接入量。

| 分组 | 原编号 | 进入下轮的条件 |
|---|---|---|
| 验证、测试及性能 | B029、B033、B035、B049、B051 | 可得原断言、波形与错误版本，按母设计隔离。WaveformQA 的论文仓库入口本轮仍返回 404 |
| 后端和系统 | B006、B057、B060、B061、B062、B097 | 需要工程数据库、工具约束、可移植脚本及独立检查 |
| 器件和模拟电路 | B082、B086、B114、B115、B116 | 需要获准使用的器件模型、测量、角落与求解器结果 |
| 制造和良率 | B109、B111 | 需要可验的工序级因果关系、反例或同母图标识。WaferSAGE 的重叠来源不能替代这两项 |

## 三、诊断、跨产品与公开事件

### 新机制怎样保留

- 开发和迁移包由本地新编的物理启发式程序生成，未从公开题改数。保持随时间和应力变化、感测对读启动裕量敏感、写恢复、预充电、地址选择、读写采样路径分别建模。背景误差、产品偏差、强度及有限次数抽样共同影响探测。定性背景可参阅[保持时间研究](https://users.ece.cmu.edu/~omutlu/pub/dram-retention-time-characterization_isca13.pdf)与[时序表征](https://www.cs.cmu.edu/~gpekhime/Papers/chang_sigmetrics16.pdf)。强度、异常发生率和配比是本项目设计假设，不是硅片测量。
- 正反干预使用共同随机数，逐次关闭单因子，重算 20 维探测计数。每个活跃因素存在至少一个可观察变化。归因依赖作者模型，无法由此证明真实芯片的唯一物理原因。未独立双盲审题或取得外部见证。
- 对同一 132 个目标同时评完整与遮挡视图，按故障集合完全相同计分。闭集误放看有故障却给空集合的数量。[未知机制实验](../tools/v10/novelty.py)从示例中去掉指定两类，测试任一未知因素检出。15 折重用同一批实例，不报告折间独立显著性。
- [保留包](../data/v10/packets.json)新增两类机制，和校准包共享六个家族。封存于仓库外，创建时完成唯一性与干预检查。模型只收到通用函数契约，保留包未用于调参、试跑或复验。未曝光仅指本项目的发放记录。保管人应将密钥与密文分离保管，发布前另行冻结使用协议。公开摘要无法证明命题团队独立、训练零污染或托管时刻。

### 实测器件与公开资料

[CMU-SAFARI DRAM Voltage Study](https://github.com/CMU-SAFARI/DRAM-Voltage-Study)与[论文](https://arxiv.org/abs/1705.10292)说明测量背景。[本地适配](../tools/v10/transfer.py)只用保持时间表。以模块、电压、刷新间隔为条件，将每一次测量的总位错数大于零定义为事件。对每个条件分别求 20 ℃ 和 70 ℃ 发生比例。两组运行按条件匹配，不假定逐次一一对应。29 个模块来自 A、B、C 三组，分别 9、11、9 条。模型函数只能在当前隔离批次内访问另外两组标注和一个目标模块的常温特征。每一折的隐藏标签可能出现在另一折开发数据，严禁将所有折一次性交给同一有记忆的代理。

模块 MAE 是先对每模块的条件取平均绝对误差，再对模块等权平均。另报厂商等权、最差模块以及事件 Brier 分数。给定条件实测比例 y、预测 q、重复次数 n，其 Brier 分子为 n × [y(1−q)² + (1−y)q²]，分母是总测量次数。三个厂商 MAE 从基线的 4.44、4.98、5.28 降为 2.02、2.83、3.60 个百分点。逐次误差改善只有 0.00124 左右，见[去组分析](../results/v10/diagnostics.json)。单个设备或厂商的表现不能代替全产品分布。

[CMU-SAFARI 规格调查](https://github.com/CMU-SAFARI/DRAM-Datasheet-Survey)仅用可识别且容量无歧义的历史产品标识。同标准同标识取 tRFC 中位数。DDR4 的 7 个目标按更早的 15 个标识做最近容量对照，输出都是 270 ns，平均绝对误差 70 ns。此项容易退化为固定预测，只保留为回归检查。型号字符串未逐份核对完整订货号。

### 可追溯退件与制造公告

[案例明细](../data/v10/cases.json)保留报告编号、日期、页码或章节、原链接、重新撰写的症状、跟进依据和两字段裁决。未收录客户名称、附件原文和原始工单。厂商判断的置信程度与影响范围限定如下。

| 原始报告 | 计分依据 | 限制 |
|---|---|---|
| [TI 2508-00719](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/14/QEM_2D00_CCR_2D00_2508_2D00_00719-Final-Report-_2800_TNI_2900_.pdf)、[2310-01399](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/138/QEM_2D00_CCR_2D00_2310_2D00_01399-Report.pdf)、[2406-00271](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/14/QEM_2D00_CCR_2D00_2406_2D00_00271-Rev.B-_2800_1_2900_.pdf) | 客户观察与供应商复测的分歧，返回未确认 | 复测通过不等于排除间歇故障 |
| [TI 2409-00926](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/171/QEM_2D00_CCR_2D00_2409_2D00_00926-Report.pdf)、[2010-00484](https://e2e.ti.com/cfs-file/__key/communityserver-discussions-components-files/388/QEM_2D00_CCR_2D00_2010_2D00_00484-Final-Report.pdf) | 电损伤与可能的过应力，限于退件 | 第一份使用同类历史案例辅助，不能当作本次退件直接显微照片 |
| [Cisco FN72368](https://www.cisco.com/c/en/us/support/docs/field-notices/723/fn72368.html)、[FN63743](https://www.cisco.com/c/en/us/support/docs/field-notices/637/fn63743.html) | 特定 DIMM 制造偏差、特定组件退化分别计一件 | 公告更新日期不是事故发生时间。未定位的设备不可全判同源 |
| [TSMC 6-K](https://www.sec.gov/Archives/edgar/data/1046179/000119312519019669/d670150d6k.htm)、[后续说明](https://pr.tsmc.com/japanese/news/1984) | 来料异常的一次事件 | 两份公开披露合并，不能代替 DRAM 内部结案 |

这些是已公开的报告级回顾性任务。第二阶段可能出现很强的文字提示。仅校准证据纪律，不能证明真实根因发现能力。5 件质量退件、3 件公开披露、PHM 设备记录、内部 CP／FT 事件四类分别计数。本轮没有新增内部工单。


## 四、首答与区分度

冻结[接口与输入承诺](../data/v10/protocol.json)后，按 isolate、transfer、phm 顺序各取一份回答。模型由既有订阅入口报告为 GPT-6.3 Astra medium，实际权重和服务端算力无法独立核实。每次最多 240 秒、64,000 令牌，一轮、无工具。每次请求前检查订阅，禁用额外付费和自动替代。只发送[固定接口说明](../tools/v10/pilot.py)，不发送原始数据、题目、答案或私有材料。[公开记录](../results/v10/pilot.json)保留摘要、资源开销、公开两轨的预测和指标，Anthropic、Google、DeepSeek、GLM、Kimi 均为空。

| 任务 | 生成耗时与记录令牌 | 冻结协议结果 | 强对照 |
|---|---|---|---|
| 合成机制诊断 | 76.62 秒，20,229 | 原 50 ms 限制下未通过交付，主结果无准确率 | 质心组合完整 91/132，遮挡 88/132 |
| 跨厂商温度迁移 | 57.86 秒，19,189 | 模块 MAE 2.82 个百分点 | 其他厂商同条件均值 4.91 个百分点 |
| 离子刻蚀预警 | 42.57 秒，18,603 | AP 0.1491，固定审核预算下命中 12/44 | 两类中心距离 AP 0.3035，命中 15/44 |

### 判断是否有区分度

1. **诊断难度分层。** [运行时复查](../results/v10/sensitivity.json)将同一源码逐批执行，50 ms 为 0/8，500 ms 为 8/8。放宽后有效不改写主结果。完整视图正常 24/24、单故障 42/48、双故障 41/60。遮挡后分别为 24/24、38/48、30/60。错误放行从 8/108 上升到 12/108。不要把仅一次的时间预算敏感性归为推理错误或私自增加补答。
2. **脚本与模型分列。** 晶圆分类正常图准确率 95.97%，复合图 37.76%。FAB-Bench 单证据 96.88%，多证据 58.65%。这是基线行为，不能代表候选大模型。完整图、缺测图、注入反例和参考解均不增加独立样本数。
3. **观察跨组脆弱性。** 设备预警阳性 44 窗，其中 31 窗来自 09_M01。分别删去 08、09、10 组，模型减基线 AP 为 −0.217、+0.073、−0.148。3 台无阳性设备的单机 AP 为 null。低压、过压、泄漏三个标签的阳性数为 39、3、2，仅报告描述性结果。
4. **不要用重复测量虚增功效。** 同一厂商整体留出时，即使 3 组差值同号，假定厂商独立且无平局，精确双侧符号检验的最小 p 值仍是 0.25。折间还共享训练样本。设备组移除分析是稳健性检查，不是置信区间。
5. **后续试验。** 在非保留开发材料上确认资源预算、稳定性与放行风险阈值。由独立保管人冻结题面、开发与测试谱系、模型版本和工具预算。每模型每题只认首交。主终点分轨，完整配对后按来源簇推断、按预注册比较族校正，事后变体另表。簇数不足时只报告个体差异。新增企业输入须重新审查，不能直接追加进本次基线。

## 五、复跑与提交

### 离线校验

```bash
make verify verify7 verify8 verify9 verify10 PYTHON=python3
make test10 handbook-check PYTHON=python3
```

`verify10` 使用标准库比较摘要和公开结构，检查分母、控制、缺席与主协议状态，不会据此宣称重建了私有输入。完整代码测试为 `make test PYTHON=python`。本机回归发现 293 项，292 通过，旧版 v5 实体运行器需要 Linux、Bubblewrap 和指定工具，条件不满足时跳过。手册测试包含在全库计数中。

### 原件复跑

本轮环境为 Darwin arm64、Python 3.12、Icarus Verilog 13、Yosys 0.72+post ce77108c5df、KLayout Python 0.30.14。完整环境见[依赖文件](../requirements-v10.txt)。在受信任的隔离构建环境中复跑，外部程序和数据各自适用上游条款。若只需本版数据回放，可安装下面列出的精简依赖。编译工具需在 PATH 内。

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install numpy==2.5.5 pandas==3.1.2 pyarrow==26.0.1 Pillow==13.0.0 \
  networkx==3.7 klayout==0.30.14 requests==2.34.2 beautifulsoup4==4.15.0
export PYTHONPATH=tools
python -m v10.assets --fetch
python -m v10.assets --fetch --phm
python -m v10.phm --build
make replay10 PYTHON=python
```

第一次下载可直接执行带 `--phm` 的命令。缺省跳过大包。缓存放在 `vault/v10`，PHM 包为 5,357,121,884 字节。分段下载在合并时会临时占用双份空间，解包只保留一台设备的中间 CSV。若现有快照与散列不符，先移到独立目录供检查，再从锁定源重取。手动从 [PHM 官方数据入口](https://drive.google.com/uc?export=download&id=15Jx9Scq9FqpIGn8jbAQB_lcHSXvIoPzb)保存为 `vault/v10/phm18.tar.gz` 也可执行散列校验。

`make replay10` 校验全部原件和解包树后逐一运行 RTL、DFT、DRC、检索、网表、晶圆、案例、预警、温度迁移与删组诊断，再按输入承诺复判两项公开预测。上游 NetlistBench 使用原仓库脚本。其余轨道的具体复用范围见第二节。复跑不发起推理，也不读取保留包。

### 给候选函数评分

先安装 `quickjs==1.19.4`。使用内置沙箱的 macOS 或安装 Bubblewrap 的 Linux。在授权环境审阅候选源码后，按 [QuickJS 工作进程](../tools/v8/worker.py)执行。每批重新创建受限执行环境，最多 8 MiB、50 ms。模型函数须返回与查询同序的数组。连续两次输出不同、批次数不对、布尔值冒充概率、越界或缺答均拒绝。不要把所有厂商折合并成一个聊天上下文。

```bash
export PYTHONPATH=tools
mkdir -p runs/v10
python -m v10.submit transfer prompt
printf '%s\n' 'function solve(x) { return x.query.map(() => 0); }' > runs/v10/example.js
python -m v10.submit transfer score runs/v10/example.js
python -m v10.submit phm score runs/v10/example.js
```

示例输出分别应与 `zero` 和 `constant` 控制一致。函数接口的 `x.train` 为特征与目标的二元组列表，`x.query` 是待预测特征。PHM 每批至多 24 个查询，使用统一可比较尺度。目标出现时刻分组遵循原始整数时间，左闭右开。原始数据的上游传感器处理不在本地控制范围内。

### JSON 答卷

```bash
python -m v10.submit fab export > runs/v10/fab-input.json
python -m v10.submit wafer export > runs/v10/wafer-input.json
python -m v10.submit cases export --stage 1 > runs/v10/first.json
# 保管人先固定首答和摘要，再交付第二阶段。
python -m v10.submit cases export --stage 2 > runs/v10/followup.json
python -m v10.submit cases score runs/v10/answers.json
```

| 命令中的任务名 | 提交格式 | 校验 |
|---|---|---|
| fab | 依题目顺序，每题 6 个不同的证据散列 | 严格核对候选库、全部命中、平均召回与截断倒数排名 |
| wafer | 依查询顺序，每图给出非空去重标签列表 | `Normal` 独占。另报缺陷微平均、宏平均 F1 及分组整图全对 |
| cases | 每报告提交 `[[初判,范围],[复判,范围]]`，8 份报告构成列表 | 状态见[枚举与判分器](../tools/v10/cases.py)。首阶段只给症状，按受支持的归因和影响范围评分。此公开练习接口不具备强制时序隔离能力 |

`fab` 和 `wafer` 的评分命令与案例相同，替换任务名和文件名。公开材料可能已曝光，只能用作开发和判分校准。

### 受控复核

在保管人的离线目录设置 `PRIVATE_ROOT`，使用与本次冻结相同的受信任校准包及本地作答记录。需要 `cryptography==50.0.0` 和 QuickJS。目录不得位于工作树内。以下命令仅使用校准包，不能读取未发保留包。

```bash
python -m v10.pilot verify-local "$PRIVATE_ROOT"
python -m v10.sensitivity "$PRIVATE_ROOT" | diff - results/v10/sensitivity.json
python -m v10.novelty "$PRIVATE_ROOT" | diff - results/v10/novelty.json
```

[工单预检查](../tools/v10/custody.py)与[原有冻结及判分流程](../tools/v7/custody.py)衔接。除原计划字段外，每个事件需提供归并后的母事件 `parent_incident`、产品族 `product_family`、掩模版本 `mask_revision`、测试程序族 `test_program_family` 和与每个数值观测一一对应的可用时间 `available_at`。按完整计划的规范 JSON 摘要校验。母事件不能重复，同一字段按 Unicode NFKC、去首尾空格及大小写折叠处理，拒绝未知标识与跨集合共用谱系。适用范围是严格跨产品挑战。需要同设备时间外推时，应另建独立协议并单列结论。

```bash
python -m v10.custody "$INPUT_DIR" "$PLAN_SHA256" "$KEY_FILE" "$OUTPUT_DIR"
```

上述变量分别由保管人提供授权目录、预登记摘要、外部密钥文件路径及新输出目录。禁止把生产数据和密钥置于仓库或交给在线模型。`test_end_to_end_private_example` 仅用临时模拟事件演示加密和复判。程序不能替代数据授权、专家签审或生产许可。
