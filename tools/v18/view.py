"""Static, offline workload and alert explorer. Only audited public counts are embedded."""

from pathlib import Path

from v11.core import encode, read

from v18 import field

PAGE = Path("web/review-v18.html")


def render():
    data = read(field.RESULT)["panels"]
    js = encode(data).decode().replace("<", r"\u003c")
    return TEMPLATE.replace("__PUBLIC_DATA__", js)


TEMPLATE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'">
<title>DRAM Bench · 复核成本与预警</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f6f8f8;color:#162e42;font:15px/1.6 system-ui,"PingFang SC",sans-serif}
main{max-width:1160px;margin:auto;padding:28px 24px}nav,.options,header,.badges{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:16px}
nav{font-weight:650;letter-spacing:1px;padding-bottom:14px;border-bottom:1px solid #cbd8dd;font-size:13px}a{color:#006a62}
h1{font-size:clamp(25px,4vw,38px);margin:18px 0 0;letter-spacing:-1px}h2{font-size:17px;margin:22px 0 10px}
p{margin:8px 0 15px}small,.note{color:#526675;font-size:13px}label{display:flex;gap:10px;align-items:center;font-weight:550}
select{padding:9px 14px;border:1px solid #bdd0d5;border-radius:5px;background:white;color:#16384e;font-size:14px}
.options{margin:15px 0}.badges{background:#16384e;color:white;padding:19px 24px;border-radius:9px}.badges strong{display:block;font-size:25px;font-weight:600}
.badges small{color:#bbd6df}.scroll{overflow-x:auto;background:white;border:1px solid #d3e0e1;border-radius:8px}
table{width:100%;border-collapse:collapse;white-space:nowrap;font-size:14px}th,td{padding:10px 12px;text-align:right;border-bottom:1px solid #e2ebef;font-variant-numeric:tabular-nums}
th:first-child,td:first-child{text-align:left;position:sticky;left:0;background:inherit}tr{background:white}tbody tr:hover{background:#f2faf7}thead tr{background:#e9f1f2}
.track{background:#e8eef0;display:flex;height:11px;min-width:130px;border-radius:3px;overflow:hidden}
.good{background:#00756d}.late{background:#ce8134}.dot{display:inline-block;width:11px;height:11px;border-radius:2px;margin:0 4px 0 12px}
aside{background:#edf3f4;border-left:4px solid #317b76;padding:12px 16px;margin:17px 0}
@media(max-width:650px){main{padding:14px}.badges>div{min-width:40%}.options{display:grid;gap:8px}label{justify-content:space-between}td,th{padding:9px;font-size:13px}}
</style></head>
<body><main><nav>DRAM BENCH　/　v0.18 <a href="handbook.html#s93">返回判读手册</a></nav>
<header><h1>相同复核名额下，能提前发现多少告警？</h1></header>
<p class="note">公开 DDR4 序列记录 · 每天在 UTC 零时决策 · 随后观察 60 天 · 所有候选策略使用同一组可见信息</p>
<div class="options">
<label>队列<select id="cohort"><option value="all">全部入组</option><option value="late">2024 年 3 月起</option><option value="single_position">首日单位置</option><option value="new_part">前版特征缓存未见料号</option></select></label>
<label>累计复核比例<select id="cost"><option value="1">1%</option><option selected value="5">5%　主试</option><option value="10">10%</option></select></label>
<label>最低预警时间<select id="lead"><option value="1">1 天</option><option selected value="7">7 天　主试</option><option value="30">30 天</option></select></label>
</div><section id="stats" class="badges" aria-live="polite"></section>
<h2>逐轮结果　<small><i class="dot good"></i>达到提前量 <i class="dot late"></i>已复核但时间不足 <i class="dot" style="background:#e8eef0"></i>漏失</small></h2>
<div class="scroll"><table><thead><tr><th>规则或独立首答</th><th>全部告警的去向</th><th>达标 / 全部</th><th>漏失率</th><th>误放 / 放行</th><th>误放率</th><th>误拦</th><th>平均提前天数</th></tr></thead><tbody id="body"></tbody></table></div>
<p id="cap" class="note"></p>
<aside><b>怎样使用</b>　主试固定在全部入组、5% 名额、至少提前 7 天。切换队列会按子集重新分配每天的额度。不同视图有重叠，不能累加样本或挑最高一格排名。原始策略只生成一次。</aside>
<p class="note">漏失率的分母是登记告警数，误放率的分母是模拟放行数。误拦表示复核了未见登记告警的对象。平均提前天数把漏失记为零，按全部告警计算。“—”表示分母为零。数据没有完整在役证明。各策略假定单次复核等价，未计真实工时。只运行了同一厂商的两个配置，另五家、资深工程师及协作结果均缺测。</p>
<p class="note"><a href="../docs/review-v18.zh.md">协议与局限</a>　·　<a href="../results/v18/field.json">聚合证据</a>　·　<a href="../docs/arms-v18.zh.md">企业四组验收</a></p></main>
<script>
const panels=__PUBLIC_DATA__;
const node=id=>document.getElementById(id), number=x=>x.toLocaleString('zh-CN');
const label={count:'首日日志量',recent:'末六小时日志量',locations:'不同地址数',persistence:'活跃小时数',null:'同分对照'};
const pct=x=>x===null?'—':(100*x).toFixed(3)+'%';
function update(){
 const p=panels[node('cohort').value], c=node('cost').value,d=node('lead').value;
 const cards=[['入组记录',p.n],['复核名额',p.methods.count.costs[c].review],['登记告警',p.positive],['时间上可达标',p.available[d]]];
 node('stats').innerHTML=cards.map(([title,n])=>'<div><small>'+title+'</small><strong>'+number(n)+'</strong></div>').join('');
 const methods=[...Object.keys(label),...Object.keys(p.methods).filter(k=>!Object.hasOwn(label,k)).sort((a,b)=>b.slice(2).localeCompare(a.slice(2))||a.localeCompare(b))];
 node('body').innerHTML=methods.map(key=>{
 const q=p.methods[key].costs[c],win=q.warning_counts[d],total=p.positive||1;
 const name=label[key]||('GPT-'+key.slice(6,9)+' Astra · '+(1+Number(key[0])));
 const bar='<div class="track" title="达标 '+win+'，时间不足 '+(q.hit-win)+'，漏失 '+q.miss+'"><span class="good" style="width:'+100*win/total+'%"></span><span class="late" style="width:'+100*(q.hit-win)/total+'%"></span></div>';
 return '<tr>'+[name,bar,win+' / '+p.positive,pct(q.miss_rate),q.miss+' / '+number(q.released),pct(q.escape_rate),number(q.false_hold),q.lead_days_per_alarm===null?'—':q.lead_days_per_alarm.toFixed(2)].map(v=>'<td>'+v+'</td>').join('')+'</tr>'}).join('');
 const cap=p.opportunity;
 node('cap').textContent=(c==='5'&&d==='7'?'按当天名额，即使预知结局也最多提前一周命中 '+cap.max_week+' 条。每天随机选择的理论期望为 '+cap.random_week.toFixed(2)+' 条。':'')+' 当前队列中，'+p.no_tail_negative+' 条无告警记录的观察窗末及以后未再见日志。';
}
document.querySelectorAll('select').forEach(el=>el.addEventListener('change',update));update();
</script></body></html>
"""

if __name__ == "__main__":
    PAGE.write_text(render(), encoding="utf-8")
