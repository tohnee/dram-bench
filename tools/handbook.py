"""Rebuild the public handbook ledger and exercise actual scorers, offline.

Run from the repository root. The check and demo paths use only the Python
standard library. Browser dependencies are isolated in render_handbook.py.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path

import bench7
from v7 import panel
from v22 import assessment

GUIDE = Path("docs/handbook.zh.md")
CSV = Path("docs/handbook-sources.csv")
STATS = Path("docs/handbook-evidence.json")
WEB = Path("web/handbook.html")
PDF = Path("docs/DRAM-Bench-Handbook-v0.22.zh.pdf")
REFS = Path("data/v7/catalog.csv")
BASE = "68a19b6adae06ac79bc9004c8e12af32bad665f6"
EXAMPLES = {
    "ddr_allow": "ddr",
    "ddr_deny": "ddr",
    "ddr_one": "ddr",
    "pilot_fixed_A": "pilot",
    "dream_infeasible": "dream",
    "certificate": "timing-certificate",
}

# Primary use per report entry. Unit names expose overlaps, not sample IDs.
# Keep the report's wording in separate columns for independent inspection.
LINKS = {
    2: ("原题子集", "silicon", "v3/v5", "docs/silicon-v5.zh.md"),
    4: ("方法参照", "chip-control", "v5", "docs/chip-v5.zh.md"),
    12: ("原题子集", "verilog", "v1/v2", "results/v2/sample.json"),
    13: ("原题子集", "rtllm", "v2", "results/v2/rtllm39.json"),
    14: ("原题子集", "cvdp", "v5/v7", "results/v7/cvdp.json"),
    15: ("接口或审查", "chipbench", "v5", "docs/cvdp-v5.zh.md"),
    20: ("接口或审查", "rtl-repo", "v1", "docs/datasets.zh.md"),
    24: ("原题子集", "hwe", "v7", "docs/review-v7.zh.md"),
    32: ("资源登记", "auto", "v1", "data/sources.lock.json"),
    54: ("方法参照", "layout158", "v2", "results/v2/layout158.json"),
    58: ("数据派生", "circuits", "v3/v7", "results/v7/circuits.json"),
    64: ("资源登记", "eda-corpus", "v1", "data/sources.lock.json"),
    65: ("工具或仿真", "drampy", "v3/v5/v7", "results/v7/drampy.json"),
    70: ("共用实现", "drampy", "v5/v7", "results/v7/drampy.json"),
    71: ("工具或仿真", "ddr", "v5/v6/v7", "results/v7/ddr.json"),
    72: ("工具或仿真", "latency-sys", "v7", "results/v7/dramsys.json"),
    73: ("资源登记", "drampower", "v1", "data/sources.lock.json"),
    74: ("工具或仿真", "power", "v7", "results/v7/power.json"),
    75: ("资源登记", "bender", "历史", "data/v7/catalog.csv"),
    76: ("工具或仿真", "dream", "v7", "results/v7/dream.json"),
    77: ("工具或仿真", "latency-sim", "v7", "results/v7/sim.json"),
    87: ("资源登记", "sganalog", "历史", "data/v7/catalog.csv"),
    105: ("资源登记", "pcb", "v3", "data/v3/lock.json"),
    106: ("数据派生", "micius", "v3/v7", "results/v7/micius.json"),
    117: ("数据派生", "secom", "v1/v2/v6", "results/v6/paired.json"),
    119: ("数据派生", "etch", "v7", "results/v7/etch.json"),
    123: ("原题复判", "semi", "v7", "results/v7/semi.json"),
}
# Additional crosswalk, not an exhaustive list of software dependencies.
# These rows are NOT added to the 129-entry reference denominator.
EXTRA = """X01|DRAM-ProBench Dev|原题子集|dram72|v1/v2|72 个公开单元，严格结构判分|旧 K 轨位置偏差，限回归|data/dram72.jsonl
X02|HumanEval|原题子集|human164|v1/v2|164 题可导出，抽测 16 道 Python|通用编码，公开污染风险|results/v2/sample.json
X03|SWE-rebench / SWE-bench-Live|数据派生|repair14|v2/v3|定位 14 项，无定位 SWE-rebench 4 项，按新旧回归判|修改了上下文与验收范围，不能换算官方成绩|docs/v2.zh.md
X04|SKY130|数据派生|fab16|v2|8 道电路约束选择，与 SECOM 的 8 道 SQL 并列|测量表判读，未自主运行 PDK|results/v2/fab16.json
X05|SAFARI DRAM 延迟实测|数据派生|latency-study|v4|60 例测量分析，30 对，另有留厂迁移|同一模组内检查相关，历史条件有限|results/v4/latency.json
X06|SmartMem B 类|数据派生|field|v6|68 个工单，时间隔离后 21 对回溯|公开数据，受上游非商业限制|results/v6/paired.json
X07|LiteDRAM|数据派生|controller|v6/v7|6 条真实修复，481 增加接口与重启|已公开修复，连续开发链仅一条|results/v7/litedram.json
X08|SK hynix DDR5 16Gb 手册|数据派生|ddr|v6/v7|52 个单元，156 点，已包含在 v7 扩充集|局部器件解释，未附规范原文|docs/review-v6.zh.md
X09|48 题诊断|自建|pilot48|v1/v2|编程、半导体、EDA 各 16 题，混用外部材料|与 v7 pilot 不同|results/v2/pilot.json
X10|半导体参数选择题|自建|semi320|v2/v4|3899 题，抽 320，审查答案泄漏|停用于选型，与 SemiBench 不同|docs/history-v4.zh.md
X11|Layout158|自建|layout158|v2|20 个题型，158 个表达式，474 组输入|代理任务，仅方法上关联 B054|results/v2/layout158.json
X12|小仓库、调试、ECO 与制造|自建|v3-local|v3|4 个仓库、3 个调试、2 个 ECO、6 个制造任务|分别统计首次与最终交付|results/v3/max.json
X13|器件与制造条件对|自建|paired-v4|v4|BIRA、ECC、漂移、谱系、位线各 16 题|与 X05 合为 140 题，模拟与合成占多数|results/v4/max.json
X14|时序、谱系与监视器|自建|engineering-v5|v5|109 条时序、32 道追溯、1 项监视器|公开契约，分开验收|docs/review-v5.zh.md
X15|RTL 到 GDS 对照|自建|chip-control|v5|DRAM bank 仲裁器，功能和几何复核|与 B004 共用证据，官方题未跑|docs/chip-v5.zh.md
X16|DDR5 命令历史|自建|ddr|v7|128 条历史，含 96 条最小间隔与 32 条范围及对照|使用 X08 和 B071，不能累计|results/v7/ddr.json
X17|本地镜像选择|自建|pilot|v7|60 个内容各两序，六领域，另有首版偏差对照|与 X09 不同，两版重叠|results/v7/balanced
X18|离散 STA 证明与多轮 ECO|自建|timing-certificate/eco|v7|预算 28 求最小值，32 做反馈与恢复|同一测量表，局部规则|results/v7/sweep.json
X19|R1 函数工程试点|自建|pilot-v8|v8|六领域各 3 题，18 次首答|单一配置，已曝光给候选|results/v8/pilot.json
X20|R2 压力试点|自建|stress|v8|六领域各 1 题，6 次首答|看到 R1 结果后设计，部分使用 X18|results/v8/stress.json
X21|未发题留出池|自建|reserve|v8|12 个机制，576 个隐藏输入|仅作者验证，不计候选分|results/v8/reserve.json
X22|CP／FT 受控工单与现场验证|待核|custody|v7/v8|具备导入、封存、重判、四臂随访代码|内部事件 0，不能作生产结论|docs/reproduce-v7.zh.md
X23|CMU 低电压实测|数据派生|transfer|v10|三厂商轮流留出，29 条模块、564 组配对设置|老一代 DDR3L，温度迁移不外推到 HBM|results/v10/transfer.json
X24|CMU 历史规格表|数据派生|transfer|v10|15 个早期标识到 7 个 DDR4 型号，估计 tRFC|无通配符，目标只有两种取值|results/v10/transfer.json
X25|公开退件与制造披露|案例改编|cases|v10|5 份质量退件、2 份存储公告和 1 起晶圆厂事件，逐份追溯|公开材料，内部 CP／FT 工单 0|data/v10/cases.json
X26|复合故障及机制留出|自建|isolate|v10|6 类合成机制，132 个目标，同例遮挡，15 折留二类|50 ms 主协议未交付，500 ms 仅作诊断|results/v10/sensitivity.json
X27|新机制封存|自建|reserve|v10|8 类中新增 2 类，200 个未发目标|和 X26 共享机制、生成框架，禁止合计|data/v10/packets.json
X28|BSC Mess Results|数据派生|curves|v11|6 款处理器、8 条配置，按平台留出 12580 个延迟测量点|系统带宽与延迟。未测颗粒失效率或 HBM3/4|results/v11/curves.json
X29|WM-811K|数据派生|wafer|v11|811457 张实测图，检查重复，按批次留出做失效比例与形貌分类|有批号，无产品代际或物理根因。和 B111 分列|results/v11/wafer.json
X30|DDR5 与 HBM2 刷新|自建|refresh|v11|159 组命令历史和 162 个参数变异。另有 X08 手册温度预算检查|复用 B071 模型，不表示 JEDEC 条款覆盖率|results/v11/refresh.json
X31|DSN 2025 DDR5 现场研究|数据派生|fit|v12|三家共 754 亿器件小时，16 个模式逐厂留出|已知目标模式总 FIT，缺逐颗确认|results/v12/device.json
X32|MS-02 Ultra 工单 30|案例改编|whea|v12|一台 DDR5 ECC 主机的纠错历史、CPER 和内存测试|公开投诉，不能定位 DIMM|results/v12/device.json
X33|SC 2025 GH200 现场记录|数据派生|gh200|v12|608 张 H100、146 天的内存事件汇总|24 次事件，缺堆叠和逐颗日志|results/v12/device.json
X34|AI Chip Integrity|数据派生|readback|v12|H100、MI300X VF，4 份读回日志|软件注入另列，不能推出自然故障率|results/v12/device.json
X35|DDR5 与 HBM3/4 命令历史|自建|timing|v12|13 种配置、225 组历史，按参数和方向归并变异|与 B071、X08 交叉，模型估值不能用于认证|results/v12/timing.json
X36|OpenHBM|工具或仿真|fsm|v12|18 条单 bank FSM 回放，比较预充电保护|本地重配参数和测试台，未测完整控制器|results/v12/timing-rtl.json
X37|同预算函数首答|自建|panel|v12|三个模型配置、4 个任务。144 个合成输入和 29 条 X23 实测模组|只测同一厂商，留出 96 个输入未评分|results/v12/statistics.json
X38|换件干预与缺测|自建|swap|v12|192 组情形各 4 种观测，复用 X37 首答|事后生成，公开校准，不能增加独立提交数|results/v12/transfer.json
X39|MixedWM38|数据派生|mixed|v13|去除异常图和对称重复后，用 7890 张训练、29000 张未见混合图测试|实测和生成混合，非 B111 问答|results/v13/mixed.json
X40|agentic-tcad 100 nm|原题复判|control|v13|4 种方法各 3 个历史记录，复核损失、成功和惩罚次数|教学对照，非 B115 的仿真|results/v13/papers.json
X41|gem5 3490|案例改编|turnaround|v13|两处 DDR5 配置与读写切换式，复核 3 档速率|公开源码静态分析，只有 4400 在所选手册速率内|results/v13/device.json
X42|NCCL 1453|案例改编|hbmlog|v13|H100 HBM3 性能工单的现场计数器读回|缺暴露时间、堆叠与裸片结案|results/v13/device.json
X43|DDR5 与 HBM 列命令|自建|columns|v13|9 种配置，93 条历史，比较写模式，125/138 参数变异检出|局部手册与 B071 模型分列，未覆盖完整标准|results/v13/timing.json
X44|主动实验与证据判断|自建|policy|v13|一台机器的 32 组实测、48 组合成处置和 36 组实验树|3 个任务各一份首答，9 次请求，隐藏输入不随包|results/v13/summary.json
X45|主机恢复压力复验|自建|rescue|v13|60 组新实测，180 条公开动作序列逐一计分|同一主机，复用 X44 首答。事后分析|results/v13/followup.json
X46|Calchas HBM2 现场|数据派生|field|v13|20391 条现场记录，按站点与时间隔离，24 小时 UER 预测|公开数据。SID 含多颗裸片。非 HBM3 或 HBM4|results/v13/field.json
X47|VTS 2025 DDR4 保持性|数据派生|row|v14|四个模组示例，七个模组的 448 个块，共 14336 个行预测|90°C 下的相对弱行。来源前缀无法证明不同批次|results/v14/scores.json
X48|Mess 高负载延迟|数据派生|curve|v14|两组示例，三个主试平台和四个追加产品，分别 140、151 组|与 X28 同源，不能推导逐裸片风险|results/v14/transfer.json
X49|并发访存筛查|自建|traffic|v14|60 组新测量，48 组盲评、12 组保留|同一主机的延迟超限，未发现已评输入的完整性错误|results/v14/summary.json
X50|前瞻误放复测|自建|windows|v14|两批各 72 组，先记录决策再测两个窗口。后批保留逐组计时|首轮之后的探索，不增加任务样本|results/v14/traced.json
X51|DDR5 动态门控及 HBM 再激活|自建|timing|v14|96 组 DDR5 多写历史，25 组 HBM 组合历史，50 个扰动|厂商局部最低间隔与模拟器假设分列|results/v14/timing.json
X52|HBM4 DFI 工单 66|案例改编|dfi|v14|修复前后复验 WCK 成员和 40 个双边沿编码|接口软件问题，未获得 HBM4 裸片观测|results/v14/dfi.json
X53|Calchas 风险界限|数据派生|field|v14|基于 X46 既有三份预测，360 个窗口和每源首窗分列|仅 HBM2 事后分析，未增加请求或站点|results/v14/field.json
X54|验证设计与拒判|自建|lab|v14|在 B006、B060、B061、B111 的对照上判实验选择、路径与空间定位|局部测量和对照共用底层来源，不计原题|results/v14/lab.json
X55|SmartMem 料号与时间留出|数据派生|ticket|v15|开发 1009 条，留出 14 个料号 561 条，8 条后续告警|与 X06 同源，DDR4 告警，未确认完整随访|results/v15/field.json
X56|OpenHBM 回归工单|自建|rtl|v15|三个模块，129 个公开场景与 240 个封存测试输入|双模拟器和局部改动，未获得实物故障|results/v15/rig.json
X57|单条件成对处置|自建|pairs|v15|三类各 24 对变化和 12 对对照，沿用原答卷|同一控制器的复测，未增加独立设计|results/v15/pairs.json
X58|逐批误放审查|自建|lots|v15|逐裸片关联、整批移除与三产品轮换|只通过接口测试。未获企业数据|tools/v15/lots.py
X59|读自动预充电时序链|自建|timing|v15|9 种配置 1458 个检查点，72 次参数扰动|按厂商手册与实现分别解释|results/v15/timing.json
X60|混合缺陷盲测|数据派生|maps|v15|每类 96 张，共 288 张。两档限时诊断|原时限三份均缺测。仅公开底图|results/v15/sensitivity.json
X61|OpenHBM 约束回读|自建|state|v15|两个模块的 60 个方案导出和重新加载|只看路径裕量漏掉 4 个复位约束差异|results/v15/state.json
X62|PLIC 设计与生成时钟|案例改编|plic|v15|SDCoder 图 2 约束迁移与分频边沿核对|两个同名同源模块只计一个设计。论文网表身份未核|results/v15/clock.json"""


def inventory():
    with Path("data/v15/review.csv").open(encoding="utf-8-sig") as fh:
        reviewed15 = {r["id"]:r for r in csv.DictReader(fh)}
    with Path("data/v14/review.csv").open(encoding="utf-8-sig") as fh:
        reviewed14 = {r["id"]:r for r in csv.DictReader(fh)}
    with Path("data/v13/review.csv").open(encoding="utf-8-sig") as fh:
        reviewed13 = {r["id"]:r for r in csv.DictReader(fh)}
    with Path("data/v12/upstream.csv").open(encoding="utf-8-sig") as fh:
        reviewed12 = {r["id"]: r for r in csv.DictReader(fh)}
    with Path("data/v11/review.csv").open(encoding="utf-8-sig") as fh:
        reviewed = {r["id"]: r for r in csv.DictReader(fh)}
    additions = json.loads(Path("data/v10/upgrade.json").read_text())
    with Path("data/v9/review.csv").open(encoding="utf-8-sig") as fh:
        update = {r["id"]: r for r in csv.DictReader(fh)}
    with REFS.open(encoding="utf-8-sig") as source:
        rows = list(csv.DictReader(source))
    for i, r in enumerate(rows, 1):
        if r["id"] != f"B{i:03d}":
            raise ValueError("catalog IDs changed")
        mapped = i in LINKS
        if mapped != (r["v06"] != "未见接入" or r["v07"] != "沿用审查状态"):
            raise ValueError("unreviewed mapping: " + r["id"])
        mode, unit, rev, evidence = LINKS.get(i, ("未见接入", "", "", str(REFS)))
        r.update(mode=mode, unit=unit, version=rev, evidence=evidence)
        if not mapped:
            r.update(
                {
                    k: update[r["id"]][k]
                    for k in (
                        "priority",
                        "area",
                        "mode09",
                        "value",
                        "limit_or_next",
                        "evidence09",
                    )
                }
            )
            mode10, what, limit, slug = additions.get(
                r["id"], (r["mode09"], r["value"], r["limit_or_next"], "")
            )
            r.update(
                mode10=mode10,
                value10=what,
                limit10=limit,
                evidence10=f"results/v10/{slug}.json" if slug else r["evidence09"],
            )
            latest = reviewed.get(r["id"], {})
            for prefix in ("mode", "value", "limit", "evidence"):
                r[prefix + "11"] = latest.get(prefix + "11", r[prefix + "10"])
                r[prefix + "12"] = reviewed12.get(r["id"], {}).get(prefix + "12", r[prefix + "11"])
                r[prefix + "13"] = reviewed13.get(r["id"], {}).get(prefix + "13", r[prefix + "12"])
                r[prefix + "14"] = reviewed14.get(r["id"], {}).get(prefix + "14", r[prefix + "13"])
                r[prefix + "15"] = reviewed15.get(r["id"], {}).get(prefix + "15", r[prefix + "14"])
    for row in EXTRA.splitlines():
        code, name, mode, unit, rev, what, limit, proof = row.split("|")
        rows.append(
            {
                "id": code,
                "name": name,
                "type": "补充",
                "mode": mode,
                "unit": unit,
                "version": rev,
                "execution": what,
                "boundary": limit,
                "evidence": proof,
            }
        )
    with Path("data/v16/review.csv").open(encoding="utf-8-sig") as fh:
        for row, review in zip(rows, csv.DictReader(fh), strict=True):
            if row["id"] != review["id"]:
                raise ValueError("inconsistent audit ID")
            row.update(review)
    with Path("data/v17/review.csv").open(encoding="utf-8-sig") as fh:
        updates = list(csv.DictReader(fh))
    tab = {r["id"]: r for r in rows}
    if len({r["id"] for r in updates}) != len(updates):
        raise ValueError("duplicate v17 source")
    for update in updates:
        tab[update["id"]].update(update)
    with Path("data/v18/review.csv").open(encoding="utf-8-sig") as fh:
        updates = list(csv.DictReader(fh))
    if len({r["id"] for r in updates}) != len(updates):
        raise ValueError("duplicate v18 source")
    for update in updates:
        tab[update["id"]].update(update)
    with Path("data/v19/review.csv").open(encoding="utf-8-sig") as fh:
        updates = list(csv.DictReader(fh))
    if len(updates) != len(tab) or {r["id"] for r in updates} != tab.keys():
        raise ValueError("v19 readiness must cover every source exactly once")
    for update in updates:
        tab[update["id"]].update(update)
    for key, overlay in assessment.sources().items():
        if key not in tab:
            raise ValueError("unknown v22 source: " + key)
        tab[key].update(overlay)
    return rows


def ledger():
    out = io.StringIO()
    fields = "id name type mode unit version execution boundary evidence page v06 v07 result url priority area mode09 value limit_or_next evidence09 mode10 value10 limit10 evidence10 mode11 value11 limit11 evidence11 mode12 value12 limit12 evidence12 mode13 value13 limit13 evidence13 mode14 value14 limit14 evidence14 mode15 value15 limit15 evidence15 role16 group16 note16 evidence16 update17 evidence17 update18 evidence18 use19 ready19 update19 boundary19 evidence19 layer22 mode22 update22 evidence22"
    w = csv.DictWriter(out, fields.split(), lineterminator="\n")
    w.writeheader()
    w.writerows(inventory())
    return "\ufeff" + out.getvalue()


def load(name):
    return json.loads(Path("results", name + ".json").read_text(encoding="utf-8"))


def dump(data):
    return (
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        + "\n"
    )


def exercise(dest=None):
    """Give public questions to fixed policies and send their files to real graders."""
    forms = {s: bench7.export(s) for s in sorted(set(EXAMPLES.values()))}
    keys = sorted(forms["ddr"])
    inputs = {
        "ddr_allow": dict.fromkeys(keys, [True] * 3),
        "ddr_deny": dict.fromkeys(keys, [False] * 3),
        "ddr_one": {keys[0]: [True] * 3},
        "pilot_fixed_A": dict.fromkeys(forms["pilot"], "A"),
        "dream_infeasible": dict.fromkeys(forms["dream"]["questions"], "infeasible"),
        "certificate": {"minimum": 31, "feasible": False},
    }
    out = {}
    if dest:
        for suite, form in forms.items():
            (dest / (suite + ".questions.json")).write_text(
                dump(form), encoding="utf-8"
            )
    for name, suite in EXAMPLES.items():
        answer = dump(inputs[name])
        details = bench7.grade(suite, bench7.parse(answer))
        if dest:
            (dest / (name + ".json")).write_text(answer, encoding="utf-8")
            (dest / (name + ".score.json")).write_text(dump(details), encoding="utf-8")
        out[name] = {k: v for k, v in details.items() if k != "outcomes"}
    out["toy_paired"] = panel.paired([1, 1, 0, -1, 1], ["a", "a", "b", "c", "d"])
    out["toy_holm"] = panel.holm([0.01, 0.03, 0.04])
    return out


def demo(dest):
    dest.mkdir(parents=True, exist_ok=False)
    summary = exercise(dest)
    (dest / "summary.json").write_text(dump(summary), encoding="utf-8")
    return summary


def transfer():
    """Recompute the two aggregation rules from the 30 individual predictions."""
    trial = load("v4/transfer")
    folds = [fold["points"] for fold in trial["folds"]]
    if not trial["exploratory"] or trial["production_authorized"]:
        raise ValueError("transfer trial scope has changed")
    out = {
        "fold_sizes": [len(points) for points in folds],
        "macro": {},
        "module_weighted": {},
    }
    for model in ("subject", "copy_cc"):
        errors = [
            [abs(p["target"] - p["predictions"][model]) for p in points]
            for points in folds
        ]
        macro = statistics.mean(statistics.mean(fold) for fold in errors)
        pooled = statistics.mean(e for fold in errors for e in fold)
        for name, value in (("macro", macro), ("module_weighted", pooled)):
            if not math.isclose(value, trial[name]["mae_" + model], abs_tol=1e-10):
                raise ValueError("transfer aggregation mismatch")
            out[name][model] = round(value, 4)
    return out


def snapshot():
    obs = {}
    for name in ("pilot", "stress"):
        raw = load("v8/" + name)
        rec = raw["records"].values()
        if raw["pairs"] or raw["rankable"] or raw["enterprise_acceptance"] != "pending":
            raise ValueError("review eligibility before updating the handbook")
        obs[name] = {
            "model": raw["model"],
            "tasks": len(rec),
            "delivered": sum(a["delivered"] for a in rec),
            "hidden_pass": sum(a["graded"]["correct"] for a in rec),
            "hidden_total": sum(a["graded"]["total"] for a in rec),
            "median_seconds": round(statistics.median(a["seconds"] for a in rec), 2),
            "results": {k: v["passed"] for k, v in raw["by_provider"].items()},
            "budget": load(f"v8/{name}-plan")["config"],
        }
    src = inventory()
    rows = [r for r in src if r["type"] != "补充"]
    r = load("v8/resample")["replay"].values()
    return {
        "baseline": BASE,
        "v18": load("v18/summary"),
        "v19": load("v19/summary"),
        "v20": load("v20/summary"),
        "v21": load("v21/summary"),
        "v22": load("v22/summary"),
        "v17": load("v17/summary"),
        "v16": load("v16/summary"),
        "v15": {
            "by_status": dict(Counter(x["mode15"] for x in rows if x.get("mode15"))),
            "pending_p1": sum(x.get("priority") == "P1" and x["mode15"] == "待接入" for x in rows),
            "primary": load("v15/summary"),
            "engineering": load("v15/lab"),
            "field": load("v15/field"),
            "timing": {k:v for k,v in load("v15/timing").items() if k!="rows"},
        },
        "v14": {
            "by_status": dict(Counter(x["mode14"] for x in rows if x.get("mode14"))),
            "pending_p1": sum(x.get("priority") == "P1" and x["mode14"] == "待接入" for x in rows),
            "primary": load("v14/summary"),
            "second_products": load("v14/transfer"),
            "windows": load("v14/windows"),
            "clock_audit": load("v14/traced"),
            "calchas": load("v14/field"),
            "timing": {k:v for k,v in load("v14/timing").items() if k not in ("hbm","ddr")},
            "local_lab": load("v14/lab"),
        },
        "v13": {
            "by_status": dict(Counter(x["mode13"] for x in rows if x.get("mode13"))),
            "pending_p1": sum(x.get("priority") == "P1" and x["mode13"] == "待接入" for x in rows),
            "timing": load("v13/timing")["summary"],
            "mixed": load("v13/mixed")["audit"],
            "gate": load("v13/gates"),
            "primary": load("v13/summary"),
            "followup": load("v13/followup"),
            "calchas": load("v13/field"),
        },
        "v12": {
            "by_status": dict(Counter(x["mode12"] for x in rows if x.get("mode12"))),
            "pending_p1": sum(x.get("priority") == "P1" and x["mode12"] == "待接入" for x in rows),
            "timing": load("v12/timing")["summary"],
            "rtl": load("v12/timing-rtl")["summary"],
            "ddr5_mae_fit": load("v12/device")["ddr5"]["macro_mae_fit"],
            "hbm4": load("v12/device")["hbm4"],
            "primary": load("v12/statistics"),
            "post_hoc": load("v12/transfer"),
        },
        "v11": {
            "by_status": dict(Counter(x["mode11"] for x in rows if x.get("mode11"))),
            "pending_p1": sum(
                x.get("priority") == "P1" and x["mode11"] == "待接入" for x in rows
            ),
            "trial": {
                k: t["metrics"]
                for k, t in load("v11/pilot")["providers"]["OpenAI"].items()
            },
            "refresh": load("v11/refresh")["summary"],
            "diagnostics": load("v11/diagnostics"),
            "wafer": load("v11/wafer")["audit"],
        },
        "v10": {
            "by_status": dict(Counter(x["mode10"] for x in rows if x.get("mode10"))),
            "pending_p1": sum(
                x.get("priority") == "P1" and x["mode10"] == "待接入" for x in rows
            ),
            "trial": {
                k: r.get("metrics", r["status"])
                for k, r in load("v10/pilot")["providers"]["OpenAI"].items()
            },
            "controls": load("v10/diagnostics"),
            "sensitivity": load("v10/sensitivity"),
            "event_counts": load("v10/cases")["counts"],
            "reserve": json.loads(Path("data/v10/packets.json").read_bytes())[
                "reserve"
            ],
        },
        "v09": {
            "by_priority": dict(
                Counter(x["priority"] for x in rows if x.get("priority"))
            ),
            "by_status": dict(Counter(x["mode09"] for x in rows if x.get("mode09"))),
            "calibration": {
                k: r.get("metrics", r["status"])
                for k, r in load("v9/pilot")["providers"]["OpenAI"].items()
            },
            "stress": load("v9/stress")["providers"]["OpenAI"]["metrics"],
            "new_reserve": json.loads(Path("data/v9/reserve.json").read_bytes())["n"],
            "intervals": load("v9/intervals"),
        },
        "references": len(rows),
        "extra": len(src) - len(rows),
        "by_type": dict(Counter(x["type"] for x in rows)),
        "by_use": dict(Counter(x["mode"] for x in rows)),
        "v7_updates": [x["id"] for x in rows if x["v07"] != "沿用审查状态"],
        "native_replay_entries": len(load("v7/repeat")["matched"]),
        "ddr_mutations": load("v7/ddr")["mutations"],
        "historical_semi": load("v7/semi")["summary"],
        "transfer_mae": transfer(),
        "observations": obs,
        "rankable": False,
        "enterprise_acceptance": "pending",
        "reserve": {
            k: load("v8/reserve")[k] for k in ("mechanisms", "hidden", "status")
        },
        "resample": {
            "matched": sum(x["matched"] for x in r),
            "inputs": sum(x["n"] for x in r),
        },
        "examples_not_models": exercise(),
    }


def check():
    current = snapshot()
    for path, expected in ((CSV, ledger()), (STATS, dump(current))):
        if path.read_text(encoding="utf-8") != expected:
            raise ValueError(f"stale {path}")
    for r in inventory():
        for field in ("evidence", "result", "evidence09", "evidence10", "evidence11", "evidence12", "evidence13", "evidence14", "evidence15", "evidence16", "evidence17", "evidence18", "evidence19", "evidence22"):
            value = r.get(field)
            if value and not Path(value).exists():
                raise ValueError(value)
    text = GUIDE.read_text(encoding="utf-8")
    for label, count in current["by_use"].items():
        if f"| {label} | {count} |" not in text:
            raise ValueError("review counts in source table: " + label)
    if len(text.split("<!-- page -->")) != 130:
        raise ValueError("review pagination and contents")

    anchors = re.findall(r'<a id="(s\d+)"></a>', text)
    if anchors != [f"s{i:02d}" for i in range(1, len(anchors) + 1)] or not anchors:
        raise ValueError("chapter sequence")
    for target in re.findall(r"\]\(([^)]+)\)", text):
        if target.startswith("#") and target[1:] not in anchors:
            raise ValueError(target)
        if (
            not target.startswith(("#", "https://"))
            and not (GUIDE.parent / target).exists()
        ):
            raise ValueError(target)
    if fingerprint() not in WEB.read_text(encoding="utf-8"):
        raise ValueError("rebuild offline HTML")
    if not PDF.read_bytes().startswith(b"%PDF") or hashlib.sha256(
        PDF.read_bytes()
    ).hexdigest() not in WEB.read_text(encoding="utf-8"):
        raise ValueError("missing printable handbook")
    print(
        f"Checked {len(anchors)} chapters, {len(inventory())} source rows, public links and offline examples."
    )


def fingerprint():
    h = hashlib.sha256()
    for path in [
        GUIDE,
        CSV,
        STATS,
        Path("tools/render_handbook.py"),
        Path("data/v9/review.csv"),
        Path("results/v9/manifest.json"),
        Path("results/v10/manifest.json"),
        Path("results/v11/manifest.json"),
        Path("results/v12/manifest.json"),
        Path("results/v13/manifest.json"),
        Path("results/v14/manifest.json"),
        Path("results/v15/manifest.json"),
        Path("results/v16/manifest.json"),
        Path("results/v17/manifest.json"),
        Path("results/v18/manifest.json"),
        Path("results/v19/manifest.json"),
        Path("results/v20/manifest.json"),
        Path("results/v21/manifest.json"),
        Path("results/v22/manifest.json"),
    ]:
        h.update(path.read_bytes())
    return h.hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser("check")
    sub.add_parser("index")
    sub.add_parser("summary")
    sub.add_parser("demo").add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.op == "index":
        CSV.write_text(ledger(), encoding="utf-8")
        STATS.write_text(dump(snapshot()), encoding="utf-8")
    elif args.op == "demo":
        print(dump(demo(args.directory)))
    elif args.op == "check":
        check()
    else:
        print(dump(snapshot()))
