"""Local pilot authentication: Argon2 hashes, stored hash of sessions, CSRF and roles."""
from datetime import datetime, timedelta
import hashlib, secrets, os
from argon2 import PasswordHasher, exceptions as argon_error
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from .database import db_session
from .models import User, LoginSession, Audit, utcnow

hasher=PasswordHasher(time_cost=2,memory_cost=19456,parallelism=2)
SESSION_HOURS=8
COOKIE='railops_session'
CSRF_COOKIE='railops_csrf'

def sha(value): return hashlib.sha256(value.encode()).hexdigest()
def strong(password):
    if len(password)<12 or len(password)>256: raise ValueError('Use a password of 12-256 characters')

def create_user(db,username,password,role='operator'):
    username=username.strip().lower()
    if len(username)<3 or len(username)>80 or not username.replace('_','').replace('-','').isalnum():
        raise ValueError('Username must be 3-80 letters, digits, - or _')
    if role not in ('admin','manager','operator','viewer'):raise ValueError('Unknown role')
    strong(password)
    if db.scalar(select(User).where(User.username==username)):
        raise ValueError('Username already exists')
    code=secrets.token_urlsafe(24)
    user=User(username=username,password_hash=hasher.hash(password),recovery_hash=sha(code),role=role)
    db.add(user);db.flush()
    return user,code

def check_login(db,username,password):
    user=db.scalar(select(User).where(User.username==str(username).strip().lower()))
    if not user or not user.enabled:
        # Unknown identities are not persisted to avoid unlimited unauthenticated log storage.
        if user:
            db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='unauthenticated',
                         action='LOGIN_DENIED_DISABLED',object_type='user',object_id=user.id))
            db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='unauthenticated',
                     action='LOGIN_FAILED',object_type='user',object_id=user.id))
        db.commit()
        raise HTTPException(401,'Invalid username or password')
    if user.locked_until and user.locked_until>utcnow():
        db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='unauthenticated',
                     action='LOGIN_DENIED_LOCKED',object_type='user',object_id=user.id))
        db.commit()
        raise HTTPException(429,'Account temporarily locked')
    try:ok=hasher.verify(user.password_hash,password)
    except (argon_error.VerifyMismatchError,argon_error.InvalidHashError,argon_error.VerificationError):ok=False
    if not ok:
        user.failed_logins=(user.failed_logins or 0)+1
        if user.failed_logins>=5:
            user.locked_until=utcnow()+timedelta(minutes=15)
            user.failed_logins=0
        db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='unauthenticated',
                     action='LOGIN_FAILED',object_type='user',object_id=user.id))
        db.commit()
        raise HTTPException(401,'Invalid username or password')
    user.failed_logins=0;user.locked_until=None
    db.commit()
    return user

def new_session(db,user):
    token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32)
    db.add(LoginSession(token_hash=sha(token),csrf_hash=sha(csrf),user_id=user.id,expires_at=utcnow()+timedelta(hours=SESSION_HOURS)))
    db.commit()
    return token,csrf

def current_user(request:Request,db:Session=Depends(db_session)):
    token=request.cookies.get(COOKIE)
    if not token:raise HTTPException(401,'Please sign in')
    pair=db.execute(select(LoginSession,User).outerjoin(User,User.id==LoginSession.user_id).where(LoginSession.token_hash==sha(token),LoginSession.expires_at>utcnow())).first()
    if not pair:raise HTTPException(401,'Session expired')
    session,user=pair
    if not user or not user.enabled:raise HTTPException(403,'Account disabled')
    if request.method in ('POST','PUT','PATCH','DELETE'):
        csrf=request.headers.get('X-CSRF-Token','')
        if not csrf or sha(csrf)!=session.csrf_hash:
            raise HTTPException(403,'CSRF protection: refresh page and retry')
    return user

def require_role(*roles):
    def guard(user:User=Depends(current_user)):
        if user.role not in roles:raise HTTPException(403,'Insufficient permission')
        return user
    return guard

def revoke_user_sessions(db, user_id):
    """Invalidate existing sessions immediately after an admin permission change."""
    for session in db.scalars(select(LoginSession).where(LoginSession.user_id == user_id)).all():
        db.delete(session)


def admin_reset_credentials(db, user):
    """Rotate a temporary password and recovery code; return them only once."""
    temporary_password = secrets.token_urlsafe(24)
    recovery_code = secrets.token_urlsafe(24)
    strong(temporary_password)
    user.password_hash = hasher.hash(temporary_password)
    user.recovery_hash = sha(recovery_code)
    user.failed_logins = 0
    user.locked_until = None
    revoke_user_sessions(db, user.id)
    return temporary_password, recovery_code


def change_password_with_recovery(db,username,code,new_password):
    strong(new_password)
    user=db.scalar(select(User).where(User.username==username.strip().lower()))
    if not user or not user.recovery_hash or not secrets.compare_digest(user.recovery_hash,sha(code)):
        raise HTTPException(400,'Invalid recovery details')
    new_code=secrets.token_urlsafe(24)
    user.password_hash=hasher.hash(new_password)
    user.recovery_hash=sha(new_code)
    user.failed_logins=0;user.locked_until=None
    for sess in db.scalars(select(LoginSession).where(LoginSession.user_id==user.id)).all():db.delete(sess)
    db.commit()
    return new_code
