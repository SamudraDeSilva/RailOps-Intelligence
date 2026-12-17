"""One-click distribution bootstrap. No third-party imports required before dependency installation."""
import os, sys, subprocess, shutil, zipfile, tempfile, hashlib, threading, queue, time, platform, socket
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

HERE=Path(__file__).resolve().parent
if sys.platform=='darwin': STORE=Path.home()/'Library'/'Application Support'/'RailOps Intelligence'
elif os.name=='nt': STORE=Path(os.environ['LOCALAPPDATA'])/'RailOps Intelligence'
else: STORE=Path.home()/'.local/share/RailOps Intelligence'
BASE_STORE=STORE
STORE=BASE_STORE/'v1.0.7'
RUNTIME=STORE/'runtime';VENV=STORE/('py'+str(sys.version_info.major)+str(sys.version_info.minor)+'-'+platform.machine().lower())
PYTHON=VENV/('Scripts/python.exe' if os.name=='nt' else 'bin/python')

def acquire_lock(path):
    file=open(path,'a+b');file.seek(0);file.write(b'0');file.flush();file.seek(0)
    try:
        if os.name=='nt':
            import msvcrt;msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl;fcntl.flock(file.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except OSError:
        file.close();raise RuntimeError('RailOps Intelligence is already open. Return to its existing window.')
    return file

PREVIOUS_PAYLOAD=None

def install_payload(payload, checksum, status):
    stamp=RUNTIME/'.payload-version'
    existing=stamp.read_text().strip() if stamp.is_file() else None
    if RUNTIME.exists() and (not existing or len(existing)!=64):
        raise RuntimeError('Unrecognised desktop installation. Existing data has not been overwritten.')
    if existing==checksum:return
    status('Preparing application files…')
    with tempfile.TemporaryDirectory(dir=STORE,prefix='stage-') as tmp:
        stage=Path(tmp)/'runtime';stage.mkdir()
        with zipfile.ZipFile(payload) as z:
            for info in z.infolist():
                dest=stage/info.filename
                if not dest.resolve().is_relative_to(stage.resolve()) or Path(info.filename).parts[0] in ('data','.env'):
                    raise RuntimeError('Unsafe package path.')
            z.extractall(stage)
        (stage/'.payload-version').write_text(checksum)
        if not RUNTIME.exists():os.replace(stage,RUNTIME);return
        # Code-only upgrade, with a persistent backup and automatic rollback.
        # Never replace live data, .env or launcher credentials.
        backup=Path(tempfile.mkdtemp(dir=STORE,prefix='code-backup-'))
        done=[]
        records=[]
        try:
            paths=sorted((p for p in stage.rglob('*') if p.is_file() and p.name!='.payload-version'))+[stage/'.payload-version']
            for src in paths:
                rel=src.relative_to(stage);dst=RUNTIME/rel
                if not dst.resolve().is_relative_to(RUNTIME.resolve()):raise RuntimeError('Unsafe installed path.')
                existed=dst.is_file()
                if existed:
                    old=backup/rel;old.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(dst,old)
                dst.parent.mkdir(parents=True,exist_ok=True)
                before=hashlib.sha256(dst.read_bytes()).hexdigest() if existed else None
                after=hashlib.sha256(src.read_bytes()).hexdigest()
                os.replace(src,dst);done.append((rel,existed))
                records.append({'path':rel.as_posix(),'before':before,'after':after})
            import json
            (backup/'rollback-manifest.json').write_text(json.dumps({'from':existing,'to':checksum,'files':records}))
        except Exception:
            for rel,existed in reversed(done):
                dst=RUNTIME/rel
                if existed:shutil.copy2(backup/rel,dst)
                else:dst.unlink(missing_ok=True)
            raise

def run_logged(args,log,phase,cwd=None):
    # No secrets passed to pip. Use platform-specific interpreter, no shell.
    log.write('\n--- '+phase+' ---\n');log.flush()
    try:
        subprocess.run(args,check=True,cwd=cwd,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f'{phase} failed (exit {e.returncode}). Open installation.log for the actual package error. No operational data has been changed.') from None

def prepare(payload, status, log):
    with socket.socket() as check:
        check.settimeout(0.5)
        if check.connect_ex(('127.0.0.1',8011)) == 0:
            raise RuntimeError('Port 8011 is in use. Close the other local service before opening this preview.')
    checksum=hashlib.sha256(payload.read_bytes()).hexdigest()
    expected=(payload.parent/'payload.sha256').read_text().strip()
    if checksum!=expected:raise RuntimeError('Application package integrity verification failed. Download the original package again.')
    install_payload(payload,checksum,status)
    for required in ('backend/__init__.py','backend/main.py','backend/models.py','frontend/index.html','desktop_oneclick.py'):
        if not (RUNTIME/required).is_file():raise RuntimeError('Installed runtime is incomplete. Existing data has not been changed.')
    log.write('Python '+sys.version+'\nInterpreter '+sys.executable+'\nPlatform '+platform.platform()+'\n');log.flush()
    if not PYTHON.is_file():
        status('Creating private Python environment…')
        if VENV.exists():shutil.rmtree(VENV)
        run_logged([sys.executable,'-m','venv',str(VENV)],log,'Python environment creation')
    probe=subprocess.run([str(PYTHON),'-m','pip','--version'],stdout=log,stderr=subprocess.STDOUT)
    if probe.returncode:
        shutil.rmtree(VENV)
        run_logged([sys.executable,'-m','venv',str(VENV)],log,'Rebuild incomplete Python environment')
        run_logged([str(PYTHON),'-m','pip','--version'],log,'Verify pip')
    reqs=['requirements.txt']+(['requirements-macos-launcher.txt'] if sys.platform=='darwin' else [])
    req_hash=hashlib.sha256(b''.join((RUNTIME/r).read_bytes() for r in reqs)).hexdigest()
    stamp=VENV/'.dependencies'
    if not stamp.exists() or stamp.read_text()!=req_hash:
        status('Installing core application dependencies (internet required)…')
        for r in reqs:
            run_logged([str(PYTHON),'-m','pip','install','--disable-pip-version-check','--prefer-binary','-r',str(RUNTIME/r)],log,'Installing '+r,RUNTIME)
        run_logged([str(PYTHON),'-c','import fastapi, uvicorn, sqlalchemy, psycopg, argon2, dotenv, reportlab, matplotlib, PIL, tkinter'],log,'Core dependency import check',RUNTIME)
        stamp.write_text(req_hash)
    status('Opening RailOps Intelligence…')

def main():
    if os.name=='nt' and any(x in sys.executable.lower() for x in ('windowsapps','pythonsoftwarefoundation')): raise RuntimeError('Microsoft Store Python is not supported for this edition. Install Python 3.12 from python.org, including Tcl/Tk.')
    if not (3,11) <= sys.version_info[:2] <= (3,13): raise RuntimeError('Install Python 3.12 (recommended), 3.13 or 3.11 with Tk from python.org.')
    os.umask(0o077);STORE.mkdir(parents=True,exist_ok=True,mode=0o700)
    root=tk.Tk();root.title('RailOps Intelligence');root.geometry('540x205');root.resizable(False,False)
    f=ttk.Frame(root,padding=24);f.pack(fill='both',expand=True)
    ttk.Label(f,text='RailOps Intelligence',font=('Helvetica',23,'bold')).pack(anchor='w')
    ttk.Label(f,text='One Click Desktop Edition • v1.0.7 Production Pilot').pack(anchor='w')
    text=tk.StringVar(value='Checking installation…');ttk.Label(f,textvariable=text,wraplength=490).pack(anchor='w',pady=18)
    bar=ttk.Progressbar(f,mode='indeterminate');bar.pack(fill='x');bar.start(15)
    q=queue.Queue();lock=None
    try:lock=acquire_lock(BASE_STORE/'desktop.lock')
    except RuntimeError as e:messagebox.showinfo('Already open',str(e),parent=root);root.destroy();return
    def work():
        try:
            with open(STORE/'installation.log','w',encoding='utf-8') as log:prepare(HERE/'payload.zip',lambda m:q.put(('status',m)),log)
            q.put(('ready',''))
        except Exception as e:q.put(('error',str(e)))
    def poll():
        try:
            while True:
                k,v=q.get_nowait()
                if k=='status':text.set(v)
                elif k=='error':
                    bar.stop()
                    logpath=STORE/'installation.log'; detail=''
                    try:detail='\n\n'+'\n'.join(logpath.read_text(encoding='utf-8',errors='replace').splitlines()[-12:])[-1800:]
                    except OSError:pass
                    messagebox.showerror('Installation stopped',v+detail+'\n\nPrivate log: '+str(logpath),parent=root);root.destroy();return
                elif k=='ready':
                    root.withdraw();bar.stop()
                    gui=PYTHON.with_name('pythonw.exe') if os.name=='nt' else PYTHON
                    p=subprocess.Popen([str(gui if gui.is_file() else PYTHON),str(RUNTIME/'desktop_oneclick.py')],cwd=RUNTIME,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0) if os.name=='nt' else 0)
                    def wait():
                        if p.poll() is None:root.after(500,wait)
                        else:
                            if p.returncode:messagebox.showerror('Desktop stopped','Desktop process stopped unexpectedly.',parent=root)
                            root.destroy()
                    root.after(500,wait);return
        except queue.Empty:pass
        root.after(100,poll)
    root.protocol('WM_DELETE_WINDOW',lambda:messagebox.showinfo('Setup in progress','Please allow setup to finish.',parent=root))
    threading.Thread(target=work,daemon=True).start();root.after(100,poll);root.mainloop();lock.close()
if __name__=='__main__':main()
