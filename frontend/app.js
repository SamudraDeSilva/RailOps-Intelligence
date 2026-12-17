/* RailOps Intelligence Web Pilot - native DOM/SVG, no frontend CDN dependency.
 * Every chart is computed from API records, never loaded from a stored image.
 */
'use strict';
const el=id=>document.getElementById(id);
const state={user:null,page:'overview',groups:[],plans:[],dash:null,filters:{start:'',end:'',group_id:''},filterMode:'auto',entryEdit:{},showNewEntries:false,lastMonitorImports:null,permissionsCatalog:null};
function currentThemeStyle(){return document.documentElement.dataset.themeStyle==='rail'?'rail':'default'}
function applyThemeStyle(next){const style=next==='rail'?'rail':'default';document.documentElement.dataset.themeStyle=style;try{localStorage.setItem('railops_theme_style',style)}catch{};const select=el('theme-style-select');if(select)select.value=style;}
function currentTheme(){return document.documentElement.dataset.theme==='light'?'light':'dark'}
function applyTheme(next){
 const theme=next==='light'?'light':'dark';
 document.documentElement.dataset.theme=theme;
 try{window.localStorage.setItem('oi_theme',theme)}catch{}
 const button=el('theme-toggle');
 if(button){button.textContent=theme==='light'?'☾ '+oiT('Dark mode'):'☀ '+oiT('Light mode');button.setAttribute('aria-label',`Switch to ${theme==='light'?'dark':'light'} mode`);button.setAttribute('aria-pressed',String(theme==='light'));}
 const loginToggle=el('login-theme-toggle');if(loginToggle){loginToggle.textContent=theme==='light'?oiT('Dark mode'):oiT('Light mode');loginToggle.setAttribute('aria-pressed',String(theme==='light'));}
 const select=el('theme-select');if(select)select.value=theme;
 const meta=document.querySelector('meta[name="theme-color"]');if(meta)meta.content=theme==='light'?'#f4f7fa':'#101a29';
}

// Categorical series are intentionally separate from semantic status colours.
const palette=Array.from({length:8},(_,i)=>`var(--series-${i+1})`);
const operationalColors={before:'var(--metric-before)',after:'var(--metric-after)',no_shows:'var(--metric-no-show)',shortage:'var(--metric-critical)',near_miss:'var(--metric-near-miss)',late:'var(--metric-late)',attendance_reports:'var(--metric-teal)',pending:'var(--metric-neutral)',groups:'var(--metric-blue)'};
const legacyKpiColors={'#38bdf8':'var(--metric-blue)','#2dd4bf':'var(--metric-teal)','#a78bfa':'var(--metric-indigo)','#fb7185':'var(--metric-critical)','#fbbf24':'var(--metric-warning)'};
const kpiIcons={users:'<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2m20 0v-2a4 4 0 0 0-3-3.9"/><circle cx="9" cy="7" r="4"/><path d="M16 3.1a4 4 0 0 1 0 7.8"/>',report:'<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M9 8h6M9 12h6M9 16h4"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',alert:'<path d="M10.3 4.5 2.6 18a1.5 1.5 0 0 0 1.3 2.2h16.2a1.5 1.5 0 0 0 1.3-2.2L13.7 4.5a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4m0 3h.01"/>',change:'<path d="M4 7h15l-4-4m5 14H5l4 4M19 7l-4 4M5 17l4-4"/>',check:'<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',shield:'<path d="m12 3 8 3v6c0 4-4 7-8 9-4-2-8-5-8-9V6l8-3Z"/><path d="M12 8v4m0 4h.01"/>',status:'<path d="M3 12h4l3-7 4 14 3-7h4"/>'};
function metricIcon(title,icon){const t=title.toLowerCase();const key=/near miss|safety/.test(t)?'shield':/shortage|no.show|overdue|unfilled|expired|quarantin/.test(t)?'alert':/pending|late|awaiting|expiring/.test(t)?'clock':/change/.test(t)?'change':/group|worker|employee|headcount|candidate/.test(t)?'users':/active|completed|acknowledged/.test(t)?'check':/connection|status|api/.test(t)?'status':'report';return `<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${kpiIcons[key]}</svg>`;}
function metricColor(title,color){const t=title.toLowerCase();if(/before 15/.test(t))return operationalColors.before;if(/after 15/.test(t))return operationalColors.after;if(/no.show/.test(t))return operationalColors.no_shows;if(/shortage|overdue|unfilled|expired|quarantin/.test(t))return operationalColors.shortage;if(/near miss/.test(t))return operationalColors.near_miss;if(/late report|expiring|low \/ out/.test(t))return operationalColors.late;if(/pending|awaiting/.test(t))return operationalColors.pending;if(/attendance report|active worker|acknowledged|completed/.test(t))return operationalColors.attendance_reports;return legacyKpiColors[color]||color||'var(--metric-blue)';}

const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=x=>x===null||x===undefined?oiT('Not reported'):(typeof x==='number'?new Intl.NumberFormat(oiLocale).format(x):String(x));
const can=permission=>!!state.user?.permissions?.includes(permission);
const labelStatus=x=>`<span class="tag ${(x==='Complete'||x==='Reported')?'good':x==='Pending'||x==='Provisional'||x==='Review'?'warning':x==='Attendance'?'warning':''}">${esc(oiT(x))}</span>`;
const fmtDay=d=>d.toISOString().slice(0,10);
const today=()=>{let d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
const dayOffset=n=>{let d=new Date();d.setDate(d.getDate()+n);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
const rawCookie=k=>{try{return document.cookie.split('; ').find(x=>x.startsWith(k+'='))?.split('=').slice(1).join('=')||''}catch{return ''}};
async function api(path,{method='GET',body,form=false}={}){
  let headers={};if(method!=='GET')headers['X-CSRF-Token']=decodeURIComponent(rawCookie('railops_csrf'));
  if(body&&!form)headers['Content-Type']='application/json';
  const response=await fetch('/api'+path,{method,headers,credentials:'same-origin',body:body?(form?body:JSON.stringify(body)):undefined});
  if(!response.ok){let result;try{result=await response.json()}catch{result={detail:'Request failed'}}throw new Error(typeof result.detail==='string'?result.detail:JSON.stringify(result.detail)||response.statusText)}
  return response.json();
}
function notify(message,type='info'){const x=el('statusbar');x.hidden=false;x.className='statusbar '+type;x.textContent=message;x.scrollIntoView({block:'nearest',behavior:'smooth'});}
function clearNotice(){el('statusbar').hidden=true}
function blank(title,detail='No records for this selection',symbol='◫'){return `<div class="blank"><div class="symbol">${esc(symbol)}</div><strong>${esc(oiT(title))}</strong><small>${esc(oiT(detail))}</small></div>`;}
function section(title,body,subtitle=''){return `<div class="panel"><h3>${esc(oiT(title))}</h3>${subtitle?`<p class="subtitle">${esc(oiT(subtitle))}</p>`:''}${body}</div>`;}
function kpi(title,value,icon,color='var(--metric-blue)',meta='',insight=null){
 const accent=metricColor(title,color),trend=insight?.points||[];
 return `<div class="kpi${insight?' kpi-insight':''}" style="--accent:${accent}"><div class="kpi-head"><small>${esc(oiT(title))}</small><span class="mini">${metricIcon(title,icon)}</span></div><strong>${esc(num(value))}</strong>${meta?`<em>${esc(oiT(meta))}</em>`:''}${trend.length?metricSparkline(trend):''}${insight?`<div class="kpi-context"><span class="kpi-comparison" title="${esc(insight.detail||'')}">${esc(oiT(insight.label))}</span><span class="kpi-coverage">${esc(insight.coverage||'')}</span></div>`:''}</div>`;
}
function metricSparkline(points){
 const known=points.filter(Number.isFinite);if(!known.length)return '';
 const width=180,height=34,max=Math.max(...known,1),xy=(v,i)=>[3+(width-6)*i/Math.max(points.length-1,1),height-4-(height-8)*v/max];
 let segments='',dots='',previous=null;points.forEach((v,i)=>{if(!Number.isFinite(v))return;const [x,y]=xy(v,i);if(previous){segments+=`<line x1="${previous.x}" y1="${previous.y}" x2="${x}" y2="${y}" ${i>previous.i+1?'stroke-dasharray="4 3"':''} />`;}dots+=`<circle cx="${x}" cy="${y}" r="1.8" fill="var(--accent)"><title>${esc(v)}</title></circle>`;previous={x,y,i};});
 return `<svg class="kpi-spark" viewBox="0 0 ${width} ${height}" role="img" aria-label="Daily recorded counts. Dashed lines bridge missing dates; no values are inferred." preserveAspectRatio="none"><g fill="none" stroke="var(--accent)" stroke-width="1.8" stroke-linecap="round">${segments}</g>${dots}</svg>`;
}
const periodDay=86400000;
function utcDay(value){return Date.parse(value+'T00:00:00Z');}
function isoDay(ms){return new Date(ms).toISOString().slice(0,10);}
function previousPeriod(start,end){const a=utcDay(start),b=utcDay(end),days=(b-a)/periodDay+1;if(!Number.isInteger(days)||days<1||days>367)return null;return {start:isoDay(a-days*periodDay),end:isoDay(a-periodDay)};}
const metricFields={attendance_reports:'report_count',before:'before_count',after:'after_count',no_shows:'no_shows',shortage:'shortage',near_miss:'near_miss',late:'late',pending:'pending'};
function metricSeries(d,key){
 const start=utcDay(d.start),end=utcDay(d.end),days=(end-start)/periodDay+1,field=metricFields[key];if(!field||!Number.isInteger(days)||days<1||days>367)return null;
 const points=Array(days).fill(null),coverage=[],rows=d.rows||[];let provisional=false;
 for(const r of rows){const i=(utcDay(r.service_date)-start)/periodDay;if(!Number.isInteger(i)||i<0||i>=days)continue;
  let v=field==='pending'?((r.pending??(r.shortage==null||r.provisional))?1:0):r[field];
  if(field==='report_count'&&!(v>0))continue;
  if(v===null||v===undefined||!Number.isFinite(v))continue;
  if((r.provisional||key==='shortage'&&r.shortage_conflict)&&['no_shows','shortage','near_miss','late'].includes(key))provisional=true;
  points[i]=(points[i]??0)+v;coverage.push(`${i}:${r.group_id}`);
 }
 return {points,coverage:coverage.sort(),provisional,total:points.reduce((n,v)=>n+(v??0),0)};
}
function metricInsight(d,key){
 if(key==='groups')return {value:d.totals.groups,label:'Current active groups',coverage:'Not a historical snapshot',points:[]};
 const series=metricSeries(d,key),prior=d.previous?metricSeries(d.previous,key):null;if(!series)return null;
 const comparisonEnd=d.comparisonEnd||d.end;const compared=metricSeries({...d,end:comparisonEnd},key);const partial=comparisonEnd!==d.end;
 const coverage=`${series.coverage.length} recorded group-days${series.provisional?' · provisional':''}`;
 let label='No comparable prior period',detail='Previous period must contain the same recorded group-day coverage; unknown values are not zero.';
 if(!series.coverage.length){label='No reported values';}
 else if(compared&&prior&&prior.coverage.length&&compared.coverage.join('|')===prior.coverage.join('|')&&!compared.provisional&&!prior.provisional&&comparisonEnd<today()){
   const diff=compared.total-prior.total,arrow=diff>0?'↑ ':diff<0?'↓ ':'';
   label=prior.total===0?(diff===0?'No change vs prior period':`${arrow}${num(Math.abs(diff))} vs prior (zero base)`):`${arrow}${(Math.abs(diff)/prior.total*100).toFixed(1)}% vs prior period`;
   if(partial)label+=' (completed days)';
   detail=`${d.previous.start} to ${d.previous.end}: ${num(prior.total)}; ${d.start} to ${comparisonEnd}: ${num(compared.total)}. Change describes recorded counts, not performance or risk.`;
 }else if(comparisonEnd<d.start)label='Current period still open';
 return {value:series.coverage.length?series.total:null,points:series.points,label,coverage,detail};
}
function dashboardKpi(d,key,title,icon){const insight=metricInsight(d,key);return kpi(title,insight?.value??(insight?null:d.totals[key]),icon,operationalColors[key], '',insight);}
function svgBar(items,field,{nameKey='group',color='var(--metric-blue)',maxRows=14}={}){
  const data=items.slice(0,maxRows).filter(x=>x[field]!==undefined);
  if(!data.length)return blank('No records','This chart appears once records are available');
  const W=650,L=124,R=62,T=12,H=38*data.length+T+10,mx=Math.max(...data.map(x=>x[field]||0),1);
  let out=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(field)} by group">`;
  data.forEach((v,i)=>{let y=T+i*38,barWidth=(W-L-R)*Math.max(0,v[field]||0)/mx;out+=`<text x="${L-12}" y="${y+18}" fill="var(--chart-muted)" text-anchor="end" font-size="12">${esc(String(v[nameKey]||'').slice(0,20))}</text><rect x="${L}" y="${y+4}" width="${W-L-R}" height="20" rx="5" fill="var(--chart-track)"/><rect x="${L}" y="${y+4}" width="${barWidth}" height="20" rx="5" fill="${color}"/><text x="${W-10}" y="${y+19}" fill="var(--chart-ink)" text-anchor="end" font-size="12">${v[field]||0}</text>`});
  return out+'</svg>';
}
function stackedExceptions(groups){
 const items=groups.slice(0,14),fields=[['before','Before 15:00'],['after','After 15:00'],['no_shows','No Shows'],['shortage','Shortages']];
 if(!items.length)return blank('No operational exception records','The comparison will appear after at least one saved record');
 const totals=items.map(g=>fields.reduce((a,x)=>a+(g[x[0]]||0),0));let max=Math.max(...totals,1),left=135,W=660,R=40,H=items.length*38+26;
 let svg=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Four-category group comparison">`;
 items.forEach((g,i)=>{let y=10+i*38,x=left;svg+=`<text x="${left-9}" y="${y+18}" text-anchor="end" font-size="11" fill="var(--chart-muted)">${esc(g.group.slice(0,20))}</text>`;
 fields.forEach(([key,name],j)=>{let wid=(g[key]||0)*(W-left-R)/max;if(wid>0)svg+=`<rect x="${x}" y="${y+3}" width="${wid}" height="20" fill="${operationalColors[key]}" rx="2"><title>${esc(oiT(name))}: ${g[key]}</title></rect>`;x+=wid});svg+=`<text x="${W-7}" y="${y+18}" fill="var(--chart-ink)" text-anchor="end" font-size="11">${totals[i]}</text>`});
 return svg+'</svg><div class="legend">'+fields.map(([k,n],i)=>`<span><i style="background:${operationalColors[k]}"></i>${esc(oiT(n))}</span>`).join('')+'</div>';
}
function donut(items,{max=7}={}){
  const positive=items.map((x,i)=>({...x,seriesIndex:i})).filter(x=>Number.isFinite(x.value)&&x.value>0),total=positive.reduce((s,x)=>s+x.value,0);
  const limit=Math.max(2,Math.min(max,palette.length));const present=positive.length>limit?[...positive.slice(0,limit-1),{name:'Other',value:positive.slice(limit-1).reduce((n,x)=>n+x.value,0),other:true}]:positive;
  if(!total)return blank('Not enough reported data','The chart will appear after at least one positive recorded count');
  let angle=-Math.PI/2;const cx=86,cy=86,r=78;
  const shapes=present.map(x=>{const color=x.other?'var(--series-other)':palette[x.seriesIndex%palette.length],label=esc(x.other?oiT('Other'):x.name),fraction=x.value/total;const a=angle,b=angle+fraction*2*Math.PI;angle=b;if(fraction>=1)return `<circle cx="86" cy="86" r="78" fill="${color}"><title>${label}: ${x.value}</title></circle>`;const xy=t=>`${(cx+r*Math.cos(t)).toFixed(4)} ${(cy+r*Math.sin(t)).toFixed(4)}`;return `<path d="M ${cx} ${cy} L ${xy(a)} A ${r} ${r} 0 ${fraction>.5?1:0} 1 ${xy(b)} Z" fill="${color}" stroke="var(--panel)" stroke-width="1.2"><title>${label}: ${x.value}</title></path>`;}).join('');
  return `<div class="pie-wrap"><svg viewBox="0 0 172 172" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Distribution pie chart">${shapes}</svg><div class="legend">${present.map(x=>`<span><i style="background:${x.other?'var(--series-other)':palette[x.seriesIndex%palette.length]}"></i>${esc(x.other?oiT('Other'):x.name)} ${x.value} (${(100*x.value/total).toFixed(1)}%)</span>`).join('')}</div></div>`;
}
function observedDaily(d){const fields={near_miss:'near_miss',late:'late',before:'before_count',after:'after_count',shortage:'shortage'};const start=utcDay(d.start),end=utcDay(d.end),map=new Map();for(let t=start;t<=end;t+=periodDay){const day=isoDay(t);map.set(day,{day});}for(const r of d.rows||[]){const x=map.get(r.service_date);if(!x)continue;for(const [k,v] of Object.entries(fields)){if(Number.isFinite(r[v]))x[k]=(x[k]??0)+r[v];}}return [...map.values()];}
function lineChart(data,fields){
  if(!data.length||!data.some(d=>fields.some(f=>Number.isFinite(d[f.key]))))return blank('No reported dates','Daily trends are shown only for dates with operational records');
  const w=660,h=235,px=45,py=28,inner=w-px*2,bottom=h-35,rawMax=Math.max(1,...data.flatMap(d=>fields.map(f=>d[f.key]||0))),step=Math.max(1,Math.ceil(rawMax/4)),max=step*4;
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Daily trend chart. Dashed segments bridge dates without reports.">`;
  for(let k=0;k<=4;k++){let y=py+(bottom-py)*k/4;svg+=`<line x1="${px}" x2="${w-px}" y1="${y}" y2="${y}" stroke="var(--chart-grid)" stroke-width="1"/><text x="${px-8}" y="${y+4}" text-anchor="end" fill="var(--chart-muted)" font-size="10">${Math.round(max*(4-k)/4)}</text>`}
  fields.forEach(f=>{let last=null;data.forEach((v,i)=>{if(!Number.isFinite(v[f.key]))return;const x=px+inner*i/Math.max(data.length-1,1),y=bottom-v[f.key]/max*(bottom-py);if(last)svg+=`<line x1="${last.x}" y1="${last.y}" x2="${x}" y2="${y}" stroke="${f.color}" stroke-width="2.5" ${i>last.i+1?'stroke-dasharray="5 4"':''}/>`;svg+=`<circle cx="${x}" cy="${y}" r="2.5" fill="${f.color}"><title>${esc(v.day)}: ${v[f.key]}</title></circle>`;last={x,y,i};});});
  data.forEach((d,i)=>{if(data.length>16&&i%Math.ceil(data.length/8)!==0)return;let x=px+inner*i/Math.max(data.length-1,1);svg+=`<text x="${x}" y="${h-9}" font-size="9" text-anchor="middle" fill="var(--chart-muted)">${esc(d.day.slice(5))}</text>`});
  return svg+'</svg><div class="legend">'+fields.map(f=>`<span><i style="background:${f.color}"></i>${f.name}</span>`).join('')+'</div>';
}
function attendanceSVG(groups){
  if(!groups.length)return blank('No attendance reports','Role-level attendance will be shown after valid records are imported');
  const items=groups.slice(0,18),tot=Math.max(1,...items.map(x=>['t002_t003','pwt','spl','pl'].reduce((s,k)=>s+(x[k]||0),0)));
  const w=660,h=35*items.length+25,L=115,R=33;
  let svg=`<svg viewBox="0 0 ${w} ${h}" role="img" aria-label="Gang-wise attendance by staffing category">`;
  items.forEach((r,i)=>{let y=10+i*35,offset=L;svg+=`<text x="${L-9}" y="${y+16}" text-anchor="end" font-size="11" fill="var(--chart-muted)">${esc(r.group.slice(0,18))}</text>`;
    ['t002_t003','pwt','spl','pl'].forEach((key,j)=>{let breadth=(r[key]||0)*(w-L-R)/tot;if(breadth>0)svg+=`<rect x="${offset}" y="${y+4}" width="${breadth}" height="19" fill="${palette[j]}" rx="2"><title>${esc(key)}: ${r[key]}</title></rect>`;offset+=breadth;});
  });return svg+'</svg><div class="legend">'+['T002/T003','PWT','SPL','PL'].map((n,i)=>`<span><i style="background:${palette[i]}"></i>${n}</span>`).join('')+'</div>';
}
function table(headers,rows){return `<div class="table-wrap"><table class="data-table"><thead><tr>${headers.map(x=>`<th>${esc(oiT(x))}</th>`).join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;}
function allGroups(){return state.groups.filter(g=>g.active)}
function groupSelect(id,all=true){return `<select id="${id}">${all?`<option value="">${esc(oiT('All active groups'))}</option>`:''}${allGroups().map(g=>`<option value="${g.id}">${esc(g.name)}</option>`).join('')}</select>`}
function dateInput(id,value=today()){return `<input type="date" id="${id}" value="${esc(value)}">`}
function dashboardPromise(){return api(`/dashboard?start=${state.filters.start}&end=${state.filters.end}${state.filters.group_id?'&group_id='+state.filters.group_id:''}`)}
function setShell(visible){el('shell').hidden=!visible;el('login-screen').hidden=visible}
function pageTitles(){return {handover:['Digital Shift Handover','Transfer outstanding work between supervisors with acknowledgement'],overview:['Operational Overview','Unified workforce, safety and staffing performance'],tasks:['Task & Action Centre','Assigned work, priorities, due dates and progress'],hr:['HR Lifecycle & Leave','Onboarding, employee leave and HR actions'],employeehub:['Employee Hub','Private employee profiles, photos and electronic records'],attendance:['Attendance & Shift Allocation','Plan crew shifts, assign workers and confirm attendance'],replacement:['Smart Shift Replacement','Find eligible workers, propose cover and approve roster changes'],ppe:['PPE Management','Stock, requests, issue and inspection history'],certifications:['Certifications & Competency','Manage worker qualifications, evidence and expiry reviews'],workforce:['Workforce Intelligence','Gang-wise attendance and workforce allocation'],executive:['Executive Dashboard','Operational changes, absences and shortages'],exceptions:['Staffing Exceptions','Rapid entry for before/after 15:00 changes'],safety:['Safety & Alerts','Near misses, late reports and operational alerts'],reports:['Reporting Centre','Executive PDF, offline HTML and CSV reports'],monitor:['WhatsApp Monitoring','Live collector connection, QR pairing and operational ingestion'],system:['System Health','Application status and source-data completeness'],access:['Access Centre','Custom roles, invitations and active sessions'],billing:['Subscriptions & Billing','Subscription plan and employee allowances'],integrations:['Integration Centre','Monitor authorised imports and synchronisation history'],settings:['Settings','Manage groups and staffing plans']};}
async function refreshGroups(){state.groups=await api('/groups');el('scope-group').innerHTML=`<option value="">${esc(oiT('All active groups'))}</option>`+state.groups.filter(g=>g.active).map(g=>`<option value="${g.id}">${esc(g.name)}</option>`).join('');el('scope-group').value=state.filters.group_id}
function setNav(page){state.page=page;document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.page===page));const [title,sub]=pageTitles()[page];el('page-title').textContent=oiT(title);el('page-subtitle').textContent=oiT(sub);el('breadcrumb').textContent=oiT(title).toUpperCase();const filters=document.querySelector('.filters');if(filters)filters.hidden=['employeehub','attendance','replacement','ppe','certifications','tasks','hr','access','billing','integrations','system','handover'].includes(page)}
function pageAllowed(page){if(!['overview','workforce','executive','exceptions','safety','reports','monitor','access','integrations','system','settings'].includes(page))return false;if(['access','billing','integrations'].includes(page))return state.user?.role==='admin';if(page==='handover')return can('view_handovers');if(!Object.prototype.hasOwnProperty.call(pageTitles(),page))return false;if(page==='replacement')return can('manage_roster')&&can('view_workers');if(page==='tasks')return can('view_tasks');if(page==='hr')return can('view_hr_lifecycle')||can('request_leave');if(page==='employeehub')return can('view_employee_hub_basic')||can('view_employee_hub');const map={employeehub:'view_employee_hub',attendance:'view_roster',ppe:'view_ppe',certifications:'view_certifications',overview:'view_dashboard',workforce:'view_dashboard',executive:'view_dashboard',exceptions:'view_exceptions',safety:'view_safety',reports:'view_reports',monitor:'view_monitor',system:'view_dashboard',settings:'view_settings'};return can(map[page]||'view_dashboard');}
function refreshNavPermissions(){document.querySelectorAll('.nav').forEach(button=>{button.hidden=!pageAllowed(button.dataset.page);button.disabled=!pageAllowed(button.dataset.page)});}
async function render(page=state.page){if(!pageAllowed(page)){notify('Your account does not have permission to open this page.','error');return;}try{setNav(page);el('page').innerHTML='<div class="loading">Preparing '+esc(page)+'...</div>';clearNotice();
 const handlers={handover:showDigitalHandover,tasks:showTasks,hr:showHRLifecycle,employeehub:showEmployeeHub,attendance:showAttendance,replacement:showShiftReplacement,ppe:showPPE,certifications:showCertifications,overview:showOverview,workforce:showWorkforce,executive:showExecutive,exceptions:showExceptions,safety:showSafety,reports:showReports,monitor:showMonitor,system:showSystem,access:showAccessCentre,billing:showBillingCentre,integrations:showIntegrationsCentre,settings:showSettings};await handlers[page]();saveDashboardFilters();
 const viewOlder=el('show-import-dates');
 if(viewOlder)viewOlder.onclick=async()=>{const initial=viewOlder.dataset.first,last=viewOlder.dataset.last;
   Object.assign(state.filters,importedFilterRange(initial,last,state.filters.start,state.filters.end));if(last<state.filters.start)Object.assign(state.filters,importedFilterRange(initial,last,last,last));syncFilterControls();state.filterMode='manual';saveDashboardFilters();await render(state.page);};
 }catch(e){el('page').innerHTML=blank('Unable to load page',e.message,'!');notify(e.message,'error')}}
async function getDashboard(compare=false){
 const selection={...state.filters};
 const comparisonEnd=selection.end>=today()?isoDay(utcDay(today())-periodDay):selection.end;
 const prior=compare?previousPeriod(selection.start,comparisonEnd):null;
 const group=selection.group_id?'&group_id='+selection.group_id:'';
 const previousPromise=prior?api(`/dashboard?start=${prior.start}&end=${prior.end}${group}`).catch(()=>null):Promise.resolve(null);
 const [d,sourceSummary,previous]=await Promise.all([dashboardPromise(),api(`/attendance/source-summary?start=${selection.start}&end=${selection.end}${group}`),previousPromise]);
 d.sourceSummary=sourceSummary;
 if(compare){d.comparisonEnd=comparisonEnd;d.previous=previous;}
 state.dash=d;return d;
}
function pendingAttendanceNotice(d){
 const provisional=(d.rows||[]).filter(r=>r.provisional);
 const missingPlans=(d.rows||[]).filter(r=>r.report_count>0&&r.required===null&&r.shortage==null);
 const conflicts=(d.rows||[]).filter(r=>r.shortage_conflict);
 const parts=[];
 if(provisional.length)parts.push(`${provisional.length} group/date records have competing submissions; review and confirm the source in Staffing Exceptions`);
 if(missingPlans.length)parts.push(`${missingPlans.length} group/date records do not have an effective staffing plan; shortages remain unknown`);
 if(conflicts.length)parts.push(`${conflicts.length} group/date records have conflicting reported and calculated shortage totals; inspect the source in Staffing Exceptions`);
 let html=parts.length?`<div class="notice" role="status"><strong>Attendance requires review.</strong> ${esc(parts.join('. '))}.</div>`:'';
 const wa=d.sourceSummary;
 if(wa&&wa.outside_range>0)html+=`<div class="notice" role="status"><strong>${wa.outside_range} WhatsApp report(s) are saved outside this date range.</strong> Imported service dates span ${esc(wa.first_service_date)} to ${esc(wa.last_service_date)}. <button class="outline small" id="show-import-dates" data-first="${esc(wa.first_service_date)}" data-last="${esc(wa.last_service_date)}">View imported dates</button></div>`;
 return html;
}
async function showOverview(){const d=await getDashboard(true);
 let html=`<div class="section-title"><h2>${esc(oiT('Operational Snapshot'))}</h2><p>Selected period · Recorded counts · Unknown is not zero</p></div>`;
 html+='<div class="kpis">'+[
 ['attendance_reports','Attendance reports','▣'],['groups','Monitored groups','♙'],['before','Changes before 15:00','↗'],['after','Changes after 15:00','↘'],['no_shows','Reported no-shows','⊘'],['shortage','Staffing shortages','!'],['near_miss','Reported near misses','◇'],['pending','Pending records','◷']
 ].map(([key,title,icon])=>dashboardKpi(d,key,title,icon)).join('')+'</div>';
 html+=pendingAttendanceNotice(d);
 html+='<div class="wide-grid section">'+section('Workforce changes, absences & shortages','<div class="chart">'+stackedExceptions(d.groups)+'</div>','Daily comparison across recorded group-dates')+section('Workforce allocation',donut(d.workforce_allocation),'Total role counts from imported attendance')+'</div>';
 html+='<div class="two-column section">'+section('Staffing shortages by group','<div class="chart">'+svgBar(d.groups,'shortage',{color:operationalColors.shortage})+'</div>','Reported totals or calculated shortfalls; review flagged records')+section('Near-miss share',donut(d.near_miss_share),'Share of reported near-miss counts, not exposure-adjusted risk')+'</div>';
 const isAdmin=state.user.role==='admin';
 html+=`<div class="section-title"><h2>${esc(oiT('Recent operational records'))}</h2></div>`+(d.rows.length?table(['Service date','Group','Before 15:00','After 15:00','Required','Present','Shortage','Status',...(isAdmin?['Manage']:[])],d.rows.slice(-12).reverse().map(x=>`<tr><td>${esc(x.service_date)}</td><td>${esc(x.group)}</td><td>${num(x.before_count)}</td><td>${num(x.after_count)}</td><td>${num(x.required)}</td><td>${num(x.actual)}</td><td>${num(x.shortage)}</td><td>${labelStatus(x.status)}</td>${isAdmin?`<td><button class="danger small record-delete" data-group-id="${x.group_id}" data-date="${esc(x.service_date)}" data-group-name="${esc(x.group)}">Delete</button></td>`:''}</tr>`)):blank('No records for selected period','Import attendance or start an Exceptions entry for a date'));
 el('page').innerHTML=html;
 document.querySelectorAll('.record-delete').forEach(button=>button.onclick=()=>openDeleteRecordDialog(button.dataset.groupId,button.dataset.date,button.dataset.groupName));
}
async function showWorkforce(){let d=await getDashboard(true);
 el('page').innerHTML='<div class="kpis">'+[
 dashboardKpi(d,'attendance_reports','Attendance reports','▣'),kpi('Groups with reports',d.gang_attendance.length,'♙','var(--metric-teal)','Selected period'),dashboardKpi(d,'near_miss','Near misses reported','◇'),dashboardKpi(d,'late','Late reports','◷')].join('')+'</div>'+pendingAttendanceNotice(d)+`<div class="two-column section">${section('Gang-wise attendance','<div class="chart">'+attendanceSVG(d.gang_attendance)+'</div>','Stacked horizontal comparison by staff category')}${section('Workforce allocation percentage',donut(d.workforce_allocation),'Based on reported T002/T003, PWT, SPL and PL totals')}</div>`+`<div class="section full-width-section">`+section('Workforce staffing shortfalls','<div class="chart">'+donut(d.shortage_by_role)+'</div>','Calculated role-level deficits only; standalone shortage totals are not allocated to roles')+'</div>';}
async function showExecutive(){let d=await getDashboard(true);
 el('page').innerHTML='<div class="kpis">'+[
 dashboardKpi(d,'before','Changes before 15:00','↗'),dashboardKpi(d,'after','Changes after 15:00','↘'),dashboardKpi(d,'no_shows','No-shows explicitly reported','⊘'),dashboardKpi(d,'shortage','Staffing shortages','!')].join('')+'</div>'+pendingAttendanceNotice(d)+`<div class="two-column section">${section('Group-wise operational exceptions','<div class="chart">'+stackedExceptions(d.groups)+'</div>','Four KPI categories are reflected separately')}${section('Daily changes and shortages','<div class="chart">'+lineChart(observedDaily(d),[{key:'before',name:oiT('Before 15:00'),color:operationalColors.before},{key:'after',name:oiT('After 15:00'),color:operationalColors.after},{key:'shortage',name:oiT('Shortages'),color:operationalColors.shortage}])+'</div>')}</div>`+`<div class="section full-width-section">`+section('Group comparison',d.groups.length?table(['Group','Before 15:00','After 15:00','No-shows','Shortages','Pending'],d.groups.map(x=>`<tr><td>${esc(x.group)}</td><td>${x.before}</td><td>${x.after}</td><td>${x.no_shows}</td><td>${x.shortage}</td><td>${x.pending}</td></tr>`)):blank('No confirmed records'),'Summary totals and source-aware pending states')+'</div>';}
async function showExceptions(){const date=el('end-date').value||today();let [items,entries,reviews]=await Promise.all([api('/exceptions?service_date='+date),api('/entries?service_date='+date),api(`/exceptions/reviews?start=${state.filters.start}&end=${date}${state.filters.group_id?'&group_id='+state.filters.group_id:''}`)]);state.entryEdit={};
 const byGroup=Object.fromEntries(items.map(x=>[x.group_id,x]));state.entryRevs=Object.fromEntries(entries.map(x=>[x.group_id,x.revision]));const title='<div class="section-title"><h2>Daily Staffing Changes</h2><p>Service date '+esc(date)+' · One operator enters both change types</p></div>';
 let html=title+'<div class="row-actions"><input placeholder="Search 40+ groups" id="exception-search"><button class="outline" id="start-entries">Start entries for this date</button><button class="primary" id="save-entries">Save changed cells</button><span class="small-text">Only edited values are submitted. Blank is unknown, not zero.</span></div>';
 html+=section('Reports requiring review',reviews.length?table(['Service date','Group','Attendance submissions','Shortage submissions','Issue','Review'],reviews.map(x=>`<tr><td>${esc(x.service_date)}</td><td>${esc(x.group)}</td><td>${x.candidate_count}</td><td>${x.shortage_candidate_count}</td><td>${esc(x.provisional?'Multiple submissions':x.reason)}</td><td><button class="outline small review-source" data-id="${x.group_id}" data-day="${esc(x.service_date)}">Review reports</button></td></tr>`)):blank('No competing submissions','No unresolved report selections or shortage conflicts in the selected period.'));
 html+='<div id="exceptions-grid">'+(items.length?makeExceptionGrid(items,byGroup,date):blank('No records for this date','There are no saved changes or attendance records. Click Start entries to begin.'))+'</div>';
 html+='<div class="two-column section">'+section('Final attendance matching','<div id="attendance-matching">Select a recorded group to inspect available attendance reports.</div>','Select final attendance if more than one record exists')+section('Recorded group details','<div id="exception-detail">Select a group from the table.</div>','Reported totals and independently calculated role deficits')+'</div>';
 el('page').innerHTML=html;
 document.querySelectorAll('.review-source').forEach(b=>b.onclick=()=>selectExceptionGroup(Number(b.dataset.id),b.dataset.day));
 el('exception-search').addEventListener('input',e=>{document.querySelectorAll('#exceptions-grid tbody tr').forEach(r=>r.hidden=!r.dataset.group.includes(e.target.value.toLowerCase()))});
 el('start-entries').onclick=()=>{state.showNewEntries=true;let all=allGroups().map(g=>byGroup[g.id]||{group_id:g.id,group:g.name,service_date:date,before_count:null,after_count:null,revision:0,status:'Not started',shortage:null});el('exceptions-grid').innerHTML=makeExceptionGrid(all,byGroup,date);wireRows(date)};
 if(!can('edit_exceptions')){document.querySelectorAll('.change-cell').forEach(c=>c.disabled=true);el('save-entries').disabled=true;el('start-entries').disabled=true;}
 el('save-entries').onclick=async()=>{let changes=Object.values(state.entryEdit);if(!changes.length){notify('No edited cells to save.','info');return;}try{let out=await api('/entries/bulk',{method:'POST',body:{records:changes}});notify(`Saved ${out.saved.length} group record(s).`);await showExceptions()}catch(e){notify(e.message,'error')}};
 wireRows(date);
}
function makeExceptionGrid(items,byGroup,date){return table(['Group','Before 15:00','After 15:00','Shortage','Source status','Reports','Inspect'],items.map(x=>`<tr data-group="${esc(x.group.toLowerCase())}" data-group-id="${x.group_id}"><td><strong>${esc(x.group)}</strong></td><td><input type="number" min="0" step="1" class="change-cell" data-field="before_count" data-id="${x.group_id}" value="${x.before_count??''}" placeholder="Not entered" aria-label="Before 15:00 changes for ${esc(x.group)}"></td><td><input type="number" min="0" step="1" class="change-cell" data-field="after_count" data-id="${x.group_id}" value="${x.after_count??''}" placeholder="Not entered" aria-label="After 15:00 changes for ${esc(x.group)}"></td><td>${num(x.shortage)}<div class="small-text">${esc(x.shortage_source||'')}</div></td><td>${labelStatus(x.status)}</td><td>${x.candidate_count??0} attendance / ${x.shortage_candidate_count??0} shortage${x.provisional?' <span class="tag warning">Review</span>':''}</td><td><button class="outline small show-detail" data-id="${x.group_id}">${x.provisional||x.shortage_conflict?'Review reports':'Details'}</button></td></tr>`));}
function wireRows(date){document.querySelectorAll('.change-cell').forEach(input=>input.addEventListener('input',()=>{let id=Number(input.dataset.id),key=input.dataset.field,rec=state.entryEdit[id]||{group_id:id,service_date:date,expected_revision:Number(state.entryRevs?.[id]||0)};
 let v=input.value.trim();rec[key]=v===''?null:Number(v);state.entryEdit[id]=rec;input.style.borderColor='#2dd4bf';}));

 document.querySelectorAll('.show-detail').forEach(b=>b.onclick=()=>selectExceptionGroup(Number(b.dataset.id),date));}
async function selectExceptionGroup(groupId,day){
 try{
 const {item,reports}=await api(`/attendance/review?group_id=${groupId}&service_date=${day}`);
 const detail=el('exception-detail'),matching=el('attendance-matching');if(!detail||!matching)return;
 detail.innerHTML=`<h3>${esc(item.group)} · ${esc(day)}</h3><p>${labelStatus(item.status)} ${esc(item.reason)}</p><div class="pill-row"><span class="tag">Reported shortage: ${num(item.reported_shortage)}</span><span class="tag">Calculated shortage: ${num(item.calculated_shortage)}</span><span class="tag">Applied shortage: ${num(item.shortage)} (${esc(item.shortage_source||'unknown')})</span></div><div class="pill-row">${(item.roles||[]).map(r=>`<span class="tag ${r.shortage?'bad':'good'}">${esc(r.role)}: ${num(r.actual)}/${r.required}, short ${r.shortage}</span>`).join('')}</div>`;
 const groupTable=(kind,title,review,active,selected,maxId)=>{
 const candidates=reports.filter(r=>r.report_kind===kind);if(!candidates.length)return '';
 return `<h4>${esc(title)} (${candidates.length})</h4>`+(review?'<p class="small-text">Choose one submission. Unselected versions remain saved but are not added to the totals.</p>':'')+candidates.map(r=>`<div class="notice"><strong>Report #${r.id}</strong> · ${esc(r.event_at.replace('T',' '))} · ${esc(r.sender)} · ${esc(r.origin)} ${selected===r.id?'<span class="tag good">Confirmed</span>':active===r.id?'<span class="tag warning">Currently used</span>':''}<div class="small-text">${kind==='attendance'?`T002/T003 ${num(r.t002_t003)} · PWT ${num(r.pwt)} · SPL ${num(r.spl)} · PL ${num(r.pl)} · `:''}Reported shortage ${num(r.reported_shortage)} · Near misses ${num(r.near_miss)} · Late ${num(r.late)} · No-shows ${num(r.no_shows)}</div>${can('confirm_attendance')&&(selected!==r.id||review)?`<button class="outline small link-attendance" data-report="${r.id}" data-kind="${kind}" data-max="${maxId}">${selected===r.id?'Reconfirm selected report':'Accept this report'}</button>`:''}</div>`).join('');};
 matching.innerHTML=`<h3>${esc(item.group)} · ${esc(day)}</h3>`+groupTable('attendance','Attendance submissions',item.attendance_review,item.active_attendance_report_id,item.selected_report_id,item.candidate_max_id)+groupTable('shortage','Standalone shortage submissions',item.shortage_review,item.active_shortage_report_id,item.selected_shortage_report_id,item.shortage_candidate_max_id)+(reports.some(r=>r.report_kind==='supplemental')?`<p class="small-text">${reports.filter(r=>r.report_kind==='supplemental').length} supplemental safety or absence reports retained separately.</p>`:'')+(!reports.length?blank('Awaiting source reports','Manual staffing changes can still be saved.'):'');
 document.querySelectorAll('.link-attendance').forEach(b=>b.onclick=async()=>{if(Object.keys(state.entryEdit||{}).length){notify('Save edited staffing changes before confirming a report.','error');return;}b.disabled=true;try{await api(`/entries/link?group_id=${groupId}&service_date=${day}`,{method:'POST',body:{report_id:Number(b.dataset.report),kind:b.dataset.kind,expected_candidate_max_id:Number(b.dataset.max),expected_revision:item.revision}});notify('Source report confirmed');await showExceptions();await selectExceptionGroup(groupId,day)}catch(e){notify(e.message,'error');b.disabled=false}});
 matching.scrollIntoView({block:'nearest'});
 }catch(e){notify(e.message,'error')}
}
async function showSafety(){
 const [d,alerts,assignees]=await Promise.all([getDashboard(true),api('/alerts'),can('manage_alerts')&&['admin','manager','operator'].includes(state.user.role)?api('/alerts/assignees'):Promise.resolve([])]);
 state.alerts=alerts;state.alertAssignees=assignees;
 const editable=can('manage_alerts')&&['admin','manager','operator'].includes(state.user.role);
 el('page').innerHTML=`<div class="kpis">${dashboardKpi(d,'near_miss','Reported near misses','◇')}${dashboardKpi(d,'late','Late reports','◷')}${kpi('Open alerts',alerts.filter(a=>a.status!=='Resolved').length,'!','var(--metric-warning)','Current open records')}${dashboardKpi(d,'attendance_reports','Attendance reports','▣')}</div>${pendingAttendanceNotice(d)}<div class="two-column section">${section('Near-miss share by group',donut(d.near_miss_share),'Share of recorded counts only')}${section('Safety reporting trend','<div class="chart">'+lineChart(observedDaily(d),[{key:'near_miss',name:oiT('Near misses'),color:operationalColors.near_miss},{key:'late',name:oiT('Late'),color:operationalColors.late}])+'</div>')}</div><div class="section-title"><h2>Operational alerts & assigned tasks</h2></div>${editable?'<div class="row-actions"><button class="primary" id="new-alert">Assign new task</button></div>':''}<div id="alerts-list">${alerts.length?table(['Task','Group','Severity','Assigned to','Status','Actions'],alerts.map(a=>{
 const isClosed=a.status==='Resolved';
 const actions=!editable?'':isClosed?(state.user.role==='admin'?`<button class="outline small reopen-alert" data-id="${a.id}">Reopen</button>`:'Closed'):`<button class="outline small edit-alert" data-id="${a.id}">Assign / Edit</button> <button class="outline small resolve-alert" data-id="${a.id}">Resolve</button>`;
 return `<tr><td><strong>${esc(a.title)}</strong><div class="small-text">${esc((a.detail||'').slice(0,160))}</div></td><td>${esc(state.groups.find(g=>g.id===a.group_id)?.name||'Not specified')}</td><td><span class="severity-pill severity-${esc(a.severity)}">${esc(a.severity)}</span></td><td>${esc(a.owner||'Unassigned')}</td><td>${labelStatus(a.status)}</td><td>${actions}</td></tr>`;
 })):blank('No saved alerts','Administrators and operators can create and assign operational tasks.')}</div>`;
 el('new-alert')?.addEventListener('click',()=>openAlertDialog());
 document.querySelectorAll('.edit-alert').forEach(b=>b.onclick=()=>openAlertDialog(state.alerts.find(a=>a.id===Number(b.dataset.id))));
 document.querySelectorAll('.resolve-alert').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Resolve task', 'Mark this task resolved? Only an administrator can reopen it.'))return;try{await api('/alerts/'+b.dataset.id,{method:'PATCH',body:{status:'Resolved'}});await showSafety();notify('Task marked resolved.')}catch(e){notify(e.message,'error')}});
 document.querySelectorAll('.reopen-alert').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Reopen task', 'Reopen this resolved task?'))return;try{await api('/alerts/'+b.dataset.id,{method:'PATCH',body:{status:'Open'}});await showSafety();notify('Task reopened by administrator.')}catch(e){notify(e.message,'error')}});
}
function fillAlertGroupOptions(selectedId){
 const options=el('alert-group-options');if(!options)return;
 const q=el('alert-group-filter').value.trim().toLowerCase();
 const groups=allGroups().filter(g=>g.name.toLowerCase().includes(q));
 let rows=[{id:'',name:'No group / general task'},...groups];
 // Keep an archived group visible when editing an old task.
 if(selectedId&& !rows.some(g=>String(g.id)===String(selectedId))){const old=state.groups.find(g=>String(g.id)===String(selectedId));if(old)rows.push(old);}
 options.innerHTML=rows.map(g=>`<label class="radio-card"><input type="radio" name="alert-group" value="${esc(g.id)}" ${String(g.id)===String(selectedId||'')?'checked':''}><span>${esc(g.name)}</span></label>`).join('');
}
function updateOwnerSuggestions(){
 const container=el('alert-owner-options');if(!container)return;
 const q=el('alert-owner').value.trim().toLowerCase();
 const rows=(state.alertAssignees||[]).filter(x=>x.username.toLowerCase().includes(q)).slice(0,12);
 container.innerHTML=`<button type="button" class="app-option" data-owner="">Unassigned</button>`+rows.map(x=>`<button type="button" class="app-option" data-owner="${esc(x.username)}">${esc(x.username)}</button>`).join('');
 container.querySelectorAll('[data-owner]').forEach(btn=>btn.onclick=()=>{el('alert-owner').value=btn.dataset.owner;container.hidden=true});
 container.hidden=!rows.length&&!q;
}
function openAlertDialog(alert=null){
 const editing=!!alert;el('alert-dialog-form').dataset.alertId=editing?String(alert.id):'';
 el('alert-dialog-title').textContent=editing?'Assign / edit task':'Assign an operational task';
 el('alert-dialog-help').textContent=editing?'Update the task severity and assigned person.':'Create a task with a chosen severity and responsible person.';
 el('alert-title').value=alert?.title||'';el('alert-detail').value=alert?.detail||'';
 el('alert-title').readOnly=editing;el('alert-detail').readOnly=editing;
 el('alert-owner').value=alert?.owner||'';
 const severity=el('alert-dialog-form').querySelector(`input[name="alert-severity"][value="${alert?.severity||'medium'}"]`);if(severity)severity.checked=true;
 el('alert-group-filter').value='';fillAlertGroupOptions(alert?.group_id||'');
 el('alert-groups-wrap').hidden=editing;
 el('alert-status-wrap').hidden=!editing;
 const status=el('alert-dialog-form').querySelector(`input[name="alert-status"][value="${alert?.status||'Open'}"]`);if(status)status.checked=true;
 el('alert-owner-options').hidden=true;
 el('alert-dialog-submit').textContent=editing?'Save assignment / severity':'Create task';
 el('alert-dialog').showModal();
}
function openDeleteRecordDialog(groupId,day,groupName){
 const form=el('delete-record-form');form.dataset.groupId=groupId;form.dataset.date=day;
 el('delete-record-description').textContent=`You are deleting operational records for ${groupName} on ${day}.`;
 el('delete-record-confirmation').value='';el('delete-record-dialog').showModal();
}
// Hide an invalidated snapshot only when a newer valid report covers its exact scope.
function currentReportLibrary(records){
 const replacements=new Set();
 return records.filter(r=>{
  const scope=JSON.stringify([r.start,r.end,r.format,r.group_id??null]);
  if(!r.invalidated){replacements.add(scope);return true;}
  return !replacements.has(scope);
 });
}
async function showReports(){let records=currentReportLibrary(await api('/reports'));el('page').innerHTML=`<div class="panel"><h3>Generate Executive Report</h3><p class="subtitle">Detailed executive summary, operational trends, workforce and safety charts, group comparisons and data-quality findings. CSV remains an exception register.</p><div class="form-grid three"><label>Start ${dateInput('report-start',state.filters.start)}</label><label>End ${dateInput('report-end',state.filters.end)}</label><label>Format<select id="report-format"><option value="pdf">PDF executive report</option><option value="html">Offline HTML report</option><option value="csv">CSV exception register</option></select></label></div><div class="card-actions"><button class="primary" id="generate-report">Generate report</button></div></div><div class="section-title"><h2>Reporting library</h2><button class="outline small" id="refresh-reports">Refresh library</button></div><div id="report-library">${records.length?table(['Report','Period','Generated','Status / Open'],records.map(r=>`<tr><td>${esc(r.filename)}</td><td>${r.start} - ${r.end}</td><td>${esc(r.generated_at.slice(0,16))}</td><td>${r.invalidated?(can('generate_reports')?`<button type="button" class="outline small" data-regenerate-report="${r.id}">Regenerate</button>`:'<span class="tag warning">Regeneration required</span>'):`<a href="/api/reports/${r.id}/download" target="_blank" rel="noopener">Download</a>`}</td></tr>`)):blank('No generated reports','Generate a PDF, HTML or CSV to populate this library')}</div>`;
 if(!can('generate_reports'))el('generate-report').disabled=true;
 if(!can('download_reports'))document.querySelectorAll('#report-library a').forEach(a=>a.replaceWith(document.createTextNode('Restricted')));
 el('generate-report').onclick=async()=>{try{const r=await api('/reports/generate',{method:'POST',body:{format:el('report-format').value,start:el('report-start').value,end:el('report-end').value,group_id:state.filters.group_id?Number(state.filters.group_id):null}});notify('Report generated: '+r.filename);await showReports()}catch(e){notify(e.message,'error')}};
 document.querySelectorAll('#report-library [data-regenerate-report]').forEach(button=>{button.onclick=async()=>{
  const original=records.find(r=>String(r.id)===button.dataset.regenerateReport);
  if(!original||!original.invalidated||!can('generate_reports'))return;
  button.disabled=true;
  try{const r=await api('/reports/generate',{method:'POST',body:{format:original.format,start:original.start,end:original.end,group_id:original.group_id??null}});notify('Report regenerated: '+r.filename);await showReports();}
  catch(e){notify(e.message,'error');button.disabled=false;}
 };});
 el('refresh-reports').onclick=()=>showReports();}

function monitorPill(m){const status=m.online?m.status:'offline';let label=status.replaceAll('_',' ');return `<span class="tag ${status==='connected'?'good':status==='awaiting_qr'?'warning':'bad'}">${esc(label)}</span>`}
function monitorSummary(m){
 const seen=m.last_seen?new Date(m.last_seen+'Z').toLocaleString():'Never';
 const last=m.last_report_at?new Date(m.last_report_at+'Z').toLocaleString():'No imports yet';
 return `<div class="kpis monitor-kpis">${kpi('Collector connection',m.online?'Online':'Offline','◉',m.online?'#2dd4bf':'#fb7185')}${kpi('Current status',m.status.replaceAll('_',' '),'◈','#38bdf8')}${kpi('WhatsApp imports',m.reports_imported,'▣','#2dd4bf')}${kpi('Identical re-scans ignored',m.duplicates_seen,'↻','#a78bfa')}</div>
 <div class="two-column section">${section('Collector status',`<div class="monitor-status-row"><strong>${monitorPill(m)}</strong><span>${esc(m.note||'No collector activity')}</span></div>
  <dl class="monitor-details"><dt>Paired</dt><dd>${m.paired?'Yes':'No'}</dd><dt>Desired state</dt><dd>${m.desired_running?'Monitoring requested':'Stopped'}</dd><dt>Last contact</dt><dd>${esc(seen)}</dd><dt>Last attendance import</dt><dd>${esc(last)}</dd><dt>Last scanned group</dt><dd>${esc(m.current_group||'None')}</dd></dl>`,'Status is reported by the trusted companion, not inferred from the website')}
 ${section('WhatsApp authentication',m.qr_available&&state.user.role==='admin'?`<div class="qr-panel"><img id="monitor-qr" src="/api/monitor/qr?nonce=${Date.now()}" alt="WhatsApp Web live pairing QR code" width="264" height="264"><p>On your phone: WhatsApp → Linked Devices → Link a Device.</p></div>`:
 blank(m.status==='connected'&&m.online?'Already authenticated':'No authentication QR available',m.status==='awaiting_qr'?'The companion is waiting for a valid WhatsApp login QR. Refresh the page shortly.':'A QR appears here when the running companion needs first-time authentication.'),'The QR is protected and visible only to administrators')}
 </div>`;
}
async function showMonitor(){
 const m=await api('/monitor/status'); const admin=state.user.role==='admin'; const canControl=can('control_monitor');
 const buttons=canControl?`<div class="row-actions monitor-controls"><button class="primary" id="monitor-start" ${!m.paired||m.desired_running?'disabled':''}>▶ Start monitoring</button><button class="outline" id="monitor-stop" ${!m.desired_running?'disabled':''}>■ Stop monitoring</button>${admin?`<button class="outline" id="monitor-pair">${m.paired?'Rotate pairing key':'Pair collector computer'}</button><button class="outline danger" id="monitor-revoke" ${!m.paired?'disabled':''}>Revoke device</button>`:''}<button class="outline" id="monitor-refresh">Refresh</button></div>`:'<p class="small-text">Only an administrator can control monitoring or view the WhatsApp pairing QR.</p><button class="outline" id="monitor-refresh">Refresh</button>';
 const events=admin?await api('/monitor/events'):[];
 const reports=await api('/attendance?limit=50&origin=whatsapp_bridge');
 const diag=await api(`/monitor/diagnostics?start=${state.filters.start}&end=${state.filters.end}`);
 el('page').innerHTML=`<div class="panel monitor-intro"><div><h3>Live operational monitoring</h3><p class="subtitle">The web app controls an opt-in WhatsApp Web companion on an authorised computer. It shares the dashboard database, but Connected only confirms an authenticated browser - not successful message imports.</p><p class="small-text">If there are no records: check the latest scan summary below, confirm the exact group names, and ensure the report service date is inside the dashboard's date filter. Only one configured group is inspected per scan cycle.</p></div><span>${monitorPill(m)}</span></div>
 ${buttons}${monitorSummary(m)}
 ${m.online&&m.desired_running&&String(m.note||'').includes('Configured group not verified')?`<div class="notice"><strong>Chat verification required.</strong> The collector is logged into WhatsApp but has not verified the configured chat. Check the exact WhatsApp title in Settings. Check that the Groups filter is available in the visible WhatsApp window. Only exact configured group titles are opened; private chats and unverified groups are skipped.</div>`:''}
 <div class="section">${section('Monitoring insights',`<div class="monitor-diagnostic"><div><strong>Database imports</strong><p>${diag.imported_total} total - ${diag.imported_in_range} inside selected dates - ${diag.imported_outside_range} outside dates</p></div><div><strong>Active WhatsApp groups</strong><p>${diag.active_groups}</p></div><div><strong>Last imported service date</strong><p>${esc(diag.last_imported_service_date||'No imports yet')}</p></div><div><strong>Backend release</strong><p>${esc(diag.build)}</p></div></div>${diag.recommendations.length?`<ul class="monitor-guidance">${diag.recommendations.map(r=>`<li>${esc(r)}</li>`).join('')}</ul>`:'<p class="subtitle">No obvious configuration or date-filter issue detected. Review the collector scan note above.</p>'}<p class="small-text">These are database and connection checks, not a guarantee that WhatsApp is being scanned. No message contents or passwords are shown.</p>`, 'Import coverage, service health and recommended actions')}</div>
 <div class="section">
 ${section('Recently imported operational reports',reports.length?table(['Received','Group','T002/T003','PWT','SPL','PL','Near Miss','Late','No-shows'],reports.slice(0,20).map(r=>`<tr><td>${esc(r.event_at.slice(0,16))}</td><td>${esc(state.groups.find(g=>g.id===r.group_id)?.name||r.group_id)}</td><td>${num(r.t002_t003)}</td><td>${num(r.pwt)}</td><td>${num(r.spl)}</td><td>${num(r.pl)}</td><td>${num(r.near_miss)}</td><td>${num(r.late)}</td><td>${num(r.no_shows)}</td></tr>`)):blank('No WhatsApp records yet','Start the paired collector to import recognised operational messages'),'Only records accepted by the ingestion API appear here. Connected browser status does not guarantee message imports. Check the current group, chat scan results, date range and configured group names.')}
 </div>${admin?`<div class="section">${section('Connection events',events.length?table(['Recorded (UTC)','Event','Notes'],events.map(e=>`<tr><td>${esc(e.at.slice(0,19))}</td><td>${esc(e.kind)}</td><td>${esc(e.detail)}</td></tr>`)):blank('No connection events'),'Connection metadata only; message content is not written to connection logs')}</div>`:''}`;
 await refreshMonitorBadge();
 el('monitor-refresh').onclick=()=>showMonitor();
 el('monitor-start')?.addEventListener('click',async()=>{try{await api('/monitor/command',{method:'POST',body:{running:true}});notify('Monitoring requested. The companion will start the browser on its next check.');await showMonitor()}catch(e){notify(e.message,'error')}});
 el('monitor-stop')?.addEventListener('click',async()=>{try{await api('/monitor/command',{method:'POST',body:{running:false}});notify('Stop requested. The companion will close its browser.');await showMonitor()}catch(e){notify(e.message,'error')}});
 el('monitor-pair')?.addEventListener('click',async()=>{if(m.paired&&!await confirmInside('Rotate collector pairing key', 'The old collector will be disconnected until it receives the new key.'))return;try{const result=await api('/monitor/pair',{method:'POST'});showAccountSecret('One-time collector pairing key',`OI_WEB_URL=${window.location.origin}\nOI_BRIDGE_TOKEN=${result.token}\n\nSave these as private environment variables on the trusted collector computer. Do not add them to GitHub. Rotating the key revokes the previous one.`);await showMonitor()}catch(e){notify(e.message,'error')}});
 el('monitor-revoke')?.addEventListener('click',async()=>{if(!await confirmInside('Revoke collector access', 'Stop monitoring and disconnect the connected companion?'))return;try{await api('/monitor/revoke',{method:'POST'});notify('Device access revoked');await showMonitor()}catch(e){notify(e.message,'error')}});
}
async function refreshMonitorBadge(){if(!state.user)return;try{const m=await api('/monitor/status');
 const previous=state.lastMonitorImports;
 state.lastMonitorImports=m.reports_imported;
 if(previous!==null&&m.reports_imported!==previous&&['overview','workforce','executive','safety','system'].includes(state.page)&&document.visibilityState==='visible'){
  await render(state.page);
 }
 const label=el('monitor-sidebar-status');if(label)label.textContent=m.online?(m.status==='connected'?'Monitoring connected':m.status.replaceAll('_',' ')):(m.paired?'Collector offline':'Collector not paired');const dot=el('monitor-dot');if(dot){dot.classList.toggle('monitor-connected',m.online&&m.status==='connected');dot.classList.toggle('monitor-idle',!m.online||m.status!=='connected')} }catch{}}
async function showSystem(){
 const a=await api('/health'),d=await getDashboard();
 let html=`<div class="kpis">${kpi('API','Online','◉','#2dd4bf')}${kpi('Groups',d.totals.groups,'♙','#38bdf8')}${kpi('Pending records',d.totals.pending,'◷','#fbbf24')}${kpi('Reports',d.totals.attendance_reports,'▣','#a78bfa')}</div>`;
 html+=`<div class="section">${section('Live system status',`<p>Backend: ${esc(a.status)} · Edition: ${esc(a.edition)} · Release: ${esc(a.release_preview||'Unknown')}</p>`,'Current running application')}</div>`;
 if(state.user.role==='admin'){
  const [diag,releases]=await Promise.all([api('/platform/diagnostics'),api('/platform/releases')]);
  html+=`<div class="section">${section('Platform diagnostics',`<div class="platform-grid">${[['Database',diag.database+' ('+diag.database_type+')'],['Database response',Number.isFinite(diag.database_latency_ms)?diag.database_latency_ms+' ms':'Unavailable'],['API',diag.api],['Storage',diag.storage],['Backups',diag.backup],['Multi-company isolation',diag.multi_tenant_enabled?'Enabled':'Not activated'],['Edition','1st InRail']].map(([name,value])=>`<div class="platform-status"><strong>${esc(name)}</strong><span>${esc(value)}</span></div>`).join('')}</div><div class="notice">${diag.warnings.map(x=>`<p>${esc(x)}</p>`).join('')}</div><div class="card-actions"><button class="outline" id="platform-local-backup" ${diag.database_type!=='sqlite'?'disabled':''}>Create verified local SQLite backup</button></div><p class="small-text">Cloud backups must be configured and restore-tested at the hosting provider. This button never overwrites the live database.</p>`,'Administrator diagnostics and release validation')}</div>`;
  const maintenance=await api('/pilot/maintenance');
  html+=`<div class="section">${section('Backup & recovery',`<p>${maintenance.automatic?'Verified automatic SQLite snapshots every '+maintenance.interval_hours+' hours while the application runs. Automatic snapshots retained for '+maintenance.retention_days+' days.':'PostgreSQL: configure and test provider-managed backups.'}</p><p class="small-text">Local snapshots are not encrypted by the application. Keep an encrypted off-device copy. Restore offline through the administrator One Click launcher.</p>${maintenance.backups.length?table(['Snapshot','Created (UTC)','Size'],maintenance.backups.map(b=>`<tr><td>${esc(b.name)}</td><td>${esc(b.at.slice(0,19))}</td><td>${Math.round(b.bytes/1024)} KB</td></tr>`)):blank('No pilot snapshots yet','The first automatic backup runs after startup.')}<div class="card-actions"><button id="pilot-backup" class="outline" ${maintenance.automatic?'':'disabled'}>Create verified snapshot</button></div><p class="small-text">${esc(maintenance.logs)}</p>`,'Database recovery and retention')}</div>`;
  html+=`<div class="section">${section('Reporting coverage',`<label>Service date ${dateInput('pilot-day',state.filters.end)}</label><div class="card-actions"><button id="pilot-coverage" class="outline">Check coverage</button></div><div id="pilot-coverage-results"></div>`,'Active groups with or without attendance on the selected date. No working-day assumptions.')}</div>`;
  html+=`<div class="section">${section('Data reconciliation',`<p>Compare source records, selected submissions, dashboard totals and CSV values for the active reporting filters.</p><div class="card-actions"><button class="outline" id="pilot-reconcile">Run reconciliation checks</button></div><div id="pilot-reconcile-results"></div>`,'Read-only checks; no source records are modified.')}</div>`;
  html+=`<div class="section">${section('Release history',table(['Version','Description','Recorded in database'],releases.map(r=>`<tr><td>${esc(r.version)}</td><td>${esc(r.description)}</td><td>${esc(r.at.slice(0,16))}</td></tr>`)),'RailOps release history; older entries are backfilled when this version starts. Recorded is the database registration date, not the original release date.')}</div>`;
 }
 el('page').innerHTML=html;
 el('pilot-backup')?.addEventListener('click',async()=>{try{let r=await api('/pilot/backup',{method:'POST'});await showSystem();notify('Verified snapshot created: '+r.filename)}catch(e){notify(e.message,'error')}});
 el('pilot-coverage')?.addEventListener('click',async()=>{try{let r=await api('/pilot/coverage?'+new URLSearchParams({day:el('pilot-day').value}));el('pilot-coverage-results').innerHTML=`<p><strong>${r.received}/${r.total}</strong> active groups have attendance.</p><p class="small-text">${esc(r.note)}</p>${table(['Group','Submissions','Coverage'],r.groups.map(g=>`<tr><td>${esc(g.group)}</td><td>${g.submissions}</td><td>${g.submissions?'Received':'No attendance recorded'}</td></tr>`))}`}catch(e){notify(e.message,'error')}});
 el('pilot-reconcile')?.addEventListener('click',async()=>{try{let q=new URLSearchParams({start:state.filters.start,end:state.filters.end});if(state.filters.group_id)q.set('group_id',state.filters.group_id);let r=await api('/pilot/reconcile?'+q);el('pilot-reconcile-results').innerHTML=`<p><strong>${r.checks.filter(c=>c.passed).length}/${r.checks.length}</strong> checks passed. Provisional: ${r.provisional}; conflicts: ${r.conflicts}.</p>${table(['Check','Result'],r.checks.map(c=>`<tr><td>${esc(c.name)}</td><td><span class="tag ${c.passed?'':'warning'}">${c.passed?'Passed':'Review'}</span></td></tr>`))}<p class="small-text">${esc(r.note)}</p>`}catch(e){notify(e.message,'error')}});
 el('platform-local-backup')?.addEventListener('click',async()=>{
  if(!await confirmInside('Create local backup','Create a new SQLite snapshot without overwriting your database? For cloud deployments, use verified provider backups instead.'))return;
  try{const result=await api('/platform/backups/local',{method:'POST'});notify('Backup verified: '+result.filename)}catch(e){notify(e.message,'error')}
 });
}
function accountManagement(users){
 const active=users.filter(u=>u.enabled).length;
 const admins=users.filter(u=>u.enabled&&u.role==='admin').length;
 const mine=state.user.id;
 const roles=['admin','manager','operator','viewer'];
 const rows=users.map(u=>{
   const self=u.id===mine;
   const roleSelect=`<select class="account-role" aria-label="Role for ${esc(u.username)}" data-user-id="${u.id}" data-previous="${esc(u.role)}" ${self?'disabled title="You cannot change your own role"':''}>${roles.map(r=>`<option value="${r}" ${u.role===r?'selected':''}>${r.charAt(0).toUpperCase()+r.slice(1)}</option>`).join('')}</select>`;
   const toggleText=u.enabled?'Deactivate':'Activate';
   return `<tr class="account-row" data-search="${esc((u.username+' '+u.role+' '+(u.enabled?'active':'inactive')).toLowerCase())}"><td><strong>${esc(u.username)}</strong>${self?'<small class="small-text account-you">Your account</small>':''}</td><td>${roleSelect}</td><td>${u.enabled?'<span class="tag good">Active</span>':'<span class="tag bad">Inactive</span>'}</td><td><div class="account-actions"><button class="outline small account-toggle ${u.enabled?'danger':''}" data-user-id="${u.id}" data-enabled="${u.enabled}" ${self?'disabled title="You cannot deactivate yourself"':''}>${toggleText}</button><button class="outline small account-reset" data-user-id="${u.id}" ${self?'disabled title="Use your own password recovery process"':''}>Reset password</button>${u.role==='admin'?'':`<button class="outline small account-permissions" data-user-id="${u.id}">Permissions</button>`}</div></td></tr>`;
 });
 return `<div class="account-summary"><div><strong>${users.length}</strong><small>Total accounts</small></div><div><strong>${active}</strong><small>Active</small></div><div><strong>${users.length-active}</strong><small>Inactive</small></div><div><strong>${admins}</strong><small>Active admins</small></div></div>
  <div class="account-toolbar"><label for="user-search">Search accounts</label><input id="user-search" type="search" placeholder="Filter by username, role or status" autocomplete="off"></div>
  ${table(['Username','Access role','Status','Management actions'],rows)}
  <div id="permissions-editor"></div>
  <p class="small-text">Deactivation blocks sign-in and revokes existing sessions. Role changes also require another sign-in. Historical records and audit attribution are retained.</p>
  <details class="account-create" id="account-create"><summary>Create a new account</summary>
   <form id="create-user-form"><div class="form-grid three">
    <label>Username<input id="new-user-name" minlength="3" maxlength="80" required autocomplete="off" placeholder="e.g. operator_01"></label>
    <label>Initial password<input id="new-user-password" type="password" minlength="12" maxlength="256" required autocomplete="new-password" placeholder="At least 12 characters"></label>
    <label>Role<select id="new-user-role"><option value="operator">Operator</option><option value="manager">Manager</option><option value="viewer">Viewer</option><option value="admin">Administrator</option></select></label>
   </div><div id="new-permissions-preview" class="permissions-note small-text">New accounts receive their role's default permissions. An admin can adjust them using Permissions after creation.</div><div class="card-actions"><button class="primary" type="submit">Create account</button></div></form>
  </details>`;
}
function permissionCategory(key){
 if(key.includes('employee_hub')||key.includes('employee_documents'))return 'Employee Hub & confidential HR';
 if(key.includes('certifications'))return 'Certifications & competency';
 if(key==='use_ai_assistant')return 'AI assistant';
 if(key.includes('ppe'))return 'PPE management';
 if(key.includes('roster')||key.includes('workers')||key.includes('shift'))return 'Shifts & workforce';
 if(key.includes('monitor'))return 'WhatsApp monitor';
 if(key.includes('report'))return 'Reporting';
 if(key.includes('attendance')||key.includes('exceptions'))return 'Attendance & exceptions';
 if(key.includes('groups')||key.includes('plans')||key.includes('settings'))return 'Configuration';
 if(key.includes('audit'))return 'Audit & governance';
 return 'Dashboards & safety';
}
function renderPermissionsEditor(user, refresh=showSettings){
 const catalog=state.permissionsCatalog;if(!catalog)return;
 const target=el('permissions-editor');if(!target)return;
 const groups={};for(const [key,label] of Object.entries(catalog.labels)){
  
  const group=permissionCategory(key);(groups[group]??=[]).push({key,label});
 }
 target.innerHTML=`<div class="panel permissions-card"><div class="permission-heading"><div><h3>Permissions for ${esc(user.username)}</h3><p class="subtitle">Role: ${esc(user.role)}. Tick permitted actions; dependent view permissions must also be selected. Changes require another sign-in.</p></div><button class="outline small" id="close-permissions">Close</button></div>
  <div class="permission-grid">${Object.entries(groups).map(([category,items])=>`<fieldset class="permission-group"><legend>${esc(category)}</legend>${items.map(({key,label})=>`<label class="permission-option"><input type="checkbox" class="permission-check" value="${esc(key)}" ${user.permissions.includes(key)?'checked':''}><span>${esc(label)}</span></label>`).join('')}</fieldset>`).join('')}</div>
  <div class="card-actions"><button class="primary" id="save-permissions">Save selected permissions</button><button class="outline" id="reset-permissions">Restore ${esc(user.role)} defaults</button></div></div>`;
 el('close-permissions').onclick=()=>target.innerHTML='';
 el('save-permissions').onclick=async()=>{
  const selected=[...target.querySelectorAll('.permission-check:checked')].map(el=>el.value);
  if(!await confirmInside('Save user permissions', `Save ${selected.length} capabilities for ${user.username}? Their current sessions will end.`))return;
  try{await api(`/users/${user.id}/permissions`,{method:'PATCH',body:{permissions:selected}});await refresh();notify(`Permissions updated for ${user.username}`)}catch(error){notify(error.message,'error')}
 };
 el('reset-permissions').onclick=async()=>{
  if(!await confirmInside('Restore role permissions', `Reset ${user.username} to ${user.role} defaults?`))return;
  try{await api(`/users/${user.id}/permissions`,{method:'PATCH',body:{permissions:null}});await refresh();notify(`Role defaults restored for ${user.username}`)}catch(error){notify(error.message,'error')}
 };
 target.scrollIntoView({behavior:'smooth',block:'nearest'});
}
function showAccountSecret(title,body){
 el('account-dialog-title').textContent=title;
 el('account-dialog-body').textContent=body;
 el('account-secret-dialog').showModal();
}
function wireAccountManagement(users, refresh=showSettings){
 document.querySelectorAll('.account-permissions').forEach(button=>button.addEventListener('click',()=>{const account=users.find(u=>u.id===Number(button.dataset.userId));if(account)renderPermissionsEditor(account,refresh)}));
 el('user-search')?.addEventListener('input',event=>{
   const term=event.target.value.trim().toLowerCase();
   document.querySelectorAll('.account-row').forEach(row=>row.hidden=!row.dataset.search.includes(term));
 });
 document.querySelectorAll('.account-toggle').forEach(button=>button.addEventListener('click',async()=>{
   const target=users.find(u=>u.id===Number(button.dataset.userId));if(!target)return;
   const enable=!target.enabled;
   if(!await confirmInside('Change account status', `${enable?'Reactivate':'Deactivate'} ${target.username}? ${enable?'The account will be able to sign in again.':'Existing login sessions will be revoked immediately; historical records stay in place.'}`))return;
   try{await api(`/users/${target.id}/enabled?enabled=${enable}`,{method:'PATCH'});await refresh();notify(`Account ${target.username} ${enable?'activated':'deactivated'}`)}catch(error){notify(error.message,'error')}
 }));
 document.querySelectorAll('.account-role').forEach(select=>select.addEventListener('change',async()=>{
   const target=users.find(u=>u.id===Number(select.dataset.userId));if(!target)return;
   const role=select.value;
   if(!await confirmInside('Change user role', `Change ${target.username} from ${target.role} to ${role}? Any current session for this account will end.`)){select.value=target.role;return;}
   try{await api(`/users/${target.id}/role`,{method:'PATCH',body:{role}});await refresh();notify(`Role updated for ${target.username}`)}catch(error){select.value=target.role;notify(error.message,'error')}
 }));
 document.querySelectorAll('.account-reset').forEach(button=>button.addEventListener('click',async()=>{
   const target=users.find(u=>u.id===Number(button.dataset.userId));if(!target)return;
   if(!await confirmInside('Reset account password', `Generate a new temporary password for ${target.username}? Existing sessions will be revoked immediately.`))return;
   try{
      const result=await api(`/users/${target.id}/reset-password`,{method:'POST'});
      showAccountSecret('New account credentials',`Username: ${result.username}\nTemporary password: ${result.temporary_password}\nOne-time recovery code: ${result.recovery_code}\n\nShare these securely with the authorised account holder. They will not be shown again.`);
      await refresh();notify(`Password reset for ${target.username}`);
   }catch(error){notify(error.message,'error')}
 }));
 el('create-user-form')?.addEventListener('submit',async(event)=>{
   event.preventDefault();
   const username=el('new-user-name').value.trim();const password=el('new-user-password').value;
   const role=el('new-user-role').value;
   try{
     const result=await api('/users',{method:'POST',body:{username,password,role}});
     showAccountSecret('New user created',`Username: ${result.user.username}\nInitial password: ${password}\nOne-time recovery code: ${result.recovery_code}\n\nShare these securely with the authorised account holder. The recovery code will not be shown again.`);
     await refresh();notify(`User ${result.user.username} created`);
   }catch(error){notify(error.message,'error')}
 });
}

async function wireAuditHistory(){
 const actor=el('audit-user');if(!actor)return;
 const users=state.accountUsers||[];
 actor.innerHTML='<option value="">All actors</option>'+users.map(u=>`<option value="${u.id}">${esc(u.username)}</option>`).join('');
 el('audit-live-note')?.remove();
 const note=document.createElement('span');note.id='audit-live-note';note.className='small-text';el('audit-search').parentElement.appendChild(note);
 let offset=0;
 const qs=()=>{
  const data=new URLSearchParams();
  if(actor.value)data.set('actor_id',actor.value);
  if(el('audit-action').value.trim())data.set('action',el('audit-action').value.trim().toUpperCase());
  if(el('audit-from').value)data.set('start',el('audit-from').value);
  if(el('audit-to').value)data.set('end',el('audit-to').value);
  return data;
 };
 async function load(reset=true){
  if(reset)offset=0;
  const params=qs();params.set('offset',String(offset));params.set('limit','50');
  const result=await api('/audit/query?'+params.toString());
  const rows=result.events.map(a=>{
   return `<tr><td>${esc(a.at.replace('T',' ').slice(0,19))}</td><td>${esc(a.actor)}</td><td>${esc(a.action)}</td><td>${esc(a.object_type||'—')} ${a.object_id??''}</td><td>${esc(a.details||'')}</td></tr>`;
  });
  const parent=el('audit-results');
  if(reset)parent.innerHTML=result.total?table(['UTC date/time','Actor','Action','Entity','Details'],rows):blank('No audit entries','Try another date range or action.');
  else {const tbody=parent.querySelector('tbody');if(tbody)tbody.insertAdjacentHTML('beforeend',rows.join(''));}
  offset+=result.events.length;
  el('audit-more').hidden=offset>=result.total;
  note.textContent=`${Math.min(offset,result.total)} of ${result.total} events`;
 }
 el('audit-search').onclick=()=>load().catch(e=>notify(e.message,'error'));
 el('audit-more').onclick=()=>load(false).catch(e=>notify(e.message,'error'));
 el('audit-export').onclick=()=>{const path='/api/audit/export?'+qs().toString();window.open(path,'_blank','noopener')};
 await load();
}
function staffingPlanHistory(plans){
 if(!plans.length)return blank('No saved staffing plans','Choose a group and an effective date, enter the planned roles, and save a plan.');
 const names=Object.fromEntries(state.groups.map(g=>[g.id,g.name]));
 return table(['Group','Effective from','T002/T003','PWT','SPL','PL','Total','Open'],plans.map(p=>`<tr><td>${esc(names[p.group_id]||'Archived group '+p.group_id)}</td><td>${esc(p.effective_from)}</td><td>${p.t002_t003}</td><td>${p.pwt}</td><td>${p.spl}</td><td>${p.pl}</td><td>${p.t002_t003+p.pwt+p.spl+p.pl}</td><td><button class="outline small plan-open" data-plan-id="${p.id}" ${state.groups.find(g=>g.id===p.group_id)?.active?'':'disabled title="Restore this group to edit its plan"'}>View / Edit</button></td></tr>`));
}
function loadStaffingPlanFromSelection(){
 const group=Number(el('plan-group')?.value||0),day=el('plan-date')?.value;
 if(!group||!day)return;
 const options=state.plans.filter(p=>p.group_id===group&&p.effective_from<=day);
 const plan=options[0]||null;
 for(const field of ['t002_t003','pwt','spl','pl'])el('plan-'+field).value=plan?plan[field]:0;
 const status=el('plan-effective-status');
 if(status){
  const exact=plan&&plan.effective_from===day;
  status.textContent=plan?(exact?`Saved staffing plan for ${day} loaded. Edit and save to update it.`:`Showing plan effective from ${plan.effective_from}. Saving creates or updates a plan with your selected date ${day}.`):'No plan is effective on this date. Enter the staffing requirements and save.';
 }
}
async function showSettings(){const groupsEditor=can('manage_groups'),plansEditor=can('manage_plans');let plans=await api('/plans');state.plans=plans;
 let html=section('Personal language',`<p>${esc(oiT('Your language is saved to your account.'))}</p><button class="outline" id="oi-settings-language">${esc(oiT('Language'))}: ${esc(oiLanguages[oiLocale])}</button>`)+ '<div class="two-column section">'+section('WhatsApp / operational groups',`<div id="settings-groups">${table(['Group','WhatsApp chat title (exact)','Status','Actions'],state.groups.map(g=>`<tr><td>${esc(g.name)}</td><td>${groupsEditor?`<div class="chat-title-editor"><input class="wa-chat-title" data-group-id="${g.id}" maxlength="160" aria-label="WhatsApp chat title for ${esc(g.name)}" value="${esc(g.whatsapp_title||g.name)}"><button class="outline small wa-title-save" data-group-id="${g.id}">Save title</button></div>`:esc(g.whatsapp_title||g.name)}</td><td>${labelStatus(g.active?'Active':'Archived')}</td><td>${groupsEditor?`<div class="group-actions"><button class="outline small group-toggle" data-group-id="${g.id}" data-active="${g.active}">${g.active?'Archive':'Restore'}</button><button class="outline small group-delete" data-group-id="${g.id}">Delete</button></div>`:'Admin only'}</td></tr>`))}</div>${groupsEditor?'<div class="card-actions"><button class="outline" id="add-group">Add group</button></div>':''}<p class="small-text">Use the exact WhatsApp chat title as displayed in WhatsApp Web (including punctuation and emojis), even if your operational group is named differently. Save title without renaming the group or losing records. Archiving preserves history; deletion requires an unused group.</p>`,'This registry drives both staffing plans and Exceptions entry')+section('Effective-dated staffing plans',`<div class="form-grid two"><label>Group ${groupSelect('plan-group',false)}</label><label>Effective from ${dateInput('plan-date')}</label>${['t002_t003','pwt','spl','pl'].map(k=>`<label>${({t002_t003:'T002/T003',pwt:'PWT',spl:'SPL',pl:'PL'})[k]}<input type="number" id="plan-${k}" min="0" value="0"></label>`).join('')}</div><p id="plan-effective-status" class="small-text" aria-live="polite"></p>${plansEditor?'<div class="card-actions"><button class="primary" id="save-plan">Save staffing plan</button></div>':''}<p class="small-text">Plans are effective from their saved date until superseded. Historical versions remain available below.</p>`,'Planned headcount per group and role')+'</div>';
 html+='<div class="section">'+section('Saved staffing plans',`<div id="saved-plan-history">${staffingPlanHistory(plans)}</div>`,'Persistent history by group and effective date. Use View / Edit to load a saved plan back into the form.')+'</div>';
 html+='<div class="section two-column">'+section('Appearance',`<div class="form-grid two"><label for="theme-style-select">Theme style<select id="theme-style-select"><option value="default">Default Theme</option><option value="rail">1st In-Rail Theme</option></select></label><label for="theme-select">Dashboard theme<select id="theme-select"><option value="dark">Dark mode</option><option value="light">Light mode</option></select></label></div>`,'Personal display preference')+section('WhatsApp monitoring',`<p class="subtitle">A separate trusted computer runs the optional WhatsApp Web collector. Start / Stop, QR pairing, connection status and imported report counts are available in WhatsApp Monitor.</p><button class="outline small" id="goto-monitor">Open WhatsApp Monitor</button><button class="outline small" id="goto-import">Attendance import</button>`,'Optional local companion, not a cloud-hosted browser')+'</div>';
 html+='<div class="section" id="attendance-ingestion">'+section('Attendance ingestion',`<div class="two-column"><div><h3>Manual attendance</h3><div class="form-grid two"><label>Group ${groupSelect('att-group',false)}</label><label>Service date ${dateInput('att-date')}</label><label>Reported at<input id="att-time" type="datetime-local" value="${today()}T22:00"></label><label>Sender<input id="att-sender" value="Supervisor"></label>${['t002_t003','pwt','spl','pl','near_miss','late','no_shows'].map(k=>`<label>${({t002_t003:'T002/T003',pwt:'PWT',spl:'SPL',pl:'PL',near_miss:'Near Miss',late:'Late',no_shows:'No Shows'})[k]}<input type="number" min="0" id="att-${k}" placeholder="Unknown"></label>`).join('')}</div>${!can('enter_attendance')?'':'<div class="card-actions"><button class="outline" id="save-attendance">Save attendance</button></div>'}</div><div><h3>Import an authorised CSV</h3><p class="subtitle">Compatible with the original Date, Time, Group, T002/T003, PWT, SPL, PL, Near Miss, Late and optional No Shows fields. Optional Service Date supports overnight reporting.</p><input type="file" id="csv-file" accept=".csv,text/csv">${!can('import_attendance')?'':'<div class="card-actions"><button class="outline" id="import-csv">Import CSV</button></div>'}<div class="notice">Do not upload employee personal information without organisational authorisation. Use the optional paired companion only with permission; manual imports remain supported.</div></div></div>`,'Supported direct entry and authorised imports')+'</div>';
 if(state.user?.role==='admin')html+='<div class="section">'+section('Database configuration',`<p>For this installation, stop the application and collector, then open <strong>Database setup</strong> in the desktop Control Centre. The wizard tests Neon, backs up local data, validates migration and saves the connection. Credentials are never entered in the web dashboard.</p><p class="small-text">System Health shows the active database engine. Switching to SQLite does not sync cloud changes back.</p>`,'Local desktop administrator / machine owner only')+'</div>';
 if(can('view_audit'))html+='<div class="section">'+section('Audit history',`<p class="subtitle">Search recorded actions and export a filtered CSV. Existing historical entries may have limited detail.</p><div class="audit-toolbar"><label>Actor<select id="audit-user"><option value="">All actors</option></select></label><label>Action<input id="audit-action" placeholder="e.g. PLAN_SAVED"></label><label>From<input id="audit-from" type="date"></label><label>To<input id="audit-to" type="date"></label><button class="outline" id="audit-search">Search</button><button class="outline" id="audit-export">Export CSV</button></div><div id="audit-results"></div><div class="card-actions"><button class="outline small" id="audit-more" hidden>Load more</button></div>`, 'Read-only audit log; no WhatsApp message text or credentials')+'</div>';
 el('page').innerHTML=html;el('oi-settings-language').onclick=oiOpenLanguage;
 if(can('view_audit')){state.accountUsers=await api('/audit/actors');await wireAuditHistory();}
 if(el('save-attendance')&&!can('enter_attendance'))el('save-attendance').disabled=true;
 if(el('import-csv')&&!can('import_attendance'))el('import-csv').disabled=true;
 el('theme-select').value=currentTheme();el('theme-style-select').value=currentThemeStyle();
 loadStaffingPlanFromSelection();
 el('plan-group')?.addEventListener('change',loadStaffingPlanFromSelection);
 el('plan-date')?.addEventListener('change',loadStaffingPlanFromSelection);
 document.querySelectorAll('.plan-open').forEach(button=>button.addEventListener('click',()=>{
  const plan=state.plans.find(p=>p.id===Number(button.dataset.planId));
  if(!plan)return;
  el('plan-group').value=String(plan.group_id);el('plan-date').value=plan.effective_from;
  loadStaffingPlanFromSelection();
  el('plan-group').scrollIntoView({behavior:'smooth',block:'center'});
 }));
 el('add-group')?.addEventListener('click',()=>{el('group-dialog-form').reset();el('group-dialog').showModal();});
 document.querySelectorAll('.wa-title-save').forEach(button=>button.addEventListener('click',async()=>{
   const id=Number(button.dataset.groupId),group=state.groups.find(g=>g.id===id);
   const field=document.querySelector(`.wa-chat-title[data-group-id="${id}"]`);
   if(!group||!field)return;
   const chatTitle=field.value.trim();
   if(!chatTitle){notify('Enter the exact WhatsApp chat title.','error');return;}
   try{
     await api('/groups/'+id,{method:'PATCH',body:{whatsapp_title:chatTitle}});
     await refreshGroups();await showSettings();
     notify('WhatsApp chat title saved for '+group.name+'. Monitoring will use it on the next scan.');
   }catch(e){notify(e.message,'error')}
 }));
 el('theme-select')?.addEventListener('change',e=>applyTheme(e.target.value));el('theme-style-select')?.addEventListener('change',e=>applyThemeStyle(e.target.value));
 el('goto-monitor')?.addEventListener('click',()=>render('monitor'));
 el('goto-import')?.addEventListener('click',()=>el('attendance-ingestion').scrollIntoView({behavior:'smooth',block:'start'}));
 document.querySelectorAll('.group-toggle').forEach(button=>button.addEventListener('click',async()=>{
   const id=Number(button.dataset.groupId),group=state.groups.find(g=>g.id===id);if(!group)return;
   const nextActive=!group.active;
   if(!await confirmInside('Update operational group', `${nextActive?'Restore':'Archive'} ${group.name}? ${nextActive?'It will return to active group selectors.':'Historical records will be preserved.'}`))return;
   try{await api('/groups/'+id,{method:'PATCH',body:{active:nextActive}});
     if(!nextActive&&String(state.filters.group_id)===String(id))state.filters.group_id='';
     await refreshGroups();await showSettings();notify(`${group.name} ${nextActive?'restored':'archived'} successfully`);
   }catch(err){notify(err.message,'error')}
 }));
 document.querySelectorAll('.group-delete').forEach(button=>button.addEventListener('click',async()=>{
   const id=Number(button.dataset.groupId),group=state.groups.find(g=>g.id===id);if(!group)return;
   if(!await confirmInside('Delete operational group', `Permanently delete ${group.name}? This only works if it has no attendance, plans, staffing changes, alerts or reports. This action cannot be undone.`))return;
   try{await api('/groups/'+id,{method:'DELETE'});
     if(String(state.filters.group_id)===String(id))state.filters.group_id='';
     await refreshGroups();await showSettings();notify(`${group.name} deleted`);
   }catch(err){notify(`${err.message} You can Archive the group instead.`,'error')}
 }));
 el('save-plan')?.addEventListener('click',async()=>{try{
   let body={group_id:Number(el('plan-group').value),effective_from:el('plan-date').value};
   for(let k of ['t002_t003','pwt','spl','pl'])body[k]=Number(el('plan-'+k).value);
   await api('/plans',{method:'POST',body});
   state.plans=await api('/plans');
   el('saved-plan-history').innerHTML=staffingPlanHistory(state.plans);
   // Keep the edited plan visible after saving rather than resetting the form.
   el('plan-effective-status').textContent=`Saved staffing plan for ${body.effective_from}. Reopen it using Saved staffing plans below.`;
   document.querySelectorAll('.plan-open').forEach(button=>button.addEventListener('click',()=>{
    const plan=state.plans.find(p=>p.id===Number(button.dataset.planId));if(!plan)return;
    el('plan-group').value=String(plan.group_id);el('plan-date').value=plan.effective_from;
    loadStaffingPlanFromSelection();el('plan-group').scrollIntoView({behavior:'smooth',block:'center'});
   }));
   notify('Staffing plan saved and available in the history table.');
  }catch(e){notify(e.message,'error')}});
 el('save-attendance')?.addEventListener('click',async()=>{try{let body={group_id:Number(el('att-group').value),service_date:el('att-date').value,event_at:el('att-time').value,sender:el('att-sender').value};for(let k of ['t002_t003','pwt','spl','pl','near_miss','late','no_shows'])body[k]=el('att-'+k).value===''?null:Number(el('att-'+k).value);let r=await api('/attendance',{method:'POST',body});notify(r.duplicate?'Identical attendance record already exists':'Attendance record saved');}catch(e){notify(e.message,'error')}});
 el('import-csv')?.addEventListener('click',async()=>{const file=el('csv-file').files[0];if(!file){notify('Select a CSV file','error');return;}const form=new FormData();form.append('file',file);try{let result=await api('/attendance/import-csv',{method:'POST',body:form,form:true});notify(`Imported ${result.added}, duplicates ${result.duplicates}, invalid ${result.invalid.length}`);if(result.invalid.length)showAppInfo('CSV rows requiring attention',JSON.stringify(result.invalid,null,2))}catch(e){notify(e.message,'error')}});
}
function filterStorageKey(){return `railops.dashboard.filters.v1.${state.user?.id}:${state.user?.username}`;}
function validFilterRange(start,end){const a=utcDay(start),b=utcDay(end);return typeof start==='string'&&typeof end==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(start)&&/^\d{4}-\d{2}-\d{2}$/.test(end)&&Number.isFinite(a)&&Number.isFinite(b)&&isoDay(a)===start&&isoDay(b)===end&&b>=a&&b-a<=366*periodDay;}
function saveDashboardFilters(){if(!state.user||!validFilterRange(state.filters.start,state.filters.end))return;try{localStorage.setItem(filterStorageKey(),JSON.stringify({...state.filters,page:state.page,mode:state.filterMode}));}catch{}}
function restoreDashboardFilters(){try{const saved=JSON.parse(localStorage.getItem(filterStorageKey())||'null');if(saved&&validFilterRange(saved.start,saved.end))return {start:saved.start,end:saved.end,group_id:/^\d+$/.test(String(saved.group_id))?String(saved.group_id):'',page:saved.page,mode:saved.mode==='manual'?'manual':'auto'};}catch{}return null;}
function syncFilterControls(){el('start-date').value=state.filters.start;el('end-date').value=state.filters.end;el('scope-group').value=state.filters.group_id;}
function setDateFilters(){const start=el('start-date').value,end=el('end-date').value;if(!validFilterRange(start,end)){notify('Choose a valid date range of 367 days or less.','error');return false;}state.filters={start,end,group_id:el('scope-group').value};state.filterMode='manual';saveDashboardFilters();return true;}
function importedFilterRange(first,last,start,end){const a=utcDay(first),b=utcDay(last);if(!Number.isFinite(a)||!Number.isFinite(b)||a>b)return {start,end};const finish=Math.max(utcDay(end),b);return {start:isoDay(Math.max(Math.min(a,utcDay(start)),finish-366*periodDay)),end:isoDay(finish)};}
async function initializeDashboardFilters(){const saved=restoreDashboardFilters();state.filterMode=saved?.mode||'auto';state.filters={start:saved?.start||dayOffset(-13),end:saved?.end||today(),group_id:saved?.group_id||''};await refreshGroups();if(state.filters.group_id&&!state.groups.some(g=>g.active&&String(g.id)===state.filters.group_id))state.filters.group_id='';if(state.filterMode==='auto'&&can('view_dashboard')){try{if(saved)state.filters.end=isoDay(Math.max(utcDay(saved.end),utcDay(today())));if(!validFilterRange(state.filters.start,state.filters.end))state.filters.start=isoDay(utcDay(state.filters.end)-366*periodDay);const scope=state.filters.group_id?'&group_id='+state.filters.group_id:'';const d=await api(`/attendance/source-summary?start=${state.filters.start}&end=${state.filters.end}${scope}`);if(d.whatsapp_total&&d.whatsapp_in_range===0){Object.assign(state.filters,importedFilterRange(d.first_service_date,d.last_service_date,state.filters.start,state.filters.end));/* If all data is older than a year, anchor to latest imported date instead. */if(d.last_service_date<state.filters.start)Object.assign(state.filters,importedFilterRange(d.first_service_date,d.last_service_date,d.last_service_date,d.last_service_date));}}catch{ /* Keep valid defaults if diagnostics are unavailable. */ }}syncFilterControls();return saved?.page;}

async function startApp(user){state.user=user;oiSetLocale(user.language||'en');applyTheme(currentTheme());refreshNavPermissions();state.lastMonitorImports=null;setShell(true);el('user-name').textContent=user.username;el('user-role').textContent=user.role;const savedPage=await initializeDashboardFilters();if(typeof refreshAccountProfile==='function')refreshAccountProfile().catch(()=>{});await render(savedPage&&pageAllowed(savedPage)?savedPage:pageAllowed('overview')?'overview':['workforce','executive','exceptions','safety','reports','monitor','access','integrations','system','settings'].find(pageAllowed)||'overview');await refreshMonitorBadge();}
function wireAppDialogs(){
 document.querySelectorAll('.app-dialog .dialog-cancel').forEach(button=>button.addEventListener('click',()=>button.closest('dialog').close()));
 el('group-dialog-form').onsubmit=async event=>{
  event.preventDefault();const name=el('group-new-name').value.trim(),wa=el('group-new-title').value.trim();if(!name)return;
  try{await api('/groups',{method:'POST',body:{name,whatsapp_title:wa||null,active:true}});
    el('group-dialog').close();await refreshGroups();await showSettings();notify('Operational group added successfully.');
  }catch(e){notify(e.message,'error')}
 };
 el('alert-owner').addEventListener('input',updateOwnerSuggestions);
 el('alert-owner').addEventListener('focus',updateOwnerSuggestions);
 el('alert-group-filter').addEventListener('input',()=>{const chosen=el('alert-dialog-form').querySelector('input[name="alert-group"]:checked')?.value||'';fillAlertGroupOptions(chosen)});
 el('alert-dialog-form').onsubmit=async event=>{
   event.preventDefault();const form=el('alert-dialog-form'),id=form.dataset.alertId;
   const severity=form.querySelector('input[name="alert-severity"]:checked')?.value||'medium';
   const owner=el('alert-owner').value.trim();
   try{
    if(id)await api('/alerts/'+id,{method:'PATCH',body:{owner,severity,status:form.querySelector('input[name="alert-status"]:checked')?.value||'Open'}});
    else{
     const group_id=form.querySelector('input[name="alert-group"]:checked')?.value||'';
     await api('/alerts',{method:'POST',body:{title:el('alert-title').value.trim(),detail:el('alert-detail').value.trim(),owner,severity,group_id:group_id?Number(group_id):null}});
    }
    el('alert-dialog').close();await showSafety();notify(id?'Task updated successfully.':'Task created and assigned.');
   }catch(e){notify(e.message,'error')}
 };
 el('delete-record-form').onsubmit=async event=>{
  event.preventDefault();const form=el('delete-record-form');if(el('delete-record-confirmation').value!=='DELETE')return;
  try{const result=await api(`/operations/${form.dataset.groupId}/${form.dataset.date}`,{method:'DELETE'});
   el('delete-record-dialog').close();await showOverview();notify(`Operational records deleted. ${result.attendance_deleted} attendance report(s) and ${result.changes_deleted} change entry/entries removed. ${result.reports_invalidated} report(s) require regeneration.`);
  }catch(e){notify(e.message,'error')}
 };
}
function attachGlobal(){wireAppDialogs();wireCertificationDialogs();
 el('shift-edit-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget,d=constructionFields(form);
  try{await api(`/roster/shifts/${form.dataset.shiftId}`,{method:'PATCH',body:{...d,group_id:Number(d.group_id),planned_headcount:Number(d.planned_headcount)}});
      el('shift-edit-dialog').close();await showAttendance();notify('Shift allocation updated.');}
  catch(e){notify(e.message,'error')}
 };
 el('assignment-edit-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget,d=constructionFields(form);
  try{await api(`/roster/assignments/${form.dataset.assignmentId}/worker`,{method:'PATCH',body:{worker_id:Number(d.worker_id),reason:d.reason.trim()}});
      el('assignment-edit-dialog').close();await showAttendance();notify('Worker allocation corrected; attendance reconfirmation is required.');}
  catch(e){notify(e.message,'error')}
 };
 el('schedule-allocate-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget,d=constructionFields(form);
  const button=form.querySelector('button[type=submit]');button.disabled=true;
  try{
   const workerId=Number(form.dataset.workerId)||null;
   if(d.mode==='existing'&&workerId){
    if(!d.existing_shift)throw new Error('Choose an existing shift or select Create new shift.');
    await api(`/roster/shifts/${Number(d.existing_shift)}/assign`,{method:'POST',body:{worker_id:workerId}});
   }else{
    await api('/roster/shifts/schedule',{method:'POST',body:{group_id:Number(d.group_id),service_date:d.service_date,start_time:d.start_time,end_time:d.end_time,planned_headcount:Number(d.planned_headcount),supervisor:d.supervisor,location:d.location,notes:d.notes,worker_id:workerId}});
   }
   el('schedule-allocate-dialog').close();await showAttendance();notify(workerId?'Worker shift allocated.':'Crew shift created.');
  }catch(e){notify(e.message,'error')}finally{button.disabled=false;}
 };
 el('worker-edit-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget,d=constructionFields(form);
  try{await api(`/workers/${form.dataset.workerId}`,{method:'PATCH',body:{...d,group_id:d.group_id?Number(d.group_id):null,active:d.active==='true'}});
      el('worker-edit-dialog').close();await showAttendance();notify('Worker profile updated.');}
  catch(e){notify(e.message,'error')}
 };
 applyTheme(currentTheme());el('login-theme-toggle').onclick=()=>applyTheme(currentTheme()==='dark'?'light':'dark');el('login-password-toggle').onclick=()=>{const input=el('login-password'),button=el('login-password-toggle'),show=input.type==='password';input.type=show?'text':'password';button.textContent=show?'Hide':'Show';button.setAttribute('aria-pressed',String(show));button.setAttribute('aria-label',show?'Hide password':'Show password');};el('theme-toggle').onclick=()=>applyTheme(currentTheme()==='dark'?'light':'dark');document.querySelectorAll('.nav').forEach(b=>b.onclick=()=>render(b.dataset.page));el('collapse').onclick=()=>{
  const collapsed=el('shell').classList.toggle('collapsed');
  el('collapse').setAttribute('aria-expanded',String(!collapsed));
  el('collapse').setAttribute('aria-label',collapsed?'Expand sidebar':'Collapse sidebar');
  el('collapse').title=collapsed?'Expand sidebar':'Collapse sidebar';
  try{localStorage.setItem('oi_sidebar_collapsed',String(collapsed))}catch{}
 };
 try{if(localStorage.getItem('oi_sidebar_collapsed')==='true'){
  el('shell').classList.add('collapsed');
  el('collapse').setAttribute('aria-expanded','false');
  el('collapse').setAttribute('aria-label','Expand sidebar');
  el('collapse').title='Expand sidebar';
 }}catch{}el('apply-filters').onclick=()=>{if(setDateFilters())render()};el('logout').onclick=async()=>{try{await api('/auth/logout',{method:'POST'})}catch{}state.user=null;oiSetLocale('en');if(el('oi-language-dialog').open)el('oi-language-dialog').close();applyTheme(currentTheme());if(typeof stopWorkflowNotifications==='function')stopWorkflowNotifications();setShell(false);if(typeof closeAccountMenu==='function')closeAccountMenu();if(typeof updateAiVisibility==='function')updateAiVisibility();clearNotice();el('login-password').value='';el('login-password').type='password';el('login-password-toggle').textContent='Show';el('login-password-toggle').setAttribute('aria-pressed','false');el('login-password-toggle').setAttribute('aria-label','Show password');};
 el('account-close').onclick=()=>el('account-secret-dialog').close();
 el('account-secret-dialog').addEventListener('close',()=>{el('account-dialog-body').textContent=''});
 el('account-copy').onclick=async()=>{try{await navigator.clipboard.writeText(el('account-dialog-body').textContent);notify('Credentials copied. Share securely.')}catch{notify('Copy unavailable in this browser. Select the credentials to copy them.','error')}};
 el('login-form').onsubmit=async e=>{e.preventDefault();const button=el('login-submit');if(button.disabled)return;button.disabled=true;button.textContent='Signing in…';el('login-error').textContent='';try{let result=await api('/auth/login',{method:'POST',body:{username:el('login-user').value,password:el('login-password').value}});await startApp(result.user);el('login-password').value='';el('login-password').type='password';el('login-password-toggle').textContent='Show';el('login-password-toggle').setAttribute('aria-pressed','false');el('login-password-toggle').setAttribute('aria-label','Show password');}catch(err){el('login-error').textContent=err.message}finally{button.disabled=false;button.textContent='Sign in'}};
 el('recovery-form').onsubmit=async e=>{e.preventDefault();try{let result=await api('/auth/recover',{method:'POST',body:{username:el('recover-user').value,recovery_code:el('recover-code').value,new_password:el('recover-password').value}});el('recovery-result').textContent='Password reset. New one-time code: '+result.recovery_code+' (save securely)'}catch(err){el('recovery-result').textContent=err.message}};}
// Native <dialog> surfaces keep confirmations within the WebApp rather than browser chrome.
function confirmInside(title,detail){
 return new Promise(resolve=>{
  const dialog=el('construction-confirm');
  if(dialog.open){resolve(false);return;}
  el('construction-confirm-title').textContent=title;
  el('construction-confirm-detail').textContent=detail;
  const yes=el('construction-confirm-yes');
  const closed=()=>{yes.onclick=null;resolve(false);};
  dialog.addEventListener('close',closed,{once:true});
  yes.onclick=()=>{dialog.removeEventListener('close',closed);yes.onclick=null;dialog.close();resolve(true);};
  dialog.showModal();
 });
}
async function inAppConfirm(title,detail,action){
 if(!await confirmInside(title,detail))return;
 try{await action()}catch(e){notify(e.message,'error')}
}
function showAppInfo(title,detail){
 el('app-info-title').textContent=title;
 el('app-info-text').textContent=detail;
 el('app-info-dialog').showModal();
}
function constructionFill(form,data){
 Object.entries(data).forEach(([key,value])=>{
  const field=form.elements.namedItem(key);
  if(field)field.value=value===null||value===undefined?'':String(value);
 });
}
function openShiftEdit(shift){
 const dialog=el('shift-edit-dialog'),form=el('shift-edit-form');
 form.dataset.shiftId=String(shift.id);
 form.elements.group_id.innerHTML=constructionOptions(allGroups());
 constructionFill(form,shift);
 dialog.showModal();
}
function openAssignmentEdit(assignment,shift,workers){
 const form=el('assignment-edit-form');
 form.dataset.assignmentId=String(assignment.id);
 const assignedIds=new Set((shift.assignments||[]).map(a=>a.worker_id));
 const eligible=workers.filter(w=>w.active&&(w.group_id==null||w.group_id===shift.group_id)&&!assignedIds.has(w.id));
 form.elements.worker_id.innerHTML=constructionOptions(eligible,'id','display_name','Select replacement worker');
 form.elements.reason.value='';
 el('assignment-edit-dialog').showModal();
}
function openWorkerEdit(worker){
 const dialog=el('worker-edit-dialog'),form=el('worker-edit-form');
 form.dataset.workerId=String(worker.id);
 form.elements.group_id.innerHTML=constructionOptions(allGroups(),'id','name','Unassigned');
 constructionFill(form,{...worker,active:worker.active?'true':'false'});
 dialog.showModal();
}
// v0.5 opt-in development preview: two self-contained pages; no external frontend dependencies.
function parseLocalDate(iso){const [y,m,d]=iso.split('-').map(Number);return new Date(y,m-1,d,12)}
function localDateISO(date){return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`}
function addLocalDays(day,n){const d=parseLocalDate(day);d.setDate(d.getDate()+n);return localDateISO(d)}
function mondayOf(day){const d=parseLocalDate(day);d.setDate(d.getDate()-((d.getDay()+6)%7));return localDateISO(d)}
const constructionState={attendanceTab:'shifts',ppeTab:'stock',shiftStart:mondayOf(today()),shiftEnd:addLocalDays(mondayOf(today()),6),scheduleDays:7,scheduleMode:'workers',scheduleGroup:'',scheduleSearch:''};
function constructionOptions(rows,key='id',display='name',blank='Choose...'){
 return `<option value="">${esc(blank)}</option>`+rows.map(x=>`<option value="${x[key]}">${esc(x[display])}</option>`).join('');
}
function constructionFields(form){return Object.fromEntries(new FormData(form).entries());}
async function constructionSubmit(form,action,success){
 form.addEventListener('submit',async e=>{e.preventDefault();
   const button=form.querySelector('button[type=submit]');if(button)button.disabled=true;
   try{await action(constructionFields(form));await success();notify('Saved successfully.');}
   catch(error){notify(error.message,'error')}finally{if(button)button.disabled=false;}
 });
}
// v0.5.2 - Interactive, keyboard-accessible weekly/fortnightly roster grid.
function scheduleDates(start,days){return Array.from({length:days},(_,i)=>addLocalDays(start,i));}
function scheduleKind(shift){
 if(shift.status!=='planned')return 'cancelled';
 const hour=Number(shift.start_time.slice(0,2));
 return hour>=5&&hour<12?'morning':hour>=12&&hour<19?'afternoon':'night';
}
function schedulePeriodLabel(start,end){
 const f=d=>parseLocalDate(d).toLocaleDateString('en-GB',{day:'numeric',month:'short'});
 return `${f(start)} - ${f(end)} ${parseLocalDate(end).getFullYear()}`;
}
function scheduleToolbar(){
 return `<div class="schedule-toolbar" role="group" aria-label="Shift planner controls">
   <div class="schedule-toolbar-title"><strong>Shift planner</strong><span class="small-text">${esc(schedulePeriodLabel(constructionState.shiftStart,constructionState.shiftEnd))}</span></div>
   <div class="schedule-period-actions"><button type="button" class="outline small" id="schedule-prev" aria-label="Previous period">‹</button><button type="button" class="outline small" id="schedule-today">Current week</button><button type="button" class="outline small" id="schedule-next" aria-label="Next period">›</button></div>
   <label>Go to date<input type="date" id="schedule-jump" value="${constructionState.shiftStart}"></label>
   <label>View<select id="schedule-days"><option value="7" ${constructionState.scheduleDays===7?'selected':''}>7 days</option><option value="14" ${constructionState.scheduleDays===14?'selected':''}>14 days</option></select></label>
   <label>Rows<select id="schedule-mode"><option value="workers" ${constructionState.scheduleMode==='workers'?'selected':''}>Workers</option><option value="groups" ${constructionState.scheduleMode==='groups'?'selected':''}>Crews</option></select></label>
   <label>Group<select id="schedule-group"><option value="">All crews</option>${allGroups().map(g=>`<option value="${g.id}" ${String(g.id)===constructionState.scheduleGroup?'selected':''}>${esc(g.name)}</option>`).join('')}</select></label>
   <label>Search<input id="schedule-search" type="search" autocomplete="off" placeholder="Worker or trade" value="${esc(constructionState.scheduleSearch)}"></label>
  </div>`;
}
function scheduleGrid(shifts,workers){
 const dates=scheduleDates(constructionState.shiftStart,constructionState.scheduleDays);
 const groupFilter=Number(constructionState.scheduleGroup)||null;
 const workerMode=constructionState.scheduleMode==='workers'&&can('view_workers');
 const rows=workerMode?workers.filter(w=>w.active&&(!groupFilter||w.group_id===groupFilter)&&`${w.display_name} ${w.trade||''} ${w.worker_ref}`.toLowerCase().includes(constructionState.scheduleSearch.toLowerCase())).map(w=>({id:w.id,groupId:w.group_id,name:w.display_name,detail:`${w.trade||'Worker'} · ${state.groups.find(g=>g.id===w.group_id)?.name||'Unassigned crew'}`,worker:w})):
  allGroups().filter(g=>(!groupFilter||g.id===groupFilter)&&g.name.toLowerCase().includes(constructionState.scheduleSearch.toLowerCase())).map(g=>({id:g.id,groupId:g.id,name:g.name,detail:'Operational crew',worker:null}));
 const display=rows.length?rows.map(r=>{
   const cells=dates.map(day=>{
     const found=shifts.filter(s=>s.service_date===day&&(workerMode?s.assignments.some(a=>a.worker_id===r.id):s.group_id===r.groupId));
     const chips=found.map(s=>{
       const assignment=workerMode?s.assignments.find(a=>a.worker_id===r.id):null;
       return `<button type="button" class="schedule-chip schedule-${scheduleKind(s)}" data-schedule-shift="${s.id}" aria-label="${esc(r.name)} ${esc(day)} ${esc(s.start_time)} to ${esc(s.end_time)} ${esc(s.status)}"><span class="schedule-chip-title">${scheduleKind(s)==='morning'?'Morning':scheduleKind(s)==='afternoon'?'Afternoon':scheduleKind(s)==='night'?'Night':'Cancelled'}</span><span>${esc(s.start_time)}–${esc(s.end_time)}</span>${assignment?.attendance_status!=='unconfirmed'&&assignment?`<small>${esc(assignment.attendance_status)}</small>`:''}</button>`;
     }).join('');
     const add=can('manage_roster')&&(r.groupId||r.worker)?`<button type="button" class="schedule-add" data-schedule-add="${r.id}" data-schedule-worker="${r.worker?1:0}" data-schedule-day="${day}" aria-label="Add shift for ${esc(r.name)} on ${esc(day)}">+</button>`:'';
     return `<div class="schedule-cell" role="cell" data-date="${day}">${chips}${add||(!chips?'<span class="schedule-empty" aria-hidden="true">—</span>':'')}</div>`;
   }).join('');
   return `<div class="schedule-person" role="rowheader"><strong>${esc(r.name)}</strong><small>${esc(r.detail)}</small></div>${cells}`;
 }).join(''):`<div class="schedule-empty-state">${workerMode?'No workers match these filters. Add workers in Worker Directory or switch to Crew rows.':'No operational crews match these filters.'}</div>`;
 const heads=dates.map(day=>{
  const d=parseLocalDate(day),name=d.toLocaleDateString('en-GB',{weekday:'short'}),number=d.toLocaleDateString('en-GB',{day:'numeric',month:'short'});
  return `<div class="schedule-day ${day===today()?'schedule-current':''}" role="columnheader"><strong>${esc(name)}</strong><span>${esc(number)}</span></div>`;
 }).join('');
 const unassigned=shifts.filter(s=>s.status==='planned'&&!s.assignments.length&&(!groupFilter||s.group_id===groupFilter));
 return `<div class="schedule-shell"><div class="schedule-scroll" tabindex="0" aria-label="Shift schedule, scroll horizontally for more days"><div class="schedule-grid" role="table" aria-label="Crew and worker shift calendar" style="--schedule-days:${dates.length}">
 <div class="schedule-corner" role="columnheader">WORKER / CREW</div>${heads}${display}</div></div></div>
 <div class="schedule-legend"><span><i class="legend-morning"></i> Morning</span><span><i class="legend-afternoon"></i> Afternoon</span><span><i class="legend-night"></i> Night</span><span><i class="legend-cancelled"></i> Cancelled</span><span class="small-text">Select a shift to inspect; select + to allocate.</span></div>
 ${unassigned.length?`<div class="schedule-unassigned"><strong>${unassigned.length} unassigned crew shift(s)</strong><span class="small-text">These shifts have no named workers assigned yet. They remain visible in Crew view and detailed shift management.</span></div>`:''}
 ${!can('view_workers')?'<p class="small-text">Worker names are hidden because this account does not have Worker Directory access.</p>':''}`;
}
function openScheduleAllocation(worker,groupId,day,shifts){
 const dlg=el('schedule-allocate-dialog'),form=el('schedule-allocate-form');
 form.reset();form.dataset.workerId=worker?String(worker.id):'';
 form.elements.service_date.value=day;
 form.elements.group_id.innerHTML=constructionOptions(worker?.group_id?allGroups().filter(g=>g.id===worker.group_id):allGroups(),'id','name','Choose crew');
 if(groupId)form.elements.group_id.value=String(groupId);
 form.elements.start_time.value='07:00';form.elements.end_time.value='17:00';
 el('schedule-allocate-title').textContent=worker?`Allocate shift - ${worker.display_name}`:`Allocate crew shift - ${state.groups.find(g=>g.id===groupId)?.name||'Crew'}`;
 const update=()=>{
  const g=Number(form.elements.group_id.value),d=form.elements.service_date.value;
  const eligible=shifts.filter(s=>s.group_id===g&&s.service_date===d&&s.status==='planned'&&(!worker||!s.assignments.some(a=>a.worker_id===worker.id)));
  form.elements.existing_shift.innerHTML=constructionOptions(eligible.map(s=>({id:s.id,name:`${s.start_time}–${s.end_time} · ${s.location||'Work area not set'}`})),'id','name','Choose existing shift');
  el('schedule-existing-option').hidden=!worker;
  if(!worker)form.elements.mode.value='new';
  if(!eligible.length&&form.elements.mode.value==='existing')form.elements.mode.value='new';
  const usingExisting=form.elements.mode.value==='existing';
  el('schedule-existing-fields').hidden=!usingExisting;
  el('schedule-new-fields').hidden=usingExisting;
  for(const field of el('schedule-new-fields').querySelectorAll('input,select,textarea'))field.disabled=usingExisting;
  form.elements.existing_shift.disabled=!usingExisting;
  form.elements.existing_shift.required=usingExisting;
 };
 form.elements.mode.onchange=update;form.elements.group_id.onchange=update;form.elements.service_date.onchange=update;
 update();dlg.showModal();
}
function openScheduleDetail(shift,workers){
 const dlg=el('schedule-detail-dialog');
 el('schedule-detail-title').textContent=`${shift.group_name} · ${shift.service_date}`;
 const assignments=shift.assignments||[];
 const canMark=can('mark_shift_attendance')&&shift.status==='planned';
 const canManage=can('manage_roster')&&shift.status==='planned';
 el('schedule-detail-content').innerHTML=`<p>${esc(shift.start_time)}–${esc(shift.end_time)}${shift.overnight?' (+1 day)':''} · ${esc(shift.location||'Work area not specified')}</p>
 <p class="small-text">Supervisor: ${esc(shift.supervisor||'Unassigned')} · Planned headcount: ${shift.planned_headcount} · Rostered: ${assignments.length} · ${esc(shift.status)}</p>
 ${shift.notes?`<p class="small-text">${esc(shift.notes)}</p>`:''}
 <div class="schedule-detail-workers">${assignments.length?assignments.map(a=>`<div class="assignment-row"><span>${esc(a.worker_name)}</span>${canMark?`<select data-detail-attend="${a.id}" aria-label="Attendance for ${esc(a.worker_name)}">${['unconfirmed','present','late','absent','excused'].map(st=>`<option value="${st}" ${st===a.attendance_status?'selected':''}>${esc(st)}</option>`).join('')}</select>`:`<span class="tag">${esc(a.attendance_status)}</span>`}${canManage&&a.attendance_status==='unconfirmed'?`<button class="outline small" data-detail-unassign="${a.id}">Unassign</button>`:''}${state.user.role==='admin'&&canManage?`<button class="outline small" data-detail-change="${a.id}">Change worker</button>`:''}</div>`).join(''):'<p class="small-text">No named workers assigned. This is not a zero-attendance report.</p>'}</div>
 ${canManage&&can('view_workers')?`<div class="module-form inline"><select id="schedule-detail-worker" aria-label="Worker to assign">${constructionOptions(workers.filter(w=>w.active&&(w.group_id==null||w.group_id===shift.group_id)&&!assignments.some(a=>a.worker_id===w.id)),'id','display_name','Select worker to assign')}</select><button class="outline small" id="schedule-detail-assign">Assign worker</button></div>`:''}
 <div class="card-actions">${state.user.role==='admin'&&canManage?'<button class="outline" id="schedule-detail-edit">Edit shift</button>':''}${canManage?'<button class="danger" id="schedule-detail-cancel">Cancel shift</button>':''}<button class="primary" id="schedule-detail-close">Done</button></div>`;
 el('schedule-detail-close').onclick=()=>dlg.close();
 el('schedule-detail-edit')?.addEventListener('click',()=>{dlg.close();openShiftEdit(shift)});
 el('schedule-detail-cancel')?.addEventListener('click',()=>{dlg.close();inAppConfirm('Cancel this shift?', 'Assignments and audit records are retained.',async()=>{await api(`/roster/shifts/${shift.id}/cancel`,{method:'POST'});await showAttendance();notify('Shift cancelled.')})});
 el('schedule-detail-assign')?.addEventListener('click',async()=>{const wid=Number(el('schedule-detail-worker').value);if(!wid){notify('Choose a worker.','error');return;}try{await api(`/roster/shifts/${shift.id}/assign`,{method:'POST',body:{worker_id:wid}});dlg.close();await showAttendance();notify('Worker allocated.')}catch(e){notify(e.message,'error')}});
 dlg.querySelectorAll('[data-detail-attend]').forEach(c=>c.onchange=async()=>{try{await api(`/roster/assignments/${c.dataset.detailAttend}/attendance`,{method:'PATCH',body:{attendance_status:c.value}});dlg.close();await showAttendance();notify('Attendance status updated.')}catch(e){notify(e.message,'error')}});
 dlg.querySelectorAll('[data-detail-change]').forEach(b=>b.onclick=()=>{const a=assignments.find(a=>a.id===Number(b.dataset.detailChange));if(a){dlg.close();openAssignmentEdit(a,shift,workers)}});
 dlg.querySelectorAll('[data-detail-unassign]').forEach(b=>b.onclick=async()=>{try{await api(`/roster/assignments/${b.dataset.detailUnassign}`,{method:'DELETE'});dlg.close();await showAttendance();notify('Worker unassigned.')}catch(e){notify(e.message,'error')}});
 dlg.showModal();
}

function attendanceTop(){return `<div class="module-tabs" role="group" aria-label="Attendance workspace">
 ${[['shifts','Shifts & Allocation'],['workers','Worker Directory'],['summary','Attendance & WhatsApp']].map(([id,t])=>`<button type="button" class="${constructionState.attendanceTab===id?'primary':'outline'}" data-att-tab="${id}">${t}</button>`).join('')}</div>`;}
async function showAttendance(){
 const canSeeWorkers=can('view_workers');
 const [shifts,summary,workers]=await Promise.all([
  api(`/roster/shifts?start=${constructionState.shiftStart}&end=${constructionState.shiftEnd}`),
  api(`/roster/attendance-summary?start=${constructionState.shiftStart}&end=${constructionState.shiftEnd}`),
  canSeeWorkers?api('/workers'):Promise.resolve([])]);
 const gopt=constructionOptions(allGroups());
 const wopt=constructionOptions(workers.filter(x=>x.active),'id','display_name','Select worker');
 const filter=constructionState.attendanceTab==='shifts'?scheduleToolbar():`<div class="module-toolbar"><label>From <input type="date" id="rost-from" value="${constructionState.shiftStart}"></label><label>To <input type="date" id="rost-to" value="${constructionState.shiftEnd}"></label><button class="outline" id="rost-apply">Apply</button></div>`;
 let content='';
 if(constructionState.attendanceTab==='shifts'){
  content+=scheduleGrid(shifts,workers);
  content+='<details class="planner-details"><summary>Detailed shift management & crew allocation</summary><p class="small-text">Use this section for the complete crew shift list, worker confirmations and complex allocations.</p>';
  if(can('manage_roster'))content+=section('Allocate a crew shift',`<form id="shift-create" class="module-form">
  <label>Operational crew / group<select name="group_id" required>${gopt}</select></label>
  <label>Service date<input name="service_date" type="date" value="${today()}" required></label>
  <label>Start<input name="start_time" type="time" value="07:00" required></label>
  <label>End<input name="end_time" type="time" value="17:00" required></label>
  <label>Planned crew size<input name="planned_headcount" type="number" min="0" max="5000" value="0" required></label>
  <label>Supervisor<input name="supervisor" maxlength="120" placeholder="Supervisor name"></label>
  <label>Work zone<input name="location" maxlength="120" placeholder="Building / floor / area"></label>
  <label class="module-full">Shift notes<input name="notes" maxlength="500" placeholder="Scope, special instructions, etc."></label>
  <button class="primary" type="submit">Allocate shift</button></form><p class="small-text">An end time earlier than the start is treated as an overnight shift. All times use the site's local clock. Conflicting shifts for the same crew are blocked.</p>`);
  content+=section('Scheduled crew shifts',shifts.length?shifts.map(s=>{
   const assign=(s.assignments||[]).map(a=>`<div class="assignment-row"><span>${esc(a.worker_name)}</span>${can('mark_shift_attendance')&&s.status==='planned'?`<select aria-label="Attendance for ${esc(a.worker_name)}" data-attend="${a.id}">${['unconfirmed','present','late','absent','excused'].map(st=>`<option value="${st}" ${st===a.attendance_status?'selected':''}>${esc(st)}</option>`).join('')}</select>`:`<span class="tag">${esc(a.attendance_status)}</span>`}${state.user.role==='admin'&&s.status==='planned'?`<button class="outline small" data-change-assignment="${a.id}" data-shift-id="${s.id}">Change worker</button>`:''}${can('manage_roster')&&a.attendance_status==='unconfirmed'&&s.status==='planned'?`<button class="outline small" data-unassign="${a.id}">Unassign</button>`:''}</div>`).join('');
   const relevant=workers.filter(w=>w.active&&(w.group_id==null||w.group_id===s.group_id)&&!s.assignments.some(a=>a.worker_id===w.id));
   return `<div class="module-record"><div class="module-record-head"><strong>${esc(s.group_name)} · ${esc(s.service_date)}</strong><span class="tag ${s.status==='planned'?'good':'warning'}">${esc(s.status)}</span></div><p>${esc(s.start_time)}–${esc(s.end_time)}${s.overnight?' (+1 day)':''} · ${esc(s.location||'Site not specified')} · Supervisor: ${esc(s.supervisor||'Not assigned')}</p><p class="small-text">Planned headcount: ${s.planned_headcount} · Rostered: ${s.assignments.length} · ${esc(s.notes||'')}</p>${assign||'<p class="small-text">No named workers allocated. This does not imply zero attendance.</p>'}
   ${state.user.role==='admin'&&s.status==='planned'?`<div class="module-record-actions"><button class="outline small" data-edit-shift="${s.id}">Edit allocation</button></div>`:''}
   ${can('manage_roster')&&s.status==='planned'&&!canSeeWorkers?`<button class="outline small" data-cancel-shift="${s.id}">Cancel shift</button>`:''}
   ${can('manage_roster')&&s.status==='planned'&&canSeeWorkers?`<div class="module-form inline"><select id="shift-worker-${s.id}" aria-label="Select worker to assign"><option value="">Choose worker...</option>${relevant.map(w=>`<option value="${w.id}">${esc(w.display_name)} · ${esc(w.worker_ref)}</option>`).join('')}</select><button class="outline small" data-assign="${s.id}">Assign worker</button><button class="outline small" data-cancel-shift="${s.id}">Cancel shift</button></div>`:''}</div>`;
  }).join(''):blank('No shifts allocated','Create a shift to start scheduling crews'));
  content+='</details>';
 }else if(constructionState.attendanceTab==='workers'){
  if(can('manage_workers'))content+=section('Register a worker',`<form id="worker-create" class="module-form"><label>Worker reference<input name="worker_ref" required maxlength="40" placeholder="Internal ID, not NI number"></label><label>Display name<input name="display_name" required maxlength="120"></label><label>Trade<input name="trade" maxlength="100"></label><label>Operational group<select name="group_id">${constructionOptions(allGroups(),'id','name','Not allocated')}</select></label><button type="submit" class="primary">Add worker</button></form><p class="small-text">Use an internal worker reference. Do not enter National Insurance numbers or unnecessary personal information.</p>`);
  content+=section('Worker directory',canSeeWorkers?(workers.length?table(['Reference','Name','Trade','Group','Status'],workers.map(w=>`<tr><td>${esc(w.worker_ref)}</td><td>${esc(w.display_name)}</td><td>${esc(w.trade||'–')}</td><td>${esc(state.groups.find(g=>g.id===w.group_id)?.name||'Unassigned')}</td><td><span class="tag ${w.active?'good':'warning'}">${w.active?'Active':'Inactive'}</span>${state.user.role==='admin'?` <button class="outline small" data-worker-edit="${w.id}">Edit</button>`:''}</td></tr>`)):blank('No workers registered','Add an authorised worker record')):blank('Restricted','This account cannot view the worker directory'));
 }else{
  content+=section('Crew attendance vs WhatsApp submissions',summary.length?table(['Group / service date','Shift','Planned','Named roster','Confirmed present / late','Group report actual','Source state'],summary.map(s=>`<tr><td>${esc(s.group_name)}<div class="small-text">${esc(s.service_date)}</div></td><td>#${s.shift_id}</td><td>${s.planned}</td><td>${s.assigned_workers}</td><td>${s.individual_status.present} / ${s.individual_status.late} <div class="small-text">${s.individual_status.unconfirmed} unconfirmed</div></td><td>${num(s.reported_group_actual)}</td><td>${esc(s.group_source_status.replaceAll('_',' '))}</td></tr>`)):blank('No scheduled shifts','Allocate shifts first. Existing WhatsApp reports remain available under Exceptions and Monitor.'),
  'WhatsApp reports are group-level observations and cannot establish which named individual attended. Multiple group reports require an approved final report.');
  content+='<p class="small-text">Use the existing Exceptions page to confirm a final WhatsApp attendance report. Its original service-date calculations remain unchanged.</p>';
 }
 el('page').innerHTML='<div class="section-title"><h2>Attendance & Shift Allocation</h2><p>Group scheduling, named roster assignments and source-aware attendance</p></div>'+attendanceTop()+filter+content;
 document.querySelectorAll('[data-att-tab]').forEach(b=>b.onclick=()=>{constructionState.attendanceTab=b.dataset.attTab;if(b.dataset.attTab==='shifts'){constructionState.shiftStart=mondayOf(constructionState.shiftStart);constructionState.shiftEnd=addLocalDays(constructionState.shiftStart,constructionState.scheduleDays-1);}showAttendance().catch(e=>notify(e.message,'error'))});
 if(el('rost-apply'))el('rost-apply').onclick=()=>{const st=el('rost-from').value,en=el('rost-to').value;if(st>en){notify('End date must not precede start date','error');return;}constructionState.shiftStart=st;constructionState.shiftEnd=en;showAttendance().catch(e=>notify(e.message,'error'))};
 if(constructionState.attendanceTab==='shifts'){
  const navigate=days=>{constructionState.shiftStart=addLocalDays(constructionState.shiftStart,days);constructionState.shiftEnd=addLocalDays(constructionState.shiftStart,constructionState.scheduleDays-1);showAttendance().catch(e=>notify(e.message,'error'))};
  el('schedule-prev').onclick=()=>navigate(-constructionState.scheduleDays);
  el('schedule-next').onclick=()=>navigate(constructionState.scheduleDays);
  el('schedule-today').onclick=()=>{constructionState.shiftStart=mondayOf(today());constructionState.shiftEnd=addLocalDays(constructionState.shiftStart,constructionState.scheduleDays-1);showAttendance().catch(e=>notify(e.message,'error'))};
  el('schedule-jump').onchange=e=>{constructionState.shiftStart=mondayOf(e.target.value);constructionState.shiftEnd=addLocalDays(constructionState.shiftStart,constructionState.scheduleDays-1);showAttendance().catch(e=>notify(e.message,'error'))};
  el('schedule-days').onchange=e=>{constructionState.scheduleDays=Number(e.target.value);constructionState.shiftEnd=addLocalDays(constructionState.shiftStart,constructionState.scheduleDays-1);showAttendance().catch(e=>notify(e.message,'error'))};
  el('schedule-mode').onchange=e=>{constructionState.scheduleMode=e.target.value;showAttendance().catch(e=>notify(e.message,'error'))};
  el('schedule-group').onchange=e=>{constructionState.scheduleGroup=e.target.value;showAttendance().catch(e=>notify(e.message,'error'))};
  el('schedule-search').onchange=e=>{constructionState.scheduleSearch=e.target.value.trim();showAttendance().catch(e=>notify(e.message,'error'))};
  el('schedule-search').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();e.target.blur()}};
  document.querySelectorAll('[data-schedule-add]').forEach(b=>b.onclick=()=>{
   const worker=b.dataset.scheduleWorker==='1'?workers.find(w=>w.id===Number(b.dataset.scheduleAdd)):null;
   openScheduleAllocation(worker,worker?worker.group_id:Number(b.dataset.scheduleAdd),b.dataset.scheduleDay,shifts);
  });
  document.querySelectorAll('[data-schedule-shift]').forEach(b=>b.onclick=()=>{const shift=shifts.find(s=>s.id===Number(b.dataset.scheduleShift));if(shift)openScheduleDetail(shift,workers)});
 }

 if(el('worker-create'))constructionSubmit(el('worker-create'),d=>api('/workers',{method:'POST',body:{...d,group_id:d.group_id?Number(d.group_id):null}}),()=>showAttendance());
 document.querySelectorAll('[data-worker-edit]').forEach(b=>b.onclick=()=>{const worker=workers.find(w=>w.id===Number(b.dataset.workerEdit));if(worker)openWorkerEdit(worker)});
 if(el('shift-create'))constructionSubmit(el('shift-create'),d=>api('/roster/shifts',{method:'POST',body:{...d,group_id:Number(d.group_id),planned_headcount:Number(d.planned_headcount)}}),()=>showAttendance());
 document.querySelectorAll('[data-change-assignment]').forEach(b=>b.onclick=()=>{
  const shift=shifts.find(x=>x.id===Number(b.dataset.shiftId));
  const assignment=shift?.assignments.find(x=>x.id===Number(b.dataset.changeAssignment));
  if(shift&&assignment)openAssignmentEdit(assignment,shift,workers);
 });
 document.querySelectorAll('[data-edit-shift]').forEach(b=>b.onclick=()=>{const shift=shifts.find(x=>x.id===Number(b.dataset.editShift));if(shift)openShiftEdit(shift)});
 document.querySelectorAll('[data-assign]').forEach(b=>b.onclick=async()=>{const id=Number(b.dataset.assign),worker_id=Number(el('shift-worker-'+id).value);if(!worker_id){notify('Select a worker to assign.','error');return;}try{await api(`/roster/shifts/${id}/assign`,{method:'POST',body:{worker_id}});await showAttendance();notify('Worker assigned.')}catch(e){notify(e.message,'error')}});
 document.querySelectorAll('[data-attend]').forEach(s=>s.onchange=async()=>{try{await api(`/roster/assignments/${s.dataset.attend}/attendance`,{method:'PATCH',body:{attendance_status:s.value}});await showAttendance();notify('Individual attendance confirmation saved.')}catch(e){notify(e.message,'error')}});
 document.querySelectorAll('[data-unassign]').forEach(b=>b.onclick=async()=>{try{await api(`/roster/assignments/${b.dataset.unassign}`,{method:'DELETE'});await showAttendance();notify('Unconfirmed assignment removed.')}catch(e){notify(e.message,'error')}});
 document.querySelectorAll('[data-cancel-shift]').forEach(b=>b.onclick=()=>inAppConfirm('Cancel this shift?','The shift will be marked cancelled. Its assignments and audit records will be retained.',async()=>{await api(`/roster/shifts/${b.dataset.cancelShift}/cancel`,{method:'POST'});await showAttendance();notify('Shift cancelled.')}));
}
function ppeTop(){return `<div class="module-tabs" role="group" aria-label="PPE workspace">${[['stock','Stock & Catalogue'],['requests','Requests & Issuance'],['movements','Movements & Returns']].map(([id,t])=>`<button class="${constructionState.ppeTab===id?'primary':'outline'}" data-ppe-tab="${id}">${t}</button>`).join('')}</div>`}
function ppeKey(){return (globalThis.crypto?.randomUUID?.()||`oi-${Date.now()}-${Math.random().toString(36).slice(2)}`);}
async function showPPE(){
 const [items,stores,stock,requests,movements,returns,ppeWorkers]=await Promise.all([...['/ppe/items','/ppe/stores','/ppe/stock','/ppe/requests','/ppe/movements','/ppe/returns/queue'].map(p=>api(p)),can('view_workers')?api('/workers?active_only=true'):Promise.resolve([])]);
 const iopt=constructionOptions(items.filter(x=>x.active),'id','name','Select PPE item');
 const sopt=constructionOptions(stores.filter(x=>x.active),'id','name','Select store');
 const gopt=constructionOptions(allGroups(),'id','name','Select group');
 let content='';
 if(constructionState.ppeTab==='stock'){
   content='<div class="kpis">'+kpi('Stock positions',stock.length,'▣')+kpi('Low / out of stock',stock.filter(x=>x.available<=x.reorder_level).length,'!','#fbbf24')+kpi('Reserved units',stock.reduce((n,x)=>n+x.reserved,0),'▤')+kpi('Quarantined units',stock.reduce((n,x)=>n+x.quarantined,0),'◇','#fb7185')+'</div>';
   content+=section('PPE stock by store',stock.length?table(['Store','Item','Size','On hand','Reserved','Quarantined','Available','Status'],stock.map(r=>`<tr><td>${esc(r.store_name)}</td><td>${esc(r.name)}</td><td>${esc(r.size||'–')}</td><td>${r.on_hand}</td><td>${r.reserved}</td><td>${r.quarantined}</td><td>${r.available}</td><td><span class="tag ${r.available<=0?'bad':r.available<=r.reorder_level?'warning':'good'}">${r.available<=0?'Out':r.available<=r.reorder_level?'Low':'Available'}</span></td></tr>`)):blank('No stock transactions','Create an item and store, then receive stock.'));
   if(can('manage_ppe_catalog'))content+='<div class="two-column section">'+section('Create PPE item',`<form id="ppe-new-item" class="module-form vertical"><label>SKU<input name="sku" required maxlength="60"></label><label>Item name<input name="name" required maxlength="140"></label><label>Category<input name="category" value="General PPE" maxlength="80"></label><label>Size<input name="size" maxlength="40"></label><label>Unit<input name="unit" value="each" maxlength="20"></label><label>Reorder level<input name="reorder_level" type="number" min="0" value="5"></label><button class="primary" type="submit">Add item</button></form>`)+section('Create site store',`<form id="ppe-new-store" class="module-form vertical"><label>Store name<input name="name" required maxlength="100" placeholder="Main Site Store"></label><label>Associated group (optional)<select name="group_id">${constructionOptions(allGroups(),'id','name','Shared store')}</select></label><button class="primary" type="submit">Add store</button></form>` )+'</div>';
   if(can('receive_ppe'))content+=section('Receive PPE into stock',`<form id="ppe-receive" class="module-form"><label>Store<select name="store_id" required>${sopt}</select></label><label>Item<select name="item_id" required>${iopt}</select></label><label>Quantity<input name="quantity" type="number" min="1" required></label><label>Delivery / receipt reference<input name="note" required maxlength="300" placeholder="Delivery reference and inspection"></label><button class="primary" type="submit">Record receipt</button></form>`);
 }else if(constructionState.ppeTab==='requests'){
   if(can('request_ppe'))content+=section('Request PPE',`<form id="ppe-request" class="module-form"><label>Store<select name="store_id" required>${sopt}</select></label><label>Item<select name="item_id" required>${iopt}</select></label><label>Operational group<select name="group_id" required>${gopt}</select></label>${can('view_workers')?`<label>Individual recipient (optional)<select name="worker_id">${constructionOptions(ppeWorkers,'id','display_name','Crew / shared issue')}</select></label>`:''}<label>Quantity<input name="quantity" type="number" min="1" required></label><label>Needed by<input name="needed_by" type="date" value="${today()}"></label><label>Reason<input name="reason" maxlength="300" placeholder="Activity / PPE requirement"></label><button class="primary" type="submit">Submit PPE request</button></form><div id="ppe-availability" class="notice">Choose a store and item to check available stock before approval.</div>`);
   content+=section('PPE requests',requests.length?table(['Request','Item / store','Quantity','Recipient','Availability','Status','Action'],requests.map(r=>{const eligible=r.status==='pending'&&r.available_now>=r.quantity;let actions='';if(can('approve_ppe')&&r.status==='pending')actions=`<button class="outline small" data-ppe-action="approve" data-id="${r.id}" ${eligible?'':'disabled'}>Approve</button> <button class="outline small" data-ppe-action="reject" data-id="${r.id}">Reject</button>`;if(can('issue_ppe')&&r.status==='approved')actions=`<button class="primary small" data-ppe-action="issue" data-id="${r.id}">Issue</button>`;if(can('approve_ppe')&&['pending','approved'].includes(r.status))actions+=` <button class="outline small" data-ppe-action="cancel" data-id="${r.id}">Cancel</button>`;
   return `<tr><td>#${r.id}</td><td>${esc(r.item_name)}<div class="small-text">${esc(r.store_name)}</div></td><td>${r.quantity}</td><td>${esc(r.worker_name||state.groups.find(x=>x.id===r.group_id)?.name||'–')}</td><td><span class="tag ${r.available_now<r.quantity?'bad':'good'}">${r.available_now<r.quantity?'Shortage':'Stock available'}</span></td><td>${esc(r.status)}</td><td>${actions}</td></tr>`})):blank('No PPE requests','Submit requests to track stock requirements.'));
 }else{
   const issued=requests.filter(r=>r.status==='issued');
   const eligible=issued.filter(r=>r.returned_quantity<r.quantity);
   content+=section('Issued PPE - return eligibility',issued.length?table(['Request','Item / Store','Issued','Returned','Still held','State'],issued.map(r=>`<tr><td>#${r.id}</td><td>${esc(r.item_name)} <div class="small-text">${esc(r.store_name)}</div></td><td>${r.quantity}</td><td>${r.returned_quantity}</td><td>${r.quantity-r.returned_quantity}</td><td><span class="tag ${r.quantity===r.returned_quantity?'good':'warning'}">${r.quantity===r.returned_quantity?'Fully returned':'Issued'}</span></td></tr>`)):blank('No issued PPE','Issued requests will appear here before any returns are processed.'));
   if(can('receive_ppe'))content+=section('Record a PPE return',`<form class="module-form" id="ppe-return"><label>Issued request<select name="request_id" required>${constructionOptions(eligible.map(r=>({id:r.id,name:`#${r.id} · ${r.item_name} · ${r.quantity-r.returned_quantity} outstanding`})),'id','name','Choose issued PPE')}</select></label><label>Quantity<input type="number" name="quantity" min="1" required></label><label class="module-wide">Return reason and condition<input name="note" required maxlength="300" placeholder="Condition / reason for return"></label><button class="primary" type="submit">Record to quarantine</button></form><p class="small-text">Returned PPE is quarantined and unavailable for issue until an authorised inspection releases it.</p>`);
   content+=section('Returned PPE - inspection and stock release',returns.length?table(['Return','Issued request','PPE / Store','Returned','Released','Awaiting inspection','Status','Stock release'],returns.map(r=>{
     const pending=r.pending_quantity;
     return `<tr><td>#${r.id}<div class="small-text">${esc(r.returned_at.slice(0,16).replace('T',' '))}</div></td><td>#${r.request_id}</td><td>${esc(r.item_name)}<div class="small-text">${esc(r.store_name)}</div></td><td>${r.quantity_returned}</td><td>${r.quantity_released}</td><td>${pending}</td><td><span class="tag ${pending===0?'good':'warning'}">${esc(r.status.replaceAll('_',' '))}</span></td><td>${can('inspect_ppe')&&pending?`<form class="return-release-form" data-return-release="${r.id}"><label>Units<input name="quantity" type="number" min="1" max="${pending}" value="${pending}" required></label><label>Inspection findings<input name="note" required maxlength="300" placeholder="Fit for reuse / inspected"></label><button class="primary small" type="submit">Release stock</button></form>`:pending?'Awaiting authorised inspection':'Released to available stock'}</td></tr>`;
   })):blank('No returned PPE','Recorded returns will appear here before and after inspection.'));
   content+=section('Movement history - receipts, issues, returns and releases',movements.length?table(['Time (UTC)','Request','Store','Item','Movement','Quantity','On hand after','Quarantined after','Details'],movements.map(m=>`<tr><td>${esc(m.at.slice(0,16).replace('T',' '))}</td><td>${m.request_id?'#'+m.request_id:'–'}</td><td>${esc(stores.find(x=>x.id===m.store_id)?.name||m.store_id)}</td><td>${esc(m.item_name)}</td><td><span class="tag ${m.type==='inspection_release'?'good':m.type==='return_quarantine'?'warning':''}">${esc(m.type.replaceAll('_',' '))}</span></td><td>${m.quantity}</td><td>${m.balance_after}</td><td>${m.quarantined_after}</td><td>${esc(m.note||'–')}</td></tr>`)):blank('No stock movements','All receipt, issue, return and inspection release movements will appear here.'));

 }
 el('page').innerHTML='<div class="section-title"><h2>PPE Management</h2><p>Catalogue, store stock, requests, authorised issuance and traceable movements</p></div>'+ppeTop()+content;
 document.querySelectorAll('[data-ppe-tab]').forEach(b=>b.onclick=()=>{constructionState.ppeTab=b.dataset.ppeTab;showPPE().catch(e=>notify(e.message,'error'))});
 if(el('ppe-new-item'))constructionSubmit(el('ppe-new-item'),d=>api('/ppe/items',{method:'POST',body:{...d,reorder_level:Number(d.reorder_level)}}),()=>showPPE());
 if(el('ppe-new-store'))constructionSubmit(el('ppe-new-store'),d=>api('/ppe/stores',{method:'POST',body:{...d,group_id:d.group_id?Number(d.group_id):null}}),()=>showPPE());
 if(el('ppe-receive'))constructionSubmit(el('ppe-receive'),d=>api('/ppe/stock/receive',{method:'POST',body:{...d,store_id:Number(d.store_id),item_id:Number(d.item_id),quantity:Number(d.quantity),idempotency_key:ppeKey()}}),()=>showPPE());
 if(el('ppe-request')){
  constructionSubmit(el('ppe-request'),d=>api('/ppe/requests',{method:'POST',body:{...d,store_id:Number(d.store_id),item_id:Number(d.item_id),group_id:Number(d.group_id),worker_id:d.worker_id?Number(d.worker_id):null,quantity:Number(d.quantity),needed_by:d.needed_by||null}}),()=>showPPE());
  const check=()=>{const form=el('ppe-request');if(!form)return;const d=constructionFields(form);const row=stock.find(s=>s.item_id===Number(d.item_id)&&s.store_id===Number(d.store_id));const available=row?.available??0;const requested=Number(d.quantity)||0;const badge=el('ppe-availability');badge.className='notice '+(requested>available?'shortage-notice':'');badge.textContent=`Available: ${available}; requested: ${requested}. ${requested>available?'Insufficient stock - approval will be blocked.':'Approval depends on current availability.'}`;};
  ['store_id','item_id','quantity'].forEach(n=>el('ppe-request').elements[n].addEventListener('change',check));check();
 }
 document.querySelectorAll('[data-ppe-action]').forEach(b=>b.onclick=async()=>{const action=b.dataset.ppeAction;
  const process=async()=>{await api(`/ppe/requests/${b.dataset.id}/action`,{method:'POST',body:{action,...(action==='issue'?{idempotency_key:ppeKey()}:{})}});await showPPE();notify('PPE request updated.');};
  if(action==='issue'){inAppConfirm('Confirm PPE handover','Confirm the PPE has physically been issued to the recipient. This records an auditable stock movement.',process);return;}
  try{await process()}catch(e){notify(e.message,'error')}
 });
 if(el('ppe-return'))constructionSubmit(el('ppe-return'),d=>api('/ppe/returns',{method:'POST',body:{...d,request_id:Number(d.request_id),quantity:Number(d.quantity),idempotency_key:ppeKey()}}),()=>showPPE());
 document.querySelectorAll('[data-return-release]').forEach(form=>constructionSubmit(form,d=>api(`/ppe/returns/${form.dataset.returnRelease}/release`,{method:'POST',body:{quantity:Number(d.quantity),note:d.note,idempotency_key:ppeKey()}}),()=>showPPE()));
}



/* v0.5.3 - protected worker certifications and evidence library */
const certificationUI={all:[],workers:[],search:'',expiry:'all',includeArchived:false};
function certificateExpiryStatus(row){
 const map={expired:['Expired','bad'],expiring_30_days:['Expires within 30 days','warning'],expiring_60_days:['Expires within 60 days','warning'],current:['Current','good'],no_expiry_recorded:['No expiry specified',''],archived:['Archived','']};
 const [label,style]=map[row.expiry_status]||['Unknown',''];
 return `<span class="tag ${style}">${esc(label)}</span>`;
}
function certificateVerification(row){
 const map={pending:['Pending review','warning'],verified:['Verified','good'],rejected:['Rejected','bad']};
 const [label,style]=map[row.verification_status]||['Unknown',''];
 return `<span class="tag ${style}">${esc(label)}</span>`;
}
function certificateWorkerOptions(selected){
 const items=certificationUI.workers;
 return '<option value="">Choose worker</option>'+items.map(w=>`<option value="${w.id}" ${String(selected||'')===String(w.id)?'selected':''}>${esc(w.worker_ref)} · ${esc(w.display_name)}</option>`).join('');
}
function certificateOpenEditor(row=null){
 const form=el('certificate-edit-form');form.reset();form.dataset.certId=row?String(row.id):'';
 el('certificate-edit-title').textContent=row?'Edit certification':'Record worker certification';
 form.elements.worker_id.innerHTML=certificateWorkerOptions(row?.worker_id);
 form.elements.worker_id.disabled=!!row;
 for(const key of ['certificate_type','certificate_number','issuing_body','issued_on','expires_on','notes'])form.elements[key].value=row?.[key]||'';
 el('certificate-active-control').hidden=!row;
 form.elements.active.checked=row?.active??true;
 el('certificate-edit-dialog').showModal();
}
async function certificateOpenEvidence(row){
 const list=await api(`/certifications/${row.id}/evidence`);
 const canUpload=can('manage_certifications')&&row.active;
 const canDownload=can('download_certifications');
 const body=list.length?table(['Uploaded','Document','Size','Actions'],list.map(f=>`<tr>
   <td>${esc(f.uploaded_at.slice(0,16).replace('T',' '))}</td><td>${esc(f.name)}</td><td>${(f.size_bytes/1024/1024).toFixed(2)} MB</td>
   <td>${canDownload?`<a target="_blank" rel="noopener noreferrer" href="/api/certifications/${row.id}/evidence/${f.id}/file">View</a> · <a href="/api/certifications/${row.id}/evidence/${f.id}/file?download=true">Download</a>`:'Restricted'}</td></tr>`)):
   blank('No evidence uploaded','Upload an authorised certificate PDF or image to begin verification.');
 el('certificate-evidence-list').innerHTML=body;
 el('certificate-evidence-title').textContent=`Evidence - ${row.certificate_type}`;
 el('certificate-evidence-help').textContent=`Worker: ${row.worker_name} · PDF, PNG or JPEG up to 10 MB. New evidence resets verification to pending.`;
 const form=el('certificate-upload-form');form.hidden=!canUpload;form.dataset.certId=String(row.id);form.reset();
 el('certificate-evidence-dialog').showModal();
}
async function showCertifications(){
 const [rows,workers]=await Promise.all([api('/certifications?include_archived=true'),can('view_workers')?api('/workers'):Promise.resolve([])]);
 certificationUI.all=rows;
 certificationUI.workers=workers;
 const visible=rows.filter(r=>(certificationUI.includeArchived||r.active)&&
   (certificationUI.expiry==='all'||r.expiry_status===certificationUI.expiry)&&
   (!certificationUI.search||[r.worker_name,r.worker_ref,r.certificate_type,r.issuing_body,r.certificate_number].some(v=>String(v||'').toLowerCase().includes(certificationUI.search))));
 const active=rows.filter(r=>r.active);
 const soon=active.filter(r=>['expiring_30_days','expiring_60_days'].includes(r.expiry_status)).length;
 const expired=active.filter(r=>r.expiry_status==='expired').length;
 const noEvidence=active.filter(r=>!r.evidence_count).length;
 const filtered=visible.length?table(['Worker','Certification','Issuer / Reference','Issued / Expires','Expiry','Review','Evidence','Actions'],visible.map(r=>`<tr>
 <td><strong>${esc(r.worker_name)}</strong><div class="small-text">${esc(r.worker_ref)}</div></td>
 <td><strong>${esc(r.certificate_type)}</strong>${r.notes?`<div class="small-text">${esc(r.notes.slice(0,80))}</div>`:''}</td>
 <td>${esc(r.issuing_body||'—')}<div class="small-text">${esc(r.certificate_number||'—')}</div></td>
 <td>${esc(r.issued_on||'—')}<div class="small-text">Expires: ${esc(r.expires_on||'Not specified')}</div></td>
 <td>${certificateExpiryStatus(r)}</td><td>${certificateVerification(r)}</td>
 <td>${r.evidence_count} document(s)</td>
 <td class="certificate-actions"><button type="button" class="outline small" data-cert-evidence="${r.id}">Evidence</button>
 ${can('manage_certifications')?`<button type="button" class="outline small" data-cert-edit="${r.id}">Edit</button>`:''}
 ${state.user.role==='admin'&&r.active?`<button type="button" class="outline small" data-cert-review="${r.id}">Review</button>`:''}</td></tr>`)):
   blank('No matching certifications','Add a worker qualification or change the current filters.');
 el('page').innerHTML=`<div class="section-title"><h2>Certifications & Competency</h2><p>Private employee qualification records, evidence documents, expiry monitoring and administrator verification</p></div>
 <div class="kpis">${kpi('Active certificates',active.length,'▣','#38bdf8')}${kpi('Expiring in 60 days',soon,'◷','#fbbf24')}${kpi('Expired',expired,'!','#fb7185')}${kpi('Missing evidence',noEvidence,'▤','#a78bfa')}</div>
 <div class="panel certificate-toolbar"><div class="certificate-filterbar">
 <label>Search worker or certificate<input id="cert-search" type="search" placeholder="Name, reference, category or issuer" value="${esc(certificationUI.search)}"></label>
 <label>Expiry status<select id="cert-expiry"><option value="all">All statuses</option><option value="current">Current</option><option value="expiring_30_days">Expiring within 30 days</option><option value="expiring_60_days">Expiring in 31–60 days</option><option value="expired">Expired</option><option value="no_expiry_recorded">No expiry specified</option><option value="archived">Archived</option></select></label>
 <label class="certificate-check"><input id="cert-archived" type="checkbox" ${certificationUI.includeArchived?'checked':''}> Include archived</label>
 ${can('manage_certifications')?'<button type="button" id="cert-create" class="primary">+ Add certification</button>':''}</div>
 <p class="small-text">Dates and verification are separate: a certificate may be unexpired but not yet verified. Expiry notifications are informational and do not replace competency checks.</p></div>
 ${section('Worker certifications',filtered,'Uploaded documents are only available to authorised users; no documents are publicly linked.')}`;
 el('cert-expiry').value=certificationUI.expiry;
 el('cert-search').onchange=e=>{certificationUI.search=e.target.value.trim().toLowerCase();showCertifications().catch(x=>notify(x.message,'error'))};
 el('cert-expiry').onchange=e=>{certificationUI.expiry=e.target.value;showCertifications().catch(x=>notify(x.message,'error'))};
 el('cert-archived').onchange=e=>{certificationUI.includeArchived=e.target.checked;showCertifications().catch(x=>notify(x.message,'error'))};
 el('cert-create')?.addEventListener('click',()=>{if(!certificationUI.workers.length){notify('No worker directory records available. Add a worker under Attendance & Shifts first.','error');return;}certificateOpenEditor()});
 document.querySelectorAll('[data-cert-evidence]').forEach(b=>b.onclick=()=>certificateOpenEvidence(rows.find(r=>r.id===Number(b.dataset.certEvidence))).catch(e=>notify(e.message,'error')));
 document.querySelectorAll('[data-cert-edit]').forEach(b=>b.onclick=()=>certificateOpenEditor(rows.find(r=>r.id===Number(b.dataset.certEdit))));
 document.querySelectorAll('[data-cert-review]').forEach(b=>b.onclick=()=>{const row=rows.find(r=>r.id===Number(b.dataset.certReview));const form=el('certificate-verify-form');form.dataset.certId=String(row.id);form.elements.verification_status.value=row.verification_status;el('certificate-verify-title').textContent=`Review ${row.certificate_type}`;el('certificate-verify-dialog').showModal()});
}
function wireCertificationDialogs(){
 el('certificate-edit-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget,id=form.dataset.certId;
  const value=name=>form.elements[name].value;
  const body={certificate_type:value('certificate_type'),certificate_number:value('certificate_number'),issuing_body:value('issuing_body'),issued_on:value('issued_on')||null,expires_on:value('expires_on')||null,notes:value('notes')};
  if(id)body.active=form.elements.active.checked;
  else body.worker_id=Number(value('worker_id'));
  try{const result=await api('/certifications'+(id?'/'+id:''),{method:id?'PATCH':'POST',body});el('certificate-edit-dialog').close();await showCertifications();notify(id?'Certification updated; verification reset pending.':'Certification saved. Upload supporting evidence for admin review.');
   if(!id)await certificateOpenEvidence(result);
  }catch(e){notify(e.message,'error')}
 };
 el('certificate-upload-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget,file=form.elements.file.files[0];if(!file)return;
  if(file.size>10*1024*1024){notify('Maximum certificate size is 10 MB.','error');return;}
  const data=new FormData();data.append('file',file);
  const button=form.querySelector('button[type=submit]');button.disabled=true;
  try{await api(`/certifications/${form.dataset.certId}/evidence`,{method:'POST',body:data,form:true});el('certificate-evidence-dialog').close();await showCertifications();notify('Certificate evidence stored privately. Review is pending.');}
  catch(e){notify(e.message,'error')}finally{button.disabled=false}
 };
 el('certificate-verify-form').onsubmit=async event=>{
  event.preventDefault();const form=event.currentTarget;
  try{await api(`/certifications/${form.dataset.certId}/review`,{method:'POST',body:{verification_status:form.elements.verification_status.value}});
   el('certificate-verify-dialog').close();await showCertifications();notify('Certification review updated.');}
  catch(e){notify(e.message,'error')}
 };
}

(async()=>{attachGlobal();setInterval(()=>{if(state.user){refreshMonitorBadge();if(state.page==='monitor'&&document.visibilityState==='visible')showMonitor().catch(()=>{})}},12000);try{let u=await api('/auth/me');await startApp(u)}catch{setShell(false)}})();


// v0.6.0.3 - visual module permissions with an optional precise Advanced mode.
// These modules cover the actual backend permission catalogue. Platform-wide
// administration (accounts and connector configuration) remains admin-only.
const ROLE_MODULES=[
 {id:'overview',name:'Overview & Executive Dashboard',levels:[['No access',[]],['View',['view_dashboard']]]},
 {id:'exceptions',name:'Exceptions Management',levels:[['No access',[]],['View',['view_exceptions']],['Operate',['view_exceptions','edit_exceptions']],['Manage',['view_exceptions','edit_exceptions','confirm_attendance']]]},
 {id:'imports',name:'Attendance Data Entry & Imports',levels:[['No access',[]],['View settings',['view_settings']],['Enter reports',['view_settings','enter_attendance']],['Manage imports',['view_settings','enter_attendance','import_attendance']]]},
 {id:'safety',name:'Safety Alerts',levels:[['No access',[]],['View',['view_safety']],['Manage',['view_safety','manage_alerts']]]},
 {id:'reports',name:'Reporting & Analytics',levels:[['No access',[]],['View',['view_reports']],['Generate',['view_reports','generate_reports']],['Manage reports',['view_reports','generate_reports','download_reports']]]},
 {id:'monitor',name:'WhatsApp Intelligence',levels:[['No access',[]],['View monitor',['view_monitor']],['Control monitor',['view_monitor','control_monitor']]]},
 {id:'settings',name:'Operational Settings',levels:[['No access',[]],['View',['view_settings']],['Manage groups',['view_settings','manage_groups']],['Manage all',['view_settings','manage_groups','manage_plans']]]},
 {id:'audit',name:'Audit History',levels:[['No access',[]],['View & export',['view_audit']]]}
];
const ADMIN_ROLE_AREAS=['Access Centre - accounts, roles and active sessions','Integration Centre - connector configuration','System Health - maintenance, backups and release management'];
function roleClosure(perms,deps){
 const s=new Set(perms);let change=true;
 while(change){change=false;for(const [action,required] of Object.entries(deps||{})){
  if(s.has(action)&&!s.has(required)){s.add(required);change=true;}
 }}
 return s;
}
function removeDependents(perms,deps){
 const s=new Set(perms);let change=true;
 // If a prerequisite is removed, remove all dependent actions too.
 while(change){change=false;for(const [action,required] of Object.entries(deps||{})){
  if(s.has(action)&&!s.has(required)){s.delete(action);change=true;}
 }}return s;
}
function roleModuleMarkup(selected,catalog){
 return ROLE_MODULES.map(mod=>{
  const own=new Set(mod.levels.flatMap(x=>x[1]));
  const matches=mod.levels.findIndex(x=>x[1].length=== [...own].filter(p=>selected.has(p)).length && x[1].every(p=>selected.has(p)));
  const label=matches<0?'Custom (advanced)':mod.levels[matches][0];
  const options=mod.levels.map((l,i)=>`<option value="${i}" ${matches===i?'selected':''}>${esc(l[0])}</option>`).join('');
  return `<div class="role-module" data-role-module="${mod.id}"><div class="role-module-info"><strong>${esc(mod.name)}</strong><small>${[...own].filter(p=>selected.has(p)).length} enabled action(s)${mod.sensitive?' · Confidential employee data':''}</small></div><select class="role-module-level" data-module="${mod.id}" aria-label="Access level for ${esc(mod.name)}">${matches<0?`<option value="custom" selected>Custom (advanced)</option>`:''}${options}</select></div>`;
 }).join('');
}
function rolePresets(catalog){
 const base=catalog.role_defaults||{};
 return [
  {id:'blank',name:'Start with no access',perms:[]},
  {id:'viewer',name:'Viewer',perms:base.viewer||[]},
  {id:'operator',name:'Operator',perms:base.operator||[]},
  {id:'manager',name:'Manager',perms:base.manager||[]},
  {id:'hr',name:'HR Manager',perms:['view_workers','view_certifications','manage_certifications','download_certifications','view_employee_hub_basic','view_employee_hub','manage_employee_hub','manage_employee_documents','download_employee_documents','archive_employee_documents','view_hr_lifecycle','manage_hr_lifecycle','approve_leave','request_leave','view_tasks','create_tasks']},
  {id:'hr-auditor',name:'HR Auditor',perms:['view_employee_hub_basic','view_employee_hub','download_employee_documents','view_certifications','download_certifications']},
  {id:'supervisor',name:'Site Supervisor',perms:['view_dashboard','view_workers','view_roster','mark_shift_attendance','manage_roster','view_exceptions','edit_exceptions','view_safety','manage_alerts','view_reports','view_tasks','create_tasks']},
  {id:'inventory',name:'Inventory Manager',perms:['view_ppe','request_ppe','receive_ppe','approve_ppe','issue_ppe','manage_ppe_catalog','inspect_ppe','view_workers']}
 ];
}
function wireRoleVisualBuilder(form,catalog){
 const deps=catalog.dependencies||{};
 let selected=new Set();
 const advanced=form.querySelector('#platform-role-advanced');
 const modulesBox=form.querySelector('#role-modules');
 const preview=form.querySelector('#role-access-preview');
 const options=form.querySelector('#role-start-template');
 const presets=rolePresets(catalog);
 function draw(){
  const listed=new Set(Object.keys(catalog.labels));
  modulesBox.innerHTML=roleModuleMarkup(selected,catalog);
  const enabled=[...selected].filter(p=>listed.has(p));
  preview.innerHTML=`<strong>${enabled.length} permissions selected</strong><p class="small-text">${ROLE_MODULES.filter(m=>m.levels.flatMap(x=>x[1]).some(p=>selected.has(p))).length} application areas enabled. Account administration remains Admin-only.</p>${enabled.includes('view_employee_hub')?'<p class="role-sensitive-note">⚠ Includes confidential HR access. Only assign to authorised staff.</p>':''}`;
  form.querySelectorAll('.platform-permission').forEach(input=>{input.checked=selected.has(input.value);});
  modulesBox.querySelectorAll('.role-module-level').forEach(select=>select.onchange=()=>{
   const mod=ROLE_MODULES.find(m=>m.id===select.dataset.module);if(!mod||select.value==='custom')return;
   const all=mod.levels.flatMap(x=>x[1]);
   // Preserve other modules, remove this module's old actions, apply new level.
   all.forEach(p=>selected.delete(p));
   mod.levels[Number(select.value)][1].forEach(p=>selected.add(p));
   if(Number(select.value)===0){selected=removeDependents(selected,deps)}
   else{selected=roleClosure(selected,deps)}
   draw();
  });
 }
 advanced.onchange=e=>{
  if(!e.target.matches('.platform-permission'))return;
  const key=e.target.value;
  if(e.target.checked){selected.add(key);selected=roleClosure(selected,deps)}
  else{selected.delete(key);selected=removeDependents(selected,deps)}
  draw();
 };
 options.onchange=()=>{const preset=presets.find(p=>p.id===options.value);if(!preset)return;selected=roleClosure(preset.perms,deps);draw();};
 form.roleGetPermissions=()=>[...selected].sort();
 form.roleSetPermissions=perms=>{selected=new Set(perms);options.value='blank';draw();};
 form.roleReset=()=>{selected=new Set();options.value='blank';advanced.open=false;draw();};
 draw();
}

// v0.6.0 enterprise administration centre, admin-only API-backed screens.
async function showAccessCentre(){
 const [org,roles,users,sessions,catalog,assignments]=await Promise.all([
  api('/platform/organisation'),api('/platform/roles'),api('/users'),api('/platform/sessions'),api('/permissions/catalog'),api('/platform/user-roles')]);
 // Reuse the existing user-permission catalogue and account management controls.
 state.permissionsCatalog=catalog;state.accountUsers=users;
 const available=Object.entries(catalog.labels);
 const roleOptions='<option value="">Default role permissions</option>'+roles.map(r=>`<option value="${r.id}">${esc(r.name)}</option>`).join('');
 const roleTable=roles.length?table(['Role','Capabilities','Assigned','Actions'],roles.map(r=>`<tr><td>${esc(r.name)}</td><td>${r.permissions.length}</td><td>${r.assigned_users}</td><td><div class="account-actions"><button class="outline small platform-role-edit" data-id="${r.id}">Edit</button><button class="outline small platform-role-duplicate" data-id="${r.id}">Duplicate</button><button class="outline small platform-role-delete" data-id="${r.id}" ${r.assigned_users?'disabled':''}>Delete</button></div></td></tr>`)):blank('No custom roles','Create a named permissions template to assign it to a user.');
 const accounts=users.filter(u=>u.role!=='admin');
 const assigned=Object.fromEntries(assignments.map(a=>[a.user_id,a.role_id]));
 const sessionsRows=sessions.map(s=>`<tr><td>${esc(s.username)}</td><td>${esc(s.expires_at.slice(0,16))} UTC</td><td><button class="outline small platform-revoke" data-id="${s.id}" ${s.user_id===state.user.id?'disabled':''}>Revoke</button></td></tr>`);
 el('page').innerHTML=`<div class="section">${section('Organisation',`<p><strong>${esc(org.name)}</strong> (${esc(org.slug)})</p><p class="small-text">${esc(org.message)}</p><form id="platform-org-form" class="platform-inline"><label>Organisation name<input name="name" value="${esc(org.name)}" required maxlength="160"></label><button class="primary" type="submit">Save name</button></form>`,'Customer isolation remains disabled in this local single-organisation preview')}</div>
 <div class="section">${section('Custom access roles',`<p class="small-text">Roles apply to non-administrator accounts. Standard roles are Admin, Manager, Operator and Viewer. Edit custom roles at any time. Updating a role updates its assigned users and ends their active sessions.</p>${roleTable}<form id="platform-role-form"><div class="platform-inline"><label>Role name<input name="name" minlength="3" maxlength="90" required placeholder="e.g. Inventory Manager"></label><button class="primary" id="platform-role-submit" type="submit">Create role</button><button class="outline" id="platform-role-cancel" type="button" hidden>Cancel editing</button></div><p class="small-text" id="platform-role-edit-note" aria-live="polite"></p><div class="role-builder-intro"><label>Start from a role template<select id="role-start-template">${rolePresets(catalog).map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('')}</select></label><p class="small-text">Pick an access level for each module. Changing a level automatically includes the required view permissions.</p></div><div id="role-modules" class="role-modules" aria-label="Module access levels"></div><details id="platform-role-advanced" class="role-advanced"><summary>Advanced permissions - customise individual actions</summary><p class="small-text">Useful for non-standard access combinations. Permission dependencies are resolved automatically.</p><div class="platform-permissions">${available.map(([key,label])=>`<label><input type="checkbox" value="${esc(key)}" class="platform-permission">${esc(label)}</label>`).join('')}</div></details><div class="role-preview" id="role-access-preview" role="status"></div><div class="role-admin-note"><strong>Platform administration (Admin only)</strong><ul>${ADMIN_ROLE_AREAS.map(x=>`<li>${esc(x)}</li>`).join('')}</ul></div></form>`,'Role permissions are validated on the server')}</div>
 <div class="section">${section('Assign role to existing account',`<p class="small-text">Changing a role ends that account's existing sessions.</p><p class="small-text">Current assignments: ${accounts.map(u=>`${esc(u.username)}: ${esc(roles.find(r=>r.id===assigned[u.id])?.name||'Default')}`).join(' · ')}</p><form id="platform-assign-form" class="platform-inline"><label>User<select name="user_id" required>${accounts.map(u=>`<option value="${u.id}">${esc(u.username)} (${esc(u.role)})</option>`).join('')}</select></label><label>Custom role<select name="role_id">${roleOptions}</select></label><button class="primary" type="submit" ${!accounts.length?'disabled':''}>Assign</button></form>`,'Manage standard roles and individual permissions in System users below')}</div>
 <div class="section">${section('Invite new user',`<p class="small-text">Invite links expire after 24 hours. Tokens are shown once and are not emailed automatically.</p><form id="platform-invite-form" class="platform-inline"><label>Username<input name="username" required minlength="3" maxlength="80"></label><label>Custom role<select name="role_id">${roleOptions}</select></label><button class="primary" type="submit">Create invitation</button></form>`,'Share the invitation secret privately')}</div>
 <div class="section">${section('Active sessions',sessionsRows.length?table(['Account','Expires','Action'],sessionsRows):blank('No active sessions'),'Administrators may revoke other users; sign out to end your own session')}</div>
 <div class="section" id="access-users-section">${section('System users & individual permissions',accountManagement(users),'Search all accounts, change user roles, manage access and edit individual permissions. Administrator permissions remain fixed.')}</div>`;
 wireAccountManagement(users,showAccessCentre);
 el('platform-org-form').onsubmit=async e=>{e.preventDefault();try{const r=await api('/platform/organisation',{method:'PATCH',body:{name:e.target.elements.name.value}});notify('Organisation name updated: '+r.name);await showAccessCentre()}catch(x){notify(x.message,'error')}};
 const roleForm=el('platform-role-form');
 wireRoleVisualBuilder(roleForm,catalog);
 const stopEditingRole=()=>{
  roleForm.dataset.editRoleId='';roleForm.reset();roleForm.roleReset();
  el('platform-role-submit').textContent='Create role';el('platform-role-cancel').hidden=true;
  el('platform-role-edit-note').textContent='';
 };
 el('platform-role-cancel').onclick=stopEditingRole;
 document.querySelectorAll('.platform-role-duplicate').forEach(button=>button.onclick=()=>{
  const role=roles.find(r=>r.id===Number(button.dataset.id));if(!role)return;
  stopEditingRole();roleForm.elements.name.value=(role.name+' Copy').slice(0,90);
  roleForm.roleSetPermissions(role.permissions);
  el('platform-role-edit-note').textContent='Duplicating '+role.name+'. Give the copy a distinct name before saving.';
  roleForm.scrollIntoView({behavior:'smooth',block:'center'});
 });
 document.querySelectorAll('.platform-role-edit').forEach(button=>button.onclick=()=>{
  const role=roles.find(r=>r.id===Number(button.dataset.id));if(!role)return;
  roleForm.dataset.editRoleId=String(role.id);roleForm.elements.name.value=role.name;
  const selected=new Set(role.permissions);
  roleForm.roleSetPermissions([...selected]);
  el('platform-role-submit').textContent='Save role changes';el('platform-role-cancel').hidden=false;
  el('platform-role-edit-note').textContent=`Editing ${role.name}. Changes affect ${role.assigned_users} assigned account(s) and revoke their sessions.`;
  roleForm.scrollIntoView({behavior:'smooth',block:'center'});roleForm.elements.name.focus();
 });
 roleForm.onsubmit=async e=>{
  e.preventDefault();const id=roleForm.dataset.editRoleId;
  const names=roleForm.roleGetPermissions();
  const body={name:roleForm.elements.name.value,permissions:names};
  if(id){
   const previous=roles.find(r=>r.id===Number(id));
   if(!previous)return;
   if(!await confirmInside('Update custom access role',`Save changes to ${previous.name}? ${previous.assigned_users} assigned account(s) will receive the updated permissions and will need to sign in again.`))return;
  }
  try{
   const r=await api(id?'/platform/roles/'+id:'/platform/roles',{method:id?'PUT':'POST',body});
   await showAccessCentre();notify(id?'Custom role updated: '+r.name:'Custom role created: '+r.name);
  }catch(x){notify(x.message,'error')}
 };
 el('platform-assign-form').elements.role_id.value=String(assigned[accounts[0]?.id]||'');
 el('platform-assign-form').elements.user_id.onchange=e=>{el('platform-assign-form').elements.role_id.value=String(assigned[Number(e.target.value)]||'')};
 el('platform-assign-form').onsubmit=async e=>{e.preventDefault();const userId=Number(e.target.elements.user_id.value),roleId=e.target.elements.role_id.value;if(!await confirmInside('Change access','Change the role and end existing sessions for this account?'))return;try{await api('/platform/users/'+userId+'/custom-role',{method:'PUT',body:{role_id:roleId?Number(roleId):null}});notify('User role assigned');await showAccessCentre()}catch(x){notify(x.message,'error')}};
 el('platform-invite-form').onsubmit=async e=>{e.preventDefault();const id=e.target.elements.role_id.value;try{const r=await api('/platform/invitations',{method:'POST',body:{username:e.target.elements.username.value,role_id:id?Number(id):null}});showAccountSecret('Invitation created',`Username: ${r.username}\nOne-time invitation token: ${r.invite_token}\nExpires after 24 hours. A new user may provide the token and their own password using the invitation API. Do not send via public channels.`);notify('One-time invitation created.')}catch(x){notify(x.message,'error')}};
 document.querySelectorAll('.platform-role-delete').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Delete custom role','Delete this unused role?'))return;try{await api('/platform/roles/'+b.dataset.id,{method:'DELETE'});await showAccessCentre();notify('Role deleted')}catch(x){notify(x.message,'error')}});
 document.querySelectorAll('.platform-revoke').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Revoke user session','End this session immediately?'))return;try{await api('/platform/sessions/'+b.dataset.id,{method:'DELETE'});await showAccessCentre();notify('Session revoked')}catch(x){notify(x.message,'error')}});
}
async function showBillingCentre(){
 const [org,plans,sub]=await Promise.all([api('/platform/organisation'),api('/platform/plans'),api('/platform/subscription')]);
 const planRows=plans.map(p=>`<tr><td><strong>${esc(p.name)}</strong></td><td>${p.max_employees===null?'Custom':p.max_employees}</td><td>${p.monthly_gbp_pence===null?'Quote':'£'+(p.monthly_gbp_pence/100).toFixed(2)}</td></tr>`);
 el('page').innerHTML=`<div class="section-title"><h2>Subscription & Billing</h2><p>Organisation-based price plans and employee usage tracking</p></div><div class="notice"><strong>No payment processor configured.</strong> Plans below are administrative previews, not payments or active customer subscriptions. No invoices or charges are created.</div>
 <div class="kpis">${kpi('Plan',sub.plan_label,'▣','#38bdf8')}${kpi('Active employees',sub.active_employees,'♙','#2dd4bf')}${kpi('Allowance',sub.max_employees??'Custom','▥','#a78bfa')}${kpi('Payment connection','Not set up','◉','#fbbf24')}</div>
 <div class="section">${section('Organisation subscription',`<p><strong>${esc(org.name)}</strong> · ${esc(sub.status)}</p><form id="platform-plan-form" class="platform-inline"><label>Preview plan<select name="plan_code">${plans.map(p=>`<option value="${p.code}" ${p.code===sub.plan_code?'selected':''}>${esc(p.name)}</option>`).join('')}</select></label><button class="primary" type="submit">Save plan preview</button></form>${sub.over_limit?'<div class="notice">Recorded active employees exceed the selected plan limit. Enforcement is not enabled in this preview.</div>':''}`,'Plan changes are logged, but not billed or enforced')}</div>
 <div class="section">${section('Proposed monthly plans',table(['Plan','Maximum active employees','Price per month (ex VAT)'],planRows),'Prices are proposals and may be changed before commercial launch')}</div>
 <div class="section">${section('Payment integration status','<p>Stripe integration, automated invoices, tax calculation, webhooks and customer self-service are not connected yet. Do not treat plan changes as paid subscriptions.</p>','Requires verified provider account and sandbox-to-production checks')}</div>`;
 el('platform-plan-form').onsubmit=async e=>{e.preventDefault();if(!await confirmInside('Save pricing preview','Change the locally recorded plan preview? This does not process a payment or change user access.'))return;try{await api('/platform/subscription',{method:'PATCH',body:{plan_code:e.target.elements.plan_code.value}});notify('Plan preview saved');await showBillingCentre()}catch(x){notify(x.message,'error')}};
}
async function showIntegrationsCentre(){
 const [overview,runs]=await Promise.all([api('/platform/integrations'),api('/platform/integrations/runs')]);
 const latest=runs.length?table(['When (UTC)','Source','Outcome','Added','Duplicate','Invalid'],runs.map(r=>`<tr><td>${esc(r.at.slice(0,16))}</td><td>${esc(r.source)}</td><td>${esc(r.status)}</td><td>${r.added}</td><td>${r.duplicates}</td><td>${r.invalid}</td></tr>`)):blank('No recorded sync runs','New imports will appear here. Existing historical records are preserved but not retroactively reconstructed.');
 el('page').innerHTML=`<div class="section-title"><h2>Integration & Synchronisation Centre</h2><p>Monitor source ingestion, duplicates and processing results</p></div>
 <div class="section">${section('Data connectors',table(['Connector','Status','Last successful run','Imported / duplicate'],overview.connectors.map(c=>`<tr><td><strong>${esc(c.label)}</strong></td><td>${esc(c.status)}</td><td>${esc(c.last_run_at?.slice(0,16)||'Not recorded')}</td><td>${esc(c.reports_imported??c.jobs??0)} / ${esc(c.duplicates??'-')}</td></tr>`)),'WhatsApp collector and authorised CSV imports are currently supported')}</div>
 <div class="section">${section('Recent synchronisation runs',latest,'Structured counts only - raw messages and credentials are never shown')}</div>
 <div class="notice">${esc(overview.note)} New future connectors (Teams, Slack and Microsoft 365) are not installed in this release.</div><div class="card-actions"><button id="platform-integrations-refresh" class="outline">Refresh status</button></div>`;
 el('platform-integrations-refresh').onclick=()=>showIntegrationsCentre().catch(x=>notify(x.message,'error'));
}


// Invitation activation is public only when holding the 256-bit single-use token.
el('invite-accept-form')?.addEventListener('submit',async event=>{
 event.preventDefault();const form=event.currentTarget,out=el('invite-accept-result');
 out.textContent='Activating...';
 try{
  const result=await api('/platform/invitations/accept',{method:'POST',body:{token:el('invite-accept-token').value.trim(),password:el('invite-accept-password').value}});
  form.reset();out.textContent=`Account ${result.username} activated. Sign in above. Your one-time recovery code is: ${result.recovery_code}. Save it privately; it will not be displayed again.`;
 }catch(error){out.textContent=error.message}
});
