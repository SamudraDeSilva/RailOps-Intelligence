"""Shared database configuration. PostgreSQL for hosting, local SQLite for development."""
import os
from pathlib import Path
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .cloud_config import load_config, database_url

load_config()
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get('OI_DATA_DIR', str(ROOT / 'data')))
DATA_DIR.mkdir(parents=True, exist_ok=True)
URL = database_url(DATA_DIR)
IS_SQLITE = URL.startswith(('sqlite:', 'sqlite+pysqlite:'))
if os.environ.get('APP_ENV') == 'production' and IS_SQLITE:
    raise RuntimeError('Production requires DATABASE_URL pointing to persistent PostgreSQL storage.')
engine = create_engine(URL, pool_pre_ping=True, hide_parameters=True, connect_args={'check_same_thread': False, 'timeout': 15} if IS_SQLITE else {'connect_timeout': 15}, **({} if IS_SQLITE else {'pool_size':5,'max_overflow':5,'pool_timeout':30,'pool_recycle':300,'pool_use_lifo':True}))
from .query_metrics import request_query_metrics
@event.listens_for(engine,'before_cursor_execute')
def _count_request_sql(conn,cursor,statement,parameters,context,executemany):
    metrics=request_query_metrics.get()
    if metrics is not None: metrics['queries']+=1

if IS_SQLITE:
    @event.listens_for(engine, 'connect')
    def _sqlite_pragmas(conn, record):
        cur = conn.cursor()
        cur.execute('PRAGMA foreign_keys=ON')
        cur.execute('PRAGMA busy_timeout=15000')
        cur.close()

SessionLocal = sessionmaker(engine, expire_on_commit=False)
class Base(DeclarativeBase):
    pass

def db_session():
    with SessionLocal() as db:
        yield db

def init_db():
    from . import models  # noqa: F401
    Base.metadata.create_all(engine)
    # Additive, non-destructive migration for existing v0.4.x SQLite/PostgreSQL.
    # Do not drop/recreate groups, users, plans or attendance records.
    columns={c['name'] for c in inspect(engine).get_columns('groups')}
    if 'whatsapp_title' not in columns:
        with engine.begin() as conn:
            conn.execute(text('ALTER TABLE groups ADD COLUMN whatsapp_title VARCHAR(160)'))
    # Non-destructive additive v0.4.8 migration; never overwrite existing roles/data.
    with engine.begin() as conn:
        user_cols={c['name'] for c in inspect(conn).get_columns('users')}
        if 'permissions_json' not in user_cols:
            conn.execute(text('ALTER TABLE users ADD COLUMN permissions_json TEXT'))
        if 'language' not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN language VARCHAR(8) NOT NULL DEFAULT 'en'"))
        audit_cols={c['name'] for c in inspect(conn).get_columns('audit_events')}
        report_cols={c['name'] for c in inspect(conn).get_columns('report_artifacts')}
        if 'invalidated_at' not in report_cols:
            kind = 'TIMESTAMP WITHOUT TIME ZONE' if engine.dialect.name == 'postgresql' else 'DATETIME'
            conn.execute(text(f'ALTER TABLE report_artifacts ADD COLUMN invalidated_at {kind}'))
        for name,kind in [('actor_name','VARCHAR(80)'),('actor_type','VARCHAR(20)'),
                          ('before_json','TEXT'),('after_json','TEXT')]:
            if name not in audit_cols:
                conn.execute(text(f'ALTER TABLE audit_events ADD COLUMN {name} {kind}'))

    # v0.7.1: optional explicitly appointed leave reviewer. Existing leave
    # requests remain unassigned, with the existing shared approval queue.
    with engine.begin() as conn:
        leave_columns={c['name'] for c in inspect(conn).get_columns('hr_leave_requests')}
        if 'assigned_to' not in leave_columns:
            conn.execute(text('ALTER TABLE hr_leave_requests ADD COLUMN assigned_to INTEGER'))

    # v0.5.1: reconstruct per-return quarantine rows from older PPE movements.
    # Only on an empty tracking table, to avoid replaying new release transactions.
    from .models import PPEMovement, PPEReturnBatch
    from sqlalchemy import select
    with SessionLocal() as db:
        if db.scalar(select(PPEReturnBatch.id).limit(1)) is None:
            older=db.scalars(select(PPEMovement).order_by(PPEMovement.id)).all()
            queue={}
            for m in older:
                key=(m.store_id,m.item_id)
                if m.movement_type=='return_quarantine' and m.request_id is not None:
                    batch=PPEReturnBatch(return_movement_id=m.id,request_id=m.request_id,
                        store_id=m.store_id,item_id=m.item_id,quantity_returned=m.quantity,
                        quantity_released=0,returned_at=m.at)
                    db.add(batch)
                    queue.setdefault(key,[]).append(batch)
                elif m.movement_type=='inspection_release':
                    remaining=m.quantity
                    for batch in queue.get(key,[]):
                        take=min(remaining,batch.quantity_returned-batch.quantity_released)
                        batch.quantity_released+=take
                        remaining-=take
                        if not remaining:break
            db.commit()
    # Existing databases need explicit additive index creation.
    with engine.begin() as conn:
        for index in models.PERFORMANCE_INDEXES:
            index.create(conn,checkfirst=True)
    init_platform_foundation()


def init_platform_foundation():
    """Idempotent seed of ONE local organisation; never create customer tenants."""
    from .models import (PlatformOrganisation, PlatformSubscriptionPlan,
                         PlatformSubscription, PlatformRelease)
    from sqlalchemy import select
    with SessionLocal() as db:
        if db.scalar(select(PlatformOrganisation.id).limit(1)) is None:
            db.add(PlatformOrganisation(id=1, name='RailOps Workspace', slug='railops-workspace'))
        # Prices are a proposal; existing rows are never silently overwritten.
        for code, label, max_count, pence in [
            ('starter','Starter',15,7900),('professional','Professional',49,17900),
            ('business','Business',100,39900),('business_plus','Business Plus',150,54900),
            ('enterprise','Enterprise',None,None)]:
            if db.get(PlatformSubscriptionPlan, code) is None:
                db.add(PlatformSubscriptionPlan(code=code,label=label,
                    max_employees=max_count,monthly_gbp_pence=pence))
        db.flush()
        if db.scalar(select(PlatformSubscription.id).limit(1)) is None:
            db.add(PlatformSubscription(organisation_id=1,plan_code='business',
                                       status='unconfigured',payment_provider='none'))
        if db.scalar(select(PlatformRelease.id).where(PlatformRelease.version=='1.0.0-rail-edition')) is None:
            db.add(PlatformRelease(version='1.0.0-rail-edition',
                   description='Rail operations administration, integration log and diagnostics'))
        if db.scalar(select(PlatformRelease.id).where(PlatformRelease.version=='1.0.1-rail-edition')) is None:
            db.add(PlatformRelease(version='1.0.1-rail-edition',
                   description='Coordinated launcher and authorised collector startup'))
        if db.scalar(select(PlatformRelease.id).where(PlatformRelease.version=='1.0.2-rail-edition')) is None:
            db.add(PlatformRelease(version='1.0.2-rail-edition',
                   description='Railway-themed login and responsive interface improvements'))
        if db.scalar(select(PlatformRelease.id).where(PlatformRelease.version=='1.0.3-rail-edition')) is None:
            db.add(PlatformRelease(version='1.0.3-rail-edition',
                   description='Executive reporting, rail theme and chart enhancements'))
        if db.scalar(select(PlatformRelease.id).where(PlatformRelease.version=='1.0.4-rail-edition')) is None:
            db.add(PlatformRelease(version='1.0.4-rail-edition',
                   description='Persistent dashboard filters and group-only collector rotation'))
        db.commit()
