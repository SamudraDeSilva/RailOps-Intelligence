"""v0.7.0: single-organisation task board, HR lifecycle/leave, private user notifications.
Only additive tables. No automatic changes to attendance, shift allocations or worker active status.
"""
from datetime import date, datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, or_
from sqlalchemy.orm import Session
from .database import db_session
from .models import (ActionTask, TaskComment, EmployeeAccountLink, HRLeaveRequest,
    HRLifecycleCase, UserNotification, Worker, User, Group, Audit, utcnow)
from .security import current_user
from .permissions import effective_permissions, require_permission, require_any_permission

router = APIRouter(prefix='/api/workflows', tags=['Tasks, HR and Notifications'])


def audit(db, user, action, kind, row_id):
    db.add(Audit(user_id=user.id, actor_name=user.username, actor_type='user',
                 action=action, object_type=kind, object_id=row_id, details=''))


def active_user(db, uid):
    if uid is None: return None
    row=db.get(User,uid)
    if not row or not row.enabled: raise HTTPException(422, 'Select an active application user')
    return row


def worker_required(db,wid):
    row=db.get(Worker,wid)
    if row is None: raise HTTPException(404,'Employee not found')
    return row


def emit(db, uid, area, title, message='', entity_id=None):
    if uid is None:return
    u=db.get(User,uid)
    if u and u.enabled:
        db.add(UserNotification(recipient_id=uid,area=area,title=title[:150],
                                message=message[:280],entity_id=entity_id))


def valid_leave_reviewer(db, uid, requester_id=None):
    reviewer=active_user(db,uid)
    if reviewer and 'approve_leave' not in effective_permissions(reviewer):
        raise HTTPException(422, 'Assign leave reviews to an active user with Approve Leave access')
    if reviewer and reviewer.id == requester_id:
        raise HTTPException(422, 'A user cannot be assigned to approve their own request')
    return reviewer


def send_to_hr_reviewers(db, requester_id, rid, assigned_to=None):
    if assigned_to is not None:
        if assigned_to != requester_id:
            emit(db, assigned_to, 'hr', 'Leave request assigned to you',
                 'An employee leave request needs your decision.', rid)
        return
    for user in db.scalars(select(User).where(User.enabled.is_(True))).all():
        if user.id!=requester_id and 'approve_leave' in effective_permissions(user):
            emit(db,user.id,'hr','Leave request awaiting review','A leave request needs your decision.',rid)


def task_row(db, row):
    owner=db.get(User,row.assigned_to) if row.assigned_to else None
    creator=db.get(User,row.created_by)
    return dict(id=row.id,title=row.title,description=row.description,priority=row.priority,
        status=row.status,assigned_to=row.assigned_to,assigned_name=owner.username if owner else None,
        created_by=row.created_by,created_name=creator.username if creator else 'Former user',
        due_date=row.due_date.isoformat() if row.due_date else None,group_id=row.group_id,
        source_type=row.source_type,source_id=row.source_id,
        created_at=row.created_at.isoformat(),updated_at=row.updated_at.isoformat())


class TaskCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title:str=Field(min_length=3,max_length=180)
    description:str=Field(default='',max_length=3000)
    priority:str='normal'
    assigned_to:int | None=None
    due_date:date | None=None
    group_id:int | None=None

class TaskChange(BaseModel):
    model_config=ConfigDict(extra='forbid')
    title:str | None=Field(default=None,min_length=3,max_length=180)
    status:str | None=None
    priority:str | None=None
    assigned_to:int | None=None
    due_date:date | None=None
    description:str | None=Field(default=None,max_length=3000)

@router.get('/users')
def assignees(user=Depends(require_permission('create_tasks')),db:Session=Depends(db_session)):
    return [{'id':u.id,'username':u.username} for u in db.scalars(select(User).where(User.enabled.is_(True)).order_by(User.username))]

@router.get('/tasks')
def list_tasks(user=Depends(require_permission('view_tasks')),db:Session=Depends(db_session),
               mine:bool=False):
    q=select(ActionTask)
    if mine or 'manage_tasks' not in effective_permissions(user):
        q=q.where(or_(ActionTask.assigned_to==user.id,ActionTask.created_by==user.id))
    return [task_row(db,t) for t in db.scalars(q.order_by(ActionTask.id.desc()).limit(250)).all()]

@router.post('/tasks')
def create_task(body:TaskCreate,user=Depends(require_permission('create_tasks')),db:Session=Depends(db_session)):
    if body.priority not in {'low','normal','high','critical'}: raise HTTPException(422,'Invalid priority')
    active_user(db,body.assigned_to)
    if body.group_id is not None and db.get(Group,body.group_id) is None:raise HTTPException(422,'Unknown group')
    task=ActionTask(title=body.title.strip(),description=body.description.strip(),priority=body.priority,
                    assigned_to=body.assigned_to,created_by=user.id,due_date=body.due_date,group_id=body.group_id)
    db.add(task);db.flush()
    if task.assigned_to and task.assigned_to!=user.id:
        emit(db,task.assigned_to,'tasks','New task assigned',task.title,task.id)
    audit(db,user,'TASK_CREATED','task',task.id)
    db.commit()
    return task_row(db,task)

@router.patch('/tasks/{task_id}')
def update_task(task_id:int,body:TaskChange,user=Depends(require_permission('view_tasks')),db:Session=Depends(db_session)):
    task=db.get(ActionTask,task_id)
    if task is None:raise HTTPException(404,'Task not found')
    manage='manage_tasks' in effective_permissions(user)
    assigned=(task.assigned_to==user.id)
    if not manage and not assigned:raise HTTPException(403,'Only the assignee or a task manager may update this task')
    changes=body.model_dump(exclude_unset=True)
    if not manage and (set(changes)-{'status'}):raise HTTPException(403,'Assignees may only update task status')
    if not changes: raise HTTPException(422,'No changes submitted')
    for required in ('title','priority','status','description'):
        if required in changes and changes[required] is None:
            raise HTTPException(422, f'{required} cannot be empty')
    if 'status' in changes and changes['status'] not in {'open','in_progress','blocked','completed','cancelled'}:
        raise HTTPException(422,'Invalid task status')
    if not manage and 'status' in changes and changes['status']=='cancelled':
        raise HTTPException(403,'Only task managers may cancel tasks')
    if 'priority' in changes and changes['priority'] not in {'low','normal','high','critical'}:
        raise HTTPException(422,'Invalid priority')
    if 'assigned_to' in changes:active_user(db,changes['assigned_to'])
    old_assignee=task.assigned_to
    for k,v in changes.items():setattr(task,k,v)
    task.updated_at=utcnow()
    if 'status' in changes:task.completed_at=utcnow() if task.status=='completed' else None
    if old_assignee!=task.assigned_to and task.assigned_to:
        emit(db,task.assigned_to,'tasks','Task assigned to you',task.title,task.id)
    elif 'due_date' in changes and task.assigned_to and task.assigned_to!=user.id:
        emit(db,task.assigned_to,'tasks','Task deadline updated',task.title,task.id)
    elif 'status' in changes and task.created_by!=user.id:
        emit(db,task.created_by,'tasks','Task status updated','A task you created was updated.',task.id)
    audit(db,user,'TASK_UPDATED','task',task.id);db.commit()
    return task_row(db,task)

class CommentCreate(BaseModel):
    body:str=Field(min_length=1,max_length=1000)

@router.get('/tasks/{task_id}/comments')
def comments(task_id:int,user=Depends(require_permission('view_tasks')),db:Session=Depends(db_session)):
    task=db.get(ActionTask,task_id)
    if task is None:raise HTTPException(404,'Task not found')
    if 'manage_tasks' not in effective_permissions(user) and user.id not in {task.assigned_to,task.created_by}:
        raise HTTPException(403,'Not authorised for this task')
    results=[]
    for x in db.scalars(select(TaskComment).where(TaskComment.task_id==task.id).order_by(TaskComment.id)).all():
        u=db.get(User,x.author_id)
        results.append(dict(id=x.id,author=u.username if u else 'Former user',body=x.body,at=x.created_at.isoformat()))
    return results

@router.post('/tasks/{task_id}/comments')
def add_comment(task_id:int,body:CommentCreate,user=Depends(require_permission('view_tasks')),db:Session=Depends(db_session)):
    task=db.get(ActionTask,task_id)
    if task is None:raise HTTPException(404,'Task not found')
    if 'manage_tasks' not in effective_permissions(user) and user.id not in {task.assigned_to,task.created_by}:
        raise HTTPException(403,'Not authorised for this task')
    c=TaskComment(task_id=task.id,author_id=user.id,body=body.body.strip())
    if not c.body:raise HTTPException(422,'Comment required')
    db.add(c)
    target=task.assigned_to if task.assigned_to!=user.id else task.created_by
    if target!=user.id:emit(db,target,'tasks','Task comment received','There is a new comment on your task.',task.id)
    audit(db,user,'TASK_COMMENTED','task',task.id);db.commit()
    return {'ok':True,'id':c.id}

# HR records are not exposed to ordinary employees. Unlinked accounts cannot
# claim another worker identity by supplying a worker_id in a request.
def own_worker(db,user):
    return db.scalar(select(EmployeeAccountLink).where(EmployeeAccountLink.user_id==user.id))

@router.get('/hr/workers')
def hr_workers(user=Depends(require_permission('view_hr_lifecycle')),db:Session=Depends(db_session)):
    return [{'id':w.id,'display_name':w.display_name,'worker_ref':w.worker_ref,'active':w.active}
            for w in db.scalars(select(Worker).order_by(Worker.display_name)).all()]

@router.get('/hr/account-candidates')
def account_candidates(user=Depends(require_permission('manage_hr_lifecycle')),db:Session=Depends(db_session)):
    return [{'id':u.id,'username':u.username,
             'hr_authorized':'view_hr_lifecycle' in effective_permissions(u),
             'leave_approver':'approve_leave' in effective_permissions(u)}
            for u in db.scalars(select(User).where(User.enabled.is_(True)).order_by(User.username)).all()]

@router.get('/hr/links')
def list_links(user=Depends(require_permission('manage_hr_lifecycle')),db:Session=Depends(db_session)):
    out=[]
    for l in db.scalars(select(EmployeeAccountLink).order_by(EmployeeAccountLink.id)).all():
        u=db.get(User,l.user_id);w=db.get(Worker,l.worker_id)
        if u and w:out.append(dict(user_id=u.id,username=u.username,worker_id=w.id,worker_name=w.display_name))
    return out

class LinkAccount(BaseModel):
    model_config=ConfigDict(extra='forbid')
    user_id:int
    worker_id:int

@router.post('/hr/links')
def link_account(body:LinkAccount,user=Depends(require_permission('manage_hr_lifecycle')),db:Session=Depends(db_session)):
    active_user(db,body.user_id);worker_required(db,body.worker_id)
    if db.scalar(select(EmployeeAccountLink).where(or_(EmployeeAccountLink.user_id==body.user_id,
                                                       EmployeeAccountLink.worker_id==body.worker_id))):
        raise HTTPException(409,'User or worker already linked; unlink before changing the mapping')
    db.add(EmployeeAccountLink(user_id=body.user_id,worker_id=body.worker_id,linked_by=user.id))
    audit(db,user,'EMPLOYEE_ACCOUNT_LINKED','worker',body.worker_id);db.commit()
    return {'ok':True}

@router.delete('/hr/links/{uid}')
def unlink_account(uid:int,user=Depends(require_permission('manage_hr_lifecycle')),db:Session=Depends(db_session)):
    row=db.scalar(select(EmployeeAccountLink).where(EmployeeAccountLink.user_id==uid))
    if not row:raise HTTPException(404,'Link not found')
    audit(db,user,'EMPLOYEE_ACCOUNT_UNLINKED','worker',row.worker_id)
    db.delete(row);db.commit();return {'ok':True}

class LeaveCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    worker_id:int | None=None
    leave_type:str='annual'
    starts_on:date
    ends_on:date
    note:str=Field(default='',max_length=500)
    assigned_to:int | None=None

@router.get('/hr/my-leave')
def my_leave(user=Depends(require_permission('request_leave')),db:Session=Depends(db_session)):
    link=own_worker(db,user)
    requests=[]
    if link:
        requests=[leave_row(db,r,with_notes=False) for r in db.scalars(select(HRLeaveRequest).where(
            HRLeaveRequest.worker_id==link.worker_id).order_by(HRLeaveRequest.id.desc())).all()]
    return {'linked_worker_id':link.worker_id if link else None,'requests':requests}


def leave_row(db,r,with_notes=True):
    w=db.get(Worker,r.worker_id)
    result=dict(id=r.id,worker_id=r.worker_id,worker_name=w.display_name if w else 'Former worker',
        leave_type=r.leave_type,starts_on=r.starts_on.isoformat(),ends_on=r.ends_on.isoformat(),
        status=r.status,submitted_by=r.submitted_by,reviewed_by=r.reviewed_by,
        created_at=r.created_at.isoformat())
    if with_notes:
        reviewer=db.get(User,r.assigned_to) if r.assigned_to else None
        result.update(assigned_to=r.assigned_to,assigned_name=reviewer.username if reviewer else None)
    if with_notes:result.update(note=r.note,decision_note=r.decision_note)
    return result

@router.get('/hr/leave')
def all_leave(user=Depends(require_permission('view_hr_lifecycle')),db:Session=Depends(db_session)):
    return [leave_row(db,r) for r in db.scalars(select(HRLeaveRequest).order_by(HRLeaveRequest.id.desc()).limit(250)).all()]

@router.post('/hr/leave')
def request_leave(body:LeaveCreate,user=Depends(require_any_permission('request_leave','manage_hr_lifecycle')),db:Session=Depends(db_session)):
    if body.leave_type not in {'annual','unpaid','sick','other'}:raise HTTPException(422,'Invalid leave type')
    if body.ends_on<body.starts_on:raise HTTPException(422,'End date cannot precede start date')
    if (body.ends_on-body.starts_on).days>365:raise HTTPException(422,'Leave period cannot exceed one year')
    is_hr_manager='manage_hr_lifecycle' in effective_permissions(user)
    if body.assigned_to is not None and not is_hr_manager:
        raise HTTPException(403, 'Only HR managers can assign leave reviewers')
    if is_hr_manager and body.worker_id is not None:
        wid=body.worker_id
    else:
        link=own_worker(db,user)
        if not link:raise HTTPException(403,'Your account has not been linked to an employee profile by HR')
        wid=link.worker_id
        if body.worker_id is not None and body.worker_id!=wid:
            raise HTTPException(403,'You can only request your own leave')
    worker_required(db,wid)
    reviewer=valid_leave_reviewer(db,body.assigned_to,user.id)
    if db.scalar(select(HRLeaveRequest.id).where(HRLeaveRequest.worker_id==wid,
          HRLeaveRequest.status.in_(['pending','approved']),
          HRLeaveRequest.starts_on<=body.ends_on,HRLeaveRequest.ends_on>=body.starts_on).limit(1)):
        raise HTTPException(409,'An overlapping pending or approved leave request already exists')
    r=HRLeaveRequest(worker_id=wid,leave_type=body.leave_type,starts_on=body.starts_on,
                     ends_on=body.ends_on,note=body.note.strip(),submitted_by=user.id,
                     assigned_to=reviewer.id if reviewer else None)
    db.add(r);db.flush()
    send_to_hr_reviewers(db,user.id,r.id,r.assigned_to)
    audit(db,user,'LEAVE_REQUESTED','leave',r.id);db.commit()
    # User-facing submission must not echo confidential notes accidentally.
    return leave_row(db,r,with_notes='view_hr_lifecycle' in effective_permissions(user))

class LeaveUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    leave_type:str | None=None
    starts_on:date | None=None
    ends_on:date | None=None
    note:str | None=Field(default=None,max_length=500)
    assigned_to:int | None=None

@router.patch('/hr/leave/{leave_id}')
def edit_leave(leave_id:int,body:LeaveUpdate,user=Depends(require_permission('manage_hr_lifecycle')),
               db:Session=Depends(db_session)):
    r=db.get(HRLeaveRequest,leave_id)
    if r is None:raise HTTPException(404,'Leave request not found')
    if r.status!='pending':raise HTTPException(409,'Only pending leave requests may be edited')
    changes=body.model_dump(exclude_unset=True)
    if not changes:raise HTTPException(422,'No leave changes submitted')
    for key in ('leave_type','starts_on','ends_on','note'):
        if key in changes and changes[key] is None:
            raise HTTPException(422,f'{key} cannot be empty')
    if 'leave_type' in changes and changes['leave_type'] not in {'annual','unpaid','sick','other'}:
        raise HTTPException(422,'Invalid leave type')
    start=changes.get('starts_on',r.starts_on)
    end=changes.get('ends_on',r.ends_on)
    if end<start or (end-start).days>365:
        raise HTTPException(422,'Invalid leave dates (maximum one year)')
    if db.scalar(select(HRLeaveRequest.id).where(HRLeaveRequest.id!=r.id,
        HRLeaveRequest.worker_id==r.worker_id,
        HRLeaveRequest.status.in_(['pending','approved']),
        HRLeaveRequest.starts_on<=end,HRLeaveRequest.ends_on>=start).limit(1)):
        raise HTTPException(409,'Overlapping pending or approved leave exists')
    reviewer=valid_leave_reviewer(db,changes['assigned_to'],r.submitted_by) if 'assigned_to' in changes else None
    old_assigned=r.assigned_to
    for key,val in changes.items():setattr(r,key,val)
    if 'assigned_to' in changes:
        r.assigned_to=reviewer.id if reviewer else None
    if old_assigned!=r.assigned_to:
        send_to_hr_reviewers(db,r.submitted_by,r.id,r.assigned_to)
    # Alert the employee on material updates without leaking HR details.
    if set(changes)&{'leave_type','starts_on','ends_on'}:
        emit(db,r.submitted_by,'hr','Leave request updated','HR changed your pending leave request.',r.id)
    audit(db,user,'LEAVE_UPDATED','leave',r.id);db.commit()
    return leave_row(db,r)

class LeaveDecision(BaseModel):
    model_config=ConfigDict(extra='forbid')
    decision:str
    note:str=Field(default='',max_length=300)

@router.post('/hr/leave/{leave_id}/decision')
def decide_leave(leave_id:int,body:LeaveDecision,user=Depends(require_permission('approve_leave')),db:Session=Depends(db_session)):
    if body.decision not in {'approved','rejected'}:raise HTTPException(422,'Invalid decision')
    r=db.get(HRLeaveRequest,leave_id)
    if r is None:raise HTTPException(404,'Leave request not found')
    if r.status!='pending':raise HTTPException(409,'Only pending requests can be decided')
    if r.submitted_by==user.id:raise HTTPException(403,'You cannot approve or reject a request you submitted')
    if r.assigned_to is not None and r.assigned_to!=user.id and user.role!='admin':
        raise HTTPException(403,'This leave request is assigned to another reviewer')
    if body.decision=='approved' and db.scalar(select(HRLeaveRequest.id).where(
       HRLeaveRequest.worker_id==r.worker_id,HRLeaveRequest.id!=r.id,
       HRLeaveRequest.status=='approved',HRLeaveRequest.starts_on<=r.ends_on,
       HRLeaveRequest.ends_on>=r.starts_on).limit(1)):
        raise HTTPException(409,'Employee already has overlapping approved leave')
    r.status=body.decision;r.reviewed_by=user.id;r.reviewed_at=utcnow();r.decision_note=body.note.strip()
    emit(db,r.submitted_by,'hr','Leave request '+r.status,'Your leave request has been reviewed.',r.id)
    link=db.scalar(select(EmployeeAccountLink).where(EmployeeAccountLink.worker_id==r.worker_id))
    if link and link.user_id!=r.submitted_by:
        emit(db,link.user_id,'hr','Leave request '+r.status,'Your leave request has been reviewed.',r.id)
    audit(db,user,'LEAVE_'+r.status.upper(),'leave',r.id);db.commit()
    return leave_row(db,r)

@router.post('/hr/leave/{leave_id}/cancel')
def cancel_leave(leave_id:int,user=Depends(require_permission('request_leave')),db:Session=Depends(db_session)):
    r=db.get(HRLeaveRequest,leave_id);link=own_worker(db,user)
    if r is None:raise HTTPException(404,'Leave request not found')
    if not link or link.worker_id!=r.worker_id:raise HTTPException(403,'Only the linked employee can cancel')
    if r.status not in {'pending','approved'}:raise HTTPException(409,'Request cannot be cancelled')
    r.status='cancelled';send_to_hr_reviewers(db,user.id,r.id,r.assigned_to)
    audit(db,user,'LEAVE_CANCELLED','leave',r.id);db.commit()
    return {'ok':True}

class HRCaseCreate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    worker_id:int
    kind:str
    title:str=Field(min_length=3,max_length=180)
    notes:str=Field(default='',max_length=2500)
    assigned_to:int | None=None
    due_date:date | None=None

class HRCaseUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    status:str | None=None
    title:str | None=Field(default=None,min_length=3,max_length=180)
    notes:str | None=Field(default=None,max_length=2500)
    due_date:date | None=None
    assigned_to:int | None=None


def case_row(db,c):
    w=db.get(Worker,c.worker_id);u=db.get(User,c.assigned_to) if c.assigned_to else None
    return dict(id=c.id,worker_id=c.worker_id,worker_name=w.display_name if w else 'Former worker',
        kind=c.kind,title=c.title,notes=c.notes,status=c.status,assigned_to=c.assigned_to,
        assigned_name=u.username if u else None,due_date=c.due_date.isoformat() if c.due_date else None,
        updated_at=c.updated_at.isoformat())

@router.get('/hr/cases')
def cases(user=Depends(require_permission('view_hr_lifecycle')),db:Session=Depends(db_session)):
    return [case_row(db,c) for c in db.scalars(select(HRLifecycleCase).order_by(HRLifecycleCase.id.desc()).limit(250)).all()]

@router.post('/hr/cases')
def create_case(body:HRCaseCreate,user=Depends(require_permission('manage_hr_lifecycle')),db:Session=Depends(db_session)):
    if body.kind not in {'onboarding','transfer','offboarding'}:raise HTTPException(422,'Invalid lifecycle type')
    worker_required(db,body.worker_id);active_user(db,body.assigned_to)
    if body.assigned_to is not None and 'view_hr_lifecycle' not in effective_permissions(db.get(User,body.assigned_to)):
        raise HTTPException(422,'Assign HR cases to users with HR lifecycle access')
    c=HRLifecycleCase(**body.model_dump(),created_by=user.id)
    db.add(c);db.flush()
    if c.assigned_to and c.assigned_to!=user.id:
        emit(db,c.assigned_to,'hr','HR case assigned','A confidential HR workflow needs your attention.',c.id)
    audit(db,user,'HR_CASE_CREATED','hr_case',c.id);db.commit();return case_row(db,c)

@router.patch('/hr/cases/{case_id}')
def update_case(case_id:int,body:HRCaseUpdate,user=Depends(require_permission('view_hr_lifecycle')),db:Session=Depends(db_session)):
    changes=body.model_dump(exclude_unset=True)
    if not changes:raise HTTPException(422,'No changes submitted')
    if 'status' in changes and changes['status'] not in {'open','in_progress','completed','cancelled'}:
        raise HTTPException(422,'Invalid lifecycle status')
    c=db.get(HRLifecycleCase,case_id)
    if c is None:raise HTTPException(404,'HR case not found')
    can_manage='manage_hr_lifecycle' in effective_permissions(user)
    if not can_manage and c.assigned_to!=user.id:raise HTTPException(403,'Only the assigned HR user or HR manager may update this case')
    if not can_manage and set(changes)!={'status'}:
        raise HTTPException(403,'Assigned HR users may only update case status')
    if not can_manage and changes.get('status')=='cancelled':
        raise HTTPException(403,'Only HR managers may cancel lifecycle cases')
    for key in ('title','notes'):
        if key in changes and changes[key] is None:raise HTTPException(422,f'{key} cannot be empty')
    if 'assigned_to' in changes:
        chosen=active_user(db,changes['assigned_to'])
        if chosen and 'view_hr_lifecycle' not in effective_permissions(chosen):
            raise HTTPException(422,'Assign HR cases to users with HR lifecycle access')
    original=c.assigned_to
    for key,val in changes.items():setattr(c,key,val)
    c.updated_at=utcnow()
    if original!=c.assigned_to and c.assigned_to and c.assigned_to!=user.id:
        emit(db,c.assigned_to,'hr','HR case assigned to you',
             'A confidential HR workflow has been assigned to you.',c.id)
    if c.created_by!=user.id:emit(db,c.created_by,'hr','HR case updated','An HR workflow has changed status.',c.id)
    if c.assigned_to and c.assigned_to!=user.id and original==c.assigned_to:
        emit(db,c.assigned_to,'hr','HR case updated','Your assigned HR workflow has changed.',c.id)

    audit(db,user,'HR_CASE_UPDATED','hr_case',c.id);db.commit();return case_row(db,c)

# Notification links are only server-generated from a fixed allowlist.
@router.get('/notifications')
def notifications(user=Depends(current_user),db:Session=Depends(db_session)):
    perms=effective_permissions(user)
    q=select(UserNotification).where(UserNotification.recipient_id==user.id)
    rows=db.scalars(q.order_by(UserNotification.id.desc()).limit(100)).all()
    valid=[n for n in rows if (n.area=='tasks' and 'view_tasks' in perms) or
          (n.area=='hr' and ('view_hr_lifecycle' in perms or 'request_leave' in perms)) or
          (n.area=='safety' and 'view_safety' in perms)]
    # Do not disclose HR-case IDs or other staff requests to ordinary employees.
    out=[]
    for n in valid:
        if n.area=='hr' and 'view_hr_lifecycle' not in perms and n.title.startswith(('HR case','Leave request awaiting')):
            continue
        # Do not retain stale actionable bells after reassignment or a decision.
        if n.area=='hr' and n.title in {'Leave request awaiting review','Leave request assigned to you'}:
            leave=db.get(HRLeaveRequest,n.entity_id) if n.entity_id else None
            if not leave or leave.status!='pending':continue
            if n.title=='Leave request assigned to you' and leave.assigned_to!=user.id:continue
            if n.title=='Leave request awaiting review' and (leave.assigned_to is not None or 'approve_leave' not in perms):continue
        if n.area=='hr' and n.title in {'HR case assigned','HR case assigned to you'}:
            case=db.get(HRLifecycleCase,n.entity_id) if n.entity_id else None
            if not case or case.assigned_to!=user.id:continue
        out.append(dict(id=n.id,title=n.title,message=n.message,area=n.area,
                        created_at=n.created_at.isoformat(),read=n.read_at is not None))
    return {'unread':sum(not n['read'] for n in out),'items':out[:40]}

@router.post('/notifications/{notification_id}/read')
def mark_read(notification_id:int,user=Depends(current_user),db:Session=Depends(db_session)):
    n=db.get(UserNotification,notification_id)
    if n is None or n.recipient_id!=user.id:raise HTTPException(404,'Notification not found')
    n.read_at=utcnow();db.commit();return {'ok':True}

@router.post('/notifications/read-all')
def mark_all_read(user=Depends(current_user),db:Session=Depends(db_session)):
    for n in db.scalars(select(UserNotification).where(UserNotification.recipient_id==user.id,
                                              UserNotification.read_at.is_(None))).all():
        n.read_at=utcnow()
    db.commit();return {'ok':True}
