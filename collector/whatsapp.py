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
        self.cursor=0;self.seen=set();self.groups_scanned=set()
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
    @staticmethod
    async def _element_titles(element):
        """Read discrete element labels without examining message-body text."""
        candidates=[]
        for attribute in ('title','aria-label'):
            try:
                value=(await element.get_attribute(attribute) or '').strip()
                if value and '\n' not in value and len(value)<170:
                    candidates.append(value)
            except Exception:pass
        try:
            value=(await element.inner_text(timeout=900) or '').strip()
            if value and '\n' not in value and len(value)<170:
                candidates.append(value)
        except Exception:pass
        return candidates

    async def _header_candidates(self):
        """Inspect only conversation-header labels, not messages or the sidebar.

        Modern WhatsApp builds may place the title in an unlabelled span or
        a role=banner node rather than a span[title]. No message text is read.
        """
        labels=[]
        for selector in HEADER_SELECTORS:
            try:
                elements=self.page.locator(selector)
                for index in range(min(await elements.count(),20)):
                    labels.extend(await self._element_titles(elements.nth(index)))
            except Exception:
                pass
        try:
            # Header roots only, never the whole #main (which includes messages).
            more=await self.page.evaluate("""() => {
              const roots=[...document.querySelectorAll(
                '#main header, #main [role="banner"], #main [data-testid="conversation-header"], [data-testid="conversation-header"]')];
              const out=[];
              for(const root of roots){
                const nodes=root.querySelectorAll('span, [title], [aria-label], h1, h2, [role="heading"]');
                for(const el of Array.from(nodes).slice(0,100)){
                  for(const value of [el.getAttribute('title'),el.getAttribute('aria-label'), el.textContent]){
                    const str=(value||'').trim();
                    if(str && str.length<=160 && !/[\\r\\n]/.test(str))out.push(str);
                  }
                }
              }
              return out.slice(0,160);
            }""")
            if isinstance(more,list):labels.extend(v for v in more if isinstance(v,str))
        except Exception:
            pass
        return labels

    async def _header_matches(self, group_name):
        """Require an exact title match INSIDE the active conversation header."""
        target=normalise_chat_title(group_name)
        candidates=await self._header_candidates()
        self.last_lookup['header_labels_checked']=len(candidates)
        return any(normalise_chat_title(label)==target for label in candidates)

    async def _verify_header_after_click(self, group_name, wait_seconds=2.5):
        """Allow the chat header to finish rendering before rejecting a click."""
        until=asyncio.get_running_loop().time()+wait_seconds
        while True:
            if await self._header_matches(group_name):return True
            if asyncio.get_running_loop().time()>=until:return False
            await asyncio.sleep(.25)

    async def _click_candidate(self, item, group_name):
        """Click only a labelled sidebar hit; verify its header after navigation."""
        for candidate in (item, item.locator('xpath=ancestor::*[@role="row" or @role="listitem"][1]')):
            try:
                await candidate.click(timeout=2000)
                self.last_lookup['clicks']+=1
                if await self._verify_header_after_click(group_name):return True
                self.last_lookup['opened_unverified']+=1
            except Exception:
                continue
        return False

    async def _open_exact_title(self, group_name):
        """Fast exact-title lookup using visible titles or sidebar text only.

        Avoid iterating through all chat rows. That becomes exponentially slow
        with 40+ groups, and repeatedly clicking the same unverified chat
        can stall monitoring for minutes.
        """
        quoted=json.dumps(group_name,ensure_ascii=False)
        for selector in (f'#side span[title={quoted}]',
                         f'#pane-side span[title={quoted}]',
                         f'#side [title={quoted}]',
                         f'[data-testid="chat-list"] [title={quoted}]'):
            try:
                elements=self.page.locator(selector)
                for index in range(min(await elements.count(),5)):
                    item=elements.nth(index)
                    self.last_lookup['exact_list_hits']+=1
                    if await self._click_candidate(item,group_name):
                        self.last_lookup['reason']='verified exact sidebar title'
                        return True
                # If an exact title was clicked but its header did not match,
                # stop here rather than repeatedly clicking the same chat.
                if self.last_lookup['opened_unverified']:return False
            except Exception:pass
        for scope in ('#pane-side','#side','[data-testid="chat-list"]','[aria-label="Chat list"]'):
            try:
                container=self.page.locator(scope)
                if not await container.count():continue
                matches=container.get_by_text(group_name,exact=True)
                for index in range(min(await matches.count(),5)):
                    self.last_lookup['exact_list_hits']+=1
                    if await self._click_candidate(matches.nth(index),group_name):
                        self.last_lookup['reason']='verified exact chat text'
                        return True
                if self.last_lookup['opened_unverified']:return False
            except Exception:pass
        return False

    async def _search_field(self):
        for selector in SEARCH_FIELDS:
            try:
                node=self.page.locator(selector).first
                if await node.is_visible(timeout=300):
                    self.last_lookup['search_available']=True
                    return node
            except Exception:pass
        for role in ('searchbox','textbox'):
            try:
                candidate=self.page.get_by_role(role,name=re.compile('search',re.I)).first
                if await candidate.is_visible(timeout=300):
                    # Only permit the search UI; never type in WhatsApp composer.
                    allowed=await candidate.evaluate('e => !!e.closest("#side, #pane-side, [data-testid=chat-list-search]")')
                    if allowed:
                        self.last_lookup['search_available']=True
                        return candidate
            except Exception:pass
        return None

    async def _click_group(self, group_name):
        """Two-stage group lookup with exact-title verification and bounded wait."""
        self.last_lookup={'reason':'not found','search_available':False,
                          'exact_list_hits':0,'opened_unverified':0,
                          'clicks':0,'header_labels_checked':0,'search_attempted':False}
        if await self._header_matches(group_name):
            self.last_lookup['reason']='already open and verified'
            return True
        if await self._open_exact_title(group_name):return True

        field=await self._search_field()
        if field is None:
            for selector in SEARCH_BUTTONS:
                try:
                    button=self.page.locator(selector).first
                    if await button.is_visible(timeout=300):
                        await button.click(timeout=1800)
                        await asyncio.sleep(.35)
                        field=await self._search_field()
                        if field is not None:break
                except Exception:pass
        if field is None:
            self.last_lookup['reason']='WhatsApp sidebar search input not found; open this chat manually in visible browser to test header detection'
            return False
        self.last_lookup['search_attempted']=True
        try:
            # WhatsApp search is asynchronous, often slower than 800ms.
            # Match the ENTIRE title after search; never accept fuzzy matches.
            await field.fill(group_name,timeout=3500)
            for retry in range(8):
                await asyncio.sleep(.65)
                if await self._open_exact_title(group_name):
                    self.last_lookup['reason']='verified through sidebar search'
                    return True
                if self.last_lookup['opened_unverified']:
                    # React may re-render the results between the pointer-down
                    # and click. Retry once, then try keyboard selection ONLY
                    # within the validated sidebar search box. The header
                    # must still match before any message is read.
                    await asyncio.sleep(.5)
                    if await self._open_exact_title(group_name):
                        self.last_lookup['reason']='verified after search-result rerender'
                        return True
                    try:
                        await field.press('Enter',timeout=1500)
                        if await self._verify_header_after_click(group_name):
                            self.last_lookup['reason']='verified via sidebar Enter selection'
                            return True
                    except Exception:pass
                    self.last_lookup['reason']='exact search result opened, but conversation header does not match'
                    return False
                if await self._header_matches(group_name):
                    self.last_lookup['reason']='verified opened conversation after search'
                    return True
            self.last_lookup['reason']=('search found a title but header did not match'
                    if self.last_lookup['exact_list_hits'] else 'no exact match after waiting for search results')
        except Exception as exc:
            self.last_lookup['reason']='search field interaction failed'
            LOG.info('WhatsApp sidebar search failed: %s',type(exc).__name__)
        finally:
            try:await field.fill('',timeout=1500)
            except Exception:pass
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

    async def _scan_active_chat(self,group_name):
        nodes=await self._message_nodes()
        if nodes is None:return 0
        count=await nodes.count(); imported=0
        self.last_scan['messages_visible']+=min(count,160)
        for index in range(max(0,count-160),count):
            node=nodes.nth(index)
            try:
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

    async def _catch_up_recent_history(self,group_name):
        """Once-per-group bounded catch-up, drawn from desktop v3.0.0."""
        if os.environ.get('OI_HISTORY_CATCHUP','true').lower() in ('false','0','no'):return
        try:
            turns=max(0,min(8,int(os.environ.get('OI_HISTORY_MAX_SCROLLS','4'))))
            lookback=max(0,min(7,int(os.environ.get('OI_HISTORY_DAYS','2'))))
        except ValueError:turns,lookback=4,2
        cutoff=datetime.now().date()-timedelta(days=lookback)
        seen_windows=set()
        for _ in range(turns):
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
            await self._scan_active_chat(group_name)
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
        n=min(2,len(group_names));total=0
        for _ in range(n):
            configured=group_names[self.cursor%len(group_names)];self.cursor+=1
            # API sends the internal group label and the exact WhatsApp chat
            # title separately. Previous versions' string input still works.
            group_name=configured['name'] if isinstance(configured,dict) else configured
            chat_title=(configured.get('whatsapp_title') or group_name) if isinstance(configured,dict) else group_name
            self.group=group_name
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
                total+=await self._scan_active_chat(group_name)
                if group_name not in self.groups_scanned:
                    await self._catch_up_recent_history(group_name)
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
