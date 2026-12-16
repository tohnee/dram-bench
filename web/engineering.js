const labs={
 swe:['真实仓库 · 无定位提示','SQLGlot 与 NetworkX，共 6 个目标断言、130 个既有回归用例。'],
 repo:['跨文件功能开发','4 个独立小项目，每个有 36 组输入。'],
 debug:['RTL、DV 与时序调试','诊断探针不计分。首次实现后，OpenSTA 反馈帮助修复了时序。'],
 eco:['EDA 工程数据库','KLayout 读写 GDS，SQLite 注入异常后重新打开、重试并重复执行。'],
 fab:['DRAM 制造决策','每组四批，前后两次判断和量测校准名单都正确才通过。'],
 petri:['DDR3 命令时序','使用 DRAMBench 的计时 Petri 网判分，8 组本地衍生题。'],
 silicon:['SiliconBench · DMA 复位','上游 94 题中的 1 题，按原生两种子验证。']
};
let ebTab='trial',ebKey='swe',ebOther=null;
const docsBase='https://github.com/tohnee/dram-bench/blob/main/';
const original=data.engineering;
function engineering(){
 const r=original, exp=ebOther, rows=r.suites;
 const menu='<div class="seg" id="eTabs">'+[['trial','Max 盲测'],['compare','第三方对照'],['audit','接入进度']].map(([k,v])=>button(k,v,k===ebTab)).join('')+'</div>';
 let links='<div class="tools"><a href="'+docsBase+'docs/benchmark-catalog.zh.md" target="_blank" rel="noopener">评测集说明 ↗</a><a href="'+docsBase+'docs/gpt-6.3-astra-max.zh.md" target="_blank" rel="noopener">能力报告 ↗</a></div>';
 let block='<div class="bar eMenu">'+menu+links+'</div>';
 if(ebTab==='audit'){
  let audit=[['DRAMBench','DDR3-1600','计时 Petri 网','8 组衍生题','单一配置，未验证标准符合性'],['SiliconBench','94 题 · 30 仓库','原生双种子','1 题','另有 11 个 high 档公开配置'],['Semiconductor Agent','197 个环境','题目与评分细则已核验','未测','未安装完整工具运行时，未调用验证模型'],['ICLayout-Bench','92 题 · 核心 21','任务解析与评分检查','未测','NAND2 网表已做直流检查，未完成 GDS 物理验证'],['DRAM-ProBench','72 个公开题族','原版判分复核','71 / 72','不计入封存榜'],['EvalForge','10 组结果','实际后端读回','系统验证','各组独立，保留协议及数据版本']];
  csv=[['suite','coverage','integration','result','limit'],...audit];
  return block+'<section class="panel">'+bar('数据、判分与实测覆盖','尚无模型记录的项目保留为空。')+grid(['来源','已核对','执行与判分','本地实测','限制'],audit.map(htmlrow))+'</section><section class="panel copy"><h3>企业验收仍需独立证据</h3><p>企业原题、商业 PDK 与产线原始记录均未用于本轮。公开开发题只用于诊断。企业结果可通过本地适配器按独立协议写入 EvalForge，网页不读取内部数据。</p></section>'
 }
 if(ebTab==='compare'){
  const comparisons=data.comparisons;
  const px=v=>Math.min(100,Math.max(0,(+v+20)*100/120))+'%';
  csv=[Object.keys(comparisons[0]),...comparisons.map(x=>Object.values(x))];
  return block+'<section class="panel">'+bar('SiliconBench v1.0 · high 档','GPT-6.3 Astra 通过 82 / 94。点和区间表示 Astra 与对手的通过率差，单位为百分点。')+
  '<div class="ePlot">'+comparisons.map(x=>'<div class="eCmp"><span><b>'+el(x.opponent)+'</b><small>'+x.other_pass+' / 94</small></span><div class="eAxis"><span class="eCi" style="left:'+px(x.ci95_low_pp)+';width:'+((+x.ci95_high_pp-x.ci95_low_pp)/1.2)+'%"></span><i style="left:'+px(x.diff_pp)+'"></i></div><span><b>+'+(+x.diff_pp).toFixed(1)+'</b><small>['+(+x.ci95_low_pp).toFixed(1)+', '+(+x.ci95_high_pp).toFixed(1)+']</small></span><span class="eFlag '+(+x.p_repo_holm<.05?'ok':'')+'">'+(+x.p_repo_holm<.05?'显著':'未达显著')+'<small>p '+(+x.p_repo_holm<.001?'&lt; 0.001':(+x.p_repo_holm).toFixed(3))+'</small></span></div>').join('')+'</div><div class="eNote">灰线为零差异。按 30 个仓库分组，线段为逐对 95% 自助区间。主检验为仓库整体符号置换，p 值按十次比较做 Holm 校正。公开结果未控制相同费用，不能直接套用到 Max 档。</div></section>';
 }
 const cases=r.items.filter(x=>x.suite===ebKey);
 const other=t=>exp?.items.find(y=>y.suite===t.suite&&y.id===t.id);
 csv=[['model','effort','suite','case','cluster','first','final'],...[r,exp].filter(Boolean).flatMap(z=>z.items.map(t=>[z.model,z.effort,t.suite,t.id,t.cluster,+t.first,+t.passed]))];
 const tab=rows.map(x=>{
  let v=exp?.items.filter(t=>t.suite===x.suite&&t.passed).length;
  return '<button class="eRow '+(ebKey===x.suite?'sel':'')+'" data-esuite="'+el(x.suite)+'" aria-pressed="'+(ebKey===x.suite)+'"><b>'+labs[x.suite][0]+'</b><span class="eTrack"><i style="width:'+100*x.passed/x.total+'%"></i><em style="width:'+100*x.first/x.total+'%"></em></span><span>'+x.first+' / '+x.total+'</span><strong>'+x.passed+' / '+x.total+'</strong>'+(exp?'<span>'+v+' / '+x.total+'</span>':'')+'</button>'
 }).join('');
 let detail='<section class="panel eDetail">'+bar(labs[ebKey][0],labs[ebKey][1])+cases.map(t=>'<details><summary><span>'+el(t.id)+'</span><b class="'+(t.passed?'ok':'warn')+'">'+(t.passed?(t.first?'通过':'调试后通过'):'未通过')+'</b>'+(exp?'<span>对照 '+(other(t).passed?'通过':'未通过')+'</span>':'')+'</summary><pre>'+el(JSON.stringify(t.detail,null,2))+'</pre></details>').join('')+'<div class="eNote"><a target="_blank" rel="noopener" href="https://github.com/tohnee/dram-bench/tree/main/results/v3/answers">逐题原始提交 ↗</a></div></section>';
 const label=exp?'<span title="'+el(exp.model)+'">'+el(exp.model)+'</span>':'';
 return block+'<div class="eSplit"><section class="panel">'+bar('首次提交与最终验收','点选一行查看证据。各任务难度和分母不同，分项报告。')+'<div class="eMatrix '+(exp?'withOther':'')+'"><div class="eRow eHead"><span>任务组</span><span>通过率</span><span>首次</span><span>最终</span>'+label+'</div>'+tab+'</div><div class="eNote">'+dot('#215bd9')+' 首次通过　'+dot('#00a18c')+' 反馈后新增通过　·　12 个独立会话，28 个计分单元</div></section>'+detail+'</div>'+
 '<section class="panel">'+bar('如何解读这些结果','同一项目的多个测试用例只支撑一次任务验收。')+'<div class="eFacts"><div><b>2 / 4</b><p>真实项目通过两个。另两个分别在时区类型和 SQL 输出格式上未满足上游断言。</p></div><div><b>2 → 3</b><p>首次实现通过 RTL、DV。时序设计收到实测余量后，第二次满足约束。</p></div><div><b>19 / 24</b><p>补测后应改变处置的批次数。模拟规则与两轮结果全部一致，不能据此证明量产风险低于 2%。</p></div></div></section>';
}
function ingestEngineering(z){
 const r=original;
 if(z.dataset!==r.dataset||z.protocol!==r.protocol||typeof z.model!=='string'||!z.model.trim()||z.model.length>120||typeof z.effort!=='string'||!Array.isArray(z.items)||z.items.length!==r.items.length||
 !r.items.every(t=>z.items.some(q=>q.id===t.id&&q.suite===t.suite&&typeof q.first==='boolean'&&typeof q.passed==='boolean'&&q.cluster===t.cluster)))throw Error('incompatible cohort');
 ebOther=z;ebTab='trial';view='engineering';location.hash=view;render();
 $('#status').textContent='已加入本机对照 '+z.model+' / '+z.effort+'。页面只比对协议与逐题结构，不验证模型身份。';
}
document.addEventListener('click',ev=>{
 const t=ev.target.closest('button');if(!t)return;
 if(t.closest('#eTabs')){ebTab=t.dataset.key;render()}
 if(t.dataset.esuite){ebKey=t.dataset.esuite;render();if(innerWidth<940)document.querySelector('.eDetail').scrollIntoView({block:'start'})}
});
