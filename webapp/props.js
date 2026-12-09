// Player props tab: reads props.json (built by src/tdmodel/props.py)
(function(){
const R=document.getElementById('view-props');
const E=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const $=s=>R.querySelector(s);
const NAME={rec_yards:'rec yds',receptions:'rec',rush_yards:'rush yds'};
let M='rec_yards', open=null, PROPS=null;

const pct=p=>Math.round(p*100)+'%';
const fair=p=>{if(p>.91)return '-1000 or shorter';if(p<.09)return '+1000 or longer';return p>=.5?'-'+Math.round(100*p/(1-p)):'+'+Math.round(100*(1-p)/p)};
const lab=l=>(l+.5)+'+';
const pAt=(lad,x)=>{const xs=lad.map(r=>r[0]),ys=lad.map(r=>r[1]);if(x<=xs[0])return ys[0];if(x>=xs[xs.length-1])return ys[ys.length-1];
 for(let i=1;i<xs.length;i++)if(x<=xs[i]){const t=(x-xs[i-1])/(xs[i]-xs[i-1]);return ys[i-1]+t*(ys[i]-ys[i-1])}};
function flags(p){return (p.inj?`<span class="flag inj" title="${E(p.inj.why)} · plays about ${Math.round(p.inj.play*100)}% of the time with this status">${p.inj.s}${p.inj.p?' · '+p.inj.p:''}</span>`:'')+(p.qb?'<span class="flag qb" title="Different starting QB than in most of the last 3 games">QB change</span>':'')+(p.wind>=15?`<span class="flag wd" title="Forecast wind">${Math.round(p.wind)} mph</span>`:'')}
function rows(){const pos=$('#ppPos').value,q=$('#ppQ').value.toLowerCase();
 return PROPS.players.filter(p=>p.m[M]&&(!pos||p.pos===pos)&&(!q||(p.name+' '+p.team+' '+p.opp).toLowerCase().includes(q))).sort((a,b)=>b.m[M].proj-a.m[M].proj)}
function render(){
 const list=rows();
 $('#ppList').innerHTML=list.map((p,i)=>{const m=p.m[M];return `<div class="prow"><button aria-expanded="${open===p.name}" data-i="${p.name}">
  <span class="who"><b>${E(p.name)}</b><small><span class="pos">${p.pos}</span>${p.team} vs ${p.opp}${flags(p)}</small></span>
  <span class="proj"><b>${m.proj}</b><small>proj</small></span>
  <span class="ladder">${m.lad.map(r=>`<span class="rung${r[2]===10?' hot':''}"><i style="height:${Math.round(r[1]*100)}%"></i><span class="l">${lab(r[0])}</span><span class="p">${pct(r[1])}</span><span class="s">${r[2]==null?'–':r[2]+'/10'}</span></span>`).join('')}</span>
 </button>${open===p.name?detail(p,m):''}</div>`}).join('')||'<p class="pad">No players match.</p>';
}
const ORD=n=>n+(n%100>=11&&n%100<=13?'th':({1:'st',2:'nd',3:'rd'}[n%10]||'th'));
const COLI={rec_yards:4,receptions:3,rush_yards:6};
function grade(p,m,d){
 let sc=m.pct*100; const why=[];
 why.push([m.pct>=.66?'up':m.pct<=.33?'dn':'eq',`Projects ${m.proj} ${NAME[M]}, ${m.pct>=.99?'the top projection':'ahead of '+Math.round(m.pct*100)+'%'} among ${p.pos}s this week`]);
 if(m.avg!=null){const df=m.proj-m.avg;why.push([df>m.avg*.08?'up':df<-m.avg*.08?'dn':'eq',`Season average ${m.avg}${m.l3!=null?`, last 3 games ${m.l3}`:''}; projection is ${Math.abs(Math.round(df/m.avg*100))}% ${df<0?'below':'above'} his average`]);
  if(m.l3!=null&&m.avg>0){const tr=(m.l3-m.avg)/m.avg;if(Math.abs(tr)>.15){why.push([tr>0?'up':'dn',`Trending ${tr>0?'up':'down'} ${Math.round(Math.abs(tr)*100)}% over his last 3`]);sc+=tr>0?4:-4}}}
 if(d){const t=d.tier;why.push([t==='soft'?'up':t==='tough'?'dn':'eq',`${p.opp} ranks ${ORD(d.rk)} softest of 32 vs ${p.pos}s${d.allowed!=null?` (allows ${d.allowed} ${NAME[M]} a game to ${p.pos}s)`:''}`]);sc+=t==='soft'?6:t==='tough'?-6:0;
  const sp=d.split[t];
  if(sp[0]!=null&&sp[1]>=3&&m.avg){const r=(sp[0]-m.avg)/m.avg;if(Math.abs(r)>.1){why.push([r>0?'up':'dn',`Averages ${sp[0]} vs ${t==='mid'?'middle':t} defenses (${sp[1]} games)`]);sc+=r>0?4:-4}}}
 if(p.vs.length){const v=p.vs.map(g=>g[COLI[M]]);const a=v.reduce((x,y)=>x+y,0)/v.length;why.push([m.avg&&a>m.avg*1.1?'up':m.avg&&a<m.avg*.9?'dn':'eq',`${v.length} past game${v.length>1?'s':''} vs ${p.opp}: ${a.toFixed(1)} a game`])}
 if(p.inj){why.push(['dn',`${p.inj.s==='Q'?'Questionable':'Doubtful'}${p.inj.why?' ('+E(p.inj.why)+')':''}${p.inj.p?', '+p.inj.p.toLowerCase()+' in practice':''}. Players with this status play about ${Math.round(p.inj.play*100)}% of the time. FanDuel voids the prop if he sits; numbers assume he plays`])}
 if(p.qb){why.push(['dn','Different starting QB than in most of his team\'s last 3 games']);sc-=5}
 if(p.wind>=15){why.push(['dn',`Wind ${Math.round(p.wind)} mph`]);sc-=3}
 const G=['D','C-','C','C+','B-','B','B+','A-','A','A+'];return [G[Math.max(0,Math.min(9,Math.floor(sc/10)))],sc,why]}
function detail(p,m){const d=(p.d||{})[M];const [g,sc,why]=grade(p,m,d);const rec=M!=='rush_yards';
 const th=rec?'<th>Wk</th><th>Opp</th><th>Tgt</th><th>Rec</th><th>Rec yds</th><th>Car</th><th>Rush yds</th><th>TD</th>':'<th>Wk</th><th>Opp</th><th>Car</th><th>Rush yds</th><th>Tgt</th><th>Rec</th><th>Rec yds</th><th>TD</th>';
 const row=r=>(rec?[r[0],r[1],r[2],r[3],r[4],r[5],r[6],r[7]]:[r[0],r[1],r[5],r[6],r[2],r[3],r[4],r[7]]).map(v=>`<td>${v}</td>`).join('');
 const TN={soft:'Soft (1-10)',mid:'Middle (11-22)',tough:'Tough (23-32)'};
 const tiers=d?['soft','mid','tough'].map(t=>`<div class="${t===d.tier?'now':''}"><small>${TN[t]}</small><b>${d.split[t][0]??'–'}</b><small>${d.split[t][1]} games</small></div>`).join(''):'';
 return `<div class="detail"><div>
 <div class="pgrade"><div class="g ${sc>=60?'':sc>=35?'mid':'low'}">${g}</div><div><b>${NAME[M]} grade</b><br><small class="key">His outlook this week from the model, recent form and matchup. Not a bet signal without a price.</small></div></div>
 <ul class="why">${why.map(([c,t])=>`<li class="${c}">${t}</li>`).join('')}</ul>
 <div class="sec">This season</div><div class="scroll"><table><thead><tr>${th}</tr></thead><tbody>${p.log.slice().reverse().map(r=>`<tr>${row(r)}</tr>`).join('')||'<tr><td colspan="8">No games yet</td></tr>'}</tbody></table></div>
 </div><div>
 ${d?`<div class="sec" style="margin-top:0">Vs similar defenses</div><p class="key" style="margin:0 0 6px">His ${NAME[M]} a game since last season, by the defense's rank vs ${p.pos}s. ${p.opp} is highlighted.</p><div class="tiers">${tiers}</div>`:''}
 <div class="sec">History vs ${p.opp}</div>${p.vs.length?`<table><thead><tr><th>Game</th><th>${rec?'Rec':'Car'}</th><th>${rec?'Rec yds':'Rush yds'}</th></tr></thead><tbody>${p.vs.slice().reverse().map(v=>`<tr><td>${v[0]} wk ${v[1]}</td><td>${rec?v[3]:v[5]}</td><td>${rec?v[4]:v[6]}</td></tr>`).join('')}</tbody></table>`:'<p class="key" style="margin:0">No games vs them since 2021.</p>'}
 <div class="panel check" style="margin-top:14px"><label for="ppLn">Check FanDuel's line</label><input type="text" inputmode="decimal" id="ppLn" placeholder="e.g. ${Math.floor(m.proj)+.5}" data-p="${p.name}">
 <div class="res"><div><b id="ppOv">–</b><small>Over</small></div><div><b id="ppUn">–</b><small>Under</small></div></div></div>
 </div></div>`}
R.querySelectorAll('.chip[data-m]').forEach(b=>b.onclick=()=>{M=b.dataset.m;open=null;R.querySelectorAll('.chip[data-m]').forEach(c=>c.setAttribute('aria-pressed',c===b));render()});
$('#ppPos').onchange=render;$('#ppQ').oninput=render;
$('#ppList').addEventListener('click',e=>{const b=e.target.closest('button[data-i]');if(!b)return;open=open===b.dataset.i?null:b.dataset.i;render()});
$('#ppList').addEventListener('input',e=>{if(e.target.id!=='ppLn')return;const p=PROPS.players.find(x=>x.name===e.target.dataset.p),x=parseFloat(e.target.value);
 if(isNaN(x)){$('#ppOv').textContent=$('#ppUn').textContent='–';return}const o=pAt(p.m[M].lad,x);$('#ppOv').textContent=pct(o);$('#ppUn').textContent=pct(1-o)});
async function load(){
 try{PROPS=await (await fetch('props.json?t='+Date.now())).json()}catch(e){$('#ppList').innerHTML='<p class="pad">Props are not available right now.</p>';return}
 const u=new Date(PROPS.updated);$('#ppWk').textContent=`Week ${PROPS.week} · updated ${u.toLocaleString([], {weekday:'short',hour:'numeric',minute:'2-digit'})}`;render()}
load();

})();
