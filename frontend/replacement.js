/* v0.7.3: Smart Shift Replacement - candidate matching and explicit manager approval.
 * No worker availability claim, no auto-allocation, no confidential HR fields.
 */
'use strict';
const replacementState={shiftId:null,assignmentId:'',cert:'',trade:'',candidateId:null};

async function showShiftReplacement(){
 const permitted=can('manage_roster')&&can('view_workers');
 if(!permitted){el('page').innerHTML=blank('Access restricted','Manage Roster and View Workers permissions are required.');return;}
 const shifts=await api('/shift-replacements/shifts');
 if(!shifts.length){el('page').innerHTML=`<div class="section-title"><h2>Smart Shift Replacement</h2></div>${blank('No planned shifts in the next 60 days','Create a planned shift under Attendance & Shifts first.')}`;return;}
 const chosen=shifts.find(s=>s.id===replacementState.shiftId)||shifts[0];replacementState.shiftId=chosen.id;
 const cert=encodeURIComponent(replacementState.cert),trade=encodeURIComponent(replacementState.trade);
 const [candidates,proposals]=await Promise.all([
   api(`/shift-replacements/candidates/${chosen.id}?required_certification=${cert}&required_trade=${trade}`),
   api(`/shift-replacements/proposals?shift_id=${chosen.id}`)
 ]);
 const vacancies=chosen.open_slots>0;
 const slots=[...(vacancies?[{id:'',label:`Open planned position (${chosen.open_slots} unfilled)`}]:[]),
   ...chosen.replaceable.map(x=>({id:String(x.assignment_id),label:`${x.worker_name} - ${x.status}`}))];
 if(!slots.some(x=>x.id===replacementState.assignmentId))replacementState.assignmentId=slots.length?slots[0].id:'';
 const candSelected=candidates.some(x=>x.worker_id===replacementState.candidateId);
 if(!candSelected)replacementState.candidateId=candidates.length?candidates[0].worker_id:null;
 const disabled=!slots.length||!replacementState.candidateId;
 const panel=`<div class="section-title"><h2>Smart Shift Replacement</h2><p>Verified records, conflict checks and manager-approved allocation</p></div>
 <div class="kpis">${kpi('Planned shifts',shifts.length,'▦','#38bdf8')}${kpi('Unfilled positions',chosen.open_slots,'+', '#2dd4bf')}${kpi('Absent / excused',chosen.replaceable.length,'!', '#fbbf24')}${kpi('Eligible candidates',candidates.length,'♙','#a78bfa')}</div>
 <div class="panel section"><h3>Choose a shift</h3><div class="replacement-toolbar"><label>Planned shift<select id="replacement-shift">${shifts.map(s=>`<option value="${s.id}" ${s.id===chosen.id?'selected':''}>${esc(s.service_date)} · ${esc(s.group_name)} · ${esc(s.start_time)}-${esc(s.end_time)} (${s.assigned}/${s.planned_headcount||'not set'})</option>`).join('')}</select></label><label>Required trade (optional)<input id="replacement-trade" maxlength="100" value="${esc(replacementState.trade)}" placeholder="e.g. Electrician"></label><label>Required verified certification (optional)<input id="replacement-cert" maxlength="120" value="${esc(replacementState.cert)}" placeholder="e.g. First Aid"></label><button class="outline" id="replacement-refresh">Find candidates</button></div>
 <p class="small-text">Suggestions exclude workers with overlapping planned shifts, approved recorded leave and incompatible group allocations. The application does not verify real-time availability, working-time rest, transport or full job competence. A manager must confirm these before approving.</p></div>
 <div class="two-column section"><div class="panel"><h3>Replacement request</h3>
 <label>Position to cover<select id="replacement-position" ${!slots.length?'disabled':''}>${slots.length?slots.map(x=>`<option value="${esc(x.id)}" ${x.id===replacementState.assignmentId?'selected':''}>${esc(x.label)}</option>`).join(''):'<option>No open positions or replaceable absences</option>'}</select></label>
 <label>Suggested worker<select id="replacement-worker" ${!candidates.length?'disabled':''}>${candidates.length?candidates.map(c=>`<option value="${c.worker_id}" ${c.worker_id===replacementState.candidateId?'selected':''}>${esc(c.worker_name)} · ${esc(c.worker_ref)}</option>`).join(''):'<option>No matching workers</option>'}</select></label>
 <label>Reason for request<textarea id="replacement-reason" rows="3" maxlength="400" placeholder="Describe the staffing need and checks made"></textarea></label>
 <button class="primary" id="replacement-propose" ${disabled?'disabled':''}>Submit for approval</button></div>
 <div class="panel"><h3>Recommended candidates</h3>${candidates.length?table(['Worker','Group','Recorded certification'],candidates.slice(0,15).map(c=>`<tr><td><strong>${esc(c.worker_name)}</strong><div class="small-text">${esc(c.worker_ref)} · ${esc(c.trade)}</div></td><td>${c.group_match?'Matched':'Unassigned'}</td><td>${c.verified_certifications} verified</td></tr>`)):blank('No suitable candidates','Review overlapping shifts, group allocation, approved leave or certification filter')}
 <p class="small-text">Ranking is rules-based. Verified certificates are records, not a substitute for an employer competence or fitness-to-work decision.</p></div></div>
 <div class="panel section"><h3>Replacement proposals</h3>${proposals.length?table(['Proposed worker','Original position','Reason','Status','Decision'],proposals.map(p=>`<tr><td>${esc(p.worker_name)}<div class="small-text">${esc(p.worker_ref)}</div></td><td>${esc(p.original_worker_name||'Unfilled planned position')}</td><td>${esc(p.reason)}</td><td><span class="tag ${p.status==='approved'?'good':p.status==='pending'?'warning':''}">${esc(p.status)}</span></td><td>${p.status==='pending'&&can('approve_shift_replacements')?`<button class="primary small" data-replacement-decision="approve" data-proposal="${p.id}">Approve</button> <button class="outline small" data-replacement-decision="decline" data-proposal="${p.id}">Decline</button>`:esc(p.reviewed_by||'—')}</td></tr>`)):
 blank('No proposals for this shift','Select a candidate and submit a replacement for manager approval')}
 </div>`;
 el('page').innerHTML=panel;
 el('replacement-shift').onchange=e=>{replacementState.shiftId=Number(e.target.value);replacementState.assignmentId='';replacementState.candidateId=null;showShiftReplacement().catch(err=>notify(err.message,'error'))};
 el('replacement-refresh').onclick=()=>{replacementState.cert=el('replacement-cert').value.trim();replacementState.trade=el('replacement-trade').value.trim();replacementState.candidateId=null;showShiftReplacement().catch(err=>notify(err.message,'error'))};
 el('replacement-worker').onchange=e=>replacementState.candidateId=Number(e.target.value);
 el('replacement-position').onchange=e=>replacementState.assignmentId=e.target.value;
 el('replacement-propose').onclick=async()=>{
  const reason=el('replacement-reason').value.trim();if(reason.length<8){notify('Please enter at least 8 characters explaining the staffing need.','error');return;}
  const id=Number(el('replacement-worker').value),assignment=el('replacement-position').value;
  if(!id){notify('Select a candidate.','error');return;}
  try{await api('/shift-replacements/proposals',{method:'POST',body:{shift_id:chosen.id,worker_id:id,assignment_id:assignment?Number(assignment):null,required_certification:replacementState.cert,required_trade:replacementState.trade,reason}});
      await showShiftReplacement();notify('Replacement proposed. Manager approval is required before any shift allocation changes.');}
  catch(err){notify(err.message,'error')}
 };
 document.querySelectorAll('[data-replacement-decision]').forEach(button=>button.onclick=()=>{
  const id=button.dataset.proposal,decision=button.dataset.replacementDecision;
  const msg=decision==='approve'?'This changes the actual roster. Confirm availability, competence, rest periods and site authorisation before approving.':'The proposal will be declined; the roster remains unchanged.';
  inAppConfirm(`${decision==='approve'?'Approve':'Decline'} replacement proposal #${id}?`,msg,async()=>{
     await api(`/shift-replacements/proposals/${id}/decision`,{method:'POST',body:{decision,note:''}});
     await showShiftReplacement();notify(decision==='approve'?'Replacement approved and roster updated.':'Proposal declined.');
  });
 });
}
