"""One-click desktop controller for the RailOps Intelligence *local pilot*.

No external GUI dependencies. It does not bypass the web app's administrator
Start/Stop command; it only starts/stops the authorised companion on this PC.
Run via Launch_Operational_Intelligence.cmd in the project root.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import socket
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
import tkinter as tk
from tkinter import ttk, scrolledtext, messagebox
from launcher_secrets import encrypt_token, decrypt_token
from desktop_platform import brand_window, python_gui, NO_WINDOW

ROOT = Path(__file__).resolve().parent
STORE = ROOT.parent
CONFIG = STORE / 'launcher-settings.json'
DEFAULT_URL = 'http://127.0.0.1:8011'


def python_executable():
    candidate = ROOT / '.venv' / 'Scripts' / 'python.exe'
    if os.name == 'nt' and candidate.is_file():
        return str(candidate)
    p = Path(sys.executable)
    if p.name.lower() in ('pythonw.exe', 'pythonw'):
        replacement = p.with_name('python.exe' if os.name == 'nt' else 'python')
        if replacement.exists():
            return str(replacement)
    return str(p)


def _validate_url(url):
    u = urllib.parse.urlsplit(url.strip().rstrip('/'))
    local = u.hostname in ('127.0.0.1', 'localhost', '::1')
    if u.scheme not in ('http', 'https') or (u.scheme == 'http' and not local):
        raise ValueError('Use an HTTPS URL, or http://127.0.0.1:8011 for local testing.')
    if not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ('', '/'):
        raise ValueError('Enter only the web app address, without paths, credentials or query parameters.')
    return url.strip().rstrip('/')


def is_local(url):
    return urllib.parse.urlsplit(url).hostname in ('127.0.0.1', 'localhost', '::1')


def _local_port_occupied(url):
    """Check the TCP listener independently of the application's health endpoint."""
    u = urllib.parse.urlsplit(url)
    if not is_local(url):
        return False
    port = u.port or (443 if u.scheme == 'https' else 80)
    try:
        with socket.create_connection((u.hostname, port), timeout=1):
            return True
    except OSError:
        return False


class Launcher:
    def __init__(self, root):
        self.root = root
        root.title('RailOps Intelligence | Local Control Centre')
        root.geometry('880x700')
        root.minsize(740, 580)
        self.messages = queue.Queue()
        self.server = None
        self.collector = None
        self.db_wizard = None
        self.stop_path = None
        self.stopping = False
        self.closing = False
        self.work_thread = None
        self._load()
        self._build()
        self._flush_logs()
        self.root.protocol('WM_DELETE_WINDOW', self._close)
        self.root.after(900, self.test_connection)
        self.root.after(30000, self._periodic_check)

    def _load(self):
        saved = {}
        if CONFIG.exists():
            try:
                saved = json.loads(CONFIG.read_text(encoding='utf-8'))
            except (ValueError, OSError):
                saved = {}
        self.url = tk.StringVar(value=saved.get('url', DEFAULT_URL))
        self.browser_mode = tk.StringVar(value=saved.get('browser_mode', 'Visible'))
        self.date_order = tk.StringVar(value=saved.get('date_order', 'MDY'))
        self.start_backend = tk.BooleanVar(value=saved.get('start_backend', True))
        self.token = tk.StringVar(value='')
        self.initial_error = ''
        if saved.get('token_dpapi'):
            try:
                self.token.set(decrypt_token(saved['token_dpapi']))
            except Exception:
                self.initial_error = 'Stored pairing key could not be decrypted. Paste your pairing key again.'

    def _build(self):
        frame = ttk.Frame(self.root, padding=14)
        frame.pack(fill='both', expand=True)
        ttk.Label(frame, text='RailOps Intelligence | One-Click Launcher', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='Run your local web server and trusted WhatsApp collector without retyping commands.').pack(anchor='w', pady=(4, 12))
        settings = ttk.LabelFrame(frame, text='One-time configuration', padding=12)
        settings.pack(fill='x')
        settings.columnconfigure(1, weight=1)
        ttk.Label(settings, text='Web app URL').grid(row=0, column=0, sticky='w', padx=(0, 12), pady=5)
        ttk.Entry(settings, textvariable=self.url).grid(row=0, column=1, sticky='ew', pady=5)
        ttk.Label(settings, text='Collector pairing key').grid(row=1, column=0, sticky='w', padx=(0, 12), pady=5)
        ttk.Entry(settings, textvariable=self.token, show='*').grid(row=1, column=1, sticky='ew', pady=5)
        ttk.Label(settings, text='Browser mode').grid(row=2, column=0, sticky='w', padx=(0, 12), pady=5)
        modes = ttk.Frame(settings)
        modes.grid(row=2, column=1, sticky='w', pady=5)
        ttk.Radiobutton(modes, text='Visible (working QR login)', variable=self.browser_mode, value='Visible').pack(side='left', padx=(0, 16))
        ttk.Radiobutton(modes, text='Headless (experimental)', variable=self.browser_mode, value='Headless').pack(side='left')
        ttk.Label(settings, text='WhatsApp date order').grid(row=3, column=0, sticky='w', padx=(0, 12), pady=5)
        date_row = ttk.Frame(settings)
        date_row.grid(row=3, column=1, sticky='w', pady=5)
        ttk.Combobox(date_row, textvariable=self.date_order, values=('DMY', 'MDY'), state='readonly', width=8).pack(side='left')
        ttk.Label(date_row, text='Verify this matches WhatsApp message metadata before live imports.', foreground='#755B00').pack(side='left', padx=(10, 0))
        ttk.Checkbutton(settings, text='Start the local web server too (same PC)', variable=self.start_backend).grid(row=4, column=1, sticky='w', pady=5)
        buttons = ttk.Frame(frame)
        buttons.pack(fill='x', pady=(12, 8))
        ttk.Button(buttons, text='Save settings', command=self.save_settings).pack(side='left', padx=(0, 6))
        self.start_btn = ttk.Button(buttons, text='Start application', command=self.start_all)
        self.start_btn.pack(side='left', padx=6)
        self.stop_btn = ttk.Button(buttons, text='Stop application', command=self.stop_all)
        self.stop_btn.pack(side='left', padx=6)
        ttk.Button(buttons, text='Open dashboard', command=self.open_dashboard).pack(side='left', padx=6)
        ttk.Button(buttons, text='Check connection', command=self.test_connection).pack(side='left', padx=6)
        tools = ttk.Frame(frame)
        tools.pack(fill='x', pady=(0, 8))
        ttk.Button(tools, text='Diagnose local imports (no commands)', command=self.diagnose_imports).pack(side='left')
        ttk.Button(tools, text='Install / repair packages', command=self.install_dependencies).pack(side='left', padx=9)
        ttk.Button(tools, text='Database setup', command=self.open_database_setup).pack(side='left')
        self.status = tk.StringVar(value='Not started')
        ttk.Label(frame, textvariable=self.status, font=('Segoe UI', 10, 'bold')).pack(anchor='w', pady=(4, 0))
        ttk.Label(frame, text='In WhatsApp Monitor, an administrator must still click Start monitoring. The collector cannot override that permission.', wraplength=830).pack(anchor='w', pady=(4, 6))
        ttk.Label(frame, text='Collector logs (pairing key and message contents are never printed by the launcher):').pack(anchor='w')
        self.log = scrolledtext.ScrolledText(frame, height=14, wrap='word', state='disabled', font=('Consolas', 9))
        self.log.pack(fill='both', expand=True, pady=(4, 8))
        ttk.Label(frame, text='Data stays in this project’s data/web_pilot.db unless you configured DATABASE_URL. Do not move folders without backing up data.', wraplength=830, foreground='#8B5900').pack(anchor='w')
        if self.initial_error:
            self._say(self.initial_error)
        self._say(f'Project: {ROOT}')
        self._say(f'Local database default: {ROOT / "data" / "web_pilot.db"}')

    def _say(self, line):
        self.messages.put(str(line))

    def _flush_logs(self):
        try:
            while True:
                line = self.messages.get_nowait()
                self.log.configure(state='normal')
                self.log.insert('end', line.rstrip() + '\n')
                self.log.see('end')
                if int(self.log.index('end-1c').split('.')[0]) > 1100:
                    self.log.delete('1.0', '200.0')
                self.log.configure(state='disabled')
        except queue.Empty:
            pass
        if not self.closing:
            self.root.after(140, self._flush_logs)

    def _setting_values(self):
        url = _validate_url(self.url.get())
        if self.date_order.get() not in ('DMY', 'MDY'):
            raise ValueError('Choose DMY or MDY date order.')
        if self.start_backend.get() and not is_local(url):
            raise ValueError('Uncheck local web server when using an online HTTPS backend.')
        return url

    def save_settings(self):
        try:
            url = self._setting_values()
            token = self.token.get().strip()
            STORE.mkdir(parents=True, exist_ok=True)
            data = {'url': url, 'browser_mode': self.browser_mode.get(),
                    'date_order': self.date_order.get(), 'start_backend': self.start_backend.get()}
            if token:
                if len(token) < 35:
                    raise ValueError('The pairing key is too short. Paste the full key from WhatsApp Monitor.')
                data['token_dpapi'] = encrypt_token(token)
            tmp = CONFIG.with_suffix('.tmp')
            tmp.write_text(json.dumps(data, indent=2), encoding='utf-8')
            os.replace(tmp, CONFIG)
            self._say('Settings saved. Pairing key encrypted for this Windows user, outside the project folder.')
            return True
        except Exception as exc:
            messagebox.showerror('Unable to save settings', str(exc), parent=self.root)
            return False

    def _reader(self, proc, name):
        try:
            if proc.stdout:
                for raw in proc.stdout:
                    if not raw:
                        break
                    line = raw.strip()
                    if not line:
                        continue
                    if name == 'Collector' and 'httpx - HTTP Request: POST' in line and '/api/bridge/heartbeat' in line:
                        continue  # High-frequency heartbeat spam; scan/exception lines remain.
                    self._say(f'[{name}] {line}')
        except Exception as exc:
            self._say(f'[{name}] Log reader stopped: {type(exc).__name__}')
        finally:
            self._say(f'[{name}] Process exited ({proc.poll()}).')

    def _launch(self, cmd, environment, name):
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        process = subprocess.Popen(cmd, cwd=str(ROOT), env=environment,
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.STDOUT, text=True, encoding='utf-8',
                                   errors='replace', bufsize=1, creationflags=flags)
        threading.Thread(target=self._reader, args=(process, name), daemon=True).start()
        self._say(f'[{name}] Started process {process.pid}.')
        return process

    def open_database_setup(self):
        if self.db_wizard and self.db_wizard.poll() is None:
            messagebox.showinfo('Database setup','The setup window is already open.',parent=self.root); return
        if self.stopping or any(p and p.poll() is None for p in (self.server,self.collector)):
            messagebox.showwarning('Stop application','Stop the server and collector before configuring the database.',parent=self.root); return
        try:
            url=_validate_url(self.url.get())
            if is_local(url) and _local_port_occupied(url):
                messagebox.showwarning('Server running','Stop the existing server before database setup.',parent=self.root); return
            self.db_wizard=subprocess.Popen([python_gui(),str(ROOT/'database_setup.py')],cwd=str(ROOT),creationflags=NO_WINDOW)
        except Exception:
            messagebox.showerror('Setup unavailable','Install the application dependencies, then reopen database setup.',parent=self.root)

    def start_all(self):
        if self.db_wizard and self.db_wizard.poll() is None:
            messagebox.showwarning("Database setup", "Close database setup before starting the application.", parent=self.root); return
        if self.stopping:
            self._say('Stop is in progress. Please try again after the processes exit.')
            return
        if not self.save_settings():
            return
        token = self.token.get().strip()
        if not token and not self.start_backend.get():
            messagebox.showwarning('Pairing key required', 'Enable local server or enter a collector pairing key.', parent=self.root)
            return
        try:
            url = _validate_url(self.url.get())
            if self.server and self.server.poll() is not None:
                self.server = None
            if self.collector and self.collector.poll() is not None:
                self.collector = None
            if self.collector:
                self._say('Collector is already running.')
                return
            env = os.environ.copy()
            env['PYTHONUNBUFFERED'] = '1'
            env['OI_DESKTOP_SAVED_DATABASE'] = '1'
            exe = python_executable()
            if self.start_backend.get():
                if not self.server:
                    port = urllib.parse.urlsplit(url).port or 8011
                    try:
                        with urllib.request.urlopen(url + '/api/health', timeout=2) as rsp:
                            existing = json.load(rsp)
                    except urllib.error.HTTPError as exc:
                        raise RuntimeError(
                            f'Port {port} is occupied by a server whose /api/health returned HTTP {exc.code}. '
                            'Stop the old or unrelated server before starting RailOps Intelligence. '
                            'Do not delete the data folder.') from exc
                    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
                        if _local_port_occupied(url):
                            raise RuntimeError(
                                f'Port {port} is already in use, but the server is not responding '
                                'as RailOps Intelligence. Stop that process before starting this release.') from exc
                        self.server = self._launch([exe, '-m', 'uvicorn', 'backend.main:app',
                            '--host', '127.0.0.1', '--port', str(port)], env, 'Web server')
                    else:
                        if existing.get('application') == 'RailOps Intelligence':
                            other_build = existing.get('build', 'unknown')
                            raise RuntimeError(
                                f'Another RailOps Intelligence server ({other_build}) is already '
                                f'listening on port {port}. Stop it before starting this package. '
                                'Even a matching build might belong to another installation with different files.')
                        raise RuntimeError(
                            f'An unrelated service is already listening on port {port}. '
                            'Stop it before starting RailOps Intelligence.')
            if not token:
                self.status.set('Local dashboard started. Optional collector not started.')
                self.root.after(3500, self.test_connection)
                return
            self.stop_path = STORE / ('stop-collector-' + uuid.uuid4().hex + '.flag')
            env['OI_COLLECTOR_STOP_FILE'] = str(self.stop_path)
            env['OI_SESSION_DIR'] = str(STORE / 'whatsapp_session')
            env['OI_WEB_URL'] = url
            env['OI_BRIDGE_TOKEN'] = token  # Child environment only; never in command line/log files.
            env['OI_BROWSER_HEADLESS'] = 'false' if self.browser_mode.get() == 'Visible' else 'true'
            env['OI_WHATSAPP_DATE_ORDER'] = self.date_order.get()
            self.collector = self._launch([exe, '-m', 'collector.agent'], env, 'Collector')
            self.status.set('Started. Open WhatsApp Monitor and click Start monitoring in the web app.')
            self.root.after(3500, self.test_connection)
        except Exception as exc:
            self._say('Startup error: ' + str(exc))
            messagebox.showerror('Startup error', str(exc), parent=self.root)

    def _health_thread(self):
        try:
            url = _validate_url(self.url.get())
            with urllib.request.urlopen(url + '/api/health', timeout=8) as rsp:
                health = json.load(rsp)
            if health.get('application') != 'RailOps Intelligence':
                self.messages.put('Connection check: the URL does not appear to be RailOps Intelligence.')
                self.root.after(0, lambda: self.status.set('Unrecognised web server'))
                return
            token = self.token.get().strip()
            if token:
                request = urllib.request.Request(url + '/api/bridge/commands', headers={'Authorization': 'Bearer ' + token})
                with urllib.request.urlopen(request, timeout=12) as rsp:
                    result = json.load(rsp)
                running = bool(result.get('running'))
                n = len(result.get('groups', []))
                label = f'Backend online | {n} active groups | Monitoring {"ON" if running else "OFF"}'
                self._say('Check: ' + label)
                if not running:
                    self._say('Monitoring is OFF. Sign in as Admin -> WhatsApp Monitor -> Start monitoring.')
                if not n:
                    self._say('No active groups. Add/activate groups with exact WhatsApp titles in Settings.')
            else:
                label = 'Backend online | No collector pairing key configured'
            self.root.after(0, lambda: self.status.set(label))
        except urllib.error.HTTPError as exc:
            self._say(f'Connection check: HTTP {exc.code}. A 401 usually means the pairing key has changed.')
            self.root.after(0, lambda: self.status.set('Pairing/backend authentication error'))
        except Exception as exc:
            self._say(f'Connection check failed: {type(exc).__name__}: {exc}')
            self.root.after(0, lambda: self.status.set('Web server not reachable'))

    def test_connection(self):
        threading.Thread(target=self._health_thread, daemon=True).start()

    def _periodic_check(self):
        if not self.closing and not self.stopping:
            self.test_connection()
        if not self.closing:
            self.root.after(30000, self._periodic_check)

    def diagnose_imports(self):
        if self.work_thread and self.work_thread.is_alive():
            self._say('A setup or diagnostic task is already running.')
            return
        if not is_local(self.url.get()):
            self._say('This diagnostic reads the LOCAL database only; your web app URL is hosted remotely.')
            return
        def worker():
            self._say('Running read-only local SQLite diagnostics...')
            try:
                env = os.environ.copy()
                env['PYTHONUNBUFFERED'] = '1'
                cmd = [python_executable(), '-m', 'backend.diagnose_ingestion']
                process = subprocess.Popen(cmd, cwd=str(ROOT), env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace',
                    creationflags=(subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0))
                for line in process.stdout:
                    self._say('[Database] ' + line.rstrip())
                self._say('Read-only diagnostic finished (exit code %s).' % process.wait())
            except Exception as exc:
                self._say('Diagnostic could not run: ' + str(exc))
        self.work_thread = threading.Thread(target=worker, daemon=True)
        self.work_thread.start()

    def open_dashboard(self):
        try:
            webbrowser.open(_validate_url(self.url.get()))
        except Exception as exc:
            messagebox.showerror('Cannot open dashboard', str(exc), parent=self.root)

    def install_dependencies(self):
        if self.work_thread and self.work_thread.is_alive():
            self._say('Installation already running.')
            return
        if self.server or self.collector:
            messagebox.showwarning('Stop first', 'Stop the application before installing or repairing Python packages.', parent=self.root)
            return
        def worker():
            exe = python_executable()
            env = os.environ.copy()
            env['PYTHONUNBUFFERED'] = '1'
            for cmd in ([exe,'-m','pip','install','-r','requirements-dev.txt'],
                        [exe,'-m','pip','install','-r','requirements-collector.txt'],
                        [exe,'-m','playwright','install','chromium']):
                self._say('Installing: ' + ' '.join(cmd[:3]) + ' ...')
                try:
                    proc = subprocess.Popen(cmd,cwd=str(ROOT),env=env,
                        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,
                        text=True,errors='replace',creationflags=(subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0))
                    for line in proc.stdout:
                        self._say('[Setup] ' + line.rstrip())
                    status = proc.wait()
                    if status:
                        self._say(f'Setup failed with exit code {status}.')
                        return
                except Exception as exc:
                    self._say('Setup failed: ' + str(exc))
                    return
            self._say('All packages and Chromium installed. You may now start the application.')
        self.work_thread = threading.Thread(target=worker, daemon=True)
        self.work_thread.start()

    def stop_all(self, close_after=False):
        if self.stopping:
            return
        self.stopping=True
        self.status.set('Stopping collector and local server...')
        def do_stop():
            if self.collector and self.collector.poll() is None:
                if self.stop_path:
                    try:
                        self.stop_path.write_text('stop', encoding='utf-8')
                        self._say('Requesting graceful collector shutdown...')
                    except OSError as exc:
                        self._say('Could not send collector stop request: ' + str(exc))
                try:
                    self.collector.wait(timeout=17)
                except subprocess.TimeoutExpired:
                    self._say('Collector did not exit; stopping process. Check for a remaining Chromium window.')
                    self.collector.terminate()
                    try:self.collector.wait(timeout=5)
                    except subprocess.TimeoutExpired:self.collector.kill()
            if self.server and self.server.poll() is None:
                self.server.terminate()
                try:self.server.wait(timeout=6)
                except subprocess.TimeoutExpired:self.server.kill()
            self.collector = None
            self.server = None
            if self.stop_path:
                try:self.stop_path.unlink(missing_ok=True)
                except OSError:pass
            self.root.after(0, lambda: self._finished_stopping(close_after))
        threading.Thread(target=do_stop,daemon=True).start()

    def _finished_stopping(self, close_after):
        self.stopping=False
        self.status.set('Stopped')
        self._say('Application processes stopped.')
        if close_after:
            self.closing=True
            self.root.destroy()

    def _close(self):
        if self.db_wizard and self.db_wizard.poll() is None:
            messagebox.showwarning("Database setup", "Close database setup first.", parent=self.root); return
        if self.stopping:
            return
        if (self.collector and self.collector.poll() is None) or (self.server and self.server.poll() is None):
            if not messagebox.askyesno('Stop RailOps Intelligence?', 'Closing this launcher will stop the processes it started. Continue?', parent=self.root):
                return
            self.stop_all(close_after=True)
        else:
            self.closing=True
            self.root.destroy()


if __name__ == '__main__':
    app_root = tk.Tk(); brand_window(app_root)
    Launcher(app_root)
    app_root.mainloop()
