"""Portable evidence browser."""

from .ddr import R
from pathlib import Path
import json

PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>DRAM Bench · 0.6</title>
<style>
*{box-sizing:border-box}body{margin:auto;background:#f6f8fb;color:#132942;font:15px/1.65 system-ui,sans-serif;font-variant-numeric:tabular-nums}
main{max-width:1100px;margin:auto;padding:36px 4%}header,nav{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}header{font-weight:700;letter-spacing:1px;border-bottom:1px solid #ced9e3;padding-bottom:15px}
h1{font-size:clamp(26px,4vw,42px);line-height:1.25;margin:32px 0 8px;letter-spacing:-1px}h2{font-size:21px;margin:0}
p,small{color:#496276}small{font-size:13px}b,a{color:#08685d}a{text-underline-offset:4px}
nav{justify-content:start;margin:24px 0 15px}button,select{background:white;color:#284966;padding:9px 14px;border:1px solid #c9d5e0;border-radius:7px;font:inherit;cursor:pointer}button[aria-pressed=true]{background:#143954;color:white}
section{background:white;border:1px solid #dce5ec;border-radius:12px;margin:14px 0;padding:clamp(14px,3vw,26px)}.overflow{overflow:auto}
table{width:100%;border-collapse:collapse;white-space:nowrap;text-align:right}th,td{padding:11px 12px;border-bottom:1px solid #e6edf2}th{color:#527084;font-size:13px}td:first-child,th:first-child{text-align:left;padding-left:0}td:last-child,th:last-child{padding-right:0}
.warn{color:#984700;background:#fff3df;padding:4px 8px;border-radius:5px}
meter{width:100px;vertical-align:middle;margin-right:12px}footer{margin-top:28px}
</style>
<main><header><span>DRAM BENCH　 /　 06</span><small>2026.12.17　·　公开研究版</small></header>
<h1>模型答对了，换个顺序呢？</h1><p>3 款本地模型　·　147 组镜像题　·　882 次单词元选择　·　无跨域总榜</p>
<nav></nav><div id="view"></div>
<footer><small>公开诊断不可用于 JEDEC 认证或量产放行。内部封存事件 0 条，待仲裁争议 6 组。　<a href="https://github.com/tohnee/dram-bench/blob/main/docs/review-v6.zh.md">查阅方法和限制 ↗</a></small></footer></main>
<script>
const data=__DATA__,v=document.querySelector('#view'),nav=document.querySelector('nav'),names=['Qwen2.5 0.5B','Coder 0.5B','Coder 1.5B'],titles=['DDR5 判断','DIMM 工单','SECOM 制程','故障注入','工程恢复'];
const pct=x=>(100*x).toFixed(1)+'%',table=(h,r)=>'<div class="overflow"><table><thead><tr>'+h.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+r.map(a=>'<tr>'+a.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table></div>';
const card=(h,x)=>'<section><h2>'+h+'</h2>'+x+'</section>';
function render(i){
nav.innerHTML=titles.map((x,j)=>`<button aria-pressed="${i===j}" onclick="render(${j})">${x}</button>`).join('');
if(i===3){v.innerHTML=card('102 / 104 个单拍错误被检出','<p>52 个局部条件各放宽和收紧一拍。两套实现对全部 156 个原始边界点判断一致。x8 的四次激活窗口在提前一拍时也受 tRRD_S 限制。</p><select aria-label="筛选时序" onchange="filterRows(this.value)"><option value="">全部配置</option><option>未独立检出</option><option>4800</option><option>5600</option></select><div id="grid"></div>');filterRows('');return}
if(i===4){v.innerHTML=card('六次修复回放 · 上游测试',table(['LiteDRAM PR','替换源文件','修复前','修复后','测试方法'],Object.entries(data.repo).map(([k,r])=>[`<a href="https://github.com/enjoy-digital/litedram/pull/${k}">#${k}</a>`,r.files.length,r.before.passed?'通过':'失败',r.after.passed?'通过':'失败',r.after.tests]))+'<p>#481 再增加列间隔查询接口，保留原回归后通过 5 项测试。所有结果来自参考实现。</p>')+card('仿真、时序、数据库','<p>公开 RTL 参考修复 4 轮通过。OpenSTA 搜索 77 组路径尺寸，最小余量 0.55 ps。KLayout 验证 3 个版本，两个并发写入者中只有一个提交成功。</p>');return}
let t=data.stats.tracks[['ddr','smartmem','secom'][i]],n=t.pairs;
v.innerHTML=card(titles[i]+'　·　'+n+' 组','<p>每组交换 A/B 再答一次。两次都对才计入稳定答对。固定位置表示交换内容后仍选同一字母。</p>'+table(['Q4_K_M · Instruct','逐次正确率','稳定答对','固定位置','去位置偏差后'],t.models.map((m,j)=>[names[j],pct(m.correct/(2*n)),`<meter max="${n}" value="${m.both}"></meter>${m.both}/${n}`,m.fixed_position+'/'+n,pct(m.centered/n)]))+'<p>简易基线 · '+['按题给阈值计算','优先选择一月记录更多的设备','选择定向偏差总和较大者'][i]+'　<b>'+t.baseline+'/'+n+'</b>。去偏列比较两次 A 与 B 的分数差，平局计半分。</p>')+card('模型间差异 · '+t.clusters+' 个分组',table(['前者减后者','组均差','95% 区间','Holm p'],t.tests.map(x=>[x.pair.map(k=>names[k]).join(' / '),pct(x.delta),x.ci95.map(pct).join(' 至 '),x.holm.toFixed(4)]))+'<p>按'+['时序关系','设备对','日期'][i]+'分组，比较组内逐次正确率。区间为未校正自助区间，样本少时可能退化。三项比较校正后均未达 0.05。</p>');
if(i===1)v.innerHTML+=card('回到 1,451 条有记录的 DIMM · 21 条后续工单','<p>单指标告警，取最高 5% 并保留并列。这里只评估规则，语言模型仅做了上方配对题。</p>'+table(['特征','AUC','命中 / 告警','精确率','召回率'],Object.entries(data.cohort.results).map(([k,x])=>[({count:'记录数',last_week:'末周记录数',days:'活跃天数',banks:'不同存储体',addresses:'不同地址'})[k],x.auc,x.hits+' / '+x.alerts,pct(x.precision),pct(x.recall)]))+'<p>SmartMem · CC BY-NC 4.0　仅方法研究，后续未见工单的设备可能失访。</p>')
}
function filterRows(s){let rows=data.ddr.rows.filter(r=>!s||(s==='未独立检出'?!r.killed:String(r.speed)===s));document.getElementById('grid').innerHTML=table(['配置与关系','表号','名义 CK','首拍间距','−1 CK','+1 CK'],rows.map(r=>[r.id,r.source_table,r.nominal_ck,r.first_beat_gap,r.killed?'检出':'<span class="warn">受遮蔽</span>','检出']))}
render(0)
</script></html>"""
if __name__ == "__main__":
    values = {
        k: json.loads((R / (k + ".json")).read_text())
        for k in ["stats", "ddr", "repo", "cohort"]
    }
    Path("web/v6.html").write_text(
        PAGE.replace("__DATA__", json.dumps(values).replace("</", "<\\/"))
    )
