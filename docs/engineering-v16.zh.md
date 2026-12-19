# v0.16 工程判分、反例及复验

2026-12-20　[原生结果](../results/v16/engineering.json) · [离线判分](../tools/v16/engineering.py) · [回归用例](../tests/test_v16_engineering.py)

**结论**　工具能反复验证一个明确的工程合同，也可能稳定地放过合同没写清的失败。以下结果只作公开准入与诊断，选型权重为零。旧版结果维持原口径，所有对照均为代码或规则复核，不计新增模型首答、独立工单或芯片失效。

## X07　同一储存控制器项目中的六条历史修复

从 [LiteDRAM 源码快照清单](../data/v6/litedram.json)核验每个修复前后的归档及解压内容，在临时目录对同一测试集更换代码，先逐项复现 [v0.7 六项记录](../results/v7/litedram.json)，包括 481 的新需求、重新打包和重启。再运行[扩展检查](../tools/v16/eng_lite.py)。只复制选定文件，尤其 446、455、491 分别只换一个目标文件，避免把同时期无关改动归入修复。

| 上游编号 | 任务 | 原测试方法数 | 扩展后 | 结果 |
|---|---|---:|---:|---|
| 481 | DDR4 MR6 列间隔及写恢复 | 3 | 6 | 原版失败，替换后通过 |
| 475 | AXI 改写、背压及通道先后 | 2 | 4 | 原版失败，替换后通过 |
| 491 | 写转读、刷新仲裁及抗饥饿 | 2 | 5 | 原版失败，替换后通过 |
| 455 | 命令选择器 | 11 | 11 | 原版失败，替换后通过 |
| 460 | 半速相位与命令 | 1 | 3 | 原版失败，替换后通过 |
| 446 | 刷新与校准 | 3 | 3 | 原版失败，替换后通过 |

22 → 32 是测试方法数，子测试失败会重复列出同一个方法。独立项目仍为 1，补丁仍为 6。通过表中子集只代表六个已知修复在选定合同下有效。

**额外环境检查**　[完整模块兼容性记录](../results/v16/eng_environment.json)使用上游完整修复快照。探索扩展范围时，460 的整套 PHY 模块出现 5 次时钟域名提取错误和 1 项跳过，481 的初始化模块出现 1 次同类错误和 2 次缺少 liteeth。保留首次失败记录。随后使用隔离依赖和子进程变量名兼容层，[完整修复快照复验](../results/v16/eng_compat.json)中 460 通过 8/8，481 通过 9/9，零跳过。它们与表中选测有重叠，不能累加。未把探索后筛选的扩展项当作独立留出。

## B014 与 X56　修复观测缺口

- [B014 引脚检查](../tools/v16/eng_rtl.py)使用仓库内 SDRAM 简化控制器、四个 bank、五种行地址和两轮复位。初始化十拍交替施加读写请求，原合同下应忽略。每拍核对时钟低、高、再低，检查命令、地址、bank、读写数据和保持。旧检查 2,108 拍检出 4/11 个已知错误，新检查 2,312 拍检出 11/11。无故障对照两套均通过。只针对本地简化接口，不代表 CVDP 原题或 JEDEC 电气级验收。
- X56 FIFO 在原先标签、集合和去重检查之外，用软件队列逐笔比对实际出队的拍号与地址。同拍先出后入，20 拍后排空。把已修补的 RAS 读指针第 3、4 项调换，旧集合检查仍通过 33/33，新增顺序检查通过 0/33。无调换对照两套均为 33/33。历史模型只答丢失风险，不追溯扣分。
- B014 与 FIFO 由 Icarus 实跑。X57 bank 使用 Icarus 与 Verilator 双引擎分别回放原始和局部修补版，96 个输入结果一致。工具对 unique case 和信号宽度有提示，双引擎一致只约束这些观测。

## 四组公开挑战如何评分

每对必须两侧全部判定正确才算通过。程序同时报告正确点、危险点、危险误放和正常误拒。拒绝缺项、额外键、错误维度、非布尔答案及重复 JSON 键。各轨分母和难度不同，不计算合并名次。

| 轨道 | 组成 | 旧捷径或负对照 | 完整通过对数 | 危险误放 / 危险点 |
|---|---|---|---:|---:|
| ddr · X16 | 4 配置 × 6 种关系，仅改目标 bank 或组，时间完全相同 | 只看首拍与最早探针时间差，旧题 128/128 | 0/24 | 48/72 |
| chain · X59 | DDR5、HBM3、HBM4 共 9 配置，6 个命令目标，各改一个参数 | 原先固定回答 011 | 0/54 | 94/139 |
| bank · X57 | 同一背压历史改变刷新是否出现或是否推迟 | 只按列命令延迟判定 | 24/48 | 0/24 |
| state · X61 | 2 个模块 × 2 个时钟周期 × 8 类条件 | 旧键名可解 56/56。移除键名后改用全部拒绝作为负对照 | 0/32 | 0/32 |

X57 的 24 对变化与 24 对稳定控制分别检验响应和不变性。忽略刷新会误拒 24 个正常输入。X61 的 [OpenSTA 流程](../tools/v16/eng_state.py)重综合两个 OpenHBM 模块，组内两份候选 SDC 行数相同、命令次序相同，数值均做格式变换。通过写出并重新读入比较规范化状态，64 条中 32 条等价，32 条改变。使用者只见参考与候选约束，无法再按原 case 名称作答。比较数值与命令仍可能有效，所以本轨只检验约束语义的一部分。

### 时序与标准边界

[X16、X59 局部判定](../tools/v16/eng_timing.py)与固定 Ramulator2 设备分别给出结果。DDR5 为 16 Gb 的 4800B、5600B 各 x8、x16，链式实验关闭 PRAC。HBM3 6400 覆盖 4/8 层，HBM4 8000 覆盖 4/8/16 层。新链式实验对 RDA 扰动 nWR，对后续目标扰动 nRP，均为上下各一拍。输入使用非对称、乱序探针，所有 324 点与设备一致。

另为 PREpb → PREpb、PREpb → PREab 补 nPPD，为 REFab → PREab 补 nRFC。在 36 个边界点上，局部判定与设备的分歧由 12 点降到 0 点。修补是向指定模拟器合同对齐，不能作为独立标准仲裁。X08 厂商手册只对部分 DDR5 参数提供见证，HBM 采用软件实现参数。没有完整授权的适用条款与修订台账，JEDEC 覆盖率保持未知，企业验收待核。

## 复现与候选接口

在仓库根目录执行。离线检查只需 Python 标准库与冻结的公开记录。原生复验还需按旧版手册准备 [v0.7 原件](reproduce-v7.zh.md)、[v0.15 仿真工具与缓存](review-v15.zh.md)，含 LiteDRAM、Migen、LiteX、厂商手册、Ramulator2、OpenHBM、Yosys、OpenSTA、Icarus 与 Verilator。禁止将任意候选代码作为本地原生控制器执行。

```bash
source tools/v7/local.sh
python -S -m v16.engineering verify
python -S -m unittest discover -s tests -p 'test_v16_engineering.py'
python -m v16.engineering > runs/engineering-v16.json
diff -u results/v16/engineering.json runs/engineering-v16.json
python -m v16.eng_lite
python -S -m v16.engineering packet 16017 > runs/requests-v16.json
python -S -m v16.engineering score runs/answers-v16.json 16017
```

`packet` 输出四个数组。候选答案保留各轨的键与行序，逐行只返回布尔数组。ddr 输入为命令历史和待发地址。chain 使用模型预设及给定参数覆盖，前缀固定同一地址，ACT、WR、RDA 的目标均为组、bank、rank 或 SID、伪通道零。全局刷新使用全 bank，同编号刷新使用 bank 0。两条时序轨每行依次回答三个 ticks 是否允许发令。bank 沿用 [v0.15 观测](../tools/v15/observe.sv)中 ACT 可接受首拍 a、列命令首拍 c、刷新脉冲 d、预充电首拍 f、写标识 w，返回一个布尔值表示 128 拍内能否完成要求的列发令。state 每行返回一个布尔值表示候选是否保留参考 SDC 状态。换种子只改变展示顺序，不能产生新的独立案例。

### X07 隔离兼容性复跑

本次使用 CPython 3.12.1 和旧版仓库环境中的 Migen、LiteX Boards。临时解释器补齐依赖，优先导入指定提交的 LiteX，核对压缩包 SHA-256。仅在子进程用 `dis.get_instructions` 恢复 Migen 的变量名提取，保留所有上游断言、设备代码与旧成绩。此复跑测完整修复快照的兼容性，无法单独归因于某个补丁。

```bash
source tools/v7/local.sh
A=$(mktemp -d)
export UV_CACHE_DIR="$A/cache"
uv venv --python .venv/bin/python "$A/v"
uv pip install --python "$A/v/bin/python" --no-deps liteeth==2024.12 litepcie==2024.12 liteiclink==2024.12 litescope==2024.12 pythondata-cpu-vexriscv==1.0.1.post407 setuptools==75.8.0
curl -fsSL https://codeload.github.com/enjoy-digital/litex/tar.gz/0795032fce382837c6c8b27ab08e0ea2bf26ecea -o "$A/fixed.tar.gz"
python -m v16.eng_compat "$A/v/bin/python" "$A/fixed.tar.gz"
```
