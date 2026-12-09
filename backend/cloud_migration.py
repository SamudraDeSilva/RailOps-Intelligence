"""Guarded, one-time SQLite to PostgreSQL migration. No live sync.

Run from application root. The source is opened read-only. Login sessions
are deliberately excluded. Never logs connection URLs or row contents.
"""
from __future__ import annotations
import argparse
import os
import sqlite3
import sys
import tempfile
from datetime import date, datetime
from contextlib import closing
from pathlib import Path
from getpass import getpass
from sqlalchemy import Boolean, Date, DateTime, Integer, String, create_engine, inspect, select, func, text
from sqlalchemy.engine import make_url
from dotenv import set_key
from .cloud_config import ROOT, normalized_url, load_config
from .database import Base, DATA_DIR
from . import models  # register every table


class MigrationError(Exception):
    pass


SEEDS = {
    'platform_organisations': [{'id': 1, 'name': 'Local Organisation', 'slug': 'local'}],
    'platform_subscription_plans': [dict(code=c, label=l, max_employees=m, monthly_gbp_pence=p) for c,l,m,p in [
        ('starter','Starter',15,7900),('professional','Professional',49,17900),('business','Business',100,39900),
        ('business_plus','Business Plus',150,54900),('enterprise','Enterprise',None,None)]],
    'platform_subscriptions': [{'id':1,'organisation_id':1,'plan_code':'business','status':'unconfigured','payment_provider':'none'}],
    'platform_releases': [{'id':1,'version':'0.6.0-admin-foundation','description':'Additive administration, billing preview, integration log and diagnostics'}],
}


def convert(column, value):
    if value is None:
        if not column.nullable:
            raise ValueError('unexpected NULL')
        return None
    kind = column.type
    if isinstance(kind, Boolean):
        if value not in (0, 1):
            raise ValueError('invalid boolean')
        return bool(value)
    if isinstance(kind, DateTime):
        result = datetime.fromisoformat(value) if isinstance(value,str) else value
        if not isinstance(result, datetime) or result.tzinfo is not None:
            raise ValueError('expected timezone-naive UTC datetime')
        return result
    if isinstance(kind, Date):
        return date.fromisoformat(value) if isinstance(value,str) else value
    if isinstance(kind, Integer):
        if type(value) is not int or not -2147483648 <= value <= 2147483647:
            raise ValueError('invalid PostgreSQL integer')
        return value
    if isinstance(kind, String):
        if not isinstance(value,str) or '\x00' in value or (kind.length is not None and len(value)>kind.length):
            raise ValueError('invalid or overlength text')
    return value


def read_source(path):
    path=Path(path).expanduser().resolve(strict=True)
    rows={}
    skipped=0
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute('BEGIN')
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchone():
            raise MigrationError('Source failed SQLite integrity or foreign-key checks.')
        tables={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if tables != set(Base.metadata.tables):
            raise MigrationError('Source schema table mismatch. Start v0.7.9 in SQLite mode and back up before retrying. No tables were silently omitted.')
        for t in Base.metadata.sorted_tables:
            cols={r[1] for r in db.execute(f'PRAGMA table_info("{t.name}")')}
            missing=set(t.c.keys())-cols
            if cols-set(t.c.keys()) or (missing and not (t.name=='users' and missing=={'language'})):
                raise MigrationError(f'Source schema mismatch in {t.name}. Update local schema before migrating.')
            records=[]
            for row in db.execute(f'SELECT * FROM "{t.name}"'):
                if t.name=='login_sessions':
                    skipped+=1
                    continue
                item={}
                for c in t.c:
                    try: item[c.name]=convert(c,row[c.name] if c.name in cols else 'en')
                    except (ValueError, TypeError, OverflowError):
                        raise MigrationError(f'Invalid value in {t.name}.{c.name}; migration stopped without changing source.') from None
                records.append(item)
            rows[t.name]=records
        db.rollback()
    return rows,skipped


def initial_seed_only(existing):
    for name, records in existing.items():
        if not records:
            continue
        expected=SEEDS.get(name)
        if expected is None or len(records)!=len(expected): return False
        keys=set(expected[0])
        if sorted([repr(sorted((k,r[k]) for k in keys)) for r in records]) != sorted([repr(sorted(r.items())) for r in expected]):
            return False
    return True


def canonical(records, table):
    keys=[c.name for c in table.primary_key.columns]
    return sorted(records,key=lambda r:tuple(r[k] for k in keys))


def copy_records(conn, rows, allow_seed=False, progress=None):
    """Copy and verify inside caller's transaction. Caller decides commit."""
    tables=Base.metadata.sorted_tables
    inspector=inspect(conn)
    actual=set(inspector.get_table_names())
    if actual != set(Base.metadata.tables):
        raise MigrationError('Target must be a dedicated database with exactly the application tables (or completely empty before initialisation).')
    for t in tables:
        if {c['name'] for c in inspector.get_columns(t.name)} != set(t.c.keys()):
            raise MigrationError(f'Target schema mismatch in {t.name}.')
    if conn.dialect.name=='postgresql':
        names=', '.join(conn.dialect.identifier_preparer.quote(t.name) for t in tables)
        conn.execute(text('LOCK TABLE '+names+' IN ACCESS EXCLUSIVE MODE'))
    existing={}
    for t in tables:
        count=conn.scalar(select(func.count()).select_from(t))
        if count:
            if t.name not in SEEDS or count!=len(SEEDS[t.name]):
                raise MigrationError(f'Target contains existing data in {t.name}; refusing overwrite.')
            existing[t.name]=[dict(r) for r in conn.execute(select(t)).mappings()]
    if existing and (not allow_seed or not initial_seed_only(existing)):
        raise MigrationError('Target is populated. Only exact initial seed rows may be replaced with --replace-initial-seed.')
    if existing:
        for t in reversed(tables):
            if t.name in existing: conn.execute(t.delete())
    for t in tables:
        if progress: progress(f"Copying {t.name} ({len(rows[t.name])} records)")
        records=rows[t.name]
        for start in range(0,len(records),500):
            conn.execute(t.insert(),records[start:start+500])
    for t in tables:
        if progress: progress(f"Verifying {t.name}")
        actual=[dict(r) for r in conn.execute(select(t)).mappings()]
        if canonical(actual,t)!=canonical(rows[t.name],t):
            raise MigrationError(f'Content verification failed for {t.name}.')
    if conn.dialect.name=='postgresql':
        for t in tables:
            pk=list(t.primary_key.columns)
            if len(pk)!=1 or not isinstance(pk[0].type,Integer): continue
            col=pk[0]
            seq=conn.execute(text('SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE c.oid=pg_get_serial_sequence(:table_name,:column_name)::regclass'), {'table_name':t.name,'column_name':col.name}).first()
            if not seq:
                raise MigrationError(f'Expected auto-increment sequence missing for {t.name}.')
            q=conn.dialect.identifier_preparer.quote_identifier
            next_id=max((r[col.name] for r in rows[t.name]),default=0)+1
            conn.execute(text(f'ALTER SEQUENCE {q(seq[0])}.{q(seq[1])} RESTART WITH {max(1,next_id)}'))
    return {t.name:len(rows[t.name]) for t in tables}


def target_url(value):
    try: url=make_url(normalized_url(value))
    except Exception: raise MigrationError('Invalid PostgreSQL connection URL.') from None
    if url.drivername!='postgresql+psycopg' or not url.host or not url.database:
        raise MigrationError('A PostgreSQL database URL is required.')
    if url.host.endswith('.neon.tech'):
        if '-pooler' in url.host:
            raise MigrationError('Use the direct Neon connection (turn Connection pooling off in Neon Connect).')
        if url.query.get('sslmode') not in ('require','verify-ca','verify-full'):
            raise MigrationError('Neon connection must require TLS.')
    return url


def persist_config(value, path=ROOT/'.env'):
    """Atomic, private .env replacement; preserve unrelated keys."""
    path=Path(path)
    fd,name=tempfile.mkstemp(prefix='.env-cloud-',dir=path.parent)
    os.close(fd)
    tmp=Path(name)
    try:
        if path.exists(): tmp.write_bytes(path.read_bytes())
        set_key(str(tmp),'DATABASE_URL',value,quote_mode='always')
        set_key(str(tmp),'OI_DATABASE_MODE','postgresql',quote_mode='always')
        tmp.chmod(0o600)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=DATA_DIR/'web_pilot.db')
    parser.add_argument('--apply',action='store_true',help='Commit migration; default is a transactional dry run.')
    parser.add_argument('--replace-initial-seed',action='store_true',help='Allow replacing only exact untouched default seed rows.')
    parser.add_argument('--configure',action='store_true',help='After successful commit, save private .env to activate PostgreSQL on restart.')
    args=parser.parse_args()
    if args.configure and not args.apply: parser.error('--configure requires --apply')
    try:
        rows, skipped=read_source(args.source)
        value=os.getenv('DATABASE_URL','').strip() or getpass('Direct PostgreSQL connection URL: ')
        url=target_url(value)
        eng=create_engine(url,pool_pre_ping=True,hide_parameters=True,connect_args={'connect_timeout':15})
        try:
            with eng.connect() as conn:
                tx=conn.begin()
                try:
                    conn.execute(text("SET LOCAL lock_timeout = '10s'"))
                    conn.execute(text("SET LOCAL statement_timeout = '120s'"))
                    # No changes to unrelated schemas; create tables only in empty dedicated DB.
                    existing=inspect(conn).get_table_names()
                    if not existing: Base.metadata.create_all(conn)
                    counts=copy_records(conn,rows,args.replace_initial_seed)
                    if args.apply: tx.commit()
                    else: tx.rollback()
                except BaseException:
                    if tx.is_active: tx.rollback()
                    raise
        finally: eng.dispose()
        print('Verified per-table record counts:')
        for name,count in counts.items(): print(f'  {name}: {count}')
        print(f'Total migrated records: {sum(counts.values())}; login sessions intentionally excluded: {skipped}.')
        print('Migration committed.' if args.apply else 'Dry run passed; all target changes rolled back.')
        if args.configure:
            try: persist_config(value)
            except Exception:
                print('Migration committed, but .env could not be saved. Do not repeat migration; configure manually.',file=sys.stderr)
                return 2
            print('Private .env saved. Restart application from a fresh launcher.')
        return 0
    except MigrationError as exc:
        print('Migration stopped: '+str(exc),file=sys.stderr)
    except Exception as exc:
        # Driver error details can include credentials or sensitive record values.
        print(f'Migration stopped ({type(exc).__name__}). Check source path, target connection, schema and permissions. No row contents or credentials displayed.',file=sys.stderr)
    return 1


if __name__=='__main__':
    sys.exit(run())
