"""Web-pilot schema. Explicit service dates avoid midnight assignment errors."""
from datetime import datetime, date, timezone
from sqlalchemy import String, Integer, Boolean, Date, DateTime, ForeignKey, Text, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class User(Base):
    __tablename__ = 'users'
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    recovery_hash: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(12), default='operator')
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    permissions_json: Mapped[str | None] = mapped_column(Text, nullable=True)  # Null = role defaults
    language: Mapped[str] = mapped_column(String(8), default='en', server_default='en', nullable=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)

class LoginSession(Base):
    __tablename__ = 'login_sessions'
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    csrf_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

class Group(Base):
    __tablename__ = 'groups'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Separate the operational label from WhatsApp's exact displayed chat title.
    # Null means the group label is also its WhatsApp title.
    whatsapp_title: Mapped[str | None] = mapped_column(String(160), nullable=True)

class StaffingPlan(Base):
    __tablename__ = 'staffing_plans'
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey('groups.id'), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    t002_t003: Mapped[int] = mapped_column(Integer, default=0)
    pwt: Mapped[int] = mapped_column(Integer, default=0)
    spl: Mapped[int] = mapped_column(Integer, default=0)
    pl: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint('group_id', 'effective_from', name='uq_plan_group_day'),)

class Attendance(Base):
    __tablename__ = 'attendance_reports'
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey('groups.id'), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    event_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    sender: Mapped[str] = mapped_column(String(120), default='Supervisor')
    message: Mapped[str] = mapped_column(Text, default='')
    t002_t003: Mapped[int | None] = mapped_column(Integer)
    pwt: Mapped[int | None] = mapped_column(Integer)
    spl: Mapped[int | None] = mapped_column(Integer)
    pl: Mapped[int | None] = mapped_column(Integer)
    near_miss: Mapped[int | None] = mapped_column(Integer)
    late: Mapped[int | None] = mapped_column(Integer)
    no_shows: Mapped[int | None] = mapped_column(Integer)
    origin: Mapped[str] = mapped_column(String(32), default='manual')
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class DeletedAttendanceFingerprint(Base):
    """Remember deliberately removed collector reports without retaining message content."""
    __tablename__ = 'deleted_attendance_fingerprints'
    fingerprint: Mapped[str] = mapped_column(String(64), primary_key=True)
    group_id: Mapped[int] = mapped_column(Integer, nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    deleted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    deleted_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))

class ChangeEntry(Base):
    __tablename__ = 'change_entries'
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey('groups.id'), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    before_count: Mapped[int | None] = mapped_column(Integer)
    after_count: Mapped[int | None] = mapped_column(Integer)
    final_report_id: Mapped[int | None] = mapped_column(ForeignKey('attendance_reports.id'))
    reviewed_through_report_id: Mapped[int | None] = mapped_column(Integer)
    final_shortage_report_id: Mapped[int | None] = mapped_column(Integer)
    reviewed_shortage_through_id: Mapped[int | None] = mapped_column(Integer)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    __table_args__ = (UniqueConstraint('group_id','service_date',name='uq_entry_group_day'),)

class Alert(Base):
    __tablename__ = 'alerts'
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey('groups.id'))
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    detail: Mapped[str] = mapped_column(Text, default='')
    severity: Mapped[str] = mapped_column(String(16), default='medium')
    status: Mapped[str] = mapped_column(String(16), default='Open')
    owner: Mapped[str] = mapped_column(String(120), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class Audit(Base):
    __tablename__ = 'audit_events'
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    object_type: Mapped[str] = mapped_column(String(40), default='')
    object_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[str] = mapped_column(Text, default='')
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    actor_name: Mapped[str | None] = mapped_column(String(80))
    actor_type: Mapped[str] = mapped_column(String(20), default='user')
    before_json: Mapped[str | None] = mapped_column(Text)
    after_json: Mapped[str | None] = mapped_column(Text)

class ReportArtifact(Base):
    __tablename__ = 'report_artifacts'
    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    format: Mapped[str] = mapped_column(String(8), nullable=False)
    start: Mapped[date] = mapped_column(Date, nullable=False)
    end: Mapped[date] = mapped_column(Date, nullable=False)
    group_id: Mapped[int | None] = mapped_column(ForeignKey('groups.id'))
    created_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    generated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    invalidated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class MonitorConnector(Base):
    """Single-organisation pilot connector. The raw pairing token is NEVER stored."""
    __tablename__ = 'monitor_connectors'
    id: Mapped[int] = mapped_column(primary_key=True)
    label: Mapped[str] = mapped_column(String(80), default='Local collector')
    secret_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    desired_running: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default='unpaired')
    last_seen: Mapped[datetime | None] = mapped_column(DateTime)
    connected_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_report_at: Mapped[datetime | None] = mapped_column(DateTime)
    reports_imported: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_seen: Mapped[int] = mapped_column(Integer, default=0)
    current_group: Mapped[str] = mapped_column(String(160), default='')
    note: Mapped[str] = mapped_column(String(280), default='')
    qr_base64: Mapped[str | None] = mapped_column(Text)
    qr_updated_at: Mapped[datetime | None] = mapped_column(DateTime)

class MonitorEvent(Base):
    __tablename__ = 'monitor_events'
    id: Mapped[int] = mapped_column(primary_key=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(String(280), default='')


# v0.5 development preview: additive crew rostering and PPE ledger.
class Worker(Base):
    __tablename__ = 'site_workers'
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    trade: Mapped[str] = mapped_column(String(100), default='')
    group_id: Mapped[int | None] = mapped_column(ForeignKey('groups.id'))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class CrewShift(Base):
    __tablename__ = 'crew_shifts'
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int] = mapped_column(ForeignKey('groups.id'), nullable=False)
    service_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)
    overnight: Mapped[bool] = mapped_column(Boolean, default=False)
    location: Mapped[str] = mapped_column(String(120), default='')
    supervisor: Mapped[str] = mapped_column(String(120), default='')
    planned_headcount: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(String(500), default='')
    status: Mapped[str] = mapped_column(String(16), default='planned')
    created_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class ShiftAssignment(Base):
    __tablename__ = 'shift_assignments'
    id: Mapped[int] = mapped_column(primary_key=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey('crew_shifts.id'), nullable=False)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), nullable=False)
    attendance_status: Mapped[str] = mapped_column(String(20), default='unconfirmed')
    verified_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (UniqueConstraint('shift_id','worker_id',name='uq_shift_worker'),)

class PPEItem(Base):
    __tablename__ = 'ppe_items'
    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(140), nullable=False)
    category: Mapped[str] = mapped_column(String(80), default='General PPE')
    size: Mapped[str] = mapped_column(String(40), default='')
    unit: Mapped[str] = mapped_column(String(20), default='each')
    reorder_level: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class PPEStore(Base):
    __tablename__ = 'ppe_stores'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    group_id: Mapped[int | None] = mapped_column(ForeignKey('groups.id'))
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class PPEBalance(Base):
    __tablename__ = 'ppe_balances'
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey('ppe_stores.id'), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey('ppe_items.id'), nullable=False)
    on_hand: Mapped[int] = mapped_column(Integer, default=0)
    reserved: Mapped[int] = mapped_column(Integer, default=0)
    quarantined: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (UniqueConstraint('store_id','item_id',name='uq_ppe_store_item'),)

class PPERequest(Base):
    __tablename__ = 'ppe_requests'
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey('ppe_stores.id'), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey('ppe_items.id'), nullable=False)
    group_id: Mapped[int | None] = mapped_column(ForeignKey('groups.id'))
    worker_id: Mapped[int | None] = mapped_column(ForeignKey('site_workers.id'))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    returned_quantity: Mapped[int] = mapped_column(Integer, default=0)
    needed_by: Mapped[date | None] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(300), default='')
    status: Mapped[str] = mapped_column(String(20), default='pending')
    requested_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    issued_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class PPEMovement(Base):
    __tablename__ = 'ppe_movements'
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey('ppe_stores.id'), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey('ppe_items.id'), nullable=False)
    request_id: Mapped[int | None] = mapped_column(ForeignKey('ppe_requests.id'))
    movement_type: Mapped[str] = mapped_column(String(24), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    quarantined_after: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str] = mapped_column(String(300), default='')
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# Additive v0.5.1 quarantine traceability - each return is inspected separately.
class PPEReturnBatch(Base):
    __tablename__ = 'ppe_return_batches'
    id: Mapped[int] = mapped_column(primary_key=True)
    return_movement_id: Mapped[int] = mapped_column(ForeignKey('ppe_movements.id'), nullable=False, unique=True)
    request_id: Mapped[int] = mapped_column(ForeignKey('ppe_requests.id'), nullable=False)
    store_id: Mapped[int] = mapped_column(ForeignKey('ppe_stores.id'), nullable=False)
    item_id: Mapped[int] = mapped_column(ForeignKey('ppe_items.id'), nullable=False)
    quantity_returned: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_released: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    returned_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# v0.5.3: worker certifications. No changes to existing attendance or PPE tables.
class WorkerCertification(Base):
    __tablename__ = 'worker_certifications'
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), nullable=False, index=True)
    certificate_type: Mapped[str] = mapped_column(String(120), nullable=False)
    certificate_number: Mapped[str] = mapped_column(String(120), default='')
    issuing_body: Mapped[str] = mapped_column(String(160), default='')
    issued_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(String(500), default='')
    verification_status: Mapped[str] = mapped_column(String(24), default='pending')
    verified_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    created_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class CertificationEvidence(Base):
    __tablename__ = 'certification_evidence'
    id: Mapped[int] = mapped_column(primary_key=True)
    certification_id: Mapped[int] = mapped_column(ForeignKey('worker_certifications.id'), nullable=False, index=True)
    stored_name: Mapped[str] = mapped_column(String(72), unique=True, nullable=False)
    original_name: Mapped[str] = mapped_column(String(200), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(40), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    uploaded_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))


# v0.5.4 - private employee record, one-to-one with the existing Worker Directory.
# No addresses or photos are included in /api/workers or shift roster responses.
class EmployeeProfile(Base):
    __tablename__ = 'employee_profiles'
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(254), default='')
    phone: Mapped[str] = mapped_column(String(40), default='')
    job_title: Mapped[str] = mapped_column(String(120), default='')
    employer: Mapped[str] = mapped_column(String(140), default='')
    employment_type: Mapped[str] = mapped_column(String(24), default='unspecified')
    start_date: Mapped[date | None] = mapped_column(Date)
    address_line1: Mapped[str] = mapped_column(String(160), default='')
    address_line2: Mapped[str] = mapped_column(String(160), default='')
    city: Mapped[str] = mapped_column(String(100), default='')
    county: Mapped[str] = mapped_column(String(100), default='')
    postcode: Mapped[str] = mapped_column(String(24), default='')
    country: Mapped[str] = mapped_column(String(80), default='United Kingdom')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class EmployeeDocument(Base):
    __tablename__ = 'employee_documents'
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), nullable=False)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # photo | document
    category: Mapped[str] = mapped_column(String(50), default='other')
    original_name: Mapped[str] = mapped_column(String(160), nullable=False)
    stored_name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime)


# v0.6.0: additive, single-organisation enterprise administration foundation.
# Multi-organisation data sharing is intentionally DISABLED until existing
# operational tables, stored files and all routes have verified tenant isolation.
class PlatformOrganisation(Base):
    __tablename__ = 'platform_organisations'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class AccessRole(Base):
    __tablename__ = 'platform_access_roles'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(90), unique=True, nullable=False)
    permissions_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class UserRoleAssignment(Base):
    __tablename__ = 'platform_user_role_assignments'
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), unique=True, nullable=False)
    role_id: Mapped[int] = mapped_column(ForeignKey('platform_access_roles.id'), nullable=False)

class AccountInvitation(Base):
    __tablename__ = 'platform_account_invitations'
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    username: Mapped[str] = mapped_column(String(80), nullable=False)
    role_id: Mapped[int | None] = mapped_column(ForeignKey('platform_access_roles.id'))
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)

class PlatformSubscriptionPlan(Base):
    __tablename__ = 'platform_subscription_plans'
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    label: Mapped[str] = mapped_column(String(80), nullable=False)
    max_employees: Mapped[int | None] = mapped_column(Integer)
    monthly_gbp_pence: Mapped[int | None] = mapped_column(Integer)

class PlatformSubscription(Base):
    __tablename__ = 'platform_subscriptions'
    id: Mapped[int] = mapped_column(primary_key=True)
    organisation_id: Mapped[int] = mapped_column(ForeignKey('platform_organisations.id'), unique=True, nullable=False)
    plan_code: Mapped[str] = mapped_column(ForeignKey('platform_subscription_plans.code'), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default='unconfigured')
    # No payment claims without an independently verified payment provider.
    payment_provider: Mapped[str] = mapped_column(String(32), default='none')
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class PlatformIntegrationRun(Base):
    __tablename__ = 'platform_integration_runs'
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False)
    fingerprint: Mapped[str | None] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    added: Mapped[int] = mapped_column(Integer, default=0)
    duplicates: Mapped[int] = mapped_column(Integer, default=0)
    invalid: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(String(300), default='')
    created_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class PlatformRelease(Base):
    __tablename__ = 'platform_releases'
    id: Mapped[int] = mapped_column(primary_key=True)
    version: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# v0.7.0: additive Task, HR lifecycle and notification tables. Single-organisation
# pilot only: do not activate shared multi-customer access with this schema.
class ActionTask(Base):
    __tablename__ = 'action_tasks'
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str] = mapped_column(Text, default='')
    priority: Mapped[str] = mapped_column(String(12), default='normal')
    status: Mapped[str] = mapped_column(String(16), default='open')
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey('users.id'), index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    group_id: Mapped[int | None] = mapped_column(ForeignKey('groups.id'))
    source_type: Mapped[str] = mapped_column(String(24), default='manual')
    source_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime)

class TaskComment(Base):
    __tablename__ = 'action_task_comments'
    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(ForeignKey('action_tasks.id'), nullable=False, index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class EmployeeAccountLink(Base):
    __tablename__ = 'employee_account_links'
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), unique=True, nullable=False)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), unique=True, nullable=False)
    linked_by: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    linked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class HRLeaveRequest(Base):
    __tablename__ = 'hr_leave_requests'
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), nullable=False, index=True)
    leave_type: Mapped[str] = mapped_column(String(16), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str] = mapped_column(String(500), default='')
    status: Mapped[str] = mapped_column(String(16), default='pending')
    submitted_by: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    decision_note: Mapped[str] = mapped_column(String(300), default='')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class HRLifecycleCase(Base):
    __tablename__ = 'hr_lifecycle_cases'
    id: Mapped[int] = mapped_column(primary_key=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    notes: Mapped[str] = mapped_column(Text, default='')
    status: Mapped[str] = mapped_column(String(16), default='open')
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    created_by: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

class UserNotification(Base):
    __tablename__ = 'user_notifications'
    id: Mapped[int] = mapped_column(primary_key=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    message: Mapped[str] = mapped_column(String(280), default='')
    area: Mapped[str] = mapped_column(String(20), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)


# v0.7.3: additive, audited human-approved replacement proposals.
class ShiftReplacementProposal(Base):
    __tablename__ = 'shift_replacement_proposals'
    id: Mapped[int] = mapped_column(primary_key=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey('crew_shifts.id'), nullable=False, index=True)
    worker_id: Mapped[int] = mapped_column(ForeignKey('site_workers.id'), nullable=False)
    assignment_id: Mapped[int | None] = mapped_column(Integer)  # snapshot ID, not FK: preserve history if shift assignment removed
    original_worker_id: Mapped[int | None] = mapped_column(ForeignKey('site_workers.id'))
    original_attendance_status: Mapped[str] = mapped_column(String(20), default='')
    replacement_assignment_id: Mapped[int | None] = mapped_column(Integer)  # snapshot; not FK
    required_certification: Mapped[str] = mapped_column(String(120), default='')
    required_trade: Mapped[str] = mapped_column(String(100), default='')
    reason: Mapped[str] = mapped_column(String(400), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default='pending')
    created_by: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey('users.id'))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_note: Mapped[str] = mapped_column(String(350), default='')


# v0.7.4 - append-only shift handovers. Never modifies the original shift/attendance.
class ShiftHandover(Base):
    __tablename__ = 'shift_handovers'
    id: Mapped[int] = mapped_column(primary_key=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey('crew_shifts.id'), index=True, nullable=False)
    incoming_shift_id: Mapped[int | None] = mapped_column(ForeignKey('crew_shifts.id'))
    from_user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    to_user_id: Mapped[int] = mapped_column(ForeignKey('users.id'), nullable=False)
    summary: Mapped[str] = mapped_column(Text, default='')
    notes: Mapped[str] = mapped_column(Text, default='')
    task_ids_json: Mapped[str] = mapped_column(Text, default='[]')
    status: Mapped[str] = mapped_column(String(16), default='draft')
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)

# Additive indexes for date-range and high-volume relationship queries.
PERFORMANCE_INDEXES = (
    Index('ix_oi_attendance_day_group',Attendance.service_date,Attendance.group_id),
    Index('ix_oi_change_day_group',ChangeEntry.service_date,ChangeEntry.group_id),
    Index('ix_oi_shift_day_group',CrewShift.service_date,CrewShift.group_id),
    Index('ix_oi_employee_document_worker_kind',EmployeeDocument.worker_id,EmployeeDocument.kind),
)
