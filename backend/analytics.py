"""Deterministic, read-only team-level analytical intelligence.
Historical forecast is a same-weekday mean baseline, not a trained model.
No employee-level scoring or safety approvals. Missing/provisional rows excluded.
"""
from collections import defaultdict
from datetime import date, timedelta
from statistics import mean, median
from sqlalchemy import select, func
from fastapi import HTTPException
from .models import Group, Attendance, ChangeEntry
from .logic import scope_rows

METRICS=('shortage','no_shows','late','near_miss','before_count','after_count')
FORECAST_METRICS=('shortage','no_shows','late')

def analyze(db,start,end,group_id=None):
    if end<start or end>date.today() or (end-start).days>92 or start<date(1900,1,1):
        raise HTTPException(422,'Select a historical range of up to 93 days.')
    groups=db.scalars(select(Group).where(*([Group.id==group_id] if group_id else [Group.active.is_(True)])).order_by(Group.id)).all()
    if group_id and not groups: raise HTTPException(422,'Unknown operational team.')
    if len(groups)>60: raise HTTPException(422,'Select one team for analytical intelligence when more than 60 teams are active.')
    ids={g.id for g in groups}; days=(end-start).days+1
    for model in (Attendance,ChangeEntry):
        # scope_rows historically reads the complete period before filtering.
        count=db.scalar(select(func.count()).select_from(model).where(model.service_date>=start,model.service_date<=end)) or 0
        if count>10000: raise HTTPException(422,'Too many records for analytical intelligence. Select a shorter period.')
    rows=scope_rows(db,start,end,group_id)
    recorded={(r['group_id'],date.fromisoformat(r['service_date'])):r for r in rows if r['group_id'] in ids and not r['provisional']}
    expected=len(ids)*days
    team_metrics=[]; daily={k:{} for k in METRICS}; out={}
    def metric(g,d,k):
        row=recorded.get((g,d)); return row.get(k) if row else None
    for g in groups:
        vals={}
        for k in METRICS:
            known=[v for i in range(days) if (v:=metric(g.id,start+timedelta(days=i),k)) is not None]
            vals[k]={'total':sum(known) if known else None,'known_days':len(known),'per_recorded_day':round(mean(known),3) if known else None}
        team_metrics.append({'group_id':g.id,'team':g.name,'metrics':vals})
    for k in METRICS:
        for i in range(days):
            d=start+timedelta(days=i); vals=[metric(g,d,k) for g in ids]
            daily[k][d]=sum(vals) if vals and all(v is not None for v in vals) else None
        known=sum(t['metrics'][k]['known_days'] for t in team_metrics)
        values=[t['metrics'][k]['total'] for t in team_metrics if t['metrics'][k]['total'] is not None]
        out[k]={'total':sum(values) if values else None,'known_group_days':known,'expected_group_days':expected,'coverage_pct':round(known*100/expected,1) if expected else None}
    forecasts={}; anomalies=[]; trends={}
    for k in METRICS:
        series=daily[k]
        recent=[series[end-timedelta(days=i)] for i in range(7) if end-timedelta(days=i) in series]
        previous=[series[end-timedelta(days=i)] for i in range(7,14) if end-timedelta(days=i) in series]
        valid=len(recent)==len(previous)==7 and all(x is not None for x in recent+previous)
        a=sum(recent) if valid else None;b=sum(previous) if valid else None
        trends[k]={'latest_7d':a,'preceding_7d':b,'change':a-b if valid else None,'percent_change':round((a-b)*100/b,1) if valid and b else None}
        # Same weekday comparison against earlier fully observed days; conservative minimum.
        for d in sorted(series)[-7:]:
            v=series[d]; history=[x for h,x in series.items() if h<d and h.weekday()==d.weekday() and x is not None][-8:]
            if v is None or len(history)<4:continue
            med=median(history); mad=median(abs(x-med) for x in history)
            threshold=med+max(3,3*1.4826*mad)
            if v>threshold:anomalies.append({'metric':k,'date':d.isoformat(),'value':v,'weekday_median':med,'threshold':round(threshold,2),'samples':len(history)})
        if k not in FORECAST_METRICS:continue
        predictions=[]
        for i in range(1,8):
            target=end+timedelta(days=i); hist=[x for h,x in series.items() if h.weekday()==target.weekday() and x is not None][-8:]
            predictions.append({'date':target.isoformat(),'estimate':round(mean(hist),2) if len(hist)>=4 else None,'observed_min':min(hist) if len(hist)>=4 else None,'observed_max':max(hist) if len(hist)>=4 else None,'samples':len(hist)})
        # Rolling-origin error, using only preceding same-weekday data (no leakage).
        errors=[]
        for d,v in series.items():
            hist=[x for h,x in series.items() if h<d and h.weekday()==d.weekday() and x is not None][-8:]
            if v is not None and len(hist)>=4:errors.append(abs(v-mean(hist)))
        forecasts[k]={'daily':predictions,'seven_day_estimate':round(sum(p['estimate'] for p in predictions),2) if all(p['estimate'] is not None for p in predictions) else None,'backtest_mae':round(mean(errors),2) if errors else None,'backtest_days':len(errors)}
    # Restrict ranking to equal full coverage. No worker-level scores.
    ranking={k:sorted([{'team':t['team'],'total':t['metrics'][k]['total'],'per_day':t['metrics'][k]['per_recorded_day']} for t in team_metrics if t['metrics'][k]['known_days']==days],key=lambda x:(-x['total'],x['team']))[:10] for k in METRICS}
    return {'start':start.isoformat(),'end':end.isoformat(),'group_id':group_id,'active_teams_in_scope':len(ids),'metrics':out,'trends':trends,'rankings':ranking,'anomalies':sorted(anomalies,key=lambda a:(a['date'],a['metric']),reverse=True)[:20],'forecasts':forecasts,'method':'Same-weekday mean of up to eight complete earlier observations; minimum four per weekday. Observed min/max are descriptive, not confidence intervals. Rolling-origin MAE is historical, not a guarantee. Recent anomaly threshold = median + max(3, 3 × 1.4826 × MAD). Only complete group-days are used for daily trends and forecasts; missing and provisional data are excluded. Rankings require full selected-period coverage. Near-miss reporting is not a measure of actual safety. Forecast dates follow selected end; historical forecasts are simulations. No employee-level decisions.'}

def compact_facts(result):
    # Bounded input for smaller local LLMs, while the full evidence is available in the UI.
    return {'start':result['start'],'end':result['end'],'metrics':result['metrics'],'trends':result['trends'],'rankings':{k:v[:3] for k,v in result['rankings'].items()},'anomalies':result['anomalies'][:6],'forecasts':{k:{'seven_day_estimate':v['seven_day_estimate'],'backtest_mae':v['backtest_mae'],'backtest_days':v['backtest_days']} for k,v in result['forecasts'].items()},'method':result['method']}
