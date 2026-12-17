"""Production-pilot diagnostics; does not alter operational calculations."""
from datetime import date,datetime,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
import asyncio, csv, io
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from .database import engine, DATA_DIR, db_session, IS_SQLITE
from .security import require_role
from .models import Group, Attendance, ChangeEntry
from .logic import dashboard, report_kind
from .reports import csv_bytes,safe_csv_value
from pilot_storage import auto_backup,inventory,snapshot,logger,INTERVAL,RETENTION

router=APIRouter(prefix='/api/pilot',tags=['Pilot assurance'])
ADMIN=Depends(require_role('admin'))
log=logger(DATA_DIR/'logs')

def local_source():
    p=engine.url.database
    return Path(p).resolve() if IS_SQLITE and p and p!=':memory:' else None

def backup_folder():return DATA_DIR/'backups'

async def backup_loop(stop):
    while not stop.is_set():
        try:
            source=local_source()
            if source:
                path=await asyncio.to_thread(auto_backup,source,backup_folder())
                if path:log.info('automatic_backup_verified file=%s',path.name)
        except Exception as e:log.error('automatic_backup_failed type=%s',type(e).__name__)
        try:await asyncio.wait_for(stop.wait(),timeout=300)
        except asyncio.TimeoutError:pass

@router.get('/maintenance')
def maintenance(user=ADMIN):
    items=inventory(backup_folder()) if local_source() else []
    return {'database':'sqlite' if local_source() else 'postgresql/provider-managed','automatic':bool(local_source()),'interval_hours':INTERVAL//3600,'retention_days':RETENTION//86400,'backups':[{'name':p.name,'at':datetime.fromtimestamp(p.stat().st_mtime,timezone.utc).isoformat(),'bytes':p.stat().st_size} for p in items[:30]],'restore':'Offline via administrator launcher; cloud restoration via provider','logs':'data/logs/pilot-events.log (rotating, no raw messages or credentials)'}

@router.post('/backup')
def backup(user=ADMIN):
    if not local_source():raise HTTPException(409,'Configure provider-managed PostgreSQL backups.')
    try:
        p=snapshot(local_source(),backup_folder());log.info('manual_backup_verified file=%s',p.name);return {'filename':p.name}
    except Exception as e:
        log.error('manual_backup_failed type=%s',type(e).__name__);raise HTTPException(500,'Backup failed; inspect private pilot log.') from None

@router.get('/coverage')
def coverage(day:date,user=ADMIN,db:Session=Depends(db_session)):
    # No assumed work schedules. Explicitly a selected-day coverage check, not overdue compliance.
    groups=db.scalars(select(Group).where(Group.active.is_(True)).order_by(Group.name)).all()
    reports=db.scalars(select(Attendance).where(Attendance.service_date==day)).all()
    counts={}
    for r in reports:
        if report_kind(r)=='attendance':counts[r.group_id]=counts.get(r.group_id,0)+1
    rows=[{'group':g.name,'submissions':counts.get(g.id,0)} for g in groups]
    return {'day':day.isoformat(),'groups':rows,'received':sum(r['submissions']>0 for r in rows),'total':len(rows),'note':'Active groups today, selected service date. No work schedule assumed; missing does not mean overdue.'}

@router.get('/reconcile')
def reconcile(start:date,end:date,group_id:int|None=None,user=ADMIN,db:Session=Depends(db_session)):
    if end<start or (end-start).days>366:raise HTTPException(400,'Invalid date range')
    data=dashboard(db,start,end,group_id);rows=data['rows'];checks=[]
    def test(label,ok):checks.append({'name':label,'passed':bool(ok)})
    keys=[(r['group_id'],r['service_date']) for r in rows]
    test('One calculated row per group/service date',len(keys)==len(set(keys)))
    q=select(Attendance).where(Attendance.service_date.between(start,end));eq=select(ChangeEntry).where(ChangeEntry.service_date.between(start,end))
    if group_id:q=q.where(Attendance.group_id==group_id);eq=eq.where(ChangeEntry.group_id==group_id)
    raw=db.scalars(q).all();entries=db.scalars(eq).all();by_id={r.id:r for r in raw}
    test('All source group/dates accounted for',set(keys)=={(r.group_id,r.service_date.isoformat()) for r in raw+entries})
    test('Imported report count matches stored submissions',len(raw)==data['totals']['attendance_reports'])
    test('Selected sources belong to same group and service date',all(all(i in by_id and (by_id[i].group_id,by_id[i].service_date.isoformat())==(r['group_id'],r['service_date']) for i in (r['active_attendance_report_id'],r['active_shortage_report_id']) if i is not None) for r in rows))
    for field,key in [('before_count','before'),('after_count','after'),('shortage','shortage'),('no_shows','no_shows')]:
        test(key+' total matches known rows',sum(r[field] for r in rows if r[field] is not None)==data['totals'][key]);test(key+' known count matches rows',sum(r[field] is not None for r in rows)==data['totals']['known'][key])
    exported=list(csv.DictReader(io.StringIO(csv_bytes(data).decode('utf-8-sig'))))
    test('CSV row count and values match dashboard',len(exported)==len(rows) and all(all(x[k]==safe_csv_value(r.get(k)) for k in x) for x,r in zip(exported,rows)))
    return {'checks':checks,'passed':all(c['passed'] for c in checks),'provisional':sum(bool(r['provisional']) for r in rows),'conflicts':sum(bool(r['shortage_conflict']) for r in rows),'note':'Internal reconciliation only; compare selected reports with authorised original source reports during UAT.'}
