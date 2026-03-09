"""Contract-level visibility checks and assignment helpers."""

import uuid

from fastapi import HTTPException
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import SQLAlchemyError

from app.core.roles import (
    ROLE_VIEWER,
    can_edit_contract,
    is_admin_role,
    normalize_contract_role,
    normalize_profile_role,
)
from app.middleware.auth import CurrentUser
from app.models.contract import Contract
from app.models.contract_access import ContractAccessAssignment


async def ensure_contract_access_table_async(db: AsyncSession) -> None:
    await db.execute(
        text(
            """
            CREATE TABLE IF NOT EXISTS contract_access_assignments (
                id VARCHAR(36) PRIMARY KEY,
                tenant_id VARCHAR(36) NOT NULL REFERENCES tenants(id),
                contract_id VARCHAR(36) NOT NULL REFERENCES contracts(id),
                user_id VARCHAR(36) NOT NULL REFERENCES users(id),
                contract_role VARCHAR(20) NOT NULL DEFAULT 'viewer',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                CONSTRAINT uq_contract_access_assignment UNIQUE (tenant_id, contract_id, user_id)
            )
            """
        )
    )
    await db.execute(
        text(
            """
            CREATE INDEX IF NOT EXISTS ix_contract_access_tenant_contract
            ON contract_access_assignments (tenant_id, contract_id)
            """
        )
    )
    # Backward-compatible schema evolution for existing environments.
    try:
        await db.execute(
            text(
                """
                ALTER TABLE contract_access_assignments
                ADD COLUMN IF NOT EXISTS contract_role VARCHAR(20) NOT NULL DEFAULT 'viewer'
                """
            )
        )
    except SQLAlchemyError:
        # Ignore for engines/dialects that do not support IF NOT EXISTS on ADD COLUMN.
        pass


async def get_visible_contract_ids_for_user(
    db: AsyncSession,
    current_user: CurrentUser,
    candidate_contract_ids: list[str] | set[str] | None = None,
) -> set[str] | None:
    """Return visible contract IDs for this user.

    If `None` is returned, it means unrestricted visibility (owner/admin).
    """
    if is_admin_role(current_user.role):
        if candidate_contract_ids is None:
            return None
        return {cid for cid in candidate_contract_ids if cid}

    await ensure_contract_access_table_async(db)

    if candidate_contract_ids is None:
        contract_result = await db.execute(
            select(Contract.id).where(Contract.tenant_id == current_user.tenant_id)
        )
        candidate_set = {row[0] for row in contract_result.all()}
    else:
        candidate_set = {cid for cid in candidate_contract_ids if cid}

    if not candidate_set:
        return set()

    assignment_result = await db.execute(
        select(
            ContractAccessAssignment.contract_id,
            ContractAccessAssignment.user_id,
        ).where(
            ContractAccessAssignment.tenant_id == current_user.tenant_id,
            ContractAccessAssignment.contract_id.in_(list(candidate_set)),
        )
    )
    assignments = assignment_result.all()

    restricted_contract_ids = {row.contract_id for row in assignments}
    user_assigned_contract_ids = {
        row.contract_id for row in assignments if row.user_id == current_user.user_id
    }

    # Unrestricted contracts (no assignments) remain visible to all tenant users.
    return (candidate_set - restricted_contract_ids) | user_assigned_contract_ids


async def assert_contract_access_or_404(
    db: AsyncSession,
    current_user: CurrentUser,
    contract_id: str,
) -> None:
    result = await db.execute(
        select(Contract.id).where(
            Contract.id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    exists = result.scalar_one_or_none()
    if not exists:
        raise HTTPException(status_code=404, detail="Contract not found")

    visible = await get_visible_contract_ids_for_user(
        db=db,
        current_user=current_user,
        candidate_contract_ids=[contract_id],
    )
    if visible is not None and contract_id not in visible:
        raise HTTPException(status_code=404, detail="Contract not found")


async def get_effective_contract_role(
    db: AsyncSession,
    current_user: CurrentUser,
    contract_id: str,
) -> str:
    """Resolve effective role for a user within a contract context."""
    profile_role = normalize_profile_role(current_user.role, default=ROLE_VIEWER)
    if is_admin_role(profile_role):
        return profile_role

    await ensure_contract_access_table_async(db)
    result = await db.execute(
        select(ContractAccessAssignment.contract_role).where(
            ContractAccessAssignment.tenant_id == current_user.tenant_id,
            ContractAccessAssignment.contract_id == contract_id,
            ContractAccessAssignment.user_id == current_user.user_id,
        ).limit(1)
    )
    override_role = result.scalar_one_or_none()
    if override_role:
        return normalize_contract_role(override_role, default=profile_role)
    return profile_role


async def assert_contract_edit_access_or_403(
    db: AsyncSession,
    current_user: CurrentUser,
    contract_id: str,
) -> None:
    await assert_contract_access_or_404(db, current_user, contract_id)
    effective_role = await get_effective_contract_role(db, current_user, contract_id)
    if not can_edit_contract(effective_role):
        raise HTTPException(status_code=403, detail="Insufficient role for contract edits")


async def replace_contract_assignments(
    db: AsyncSession,
    tenant_id: str,
    contract_id: str,
    assignments: list[dict[str, str]],
) -> list[dict[str, str]]:
    await ensure_contract_access_table_async(db)

    deduped: dict[str, str] = {}
    for item in assignments:
        user_id = (item.get("user_id") or "").strip()
        if not user_id:
            continue
        deduped[user_id] = normalize_contract_role(item.get("contract_role"), default=ROLE_VIEWER)

    await db.execute(
        delete(ContractAccessAssignment).where(
            ContractAccessAssignment.tenant_id == tenant_id,
            ContractAccessAssignment.contract_id == contract_id,
        )
    )

    for uid, contract_role in sorted(deduped.items(), key=lambda x: x[0]):
        db.add(
            ContractAccessAssignment(
                id=str(uuid.uuid4()),
                tenant_id=tenant_id,
                contract_id=contract_id,
                user_id=uid,
                contract_role=contract_role,
            )
        )
    await db.flush()
    return [{"user_id": user_id, "contract_role": role} for user_id, role in sorted(deduped.items())]
