"""Employee Hub CSV onboarding: validate, preview, and atomically create new workers.

This remains SINGLE-ORGANISATION functionality. No records or customer data are
written during preview, and existing worker/profile records are never modified.
"""
import csv
import hashlib
import io
from collections import Counter

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .database import db_session
from .employee_hub import EmployeeCreate, PROFILE_FIELDS
from .models import Audit, EmployeeProfile, Group, PlatformIntegrationRun, Worker
from .permissions import require_permission

router = APIRouter(prefix='/api/employee-hub/bulk', tags=['Employee Hub Bulk Import'])
COLUMNS = (
    'worker_ref', 'display_name', 'trade', 'group_name', 'job_title', 'employer',
    'employment_type', 'start_date', 'email', 'phone', 'address_line1',
    'address_line2', 'city', 'county', 'postcode', 'country', 'active',
)
REQUIRED = frozenset(('worker_ref', 'display_name'))
MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 1000
BOOL_TRUE = {'true', 'yes', '1', 'active'}
BOOL_FALSE = {'false', 'no', '0', 'inactive'}


def _template():
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator='\r\n')
    writer.writeheader()
    writer.writerow({
        'worker_ref':'EMP-001', 'display_name':'Example Employee',
        'trade':'Electrician', 'group_name':'', 'job_title':'Site Electrician',
        'employer':'Example Organisation', 'employment_type':'employee',
        'start_date':'2026-12-01', 'email':'example@example.invalid',
        'phone':'', 'address_line1':'', 'address_line2':'', 'city':'',
        'county':'', 'postcode':'', 'country':'United Kingdom','active':'true',
    })
    return buf.getvalue().encode('utf-8-sig')


@router.get('/template')
def download_template(user=Depends(require_permission('manage_employee_hub'))):
    return Response(content=_template(), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition':'attachment; filename="employee_import_template.csv"',
                             'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff'})


async def _read(file: UploadFile):
    if not (file.filename or '').lower().endswith('.csv'):
        raise HTTPException(415, 'Choose a .csv file saved as UTF-8')
    raw = await file.read(MAX_BYTES + 1)
    await file.close()
    if not raw:
        raise HTTPException(422, 'The CSV file is empty')
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, 'The CSV file exceeds the 2 MB upload limit')
    if b'\x00' in raw:
        raise HTTPException(422, 'The CSV contains unsupported binary data')
    try:
        content = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise HTTPException(422, 'Save the CSV using UTF-8 encoding')
    return raw, content


def _preview(content: str, db: Session):
    # Strict column validation: never silently map a misspelled HR column.
    try:
        reader = csv.DictReader(io.StringIO(content, newline=''), restkey='_unexpected', strict=True)
        headings = [h.strip().lower() for h in (reader.fieldnames or [])]
    except (csv.Error, AttributeError):
        raise HTTPException(422, 'Unable to read CSV headers')
    if not headings or len(set(headings)) != len(headings) or any(not h for h in headings):
        raise HTTPException(422, 'CSV headers are missing or duplicated')
    unknown = sorted(set(headings) - set(COLUMNS))
    missing = sorted(REQUIRED - set(headings))
    if unknown or missing:
        raise HTTPException(422, 'CSV header mismatch. Missing: ' + (', '.join(missing) or 'none') + '; unknown: ' + (', '.join(unknown) or 'none'))
    if any(h == '_unexpected' for h in headings):
        raise HTTPException(422, 'Invalid CSV header')

    groups = {g.name.strip().casefold(): g for g in db.scalars(select(Group)).all() if g.active}
    existing = {ref.strip().upper() for ref in db.scalars(select(Worker.worker_ref)).all()}
    seen = set()
    rows = []
    try:
        for rawrow in reader:
            # A single bad row blocks the entire import. Empty rows are ignored.
            if len(rows) >= MAX_ROWS:
                raise HTTPException(413, f'Maximum {MAX_ROWS} employees per CSV')
            number = reader.line_num
            invalid_extra = rawrow.get('_unexpected') is not None or any(v is None for k, v in rawrow.items() if k != '_unexpected')
            row = {h: (rawrow.get(original) or '').strip() for original,h in zip(reader.fieldnames,headings)}
            if not invalid_extra and not any(row.values()):
                continue
            ref = row.get('worker_ref','').upper()
            name = row.get('display_name','')
            errors = []
            if invalid_extra:
                errors.append('Incorrect number of CSV fields')
            if not ref or not name:
                errors.append('Worker reference and full name are required')
            if ref in seen:
                errors.append('Repeated worker reference within the uploaded CSV')
            seen.add(ref)
            group_name = row.get('group_name','')
            group = groups.get(group_name.casefold()) if group_name else None
            if group_name and not group:
                errors.append('Operational group not found or inactive')
            raw_active = row.get('active','').lower()
            if raw_active not in BOOL_TRUE | BOOL_FALSE | {''}:
                errors.append('Active must be true or false')
            active = raw_active not in BOOL_FALSE
            data = None
            if not errors:
                try:
                    data = EmployeeCreate.model_validate({
                        **{k:v for k,v in row.items() if k not in ('group_name','active')},
                        'worker_ref':ref, 'group_id':group.id if group else None,
                        'country':row.get('country') or 'United Kingdom',
                        'employment_type':row.get('employment_type') or 'unspecified',
                        'start_date':row.get('start_date') or None,
                    }).model_dump()
                    if data['employment_type'] not in {'unspecified','employee','contractor','agency','temporary','other'}:
                        errors.append('Invalid employment type')
                    if row.get('email') and (len(row['email'].split('@')) != 2 or not all(row['email'].split('@')) or ' ' in row['email']):
                        errors.append('Invalid email address')
                except ValidationError as exc:
                    for e in exc.errors()[:3]:
                        errors.append(str(e.get('loc', ['field'])[-1]) + ': invalid or too long')
            status = 'error' if errors else ('skip' if ref in existing else 'create')
            rows.append({'line':number,'worker_ref':ref,'display_name':name,'group_name':group_name,
                         'status':status,'issues':errors,'data':data,'active':active})
    except csv.Error:
        raise HTTPException(422, 'Malformed CSV quoting or row format')
    if not rows:
        raise HTTPException(422, 'No employee records found')
    counts = Counter(r['status'] for r in rows)
    return rows, {'total':len(rows),'ready':counts['create'],'duplicates':counts['skip'],'errors':counts['error']}


def _public(rows):
    return [{k:r[k] for k in ('line','worker_ref','display_name','group_name','status','issues')} for r in rows]


@router.post('/preview')
async def preview_import(file:UploadFile=File(...), user=Depends(require_permission('manage_employee_hub')),
                         db:Session=Depends(db_session)):
    raw,content=await _read(file)
    rows,counts=_preview(content,db)
    return {'file_sha256':hashlib.sha256(raw).hexdigest(), 'counts':counts, 'rows':_public(rows),
            'can_import':counts['errors']==0 and counts['ready']>0,
            'note':'No records have been created. Existing worker references will be skipped.'}


@router.post('/commit')
async def commit_import(preview_sha256:str=Form(...),file:UploadFile=File(...),
                        user=Depends(require_permission('manage_employee_hub')),
                        db:Session=Depends(db_session)):
    raw,content=await _read(file)
    if len(preview_sha256)!=64 or hashlib.sha256(raw).hexdigest()!=preview_sha256:
        raise HTTPException(409, 'The CSV changed after preview. Preview the file again.')
    rows,counts=_preview(content,db)
    if counts['errors']:
        raise HTTPException(422, 'Import blocked: correct invalid rows and preview the file again')
    if counts['ready']==0:
        return {'created':0,'skipped':counts['duplicates'],'message':'No new employees to import'}
    try:
        for row in rows:
            if row['status'] != 'create':
                continue
            d = row['data']
            worker = Worker(worker_ref=d['worker_ref'],display_name=d['display_name'],trade=d['trade'],
                            group_id=d['group_id'],active=row['active'])
            db.add(worker)
            db.flush()
            profile = EmployeeProfile(worker_id=worker.id, **{k:d[k] for k in PROFILE_FIELDS})
            db.add(profile)
        db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='user',
                     action='EMPLOYEE_BULK_IMPORTED',object_type='employee_bulk',object_id=None,
                     details=f"created={counts['ready']};skipped={counts['duplicates']}"))
        db.add(PlatformIntegrationRun(source='employee_csv',status='completed',added=counts['ready'],
                    duplicates=counts['duplicates'],invalid=0,
                    summary=f"Employee CSV import: {counts['ready']} created, {counts['duplicates']} skipped",
                    created_by=user.id))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409,'Employee records changed during import. No partial import saved; preview again.')
    return {'created':counts['ready'],'skipped':counts['duplicates'],
            'message':'Employees added to Employee Hub and Worker Directory'}
