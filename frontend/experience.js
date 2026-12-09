/* v0.7.6 - Account profile and digital shift handover. */
'use strict';
let accountProfile=null;
function initialsFor(name){const words=String(name||'').replace(/[_-]/g,' ').trim().split(/\s+/).filter(Boolean);return ((words[0]?.[0]||'U')+(words.length>1?words[words.length-1][0]:'')).toUpperCase();}
function closeAccountMenu(){const panel=el('account-dropdown'),toggle=el('account-menu-toggle');if(panel)panel.hidden=true;if(toggle)toggle.setAttribute('aria-expanded','false');}
async function refreshAccountProfile(){
  if(!state.user)return;
  const profile=await api('/experience/me');accountProfile=profile;
  el('user-name').textContent=profile.display_name;
  el('user-role').textContent=profile.role;
  const avatar=el('account-avatar');avatar.textContent=initialsFor(profile.display_name);
  if(profile.has_photo){const image=document.createElement('img');image.alt='';image.src='/api/experience/me/avatar?v='+Date.now();image.onerror=()=>{avatar.replaceChildren(document.createTextNode(initialsFor(profile.display_name)));};avatar.replaceChildren(image);}
}
function showMyProfile(){
  closeAccountMenu();const p=accountProfile;if(!p){notify('Profile is still loading, please try again.');return;}
  const pic=p.has_photo?`<img class="profile-picture" alt="Your profile photograph" src="/api/experience/me/avatar?v=${Date.now()}">`:`<div class="profile-picture profile-placeholder">${esc(initialsFor(p.display_name))}</div>`;
  el('my-profile-content').innerHTML=`<div class="profile-summary">${pic}<div><h3>${esc(p.display_name)}</h3><p>${esc(p.role)} · ${esc(p.username)}</p></div></div>
   <div class="profile-fields"><div><small>Employee reference</small><strong>${esc(p.worker_ref||'Not linked')}</strong></div><div><small>Job title</small><strong>${esc(p.job_title||'Not recorded')}</strong></div><div><small>Trade</small><strong>${esc(p.trade||'Not recorded')}</strong></div><div><small>Employer</small><strong>${esc(p.employer||'Not recorded')}</strong></div><div><small>Team</small><strong>${esc(p.group||'Not assigned')}</strong></div><div><small>Account access</small><strong>${esc(p.role)}</strong></div></div>
   <p class="small-text">Your account is managed by authorised workspace administrators.</p>`;
  el('my-profile-dialog').showModal();
}
function initAccountMenu(){
  const toggle=el('account-menu-toggle');if(!toggle)return;
  toggle.onclick=()=>{const p=el('account-dropdown');p.hidden=!p.hidden;toggle.setAttribute('aria-expanded',String(!p.hidden));};
  el('account-view-profile').onclick=showMyProfile;
  el('account-my-tasks').onclick=()=>{closeAccountMenu();if(pageAllowed('tasks'))render('tasks');else notify('Your account does not have access to Tasks & Actions.','error');};
  el('account-my-notifications').onclick=()=>{closeAccountMenu();const bell=el('notification-bell');if(bell&&!el('notification-wrapper').hidden)bell.click();else notify('There are no notifications available for this account.');};
  el('account-switch-theme').onclick=()=>{closeAccountMenu();el('theme-toggle').click();};
  el('my-profile-close').onclick=()=>el('my-profile-dialog').close();
  document.addEventListener('click',e=>{if(!el('account-menu-wrapper').contains(e.target))closeAccountMenu();});
  document.addEventListener('keydown',e=>{if(e.key==='Escape')closeAccountMenu();});
}

let editingHandover=null;
async function showDigitalHandover(){
  const handovers=await api('/experience/handovers');const manager=can('manage_handovers');
  const shifts=await api('/experience/handovers/shifts');
  let users=manager?await api('/experience/handovers/users'):[];
  const current=handovers.find(x=>x.id===editingHandover&&x.status==='draft');
  let html=`<div class="section-title"><h2>Digital Shift Handover</h2><p>Outgoing supervisor prepares · Incoming supervisor acknowledges · Outstanding tasks remain open</p></div>
  <div class="kpis">${[
    ['Drafts',handovers.filter(h=>h.status==='draft').length,'▣','#38bdf8'],
    ['Awaiting acknowledgement',handovers.filter(h=>h.status==='submitted').length,'◷','#fbbf24'],
    ['Acknowledged',handovers.filter(h=>h.status==='acknowledged').length,'✓','#2dd4bf'],
    ['Handovers in view',handovers.length,'⇥','#a78bfa']
  ].map(x=>kpi(...x)).join('')}</div>`;
  if(manager){html+=`<div class="section">${section(current?'Edit handover draft':'Prepare a shift handover',`<form id="handover-form" class="handover-form">
      <div class="form-grid two"><label>Outgoing shift<select name="shift_id" id="handover-shift" required>${shifts.map(s=>`<option value="${s.id}" ${current?.shift_id===s.id?'selected':''}>${esc(s.service_date)} · ${esc(s.group)} · ${esc(s.time)}</option>`).join('')}</select></label>
      <label>Incoming supervisor<select name="to_user_id" required>${users.filter(u=>u.id!==state.user.id).map(u=>`<option value="${u.id}" ${current?.to_user_id===u.id?'selected':''}>${esc(u.username)}</option>`).join('')}</select></label></div><label>Incoming shift (optional)<select name="incoming_shift_id" id="handover-incoming-shift"><option value="">Incoming supervisor only - shift not selected</option></select></label>
      <label>Shift summary<textarea name="summary" rows="3" maxlength="2500" required placeholder="Summary of completed work, issues and operational state">${esc(current?.summary||'')}</textarea></label>
      <label>Important notes and instructions<textarea name="notes" rows="3" maxlength="2500" placeholder="What the incoming supervisor must know">${esc(current?.notes||'')}</textarea></label>
      <div class="handover-tasks"><strong>Operational context from existing modules</strong><div id="handover-context">Select a shift to review context.</div></div><div class="handover-tasks"><strong>Open actions to carry forward</strong><div class="small-text">Only eligible tasks in the selected shift group appear.</div><div id="handover-task-list">Loading...</div></div>
      <div class="card-actions"><button type="submit" class="primary">${current?'Save changes':'Save draft'}</button>${current?'<button type="button" class="outline" id="handover-cancel-edit">Cancel editing</button>':''}</div>
      </form>`, 'This preserves the original roster and attendance records.')}</div>`;}
  html+=`<div class="section">${section('Handover history',handovers.length?`<div class="handover-history">${handovers.map(h=>`<article class="handover-card"><div class="flex-between"><h3>${esc(h.group)} · ${esc(h.service_date)} · ${esc(h.shift_time)}</h3><span class="tag ${h.status==='acknowledged'?'good':h.status==='submitted'?'warning':''}">${esc(h.status)}</span></div>
    <p class="small-text">From <strong>${esc(h.from_name)}</strong> to <strong>${esc(h.to_name)}</strong>${h.incoming_shift_time?' · Incoming shift: '+esc(h.incoming_service_date)+' '+esc(h.incoming_shift_time):''}</p><p>${esc(h.summary)}</p>${h.notes?`<p class="small-text">Notes: ${esc(h.notes)}</p>`:''}
    <p class="small-text">${h.visible_tasks.length?`Linked open actions: ${h.visible_tasks.map(t=>esc(t.title)).join(' · ')}`:'No accessible linked task details'}</p>
    <div class="card-actions">${h.status==='draft'&&manager&&h.from_user_id===state.user.id?`<button class="outline small" data-edit-handover="${h.id}">Edit</button><button class="primary small" data-submit-handover="${h.id}">Submit to incoming supervisor</button>`:''}
    ${h.status==='submitted'&&h.to_user_id===state.user.id?`<button class="primary small" data-ack-handover="${h.id}">Acknowledge handover</button>`:''}</div></article>`).join('')}</div>`:blank('No handovers yet','A supervisor can prepare the first draft from a planned shift.'))}</div>`;
  el('page').innerHTML=html;
  if(manager){
    const form=el('handover-form');if(form){
      async function loadHandoverTasks(){const shiftId=Number(el('handover-shift').value);const target=el('handover-task-list');if(!shiftId){target.innerHTML='<p class="small-text">No shifts available.</p>';return;}
        const outgoing=shifts.find(s=>s.id===shiftId);const choices=shifts.filter(s=>s.id!==shiftId&&s.group===outgoing?.group&&s.service_date>=outgoing?.service_date);
        el('handover-incoming-shift').innerHTML='<option value="">Incoming supervisor only - shift not selected</option>'+choices.map(s=>`<option value="${s.id}" ${current?.incoming_shift_id===s.id?'selected':''}>${esc(s.service_date)} · ${esc(s.time)}</option>`).join('');
        try{const ctx=await api('/experience/handovers/context?shift_id='+shiftId);el('handover-context').innerHTML=`<p class="small-text">Planned headcount: ${ctx.planned} · Assigned, not recorded absent: ${ctx.assigned_not_absent} · Unfilled: ${ctx.unfilled}</p>${ctx.incidents.length?'<p class="small-text">Open safety observations: '+ctx.incidents.map(a=>esc(a.title)).join(' · ')+'</p>':''}<p class="small-text">${esc(ctx.note)}</p>`;}catch(err){el('handover-context').textContent=err.message;}

        try{const tasks=await api('/experience/handovers/tasks?shift_id='+shiftId);target.innerHTML=tasks.length?tasks.map(t=>`<label class="handover-task-choice"><input type="checkbox" name="task_ref" value="${t.id}" ${current?current.task_ids?.includes(t.id)?'checked':'':'checked'}><span>${esc(t.title)}</span><span class="tag">${esc(t.priority)}</span></label>`).join(''):'<p class="small-text">No open tasks linked to this shift group.</p>';}catch(e){target.textContent=e.message;}}
      el('handover-shift').onchange=loadHandoverTasks;await loadHandoverTasks();
      form.onsubmit=async e=>{e.preventDefault();const f=new FormData(form);const payload={shift_id:Number(f.get('shift_id')),incoming_shift_id:f.get('incoming_shift_id')?Number(f.get('incoming_shift_id')):null,to_user_id:Number(f.get('to_user_id')),summary:String(f.get('summary')||''),notes:String(f.get('notes')||''),task_ids:f.getAll('task_ref').map(Number)};
        try{await api(current?'/experience/handovers/'+current.id:'/experience/handovers',{method:current?'PUT':'POST',body:payload});editingHandover=null;await showDigitalHandover();notify('Handover draft saved. Submit it when ready.');}catch(err){notify(err.message,'error');}};
      if(current)el('handover-cancel-edit').onclick=async()=>{editingHandover=null;await showDigitalHandover();};
    }
  }
  document.querySelectorAll('[data-edit-handover]').forEach(b=>b.onclick=async()=>{editingHandover=Number(b.dataset.editHandover);await showDigitalHandover();});
  document.querySelectorAll('[data-submit-handover]').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Submit shift handover','Send this handover to the incoming supervisor for acknowledgement?'))return;try{await api('/experience/handovers/'+b.dataset.submitHandover+'/submit',{method:'POST'});editingHandover=null;await showDigitalHandover();notify('Handover sent to incoming supervisor.');}catch(e){notify(e.message,'error');}});
  document.querySelectorAll('[data-ack-handover]').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Acknowledge shift handover','Confirm that you have reviewed the recorded handover? This does not confirm the work itself is safe or complete.'))return;try{await api('/experience/handovers/'+b.dataset.ackHandover+'/acknowledge',{method:'POST'});await showDigitalHandover();notify('Handover acknowledgement recorded.');}catch(e){notify(e.message,'error');}});
}
initAccountMenu();

