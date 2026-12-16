"""Explicit numeric shortage totals, not inferred role counts or no-shows."""
import re
TOTAL = re.compile(r"\b(?:total\s+)?(?:staff(?:ing)?\s+)?(?:shortages?|shortfalls?)\s*(?:[:=–—-]\s*|\s+)(\d{1,5}|nil|none|zero)\b(?![,.]\d)", re.I)
ZERO = re.compile(r"^\s*no\s+(?:staff(?:ing)?\s+)?(?:shortages?|shortfalls?)\s*[.!]?\s*$", re.I | re.M)
ROLE = r"(?:T002\s*[/\\_-]\s*T003|T002|T003|PWT|SPL|PL)"
ROLE_PREFIX = re.compile(r"\b" + ROLE + r"[ \t]*[:=–—-]?[ \t]*$", re.I)
ROLE_SUFFIX = re.compile(r"^[ \t]+(?:(?:for|of|in)[ \t]+)?" + ROLE + r"\b", re.I)
def reported_shortage(message):
    text=str(message or '')
    # Multiple contradictory explicit totals in a single message are ambiguous.
    values=set()
    for m in TOTAL.finditer(text):
        # Role-specific subtotals are not an overall staffing-shortage figure.
        if ROLE_PREFIX.search(text[:m.start()]) or ROLE_SUFFIX.search(text[m.end():]):
            continue
        values.add(int(m.group(1)) if m.group(1).isdigit() else 0)
    if ZERO.search(text): values.add(0)
    return next(iter(values)) if len(values)==1 else None
