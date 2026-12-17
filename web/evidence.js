const evNames={memory_bira:'阵列冗余修复',memory_ecc:'ECC 与交织映射','fab-retention':'量测漂移与复检','fab-genealogy':'拆批合批追溯',bitline_charge:'位线感测裕量',sodimm_latency:'实测时序筛查'};
const evDemo=data.trial4;
let weight='macro',page4='holdout',fam4='sodimm_latency',extra4=null;
function link4(url,name){return '<a class="vlink" target="_blank" rel="noopener" href="'+docsBase+url+'">'+name+' ↗</a>'}
function evidence(){
 let v=data.transfer,a=v[weight],n=data.num4;
 const tabs=[['holdout','跨厂商预测'],['pairs','成对盲测'],['bias','历史偏差']];
 let top='<div class="bar eMenu"><div class="seg" id="pages4">'+tabs.map(([k,x])=>button(k,x,page4===k)).join('')+'</div><div class="tools">'+link4('docs/review-v4.zh.md','评审报告')+link4('docs/reproduce-v4.zh.md','复现手册')+'</div></div>';
 if(page4==='bias'){
 const b=data.history4;
 let rows=[['只取知识题首项',b.dpb.K_first_pass+'/12','位置偏差','四卷置换，每卷固定选首项仅过 3/12'],['只读数值选项',b.v2.quantitative_sample.options_only_single_pass+'/320','选项泄漏','去掉选项，要求数值和单位'],['读取原始题号和洗牌规则','3899/3899','序号泄漏','随机标识，隐藏原始题号'],['错误地合并仓库断言','133/136','分母失真','真实交付通过 2/4，新增目标 3/6']];
 csv=[['control','result','risk','remediation'],...rows];
 return top+'<section class="panel">'+bar('低成本对照能拿多少分','这些是规则程序的结果，不能推断历史模型使用了捷径。')+grid(['对照方式','结果','风险','处理'],rows.map(htmlrow))+'</section><section class="panel copy"><h3>无选项重测 · Astra Max</h3><p>中文主面板 '+n.main.passed+'/300，其中 93 题补充了边界条件。英文对照 '+n.en_translation.passed+'/20。允许使用 Python 计算。45 个公式家族只作基础校准。</p><p>'+link4('docs/history-v4.zh.md','原始审计')+'　'+link4('docs/quant-v4.zh.md','单位与数值判分')+'</p></section>';
 }
 if(page4==='pairs'){
 const s=evDemo.summary,b=evDemo.items,rows=s.map(x=>{
 let comparison=extra4?.items.filter(t=>t.family===x.family);
 let paired=new Set(comparison?.filter(t=>!t.passed).map(t=>t.cluster));
 return ['<button class="choose4 '+(fam4===x.family?'active4':'')+'" data-family4="'+el(x.family)+'">'+el(evNames[x.family])+'</button>',x.passed+'/'+x.items,x.both+'/'+x.pairs,...(extra4?[(x.pairs-paired.size)+'/'+x.pairs]:[]),data.ctrl4.families[x.family].mutant_rejected+'/'+x.items];
 });
 csv=[['model','family','id','pair','passed','critical','reason'],...[evDemo,extra4].filter(Boolean).flatMap(r=>r.items.map(x=>[r.model,x.family,x.id,x.cluster,+x.passed,+x.critical,x.reason]))];
 let detail=b.filter(t=>t.family===fam4).sort((x,y)=>x.cluster.localeCompare(y.cluster)).map(t=>{
 const p=data.prompts4[t.id],same=extra4?.items.find(x=>x.id===t.id);
 return '<details><summary><b>'+el(t.id)+'</b>　'+el(t.batch)+'　'+(t.passed?'通过':'未通过')+(same?'　对照 '+(same.passed?'通过':'未通过'):'')+'</summary><p>配对标识 '+el(t.cluster)+'</p><pre>'+el(data.prefix4[t.family]+p.prompt)+'</pre><h3>实际作答</h3><pre>'+el(JSON.stringify(p.answer,null,2))+'</pre></details>'
 }).join('');
 return top+'<section class="panel">'+bar('140 道题 · 70 对','每对题分给两个独立会话。双过要求两题均正确。末列是错误对照被判分器拒绝的数量。')+grid(['点击任务查看原题','Max 通过','Max 双过',...(extra4?[el(extra4.model)+' 双过']:[]),'拒绝错误样例'],rows.map(htmlrow))+'</section><section class="panel copy vdetails"><h3>'+evNames[fam4]+'</h3><p>只供公开诊断。此处可以导入同一面板的评分文件做本机对照。</p>'+detail+'</section>'
 }
 const teams=[['mae_subject','Astra Max'],['mae_copy_cc','沿用 0xCC']];
 const val=x=>x.toFixed(4);
 const sets=[{label:weight==='macro'?'厂商等权':'模组等权',m:a},...v.folds.map(f=>({label:'厂商 '+f.held_out_vendor+' · '+f.n+' 条',m:f.metrics}))];
 csv=[['slice','mae_model','mae_copy_cc','mae_knn3','mae_median','interval_coverage','interval_score'],...sets.map(z=>[z.label,z.m.mae_subject,z.m.mae_copy_cc,z.m.mae_knn3,z.m.mae_training_median,z.m.coverage,z.m.interval_score])];
 const bars=sets.map(({label,m})=>'<div class="vpair"><div>'+label+'</div><div>'+teams.map(([k])=>'<div class="vtrack"><i style="width:'+100*m[k]/.8+'%"></i><b>'+val(m[k])+'</b></div>').join('')+'</div></div>').join('');
 const diff=a.mae_subject-a.mae_copy_cc;
 let summary='<div class="evGrid"><section class="panel">'+bar('预测新厂商的误码水平','平均绝对误差，越低越好 · 对数变换后单位','<div class="seg" id="w4">'+button('macro','厂商等权',weight==='macro')+button('module_weighted','模组等权',weight!=='macro')+'</div>')+'<div class="vplot"><div class="vleg">'+dot('#265ad0')+'Astra Max　'+dot('#119580')+'直接沿用 0xCC 图样</div>'+bars+'</div></section><section class="panel copy"><h3>换个权重，排序反转</h3><p class="vbig">'+(diff>=0?'+':'−')+val(Math.abs(diff))+'</p><b>模型误差比基线'+(diff>=0?'高':'低')+'</b><p>按'+(weight==='macro'?'三个匿名厂商各占三分之一':'30 条内存模组各占三十分之一')+'计算。模型在 23 条模组上更接近实测值，但少数大误差足以改变整体判断。</p><p>只有三个厂商，无法证明稳定优势。此项为探索性分析。</p>'+link4('results/v4/transfer.json','查看逐条预测')+'</section></div>';
 let points=v.folds.map(f=>'<details><summary>留出厂商 '+f.held_out_vendor+'　'+f.n+' 条模组　区间覆盖 '+fmt(f.metrics.coverage*100)+'</summary>'+grid(['样本','实测','Max 预测','基线','80% 预测区间'],f.points.map((z,i)=>htmlrow([f.held_out_vendor+' · '+(i+1),val(z.target),val(z.predictions.subject),val(z.predictions.copy_cc),val(z.lo)+' – '+val(z.hi)])))+'</details>').join('');
 return top+summary+'<section class="panel copy vdetails"><h3>每次留出一个完整厂商</h3><p>CMU SAFARI 公开测量，30 条 SO-DIMM。输入 0x00、0xAA 和 0xCC，用另外两家厂商的数据预测 0xFF。目标为 log₁₀(1 + 10⁹ × 误码率中位数)。</p>'+points+'</section><section class="panel copy"><h3>如何用于选型</h3><p>允许 Python 的 140 道专业题已全部通过，跨厂商预测尚无稳定优势。企业留出工单、商业 PDK 与生产验收证据仍缺。'+link4('docs/decision-v4.zh.md','企业选型条件')+'</p></section>'
}
function readEvidence(z){
 const r=evDemo;
 if(z.panel!==r.panel||z.cohort!=='public'||typeof z.model!=='string'||!z.model.trim()||z.model.length>140||!Array.isArray(z.items)||z.items.length!==r.items.length||!r.items.every(t=>z.items.some(q=>q.id===t.id&&q.cluster===t.cluster&&q.family===t.family&&typeof q.passed==='boolean'&&typeof q.critical==='boolean'&&typeof q.reason==='string'&&!(q.critical&&q.passed))))throw Error('wrong case panel');
 extra4=z;page4='pairs';view='evidence';location.hash=view;render();$('#status').textContent='仅作本机结构对照，系统未验证身份、测量或作答过程。'
}
document.addEventListener('click',e=>{
 const t=e.target.closest('button');if(!t)return;
 if(t.closest('#pages4')){page4=t.dataset.key;render()}
 if(t.closest('#w4')){weight=t.dataset.key;render()}
 if(t.dataset.family4){fam4=t.dataset.family4;render();document.querySelector('.vdetails').scrollIntoView({block:'start'})}
});
