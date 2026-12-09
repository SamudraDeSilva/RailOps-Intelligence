"""Read-only operational-data integrity checks for the LOCAL SQLite or configured database.

Run from project root: python -m backend.diagnose_ingestion
Does not expose message bodies, passwords, browser session data or pairing keys.
Use same OI_DATA_DIR / DATABASE_URL as the running web server.
"""
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from sqlalchemy import select, func
from .database import engine, SessionLocal
from .models import Group, StaffingPlan, Attendance, MonitorConnector, ChangeEntry
from .logic import plan_for


def main():
    print('RailOps Intelligence - READ-ONLY ingestion diagnostic')
    print('Database:', engine.url.render_as_string(hide_password=True))
    if engine.url.get_backend_name() == 'sqlite':
        location = Path(engine.url.database).resolve()
        print('Local SQLite file:', location)
        if not location.is_file():
            print("ERROR: No database exists at this path. Confirm the web server\'s OI_DATA_DIR or DATABASE_URL.");return
        print('File size (bytes):', location.stat().st_size)
    with SessionLocal() as db:
        groups = db.scalars(select(Group).order_by(Group.id)).all()
        plans = db.scalars(select(StaffingPlan)).all()
        reports = db.scalars(select(Attendance).order_by(Attendance.id.desc())).all()
        print('Active / archived groups:', sum(g.active for g in groups), '/', sum(not g.active for g in groups))
        print('Staffing plans:',len(plans))
        print('Attendance reports:',len(reports))
        print('Attendance by source:',dict(Counter(r.origin for r in reports)))
        connector=db.get(MonitorConnector,1)
        if connector:
            print('Collector status:',connector.status)
            print('Collector last contact (UTC):',connector.last_seen)
            print('Collector reported imports:',connector.reports_imported)
            print('Collector last successful import:',connector.last_report_at)
        metrics=('t002_t003','pwt','spl','pl','near_miss','late','no_shows')
        print('Field completeness in stored reports (present / total):',
              {k:f'{sum(getattr(r,k) is not None for r in reports)}/{len(reports)}' for k in metrics})
        print('Latest 10 records (ID, group ID, service date, source, fields reported):')
        for row in reports[:10]:
            known=sum(getattr(row,k) is not None for k in metrics)
            print('  ',row.id,row.group_id,str(row.service_date),row.origin,f'{known}/7')
        report_days=Counter((r.group_id,r.service_date) for r in reports)
        ambiguous=[];no_plan=[]
        chosen={(e.group_id,e.service_date) for e in db.scalars(select(ChangeEntry).where(ChangeEntry.final_report_id.is_not(None))).all()}
        for (group_id,day),total in report_days.items():
            if total>1 and (group_id,day) not in chosen:ambiguous.append((group_id,str(day),total))
            if not plan_for(db,group_id,day):no_plan.append((group_id,str(day)))
        print('Group/day combinations with multiple attendance reports and no final selection:',len(ambiguous))
        for row in ambiguous[:8]:print('   pending:',*row)
        print('Group/day combinations without an effective staffing plan:',len(no_plan))
        for row in no_plan[:8]:print('   plan missing:',*row)
        recent=date.today()-timedelta(days=13)
        print('Reports in most recent 14 days:',sum(r.service_date>=recent for r in reports))
        if not reports:
            print('RESULT: No attendance data reached this database. Check collector group lookup, source metadata and bridge API.')
        elif not any(r.origin=='whatsapp_bridge' for r in reports):
            print('RESULT: This database has no WhatsApp bridge imports. Check the collector and API.')
        else:
            print('RESULT: WhatsApp bridge data exists in SQLite. Review date filters, plan dates and pending final selection.')
    print('No records were modified.')

if __name__=='__main__':main()
