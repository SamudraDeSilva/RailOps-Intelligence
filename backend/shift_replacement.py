"""v0.7.3 - rules-based shift replacement requests and manager approval.

Single-organisation pilot. This is NOT an availability, fatigue or legal competence
certification system. Recommendations use saved shifts, approved leave and verified
recorded certificates only. No automatic allocation or external worker outreach.
"""
from datetime import date, datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .database import db_session
from .models import (Worker, CrewShift, ShiftAssignment, WorkerCertification,
                     HRLeaveRequest, EmployeeAccountLink, User, Audit,
                     ShiftReplacementProposal, utcnow)
from .permissions import effective_permissions, require_permission
from .construction import shift_range
from .workflows import emit

router=APIRouter(prefix='/api/shift-replacements',tags=['Smart Shift Replacement'])

class ProposalInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    shift_id:int
    worker_id:int
    assignment_id:int|None=None
    required_certification:str=Field(default='',max_length=120)
    required_trade:str=Field(default='',max_length=100)
    reason:str=Field(min_length=8,max_length=400)

class DecisionInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    decision:str=Field(pattern='^(approve|decline)$')
    note:str=Field(default='',max_length=350)


def _require_worker_visibility(user):
    if 'view_workers' not in effective_permissions(user):
        raise HTTPException(403,'Worker Directory access is also required')


def _shift(db,shift_id):
    shift=db.get(CrewShift,shift_id)
    if not shift:raise HTTPException(404,'Shift not found')
    if shift.status!='planned':raise HTTPException(409,'Only planned shifts accept replacements')
    return shift


def _target(db,shift,assignment_id):
    active_count=db.scalar(select(func.count(ShiftAssignment.id)).where(
        ShiftAssignment.shift_id==shift.id,
        ShiftAssignment.attendance_status.notin_(['absent','excused']))) or 0
    if shift.planned_headcount<1 or active_count>=shift.planned_headcount:
        raise HTTPException(409,'No unfilled active staffing position on this shift')
    if assignment_id is None:return None
    assignment=db.get(ShiftAssignment,assignment_id)
    if assignment is None or assignment.shift_id!=shift.id:
        raise HTTPException(404,'Assignment not found in selected shift')
    if assignment.attendance_status not in ('absent','excused'):
        raise HTTPException(409,'Only absent or excused assignments may be replaced')
    prior=db.scalars(select(ShiftReplacementProposal).where(
        ShiftReplacementProposal.assignment_id==assignment.id,
        ShiftReplacementProposal.status=='approved')).all()
    for p in prior:
        if p.replacement_assignment_id and db.get(ShiftAssignment,p.replacement_assignment_id):
            raise HTTPException(409,'This absence has already been covered by a replacement')
    return assignment

def _candidate(db,shift,worker_id,required_certification='',required_trade=''):
    worker=db.get(Worker,worker_id)
    if not worker or not worker.active:raise HTTPException(409,'Worker is not active')
    if required_trade.strip() and worker.trade.strip().casefold()!=required_trade.strip().casefold():
        raise HTTPException(409,'Worker trade does not match the required trade')
    if worker.group_id is not None and worker.group_id!=shift.group_id:
        raise HTTPException(409,'Worker is allocated to a different operational group')
    if db.scalar(select(ShiftAssignment.id).where(ShiftAssignment.shift_id==shift.id,ShiftAssignment.worker_id==worker.id)):
        raise HTTPException(409,'Worker is already assigned to this shift')
    start,end=shift_range(shift)
    # Date range and interval comparison include overnight shifts.
    previous=db.scalars(select(ShiftAssignment).join(CrewShift,ShiftAssignment.shift_id==CrewShift.id)
        .where(ShiftAssignment.worker_id==worker.id,CrewShift.status=='planned',
               CrewShift.service_date.between(shift.service_date-timedelta(days=1),shift.service_date+timedelta(days=1)))).all()
    for other in previous:
        left,right=shift_range(db.get(CrewShift,other.shift_id))
        if left<end and start<right:
            raise HTTPException(409,'Worker has an overlapping planned shift')
    leave=db.scalar(select(HRLeaveRequest.id).where(
        HRLeaveRequest.worker_id==worker.id,HRLeaveRequest.status=='approved',
        HRLeaveRequest.starts_on<=end.date(),HRLeaveRequest.ends_on>=start.date()).limit(1))
    if leave is not None:raise HTTPException(409,'Worker has approved leave during the shift')
    certs=db.scalars(select(WorkerCertification).where(WorkerCertification.worker_id==worker.id,
                               WorkerCertification.active.is_(True))).all()
    verified=[c for c in certs if c.verification_status=='verified' and
              (c.issued_on is None or c.issued_on<=start.date()) and
              (c.expires_on is None or c.expires_on>=end.date())]
    required=required_certification.strip().casefold()
    if required and not any(c.certificate_type.strip().casefold()==required for c in verified):
        raise HTTPException(409,'Worker lacks a verified, in-date record of the required certificate')
    return worker,len(verified)


def _row(db,proposal):
    worker=db.get(Worker,proposal.worker_id)
    original=db.get(Worker,proposal.original_worker_id) if proposal.original_worker_id else None
    reviewer=db.get(User,proposal.reviewed_by) if proposal.reviewed_by else None
    return dict(id=proposal.id,shift_id=proposal.shift_id,worker_id=proposal.worker_id,
        worker_name=worker.display_name if worker else 'Former worker',
        worker_ref=worker.worker_ref if worker else '',
        assignment_id=proposal.assignment_id,original_worker_name=original.display_name if original else None,
        original_attendance_status=proposal.original_attendance_status,replacement_assignment_id=proposal.replacement_assignment_id,
        required_certification=proposal.required_certification,required_trade=proposal.required_trade,reason=proposal.reason,
        status=proposal.status,created_at=proposal.created_at.isoformat(),
        reviewed_at=proposal.reviewed_at.isoformat() if proposal.reviewed_at else None,
        reviewed_by=reviewer.username if reviewer else None,review_note=proposal.review_note)

@router.get('/shifts')
def shifts(user=Depends(require_permission('manage_roster')),db:Session=Depends(db_session)):
    _require_worker_visibility(user)
    since=date.today()-timedelta(days=1)
    rows=db.scalars(select(CrewShift).where(CrewShift.status=='planned',
                CrewShift.service_date>=since,CrewShift.service_date<=date.today()+timedelta(days=60))
        .order_by(CrewShift.service_date,CrewShift.start_time).limit(200)).all()
    from .models import Group
    result=[]
    for s in rows:
        a=db.scalars(select(ShiftAssignment).where(ShiftAssignment.shift_id==s.id)).all()
        result.append(dict(id=s.id,service_date=s.service_date.isoformat(),
            group_name=db.get(Group,s.group_id).name,group_id=s.group_id,
            start_time=s.start_time,end_time=s.end_time,planned_headcount=s.planned_headcount,
            assigned=len([x for x in a if x.attendance_status not in ('absent','excused')]),
            total_assignment_records=len(a),
            open_slots=max(0,s.planned_headcount-len([x for x in a if x.attendance_status not in ('absent','excused')])),
            replaceable=[dict(assignment_id=x.id,worker_id=x.worker_id,
                worker_name=db.get(Worker,x.worker_id).display_name,status=x.attendance_status)
                for x in a if x.attendance_status in ('absent','excused')]))
    return result

@router.get('/candidates/{shift_id}')
def candidates(shift_id:int,required_certification:str='',required_trade:str='',user=Depends(require_permission('manage_roster')),
               db:Session=Depends(db_session)):
    _require_worker_visibility(user)
    shift=_shift(db,shift_id)
    if len(required_certification)>120 or len(required_trade)>100:raise HTTPException(422,'Filter is too long')
    result=[]
    for w in db.scalars(select(Worker).where(Worker.active.is_(True)).order_by(Worker.display_name)).all():
        try:_,verified=_candidate(db,shift,w.id,required_certification,required_trade)
        except HTTPException:continue
        result.append(dict(worker_id=w.id,worker_name=w.display_name,worker_ref=w.worker_ref,
            trade=w.trade,group_match=w.group_id==shift.group_id,
            verified_certifications=verified,required_certification_ok=bool(required_certification),
            availability_confirmed=False,rest_compliance_confirmed=False))
    result.sort(key=lambda x:(not x['group_match'],-x['verified_certifications'],x['worker_name'].casefold()))
    return result[:150]

@router.get('/proposals')
def proposals(shift_id:int|None=None,user=Depends(require_permission('manage_roster')),
              db:Session=Depends(db_session)):
    _require_worker_visibility(user)
    query=select(ShiftReplacementProposal)
    if shift_id is not None:query=query.where(ShiftReplacementProposal.shift_id==shift_id)
    return [_row(db,p) for p in db.scalars(query.order_by(ShiftReplacementProposal.id.desc()).limit(200)).all()]

@router.post('/proposals')
def propose(body:ProposalInput,user=Depends(require_permission('manage_roster')),
            db:Session=Depends(db_session)):
    _require_worker_visibility(user)
    shift=_shift(db,body.shift_id)
    target=_target(db,shift,body.assignment_id)
    _candidate(db,shift,body.worker_id,body.required_certification,body.required_trade)
    if db.scalar(select(ShiftReplacementProposal.id).where(
        ShiftReplacementProposal.shift_id==shift.id,
        ShiftReplacementProposal.worker_id==body.worker_id,
        ShiftReplacementProposal.status=='pending').limit(1)):
        raise HTTPException(409,'There is already an open proposal for this worker and shift')
    proposal=ShiftReplacementProposal(shift_id=shift.id,worker_id=body.worker_id,
        assignment_id=target.id if target else None,
        original_worker_id=target.worker_id if target else None,
        original_attendance_status=target.attendance_status if target else '',
        required_certification=body.required_certification.strip(),required_trade=body.required_trade.strip(),reason=body.reason.strip(),
        created_by=user.id)
    db.add(proposal);db.flush()
    db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='user',
        action='SHIFT_REPLACEMENT_PROPOSED',object_type='shift',object_id=shift.id,
        details=f'proposal={proposal.id} candidate worker_id={proposal.worker_id}'))
    for reviewer in db.scalars(select(User).where(User.enabled.is_(True))).all():
        if reviewer.id != user.id and 'approve_shift_replacements' in effective_permissions(reviewer):
            emit(db,reviewer.id,'replacement','Shift replacement awaiting approval',
                 'A new replacement proposal requires manager review.',proposal.id)
    db.commit()
    return _row(db,proposal)

@router.post('/proposals/{proposal_id}/decision')
def decide(proposal_id:int,body:DecisionInput,user=Depends(require_permission('approve_shift_replacements')),
           db:Session=Depends(db_session)):
    _require_worker_visibility(user)
    proposal=db.get(ShiftReplacementProposal,proposal_id)
    if not proposal:raise HTTPException(404,'Proposal not found')
    if proposal.status!='pending':raise HTTPException(409,'Proposal already reviewed')
    shift=_shift(db,proposal.shift_id)
    if body.decision=='approve':
        target=_target(db,shift,proposal.assignment_id)
        if target and target.worker_id !=proposal.original_worker_id:
            raise HTTPException(409,'Original assignment changed; create a new proposal')
        _candidate(db,shift,proposal.worker_id,proposal.required_certification,proposal.required_trade)
        # Keep the original absent/excused attendance row intact as evidence.
        # Add a new assignment rather than silently rewriting the source record.
        replacement=ShiftAssignment(shift_id=shift.id,worker_id=proposal.worker_id)
        db.add(replacement);db.flush()
        proposal.replacement_assignment_id=replacement.id
        proposal.status='approved'
    else:
        proposal.status='declined'
    proposal.reviewed_by=user.id;proposal.reviewed_at=utcnow();proposal.review_note=body.note.strip()
    db.add(Audit(user_id=user.id,actor_name=user.username,actor_type='user',
        action='SHIFT_REPLACEMENT_'+proposal.status.upper(),object_type='shift',object_id=shift.id,
        details=f'proposal={proposal.id} original={proposal.original_worker_id} replacement={proposal.worker_id}'))
    if proposal.created_by!=user.id:
        emit(db,proposal.created_by,'replacement','Shift replacement '+proposal.status,
             'Your shift replacement proposal has been reviewed.',None)
    if proposal.status=='approved':
        link=db.scalar(select(EmployeeAccountLink).where(EmployeeAccountLink.worker_id==proposal.worker_id))
        if link:emit(db,link.user_id,'replacement','New shift assignment',
                     'A manager has allocated you to a shift. Review the updated roster.',None)
    try:db.commit()
    except IntegrityError:
        db.rollback();raise HTTPException(409,'Shift assignment changed; refresh and try again')
    return _row(db,proposal)
