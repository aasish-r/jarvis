const {place,money,I}=require('./rules-sketch.js');const T='2026-12-17',A=T,B='2027-02-28';
const r=(days,from,extra={})=>({rule:{days,from,...extra}});
const M=[ // invented: Meera. of=null means the item is a want
 {id:'race',of:null,title:'Half marathon',hue:2,when:{from:'2027-02-21'},yes:true},
 {id:'run',of:'race',title:'Run',hours:1,flex:true,yes:true,when:r('-T-T---','2026-12-17')},
 {id:'long',of:'race',title:'Long run',hours:2.5,flex:true,yes:true,when:r('-----S-','2027-01-02',{until:'2027-02-13'})},
 {id:'shop',of:null,title:'Shop opens',hue:1,when:{from:'2027-02-28'},yes:true},
 {id:'kiln',of:'shop',title:'Kiln install',when:{from:'2027-01-09',to:'2027-01-10'},yes:true},
 {id:'fair',of:'shop',title:'Pottery fair',when:{from:'2027-02-06',to:'2027-02-07'},yes:true},
 {id:'sat',of:'shop',title:'Shop',hours:5,flex:false,yes:true,when:r('-----S-','2027-01-16')},
 {id:'dep',of:'shop',title:'Kiln deposit',hours:0,amount:-15000,yes:true,when:{from:'2026-12-22'}},
 {id:'dad',of:null,title:'Dad’s 60th',hue:3,when:{from:'2026-12-26',to:'2026-12-27'},yes:true},
 {id:'gift',of:'dad',title:'Gift',hours:0,amount:-6000,yes:true,when:{from:'2026-12-27'}},
 {id:'wed',of:null,title:'Cousin’s wedding',hue:3,when:{from:'2027-01-23',to:'2027-01-24'},yes:true},
 {id:'card',of:null,title:'The card bill',hours:0,amount:-18400,yes:true,when:{from:'2026-12-28'}},
 {id:'sal',of:null,title:'Salary',hours:0,amount:92000,yes:true,when:{rule:{at:31,from:'2026-12-01'}}},
 {id:'rent',of:null,title:'Rent',hours:0,amount:-22000,yes:true,when:{rule:{at:1,from:'2027-01-01'}}},
 {id:'save',of:'shop',title:'Set aside',hours:0,amount:-40000,yes:true,when:{from:'2027-01-05'}},
 {id:'bal',of:null,title:'In the bank',have:true,amount:64200,when:{from:'2026-12-17'}},
 {id:'every',of:null,title:'Everyday',hours:0,amount:[-2100,-6800],yes:true,when:{rule:{days:'MTWTFSS'.replace(/./g,(c,i)=>i===0?'M':'-'),from:'2026-12-17'}}},
 {id:'wheel',of:null,title:'Wheel',hue:4,amount:-24000,pay:'2027-01-20',when:null,yes:false},
];
const show=(label,cand)=>{const p=place(M,T,A,B,cand);console.log('\n##',label);
 console.log(' clash:',p.clash.map(w=>w.it.title));
 console.log(' moved:',p.moved.map(m=>`${m.o.it.title} ${I(m.from)} -> ${I(m.to)} (by ${m.by.it.title})`));
 console.log(' lost:',p.lost.map(m=>`${m.o.it.title} ${I(m.o.orig)} (by ${m.by.it.title})`));
 if(cand&&cand.amount)console.log(' money:',JSON.stringify(money(M,T,cand)));return p};
show('baseline',null);
const goa=(f,t,pay)=>({id:'goa',of:null,title:'Goa',hue:5,amount:-28000,when:{from:f,to:t},pay,yes:false});
show('Goa, weekend of 16 Jan',goa('2027-01-15','2027-01-17'));
show('Goa, weekend of 30 Jan',goa('2027-01-29','2027-01-31'));
show('Goa, weekend of 19 Dec',goa('2026-12-18','2026-12-20'));
console.log(' room for one, Goa 16 Jan + wheel:',JSON.stringify(money(M,T,goa('2027-01-15','2027-01-17'),[M.find(x=>x.id==='wheel')])));
console.log(' wheel alone:',JSON.stringify(money(M,T,M.find(x=>x.id==='wheel'))));
show('Rhythm: work trip Pune 1-3 Feb',{id:'pune',of:null,title:'Work trip',when:{from:'2027-02-01',to:'2027-02-03'},yes:false});
// project: move Shop opens to 14 Feb (a try)
const s=M.find(x=>x.id==='shop');const before=place(M,T,A,B,null).all.filter(o=>o.it.id==='sat'&&!o.gone).map(o=>I(o.s));
s.when={from:'2027-02-14'};const after=place(M,T,A,B,null).all.filter(o=>o.it.id==='sat'&&!o.gone).map(o=>I(o.s));
console.log('\n## Project: Shop opens 28 Feb -> 14 Feb\n shop Saturdays before:',before,'\n after:',after);
show('Project: shop opens 14 Feb, clash check',{id:'shop2',of:null,title:'Shop opens',when:{from:'2027-02-14'},yes:false});
