"""Independent, per-installation launcher accounts. No web account access."""
import hashlib, hmac, json, os, re, secrets, tempfile
from pathlib import Path
CONTROLS={'start':'Start web application','stop':'Stop web application','open':'Open web application','status':'View service status','check':'Check connection'}
DEFAULT=['start','open','status','check']
def _hash(password,salt):return hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(salt),600_000).hex()
def _credential(password):
    if not isinstance(password,str) or not 12<=len(password)<=256:raise ValueError('Use a password of 12–256 characters.')
    salt=secrets.token_hex(24);return {'salt':salt,'hash':_hash(password,salt)}
def _name(name):
    name=name.strip().lower()
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{2,79}',name):raise ValueError('Username must be 3–80 letters, digits, hyphens or underscores.')
    return name
class LauncherAccounts:
    def __init__(self,path):self.path=Path(path)
    def exists(self):return self.path.is_file()
    def _read(self):
        v=json.loads(self.path.read_text(encoding='utf-8'))
        if v.get('version')!=2 or not isinstance(v.get('accounts'),dict) or 'admin' not in v['accounts']:raise RuntimeError('Invalid launcher account configuration.')
        return v
    def _write(self,v):
        self.path.parent.mkdir(parents=True,exist_ok=True);fd,name=tempfile.mkstemp(prefix='.rail-launcher-',dir=self.path.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(v,f,indent=2);f.flush();os.fsync(f.fileno())
            os.replace(name,self.path)
        finally:
            if os.path.exists(name):os.unlink(name)
    def create(self,admin,user):
        if self.exists():raise RuntimeError('Launcher accounts already exist.')
        if admin==user:raise ValueError('Choose different passwords.')
        self._write({'version':2,'accounts':{'admin':{**_credential(admin),'enabled':True,'permissions':list(CONTROLS)},'user':{**_credential(user),'enabled':True,'permissions':DEFAULT.copy()}}})
    def authenticate(self,name,password):
        c=self._read()['accounts'].get(name)
        return bool(c and c['enabled'] and isinstance(password,str) and len(password)<=256 and hmac.compare_digest(c['hash'],_hash(password,c['salt'])))
    def names(self):return sorted(k for k,v in self._read()['accounts'].items() if v['enabled'])
    def users(self,actor):
        self._admin(actor);return {k:{'enabled':v['enabled'],'permissions':v['permissions'].copy()} for k,v in self._read()['accounts'].items() if k!='admin'}
    def _admin(self,actor):
        if actor!='admin' or not self._read()['accounts']['admin']['enabled']:raise PermissionError('Launcher administrator required.')
    def permissions(self,name):
        c=self._read()['accounts'].get(name);return c['permissions'].copy() if c and c['enabled'] else []
    def allowed(self,name,action):return name=='admin' or action in CONTROLS and action in self.permissions(name)
    def add(self,actor,name,password):
        self._admin(actor);name=_name(name);v=self._read()
        if name in v['accounts']:raise ValueError('Launcher username already exists.')
        v['accounts'][name]={**_credential(password),'enabled':True,'permissions':DEFAULT.copy()};self._write(v)
    def update(self,actor,name,permissions):
        self._admin(actor)
        if name=='admin' or not set(permissions)<=set(CONTROLS):raise ValueError('Invalid launcher permissions.')
        v=self._read();v['accounts'][name]['permissions']=[x for x in CONTROLS if x in permissions];self._write(v)
    def reset_user(self,actor,name,password):
        self._admin(actor)
        if name=='admin':raise ValueError('Cannot reset administrator here.')
        v=self._read();v['accounts'][name].update(_credential(password));self._write(v)
    def set_enabled(self,actor,name,enabled):
        self._admin(actor)
        if name=='admin':raise ValueError('Administrator cannot be disabled.')
        v=self._read();v['accounts'][name]['enabled']=bool(enabled);self._write(v)
