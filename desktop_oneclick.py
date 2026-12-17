"""Single-icon desktop entry point. All app data lives in the private OS user store."""
import os, sys, subprocess, uuid, sqlite3, shutil, tempfile, socket, time, json, threading, queue, webbrowser, urllib.request
from pathlib import Path
from contextlib import closing
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from dotenv import dotenv_values
from desktop_accounts import LauncherAccounts, CONTROLS
from desktop_platform import brand_window, python_console, python_gui, NO_WINDOW
from collector_start import collector_config, verify_pairing, collector_environment
ROOT=Path(__file__).resolve().parent
STORE=ROOT.parent
URL='http://127.0.0.1:8011'

def environment():
    env=os.environ.copy()
    for key in ('DATABASE_URL','OI_DATABASE_MODE','OI_DATA_DIR','OI_REPORT_DIR','OI_EMPLOYEE_FILE_DIR','OI_CERTIFICATE_DIR','PYTHONPATH','OI_BRIDGE_TOKEN'):
        env.pop(key,None)
    env.update(OI_AI_PROVIDER='disabled',OI_DESKTOP_SAVED_DATABASE='1', APP_ENV='pilot', ALLOWED_HOSTS='127.0.0.1,localhost',PYTHONUNBUFFERED='1')
    return env

def port_busy():
    with socket.socket() as s:
        s.settimeout(.3); return s.connect_ex(('127.0.0.1',8011))==0

class Desktop:
    def __init__(self,root):
        self.root=root;self.server=None;self.collector=None;self.stop_path=None;self.collector_note="";self.admin=None;self.events=queue.Queue();self.starting=False;self.closed=False;self.role=None;self.failures=0;self.ready=False;self.setup_ok=False;self.installing=False
        self.accounts=LauncherAccounts(STORE/'launcher-accounts.json')
        brand_window(root);root.title('RailOps Intelligence | One Click');root.geometry('600x660');root.resizable(False,False)
        self.frame=ttk.Frame(root,padding=25);self.frame.pack(fill='both',expand=True)
        self.status=tk.StringVar(value='Not started');self.status_label=None;self.recoveries=0;self.recovery_after=None
        root.protocol('WM_DELETE_WINDOW',self.close);root.after(100,self.pump);root.after(200,self.setup)
    def _header(self,caption):
        for w in self.frame.winfo_children():w.destroy()
        ttk.Label(self.frame,text='RailOps',foreground='#087e72',font=('Helvetica',11,'bold')).pack(anchor='w')
        ttk.Label(self.frame,text='RailOps Intelligence',font=('Helvetica',23,'bold')).pack(anchor='w',pady=(6,0))
        ttk.Label(self.frame,text=caption).pack(anchor='w',pady=(0,18))
    def _password(self,role):
        a=simpledialog.askstring('Launcher account','Choose '+role+' launcher password (12–256 characters):',show='*',parent=self.root)
        if a is None:return None
        b=simpledialog.askstring('Confirm password','Re-enter the password:',show='*',parent=self.root)
        if a!=b or not 12<=len(a)<=256:raise ValueError('Passwords must match and contain 12–256 characters.')
        return a
    def setup(self):
        try:
            if not self.accounts.exists():
                self._header('First-time launcher account setup')
                messagebox.showinfo('Independent launcher accounts','Create the initial administrator and standard launcher user. Additional users can be created later. Web accounts are separate.',parent=self.root)
                a=self._password('administrator');u=self._password('standard user') if a else None
                if not a or not u:self.close();return
                self.accounts.create(a,u)
            self.login_screen()
        except Exception as e:messagebox.showerror('Launcher setup stopped',str(e),parent=self.root);self.close()
    def login_screen(self):
        self.role=None;self._header('Desktop launcher sign-in • v1.0.7 Production Pilot')
        ttk.Label(self.frame,text='Launcher account (separate from your web login)').pack(anchor='w')
        name=tk.StringVar(value='user');ttk.Combobox(self.frame,state='readonly',textvariable=name,values=self.accounts.names()).pack(fill='x',pady=(2,12))
        ttk.Label(self.frame,text='Launcher password').pack(anchor='w');pw=ttk.Entry(self.frame,show='*');pw.pack(fill='x',pady=(2,12));pw.focus_set()
        def sign_in():
            try:
                value=pw.get();pw.delete(0,'end')
                if not self.accounts.authenticate(name.get(),value):
                    self.failures+=1;btn.configure(state='disabled');self.root.after(min(self.failures,10)*1000,lambda:btn.configure(state='normal') if btn.winfo_exists() else None);messagebox.showerror('Sign-in refused','Incorrect launcher credentials.',parent=self.root);return
                self.failures=0;self.role=name.get()
                self.setup_ok=(STORE/'rail-workspace-ready').is_file()
                if self.role=='admin' and not self.setup_ok:self.prepare_workspace()
                self.panel()
            except Exception as e:messagebox.showerror('Sign-in stopped',str(e),parent=self.root);self.role=None;self.login_screen()
        btn=ttk.Button(self.frame,text='Sign in to launcher',command=sign_in);btn.pack(fill='x');pw.bind('<Return>',lambda e: sign_in() if str(btn['state'])!='disabled' else None)
        ttk.Label(self.frame,text='This login only unlocks launcher controls. The web application retains its existing independent login.',wraplength=520).pack(anchor='w',pady=18)
    def prepare_workspace(self):
        if self.role!='admin':raise PermissionError('Launcher administrator required.')
        if (STORE/'rail-workspace-ready').is_file():self.setup_ok=True;return
        messagebox.showinfo('First web account','Create a separate RailOps web administrator. This does not use or import any other installation.',parent=self.root)
        name=simpledialog.askstring('Web administrator','Choose web administrator username:',initialvalue='railadmin',parent=self.root)
        if not name:return
        password=self._password('web administrator')
        if not password:return
        if (ROOT/'.env').exists():raise RuntimeError('Existing database configuration found. Initial setup refuses to overwrite it.')
        env=environment();env['OI_DATABASE_MODE']='sqlite'
        result=subprocess.run([python_console(),'-m','backend.rail_setup'],cwd=ROOT,env=env,input=json.dumps({'username':name,'password':password}),text=True,capture_output=True,creationflags=NO_WINDOW)
        if result.returncode:raise RuntimeError('Web account creation failed. Existing data not overwritten. '+result.stderr.splitlines()[-1][:250])
        data=json.loads(result.stdout.strip().splitlines()[-1]);(STORE/'rail-workspace-ready').write_text('ready')
        self.setup_ok=True
        messagebox.showinfo('Web administrator created','Username: '+data['username']+'\nOne-time recovery code (save securely offline):\n'+data['recovery_code'],parent=self.root)
    def allowed(self,action):return self.role is not None and self.accounts.allowed(self.role,action)
    def panel(self):
        self._header('Launcher • '+('Administrator' if self.role=='admin' else 'Standard user'))
        if self.allowed('status'):ttk.Label(self.frame,textvariable=self.status,wraplength=530).pack(anchor='w',pady=(0,8))
        actions={'start':self.start_server,'stop':self.stop_requested,'open':self.open_workspace,'check':self.check_connection}
        for key,fn in actions.items():
            if self.allowed(key):ttk.Button(self.frame,text=CONTROLS[key],command=fn).pack(fill='x',pady=2)
        if self.role=='admin':
            for label,fn in [('Manage launcher accounts & permissions',self.permissions),('Database / WhatsApp control centre',self.admin_tools),('Install / repair optional collector',self.install_collector),('Restore database / rollback release',self.maintenance)]:
                ttk.Button(self.frame,text=label,command=fn).pack(fill='x',pady=2)
            if not self.setup_ok:ttk.Button(self.frame,text='Set up workspace',command=self.retry_setup).pack(fill='x',pady=2)
        ttk.Button(self.frame,text='Sign out of launcher',command=self.logout).pack(fill='x',pady=(8,2))
        ttk.Button(self.frame,text='Quit launcher',command=self.close).pack(fill='x',pady=2)
        ttk.Label(self.frame,text='Web accounts and permissions are independent. Start launches the server and the configured collector. Monitoring must be enabled in the web application.',wraplength=530).pack(anchor='w',pady=(6,0))
    def retry_setup(self):
        if self.role!='admin':return
        try:self.prepare_workspace();self.panel()
        except Exception as e:messagebox.showerror('Workspace setup',str(e),parent=self.root)
    def permissions(self):
        if self.role!='admin':return
        win=tk.Toplevel(self.root);win.title('Launcher account administration');win.transient(self.root);win.grab_set();f=ttk.Frame(win,padding=20);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Individual launcher accounts (not web accounts)').pack(anchor='w',pady=(0,10))
        name=tk.StringVar();picker=ttk.Combobox(f,textvariable=name,state='readonly');picker.pack(fill='x')
        checks={k:tk.BooleanVar() for k in CONTROLS};enabled=tk.BooleanVar()
        for k,label in CONTROLS.items():ttk.Checkbutton(f,text=label,variable=checks[k]).pack(anchor='w',pady=3)
        ttk.Checkbutton(f,text='Account enabled',variable=enabled).pack(anchor='w',pady=3)
        def load(*args):
            users=self.accounts.users(self.role);current=users.get(name.get())
            if not current:return
            for k,v in checks.items():v.set(k in current['permissions'])
            enabled.set(current['enabled'])
        def refresh(selected=None):
            users=self.accounts.users(self.role);picker['values']=list(users);name.set(selected or next(iter(users),''));load()
        def save():
            try:
                self.accounts.update(self.role,name.get(),[k for k,v in checks.items() if v.get()]);self.accounts.set_enabled(self.role,name.get(),enabled.get());messagebox.showinfo('Saved','Launcher permissions saved.',parent=win)
            except Exception as e:messagebox.showerror('Not saved',str(e),parent=win)
        def add():
            try:
                user=simpledialog.askstring('New launcher user','Username:',parent=win)
                if not user:return
                password=self._password('new launcher user')
                if password:self.accounts.add(self.role,user,password);refresh(user.strip().lower())
            except Exception as e:messagebox.showerror('Not created',str(e),parent=win)
        def reset():
            try:
                password=self._password('launcher user')
                if password:self.accounts.reset_user(self.role,name.get(),password);messagebox.showinfo('Saved','Launcher password updated; web account unchanged.',parent=win)
            except Exception as e:messagebox.showerror('Not saved',str(e),parent=win)
        picker.bind('<<ComboboxSelected>>',load);refresh()
        ttk.Button(f,text='Save permissions and status',command=save).pack(fill='x',pady=4)
        ttk.Button(f,text='Add launcher user',command=add).pack(fill='x',pady=4)
        ttk.Button(f,text='Reset selected launcher password',command=reset).pack(fill='x',pady=4)
        ttk.Button(f,text='Close',command=win.destroy).pack(fill='x',pady=4)
    def start_server(self, recovery=False):
        if not self.allowed('start') or self.starting or self.installing or self.closed:return
        if not (STORE/'rail-workspace-ready').is_file():messagebox.showwarning('Workspace not ready','Ask the launcher administrator to complete workspace setup.',parent=self.root);return
        if self.server and self.server.poll() is None:return
        if self.admin and self.admin.poll() is None:return
        if port_busy():messagebox.showwarning('Port occupied','Stop the previous application before starting this workspace.',parent=self.root);return
        self.cancel_recovery()
        if not recovery:self.recoveries=0
        self.starting=True;self.ready=False;self.status.set('Starting application and checking database…')
        def work():
            try:
                with open(STORE/'server.log','a',encoding='utf-8') as log:
                    self.server=subprocess.Popen([python_console(),'-m','uvicorn','backend.main:app','--host','127.0.0.1','--port','8011','--no-access-log'],cwd=ROOT,env=environment(),stdout=log,stderr=subprocess.STDOUT,creationflags=NO_WINDOW)
                    deadline=time.monotonic()+180
                    while time.monotonic()<deadline:
                        if self.closed:return
                        if self.server.poll() is not None:raise RuntimeError('Backend exited. See private server.log.')
                        try:
                            with urllib.request.urlopen(URL+'/api/health',timeout=1) as r: result=json.load(r)
                            if result.get('application')=='RailOps Intelligence' and result.get('status')=='ok':
                                note=self.start_collector()
                                self.events.put(('ready',note));return
                        except Exception:pass
                        time.sleep(.5)
                    raise RuntimeError('Startup timed out. See private server.log.')
            except Exception as e:self.stop_server();self.events.put(('error',str(e)))
        threading.Thread(target=work,daemon=True).start()
    def start_collector(self):
        # Start only the authorised local companion, never change the web monitoring permission.
        try:
            config=collector_config(STORE)
            if not config:return 'Web ready | WhatsApp not paired; ask launcher administrator.'
            token,date_order,browser_mode=config
            commands=verify_pairing(URL,token)
            probe=subprocess.run([python_console(),'-c','import playwright, httpx'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=NO_WINDOW,timeout=15)
            if probe.returncode:return 'Web ready | Collector dependencies missing; ask administrator.'
            self.stop_path=STORE/('stop-collector-'+uuid.uuid4().hex+'.flag')
            env=collector_environment(environment(),STORE,token,date_order,browser_mode,self.stop_path)
            with open(STORE/'collector.log','a',encoding='utf-8') as log:
                self.collector=subprocess.Popen([python_console(),'-m','collector_supervisor'],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,creationflags=NO_WINDOW)
            return 'Web ready | Collector starting' if commands['running'] else 'Web ready | Collector waiting for web administrator to enable monitoring.'
        except Exception:
            return 'Web ready | Collector unavailable; ask administrator to check pairing and setup.'
    def stop_collector(self):
        p=self.collector
        try:
            if p and p.poll() is None:
                if self.stop_path:self.stop_path.write_text('stop',encoding='utf-8')
                try:p.wait(timeout=35)
                except subprocess.TimeoutExpired:
                    p.terminate()
                    try:p.wait(timeout=5)
                    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
        finally:
            if self.stop_path:self.stop_path.unlink(missing_ok=True)
            self.collector=None;self.stop_path=None
    def stop_server(self):
        self.stop_collector()
        p=self.server
        if p and p.poll() is None:
            p.terminate()
            try:p.wait(timeout=8)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
        self.server=None;self.ready=False
    def cancel_recovery(self):
        if self.recovery_after is not None:
            self.root.after_cancel(self.recovery_after);self.recovery_after=None
    def recover_server(self):
        self.recovery_after=None
        if self.closed or self.starting or not self.allowed('start') or self.admin:return
        self.start_server(recovery=True)
    def maintenance(self):
        if self.role!='admin' or self.starting or self.installing or self.admin:return
        if self.server or self.collector or port_busy():messagebox.showwarning('Offline maintenance','Stop all web and collector processes first.',parent=self.root);return
        self.cancel_recovery()
        win=tk.Toplevel(self.root);win.title('Offline maintenance');win.transient(self.root);win.grab_set()
        f=ttk.Frame(win,padding=20);f.pack(fill='both',expand=True)
        ttk.Label(f,text='Restore and rollback require an offline workspace.',wraplength=480).pack(anchor='w',pady=5)
        def restore_db():
            if port_busy() or self.server or self.collector:return
            from dotenv import dotenv_values
            cfg=dotenv_values(ROOT/'.env',interpolate=False)
            if cfg.get('OI_DATABASE_MODE')=='postgresql' or cfg.get('DATABASE_URL') and cfg.get('OI_DATABASE_MODE')!='sqlite':
                messagebox.showwarning('Cloud database','Use the database provider restore procedure; no local restore is performed.',parent=win);return
            from pilot_storage import restore,logger
            if cfg.get('OI_DATA_DIR') and Path(cfg['OI_DATA_DIR']).resolve()!=(ROOT/'data').resolve():
                messagebox.showwarning('Custom database path','Use the approved offline recovery procedure for custom data locations.',parent=win);return
            destination=ROOT/'data'/'web_pilot.db'
            source=filedialog.askopenfilename(parent=win,title='Select verified RailOps SQLite backup',initialdir=str(ROOT/'data'/'backups'),filetypes=[('SQLite database','*.db')])
            if not source:return
            if not messagebox.askyesno('Restore database','This replaces current database records with the selected snapshot, including accounts and historical data. Newer records will be absent. A safety backup is created, sessions and pairing are revoked, and reports require regeneration. All processes must be stopped. Continue?',parent=win):return
            if simpledialog.askstring('Confirm restoration','Type RESTORE to continue:',parent=win)!='RESTORE':return
            try:
                safety=restore(source,destination,ROOT/'data'/'backups');logger(ROOT/'data'/'logs'/'launcher').info('offline_restore_completed safety=%s',safety.name)
                messagebox.showinfo('Restore completed','Safety backup: '+safety.name+'\nSign in using the snapshot administrator credentials; configure a new pairing key.',parent=win)
            except Exception as exc:
                logger(ROOT/'data'/'logs'/'launcher').error('offline_restore_failed type=%s',type(exc).__name__);messagebox.showerror('Restore stopped',str(exc),parent=win)
        def rollback_code():
            if port_busy() or self.server or self.collector:return
            if not messagebox.askyesno('Rollback code','Restore the pre-upgrade application code only? Your database and configuration will not be reverted. Close this launcher and use the earlier One Click package afterwards.',parent=win):return
            from release_rollback import rollback
            try:
                prior=rollback(ROOT,STORE);messagebox.showinfo('Rollback completed','Previous code restored. Close this version and open the earlier One Click package.',parent=win);win.destroy();self.closed=True;self.root.destroy()
            except Exception as exc:messagebox.showerror('Rollback stopped',str(exc),parent=win)
        ttk.Button(f,text='Restore SQLite snapshot',command=restore_db).pack(fill='x',pady=4)
        ttk.Button(f,text='Rollback previous application code',command=rollback_code).pack(fill='x',pady=4)
        ttk.Button(f,text='Close',command=win.destroy).pack(fill='x',pady=4)
    def stop_requested(self):
        if not self.allowed('stop') or self.starting:return
        self.cancel_recovery();self.stop_server();self.status.set('Stopped')
    def open_workspace(self):
        if not self.allowed('open'):return
        if self.ready and self.server and self.server.poll() is None:webbrowser.open(URL)
        else:messagebox.showinfo('Workspace','Start the application first, or ask your administrator.',parent=self.root)
    def check_connection(self):
        if not self.allowed('check'):return
        def work():
            try:
                with urllib.request.urlopen(URL+'/api/health',timeout=3) as r:ok=json.load(r).get('status')=='ok'
            except Exception:ok=False
            self.events.put(('check','Application health endpoint responded.' if ok else 'Application health endpoint unavailable.'))
        threading.Thread(target=work,daemon=True).start()
    def admin_tools(self):
        if self.role!='admin' or self.starting or self.installing or (self.admin and self.admin.poll() is None):return
        if not self.setup_ok:messagebox.showwarning('Workspace setup','Complete workspace setup first.',parent=self.root);return
        if not messagebox.askokcancel('Administrator tools','This stops the workspace and opens the administrator Control Centre. Close it when finished.',parent=self.root):return
        self.cancel_recovery();self.stop_server();self.status.set('Administrator Control Centre is open.')
        script='launcher.pyw' if os.name=='nt' else 'macos_launcher.py'
        self.admin=subprocess.Popen([python_gui(),str(ROOT/script)],cwd=ROOT,env=environment(),creationflags=NO_WINDOW);self.root.after(500,self.wait_admin)
    def install_collector(self):
        if self.role!='admin' or self.installing or self.starting or self.server or (self.admin and self.admin.poll() is None):return
        if not messagebox.askokcancel('Optional collector','Install optional collector Python packages and Chromium? Internet access is required. This does not change web accounts or permissions.',parent=self.root):return
        self.installing=True;self.status.set('Installing optional collector…')
        def work():
            try:
                with open(STORE/'collector-installation.log','w',encoding='utf-8') as log:
                    for cmd in ([python_console(),'-m','pip','install','--prefer-binary','-r','requirements-collector.txt'],[python_console(),'-m','playwright','install','chromium']):subprocess.run(cmd,check=True,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,creationflags=NO_WINDOW)
                self.events.put(('collector','Optional collector installation completed.'))
            except Exception:self.events.put(('collector','Collector installation failed. See collector-installation.log; core application is unaffected.'))
        threading.Thread(target=work,daemon=True).start()
    def pump(self):
        try:
            while True:
                kind,msg=self.events.get_nowait()
                if kind=='ready':self.starting=False;self.ready=True;self.status.set(msg or 'Workspace ready')
                elif kind=='error':self.starting=False;self.ready=False;self.status.set('Startup failed.');messagebox.showerror('Startup failed',msg if self.role=='admin' else 'Contact your launcher administrator.',parent=self.root)
                elif kind=='check' and self.allowed('check'):messagebox.showinfo('Connection check',msg,parent=self.root)
                elif kind=='collector':self.installing=False;self.status.set(msg)
        except queue.Empty:pass
        if not self.starting and self.ready and self.server and self.server.poll() is not None:
            self.stop_server()
            from pilot_storage import logger
            logger(ROOT/'data'/'logs'/'launcher').warning('web_process_exited')
            if self.allowed('start') and self.recoveries<3 and not self.closed:
                delay=(5,15,45)[self.recoveries];self.recoveries+=1
                self.status.set('Web server stopped unexpectedly; controlled restart scheduled.')
                self.recovery_after=self.root.after(delay*1000,self.recover_server)
            else:self.status.set('Web server stopped unexpectedly; contact administrator.')
        if not self.starting and self.collector and self.collector.poll() is not None:
            self.stop_collector();self.status.set('Web ready | Collector stopped; restart or ask administrator.')
        if not self.closed:self.root.after(100,self.pump)
    def wait_admin(self):
        if self.admin and self.admin.poll() is None:self.root.after(500,self.wait_admin)
        else:self.admin=None;self.status.set('Control Centre closed. Start application when ready.')
    def logout(self):
        if self.starting or self.installing or (self.admin and self.admin.poll() is None):messagebox.showwarning('Busy','Finish the current operation first.',parent=self.root);return
        self.login_screen()
    def close(self):
        if self.starting or self.installing or (self.admin and self.admin.poll() is None):messagebox.showwarning('Busy','Finish the current operation first.',parent=self.root);return
        self.cancel_recovery();self.closed=True;self.stop_server();self.root.destroy()

if __name__=='__main__':
    os.umask(0o077);root=tk.Tk();Desktop(root);root.mainloop()
