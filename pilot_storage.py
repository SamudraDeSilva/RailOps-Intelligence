"""Local pilot maintenance. No network calls, database credentials or collector changes."""
import os, sqlite3, tempfile, uuid, time, json, shutil, hashlib
from contextlib import closing
from pathlib import Path
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
import logging

INTERVAL=6*3600
RETENTION=30*86400

def private_dir(path):
    path=Path(path);path.mkdir(parents=True,exist_ok=True,mode=0o700);return path

def logger(directory):
    log=logging.getLogger('railops.pilot');log.setLevel(logging.INFO);log.propagate=False
    target=str(private_dir(directory)/'pilot-events.log')
    if not any(getattr(h,'baseFilename',None)==target for h in log.handlers):
        h=RotatingFileHandler(target,maxBytes=1_000_000,backupCount=4,encoding='utf-8');h.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'));log.addHandler(h)
    return log

def readonly(path):
    path=Path(path).resolve(strict=True)
    return sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=15)

def verify(path):
    with closing(readonly(path)) as db:
        if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or db.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Database integrity or foreign-key check failed')
        tables={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'users','groups','attendance_reports','change_entries','monitor_connectors','report_artifacts','login_sessions'}<=tables:raise ValueError('Not a compatible RailOps database')
        if not db.execute("SELECT 1 FROM users WHERE role='admin' AND enabled=1 LIMIT 1").fetchone():raise ValueError('Snapshot has no enabled administrator')
    return True

def snapshot(source,directory,kind='manual'):
    if kind not in ('auto','manual','pre-restore','pre-upgrade'):raise ValueError('Invalid backup type')
    source=Path(source).resolve(strict=True);directory=private_dir(directory)
    name=f"railops-{kind}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid.uuid4().hex[:8]}.db"
    fd,tmp=tempfile.mkstemp(dir=directory,suffix='.partial');os.close(fd);tmp=Path(tmp)
    try:
        with closing(readonly(source)) as src, closing(sqlite3.connect(tmp,timeout=15)) as dst:src.backup(dst)
        verify(tmp);os.replace(tmp,directory/name);return directory/name
    finally:tmp.unlink(missing_ok=True)

def inventory(directory):
    return sorted((p for p in Path(directory).glob('railops-*.db') if p.is_file() and not p.is_symlink()),key=lambda p:p.stat().st_mtime,reverse=True)

def auto_backup(source,directory,now=None):
    now=time.time() if now is None else now;directory=private_dir(directory)
    # Single host scheduler; cross-process lock is automatically released on crash.
    with open(directory/'.scheduler.lock','a+b') as lock:
        lock.seek(0);lock.write(b'0');lock.flush();lock.seek(0)
        try:
            if os.name=='nt':
                import msvcrt;msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl;fcntl.flock(lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:return None
        previous=[p for p in inventory(directory) if p.name.startswith('railops-auto-')]
        if previous and now-previous[0].stat().st_mtime<INTERVAL:return None
        result=snapshot(source,directory,'auto')
        # Prune automatic snapshots only, and only after a new verified snapshot.
        for p in previous:
            if now-p.stat().st_mtime>RETENTION:p.unlink(missing_ok=True)
        return result

def restore(source,destination,backup_dir):
    """OFFLINE ONLY. Stage and verify source, then use SQLite's transactional backup API."""
    source=Path(source).resolve(strict=True);destination=Path(destination).resolve(strict=True)
    if source==destination:raise ValueError('Select a separate snapshot')
    verify(source);verify(destination)
    # Restrict restore to matching schema to prevent accidental cross-product/downgrade restores.
    def schema(path):
        with closing(readonly(path)) as db:
            return {t[0]:tuple((r[1],r[2],r[3],r[5]) for r in db.execute('PRAGMA table_info('+ '"'+t[0].replace('"','""')+'"'+')')) for t in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if schema(source)!=schema(destination):raise ValueError('Snapshot schema differs; use matching release or approved migration')
    safety=snapshot(destination,backup_dir,'pre-restore')
    with tempfile.TemporaryDirectory(dir=destination.parent,prefix='restore-stage-') as folder:
        stage=Path(folder)/'staged.db'
        with closing(readonly(source)) as src,closing(sqlite3.connect(stage)) as dst:src.backup(dst)
        with closing(sqlite3.connect(stage)) as db:
            db.execute('DELETE FROM login_sessions')
            db.execute("UPDATE monitor_connectors SET secret_hash=NULL,desired_running=0,status='unpaired',last_seen=NULL,qr_base64=NULL,qr_updated_at=NULL")
            db.execute('UPDATE report_artifacts SET invalidated_at=CURRENT_TIMESTAMP WHERE invalidated_at IS NULL')
            db.commit()
        verify(stage)
        with closing(readonly(stage)) as src,closing(sqlite3.connect(destination,timeout=15)) as dst:src.backup(dst)
        verify(destination)
    return safety

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
