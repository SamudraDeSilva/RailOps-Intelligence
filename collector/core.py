"""Source-aware parsing preserved from RailOps Intelligence v3.0.0.

Only WhatsApp message metadata determines event date. Unknown values stay unknown,
including no-shows. A report's actual attendance is not reduced by change counts.
"""
from __future__ import annotations
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import re
import os
from .shortages import reported_shortage

TZ = ZoneInfo('Europe/London')
METRIC_PATTERNS = (
    r'\bT002\s*[/\\_-]\s*T003\s*[:\s-]*(\d+)\b',
    r'\bPWT\s*[:\s-]*(\d+)\b',
    r'\bSPL\s*[:\s-]*(\d+)\b',
    r'\bPL\s*[:\s-]*(\d+)\b',
    r'\bNear\s+Miss(?:es)?\s*[:\s-]*(\d+)\b',
    r'\bLate\s*[:\s-]*(\d+)\b',
    r'\bno[\s-]*shows?(?:\(s\))?\s*[:=\-]?\s*(\d{1,5})\b'
)

def is_operational_message(message: str) -> bool:
    return reported_shortage(message) is not None or any(re.search(p, ' '.join(message.split()), re.IGNORECASE) for p in METRIC_PATTERNS)

def parse_wa_metadata(raw: str, now: datetime | None = None, date_order: str = 'MDY') -> tuple[datetime, str]:
    """Read WhatsApp's [time, date] prefix and sender, never guess ambiguous dates.

    MDY matches the user's v3.0.0 WhatsApp-source configuration, while CSV
    imports remain independent in DD/MM/YYYY form.
    """
    now = now or datetime.now(TZ)
    m = re.search(r'\[([^\]]+)\]\s*(.*)', raw or '')
    if not m or ',' not in m.group(1):
        raise ValueError('Missing WhatsApp date/time metadata')
    time_raw, day_raw = (t.strip() for t in m.group(1).split(',',1))
    d = day_raw.lower().strip()
    if d == 'today':day = now.date()
    elif d == 'yesterday':day = now.date()-timedelta(days=1)
    elif re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2}',day_raw):day=datetime.strptime(day_raw,'%Y-%m-%d').date()
    elif re.fullmatch(r'\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}',day_raw):
        if date_order not in ('MDY','DMY'):raise ValueError('Set OI_WHATSAPP_DATE_ORDER to MDY or DMY')
        components=re.split(r'[/.-]',day_raw)
        fmt=('%m/%d/%Y' if date_order=='MDY' else '%d/%m/%Y').replace('%Y','%y') if len(components[-1])==2 else ('%m/%d/%Y' if date_order=='MDY' else '%d/%m/%Y')
        day=datetime.strptime('/'.join(components),fmt).date()
    elif d in ('monday','tuesday','wednesday','thursday','friday','saturday','sunday'):
        days=('monday','tuesday','wednesday','thursday','friday','saturday','sunday')
        day=now.date()-timedelta(days=(now.weekday()-days.index(d))%7)
    else:raise ValueError(f'Unsupported WhatsApp date: {day_raw}')
    when=None
    for fmt in ('%H:%M:%S','%H:%M','%I:%M %p','%I:%M:%S %p'):
        try:when=datetime.strptime(' '.join(time_raw.upper().split()),fmt).time();break
        except ValueError:continue
    if not when:raise ValueError(f'Unsupported WhatsApp time: {time_raw}')
    sender=m.group(2).removesuffix(':').strip() or 'Unknown Sender'
    return datetime.combine(day,when),sender[:120]

def service_day(event_at: datetime, cutoff_hour: int = 0) -> date:
    """Default preserves exact source date. Optional site-configured night shift cutoff."""
    if cutoff_hour < 0 or cutoff_hour > 12:raise ValueError('Cutoff must be 0-12')
    return event_at.date()-timedelta(days=1 if cutoff_hour and event_at.hour < cutoff_hour else 0)
