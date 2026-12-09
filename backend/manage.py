"""Safe CLI administration. No default credentials or sample workforce identities."""
import argparse
from getpass import getpass
from datetime import datetime,timedelta,timezone
from sqlalchemy import select
from .database import init_db,SessionLocal
from .security import create_user
from .models import Group, StaffingPlan,Attendance,ChangeEntry,User,utcnow
from .logic import fingerprint


def main():
    p=argparse.ArgumentParser(description='RailOps Intelligence pilot management')
    sub=p.add_subparsers(dest='command',required=True)
    admin=sub.add_parser('create-admin');admin.add_argument('--username',default='admin')
    sub.add_parser('seed-demo')
    args=p.parse_args()
    init_db()
    with SessionLocal() as db:
        if args.command=='create-admin':
            pw=getpass('New administrator password (12+ chars): ')
            confirm=getpass('Repeat password: ')
            if pw!=confirm:raise SystemExit('Passwords did not match')
            try:user,code=create_user(db,args.username,pw,'admin');db.commit()
            except ValueError as e:raise SystemExit(str(e))
            print(f'Created admin: {user.username}\nOne-time recovery code - store offline: {code}')
        elif args.command=='seed-demo':
            if db.scalar(select(Group)):raise SystemExit('Database is not empty. Demo seeding refused.')
            import random
            random.seed(42)
            groups=[]
            for n in ('Gang 1','Team 5','Gang 4','Team 6','Gang 7'):
                g=Group(name=n);db.add(g);db.flush();groups.append(g)
                db.add(StaffingPlan(group_id=g.id,effective_from=(datetime.now(timezone.utc)-timedelta(days=90)).date(),t002_t003=1,pwt=3,spl=15 if n=='Gang 1' else 17,pl=0))
            for days_ago in range(18):
                d=(datetime.now(timezone.utc)-timedelta(days=days_ago)).date()
                for g in groups:
                    if random.random()<.07:continue
                    msg='Synthetic test attendance only'
                    t=datetime.combine(d,datetime.min.time()).replace(hour=22)
                    r=Attendance(group_id=g.id,service_date=d,event_at=t,sender='Synthetic example',message=msg,t002_t003=1,pwt=random.choice([2,3,3]),spl=random.randint(12,17),pl=0,near_miss=random.randint(0,2),late=random.randint(0,2),no_shows=random.choice([0,1,2]),origin='synthetic',fingerprint=fingerprint(g.id,d,t.isoformat(),'Synthetic example',msg))
                    db.add(r);db.flush()
                    db.add(ChangeEntry(group_id=g.id,service_date=d,before_count=random.randint(0,4),after_count=random.randint(0,3),final_report_id=r.id,revision=1))
            db.commit();print('Seeded synthetic groups and 18 days of demo data. Never use for production reporting.')
if __name__=='__main__':main()
