"""Native desktop control centre for RailOps Intelligence v0.5.4 on macOS.

No modifications to Windows launcher, backend, collector, or database schema.
The only persistent secret is stored in the user's macOS Keychain.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import socket
import sqlite3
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
from tkinter import ttk, scrolledtext, messagebox, filedialog

from macos_keychain import read_pairing_key, save_pairing_key, delete_pairing_key

ROOT = Path(__file__).resolve().parent
STORE = ROOT.parent
CONFIG = STORE / 'macos-launcher-settings.json'
DB_PATH = ROOT / 'data' / 'web_pilot.db'
DEFAULT_URL = 'http://127.0.0.1:8011'
EDITION = 'RailOps specialist edition'


def python_executable():
    candidate = ROOT / '.venv-macos' / 'bin' / 'python'
    return str(candidate if candidate.is_file() else Path(sys.executable))


def validate_url(value):
    value = value.strip().rstrip('/')
    parsed = urllib.parse.urlsplit(value)
    local = parsed.hostname in ('127.0.0.1', 'localhost', '::1')
    if (parsed.scheme not in ('http', 'https') or
        (parsed.scheme == 'http' and not local) or not parsed.hostname or
        parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
        raise ValueError('Use a local http://127.0.0.1:8011 address or a complete HTTPS service URL without a path.')
    return value


def local_url(value):
    return urllib.parse.urlsplit(value).hostname in ('127.0.0.1', 'localhost', '::1')


def tcp_listening(value):
    parsed = urllib.parse.urlsplit(value)
    try:
        with socket.create_connection((parsed.hostname, parsed.port or 8011), timeout=0.6):
            return True
    except OSError:
        return False


def fetch_health(url, timeout=2):
    with urllib.request.urlopen(url.rstrip('/') + '/api/health', timeout=timeout) as response:
        return json.load(response)


def import_sqlite_database(source, destination=DB_PATH):
    """Copy an existing user DB with SQLite online-backup API; never overwrite.

    No source write, no demo seed, no credentials logged. The application must
    be stopped when calling this function.
    """
    source = Path(source).expanduser().resolve()
    destination = Path(destination)
    if not source.is_file() or source.stat().st_size < 100:
        raise ValueError('Select an existing non-empty SQLite database file.')
    if destination.exists():
        raise FileExistsError('A database already exists in data/web_pilot.db. It was NOT replaced.')
    if os.environ.get('OI_DATA_DIR') or os.environ.get('DATABASE_URL'):
        raise RuntimeError('An external database path is configured. Import is disabled to prevent using the wrong database.')
    read_uri = 'file:' + urllib.parse.quote(str(source), safe='/') + '?mode=ro'
    with sqlite3.connect(read_uri, uri=True) as conn:
        check = conn.execute('PRAGMA integrity_check').fetchone()[0]
        if check != 'ok':
            raise ValueError('Database integrity check failed: ' + str(check))
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'users', 'groups', 'attendance_reports'}.issubset(tables):
            raise ValueError('This is not a recognised RailOps Intelligence database.')
        destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temp = destination.with_name('.web_pilot-import-' + uuid.uuid4().hex + '.tmp')
        try:
            with sqlite3.connect(temp) as out:
                conn.backup(out)
            os.chmod(temp, 0o600)
            # Do not replace a database created in the meantime.
            if destination.exists():
                raise FileExistsError('Another database appeared. Import cancelled; no file was overwritten.')
            os.link(temp, destination)  # Atomic create-if-absent; on the same filesystem.
        finally:
            temp.unlink(missing_ok=True)
    return destination


class MacLauncher:
    def __init__(self, root):
        self.root = root
        root.title('RailOps Intelligence | macOS Control Centre')
        root.geometry('925x735')
        root.minsize(800, 610)
        self.queue = queue.Queue()
        self.server = None
        self.collector = None
        self.db_wizard = None
        self.stop_path = None
        self.busy = False
        self.stopping = False
        self.closing = False
        self.work_thread = None
        self._load_settings()
        self._render()
        root.protocol('WM_DELETE_WINDOW', self.close_window)
        root.after(100, self._pump)
        root.after(1500, self.check_connection)
        root.after(30000, self._periodic_check)

    def _load_settings(self):
        settings = {}
        try:
            if CONFIG.exists():
                settings = json.loads(CONFIG.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
        self.url = tk.StringVar(value=settings.get('url', DEFAULT_URL))
        self.browser_mode = tk.StringVar(value=settings.get('browser_mode', 'Visible'))
        self.date_order = tk.StringVar(value=settings.get('date_order', 'MDY'))
        self.start_backend = tk.BooleanVar(value=settings.get('start_backend', True))
        self.pairing_key = tk.StringVar(value='')
        self.keychain_error = ''
        self._secret_value = ''
        try:
            self.pairing_key.set(read_pairing_key())
        except Exception as exc:
            self.keychain_error = str(exc)

    def _render(self):
        container = ttk.Frame(self.root, padding=16)
        container.pack(fill='both', expand=True)
        ttk.Label(container, text='RailOps Intelligence | Mac Control Centre', font=('Helvetica', 19, 'bold')).pack(anchor='w')
        ttk.Label(container, text='Start your local dashboard and optionally connect the authorised WhatsApp collector.').pack(anchor='w', pady=(3, 12))
        settings = ttk.LabelFrame(container, text='Startup settings', padding=12)
        settings.pack(fill='x')
        settings.columnconfigure(1, weight=1)
        ttk.Label(settings, text='Web app URL').grid(row=0, column=0, sticky='w', padx=(0, 16), pady=5)
        ttk.Entry(settings, textvariable=self.url).grid(row=0, column=1, columnspan=2, sticky='ew', pady=5)
        ttk.Label(settings, text='Collector pairing key (optional)').grid(row=1, column=0, sticky='w', padx=(0, 16), pady=5)
        ttk.Entry(settings, textvariable=self.pairing_key, show='•').grid(row=1, column=1, sticky='ew', pady=5)
        ttk.Button(settings, text='Forget pairing', command=self.clear_pairing).grid(row=1, column=2, sticky='w', padx=(8, 0))
        ttk.Label(settings, text='WhatsApp browser').grid(row=2, column=0, sticky='w', pady=5)
        modes = ttk.Frame(settings)
        modes.grid(row=2, column=1, columnspan=2, sticky='w')
        ttk.Radiobutton(modes, text='Visible (recommended)', variable=self.browser_mode, value='Visible').pack(side='left', padx=(0, 15))
        ttk.Radiobutton(modes, text='Headless (experimental)', variable=self.browser_mode, value='Headless').pack(side='left')
        ttk.Label(settings, text='WhatsApp date order').grid(row=3, column=0, sticky='w', pady=5)
        ttk.Combobox(settings, textvariable=self.date_order, values=('MDY', 'DMY'), width=8, state='readonly').grid(row=3, column=1, sticky='w', pady=5)
        ttk.Checkbutton(settings, text='Start local web server (127.0.0.1)', variable=self.start_backend).grid(row=4, column=1, sticky='w', pady=5)

        row = ttk.Frame(container)
        row.pack(fill='x', pady=(14, 7))
        for label, command in (
            ('Save settings', self.save_settings),
            ('Start application', self.start_application),
            ('Stop application', self.stop_application),
            ('Open dashboard', self.open_dashboard),
            ('Check connection', self.check_connection),
        ):
            ttk.Button(row, text=label, command=command).pack(side='left', padx=(0, 7))
        utilities = ttk.Frame(container)
        utilities.pack(fill='x', pady=(0, 12))
        ttk.Button(utilities, text='Use existing database…', command=self.choose_database).pack(side='left', padx=(0, 8))
        ttk.Button(utilities, text='Diagnose local imports', command=self.diagnose_imports).pack(side='left', padx=(0, 8))
        ttk.Button(utilities, text='Install / repair Chromium', command=self.install_collector_browser).pack(side='left', padx=(0,8))
        ttk.Button(utilities, text='Database setup', command=self.open_database_setup).pack(side='left')

        self.status = tk.StringVar(value='Not started')
        ttk.Label(container, textvariable=self.status, font=('Helvetica', 11, 'bold')).pack(anchor='w', pady=(2, 6))
        ttk.Label(container, text='WhatsApp collector only starts after you enter a pairing key. Admin Start/Stop inside WhatsApp Monitor remains authoritative.', wraplength=855).pack(anchor='w')
        ttk.Label(container, text='Server and collector output (pairing keys and messages are not shown):').pack(anchor='w', pady=(10, 2))
        self.log = scrolledtext.ScrolledText(container, state='disabled', height=17, wrap='word', font=('Menlo', 10))
        self.log.pack(fill='both', expand=True)
        ttk.Label(container, text='Existing data/web_pilot.db is never overwritten by this launcher. Back up your database and browser profile before installing updates.', wraplength=850).pack(anchor='w', pady=(8, 0))
        self._note(f'Application folder: {ROOT}')
        self._note(f'Database location: {DB_PATH}')
        self._secret_value = self.pairing_key.get().strip()
        if self.keychain_error:
            self._note('Keychain: ' + self.keychain_error)

    def _note(self, message):
        self.queue.put(('log', str(message)))

    def _status(self, message):
        self.queue.put(('status', str(message)))

    def _pump(self):
        try:
            while True:
                event, message = self.queue.get_nowait()
                if event == 'log':
                    self.log.configure(state='normal')
                    self.log.insert('end', message.rstrip() + '\n')
                    self.log.see('end')
                    if int(self.log.index('end-1c').split('.')[0]) > 1200:
                        self.log.delete('1.0', '200.0')
                    self.log.configure(state='disabled')
                elif event == 'status':
                    self.status.set(message)
                elif event == 'open':
                    webbrowser.open(message)
                elif event == 'close':
                    self.closing = True
                    self.root.destroy()
        except queue.Empty:
            pass
        if not self.closing:
            self.root.after(120, self._pump)

    def save_settings(self):
        try:
            url = validate_url(self.url.get())
            if self.start_backend.get() and not local_url(url):
                raise ValueError('Uncheck local web server when using a remote HTTPS service.')
            if self.browser_mode.get() not in ('Visible', 'Headless') or self.date_order.get() not in ('MDY', 'DMY'):
                raise ValueError('Invalid browser mode or date ordering.')
            token = self.pairing_key.get().strip()
            self._secret_value = token
            # A successful save NEVER writes the token to the local JSON file.
            if token:
                save_pairing_key(token)
            STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
            os.chmod(STORE, 0o700)
            cfg = {'url': url, 'browser_mode': self.browser_mode.get(),
                   'date_order': self.date_order.get(), 'start_backend': bool(self.start_backend.get())}
            temp = STORE / ('settings-' + uuid.uuid4().hex + '.tmp')
            try:
                temp.write_text(json.dumps(cfg, indent=2), encoding='utf-8')
                os.chmod(temp, 0o600)
                os.replace(temp, CONFIG)
            finally:
                temp.unlink(missing_ok=True)
            self._note('Settings saved. Pairing key (when provided) stays in macOS Keychain.')
            return True
        except Exception as exc:
            messagebox.showerror('Could not save settings', str(exc), parent=self.root)
            return False

    def clear_pairing(self):
        if not messagebox.askyesno('Forget collector pairing?', 'Remove this Mac\'s stored collector pairing key from Keychain?', parent=self.root):
            return
        try:
            delete_pairing_key()
            self.pairing_key.set('')
            self._secret_value = ''
            self._note('Collector pairing key removed from macOS Keychain.')
        except Exception as exc:
            messagebox.showerror('Could not remove pairing', str(exc), parent=self.root)

    def choose_database(self):
        if self.busy or (self.server and self.server.poll() is None):
            messagebox.showwarning('Stop the server', 'Stop the web server before importing the database.', parent=self.root)
            return
        if DB_PATH.exists():
            messagebox.showinfo('Database already exists',
                'data/web_pilot.db already exists and has NOT been changed. The launcher does not overwrite existing data.', parent=self.root)
            return
        path = filedialog.askopenfilename(title='Choose your existing RailOps Intelligence database',
                                          filetypes=[('SQLite databases', '*.db *.sqlite *.sqlite3'), ('All files', '*.*')], parent=self.root)
        if not path:
            return
        try:
            output = import_sqlite_database(path)
            self._note('Existing SQLite database imported safely: ' + str(output))
            messagebox.showinfo('Database imported', 'Existing data is available at data/web_pilot.db. The original file was not changed.', parent=self.root)
        except Exception as exc:
            messagebox.showerror('Database import failed', str(exc), parent=self.root)

    def _reader(self, proc, name):
        try:
            for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                if name == 'Collector' and '/api/bridge/heartbeat' in line and 'HTTP Request' in line:
                    continue
                # Known secret values are never emitted by this launcher. Child output is
                # application generated and not pasted through an unsafe shell.
                token = self._secret_value
                if token:
                    line = line.replace(token, '[REDACTED]')
                self._note(f'[{name}] {line}')
        except Exception as exc:
            self._note(f'[{name}] Log stream interrupted: {type(exc).__name__}')
        finally:
            self._note(f'[{name}] Exited with code {proc.poll()}')

    def _launch(self, args, env, name):
        proc = subprocess.Popen(args, cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding='utf-8', errors='replace', bufsize=1)
        threading.Thread(target=self._reader, args=(proc, name), daemon=True).start()
        self._note(f'[{name}] Started process {proc.pid}.')
        return proc

    def _new_env(self):
        env = os.environ.copy()
        env['PYTHONUNBUFFERED'] = '1'
        env['OI_DESKTOP_SAVED_DATABASE'] = '1'
        # Protection against accidentally selecting a different DB from the shell.
        if env.get('DATABASE_URL') or env.get('OI_DATA_DIR'):
            self._note('Notice: DATABASE_URL or OI_DATA_DIR is configured in your environment; that setting determines the active database.')
        return env

    def open_database_setup(self):
        if self.db_wizard and self.db_wizard.poll() is None:
            messagebox.showinfo('Database setup','The setup window is already open.',parent=self.root); return
        if self.stopping or self.busy or any(p and p.poll() is None for p in (self.server,self.collector)):
            messagebox.showwarning('Stop application','Stop the server and collector before configuring the database.',parent=self.root); return
        try:
            url=validate_url(self.url.get())
            if local_url(url) and tcp_listening(url):
                messagebox.showwarning('Server running','Stop the existing server before database setup.',parent=self.root); return
            self.db_wizard=subprocess.Popen([python_executable(),str(ROOT/'database_setup.py')],cwd=str(ROOT))
        except Exception:
            messagebox.showerror('Setup unavailable','Install the application dependencies, then reopen database setup.',parent=self.root)

    def start_application(self):
        if self.db_wizard and self.db_wizard.poll() is None:
            messagebox.showwarning("Database setup", "Close database setup before starting the application.", parent=self.root); return
        if self.busy or self.stopping:
            return
        if not self.save_settings():
            return
        url = validate_url(self.url.get())
        if not DB_PATH.exists() and self.start_backend.get() and not (os.environ.get('DATABASE_URL') or os.environ.get('OI_DATA_DIR')):
            answer = messagebox.askyesnocancel('No local database found',
                'No data/web_pilot.db exists.\n\nYES: Choose and import your existing database.\nNO: Create a new EMPTY database (you will need to create an admin).\nCANCEL: Stop startup.', parent=self.root)
            if answer is None:
                return
            if answer:
                self.choose_database()
                if not DB_PATH.exists():
                    return
            else:
                self._note('Starting with a new empty database at user request. No demo seeding will occur.')
        self.busy = True
        self._status('Starting local application…')
        launch_config = (bool(self.start_backend.get()), self.pairing_key.get().strip(),
                         self.browser_mode.get(), self.date_order.get())
        self.work_thread = threading.Thread(target=self._start_work, args=(url, launch_config), daemon=True)
        self.work_thread.start()

    def _start_work(self, url, launch_config):
        start_backend, token, browser_mode, date_order = launch_config
        try:
            env = self._new_env()
            python = python_executable()
            if self.server and self.server.poll() is not None:
                self.server = None
            if self.collector and self.collector.poll() is not None:
                self.collector = None
            started_server_here = False
            if start_backend and self.server is None:
                if tcp_listening(url):
                    try:
                        health = fetch_health(url)
                        descriptor = health.get('edition') or health.get('build') if isinstance(health, dict) else 'unknown service'
                    except Exception:
                        descriptor = 'an unrecognised process'
                    raise RuntimeError(f'Port {urllib.parse.urlsplit(url).port or 8011} is already occupied by {descriptor}. '
                                       'Stop the previous server first; the Mac launcher will not reuse a different process.')
                self.server = self._launch([python, '-m', 'uvicorn', 'backend.main:app',
                    '--host', '127.0.0.1', '--port', str(urllib.parse.urlsplit(url).port or 8011)], env, 'Web server')
                started_server_here = True
            health = None
            self._note("Waiting for database initialisation and backend health (up to 180 seconds).")
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                try:
                    health = fetch_health(url, timeout=2)
                    break
                except Exception:
                    if self.server and self.server.poll() is not None:
                        raise RuntimeError(f'The backend exited ({self.server.returncode}). Read the server messages above.')
                    time.sleep(0.8)
            if not isinstance(health, dict) or health.get('application') != 'RailOps Intelligence':
                raise RuntimeError('The backend did not become healthy within 180 seconds. Check database connectivity and server logs.')
            if start_backend and health.get('edition') != EDITION:
                raise RuntimeError(
                    f'Server version mismatch: this launcher expects {EDITION}, '
                    f'but /api/health returned {health.get("edition") or health.get("build")}. '
                    'Make sure the Mac launcher and backend come from the same package.')
            self._status('Dashboard online | ' + str(health.get('release_preview') or health.get('edition') or health.get('build')))
            self._note('Backend online. Opening dashboard in your default browser.')
            self.queue.put(('open', url))
            if token and not self.collector:
                self.stop_path = STORE / ('stop-collector-' + uuid.uuid4().hex + '.flag')
                env['OI_WEB_URL'] = url
                env['OI_BRIDGE_TOKEN'] = token  # Environment only, never command-line arguments or settings JSON.
                env['OI_COLLECTOR_STOP_FILE'] = str(self.stop_path)
                env['OI_SESSION_DIR'] = str(STORE / 'whatsapp_session')
                env['OI_BROWSER_HEADLESS'] = 'false' if browser_mode == 'Visible' else 'true'
                env['OI_WHATSAPP_DATE_ORDER'] = date_order
                self.collector = self._launch([python, '-m', 'collector.agent'], env, 'Collector')
                self._note('Collector started. In WhatsApp Monitor, an admin must still enable monitoring.')
            elif not token:
                self._note('No pairing key configured. Dashboard runs normally; collector is disabled until paired.')
        except Exception as exc:
            if locals().get('started_server_here') and self.server and self.server.poll() is None:
                self.server.terminate()
                try: self.server.wait(timeout=7)
                except subprocess.TimeoutExpired: self.server.kill()
                self.server = None
            self._status('Startup failed - see logs')
            self._note('Startup error: ' + str(exc))
            if self.server and self.server.poll() is not None:
                self.server = None
        finally:
            self.busy = False

    def open_dashboard(self):
        try:
            webbrowser.open(validate_url(self.url.get()))
        except Exception as exc:
            messagebox.showerror('Could not open browser', str(exc), parent=self.root)

    def check_connection(self):
        try:
            url = validate_url(self.url.get())
            token = self.pairing_key.get().strip()
        except ValueError as exc:
            self._note('Invalid URL: ' + str(exc))
            return
        def work():
            try:
                health = fetch_health(url, timeout=3)
                if health.get('application') != 'RailOps Intelligence':
                    raise ValueError('The server on this port is not RailOps Intelligence.')
                self._status('Connected | ' + str(health.get('release_preview') or health.get('edition') or health.get('build')))
                if token:
                    request = urllib.request.Request(url + '/api/bridge/commands', headers={'Authorization': 'Bearer ' + token})
                    with urllib.request.urlopen(request, timeout=6) as response:
                        data = json.load(response)
                    self._note(f'Connection: {len(data.get("groups", []))} groups; monitoring {"ON" if data.get("running") else "OFF"}.')
            except urllib.error.HTTPError as exc:
                self._status(f'Connection check HTTP {exc.code}. Verify pairing or the backend.')
            except Exception as exc:
                self._status('Web server unreachable')
                self._note(f'Connection check: {type(exc).__name__}: {exc}')
        threading.Thread(target=work, daemon=True).start()

    def _periodic_check(self):
        if not self.closing and not self.busy and not self.stopping:
            self.check_connection()
        if not self.closing:
            self.root.after(30000, self._periodic_check)

    def diagnose_imports(self):
        if self.work_thread and self.work_thread.is_alive():
            self._note('Wait for the current operation to finish.')
            return
        def work():
            try:
                self._note('Running read-only local import diagnostics…')
                proc = self._launch([python_executable(), '-m', 'backend.diagnose_ingestion'], self._new_env(), 'Diagnostics')
                proc.wait()
            except Exception as exc:
                self._note('Diagnostics failed: ' + str(exc))
        self.work_thread = threading.Thread(target=work, daemon=True)
        self.work_thread.start()

    def install_collector_browser(self):
        if self.work_thread and self.work_thread.is_alive():
            self._note('Another setup/diagnostic operation is active.')
            return
        if self.server or self.collector:
            messagebox.showwarning('Stop application first', 'Stop the web server and collector before installing Chromium.', parent=self.root)
            return
        def work():
            try:
                proc = self._launch([python_executable(), '-m', 'playwright', 'install', 'chromium'], self._new_env(), 'Setup')
                result = proc.wait()
                self._note('Chromium installation ' + ('completed.' if result == 0 else f'failed with exit code {result}.'))
            except Exception as exc:
                self._note('Chromium installation failed: ' + str(exc))
        self.work_thread = threading.Thread(target=work, daemon=True)
        self.work_thread.start()

    def stop_application(self, close_after=False):
        if self.stopping:
            return
        self.stopping = True
        self._status('Stopping server and collector…')
        def work():
            if self.collector and self.collector.poll() is None:
                if self.stop_path:
                    self.stop_path.write_text('stop', encoding='utf-8')
                try:
                    self.collector.wait(timeout=17)
                except subprocess.TimeoutExpired:
                    self.collector.terminate()
                    try:
                        self.collector.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.collector.kill()
            if self.server and self.server.poll() is None:
                self.server.terminate()
                try:
                    self.server.wait(timeout=7)
                except subprocess.TimeoutExpired:
                    self.server.kill()
            self.collector = None
            self.server = None
            if self.stop_path:
                self.stop_path.unlink(missing_ok=True)
                self.stop_path = None
            self.stopping = False
            self._status('Stopped')
            self._note('Stopped processes started by this launcher. Other processes were not touched.')
            if close_after:
                self.queue.put(('close', None))
        threading.Thread(target=work, daemon=True).start()

    def close_window(self):
        if self.db_wizard and self.db_wizard.poll() is None:
            messagebox.showwarning("Database setup", "Close database setup first.", parent=self.root); return
        if self.stopping:
            return
        if ((self.server and self.server.poll() is None) or
            (self.collector and self.collector.poll() is None)):
            if not messagebox.askyesno('Close RailOps Intelligence?',
                    'Closing the launcher stops the web server and collector it started. Continue?', parent=self.root):
                return
            self.stop_application(close_after=True)
        else:
            self.closing = True
            self.root.destroy()


def main():
    if sys.platform != 'darwin':
        raise SystemExit('This launcher is for macOS. On Windows, use Launch_Operational_Intelligence.cmd.')
    root = tk.Tk()
    MacLauncher(root)
    root.mainloop()


if __name__ == '__main__':
    main()
