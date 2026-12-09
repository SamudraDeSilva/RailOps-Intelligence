"""Allowlisted, server-enforced user-level capabilities. Admin always holds full access."""
import json
from fastapi import Depends, HTTPException
from .security import current_user

PERMISSION_LABELS = {
    'view_dashboard': 'View Overview, Workforce and Executive dashboards',
    'view_exceptions': 'View staffing exceptions and attendance',
    'edit_exceptions': 'Enter before/after-15:00 staffing changes',
    'confirm_attendance': 'Choose the final attendance report',
    'enter_attendance': 'Manually enter attendance reports',
    'import_attendance': 'Import attendance CSV files',
    'view_safety': 'View safety incidents and alerts',
    'manage_alerts': 'Create and resolve operational alerts',
    'view_reports': 'View generated report library',
    'generate_reports': 'Generate executive reports',
    'download_reports': 'Download saved reports',
    'view_monitor': 'View WhatsApp monitoring health and imports',
    'control_monitor': 'Start or stop WhatsApp monitoring',
    'view_settings': 'View settings and staffing plans',
    'manage_groups': 'Add, edit, archive or remove groups',
    'manage_plans': 'Create or update staffing plans',
    'view_audit': 'View and export the audit history',
    'view_roster': 'View shifts and crew assignments',
    'view_handovers': 'View shift handovers addressed to you or created by you',
    'manage_handovers': 'Create, submit and manage digital shift handovers',
    'approve_shift_replacements': 'Approve or decline proposed shift replacements',
    'manage_roster': 'Create/cancel crew shifts and assign workers; administrators may edit shifts',
    'view_workers': 'View the site worker directory',
    'manage_workers': 'Create and update worker records',
    'mark_shift_attendance': 'Confirm individual shift attendance',
    'view_ppe': 'View PPE stock, requests and issue history',
    'manage_ppe_catalog': 'Maintain PPE item catalogue and stores',
    'receive_ppe': 'Record PPE deliveries and inspected returns',
    'request_ppe': 'Submit PPE requests',
    'approve_ppe': 'Approve, reject and cancel PPE requests',
    'issue_ppe': 'Issue approved PPE requests to recipients',
    'inspect_ppe': 'Release inspected PPE from quarantine',
    'view_employee_hub_basic': 'View basic employee directory, work details and status',
    'view_employee_hub': 'View confidential HR fields including personal contact and home address',
    'manage_employee_hub': 'Create and edit employee profiles and HR details',
    'manage_employee_documents': 'Upload employee photos and confidential documents',
    'download_employee_documents': 'View and download confidential employee documents',
    'archive_employee_documents': 'Archive confidential employee documents', 
    'view_tasks': 'View assigned tasks and own task activity',
    'create_tasks': 'Create tasks and assign them to active system users',
    'manage_tasks': 'Manage any operational task and its assignment',
    'request_leave': 'Request personal leave when linked to an employee account',
    'view_hr_lifecycle': 'View HR leave and lifecycle cases',
    'manage_hr_lifecycle': 'Manage HR lifecycle cases and employee account links',
    'approve_leave': 'Approve or reject employee leave requests',
    'use_ai_assistant': 'Use read-only AI assistant with authorised operational data',
    'view_certifications': 'View worker certifications and expiry dates',
    'manage_certifications': 'Create and update worker certificates, upload evidence',
    'download_certifications': 'View or download protected certificate evidence',

}
ALL_PERMISSIONS = frozenset(PERMISSION_LABELS)
# Platform-wide account administration remains role=admin only. HR actions use
# explicit permissions so an HR specialist need not be a system administrator.
ADMIN_ONLY_CAPABILITIES = frozenset()
HR_RESTRICTED = frozenset({'view_hr_lifecycle','manage_hr_lifecycle','approve_leave'})
EMPLOYEE_HUB_CAPABILITIES = frozenset({
    'view_employee_hub_basic','view_employee_hub','manage_employee_hub',
    'manage_employee_documents','download_employee_documents','archive_employee_documents'})
ROLE_DEFAULTS = {
    'admin': ALL_PERMISSIONS,
    # Managers run day-to-day operations, not account security, private HR files or collector pairing.
    'manager': ALL_PERMISSIONS - EMPLOYEE_HUB_CAPABILITIES - HR_RESTRICTED - {'control_monitor'},
    'operator': ALL_PERMISSIONS - {'manage_handovers'} - HR_RESTRICTED - {'manage_tasks','approve_shift_replacements'} - {'manage_groups','manage_plans','view_audit','control_monitor','manage_workers','manage_ppe_catalog','approve_ppe','inspect_ppe','view_certifications','manage_certifications','download_certifications','view_employee_hub_basic','view_employee_hub','manage_employee_hub','manage_employee_documents','download_employee_documents','archive_employee_documents'},
    'viewer': frozenset({'view_tasks','request_leave','view_dashboard','view_exceptions','view_safety','view_reports',
                          'generate_reports','download_reports','view_monitor','view_settings','view_roster','view_ppe'}),
}

def effective_permissions(user):
    if user.role == 'admin':
        return ALL_PERMISSIONS
    if user.permissions_json is None:
        return ROLE_DEFAULTS[user.role]
    try:
        custom=json.loads(user.permissions_json)
        return (frozenset(custom) & ALL_PERMISSIONS) if isinstance(custom,list) else frozenset()
    except (ValueError, TypeError):
        return frozenset()  # fail closed

def require_any_permission(*names):
    if not names or any(n not in ALL_PERMISSIONS for n in names):raise RuntimeError('Unknown capability')
    def guard(user=Depends(current_user)):
        if not effective_permissions(user).intersection(names):
            raise HTTPException(403,'This account is not authorised for this action')
        return user
    return guard

DEPENDENCIES = {
    'view_safety': 'view_dashboard',
    'manage_alerts': 'view_safety',
    'edit_exceptions': 'view_exceptions',
    'confirm_attendance': 'view_exceptions',
    'generate_reports': 'view_reports',
    'download_reports': 'view_reports',
    'control_monitor': 'view_monitor',
    'manage_groups': 'view_settings',
    'manage_plans': 'view_settings',
    'enter_attendance': 'view_settings',
    'import_attendance': 'view_settings',
    'view_audit': 'view_settings',
    'manage_roster': 'view_roster',
    'view_handovers': 'view_roster',
    'manage_handovers': 'view_handovers',
    'manage_workers': 'view_workers',
    'mark_shift_attendance': 'view_roster',
    'manage_ppe_catalog': 'view_ppe',
    'receive_ppe': 'view_ppe',
    'request_ppe': 'view_ppe',
    'approve_ppe': 'view_ppe',
    'issue_ppe': 'view_ppe',
    'inspect_ppe': 'view_ppe',
    'manage_certifications': 'view_certifications',
    'view_employee_hub': 'view_employee_hub_basic',
    'manage_employee_hub': 'view_employee_hub',
    'manage_employee_documents': 'view_employee_hub',
    'download_employee_documents': 'view_employee_hub',
    'archive_employee_documents': 'manage_employee_documents',
    'view_hr_lifecycle': 'view_employee_hub_basic',
    'approve_shift_replacements': 'manage_roster',
    'manage_hr_lifecycle': 'view_hr_lifecycle',
    'approve_leave': 'view_hr_lifecycle',
    'create_tasks': 'view_tasks',
    'manage_tasks': 'view_tasks',
    'download_certifications': 'view_certifications',
}

def validate_permissions(values):
    if not isinstance(values,list) or len(values)!=len(set(values)) or any(not isinstance(x,str) or x not in ALL_PERMISSIONS for x in values):
        raise HTTPException(422,'Invalid or duplicate permission selected')
    for action,required in DEPENDENCIES.items():
        if action in values and required not in values:
            raise HTTPException(422, f'{action} requires {required}. Tick both permissions.')
    return sorted(values)

def require_permission(name):
    if name not in ALL_PERMISSIONS:raise RuntimeError('Unknown application permission')
    def guard(user=Depends(current_user)):
        if name not in effective_permissions(user):
            raise HTTPException(403, 'This account is not authorised for this action')
        return user
    return guard
