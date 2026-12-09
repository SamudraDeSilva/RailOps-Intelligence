/* v0.7.1: User-scoped tasks, HR leave/cases and notification bell.
 * All data comes from authenticated APIs; only the server enforces permissions.
 */
'use strict';
let workflowTimer=null;
const wfOption=(items,id,label,placeholder='Select...')=>`<option value="">${esc(placeholder)}</option>`+items.map(x=>`<option value="${x[id]}">${esc(x[label])}</option>`).join('');
const wfBadge=(status)=>`<span class="tag ${['completed','approved'].includes(status)?'good':['blocked','rejected','overdue'].includes(status)?'bad':['pending','in_progress'].includes(status)?'warning':''}">${esc(String(status).replaceAll('_',' '))}</span>`;
const wfSection=(title,html,subtitle='')=>section(title,html,subtitle);

async function showTasks(){
 const [tasks,users]=await Promise.all([api('/workflows/tasks'),can('create_tasks')?api('/workflows/users'):Promise.resolve([])]);
 const allowed=can('manage_tasks');const mine=tasks.filter(t=>t.assigned_to===state.user.id);
 const open=tasks.filter(t=>!['completed','cancelled'].includes(t.status));
 const late=open.filter(t=>t.due_date&&t.due_date<today());
 el('page').innerHTML=`<div class="section-title"><h2>Central Task & Action Centre</h2><p>Assigned work, deadlines, comments and status updates. Safety Alerts remain available separately.</p></div>
 <div class="kpis">${kpi('Visible tasks',tasks.length,'☷')}${kpi('Assigned to me',mine.filter(t=>!['completed','cancelled'].includes(t.status)).length,'♙')}${kpi('Open work',open.length,'◷')}${kpi('Overdue',late.length,'!','#fb7185')}</div>
 ${can('create_tasks')?`<div class="section">${wfSection('Assign a new task',`<form id="wf-task-create" class="workflow-form"><label>Task title<input name="title" required minlength="3" maxlength="180" placeholder="e.g. Verify missing shift report"></label><label>Assign to<select name="assigned_to">${wfOption(users,'id','username','Unassigned')}</select></label><label>Priority<select name="priority"><option value="normal">Normal</option><option value="low">Low</option><option value="high">High</option><option value="critical">Critical</option></select></label><label>Due date<input type="date" name="due_date"></label><label>Operational group<select name="group_id">${wfOption(state.groups,'id','name','General task / no group')}</select></label><label class="workflow-wide">Instructions<textarea name="description" rows="2" maxlength="3000" placeholder="What needs to be done and how completion is verified"></textarea></label><button type="submit" class="primary">Create & notify assignee</button></form>`,'Notifications go to an assigned active application user, never to a name-only recipient')}</div>`:''}
 <div class="section">${wfSection('Tasks and actions',`<div class="workflow-toolbar"><label>Filter tasks<select id="wf-task-filter"><option value="all">All accessible tasks</option><option value="mine">Assigned to me</option><option value="open">Open / pending</option><option value="overdue">Overdue</option></select></label><button class="outline small" type="button" id="wf-refresh-tasks">Refresh</button></div><div id="wf-tasks-list" class="workflow-list"></div>`,'Select a task to inspect comments and available actions')}</div>`;
 const filter=el('wf-task-filter');
 const draw=()=>{
  const f=filter.value,rows=tasks.filter(t=>f==='all'||f==='mine'&&t.assigned_to===state.user.id||f==='open'&&!['completed','cancelled'].includes(t.status)||f==='overdue'&&t.due_date&&t.due_date<today()&&!['completed','cancelled'].includes(t.status));
  el('wf-tasks-list').innerHTML=rows.length?rows.map(t=>{
   const changeable=allowed||t.assigned_to===state.user.id;
   return `<article class="workflow-item" data-task="${t.id}"><div class="workflow-item-head"><div><strong>${esc(t.title)}</strong><p class="small-text">${esc(t.description||'No additional instructions')}</p></div>${wfBadge(t.status)}</div>
   <div class="workflow-meta"><span>Priority: ${esc(t.priority)}</span><span>Assigned: ${esc(t.assigned_name||'Unassigned')}</span><span>Due: ${esc(t.due_date||'Not set')}</span><span>Created by: ${esc(t.created_name)}</span></div>
   <div class="workflow-controls">${changeable?`<label>Status<select class="wf-task-status" data-id="${t.id}"><option value="open" ${t.status==='open'?'selected':''}>Open</option><option value="in_progress" ${t.status==='in_progress'?'selected':''}>In progress</option><option value="blocked" ${t.status==='blocked'?'selected':''}>Blocked</option><option value="completed" ${t.status==='completed'?'selected':''}>Completed</option>${allowed?`<option value="cancelled" ${t.status==='cancelled'?'selected':''}>Cancelled</option>`:''}</select></label>`:''}${allowed?`<label>Reassign<select class="wf-task-assignee" data-id="${t.id}">${wfOption(users,'id','username','Unassigned')}</select></label>`:''}${allowed?`<button class="outline small wf-task-edit" type="button" data-id="${t.id}">Edit task</button>`:''}<button class="outline small wf-task-discussion" type="button" data-id="${t.id}">Discussion</button></div>
   ${allowed?`<form class="wf-task-edit-form workflow-form" data-id="${t.id}" hidden><label>Title<input name="title" value="${esc(t.title)}" minlength="3" maxlength="180" required></label><label>Priority<select name="priority"><option value="low" ${t.priority==='low'?'selected':''}>Low</option><option value="normal" ${t.priority==='normal'?'selected':''}>Normal</option><option value="high" ${t.priority==='high'?'selected':''}>High</option><option value="critical" ${t.priority==='critical'?'selected':''}>Critical</option></select></label><label>Due date<input name="due_date" type="date" value="${esc(t.due_date||'')}"></label><label class="workflow-wide">Description<textarea name="description" rows="2" maxlength="3000">${esc(t.description||'')}</textarea></label><button class="primary" type="submit">Save task changes</button></form>`:''}<div id="wf-discussion-${t.id}" hidden></div></article>`
  }).join(''):blank('No matching tasks','Create a new task or change the filter');
  document.querySelectorAll('.wf-task-assignee').forEach(e=>{const t=tasks.find(t=>t.id===Number(e.dataset.id));e.value=t?.assigned_to||'';e.onchange=async()=>{try{await api('/workflows/tasks/'+e.dataset.id,{method:'PATCH',body:{assigned_to:e.value?Number(e.value):null}});await showTasks();await refreshWorkflowNotifications()}catch(err){notify(err.message,'error')}}});
  document.querySelectorAll('.wf-task-status').forEach(e=>e.onchange=async()=>{try{await api('/workflows/tasks/'+e.dataset.id,{method:'PATCH',body:{status:e.value}});await showTasks();await refreshWorkflowNotifications()}catch(err){notify(err.message,'error')}});
  document.querySelectorAll('.wf-task-edit').forEach(e=>e.onclick=()=>{const form=document.querySelector(`.wf-task-edit-form[data-id="${e.dataset.id}"]`);if(form)form.hidden=!form.hidden});
  document.querySelectorAll('.wf-task-edit-form').forEach(form=>form.onsubmit=async e=>{e.preventDefault();const f=form.elements;
   try{await api('/workflows/tasks/'+form.dataset.id,{method:'PATCH',body:{title:f.title.value,priority:f.priority.value,due_date:f.due_date.value||null,description:f.description.value}});await showTasks();notify('Task details updated.')}catch(err){notify(err.message,'error')}
  });
  document.querySelectorAll('.wf-task-discussion').forEach(e=>e.onclick=async()=>{
   const target=el('wf-discussion-'+e.dataset.id);if(!target.hidden){target.hidden=true;return;}
   try{const rows=await api(`/workflows/tasks/${e.dataset.id}/comments`);
    target.innerHTML=`<div class="workflow-discussion">${rows.length?rows.map(c=>`<p><strong>${esc(c.author)}</strong> <small>${esc(c.at.slice(0,16))}</small><br>${esc(c.body)}</p>`).join(''):'<p class="small-text">No comments yet.</p>'}<form class="wf-comment-form" data-id="${e.dataset.id}"><label>Add update<textarea name="body" maxlength="1000" rows="2" required></textarea></label><button class="primary small" type="submit">Post update</button></form></div>`;
    target.hidden=false;target.querySelector('form').onsubmit=async event=>{event.preventDefault();try{await api(`/workflows/tasks/${e.dataset.id}/comments`,{method:'POST',body:{body:event.target.elements.body.value}});e.click();e.click();await refreshWorkflowNotifications()}catch(err){notify(err.message,'error')}};
   }catch(err){notify(err.message,'error')}
  });
 };
 filter.onchange=draw;el('wf-refresh-tasks').onclick=()=>showTasks();draw();
 const form=el('wf-task-create');if(form)form.onsubmit=async event=>{event.preventDefault();const f=event.target.elements;
  try{await api('/workflows/tasks',{method:'POST',body:{title:f.title.value,description:f.description.value,priority:f.priority.value,assigned_to:f.assigned_to.value?Number(f.assigned_to.value):null,due_date:f.due_date.value||null,group_id:f.group_id.value?Number(f.group_id.value):null}});await showTasks();notify('Task created. Assigned user notified.')}catch(err){notify(err.message,'error')}
 };
}

async function showHRLifecycle(){
 const hr=can('view_hr_lifecycle'),manager=can('manage_hr_lifecycle'),approver=can('approve_leave');
 const [mine,leave,caseList,workers,users,links]=await Promise.all([
  can('request_leave')?api('/workflows/hr/my-leave'):Promise.resolve({linked_worker_id:null,requests:[]}),
  hr?api('/workflows/hr/leave'):Promise.resolve([]),
  hr?api('/workflows/hr/cases'):Promise.resolve([]),
  hr?api('/workflows/hr/workers'):Promise.resolve([]),
  manager?api('/workflows/hr/account-candidates'):Promise.resolve([]),
  manager?api('/workflows/hr/links'):Promise.resolve([])
 ]);
 const employeeSelect=wfOption(workers,'id','display_name','Choose employee');
 const reviewers=users.filter(u=>u.leave_approver);
 const hrAssignees=users.filter(u=>u.hr_authorized);
 const canReviewLeave=r=>approver&&r.status==='pending'&&r.submitted_by!==state.user.id&&(!r.assigned_to||r.assigned_to===state.user.id||state.user.role==='admin');
 el('page').innerHTML=`<div class="section-title"><h2>HR Lifecycle & Leave</h2><p>Manage leave reviews and onboarding, transfers and offboarding. Employee Hub confidential profiles remain separately protected.</p></div>
 ${can('request_leave')?`<div class="section">${wfSection('My leave requests',`<p class="small-text">${mine.linked_worker_id?'Your account is linked to a worker profile.':'Your login is not yet linked to an employee profile. HR must link your account before you can submit personal leave.'}</p>
 ${mine.linked_worker_id?`<form id="wf-leave-my" class="workflow-form"><label>Type<select name="leave_type"><option value="annual">Annual leave</option><option value="unpaid">Unpaid leave</option><option value="sick">Sick absence</option><option value="other">Other</option></select></label><label>From<input type="date" name="starts_on" required></label><label>To<input type="date" name="ends_on" required></label><button class="primary" type="submit">Request leave</button></form>`:''}
 ${mine.requests.length?table(['Period','Type','Status','Action'],mine.requests.map(r=>`<tr><td>${esc(r.starts_on)} to ${esc(r.ends_on)}</td><td>${esc(r.leave_type)}</td><td>${wfBadge(r.status)}</td><td>${['pending','approved'].includes(r.status)?`<button class="outline small wf-cancel-leave" data-id="${r.id}">Cancel</button>`:''}</td></tr>`)):blank('No personal requests','Your requests will appear here.')}`,'Leave requests are recorded but do not automatically change shift allocations or payroll')}</div>`:''}
 ${hr?`<div class="section">${wfSection('Leave approval queue',`${manager?`<details><summary>Submit a leave request on behalf of an employee</summary><form id="wf-leave-hr" class="workflow-form"><label>Employee<select name="worker_id" required>${employeeSelect}</select></label><label>Type<select name="leave_type"><option value="annual">Annual leave</option><option value="unpaid">Unpaid leave</option><option value="sick">Sick absence</option><option value="other">Other</option></select></label><label>From<input type="date" name="starts_on" required></label><label>To<input type="date" name="ends_on" required></label><label>Appointed leave reviewer<select name="assigned_to">${wfOption(reviewers.filter(u=>u.id!==state.user.id),'id','username','Shared approval queue')}</select></label><label class="workflow-wide">Optional HR note<textarea name="note" maxlength="500" rows="2" placeholder="Do not enter diagnoses or unnecessary sensitive details"></textarea></label><button class="primary" type="submit">Submit request</button></form></details>`:''}
 ${leave.length?table(['Employee','Dates','Type','Status','Reviewer','Actions'],leave.map(r=>`<tr><td>${esc(r.worker_name)}</td><td>${esc(r.starts_on)} – ${esc(r.ends_on)}</td><td>${esc(r.leave_type)}</td><td>${wfBadge(r.status)}</td><td>${esc(r.assigned_name||'Shared queue')}</td><td><div class="workflow-controls">${canReviewLeave(r)?`<button class="outline small wf-leave-review" data-id="${r.id}">Review</button>`:''}${manager&&r.status==='pending'?`<button class="outline small wf-leave-edit" data-id="${r.id}">Edit / assign</button>`:''}</div></td></tr>`)):blank('No leave requests','Requests submitted by employees or HR appear here.')}<div id="wf-leave-edit-panel" hidden></div>`,'HR Managers can edit pending requests and choose a reviewer. Only the appointed reviewer (or Admin) can approve assigned leave, and no one can approve their own request.')}</div>
 <div class="section">${wfSection('Employee lifecycle cases',`${manager?`<form id="wf-case-create" class="workflow-form"><label>Employee<select name="worker_id" required>${employeeSelect}</select></label><label>Workflow<select name="kind"><option value="onboarding">Onboarding</option><option value="transfer">Transfer</option><option value="offboarding">Offboarding</option></select></label><label>Assigned HR user<select name="assigned_to">${wfOption(hrAssignees,'id','username','Unassigned')}</select></label><label>Due<input type="date" name="due_date"></label><label class="workflow-wide">Case title<input name="title" maxlength="180" required minlength="3" placeholder="e.g. Complete new starter induction"></label><label class="workflow-wide">Internal HR notes<textarea name="notes" maxlength="2500" rows="2"></textarea></label><button class="primary" type="submit">Create HR workflow</button></form>`:''}
 ${caseList.length?table(['Employee','Workflow','Case','Assigned','Status','Action'],caseList.map(c=>`<tr><td>${esc(c.worker_name)}</td><td>${esc(c.kind)}</td><td><strong>${esc(c.title)}</strong><div class="small-text">${esc(c.notes)}</div></td><td>${esc(c.assigned_name||'Unassigned')}</td><td>${wfBadge(c.status)}</td><td>${manager||c.assigned_to===state.user.id?`<select class="wf-case-status" data-id="${c.id}"><option value="open" ${c.status==='open'?'selected':''}>Open</option><option value="in_progress" ${c.status==='in_progress'?'selected':''}>In progress</option><option value="completed" ${c.status==='completed'?'selected':''}>Completed</option>${manager?`<option value="cancelled" ${c.status==='cancelled'?'selected':''}>Cancelled</option>`:''}</select>`:''}${manager?` <button class="outline small wf-case-edit" data-id="${c.id}" type="button">Edit / assign</button>`:''}</td></tr>`)):blank('No lifecycle cases','Onboarding, transfer and offboarding cases will appear here.')}<div id="wf-case-edit-panel" hidden></div>`,'Assigned HR staff can update progress. HR Managers can edit and reassign existing cases; no automatic changes to employment status or shifts.')}</div>`:''}
 ${manager?`<div class="section">${wfSection('Link application accounts to employee records',`<p class="small-text">Only explicitly linked accounts can request their own leave. Verify account identity before linking.</p><form class="workflow-form" id="wf-link-user"><label>Application user<select name="user_id" required>${wfOption(users,'id','username','Select application user')}</select></label><label>Employee profile<select name="worker_id" required>${employeeSelect}</select></label><button class="primary" type="submit">Link employee account</button></form>${links.length?table(['Login','Employee','Action'],links.map(l=>`<tr><td>${esc(l.username)}</td><td>${esc(l.worker_name)}</td><td><button class="outline small wf-unlink" data-id="${l.user_id}">Unlink</button></td></tr>`)):''}`,'An employee can be linked to only one application login')}</div>`:''}`;
 async function submitLeave(event,self){event.preventDefault();const f=event.target.elements;
  try{await api('/workflows/hr/leave',{method:'POST',body:{worker_id:self?null:Number(f.worker_id.value),leave_type:f.leave_type.value,starts_on:f.starts_on.value,ends_on:f.ends_on.value,note:self?'':f.note.value,...(self?{}:{assigned_to:f.assigned_to.value?Number(f.assigned_to.value):null})}});await showHRLifecycle();await refreshWorkflowNotifications();notify('Leave request submitted for review.')}catch(e){notify(e.message,'error')}}
 if(el('wf-leave-my'))el('wf-leave-my').onsubmit=e=>submitLeave(e,true);
 if(el('wf-leave-hr'))el('wf-leave-hr').onsubmit=e=>submitLeave(e,false);
 document.querySelectorAll('.wf-cancel-leave').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Cancel leave request','Cancel this leave request?'))return;try{await api('/workflows/hr/leave/'+b.dataset.id+'/cancel',{method:'POST'});await showHRLifecycle();notify('Leave request cancelled.')}catch(e){notify(e.message,'error')}});
 document.querySelectorAll('.wf-leave-edit').forEach(btn=>btn.onclick=()=>{
  const row=leave.find(x=>x.id===Number(btn.dataset.id)),panel=el('wf-leave-edit-panel');if(!row||!panel)return;
  const leaveTypes=['annual','unpaid','sick','other'];
  panel.innerHTML=`<form id="wf-leave-edit-form" class="workflow-form"><div class="workflow-wide"><strong>Edit pending leave #${row.id} - ${esc(row.worker_name)}</strong></div>
  <label>Leave type<select name="leave_type">${leaveTypes.map(t=>`<option value="${t}" ${row.leave_type===t?'selected':''}>${esc(t)}</option>`).join('')}</select></label>
  <label>Starts<input type="date" name="starts_on" value="${esc(row.starts_on)}" required></label>
  <label>Ends<input type="date" name="ends_on" value="${esc(row.ends_on)}" required></label>
  <label>Assigned reviewer<select name="assigned_to">${wfOption(reviewers.filter(u=>u.id!==row.submitted_by),'id','username','Shared approval queue')}</select></label>
  <label class="workflow-wide">HR note<textarea name="note" rows="2" maxlength="500">${esc(row.note||'')}</textarea></label>
  <button class="primary" type="submit">Save leave changes</button><button type="button" class="outline" id="wf-leave-edit-close">Cancel</button></form>`;
  panel.hidden=false;const form=el('wf-leave-edit-form');form.elements.assigned_to.value=row.assigned_to||'';
  el('wf-leave-edit-close').onclick=()=>{panel.hidden=true;panel.innerHTML=''};
  form.onsubmit=async e=>{e.preventDefault();const f=form.elements;
   try{await api('/workflows/hr/leave/'+row.id,{method:'PATCH',body:{leave_type:f.leave_type.value,starts_on:f.starts_on.value,ends_on:f.ends_on.value,
        note:f.note.value,assigned_to:f.assigned_to.value?Number(f.assigned_to.value):null}});
    await showHRLifecycle();await refreshWorkflowNotifications();notify('Leave updated; reviewer notified if assignment changed.');}
   catch(err){notify(err.message,'error')}
  };
  panel.scrollIntoView({block:'nearest'});
 });
 document.querySelectorAll('.wf-leave-review').forEach(b=>b.onclick=async()=>{const row=leave.find(x=>x.id===Number(b.dataset.id));if(!row)return;
  const approve=await confirmInside('Approve leave',`Approve ${row.worker_name}'s leave from ${row.starts_on} to ${row.ends_on}? Select Cancel to keep the request pending. To reject it, use the Reject request section below.`);
  if(!approve){const form=el('wf-decision-form');if(form){form.hidden=false;form.dataset.id=row.id;form.scrollIntoView({block:'center'});}return;}
  try{await api(`/workflows/hr/leave/${row.id}/decision`,{method:'POST',body:{decision:'approved',note:''}});await showHRLifecycle();notify('Leave approved.')}catch(e){notify(e.message,'error')}
 });
 if(approver&&hr){const spot=document.createElement('div');spot.className='section';spot.innerHTML=wfSection('Reject a pending leave request',`<form id="wf-decision-form" class="workflow-form"><label>Pending request<select name="id">${leave.filter(canReviewLeave).map(r=>`<option value="${r.id}">#${r.id} ${esc(r.worker_name)} ${esc(r.starts_on)}–${esc(r.ends_on)}</option>`).join('')}</select></label><label class="workflow-wide">Reason / message to record<input name="note" maxlength="300" placeholder="Provide a brief explanation"></label><button class="outline" type="submit">Reject selected request</button></form>`);el('page').appendChild(spot);
  el('wf-decision-form').onsubmit=async e=>{e.preventDefault();const f=e.target.elements;if(!f.id.value)return; if(!await confirmInside('Reject leave','Reject the selected request?'))return;try{await api('/workflows/hr/leave/'+f.id.value+'/decision',{method:'POST',body:{decision:'rejected',note:f.note.value}});await showHRLifecycle();notify('Leave request rejected.')}catch(err){notify(err.message,'error')}};
 }
 if(el('wf-case-create'))el('wf-case-create').onsubmit=async event=>{event.preventDefault();const f=event.target.elements;try{await api('/workflows/hr/cases',{method:'POST',body:{worker_id:Number(f.worker_id.value),kind:f.kind.value,title:f.title.value,notes:f.notes.value,assigned_to:f.assigned_to.value?Number(f.assigned_to.value):null,due_date:f.due_date.value||null}});await showHRLifecycle();notify('HR case created.')}catch(e){notify(e.message,'error')}};
 document.querySelectorAll('.wf-case-edit').forEach(btn=>btn.onclick=()=>{
  const row=caseList.find(c=>c.id===Number(btn.dataset.id)),panel=el('wf-case-edit-panel');if(!row||!panel)return;
  panel.innerHTML=`<form id="wf-case-edit-form" class="workflow-form"><div class="workflow-wide"><strong>Edit HR lifecycle case #${row.id} - ${esc(row.worker_name)}</strong></div>
   <label class="workflow-wide">Title<input name="title" maxlength="180" minlength="3" required value="${esc(row.title)}"></label>
   <label>Assigned HR user<select name="assigned_to">${wfOption(hrAssignees,'id','username','Unassigned')}</select></label>
   <label>Due date<input type="date" name="due_date" value="${esc(row.due_date||'')}"></label>
   <label class="workflow-wide">Internal HR notes<textarea name="notes" rows="3" maxlength="2500">${esc(row.notes||'')}</textarea></label>
   <button class="primary" type="submit">Save case changes</button><button type="button" class="outline" id="wf-case-edit-close">Cancel</button></form>`;
  panel.hidden=false;const form=el('wf-case-edit-form');form.elements.assigned_to.value=row.assigned_to||'';
  el('wf-case-edit-close').onclick=()=>{panel.hidden=true;panel.innerHTML=''};
  form.onsubmit=async e=>{e.preventDefault();const f=form.elements;
   try{await api('/workflows/hr/cases/'+row.id,{method:'PATCH',body:{title:f.title.value,notes:f.notes.value,
    due_date:f.due_date.value||null,assigned_to:f.assigned_to.value?Number(f.assigned_to.value):null}});
    await showHRLifecycle();await refreshWorkflowNotifications();notify('HR case saved; assignee notified if changed.');}
   catch(err){notify(err.message,'error')}
  };panel.scrollIntoView({block:'nearest'});
 });
 document.querySelectorAll('.wf-case-status').forEach(e=>e.onchange=async()=>{try{await api('/workflows/hr/cases/'+e.dataset.id,{method:'PATCH',body:{status:e.value}});await showHRLifecycle();notify('HR case updated.')}catch(err){notify(err.message,'error')}});
 if(el('wf-link-user'))el('wf-link-user').onsubmit=async e=>{e.preventDefault();const f=e.target.elements;try{await api('/workflows/hr/links',{method:'POST',body:{user_id:Number(f.user_id.value),worker_id:Number(f.worker_id.value)}});await showHRLifecycle();notify('Employee account linked.')}catch(err){notify(err.message,'error')}};
 document.querySelectorAll('.wf-unlink').forEach(b=>b.onclick=async()=>{if(!await confirmInside('Unlink employee','Remove this account-to-employee mapping? Existing leave records will remain.'))return;try{await api('/workflows/hr/links/'+b.dataset.id,{method:'DELETE'});await showHRLifecycle();notify('Employee account unlinked.')}catch(e){notify(e.message,'error')}});
}

async function refreshWorkflowNotifications(){
 if(!state.user)return;
 try{
  const data=await api('/workflows/notifications');
  el('notification-wrapper').hidden=false;
  el('notification-count').hidden=!data.unread;
  el('notification-count').textContent=data.unread>99?'99+':String(data.unread);
  el('notification-bell').setAttribute('aria-label',`${data.unread} unread notifications`);
  el('notification-list').innerHTML=data.items.length?data.items.map(n=>`<button type="button" class="notification-entry ${n.read?'':'unread'}" data-id="${n.id}" data-area="${esc(n.area)}"><strong>${esc(n.title)}</strong><small>${esc(n.message)}</small><em>${esc(n.created_at.slice(0,16))} UTC ${n.read?'':'· New'}</em></button>`).join(''):blank('All caught up','New assignments and approvals will appear here.');
  document.querySelectorAll('.notification-entry').forEach(btn=>btn.onclick=async()=>{try{await api('/workflows/notifications/'+btn.dataset.id+'/read',{method:'POST'});el('notification-panel').hidden=true;el('notification-bell').setAttribute('aria-expanded','false');const area=btn.dataset.area;const destination=area==='hr'?'hr':area==='safety'?'safety':area==='replacement'?'replacement':area==='handover'?'handover':'tasks';if(pageAllowed(destination))await render(destination);await refreshWorkflowNotifications()}catch(e){notify(e.message,'error')}});
 }catch(e){el('notification-wrapper').hidden=true;}
}
function setupWorkflowNotifications(){
 if(workflowTimer!==null)clearInterval(workflowTimer);
 el('notification-wrapper').hidden=false;
 el('notification-bell').onclick=()=>{const p=el('notification-panel');p.hidden=!p.hidden;el('notification-bell').setAttribute('aria-expanded',String(!p.hidden));if(!p.hidden)refreshWorkflowNotifications()};
 el('notification-read-all').onclick=async()=>{try{await api('/workflows/notifications/read-all',{method:'POST'});await refreshWorkflowNotifications()}catch(e){notify(e.message,'error')}};
 el('notification-open-tasks').onclick=()=>{el('notification-panel').hidden=true;render('tasks')};
 refreshWorkflowNotifications();workflowTimer=setInterval(()=>{if(state.user&&document.visibilityState==='visible')refreshWorkflowNotifications()},30000);
}
function stopWorkflowNotifications(){if(workflowTimer!==null)clearInterval(workflowTimer);workflowTimer=null;el('notification-wrapper').hidden=true;el('notification-panel').hidden=true}
