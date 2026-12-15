"""v0.6.0: operable single-organisation administration APIs.

No auto-payments or cross-tenant access. Never treat manual entitlements as paid.
"""
from datetime import timedelta
from .release_info import CURRENT_RELEASE
import hashlib, json, os, secrets, re, sqlite3
from time import perf_counter
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session
from .database import db_session, engine, DATA_DIR
from .models import (Audit, User, LoginSession, MonitorConnector, Attendance,
    Worker, PlatformOrganisation, AccessRole, UserRoleAssignment,
    AccountInvitation, PlatformSubscriptionPlan, PlatformSubscription,
    PlatformIntegrationRun, PlatformRelease, utcnow)
from .security import require_role, current_user, sha, create_user, revoke_user_sessions
from .permissions import (validate_permissions, ADMIN_ONLY_CAPABILITIES,
                          PERMISSION_LABELS)

router = APIRouter(prefix='/api/platform', tags=['Administration'])

def _admin(user=Depends(require_role('admin'))):
    return user

def _audit(db, actor, action, kind, ident=None, summary=''):
    db.add(Audit(user_id=actor.id,actor_name=actor.username,actor_type='user',
                 action=action,object_type=kind,object_id=ident,details=summary[:300]))

def _valid_role_permissions(values):
    perms = validate_permissions(values)
    if set(perms) & ADMIN_ONLY_CAPABILITIES:
        raise HTTPException(422, 'Administrator-only capabilities cannot be delegated')
    return perms

class RoleInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=3, max_length=90)
    permissions: list[str]

@router.get('/roles')
def roles(user=Depends(_admin), db:Session=Depends(db_session)):
    result=[]
    for role in db.scalars(select(AccessRole).order_by(AccessRole.name)).all():
        result.append({'id':role.id,'name':role.name,'permissions':json.loads(role.permissions_json),
            'assigned_users':db.scalar(select(func.count()).select_from(UserRoleAssignment)
                                       .where(UserRoleAssignment.role_id==role.id))})
    return result

@router.post('/roles')
def create_role(body:RoleInput, user=Depends(_admin), db:Session=Depends(db_session)):
    name=body.name.strip()
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9 _-]{2,89}',name):
        raise HTTPException(422,'Role name must start with a letter and contain letters, digits, spaces, - or _')
    perm=_valid_role_permissions(body.permissions)
    if db.scalar(select(AccessRole.id).where(func.lower(AccessRole.name)==name.lower())):
        raise HTTPException(409,'Role already exists')
    role=AccessRole(name=name,permissions_json=json.dumps(perm))
    db.add(role);db.flush();_audit(db,user,'CUSTOM_ROLE_CREATED','role',role.id,name);db.commit()
    return {'id':role.id,'name':role.name,'permissions':perm}

@router.put('/roles/{role_id}')
def update_role(role_id:int,body:RoleInput,user=Depends(_admin),db:Session=Depends(db_session)):
    role=db.get(AccessRole,role_id)
    if not role:raise HTTPException(404,'Unknown role')
    perm=_valid_role_permissions(body.permissions)
    name=body.name.strip()
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9 _-]{2,89}',name):
        raise HTTPException(422,'Invalid role name')
    if db.scalar(select(AccessRole.id).where(func.lower(AccessRole.name)==name.lower(),AccessRole.id!=role_id)):
        raise HTTPException(409,'Role name already exists')
    role.name=name;role.permissions_json=json.dumps(perm)
    assignments=db.scalars(select(UserRoleAssignment).where(UserRoleAssignment.role_id==role_id)).all()
    for assigned in assignments:
        account=db.get(User,assigned.user_id)
        if account and account.role!='admin':
            account.permissions_json=json.dumps(perm)
            revoke_user_sessions(db,account.id)
    _audit(db,user,'CUSTOM_ROLE_UPDATED','role',role.id,f'{name}; assigned={len(assignments)}')
    db.commit()
    return {'id':role.id,'name':name,'permissions':perm,'affected_users':len(assignments)}

@router.delete('/roles/{role_id}')
def delete_role(role_id:int,user=Depends(_admin),db:Session=Depends(db_session)):
    role=db.get(AccessRole,role_id)
    if not role:raise HTTPException(404,'Unknown role')
    if db.scalar(select(UserRoleAssignment.id).where(UserRoleAssignment.role_id==role_id)):
        raise HTTPException(409,'Unassign this role from all users before deletion')
    name=role.name;db.delete(role)
    _audit(db,user,'CUSTOM_ROLE_DELETED','role',role_id,name);db.commit()
    return {'deleted':True}

class AssignRole(BaseModel):
    role_id: int | None

@router.put('/users/{user_id}/custom-role')
def assign_custom_role(user_id:int, body:AssignRole, user=Depends(_admin),db:Session=Depends(db_session)):
    account=db.get(User,user_id)
    if not account:raise HTTPException(404,'User not found')
    if account.role=='admin':raise HTTPException(403,'Custom roles cannot replace administrator access')
    if account.id==user.id:raise HTTPException(403,'Cannot update own access')
    assignment=db.scalar(select(UserRoleAssignment).where(UserRoleAssignment.user_id==user_id))
    if body.role_id is None:
        if assignment:db.delete(assignment)
        account.permissions_json=None
        role_name=None
    else:
        role=db.get(AccessRole,body.role_id)
        if not role:raise HTTPException(404,'Unknown role')
        if assignment:assignment.role_id=role.id
        else:db.add(UserRoleAssignment(user_id=user_id,role_id=role.id))
        account.permissions_json=role.permissions_json
        role_name=role.name
    revoke_user_sessions(db,user_id)
    _audit(db,user,'CUSTOM_ROLE_ASSIGNED','user',user_id,f'role={role_name or "defaults"}')
    db.commit()
    return {'user_id':user_id,'custom_role':role_name,'sessions_revoked':True}

@router.get('/user-roles')
def user_roles(user=Depends(_admin),db:Session=Depends(db_session)):
    return [{'user_id':a.user_id,'role_id':a.role_id}
            for a in db.scalars(select(UserRoleAssignment)).all()]

@router.get('/sessions')
def sessions(user=Depends(_admin),db:Session=Depends(db_session)):
    rows=db.execute(select(LoginSession,User.username).join(User,LoginSession.user_id==User.id)
                    .where(LoginSession.expires_at>utcnow()).order_by(LoginSession.expires_at)).all()
    return [{'id':s.id,'user_id':s.user_id,'username':username,'expires_at':s.expires_at.isoformat()} for s,username in rows]

@router.delete('/sessions/{session_id}')
def revoke_session(session_id:int,user=Depends(_admin),db:Session=Depends(db_session)):
    session=db.get(LoginSession,session_id)
    if not session:raise HTTPException(404,'Session not found')
    owner=session.user_id
    if owner==user.id:raise HTTPException(409,'Use Sign out to end your own session')
    db.delete(session);_audit(db,user,'SESSION_REVOKED','user',owner);db.commit()
    return {'revoked':True}

class InvitationInput(BaseModel):
    username: str = Field(min_length=3,max_length=80)
    role_id: int | None = None

@router.post('/invitations')
def invite(body:InvitationInput,user=Depends(_admin),db:Session=Depends(db_session)):
    name=body.username.strip().lower()
    if not re.fullmatch('[a-z0-9_-]{3,80}',name):raise HTTPException(422,'Invalid username')
    if db.scalar(select(User.id).where(User.username==name)):
        raise HTTPException(409,'User already exists')
    if body.role_id is not None and not db.get(AccessRole,body.role_id):
        raise HTTPException(404,'Unknown custom role')
    # Invalidate outstanding unaccepted invitations for the same username.
    for old in db.scalars(select(AccountInvitation).where(AccountInvitation.username==name,AccountInvitation.accepted_at.is_(None))).all():
        db.delete(old)
    token=secrets.token_urlsafe(40)
    invitation=AccountInvitation(token_hash=sha(token),username=name,role_id=body.role_id,
        expires_at=utcnow()+timedelta(hours=24),created_by=user.id)
    db.add(invitation);db.flush();_audit(db,user,'INVITATION_CREATED','user',None,name);db.commit()
    return {'invite_token':token,'username':name,'expires_in_hours':24,
            'note':'Token appears once only. Share via a trusted channel.'}

class AcceptInvitation(BaseModel):
    token:str=Field(min_length=32,max_length=256)
    password:str=Field(min_length=12,max_length=256)

@router.post('/invitations/accept')
def accept_invitation(body:AcceptInvitation,db:Session=Depends(db_session)):
    invitation=db.scalar(select(AccountInvitation).where(AccountInvitation.token_hash==sha(body.token),
        AccountInvitation.accepted_at.is_(None),AccountInvitation.expires_at>utcnow()))
    if not invitation:raise HTTPException(400,'Invitation invalid or expired')
    try:
        account, recovery=create_user(db,invitation.username,body.password,'operator')
    except ValueError as exc:
        raise HTTPException(400,str(exc))
    if invitation.role_id is not None:
        role=db.get(AccessRole,invitation.role_id)
        if not role:raise HTTPException(409,'Invited role no longer exists')
        account.permissions_json=role.permissions_json
        db.add(UserRoleAssignment(user_id=account.id,role_id=role.id))
    invitation.accepted_at=utcnow()
    db.commit()
    return {'created':True,'username':account.username,'recovery_code':recovery}

@router.get('/organisation')
def organisation(user=Depends(_admin),db:Session=Depends(db_session)):
    org=db.get(PlatformOrganisation,1)
    return {'id':org.id,'name':org.name,'slug':org.slug,'multi_tenant_enabled':False,
            'message':'Single-organisation mode: new customer tenants are intentionally blocked until isolation testing is complete.'}

class OrganisationUpdate(BaseModel):
    name:str=Field(min_length=2,max_length=160)

@router.patch('/organisation')
def update_org(body:OrganisationUpdate,user=Depends(_admin),db:Session=Depends(db_session)):
    org=db.get(PlatformOrganisation,1)
    org.name=body.name.strip();_audit(db,user,'ORGANISATION_UPDATED','organisation',1,org.name)
    db.commit();return {'id':org.id,'name':org.name}

@router.post('/organisations')
def block_new_tenant(user=Depends(_admin)):
    raise HTTPException(409,'Multi-company provisioning is disabled until tenant data and file isolation are verified.')

@router.get('/plans')
def subscription_plans(user=Depends(_admin),db:Session=Depends(db_session)):
    return [{'code':p.code,'name':p.label,'max_employees':p.max_employees,
        'monthly_gbp_pence':p.monthly_gbp_pence} for p in db.scalars(select(PlatformSubscriptionPlan)).all()]

@router.get('/subscription')
def subscription(user=Depends(_admin),db:Session=Depends(db_session)):
    s=db.scalar(select(PlatformSubscription).where(PlatformSubscription.organisation_id==1))
    p=db.get(PlatformSubscriptionPlan,s.plan_code)
    count=db.scalar(select(func.count()).select_from(Worker).where(Worker.active==True)) or 0
    return {'plan_code':s.plan_code,'plan_label':p.label,'status':s.status,
        'payment_provider':s.payment_provider,'payment_processor_connected':False,
        'max_employees':p.max_employees,'active_employees':count,
        'over_limit':p.max_employees is not None and count>p.max_employees,
        'updated_at':s.updated_at.isoformat(),'warning':'Plans are administrative previews only. No payment collection or plan enforcement is active.'}

class PlanChange(BaseModel):
    plan_code:str

@router.patch('/subscription')
def set_subscription_plan(body:PlanChange,user=Depends(_admin),db:Session=Depends(db_session)):
    p=db.get(PlatformSubscriptionPlan,body.plan_code)
    if not p:raise HTTPException(422,'Unknown subscription plan')
    s=db.scalar(select(PlatformSubscription).where(PlatformSubscription.organisation_id==1))
    previous=s.plan_code
    s.plan_code=p.code;s.status='manual_preview';s.updated_at=utcnow()
    _audit(db,user,'SUBSCRIPTION_PLAN_PREVIEW_CHANGED','subscription',s.id,f'{previous} -> {p.code}; no payment')
    db.commit();return {'plan_code':s.plan_code,'status':s.status,'payment_processor_connected':False}

@router.get('/integrations')
def integration_status(user=Depends(_admin),db:Session=Depends(db_session)):
    m=db.scalar(select(MonitorConnector).order_by(MonitorConnector.id))
    by_source=db.execute(select(PlatformIntegrationRun.source,
        func.count(PlatformIntegrationRun.id),func.max(PlatformIntegrationRun.at))
        .group_by(PlatformIntegrationRun.source)).all()
    status={k:{'jobs':count,'last_run_at':stamp.isoformat() if stamp else None} for k,count,stamp in by_source}
    return {'connectors':[
      {'source':'whatsapp_bridge','label':'WhatsApp collector','status':m.status if m else 'unpaired',
       'last_seen':m.last_seen.isoformat() if m and m.last_seen else None,
       'reports_imported':m.reports_imported if m else 0,
       'duplicates':m.duplicates_seen if m else 0,**status.get('whatsapp_bridge',{})},
      {'source':'csv','label':'CSV attendance imports','status':'available',**status.get('csv',{})}],
      'retry_supported':False,'note':'Historical error payloads are not replayable; rerun approved source imports after correcting errors.'}

@router.get('/integrations/runs')
def runs(limit:int=50,user=Depends(_admin),db:Session=Depends(db_session)):
    limit=max(1,min(limit,100))
    return [{'id':r.id,'source':r.source,'status':r.status,'added':r.added,
        'duplicates':r.duplicates,'invalid':r.invalid,'summary':r.summary,
        'at':r.at.isoformat()} for r in db.scalars(select(PlatformIntegrationRun)
        .order_by(PlatformIntegrationRun.id.desc()).limit(limit)).all()]

@router.get('/diagnostics')
def diagnostics(user=Depends(_admin),db:Session=Depends(db_session)):
    started=perf_counter()
    db.execute(text('SELECT 1'))
    latency_ms=round((perf_counter()-started)*1000, 2)
    mode='postgresql' if engine.dialect.name=='postgresql' else 'sqlite'
    report={'api':'online','database':'connected','database_type':mode,'database_latency_ms':latency_ms,
        'storage':'local_filesystem','multi_tenant_enabled':False,
        'payments':'not_configured','backup':'not_verified',
        'deployment_environment':os.environ.get('APP_ENV','development'),
        'release':CURRENT_RELEASE,
        'warnings':['Multi-company access is disabled until complete isolation and audit tests pass.',
                    
                    'Local uploaded documents and reports require secure durable hosting and verified backups.']}
    if engine.dialect.name=='sqlite':
        out=DATA_DIR/'backups'
        if out.is_dir() and any(out.glob('web_pilot_backup_*.db')):
            report['backup']='local_snapshot_present_restore_not_tested'
        report['warnings'].append('SQLite is for local testing; production requires persistent PostgreSQL.')
    return report

@router.get('/releases')
def releases(user=Depends(_admin),db:Session=Depends(db_session)):
    return [{'version':r.version,'description':r.description,'at':r.recorded_at.isoformat()}
            for r in db.scalars(select(PlatformRelease).order_by(PlatformRelease.id.desc())).all()]

@router.post('/backups/local')
def backup_sqlite(user=Depends(_admin),db:Session=Depends(db_session)):
    if engine.dialect.name!='sqlite' or os.environ.get('APP_ENV')=='production':
        raise HTTPException(409,'Local backup applies to development SQLite only. Configure managed cloud backups for production.')
    db_path=engine.url.database
    if not db_path or db_path==':memory:':raise HTTPException(409,'A file-backed database is required')
    outdir=DATA_DIR/'backups';outdir.mkdir(mode=0o700,parents=True,exist_ok=True)
    name='web_pilot_backup_'+utcnow().strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(4)+'.db'
    path=outdir/name
    # SQLite backup API yields a consistent snapshot without replacing source.
    with sqlite3.connect(db_path) as source, sqlite3.connect(str(path)) as dest:
        source.backup(dest)
        if dest.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            path.unlink(missing_ok=True);raise HTTPException(500,'Backup integrity validation failed')
    try:os.chmod(path,0o600)
    except OSError:pass
    _audit(db,user,'LOCAL_BACKUP_CREATED','system',None,name);db.commit()
    return {'created':True,'filename':name,'integrity':'ok',
            'warning':'Local backup only. Copy to secure separate storage and test restore before using with customers.'}
