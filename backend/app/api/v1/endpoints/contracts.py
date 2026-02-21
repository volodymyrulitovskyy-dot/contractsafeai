"""Contract CRUD endpoints."""

from datetime import datetime, timezone
from math import ceil
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.middleware.auth import get_current_user, require_role, CurrentUser
from app.models.contract import Contract
from app.models.document import ContractDocument
from app.models.extraction import ExtractedField
from app.schemas.contract import (
    ContractCreate, ContractUpdate, ContractResponse,
    ContractListResponse, ContractListPage, ExtractedFieldResponse,
)
from app.services.audit import log_audit_event

router = APIRouter(prefix="/contracts", tags=["contracts"])


@router.get("", response_model=ContractListPage)
async def list_contracts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query(None),
    contract_type: str = Query(None),
    search: str = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """List contracts for the current tenant."""
    query = select(Contract).where(Contract.tenant_id == current_user.tenant_id)

    if status:
        query = query.where(Contract.status == status)
    if contract_type:
        query = query.where(Contract.contract_type == contract_type)
    if search:
        query = query.where(
            Contract.title.ilike(f"%{search}%")
            | Contract.party_a.ilike(f"%{search}%")
            | Contract.party_b.ilike(f"%{search}%")
        )

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # Paginate
    query = query.order_by(Contract.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    contracts = result.scalars().all()

    # Get document counts
    items = []
    for c in contracts:
        doc_count_result = await db.execute(
            select(func.count()).where(
                ContractDocument.contract_id == c.id,
                ContractDocument.tenant_id == current_user.tenant_id,
            )
        )
        doc_count = doc_count_result.scalar()

        items.append(ContractListResponse(
            id=c.id,
            title=c.title,
            contract_type=c.contract_type,
            status=c.status,
            party_a=c.party_a,
            party_b=c.party_b,
            effective_date=c.effective_date,
            expiration_date=c.expiration_date,
            total_value=c.total_value,
            document_count=doc_count,
            created_at=c.created_at,
        ))

    return ContractListPage(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=ceil(total / page_size) if total > 0 else 0,
    )


@router.post("", response_model=ContractResponse, status_code=201)
async def create_contract(
    data: ContractCreate,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Create a new contract manually."""
    contract = Contract(
        tenant_id=current_user.tenant_id,
        title=data.title,
        contract_type=data.contract_type,
        party_a=data.party_a,
        party_b=data.party_b,
        effective_date=data.effective_date,
        expiration_date=data.expiration_date,
        total_value=data.total_value,
        currency=data.currency,
        description=data.description,
    )
    db.add(contract)
    await db.flush()

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "contract_created", "contract", contract.id,
        {"title": data.title},
    )

    return ContractResponse.model_validate(contract)


@router.get("/{contract_id}", response_model=ContractResponse)
async def get_contract(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get contract detail with all related data."""
    result = await db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise HTTPException(404, "Contract not found")

    return ContractResponse.model_validate(contract)


@router.patch("/{contract_id}", response_model=ContractResponse)
async def update_contract(
    contract_id: str,
    data: ContractUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Update contract fields."""
    result = await db.execute(
        select(Contract).where(
            Contract.id == contract_id,
            Contract.tenant_id == current_user.tenant_id,
        )
    )
    contract = result.scalar_one_or_none()
    if not contract:
        raise HTTPException(404, "Contract not found")

    update_data = data.model_dump(exclude_unset=True)
    old_values = {}
    for field, value in update_data.items():
        old_values[field] = getattr(contract, field, None)
        setattr(contract, field, value)

    contract.updated_at = datetime.now(timezone.utc)
    await db.flush()

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "contract_updated", "contract", contract_id,
        {"changes": update_data, "previous": {k: str(v) for k, v in old_values.items()}},
    )

    return ContractResponse.model_validate(contract)


@router.get("/{contract_id}/fields", response_model=list[ExtractedFieldResponse])
async def get_extracted_fields(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get all extracted fields for a contract with provenance."""
    result = await db.execute(
        select(ExtractedField).where(
            ExtractedField.contract_id == contract_id,
            ExtractedField.tenant_id == current_user.tenant_id,
        )
    )
    fields = result.scalars().all()
    return [ExtractedFieldResponse.model_validate(f) for f in fields]


@router.patch("/{contract_id}/fields/{field_id}")
async def update_extracted_field(
    contract_id: str,
    field_id: str,
    value: str = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Human override of an extracted field - audit trail preserved."""
    result = await db.execute(
        select(ExtractedField).where(
            ExtractedField.id == field_id,
            ExtractedField.contract_id == contract_id,
            ExtractedField.tenant_id == current_user.tenant_id,
        )
    )
    field = result.scalar_one_or_none()
    if not field:
        raise HTTPException(404, "Field not found")

    old_value = field.field_value
    field.human_value = value
    field.human_verified = True
    field.verified_by = current_user.user_id
    field.verified_at = datetime.now(timezone.utc)

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "field_overridden", "extracted_field", field_id,
        {"field_name": field.field_name, "old_value": old_value, "new_value": value},
    )

    return {"status": "updated", "field_id": field_id}
