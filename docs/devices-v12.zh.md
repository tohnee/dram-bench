# v0.12 设备实测证据与跨厂商校准

截至 2026-12-19，本模块接入四组公开证据，原件共七份。**DDR5 有按器件归一的现场失效率和单机纠错记录，HBM3 有现场 GPU 内存事件与读回日志，HBM4 的自然失效记录仍待核。** 本模块用于检验数据提取、跨厂商外推与证据边界。公开数据存在检索和训练污染风险，成绩不进入未曝光盲测或企业验收。

| 一手资料 | 实际复算单位 | 能支持的判断 | 主要缺口 |
|---|---|---|---|
| [DSN 2025 作者存档](https://drive.google.com/file/d/1HsGBW-3sYdNsRrqRk4We7KN-cwt9VngS/view)，表 I 至 III | 三家匿名厂商、16 种模式 | DDR5 每十亿器件小时故障率及模式差异 | 无逐颗轨迹或拆解失效分析 |
| [MS-02 Ultra 公开工单 30](https://github.com/minisforum-docs/MS-02-Ultra/issues/30)，2026 年 9 月 | 单台双 32 GB DDR5 ECC 主机，14 条已纠正事件历史，其中一条附原始 CPER | 读回全通过和运行中纠错可以同时出现 | 用户提交，缺独立复核和 DIMM 定位 |
| [SC 2025 实测论文](https://saurabhjha.one/pubs/SC2025/paper.pdf)，表 1 | 608 张 GH200 的 H100，448 张 A100 供对照 | HBM3 平台内存事件计数、重复计数核查 | 原始卡级时序及堆叠层坐标不可见 |
| [AI Chip Integrity 固定提交](https://github.com/tech4biz-yasha/ai-chip-integrity/tree/454c3570a6e7eb94ec779c6dacecf98072e22336/results)，2026 年 10–11 月 | H100 80GB HBM3、[MI300X](https://www.amd.com/en/products/accelerators/instinct/mi300.html) VF 各两份 JSONL | 扫描读回、计数器可见性、软件对照 | 短时第三方日志，无自然故障阳性样本 |

## 复现与判分

从仓库根目录运行，使用 Python 3.12 和 `requirements-v9.txt` 中的 requests、pypdf 7.4.2。`--fetch` 下载缺失文件到 `vault/v12/device`，按[锁文件](../data/v12/device-assets.json)逐份校验字节数和 SHA-256。已有文件不覆盖。原件不随 Git 分发，压缩包只读解析，遇到来源或结构改变时停止。

```bash
source tools/v7/local.sh
mkdir -p runs/v12/device
python -m v12.device --fetch > runs/v12/device/replay.json
cmp results/v12/device.json runs/v12/device/replay.json
python -m unittest discover -s tests -p test_device_v12.py -v
```

去掉 `--fetch` 可以离线重跑已下载资料。单元测试只需公开仓库。以下流程导出一折 DDR5 输入，用内置基线生成候选输出并单独判分。替换 `pred.json` 即可评估另一份预测。

```bash
python -m v12.device --fold C > runs/v12/device/fold.json
python -c 'import json,sys; from v12.device import pooled; print(json.dumps(pooled(json.load(sys.stdin))))' \
  < runs/v12/device/fold.json > runs/v12/device/pred.json
python -m v12.device --fold C --predictions runs/v12/device/pred.json
```

### DDR5 条件失效率

[解析与评分代码](../tools/v12/device.py)按模式名称连接两表，检验行数、键唯一性及比例和。表 I 中标为 OD-ECC 无法纠正的模式汇总与表 II 对应三列核对一致，依次为 8.41、4.54、2.48 FIT。片内纠错之外还有系统级纠错，这些值不能直接解读成服务器不可纠正事件率。原文采集对象为 Google 数据中心 64 GB 双 Rank、x4 DDR5 RDIMM。片内已纠正且未上报的错误无法完整观测。

每次留出一家，输入含另两家各模式总 FIT、潜在永久 FIT 与目标厂商各模式总 FIT。目标为表 I 对应模式 FIT 乘以表 III 的潜在永久占比。论文按 24 小时出现模式定义类型，标签仅为持续性代理。厂商 C 表算潜在永久 FIT 为 1.775，论文图 4 正文给出 1.69，两种口径存在差异，原因未证实。评分固定使用逐模式表算值，避免混用。

预测须按 `modes` 顺序给出 16 个有限 JSON 数值，每项介于零与对应 `test_fit` 之间。主指标为每折 16 个绝对误差的均值，再对三折等权平均，越低越好。另报低估量、高估量及两者之和除以真实目标总量，分母为零则相对误差为空。训练比例基线按模式将两家潜在永久 FIT 之和除以总 FIT 之和，若两家该模式均为零，退回全模式比例。它没有按曝光时数加权。

| 留出厂商 | 十亿器件小时 | 全部预测零 MAE | 训练比例 MAE | 全部预测永久 MAE |
|---|---:|---:|---:|---:|
| A | 25.7 | 0.15994 | 0.05639 | 0.43631 |
| B | 44.9 | 0.11674 | 0.05388 | 0.24826 |
| C | 4.8 | 0.11094 | 0.06833 | 0.06094 |
| 三折宏均值 | — | 0.12921 | 0.05953 | 0.24850 |

C 的曝光时数最少，训练比例基线在这一折反而落后于全部预测永久。三折训练集互相重叠，禁止把 48 个格子视作独立故障。评估时每折使用独立上下文，另一折的训练输入会包含本折答案。该任务测量已知模式总量时的条件分解，无法据此宣称具备未来失效预测能力。

### 单机纠错工单

[工单解析器](../tools/v12/device_whea.py)校验附件内清单，按 [UEFI 2.10 附录 N](https://uefi.org/specs/UEFI/2.10/Apx_N_Common_Platform_Error_Record.html) 检查 CPER 长度、严重度、各段范围和主内存段 GUID。主内存段有效位全为零，历史 CSV 也未给出有效物理地址或 DIMM 定位。240 个 HWiNFO 样本中，紧邻事件的两次采样相差 566 毫秒，总错误计数由 0 变为 1。MemTest86 另一次扫描完成 48/48，单机证据不足以指认某根 DIMM、特定裸片故障，也无法确证平台挂起的原因。

### HBM3 与 HBM4

SC 论文的 146 天窗口内 H100 有 24 次不可纠正内存事件。按触发方式分为 17 次双位错误和 7 次连续单比特错误，按行重映射分为 16 次 RRE 和 8 次 RRF。两组计数各与总数核对，不能再相加。按 608 × 146 × 24 名义 GPU 小时归一，每起事件为 88,768 GPU 小时。A100 的观察期为 895 天，两组平台、容量、运行时间和维护策略都有差异，无法独立估计 HBM 代际效应。

读回日志由本地程序核对序号、设备归属、容量和计数。H100 单次覆盖报告容量约 79.25%，MI300X VF 约 79.82%。每份日志的六种数据模式共享扫描范围。常规扫描未记录错字，软件注入对照各检出 30/30。判分逐模式核对预定、检出、异常总量，漏检和额外错字分开计算。H100 可见 ECC 及重映射计数增量为零，MI300X 计数不可见，以空值记录。此处未重新操作硬件，软件注入不能计作物理失效。

[HBM4 产品资料](https://www.micron.com/products/memory/hbm/hbm4)可确认产品信息。本轮未核到可锁定来源、确认 HBM4 产品代际并按设备追溯实际失效的开放记录。[回放结果](../results/v12/device.json)中记录已验证设备来源数为 0、失效数为 `null`。后续补录需至少保留匿名器件或堆叠标识、产品代际证据、暴露窗口、事件与计数器语义、注入标记及独立结案依据。
