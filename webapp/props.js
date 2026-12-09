// Player props tab: reads props.json (built by src/tdmodel/props.py)
(function(){
const R=document.getElementById('view-props');
const E=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=s=>R.querySelector(s);
const NAME={rec_yards:'rec yds',receptions:'rec',rush_yards:'rush yds'};
const PAGE=40;
let M='rec_yards', open=null, PROPS=null, showAll=false, userLine=null;
const pct=p=>Math.round(p*100)+'%';
const lab=l=>(l+.5)+'+';
const num=(v,d=1)=>v==null||isNaN(v)?'–':(+v).toFixed(d);
const ORD=n=>n+(n%100>=11&&n%100<=13?'th':({1:'st',2:'nd',3:'rd'}[n%10]||'th'));
const pAt=(lad,x)=>{const xs=lad.map(r=>r[0]),ys=lad.map(r=>r[1]);if(x<=xs[0])return ys[0];if(x>=xs[xs.length-1])return ys[ys.length-1];
 for(let i=1;i<xs.length;i++)if(x<=xs[i]){const t=(x-xs[i-1])/(xs[i]-xs[i-1]);return ys[i-1]+t*(ys[i]-ys[i-1])}};
// column of the market's stat in a this-season log row and in a last-20 row
const LOGI={receptions:3,rec_yards:4,rush_yards:6}, L20I={receptions:4,rec_yards:5,rush_yards:7};
const avg=a=>a.length?a.reduce((x,y)=>x+y,0)/a.length:null;
function flags(p){return (p.inj?`<span class="flag inj" title="${E(p.inj.why)} · plays about ${Math.round(p.inj.play*100)}% of the time with this status">${p.inj.s}${p.inj.p?' · '+p.inj.p:''}</span>`:'')+(p.qb?'<span class="flag qb" title="Different starting QB than in most of the last 3 games">QB change</span>':'')+(p.wind>=15?`<span class="flag wd" title="Forecast wind">${Math.round(p.wind)} mph</span>`:'')}
function rows(){const pos=$('#ppPos').value,q=$('#ppQ').value.toLowerCase();
 return PROPS.players.map((p,i)=>[p,i]).filter(([p])=>p.m[M]&&(!pos||p.pos===pos)&&(!q||(p.name+' '+p.team+' '+p.opp).toLowerCase().includes(q))).sort((a,b)=>b[0].m[M].proj-a[0].m[M].proj)}
function rowHTML(p,i){const m=p.m[M];return `<div class="prow" data-row="${i}"><button aria-expanded="${open===i}" data-i="${i}">
  <span class="who"><b>${E(p.name)}</b><small><span class="pos">${p.pos}</span>${p.team} vs ${p.opp}${flags(p)}</small></span>
  <span class="proj"><b>${m.proj}</b><small>proj</small></span>
  <span class="ladder">${m.lad.map(r=>`<span class="rung${r[2]===10?' hot':''}"><i style="height:${Math.round(r[1]*100)}%"></i><span class="l">${lab(r[0])}</span><span class="p">${pct(r[1])}</span><span class="s">${r[2]==null?'–':r[2]+'/10'}</span></span>`).join('')}</span>
 </button>${open===i?detail(p,m):''}</div>`}
function render(){
 const list=rows(), shown=showAll?list:list.slice(0,PAGE);
 $('#ppList').innerHTML=shown.map(([p,i])=>rowHTML(p,i)).join('')||'<p class="pad">No players match.</p>';
 $('#ppMore').hidden=showAll||list.length<=PAGE; $('#ppMore').textContent=`Show all ${list.length} players`;
}
// open or close one player in place, without redrawing the list, and keep the row where it was on screen
function toggle(i){
 const prev=open; open=open===i?null:i; userLine=null;
 const row=R.querySelector(`.prow[data-row="${i}"]`), top=row.getBoundingClientRect().top;
 if(prev!=null&&prev!==i){const pr=R.querySelector(`.prow[data-row="${prev}"]`);if(pr)pr.outerHTML=rowHTML(PROPS.players[prev],prev)}
 const fresh=R.querySelector(`.prow[data-row="${i}"]`);fresh.outerHTML=rowHTML(PROPS.players[i],i);
 const now=R.querySelector(`.prow[data-row="${i}"]`);window.scrollBy(0,now.getBoundingClientRect().top-top);
}
function context(p,m,d){
 const why=[];
 if(m.avg!=null){const df=m.proj-m.avg;why.push([df>m.avg*.08?'up':df<-m.avg*.08?'dn':'eq',`Season average ${m.avg}${m.l3!=null?`, last 3 games ${m.l3}`:''}; projection is ${Math.abs(Math.round(df/m.avg*100))}% ${df<0?'below':'above'} his season average`]);}
 const l20=p.l20.map(r=>r[L20I[M]]);if(l20.length>=5)why.push(['eq',`Last ${l20.length} games (all seasons, what the model leans on): ${num(avg(l20))} a game`]);
 if(m.avg!=null&&m.l3!=null&&m.avg>0){const tr=(m.l3-m.avg)/m.avg;if(Math.abs(tr)>.15)why.push([tr>0?'up':'dn',`Trending ${tr>0?'up':'down'} ${Math.round(Math.abs(tr)*100)}% over his last 3`])}
 if(d){const t=d.tier;why.push([t==='soft'?'up':t==='tough'?'dn':'eq',`${p.opp} ranks ${ORD(d.rk)} softest of 32 vs ${p.pos}s${d.allowed!=null?` (allows ${d.allowed} ${NAME[M]} a game to ${p.pos}s)`:''}`]);
  const sp=d.split[t];if(sp[0]!=null&&sp[1]>=3&&m.avg){const r=(sp[0]-m.avg)/m.avg;if(Math.abs(r)>.1)why.push([r>0?'up':'dn',`Averages ${sp[0]} vs ${t==='mid'?'middle':t} defenses (${sp[1]} games)`])}}
 if(p.inj)why.push(['dn',`${p.inj.s==='Q'?'Questionable':'Doubtful'}${p.inj.why?' ('+E(p.inj.why)+')':''}${p.inj.p?', '+p.inj.p.toLowerCase()+' in practice':''}. Players with this status play about ${Math.round(p.inj.play*100)}% of the time. FanDuel voids the prop if he sits; numbers assume he plays`]);
 if(p.qb)why.push(['dn','Different starting QB than in most of his team\'s last 3 games']);
 if(p.wind>=15)why.push(['dn',`Wind ${Math.round(p.wind)} mph`]);
 return why}
function hitPanel(p,m){
 const line=userLine??(Math.floor(m.proj)+.5), l20=p.l20.map(r=>r[L20I[M]]), seas=p.log.map(r=>r[LOGI[M]]), vs=p.vs.map(r=>r[{receptions:3,rec_yards:4,rush_yards:6}[M]]);
 const kv=(k,v)=>v.length?`<div class="kv"><span>${k}</span><b>${v.filter(x=>x>line).length} of ${v.length} (${pct(v.filter(x=>x>line).length/v.length)})</b></div>`:'';
 return `<div class="panel why"><h3 style="margin:0">Hit rate: over ${line} ${NAME[M]}</h3>
  ${kv('Last 5 games',l20.slice(-5))}${l20.length>5?kv('Last 10 games',l20.slice(-10)):''}${l20.length>10?kv('Last 20 games',l20):''}${kv('This season',seas)}${kv(`Vs ${E(p.opp)} (since 2021)`,vs)}
  <div class="kv"><span><b>Model</b></span><b>${pct(pAt(m.lad,line))}</b></div>
  <p class="note" style="margin-top:6px">Line: ${userLine!=null?'the FanDuel line you entered':'his projection, rounded to the half'}. Type FanDuel's line in the box to rerun these.</p></div>`}
function trendPanel(p){
 const g=p.l20.slice(-8);if(g.length<2)return '';
 const rec=M!=='rush_yards';
 const items=rec?[['Snap share',8,v=>pct(v),.07],['Target share',9,v=>pct(v),.04],['Targets',3,v=>num(v),1],['Air yards',11,v=>num(v,0),15]]
                :[['Snap share',8,v=>pct(v),.07],['Share of designed runs',10,v=>pct(v),.06],['Carries',6,v=>num(v),1.5],['Targets',3,v=>num(v),.7]];
 // games with no number (snap counts not published yet) are skipped rather than counted as zero
 const row=([label,i,fmt,step])=>{const gg=g.filter(r=>r[i]!=null),v=gg.map(r=>r[i]);if(v.length<2)return '';const n=Math.min(3,v.length-1),now=avg(v.slice(-n)),then=avg(v.slice(0,-n)),max=Math.max(...v,1e-9),d=now-then;
  return `<div class="trend"><span>${label}<br><small class="sub">last ${n}: ${fmt(now)} · before: ${fmt(then)}</small></span><span class="spark">${v.map((x,k)=>`<i style="height:${Math.round(x/max*100)}%" title="${gg[k][0]} wk ${gg[k][1]}: ${fmt(x)}"></i>`).join('')}</span><b class="${d>=step?'hit':'miss'}">${d>=step?'▲ up':d<=-step?'▼ down':'steady'}</b></div>`};
 return `<div class="panel why"><h3 style="margin:0">Role trend (last ${g.length} games)</h3>${items.map(row).join('')}</div>`}
function metric(l,v,q,peers,src){return `<div class="metric"><span>${l}</span><b>${v}</b>${q==null?'':`<div class="pct"><i style="width:${Math.round(q*100)}%"></i></div><small>${ORD(Math.max(1,Math.round(q*100)))} percentile of ${peers} ${src}</small>`}</div>`}
function stats(p){const g=p.l20,s=k=>g.reduce((a,r)=>a+(r[k]||0),0);const t=s(3),c=s(4),y=s(5),car=s(6),ry=s(7),air=s(11),snaps=g.map(r=>r[8]).filter(x=>x!=null);
 return {catch:t?c/t:null,ypt:t?y/t:null,ypc:c?y/c:null,adot:t?air/t:null,tshare:avg(g.map(r=>r[9])),ypcar:car?ry/car:null,dshare:avg(g.map(r=>r[10])),snap:avg(snaps),tpg:g.length?t/g.length:null,cpg:g.length?car/g.length:null}}
function pctile(p,k){const vals=PROPS.players.filter(x=>x.pos===p.pos&&x.m[M]).map(x=>stats(x)[k]).filter(v=>v!=null).sort((a,b)=>a-b),v=stats(p)[k];if(v==null||vals.length<5)return [null,vals.length];let i=0;while(i<vals.length&&vals[i]<=v)i++;return [i/vals.length,vals.length]}
function oppPanel(p){const o=p.opp_||{},rec=M!=='rush_yards';
 const items=rec?[['Projected targets',num(o.tgt)],['Team projected targets',num(o.teamTgt)],['His projected share',o.teamTgt?pct(o.tgt/o.teamTgt):'–']]
                :[['Projected carries',num(o.car)],['Team projected designed runs',num(o.teamRuns)],['His projected share',o.teamRuns?pct(Math.min(o.car/o.teamRuns,1)):'–']];
 const st=stats(p),adv=rec?[['Catch rate','catch',v=>pct(v)],['Yards per target','ypt',v=>num(v)],['Yards per catch','ypc',v=>num(v)],['aDOT (air yards per target)','adot',v=>num(v)],['Target share','tshare',v=>pct(v)],['Snap share','snap',v=>pct(v)]]
                     :[['Yards per carry','ypcar',v=>num(v)],['Carries per game','cpg',v=>num(v)],['Share of designed runs','dshare',v=>pct(v)],['Targets per game','tpg',v=>num(v)],['Snap share','snap',v=>pct(v)]];
 return `<h3>Opportunity (the model's projection for this game)</h3><div class="panel mgrid">${items.map(([l,v])=>metric(l,v)).join('')}</div>
  <h3>Advanced stats (last ${p.l20.length} games, context only)</h3><p class="note" style="margin-top:0">The model already uses these through his shares and rates. Percentiles compare him with the ${p.pos}s on this week's board.</p>
  <div class="panel mgrid">${adv.filter(([, k])=>st[k]!=null).map(([l,k,f])=>{const [q,n]=pctile(p,k);return metric(l,f(st[k]),q,n,p.pos+'s')}).join('')}</div>`}
function detail(p,m){const d=(p.d||{})[M];const why=context(p,m,d);const rec=M!=='rush_yards';
 const grp=PROPS.players.filter(x=>x.pos===p.pos&&x.m[M]).map(x=>x.m[M].proj).sort((a,b)=>b-a),rk=grp.indexOf(m.proj)+1;
 const th=rec?'<th>Wk</th><th>Opp</th><th>Snap</th><th>Tgt</th><th>Rec</th><th>Rec yds</th><th>Car</th><th>Rush yds</th><th>TD</th>':'<th>Wk</th><th>Opp</th><th>Snap</th><th>Car</th><th>Rush yds</th><th>Tgt</th><th>Rec</th><th>Rec yds</th><th>TD</th>';
 const sn=r=>r[8]==null?'–':pct(r[8]);
 const row=r=>(rec?[r[0],r[1],sn(r),r[2],r[3],r[4],r[5],r[6],r[7]]:[r[0],r[1],sn(r),r[5],r[6],r[2],r[3],r[4],r[7]]).map(v=>`<td>${v}</td>`).join('');
 const TN={soft:'Soft (1-10)',mid:'Middle (11-22)',tough:'Tough (23-32)'};
 const tiers=d?['soft','mid','tough'].map(t=>`<div class="${t===d.tier?'now':''}"><small>${TN[t]}</small><b>${d.split[t][0]??'–'}</b><small>${d.split[t][1]} games</small></div>`).join(''):'';
 return `<div class="detail"><div>
 <div class="pgrade"><div class="g rank">#${rk}</div><div><b>${p.pos} rank in projected ${NAME[M]}: ${rk} of ${grp.length}</b><br><small class="key">Projection ${m.proj}, built mostly on his last 20 games across seasons. The context notes don't feed the projection: in testing on 2025-26 games, form, matchup and history didn't predict who beats it. A value grade comes once FanDuel's real lines are logged.</small></div></div>
 <div class="panel check" style="margin-bottom:14px"><label for="ppLn">Check FanDuel's line</label><input type="text" inputmode="decimal" id="ppLn" placeholder="e.g. ${Math.floor(m.proj)+.5}" data-i="${PROPS.players.indexOf(p)}">
 <div class="res"><div><b id="ppOv">–</b><small>Over</small></div><div><b id="ppUn">–</b><small>Under</small></div></div></div>
 <div id="ppHit">${hitPanel(p,m)}</div>
 ${trendPanel(p)}
 <div class="sec" style="margin-top:4px">Context</div><ul class="why">${why.map(([c,t])=>`<li class="${c}">${t}</li>`).join('')}</ul>
 ${oppPanel(p)}
 <div class="sec">This season</div><div class="scroll"><table><thead><tr>${th}</tr></thead><tbody>${p.log.slice().reverse().map(r=>`<tr>${row(r)}</tr>`).join('')||'<tr><td colspan="9">No games yet</td></tr>'}</tbody></table></div>
 </div><div>
 ${d?`<div class="sec" style="margin-top:0">Vs similar defenses</div><p class="key" style="margin:0 0 6px">His ${NAME[M]} a game since last season, by the defense's rank vs ${p.pos}s. ${p.opp} is highlighted.</p><div class="tiers">${tiers}</div>`:''}
 <div class="sec">History vs ${p.opp}</div>${p.vs.length?`<table><thead><tr><th>Game</th><th>${rec?'Rec':'Car'}</th><th>${rec?'Rec yds':'Rush yds'}</th></tr></thead><tbody>${p.vs.slice().reverse().map(v=>`<tr><td>${v[0]} wk ${v[1]}</td><td>${rec?v[3]:v[5]}</td><td>${rec?v[4]:v[6]}</td></tr>`).join('')}</tbody></table>`:'<p class="key" style="margin:0">No games vs them since 2021.</p>'}
 </div></div>`}
let qt;
R.querySelectorAll('.chip[data-m]').forEach(b=>b.onclick=()=>{M=b.dataset.m;open=null;R.querySelectorAll('.chip[data-m]').forEach(c=>c.setAttribute('aria-pressed',c===b));render()});
$('#ppPos').onchange=()=>{open=null;render()};
$('#ppQ').oninput=()=>{clearTimeout(qt);qt=setTimeout(()=>{open=null;render()},150)};
$('#ppMore').onclick=()=>{showAll=true;render()};
$('#ppList').addEventListener('click',e=>{const b=e.target.closest('button[data-i]');if(b)toggle(+b.dataset.i)});
$('#ppList').addEventListener('input',e=>{if(e.target.id!=='ppLn')return;const p=PROPS.players[+e.target.dataset.i],x=parseFloat(e.target.value);
 if(isNaN(x)){userLine=null;$('#ppOv').textContent=$('#ppUn').textContent='–'}else{userLine=x;const o=pAt(p.m[M].lad,x);$('#ppOv').textContent=pct(o);$('#ppUn').textContent=pct(1-o)}
 $('#ppHit').innerHTML=hitPanel(p,p.m[M])});
async function load(){
 try{PROPS=await (await fetch('props.json?t='+Date.now())).json()}catch(e){$('#ppList').innerHTML='<p class="pad">Props are not available right now.</p>';return}
 const u=new Date(PROPS.updated);$('#ppWk').textContent=`Week ${PROPS.week} · updated ${u.toLocaleString([], {weekday:'short',hour:'numeric',minute:'2-digit'})}`;render()}
load();
})();
