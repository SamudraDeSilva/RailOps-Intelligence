"""Portable analytical rules based on RailOps Intelligence v3.0.0 source.

The web edition never infers a no-show from a shortage, nor subtracts
operator changes from final actual attendance a second time.
"""
from datetime import date, datetime, timedelta
import hashlib
import re
from collections import defaultdict
from bisect import bisect_right
from sqlalchemy import select, and_
from .models import Group, StaffingPlan, Attendance, ChangeEntry

ROLES = ('t002_t003','pwt','spl','pl')
LABELS = {'t002_t003':'T002/T003','pwt':'PWT','spl':'SPL','pl':'PL'}

def extract_metrics(message):
    text = ' '.join(str(message or '').split())
    pats = {
        't002_t003': r'\bT002\s*[/\\_-]\s*T003\s*[:\s-]*(\d+)\b',
        'near_miss': r'\bNear\s+Miss(?:es)?\s*[:\s-]*(\d+)\b',
        'no_shows': r'\bno[\s-]*shows?(?:\(s\))?\s*[:=\-]?\s*(\d{1,5})\b'
    }
    for name in ('pwt','spl','pl','late'):
        pats[name] = rf'\b{re.escape(name)}\s*[:\s-]*(\d+)\b'
    out={}
    for key,pat in pats.items():
        m = re.search(pat,text,re.I)
        out[key] = int(m.group(1)) if m else None
    return out

def fingerprint(group_id,service_day,event_at,sender,message):
    raw = '\0'.join(map(str,(group_id,service_day,event_at,sender.strip().lower(),message.strip())))
    return hashlib.sha256(raw.encode()).hexdigest()

def read_groups(db, active_only=False):
    q=select(Group).order_by(Group.name)
    if active_only: q=q.where(Group.active.is_(True))
    return db.scalars(q).all()

def plan_for(db, group_id, service_day):
    return db.scalar(select(StaffingPlan).where(StaffingPlan.group_id==group_id,StaffingPlan.effective_from<=service_day).order_by(StaffingPlan.effective_from.desc(), StaffingPlan.id.desc()))

def reports_for(db,group_id,service_day):
    return db.scalars(select(Attendance).where(Attendance.group_id==group_id,Attendance.service_date==service_day).order_by(Attendance.event_at.desc(), Attendance.id.desc())).all()

def entry_for(db,group_id,service_day):
    return db.scalar(select(ChangeEntry).where(ChangeEntry.group_id==group_id,ChangeEntry.service_date==service_day))

def calculate_one(db,group,day):
    plan=plan_for(db,group.id,day)
    entry=entry_for(db,group.id,day)
    reports=reports_for(db,group.id,day)
    return calculate_loaded(group,day,plan,entry,reports)

def calculate_loaded(group,day,plan,entry,reports):
    """Same business rules, independent of database round trips."""
    snapshot=None
    if entry and entry.final_report_id:
        snapshot=next((r for r in reports if r.id==entry.final_report_id),None)
    elif reports:
        # One report is unambiguous. When several reports exist, show the
        # newest version PROVISIONALLY instead of hiding all imported values.
        # Never add report versions together; an explicit link still wins.
        snapshot=reports[0]
    provisional=bool(len(reports)>1 and not (entry and entry.final_report_id))
    item={'group_id':group.id,'group':group.name,'service_date':day.isoformat(),
          'before_count':entry.before_count if entry else None,
          'after_count':entry.after_count if entry else None,
          'revision':entry.revision if entry else 0,
          'report_id':snapshot.id if snapshot else None,
          'report_count':len(reports),'provisional':provisional,'selection_source':('provisional_latest' if provisional else ('explicit' if entry and entry.final_report_id else 'single' if snapshot else 'none')),
          'no_shows':snapshot.no_shows if snapshot else None,
          'near_miss':snapshot.near_miss if snapshot else None,
          'late':snapshot.late if snapshot else None,
          'status':'Pending','reason':'','required':None,'actual':None,'shortage':None,
          'roles':[]}
    # Source metrics are report facts. They must appear even when the
    # administrator has not configured a staffing requirement yet.
    if snapshot:
        item.update(report_id=snapshot.id, no_shows=snapshot.no_shows,
                    near_miss=snapshot.near_miss, late=snapshot.late)
    if not plan:
        item['reason']='No staffing plan effective for this service date'
        return item
    item['required'] = sum(getattr(plan,x) for x in ROLES)
    if not snapshot:
        item['reason']='Choose final attendance report' if len(reports)>1 or (entry and entry.final_report_id) else 'Awaiting final attendance'
        return item
    missing=[LABELS[k] for k in ROLES if getattr(plan,k)>0 and getattr(snapshot,k) is None]
    if missing:
        item['reason']='Missing actual staffing by role: '+', '.join(missing)
        return item
    items=[]
    for k in ROLES:
        required=getattr(plan,k)
        actual=getattr(snapshot,k) or 0
        items.append({'role':LABELS[k], 'key':k,'required':required,'actual':actual,
                     'shortage':max(0,required-actual),'surplus':max(0,actual-required)})
    item.update(roles=items,actual=sum(x['actual'] for x in items),
                shortage=sum(x['shortage'] for x in items),
                status='Provisional' if provisional else 'Complete' if entry and entry.before_count is not None and entry.after_count is not None else 'Attendance',
                reason='Both change counts recorded' if entry and entry.before_count is not None and entry.after_count is not None else 'Awaiting one or both change counts')
    return item

def load_scope(db, start, end, group_id=None):
    """Bounded query count; retain snapshot ordering and effective-date rules."""
    groups_q=select(Group).order_by(Group.name)
    if group_id: groups_q=groups_q.where(Group.id==group_id)
    group_map={g.id:g for g in db.scalars(groups_q).all()}
    if not group_map: return [], {}, []
    entries_q=select(ChangeEntry).where(ChangeEntry.service_date.between(start,end))
    reports_q=select(Attendance).where(Attendance.service_date.between(start,end)).order_by(Attendance.event_at.desc(),Attendance.id.desc())
    plans_q=select(StaffingPlan).where(StaffingPlan.effective_from<=end).order_by(StaffingPlan.effective_from,StaffingPlan.id)
    if group_id:
        entries_q=entries_q.where(ChangeEntry.group_id==group_id)
        reports_q=reports_q.where(Attendance.group_id==group_id)
        plans_q=plans_q.where(StaffingPlan.group_id==group_id)
    entries={(e.group_id,e.service_date):e for e in db.scalars(entries_q).all()}
    reports=db.scalars(reports_q).all()
    by_key=defaultdict(list)
    for r in reports: by_key[(r.group_id,r.service_date)].append(r)
    plans=defaultdict(list); dates=defaultdict(list)
    for plan in db.scalars(plans_q).all():
        plans[plan.group_id].append(plan); dates[plan.group_id].append(plan.effective_from)
    rows=[]
    for g,day in sorted((k for k in entries.keys()|by_key.keys() if k[0] in group_map),key=lambda k:(k[1],group_map[k[0]].name)):
        idx=bisect_right(dates[g],day)-1
        plan=plans[g][idx] if idx>=0 else None
        rows.append(calculate_loaded(group_map[g],day,plan,entries.get((g,day)),by_key.get((g,day),[])))
    return rows,group_map,reports

def scope_rows(db, start, end, group_id=None):
    return load_scope(db,start,end,group_id)[0]

def dashboard(db,start,end,group_id=None):
    rows,group_map,reports=load_scope(db,start,end,group_id)
    groups={g.id:g.name for g in group_map.values() if g.active}
    all_group_stats=defaultdict(lambda:{'group':'','before':0,'after':0,'shortage':0,'near_miss':0,'late':0,'no_shows':0,'pending':0,'reports':0})
    by_day=defaultdict(lambda:{'day':'','near_miss':0,'late':0,'shortage':0,'before':0,'after':0})
    by_role={k:0 for k in ROLES}; known={'before':0,'after':0,'shortage':0,'no_shows':0}
    for row in rows:
        st=all_group_stats[row['group_id']];st['group']=row['group']
        day=by_day[row['service_date']];day['day']=row['service_date']
        for field,out in [('before_count','before'),('after_count','after'),('shortage','shortage'),('no_shows','no_shows')]:
            if row[field] is not None:
                val=row[field];st[out]+=val;
                if out!='no_shows':day[out]+=val
                known[out]+=1
        if row['shortage'] is None or row['provisional']: st['pending']+=1
        if row['report_id'] is not None:
            st['reports']+=1
            for field in ('near_miss','late'):
                v=row[field] or 0;st[field]+=v;day[field]+=v
            for x in row['roles']:by_role[x['key']]+=x['shortage']
    attendance_by_group=defaultdict(lambda:{k:0 for k in ROLES})
    miss_share=defaultdict(int)
    all_by_role={k:0 for k in ROLES}
    # Aggregate ONE selected snapshot per group/service date. When there is
    # no explicit final selection, the latest report may be shown provisionally.
    # Versions are never added together, and provisional rows remain flagged.
    report_by_id={r.id:r for r in reports}
    for row in rows:
        r=report_by_id.get(row['report_id'])
        if r is None:continue
        gn=groups.get(r.group_id)
        if not gn:continue
        for k in ROLES:
            v=getattr(r,k) or 0
            attendance_by_group[gn][k]+=v;all_by_role[k]+=v
        if r.near_miss is not None:miss_share[gn]+=r.near_miss
    totals={key:sum(x[key] for x in all_group_stats.values()) for key in ('before','after','shortage','near_miss','late','no_shows','pending')}
    totals.update(groups=len(groups),attendance_reports=len(reports),
                  provisional=sum(bool(r['provisional']) for r in rows),
                  entries=len(rows),known=known,
                  pending=totals['pending'])
    return {'start':start.isoformat(),'end':end.isoformat(),'totals':totals,
        'groups':sorted(all_group_stats.values(),key=lambda a:(-a['shortage'],a['group'])),
        'rows':rows,'daily':sorted(by_day.values(),key=lambda a:a['day']),
        'workforce_allocation':[{'name':LABELS[k],'value':all_by_role[k]} for k in ROLES],
        'near_miss_share':[{'name':name,'value':n} for name,n in sorted(miss_share.items(),key=lambda a:-a[1]) if n>0],
        'gang_attendance':[{'group':name,**v} for name,v in sorted(attendance_by_group.items())],
        'shortage_by_role':[{'name':LABELS[k],'value':by_role[k]} for k in ROLES]}
