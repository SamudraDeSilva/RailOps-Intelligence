"""Read-only local diagnostics. Shows counts, never raw WhatsApp messages or credentials.

Run from the project root: python -m backend.diagnose
Use the same DATABASE_URL or OI_DATA_DIR as the running web server.
"""
from __future__ import annotations
from pathlib import Path
from sqlalchemy import select, func
from .database import engine, SessionLocal, URL
from .models import Group, StaffingPlan, Attendance, MonitorConnector


def main():
    safe_url=engine.url.render_as_string(hide_password=True)
    print('RailOps Intelligence - read-only data diagnostics')
    print('Database:',safe_url)
    if engine.url.get_backend_name()=='sqlite' and engine.url.database:
        path=Path(engine.url.database)
        if not path.exists():
            print('WARNING: The expected database file does not exist. Check OI_DATA_DIR or the project folder.')
            return
    try:
        with SessionLocal() as db:
            for label,table in [('Groups',Group),('Staffing plans',StaffingPlan),('Attendance reports',Attendance)]:
                print(label+':',db.scalar(select(func.count()).select_from(table)))
            for origin,total in db.execute(select(Attendance.origin,func.count()).group_by(Attendance.origin)).all():
                print('Attendance origin:',origin,'count',total)
            latest=db.execute(select(Attendance.service_date,Attendance.origin).order_by(Attendance.id.desc()).limit(5)).all()
            print('Last 5 attendance service dates/sources:',[(str(d),s) for d,s in latest])
            if db.scalar(select(func.count()).select_from(MonitorConnector)):
                connector=db.get(MonitorConnector,1)
                if connector:
                    print('Collector status:',connector.status)
                    print('Reports accepted by collector:',connector.reports_imported)
                    print('Last import:',connector.last_report_at.isoformat() if connector.last_report_at else 'None')
    except Exception as exc:
        print('Unable to query current database:',type(exc).__name__)
        print('Check the web server log and confirm the selected database is initialised.')

if __name__=='__main__':main()
