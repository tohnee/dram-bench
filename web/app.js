'use strict';
const $=s=>document.querySelector(s),data=JSON.parse($('#payload').textContent),
colors=['#1670d8','#009780','#7654ce','#bc5b13','#ac447b','#007d99','#577236','#5a72b0'],
titles={standards:['标准审查','DRAM 标准覆盖与工程实测','v0.5.0　·　公开诊断　·　2026 年 12 月 17 日'],evidence:['研发诊断','DRAM 专业能力评审','GPT-6.3 Astra Max · 公开诊断与真实模组测量 · 2026 年 12 月 17 日'],engineering:['工程实测','GPT-6.3 Astra Max · 工程能力','无定位修复、仿真调试、版图变更与制造决策 · 2026 年 12 月 17 日'],frontier:['首轮实测','GPT-6.3 Astra Max','泛编程、半导体研发与 EDA 自动化 · 2026 年 12 月 16 日'],overview:['本地对比','模型工程能力对比','公开小样本实测，分开观察代码生成、DRAM 研发与 RTL 设计。'],repair:['控制器修复','刷新逻辑修复实验','从公开仿真到边界复验，观察模型在一次工具反馈后做出的修改。'],datasets:['评测数据','数据集与评测脚本','查看上游快照、版本和下载范围。一个基准可能同时包含题目、运行器和工具依赖。'],models:['模型接入','模型与部署','区分实际使用的量化权重、供应商别名与尚未接入的部署。'],method:['方法与复现','评测方法与复现','模型只接收题面。通过原始输出、固定判题器和版本记录复核每项成绩。']},
names={code:'泛编程',semi:'半导体研发',eda:'EDA 自动化'},
states={tests_failed:'目标用例未通过',regression:'回归失败',runtime:'运行失败',pass:'通过',truncated:'达到上限',test_failure:'断言或运行异常',wrong:'答案错误',compile:'编译失败',mismatch:'仿真不匹配',invalid:'不可执行',format:'格式不符',unsupported:'受限语法',missing:'缺答',timeout:'超时',service_error:'服务异常',syntax:'语法错误',nonstop:'异常结束',simulation:'仿真异常',empty:'空答'},
profiles={main:'公开抽测',pilot:'严格 JSON',structured:'约束解码'},
notes={main:'Python 与 RTL 各固定抽取 16 题。DRAM 使用 72 道开发题，采用严格 JSON 判分。分母和任务不同，不计算总分。',pilot:'三条赛道各 16 题，共用同一条 JSON 指令。许多回答带代码围栏或仅给出裸数字，格式错误按失败处理。',structured:'与严格 JSON 组使用相同的 48 道题和 128 token 上限。解码器强制输出单字段 JSON 对象，答案仍须通过判题。'};
const el=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let view='standards',profile='main',series=[],imported=[],sortBy='code',dir=-1,ci=false,filter='',hidden=new Set(),activeTrack='eda',csv=[];
const labels=['Qwen2.5 0.5B','Qwen2.5 Coder 0.5B','Qwen2.5 Coder 1.5B'];
const short=['通用 0.5B','代码 0.5B','代码 1.5B'];
const fmt=n=>n==null?'—':Number(n).toFixed(1)+'%',dot=c=>'<i class="dot" style="background:'+c+'"></i>';
const bar=(title,sub,extra='')=>'<div class="bar panelhead"><div><h2>'+title+'</h2><p class="sub">'+sub+'</p></div>'+extra+'</div>';
const button=(k,v,on)=>'<button data-key="'+el(k)+'" class="'+(on?'on':'')+'" aria-pressed="'+on+'">'+el(v)+'</button>';
const grid=(heads,body)=>'<div class="scroll"><table><thead><tr>'+heads.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+body.join('')+'</tbody></table></div>';
const htmlrow=cells=>'<tr>'+cells.map(x=>'<td>'+x+'</td>').join('')+'</tr>';
function grouped(){
 let collection=[];
 if(profile==='custom')return imported.map((r,i)=>({name:r.meta.label||r.meta.model,nick:'M'+(i+1),idx:i,color:colors[i%colors.length],tracks:Object.fromEntries(Object.keys(r.groups).map(k=>[k,r]))}));
 data.models.forEach((m,i)=>{
 let row={name:labels[i],nick:short[i],color:colors[i],idx:i,tracks:{}};
 for(const r of data.local.runs)if(r.meta.model===m.model && (profile==='main'?['sample','dram72'].includes(r.profile):r.profile===profile))for(let k of Object.keys(r.groups))row.tracks[k]=r;
 collection.push(row);
 });
 return collection
}
function select(key){profile=key;hidden.clear();sortBy='code';dir=-1;render()}
function source(r,k){if(profile==='custom')return el(r.suite);return r.suite==='dram72'?'DRAM-ProBench · Dev':['sample','human164','verilog155'].includes(r.suite)?(k==='code'?'HumanEval · Python':'VerilogEval V2 · RTL'):'工程诊断 · Pilot'}
function chart(k,rows){
 const r=rows[0].tracks[k];if(!r)return '<div class="chart"><h3>'+names[k]+'</h3><div class="nodata muted">当前批次未覆盖</div></div>';
 const stats=r.groups[k];let lines=[0,25,50,75,100].map(n=>'<div class="grid" style="bottom:'+n+'%"><span>'+n+'%</span></div>').join('');
 let cols=rows.map(x=>{
 let g=x.tracks[k].groups[k],h=g.pct,lo=g.ci[0],hi=g.ci[1];
 return '<button class="col" aria-label="'+el(x.name)+' '+names[k]+' '+fmt(h)+' 查看逐题" data-detail="'+x.idx+':'+k+'" title="'+el(x.name)+' · '+g.passed+'/'+g.n+' · 95% CI '+lo+'–'+hi+'%"><span class="fill" style="height:'+h+'%;background:'+x.color+'"></span>'+(ci?'<i class="range" style="bottom:'+lo+'%;height:'+(hi-lo)+'%"></i>':'')+'<span class="num" style="bottom:calc('+(ci?hi:h)+'% + 4px)">'+fmt(h)+'</span><span class="xlabel">'+el(x.nick)+'</span></button>'
 }).join('');
 return '<div class="chart"><h3>'+names[k]+'<span class="tag na">'+stats.n+' 题</span></h3><div class="sub">'+source(r,k)+'</div><div class="plot">'+lines+cols+'</div></div>'
}
function overview(){
 series=grouped();let rows=series.filter(x=>!hidden.has(x.idx));
 if(!rows.length){hidden.clear();rows=series.slice()}
 const tracks=Object.keys(names).filter(k=>rows[0].tracks[k]);if(!tracks.includes(sortBy))sortBy=tracks[0];if(!tracks.includes(activeTrack))activeTrack=tracks[0];
 const sorted=rows.slice().sort((a,b)=>dir*(a.tracks[sortBy].groups[sortBy].pct-b.tracks[sortBy].groups[sortBy].pct)||a.idx-b.idx);
 const warn=profile==='custom'?'<div class="msg">本地导入文件，身份与来源未经本站核验。'+(series.some(x=>Object.values(x.tracks).some(r=>r.flags?.length))?'记录中含缺答、服务异常或身份警告。':'')+'</div>':'';
 const controls='<div class="switch"><div class="seg" id="profiles">'+Object.entries(profiles).map(([k,v])=>button(k,v,k===profile)).join('')+'</div><div class="tools sub"><label><input id="ci" type="checkbox" '+(ci?'checked':'')+'>95% 置信区间</label><span class="tag '+(profile==='custom'?'na':'good')+'">'+(profile==='custom'?'本机导入':'本地实测 · Q4_K_M')+'</span></div></div>';
 const leg='<div class="legend">'+series.map(x=>'<label><input type="checkbox" data-filter="'+x.idx+'" '+(hidden.has(x.idx)?'':'checked')+'>'+dot(x.color)+el(x.name)+'</label>').join('')+'</div>';
 const pane='<section class="panel">'+bar('首次通过率','单次生成，所有预定题目计入分母。点击柱形查看逐题记录。','<span class="tag na">'+rows.length+' 个模型</span>')+leg+'<div class="charts">'+Object.keys(names).map(k=>chart(k,rows)).join('')+'</div><div class="foot">'+(notes[profile]||'导入只在本机浏览器中处理，刷新页面后清除。')+'</div></section>';
 const heads=['模型',...tracks.map(k=>'<button data-sort="'+k+'">'+names[k]+(k===sortBy?(dir===-1?' ▾':' ▴'):'')+'</button>'),'分项详情'];
 const body=sorted.map(x=>htmlrow(['<strong class="nowrap">'+dot(x.color)+el(x.name)+'</strong><div class="micro">'+el(Object.values(x.tracks)[0].meta.engine)+'</div>',...tracks.map(k=>{
 let g=x.tracks[k].groups[k];return '<button class="metric" data-detail="'+x.idx+':'+k+'"><b>'+fmt(g.pct)+' <small class="sub">'+g.passed+'/'+g.n+'</small></b><span class="micro nowrap">'+fmt(g.ci[0])+' – '+fmt(g.ci[1])+'</span></button>'}),'<button class="plain" data-detail="'+x.idx+':'+activeTrack+'">查看记录</button>']));
 const table='<section class="panel">'+bar('模型成绩','点击列名排序。每项显示通过数与 Wilson 95% 区间。')+grid(heads,body)+'</section>';
 const chooser='<div class="seg" id="tracks">'+tracks.map(k=>button(k,names[k],k===activeTrack)).join('')+'</div>';
 const diagnosis='<section class="panel">'+bar('失败原因与用量','空白费用表示没有可靠报价。时间是本轮实测，不用于跨环境排名。',chooser)+grid(['模型','执行结果','P50 / P95','输出 token 合计','每成功任务 API 费'],rows.map(x=>{
 let r=x.tracks[activeTrack],g=r.groups[activeTrack],ts=r.items.filter(t=>t.track===activeTrack).map(t=>t.tokens?.completion_tokens??t.tokens?.output_tokens??t.tokens?.candidatesTokenCount),f=Object.entries(g.failures);
 let blocks=f.map(([k,n],i)=>'<i style="width:'+100*n/g.n+'%;background:'+(k==='pass'?'#009780':k==='truncated'?'#d58d23':['#7892b5','#476aa1','#896dc8','#b4c4dc','#688f98'][i%5])+'"></i>').join('');
 return htmlrow([el(x.name),'<div style="min-width:200px"><div class="stack">'+blocks+'</div>'+f.map(([k,n])=>el(states[k]||k)+' '+n).join(' · ')+'</div>',g.median_s==null?'—':Number(g.median_s).toFixed(2)+' / '+Number(g.p95_s).toFixed(2)+' s',ts.every(Number.isFinite)?ts.reduce((a,b)=>a+b,0).toLocaleString():'—',g.cps==null?'—':'$'+Number(g.cps).toFixed(4)])
 }))+'</section>';
 csv=[['model','revision','suite','track','task_id','state','seconds','cost_usd','finish']];
 for(const x of sorted)for(let k of tracks){const r=x.tracks[k];for(let t of r.items.filter(t=>t.track===k))csv.push([x.name,r.meta.revision,r.suite,k,t.id,t.state,t.seconds,t.cost,t.finish])}
 return controls+warn+pane+table+diagnosis
}
function detail(id){
 const [i,k]=id.split(':'),x=series.find(s=>s.idx===+i),r=x.tracks[k],g=r.groups[k];
 let html='<h2>'+el(x.name)+'</h2><p>'+names[k]+' · '+source(r,k)+' · '+g.passed+' / '+g.n+'</p><p class="sub">输出上限 '+Number(r.meta.cap)+' token · '+el(r.meta.protocol)+'</p><p class="micro" style="overflow-wrap:anywhere">版本 '+el(r.meta.revision)+'</p>';
 if(r.flags?.length)html+='<p class="msg">'+el(r.flags.join(' / '))+'</p>';
 html+='<div class="tools" style="margin:18px 0"><input id="q" type="search" placeholder="搜索题号或分组"><label class="sub"><input type="checkbox" id="failed">只看失败</label></div><div id="taskrows"></div>';
 $('#detail').innerHTML=html;
 function listing(){
 let q=$('#q').value.toLowerCase();
 $('#taskrows').innerHTML=r.items.filter(t=>t.track===k&&(!$('#failed').checked||t.state!=='pass')&&(t.id+' '+t.group).toLowerCase().includes(q)).map(t=>{
 let content=profile==='custom'?null:data.qa[r.profile]?.[r.meta.model]?.[t.id];
 return '<details><summary><span class="tag '+(t.state==='pass'?'good':'na')+'">'+el(states[t.state]||t.state)+'</span>'+el(t.id)+'</summary><p class="sub">'+el(t.group)+' · '+el(t.finish??'—')+' · '+el(t.seconds??'—')+' s</p>'+(content?'<h3>输入</h3><pre>'+el(data.prompts[r.suite][t.id])+'</pre><h3>模型输出</h3><pre>'+el(content)+'</pre>':'')+'<p class="micro">'+el(JSON.stringify(t.tokens))+'</p></details>'
 }).join('')||'<p class="muted">没有匹配记录</p>'
 }
 listing();$('#q').oninput=listing;$('#failed').onchange=listing;$('#drawer').showModal();$('#drawer').scrollTop=0
}
function repair(){
 const r=data.repair,entries=Object.entries(r.patches);
 const outcome=v=>v==='PASS'?'<span class="tag good">通过</span>':'<span class="tag na">失败</span>';
 const link='<a href="https://github.com/tohnee/dram-bench/blob/main/tools/refresh.py" target="_blank" rel="noopener">查看测试脚本</a>';
 csv=[['patch','synth','public','extra'],...entries.map(([k,t])=>[k,t.synth,t.public_tb,t.extra])];
 const summary='<section class="panel">'+bar('DRAM 刷新计数器','公开测试可能遗漏边界错误。这里用同一批候选补丁测量三种验收方式。',link)+'<div class="summary">'+[[entries.filter(t=>t[1].synth).length,'通过 Yosys 综合'],[entries.filter(t=>t[1].public_tb==="PASS").length,'通过公开仿真'],[entries.filter(t=>t[1].extra==="PASS"&&t[1].public_tb==="PASS").length,'同时通过补充仿真']].map(([n,l])=>'<div class="keyvalue"><b>'+n+' / 16</b><span class="sub">'+l+'</span></div>').join('')+'</div><div class="foot">每个补丁只替换两条更新条件。初始欠账为 0 至 4，复位、计时、接受各有两种取值，共 40 种转移。仿真还检查请求和紧急标志。</div></section>';
 const trials='<section class="panel">'+bar('收到反馈后能否修复','模型只能选择两个条件的组合。第一次失败后仅返回公开仿真日志，允许再改一次。')+grid(['本地模型','第一次','第二次','最终验收','最终公开仿真日志'],r.trials.map((t,i)=>{const a=t.attempts,b=a.at(-1);return htmlrow([labels[i],el(a[0].choice),el(a[1]?.choice||'—'),outcome(b.checks.extra==='PASS'?b.checks.public_tb:b.checks.extra),'<code>'+el(b.checks.public_tb)+'</code>'])}))+'<div class="foot">三个模型均未完成修复。选项顺序固定，单个案例不足以评估独立编写 RTL 或通用 Agent 的能力。</div></section>';
 return summary+trials+'<section class="panel copy"><h3>哪些错误会被放过</h3><p>计时信号产生一个新欠账。时钟沿到来前已有欠账时，接受信号才可抵扣一个。两个信号同时有效时，欠账为零应变为一，满额时应保持满额。B2、B3 错在前者，C3 错在后者。C2 满足这个固定参数下的全部转移检查。</p><details><summary>查看模型收到的规格与补丁选项</summary><pre>'+el(r.trials[0].messages[0].content)+'</pre></details></section><section class="panel">'+bar('补丁复验','每行列出该补丁在补充仿真中的首个失败状态或通过标记。')+grid(['补丁','公开仿真','补充仿真','补充仿真记录'],entries.map(([k,t])=>htmlrow([k,outcome(t.public_tb),outcome(t.extra),'<code>'+el(t.extra)+'</code>'])))+'</section>'
}
function datasets(){
 const a=data.inventory,items=data.assets.filter(x=>(x.key+' '+x.origin).toLowerCase().includes(filter.toLowerCase()));
 csv=[['id','origin','revision','bytes','files'],...items.map(x=>[x.key,x.origin,x.revision,x.size,x.count])];
 return '<section class="panel">'+bar('数据快照','按原始来源统计。同一项目在不同平台的题目和脚本分别登记。')+'<div class="summary">'+[[a.sources,'首批来源'],[a.files,'首批文件'],[(a.bytes/1e9).toFixed(2)+' GB','首批还原体积']].map(([n,l])=>'<div class="keyvalue"><b>'+n+'</b><span class="sub">'+l+'</span></div>').join('')+'</div><div class="foot">v0.2 另加 63 份文件，共 452.83 MB。包括 SWE-bench-Live、SWE-rebench、评测框架、14 份仓库快照与 SKY130 器件库。两套软件题库有 38 个重合 ID。另附 DRAMBench、Ramulator 2、DRAMPower 和 SGAnalog 四个扩展项目。SWE-smith 的 24 个回放分片单独登记。统计不含容器镜像、授权 PDK 及内部题库。</div></section><section class="panel">'+bar('上游来源 · '+items.length,'点击项目名称查看原始说明和许可。','<input type="search" id="dsfilter" placeholder="搜索名称或来源" value="'+el(filter)+'">')+grid(['项目','版本','文件数','大小','复现 ID'],items.map(x=>htmlrow(['<a rel="noopener" href="'+el(x.origin)+'" target="_blank">'+el(x.origin.replace(/^https:\/\/(github.com|huggingface.co\/datasets)\//,''))+'</a>','<code>'+x.revision.slice(0,10)+'</code>',x.count,(x.size/1e6).toFixed(2)+' MB',x.key])))+'</section>'
}
function models(){
 csv=[['name','id','protocol','status'],...data.models.map((x,i)=>[labels[i],x.model,'ChatML','measured']),...data.targets.map(x=>[x.label,x.model||x.model_env,x.wire,'pending'])];
 return '<section class="panel">'+bar('已实测权重','CPU · llama-cpp-python 0.3.38 · 温度 0 · 6 线程 · 4,096 上下文')+grid(['模型','量化','权重文件 SHA-256','状态'],data.models.map((m,i)=>htmlrow([dot(colors[i])+labels[i],'Q4_K_M','<code>'+m.revision.slice(0,18)+'…</code>','<span class="tag good">已实测</span>'])))+'</section><section class="panel">'+bar('远端 API 接入','GPT-6.3 Astra Max 已有独立对话环境盲测记录。下表仅列 API 接入状态，未调用付费 API。')+grid(['模型或网关','请求 ID 或环境变量','通信协议','状态'],data.targets.map(m=>htmlrow([el(m.label),'<code>'+el(m.model||m.model_env)+'</code>',el(m.wire),'<span class="tag na">待测</span>'])))+'<div class="foot">服务别名可能随时间变化。正式实验需保存实际返回模型标识、服务版本和运行时间。</div></section>'
}
function method(){
 csv=[['key','value'],['reference_checks',data.ref.match],['total',data.ref.total],['attempts',600]];
 return '<div class="panel copy"><h3>证据审查 · v0.4</h3><p>历史定量选择题及公开知识题存在选项捷径，仅供回归。2026 年 12 月 17 日新增专业成对盲测、无选项重测及按厂商留出预测。真实生产验收仍需封存数据和专家签字。</p><h3>工程盲测 · v0.3</h3><p>12 个独立会话，共 28 个计分单元。跨文件题允许浏览原始仓库，调试题限定反馈次数。high 档公开结果与 Max 档盲测分开展示。</p><h3>首轮盲测 · v0.2</h3><p>9 个独立会话接收 10 批题目，共 699 条首次作答。会话内可能共享上下文。只允许读题与写答案，模型没有收到测试和参考补丁。下发配置为 gpt-6.3-astra，推理档位 max，服务端版本、用量和逐题时延无法独立核验。网页按任务展示，不跨难度求平均。<a href="https://github.com/tohnee/dram-bench/blob/main/docs/v2.zh.md">查看分母、环境及边界</a></p><h3>本地模型对比</h3><p>泛编程栏来自 HumanEval 的 Python 函数，半导体栏来自 DRAM-ProBench v0.2.2 公开开发集，EDA 栏来自 VerilogEval V2 的规格转 RTL。它们分别覆盖函数正确性、专业问题和 RTL 行为。仓库级研发、晶圆厂异常处理与完整物理设计仍需独立实测。</p><h3>抽样与复算</h3><p>Python 与 RTL 按固定 SHA-256 排序分别取前 16 题，输出上限 448 token。72 道 DRAM 题全部入样，上限 128 token。每题只生成一次，格式错误、截断与编译失败均保留。95% 区间描述题目抽样不确定性，不能消除污染或同源偏差。</p><h3>判题器检查</h3><p>全部 156 个 VerilogEval 测试台里，155 个能与参考模块配对通过。第 99 题测试台使用 Y2 和 Y4，参考端口为 Y1 和 Y3。该题在抽样前隔离。32 个抽测任务的正确参考均通过，负对照均被拒绝。</p><h3>格式实验</h3><p>48 道自建题分别做自由解码和结构化解码，各模型同题同预算。严格 JSON 直接检查输出对象，约束解码则由推理引擎限定结构。两个实验分别报告，约束带来的变化不能直接归因于知识提升。</p><h3>本机复现</h3><pre>python3 tools/check_data.py\npython3 tools/run.py --suite pilot\npython3 tools/score.py pilot runs/your-run/*.jsonl &gt; report.json</pre><p>导入由评分脚本生成的单套 JSON 即可在本机查看新结果。本站不接收密钥，也不上传导入的文件。</p><p><a href="https://github.com/tohnee/dram-bench/blob/main/docs/protocol.zh.md" target="_blank" rel="noopener">完整方法、任务边界与复现步骤</a></p></div>'
}
/* ENGINEERING */
/* FRONT */
function render(){
 $('#title').textContent=titles[view][1];$('#subtitle').textContent=titles[view][2];$('#nav').innerHTML=Object.entries(titles).map(([k,v])=>button(k,v[0],view===k)).join('');
 $('#app').innerHTML=({standards,evidence,engineering,frontier,overview,repair,datasets,models,method})[view]();
 if($('#ci'))$('#ci').onchange=e=>{ci=e.target.checked;render()};
 if($('#dsfilter'))$('#dsfilter').oninput=e=>{filter=e.target.value;render();$('#dsfilter').focus()};
}
function go(){view=Object.hasOwn(titles,location.hash.slice(1))?location.hash.slice(1):'standards';render()}
addEventListener('hashchange',go);
document.addEventListener('click',e=>{
 const t=e.target.closest('button');if(!t)return;
 if(t.closest('nav'))location.hash=t.dataset.key;
 if(t.closest('#profiles'))select(t.dataset.key);
 if(t.closest('#tracks')){activeTrack=t.dataset.key;render()}
 if(t.dataset.sort){dir=sortBy===t.dataset.sort?-dir:-1;sortBy=t.dataset.sort;render()}
 if(t.dataset.detail)detail(t.dataset.detail);
 if(t.dataset.front!=null)openFront(t.dataset.front);
 if(t.closest('#focus')){focusTrack=t.dataset.key;render()}
});
document.addEventListener('change',e=>{if(e.target.dataset.filter!=null){let i=+e.target.dataset.filter;if(e.target.checked)hidden.delete(i);else hidden.add(i);render()}});
$('#close').onclick=()=>$('#drawer').close();
$('#upload').onclick=()=>$('#file').click();
$('#file').onchange=async e=>{
 try{
 let file=e.target.files[0];if(!file)return;if(file.size>10000000)throw 1;
 const d=JSON.parse(await file.text()),runs=d.runs;
 if(d.protocol===data.review5.pilot.protocol)return import5(d);
 if(d.protocol===evDemo.protocol)return readEvidence(d);
 if(d.protocol===original.protocol)return ingestEngineering(d);
 if(d.version!==1||!Array.isArray(runs)||!runs.length||runs.length>8)throw 1;
 const r0=runs[0],ids=r0.items.map(x=>x.id).sort().join('|');
 for(const r of runs){
 if(typeof r.meta.model!=='string'||!['sample','pilot','dram72','human164','verilog155','repair14','layout158','fab16','rtllm39','semi320','semi3899'].includes(r.suite)||r.suite!==r0.suite||r.meta.dataset_hash!==r0.meta.dataset_hash||r.meta.cap!==r0.meta.cap||r.meta.source!==r0.meta.source||(['blind-batch','local'].includes(r.meta.source)&&r.meta.protocol!==r0.meta.protocol)||!Array.isArray(r.flags)||r.items.map(x=>x.id).sort().join('|')!==ids||new Set(r.items.map(t=>t.id)).size!==r.items.length)throw 1;
 if(!r.items.every(t=>Object.hasOwn(r.groups,t.track)&&typeof t.id==="string"&&typeof t.state==="string")||!Object.keys(r.groups).length||Object.keys(r.groups).sort().join()!==Object.keys(r0.groups).sort().join())throw 1;
 for(let [k,g] of Object.entries(r.groups)){
 let z=r.items.filter(t=>t.track===k);if(!Object.hasOwn(names,k)||g.n!==z.length||g.n<1||g.passed!==z.filter(t=>t.state==='pass').length||!Number.isFinite(g.pct)||Math.abs(g.pct-g.passed*100/g.n)>.01||!Array.isArray(g.ci)||g.ci.length!==2||!g.ci.every(v=>Number.isFinite(v)&&v>=0&&v<=100)||Object.values(g.failures).reduce((n,x)=>n+x,0)!==g.n||!Object.entries(g.failures).every(([key,count])=>count===z.filter(t=>t.state===key).length)||!Object.values(g.failures).every(v=>Number.isInteger(v)&&v>=0&&v<=g.n))throw 1;
 }}
 imported=runs;profiles.custom='本机导入';view='overview';location.hash=view;select('custom');$('#status').textContent='已读取 '+runs.length+' 份同批次结果，仅保留在本页内存中。';
 }catch(err){$('#status').textContent='导入失败。请选择评分脚本生成的单套结果，同批次需使用相同题目和预算。'}finally{e.target.value=''}
};
$('#export').onclick=()=>{
 const q=v=>{let s=String(v??'');if(/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"'};
 const url=URL.createObjectURL(new Blob(['\uFEFF'+csv.map(r=>r.map(q).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));let a=document.createElement('a');a.href=url;a.download='dram-bench-'+view+'-'+profile+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1500)
};
go()
