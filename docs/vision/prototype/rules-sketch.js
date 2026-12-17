// Reference sketch of the MVP rules: expand items into the weeks, place a candidate, decide what moves and what money says.
// Pure and deterministic; dates are local ISO days. Not production code.
const D=s=>Math.round(Date.parse(s+'T00:00Z')/864e5),I=n=>new Date(n*864e5).toISOString().slice(0,10),wd=n=>(new Date(n*864e5).getUTCDay()+6)%7; // 0=Mon
const monday=n=>n-wd(n),MON=['January','February','March','April','May','June','July','August','September','October','November','December'];
const lastDay=(y,m)=>new Date(Date.UTC(y,m+1,0)).getUTCDate();
const wantOf=(it)=>it.of||it.id;
// until of a rule defaults to the day before its want's date
function until(it,byId){if(it.when.until)return D(it.when.until);const w=it.of&&byId[it.of];return w&&w.when&&w.when.from?D(w.when.from)-1:Infinity}
function occ(it,byId,a,b){const w=it.when;if(!w)return[];
 if(w.from&&!w.rule){const s=D(w.from),e=D(w.to||w.from);return e<a||s>b?[]:[{it,s,e,orig:s}]}
 if(!w.rule||w.rule.n)return[]; // quota: no dated occurrences
 const r=w.rule,out=[],lo=Math.max(a,D(r.from)),hi=Math.min(b,until(it,byId));
 for(let d=lo;d<=hi;d++){const x=new Date(d*864e5),k=I(d);
  const hit=r.days?r.days[wd(d)]!=='-':r.at?x.getUTCDate()===Math.min(r.at,lastDay(x.getUTCFullYear(),x.getUTCMonth())):false;
  if(!hit||(r.skip||[]).includes(k))continue;const m=(r.moved||{})[k];out.push({it,s:m?D(m):d,e:m?D(m):d,orig:d,was:m?d:null})}
 return out}
const whole=o=>o.it.hours==null,part=o=>o.it.hours>0;
// place: resolve displaced flexible parts. covered = whole-day occurrences; cand = candidate occurrence or null
function place(items,today,a0,b0,cand){const a=D(a0),b=D(b0);
 const byId=Object.fromEntries(items.map(x=>[x.id,x]));
 const all=items.filter(x=>x.yes).flatMap(x=>occ(x,byId,a,b));if(cand)all.push(...occ(cand,byId,a,b));
 const wholes=all.filter(whole),clash=[],moved=[],lost=[];
 const coveredBy=(d,o)=>wholes.find(w=>w!==o&&wantOf(w.it)!==wantOf(o.it)&&d>=w.s&&d<=w.e);
 if(cand){const c=all[all.length-1];for(const w of wholes)if(w!==c&&w.s<=c.e&&w.e>=c.s&&wantOf(w.it)!==wantOf(c.it))clash.push(w)}
 const hit=all.filter(o=>part(o)&&coveredBy(o.s,o)).sort((x,y)=>y.it.hours-x.it.hours||x.s-y.s||(x.it.id<y.it.id?-1:1));
 for(const o of hit){if(!o.it.flex){lost.push({o,by:coveredBy(o.s,o)});o.gone=1;continue}
  const m=monday(o.s),c=[];for(let d=m;d<m+7;d++){if(d===o.s||d<D(today)||coveredBy(d,o))continue;
   if(all.some(p=>!p.gone&&p!==o&&p.it.hours!==0&&wantOf(p.it)===wantOf(o.it)&&d>=p.s&&d<=p.e))continue;c.push(d)}
  c.sort((x,y)=>Math.abs(x-o.s)-Math.abs(y-o.s)||x-y);
  if(c.length){moved.push({o,from:o.s,to:c[0],by:coveredBy(o.s,o)});o.s=o.e=c[0]}else{lost.push({o,by:coveredBy(o.s,o)});o.gone=1}}
 return{all,clash,moved,lost}}
// money: the stretch from today to the day before the first income after the candidate pays
function money(items,today,cand,extra=[]){
 const byId=Object.fromEntries(items.map(x=>[x.id,x])),t=D(today),payDay=x=>D(x.pay||x.when.from);
 const pays=[cand,...extra].map(payDay),pay=Math.max(...pays),M=MON[new Date(pay*864e5).getUTCMonth()];
 const have=items.filter(x=>x.have&&t-D(x.when.from)<=7&&D(x.when.from)<=t);
 if(!have.length)return{say:`I can’t see ${M}’s money yet.`};
 const horizon=pay+62,lines=[];
 for(const x of items.filter(x=>x.yes&&typeof x.amount==='number'&&!x.have))for(const o of occ(x,byId,t,horizon))lines.push({what:x.title,d:x.pay&&!x.when.rule?D(x.pay):o.s,amt:x.amount});
 for(const x of [cand,...extra])if(typeof x.amount==='number')lines.push({what:x.title,d:payDay(x),amt:x.amount});
 const inc=lines.filter(l=>l.amt>0&&l.d>pay).sort((a,b)=>a.d-b.d)[0];if(!inc)return{say:`I can’t see ${M}’s money yet.`};
 const end=inc.d-1,run=lines.filter(l=>l.d>=t&&l.d<=end).sort((a,b)=>a.d-b.d||a.amt-b.amt);
 let left=have.reduce((s,x)=>s+x.amount,0),low={left,what:null,d:t};for(const l of run){left+=l.amt;if(left<low.left)low={left,what:l.what,d:l.d}}
 if(low.left<0)return{say:`Too soon. ${low.what} won’t clear.`,short:-low.left,on:I(low.d),left};
 const band=items.filter(x=>x.yes&&Array.isArray(x.amount));if(!band.length)return{say:`I don’t know what ${M} usually costs you.`,left};
 const weeks=(end-t+1)/7,lo=-band.reduce((s,x)=>s+x.amount[0],0)*weeks,hi=-band.reduce((s,x)=>s+x.amount[1],0)*weeks;
 return{say:left>=hi?null:left>=lo?`${M} gets tight`:`${M} won’t hold it`,left,lo:Math.round(lo),hi:Math.round(hi),end:I(end),low:{left:low.left,on:I(low.d),what:low.what}}}
module.exports={place,money,D,I};
