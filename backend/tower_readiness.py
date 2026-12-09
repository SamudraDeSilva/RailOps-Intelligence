"""Read-only control tower readiness and forward exposure, scoped to existing permissions."""
from datetime import timedelta
from sqlalchemy import select, or_
from .models import (Group, CrewShift, ShiftAssignment, ActionTask, Alert, WorkerCertification,
                     ShiftHandover, ShiftReplacementProposal, PPEBalance, PPEItem, PPEStore)


def build_insights(db, user, perms, day, group_id, horizon, coverage, now):
    def records(query):
        return db.scalars(query).all()
    def item(title, detail, target):
        return dict(title=title, detail=detail, target=target)
    def cell(items, status=None):
        return dict(status=status or ('review' if items else 'clear'), count=len(items), items=items)
    def unknown():
        return dict(status='unknown', count=None, items=[])
    def scoped(q, column, gid):
        return q.where(column == gid) if gid is not None else q
    def tasks(gid):
        q=scoped(select(ActionTask).where(ActionTask.status.in_(['open','in_progress','blocked'])),ActionTask.group_id,gid)
        if 'manage_tasks' not in perms:
            q=q.where(or_(ActionTask.assigned_to==user.id,ActionTask.created_by==user.id))
        return q
    def handovers(gid):
        q=select(ShiftHandover).join(CrewShift,ShiftHandover.shift_id==CrewShift.id).where(ShiftHandover.status=='submitted',CrewShift.service_date==day)
        q=scoped(q,CrewShift.group_id,gid)
        if 'manage_handovers' not in perms:
            q=q.where(or_(ShiftHandover.from_user_id==user.id,ShiftHandover.to_user_id==user.id))
        return q
    def stock(gid):
        q=select(PPEBalance,PPEItem,PPEStore).join(PPEItem,PPEBalance.item_id==PPEItem.id).join(PPEStore,PPEBalance.store_id==PPEStore.id).where(PPEItem.active.is_(True),PPEStore.active.is_(True),PPEItem.reorder_level>0)
        if gid is not None:q=q.where(or_(PPEStore.group_id==gid,PPEStore.group_id.is_(None)))
        rows=db.execute(q).all()
        flags=[item(i.name, f'{s.name}: available {b.on_hand-b.reserved-b.quarantined}; reorder level {i.reorder_level}', 'ppe') for b,i,s in rows if b.on_hand-b.reserved-b.quarantined<i.reorder_level]
        return rows,flags
    cert_access={'view_certifications','view_roster','view_workers'}<=perms
    def certs(shift_ids):
        workers=select(ShiftAssignment.worker_id).where(ShiftAssignment.shift_id.in_(shift_ids),~ShiftAssignment.attendance_status.in_(['absent','no_show']))
        return records(select(WorkerCertification).where(WorkerCertification.worker_id.in_(workers),WorkerCertification.active.is_(True)))
    def cert_item(c):
        return item(c.certificate_type,f'Record #{c.id} · expiry {c.expires_on or "not recorded"} · {c.verification_status}','certifications')
    matrix=[]
    groups=records(scoped(select(Group).where(Group.active.is_(True)),Group.id,group_id).order_by(Group.name))
    for g in groups:
        rows=[r for r in coverage if r['group_id']==g.id]
        gaps=[item(f"Shift #{r['shift_id']}",f"{r['time']} · {r['gap']} unfilled",'attendance') for r in rows if r['gap']]
        staffing=cell(gaps,'critical' if gaps else 'clear') if rows and sum(r['planned'] for r in rows)>0 else unknown()
        if 'view_safety' in perms:
            alerts=records(select(Alert).where(Alert.group_id==g.id,Alert.status!='Resolved'))
            safety=cell([item(a.title,a.severity,'safety') for a in alerts], 'critical' if any(str(a.severity).lower() in ('high','critical') for a in alerts) else ('review' if alerts else 'clear'))
        else:safety=unknown()
        if 'view_ppe' in perms:
            balances,flags=stock(g.id);ppe=cell(flags) if balances else unknown()
        else:ppe=unknown()
        competency=unknown()
        if cert_access and rows:
            cs=certs([r['shift_id'] for r in rows]); flags=[c for c in cs if c.verification_status!='verified' or (c.expires_on and c.expires_on<=day+timedelta(days=14))]
            # No required-certification mapping: absence of flags is not proof of compliance.
            competency=cell([cert_item(c) for c in flags], 'critical' if any(c.expires_on and c.expires_on<day for c in flags) else ('review' if flags else 'unknown'))
        handover=unknown()
        if 'view_handovers' in perms and rows:
            hs=records(handovers(g.id));handover=cell([item(f'Handover #{h.id}', 'Awaiting acknowledgement','handover') for h in hs], 'review' if hs else 'unknown')
        matrix.append(dict(team=g.name,group_id=g.id,cells=[staffing,safety,ppe,competency,handover]))
    # Forward window is inclusive service dates, not rolling clock hours.
    end=day+timedelta(days=horizon-1)
    future=records(scoped(select(CrewShift).where(CrewShift.service_date.between(day,end),CrewShift.status!='cancelled'),CrewShift.group_id,group_id))
    future_ids=[s.id for s in future]
    assignments=records(select(ShiftAssignment).where(ShiftAssignment.shift_id.in_(future_ids)))
    assigned={}
    for a in assignments:
        if a.attendance_status not in ('absent','no_show'):assigned[a.shift_id]=assigned.get(a.shift_id,0)+1
    future_gaps=[];gap_count=0
    for s in future:
        gap=max(0,(s.planned_headcount or 0)-assigned.get(s.id,0))
        if gap:
            gap_count+=gap;future_gaps.append(item(f'Shift #{s.id}',f'{s.service_date} · {s.start_time} · {gap} unfilled','attendance'))
    def category(label,items,count=None):
        return dict(label=label, count=(len(items) if count is None else count) if items is not None else None,items=items or [])
    expiring=None
    if cert_access:
        expiring=[cert_item(c) for c in certs(future_ids) if c.expires_on and day<=c.expires_on<=end]
    replacements=None
    if {'manage_roster','view_workers'}<=perms:
        replacements=[item(f'Replacement #{p.id}',f'Shift #{p.shift_id} · pending approval','replacement') for p in records(select(ShiftReplacementProposal).where(ShiftReplacementProposal.shift_id.in_(future_ids),ShiftReplacementProposal.status=='pending'))]
    deadlines=None;overdue=None
    if 'view_tasks' in perms:
        overdue=[item(t.title,f'Due {t.due_date} · {t.status}','tasks') for t in records(tasks(group_id).where(ActionTask.due_date<now).order_by(ActionTask.due_date))]
        deadlines=[item(t.title,f'Due {t.due_date} · {t.status}','tasks') for t in records(tasks(group_id).where(ActionTask.due_date.between(max(day,now),end)).order_by(ActionTask.due_date))]
    known_stock=stock(group_id)[1] if 'view_ppe' in perms else None
    return dict(matrix=matrix, forward=dict(start=day.isoformat(),end=end.isoformat(),days=horizon,categories=[category('Unfilled shift positions',future_gaps,gap_count),category('Certification expiries',expiring),category('Pending replacement approvals',replacements),category('Upcoming task deadlines',deadlines),category('Known PPE reorder flags (current)',known_stock)]), overdue_actions=category('Overdue actions',overdue),reference_date=now.isoformat())
