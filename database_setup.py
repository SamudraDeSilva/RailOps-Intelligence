"""Desktop-only graphical database setup, independent of backend startup."""
from __future__ import annotations
import os
# Import models independently of any broken saved cloud configuration.
os.environ.pop('OI_DESKTOP_SAVED_DATABASE',None)
os.environ['OI_DATABASE_MODE']='sqlite'
os.environ['APP_ENV']='development'
import queue
import threading
import socket
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, scrolledtext
from dotenv import dotenv_values
from backend import database_wizard as svc
from backend.cloud_migration import MigrationError

ROOT=Path(__file__).resolve().parent

class Wizard:
    def __init__(self,root):
        self.root=root; self.events=queue.Queue(); self.busy=False; self.validated=None; self.ready=None
        root.title('RailOps Intelligence | Database Setup'); root.geometry('760x690'); root.minsize(660,600)
        self.url=tk.StringVar(); self.allow=tk.BooleanVar(value=False); self.status=tk.StringVar(value='Ready')
        cfg=dotenv_values(ROOT/'.env',interpolate=False)
        if (cfg.get('DATABASE_URL') or '').startswith(('postgresql://','postgresql+psycopg://','postgres://')):
            self.url.set(cfg['DATABASE_URL'])
        frame=ttk.Frame(root,padding=20); frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='Cloud Database Setup',font=('Helvetica',21,'bold')).pack(anchor='w')
        ttk.Label(frame,text='Neon PostgreSQL | Private, local setup',font=('Helvetica',11)).pack(anchor='w',pady=(0,12))
        mode=cfg.get('OI_DATABASE_MODE') or ('postgresql' if cfg.get('DATABASE_URL') else 'sqlite')
        ttk.Label(frame,text='Saved mode: '+mode+' (restart required after changes)').pack(anchor='w')
        self.source=svc.local_path(ROOT)
        ttk.Label(frame,text='Local source: '+str(self.source),wraplength=690).pack(anchor='w',pady=(3,12))
        ttk.Label(frame,text='1. Copy the direct connection string from Neon Connect (pooling OFF).\nPaste the complete URL below. The password is hidden.',wraplength=690).pack(anchor='w')
        self.entry=ttk.Entry(frame,textvariable=self.url,show='•'); self.entry.pack(fill='x',pady=6)
        buttons=ttk.Frame(frame); buttons.pack(fill='x',pady=(0,10))
        self.buttons=[]
        def button(parent,label,cmd):
            b=ttk.Button(parent,text=label,command=cmd); b.pack(side='left',padx=(0,8)); self.buttons.append(b); return b
        button(buttons,'Paste from clipboard',self.paste)
        button(buttons,'Test connection',self.test)
        ttk.Label(frame,text='2. Migrate local records into an empty dedicated Neon database. A dry run creates a private local backup and rolls back all cloud changes.',wraplength=690).pack(anchor='w')
        self.check=ttk.Checkbutton(frame,variable=self.allow,text='Allow replacing only untouched initial platform seed rows'); self.check.pack(anchor='w',pady=5)
        row=ttk.Frame(frame); row.pack(fill='x',pady=(0,8))
        button(row,'Validate migration (dry run)',self.dry)
        self.apply_btn=button(row,'Migrate & activate Neon',self.apply)
        ttk.Label(frame,text='Already migrated? Connect to an existing compatible database instead. This does not copy records. To recover, switch back to the local SQLite database.',wraplength=690).pack(anchor='w',pady=(5,5))
        row=ttk.Frame(frame); row.pack(fill='x',pady=(0,8))
        button(row,'Use existing Neon data',self.existing)
        button(row,'Use local SQLite',self.local)
        self.bar=ttk.Progressbar(frame,mode='indeterminate'); self.bar.pack(fill='x')
        ttk.Label(frame,textvariable=self.status,wraplength=690).pack(anchor='w',pady=5)
        self.log=scrolledtext.ScrolledText(frame,height=8,state='disabled',wrap='word'); self.log.pack(fill='both',expand=True)
        ttk.Label(frame,text='Stop every running application/collector before setup. Photos and certificates stay in local data folders. Never share connection URLs.',wraplength=690).pack(anchor='w',pady=(8,0))
        self.url.trace_add('write',self.invalidate); self.allow.trace_add('write',self.invalidate_dry)
        self.refresh(); root.protocol('WM_DELETE_WINDOW',self.close); root.after(100,self.pump)
    def invalidate(self,*_): self.ready=None; self.validated=None; self.refresh()
    def invalidate_dry(self,*_): self.ready=None; self.refresh()
    def paste(self):
        try: self.url.set(self.root.clipboard_get().strip())
        except tk.TclError: messagebox.showwarning('Clipboard','Copy the Neon URL first.',parent=self.root)
    def refresh(self):
        for b in self.buttons: b.configure(state='disabled' if self.busy else 'normal')
        self.entry.configure(state='disabled' if self.busy else 'normal'); self.check.configure(state='disabled' if self.busy else 'normal')
        self.apply_btn.configure(state='normal' if not self.busy and self.ready else 'disabled')
    def append(self,msg):
        self.log.configure(state='normal'); self.log.insert('end',msg+'\n'); self.log.see('end'); self.log.configure(state='disabled')
    def stopped(self):
        # The launcher additionally checks its tracked child processes and configured port.
        try:
            with socket.create_connection(('127.0.0.1',8011),timeout=.25): pass
        except OSError: return True
        messagebox.showwarning('Application running','Stop the server and collector first, then reopen setup.',parent=self.root); return False
    def start(self,label,work,done):
        if self.busy or not self.stopped(): return
        self.busy=True; self.status.set(label); self.refresh(); self.bar.start(12)
        def runner():
            try: self.events.put(('done',done,work()))
            except MigrationError as e: self.events.put(('error',None,str(e)))
            except Exception as e: self.events.put(('error',None,f'{type(e).__name__}: operation failed. Check URL, network, schema and permissions. No credentials or record contents displayed.'))
        threading.Thread(target=runner,daemon=True).start()
    def pump(self):
        try:
            while True:
                kind,callback,value=self.events.get_nowait()
                if kind=='progress': self.append(value); continue
                self.busy=False; self.bar.stop(); self.refresh()
                if kind=='error': self.status.set('Stopped - configuration unchanged unless a commit was reported.'); self.append(value); messagebox.showerror('Setup stopped',value,parent=self.root)
                else: callback(value)
                self.refresh()
        except queue.Empty: pass
        self.root.after(100,self.pump)
    def progress(self,msg): self.events.put(('progress',None,msg))
    def test(self):
        value=self.url.get().strip()
        def done(result):
            self.validated=value; self.status.set('Connection successful'); self.append(f'Connected to {result[0]} / {result[1]}')
        self.start('Testing encrypted connection…',lambda:svc.test_connection(value),done)
    def dry(self):
        value=self.url.get().strip(); allow=self.allow.get(); self.ready=None
        if self.validated!=value: messagebox.showwarning('Test connection first','Test the current URL before validating.',parent=self.root); self.refresh(); return
        def work():
            backup=svc.snapshot(self.source,ROOT); counts,skipped=svc.migrate(value,backup,allow,progress=self.progress)
            return backup,counts,skipped
        def done(result):
            backup,counts,skipped=result; self.ready=(value,allow,backup); self.status.set('Dry run passed - cloud changes rolled back')
            self.append(f'Verified {sum(counts.values()):,} records in {len(counts)} tables; {skipped} sessions excluded. Backup: {backup.name}')
        self.start('Backing up and validating migration…',work,done)
    def apply(self):
        if not self.ready: return
        value,allow,backup=self.ready
        if not messagebox.askyesno('Confirm cloud migration','Commit the verified records to this dedicated Neon database and save the connection? The local database and attachments remain unchanged. Stop all other instances first.',parent=self.root): return
        def work():
            if not svc.unchanged(self.source,backup): raise MigrationError('Local records changed after validation. Run a fresh dry run.')
            counts,_=svc.migrate(value,backup,allow,apply=True,progress=self.progress)
            self.progress(f'Migration committed: {sum(counts.values()):,} records.')
            try: svc.save_cloud(value,ROOT)
            except Exception: raise MigrationError('Migration committed but settings could not be saved. Do not migrate again. Use existing Neon data to activate after fixing folder permissions.') from None
            return sum(counts.values())
        def done(count):
            self.ready=None; self.status.set('Neon activated - close setup and start the application'); self.append(f'Saved cloud configuration. {count:,} records migrated. Sign in again.')
        self.ready=None
        self.start('Committing migration…',work,done)
    def existing(self):
        value=self.url.get().strip()
        if self.validated!=value: messagebox.showwarning('Test connection first','Test the current URL first.',parent=self.root); return
        if not messagebox.askyesno('Use existing cloud data','Use existing cloud records and credentials without importing local records? This does not modify either database.',parent=self.root): return
        def work():
            count=svc.validate_existing(value); svc.save_cloud(value,ROOT); return count
        self.start('Checking existing cloud schema…',work,lambda n:(self.status.set('Neon activated - restart the application'),self.append(f'Configuration saved; {n} enabled cloud accounts.')))
    def local(self):
        if not messagebox.askyesno('Switch to SQLite','Use the local database again? Cloud changes will NOT sync back to SQLite.',parent=self.root): return
        self.start('Checking local database…',lambda:svc.use_local(ROOT),lambda _:(self.status.set('SQLite selected - restart the application'),self.append('Local mode saved. Cloud data unchanged.')))
    def close(self):
        if self.busy: messagebox.showwarning('Operation running','Do not close during validation or migration.',parent=self.root); return
        self.root.destroy()

if __name__=='__main__':
    root=tk.Tk(); from desktop_platform import brand_window; brand_window(root); Wizard(root); root.mainloop()
