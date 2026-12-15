"""Read-only Playwright adapter based on the v3.0.0 WhatsApp collector.

Runs on the operator's trusted PC, never in the free Render web service.
Uses no anti-detection measures, network interception, or messaging actions.
DOM selectors are unofficial and may change without notice.
"""
from __future__ import annotations
import asyncio, base64, logging, os, unicodedata, re, json
from pathlib import Path
from datetime import datetime, timedelta
from playwright.async_api import async_playwright
from .core import parse_wa_metadata, service_day, is_operational_message

LOG=logging.getLogger('oi.collector')
CHAT_SELECTORS=("#pane-side", "div[data-testid='chat-list']", "[aria-label='Chat list']", "#side [role='grid']", "#side [role='list']")
QR_SELECTORS=("canvas[aria-label*='Scan']", "[data-testid='qrcode'] canvas", "[data-testid='qr-code'] canvas", "canvas[data-ref]", "[data-testid='qrcode'] svg", "canvas")

MESSAGE_SELECTORS=("#main [data-testid='msg-container']", "#main div[role='row']", "#main [class*='message-']")
MESSAGE_TEXT_SELECTORS=("span.selectable-text", ".selectable-text span", "div.copyable-text", "[class*='message-text']")
METADATA_SELECTORS=("div.copyable-text[data-pre-plain-text]", "[data-pre-plain-text]")
# WhatsApp Web varies by browser release: group names can be in title attributes,
# accessible labels, or plain header text with no title attribute.
HEADER_SELECTORS=(
    "#main header span[title]", "#main header [title]",
    "#main header [data-testid='conversation-info-header']",
    "#main header [dir='auto']", "#main header h1", "#main header h2",
    "#main header [role='heading']", "#main header span",
    "#main [role='banner'] [title]", "#main [role='banner'] [dir='auto']",
    "#main [role='banner'] h1", "#main [role='banner'] h2", "#main [role='banner'] span",
    "#main [data-testid='conversation-header'] [title]",
    "#main [data-testid='conversation-header'] [dir='auto']",
    "[data-testid='conversation-header'] [title]",
    "[data-testid='conversation-header'] [dir='auto']",
    "[class*='conversation-header'] [title]",
)
# Search is always scoped to the chats sidebar, never the message composer.
SEARCH_FIELDS=(
    '#side [contenteditable="true"][role="textbox"]',
    '#side input[role="searchbox"]',
    '#side input[placeholder*="Search"]',
    '#side input[aria-label*="Search"]',
    '#side [data-testid="chat-list-search"] [contenteditable="true"]',
    '#side [contenteditable="true"][data-tab]',
    '#pane-side [role="searchbox"]',
    '#pane-side input[placeholder*="Search"]',
    '#pane-side [contenteditable="true"]',
    '[data-testid="chat-list-search"] [contenteditable="true"]',
    '[data-testid="chat-list-search"] input',
    '#side [contenteditable="true"][role="textbox"]',
    '#side [role="searchbox"]',
    '#side input[type="search"]',
    '#side [contenteditable="true"]',
)
SEARCH_BUTTONS=(
    '#side button[aria-label="Search"]',
    '#side button[title="Search"]',
    '#side button[aria-label*="Search"]',
    '#side [data-testid="search"]',
    '#side [data-testid="chat-list-search"]',
    '#side [title="Search or start new chat"]',
    '#side [aria-label*="Search"]',
    '#side [title*="Search"]',
)
LIST_TITLES=(
    '#pane-side [title]', '#side [role="row"] [title]',
    '#pane-side [role="row"] [dir="auto"]',
    '#pane-side [data-testid="cell-frame-title"]',
    '#pane-side span[dir="auto"]',
    '#side [data-testid="cell-frame-title"]',
    '#side [role="row"] span[title]',
    '#side span[title]',
    '#side [role="row"] span[dir="auto"]',
    '#side [role="listitem"] span[dir="auto"]',
    '[data-testid="chat-list"] [title]',
    '[aria-label="Chat list"] [title]',
)


def normalise_chat_title(value):
    # WhatsApp's group title can contain invisible formatting characters or
    # non-breaking spaces. Still demand an EXACT full-title match after
    # Unicode normalisation; never scrape the wrong chat by fuzzy match.
    return ' '.join(''.join(c for c in unicodedata.normalize('NFKC', value or '') if unicodedata.category(c) != 'Cf').split()).casefold()


class WhatsAppBrowser:
    def __init__(self,client,session_dir:Path):
        self.client=client
        self.session_dir=session_dir
        self.playwright=None;self.context=None;self.page=None
        self.cursor=0;self.seen=set();self.groups_scanned=set();self.verified_title=None
        self.last_qr=None;self.qr=None;self.group=''
        self.last_lookup={'reason':'not attempted','search_available':False,'exact_list_hits':0,'opened_unverified':0}
        self.last_scan={'configured':0,'located':0,'missing':0,'messages_visible':0,'readable':0,'metadata_missing':0,'candidates':0,'imported':0,'duplicates':0,'ignored':0,'errors':0,'timestamp_errors':0,'api_errors':0}
    async def start(self):
        self.session_dir.mkdir(parents=True,exist_ok=True)
        if os.name!='nt':self.session_dir.chmod(0o700)
        self.playwright=await async_playwright().start()
        try:
            # New headless Chromium is closer to the regular browser than the
            # default Chromium headless shell. Both modes use the same dedicated
            # persistent WhatsApp profile. No login success is guaranteed.
            browser_channel = os.environ.get('OI_BROWSER_CHANNEL', 'chromium').strip() or 'chromium'
            headless_setting = os.environ.get('OI_BROWSER_HEADLESS', 'true').strip().lower()
            headless = headless_setting not in ('false', '0', 'no', 'off')
            self.context=await self.playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.session_dir), channel=browser_channel, headless=headless,
                viewport={'width':1366,'height':900},
                locale=('en-US' if os.environ.get('OI_WHATSAPP_DATE_ORDER','MDY').upper()=='MDY' else 'en-GB'))
            self.page=self.context.pages[0] if self.context.pages else await self.context.new_page()
            await self.page.goto('https://web.whatsapp.com',wait_until='domcontentloaded',timeout=60000)
        except Exception:
            await self.close()
            raise
    async def authenticated(self):
        for selector in CHAT_SELECTORS:
            try:
                if await self.page.locator(selector).first.is_visible(timeout=800):return True
            except Exception:pass
        return False
    async def capture_qr(self):
        for selector in QR_SELECTORS:
            try:
                matches=self.page.locator(selector)
                for i in range(min(await matches.count(),6)):
                    node=matches.nth(i)
                    if not await node.is_visible():continue
                    b=await node.bounding_box()
                    if not b or not 130<=min(b['height'],b['width']) or max(b['height'],b['width'])>700:continue
                    if abs(b['width']-b['height'])/max(b['width'],b['height'])>.20:continue
                    png=await node.screenshot(type='png',timeout=4000)
                    if len(png)<320000:return base64.b64encode(png).decode('ascii')
            except Exception:pass
        return None
    async def _groups_filter(self):
        """Only use WhatsApp's explicit Groups filter. Unknown UI fails closed."""
        for scope in ('#side', '#pane-side'):
            root=self.page.locator(scope)
            for role in ('button','tab','radio'):
                matches=root.get_by_role(role,name=re.compile(r'^Groups$',re.I))
                for i in range(min(await matches.count(),3)):
                    item=matches.nth(i)
                    if await item.is_visible():return item
        return None

    async def _groups_filter_active(self):
        try:
            chip=await self._groups_filter()
            return bool(chip is not None and await chip.evaluate("""e => ['aria-pressed','aria-selected','aria-checked'].some(k=>e.getAttribute(k)==='true') || ['active','checked','selected','on'].includes(e.getAttribute('data-state'))"""))
        except Exception:return False

    async def _select_groups_filter(self):
        try:
            chip=await self._groups_filter()
            if chip is None:return False
            if not await self._groups_filter_active():
                await chip.click(timeout=2500)
                for _ in range(12):
                    if await self._groups_filter_active():break
                    await asyncio.sleep(.2)
                # Allow list rerender after filter change; never use global search.
                await asyncio.sleep(.35)
            return await self._groups_filter_active()
        except Exception:return False

    async def _header_matches(self, group_name):
        """Check the PRIMARY title and the active group-only filter, not arbitrary header text."""
        if not await self._groups_filter_active():return False
        try:
            title=await self.page.evaluate("""() => {
              const header=document.querySelector('#main header, #main [role="banner"], #main [data-testid="conversation-header"]');
              if(!header)return null;
              const primary=header.querySelector('[data-testid="conversation-info-header"]');
              const label=(primary && (primary.matches('span[title]')?primary:primary.querySelector('span[title]'))) || header.querySelector('span[title]');
              if(label)return label.getAttribute('title');
              const heading=header.querySelector('[role="heading"], h1, h2, [data-testid="conversation-info-header"] [dir="auto"]');
              return heading?.textContent?.trim() || null;
            }""")
            self.last_lookup['header_labels_checked']=1 if title else 0
            return bool(title and normalise_chat_title(title)==normalise_chat_title(group_name))
        except Exception:return False

    async def _verify_header_after_click(self, group_name, wait_seconds=3.0):
        until=asyncio.get_running_loop().time()+wait_seconds
        while True:
            if await self._header_matches(group_name):return True
            if asyncio.get_running_loop().time()>=until:return False
            await asyncio.sleep(.2)

    async def _group_rows(self):
        # Only primary chat-row titles, never message preview text or search results.
        # Read visible group-filtered rows in one DOM call; do not click while enumerating.
        if not await self._groups_filter_active():return []
        return await self.page.evaluate("""() => {
          const root=document.querySelector('#pane-side, #side [data-testid="chat-list"], #side [aria-label="Chat list"]');
          if(!root)return [];
          const rows=Array.from(root.querySelectorAll('[role="row"], [role="listitem"], [data-testid="cell-frame-container"]'));
          const out=[];
          for(let i=0;i<rows.length;i++){
            const row=rows[i];
            // Avoid nested row duplicates. A real row owns one primary title.
            if(row.querySelector('[role="row"], [role="listitem"], [data-testid="cell-frame-container"]'))continue;
            const cell=row.querySelector('[data-testid="cell-frame-title"]');
            const title=cell?(cell.getAttribute('title')||cell.querySelector('[title]')?.getAttribute('title')||cell.textContent?.trim()):row.querySelector('span[title]')?.getAttribute('title');
            if(title)out.push({index:i,title});
          }
          return out;
        }""")

    async def _scroll_group_list(self, reset=False):
        return await self.page.evaluate("""reset => {
          const root=document.querySelector('#pane-side, #side [data-testid="chat-list"], #side [aria-label="Chat list"]');
          if(!root)return false;
          let scroller=[root,...root.querySelectorAll('div')].find(e=>e.clientHeight>80&&e.scrollHeight>e.clientHeight+10&&['auto','scroll'].includes(getComputedStyle(e).overflowY));
          if(!scroller)return false;
          const old=scroller.scrollTop;
          scroller.scrollTop=reset?0:Math.min(scroller.scrollHeight-scroller.clientHeight,old+Math.max(100,scroller.clientHeight*.75));
          return scroller.scrollTop!==old;
        }""",reset)

    async def _click_group(self, group_name):
        self.verified_title=None
        self.last_lookup={'reason':'not found','search_available':False,'exact_list_hits':0,'opened_unverified':0,'clicks':0,'header_labels_checked':0,'search_attempted':False}
        if not await self._select_groups_filter():
            self.last_lookup['reason']='Groups-only filter unavailable or not confirmed; no chats opened'
            return False
        target=normalise_chat_title(group_name)
        if not target:return False
        try:
            if await self._scroll_group_list(reset=True):await asyncio.sleep(.2)
            for _ in range(64):
                if not await self._groups_filter_active():
                    self.last_lookup['reason']='Groups filter lost; no chats opened';return False
                rows=await self._group_rows()
                matches=[r for r in rows if normalise_chat_title(r['title'])==target]
                self.last_lookup['exact_list_hits']=len(matches)
                if len(matches)>1:
                    self.last_lookup['reason']='Ambiguous group title; configure a unique exact title';return False
                if matches:
                    root=self.page.locator('#pane-side, #side [data-testid="chat-list"], #side [aria-label="Chat list"]').first
                    row=root.locator('[role="row"], [role="listitem"], [data-testid="cell-frame-container"]').nth(matches[0]['index'])
                    # Recheck the actual target immediately before clicking in case virtualized rows changed.
                    actual=await row.evaluate("""r=>{const c=r.querySelector('[data-testid="cell-frame-title"]');return c?(c.getAttribute('title')||c.querySelector('[title]')?.getAttribute('title')||c.textContent?.trim()):r.querySelector('span[title]')?.getAttribute('title')}""")
                    if normalise_chat_title(actual)!=target or not await self._groups_filter_active():
                        self.last_lookup['reason']='Group row changed; retry next cycle';return False
                    await row.click(timeout=2500);self.last_lookup['clicks']+=1
                    await asyncio.sleep(.25)
                    if await self._verify_header_after_click(group_name):
                        self.verified_title=target
                        self.last_lookup['reason']='verified exact group title in Groups filter';return True
                    self.last_lookup['opened_unverified']+=1;self.last_lookup['reason']='Group header could not be verified';return False
                if not await self._scroll_group_list():break
                await asyncio.sleep(.18)
            self.last_lookup['reason']='Exact configured title not found in Groups filter'
        except Exception:
            self.last_lookup['reason']='Group-only lookup failed; retry next cycle'
        return False

    async def _message_nodes(self):
        """Desktop v3 fallback shapes support alternate WhatsApp Web DOM versions."""
        for selector in MESSAGE_SELECTORS:
            try:
                nodes=self.page.locator(selector)
                if await nodes.count():return nodes
            except Exception:pass
        return None

    async def _extract_message(self,node):
        for selector in MESSAGE_TEXT_SELECTORS:
            try:
                element=node.locator(selector).first
                if not await element.count():continue
                message=(await element.inner_text(timeout=2000)).strip()
                if message:return message
            except Exception:pass
        return None

    async def _extract_metadata(self,node):
        for selector in METADATA_SELECTORS:
            try:
                el=node.locator(selector).first
                if not await el.count():continue
                raw=await el.get_attribute('data-pre-plain-text')
                if raw:return raw
            except Exception:pass
        return None

    async def _scan_active_chat(self,group_name,chat_title):
        if self.verified_title!=normalise_chat_title(chat_title) or not await self._header_matches(chat_title):return 0
        nodes=await self._message_nodes()
        if nodes is None:return 0
        count=await nodes.count(); imported=0
        self.last_scan['messages_visible']+=min(count,160)
        for index in range(max(0,count-160),count):
            node=nodes.nth(index)
            try:
                if not await self._header_matches(chat_title):break
                message=await self._extract_message(node)
                if not message:continue
                self.last_scan['readable']+=1
                if not is_operational_message(message):continue
                self.last_scan['candidates']+=1
                metadata=await self._extract_metadata(node)
                if not metadata:
                    self.last_scan['metadata_missing']+=1
                    continue
                try:
                    stamp,sender=parse_wa_metadata(metadata,date_order=os.environ.get('OI_WHATSAPP_DATE_ORDER','MDY').upper())
                except ValueError as exc:
                    self.last_scan['timestamp_errors']+=1
                    LOG.warning('Timestamp rejected for %s: %s',group_name,exc)
                    continue
                day=service_day(stamp,int(os.environ.get('OI_NIGHT_CUTOFF_HOUR','0')))
                signature=(group_name,sender,stamp.isoformat(),message)
                if signature in self.seen:continue
                if not await self._header_matches(chat_title):break
                try:
                    reply=await self.client.send_report({'group_name':group_name,'service_date':day.isoformat(),
                        'event_at':stamp.isoformat(),'sender':sender,'message':message})
                except Exception as exc:
                    self.last_scan['api_errors']+=1
                    status=getattr(getattr(exc,'response',None),'status_code',None)
                    LOG.warning('Bridge import failed for %s (HTTP %s / %s)',group_name,status,type(exc).__name__)
                    continue
                if reply.get('imported') or reply.get('duplicate'):
                    self.seen.add(signature)
                    if len(self.seen)>15000:self.seen.clear()
                if reply.get('imported'):
                    self.last_scan['imported']+=1;imported+=1
                elif reply.get('duplicate'):self.last_scan['duplicates']+=1
                else:self.last_scan['ignored']+=1
            except Exception as exc:
                self.last_scan['errors']+=1
                LOG.warning('Message extraction error for %s: %s',group_name,type(exc).__name__)
        return imported

    async def _catch_up_recent_history(self,group_name,chat_title):
        """Once-per-group bounded catch-up, drawn from desktop v3.0.0."""
        if os.environ.get('OI_HISTORY_CATCHUP','true').lower() in ('false','0','no'):return
        try:
            turns=max(0,min(8,int(os.environ.get('OI_HISTORY_MAX_SCROLLS','4'))))
            lookback=max(0,min(7,int(os.environ.get('OI_HISTORY_DAYS','2'))))
        except ValueError:turns,lookback=4,2
        cutoff=datetime.now().date()-timedelta(days=lookback)
        seen_windows=set()
        for _ in range(turns):
            if not await self._header_matches(chat_title):break
            nodes=await self._message_nodes()
            if nodes is None:break
            oldest=None
            for i in range(min(await nodes.count(),5)):
                meta=await self._extract_metadata(nodes.nth(i))
                if not meta:continue
                try:dt,_=parse_wa_metadata(meta,date_order=os.environ.get('OI_WHATSAPP_DATE_ORDER','MDY').upper())
                except ValueError:continue
                oldest=dt.date() if oldest is None else min(oldest,dt.date())
            if oldest is not None and oldest<cutoff:break
            position=await self.page.evaluate("""() => {
              const msg=document.querySelector('#main [data-testid="msg-container"]');
              let p=msg?.parentElement;
              while(p&&p.id!=='app'){
                if(p.scrollHeight>p.clientHeight+40&&p.clientHeight>80){
                  const before=p.scrollTop;
                  p.scrollTop=Math.max(0,before-Math.max(300,p.clientHeight*.85));
                  return {before,after:p.scrollTop};
                }
                p=p.parentElement;
              }
              return null;
            }""")
            if not position or position['before']==position['after']:break
            await asyncio.sleep(.5)
            nodes=await self._message_nodes()
            if nodes is None:break
            meta=await self._extract_metadata(nodes.nth(0)) if await nodes.count() else None
            if meta in seen_windows:break
            seen_windows.add(meta)
            await self._scan_active_chat(group_name,chat_title)
        if not await self._header_matches(chat_title):return
        try:
            await self.page.evaluate("""() => {
              const msg=document.querySelector('#main [data-testid="msg-container"]');
              let p=msg?.parentElement;
              while(p&&p.id!=='app'){
                if(p.scrollHeight>p.clientHeight+40&&p.clientHeight>80){p.scrollTop=p.scrollHeight;return;}
                p=p.parentElement;
              }
            }""")
        except Exception:pass

    async def scan_cycle(self,group_names):
        self.last_scan={'configured':len(group_names),'located':0,'missing':0,
                        'messages_visible':0,'readable':0,'metadata_missing':0,
                        'candidates':0,'imported':0,'duplicates':0,'ignored':0,
                        'errors':0,'timestamp_errors':0,'api_errors':0}
        if not group_names:return 0
        n=1;total=0
        for _ in range(n):
            configured=group_names[self.cursor%len(group_names)];self.cursor+=1
            # API sends the internal group label and the exact WhatsApp chat
            # title separately. Previous versions' string input still works.
            group_name=configured['name'] if isinstance(configured,dict) else configured
            chat_title=(configured.get('whatsapp_title') or group_name) if isinstance(configured,dict) else group_name
            self.group=group_name
            # Duplicate configured chat titles are ambiguous and must never be imported twice.
            titles=[normalise_chat_title((g.get('whatsapp_title') or g['name']) if isinstance(g,dict) else g) for g in group_names]
            if titles.count(normalise_chat_title(chat_title))!=1:
                self.last_scan['missing']+=1;self.last_lookup['reason']='Duplicate configured group title; assign unique titles in Settings';continue
            try:
                if not await self._click_group(chat_title):
                    self.last_scan['missing']+=1
                    LOG.warning('WhatsApp chat not verified for operational group %s: %s; '
                                'search=%s, exact sidebar matches=%s',group_name,
                                self.last_lookup['reason'],self.last_lookup['search_available'],
                                self.last_lookup['exact_list_hits'])
                    continue
                self.last_scan['located']+=1
                # Always attribute reports to the INTERNAL group name. A
                # differently named WhatsApp chat must never rename the group.
                total+=await self._scan_active_chat(group_name,chat_title)
                if group_name not in self.groups_scanned:
                    await self._catch_up_recent_history(group_name,chat_title)
                    self.groups_scanned.add(group_name)
            except Exception as exc:
                self.last_scan['errors']+=1
                LOG.warning('Chat scan failed for %s: %s',group_name,type(exc).__name__)
        return total
    async def close(self):
        if self.context:
            try:await self.context.close()
            except Exception:pass
        if self.playwright:
            try:await self.playwright.stop()
            except Exception:pass
        self.context=None;self.playwright=None;self.page=None
