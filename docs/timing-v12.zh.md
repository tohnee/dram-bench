# DDR5、HBM3 与 HBM4 的命令时序复验

2026-12-19 · v0.12 · [逐条原生回放](../results/v12/timing.json) · [RTL 对照](../results/v12/timing-rtl.json) · [离线测试](../tests/test_timing_v12.py)

## 结论和适用范围

**本轮最有用的发现是两个测试盲区。** 一是单独放宽某项时序，其他约束可能仍会阻止同一条命令。二是对同一地址和命令，即使行激活时间充足，列命令受到背压之后，预充电仍可能过早。前一个问题影响判分器灵敏度，后一个问题可用于设计工程任务。

下列结果只检验给定模型、配置和命令历史。表中一行历史含三个关联探测点。产品、速率、位宽及模式的组合也共享公式。这里没有新增独立器件、现场失效事件或大模型作答，不能把它们并入未曝光盲测。完整的授权条款清单、适用性、勘误及专家仲裁仍待核，无法据此计算 JEDEC 覆盖率或认证合规。

|证据层级|历史数|三点与候选边界一致|观测范围|
|---|---:|---:|---|
|DDR5 公开器件手册参数及接口假设|40|40|写转读、自动预充电、最早行重开、四激活窗口|
|开源设备模型的时序假设|159|159|跨 rank、PRAC 管理命令，HBM 读写、刷新及其作用域|
|PRAC 开启后按 PREab 关闭行数选择阈值的假设|16|8|另逐项测试固定 40 ns，16 组均匹配该固定值|
|HBM 同一 tick 只允许一条行命令的调度假设|10|0|设备探针允许同 tick 跨伪通道查询，尚未检查控制器仲裁|

前两行也分开报告。DDR5 部分按手册中的最小值及明确的命令长度假设构建，HBM 则与开源模型共享参数来源。独立算式可以发现单位、历史索引或作用域错误，对共同错误的参数没有鉴别力。后两行共 18 条历史的 26 个分歧点保留原值，分别为 16 个较晚放行与 10 个较早放行。不能定性为芯片故障。

## 输入及冻结范围

- [SK hynix 16 Gb DDR5 Rev. 1.1，2023 年 8 月，公开镜像](https://uttc.com.tw/wp-content/uploads/2025/12/Consumer_CP16GD5_H5CG448%EF%BC%866AGBDJXxxx_Rev.1.1_1anm.pdf)对应[来源 X08](../data/v11/assets.json)。以 PDF 物理页计，页 23 确认组织与页大小，396 和 398 确认速率档，426 确认修正系数，427 和 428 确认周期、写转读、恢复、激活和预充电等参数。程序核验 SHA-256 和六页共 31 处文本锚点。常数按表人工对应，未对整册规格做自动抽取。
- [固定的 Ramulator2 源码](../vendor/ramulator2.tar.gz)沿用 [v7 构建流程](../tools/v7/build-ram.sh)。回放核对归档哈希与解包的三份设备描述。使用原生 C++ 设备探针，未运行整机控制器。DDR5 为 16 Gb、x8/x16、4800B/5600B、双 rank、PRAC 关闭或开启共 8 配置。HBM3 为 16 Gb 4/8 层、6400 Mbps，HBM4 为 32 Gb 4/8/16 层、8000 Mbps，共 5 配置。部分 HBM 常数被上游标为估值。HBM4 16000 Mbps 三种组织均缺 nCWL、nRTW，8/16 层还缺 nCCDR，结果在 `excluded` 列明，不补值。
- [Netie-AI/OpenHBM 单 bank 状态机](https://github.com/Netie-AI/OpenHBM/blob/edd3e975bd81dfe272f72851273e46d3671dbf31/hw/ip/hbm4_ctrl/rtl/hbm4_ctrl_bank_fsm.sv)与[上游参数说明](https://github.com/Netie-AI/OpenHBM/blob/edd3e975bd81dfe272f72851273e46d3671dbf31/docs/spec/hbm4_timing.adoc)见[归档锁](../data/v12/timing-openhbm.json)。该项目把参数标作占位值。本轮用明确的目标参数重配模块，对照设备探针。其余调度层、PHY、多 bank 争用和真实封装均未测试。

## 命令、阈值和判分

[历史生成器及复核程序](../tools/v12/timing.py)的 `profiles()` 和 `matrix(profile)` 唯一确定每条历史、目标命令与地址。地址顺序为 bank group、bank、rank 或 SID、伪通道。每次先建立空设备，逐条确认前置命令合法再发出。基准前缀非法直接失败。查询本身不改变状态。以命令首 tick 为准，在理论边界 E 前一 tick、E、E 后一 tick 分别探测，`011` 才算三点一致。首位 1 表示提前接受，后两位出现 0 表示延后。这里的早晚只相对本行假设。

1. **DDR5** 以 1 CK 为一个 tick。给定间隔和 tCK 均为 ps，按 `floor(997 × 间隔 / (1000 × tCK)) + 1` 换算，再取相应 nCK 下限。tCK 取 416 或 357 ps，写突发长度为 16，不加写 CRC，CWL = CL − 2。相同 bank 的 WR→RDA 取 `CWL + 8 + nWR − nRTP`，分别为 100 和 115 CK。ACT 与列命令占 2 CK，REFab 占 1 CK，相同的自动预充电历史下 REFab 的可发首拍比 ACT 晚一拍。
2. **HBM** 每 CK 两个 tick。若约束按命令末拍计，首拍间隔为 `2 × nCK + 前命令长度 − 后命令长度`。ACT 占 3 tick，列命令占 2，PRE、REF、RFM 占 1。以 HBM4 16 层为例，按 530 ns 和 500 ps 假设，REFab→ACT 的边界为 2118 tick。跨 SID 只在多 SID 组织启用。
3. **PRAC 候选** 来自 [Ramulator2 的 DDR5 源码注释](https://github.com/CMU-SAFARI/ramulator2/blob/7bead6cb7c4b03e095c6d4769ae3181a8e0bf6da/python/ramulator/dram/ddr5.py#L320-L339)。本轮对 PREab 关闭 1、8 行试 36 ns，对 9、16 行试 40 ns。模型总按 40 ns 处理。前两类出现保守阻塞，需使用适用版本与勘误复核。另一个候选在发出 REFab 或 RFMab 后立即探测另一个伪通道的 ACT。设备层对同一 tick 的允许只说明该接口没有实现所假定的排他调度。
4. **变异试验** 只对基准三点一致且有明确字段的历史，逐项以 −1 和 +1 CK 覆盖原生设备参数，复核覆盖值确实进入配置。目标判定改变才算检出。前缀被阻塞时单列，不能计为目标检出。396 次重放中 381 次改变、15 次不变，无前缀阻塞。按配置、参数、方向去重后，至少被一条历史检出的变异为 **207/214**。下调 x8 的 tFAW 时，第五次 ACT 仍须满足上一次 ACT 后的 8 CK，2 组未检出。HBM 的 tCCD_S 下调时，突发长度约束仍在，5 组未检出。另有 4 条最早 RDA 后的 ACT 历史，两方向的 nRTP 变化都被行周期遮蔽，延迟 RDA 的配对历史能检出同一变异。

## HBM4 的可执行 RTL 对照

[运行器](../tools/v12/timing_rtl.py)将单个请求送入 Icarus Verilog 13 仿真的 bank FSM。读写分开配置 tRCD 为 39 和 19 CK，tRAS、tRP、tRC 分别为 57、33、90 CK。将一个控制器周期映射为两个设备 tick。第一条列命令从控制器周期 0、60、75 起可被接受，构成 6 种组合。对同一组合逐次运行三种 PRE 接受条件。

|PRE 接受条件|设备探针放行|实际时刻与解析判定及边界三点均一致|
|---|---:|---:|
|立即接受|1/6|6/6|
|允许从保护阈值前一 CK 开始接受|1/6|6/6|
|等到保护阈值|6/6|6/6|

按首 tick 记 ACT 和列命令时刻为 A、C。PRE 最小 tick 取 `max(A + 116, C + 25)`（读）或 `max(A + 116, C + 109)`（写）。保护阈值是该 tick 除以二向上取整得到的控制器周期。无背压写时，实测 A = 2、C = 42、PRE = 120，而解析边界为 151。禁止过早接受 PRE 后实测为 152。无背压读时 FSM 自身已经足够晚，即使放开一拍也未出现提前接受。

这是针对单一模块和指定映射的差分试验。保护由测试台施加，未改写上游时序逻辑。Icarus 13 对未触发的行命中分支中枚举三元表达式报错，运行器在临时副本把这一处改写为二值 if/else，旧表达式须精确出现一次。仿真器也提示忽略 unique case 附加检查。此实验不能据以宣称整套 OpenHBM 有缺陷或通过标准验证。

## 复跑

离线验收只依赖仓库内证据。它逐项重算分母和方向，检查缺失、重复、阈值被篡改等情况，不启动模型或访问网络。

```bash
source tools/v7/local.sh
python -m unittest discover -s tests -p test_timing_v12.py -v
```

原生复跑需要仓库的 Python 虚拟环境、已构建的 Ramulator2、pypdf、requests 及 Icarus Verilog 13。首次准备原生设备可按 [v7 构建脚本](../tools/v7/build-ram.sh)执行。以下命令只获取缺少的 X08 和 OpenHBM 锁定原件，保存在 Git 工作成果之外的 vault 目录。已准备原件时两项均离线运行。

```bash
source tools/v7/local.sh
mkdir -p runs/v12/timing
python - <<'PY'
from v9.assets import fetch
from v11.core import D, V, read
row, = [x for x in read(D / "assets.json") if x["id"] == "X08"]
fetch(V / row["file"], row)
PY
python -m v12.timing > runs/v12/timing/native.json
python -m v12.timing_rtl > runs/v12/timing/rtl.json
cmp runs/v12/timing/native.json results/v12/timing.json
cmp runs/v12/timing/rtl.json results/v12/timing-rtl.json
```
