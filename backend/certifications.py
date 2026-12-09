"""v0.5.3 - worker certificate register and private evidence management.

Only worker foreign keys are shared with v0.5.2. Actual files remain in the
private data folder, outside public StaticFiles and the distributable ZIP.
"""
from datetime import date
from pathlib import Path
import hashlib
import os
import re
import secrets
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .database import db_session, DATA_DIR
from .models import Worker, User, WorkerCertification, CertificationEvidence, Audit, utcnow
from .permissions import require_permission
from .security import require_role

router = APIRouter(prefix='/api/certifications', tags=['Worker certifications'])
DOC_DIR = Path(os.environ.get('OI_CERTIFICATE_DIR', str(DATA_DIR / 'certificates')))
MAX_FILE_BYTES = 10 * 1024 * 1024


class CertificateCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    worker_id: int = Field(gt=0)
    certificate_type: str = Field(min_length=2, max_length=120)
    certificate_number: str = Field(default='', max_length=120)
    issuing_body: str = Field(default='', max_length=160)
    issued_on: date | None = None
    expires_on: date | None = None
    notes: str = Field(default='', max_length=500)

    @model_validator(mode='after')
    def valid_dates(self):
        if self.issued_on and self.expires_on and self.expires_on < self.issued_on:
            raise ValueError('Expiry date must not precede the issue date')
        if not self.certificate_type.strip():
            raise ValueError('Certification name is required')
        return self


class CertificatePatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    certificate_type: str | None = Field(default=None, min_length=2, max_length=120)
    certificate_number: str | None = Field(default=None, max_length=120)
    issuing_body: str | None = Field(default=None, max_length=160)
    issued_on: date | None = None
    expires_on: date | None = None
    notes: str | None = Field(default=None, max_length=500)
    active: bool | None = None


class ReviewPayload(BaseModel):
    model_config = ConfigDict(extra='forbid')
    verification_status: str = Field(pattern='^(pending|verified|rejected)$')


def _audit(db, user, action, record_id, details=''):
    # No worker names, document names or certificate serial numbers in audit snapshots.
    db.add(Audit(user_id=user.id, actor_name=user.username, actor_type='user',
                 action=action, object_type='certification', object_id=record_id,
                 details=details[:240]))


def _require_certificate(db, certificate_id):
    cert = db.get(WorkerCertification, certificate_id)
    if cert is None:
        raise HTTPException(404, 'Certification record not found')
    return cert


def _expiry(cert):
    if not cert.active:
        return 'archived'
    if cert.expires_on is None:
        return 'no_expiry_recorded'
    remaining = (cert.expires_on - date.today()).days
    if remaining < 0:
        return 'expired'
    if remaining <= 30:
        return 'expiring_30_days'
    if remaining <= 60:
        return 'expiring_60_days'
    return 'current'


def _serialise(db, cert, evidence_count=None, *, worker=None, preloaded=False):
    worker = worker if preloaded else db.get(Worker, cert.worker_id)
    if evidence_count is None:
        evidence_count = db.scalar(select(func.count()).select_from(CertificationEvidence).where(
            CertificationEvidence.certification_id == cert.id))
    return {
        'id': cert.id,
        'worker_id': cert.worker_id,
        'worker_ref': worker.worker_ref if worker else 'Unknown',
        'worker_name': worker.display_name if worker else 'Unknown',
        'group_id': worker.group_id if worker else None,
        'certificate_type': cert.certificate_type,
        'certificate_number': cert.certificate_number,
        'issuing_body': cert.issuing_body,
        'issued_on': cert.issued_on.isoformat() if cert.issued_on else None,
        'expires_on': cert.expires_on.isoformat() if cert.expires_on else None,
        'expiry_status': _expiry(cert),
        'verification_status': cert.verification_status,
        'verified_at': cert.verified_at.isoformat() if cert.verified_at else None,
        'notes': cert.notes,
        'active': cert.active,
        'evidence_count': evidence_count,
        'created_at': cert.created_at.isoformat(),
        'updated_at': cert.updated_at.isoformat(),
    }


@router.get('')
def list_certifications(worker_id: int | None = Query(default=None, gt=0),
                        include_archived: bool = False,
                        user=Depends(require_permission('view_certifications')),
                        db: Session = Depends(db_session)):
    query = select(WorkerCertification).order_by(WorkerCertification.id.desc())
    if worker_id:
        query = query.where(WorkerCertification.worker_id == worker_id)
    if not include_archived:
        query = query.where(WorkerCertification.active.is_(True))
    counts=select(CertificationEvidence.certification_id,func.count().label('n')).group_by(CertificationEvidence.certification_id).subquery()
    rows=db.execute(query.add_columns(Worker,func.coalesce(counts.c.n,0)).outerjoin(Worker,Worker.id==WorkerCertification.worker_id).outerjoin(counts,counts.c.certification_id==WorkerCertification.id)).all()
    return [_serialise(db,r,n,worker=w,preloaded=True) for r,w,n in rows]

@router.post('')
def create_certification(body: CertificateCreate,
                         user=Depends(require_permission('manage_certifications')),
                         db: Session = Depends(db_session)):
    worker = db.get(Worker, body.worker_id)
    if worker is None or not worker.active:
        raise HTTPException(409, 'Select an active worker from the Worker Directory')
    record = WorkerCertification(
        worker_id=body.worker_id, certificate_type=body.certificate_type.strip(),
        certificate_number=body.certificate_number.strip(), issuing_body=body.issuing_body.strip(),
        issued_on=body.issued_on, expires_on=body.expires_on, notes=body.notes.strip(),
        created_by=user.id)
    db.add(record)
    db.flush()
    _audit(db, user, 'CERTIFICATION_CREATED', record.id)
    db.commit()
    return _serialise(db, record)


@router.patch('/{certificate_id}')
def edit_certification(certificate_id: int, body: CertificatePatch,
                       user=Depends(require_permission('manage_certifications')),
                       db: Session = Depends(db_session)):
    cert = _require_certificate(db, certificate_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return _serialise(db, cert)
    old_issued = updates.get('issued_on', cert.issued_on)
    old_expires = updates.get('expires_on', cert.expires_on)
    if old_issued and old_expires and old_expires < old_issued:
        raise HTTPException(422, 'Expiry date must not precede issue date')
    if 'certificate_type' in updates and (updates['certificate_type'] is None or not updates['certificate_type'].strip()):
        raise HTTPException(422, 'Certification name is required')
    for required_text in ('certificate_type','certificate_number','issuing_body','notes'):
        if required_text in updates and updates[required_text] is None:
            raise HTTPException(422, f'{required_text} must be a string')
    for key, value in updates.items():
        if key != 'active' and isinstance(value, str):
            value = value.strip()
        setattr(cert, key, value)
    # Changing credential details invalidates previous verification.
    if any(k != 'active' for k in updates):
        cert.verification_status = 'pending'
        cert.verified_by = None
        cert.verified_at = None
    cert.updated_at = utcnow()
    _audit(db, user, 'CERTIFICATION_UPDATED', cert.id, 'fields=' + ','.join(sorted(updates)))
    db.commit()
    return _serialise(db, cert)


@router.post('/{certificate_id}/review')
def review_certification(certificate_id: int, body: ReviewPayload,
                         user=Depends(require_role('admin')),
                         db: Session = Depends(db_session)):
    cert = _require_certificate(db, certificate_id)
    if not cert.active:
        raise HTTPException(409, 'Cannot verify an archived certification')
    evidence = db.scalar(select(CertificationEvidence.id).where(
        CertificationEvidence.certification_id == cert.id).limit(1))
    if body.verification_status == 'verified' and evidence is None:
        raise HTTPException(409, 'Upload supporting evidence before verification')
    cert.verification_status = body.verification_status
    cert.verified_by = user.id if body.verification_status != 'pending' else None
    cert.verified_at = utcnow() if body.verification_status != 'pending' else None
    cert.updated_at = utcnow()
    _audit(db, user, 'CERTIFICATION_REVIEWED', cert.id, 'status=' + body.verification_status)
    db.commit()
    return _serialise(db, cert)


def _detect_type(raw):
    if raw.startswith(b'%PDF-'):
        return 'application/pdf', '.pdf'
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png', '.png'
    if raw.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg', '.jpg'
    raise HTTPException(415, 'Only PDF, PNG and JPEG certificate files are accepted')


@router.get('/{certificate_id}/evidence')
def list_evidence(certificate_id: int,
                  user=Depends(require_permission('view_certifications')),
                  db: Session = Depends(db_session)):
    _require_certificate(db, certificate_id)
    files = db.scalars(select(CertificationEvidence).where(
        CertificationEvidence.certification_id == certificate_id).order_by(CertificationEvidence.id.desc())).all()
    return [{'id':f.id, 'name':f.original_name, 'mime_type':f.mime_type,
             'size_bytes':f.size_bytes, 'uploaded_at':f.uploaded_at.isoformat()} for f in files]


@router.post('/{certificate_id}/evidence')
async def upload_evidence(certificate_id: int, file: UploadFile = File(...),
                          user=Depends(require_permission('manage_certifications')),
                          db: Session = Depends(db_session)):
    cert = _require_certificate(db, certificate_id)
    if not cert.active:
        raise HTTPException(409, 'Cannot attach evidence to an archived certification')
    raw = await file.read(MAX_FILE_BYTES + 1)
    if not raw:
        raise HTTPException(422, 'Empty file')
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(413, 'Certificate exceeds the 10 MB limit')
    mime, extension = _detect_type(raw)
    original = re.sub(r'[\x00-\x1f\x7f]+', '', Path((file.filename or 'certificate').replace('\\', '/')).name)[:200].strip()
    if not original:
        original = 'certificate' + extension
    fingerprint = hashlib.sha256(raw).hexdigest()
    if db.scalar(select(CertificationEvidence.id).where(
            CertificationEvidence.certification_id == cert.id,
            CertificationEvidence.sha256 == fingerprint).limit(1)):
        raise HTTPException(409, 'This exact certificate file has already been uploaded')
    DOC_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
    stored = secrets.token_hex(24) + extension
    path = DOC_DIR / stored
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as dest:
            dest.write(raw)
        evidence = CertificationEvidence(certification_id=cert.id, stored_name=stored,
                     original_name=original, mime_type=mime, size_bytes=len(raw),
                     sha256=fingerprint, uploaded_by=user.id)
        db.add(evidence)
        db.flush()
        cert.verification_status = 'pending'
        cert.verified_by = None
        cert.verified_at = None
        cert.updated_at = utcnow()
        _audit(db, user, 'CERTIFICATION_EVIDENCE_UPLOADED', cert.id,
               'evidence_id=' + str(evidence.id))
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    return {'id':evidence.id, 'certificate_id':cert.id, 'name':original,
            'size_bytes':len(raw), 'mime_type':mime}


@router.get('/{certificate_id}/evidence/{evidence_id}/file')
def view_evidence(certificate_id: int, evidence_id: int, download: bool = False,
                  user=Depends(require_permission('download_certifications')),
                  db: Session = Depends(db_session)):
    _require_certificate(db, certificate_id)
    evidence = db.get(CertificationEvidence, evidence_id)
    if evidence is None or evidence.certification_id != certificate_id:
        raise HTTPException(404, 'Certificate document not found')
    # Never interpret stored database values as paths: generated opaque filenames only.
    if not re.fullmatch(r'[0-9a-f]{48}\.(pdf|png|jpg)', evidence.stored_name):
        raise HTTPException(404, 'Invalid certificate file reference')
    path = DOC_DIR / evidence.stored_name
    if not path.is_file():
        raise HTTPException(404, 'Certificate file missing from private storage. Check backups.')
    return FileResponse(path, media_type=evidence.mime_type,
                        filename=evidence.original_name,
                        content_disposition_type='attachment' if download else 'inline',
                        headers={'Cache-Control':'private, no-store',
                                 'X-Content-Type-Options':'nosniff',
                                 'Referrer-Policy':'no-referrer',
                                 'Content-Security-Policy':"default-src 'none'; sandbox"})
