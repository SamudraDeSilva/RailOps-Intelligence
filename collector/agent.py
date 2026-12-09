"""Long-running opt-in companion. Run `python -m collector.agent` on a trusted PC.

The admin operates Start/Stop from the web page. This process polls those commands
through outbound authenticated HTTPS. Real sessions require Playwright browser install.
"""
import asyncio, logging, os, sys
from pathlib import Path
import httpx
from .client import BridgeClient
from .whatsapp import WhatsAppBrowser

LOG=logging.getLogger('oi.collector')

def bounded_status_note(note: str) -> str:
    """Respect the backend's MonitorHeartbeat.note max_length=280 contract."""
    return str(note)[:280]

async def serve():
    url=os.environ.get('OI_WEB_URL','http://127.0.0.1:8011')
    key=os.environ.get('OI_BRIDGE_TOKEN','')
    location=Path(os.environ.get('OI_SESSION_DIR',str(Path.home()/'.operational-intelligence'/'whatsapp_session'))).expanduser()
    client=BridgeClient(url,key)
    browser=None;failures=0
    stop_file = Path(os.environ['OI_COLLECTOR_STOP_FILE']) if os.environ.get('OI_COLLECTOR_STOP_FILE') else None
    print('RailOps Intelligence trusted collector started. Manage Start/Stop in Settings -> WhatsApp Monitoring.')
    try:
        while True:
            if stop_file is not None and stop_file.exists():
                LOG.info('Launcher requested graceful collector shutdown')
                break
            try:
                commands=await client.get_commands()
                failures=0
                desired=commands['running']
                groups=[{'name':g['name'], 'whatsapp_title':g.get('whatsapp_title') or g['name']} for g in commands['groups']]
                if not desired:
                    if browser:
                        await browser.close();browser=None
                    await client.heartbeat('idle',note='Companion connected; monitoring stopped')
                else:
                    if browser is None:
                        await client.heartbeat('starting',note='Launching WhatsApp on collector computer')
                        browser=WhatsAppBrowser(client,location)
                        try:await browser.start()
                        except Exception as exc:
                            await client.heartbeat('error',note=f'Browser launch failed: {type(exc).__name__}')
                            browser=None
                            LOG.warning('Browser did not launch: %s',exc)
                            await asyncio.sleep(10)
                            continue
                    if not await browser.authenticated():
                        qr=await browser.capture_qr()
                        await client.heartbeat('awaiting_qr',note='Scan QR using WhatsApp Linked Devices',qr_png_b64=qr)
                    else:
                        try:
                            saved=await browser.scan_cycle(groups)
                            stats=browser.last_scan
                            note=(f"Verified chats {stats['located']}/{min(2,len(groups))}; "
                                  f"visible {stats['messages_visible']}, readable {stats['readable']}, "
                                  f"matching {stats['candidates']}, imported {stats['imported']}, "
                                  f"duplicate {stats['duplicates']}, missing {stats['missing']}, "
                                  f"no metadata {stats['metadata_missing']}, date errors {stats['timestamp_errors']}, "
                                      f"API errors {stats['api_errors']}, other errors {stats['errors']}; "
                                      f"lookup {browser.last_lookup.get('reason','-')} | search {browser.last_lookup.get('search_attempted',False)} | hits {browser.last_lookup.get('exact_list_hits',0)} | header labels {browser.last_lookup.get('header_labels_checked',0)}")
                            LOG.info('Collector scan: %s',note)
                            if groups and stats['located']==0:
                                # The browser is logged in, but nothing is being scanned.
                                # Surface the actual issue in the dashboard, not just logs.
                                note=(f"No configured group found in WhatsApp (0/{stats['configured']}). "
                                      f"Last attempted: {browser.group[:55]}. "
                                      f"Lookup: {browser.last_lookup.get('reason','unknown')}; "
                                      f"search available: {browser.last_lookup.get('search_available',False)}; "
                                      f"Configure the exact WhatsApp chat title separately in Settings.")
                            elif stats['api_errors']:
                                note=(f"WhatsApp scan reached {stats['located']} chats but API rejected "
                                      f"{stats['api_errors']} message(s). Check collector log. "
                                      f"Imports {stats['imported']}.")
                            elif stats['timestamp_errors'] or stats['metadata_missing']:
                                note=(f"WhatsApp found {stats['candidates']} matching messages; "
                                      f"{stats['timestamp_errors']} invalid dates and "
                                      f"{stats['metadata_missing']} missing timestamps. "
                                      f"Verify DMY/MDY in launcher. Imported {stats['imported']}.")
                            elif stats['located'] and not stats['candidates']:
                                note=(f"Opened {stats['located']} WhatsApp chat(s) but no "
                                      f"recognised T002/T003, PWT, SPL, PL, Near Miss or Late "
                                      f"messages were found in the loaded chat history.")
                            # Backend contract limits MonitorHeartbeat.note to
                            # 280 characters. Longer diagnostic notes used to
                            # trigger HTTP 422 and suppress collector status.
                            await client.heartbeat('connected',current_group=browser.group,note=bounded_status_note(note))
                        except httpx.HTTPStatusError as exc:
                            if exc.response.status_code==401:raise
                            await client.heartbeat('error',note='An ingestion API request failed; see collector log')
                await asyncio.sleep(4)
            except (httpx.HTTPError,OSError) as exc:
                failures+=1
                LOG.warning('Could not contact web backend (%d): %s HTTP=%s endpoint=%s', failures, type(exc).__name__, getattr(getattr(exc,'response',None),'status_code','N/A'), getattr(getattr(getattr(exc,'request',None),'url',None),'path','N/A'))
                # Do not keep a collector running without valid admin control.
                if browser and (failures>=3 or isinstance(exc,httpx.HTTPStatusError) and exc.response.status_code==401):
                    await browser.close();browser=None
                await asyncio.sleep(min(20,4*failures))
    except (KeyboardInterrupt,asyncio.CancelledError):
        pass
    finally:
        if browser:await browser.close()
        await client.close()

def main():
    logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s - %(message)s')
    try:asyncio.run(serve())
    except KeyboardInterrupt:print('Collector stopped')

if __name__=='__main__':main()
