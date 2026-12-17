let tab5='scope', local5=null;
const label5={boundary:'时序边界',state:'命令状态',mixed:'混合轨迹','chain-yield':'制造履历与良率','mix-shift':'跨批次构成偏差'};
function import5(d){
 const p=data.review5.pilot;
 if(d.assignment!==p.assignment || typeof d.model!=='string' || !d.model.trim() || d.model.length>140)throw Error();
 const counts={};
 for(const k of ['T','F']){
  const refs=p.results[k].items, rows=d.results[k].items;
  if(!Array.isArray(rows)||rows.length!==refs.length||d.results[k].missing!==0)throw Error();
  const map=new Map(rows.map(x=>[x.id,x]));
  for(const [id,f,c] of refs){
   const r=map.get(id);
   if(!r||r.cluster!==c||r.family!==f||typeof r.passed!=='boolean'||typeof r.critical!=='boolean')throw Error();
   counts[f]=(counts[f]||0)+Number(r.passed);
  }
 }
 local5={model:d.model,counts};tab5='pilot';view='standards';location.hash=view;render();
 $('#status').textContent='已从本地读入逐题记录，按题号复算。外部记录的身份和执行环境未经验证。';
}
function standards(){
 const d=data.review5,r=d.ram,n=d.net,p=d.pilot.results,s=d.spec;
 const section=(title,sub,body)=>'<section class="panel">'+bar(title,sub)+body+'</section>';
 const issue=(title,text,body='',open=false)=>'<details class="sIssue" '+(open?'open':'')+'><summary>'+title+'</summary><p>'+text+'</p>'+body+'</details>';
 const note=text=>'<p class="sNote">'+text+'</p>';
 const table=(cols,rows)=>grid(cols,rows.map(htmlrow));
 const url=(u,x)=>'<a href="'+el(u)+'" target="_blank" rel="noopener">'+el(x)+'</a>';
 const tabs=[['scope','JEDEC 覆盖'],['errors','反例回放'],['external','外部基准'],['pilot','模型实测']];
 let html='<div class="std5"><div class="bar sHead"><div class="seg" id="tab5">'+tabs.map(([k,v])=>button(k,v,k===tab5)).join('')+'</div><div class="tools">'+link4('docs/review-v5.zh.md','评审报告')+link4('docs/reproduce-v5.zh.md','复现手册')+'</div></div>';
 const top=rows=>'<section class="panel sTop">'+rows.map(([t,num,sub,warn])=>'<div class="'+(warn?'sWarn':'')+'"><span>'+t+'</span><strong>'+num+'</strong><small>'+sub+'</small></div>').join('')+'</section>';
 if(tab5==='scope'){
  html+=top([['JEDEC 条款覆盖率','暂不可计算','尚未冻结适用条款与配置清单'],['DRAMBench 原生网',n.public_families+' 个系列',n.stock_builders+' 个公开构造器'],['Ramulator 2',r.configurations+' 组配置',r.exceptions.length+' 组缺少参数，另列'],['待仲裁',n.disagreements.length+' 组反例',n.counts.accept_unexpected+' 个探测点提前放行',true]]);
  const cases=s.profiles.map(x=>[x.family,url(x.url,x.candidate),r.families[x.family]||'—']);
  csv=[['scope','topic','diagnostic_status','evidence_needed'],...s.topics.map(x=>[x.id,x.name,x.status,x.missing])];
  html+='<div class="sDual">'+section('标准覆盖缺口','按工程主题检查。展开查看还缺哪些验证。',s.topics.map((x,i)=>issue(el(x.name)+'　<span class="sub">'+el(x.status)+'</span>',el(x.missing),'',i===0)).join(''))+section('产品族与候选版本','链接指向版本目录或发布资料。右列仅统计本地可执行的仿真预设。',table(['产品族','候选版本','配置组数'],cases)+note('另有 DDR 系列早期版本、HBM1/2 和 GDDR6 等模型。预设与标准版本没有逐项绑定，破折号表示未独立实测。')+issue('展开全部模拟器配置','五项发令边界均按模型内置参数构造。',table(['模型族','已执行','缺参'],Object.entries(r.families).map(([f,v])=>[f,v,r.exceptions.filter(x=>x[0]===f).length]))+note(link4('results/v5/ramulator.csv','逐行记录'))))+'</div>';
 }else if(tab5==='errors'){
  const fmt5=b=>b?'允许':'拒绝';
  csv=[['group','query','tick','expected','observed'],...n.rows.flatMap(x=>x.ticks.map((t,i)=>[x.id,x.query,t,x.expected[i],x.observed[i]]))];
  html+='<div class="sDual">'+section('DRAMBench · 提前放行','橙色标出与局部一致性预期不符的探测点。时间为各模型内部 tick。',n.rows.map((x,i)=>issue(el(x.id),el(x.prefix.map(v=>v[1]+' @ '+v[0]).join('，'))+' 后尝试 '+el(x.query)+'。标签按预期、观测顺序展示。'+(r.matched_ddr4.rows[x.id]?' 同步复核的 Ramulator 在这两个提前点均拒绝。':''),'<div class="chips">'+x.ticks.map((t,j)=>'<span class="'+(x.observed[j]!==x.expected[j]?'diff':'')+'">'+t+'　'+fmt5(x.expected[j])+' / '+fmt5(x.observed[j])+'</span>').join('')+'</div>',i===0)).join('')+note(link4('docs/dram-native-v5.zh.md','原生网与仲裁条件')))+section('判分器压力测试','这些结果用于评判测试质量，不给被测模型加分。',[
   ['控制器缺失刷新逻辑','两个公开 SDRAM 测试都放过了命令固定、数据直通的反例。增加独立黑盒检查后被拒绝。','cvdp'],
   ['路由器零违规，GDS 仍有缺陷','未填充版存在 1 条 WELL.4，补 260 个填充单元后清零。再注入 20 nm 细线则检出 1 条 METAL1.1。','chip'],
   ['高逐拍准确率掩盖错误','一项报警顺序错误只影响 6 个时钟沿，仍判整题失败。13 个变异全部被拦截。','monitor']
   ].map(x=>issue(x[0],x[1],link4('docs/'+x[2]+'-v5.zh.md','方法与文件'),true)).join(''))+'</div>';
 }else if(tab5==='external'){
  const paired=Object.values(d.si).reduce((a,b)=>a+(b.paired||0),0);
  csv=[['source','admission','scope','exclusion','reuse','url'],...d.external.map(x=>[x.name,x.action,x.measures,x.excludes,x.adapt,x.url])];
  html+=section('七项外部参照','各项目单列，点击名称读原文，点击接入方式读本地复核。',table(['项目','接入方式','主要测什么','不能据此证明','如何复用'],d.external.map(x=>[url(x.url,x.name),link4(x.doc,x.action),el(x.measures),el(x.excludes),el(x.adapt)]))+note('SiliconBench 完成 '+paired+' / 94 道起始解与参考解对照。Mercor 候选集与 ChipAgents 复核集重叠 394 个标识，其中 351 条记录有变化。'));
 }else{
  html+=top([['GPT-6.3 Astra Max','6 个会话','独立收题，允许 Python'],['时序轨迹',p.T.passed+' / '+p.T.total,'46 个相关组'],['制造追溯',p.F.passed+' / '+p.F.total,'16 对反事实'],['RTL 监视器','1 / 1','一次提交，两档时钟']]);
  const rows=Object.entries({...p.T.by_family,...p.F.by_family}).map(([f,z])=>[label5[f],z.total,z.passed,...(local5?[local5.counts[f]]:[])]);
  const cols=['题型','题数','GPT-6.3 Astra Max',...(local5?['本地 · '+el(local5.model)]:[])];
  csv=[cols,...rows];
  html+=section('可重复评分的公开题','可导入 standard.py score 生成的同批次结果，按 141 个题号复算。',table(cols,rows)+note('模型可以从题面构造求解器，两类任务均出现满分。当前没有同预算、多模型的领先证据。'))+
   section('独立 SystemVerilog 交付','模型没有看到仿真反馈。'+d.dv.checks.toLocaleString('en-US')+' 次逐拍比较属于同一道合成工程题。',note(link4('data/v5/monitor-task.md','题面')+'　　 '+link4('results/v5/pilot/window_monitor.sv','原始提交')+'　　 '+link4('results/v5/submission.json','仿真结果')+'　　 '+link4('docs/monitor-v5.zh.md','判分方法')));
 }
 return html+'</div>';
}
document.addEventListener('click',e=>{
 const b=e.target.closest('#tab5 button');
 if(b){tab5=b.dataset.key;render()}
});
