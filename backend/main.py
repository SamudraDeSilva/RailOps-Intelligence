"""RailOps Intelligence web pilot - same-origin REST API + responsive browser UI.

Desktop notebook remains unmodified. No WhatsApp Web scraping is performed here.
"""
from __future__ import annotations
from datetime import datetime, date, timedelta
from contextlib import asynccontextmanager
from pathlib import Path
import base64, csv, hashlib, hmac, io, json, os, secrets, re, asyncio
from typing import Literal
from time import perf_counter
from .query_metrics import request_query_metrics
from .release_info import CURRENT_RELEASE
from fastapi import FastAPI, Depends, HTTPException, Request, Response, UploadFile, File, Query
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import select, update, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, Field, ConfigDict
from .database import db_session, init_db, SessionLocal
from .models import UserRoleAssignment, Group, User, Attendance, StaffingPlan, ChangeEntry, Alert, Audit, LoginSession, ReportArtifact, MonitorConnector, MonitorEvent, DeletedAttendanceFingerprint, Worker, CrewShift, PPEStore, PPERequest, utcnow
from .security import current_user, require_role, check_login, new_session, COOKIE, CSRF_COOKIE, sha, create_user, change_password_with_recovery, revoke_user_sessions, admin_reset_credentials
from .permissions import require_permission, require_any_permission, effective_permissions, ROLE_DEFAULTS, PERMISSION_LABELS, ADMIN_ONLY_CAPABILITIES, validate_permissions, DEPENDENCIES
from .logic import ROLES, LABELS, extract_metrics, fingerprint, dashboard, read_groups, plan_for, scope_rows, calculate_one, reports_for, report_candidates, report_kind, reported_shortage
from .reports import pdf_bytes, html_bytes, csv_bytes

ROOT=Path(__file__).resolve().parent.parent
OUTPUT_DIR=Path(os.environ.get('OI_REPORT_DIR',str(ROOT/'data'/'reports')));OUTPUT_DIR.mkdir(parents=True,exist_ok=True)
APP_ENV=os.environ.get('APP_ENV','development')
if APP_ENV=='production' and ('*' in os.environ.get('ALLOWED_HOSTS','*').split(',') or not os.environ.get('ALLOWED_HOSTS','').strip()):
    raise RuntimeError('Production requires explicit ALLOWED_HOSTS, not wildcard hosts.')
@asynccontextmanager
async def lifespan(application):
    init_db()
    from .pilot import backup_loop
    stop=asyncio.Event(); task=asyncio.create_task(backup_loop(stop))
    try:yield
    finally:
        stop.set();await task

app=FastAPI(title='RailOps Intelligence',version='1.0.7',docs_url='/api/docs' if APP_ENV=='development' else None,redoc_url=None,lifespan=lifespan)
@app.middleware('http')
async def response_timing(request,call_next):
    if not request.url.path.startswith('/api/'):
        return await call_next(request)
    started=perf_counter(); metrics={'queries':0}; token=request_query_metrics.set(metrics)
    try:
        response=await call_next(request)
        response.headers['Server-Timing']=f'app;dur={(perf_counter()-started)*1000:.1f}, sql;desc="{metrics["queries"]} statements"'
        return response
    finally:
        request_query_metrics.reset(token)

from .pilot import router as pilot_router, log as pilot_log
app.include_router(pilot_router)
@app.middleware('http')
async def pilot_diagnostics(request,call_next):
    try:
        response=await call_next(request)
    except Exception as exc:
        route=getattr(request.scope.get('route'),'path','unmatched')
        pilot_log.error('request_failed method=%s route=%s type=%s',request.method,route,type(exc).__name__)
        raise
    if response.status_code>=500:
        pilot_log.error('request_error method=%s route=%s status=%s',request.method,getattr(request.scope.get('route'),'path','unmatched'),response.status_code)
    response.headers.setdefault('X-Content-Type-Options','nosniff')
    response.headers.setdefault('Referrer-Policy','no-referrer')
    if request.url.path.startswith('/api/') or request.url.path=='/':response.headers.setdefault('Cache-Control','no-store')
    return response

from .construction import router as construction_router
app.include_router(construction_router)
from .certifications import router as certifications_router
app.include_router(certifications_router)
from .employee_hub import router as employee_router
app.include_router(employee_router)
from .employee_bulk_import import router as employee_bulk_router
app.include_router(employee_bulk_router)
from .ai_assistant import router as ai_router
app.include_router(ai_router)
from .localization import router as locale_router, language_for
app.include_router(locale_router)
from .platform_admin import router as platform_router
app.include_router(platform_router)
from .workflows import router as workflow_router
app.include_router(workflow_router)
from .shift_replacement import router as replacement_router
app.include_router(replacement_router)
from .experience import router as experience_router
app.include_router(experience_router)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=[x.strip() for x in os.environ.get('ALLOWED_HOSTS','*').split(',')])

class Credentials(BaseModel):username:str;password:str
class Recovery(BaseModel):username:str;recovery_code:str;new_password:str
class GroupPayload(BaseModel):name:str=Field(min_length=1,max_length=160);active:bool=True;whatsapp_title:str | None=Field(default=None,max_length=160)
class GroupPatch(BaseModel):name:str | None=None;active:bool | None=None;whatsapp_title:str | None=Field(default=None,max_length=160)
class PlanPayload(BaseModel):group_id:int;effective_from:date;t002_t003:int=Field(ge=0,le=100000);pwt:int=Field(ge=0,le=100000);spl:int=Field(ge=0,le=100000);pl:int=Field(ge=0,le=100000)
class EntryPatch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    group_id:int;service_date:date;before_count:int | None=Field(default=None,ge=0,le=100000);after_count:int | None=Field(default=None,ge=0,le=100000)
    expected_revision:int=Field(ge=0)
class BulkPatch(BaseModel):records:list[EntryPatch]=Field(min_length=1,max_length=200)
class AttendancePayload(BaseModel):
    group_id:int;service_date:date;event_at:datetime;sender:str=Field(default='Supervisor',max_length=120)
    message:str=Field(default='',max_length=10000)
    t002_t003:int | None=Field(default=None,ge=0,le=100000);pwt:int | None=Field(default=None,ge=0,le=100000)
    spl:int | None=Field(default=None,ge=0,le=100000);pl:int | None=Field(default=None,ge=0,le=100000)
    near_miss:int | None=Field(default=None,ge=0,le=100000);late:int | None=Field(default=None,ge=0,le=100000)
    no_shows:int | None=Field(default=None,ge=0,le=100000)
class LinkPayload(BaseModel):
    report_id:int;expected_revision:int=Field(ge=0)
    kind:Literal['attendance','shortage']='attendance'
    expected_candidate_max_id:int | None=Field(default=None,ge=0)
class UserPayload(BaseModel):username:str;password:str;role:Literal['admin','manager','operator','viewer']='operator';permissions:list[str] | None=None
class UserRoleUpdate(BaseModel):role:Literal['admin','manager','operator','viewer']
class UserPermissionsUpdate(BaseModel):permissions:list[str] | None=None
class ReportRequest(BaseModel):format:Literal['pdf','html','csv'];start:date;end:date;group_id:int | None=None
class AlertPayload(BaseModel):group_id:int | None=None;title:str=Field(min_length=3,max_length=180);detail:str='';severity:Literal['low','medium','high','critical']='medium';owner:str=Field(default='',max_length=120)
class AlertUpdate(BaseModel):
    model_config=ConfigDict(extra='forbid')
    status:Literal['Open','In Progress','Resolved'] | None=None
    owner:str | None=Field(default=None,max_length=120)
    severity:Literal['low','medium','high','critical'] | None=None

def _snapshot(item, fields):
    """Explicit audit allowlist. Never serialize passwords, tokens or raw WhatsApp text."""
    if item is None:return None
    if isinstance(item,dict):return {key:item.get(key) for key in fields}
    return {key:(v.isoformat() if isinstance(v,(datetime,date)) else v)
            for key in fields if (v:=getattr(item,key,None)) is not None}

def log(db,user,action,kind='',object_id=None,details='',before=None,after=None,actor_type=None):
    db.add(Audit(user_id=user.id if user else None,
                 actor_name=user.username if user else 'collector/system',
                 actor_type=actor_type or ('user' if user else 'collector'),
                 action=action,object_type=kind,object_id=object_id,details=str(details)[:2000],
                 before_json=json.dumps(before,sort_keys=True,default=str) if before is not None else None,
                 after_json=json.dumps(after,sort_keys=True,default=str) if after is not None else None))

def _row_user(u):
    return {'id':u.id,'username':u.username,'role':u.role,'enabled':u.enabled,
            'locked_until':u.locked_until.isoformat() if u.locked_until else None,
            'permissions':sorted(effective_permissions(u)), 'language':language_for(u),
            'inherits_role_defaults':u.permissions_json is None}

def _row_group(g):return {'id':g.id,'name':g.name,'active':g.active,'whatsapp_title':g.whatsapp_title}
def _row_plan(x):return {'id':x.id,'group_id':x.group_id,'effective_from':x.effective_from.isoformat(), **{k:getattr(x,k) for k in ROLES}}
def _row_attendance(x):return {'id':x.id,'group_id':x.group_id,'service_date':x.service_date.isoformat(),'event_at':x.event_at.isoformat(), 'sender':x.sender,'origin':x.origin,'reported_shortage':reported_shortage(x.message),'report_kind':report_kind(x), **{k:getattr(x,k) for k in [*ROLES,'near_miss','late','no_shows']}}

@app.get('/api/health')
def health():return {'status':'ok','application':'RailOps Intelligence','build':'railops-'+CURRENT_RELEASE.split('-')[0],
                     'edition':'Railway operations edition','release_preview':'v'+CURRENT_RELEASE,'modules':['overview', 'workforce', 'executive', 'exceptions', 'safety', 'reports', 'monitor', 'access', 'integrations', 'system', 'settings']}

@app.post('/api/auth/login')
def login(body:Credentials,response:Response,db:Session=Depends(db_session)):
    user=check_login(db,body.username,body.password)
    token,csrf=new_session(db,user)
    log(db,user,'LOGIN_SUCCESS','user',user.id);db.commit()
    secure=APP_ENV=='production'
    response.set_cookie(COOKIE,token,httponly=True,secure=secure,samesite='lax',path='/',max_age=8*3600)
    response.set_cookie(CSRF_COOKIE,csrf,httponly=False,secure=secure,samesite='lax',path='/',max_age=8*3600)
    return {'user':_row_user(user)}

@app.get('/api/auth/me')
def whoami(user:User=Depends(current_user)):return _row_user(user)

@app.post('/api/auth/logout')
def logout(response:Response,request:Request,user:User=Depends(current_user),db:Session=Depends(db_session)):
    token=request.cookies.get(COOKIE)
    sess=db.scalar(select(LoginSession).where(LoginSession.token_hash==sha(token)))
    if sess:db.delete(sess)
    log(db,user,'LOGOUT','user',user.id);db.commit()
    response.delete_cookie(COOKIE,path='/');response.delete_cookie(CSRF_COOKIE,path='/')
    return {'ok':True}

@app.post('/api/auth/recover')
def recover(body:Recovery,db:Session=Depends(db_session)):
    code=change_password_with_recovery(db,body.username,body.recovery_code,body.new_password)
    account=db.scalar(select(User).where(User.username==body.username.strip().lower()))
    log(db,account,'PASSWORD_RECOVERED','user',account.id if account else None);db.commit()
    return {'recovery_code':code,'note':'Save this new one-time recovery code securely. It will not be displayed again.'}

@app.get('/api/users')
def users(user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    return [_row_user(u) for u in db.scalars(select(User).order_by(User.username)).all()]

@app.post('/api/users')
def create_user_api(body:UserPayload,user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    try:
        u,code=create_user(db,body.username,body.password,body.role)
        if body.permissions is not None:
            permissions=validate_permissions(body.permissions)
            if body.role!='admin':
                if set(permissions)&ADMIN_ONLY_CAPABILITIES:raise HTTPException(422,'Restricted administrator capability cannot be delegated')
                u.permissions_json=json.dumps(permissions)
            elif set(permissions)!=set(PERMISSION_LABELS):raise HTTPException(422,'Administrators always have full permissions')
    except ValueError as e:raise HTTPException(400,str(e))
    log(db,user,'CREATE_USER','user',u.id,u.username,after=_snapshot(u,['username','role','enabled','permissions_json']));db.commit()
    return {'user':_row_user(u),'recovery_code':code}

def _protect_last_admin(db:Session, target:User):
    """Never allow administrative edits to eliminate the last active administrator."""
    if target.role != 'admin' or not target.enabled:
        return
    others = db.scalars(select(User).where(User.id != target.id, User.role == 'admin', User.enabled.is_(True))).first()
    if not others:
        raise HTTPException(409, 'At least one active administrator must remain')

@app.patch('/api/users/{id}/enabled')
def toggle_user(id:int,enabled:bool,user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    u=db.get(User,id)
    if not u:raise HTTPException(404,'User not found')
    if u.enabled == enabled:return _row_user(u)
    if not enabled:
        if u.id == user.id:raise HTTPException(400,'Cannot deactivate your own account')
        _protect_last_admin(db,u)
    was_enabled=u.enabled
    u.enabled=enabled
    if not enabled:revoke_user_sessions(db,u.id)
    else:
        u.failed_logins=0
        u.locked_until=None
    log(db,user,'USER_ENABLED' if enabled else 'USER_DISABLED','user',id,u.username,before={'enabled':was_enabled},after={'enabled':enabled})
    db.commit()
    return _row_user(u)

@app.patch('/api/users/{id}/role')
def change_user_role(id:int,body:UserRoleUpdate,user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    u=db.get(User,id)
    if not u:raise HTTPException(404,'User not found')
    if u.role == body.role:return _row_user(u)
    if u.id == user.id:raise HTTPException(400,'You cannot change your own role')
    if u.role == 'admin' and body.role != 'admin':_protect_last_admin(db,u)
    old_role=u.role
    u.role=body.role
    u.permissions_json=None  # New role begins with its documented default template
    assignment=db.scalar(select(UserRoleAssignment).where(UserRoleAssignment.user_id==u.id))
    if assignment:db.delete(assignment)
    revoke_user_sessions(db,u.id)
    log(db,user,'USER_ROLE_CHANGED','user',id,f'{old_role} -> {body.role}',before={'role':old_role},after={'role':body.role,'permissions':sorted(effective_permissions(u))})
    db.commit()
    return _row_user(u)

@app.get('/api/permissions/catalog')
def permission_catalog(user=Depends(require_role('admin'))):
    return {'labels':PERMISSION_LABELS,
            'role_defaults':{k:sorted(v) for k,v in ROLE_DEFAULTS.items()},
            'dependencies':DEPENDENCIES}

@app.patch('/api/users/{id}/permissions')
def change_user_permissions(id:int,body:UserPermissionsUpdate,user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    account=db.get(User,id)
    if not account:raise HTTPException(404,'User not found')
    if account.role=='admin':raise HTTPException(409,'Admin permissions cannot be reduced or delegated by checkbox')
    if account.id==user.id:raise HTTPException(400,'Cannot modify your own access')
    old=sorted(effective_permissions(account))
    if body.permissions is not None and set(body.permissions)&ADMIN_ONLY_CAPABILITIES:
        raise HTTPException(422,'Restricted administrator capability cannot be delegated')
    account.permissions_json=None if body.permissions is None else json.dumps(validate_permissions(body.permissions))
    assignment=db.scalar(select(UserRoleAssignment).where(UserRoleAssignment.user_id==id))
    if assignment:db.delete(assignment)
    new=sorted(effective_permissions(account))
    if old!=new:
        revoke_user_sessions(db,id)
        log(db,user,'USER_PERMISSIONS_CHANGED','user',id,account.username,
            before={'permissions':old},after={'permissions':new,'inherits_role_defaults':account.permissions_json is None})
    db.commit()
    return _row_user(account)

@app.post('/api/users/{id}/reset-password')
def reset_user_credentials(id:int,user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    u=db.get(User,id)
    if not u:raise HTTPException(404,'User not found')
    if u.id == user.id:raise HTTPException(400,'Use your own password recovery process')
    password,code=admin_reset_credentials(db,u)
    log(db,user,'USER_PASSWORD_RESET','user',id,u.username)
    db.commit()
    return {'username':u.username,'temporary_password':password,'recovery_code':code}

@app.get('/api/groups')
def groups(active_only:bool=False,user=Depends(current_user),db:Session=Depends(db_session)):
    return [_row_group(g) for g in read_groups(db,active_only)]

@app.post('/api/groups')
def add_group(body:GroupPayload,user=Depends(require_permission('manage_groups')),db:Session=Depends(db_session)):
    name=body.name.strip()
    if not name:raise HTTPException(400,'Group name cannot be empty')
    g=Group(name=name,active=body.active,whatsapp_title=(body.whatsapp_title or '').strip() or None);db.add(g)
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'Group already exists')
    log(db,user,'GROUP_CREATED','group',g.id,name,after=_snapshot(g,['name','active','whatsapp_title']));db.commit();return _row_group(g)

@app.patch('/api/groups/{group_id}')
def edit_group(group_id:int,body:GroupPatch,user=Depends(require_permission('manage_groups')),db:Session=Depends(db_session)):
    g=db.get(Group,group_id)
    if not g:raise HTTPException(404,'Group not found')
    before=_snapshot(g,['name','active','whatsapp_title'])
    if body.name is not None:
        if not body.name.strip():raise HTTPException(400,'Empty name')
        g.name=body.name.strip()
    if body.active is not None:g.active=body.active
    if body.whatsapp_title is not None:g.whatsapp_title=body.whatsapp_title.strip() or None
    try:db.flush()
    except IntegrityError:db.rollback();raise HTTPException(409,'Duplicate group')
    log(db,user,'GROUP_UPDATED','group',group_id,before=before,after=_snapshot(g,['name','active','whatsapp_title']));db.commit();return _row_group(g)

@app.delete('/api/groups/{group_id}')
def delete_unused_group(group_id:int,user=Depends(require_permission('manage_groups')),db:Session=Depends(db_session)):
    g=db.get(Group,group_id)
    if not g:raise HTTPException(404,'Group not found')
    # Never erase operational history or orphan records. Archive instead.
    for model in (StaffingPlan,Attendance,ChangeEntry,Alert,ReportArtifact,Worker,CrewShift,PPEStore,PPERequest):
        if db.scalar(select(model.id).where(model.group_id==group_id).limit(1)) is not None:
            raise HTTPException(409,'Group has saved records; archive it to preserve its history')
    name=g.name
    log(db,user,'GROUP_DELETED','group',group_id,name,before=_snapshot(g,['name','active','whatsapp_title']))
    db.delete(g)
    db.commit()
    return {'deleted':True,'id':group_id}

@app.get('/api/plans')
def plans(group_id:int | None=None,user=Depends(require_permission('view_settings')),db:Session=Depends(db_session)):
    q=select(StaffingPlan).order_by(StaffingPlan.effective_from.desc(),StaffingPlan.id.desc())
    if group_id:q=q.where(StaffingPlan.group_id==group_id)
    return [_row_plan(p) for p in db.scalars(q).all()]

@app.post('/api/plans')
def save_plan(body:PlanPayload,user=Depends(require_permission('manage_plans')),db:Session=Depends(db_session)):
    g=db.get(Group,body.group_id)
    if not g:raise HTTPException(404,'Group not found')
    if not g.active:raise HTTPException(409,'Group is archived. Restore it to save new staffing plans')
    p=db.scalar(select(StaffingPlan).where(StaffingPlan.group_id==body.group_id,StaffingPlan.effective_from==body.effective_from))
    before=_snapshot(p,['effective_from',*ROLES]) if p else None
    if not p:p=StaffingPlan(group_id=body.group_id,effective_from=body.effective_from);db.add(p)
    for field in ROLES:setattr(p,field,getattr(body,field))
    p.created_by=user.id;db.flush();log(db,user,'PLAN_SAVED','plan',p.id,body.effective_from,before=before,after=_snapshot(p,['group_id','effective_from',*ROLES]));db.commit()
    return _row_plan(p)

def save_single_entry(db,user,entry):
    g=db.get(Group,entry.group_id)
    if not g:raise HTTPException(404,'Unknown group')
    if not g.active:raise HTTPException(409,'Group is archived. Restore it to save new entries')
    record=db.scalar(select(ChangeEntry).where(ChangeEntry.group_id==entry.group_id,ChangeEntry.service_date==entry.service_date))
    rev=record.revision if record else 0
    if rev!=entry.expected_revision:raise HTTPException(409,f'Entry changed elsewhere (current revision {rev}). Refresh first.')
    before=_snapshot(record,['before_count','after_count','revision']) if record else None
    values={'revision':rev+1,'updated_at':utcnow(),'updated_by':user.id}
    if 'before_count' in entry.model_fields_set:values['before_count']=entry.before_count
    if 'after_count' in entry.model_fields_set:values['after_count']=entry.after_count
    if not record:
        if entry.before_count is None and entry.after_count is None:raise HTTPException(400,'Provide at least one change count')
        record=ChangeEntry(group_id=entry.group_id,service_date=entry.service_date,**values)
        db.add(record)
        try:db.flush()
        except IntegrityError:raise HTTPException(409,'Another user created this entry. Refresh first.')
    else:
        # Compare-and-swap on DB revision protects against simultaneous web users.
        result=db.execute(update(ChangeEntry).where(ChangeEntry.id==record.id,ChangeEntry.revision==rev).values(**values))
        if result.rowcount!=1:raise HTTPException(409,'Entry was updated simultaneously. Refresh first.')
        db.refresh(record)
    log(db,user,'CHANGES_SAVED','changes',record.id,f'{entry.service_date} group={entry.group_id} rev={record.revision}',before=before,after=_snapshot(record,['group_id','service_date','before_count','after_count','revision']))
    return {'group_id':entry.group_id,'service_date':entry.service_date.isoformat(),'revision':record.revision,'before_count':record.before_count,'after_count':record.after_count}

@app.post('/api/entries/bulk')
def save_entries(body:BulkPatch,user=Depends(require_permission('edit_exceptions')),db:Session=Depends(db_session)):
    if len({(x.group_id,x.service_date) for x in body.records})!=len(body.records):raise HTTPException(400,'Duplicate group/date in batch')
    result=[]
    # All-or-nothing transaction. A stale revision rolls back the entire batch.
    try:
        for rec in body.records:result.append(save_single_entry(db,user,rec))
        db.commit()
    except Exception:
        db.rollback();raise
    return {'saved':result}

@app.get('/api/entries')
def list_entries(service_date:date | None=None,start:date | None=None,end:date | None=None,user=Depends(require_permission('view_exceptions')),db:Session=Depends(db_session)):
    q=select(ChangeEntry)
    if service_date:q=q.where(ChangeEntry.service_date==service_date)
    if start:q=q.where(ChangeEntry.service_date>=start)
    if end:q=q.where(ChangeEntry.service_date<=end)
    records=db.scalars(q.order_by(ChangeEntry.service_date.desc())).all()
    return [{'group_id':x.group_id,'service_date':x.service_date.isoformat(),'before_count':x.before_count,'after_count':x.after_count,'revision':x.revision,'final_report_id':x.final_report_id} for x in records]

@app.post('/api/entries/link')
def link_attendance(group_id:int,service_date:date,body:LinkPayload,user=Depends(require_permission('confirm_attendance')),db:Session=Depends(db_session)):
    report=db.get(Attendance,body.report_id)
    if not report or (report.group_id,report.service_date)!=(group_id,service_date):raise HTTPException(400,'Report does not belong to selected group/service date')
    candidates=report_candidates(reports_for(db,group_id,service_date),body.kind)
    latest=max((r.id for r in candidates),default=0)
    if report.id not in {r.id for r in candidates}:raise HTTPException(400,'Report is not a candidate for this source type')
    if body.expected_candidate_max_id is not None and body.expected_candidate_max_id!=latest:raise HTTPException(409,'New report arrived; refresh the review list first')
    field,watermark=('final_report_id','reviewed_through_report_id') if body.kind=='attendance' else ('final_shortage_report_id','reviewed_shortage_through_id')
    record=db.scalar(select(ChangeEntry).where(ChangeEntry.group_id==group_id,ChangeEntry.service_date==service_date))
    rev=record.revision if record else 0
    if rev!=body.expected_revision:raise HTTPException(409,'Entry changed, refresh first')
    previous_report=getattr(record,field) if record else None
    if not record:
        record=ChangeEntry(group_id=group_id,service_date=service_date,revision=1,updated_at=utcnow(),updated_by=user.id,**{field:report.id,watermark:latest})
        db.add(record)
        try:db.flush()
        except IntegrityError:db.rollback();raise HTTPException(409,'Another user created this entry. Refresh first.')
    else:
        result=db.execute(update(ChangeEntry).where(ChangeEntry.id==record.id,ChangeEntry.revision==rev).values(revision=rev+1,updated_at=utcnow(),updated_by=user.id,**{field:report.id,watermark:latest}))
        if result.rowcount!=1:db.rollback();raise HTTPException(409,'Entry changed simultaneously. Refresh first')
        db.refresh(record)
    log(db,user,'ATTENDANCE_LINKED','changes',record.id,report.id,before={field:previous_report},after={field:report.id,watermark:latest});db.commit()
    return {'linked_report_id':report.id,'revision':record.revision}

@app.get('/api/attendance/review')
def attendance_review(group_id:int,service_date:date,user=Depends(require_permission('view_exceptions')),db:Session=Depends(db_session)):
    g=db.get(Group,group_id)
    if not g:raise HTTPException(404,'Unknown group')
    return {'item':calculate_one(db,g,service_date),'reports':[_row_attendance(r) for r in reports_for(db,group_id,service_date)]}

@app.get('/api/attendance/source-summary')
def attendance_source_summary(start:date,end:date,group_id:int | None=None,user=Depends(require_permission('view_dashboard')),db:Session=Depends(db_session)):
    """Date visibility diagnostics without exposing message text or identity."""
    if end < start: raise HTTPException(422, 'End date must not precede start date')
    q=select(Attendance.service_date).where(Attendance.origin=='whatsapp_bridge')
    if group_id is not None: q=q.where(Attendance.group_id==group_id)
    dates=list(db.scalars(q).all())
    inside=sum(start<=d<=end for d in dates)
    return {'whatsapp_total':len(dates),'whatsapp_in_range':inside,
            'outside_range':len(dates)-inside,
            'first_service_date':min(dates).isoformat() if dates else None,
            'last_service_date':max(dates).isoformat() if dates else None}

@app.get('/api/attendance')
def attendance(service_date:date | None=None,group_id:int | None=None,origin:Literal['manual','whatsapp_bridge','csv'] | None=None,limit:int=Query(100,ge=1,le=500),user=Depends(require_any_permission('view_exceptions','view_monitor')),db:Session=Depends(db_session)):
    q=select(Attendance)
    if service_date:q=q.where(Attendance.service_date==service_date)
    if group_id:q=q.where(Attendance.group_id==group_id)
    if origin:q=q.where(Attendance.origin==origin)
    return [_row_attendance(x) for x in db.scalars(q.order_by(Attendance.service_date.desc(),Attendance.event_at.desc()).limit(limit)).all()]

def save_attendance(db,payload,actor=None,origin='manual'):
    g=db.get(Group,payload.group_id)
    if not g:raise HTTPException(404,'Unknown group')
    if not g.active:raise HTTPException(409,'Group is archived. Restore it before importing attendance')
    # Preserve original parser semantics; an explicit field overrides text only when supplied.
    fields=payload.model_dump()
    parsed=extract_metrics(payload.message)
    for x in [*ROLES,'near_miss','late','no_shows']:
        if fields[x] is None: fields[x]=parsed[x]
    msg=payload.message or json.dumps({x:fields[x] for x in [*ROLES,'near_miss','late','no_shows']},sort_keys=True)
    token=fingerprint(payload.group_id,payload.service_date,payload.event_at.isoformat(),payload.sender,msg)
    if db.scalar(select(Attendance).where(Attendance.fingerprint==token)):
        return None
    # Deleted collector messages must not reappear during the next scan.
    if origin == 'whatsapp_bridge' and db.get(DeletedAttendanceFingerprint,token):
        return None
    r=Attendance(group_id=payload.group_id,service_date=payload.service_date,event_at=payload.event_at.replace(tzinfo=None),sender=payload.sender,
                 message=msg,origin=origin,fingerprint=token,**{k:fields[k] for k in [*ROLES,'near_miss','late','no_shows']})
    db.add(r);db.flush();log(db,actor,'ATTENDANCE_IMPORTED' if origin!='manual' else 'ATTENDANCE_SAVED','attendance',r.id,origin,after=_snapshot(r,['group_id','service_date','event_at','origin',*ROLES,'near_miss','late','no_shows']))
    return r

@app.post('/api/attendance')
def add_attendance(payload:AttendancePayload,user=Depends(require_permission('enter_attendance')),db:Session=Depends(db_session)):
    r=save_attendance(db,payload,user);db.commit()
    return {'duplicate':r is None, 'record':_row_attendance(r) if r else None}

def parse_legacy_date(raw):
    text=str(raw or '').strip()
    for fmt in ('%d/%m/%Y','%Y-%m-%d','%d/%m/%y','%d-%m-%Y'):
        try:return datetime.strptime(text,fmt).date()
        except ValueError:pass
    raise ValueError('Invalid Date (expected DD/MM/YYYY or YYYY-MM-DD)')

def parse_legacy_time(raw):
    text=str(raw or '').strip()
    for fmt in ('%H:%M:%S','%H:%M','%I:%M %p'):
        try:return datetime.strptime(text,fmt).time()
        except ValueError:pass
    raise ValueError('Invalid Time')

@app.post('/api/attendance/import-csv')
async def import_attendance_csv(file:UploadFile=File(...),user=Depends(require_permission('import_attendance')),db:Session=Depends(db_session)):
    raw=await file.read(1_500_001)
    if len(raw)>1_500_000:raise HTTPException(413,'CSV exceeds 1.5 MB pilot upload limit')
    try:content=raw.decode('utf-8-sig');reader=csv.DictReader(io.StringIO(content));rows=list(reader)
    except Exception:raise HTTPException(400,'Could not decode CSV')
    if not {'Date','Time','Group'}.issubset(set(reader.fieldnames or [])):
        raise HTTPException(400,'CSV must include Date, Time and Group')
    group_ids={x.name.casefold():x.id for x in read_groups(db,active_only=True)}
    added=dupes=0;invalid=[]
    for idx,row in enumerate(rows,2):
        if not any(str(v or '').strip() for v in row.values()):continue
        try:
            group_name=str(row['Group']).strip();g=group_ids.get(group_name.casefold())
            if not g:raise ValueError(f'Unregistered group: {group_name}')
            day=parse_legacy_date(row['Date']);t=parse_legacy_time(row['Time'])
            # Imported service date defaults to report's date unless CSV provides explicit night shift date.
            service_day=parse_legacy_date(row.get('Service Date') or row['Date'])
            vals={k:row.get(name) for k,name in [('t002_t003','T002/T003'),('pwt','PWT'),('spl','SPL'),('pl','PL'),('near_miss','Near Miss'),('late','Late'),('no_shows','No Shows')]}
            clean={}
            for k,v in vals.items():
                if v is None or str(v).strip()=='':clean[k]=None
                else:
                    n=int(v)
                    if n<0 or n>100000:raise ValueError(f'{k} outside allowed range')
                    clean[k]=n
            p=AttendancePayload(group_id=g,service_date=service_day,event_at=datetime.combine(day,t),sender=str(row.get('Sender') or 'CSV import')[:120],message=str(row.get('Full Message') or '')[:10000],**clean)
            if save_attendance(db,p,user,'csv'):added+=1
            else:dupes+=1
        except Exception as err:invalid.append({'row':idx,'reason':str(err)})
    from .models import PlatformIntegrationRun
    db.add(PlatformIntegrationRun(source='csv',status='completed_with_errors' if invalid else 'completed',
        added=added,duplicates=dupes,invalid=len(invalid),
        summary=f'CSV import: {added} added, {dupes} duplicates, {len(invalid)} invalid',created_by=user.id))
    log(db,user,'CSV_BATCH_IMPORT','attendance',details=f'added={added} duplicates={dupes} invalid={len(invalid)}');db.commit()
    return {'added':added,'duplicates':dupes,'invalid':invalid[:50]}

@app.delete('/api/operations/{group_id}/{service_date}')
def delete_operational_day(group_id:int,service_date:date,user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    """Admin-only atomic removal of one group/date's operational observations.

    Does not remove the group, staffing plans, safety alerts or audit history.
    Invalidates generated report snapshots that would otherwise show stale data.
    """
    group=db.get(Group,group_id)
    if not group:raise HTTPException(404,'Unknown group')
    entries=db.scalars(select(ChangeEntry).where(ChangeEntry.group_id==group_id,ChangeEntry.service_date==service_date)).all()
    records=db.scalars(select(Attendance).where(Attendance.group_id==group_id,Attendance.service_date==service_date)).all()
    if not entries and not records:raise HTTPException(404,'No operational records found for this group and date')
    # Record safe counts and source mix, never raw WhatsApp messages.
    origins={x.origin for x in records}
    audit_details=f'group={group.name} date={service_date.isoformat()} attendance={len(records)} changes={len(entries)}'
    old={'group_id':group_id,'group':group.name,'service_date':service_date.isoformat(),
         'attendance_count':len(records),'entry_count':len(entries),'origins':sorted(origins)}
    affected=db.scalars(select(ReportArtifact).where(
        ReportArtifact.start<=service_date,ReportArtifact.end>=service_date,
        (ReportArtifact.group_id==group_id) | ReportArtifact.group_id.is_(None),
        ReportArtifact.invalidated_at.is_(None))).all()
    when=utcnow()
    for record in records:
        if record.origin=='whatsapp_bridge' and not db.get(DeletedAttendanceFingerprint,record.fingerprint):
            db.add(DeletedAttendanceFingerprint(fingerprint=record.fingerprint,group_id=group_id,
                                                service_date=service_date,deleted_by=user.id,deleted_at=when))
    # Clear references first, avoiding FK errors on SQLite with foreign keys enabled.
    for entry in entries:db.delete(entry)
    db.flush()
    for record in records:db.delete(record)
    for report in affected:report.invalidated_at=when
    log(db,user,'OPERATIONAL_RECORDS_DELETED','operations',group_id,audit_details,
        before=old,after={'attendance_count':0,'entry_count':0,'reports_invalidated':len(affected)})
    db.commit()
    # Old generated report files are not served or downloadable after invalidation.
    # Remove cache copies when possible; an already-downloaded copy cannot be recalled.
    for report in affected:
        try:(OUTPUT_DIR/Path(report.filename).name).unlink(missing_ok=True)
        except OSError:pass
    return {'deleted':True,'group_id':group_id,'service_date':service_date.isoformat(),
            'attendance_deleted':len(records),'changes_deleted':len(entries),'reports_invalidated':len(affected)}

@app.get('/api/dashboard')
def dashboard_api(start:date,end:date,group_id:int | None=None,user=Depends(require_permission('view_dashboard')),db:Session=Depends(db_session)):
    if end<start or (end-start).days>366:raise HTTPException(400,'Choose a valid range of 367 days or less')
    return dashboard(db,start,end,group_id)

@app.get('/api/exceptions/reviews')
def exception_reviews(start:date,end:date,group_id:int | None=None,user=Depends(require_permission('view_exceptions')),db:Session=Depends(db_session)):
    if end<start or (end-start).days>366:raise HTTPException(400,'Choose a valid range of 367 days or less')
    return [r for r in scope_rows(db,start,end,group_id) if r['provisional'] or r['shortage_conflict']]

@app.get('/api/exceptions')
def exceptions_api(service_date:date,user=Depends(require_permission('view_exceptions')),db:Session=Depends(db_session)):
    return sorted(scope_rows(db,service_date,service_date),key=lambda r:r['group_id'])

@app.get('/api/alerts/assignees')
def alert_assignees(user=Depends(require_permission('manage_alerts')),db:Session=Depends(db_session)):
    if user.role not in ('admin','manager','operator'):raise HTTPException(403,'Only administrators and operators can assign tasks')
    return [{'username':x.username} for x in db.scalars(select(User).where(User.enabled.is_(True)).order_by(User.username)).all()]

@app.get('/api/alerts')
def list_alerts(user=Depends(require_permission('view_safety')),db:Session=Depends(db_session)):
    return [{'id':x.id,'group_id':x.group_id,'title':x.title,'detail':x.detail,'severity':x.severity,'status':x.status,'owner':x.owner,'created_at':x.created_at.isoformat()} for x in db.scalars(select(Alert).order_by(Alert.created_at.desc()).limit(200)).all()]

@app.post('/api/alerts')
def create_alert(body:AlertPayload,user=Depends(require_permission('manage_alerts')),db:Session=Depends(db_session)):
    if user.role not in ('admin','manager','operator'):raise HTTPException(403,'Only administrators and operators can assign tasks')
    if body.group_id and not db.get(Group,body.group_id):raise HTTPException(404,'Unknown group')
    item=Alert(**body.model_dump());db.add(item);db.flush()
    if item.owner.strip():
        from .workflows import emit
        target=db.scalar(select(User).where(User.username==item.owner.strip().lower(),User.enabled.is_(True)))
        if target and 'view_safety' in effective_permissions(target) and target.id!=user.id:
            emit(db,target.id,'safety','Safety action assigned','A safety action requires your attention.',item.id)
    log(db,user,'ALERT_CREATED','alert',item.id,after=_snapshot(item,['group_id','title','severity','status','owner']));db.commit();return {'id':item.id}

@app.patch('/api/alerts/{alert_id}')
def update_alert(alert_id:int,body:AlertUpdate,user=Depends(require_permission('manage_alerts')),db:Session=Depends(db_session)):
    if user.role not in ('admin','manager','operator'):raise HTTPException(403,'Only administrators and operators can update tasks')
    item=db.get(Alert,alert_id)
    if not item:raise HTTPException(404,'Unknown alert')
    if not body.model_fields_set:raise HTTPException(422,'Provide at least one field to update')
    if 'status' in body.model_fields_set and body.status is None:raise HTTPException(422,'Status cannot be empty')
    if 'severity' in body.model_fields_set and body.severity is None:raise HTTPException(422,'Severity cannot be empty')
    if item.status=='Resolved' and user.role!='admin':
        raise HTTPException(403,'Only administrators can reopen or edit resolved tasks')
    before=_snapshot(item,['status','owner','severity'])
    if body.status is not None:item.status=body.status
    if 'owner' in body.model_fields_set:item.owner=(body.owner or '').strip()
    if body.severity is not None:item.severity=body.severity
    reopened=before['status']=='Resolved' and item.status!='Resolved'
    action='ALERT_REOPENED' if reopened else 'ALERT_UPDATED'
    if item.owner and item.owner!=before['owner']:
        from .workflows import emit
        target=db.scalar(select(User).where(User.username==item.owner.strip().lower(),User.enabled.is_(True)))
        if target and 'view_safety' in effective_permissions(target) and target.id!=user.id:
            emit(db,target.id,'safety','Safety action assigned','A safety action requires your attention.',item.id)
    log(db,user,action,'alert',item.id,f'{before["status"]} -> {item.status}',before=before,
        after=_snapshot(item,['status','owner','severity']));db.commit()
    return {'id':item.id,'status':item.status,'owner':item.owner,'severity':item.severity}

@app.get('/api/reports')
def report_list(user=Depends(require_permission('view_reports')),db:Session=Depends(db_session)):
    return [{'id':r.id,'filename':r.filename,'format':r.format,'start':r.start.isoformat(),'end':r.end.isoformat(),'group_id':r.group_id,'generated_at':r.generated_at.isoformat(),'invalidated':bool(r.invalidated_at)} for r in db.scalars(select(ReportArtifact).order_by(ReportArtifact.generated_at.desc(),ReportArtifact.id.desc()).limit(100)).all()]

@app.post('/api/reports/generate')
def generate_report(body:ReportRequest,user=Depends(require_permission('generate_reports')),db:Session=Depends(db_session)):
    if body.end<body.start or (body.end-body.start).days>366:raise HTTPException(400,'Invalid date range')
    data=dashboard(db,body.start,body.end,body.group_id)
    payload={'pdf':pdf_bytes,'html':html_bytes,'csv':csv_bytes}[body.format](data)
    filename=f'RailOps_Intelligence_{body.start}_{body.end}_{secrets.token_hex(4)}.{body.format}'
    (OUTPUT_DIR/filename).write_bytes(payload)
    rec=ReportArtifact(filename=filename,format=body.format,start=body.start,end=body.end,group_id=body.group_id,created_by=user.id)
    db.add(rec);db.flush();log(db,user,'REPORT_GENERATED','report',rec.id,filename);db.commit()
    return {'id':rec.id,'filename':filename,'url':f'/api/reports/{rec.id}/download'}

@app.get('/api/reports/{report_id}/download')
def download_report(report_id:int,user=Depends(require_permission('download_reports')),db:Session=Depends(db_session)):
    r=db.get(ReportArtifact,report_id)
    if not r:raise HTTPException(404,'Report not found')
    if r.invalidated_at:raise HTTPException(410,'Report was invalidated by a data deletion. Generate a new report.')
    log(db,user,'REPORT_DOWNLOADED','report',r.id,details=r.format);db.commit()
    path=OUTPUT_DIR/Path(r.filename).name
    media={'html':'text/html','pdf':'application/pdf','csv':'text/csv'}[r.format]
    safe_headers={'X-Content-Type-Options':'nosniff'}
    if r.format=='html':safe_headers['Content-Security-Policy']="default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; sandbox"
    if path.is_file():
        return FileResponse(path,media_type=media,filename=r.filename,headers=safe_headers)
    # Free cloud services can erase generated files on restart. Recreate
    # from PostgreSQL records rather than returning a broken report link.
    # This is a fresh report, not an immutable historical export snapshot.
    data=dashboard(db,r.start,r.end,r.group_id)
    content={'pdf':pdf_bytes,'html':html_bytes,'csv':csv_bytes}[r.format](data)
    safe_headers['X-Report-Reconstructed']='true'
    safe_headers['Content-Disposition']=f'attachment; filename="{r.filename}"'
    return Response(content=content,media_type=media,headers=safe_headers)

def audit_query(db,actor_id,action,kind,start,end):
    q=select(Audit)
    if actor_id is not None:q=q.where(Audit.user_id==actor_id)
    if action:q=q.where(Audit.action==action)
    if kind:q=q.where(Audit.object_type==kind)
    if start:q=q.where(Audit.at>=datetime.combine(start,datetime.min.time()))
    if end:q=q.where(Audit.at<datetime.combine(end+timedelta(days=1),datetime.min.time()))
    return q

def audit_dict(x):
    return {'id':x.id,'at':x.at.isoformat(),'user_id':x.user_id,
            'actor':x.actor_name or 'Legacy user/system',
            'actor_type':x.actor_type or 'user',
            'action':x.action,'object_type':x.object_type,'object_id':x.object_id,
            'details':x.details}

@app.get('/api/audit/actors')
def audit_actors(user=Depends(require_permission('view_audit')),db:Session=Depends(db_session)):
    """Account labels for the audit filter without granting user administration."""
    return [{'id':u.id,'username':u.username}
            for u in db.scalars(select(User).order_by(User.username)).all()]

@app.get('/api/audit/query')
def audit_api(actor_id:int | None=None,action:str | None=None,kind:str | None=None,
              start:date | None=None,end:date | None=None,limit:int=Query(100,ge=1,le=500),
              offset:int=Query(0,ge=0),user=Depends(require_permission('view_audit')),
              db:Session=Depends(db_session)):
    if start and end and end<start:raise HTTPException(422,'Invalid audit date range')
    q=audit_query(db,actor_id,action,kind,start,end)
    total=db.scalar(select(func.count()).select_from(q.subquery())) or 0
    events=db.scalars(q.order_by(Audit.id.desc()).offset(offset).limit(limit)).all()
    return {'total':total,'offset':offset,'limit':limit,'events':[audit_dict(x) for x in events]}

@app.get('/api/audit')
def audit_legacy(user=Depends(require_permission('view_audit')),db:Session=Depends(db_session)):
    # Backward-compatible response for existing integrations.
    return [audit_dict(x) for x in db.scalars(select(Audit).order_by(Audit.id.desc()).limit(200))]

@app.get('/api/audit/export')
def export_audit(actor_id:int | None=None,action:str | None=None,kind:str | None=None,
                 start:date | None=None,end:date | None=None,
                 user=Depends(require_permission('view_audit')),db:Session=Depends(db_session)):
    """Bounded CSV export. Audit content never includes message text, tokens or passwords."""
    if start and end and end<start:raise HTTPException(422,'Invalid audit date range')
    out=io.StringIO();writer=csv.writer(out)
    writer.writerow(['ID','Timestamp UTC','Actor','Actor type','Action','Object','Object ID','Details'])
    for x in db.scalars(audit_query(db,actor_id,action,kind,start,end).order_by(Audit.id.desc()).limit(10000)):
        def safe(value):
            value=str(value or '')
            return "'"+value if value and value[0] in '=+-@' else value
        writer.writerow([x.id,x.at.isoformat(),safe(x.actor_name or 'Legacy user/system'),x.actor_type,x.action,
                         x.object_type,x.object_id,safe(x.details)])
    log(db,user,'AUDIT_EXPORTED','audit',details='Export of up to 10000 filtered events')
    db.commit()
    return Response(content='\ufeff'+out.getvalue(),media_type='text/csv',
                    headers={'Content-Disposition':'attachment; filename="Operational_Intelligence_Audit.csv"',
                             'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

# --- Monitoring bridge: QR and Playwright stay on a separate, explicitly paired computer ---
class MonitorCommand(BaseModel):
    running: bool

class MonitorHeartbeat(BaseModel):
    status: Literal['idle','starting','awaiting_qr','connected','stopping','stopped','error']
    current_group: str = Field(default='',max_length=160)
    note: str = Field(default='',max_length=280)
    qr_png_b64: str | None = Field(default=None,max_length=450000)

class MonitorReport(BaseModel):
    group_name: str = Field(min_length=1,max_length=160)
    service_date: date
    event_at: datetime
    sender: str = Field(min_length=1,max_length=120)
    message: str = Field(min_length=1,max_length=10000)

def monitor_row(db):
    row=db.get(MonitorConnector,1)
    if not row:
        row=MonitorConnector(id=1);db.add(row);db.flush()
    return row

def monitor_event(db,kind,detail=''):
    db.add(MonitorEvent(kind=kind,detail=str(detail)[:280]))

def monitor_public(row):
    now=utcnow()
    online=bool(row.secret_hash and row.last_seen and (now-row.last_seen).total_seconds()<35)
    qr_valid=bool(online and row.status=='awaiting_qr' and row.qr_updated_at and
                  (now-row.qr_updated_at).total_seconds()<120 and row.qr_base64)
    return {'paired':bool(row.secret_hash),'label':row.label,'online':online,
        'desired_running':row.desired_running,'status':row.status if online else ('offline' if row.secret_hash else 'unpaired'),
        'current_group':row.current_group if online else '', 'note':row.note if online else '',
        'last_seen':row.last_seen.isoformat() if row.last_seen else None,
        'last_report_at':row.last_report_at.isoformat() if row.last_report_at else None,
        'reports_imported':row.reports_imported,'duplicates_seen':row.duplicates_seen,'qr_available':qr_valid}

@app.get('/api/monitor/status')
def monitor_status(user=Depends(require_permission('view_monitor')),db:Session=Depends(db_session)):
    return monitor_public(monitor_row(db))

@app.get('/api/monitor/diagnostics')
def monitor_diagnostics(start:date | None=None,end:date | None=None,
                        user=Depends(require_permission('view_monitor')),db:Session=Depends(db_session)):
    """Read-only operational diagnosis, with no raw message, token, or sender data."""
    row=monitor_row(db)
    if end is None:end=date.today()
    if start is None:start=end-timedelta(days=13)
    if start>end:raise HTTPException(422,'Start date after end date')
    reports=db.scalars(select(Attendance).where(Attendance.origin=='whatsapp_bridge').order_by(Attendance.service_date.desc(),Attendance.id.desc())).all()
    within=[r for r in reports if start<=r.service_date<=end]
    groups=read_groups(db,active_only=True)
    status=monitor_public(row)
    last_day=reports[0].service_date.isoformat() if reports else None
    first_day=reports[-1].service_date.isoformat() if reports else None
    reasons=[]
    if not groups:reasons.append('No active groups. Add a group with the exact WhatsApp chat title in Settings.')
    if not status['paired']:reasons.append('No collector is paired.')
    elif not status['online']:reasons.append('Collector is offline. Start the local launcher.')
    elif not status['desired_running']:reasons.append('Collector is online but monitoring is stopped. Click Start monitoring.')
    elif status['status']=='awaiting_qr':reasons.append('WhatsApp authentication is pending.')
    elif status['status']=='connected' and 'No configured group found' in (status['note'] or ''):
        reasons.append('WhatsApp browser is connected, but it could not open the configured group. Verify the exact title in Settings.')
    if reports and not within:
        reasons.append('Stored WhatsApp reports exist, but all are outside the selected dashboard date range.')
    if not reports:
        reasons.append('No WhatsApp reports are stored yet. Check the collector scan note above.')
    elif len(reports)>len(within):
        reasons.append(f'{len(reports)-len(within)} WhatsApp report(s) are outside the selected range.')
    return {'build':'railops-'+CURRENT_RELEASE.split('-')[0],'active_groups':len(groups),
            'monitoring_requested':status['desired_running'],'collector_online':status['online'],
            'collector_status':status['status'],'collector_note':status['note'],
            'imported_total':len(reports),'imported_in_range':len(within),
            'imported_outside_range':len(reports)-len(within),
            'first_imported_service_date':first_day,'last_imported_service_date':last_day,
            'requested_start':start.isoformat(),'requested_end':end.isoformat(),
            'recommendations':reasons[:6]}

@app.post('/api/monitor/pair')
def monitor_pair(user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    connector=monitor_row(db)
    # Pairing invalidates all previous worker keys. Show new credential exactly once.
    token=secrets.token_urlsafe(48)
    connector.secret_hash=sha(token)
    connector.desired_running=False
    connector.status='idle';connector.last_seen=None
    connector.qr_base64=None;connector.qr_updated_at=None
    connector.label='RailOps Intelligence collector'
    connector.note='Waiting for companion to connect'
    monitor_event(db,'PAIRED','New companion token issued; old tokens revoked')
    log(db,user,'MONITOR_PAIRED','monitor',1)
    db.commit()
    return {'token':token,'note':'Copy once, store only on the trusted collector computer. Previous pairing is revoked.'}

@app.post('/api/monitor/revoke')
def monitor_revoke(user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    connector=monitor_row(db)
    connector.secret_hash=None;connector.desired_running=False;connector.status='unpaired'
    connector.qr_base64=None;connector.qr_updated_at=None;connector.last_seen=None
    connector.note='Device pairing revoked'
    monitor_event(db,'REVOKED','Companion pairing revoked')
    log(db,user,'MONITOR_REVOKED','monitor',1)
    db.commit()
    return monitor_public(connector)

@app.post('/api/monitor/command')
def monitor_command(body:MonitorCommand,user=Depends(require_permission('control_monitor')),db:Session=Depends(db_session)):
    connector=monitor_row(db)
    if not connector.secret_hash:raise HTTPException(409,'Pair a trusted collector first')
    connector.desired_running=body.running
    connector.qr_base64=None;connector.qr_updated_at=None
    if body.running:connector.note='Waiting for companion to start monitoring'
    else:connector.note='Stop requested'
    monitor_event(db,'START_REQUESTED' if body.running else 'STOP_REQUESTED')
    log(db,user,'MONITOR_START' if body.running else 'MONITOR_STOP','monitor',1,after={'desired_running':body.running})
    db.commit()
    return monitor_public(connector)

@app.get('/api/monitor/qr')
def monitor_qr(user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    row=monitor_row(db)
    if not monitor_public(row)['qr_available']:raise HTTPException(404,'No active authentication QR')
    raw=base64.b64decode(row.qr_base64,validate=True)
    return Response(content=raw,media_type='image/png',headers={'Cache-Control':'no-store, private','X-Content-Type-Options':'nosniff'})

@app.get('/api/monitor/events')
def monitor_events(user=Depends(require_role('admin')),db:Session=Depends(db_session)):
    rows=db.scalars(select(MonitorEvent).order_by(MonitorEvent.id.desc()).limit(30)).all()
    return [{'at':r.occurred_at.isoformat(),'kind':r.kind,'detail':r.detail} for r in rows]

def require_bridge(request:Request,db:Session=Depends(db_session)):
    token=request.headers.get('Authorization','')
    if not token.startswith('Bearer '):raise HTTPException(401,'Bridge token required')
    key=token[7:]
    connector=monitor_row(db)
    if not connector.secret_hash or len(key)<35 or not hmac.compare_digest(connector.secret_hash,sha(key)):
        raise HTTPException(401,'Invalid connector token')
    return connector

@app.get('/api/bridge/commands')
def bridge_commands(bridge:MonitorConnector=Depends(require_bridge),db:Session=Depends(db_session)):
    # The UI controls desired_running; the companion polls this endpoint.
    active=[{'id':g.id,'name':g.name,'whatsapp_title':g.whatsapp_title or g.name} for g in read_groups(db,active_only=True)]
    bridge.last_seen=utcnow()
    db.commit()
    return {'running':bridge.desired_running,'groups':active,'poll_seconds':4}

@app.post('/api/bridge/heartbeat')
def bridge_heartbeat(body:MonitorHeartbeat,bridge:MonitorConnector=Depends(require_bridge),db:Session=Depends(db_session)):
    previous=bridge.status
    bridge.last_seen=utcnow()
    bridge.status=body.status
    bridge.current_group=body.current_group
    bridge.note=body.note
    if body.status=='connected' and previous!='connected':bridge.connected_at=utcnow()
    if body.status!='awaiting_qr' or not bridge.desired_running:
        bridge.qr_base64=None;bridge.qr_updated_at=None
    elif body.qr_png_b64:
        try:png=base64.b64decode(body.qr_png_b64,validate=True)
        except Exception:raise HTTPException(422,'Invalid QR PNG encoding')
        if len(png)>320000 or not png.startswith(b'\x89PNG\r\n\x1a\n'):
            raise HTTPException(422,'QR screenshot must be a PNG smaller than 320 KB')
        bridge.qr_base64=body.qr_png_b64
        bridge.qr_updated_at=utcnow()
    if previous!=body.status:
        monitor_event(db,body.status.upper(),body.note[:120])
        log(db,None,'MONITOR_STATUS_CHANGED','monitor',bridge.id,before={'status':previous},after={'status':body.status},actor_type='collector')
    db.commit()
    return {'ok':True,'running':bridge.desired_running}

@app.post('/api/bridge/attendance')
def bridge_attendance(body:MonitorReport,bridge:MonitorConnector=Depends(require_bridge),db:Session=Depends(db_session)):
    if not bridge.desired_running:raise HTTPException(409,'Monitoring has been stopped by an administrator')
    group=db.scalar(select(Group).where(Group.name==body.group_name))
    if not group or not group.active:raise HTTPException(422,'Source group is not active in Settings')
    parsed=extract_metrics(body.message)
    if all(v is None for v in parsed.values()):return {'ignored':True,'reason':'No recognised operational metrics'}
    payload=AttendancePayload(group_id=group.id,service_date=body.service_date,event_at=body.event_at,
                              sender=body.sender,message=body.message)
    record=save_attendance(db,payload,origin='whatsapp_bridge')
    bridge.last_seen=utcnow()
    if record:
        bridge.reports_imported+=1
        bridge.last_report_at=utcnow()
        from .models import PlatformIntegrationRun
        db.add(PlatformIntegrationRun(source='whatsapp_bridge',fingerprint=record.fingerprint,
            status='completed',added=1,summary='Validated attendance report imported'))
    else:bridge.duplicates_seen+=1
    db.commit()
    return {'imported':record is not None,'duplicate':record is None,'id':record.id if record else None}


UI_DIR=ROOT/'frontend'
class VersionSafeStaticFiles(StaticFiles):
    """Revalidate frontend assets on upgrade to prevent mixed HTML/JS versions.

    Browser caching of app.js from v0.5.2 can leave the v0.5.3 Certifications
    navigation button visually present but without a working page handler.
    """
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if path in ('app.js', 'styles.css', 'employee_ai.js', 'localization.js'):
            response.headers['Cache-Control'] = 'no-cache, must-revalidate'
        return response

app.mount('/static',VersionSafeStaticFiles(directory=str(UI_DIR)),name='static')
@app.get('/',response_class=HTMLResponse)
def index():
    response=FileResponse(UI_DIR/'index.html',media_type='text/html')
    response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'"
    return response


# Specialist edition: excluded business endpoints are not registered, even for administrators.
_DISABLED_PREFIXES = ("/api/workers", "/api/roster", "/api/ppe", "/api/certifications", "/api/employee-hub", "/api/ai", "/api/workflows", "/api/shift-replacements", "/api/experience/handovers", "/api/experience/me/avatar", "/api/platform/plans", "/api/platform/subscription", "/api/platform/organisations")
app.router.routes[:] = [r for r in app.router.routes if not any(getattr(r,"path", "")==prefix or getattr(r,"path", "").startswith(prefix+"/") for prefix in _DISABLED_PREFIXES)]
# Restrict web permission catalogue to the specialist edition after all route dependency declarations.
from . import permissions as _perms
_RAIL_CAPS = frozenset({"view_dashboard","view_exceptions","edit_exceptions","confirm_attendance","enter_attendance","import_attendance","view_safety","manage_alerts","view_reports","generate_reports","download_reports","view_monitor","control_monitor","view_settings","manage_groups","manage_plans","view_audit"})
for _key in list(_perms.PERMISSION_LABELS):
    if _key not in _RAIL_CAPS: del _perms.PERMISSION_LABELS[_key]
_perms.ALL_PERMISSIONS = _RAIL_CAPS
for _role in _perms.ROLE_DEFAULTS: _perms.ROLE_DEFAULTS[_role] = _perms.ROLE_DEFAULTS[_role] & _RAIL_CAPS
for _key in list(_perms.DEPENDENCIES):
    if _key not in _RAIL_CAPS or _perms.DEPENDENCIES[_key] not in _RAIL_CAPS: del _perms.DEPENDENCIES[_key]
