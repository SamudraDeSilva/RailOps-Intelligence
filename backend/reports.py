"""Self-contained board reports generated from real database aggregates."""
from datetime import datetime, timezone
from html import escape
import csv, io, json
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, KeepTogether
from reportlab.lib.colors import HexColor, white
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.enums import TA_CENTER
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4

NAVY='#101A29';CYAN='#2969B2';GREEN='#087E72';PURPLE='#A93460';RED='#BD343E'
AMBER='#A56815'
CATEGORICAL=['#087E72','#3774B7','#7064B4','#657B94','#98711F','#527C83','#8475A0','#A65D90']
HTML_CATEGORICAL=['#50C5B3','#83B3F0','#B2A9ED','#A1B2C5','#D5B478','#78A8A6','#9D9ED0','#D4A5CC']

def _chart_png(data, kind):
    """Render charts from calculated report data, not stored screenshots."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(7.4,3.1),dpi=130)
    fig.patch.set_facecolor('white')
    if kind=='exceptions':
        items=data['groups'][:9][::-1]
        names=[r['group'][:20] for r in items]
        left=[0]*len(items)
        for field,color in [('before',CYAN),('after',AMBER),('no_shows',PURPLE),('shortage',RED)]:
            nums=[r[field] for r in items]
            ax.barh(names,nums,left=left,label={'before':'Before 15:00','after':'After 15:00','no_shows':'No-shows','shortage':'Shortages'}[field],color=color,height=.64)
            left=[a+b for a,b in zip(left,nums)]
        ax.legend(loc='upper center',bbox_to_anchor=(.5,1.20),ncol=4,frameon=False,fontsize=7)
        ax.set_xlabel('Recorded events and shortages',fontsize=8)
    elif kind=='attendance':
        items=data['gang_attendance'][:9][::-1]
        names=[r['group'][:20] for r in items]
        left=[0]*len(items)
        for field,color,label in [(key,CATEGORICAL[i],label) for i,(key,label) in enumerate([('t002_t003','T002/T003'),('pwt','PWT'),('spl','SPL'),('pl','PL')])]:
            nums=[r[field] for r in items]
            ax.barh(names,nums,left=left,color=color,height=.65,label=label)
            left=[a+b for a,b in zip(left,nums)]
        ax.legend(loc='upper center',bbox_to_anchor=(.5,1.20),ncol=4,frameon=False,fontsize=7)
        ax.set_xlabel('Reported staffing (counts)',fontsize=8)
    elif kind in ('workforce','near_miss'):
        items=[(x['name'],x['value']) for x in (data['workforce_allocation'] if kind=='workforce' else data['near_miss_share']) if x['value']>0]
        if len(items)>7:items=items[:6]+[('Other groups',sum(v for _,v in items[6:]))]
        if items:
            values=[x[1] for x in items]
            wedges,_=ax.pie(values,startangle=90,colors=[('#718096' if n=='Other groups' else CATEGORICAL[i%len(CATEGORICAL)]) for i,(n,v) in enumerate(items)],wedgeprops={'width':.38,'edgecolor':'white'})
            ax.legend(wedges,[f'{n} ({v})' for n,v in items],loc='center left',bbox_to_anchor=(.91,.5),frameon=False,fontsize=8)
        else:
            ax.text(.5,.5,'No reported data',ha='center',va='center',transform=ax.transAxes)
    ax.spines[['top','right']].set_visible(False) if kind not in ('workforce','near_miss') else None
    if kind in ('exceptions','attendance'):
        ax.grid(axis='x',alpha=.15)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=8)
    fig.tight_layout(pad=1.4)
    output=io.BytesIO();fig.savefig(output,format='png',bbox_inches='tight',dpi=130);plt.close(fig)
    output.seek(0);return output

def _html_donut(items):
    import math
    present=[x for x in items if x['value']>0]
    total=sum(x['value'] for x in present)
    if len(present)>7:
        present=present[:6]+[{'name':'Other groups','value':sum(x['value'] for x in present[6:])}]
    if not total:return '<p class="sub">No reported values for this chart.</p>'
    circ=2*math.pi*64;off=0;shapes=''
    colours=[('#8593A3' if x['name']=='Other groups' else HTML_CATEGORICAL[i%len(HTML_CATEGORICAL)]) for i,x in enumerate(present)]
    for i,x in enumerate(present):
        portion=x['value']/total*circ
        shapes+=f'<circle cx="85" cy="85" r="64" fill="none" stroke="{colours[i%len(colours)]}" stroke-width="24" stroke-dasharray="{portion:.2f} {circ-portion:.2f}" stroke-dashoffset="{-off:.2f}" transform="rotate(-90 85 85)" />'
        off+=portion
    legend=''.join(f'<span style="display:inline-block;margin:5px 12px 5px 0"><i style="display:inline-block;width:9px;height:9px;background:{colours[i%len(colours)]};margin-right:5px"></i>{escape(x["name"])}: {x["value"]}</span>' for i,x in enumerate(present))
    return f'<div style="display:flex;align-items:center;flex-wrap:wrap;gap:20px"><svg width="170" height="170" viewBox="0 0 170 170" role="img" aria-label="Distribution chart">{shapes}</svg><div>{legend}</div></div>'


def _txt(x):return 'Not reported' if x is None else str(x)
def safe_csv_value(x):
    s='' if x is None else str(x)
    if s and s.lstrip().startswith(('=','+','-','@')):return "'"+s
    return s

def csv_bytes(data):
    out=io.StringIO();fields=['service_date','group','before_count','after_count','no_shows','required','actual','shortage','status','reason','reported_shortage','calculated_shortage','shortage_source','shortage_conflict']
    writer=csv.DictWriter(out,fieldnames=fields,extrasaction='ignore');writer.writeheader()
    for row in data['rows']:
        writer.writerow({x:safe_csv_value(row.get(x)) for x in fields})
    return out.getvalue().encode('utf-8-sig')

def html_bytes(data):
    # No external scripts: viewable offline, no customer data sent to CDN services.
    t=data['totals']; rows=data['rows'];groups=data['groups'];generated=datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    def strip(t):return escape(str(t))
    cards=''.join(f'<div class="k"><small>{strip(lbl)}</small><strong>{strip(v)}</strong></div>' for lbl,v in [
        ('Groups',t['groups']),('Attendance reports',t['attendance_reports']),('Provisional group-days',t.get('provisional',0)),('Changes before 15:00',t['before']),('Changes after 15:00',t['after']),('Reported no-shows',t['no_shows']),('Staffing shortage',t['shortage']),('Pending group-days',t['pending']),('Near misses reported',t['near_miss'])])
    def bars(items,title,key):
        maximum=max([x.get(key,0) for x in items] or [1]) or 1
        return '<section><h2>'+strip(title)+'</h2><div style="max-height:680px;overflow-y:auto">'+''.join('<div class="bar"><span>'+strip(x.get('group',''))+'</span><div><i style="width:'+str(max(0,round(100*x.get(key,0)/maximum)))+'%"></i></div><b>'+strip(x.get(key,0))+'</b></div>' for x in items)+'</div></section>'
    table_rows=''.join('<tr>'+''.join('<td>'+strip(_txt(row.get(k)))+'</td>' for k in ('service_date','group','before_count','after_count','no_shows','required','actual','shortage','status'))+'</tr>' for row in rows)
    c='''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RailOps Intelligence - Executive Report</title><style>body{font:14px system-ui;background:#0b1424;color:#eaf2fd;margin:0}main{max-width:1260px;margin:auto;padding:32px}h1{font-size:30px}h2{font-size:19px;color:#dbeafe}.sub{color:#98adc4}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(175px,1fr));gap:12px}.k,section{background:#15243a;border:1px solid #304158;border-radius:12px;padding:16px}.k small{color:#9cb0c8;display:block}.k strong{display:block;font-size:27px;margin-top:9px}section{margin-top:18px}.bar{display:flex;gap:10px;align-items:center;margin:9px 0}.bar span{width:170px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.bar div{background:#293d55;height:14px;border-radius:8px;flex:1}.bar i{background:#83b3f0;height:100%;display:block;border-radius:8px}.bar b{width:40px;text-align:right}table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:8px;text-align:left;border-bottom:1px solid #33465e}th{color:#a7bbd6}a{color:#7dd3fc}@media print{body{background:white;color:#111}section,.k{background:#f7f9fc;border-color:#ddd}.sub,th{color:#333}.k small{color:#555}}</style></head><body><main>'''
    c+=f'<h1>RailOps Intelligence - Executive report</h1><p class="sub">Period {data["start"]} to {data["end"]} | Generated {generated} | Source: saved operational records</p>'
    if t.get('provisional',0):
        c+=f'<p style="padding:12px;background:#543b12;color:#fff5d6;border-radius:8px"><strong>PROVISIONAL:</strong> {t["provisional"]} group/day(s) use the most recently received unconfirmed attendance. Confirm final source reports in Exceptions before treating totals as final.</p>'
    c+='<div class="cards">'+cards+'</div>'+bars(groups,'Group-wise staffing shortages','shortage')+bars(groups,'Changes before 15:00','before')+bars(groups,'Changes after 15:00','after')
    c+='<section><h2>Group-wise near-miss share</h2><p class="sub">Reported near-miss counts, not risk-adjusted incident rates.</p>'+_html_donut(data['near_miss_share'])+'</section>'
    attendance_rows=''
    roles=[('t002_t003',CYAN),('pwt',GREEN),('spl',PURPLE),('pl',RED)]
    cap=max([sum(r.get(key,0) for key,_ in roles) for r in data['gang_attendance']] or [1]) or 1
    for record in data['gang_attendance']:
        segments=''.join(f'<i title="{escape(key)}: {record.get(key,0)}" style="display:block;width:{100*record.get(key,0)/cap:.2f}%;height:16px;background:{colour}"></i>' for key,colour in roles)
        attendance_rows+='<div class="bar"><span>'+escape(record['group'])+'</span><div style="display:flex;overflow:hidden">'+segments+'</div><b>'+str(sum(record.get(key,0) for key,_ in roles))+'</b></div>'
    c+='<section><h2>Gang-wise attendance</h2><p class="sub">Stacked reported T002/T003, PWT, SPL and PL headcount across groups.</p><div style="max-height:700px;overflow-y:auto">'+(attendance_rows or '<p>No attendance reports.</p>')+'</div><p class="sub">T002/T003: cyan | PWT: teal | SPL: purple | PL: pink</p></section>'
    c+='<section><h2>Workforce allocation</h2>'+_html_donut(data['workforce_allocation'])+'</section>'
    c+='<section><h2>Exception register</h2><div style="overflow:auto"><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in ('Date','Group','Before 15:00','After 15:00','No-shows','Required','Present','Shortage','Status'))+'</tr></thead><tbody>'+table_rows+'</tbody></table></div></section>'
    c+='<p class="sub">Incomplete observations are marked as Not reported. A zero is only displayed when a source reported zero.</p></main></body></html>'
    return c.encode('utf-8')

def pdf_bytes(data):
    output=io.BytesIO();doc=SimpleDocTemplate(output,pagesize=A4,rightMargin=34,leftMargin=34,topMargin=34,bottomMargin=34)
    ss=getSampleStyleSheet(); ss.add(ParagraphStyle(name='OITitle',parent=ss['Title'],textColor=HexColor(NAVY),fontSize=22,spaceAfter=8))
    ss.add(ParagraphStyle(name='OISub',parent=ss['Normal'],fontSize=9,textColor=HexColor('#536A80'),spaceAfter=18))
    story=[Paragraph('RailOps Intelligence - Executive report',ss['OITitle']),Paragraph(f"{data['start']} to {data['end']} | Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",ss['OISub'])]
    t=data['totals']
    if t.get('provisional',0):
        story.append(Paragraph(f'PROVISIONAL: {t["provisional"]} group/day(s) use the latest unconfirmed attendance. Confirm the final report in Exceptions before relying on these totals.',ss['Normal']))
        story.append(Spacer(1,10))
    labels=[('Groups',t['groups']),('Attendance reports',t['attendance_reports']),('Provisional group-days',t.get('provisional',0)),('Before 15:00',t['before']),('After 15:00',t['after']),('Reported no-shows',t['no_shows']),('Staff shortages',t['shortage']),('Pending group-days',t['pending']),('Near misses',t['near_miss'])]
    cells=[[Paragraph(str(l),ss['Normal']),Paragraph(str(v),ss['Heading2'])] for l,v in labels]
    tab=Table(cells,colWidths=[300,190]);tab.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),HexColor('#ECF4FC')),('BOX',(0,0),(-1,-1),.4,HexColor('#D1DAE7')),('INNERGRID',(0,0),(-1,-1),.3,HexColor('#D1DAE7')),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),10),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9)]));story+=[tab,Spacer(1,16)]
    story.append(Paragraph('Workforce changes, no-shows and shortages by group',ss['Heading2']))
    if data['groups']:
        story+=[Image(_chart_png(data,'exceptions'),width=486,height=214),Spacer(1,8)]
    story.append(Paragraph('Largest shortages by group',ss['Heading2']))
    summary=[['Group','Before','After','Short','Pending']]
    for row in data['groups'][:20]:summary.append([row['group'][:26],row['before'],row['after'],row['shortage'],row['pending']])
    if len(summary)==1:summary.append(['No records','-','-','-','-'])
    tab=Table(summary,repeatRows=1,colWidths=[190,72,72,72,72]);tab.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),HexColor(NAVY)),('TEXTCOLOR',(0,0),(-1,0),white),('ROWBACKGROUNDS',(0,1),(-1,-1),[white,HexColor('#F3F7FD')]),('BOTTOMPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),8),('LINEBELOW',(0,-1),(-1,-1),.4,HexColor('#C8D5E4'))]));story+=[tab,Spacer(1,12)]
    story.append(Paragraph('Gang-wise attendance (staff categories)',ss['Heading2']))
    if data['gang_attendance']:
        story+=[Image(_chart_png(data,'attendance'),width=486,height=214),Spacer(1,8)]
    story.append(Paragraph('Workforce allocation (reported)',ss['Heading2']))
    if sum(x['value'] for x in data['workforce_allocation']):story+=[Image(_chart_png(data,'workforce'),width=350,height=170),Spacer(1,7)]
    near_miss_elements=[Paragraph('Near-miss share by group',ss['Heading2'])]
    if data['near_miss_share']:near_miss_elements+=[Image(_chart_png(data,'near_miss'),width=350,height=170),Spacer(1,7)]
    story.append(KeepTogether(near_miss_elements))
    story.append(Paragraph(' | '.join(f"{v['name']}: {v['value']}" for v in data['workforce_allocation']),ss['Normal']))
    story.append(Spacer(1,10));story.append(Paragraph('Source completeness',ss['Heading2']))
    story.append(Paragraph('Missing source values remain unknown, not zero. Changes do not reduce already-actual staffing a second time. Near-miss share shows recorded counts, not risk-adjusted rates.',ss['Normal']))
    doc.build(story);return output.getvalue()

# v1.0.3 detailed board-ready reports; CSV register remains unchanged.
from .board_report import pdf_bytes, html_bytes
