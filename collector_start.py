"""Read only the RailOps-specific pairing configuration; no other product's credentials."""
import json, os, sys, urllib.request
from pathlib import Path
URL='http://127.0.0.1:8011'
def collector_config(store):
    store=Path(store)
    if os.name=='nt':
        path=store/'launcher-settings.json'
        if not path.is_file():return None
        cfg=json.loads(path.read_text(encoding='utf-8'))
        if not cfg.get('token_dpapi'):return None
        from launcher_secrets import decrypt_token
        token=decrypt_token(cfg['token_dpapi'])
    elif sys.platform=='darwin':
        path=store/'macos-launcher-settings.json'
        if not path.is_file():return None
        cfg=json.loads(path.read_text(encoding='utf-8'))
        from macos_keychain import read_pairing_key
        token=read_pairing_key()
    else:return None
    if cfg.get('url','').rstrip('/')!=URL or not isinstance(token,str) or len(token)<35:return None
    date_order=cfg.get('date_order','DMY')
    if date_order not in ('DMY','MDY'):raise ValueError('Invalid date format')
    browser_mode=cfg.get('browser_mode','Visible')
    if browser_mode not in ('Visible','Headless'):raise ValueError('Invalid browser mode')
    return token,date_order,browser_mode

def collector_environment(base,store,token,date_order,browser_mode,stop_path):
    """Same environment for One Click and administrator Control Centre."""
    env=base.copy()
    env.update(OI_WEB_URL=URL,OI_BRIDGE_TOKEN=token,OI_COLLECTOR_STOP_FILE=str(stop_path),OI_SESSION_DIR=str(Path(store)/'whatsapp_session'),OI_BROWSER_HEADLESS='false' if browser_mode=='Visible' else 'true',OI_WHATSAPP_DATE_ORDER=date_order)
    return env

def verify_pairing(url,token):
    if url!=URL:raise ValueError('Only the local RailOps backend can be paired here')
    # Do not follow redirects with a pairing key.
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    req=urllib.request.Request(url+'/api/bridge/commands',headers={'Authorization':'Bearer '+token})
    with urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect()).open(req,timeout=10) as response:
        data=json.load(response)
    if not isinstance(data.get('running'),bool):raise ValueError('Invalid bridge response')
    return data
