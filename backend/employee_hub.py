"""v0.5.4 Employee Hub - private profiles and camera/document evidence.

Private HR access is separately permission-gated; not exposed to roster or AI data paths. Local
pilot storage is private but must be protected by operating-system permissions;
production requires encrypted storage, HTTPS and organisational policies.
"""
from datetime import date
from pathlib import Path
import hashlib, io, os, secrets

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from PIL import Image, ImageOps, UnidentifiedImageError

from .database import DATA_DIR, db_session
from .models import Worker, EmployeeProfile, EmployeeDocument, Group, Audit, utcnow
from .permissions import require_permission, require_any_permission, effective_permissions

router = APIRouter(prefix='/api/employee-hub', tags=['Employee Hub'])
VAULT = Path(os.environ.get('OI_EMPLOYEE_FILE_DIR', str(DATA_DIR / 'employee_files')))
MAX_IMAGE = 5 * 1024 * 1024
MAX_DOCUMENT = 10 * 1024 * 1024
KINDS = {'photo', 'document'}
CATEGORIES = {'onboarding', 'induction', 'policy', 'training', 'other'}

class EmployeeCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    worker_ref: str = Field(min_length=1,max_length=40)
    display_name: str = Field(min_length=2,max_length=120)
    trade: str = Field(default='',max_length=100)
    group_id: int | None = None
    email: str = Field(default='',max_length=254)
    phone: str = Field(default='',max_length=40)
    job_title: str = Field(default='',max_length=120)
    employer: str = Field(default='',max_length=140)
    employment_type: str = Field(default='unspecified',max_length=24)
    start_date: date | None = None
    address_line1: str = Field(default='',max_length=160)
    address_line2: str = Field(default='',max_length=160)
    city: str = Field(default='',max_length=100)
    county: str = Field(default='',max_length=100)
    postcode: str = Field(default='',max_length=24)
    country: str = Field(default='United Kingdom',max_length=80)

class EmployeeUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    display_name: str | None = Field(default=None,min_length=2,max_length=120)
    worker_ref: str | None = Field(default=None,min_length=1,max_length=40)
    trade: str | None = Field(default=None,max_length=100)
    group_id: int | None = None
    active: bool | None = None
    email: str | None = Field(default=None,max_length=254)
    phone: str | None = Field(default=None,max_length=40)
    job_title: str | None = Field(default=None,max_length=120)
    employer: str | None = Field(default=None,max_length=140)
    employment_type: str | None = Field(default=None,max_length=24)
    start_date: date | None = None
    address_line1: str | None = Field(default=None,max_length=160)
    address_line2: str | None = Field(default=None,max_length=160)
    city: str | None = Field(default=None,max_length=100)
    county: str | None = Field(default=None,max_length=100)
    postcode: str | None = Field(default=None,max_length=24)
    country: str | None = Field(default=None,max_length=80)

PROFILE_FIELDS = ('email','phone','job_title','employer','employment_type','start_date',
                  'address_line1','address_line2','city','county','postcode','country')
WORKER_FIELDS = ('display_name','worker_ref','trade','group_id','active')


def _audit(db, user, action, worker_id, detail=''):
    # Do not store addresses, contacts, filenames or photos in audit history.
    db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='user',
                 action=action,object_type='employee',object_id=worker_id,details=detail[:160]))


def _check_group(db, group_id):
    if group_id is not None:
        row = db.get(Group,group_id)
        if row is None or not row.active:
            raise HTTPException(422,'Select an active group')


def _worker(db, id):
    row=db.get(Worker,id)
    if row is None:
        raise HTTPException(404,'Worker not found')
    return row


def _profile(db, id):
    return db.scalar(select(EmployeeProfile).where(EmployeeProfile.worker_id==id))


def _photo(db,worker_id):
    return db.scalar(select(EmployeeDocument).where(EmployeeDocument.worker_id==worker_id,
        EmployeeDocument.kind=='photo',EmployeeDocument.archived_at.is_(None))
        .order_by(EmployeeDocument.id.desc()).limit(1))


def _row(db,worker,profile=None,photo=None,*,preloaded=False):
    p=profile if preloaded or profile is not None else _profile(db,worker.id)
    photo=photo if preloaded else _photo(db,worker.id)
    base={'worker_id':worker.id,'worker_ref':worker.worker_ref,'display_name':worker.display_name,
          'trade':worker.trade,'group_id':worker.group_id,'active':worker.active,
          'has_photo':bool(photo),'photo_id':photo.id if photo else None,'has_profile':p is not None}
    for key in PROFILE_FIELDS:
        v=getattr(p,key,None) if p else None
        base[key]=v.isoformat() if isinstance(v,date) else (v if v is not None else ('' if key!='start_date' else None))
    return base


def _scoped_row(db,worker,user,profile=None,photo=None,*,preloaded=False):
    full=_row(db,worker,profile,photo,preloaded=preloaded)
    perms=effective_permissions(user)
    if 'view_employee_hub' not in perms:
        # Exclude contact data, address, employment classification and start date.
        # This is a basic work directory, NOT the private Employee Hub profile.
        return {key:full[key] for key in ('worker_id','worker_ref','display_name',
            'trade','group_id','active','job_title','employer','has_profile')}
    if 'download_employee_documents' not in perms:
        full['photo_id']=None
    return full


def _clean(body):
    return {k:v.strip() if isinstance(v,str) else v for k,v in body.items()}

@router.get('/profiles')
def list_profiles(user=Depends(require_any_permission('view_employee_hub_basic','view_employee_hub')), db:Session=Depends(db_session)):
    workers=db.scalars(select(Worker).order_by(Worker.display_name)).all()
    if 'view_employee_hub' in effective_permissions(user):
        _audit(db,user,'HR_DIRECTORY_VIEWED',0);db.commit()
    profiles={r.worker_id:r for r in db.scalars(select(EmployeeProfile)).all()}
    photos={}
    for photo in db.scalars(select(EmployeeDocument).where(EmployeeDocument.kind=='photo',EmployeeDocument.archived_at.is_(None)).order_by(EmployeeDocument.id)).all():
        photos[photo.worker_id]=photo
    return [_scoped_row(db,w,user,profiles.get(w.id),photos.get(w.id),preloaded=True) for w in workers]

@router.get('/profiles/{worker_id}')
def get_profile(worker_id:int,user=Depends(require_any_permission('view_employee_hub_basic','view_employee_hub')),db:Session=Depends(db_session)):
    worker=_worker(db,worker_id)
    if 'view_employee_hub' in effective_permissions(user):
        _audit(db,user,'HR_PROFILE_VIEWED',worker_id);db.commit()
    return _scoped_row(db,worker,user)

@router.post('/profiles')
def add_profile(body:EmployeeCreate,user=Depends(require_permission('manage_employee_hub')),db:Session=Depends(db_session)):
    d=_clean(body.model_dump())
    _check_group(db,d['group_id'])
    d['worker_ref']=d['worker_ref'].upper()
    if not d['worker_ref'] or not d['display_name']:
        raise HTTPException(422,'Worker reference and name required')
    if d['employment_type'] not in {'unspecified','employee','contractor','agency','temporary','other'}:
        raise HTTPException(422,'Invalid employment type')
    worker=Worker(**{k:d[k] for k in ('worker_ref','display_name','trade','group_id')})
    db.add(worker)
    try:
        db.flush()
        profile=EmployeeProfile(worker_id=worker.id,**{k:d[k] for k in PROFILE_FIELDS})
        db.add(profile);db.flush()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Worker reference already exists')
    _audit(db,user,'EMPLOYEE_CREATED',worker.id)
    db.commit()
    return _scoped_row(db,worker,user,profile)

@router.patch('/profiles/{worker_id}')
def edit_profile(worker_id:int,body:EmployeeUpdate,user=Depends(require_permission('manage_employee_hub')),db:Session=Depends(db_session)):
    worker=_worker(db,worker_id)
    d=_clean(body.model_dump(exclude_unset=True))
    if 'group_id' in d:_check_group(db,d['group_id'])
    if 'active' in d and d['active'] is None:
        raise HTTPException(422,'Active status must be true or false')
    if 'employment_type' in d and d['employment_type'] not in {'unspecified','employee','contractor','agency','temporary','other'}:
        raise HTTPException(422,'Invalid employment type')
    for k,v in d.items():
        if k in ('worker_ref','display_name') and not v:
            raise HTTPException(422,'Worker reference/name cannot be empty')
        if k!='group_id' and k!='start_date' and k!='active' and v is None:
            raise HTTPException(422,'Text field cannot be null')
    profile=_profile(db,worker_id)
    if profile is None:
        profile=EmployeeProfile(worker_id=worker.id)
        db.add(profile)
    for k,v in d.items():
        if k in WORKER_FIELDS:
            setattr(worker,k,v.upper() if k=='worker_ref' and v else v)
        elif k in PROFILE_FIELDS:
            setattr(profile,k,v)
    profile.updated_at=utcnow()
    try: db.flush()
    except IntegrityError: db.rollback();raise HTTPException(409,'Worker reference already exists')
    _audit(db,user,'EMPLOYEE_UPDATED',worker_id,'fields='+','.join(sorted(d)))
    db.commit()
    return _scoped_row(db,worker,user,profile)


def _file_row(row):
    return {'id':row.id,'worker_id':row.worker_id,'kind':row.kind,'category':row.category,
            'original_name':row.original_name,'mime_type':row.mime_type,
            'size_bytes':row.size_bytes,'created_at':row.created_at.isoformat()}

@router.get('/profiles/{worker_id}/files')
def files(worker_id:int,user=Depends(require_permission('download_employee_documents')),db:Session=Depends(db_session)):
    _worker(db,worker_id)
    return [_file_row(r) for r in db.scalars(select(EmployeeDocument).where(
        EmployeeDocument.worker_id==worker_id,EmployeeDocument.archived_at.is_(None))
        .order_by(EmployeeDocument.created_at.desc(),EmployeeDocument.id.desc())).all()]


def _validate_photo(raw):
    try:
        with Image.open(io.BytesIO(raw)) as image:
            if image.format not in ('JPEG','PNG','WEBP') or image.width*image.height > 18_000_000:
                raise HTTPException(415,'Use a JPG, PNG or WebP image under 18 megapixels')
            result=ImageOps.exif_transpose(image).convert('RGB')
            output=io.BytesIO()
            result.save(output,format='JPEG',quality=88,optimize=True)
            return output.getvalue(),'image/jpeg','.jpg'
    except (UnidentifiedImageError,Image.DecompressionBombError,OSError,ValueError):
        raise HTTPException(415,'Invalid image file')


def _detect_document(raw):
    if raw.startswith(b'%PDF-'): return 'application/pdf','.pdf'
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):return 'image/png','.png'
    if raw.startswith(b'\xff\xd8\xff'):return 'image/jpeg','.jpg'
    raise HTTPException(415,'Documents must be PDF, PNG or JPEG')

@router.post('/profiles/{worker_id}/files')
async def upload_file(worker_id:int, kind:str=Form(...), category:str=Form('other'),
                      file:UploadFile=File(...), user=Depends(require_permission('manage_employee_documents')),
                      db:Session=Depends(db_session)):
    _worker(db,worker_id)
    if kind not in KINDS or category not in CATEGORIES:
        raise HTTPException(422,'Invalid document type or category')
    max_bytes=MAX_IMAGE if kind=='photo' else MAX_DOCUMENT
    raw=await file.read(max_bytes+1)
    await file.close()
    if not raw or len(raw)>max_bytes:
        raise HTTPException(413,'File is empty or exceeds the upload limit')
    if kind=='photo':
        raw,mime,ext=_validate_photo(raw)
        category='other'
    else:
        mime,ext=_detect_document(raw)
        # Decode/normalise scanned documents to strip EXIF/GPS data from images.
        if ext in ('.jpg','.png'):
            raw,mime,ext=_validate_photo(raw)
    if len(raw)>max_bytes:
        raise HTTPException(413,'Processed image exceeds the upload limit')
    filename=(file.filename or 'document').replace('\\','/').split('/')[-1][:160]
    stored=secrets.token_hex(24)+ext
    VAULT.mkdir(parents=True,exist_ok=True,mode=0o700)
    final=VAULT / stored
    with final.open('xb') as handle:
        os.chmod(final,0o600)
        handle.write(raw)
    row=EmployeeDocument(worker_id=worker_id,kind=kind,category=category,
        original_name=filename,stored_name=stored,mime_type=mime,size_bytes=len(raw),
        sha256_hex=hashlib.sha256(raw).hexdigest(),created_by=user.id)
    try:
        db.add(row);db.flush()
        if kind=='photo':
            for previous in db.scalars(select(EmployeeDocument).where(
                EmployeeDocument.worker_id==worker_id,EmployeeDocument.kind=='photo',
                EmployeeDocument.id!=row.id,EmployeeDocument.archived_at.is_(None))).all():
                previous.archived_at=utcnow()
        _audit(db,user,'EMPLOYEE_PHOTO_UPLOADED' if kind=='photo' else 'EMPLOYEE_DOCUMENT_UPLOADED',worker_id,
               'file_id='+str(row.id))
        db.commit()
    except Exception:
        db.rollback();final.unlink(missing_ok=True);raise
    return _file_row(row)

@router.get('/profiles/{worker_id}/files/{file_id}')
def get_file(worker_id:int,file_id:int,download:bool=False,
             user=Depends(require_permission('download_employee_documents')),db:Session=Depends(db_session)):
    row=db.get(EmployeeDocument,file_id)
    if not row or row.worker_id!=worker_id or row.archived_at is not None:
        raise HTTPException(404,'Document not found')
    path=VAULT / row.stored_name
    if not path.is_file():raise HTTPException(404,'Document unavailable - restore employee_files backup')
    _audit(db,user,'EMPLOYEE_FILE_DOWNLOADED' if download else 'EMPLOYEE_FILE_VIEWED',worker_id,'file_id='+str(file_id))
    db.commit()
    response=FileResponse(path,media_type=row.mime_type,
        filename=row.original_name if download else None,
        content_disposition_type='attachment' if download else 'inline')
    response.headers['Cache-Control']='no-store, private'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Content-Security-Policy']="default-src 'none'; sandbox"
    return response

@router.post('/profiles/{worker_id}/files/{file_id}/archive')
def archive_file(worker_id:int,file_id:int,user=Depends(require_permission('archive_employee_documents')),db:Session=Depends(db_session)):
    row=db.get(EmployeeDocument,file_id)
    if not row or row.worker_id!=worker_id or row.archived_at is not None:
        raise HTTPException(404,'Document not found')
    row.archived_at=utcnow()
    _audit(db,user,'EMPLOYEE_DOCUMENT_ARCHIVED',worker_id,'file_id='+str(file_id))
    db.commit()
    return {'ok':True}
