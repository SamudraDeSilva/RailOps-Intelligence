"""Local desktop setup service. Do not expose this through HTTP endpoints."""
from __future__ import annotations
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime
from pathlib import Path
from dotenv import dotenv_values, set_key
from sqlalchemy import create_engine, inspect, text, select, func
from .cloud_migration import (Base, MigrationError, read_source, copy_records,
                              target_url, persist_config, canonical)
from .cloud_config import ROOT


def local_path(root=ROOT):
    values=dotenv_values(root/'.env',interpolate=False)
    directory=Path(os.environ.get('OI_DATA_DIR') or values.get('OI_DATA_DIR') or root/'data').expanduser()
    return (root/directory/'web_pilot.db').resolve()


def connect_engine(value):
    url=target_url(value)
    return create_engine(url, pool_pre_ping=True, hide_parameters=True,
                         connect_args={'connect_timeout':15})


def test_connection(value):
    engine=connect_engine(value)
    try:
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
            return engine.url.host, engine.url.database
    finally: engine.dispose()


def snapshot(source, root=ROOT):
    source=Path(source).resolve(strict=True)
    folder=root/'data'/'migration_backups'
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    fd,name=tempfile.mkstemp(prefix='sqlite-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-',suffix='.db',dir=folder)
    os.close(fd); path=Path(name)
    try:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)) as src, closing(sqlite3.connect(path)) as dst:
            src.backup(dst)
        path.chmod(0o600)
        read_source(path)
        return path
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def migrate(value, source, allow_seed, apply=False, progress=None, engine_factory=connect_engine):
    rows,skipped=read_source(source)
    engine=engine_factory(value)
    try:
        with engine.connect() as conn:
            tx=conn.begin()
            try:
                if conn.dialect.name=='postgresql':
                    conn.execute(text("SET LOCAL lock_timeout = '10s'"))
                    conn.execute(text("SET LOCAL statement_timeout = '120s'"))
                if not inspect(conn).get_table_names(): Base.metadata.create_all(conn)
                counts=copy_records(conn,rows,allow_seed,progress)
                if apply: tx.commit()
                else: tx.rollback()
            except BaseException:
                if tx.is_active: tx.rollback()
                raise
        return counts,skipped
    finally: engine.dispose()


def unchanged(source, backup):
    a,_=read_source(source); b,_=read_source(backup)
    return all(canonical(a[t.name],t)==canonical(b[t.name],t) for t in Base.metadata.sorted_tables)


def validate_existing(value, engine_factory=connect_engine):
    """Read-only check before deliberately connecting an already migrated database."""
    eng=engine_factory(value)
    try:
        with eng.connect() as conn:
            inspector=inspect(conn)
            if set(inspector.get_table_names())!=set(Base.metadata.tables):
                raise MigrationError('Existing cloud database schema does not match this release.')
            for t in Base.metadata.sorted_tables:
                if {c['name'] for c in inspector.get_columns(t.name)}!=set(t.c.keys()):
                    raise MigrationError(f'Cloud schema mismatch in {t.name}.')
            users=Base.metadata.tables['users']
            count=conn.scalar(select(func.count()).select_from(users).where(users.c.enabled==True))
            if not count: raise MigrationError('Cloud database has no enabled users. Migrate your local records first.')
            return count
    finally: eng.dispose()


def use_local(root=ROOT):
    if not local_path(root).is_file(): raise MigrationError('Local database missing. Restore your local data before switching.')
    read_source(local_path(root))
    path=root/'.env'; fd,name=tempfile.mkstemp(prefix='.env-local-',dir=root); os.close(fd); tmp=Path(name)
    try:
        if path.exists(): tmp.write_bytes(path.read_bytes())
        set_key(str(tmp),'OI_DATABASE_MODE','sqlite',quote_mode='always')
        tmp.chmod(0o600); os.replace(tmp,path)
    finally: tmp.unlink(missing_ok=True)


def save_cloud(value, root=ROOT):
    target_url(value)
    persist_config(value,root/'.env')
