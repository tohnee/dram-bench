"""Reproducible external quantitative proxies, with paired languages and no internal task text."""

import json
import math
import random
import re
from collections import Counter

STRATA = "模拟电路 DRAM器件 存储架构 数字电路 射频 信号系统 CP基础 CP进阶 CP实务 器件设计 DRAM中文 DRAM英文 综合教材 制造工艺 模拟基础 半导体器件".split()
COUNTS = [105, 100, 100, 194, 133, 148, 328, 79, 282, 143, 400, 400, 406, 469, 112, 500]


def example(g, k, r):
    n = r.randint
    a, b, c = n(16, 97), n(10, 89), n(4, 28)
    en = g == 12
    if g == 1:
        if k == 0:
            return (
                f"理想一阶RC低通，R={a * 10} Ω，C={b} pF。单位阶跃输出10%到90%上升时间(ns)？",
                math.log(9) * a * b / 100,
                dict(r=a * 10, c=b),
            )
        if k == 1:
            return (
                f"理想反相放大器，输入电阻{b} kΩ，反馈{a} kΩ，输入{c} mV，无削顶。输出(mV)？",
                -a * c / b,
            )
        return (
            f"忽略沟道长度调制，共源级gm={a} mS，漏极电阻{b} Ω，外接{c * 10} Ω负载。中频电压增益绝对值？",
            a / (1000 / b + 100 / c),
        )
    if g == 2:
        if k == 0:
            return (
                f"存储电容{c} fF，恒定漏电{b} fA，最多掉压{a} mV。最长时间(ms)？",
                a * c / b,
            )
        if k == 1:
            return (
                f"单元电容{c} fF，比预充位线高{a * 5} mV。位线电容{b * 4} fF。理想共享后位线抬升多少mV？",
                5 * a * c / (c + 4 * b),
            )
        return (
            f"平板电容，相对介电常数{c}，面积0.{a} µm²，介质厚度{b} nm。取ε₀=8.854 pF/m，忽略边缘。电容(fF)？",
            8.854 * c * (a / 100) / b,
        )
    if g == 3:
        if k == 0:
            return (
                f"单bank，读请求初始发生行冲突，可以立即PRE。tRP={c}ns、tRCD={a}ns、读延迟={b}ns。忽略量化与队列，首数据最早延迟(ns)？",
                a + b + c,
            )
        if k == 1:
            return (
                f"每隔{a * 100} ns进行一次全bank刷新，阻塞{b * 5} ns，不重叠。刷新损失的时间比例(%)？",
                5 * b / a,
            )
        return (
            f"按字节计，每行{a * 64} B，共{b * 1024}行/bank，{c}个bank，无冗余。总容量(MiB)？",
            a * b * c / 16,
        )
    if g == 4:
        if k == 0:
            return (
                f"单周期同步路径tCQ={a}ps、组合延迟{b * 10}ps、建立时间{c}ps，捕获时钟晚到{c // 2}ps。不考虑抖动，最小时钟周期(ps)？",
                a + 10 * b + c - c // 2,
            )
        if k == 1:
            return (
                f"发送时钟到达0ps，接收时钟到达{c}ps，最短tCQ={a}ps，最小数据路径延时{b}ps，hold要求{c // 2}ps。保持裕量(ps，正值为通过)？",
                a + b - c - c // 2,
            )
        return (
            f"正沿分频计数器每{c}个输入周期翻转一次。输入{a * b} MHz，输出稳态频率(MHz)？",
            a * b / (2 * c),
        )
    if g == 5:
        if k == 0:
            return f"无损传输线Z₀={a} Ω，纯阻性负载{b + 100} Ω。电压反射系数的模？", (
                100 + b - a
            ) / (100 + b + a)
        if k == 1:
            return f"中心频率{a * 100}MHz，两个半功率点相距{b}MHz。加载Q？", 100 * a / b
        return f"电阻{a} Ω上正弦波的峰峰值{b * 10}mV。平均功率(µW)？", (10 * b) ** 2 / (
            8 * a
        )
    if g == 6:
        if k == 0:
            return (
                f"实正弦{a * 3 + b}kHz以{a}kSa/s均匀采样，折叠到第一奈奎斯特区，混叠频率(kHz)？",
                min(b % a, a - b % a),
            )
        if k == 1:
            return (
                f"采样率{a * 1000}Hz，对{b * 128}点实信号直接做同点数DFT。相邻频点间距(Hz)？",
                a * 1000 / (b * 128),
            )
        return (
            f"对称线性相位FIR有{2 * a + 1}抽头，采样率{b}MHz。通带群延时(µs)？",
            a / b,
        )
    if g == 7:
        m = 100 * a
        bad = b * 5
        if k == 0:
            return (
                f"CP实测{m}颗，初测失败{bad}颗，只有其中{c}颗复测合格。按每颗最终一次结论，良率(%)？",
                100 * (m - bad + c) / m,
            )
        if k == 1:
            return (
                f"有效die {m + b}颗，理想并测{c}颗，最后不足一组也用一次接触。最少touchdown次数？",
                math.ceil((m + b) / c),
            )
        return f"探针台有效运行{a}min，期间共测{b * 10 + c}颗。按有效时间折算UPH？", (
            b * 10 + c
        ) * 60 / a
    if g == 8:
        if k == 0:
            return (
                f"无真失效。两次错误拒绝独立，首测误拒率{a / 10}%，重测误拒率{b / 10}%，仅失败才重测。最终误拒(ppm)？",
                a * b,
            )
        if k == 1:
            return (
                f"site A测{a * 10}颗有{c}颗坏，site B测{b * 12}颗有{c + 2}颗坏，无重测。合并失效率(%)？",
                100 * (2 * c + 2) / (a * 10 + b * 12),
            )
        return (
            f"独立随机抽样{a * 100 + b}颗零失效。二项分布单侧精确95%失效率上限(ppm)？",
            (1 - 0.05 ** (1 / (a * 100 + b))) * 1e6,
        )
    if g == 9:
        if k == 0:
            return (
                f"两线量测，电流{c}mA，总压降{a * 10}mV，每根引线电阻{b / 100} Ω。扣除两根引线后的DUT电阻(Ω)？",
                a * 10 / c - 2 * b / 100,
            )
        if k == 1:
            return (
                f"同一批die中，漏电失败{a + c}颗，功能失败{b + c}颗，两者重叠{c}颗，无其他失败。去重后的坏die有几颗？",
                a + b + c,
            )
        return (
            f"芯片合格上限{a * 10}mV，测试读数相对真值误差界±{b}mV，另保留{c}mV工程余量。保证不误放的最高读数(mV)？",
            10 * a - b - c,
        )
    if g == 10:
        if k == 0:
            return (
                f"方块电阻{a} Ω/□，矩形条长{b * 2}µm、宽{c / 10}µm，忽略接触。总电阻(Ω)？",
                a * b * 20 / c,
            )
        if k == 1:
            return (
                f"长沟道饱和区平方律，μCox={a} µA/V²，W/L={c}，过驱动{b * 10}mV，忽略沟道长度调制。漏电流大小(µA)？",
                0.5 * a * c * (b / 100) ** 2,
            )
        return (
            f"单位面积栅氧电容{a / 10} fF/µm²，W={b}µm，L={c / 100}µm。忽略寄生，全栅氧电容(fF)？",
            a * b * c / 1000,
        )
    if g in (11, 12):
        if k == 0:
            t = a * 100
            return (
                f"Sustained bus utilization {b}% at {t} MT/s, {c * 8} data bits per transfer. Useful decimal GB/s?"
                if en
                else f"总线{t} MT/s，每次{c * 8}个数据位，有效利用率{b}%。有效吞吐量(十进制GB/s)？"
            ), t * c * b / 1e5
        if k == 1:
            return (
                f"Minimum delay {b * 100 + c} ps. Clock period {a * 10} ps. Smallest legal whole number of cycles?"
                if en
                else f"最短延时{b * 100 + c}ps，周期{a * 10}ps。最少需要几个完整周期？"
            ), math.ceil((100 * b + c) / (10 * a))
        return (
            f"ACT at 0 ns, last WR data ends at {b} ns. tRAS={a} ns and tWR={c} ns. Considering only both constraints, earliest PRE time in ns?"
            if en
            else f"0ns激活，最后写数据在{b}ns结束。tRAS={a}ns，tWR={c}ns。仅考虑这两个限制，最早何时可PRE(ns)？"
        ), max(a, b + c)
    if g == 13:
        if k == 0:
            return f"电容{a}pF由0充到{b / 10}V。最终电场储能(pJ)？", a * (
                b / 10
            ) ** 2 / 2
        if k == 1:
            return (
                f"芯片环境温度{a}°C，结到环境热阻{c}K/W，恒定耗散{b / 10}W。稳态结温(°C)？",
                a + c * b / 10,
            )
        return (
            f"CMOS开关电容{a}pF，VDD={c / 10}V，每秒发生{b}百万次0→1且同样多次1→0。理想动态功耗(µW)？",
            a * (c / 10) ** 2 * b,
        )
    if g == 14:
        if k == 0:
            return (
                f"每平方厘米随机致命缺陷均值{a / 100}，die面积{b}mm²。泊松模型下无缺陷概率(%)？",
                100 * math.exp(-a * b / 10000),
            )
        if k == 1:
            return (
                f"薄膜厚度{a * 10}nm，恒定蚀刻速率{b}nm/min。按刚好刻穿的时间再加{c}%过刻，总时间(min)？",
                10 * a / b * (1 + c / 100),
            )
        return f"均匀膜厚{a}nm，方阻{b}Ω/□，求体电阻率(µΩ·cm)。", a * b / 10
    if g == 15:
        if k == 0:
            return (
                f"理想无负载分压器，输入{a}V，上臂{b}kΩ，下臂{c}kΩ，输出对地电压(V)？",
                a * c / (b + c),
            )
        if k == 1:
            return (
                f"单极点单位增益稳定运放，增益带宽积{a}MHz，噪声增益{b}。近似闭环带宽(MHz)？",
                a / b,
            )
        return (
            f"恒定电流{a}µA给{b}pF电容充电，电压增加{c * 10}mV所需时间(ns)？",
            b * c * 10 / a,
        )
    if k == 0:
        return (
            f"均匀n型材料，n={a}×10¹⁵ cm⁻³，电子迁移率{b * 10} cm²/(V·s)，忽略空穴，q=1.6×10⁻¹⁹ C。电导率(S/cm)？",
            a * b * 0.0016,
        )
    if k == 1:
        return (
            f"理想正向二极管，理想因子1，热电压{c}mV，正向电压上升{a}mV，忽略反向项。电流变为几倍？",
            math.exp(a / c),
        )
    return f"一维少子扩散系数{a} cm²/s，寿命{b}ns。扩散长度(µm)？", math.sqrt(
        a * b / 10
    )


def tasks(short=False):
    out = []
    seen = set()
    pairs = {}
    for g, count in enumerate(COUNTS, 1):
        for i in range(count):
            tag = f"S{g:02}-{i + 1:03}"
            k = i % 3
            src = 11 if g == 12 else g
            pair = f"{src}-{i}"
            for trial in range(1000):
                rng = random.Random(f"dec16-{pair}-{trial}")
                q, val, *params = example(g, k, rng)
                if not val or q in seen:
                    continue
                if g == 12 and trial != pairs[pair]:
                    continue
                break
            else:
                raise RuntimeError(tag)
            if g == 11:
                pairs[pair] = trial
            seen.add(q)
            # Offsets chosen on either side of the true value. The correct rank varies.
            factors = rng.sample(
                [0.5, 0.75, 0.85, 0.9, 0.95, 1.05, 1.1, 1.2, 1.5, 2], 3
            )
            opts = [val] + [val * z for z in factors]
            if math.isclose(val, round(val), abs_tol=1e-9):
                delta = max(1, round(abs(val) / 10))
                opts = [val] + [
                    val + z * delta
                    for z in rng.sample(
                        [
                            z
                            for z in (-3, -2, -1, 1, 2, 3, 4)
                            if val + z * delta > 0 or val < 0
                        ],
                        3,
                    )
                ]
            options = [f"{z:.6g}" for z in opts]
            assert len(set(options)) == 4, (q, options)
            order = [0, 1, 2, 3]
            random.Random("order-" + tag).shuffle(order)
            text = (
                q
                + " "
                + " ".join(f"{x}){options[j]}" for x, j in zip("ABCD", order))
                + " Reply with the closest option letter only."
            )
            out.append(
                dict(
                    id=tag,
                    prompt=text,
                    gold="ABCD"[order.index(0)],
                    value=val,
                    track="semi",
                    family=f"S{src:02}.{k + 1}",
                    group=STRATA[g - 1],
                    pair=pair if src == 11 else None,
                    critical=False,
                    rc=params[0] if params else None,
                )
            )
    return [t for t in out if not short or int(t["id"][-3:]) <= 20]


def verify_spice(rows):
    import box

    diffs = []
    for t in rows:
        if not t["rc"]:
            continue
        r, c = t["rc"]["r"], t["rc"]["c"]
        tau = r * c
        trace = f"""External RC check
V1 in 0 PULSE(0 1 1n 0.1p 0.1p 10u 20u)
R1 in out {r}
C1 out 0 {c}p
.tran {tau / 200}p {1000 + tau * 6}p
.meas tran rise trig v(out) val=0.1 rise=1 targ v(out) val=0.9 rise=1
.end
"""
        ret = box.run(["ngspice", "-b", "-n"], stdin=trace)
        got = re.search(r"(?m)^rise\s*=\s*([.\de+-]+)", ret.stdout)
        if not got or ret.returncode:
            raise RuntimeError((ret.stderr, ret.stdout[-250:]))
        ns = float(got[1]) * 1e9
        diffs.append(dict(id=t["id"], ns=ns, relative_error=abs(ns / t["value"] - 1)))
    if not diffs or max(a["relative_error"] for a in diffs) > 0.001:
        raise ValueError("ngspice discrepancy")
    return diffs


if __name__ == "__main__":
    rows = tasks()
    print(
        json.dumps(
            dict(
                total=len(rows),
                families=len({x["family"] for x in rows}),
                distinct=len({x["prompt"] for x in rows}),
                answers=Counter(t["gold"] for t in rows),
                ngspice=verify_spice(rows),
            ),
            indent=1,
        )
    )
