"""Settings and contract approval workflow endpoints."""

import json
import re
import secrets
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.placeholder_data import is_placeholder_contract_name
from app.core.roles import (
    ROLE_ADMIN,
    ROLE_APPROVER,
    ROLE_EDITOR,
    ROLE_VIEWER,
    normalize_contract_role,
    normalize_profile_role,
)
from app.core.security import hash_password, validate_password_strength
from app.middleware.auth import CurrentUser, get_current_user, require_role
from app.models.audit import AuditLog
from app.models.contract import Contract
from app.models.contract_access import ContractAccessAssignment
from app.models.user import User
from app.models.workflow import (
    ApprovalWorkflowTemplate,
    ContractApprovalComment,
    ContractApprovalStep,
    ContractApprovalWorkflow,
)
from app.services.audit import log_audit_event
from app.services.contract_access import (
    assert_contract_access_or_404,
    ensure_contract_access_table_async,
    get_visible_contract_ids_for_user,
    replace_contract_assignments,
)

router = APIRouter(tags=["workflow"])


class UserUpdateRequest(BaseModel):
    role: Optional[Literal["owner", "admin", "editor", "approver", "viewer", "member"]] = None
    is_active: Optional[bool] = None
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=255)


class UserCreateRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    full_name: str = Field(..., min_length=1, max_length=255)
    role: Literal["admin", "editor", "approver", "viewer"] = ROLE_VIEWER
    password: Optional[str] = Field(default=None, min_length=12, max_length=128)


class WorkflowStepInput(BaseModel):
    reviewer_id: str = Field(..., min_length=1, max_length=36)


class WorkflowSubmitRequest(BaseModel):
    steps: list[WorkflowStepInput] = Field(default_factory=list)
    final_approver_id: Optional[str] = Field(default=None, min_length=1, max_length=36)
    notes: Optional[str] = Field(default=None, max_length=4000)
    use_default_template: bool = True


class WorkflowTemplateUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    steps: list[WorkflowStepInput] = Field(..., min_length=1)
    final_approver_id: str = Field(..., min_length=1, max_length=36)
    notes: Optional[str] = Field(default=None, max_length=4000)


class StepDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    note: Optional[str] = Field(default=None, max_length=4000)


class WorkflowNoteRequest(BaseModel):
    note: str = Field(..., min_length=1, max_length=4000)


class ContractAccessAssignmentInput(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=36)
    contract_role: Literal["admin", "editor", "approver", "viewer"] = ROLE_VIEWER


class ContractAccessUpdateRequest(BaseModel):
    user_ids: list[str] = Field(default_factory=list)
    assignments: list[ContractAccessAssignmentInput] = Field(default_factory=list)


def _serialize_user(user: User) -> dict:
    normalized_role = normalize_profile_role(user.role)
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": normalized_role,
        "is_active": user.is_active,
        "last_login": user.last_login.isoformat() if user.last_login else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


def _display_contract_title(value: str | None) -> str:
    if value and not is_placeholder_contract_name(value):
        return value
    return "Untitled Contract"


async def _load_users_by_ids(db: AsyncSession, tenant_id: str, user_ids: set[str]) -> dict[str, User]:
    if not user_ids:
        return {}
    result = await db.execute(
        select(User).where(User.tenant_id == tenant_id, User.id.in_(list(user_ids)))
    )
    users = result.scalars().all()
    return {u.id: u for u in users}


def _normalize_reviewer_sequence(step_inputs: list[WorkflowStepInput]) -> list[str]:
    sequence = [step.reviewer_id.strip() for step in step_inputs if step.reviewer_id and step.reviewer_id.strip()]
    if not sequence:
        raise HTTPException(status_code=400, detail="Approval sequence must include at least one reviewer")
    if len(set(sequence)) != len(sequence):
        raise HTTPException(status_code=400, detail="Approval sequence cannot contain duplicate reviewers")
    return sequence


def _parse_template_sequence(raw: Optional[str]) -> list[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except Exception:
        return []
    if not isinstance(parsed, list):
        return []
    sequence: list[str] = []
    for item in parsed:
        value = str(item).strip()
        if value:
            sequence.append(value)
    return sequence


async def _get_workflow_template(
    db: AsyncSession,
    tenant_id: str,
) -> Optional[ApprovalWorkflowTemplate]:
    result = await db.execute(
        select(ApprovalWorkflowTemplate).where(
            ApprovalWorkflowTemplate.tenant_id == tenant_id
        )
    )
    return result.scalar_one_or_none()


async def _serialize_workflow_template(
    db: AsyncSession,
    template: ApprovalWorkflowTemplate,
) -> dict:
    sequence = _parse_template_sequence(template.reviewer_sequence_json)
    user_ids = set(sequence)
    if template.final_approver_id:
        user_ids.add(template.final_approver_id)
    if template.updated_by:
        user_ids.add(template.updated_by)
    user_map = await _load_users_by_ids(db, template.tenant_id, user_ids)

    return {
        "id": template.id,
        "tenant_id": template.tenant_id,
        "name": template.name,
        "steps": [
            {
                "step_order": idx + 1,
                "reviewer_id": reviewer_id,
                "reviewer_name": user_map.get(reviewer_id).full_name if reviewer_id in user_map else None,
                "reviewer_email": user_map.get(reviewer_id).email if reviewer_id in user_map else None,
            }
            for idx, reviewer_id in enumerate(sequence)
        ],
        "final_approver_id": template.final_approver_id,
        "final_approver_name": user_map.get(template.final_approver_id).full_name if template.final_approver_id in user_map else None,
        "final_approver_email": user_map.get(template.final_approver_id).email if template.final_approver_id in user_map else None,
        "notes": template.notes,
        "updated_by": template.updated_by,
        "updated_by_name": user_map.get(template.updated_by).full_name if template.updated_by in user_map else None,
        "created_at": template.created_at.isoformat() if template.created_at else None,
        "updated_at": template.updated_at.isoformat() if template.updated_at else None,
    }


async def _serialize_workflow(
    db: AsyncSession,
    workflow: ContractApprovalWorkflow,
) -> dict:
    step_result = await db.execute(
        select(ContractApprovalStep)
        .where(ContractApprovalStep.workflow_id == workflow.id)
        .order_by(ContractApprovalStep.step_order.asc())
    )
    steps = step_result.scalars().all()

    comment_result = await db.execute(
        select(ContractApprovalComment)
        .where(ContractApprovalComment.workflow_id == workflow.id)
        .order_by(ContractApprovalComment.created_at.asc())
    )
    comments = comment_result.scalars().all()

    user_ids: set[str] = set()
    if workflow.submitted_by:
        user_ids.add(workflow.submitted_by)
    if workflow.final_approver_id:
        user_ids.add(workflow.final_approver_id)
    for step in steps:
        if step.reviewer_id:
            user_ids.add(step.reviewer_id)
        if step.decided_by:
            user_ids.add(step.decided_by)
    for comment in comments:
        if comment.author_id:
            user_ids.add(comment.author_id)

    user_map = await _load_users_by_ids(db, workflow.tenant_id, user_ids)

    contract_result = await db.execute(
        select(Contract).where(
            Contract.id == workflow.contract_id,
            Contract.tenant_id == workflow.tenant_id,
        )
    )
    contract = contract_result.scalar_one_or_none()

    serialized_steps = []
    for step in steps:
        reviewer = user_map.get(step.reviewer_id) if step.reviewer_id else None
        decider = user_map.get(step.decided_by) if step.decided_by else None
        serialized_steps.append(
            {
                "id": step.id,
                "step_order": step.step_order,
                "step_type": step.step_type,
                "reviewer_id": step.reviewer_id,
                "reviewer_name": reviewer.full_name if reviewer else None,
                "reviewer_email": reviewer.email if reviewer else None,
                "status": step.status,
                "decision_note": step.decision_note,
                "decided_by": step.decided_by,
                "decided_by_name": decider.full_name if decider else None,
                "decided_at": step.decided_at.isoformat() if step.decided_at else None,
            }
        )

    serialized_comments = []
    for comment in comments:
        author = user_map.get(comment.author_id) if comment.author_id else None
        serialized_comments.append(
            {
                "id": comment.id,
                "author_id": comment.author_id,
                "author_name": author.full_name if author else None,
                "author_email": author.email if author else None,
                "note": comment.note,
                "created_at": comment.created_at.isoformat() if comment.created_at else None,
            }
        )

    return {
        "id": workflow.id,
        "tenant_id": workflow.tenant_id,
        "contract_id": workflow.contract_id,
        "contract_title": _display_contract_title(contract.title if contract else None),
        "status": workflow.status,
        "submitted_by": workflow.submitted_by,
        "submitted_by_name": user_map.get(workflow.submitted_by).full_name if workflow.submitted_by in user_map else None,
        "final_approver_id": workflow.final_approver_id,
        "final_approver_name": user_map.get(workflow.final_approver_id).full_name if workflow.final_approver_id in user_map else None,
        "current_step_order": workflow.current_step_order,
        "notes": workflow.notes,
        "created_at": workflow.created_at.isoformat() if workflow.created_at else None,
        "updated_at": workflow.updated_at.isoformat() if workflow.updated_at else None,
        "completed_at": workflow.completed_at.isoformat() if workflow.completed_at else None,
        "steps": serialized_steps,
        "comments": serialized_comments,
    }


@router.get("/settings/users")
async def list_users(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """List tenant users for access reviews and admin controls."""
    result = await db.execute(
        select(User)
        .where(User.tenant_id == current_user.tenant_id)
        .order_by(User.created_at.asc())
    )
    users = result.scalars().all()
    return [_serialize_user(u) for u in users]


@router.post("/settings/users")
async def create_user(
    payload: UserCreateRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Create a new tenant user with a default profile role."""
    email = payload.email.strip().lower()
    if not re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", email):
        raise HTTPException(status_code=400, detail="Invalid email format")

    role = normalize_profile_role(payload.role, default=ROLE_VIEWER)
    if role not in {ROLE_ADMIN, ROLE_EDITOR, ROLE_APPROVER, ROLE_VIEWER}:
        raise HTTPException(status_code=400, detail="Invalid role")
    if role == ROLE_ADMIN and normalize_profile_role(current_user.role) != "owner":
        raise HTTPException(status_code=403, detail="Only owners can create admin users")

    existing_result = await db.execute(
        select(User).where(
            User.tenant_id == current_user.tenant_id,
            User.email == email,
        )
    )
    existing = existing_result.scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="User with this email already exists in tenant")

    password = payload.password.strip() if payload.password else secrets.token_urlsafe(32)
    valid, message = validate_password_strength(password)
    if not valid:
        raise HTTPException(status_code=400, detail=message)

    user = User(
        tenant_id=current_user.tenant_id,
        email=email,
        password_hash=hash_password(password),
        full_name=payload.full_name.strip(),
        role=role,
        is_active=True,
    )
    db.add(user)
    await db.flush()

    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user_admin_created",
        resource_type="user",
        resource_id=user.id,
        details={
            "email": user.email,
            "role": user.role,
            "default_profile_role": user.role,
            "password_mode": "manual" if payload.password else "generated",
        },
        ip_address=req.client.host if req.client else None,
    )
    return _serialize_user(user)


@router.get("/settings/contracts/access")
async def list_contract_access_assignments(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """List contracts and their assigned users for visibility controls."""
    await ensure_contract_access_table_async(db)

    users_result = await db.execute(
        select(User)
        .where(User.tenant_id == current_user.tenant_id, User.is_active == True)
        .order_by(User.full_name.asc(), User.email.asc())
    )
    users = users_result.scalars().all()

    contracts_result = await db.execute(
        select(Contract)
        .where(Contract.tenant_id == current_user.tenant_id)
        .order_by(Contract.created_at.desc())
        .limit(1000)
    )
    contracts = contracts_result.scalars().all()

    assignment_result = await db.execute(
        select(ContractAccessAssignment).where(
            ContractAccessAssignment.tenant_id == current_user.tenant_id
        )
    )
    assignments = assignment_result.scalars().all()

    assignment_map: dict[str, list[dict]] = {}
    for assignment in assignments:
        assignment_map.setdefault(assignment.contract_id, []).append(
            {
                "user_id": assignment.user_id,
                "contract_role": normalize_contract_role(assignment.contract_role, default=ROLE_VIEWER),
            }
        )

    return {
        "users": [_serialize_user(u) for u in users],
        "contracts": [
            {
                "id": contract.id,
                "title": _display_contract_title(contract.title),
                "status": contract.status,
                "contract_type": contract.contract_type,
                "assigned_users": sorted(
                    assignment_map.get(contract.id, []),
                    key=lambda item: item["user_id"],
                ),
                "assigned_user_ids": sorted(
                    [item["user_id"] for item in assignment_map.get(contract.id, [])]
                ),
                "restricted": len(assignment_map.get(contract.id, [])) > 0,
            }
            for contract in contracts
        ],
    }


@router.put("/settings/contracts/{contract_id}/access")
async def update_contract_access_assignments(
    contract_id: str,
    payload: ContractAccessUpdateRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Replace user assignments for a contract's visibility."""
    await ensure_contract_access_table_async(db)

    contract_result = await db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    contract = contract_result.scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")

    requested_assignments = payload.assignments or []
    if requested_assignments:
        normalized_assignments = [
            {
                "user_id": item.user_id.strip(),
                "contract_role": normalize_contract_role(item.contract_role, default=ROLE_VIEWER),
            }
            for item in requested_assignments
            if item.user_id.strip()
        ]
    else:
        # Backward compatibility: user_ids without explicit contract role => viewer.
        normalized_assignments = [
            {"user_id": uid.strip(), "contract_role": ROLE_VIEWER}
            for uid in payload.user_ids
            if uid and uid.strip()
        ]

    deduped_assignments: dict[str, str] = {}
    for assignment in normalized_assignments:
        deduped_assignments[assignment["user_id"]] = assignment["contract_role"]
    requested_user_ids = sorted(deduped_assignments.keys())

    if requested_user_ids:
        users_result = await db.execute(
            select(User.id).where(
                User.tenant_id == current_user.tenant_id,
                User.id.in_(requested_user_ids),
                User.is_active == True,
            )
        )
        found_user_ids = {row[0] for row in users_result.all()}
        missing = sorted(set(requested_user_ids) - found_user_ids)
        if missing:
            raise HTTPException(status_code=400, detail="One or more assigned users are invalid or inactive")

    saved_assignments = await replace_contract_assignments(
        db=db,
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        assignments=[
            {"user_id": user_id, "contract_role": deduped_assignments[user_id]}
            for user_id in requested_user_ids
        ],
    )

    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="contract_access_updated",
        resource_type="contract",
        resource_id=contract_id,
        details={
            "assigned_users": saved_assignments,
            "assigned_user_ids": [item["user_id"] for item in saved_assignments],
            "restricted": len(saved_assignments) > 0,
            "contract_title": _display_contract_title(contract.title),
        },
        ip_address=req.client.host if req.client else None,
    )

    return {
        "contract_id": contract_id,
        "assigned_users": saved_assignments,
        "assigned_user_ids": [item["user_id"] for item in saved_assignments],
        "restricted": len(saved_assignments) > 0,
    }


@router.get("/workflow/reviewers")
async def list_workflow_reviewers(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """List active users that can be assigned as reviewers/approvers."""
    result = await db.execute(
        select(User)
        .where(User.tenant_id == current_user.tenant_id, User.is_active == True)
        .order_by(User.full_name.asc(), User.email.asc())
    )
    users = result.scalars().all()
    return [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "role": normalize_profile_role(u.role),
        }
        for u in users
    ]


@router.get("/workflow/template")
async def get_default_workflow_template(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get tenant-level default approval template, if configured."""
    template = await _get_workflow_template(db, current_user.tenant_id)
    if not template:
        return None
    return await _serialize_workflow_template(db, template)


@router.put("/workflow/template")
async def upsert_default_workflow_template(
    payload: WorkflowTemplateUpdateRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Create/update tenant-level default approval template."""
    sequence = _normalize_reviewer_sequence(payload.steps)
    all_reviewer_ids = set(sequence + [payload.final_approver_id])
    users_map = await _load_users_by_ids(db, current_user.tenant_id, all_reviewer_ids)
    if len(users_map) != len(all_reviewer_ids):
        raise HTTPException(status_code=400, detail="One or more approvers are invalid for this tenant")

    inactive_ids = [u.id for u in users_map.values() if not u.is_active]
    if inactive_ids:
        raise HTTPException(status_code=400, detail="All approvers in the template must be active users")

    if payload.final_approver_id in sequence:
        raise HTTPException(
            status_code=400,
            detail="Final approver must not duplicate a reviewer in sequence",
        )

    existing = await _get_workflow_template(db, current_user.tenant_id)
    now = datetime.now(timezone.utc)
    if existing:
        existing.name = (payload.name or existing.name or "Default approval template").strip()
        existing.reviewer_sequence_json = json.dumps(sequence, ensure_ascii=True)
        existing.final_approver_id = payload.final_approver_id
        existing.notes = payload.notes.strip() if payload.notes else None
        existing.updated_by = current_user.user_id
        existing.updated_at = now
        template = existing
    else:
        template = ApprovalWorkflowTemplate(
            tenant_id=current_user.tenant_id,
            name=(payload.name or "Default approval template").strip(),
            reviewer_sequence_json=json.dumps(sequence, ensure_ascii=True),
            final_approver_id=payload.final_approver_id,
            notes=payload.notes.strip() if payload.notes else None,
            updated_by=current_user.user_id,
            created_at=now,
            updated_at=now,
        )
        db.add(template)

    await db.flush()
    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="workflow_template_upserted",
        resource_type="approval_workflow_template",
        resource_id=template.id,
        details={
            "name": template.name,
            "reviewer_sequence": sequence,
            "final_approver_id": template.final_approver_id,
        },
        ip_address=req.client.host if req.client else None,
    )
    return await _serialize_workflow_template(db, template)


@router.patch("/settings/users/{user_id}")
async def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(require_role("owner", "admin")),
):
    """Update role/activation state for a tenant user."""
    result = await db.execute(
        select(User).where(
            User.id == user_id,
            User.tenant_id == current_user.tenant_id,
        )
    )
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    current_user_role = normalize_profile_role(current_user.role)
    target_user_role = normalize_profile_role(user.role)
    requested_role = normalize_profile_role(payload.role) if payload.role is not None else None

    if payload.is_active is False and user.id == current_user.user_id:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account")

    if requested_role == "owner" and current_user_role != "owner":
        raise HTTPException(status_code=403, detail="Only owners can assign owner role")
    if target_user_role == "owner" and current_user_role != "owner":
        raise HTTPException(status_code=403, detail="Only owners can modify owner accounts")
    if requested_role == ROLE_ADMIN and current_user_role not in {"owner"}:
        raise HTTPException(status_code=403, detail="Only owners can assign admin role")

    changes: dict[str, object] = {}
    if requested_role is not None:
        changes["role"] = {"from": normalize_profile_role(user.role), "to": requested_role}
        user.role = requested_role
    if payload.is_active is not None:
        changes["is_active"] = {"from": user.is_active, "to": payload.is_active}
        user.is_active = payload.is_active
    if payload.full_name is not None:
        changes["full_name"] = {"from": user.full_name, "to": payload.full_name}
        user.full_name = payload.full_name

    if not changes:
        raise HTTPException(status_code=400, detail="No changes requested")

    await db.flush()
    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="user_admin_updated",
        resource_type="user",
        resource_id=user.id,
        details={"changes": changes, "target_email": user.email},
        ip_address=req.client.host if req.client else None,
    )
    return _serialize_user(user)


@router.get("/workflow/contracts")
async def list_workflows(
    status: Optional[str] = None,
    contract_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """List workflows for the current tenant."""
    query = select(ContractApprovalWorkflow).where(
        ContractApprovalWorkflow.tenant_id == current_user.tenant_id
    )
    if status:
        query = query.where(ContractApprovalWorkflow.status == status)
    if contract_id:
        query = query.where(ContractApprovalWorkflow.contract_id == contract_id)

    query = query.order_by(ContractApprovalWorkflow.created_at.desc()).limit(200)
    result = await db.execute(query)
    workflows = result.scalars().all()
    candidate_contract_ids = [wf.contract_id for wf in workflows]
    visible_contract_ids = await get_visible_contract_ids_for_user(
        db=db,
        current_user=current_user,
        candidate_contract_ids=candidate_contract_ids,
    )
    if visible_contract_ids is not None:
        workflows = [wf for wf in workflows if wf.contract_id in visible_contract_ids]
    return [await _serialize_workflow(db, wf) for wf in workflows]


@router.post("/workflow/contracts/{contract_id}/submit")
async def submit_contract_for_approval(
    contract_id: str,
    payload: WorkflowSubmitRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Submit a contract into a sequential approval workflow."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    contract_result = await db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    contract = contract_result.scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found")

    active_result = await db.execute(
        select(ContractApprovalWorkflow).where(
            ContractApprovalWorkflow.contract_id == contract_id,
            ContractApprovalWorkflow.tenant_id == current_user.tenant_id,
            ContractApprovalWorkflow.status == "in_review",
        )
    )
    existing = active_result.scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=409, detail="Contract already has an active approval workflow")

    using_default_template = False
    selected_template: Optional[ApprovalWorkflowTemplate] = None
    sequence: list[str]
    final_approver_id: str
    workflow_notes = payload.notes.strip() if payload.notes else None

    has_custom_sequence = len(payload.steps) > 0
    has_custom_final = bool(payload.final_approver_id)

    if has_custom_sequence or has_custom_final:
        if not has_custom_sequence or not has_custom_final:
            raise HTTPException(
                status_code=400,
                detail="For custom routing, provide both steps and final_approver_id",
            )
        sequence = _normalize_reviewer_sequence(payload.steps)
        final_approver_id = str(payload.final_approver_id).strip()
    else:
        if not payload.use_default_template:
            raise HTTPException(
                status_code=400,
                detail="No routing provided. Configure a default template or submit custom steps.",
            )
        selected_template = await _get_workflow_template(db, current_user.tenant_id)
        if not selected_template:
            raise HTTPException(
                status_code=400,
                detail="No default approval template configured. Configure one, or submit custom routing.",
            )
        sequence = _parse_template_sequence(selected_template.reviewer_sequence_json)
        final_approver_id = (selected_template.final_approver_id or "").strip()
        if not sequence or not final_approver_id:
            raise HTTPException(
                status_code=400,
                detail="Default approval template is incomplete. Update template steps and final approver.",
            )
        using_default_template = True
        if workflow_notes is None:
            workflow_notes = selected_template.notes

    if final_approver_id in sequence:
        raise HTTPException(
            status_code=400,
            detail="Final approver must not duplicate a reviewer in sequence",
        )

    all_reviewer_ids = set(sequence + [final_approver_id])
    users_map = await _load_users_by_ids(db, current_user.tenant_id, all_reviewer_ids)
    if len(users_map) != len(all_reviewer_ids):
        raise HTTPException(status_code=400, detail="One or more approvers are invalid for this tenant")

    inactive_ids = [u.id for u in users_map.values() if not u.is_active]
    if inactive_ids:
        raise HTTPException(status_code=400, detail="All approvers must be active users")

    workflow = ContractApprovalWorkflow(
        tenant_id=current_user.tenant_id,
        contract_id=contract_id,
        submitted_by=current_user.user_id,
        final_approver_id=final_approver_id,
        status="in_review",
        current_step_order=1,
        notes=workflow_notes,
    )
    db.add(workflow)
    await db.flush()

    for idx, reviewer_id in enumerate(sequence, start=1):
        db.add(
            ContractApprovalStep(
                workflow_id=workflow.id,
                tenant_id=current_user.tenant_id,
                step_order=idx,
                step_type="review",
                reviewer_id=reviewer_id,
                status="pending",
            )
        )

    db.add(
        ContractApprovalStep(
            workflow_id=workflow.id,
            tenant_id=current_user.tenant_id,
            step_order=len(sequence) + 1,
            step_type="final_approval",
            reviewer_id=final_approver_id,
            status="pending",
        )
    )

    contract.status = "pending_approval"
    await db.flush()

    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="workflow_submitted",
        resource_type="approval_workflow",
        resource_id=workflow.id,
        details={
            "contract_id": contract_id,
            "sequence": sequence,
            "final_approver_id": final_approver_id,
            "routing_mode": "default_template" if using_default_template else "custom",
            "template_id": selected_template.id if selected_template else None,
        },
        ip_address=req.client.host if req.client else None,
    )
    return await _serialize_workflow(db, workflow)


@router.get("/workflow/{workflow_id}")
async def get_workflow(
    workflow_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    result = await db.execute(
        select(ContractApprovalWorkflow).where(
            ContractApprovalWorkflow.id == workflow_id,
            ContractApprovalWorkflow.tenant_id == current_user.tenant_id,
        )
    )
    workflow = result.scalar_one_or_none()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await assert_contract_access_or_404(db, current_user, workflow.contract_id)
    return await _serialize_workflow(db, workflow)


@router.post("/workflow/{workflow_id}/steps/{step_id}/decision")
async def decide_workflow_step(
    workflow_id: str,
    step_id: str,
    payload: StepDecisionRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    result = await db.execute(
        select(ContractApprovalWorkflow).where(
            ContractApprovalWorkflow.id == workflow_id,
            ContractApprovalWorkflow.tenant_id == current_user.tenant_id,
        )
    )
    workflow = result.scalar_one_or_none()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await assert_contract_access_or_404(db, current_user, workflow.contract_id)
    if workflow.status != "in_review":
        raise HTTPException(status_code=400, detail="Workflow is not active")

    step_result = await db.execute(
        select(ContractApprovalStep).where(
            ContractApprovalStep.id == step_id,
            ContractApprovalStep.workflow_id == workflow_id,
            ContractApprovalStep.tenant_id == current_user.tenant_id,
        )
    )
    step = step_result.scalar_one_or_none()
    if not step:
        raise HTTPException(status_code=404, detail="Workflow step not found")
    if step.status != "pending":
        raise HTTPException(status_code=400, detail="This step already has a decision")

    if step.reviewer_id != current_user.user_id and normalize_profile_role(current_user.role) not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only the assigned reviewer can decide this step")

    current_pending_result = await db.execute(
        select(ContractApprovalStep)
        .where(
            ContractApprovalStep.workflow_id == workflow_id,
            ContractApprovalStep.tenant_id == current_user.tenant_id,
            ContractApprovalStep.status == "pending",
        )
        .order_by(ContractApprovalStep.step_order.asc())
    )
    current_pending = current_pending_result.scalars().first()
    if not current_pending or current_pending.id != step.id:
        raise HTTPException(
            status_code=409,
            detail="Approval sequence violation: complete prior steps first",
        )

    now = datetime.now(timezone.utc)
    step.status = payload.decision
    step.decision_note = payload.note
    step.decided_by = current_user.user_id
    step.decided_at = now

    contract_result = await db.execute(
        select(Contract).where(
            Contract.id == workflow.contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    contract = contract_result.scalar_one_or_none()
    if not contract:
        raise HTTPException(status_code=404, detail="Contract not found for workflow")

    if payload.decision == "rejected":
        workflow.status = "rejected"
        workflow.completed_at = now
        contract.status = "draft"
    else:
        next_pending_result = await db.execute(
            select(ContractApprovalStep)
            .where(
                ContractApprovalStep.workflow_id == workflow_id,
                ContractApprovalStep.tenant_id == current_user.tenant_id,
                ContractApprovalStep.status == "pending",
            )
            .order_by(ContractApprovalStep.step_order.asc())
        )
        next_pending = next_pending_result.scalars().first()
        if next_pending:
            workflow.current_step_order = next_pending.step_order
        else:
            workflow.status = "approved"
            workflow.completed_at = now
            contract.status = "active"

    await db.flush()

    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action=f"workflow_step_{payload.decision}",
        resource_type="approval_workflow",
        resource_id=workflow.id,
        details={
            "step_id": step.id,
            "step_order": step.step_order,
            "step_type": step.step_type,
            "note": payload.note,
        },
        ip_address=req.client.host if req.client else None,
    )
    return await _serialize_workflow(db, workflow)


@router.post("/workflow/{workflow_id}/notes")
async def add_workflow_note(
    workflow_id: str,
    payload: WorkflowNoteRequest,
    req: Request,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    result = await db.execute(
        select(ContractApprovalWorkflow).where(
            ContractApprovalWorkflow.id == workflow_id,
            ContractApprovalWorkflow.tenant_id == current_user.tenant_id,
        )
    )
    workflow = result.scalar_one_or_none()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await assert_contract_access_or_404(db, current_user, workflow.contract_id)

    comment = ContractApprovalComment(
        workflow_id=workflow.id,
        tenant_id=current_user.tenant_id,
        author_id=current_user.user_id,
        note=payload.note.strip(),
    )
    db.add(comment)
    await db.flush()

    await log_audit_event(
        db=db,
        tenant_id=current_user.tenant_id,
        user_id=current_user.user_id,
        action="workflow_note_added",
        resource_type="approval_workflow",
        resource_id=workflow.id,
        details={"note": payload.note},
        ip_address=req.client.host if req.client else None,
    )
    return {
        "id": comment.id,
        "workflow_id": workflow.id,
        "author_id": comment.author_id,
        "note": comment.note,
        "created_at": comment.created_at.isoformat(),
    }


@router.get("/workflow/{workflow_id}/audit")
async def get_workflow_audit_log(
    workflow_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    result = await db.execute(
        select(ContractApprovalWorkflow).where(
            ContractApprovalWorkflow.id == workflow_id,
            ContractApprovalWorkflow.tenant_id == current_user.tenant_id,
        )
    )
    workflow = result.scalar_one_or_none()
    if not workflow:
        raise HTTPException(status_code=404, detail="Workflow not found")
    await assert_contract_access_or_404(db, current_user, workflow.contract_id)

    logs_result = await db.execute(
        select(AuditLog)
        .where(
            AuditLog.tenant_id == current_user.tenant_id,
            AuditLog.resource_type == "approval_workflow",
            AuditLog.resource_id == workflow_id,
        )
        .order_by(AuditLog.timestamp.asc())
    )
    logs = logs_result.scalars().all()
    return [
        {
            "id": log.id,
            "user_id": log.user_id,
            "action": log.action,
            "details": log.details,
            "timestamp": log.timestamp.isoformat() if log.timestamp else None,
            "ip_address": log.ip_address,
        }
        for log in logs
    ]
