// Public positive control. Runs with exactly the same interface as a candidate.
function solve(x) {
  const bits = v => v.toString(2).split("1").length - 1;
  const tag = (m,i) => (m >>> i) & 1;
  if (x.kind === "repair") {
    const ways = [], cells = [...new Set(x.faults.map(JSON.stringify))].map(t => JSON.parse(t));
    for (let r = 0; r < 1<<x.rows; r++) {
      if (bits(r)>x.spares[0]) continue;
      for (let c = 0; c < 1<<x.cols; c++) {
        if (bits(c)>x.spares[1] || x.blocked.some(i=>tag(r | (c<<x.rows),i))) continue;
        const left = cells.filter(([a,b]) => !(tag(r,a) || tag(c,b)));
        if (new Set(left.map(([a,b,t])=>t+"/"+x.links[a][b])).size===left.length)
          ways.push([bits(r)+bits(c),left.length,r,c]);
      }
    }
    ways.sort((a,b)=>a[0]-b[0]||a[1]-b[1]||a[2]-b[2]||a[3]-b[3]);
    if (!ways.length) return [false,-1,-1,-1,-1];
    const [n,s,r,c]=ways[0];
    return [n<=x.budget,n,r,c,s];
  }
  if (x.kind === "screen") {
    const latest=new Map(),bias=new Map(x.ref);
    let pass=0,bad=0;
    for (const [d,s,v] of x.sites) latest.set(d,[s,v]);
    for (const [s,v] of latest.values()) {
      if (bias.has(s)) (v-bias.get(s)>=x.lo && v-bias.get(s)<=x.hi) ? pass++ : bad++;
    }
    return [pass>=x.needed,pass,bad,latest.size-pass-bad];
  }
  if (x.kind === "eco") {
    let best=Infinity, which=-1, margin=-1;
    for(let m=0;m<1<<x.cells.length;m++){
      if(x.conflicts.some(([i,j])=>tag(m,i)&&tag(m,j))) continue;
      let area=0, slack=x.paths.map(a=>a.slice());
      x.cells.forEach((cell,i)=>{
        if(!tag(m,i))return;
        area+=x.area[i];
        cell.forEach(([a,b],p)=>{slack[p][0]+=a;slack[p][1]-=b;});
      });
      const s=Math.min(...slack.flat());
      if(s>=0 && (area<best || (area===best && s>margin))) {
        best=area; which=m; margin=s;
      }
    }
    return [best<=x.budget,which<0?-1:best,which,margin];
  }
  if(x.kind==="ddr"){
    const [op,g,b]=x.query,[rd,l,s,f]=x.limits;
    const m=x.ticks.map(t=>{
      let v=0;
      for(const [u,_,a,j] of x.prefix) {
        if(op==="RD"){if(a===g && j===b && t-u<rd) v|=1;}
        else if(a===g && t-u<l)v|=2;
        else if(a!==g && t-u<s)v|=4;
      }
      if(op==="ACT" && x.prefix.length>=4 && t-x.prefix[x.prefix.length-4][0]<f)v|=8;
      return v;
    });
    return [!m[0],...m];
  }
  if(x.kind==="chain"){
    const [c,b,r,w,t,p]=x.params, k=x.family==="DDR5"?1:2;
    const u=x.prefix[x.prefix.length-1][1];
    const e=u+(x.query==="RDA"?k*(c+b+Math.max(w-r,t)):k*(r+p)+(x.query==="ACT"?1-k:1));
    return [x.ticks[0]>=e,e,...x.ticks.map(t=>+(t>=e))];
  }
  if(x.kind==="bank"){
    let order=[],first=-1;
    for(let t=0;t<64;t++){
      if(x.stall.includes(t)) continue;
      for(let i=0;i<4;i++){
        const [a,b]=x.requests[i];
        if(order.includes(i)||a>t) continue;
        if(b<=t){order.push(i); if(!i)first=t; break;}
        if(x.policy==="fifo")break;
      }
    }
    return [first<=x.deadline,first,...order];
  }
  if(x.kind==="state"){
    function parse(lines){
      const m=new Map();
      for(const line of lines.slice(1,-1)){
        const a=line.split(" "),v=a.splice(a[0]==="set_clock_uncertainty"?2:4,1);
        m.set(a.join(" "),Math.round(Number(v[0])*1000));
      }
      return m;
    }
    const b=parse(x.candidate),ds=[...parse(x.reference)].map(([k,v])=>b.get(k)-v);
    return [ds.every(v=>!v),...ds];
  }
  if(x.kind==="circuit"){
    const {supply,high,low,delay,z}=x.measurements;
    const m=(supply<=0)|((high<=800)<<1)|((low>=200)<<2)|((delay<=0||delay>=1000)<<3)|((z<=400||z>=600)<<4);
    return [m===0,m];
  }
  if(x.kind==="dv"){
    const tests=x.tests.map((seq,i)=>{
      const by=new Map();
      for(const h of x.hypotheses){
        let q=-1;
        const trace=seq.map(([a,r],j)=>{
          const full=q!==-1,d=full&&r?q:-1;
          if(h===3&&!full&&a&&r)return j+1;
          if(full&&!r){
            if(h===1&&a)q=j+1;
            if(h===5)q=-1;
          } else if(a) q=(full&&h===2)?-1:j+1;
          else if(h!==4) q=-1;
          return d;
        });
        const key=x.observe[i].map(t=>trace[t]).join(",");
        by.set(key,(by.get(key)||0)|(1<<h));
      }
      return [...by.values()];
    });
    const memo=new Map();
    function cost(fresh,used) {
      if(bits(fresh|used)<=1)return [0,-1,0];
      const id=fresh*64+used;
      if(memo.has(id))return memo.get(id);
      let best=Infinity,first=-1,n=0;
      tests.forEach((parts,j)=>{
        let rest=0;
        for(const mask of parts){
          const a=fresh&mask,b=(used&mask)|(fresh&~mask);
          if(a===fresh&&b===used)return;
          if(a||b)rest=Math.max(rest,cost(a,b)[0]);
        }
        const v=rest+x.costs[j];
        if(v<best){best=v;first=j;n=1;}
        else if(v===best)n++;
      });
      const result=[best,first,n];
      memo.set(id,result);
      return result;
    }
    const m=x.hypotheses.reduce((v,h)=>v|(1<<h),0);
    const [v,j,n]=cost(x.lies?m:0,x.lies?0:m);
    return Number.isFinite(v)?[v<=x.budget,v,j,n]:[false,-1,-1,0];
  }
}
