"""RailOps executive briefing from the saved dashboard snapshot. No invented metrics."""
from datetime import date,datetime,timedelta,timezone
from collections import defaultdict
from html import escape
from pathlib import Path
from io import BytesIO
from base64 import b64encode
from threading import RLock
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak, KeepTogether
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.ticker import MaxNLocator
import math

NAVY='#101f33'; RED='#c90025'; AMBER='#a56815'; BLUE='#2969b2'; TEAL='#087e72'; GREY='#63748a'
PALETTE=[RED,BLUE,TEAL,AMBER,'#7064b4','#8c6279','#527c83','#8993a0']
FIELDS=[('before_count','Changes before 15:00'),('after_count','Changes after 15:00'),('no_shows','Reported no-shows'),('shortage','Staffing shortfalls'),('near_miss','Reported near misses'),('late','Reported lateness')]
LOCK=RLock()
def known(rows,key):
    vals=[r.get(key) for r in rows if r.get(key) is not None];return (sum(vals) if vals else None,len(vals))
def fmt(v):return 'Not reported' if v is None else f'{v:,}'
def summarise(d):
    rows=d['rows']; groups=defaultdict(list)
    for r in rows:groups[r['group']].append(r)
    counts={k:known(rows,k) for k,_ in FIELDS}
    snapshots=sum(r.get('report_id') is not None for r in rows)
    pending=sum(r.get('pending', r.get('shortage') is None or r.get('provisional',False)) for r in rows)
    findings=[]
    for key,label in [('shortage','staffing shortfalls'),('near_miss','reported near misses'),('late','reported lateness')]:
        values=[(v,n) for n,rs in groups.items() if (v:=known(rs,key)[0]) is not None and v>0]
        if values:
            v,n=max(values);findings.append(f'{n} has the highest recorded {label} count ({v:,}). Review the underlying records and reporting coverage before comparing performance.')
    if pending:findings.append(f'{pending:,} recorded group-days have unavailable shortage calculations or provisional attendance. Resolve outstanding staffing plans or final-report selections.')
    if not rows:findings.append('No operational records were found for this selection. Confirm filters and data ingestion before drawing conclusions.')
    elif not findings:findings.append('No positive counts were identified in the selected shortfall, near-miss and lateness metrics; incomplete reporting may limit this conclusion.')
    return rows,groups,counts,snapshots,pending,findings

def chart(d,kind,groups):
    pie=kind in ('workforce','shortage_roles','near_share'); fig=Figure(figsize=(6.8,2.65 if pie else 3.1),dpi=150,facecolor='white');FigureCanvasAgg(fig)
    ax=fig.add_subplot(111);ax.set_facecolor('white')
    if pie:
        key={'workforce':'workforce_allocation','shortage_roles':'shortage_by_role','near_share':'near_miss_share'}[kind]
        items=[(str(x['name']),x['value']) for x in d.get(key,[]) if x['value']>0]
        if len(items)>7:items=items[:6]+[('Other',sum(v for _,v in items[6:]))]
        if items:
            total=sum(v for _,v in items); wedges,_=ax.pie([v for _,v in items],startangle=90,colors=PALETTE[:len(items)],wedgeprops={'edgecolor':'white','linewidth':1});ax.set_aspect('equal');ax.legend(wedges,[f'{n[:34]}: {v:,} ({v/total:.1%})' for n,v in items],loc='center left',bbox_to_anchor=(1.02,.5),fontsize=8,frameon=False);fig.subplots_adjust(left=.06,right=.60,top=.96,bottom=.04)
        else:ax.axis('off');ax.text(.5,.5,'No positive recorded values',ha='center',va='center',transform=ax.transAxes,color=GREY)
    elif kind in ('safety','changes'):
        fields=[('near_miss','Near misses',RED),('late','Late reports',AMBER)] if kind=='safety' else [('before_count','Before 15:00',BLUE),('after_count','After 15:00',AMBER),('shortage','Staffing shortfalls',RED),('no_shows','No-shows',TEAL)]
        start=date.fromisoformat(d['start']);end=date.fromisoformat(d['end']);days=[start+timedelta(days=i) for i in range((end-start).days+1)];by=defaultdict(list)
        for r in d['rows']:by[r['service_date']].append(r)
        any_known=False
        for key,label,col in fields:
            pairs=[(i,v) for i,day in enumerate(days) if (v:=known(by[day.isoformat()],key)[0]) is not None]
            if not pairs:continue
            any_known=True;ax.plot([i for i,_ in pairs],[v for _,v in pairs],'o',ms=3,color=col,label=label)
            for (i,v),(j,w) in zip(pairs,pairs[1:]):ax.plot([i,j],[v,w],'-' if j==i+1 else '--',lw=1.4,color=col)
        if any_known:
            ticks=sorted(set([0,len(days)-1]+list(range(0,len(days),max(1,math.ceil(len(days)/7))))));ax.set_xticks(ticks,[days[i].strftime('%d %b') for i in ticks],rotation=25,ha='right');ax.legend(fontsize=7,frameon=False,loc='upper left',bbox_to_anchor=(0,1.22),ncol=2);ax.set_ylabel('Recorded count',fontsize=8)
        else:ax.text(.5,.5,'No reported observations',ha='center',va='center',transform=ax.transAxes,color=GREY);ax.set_xticks([])
    else:
        if kind=='attendance':
            items=sorted(d.get('gang_attendance',[]),key=lambda r:-sum(r.get(k,0) for k in ('t002_t003','pwt','spl','pl')))[:10][::-1];left=[0]*len(items);names=[r['group'][:30] for r in items]
            for i,(key,label) in enumerate([('t002_t003','T002/T003'),('pwt','PWT'),('spl','SPL'),('pl','PL')]):
                vals=[r.get(key,0) for r in items];ax.barh(names,vals,left=left,color=PALETTE[i],label=label,height=.64);left=[a+b for a,b in zip(left,vals)]
            if items:ax.legend(loc='upper left',bbox_to_anchor=(0,1.22),ncol=4,fontsize=7,frameon=False)
            ax.set_xlabel('Reported staffing counts across selected days',fontsize=8)
        else:
            items=sorted([(n,v) for n,rs in groups.items() if (v:=known(rs,'shortage')[0]) is not None],key=lambda x:-x[1])[:10][::-1]
            if items:ax.barh([n[:30] for n,_ in items],[v for _,v in items],color=RED,height=.62)
            ax.set_xlabel('Calculated staffing shortfalls',fontsize=8)
        if not items:ax.text(.5,.5,'No reported observations',ha='center',va='center',transform=ax.transAxes,color=GREY)
    if not pie:
        ax.spines[['top','right']].set_visible(False);ax.spines[['left','bottom']].set_color('#cdd5df');ax.tick_params(labelsize=8,colors=NAVY);ax.grid(axis='y' if kind in ('safety','changes') else 'x',alpha=.15);ax.set_axisbelow(True)
        if kind in ('safety','changes'):ax.set_ylim(bottom=0);ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        else:ax.xaxis.set_major_locator(MaxNLocator(integer=True))
        fig.tight_layout(pad=1.3)
    out=BytesIO();fig.savefig(out,format='png',dpi=150);return out.getvalue()

CHAPTERS=[('Workforce and resource allocation',[('attendance','Gang-wise attendance - top 10 by reported staffing','Counts across reported service days, not unique employees.'),('workforce','Workforce composition','Share of reported role-level staffing counts.')]),('Staffing exceptions and operational continuity',[('changes','Daily changes, no-shows and shortfalls','Dashed segments bridge unreported dates; they do not infer values.'),('shortage','Staffing shortfalls by group - top 10','Explicit reported totals take precedence; otherwise role-level deficits are calculated without offsetting surpluses.')]),('Safety reporting',[('safety','Daily near misses and late reports','Distinct series; dashed segments bridge missing observations.'),('near_share','Near-miss distribution by group','Recorded counts, not risk-adjusted incident rates.')]),('Role-level staffing pressure',[('shortage_roles','Staffing shortfalls by role','Calculated role-level shortfalls only; reported totals without role detail are excluded from this breakdown.')])]

def pdf_bytes(d):
    rows,groups,counts,snapshots,pending,findings=summarise(d);out=BytesIO();doc=SimpleDocTemplate(out,pagesize=A4,leftMargin=37,rightMargin=37,topMargin=49,bottomMargin=43)
    ss=getSampleStyleSheet();ss.add(ParagraphStyle(name='BoardTitle',fontName='Helvetica-Bold',fontSize=27,leading=31,textColor=colors.HexColor(NAVY),spaceAfter=12));ss.add(ParagraphStyle(name='BoardH',fontName='Helvetica-Bold',fontSize=17,leading=21,textColor=colors.HexColor(NAVY),spaceAfter=9));ss.add(ParagraphStyle(name='BoardSmall',fontSize=9,leading=13,textColor=colors.HexColor(GREY),spaceAfter=7));ss.add(ParagraphStyle(name='BoardText',fontSize=10,leading=14,textColor=colors.HexColor(NAVY),spaceAfter=8));ss.add(ParagraphStyle(name='BoardCell',fontSize=8,leading=10,textColor=colors.HexColor(NAVY)));ss.add(ParagraphStyle(name='BoardHead',parent=ss['BoardCell'],fontName='Helvetica-Bold',textColor=colors.white))
    def P(t,style='BoardText'):return Paragraph(escape(str(t)),ss[style])
    def table(head,body,widths):
        data=[[P(x,'BoardHead') for x in head]]+[[P(x,'BoardCell') for x in r] for r in body];t=Table(data,colWidths=widths,repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor(NAVY)),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f1f4f7')]),('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7),('LINEBELOW',(0,-1),(-1,-1),.5,colors.HexColor('#d0dae4'))]));return t
    story=[P('Executive operational review','BoardTitle'),P(f"Reporting period: {d['start']} to {d['end']} | Generated {datetime.now(timezone.utc):%d %b %Y %H:%M UTC}",'BoardSmall'),P(f"Scope: {d['totals']['groups']} active groups in selection; {len(groups)} groups with saved records. Internal management information."),P('01  |  Executive scorecard','BoardH')]
    body=[['Attendance report versions',fmt(d['totals']['attendance_reports']),'Saved report records, including revisions'],['Selected attendance snapshots',fmt(snapshots),'One selected snapshot per group-day']]+[[label,fmt(counts[k][0]),f'{counts[k][1]:,} group-days with a recorded value'] for k,label in FIELDS]+[['Pending or provisional group-days',fmt(pending),f'Of {len(rows):,} group-days with records']]
    story += [table(['Measure','Value','Coverage / definition'],body,[180,90,251]),Spacer(1,14),P('Management attention','BoardH')]+[P('• '+x) for x in findings]+[P('Missing observations are not zero. The figures reflect the selected saved records, including provisional selections; no comparable prior-period claim is made.','BoardSmall')]
    for idx,(heading,charts) in enumerate(CHAPTERS,2):
        story += [PageBreak(),P(f'{idx:02d}  |  {heading}','BoardH')]
        for kind,title,caption in charts:
            with LOCK:blob=chart(d,kind,groups)
            from PIL import Image as PILImage
            w,h=PILImage.open(BytesIO(blob)).size;wid=510;hei=wid*h/w
            story.append(KeepTogether([P(title,'BoardText'),Image(BytesIO(blob),width=wid,height=hei),P(caption,'BoardSmall'),Spacer(1,7)]))
        if idx==5:story += [P('Management action'),P('Validate staffing requirements and actual attendance for the groups showing the largest role-level shortfalls. Review confirmed exceptions before reallocating resources.')]
    story += [PageBreak(),P('06  |  Group-level performance register','BoardH'),P('All groups with saved records in the selected period. Values are recorded totals, not exposure-adjusted rates.','BoardSmall')]
    data=[]
    for n,rs in sorted(groups.items(),key=lambda a:(-(known(a[1],'shortage')[0] or 0),a[0])):
        data.append([n]+[fmt(known(rs,k)[0]) for k,_ in FIELDS]+[str(sum(r.get('pending', r.get('shortage') is None or r.get('provisional',False)) for r in rs))])
    story.append(table(['Group','Before 15:00','After 15:00','No-shows','Shortfalls','Near misses','Late','Pending'],data or [['No records']+['-']*7],[126,57,57,57,57,57,55,55]));story += [Spacer(1,15),P('07  |  Data quality and interpretation','BoardH'),P(f"Recorded group-days: {len(rows):,}. Provisional attendance selections: {d['totals'].get('provisional',0):,}. The report counts submitted versions separately from selected snapshots."),P('Shortfalls use explicit reported totals when available, otherwise calculated role deficits against the effective plan. Disagreements are flagged; unknown values are excluded. Multiple submissions are not added together. Near-miss reporting volume is not an incident rate. Missing group-days outside saved records are not counted as pending; no scheduled reporting denominator is assumed.'),P('Use the CSV exception register for individual service-date records and source statuses.')]
    def page(c,doc):
        c.setFillColor(colors.HexColor(RED));c.rect(37,A4[1]-30,38,4,fill=1,stroke=0);c.setFillColor(colors.HexColor(NAVY));c.setFont('Helvetica-Bold',9);c.drawString(84,A4[1]-30,'RailOps Intelligence');c.setStrokeColor(colors.HexColor('#d2dce7'));c.line(37,32,A4[0]-37,32);c.setFont('Helvetica',8);c.setFillColor(colors.HexColor(GREY));c.drawString(37,20,'Internal management information');c.drawRightString(A4[0]-37,20,f'Page {doc.page}')
    doc.build(story,onFirstPage=page,onLaterPages=page);return out.getvalue()

def html_bytes(d):
    rows,groups,counts,snapshots,pending,findings=summarise(d);e=lambda v:escape(str(v));html='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>RailOps Intelligence | Executive review</title><style>body{font:15px/1.55 system-ui,sans-serif;color:#101f33;background:#f3f5f8;margin:0}main{max-width:1150px;margin:auto;padding:32px}section{background:white;border:1px solid #dce3eb;border-radius:10px;padding:22px;margin:16px 0}h1{font-size:34px;margin:12px 0}h2{font-size:23px;border-left:4px solid #c90025;padding-left:12px}h3{font-size:17px}.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}.kpi{border:1px solid #dce3eb;border-left:4px solid #c90025;padding:12px;border-radius:6px}.kpi strong{display:block;font-size:26px}.kpi small,figcaption,.sub{color:#52647a}.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(400px,100%),1fr));gap:16px}figure{margin:0}img{max-width:100%;height:auto}table{width:100%;border-collapse:collapse}th,td{text-align:left;border-bottom:1px solid #dce3eb;padding:8px;vertical-align:top}th{background:#101f33;color:white}tr:nth-child(even){background:#f3f5f8}.scroll{overflow:auto}@media print{body{background:white}main{padding:0}section{break-inside:avoid}}</style></head><body><main><header><strong>RailOps Intelligence</strong><h1>Executive operational review</h1>'''
    html+=f'<p class="sub">{e(d["start"])} to {e(d["end"])} | Generated {datetime.now(timezone.utc):%d %b %Y %H:%M UTC} | Internal management information</p><p>Scope: {d["totals"]["groups"]} active groups in selection; {len(groups)} groups with saved records.</p></header><section><h2>Executive scorecard</h2><div class="kpis">'
    cards=[('Attendance report versions',d['totals']['attendance_reports'],'Includes revisions'),('Selected attendance snapshots',snapshots,'One per recorded group-day')]+[(label,counts[k][0],f'{counts[k][1]} group-days recorded') for k,label in FIELDS]+[('Pending or provisional group-days',pending,f'Of {len(rows)} recorded group-days')]
    html+=''.join(f'<div class="kpi">{e(l)}<strong>{e(fmt(v))}</strong><small>{e(c)}</small></div>' for l,v,c in cards)+'</div><h3>Management attention</h3><ul>'+''.join('<li>'+e(x)+'</li>' for x in findings)+'</ul></section>'
    for heading,charts in CHAPTERS:
        html+=f'<section><h2>{e(heading)}</h2><div class="charts">'
        for kind,title,caption in charts:
            with LOCK:blob=chart(d,kind,groups)
            html+=f'<figure><h3>{e(title)}</h3><img alt="{e(title)}" src="data:image/png;base64,{b64encode(blob).decode()}"><figcaption>{e(caption)}</figcaption></figure>'
        html+='</div></section>'
    html+='<section><h2>Group-level performance register</h2><div class="scroll"><table><thead><tr>'+''.join('<th>'+e(x)+'</th>' for x in ['Group']+[l for _,l in FIELDS]+['Pending'])+'</tr></thead><tbody>'
    for n,rs in sorted(groups.items()):html+='<tr>'+''.join('<td>'+e(x)+'</td>' for x in [n]+[fmt(known(rs,k)[0]) for k,_ in FIELDS]+[sum(r.get('pending', r.get('shortage') is None or r.get('provisional',False)) for r in rs)])+'</tr>'
    html+='</tbody></table></div><h2>Data quality and interpretation</h2><p>Missing observations remain unknown, not zero. Explicit shortage totals take precedence over calculated role deficits; disagreements are flagged. Provisional attendance is included and flagged. Near-miss counts are not exposure-adjusted rates. No scheduled reporting denominator or prior-period comparison is assumed.</p></section><section><h2>Detailed exception register</h2><div class="scroll"><table><thead><tr>'
    fields=[('service_date','Date'),('group','Group')]+FIELDS+[('required','Required'),('actual','Present'),('reported_shortage','Reported shortfall'),('calculated_shortage','Calculated shortfall'),('shortage_source','Shortfall source'),('status','Status'),('reason','Reason')];html+=''.join('<th>'+e(l)+'</th>' for _,l in fields)+'</tr></thead><tbody>'
    for r in rows:html+='<tr>'+''.join('<td>'+e('Not reported' if r.get(k) is None else r[k])+'</td>' for k,_ in fields)+'</tr>'
    return (html+'</tbody></table></div></section></main></body></html>').encode('utf-8')
