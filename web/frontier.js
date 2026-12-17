let focusTrack='all';
const fConfig={
 repair14:['真实仓库修复','5 个 Python 仓库 · 已给出位置提示','原始代码在目标用例上失败，参考补丁通过。模型修复 20/23 个故障，保住 303/303 个回归用例。必须同题全部通过才计分。'],
 sample:['HumanEval','Python 函数生成','按固定哈希次序抽取。使用原始单元测试。'],
 rtllm39:['RTLLM','39 个可执行设计','50 个测试台中有 5 个编译失败、6 个参考仿真不符。剩余题使用 Icarus 仿真，按上游通过标记判分。'],
 dram72:['DRAM-ProBench','72 道公开开发题','唯一未通过项给出了正确的处置顺序，题面没有明确要求 actions 嵌套层。沿用冻结判分器，保留为格式敏感项。'],
 layout158:['版图与波形脚本','20 类 Python 表达式 · 每题 3 组输入','KLayout 实际读写 GDS，几何用整数网格独立比对。波形来自 ngspice。任务覆盖短脚本，未运行华大九天 PyAether。'],
 semi320:['定量选择题 · 仅回归','3,899 题中每组取 20 题','45 个参数化题型，16 个分组。抽测中包含 20 对中英文题。仅根据选项数值即可答对 304/320。退出选型计分。'],
 fab16:['SECOM 分析','制程数据 · SQL','使用 1,567 条公开记录、确定性子集和缺失值扰动。以 Python 独立计算的结果核对分组、窗口、排序和统计量。'],
 pilot:['基础校准','固定 JSON 输出','每个领域 16 题。用于检查协议和工具链，不参与综合排名。']
};
function fText(x){
 if(x.suite==='sample'&&x.track==='eda')return ['VerilogEval V2','规格到 RTL · 固定抽样','Icarus 执行上游测试台与参考模块。仿真产生不一致即判失败。'];
 if(x.suite==='fab16'&&x.track==='eda')return ['SKY130 尺寸选择','96 组反相器仿真','模型阅读固定 ngspice 测量表，选择符合要求的器件宽度。三种工艺、电压与温度组合，四种负载。'];
 return fConfig[x.suite]
}
function frontier(){
 let all=data.frontier, groups=Object.keys(names).filter(k=>focusTrack==='all'||focusTrack===k);
 let visible=all.filter(x=>groups.includes(x.track)),cnt=visible.reduce((s,x)=>s+x.tasks,0),fail=visible.reduce((s,x)=>s+x.tasks-x.passed,0);
 csv=[['model','protocol','suite','track','id','group','state','batch'],...visible.flatMap(r=>r.items.map(t=>['GPT-6.3 Astra Max','blind-batch-v1',r.suite,r.track,t[0],t[1],t[2],t[5]]))];
 let control='<div class="switch"><div class="seg" id="focus">'+Object.entries({all:'全部领域',...names}).map(([k,v])=>button(k,v,k===focusTrack)).join('')+'</div><div class="tools sub"><span class="tag good">独立会话盲测</span><span>'+cnt+' 条首答</span><button data-front="fail">查看 '+fail+' 条未通过</button></div></div>';
 let order=['repair14','dram72','rtllm39','sample','layout158','fab16','semi320','pilot'];
 let cards=groups.map((k,i)=>{
 let r=all.filter(x=>x.track===k).sort((a,b)=>order.indexOf(a.suite)-order.indexOf(b.suite)),color=colors[Object.keys(names).indexOf(k)];
 return '<article class="fCard"><div class="bar"><h3>'+dot(color)+names[k]+'</h3><span class="sub">'+r.reduce((n,x)=>n+x.tasks,0)+' 条</span></div>'+r.map(x=>{
 let [name,sub]=fText(x);
 return '<button class="fRow" data-front="'+all.indexOf(x)+'"><span class="bar"><b>'+name+'</b><strong>'+fmt(x.percentage)+'</strong></span><span class="fScale"><span style="width:'+x.percentage+'%;background:'+color+'"></span></span><span class="bar sub"><span>'+sub+'</span><span>'+x.passed+' / '+x.tasks+'　›</span></span></button>'
 }).join('')+'</article>'
 }).join('');
 let notes=[
 ['仓库修复最能暴露问题','已有文件和行号提示，仍有 3 道未过。SQL 元数据提取和 NetworkX 的接口行为需要进一步检验。','repair14'],
 ['版图与半导体样本出现满分','旧知识题固定选首项可通过 12/12，定量题只读选项能过 304/320。若要区分前沿模型，需要更多跨文件、工具反馈和故障定位任务。','layout158'],
 ['严格判分受题面影响','DRAM 唯一失分题的四步处置顺序正确，答案少了一层未明示的 JSON 对象。严格分数保留。','dram72']
 ];
 return control+'<section class="panel">'+bar('分项首次通过率','点击项目查看题面、未修改的首答和判分。各项难度及题型不同，分开报告。','<a href="https://github.com/tohnee/dram-bench/tree/main/results/v2" target="_blank" rel="noopener">原始记录 ↗</a>')+'<div class="fGrid '+(groups.length===1?'fSolo':'')+'">'+cards+'</div><div class="foot">本次使用 9 个独立会话，10 批题面。每批共享上下文，允许读题与写答案。未调用付费 API。与本地单题推理分别展示。</div></section><section class="panel">'+bar('结果解读','查看具体的失败任务和测量边界。')+'<div class="fGrid fNotes">'+notes.map(([title,text,s])=>'<button data-front="'+all.findIndex(x=>x.suite===s)+'"><b>'+title+'　↗</b><p class="sub">'+text+'</p></button>').join('')+'</div></section><div class="foot">配置记录为 gpt-6.3-astra · max。无独立服务端版本证明、逐题 token 或时延数据。<a href="#method">阅读评测协议</a></div>'
}
function openFront(key){
 const only=key==='fail',s=only?null:data.frontier[+key],runs=only?data.frontier.filter(x=>focusTrack==='all'||x.track===focusTrack):[s];
 let flat=runs.flatMap(x=>x.items.map(t=>({x,t}))).filter(({t})=>!only||t[2]!=='pass');
 $('#detail').innerHTML='<h2>'+(only?'未通过的首答':fText(s)[0]+' · '+s.passed+' / '+s.tasks)+'</h2><p class="sub">'+(only?'在当前领域筛选下浏览全部未通过项。':fText(s)[2])+'</p><div class="tools" style="margin:18px 0"><input id="fq" type="search" placeholder="搜索题号、题面或分组">'+(only?'':'<label class="sub"><input type="checkbox" id="ffailed">只看未通过</label>')+'</div><div id="flist"></div>';
 function show(){
 const q=$('#fq').value.trim().toLowerCase();
 $('#flist').innerHTML=flat.filter(({x,t})=>(!$('#ffailed')?.checked||t[2]!=='pass')&&(t[0]+' '+t[1]+' '+data.prompts[x.suite][t[0]]).toLowerCase().includes(q)).map(({x,t})=>{
 let [id,group,state,answer,run,batch]=t;
 let text=run.expected_f2p!=null?'故障用例通过 '+run.f2p+'/'+run.expected_f2p+' · 回归通过 '+run.p2p+'/'+run.expected_p2p:run.fixtures?'输入组通过 '+run.fixtures.filter(Boolean).length+'/'+run.fixtures.length:'';
 if(id==='dpb-d06-e-20d2e3a62e28')text='处置顺序正确。评分器要求 answer 下有 actions 字段，题面没有写明。';
 return '<details><summary><span class="tag '+(state==='pass'?'good':'na')+'">'+el(states[state]||state)+'</span>'+el(id)+'</summary><p class="sub">'+el(fText(x)[0]+' · '+group+' · 批次 '+batch)+'</p><h3>题面</h3><pre>'+el(data.prompts[x.suite][id])+'</pre><h3>首答</h3><pre>'+el(answer)+'</pre>'+(text?'<p class="msg">'+el(text)+'</p>':'')+'</details>'
 }).join('')||'<p class="sub">没有匹配记录</p>'
 }
 $('#fq').oninput=show;if($('#ffailed'))$('#ffailed').onchange=show;show();$('#drawer').showModal();$('#drawer').scrollTop=0
}
