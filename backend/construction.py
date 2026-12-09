"""Additive v0.5 preview: crew shift allocation, attendance confirmation, PPE stock ledger.

The existing WhatsApp attendance_reports table and calculations are deliberately untouched.
This module is single-organisation and group-scoped until tenant/site isolation is built.
"""
from datetime import date, datetime, timedelta
import json, re
from collections import defaultdict
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select, update, func, and_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import db_session
from .models import (User, Group, Attendance, ChangeEntry, Worker, CrewShift,
                     ShiftAssignment, PPEItem, PPEStore, PPEBalance, PPERequest,
                     PPEMovement, PPEReturnBatch, Audit, utcnow)
from .permissions import require_permission, effective_permissions

router = APIRouter(prefix='/api', tags=['Attendance, Shifts and PPE'])


def fail_if(condition, code, message):
    if condition: raise HTTPException(code, message)


def audit(db, user, action, kind, obj, details='', before=None, after=None):
    # Explicitly avoid worker names and private operational message bodies in snapshots.
    db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='user',
                 action=action,object_type=kind,object_id=obj,details=str(details)[:300],
                 before_json=json.dumps(before,default=str) if before is not None else None,
                 after_json=json.dumps(after,default=str) if after is not None else None))


def group(db, id, active=True):
    value = db.get(Group,id)
    fail_if(value is None, 404, 'Operational group not found')
    fail_if(active and not value.active, 409, 'Operational group is archived')
    return value


def worker_row(w):
    return {'id':w.id,'worker_ref':w.worker_ref,'display_name':w.display_name,
            'trade':w.trade,'group_id':w.group_id,'active':w.active}


def shift_range(shift):
    start=datetime.combine(shift.service_date,datetime.strptime(shift.start_time,'%H:%M').time())
    end=datetime.combine(shift.service_date,datetime.strptime(shift.end_time,'%H:%M').time())
    if shift.overnight:end+=timedelta(days=1)
    return start,end


def serialize_shift(db,shift, include_assignments=True, show_worker_names=True, *, loaded=None):
    group_name=(loaded[0][shift.group_id] if loaded is not None else db.get(Group,shift.group_id)).name
    record={'id':shift.id,'group_id':shift.group_id,'group_name':group_name,
            'service_date':shift.service_date.isoformat(),'start_time':shift.start_time,
            'end_time':shift.end_time,'overnight':shift.overnight,'location':shift.location,
            'supervisor':shift.supervisor,'planned_headcount':shift.planned_headcount,
            'notes':shift.notes,'status':shift.status}
    if include_assignments:
        assignments=loaded[1].get(shift.id,[]) if loaded is not None else db.scalars(select(ShiftAssignment).where(ShiftAssignment.shift_id==shift.id).order_by(ShiftAssignment.id)).all()
        record['assignments']=[{'id':a.id,'worker_id':a.worker_id,
           'worker_name':(loaded[2][a.worker_id] if loaded is not None else db.get(Worker,a.worker_id)).display_name if show_worker_names else 'Restricted',
           'attendance_status':a.attendance_status,
           'verified_at':a.verified_at.isoformat() if a.verified_at else None} for a in assignments]
    return record



def load_roster(db,shifts,show_names=False):
    if not shifts: return {},{},{}
    groups={g.id:g for g in db.scalars(select(Group).where(Group.id.in_({s.group_id for s in shifts}))).all()}
    assignments=defaultdict(list); ids=[s.id for s in shifts]
    for i in range(0,len(ids),500):
        for a in db.scalars(select(ShiftAssignment).where(ShiftAssignment.shift_id.in_(ids[i:i+500])).order_by(ShiftAssignment.id)).all():
            assignments[a.shift_id].append(a)
    workers={}
    if show_names:
        ids=sorted({a.worker_id for rows in assignments.values() for a in rows})
        for i in range(0,len(ids),500):
            workers.update({w.id:w for w in db.scalars(select(Worker).where(Worker.id.in_(ids[i:i+500]))).all()})
    return groups,assignments,workers

class WorkerCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    worker_ref:str=Field(min_length=1,max_length=40)
    display_name:str=Field(min_length=2,max_length=120)
    trade:str=Field(default='',max_length=100)
    group_id:int | None=None

class WorkerUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    worker_ref:str | None=Field(default=None,min_length=1,max_length=40)
    display_name:str | None=Field(default=None,min_length=2,max_length=120)
    trade:str | None=Field(default=None,max_length=100)
    group_id:int | None=None
    active:bool | None=None

class ShiftCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    group_id:int
    service_date:date
    start_time:str=Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    end_time:str=Field(pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    location:str=Field(default='',max_length=120)
    supervisor:str=Field(default='',max_length=120)
    planned_headcount:int=Field(default=0,ge=0,le=5000)
    notes:str=Field(default='',max_length=500)

class AssignmentCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    worker_id:int

class AttendanceMark(BaseModel):
    model_config=ConfigDict(extra='forbid')
    attendance_status:Literal['unconfirmed','present','late','absent','excused']

@router.get('/workers')
def list_workers(group_id:int|None=None,active_only:bool=False,
                 user=Depends(require_permission('view_workers')),db:Session=Depends(db_session)):
    q=select(Worker).order_by(Worker.display_name)
    if group_id is not None:q=q.where(Worker.group_id==group_id)
    if active_only:q=q.where(Worker.active.is_(True))
    return [worker_row(w) for w in db.scalars(q).all()]

@router.post('/workers')
def add_worker(body:WorkerCreate,user=Depends(require_permission('manage_workers')),db:Session=Depends(db_session)):
    if body.group_id is not None:group(db,body.group_id)
    ref=body.worker_ref.strip().upper()
    fail_if(not ref or not body.display_name.strip(),422,'Worker reference/name required')
    row=Worker(worker_ref=ref,display_name=body.display_name.strip(),trade=body.trade.strip(),group_id=body.group_id)
    db.add(row)
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'Worker reference already exists')
    audit(db,user,'WORKER_CREATED','worker',row.id,'worker reference '+ref)
    db.commit();return worker_row(row)

@router.patch('/workers/{worker_id}')
def edit_worker(worker_id:int,body:WorkerUpdate,user=Depends(require_permission('manage_workers')),db:Session=Depends(db_session)):
    row=db.get(Worker,worker_id)
    fail_if(row is None,404,'Worker not found')
    changes=body.model_dump(exclude_unset=True)
    if 'group_id' in changes and changes['group_id'] is not None:group(db,changes['group_id'])
    fail_if(user.role!='admin',403,'Only administrators can edit worker profiles')
    before={'worker_ref':row.worker_ref,'trade':row.trade,'group_id':row.group_id,'active':row.active}
    for field,value in changes.items():
        if isinstance(value,str):value=value.strip()
        if field=='worker_ref' and value is not None:value=value.upper()
        if field in ('display_name','worker_ref'):fail_if(not value,422,'Worker name and reference cannot be empty')
        if field=='active' and value is None:raise HTTPException(422,'Invalid worker status')
        setattr(row,field,value)
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'Worker reference already exists')
    audit(db,user,'WORKER_UPDATED','worker',row.id,'worker profile updated',before=before,
          after={'worker_ref':row.worker_ref,'trade':row.trade,'group_id':row.group_id,'active':row.active})
    db.commit();return worker_row(row)

@router.get('/roster/shifts')
def list_shifts(start:date,end:date,group_id:int|None=None,
                user=Depends(require_permission('view_roster')),db:Session=Depends(db_session)):
    fail_if(end<start or (end-start).days>93,422,'Choose a date range of up to 94 days')
    q=select(CrewShift).where(CrewShift.service_date>=start,CrewShift.service_date<=end)
    if group_id is not None:q=q.where(CrewShift.group_id==group_id)
    q=q.order_by(CrewShift.service_date,CrewShift.start_time,CrewShift.id)
    from .permissions import effective_permissions
    show_names='view_workers' in effective_permissions(user)
    shifts=db.scalars(q).all()
    groups,assignments,workers=load_roster(db,shifts,show_names)
    return [serialize_shift(db,s,show_worker_names=show_names,loaded=(groups,assignments,workers)) for s in shifts]

@router.post('/roster/shifts')
def add_shift(body:ShiftCreate,user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    group(db,body.group_id)
    start=datetime.combine(body.service_date,datetime.strptime(body.start_time,'%H:%M').time())
    end=datetime.combine(body.service_date,datetime.strptime(body.end_time,'%H:%M').time())
    fail_if(start==end,422,'Start and end times cannot match')
    overnight=end<start
    if overnight:end+=timedelta(days=1)
    fail_if((end-start)>timedelta(hours=18),422,'Shift cannot exceed 18 hours')
    # Prevent overlapping shifts for the same operational crew.
    previous=db.scalars(select(CrewShift).where(CrewShift.group_id==body.group_id,CrewShift.status=='planned',
                                  CrewShift.service_date>=body.service_date-timedelta(days=1),
                                  CrewShift.service_date<=body.service_date+timedelta(days=1))).all()
    for old in previous:
        a,b=shift_range(old)
        fail_if(start<b and a<end,409,'This group already has a shift overlapping the requested time')
    row=CrewShift(**body.model_dump(),overnight=overnight,created_by=user.id)
    db.add(row);db.flush()
    audit(db,user,'SHIFT_CREATED','shift',row.id,f'group={row.group_id}, day={row.service_date}, {row.start_time}-{row.end_time}')
    db.commit();return serialize_shift(db,row)

class ShiftScheduleCreate(ShiftCreate):
    """Atomically create a crew shift and optionally allocate one worker from the grid."""
    worker_id:int|None=None

@router.post('/roster/shifts/schedule')
def schedule_shift(body:ShiftScheduleCreate,user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    group(db,body.group_id)
    worker=db.get(Worker,body.worker_id) if body.worker_id is not None else None
    if body.worker_id is not None:
        fail_if(worker is None,404,'Worker not found')
        fail_if(not worker.active,409,'Worker is inactive')
        fail_if(worker.group_id is not None and worker.group_id!=body.group_id,409,
                'Worker belongs to another operational crew')
    start=datetime.combine(body.service_date,datetime.strptime(body.start_time,'%H:%M').time())
    end=datetime.combine(body.service_date,datetime.strptime(body.end_time,'%H:%M').time())
    fail_if(start==end,422,'Start and end times cannot match')
    overnight=end<start
    if overnight:end+=timedelta(days=1)
    fail_if(end-start>timedelta(hours=18),422,'Shift cannot exceed 18 hours')
    neighbors=db.scalars(select(CrewShift).where(CrewShift.group_id==body.group_id,
        CrewShift.status=='planned',CrewShift.service_date.between(
            body.service_date-timedelta(days=1),body.service_date+timedelta(days=1)))).all()
    for other in neighbors:
        a,b=shift_range(other)
        fail_if(start<b and a<end,409,'An operational crew shift already overlaps this time; select the existing shift instead')
    if worker is not None:
        assigned=db.scalars(select(ShiftAssignment).join(CrewShift,ShiftAssignment.shift_id==CrewShift.id).where(
            ShiftAssignment.worker_id==worker.id,CrewShift.status=='planned',
            CrewShift.service_date.between(body.service_date-timedelta(days=1),
                                           body.service_date+timedelta(days=1)))).all()
        for a in assigned:
            first,last=shift_range(db.get(CrewShift,a.shift_id))
            fail_if(start<last and first<end,409,'This worker already has an overlapping shift')
    shift_data=body.model_dump(exclude={'worker_id'})
    row=CrewShift(**shift_data,overnight=overnight,created_by=user.id)
    db.add(row);db.flush()
    if worker is not None:
        db.add(ShiftAssignment(shift_id=row.id,worker_id=worker.id))
    audit(db,user,'SHIFT_CREATED','shift',row.id,
          f'calendar allocation group={row.group_id}, day={row.service_date}, {row.start_time}-{row.end_time}')
    if worker is not None:
        audit(db,user,'SHIFT_WORKER_ASSIGNED','shift',row.id,f'calendar worker_id={worker.id}')
    db.commit()
    return serialize_shift(db,row)

class ShiftUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    group_id:int|None=None
    service_date:date|None=None
    start_time:str|None=Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    end_time:str|None=Field(default=None,pattern=r'^([01]\d|2[0-3]):[0-5]\d$')
    location:str|None=Field(default=None,max_length=120)
    supervisor:str|None=Field(default=None,max_length=120)
    planned_headcount:int|None=Field(default=None,ge=0,le=5000)
    notes:str|None=Field(default=None,max_length=500)

@router.patch('/roster/shifts/{shift_id}')
def update_shift(shift_id:int,body:ShiftUpdate,user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    fail_if(user.role!='admin',403,'Only administrators can edit allocated shifts')
    row=db.get(CrewShift,shift_id)
    fail_if(row is None,404,'Shift not found')
    fail_if(row.status!='planned',409,'Cancelled shifts cannot be edited')
    changes=body.model_dump(exclude_unset=True)
    fail_if(any(v is None for v in changes.values()),422,'Shift values cannot be null')
    if not changes:return serialize_shift(db,row)
    before={k:getattr(row,k) for k in ShiftCreate.model_fields}
    proposed={**before,**changes}
    group(db,proposed['group_id'])
    start=datetime.combine(proposed['service_date'],datetime.strptime(proposed['start_time'],'%H:%M').time())
    end=datetime.combine(proposed['service_date'],datetime.strptime(proposed['end_time'],'%H:%M').time())
    fail_if(start==end,422,'Start and end times cannot match')
    overnight=end<start
    if overnight:end+=timedelta(days=1)
    fail_if(end-start>timedelta(hours=18),422,'Shift cannot exceed 18 hours')
    assigned=db.scalars(select(ShiftAssignment).where(ShiftAssignment.shift_id==row.id)).all()
    fail_if(proposed['group_id']!=row.group_id and bool(assigned),409,
            'Unassign workers before moving a shift to another operational group')
    neighbors=db.scalars(select(CrewShift).where(CrewShift.id!=row.id,
           CrewShift.group_id==proposed['group_id'],CrewShift.status=='planned',
           CrewShift.service_date.between(proposed['service_date']-timedelta(days=1),
                                          proposed['service_date']+timedelta(days=1)))).all()
    for other in neighbors:
        a,b=shift_range(other)
        fail_if(start<b and a<end,409,'Another crew shift overlaps the requested time')
    for assigned_worker in assigned:
        other_assignments=db.scalars(select(ShiftAssignment).join(CrewShift,ShiftAssignment.shift_id==CrewShift.id).where(
            ShiftAssignment.worker_id==assigned_worker.worker_id,ShiftAssignment.shift_id!=row.id,
            CrewShift.status=='planned',CrewShift.service_date.between(
                proposed['service_date']-timedelta(days=1),proposed['service_date']+timedelta(days=1)))).all()
        for other_assignment in other_assignments:
            a,b=shift_range(db.get(CrewShift,other_assignment.shift_id))
            fail_if(start<b and a<end,409,'An assigned worker would overlap another shift')
    for key,value in changes.items():setattr(row,key,value.strip() if isinstance(value,str) else value)
    row.overnight=overnight
    audit(db,user,'SHIFT_UPDATED','shift',row.id,'shift plan edited',before=before,
          after={k:getattr(row,k) for k in ShiftCreate.model_fields})
    db.commit();return serialize_shift(db,row)

@router.post('/roster/shifts/{shift_id}/cancel')
def cancel_shift(shift_id:int,user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    row=db.get(CrewShift,shift_id)
    fail_if(row is None,404,'Shift not found')
    fail_if(row.status=='cancelled',409,'Shift already cancelled')
    row.status='cancelled';audit(db,user,'SHIFT_CANCELLED','shift',row.id,'rostered assignments retained')
    db.commit();return serialize_shift(db,row)

@router.post('/roster/shifts/{shift_id}/assign')
def assign_shift(shift_id:int,body:AssignmentCreate,user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    row=db.get(CrewShift,shift_id);w=db.get(Worker,body.worker_id)
    fail_if(row is None or w is None,404,'Shift or worker not found')
    fail_if(row.status!='planned',409,'Cancelled shifts cannot be assigned')
    fail_if(not w.active,409,'Worker is inactive')
    fail_if(w.group_id is not None and w.group_id!=row.group_id,409,'Worker belongs to a different group')
    fail_if(db.scalar(select(ShiftAssignment.id).where(ShiftAssignment.shift_id==row.id,ShiftAssignment.worker_id==w.id)),409,'Worker already assigned to this shift')
    a,b=shift_range(row)
    other=db.scalars(select(ShiftAssignment).join(CrewShift,ShiftAssignment.shift_id==CrewShift.id).where(
        ShiftAssignment.worker_id==w.id,CrewShift.status=='planned',CrewShift.service_date>=row.service_date-timedelta(days=1),
        CrewShift.service_date<=row.service_date+timedelta(days=1))).all()
    for entry in other:
        first,last=shift_range(db.get(CrewShift,entry.shift_id))
        fail_if(a<last and first<b,409,'Worker already assigned to overlapping shift')
    assignment=ShiftAssignment(shift_id=row.id,worker_id=w.id)
    db.add(assignment)
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'Worker already assigned')
    audit(db,user,'SHIFT_WORKER_ASSIGNED','shift',row.id,f'worker_id={w.id}')
    db.commit();return serialize_shift(db,row)

class AssignmentChange(BaseModel):
    model_config=ConfigDict(extra='forbid')
    worker_id:int
    reason:str=Field(min_length=5,max_length=300)

@router.patch('/roster/assignments/{assignment_id}/worker')
def reassign_worker(assignment_id:int,body:AssignmentChange,
                    user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    fail_if(user.role!='admin',403,'Only administrators can correct worker allocations')
    row=db.get(ShiftAssignment,assignment_id)
    fail_if(row is None,404,'Shift assignment not found')
    shift=db.get(CrewShift,row.shift_id)
    fail_if(shift is None or shift.status!='planned',409,'Only active planned shifts can be corrected')
    target=db.get(Worker,body.worker_id)
    fail_if(target is None or not target.active,404,'Active replacement worker not found')
    fail_if(target.group_id is not None and target.group_id!=shift.group_id,409,
            'Replacement worker belongs to a different group')
    fail_if(row.worker_id==target.id,409,'Choose a different worker')
    fail_if(db.scalar(select(ShiftAssignment.id).where(ShiftAssignment.shift_id==shift.id,
           ShiftAssignment.worker_id==target.id)),409,'Replacement worker is already assigned to this shift')
    start,end=shift_range(shift)
    other_assignments=db.scalars(select(ShiftAssignment).join(CrewShift,ShiftAssignment.shift_id==CrewShift.id).where(
        ShiftAssignment.worker_id==target.id,CrewShift.status=='planned',
        CrewShift.service_date.between(shift.service_date-timedelta(days=1),
                                       shift.service_date+timedelta(days=1)))).all()
    for other in other_assignments:
        a,b=shift_range(db.get(CrewShift,other.shift_id))
        fail_if(start<b and a<end,409,'Replacement worker has an overlapping shift')
    before={'worker_id':row.worker_id,'attendance_status':row.attendance_status,
            'verified_by':row.verified_by,'verified_at':row.verified_at}
    row.worker_id=target.id
    # Previous confirmation belongs to the original worker, not the replacement.
    row.attendance_status='unconfirmed'
    row.verified_by=None;row.verified_at=None
    audit(db,user,'SHIFT_WORKER_REALLOCATED','shift',shift.id,
          f'assignment={row.id}, reason={body.reason.strip()[:180]}',before=before,
          after={'worker_id':row.worker_id,'attendance_status':'unconfirmed'})
    db.commit();return serialize_shift(db,shift)

@router.patch('/roster/assignments/{assignment_id}/attendance')
def mark_shift(assignment_id:int,body:AttendanceMark,user=Depends(require_permission('mark_shift_attendance')),db:Session=Depends(db_session)):
    row=db.get(ShiftAssignment,assignment_id)
    fail_if(row is None,404,'Shift assignment not found')
    shift=db.get(CrewShift,row.shift_id)
    fail_if(shift.status!='planned',409,'Cannot confirm attendance on a cancelled shift')
    before=row.attendance_status
    row.attendance_status=body.attendance_status;row.verified_by=user.id;row.verified_at=utcnow()
    audit(db,user,'SHIFT_ATTENDANCE_MARKED','shift',shift.id,f'assignment={row.id}',
          before={'attendance_status':before},after={'attendance_status':row.attendance_status})
    db.commit();return {'id':row.id,'attendance_status':row.attendance_status,'verified_at':row.verified_at.isoformat()}

@router.delete('/roster/assignments/{assignment_id}')
def remove_assignment(assignment_id:int,user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    row=db.get(ShiftAssignment,assignment_id)
    fail_if(row is None,404,'Assignment not found')
    fail_if(row.attendance_status!='unconfirmed',409,'Cannot remove an assignment with confirmed attendance; update status instead')
    shift_id=row.shift_id;worker_id=row.worker_id
    db.delete(row);audit(db,user,'SHIFT_WORKER_UNASSIGNED','shift',shift_id,f'worker_id={worker_id}')
    db.commit();return {'ok':True}

@router.get('/roster/attendance-summary')
def attendance_summary(start:date,end:date,group_id:int|None=None,
                       user=Depends(require_permission('view_roster')),db:Session=Depends(db_session)):
    fail_if(end<start or (end-start).days>93,422,'Invalid date range')
    q=select(CrewShift).where(CrewShift.service_date.between(start,end),CrewShift.status=='planned')
    if group_id is not None:q=q.where(CrewShift.group_id==group_id)
    shifts=db.scalars(q).all()
    if not shifts: return []
    groups,assignment_map,_=load_roster(db,shifts)
    reports=defaultdict(list); group_ids=list(groups)
    for r in db.scalars(select(Attendance).where(Attendance.group_id.in_(group_ids),Attendance.service_date.between(start,end)).order_by(Attendance.event_at.desc(),Attendance.id.desc())).all():
        reports[(r.group_id,r.service_date)].append(r)
    entries={(e.group_id,e.service_date):e for e in db.scalars(select(ChangeEntry).where(ChangeEntry.group_id.in_(group_ids),ChangeEntry.service_date.between(start,end))).all()}
    rows=[]
    for s in shifts:
        assignments=assignment_map.get(s.id,[])
        latest=reports.get((s.group_id,s.service_date),[])
        linked=entries.get((s.group_id,s.service_date))
        chosen=next((r for r in latest if linked and linked.final_report_id==r.id),None)
        # Single source report can be displayed as provisional, but never fabricated into individual check-ins.
        source=chosen or (latest[0] if len(latest)==1 else None)
        counts={k:sum(1 for a in assignments if a.attendance_status==k) for k in ['present','late','absent','excused','unconfirmed']}
        roles=['t002_t003','pwt','spl','pl']
        actual=sum(getattr(source,k) or 0 for k in roles) if source and all(getattr(source,k) is not None for k in roles) else None
        rows.append({'shift_id':s.id,'service_date':s.service_date.isoformat(),'group_id':s.group_id,
                     'group_name':groups[s.group_id].name,'planned':s.planned_headcount,
                     'assigned_workers':len(assignments),'individual_status':counts,
                     'source_report_count':len(latest),'reported_group_actual':actual,
                     'group_source_status':'confirmed' if chosen else ('provisional' if source else ('multiple_reports' if latest else 'not_submitted'))})
    return rows


# -------------------- PPE --------------------
class PPEItemCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    sku:str=Field(min_length=1,max_length=60)
    name:str=Field(min_length=2,max_length=140)
    category:str=Field(default='General PPE',max_length=80)
    size:str=Field(default='',max_length=40)
    unit:str=Field(default='each',max_length=20)
    reorder_level:int=Field(default=0,ge=0,le=1000000)

class PPEStoreCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    name:str=Field(min_length=2,max_length=100)
    group_id:int|None=None

class PPEReceive(BaseModel):
    model_config=ConfigDict(extra='forbid')
    store_id:int;item_id:int
    quantity:int=Field(gt=0,le=1000000)
    note:str=Field(min_length=3,max_length=300)
    idempotency_key:str=Field(min_length=12,max_length=80)

class PPERequestCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    store_id:int;item_id:int
    group_id:int|None=None
    worker_id:int|None=None
    quantity:int=Field(gt=0,le=100000)
    needed_by:date|None=None
    reason:str=Field(default='',max_length=300)

class PPERequestAction(BaseModel):
    model_config=ConfigDict(extra='forbid')
    action:Literal['approve','reject','cancel','issue']
    idempotency_key:str|None=Field(default=None,min_length=12,max_length=80)

class PPEReturn(BaseModel):
    model_config=ConfigDict(extra='forbid')
    request_id:int
    quantity:int=Field(gt=0,le=100000)
    note:str=Field(min_length=3,max_length=300)
    idempotency_key:str=Field(min_length=12,max_length=80)

class PPERelease(BaseModel):
    model_config=ConfigDict(extra='forbid')
    store_id:int;item_id:int
    quantity:int=Field(gt=0,le=100000)
    note:str=Field(min_length=3,max_length=300)
    idempotency_key:str=Field(min_length=12,max_length=80)


def check_store_item(db,store_id,item_id):
    store=db.get(PPEStore,store_id);item=db.get(PPEItem,item_id)
    fail_if(store is None or item is None,404,'PPE store/item not found')
    fail_if(not store.active or not item.active,409,'PPE store/item inactive')
    return store,item


def ensure_balance(db,store_id,item_id):
    row=db.scalar(select(PPEBalance).where(PPEBalance.store_id==store_id,PPEBalance.item_id==item_id))
    if row is None:
        row=PPEBalance(store_id=store_id,item_id=item_id,on_hand=0,reserved=0,quarantined=0)
        db.add(row)
        try:db.flush()
        except IntegrityError:db.rollback();raise HTTPException(409,'Balance created by another request; please retry')
    return row


def movement(db,body,user,kind,quantity,stock_row,request_id=None):
    row=PPEMovement(store_id=stock_row.store_id,item_id=stock_row.item_id,request_id=request_id,
       movement_type=kind,quantity=quantity,balance_after=stock_row.on_hand,
       quarantined_after=stock_row.quarantined,note=body.note if hasattr(body,'note') else '',
       idempotency_key=body.idempotency_key,actor_id=user.id)
    db.add(row);db.flush()
    audit(db,user,'PPE_'+kind.upper(),'ppe_movement',row.id,
        f'store={stock_row.store_id}, item={stock_row.item_id}, qty={quantity}, request={request_id}')
    return row


def check_idempotency(db,key,kind,store_id=None,item_id=None,qty=None,request_id=None):
    previous=db.scalar(select(PPEMovement).where(PPEMovement.idempotency_key==key))
    fail_if(previous and previous.movement_type!=kind,409,'Idempotency key was used for another transaction')
    if previous:
        fail_if(store_id is not None and previous.store_id!=store_id,409,'Idempotency key conflicts with another store')
        fail_if(item_id is not None and previous.item_id!=item_id,409,'Idempotency key conflicts with another item')
        fail_if(qty is not None and previous.quantity!=qty,409,'Idempotency key conflicts with another quantity')
        fail_if(request_id is not None and previous.request_id!=request_id,409,'Idempotency key conflicts with another request')
    return previous


def item_row(p):
    return {'id':p.id,'sku':p.sku,'name':p.name,'category':p.category,
            'size':p.size,'unit':p.unit,'reorder_level':p.reorder_level,'active':p.active}


def stock_row(db,b,*,loaded=None):
    item,store=loaded if loaded is not None else (db.get(PPEItem,b.item_id),db.get(PPEStore,b.store_id))
    return {'store_id':b.store_id,'store_name':store.name,
       'item_id':b.item_id,'sku':item.sku,'name':item.name,'size':item.size,
       'unit':item.unit,'on_hand':b.on_hand,'reserved':b.reserved,
       'quarantined':b.quarantined,'available':b.on_hand-b.reserved-b.quarantined,
       'reorder_level':item.reorder_level}


def request_row(db,r,user=None,*,loaded=None):
    stock,item,store,worker=loaded if loaded is not None else (db.scalar(select(PPEBalance).where(PPEBalance.store_id==r.store_id,PPEBalance.item_id==r.item_id)),db.get(PPEItem,r.item_id),db.get(PPEStore,r.store_id),None)
    return {'id':r.id,'store_id':r.store_id,'item_id':r.item_id,'item_name':item.name,
       'store_name':store.name,'group_id':r.group_id,
       'worker_id':r.worker_id if user is None or 'view_workers' in effective_permissions(user) or 'issue_ppe' in effective_permissions(user) else None,
       'worker_name':((worker if loaded is not None else db.get(Worker,r.worker_id)).display_name if r.worker_id else None) if user is None or ('view_workers' in effective_permissions(user) or 'issue_ppe' in effective_permissions(user)) else 'Restricted',
       'quantity':r.quantity,'returned_quantity':r.returned_quantity,'reason':r.reason,'needed_by':r.needed_by.isoformat() if r.needed_by else None,
       'status':r.status,'available_now':stock.on_hand-stock.reserved-stock.quarantined if stock else 0,
       'created_at':r.created_at.isoformat()}

@router.get('/ppe/items')
def ppe_items(user=Depends(require_permission('view_ppe')),db:Session=Depends(db_session)):
    return [item_row(x) for x in db.scalars(select(PPEItem).order_by(PPEItem.sku)).all()]

@router.post('/ppe/items')
def ppe_add_item(body:PPEItemCreate,user=Depends(require_permission('manage_ppe_catalog')),db:Session=Depends(db_session)):
    sku=body.sku.strip().upper();fail_if(not sku or not body.name.strip(),422,'Item name and SKU required')
    row=PPEItem(**{**body.model_dump(),'sku':sku,'name':body.name.strip()});db.add(row)
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'SKU already exists')
    audit(db,user,'PPE_ITEM_CREATED','ppe_item',row.id,sku)
    db.commit();return item_row(row)

@router.get('/ppe/stores')
def ppe_stores(user=Depends(require_permission('view_ppe')),db:Session=Depends(db_session)):
    return [{'id':s.id,'name':s.name,'group_id':s.group_id,'active':s.active}
        for s in db.scalars(select(PPEStore).order_by(PPEStore.name)).all()]

@router.post('/ppe/stores')
def ppe_add_store(body:PPEStoreCreate,user=Depends(require_permission('manage_ppe_catalog')),db:Session=Depends(db_session)):
    if body.group_id is not None:group(db,body.group_id)
    fail_if(not body.name.strip(),422,'Store name required')
    s=PPEStore(name=body.name.strip(),group_id=body.group_id);db.add(s)
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'Store name already exists')
    audit(db,user,'PPE_STORE_CREATED','ppe_store',s.id,s.name)
    db.commit();return {'id':s.id,'name':s.name,'group_id':s.group_id,'active':s.active}

@router.get('/ppe/stock')
def ppe_stock(user=Depends(require_permission('view_ppe')),db:Session=Depends(db_session)):
    rows=db.execute(select(PPEBalance,PPEItem,PPEStore).join(PPEItem,PPEItem.id==PPEBalance.item_id).join(PPEStore,PPEStore.id==PPEBalance.store_id).order_by(PPEBalance.store_id,PPEBalance.item_id)).all()
    return [stock_row(db,b,loaded=(item,store)) for b,item,store in rows]

@router.post('/ppe/stock/receive')
def receive_stock(body:PPEReceive,user=Depends(require_permission('receive_ppe')),db:Session=Depends(db_session)):
    check_store_item(db,body.store_id,body.item_id)
    old=check_idempotency(db,body.idempotency_key,'receipt',body.store_id,body.item_id,body.quantity)
    if old:return {'movement_id':old.id,'duplicate':True}
    row=ensure_balance(db,body.store_id,body.item_id)
    db.execute(update(PPEBalance).where(PPEBalance.id==row.id).values(on_hand=PPEBalance.on_hand+body.quantity))
    db.refresh(row)
    result=movement(db,body,user,'receipt',body.quantity,row)
    db.commit();return {'movement_id':result.id,'balance':stock_row(db,row),'duplicate':False}

@router.post('/ppe/requests')
def make_request(body:PPERequestCreate,user=Depends(require_permission('request_ppe')),db:Session=Depends(db_session)):
    store,item=check_store_item(db,body.store_id,body.item_id)
    fail_if(body.worker_id is None and body.group_id is None,422,'Choose a worker or group recipient')
    if body.group_id is not None:group(db,body.group_id)
    if store.group_id is not None and body.group_id is not None:
        fail_if(body.group_id!=store.group_id,409,'Store belongs to a different group')
    if body.worker_id is not None:
        w=db.get(Worker,body.worker_id)
        fail_if(w is None or not w.active,404,'Active worker not found')
        fail_if(body.group_id is not None and w.group_id is not None and w.group_id!=body.group_id,409,'Worker belongs to a different group')
        fail_if(store.group_id is not None and w.group_id is not None and w.group_id!=store.group_id,409,'Worker belongs to a different store group')
    row=PPERequest(**body.model_dump(),requested_by=user.id)
    db.add(row);db.flush()
    audit(db,user,'PPE_REQUEST_CREATED','ppe_request',row.id,f'item={row.item_id}, quantity={row.quantity}')
    db.commit();return request_row(db,row,user)

@router.get('/ppe/requests')
def requests(status:str|None=None,user=Depends(require_permission('view_ppe')),db:Session=Depends(db_session)):
    q=select(PPERequest).order_by(PPERequest.id.desc())
    if status:q=q.where(PPERequest.status==status)
    rows=db.execute(q.add_columns(PPEBalance,PPEItem,PPEStore,Worker).outerjoin(PPEBalance,and_(PPEBalance.store_id==PPERequest.store_id,PPEBalance.item_id==PPERequest.item_id)).join(PPEItem,PPEItem.id==PPERequest.item_id).join(PPEStore,PPEStore.id==PPERequest.store_id).outerjoin(Worker,Worker.id==PPERequest.worker_id).limit(500)).all()
    return [request_row(db,r,user,loaded=(stock,item,store,worker)) for r,stock,item,store,worker in rows]

@router.post('/ppe/requests/{request_id}/action')
def request_action(request_id:int,body:PPERequestAction,user=Depends(require_permission('view_ppe')),db:Session=Depends(db_session)):
    from .permissions import effective_permissions
    need={'approve':'approve_ppe','reject':'approve_ppe','cancel':'approve_ppe','issue':'issue_ppe'}[body.action]
    fail_if(need not in effective_permissions(user),403,'Not authorised for this PPE action')
    row=db.get(PPERequest,request_id)
    fail_if(row is None,404,'PPE request not found')
    balance=ensure_balance(db,row.store_id,row.item_id)
    if body.action=='issue':
        fail_if(not body.idempotency_key,422,'Issuance requires an idempotency key')
        old=check_idempotency(db,body.idempotency_key,'issue',row.store_id,row.item_id,-row.quantity,row.id)
        if old:
            fail_if(old.request_id!=row.id,409,'Key was used for another request')
            return request_row(db,row,user)
        fail_if(row.status!='approved',409,'Only approved requests can be issued')
        changed=db.execute(update(PPEBalance).where(PPEBalance.id==balance.id,
                  PPEBalance.reserved>=row.quantity,
                  PPEBalance.on_hand-PPEBalance.quarantined>=row.quantity)
                  .values(on_hand=PPEBalance.on_hand-row.quantity,reserved=PPEBalance.reserved-row.quantity))
        fail_if(changed.rowcount!=1,409,'Insufficient stock or reserved quantity; refresh stock')
        db.refresh(balance)
        movement(db,body,user,'issue',-row.quantity,balance,request_id=row.id)
        row.status='issued';row.issued_by=user.id
    elif body.action=='approve':
        fail_if(row.status!='pending',409,'Only pending requests can be approved')
        changed=db.execute(update(PPEBalance).where(PPEBalance.id==balance.id,
               PPEBalance.on_hand-PPEBalance.quarantined-PPEBalance.reserved>=row.quantity)
               .values(reserved=PPEBalance.reserved+row.quantity))
        fail_if(changed.rowcount!=1,409,'Insufficient available stock; receive stock before approving')
        row.status='approved';row.approved_by=user.id
    elif body.action=='reject':
        fail_if(row.status!='pending',409,'Only pending requests can be rejected')
        row.status='rejected'
    elif body.action=='cancel':
        fail_if(row.status not in ('pending','approved'),409,'Only pending or approved requests can be cancelled')
        if row.status=='approved':
            changed=db.execute(update(PPEBalance).where(PPEBalance.id==balance.id,PPEBalance.reserved>=row.quantity)
                        .values(reserved=PPEBalance.reserved-row.quantity))
            fail_if(changed.rowcount!=1,409,'Stock reservation conflict')
        row.status='cancelled'
    row.updated_at=utcnow()
    audit(db,user,'PPE_REQUEST_'+body.action.upper(),'ppe_request',row.id,f'status={row.status}')
    db.commit();return request_row(db,row,user)

@router.post('/ppe/returns')
def return_ppe(body:PPEReturn,user=Depends(require_permission('receive_ppe')),db:Session=Depends(db_session)):
    request=db.get(PPERequest,body.request_id)
    fail_if(request is None,404,'PPE request not found')
    fail_if(request.status!='issued',409,'Only issued PPE can be returned')
    old=check_idempotency(db,body.idempotency_key,'return_quarantine',request.store_id,request.item_id,body.quantity,request.id)
    if old:
        fail_if(old.request_id!=request.id,409,'Key used for another request')
        return {'movement_id':old.id,'duplicate':True}
    changed_return=db.execute(update(PPERequest).where(PPERequest.id==request.id,
                PPERequest.returned_quantity+body.quantity<=PPERequest.quantity)
                .values(returned_quantity=PPERequest.returned_quantity+body.quantity))
    fail_if(changed_return.rowcount!=1,409,'Total returns exceed quantity originally issued')
    balance=ensure_balance(db,request.store_id,request.item_id)
    db.execute(update(PPEBalance).where(PPEBalance.id==balance.id).values(
       on_hand=PPEBalance.on_hand+body.quantity,quarantined=PPEBalance.quarantined+body.quantity))
    db.refresh(balance)
    moved=movement(db,body,user,'return_quarantine',body.quantity,balance,request_id=request.id)
    batch=PPEReturnBatch(return_movement_id=moved.id,request_id=request.id,
       store_id=request.store_id,item_id=request.item_id,quantity_returned=body.quantity,quantity_released=0)
    db.add(batch);db.flush()
    db.commit();return {'movement_id':moved.id,'return_id':batch.id,'balance':stock_row(db,balance),'duplicate':False}

class PPEReturnRelease(BaseModel):
    model_config=ConfigDict(extra='forbid')
    quantity:int=Field(gt=0,le=100000)
    note:str=Field(min_length=3,max_length=300)
    idempotency_key:str=Field(min_length=12,max_length=80)

@router.get('/ppe/returns/queue')
def ppe_returns_queue(user=Depends(require_permission('view_ppe')),db:Session=Depends(db_session)):
    rows=db.execute(select(PPEReturnBatch,PPEStore,PPEItem).join(PPEStore,PPEStore.id==PPEReturnBatch.store_id).join(PPEItem,PPEItem.id==PPEReturnBatch.item_id).order_by(PPEReturnBatch.id.desc()).limit(500)).all()
    return [{'id':r.id,'request_id':r.request_id,'return_movement_id':r.return_movement_id,
             'store_id':r.store_id,'item_id':r.item_id,
             'store_name':store.name,'item_name':item.name,
             'quantity_returned':r.quantity_returned,'quantity_released':r.quantity_released,
             'pending_quantity':r.quantity_returned-r.quantity_released,
             'status':'released' if r.quantity_released==r.quantity_returned else ('partially_released' if r.quantity_released else 'awaiting_inspection'),
             'returned_at':r.returned_at.isoformat()} for r,store,item in rows]

@router.post('/ppe/returns/{return_id}/release')
def release_return_batch(return_id:int,body:PPEReturnRelease,
          user=Depends(require_permission('inspect_ppe')),db:Session=Depends(db_session)):
    batch=db.get(PPEReturnBatch,return_id)
    fail_if(batch is None,404,'PPE return record not found')
    old=check_idempotency(db,body.idempotency_key,'inspection_release',batch.store_id,batch.item_id,body.quantity,batch.request_id)
    if old:
        fail_if(not old.note.startswith(f'[Return #{return_id}] '),409,
                'This transaction key was already used to release another return')
        return {'movement_id':old.id,'return_id':return_id,'duplicate':True}
    # Optimistic conditional update prevents concurrent inspectors from releasing the same units.
    changed=db.execute(update(PPEReturnBatch).where(PPEReturnBatch.id==batch.id,
              PPEReturnBatch.quantity_returned-PPEReturnBatch.quantity_released>=body.quantity)
              .values(quantity_released=PPEReturnBatch.quantity_released+body.quantity))
    fail_if(changed.rowcount!=1,409,'Return already released or insufficient units available for inspection')
    balance=ensure_balance(db,batch.store_id,batch.item_id)
    changed=db.execute(update(PPEBalance).where(PPEBalance.id==balance.id,
          PPEBalance.quarantined>=body.quantity)
          .values(quarantined=PPEBalance.quarantined-body.quantity))
    fail_if(changed.rowcount!=1,409,'Quarantine balance changed; refresh before releasing')
    db.refresh(balance)
    result=movement(db,body,user,'inspection_release',body.quantity,balance,request_id=batch.request_id)
    result.note=(f'[Return #{return_id}] '+body.note)[:300]
    audit(db,user,'PPE_RETURN_RELEASED','ppe_return',return_id,
          f'return batch={return_id}; quantity={body.quantity}',
          after={'released_units':body.quantity,'movement_id':result.id})
    db.commit();return {'movement_id':result.id,'return_id':return_id,'duplicate':False,'balance':stock_row(db,balance)}

@router.post('/ppe/quarantine/release')
def release_ppe(body:PPERelease,user=Depends(require_permission('inspect_ppe')),db:Session=Depends(db_session)):
    check_store_item(db,body.store_id,body.item_id)
    old=check_idempotency(db,body.idempotency_key,'inspection_release',body.store_id,body.item_id,body.quantity)
    if old:return {'movement_id':old.id,'duplicate':True}
    balance=ensure_balance(db,body.store_id,body.item_id)
    changed=db.execute(update(PPEBalance).where(PPEBalance.id==balance.id,PPEBalance.quarantined>=body.quantity)
                       .values(quarantined=PPEBalance.quarantined-body.quantity))
    fail_if(changed.rowcount!=1,409,'Not enough quarantined stock to release')
    # Reconcile old store/item releases with tracked return batches to avoid stale pending statuses.
    remaining=body.quantity
    batches=db.scalars(select(PPEReturnBatch).where(PPEReturnBatch.store_id==body.store_id,
             PPEReturnBatch.item_id==body.item_id,PPEReturnBatch.quantity_released<PPEReturnBatch.quantity_returned)
             .order_by(PPEReturnBatch.id)).all()
    for batch in batches:
        take=min(remaining,batch.quantity_returned-batch.quantity_released)
        if take:
            batch.quantity_released+=take
            remaining-=take
        if not remaining:break
    # Any remainder can only belong to pre-v0.5.1 untracked historical quarantine stock.
    db.refresh(balance)
    result=movement(db,body,user,'inspection_release',body.quantity,balance)
    db.commit();return {'movement_id':result.id,'balance':stock_row(db,balance),'duplicate':False}

@router.get('/ppe/movements')
def list_movements(limit:int=Query(100,ge=1,le=500),
                   user=Depends(require_permission('view_ppe')),db:Session=Depends(db_session)):
    return [{'id':m.id,'at':m.at.isoformat(),'store_id':m.store_id,'item_id':m.item_id,
       'item_name':item.name,'type':m.movement_type,'quantity':m.quantity,
       'balance_after':m.balance_after,'quarantined_after':m.quarantined_after,
       'request_id':m.request_id,'note':m.note} for m,item in db.execute(
           select(PPEMovement,PPEItem).join(PPEItem,PPEItem.id==PPEMovement.item_id).order_by(PPEMovement.id.desc()).limit(limit)).all()]
