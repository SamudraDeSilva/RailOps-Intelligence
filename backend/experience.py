"""v0.7.4: self-only account profiles, and auditable shift handovers.
Single-organisation preview. No HR contact/address data or employee documents on these APIs.
"""
from datetime import date, timedelta
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from .database import db_session
from .models import (User, Worker, Group, EmployeeProfile, EmployeeAccountLink, EmployeeDocument,
    CrewShift, ShiftAssignment, ActionTask, Alert, ShiftHandover, Audit, utcnow)
from .security import current_user
from .permissions import require_permission, effective_permissions
from .workflows import emit
from .employee_hub import VAULT

router = APIRouter(prefix='/api/experience', tags=['Account and Handovers'])


def account_link(db, user):
    link=db.scalar(select(EmployeeAccountLink).where(EmployeeAccountLink.user_id==user.id))
    worker=db.get(Worker,link.worker_id) if link else None
    return worker


def active_photo(db, worker):
    if worker is None:return None
    return db.scalar(select(EmployeeDocument).where(EmployeeDocument.worker_id==worker.id,
      EmployeeDocument.kind=='photo',EmployeeDocument.archived_at.is_(None))
      .order_by(EmployeeDocument.id.desc()).limit(1))

@router.get('/me')
def my_profile(user=Depends(current_user), db:Session=Depends(db_session)):
    return {'user_id':user.id,'username':user.username,'role':user.role,'permissions':sorted(effective_permissions(user)),
      'display_name':user.username.replace('_',' ').replace('-',' ').title(),
      'worker_ref':None,'trade':None,'group':None,'job_title':None,'employer':'','has_photo':False,'linked_employee':False}

@router.get('/me/avatar')
def my_avatar(user=Depends(current_user),db:Session=Depends(db_session)):
    photo=active_photo(db,account_link(db,user))
    if not photo:raise HTTPException(404,'No profile photograph on record')
    if photo.mime_type not in {'image/jpeg','image/png','image/webp'}:raise HTTPException(404,'No valid photograph')
    file=VAULT / photo.stored_name
    if not file.is_file():raise HTTPException(404,'Profile photograph unavailable')
    response=FileResponse(file,media_type=photo.mime_type)
    response.headers['Cache-Control']='no-store, private'
    response.headers['X-Content-Type-Options']='nosniff'
    return response

def can_view(user,h):
    perms=effective_permissions(user)
    return ('manage_handovers' in perms or user.id in (h.from_user_id,h.to_user_id))


def handover_row(db,h,user):
    shift=db.get(CrewShift,h.shift_id)
    group=db.get(Group,shift.group_id) if shift else None
    sender=db.get(User,h.from_user_id)
    receiver=db.get(User,h.to_user_id)
    ids=json.loads(h.task_ids_json or '[]')
    visible=[]
    perms=effective_permissions(user)
    if 'view_tasks' in perms:
        for task_id in ids[:25]:
            task=db.get(ActionTask,task_id)
            if task and ('manage_tasks' in perms or user.id in (task.assigned_to,task.created_by)):
                visible.append({'id':task.id,'title':task.title,'status':task.status})
    incoming_shift=db.get(CrewShift,h.incoming_shift_id) if h.incoming_shift_id else None
    return {'id':h.id,'shift_id':h.shift_id,'incoming_shift_id':h.incoming_shift_id,
        'incoming_shift_time':incoming_shift.start_time+' - '+incoming_shift.end_time if incoming_shift else None,
        'incoming_service_date':incoming_shift.service_date.isoformat() if incoming_shift else None,
        'group':group.name if group else '',
        'service_date':shift.service_date.isoformat() if shift else '',
        'shift_time':(shift.start_time+' - '+shift.end_time) if shift else '',
        'from_user_id':h.from_user_id,'to_user_id':h.to_user_id,
        'from_name':sender.username if sender else 'Former user',
        'to_name':receiver.username if receiver else 'Former user',
        'summary':h.summary,'notes':h.notes,'task_ids':ids,'visible_tasks':visible,
        'status':h.status,'created_at':h.created_at.isoformat(),
        'submitted_at':h.submitted_at.isoformat() if h.submitted_at else None,
        'acknowledged_at':h.acknowledged_at.isoformat() if h.acknowledged_at else None}


def audit(db,user,action,h):
    db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='user',
        action=action,object_type='shift_handover',object_id=h.id,details=''))

@router.get('/handovers/users')
def handover_users(user=Depends(require_permission('manage_handovers')),db:Session=Depends(db_session)):
    return [{'id':u.id,'username':u.username} for u in db.scalars(select(User).where(User.enabled.is_(True)).order_by(User.username)).all()
            if 'view_handovers' in effective_permissions(u)]

@router.get('/handovers/shifts')
def handover_shifts(user=Depends(require_permission('view_handovers')),db:Session=Depends(db_session)):
    start=date.today()-timedelta(days=30);end=date.today()+timedelta(days=30)
    shifts=db.scalars(select(CrewShift).where(CrewShift.service_date.between(start,end),CrewShift.status!='cancelled')
                     .order_by(CrewShift.service_date.desc(),CrewShift.start_time).limit(200)).all()
    return [{'id':s.id,'service_date':s.service_date.isoformat(),'group':(db.get(Group,s.group_id).name if db.get(Group,s.group_id) else ''),
        'time':s.start_time+' - '+s.end_time} for s in shifts]

@router.get('/handovers/context')
def handover_context(shift_id:int,user=Depends(require_permission('view_handovers')),db:Session=Depends(db_session)):
    shift=db.get(CrewShift,shift_id)
    if not shift:raise HTTPException(404,'Unknown shift')
    assignments=db.scalars(select(ShiftAssignment).where(ShiftAssignment.shift_id==shift.id)).all()
    active=sum(a.attendance_status not in {'absent','no_show'} for a in assignments)
    perms=effective_permissions(user)
    incidents=[]
    if 'view_safety' in perms:
        incidents=[{'id':a.id,'title':a.title,'severity':a.severity} for a in db.scalars(
           select(Alert).where(Alert.group_id==shift.group_id,Alert.status!='Resolved').order_by(Alert.id.desc()).limit(8)).all()]
    return {'planned':shift.planned_headcount,'assigned_not_absent':active,
      'unfilled':max(0,shift.planned_headcount-active),'incidents':incidents,
      'note':'These figures reflect recorded assignments, not independently verified attendance.'}

@router.get('/handovers/tasks')
def handover_tasks(shift_id:int,user=Depends(require_permission('manage_handovers')),db:Session=Depends(db_session)):
    if 'view_tasks' not in effective_permissions(user):return []
    shift=db.get(CrewShift,shift_id)
    if not shift:raise HTTPException(404,'Unknown shift')
    q=select(ActionTask).where(ActionTask.group_id==shift.group_id,
                              ActionTask.status.in_(['open','in_progress','blocked']))
    if 'manage_tasks' not in effective_permissions(user):q=q.where(or_(ActionTask.assigned_to==user.id,ActionTask.created_by==user.id))
    return [{'id':t.id,'title':t.title,'priority':t.priority} for t in db.scalars(q.order_by(ActionTask.id.desc()).limit(50)).all()]

@router.get('/handovers')
def list_handovers(user=Depends(require_permission('view_handovers')),db:Session=Depends(db_session)):
    q=select(ShiftHandover)
    if 'manage_handovers' not in effective_permissions(user):
        q=q.where(or_(ShiftHandover.from_user_id==user.id,ShiftHandover.to_user_id==user.id))
    return [handover_row(db,h,user) for h in db.scalars(q.order_by(ShiftHandover.id.desc()).limit(100)).all()]

class HandoverCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    shift_id:int
    incoming_shift_id:int|None=None
    to_user_id:int
    summary:str=Field(min_length=3,max_length=2500)
    notes:str=Field(default='',max_length=2500)
    task_ids:list[int]=Field(default_factory=list,max_length=25)


def validate_payload(db,user,shift_id,to_user_id,task_ids,incoming_shift_id=None):
    shift=db.get(CrewShift,shift_id)
    if not shift or shift.status=='cancelled':raise HTTPException(422,'Select an active shift')
    if incoming_shift_id is not None:
        incoming=db.get(CrewShift,incoming_shift_id)
        if not incoming or incoming.status=='cancelled' or incoming.id==shift.id or incoming.group_id!=shift.group_id or incoming.service_date<shift.service_date:
            raise HTTPException(422,'Select a later incoming shift from the same group')
    target=db.get(User,to_user_id)
    if not target or not target.enabled or 'view_handovers' not in effective_permissions(target):
        raise HTTPException(422,'Select an active user authorised to receive handovers')
    if user.id==target.id:raise HTTPException(422,'An outgoing supervisor cannot acknowledge their own handover')
    if len(task_ids)!=len(set(task_ids)):raise HTTPException(422,'Duplicate task references')
    for tid in task_ids:
        task=db.get(ActionTask,tid)
        if not task or task.group_id!=shift.group_id or 'view_tasks' not in effective_permissions(user) or (
           'manage_tasks' not in effective_permissions(user) and user.id not in (task.assigned_to,task.created_by)):
            raise HTTPException(422,'Only authorised tasks from the selected shift group may be linked')
    return shift

@router.post('/handovers')
def create_handover(body:HandoverCreate,user=Depends(require_permission('manage_handovers')),db:Session=Depends(db_session)):
    validate_payload(db,user,body.shift_id,body.to_user_id,body.task_ids,body.incoming_shift_id)
    h=ShiftHandover(shift_id=body.shift_id,incoming_shift_id=body.incoming_shift_id,from_user_id=user.id,to_user_id=body.to_user_id,
      summary=body.summary.strip(),notes=body.notes.strip(),task_ids_json=json.dumps(body.task_ids))
    db.add(h);db.flush();audit(db,user,'HANDOVER_CREATED',h);db.commit()
    return handover_row(db,h,user)

@router.put('/handovers/{handover_id}')
def edit_handover(handover_id:int,body:HandoverCreate,user=Depends(require_permission('manage_handovers')),db:Session=Depends(db_session)):
    h=db.get(ShiftHandover,handover_id)
    if not h:raise HTTPException(404,'Handover not found')
    if h.status!='draft':raise HTTPException(409,'Submitted handovers cannot be edited')
    if h.from_user_id!=user.id:raise HTTPException(403,'Only the outgoing author may edit a handover draft')
    validate_payload(db,user,body.shift_id,body.to_user_id,body.task_ids,body.incoming_shift_id)
    h.shift_id=body.shift_id;h.incoming_shift_id=body.incoming_shift_id;h.to_user_id=body.to_user_id;h.summary=body.summary.strip()
    h.notes=body.notes.strip();h.task_ids_json=json.dumps(body.task_ids);h.updated_at=utcnow()
    audit(db,user,'HANDOVER_UPDATED',h);db.commit()
    return handover_row(db,h,user)

@router.post('/handovers/{handover_id}/submit')
def submit_handover(handover_id:int,user=Depends(require_permission('manage_handovers')),db:Session=Depends(db_session)):
    h=db.get(ShiftHandover,handover_id)
    if not h:raise HTTPException(404,'Handover not found')
    if h.from_user_id!=user.id:raise HTTPException(403,'Only the outgoing author may submit')
    if h.status!='draft':raise HTTPException(409,'Handover already submitted')
    target=db.get(User,h.to_user_id)
    if not target or not target.enabled:raise HTTPException(422,'Incoming supervisor is no longer active')
    h.status='submitted';h.submitted_at=utcnow();h.updated_at=utcnow()
    emit(db,h.to_user_id,'handover','Shift handover awaiting your acknowledgement',
         'Review shift handover #'+str(h.id),h.id)
    audit(db,user,'HANDOVER_SUBMITTED',h);db.commit()
    return handover_row(db,h,user)

@router.post('/handovers/{handover_id}/acknowledge')
def acknowledge_handover(handover_id:int,user=Depends(require_permission('view_handovers')),db:Session=Depends(db_session)):
    h=db.get(ShiftHandover,handover_id)
    if not h:raise HTTPException(404,'Handover not found')
    if h.to_user_id!=user.id:raise HTTPException(403,'Only the assigned incoming supervisor can acknowledge')
    if h.status!='submitted':raise HTTPException(409,'Handover is not awaiting acknowledgement')
    h.status='acknowledged';h.acknowledged_at=utcnow();h.updated_at=utcnow()
    emit(db,h.from_user_id,'handover','Shift handover acknowledged','The incoming supervisor acknowledged the handover.',h.id)
    audit(db,user,'HANDOVER_ACKNOWLEDGED',h);db.commit()
    return handover_row(db,h,user)
