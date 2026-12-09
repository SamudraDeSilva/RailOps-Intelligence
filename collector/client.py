"""Token-authenticated, outbound-only HTTPS communication to the web API."""
import os
import httpx
from urllib.parse import urlsplit

class BridgeClient:
    def __init__(self,url: str,token: str):
        url=url.strip().rstrip('/')
        parsed=urlsplit(url)
        local=parsed.hostname in {'localhost','127.0.0.1','::1'}
        if parsed.scheme!='https' and not (parsed.scheme=='http' and local):
            raise ValueError('Hosted endpoints must use HTTPS (local HTTP allowed only for localhost)')
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('The server URL must not contain credentials or a query')
        if not token or len(token)<35:raise ValueError('Pair the connector first and provide OI_BRIDGE_TOKEN')
        self.url=url
        self.client=httpx.AsyncClient(base_url=url,headers={'Authorization':f'Bearer {token}','User-Agent':'OperationalIntelligencePilotBridge/0.4'},timeout=30.0,follow_redirects=False)
    async def get_commands(self):
        r=await self.client.get('/api/bridge/commands');r.raise_for_status();return r.json()
    async def heartbeat(self,status,**details):
        r=await self.client.post('/api/bridge/heartbeat',json={'status':status,**details});r.raise_for_status();return r.json()
    async def send_report(self,report):
        r=await self.client.post('/api/bridge/attendance',json=report);r.raise_for_status();return r.json()
    async def close(self):await self.client.aclose()
