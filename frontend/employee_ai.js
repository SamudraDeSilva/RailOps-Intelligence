/* v0.7.2 - Permission-scoped Employee Hub, CSV bulk onboarding, read-only Operational AI. */
'use strict';
const employeeState={profiles:[],workerId:null,stream:null,search:'',captureKind:'photo'};
const employeeBulkState={preview:null,busy:false};
const aiState={history:[],busy:false,configured:false,provider:null,model:null,identity:null,epoch:0};

function employeeGroupSelect(){return `<option value="">No operational group</option>`+allGroups().map(g=>`<option value="${g.id}">${esc(g.name)}</option>`).join('');}
function profileInitials(name){return String(name||'?').split(/\s+/).slice(0,2).map(s=>s[0]||'').join('').toUpperCase();}
function avatarMarkup(row,size='small'){
 const initials=esc(profileInitials(row.display_name));
 return row.photo_id?`<img class="employee-avatar ${size}" src="/api/employee-hub/profiles/${row.worker_id}/files/${row.photo_id}" alt="Photo of ${esc(row.display_name)}" loading="lazy">`:
 `<span class="employee-avatar avatar-placeholder ${size}" aria-label="No photo on file">${initials}</span>`;
}
function employeeFilters(rows){
 const q=employeeState.search.trim().toLowerCase();
 return rows.filter(r=>[r.display_name,r.worker_ref,r.trade,r.job_title,r.employer].some(x=>String(x||'').toLowerCase().includes(q)));
}
async function showEmployeeHub(loadedRows=null,page=0){
 const rows=loadedRows??await api('/employee-hub/profiles');employeeState.profiles=rows;
 const filtered=employeeFilters(rows),photos=rows.filter(r=>r.has_photo).length,profiles=rows.filter(r=>r.has_profile).length;
 const pageSize=25,maxPage=Math.max(0,Math.ceil(filtered.length/pageSize)-1);page=Math.max(0,Math.min(page,maxPage));const visible=filtered.slice(page*pageSize,(page+1)*pageSize);
 const canEdit=can('manage_employee_hub'),canPrivate=can('view_employee_hub');
 const canFiles=can('download_employee_documents')||can('manage_employee_documents');
 el('page').innerHTML=`<div class="section-title"><h2>Employee Hub</h2><p>Permission-controlled personnel directory and HR records</p></div>
 <div class="kpis">${kpi('Workers in directory',rows.length,'♙',palette[0])}${kpi('Active workers',rows.filter(r=>r.active).length,'✓',palette[1])}${kpi('Profiles completed',profiles,'▦','var(--metric-teal)')}${canPrivate?kpi('Photos on file',photos,'▣','var(--metric-blue)'):kpi('Access scope','Basic','▣','var(--metric-neutral)')}</div>
 <div class="notice"><strong>${canPrivate?'Confidential HR access':'Basic employee directory'}.</strong> ${canPrivate?'Contact details and residential addresses are confidential. Document access requires an additional permission.':'Private contact details, residential addresses, photographs and employee documents are hidden from this account.'} All confidential actions are permission-controlled and audited where applicable.</div>
 <div class="employee-toolbar"><label>Find employee<input id="employee-search" type="search" value="${esc(employeeState.search)}" placeholder="Search name, reference, trade or employer"></label>${canEdit?'<div class="employee-toolbar-actions"><button class="outline" type="button" id="employee-bulk-open">⇧ Bulk import CSV</button><button class="primary" type="button" id="employee-new">+ Add employee</button></div>':''}</div>
 ${section('Employee directory',filtered.length?table(['Employee','Reference','Role / trade','Group','Status','Access'],visible.map(r=>`<tr>
 <td><div class="employee-name-cell">${avatarMarkup(r)}<div><strong>${esc(r.display_name)}</strong><div class="small-text">${r.has_profile?'Profile added':'Profile not yet completed'}</div></div></div></td>
 <td>${esc(r.worker_ref)}</td><td>${esc(r.job_title||r.trade||'—')}</td><td>${esc(state.groups.find(g=>g.id===r.group_id)?.name||'—')}</td><td><span class="tag ${r.active?'good':'warning'}">${r.active?'Active':'Inactive'}</span></td>
 <td><div class="employee-actions">${canPrivate?`<button class="outline small" data-employee-edit="${r.worker_id}">${canEdit?'Edit details':'View HR details'}</button>`:''}${canFiles?`<button class="outline small" data-employee-files="${r.worker_id}">Photo & documents</button>`:''}${!canPrivate&&!canFiles?'Basic view only':''}</div></td></tr>`)):
 blank('No employees match','Change your search filter or ask HR to add an employee'), 'Profiles are linked to Worker Directory without changing attendance history.')}
 <div class="employee-toolbar"><span class="small-text">${filtered.length?`${page*pageSize+1}–${Math.min((page+1)*pageSize,filtered.length)} / ${filtered.length}`:'0'}</span><div class="employee-toolbar-actions"><button type="button" class="outline small" id="employee-prev" ${page===0?'disabled':''}>‹ Previous</button><button type="button" class="outline small" id="employee-next" ${page===maxPage?'disabled':''}>Next ›</button></div></div>`;
 el('employee-prev').onclick=()=>showEmployeeHub(rows,page-1);el('employee-next').onclick=()=>showEmployeeHub(rows,page+1);
 el('employee-search').oninput=e=>{employeeState.search=e.target.value;const search=e.target.selectionStart;showEmployeeHub(rows,0).then(()=>{const field=el('employee-search');field?.focus();if(field){field.setSelectionRange(search,search);}}).catch(err=>notify(err.message,'error'))};
 if(canEdit){el('employee-new').onclick=()=>openEmployeeEditor();el('employee-bulk-open').onclick=openEmployeeBulkImport;}
 document.querySelectorAll('[data-employee-edit]').forEach(b=>b.onclick=()=>openEmployeeEditor(Number(b.dataset.employeeEdit)));
 document.querySelectorAll('[data-employee-files]').forEach(b=>b.onclick=()=>openEmployeeFiles(Number(b.dataset.employeeFiles)));
}
// Two-stage bulk import: client retains a selected File; the server validates both calls.
function openEmployeeBulkImport(){
 if(!can('manage_employee_hub')){notify('Only authorised HR editors may bulk import employees.','error');return;}
 el('employee-bulk-form').reset();employeeBulkState.preview=null;employeeBulkState.busy=false;
 el('employee-bulk-preview').innerHTML='';el('employee-bulk-result').textContent='';
 el('employee-bulk-commit').disabled=true;el('employee-bulk-preview-button').disabled=false;
 el('employee-bulk-dialog').showModal();
}
function employeeBulkResetPreview(){
 employeeBulkState.preview=null;
 el('employee-bulk-commit').disabled=true;
 el('employee-bulk-preview').innerHTML='';el('employee-bulk-result').textContent='';
}
async function previewEmployeeCsv(e){
 e.preventDefault();if(employeeBulkState.busy||!can('manage_employee_hub'))return;
 const file=el('employee-bulk-file').files?.[0];
 if(!file){notify('Choose a CSV file first.','error');return;}
 if(file.size>2*1024*1024){notify('CSV exceeds the 2 MB limit.','error');return;}
 employeeBulkState.busy=true;
 employeeBulkResetPreview();el('employee-bulk-preview-button').disabled=true;
 el('employee-bulk-preview').innerHTML='<p class="small-text">Validating employee records...</p>';
 try{
  const data=new FormData();data.append('file',file,file.name);
  const result=await api('/employee-hub/bulk/preview',{method:'POST',body:data,form:true});
  employeeBulkState.preview={...result,file};
  const counts=result.counts;
  const visible=[...result.rows.filter(r=>r.status==='error'),...result.rows.filter(r=>r.status!=='error')].slice(0,100);
  const status=r=>r.status==='create'?'Ready to add':r.status==='skip'?'Already exists':'Invalid';
  el('employee-bulk-preview').innerHTML=`<div class="bulk-csv-summary"><span class="tag good">${counts.ready} ready</span><span class="tag">${counts.duplicates} existing - skip</span><span class="tag ${counts.errors?'bad':'good'}">${counts.errors} errors</span></div>
   ${table(['Line','Worker reference','Employee','Group','Result'],visible.map(r=>`<tr><td>${r.line}</td><td>${esc(r.worker_ref)}</td><td>${esc(r.display_name)}</td><td>${esc(r.group_name||'Unassigned')}</td><td><span class="tag ${r.status==='error'?'bad':r.status==='create'?'good':''}">${status(r)}</span>${r.issues.length?`<div class="bulk-csv-error">${r.issues.map(esc).join('; ')}</div>`:''}</td></tr>`))}
   ${result.rows.length>visible.length?`<p class="small-text">Showing ${visible.length} of ${result.rows.length} records. Errors are listed first.</p>`:''}
   <p class="small-text">Nothing has been saved yet. Existing employee references will be skipped; no existing records are overwritten.</p>`;
  el('employee-bulk-commit').disabled=!result.can_import;
  if(counts.errors)notify(`Correct ${counts.errors} invalid row(s) in the CSV and preview it again.`, 'error');
  else if(!counts.ready)notify('All employee references already exist. Nothing new to import.');
  else notify(`${counts.ready} employee(s) ready to import. Check the preview, then confirm.`);
 }catch(err){el('employee-bulk-preview').innerHTML=`<div class="statusbar error">${esc(err.message)}</div>`;notify(err.message,'error')}
 finally{employeeBulkState.busy=false;el('employee-bulk-preview-button').disabled=false;}
}
async function commitEmployeeCsv(){
 const preview=employeeBulkState.preview;
 if(!preview?.can_import||employeeBulkState.busy||!can('manage_employee_hub'))return;
 if(el('employee-bulk-file').files?.[0]!==preview.file){employeeBulkResetPreview();notify('The selected file changed. Preview again.','error');return;}
 employeeBulkState.busy=true;el('employee-bulk-commit').disabled=true;el('employee-bulk-preview-button').disabled=true;
 try{
  const data=new FormData();data.append('preview_sha256',preview.file_sha256);data.append('file',preview.file,preview.file.name);
  const result=await api('/employee-hub/bulk/commit',{method:'POST',body:data,form:true});
  employeeBulkState.preview=null;
  el('employee-bulk-file').value='';
  el('employee-bulk-preview').innerHTML='';
  el('employee-bulk-result').textContent=`Import complete: ${result.created} new employees added; ${result.skipped} existing references skipped. Employees now appear in Worker Directory and Employee Hub.`;
  await showEmployeeHub();notify(`Bulk import complete: ${result.created} new employees added.`);
 }catch(err){el('employee-bulk-commit').disabled=false;el('employee-bulk-result').textContent='Import failed: '+err.message;notify(err.message,'error')}
 finally{employeeBulkState.busy=false;el('employee-bulk-preview-button').disabled=false;}
}
function openEmployeeEditor(workerId=null){
 if(!can('view_employee_hub')){notify('Confidential HR details are restricted.','error');return;}
 if(!workerId&&!can('manage_employee_hub')){notify('Editing employee records requires HR edit permission.','error');return;}
 const form=el('employee-profile-form'),row=employeeState.profiles.find(x=>x.worker_id===workerId);
 form.reset();form.dataset.workerId=workerId?String(workerId):'';
 form.elements.namedItem('group_id').innerHTML=employeeGroupSelect();
 el('employee-active-wrap').hidden=!workerId;
 el('employee-profile-title').textContent=workerId?(can('manage_employee_hub')?'Edit employee details':'View employee details'):'Add employee';
 if(row){
  Object.entries(row).forEach(([key,value])=>{const field=form.elements.namedItem(key);if(field)field.value=value==null?'':String(value)});
  form.elements.namedItem('active').value=row.active?'true':'false';
 }else{form.elements.namedItem('country').value='United Kingdom';}
 form.querySelectorAll('input,select,textarea').forEach(input=>input.disabled=!can('manage_employee_hub'));
 form.querySelector('button[type=submit]').hidden=!can('manage_employee_hub');
 el('employee-profile-dialog').showModal();
}
async function saveEmployee(e){
 e.preventDefault();if(!can('manage_employee_hub'))return;const form=e.currentTarget,id=form.dataset.workerId;
 const body=Object.fromEntries(new FormData(form));
 body.group_id=body.group_id?Number(body.group_id):null;
 body.start_date=body.start_date||null;
 if(id)body.active=body.active==='true';else delete body.active;
 try{
  await api('/employee-hub/profiles'+(id?'/'+id:''),{method:id?'PATCH':'POST',body});
  el('employee-profile-dialog').close();await showEmployeeHub();notify(id?'Employee details updated.':'Employee created and linked to Worker Directory.');
 }catch(err){notify(err.message,'error')}
}
async function renderEmployeeFileList(){
 const id=employeeState.workerId;if(!id)return;
 if(!can('download_employee_documents')){
  el('employee-files-list').innerHTML='<div class="notice">Your role may upload new documents, but cannot view existing employee files or photographs. Ask an authorised HR user for document access.</div>';
  return;
 }
 const rows=await api(`/employee-hub/profiles/${id}/files`);
 const photo=rows.find(r=>r.kind==='photo'),docs=rows.filter(r=>r.kind==='document');
 const photoMarkup=photo?`<img class="employee-photo-large" src="/api/employee-hub/profiles/${id}/files/${photo.id}" alt="Saved employee profile photograph">`:
 '<div class="employee-photo-placeholder">No photograph on file</div>';
 el('employee-files-list').innerHTML=`<div class="employee-file-preview">${photoMarkup}<div><strong>Profile photograph</strong><p class="small-text">Photographs are confidential. Original images are normalised and GPS metadata is stripped.</p></div></div>
 ${docs.length?table(['Document','Category','Uploaded','Actions'],docs.map(d=>`<tr><td>${esc(d.original_name)}</td><td>${esc(d.category)}</td><td>${esc(d.created_at.slice(0,16).replace('T',' '))}</td><td><div class="employee-actions"><a class="outline small" target="_blank" rel="noopener noreferrer" href="/api/employee-hub/profiles/${id}/files/${d.id}">View</a><a class="outline small" href="/api/employee-hub/profiles/${id}/files/${d.id}?download=true">Download</a>${can('archive_employee_documents')?`<button class="outline small" data-archive-employee-file="${d.id}">Archive</button>`:''}</div></td></tr>`)):
 '<p class="small-text">No supporting documents uploaded yet.</p>'}`;
 document.querySelectorAll('[data-archive-employee-file]').forEach(b=>b.onclick=async()=>{
  if(!await confirmInside('Archive employee document','Remove this document from the active employee profile? The action is audited.'))return;
  try{await api(`/employee-hub/profiles/${id}/files/${b.dataset.archiveEmployeeFile}/archive`,{method:'POST'});await renderEmployeeFileList();notify('Document archived.')}catch(err){notify(err.message,'error')}
 });
}
async function openEmployeeFiles(workerId){
 if(!can('download_employee_documents')&&!can('manage_employee_documents')){notify('Employee document access is restricted.','error');return;}
 employeeState.workerId=workerId;stopEmployeeCamera();
 const row=employeeState.profiles.find(r=>r.worker_id===workerId);
 el('employee-files-title').textContent=`Photographs & documents · ${row?.display_name||'Worker'}`;
 el('employee-photo-file').value='';el('employee-document-form').reset();
 document.querySelector('.employee-media-actions').hidden=!can('manage_employee_documents');
 el('employee-document-form').hidden=!can('manage_employee_documents');
 await renderEmployeeFileList();el('employee-files-dialog').showModal();
}
async function uploadEmployeeFile(file,kind,category='other'){
 if(!file||!employeeState.workerId||!can('manage_employee_documents'))return;
 const form=new FormData();form.append('kind',kind);form.append('category',category);form.append('file',file,file.name||'camera-photo.jpg');
 try{
  await api(`/employee-hub/profiles/${employeeState.workerId}/files`,{method:'POST',body:form,form:true});
  await renderEmployeeFileList();
  if(state.page==='employeehub')await showEmployeeHub();
  notify(kind==='photo'?'Employee photograph saved securely.':'Employee document uploaded.');
 }catch(err){notify(err.message,'error')}
}
function stopEmployeeCamera(){
 if(employeeState.stream){employeeState.stream.getTracks().forEach(t=>t.stop());employeeState.stream=null;}
 const video=el('employee-camera-preview');if(video)video.srcObject=null;
 const box=el('employee-camera-box');if(box)box.hidden=true;
}
async function openEmployeeCamera(kind='photo'){
 employeeState.captureKind=kind;
 if(!navigator.mediaDevices?.getUserMedia){notify('Camera access requires HTTPS or localhost and a supported browser. Upload a photograph instead.','error');return;}
 try{
  stopEmployeeCamera();
  const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:kind==='photo'?'user':'environment',width:{ideal:1280},height:{ideal:720}},audio:false});
  employeeState.stream=stream;const video=el('employee-camera-preview');video.srcObject=stream;
  el('employee-camera-box').hidden=false;await video.play();
 }catch(err){stopEmployeeCamera();notify('Camera permission was not granted or the camera is unavailable. You can upload a photograph.','error');}
}
async function captureEmployeePhoto(){
 const video=el('employee-camera-preview');if(!employeeState.stream||!video.videoWidth){notify('Camera not ready.','error');return;}
 const canvas=document.createElement('canvas');canvas.width=video.videoWidth;canvas.height=video.videoHeight;
 canvas.getContext('2d').drawImage(video,0,0);
 const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',0.88));
 stopEmployeeCamera();if(blob){const kind=employeeState.captureKind;const category=kind==='document'?el('employee-document-form').elements.namedItem('category').value:'other';await uploadEmployeeFile(new File([blob],`${kind}-${Date.now()}.jpg`,{type:'image/jpeg'}),kind,category);}
}
function clearAiChat(){
 aiState.history=[];el('ai-messages').innerHTML='';aiMessage('bot','Ask about authorised operational records. Chat history is not saved.');
}
function updateAiVisibility(){
 const visible=Boolean(state.user&&can('use_ai_assistant'));
 const root=el('ai-float');if(!root)return;
 root.hidden=!visible;el('ai-topbar').hidden=!visible;
 el('ai-settings-open').hidden=!visible||state.user?.role!=='admin';
 el('ai-history-scope').hidden=!visible||!(can('view_dashboard')||can('view_exceptions'));
 const identity=visible?state.user.username:null;
 if(identity!==aiState.identity||!visible){
  aiState.identity=identity;aiState.epoch++;aiState.configured=false;aiState.provider=null;aiState.model=null;aiState.busy=false;
  el('ai-send').disabled=false;el('ai-clear-chat').disabled=false;el('ai-settings-open').disabled=false;el('ai-refresh').disabled=false;el('ai-thinking').hidden=true;el('ai-float-panel').hidden=true;el('ai-float-open').hidden=false;
  if(el('ai-settings-dialog').open)el('ai-settings-dialog').close();clearAiChat();clearAiScope();
 }
}
function clearAiScope(){el('ai-start').value='';el('ai-end').value='';el('ai-group').value='';el('ai-compare').checked=false;el('ai-analytical').checked=false;}
function aiMessage(role,text){
 const container=el('ai-messages'),item=document.createElement('div');
 item.className='ai-bubble '+(role==='user'?'ai-user':'ai-bot');item.textContent=text;
 container.appendChild(item);container.scrollTop=container.scrollHeight;
}
async function refreshAiStatus(){
 const epoch=aiState.epoch;aiState.configured=false;el('ai-connect-status').textContent='Checking AI connection…';
 try{
  const status=await api('/ai/status');if(epoch!==aiState.epoch)return;
  if(aiState.provider!==null&&(aiState.provider!==status.provider_id||aiState.model!==status.model))clearAiChat();
  aiState.configured=status.configured;aiState.provider=status.provider_id;aiState.model=status.model;
  el('ai-connect-status').textContent=status.configured?`${status.provider} · ${status.model} · Read-only`:`${status.provider} · Setup required`;
  el('ai-connect-status').title=status.note;
  if(!status.configured)aiMessage('bot',status.note);
 }catch(err){if(epoch===aiState.epoch){el('ai-connect-status').textContent='Service unavailable';aiMessage('bot',err.message);}}
}
async function openAiPanel(){
 el('ai-float-panel').hidden=false;el('ai-float-open').hidden=true;el('ai-question').focus();
 const selected=el('ai-group').value;
 el('ai-group').innerHTML=`<option value="">${esc(oiT('All teams'))}</option>`+allGroups().map(g=>`<option value="${g.id}">${esc(g.name)}</option>`).join('');el('ai-group').value=selected;
 await refreshAiStatus();
}
function syncAiProviderFields(){
 const p=el('ai-provider').value;
 el('ai-local-model-field').hidden=p!=='ollama';el('ai-cloud-model-field').hidden=p!=='openai';
 el('ai-provider-note').textContent=p==='ollama'?'Inference via the local Ollama server. Keep Ollama cloud features disabled.':p==='openai'?'Cloud inference sends questions and authorised summaries to OpenAI. No automatic fallback.':'The assistant will not answer questions.';
}
async function discoverAiSettings(){
 const epoch=aiState.epoch;el('ai-settings-save').disabled=true;el('ai-settings-status').textContent='Checking configuration…';
 try{
  const s=await api('/ai/settings');if(epoch!==aiState.epoch)return;
  el('ai-provider').value=s.saved_provider;
  const modelList=el('ai-local-model');modelList.replaceChildren();
  for(const name of s.models){const opt=document.createElement('option');opt.value=name;opt.textContent=name;modelList.appendChild(opt);}
  if(s.saved_provider==='ollama'&&s.models.includes(s.model))modelList.value=s.model;
  el('ai-cloud-model').value=s.saved_provider==='openai'?s.saved_model:s.openai_model;
  el('ai-settings-status').textContent=`${s.models.length} installed local model(s) detected. ${s.note}`;
  syncAiProviderFields();el('ai-settings-save').disabled=false;
 }catch(err){if(epoch===aiState.epoch)el('ai-settings-status').textContent=err.message;}
}
async function saveAiSettings(e){
 e.preventDefault();const epoch=aiState.epoch;const p=el('ai-provider').value;
 const model=p==='ollama'?el('ai-local-model').value:p==='openai'?el('ai-cloud-model').value.trim():'';
 if(p!=='disabled'&&!model){el('ai-settings-status').textContent='Select a model first.';return;}
 el('ai-settings-save').disabled=true;
 try{await api('/ai/settings',{method:'PUT',body:{provider:p,model}});if(epoch!==aiState.epoch)return;clearAiChat();el('ai-settings-dialog').close();await refreshAiStatus();}
 catch(err){if(epoch===aiState.epoch)el('ai-settings-status').textContent=err.message;}
 finally{el('ai-settings-save').disabled=false;}
}
async function askAi(e,preset=null){
 if(e)e.preventDefault();if(aiState.busy)return;
 const input=el('ai-question'),question=(preset??input.value).trim();if(!question)return;
 if(!aiState.configured){aiMessage('bot','AI is not ready. Refresh the connection or ask your administrator to configure a provider.');return;}
 const start=el('ai-start').value,end=el('ai-end').value;
 const analytical=!el('ai-history-scope').hidden&&el('ai-analytical').checked;const scoped=!el('ai-history-scope').hidden&&(start||end||analytical);
 if(scoped&&(!start||!end||start>end)){aiMessage('bot','Select a valid start and end date.');return;}
 const previous=aiState.history.slice(-8),epoch=aiState.epoch;
 const body={question,history:previous,expected_provider:aiState.provider,expected_model:aiState.model};
 if(scoped)Object.assign(body,{start,end,group_id:el('ai-group').value?Number(el('ai-group').value):null,compare_previous:el('ai-compare').checked,analytical});
 aiMessage('user',question);input.value='';aiState.busy=true;el('ai-send').disabled=true;el('ai-thinking').hidden=false;el('ai-clear-chat').disabled=true;el('ai-settings-open').disabled=true;el('ai-refresh').disabled=true;
 try{
  const result=await api('/ai/chat',{method:'POST',body});if(epoch!==aiState.epoch)return;
  aiMessage('bot',result.answer);aiState.history=[...previous,{role:'user',content:question},{role:'assistant',content:result.answer.slice(0,1800)}].slice(-8);
 }catch(err){if(epoch===aiState.epoch)aiMessage('bot','Unable to answer: '+err.message);}
 finally{if(epoch===aiState.epoch){aiState.busy=false;el('ai-send').disabled=false;el('ai-thinking').hidden=true;el('ai-clear-chat').disabled=false;el('ai-settings-open').disabled=false;el('ai-refresh').disabled=false;input.focus();}}
}
function analyticalText(result){
 const names={shortage:'Calculated shortages',no_shows:'Reported no-shows',late:'Late arrivals',near_miss:'Reported near misses',before_count:'Changes before 15:00',after_count:'Changes after 15:00'};
 const lines=[`${oiT('Analytical intelligence')} · ${result.start} – ${result.end}`];
 for(const [key,m] of Object.entries(result.metrics)){const t=result.trends[key],f=result.forecasts[key];lines.push(`\n${oiT(names[key])}: ${oiNumber(m.total)} · ${oiT('Coverage')}: ${oiNumber(m.coverage_pct)}% (${m.known_group_days}/${m.expected_group_days})`);lines.push(`${oiT('Latest 7 days')}: ${oiNumber(t.latest_7d)} / ${oiT('Preceding 7 days')}: ${oiNumber(t.preceding_7d)}`);if(f){lines.push(`${oiT('7-day estimate')}: ${oiNumber(f.seven_day_estimate)} · ${oiT('Backtest MAE')}: ${oiNumber(f.backtest_mae)} (n=${f.backtest_days})`);if(f.seven_day_estimate!==null)lines.push(f.daily.map(d=>`${d.date}: ${oiNumber(d.estimate)}`).join(' · '));}if(result.rankings[key]?.length)lines.push(`${oiT('Team rankings')}: `+result.rankings[key].slice(0,3).map(r=>`${r.team}: ${oiNumber(r.total)}`).join(' · '));}
 lines.push(`\n${oiT('Anomaly flags')}: ${result.anomalies.length}`);for(const a of result.anomalies.slice(0,6))lines.push(`${a.date} · ${oiT(names[a.metric])}: ${oiNumber(a.value)} (threshold ${oiNumber(a.threshold)})`);lines.push('\n'+result.method);return lines.join('\n');
}
async function runAnalyticalEvidence(){const start=el('ai-start').value,end=el('ai-end').value,group=el('ai-group').value;if(!start||!end||start>end){aiMessage('bot','Select a valid historical date range.');return;}const epoch=aiState.epoch,button=el('ai-run-analysis');if(button.disabled)return;button.disabled=true;try{const r=await api(`/ai/analytics?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}${group?'&group_id='+encodeURIComponent(group):''}`);if(epoch===aiState.epoch){aiMessage('bot',analyticalText(r));el('ai-analytical').checked=true;}}catch(err){if(epoch===aiState.epoch)aiMessage('bot',err.message);}finally{button.disabled=false;}}
function initEmployeeAi(){
 el('ai-run-analysis').onclick=runAnalyticalEvidence;
 el('employee-profile-form').addEventListener('submit',saveEmployee);
 el('employee-bulk-form').addEventListener('submit',previewEmployeeCsv);
 el('employee-bulk-file').addEventListener('change',employeeBulkResetPreview);
 el('employee-bulk-commit').addEventListener('click',commitEmployeeCsv);
 el('employee-bulk-dialog').addEventListener('close',()=>{employeeBulkState.preview=null;el('employee-bulk-form').reset();});
 el('employee-files-dialog').addEventListener('close',stopEmployeeCamera);
 el('employee-files-close').onclick=()=>el('employee-files-dialog').close();
 el('employee-photo-file').addEventListener('change',async e=>{const file=e.target.files?.[0];if(file)await uploadEmployeeFile(file,'photo');e.target.value='';});
 el('employee-open-camera').onclick=()=>openEmployeeCamera('photo');
 el('employee-scan-document').onclick=()=>openEmployeeCamera('document');
 el('employee-camera-close').onclick=stopEmployeeCamera;
 el('employee-camera-capture').onclick=captureEmployeePhoto;
 el('employee-document-form').addEventListener('submit',async e=>{e.preventDefault();const form=e.currentTarget;
  const file=form.elements.namedItem('file').files?.[0];const category=form.elements.namedItem('category').value;
  if(file)await uploadEmployeeFile(file,'document',category);form.reset();});
 el('ai-float-open').onclick=openAiPanel;el('ai-topbar').onclick=openAiPanel;
 el('ai-float-close').onclick=()=>{el('ai-float-panel').hidden=true;el('ai-float-open').hidden=false;};
 el('ai-ask-form').addEventListener('submit',askAi);
 el('ai-refresh').onclick=refreshAiStatus;
 el('ai-clear-chat').onclick=clearAiChat;
 el('ai-clear-scope').onclick=clearAiScope;
 el('ai-use-dashboard').onclick=()=>{el('ai-start').value=state.filters.start||'';el('ai-end').value=state.filters.end||'';el('ai-group').value=state.filters.group_id||'';};
 el('ai-settings-open').onclick=()=>{el('ai-settings-dialog').showModal();discoverAiSettings();};
 el('ai-settings-close').onclick=()=>el('ai-settings-dialog').close();
 el('ai-provider').onchange=syncAiProviderFields;
 el('ai-settings-refresh').onclick=discoverAiSettings;
 el('ai-settings-form').addEventListener('submit',saveAiSettings);
 document.querySelectorAll('[data-ai-question]').forEach(b=>b.onclick=()=>askAi(null,b.dataset.aiQuestion));
 updateAiVisibility();
}
initEmployeeAi();
