"""Contract CRUD endpoints."""

from datetime import datetime, timezone, date
from math import ceil
import re
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.database import get_db
from app.core.placeholder_data import (
    LEGACY_PLACEHOLDER_EFFECTIVE_DATE,
    LEGACY_PLACEHOLDER_EXPIRATION_DATE,
    is_placeholder_contract_name,
    is_placeholder_customer,
    is_valid_contract_name,
    is_valid_customer_vendor_name,
    is_placeholder_payment_terms,
    is_placeholder_total_value,
    normalize_text,
    pick_first_non_placeholder,
)
from app.middleware.auth import get_current_user, require_role, CurrentUser
from app.models.contract import Contract
from app.models.document import ContractDocument
from app.models.extraction import ExtractedField
from app.schemas.contract import (
    ContractCreate, ContractUpdate, ContractResponse,
    ContractListResponse, ContractListPage, ExtractedFieldResponse,
)
from app.services.audit import log_audit_event
from app.services.contract_access import (
    assert_contract_access_or_404,
    assert_contract_edit_access_or_403,
    get_visible_contract_ids_for_user,
)
from app.services.extraction import _mock_extraction_payload_from_text

router = APIRouter(prefix="/contracts", tags=["contracts"])

LEGACY_MOCK_PARTY_A = {"acme corp", "acme corporation"}
LEGACY_MOCK_PARTY_B = {"beta llc"}
LEGACY_MOCK_CONTRACT_NAMES = {"master services agreement"}
def _normalize_text(value: str | None) -> str:
    return normalize_text(value)


def _is_legacy_mock_customer(value: str | None) -> bool:
    return is_placeholder_customer(value)


def _is_invalid_customer_vendor(value: str | None) -> bool:
    return _is_legacy_mock_customer(value) or not is_valid_customer_vendor_name(value)


def _is_legacy_mock_contract_name(value: str | None) -> bool:
    return is_placeholder_contract_name(value)


def _is_invalid_contract_name(value: str | None) -> bool:
    return _is_legacy_mock_contract_name(value) or not is_valid_contract_name(value)


def _first_non_placeholder(
    candidates: list[str | None],
    placeholder_check,
) -> str | None:
    return pick_first_non_placeholder(candidates, placeholder_check)


def _looks_like_legacy_mock(contract: Contract) -> bool:
    party_a = _normalize_text(contract.party_a)
    party_b = _normalize_text(contract.party_b)
    payment_terms = _normalize_text(contract.payment_terms)
    title = _normalize_text(contract.title)
    total_value = float(contract.total_value) if contract.total_value is not None else None

    has_mock_parties = party_a in LEGACY_MOCK_PARTY_A and party_b in LEGACY_MOCK_PARTY_B
    has_mock_identity = party_b in LEGACY_MOCK_PARTY_B and title in LEGACY_MOCK_CONTRACT_NAMES
    has_mock_financials = (
        total_value is not None
        and is_placeholder_total_value(total_value)
        and is_placeholder_payment_terms(payment_terms)
    )
    return has_mock_parties or has_mock_financials or has_mock_identity


def _parse_iso_date(raw_value: str | None) -> date | None:
    if not raw_value:
        return None
    try:
        return date.fromisoformat(str(raw_value))
    except Exception:
        return None


def _contract_name_from_filename(filename: str | None) -> str | None:
    if not filename:
        return None
    cleaned = filename.split("/")[-1].split("\\")[-1]
    cleaned = re.sub(r"\.[^.]+$", "", cleaned).strip()
    if not cleaned:
        return None
    cleaned = re.sub(r"[_\-]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:500] or None


def _infer_contract_type_from_text(*values: str | None) -> str | None:
    haystack = " ".join([(value or "") for value in values]).lower()
    if not haystack.strip():
        return None
    if any(token in haystack for token in ("non-disclosure", "nondisclosure", "confidentiality agreement", " nda ")):
        return "NDA"
    if any(token in haystack for token in ("master service agreement", "master services agreement", " msa ")):
        return "MSA"
    if any(token in haystack for token in ("statement of work", "scope of work", " sow ")):
        return "SOW"
    if any(token in haystack for token in ("amendment", "addendum")):
        return "amendment"
    if any(token in haystack for token in ("order form", "subscription order", "purchase order")):
        return "order_form"
    if any(token in haystack for token in ("data sharing agreement", "data share agreement", "data sharing")):
        return "other"
    return None


def _normalize_contract_type_label(value: str | None) -> str | None:
    raw = (value or "").strip()
    if not raw:
        return None
    normalized = raw.lower().replace("-", "_").replace(" ", "_")
    if normalized == "msa":
        return "MSA"
    if normalized == "sow":
        return "SOW"
    if normalized == "nda":
        return "NDA"
    if normalized == "order_form":
        return "order_form"
    if normalized == "amendment":
        return "amendment"
    if normalized == "other":
        return "other"
    return raw


def _parse_numeric_value(value: str | None) -> float | None:
    if not value:
        return None
    cleaned = re.sub(r"[^0-9.\-]", "", str(value))
    if not cleaned:
        return None
    try:
        parsed = float(cleaned)
        if parsed <= 0:
            return None
        return parsed
    except Exception:
        return None


async def _refresh_legacy_mock_contract_data(
    db: AsyncSession,
    tenant_id: str,
    contract: Contract,
) -> bool:
    """
    Backfill old mock-extracted values from real document text.
    Runs only for legacy placeholder signatures to avoid mutating valid records.
    """
    if not _looks_like_legacy_mock(contract):
        return False

    changed = False
    party_a_lower = _normalize_text(contract.party_a)
    party_b_lower = _normalize_text(contract.party_b)
    payment_terms_lower = _normalize_text(contract.payment_terms)
    title_lower = _normalize_text(contract.title)

    # Strip known placeholder signatures immediately even when extraction text is unavailable.
    if party_a_lower in LEGACY_MOCK_PARTY_A:
        contract.party_a = None
        changed = True
    if party_b_lower in LEGACY_MOCK_PARTY_B:
        contract.party_b = None
        changed = True

    has_mock_value = is_placeholder_total_value(contract.total_value)
    if has_mock_value and is_placeholder_payment_terms(payment_terms_lower):
        contract.total_value = None
        contract.payment_terms = None
        changed = True

    is_legacy_identity = title_lower in LEGACY_MOCK_CONTRACT_NAMES or party_b_lower in LEGACY_MOCK_PARTY_B
    if is_legacy_identity and contract.effective_date == LEGACY_PLACEHOLDER_EFFECTIVE_DATE:
        contract.effective_date = None
        changed = True
    if is_legacy_identity and contract.expiration_date == LEGACY_PLACEHOLDER_EXPIRATION_DATE:
        contract.expiration_date = None
        changed = True

    if title_lower in LEGACY_MOCK_CONTRACT_NAMES:
        first_doc_name_result = await db.execute(
            select(ContractDocument.filename).where(
                ContractDocument.contract_id == contract.id,
                ContractDocument.tenant_id == tenant_id,
            ).order_by(ContractDocument.created_at.asc()).limit(1)
        )
        first_doc_name = first_doc_name_result.scalar_one_or_none()
        filename_title = _contract_name_from_filename(first_doc_name)
        if filename_title and _normalize_text(filename_title) not in LEGACY_MOCK_CONTRACT_NAMES:
            contract.title = filename_title
            changed = True
        elif not filename_title:
            contract.title = "Untitled Contract"
            changed = True

    doc_result = await db.execute(
        select(ContractDocument).where(
            ContractDocument.contract_id == contract.id,
            ContractDocument.tenant_id == tenant_id,
            ContractDocument.processing_status == "completed",
            ContractDocument.text_content.isnot(None),
        ).order_by(ContractDocument.updated_at.desc()).limit(1)
    )
    doc = doc_result.scalar_one_or_none()
    if not doc or not doc.text_content:
        if changed:
            contract.updated_at = datetime.now(timezone.utc)
        return changed

    parsed = _mock_extraction_payload_from_text(doc.text_content)

    parties = parsed.get("parties", {})
    parsed_party_a = (parties.get("party_a") or "").strip()
    parsed_party_b = (parties.get("party_b") or "").strip()
    if parsed_party_a and parsed_party_a.lower() not in LEGACY_MOCK_PARTY_A:
        if contract.party_a != parsed_party_a:
            contract.party_a = parsed_party_a
            changed = True
    if parsed_party_b and parsed_party_b.lower() not in LEGACY_MOCK_PARTY_B:
        if contract.party_b != parsed_party_b:
            contract.party_b = parsed_party_b
            changed = True

    dates = parsed.get("dates", {})
    effective_date = _parse_iso_date(dates.get("effective_date"))
    expiration_date = _parse_iso_date(dates.get("expiration_date"))
    renewal_date = _parse_iso_date(dates.get("renewal_date"))
    if effective_date and contract.effective_date != effective_date:
        contract.effective_date = effective_date
        changed = True
    if expiration_date and contract.expiration_date != expiration_date:
        contract.expiration_date = expiration_date
        changed = True
    if renewal_date and contract.renewal_date != renewal_date:
        contract.renewal_date = renewal_date
        changed = True
    if dates.get("notice_period_days") is not None and contract.notice_period_days != dates.get("notice_period_days"):
        contract.notice_period_days = dates.get("notice_period_days")
        changed = True

    financial = parsed.get("financial", {})
    parsed_total_value = financial.get("total_value")
    if isinstance(parsed_total_value, (int, float)):
        parsed_total_value = float(parsed_total_value)
        current_total = float(contract.total_value) if contract.total_value is not None else None
        if current_total is None or abs(current_total - parsed_total_value) > 0.01:
            contract.total_value = parsed_total_value
            changed = True

    parsed_currency = (financial.get("currency") or "").strip()
    if parsed_currency and contract.currency != parsed_currency:
        contract.currency = parsed_currency
        changed = True

    parsed_payment_terms = (financial.get("payment_terms") or "").strip()
    if parsed_payment_terms and contract.payment_terms != parsed_payment_terms:
        contract.payment_terms = parsed_payment_terms
        changed = True

    contract_meta = parsed.get("contract_meta", {})
    parsed_contract_name = (contract_meta.get("contract_name") or "").strip()
    if parsed_contract_name and contract.title != parsed_contract_name:
        # Avoid replacing meaningful manual/derived titles with placeholder or sentence-fragment names.
        if not _is_invalid_contract_name(parsed_contract_name):
            contract.title = parsed_contract_name
            changed = True

    if changed:
        contract.updated_at = datetime.now(timezone.utc)

    return changed


async def _load_contract_for_response(
    db: AsyncSession,
    tenant_id: str,
    contract_id: str,
) -> Contract | None:
    result = await db.execute(
        select(Contract)
        .options(
            selectinload(Contract.documents),
            selectinload(Contract.milestones),
            selectinload(Contract.deliverables),
            selectinload(Contract.obligations),
        )
        .where(
            Contract.id == contract_id,
            Contract.tenant_id == tenant_id,
        )
    )
    return result.scalar_one_or_none()


@router.get("", response_model=ContractListPage)
async def list_contracts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query(None),
    contract_type: str = Query(None),
    search: str = Query(None),
    processed_only: bool = Query(False),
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
    if processed_only:
        has_any_document = (
            select(ContractDocument.id)
            .where(
                ContractDocument.contract_id == Contract.id,
                ContractDocument.tenant_id == current_user.tenant_id,
            )
            .exists()
        )
        has_unfinished_document = (
            select(ContractDocument.id)
            .where(
                ContractDocument.contract_id == Contract.id,
                ContractDocument.tenant_id == current_user.tenant_id,
                or_(
                    ContractDocument.processing_status.is_(None),
                    ContractDocument.processing_status != "completed",
                ),
            )
            .exists()
        )
        query = query.where(has_any_document).where(~has_unfinished_document)

    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    if visible_contract_ids is not None:
        if not visible_contract_ids:
            return ContractListPage(
                items=[],
                total=0,
                page=page,
                page_size=page_size,
                total_pages=0,
            )
        query = query.where(Contract.id.in_(list(visible_contract_ids)))

    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total_result = await db.execute(count_query)
    total = total_result.scalar()

    # Paginate
    query = query.order_by(Contract.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await db.execute(query)
    contracts = result.scalars().all()

    refreshed_any = False
    for contract in contracts:
        refreshed_any = (
            await _refresh_legacy_mock_contract_data(db, current_user.tenant_id, contract)
            or refreshed_any
        )

    if refreshed_any:
        await db.flush()
        await db.commit()

    contract_ids = [c.id for c in contracts]
    extracted_names: dict[str, dict[str, str]] = {}
    extracted_values: dict[str, float] = {}
    if contract_ids:
        extracted_result = await db.execute(
            select(ExtractedField).where(
                ExtractedField.tenant_id == current_user.tenant_id,
                ExtractedField.contract_id.in_(contract_ids),
                ExtractedField.field_name.in_(
                    ["customer_name", "contract_name", "total_value", "contract_value"]
                ),
            ).order_by(ExtractedField.created_at.desc())
        )
        for field in extracted_result.scalars().all():
            value = (field.human_value or field.field_value or "").strip()
            if not value:
                continue
            if field.field_name in {"total_value", "contract_value"}:
                if field.contract_id in extracted_values:
                    continue
                parsed_value = _parse_numeric_value(value)
                if parsed_value is None or is_placeholder_total_value(parsed_value):
                    continue
                extracted_values[field.contract_id] = parsed_value
                continue
            if (
                field.field_name == "customer_name"
                and _is_invalid_customer_vendor(value)
                and not field.human_verified
            ):
                continue
            if (
                field.field_name == "contract_name"
                and _is_invalid_contract_name(value)
                and not field.human_verified
            ):
                continue
            if field.contract_id not in extracted_names:
                extracted_names[field.contract_id] = {}
            # Keep the most recent value (query is already sorted DESC).
            if field.field_name not in extracted_names[field.contract_id]:
                extracted_names[field.contract_id][field.field_name] = value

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
        first_doc_result = await db.execute(
            select(ContractDocument.filename, ContractDocument.document_type).where(
                ContractDocument.contract_id == c.id,
                ContractDocument.tenant_id == current_user.tenant_id,
            ).order_by(ContractDocument.created_at.asc()).limit(1)
        )
        first_doc = first_doc_result.first()
        first_doc_name = first_doc[0] if first_doc else None
        first_doc_type = first_doc[1] if first_doc else None

        extracted = extracted_names.get(c.id, {})
        customer_name = _first_non_placeholder(
            [
                extracted.get("customer_name"),
                c.party_b,
                c.party_a,
            ],
            _is_invalid_customer_vendor,
        )
        contract_name = _first_non_placeholder(
            [
                extracted.get("contract_name"),
                c.title,
                _contract_name_from_filename(first_doc_name),
            ],
            _is_invalid_contract_name,
        )
        if (
            contract_name
            and c.contract_type
            and contract_name.strip().lower() == c.contract_type.strip().lower()
        ):
            if c.title and c.title.strip().lower() != c.contract_type.strip().lower():
                contract_name = c.title
            else:
                contract_name = _contract_name_from_filename(first_doc_name) or contract_name

        display_contract_type = _normalize_contract_type_label(c.contract_type)
        inferred_type = _normalize_contract_type_label(
            _infer_contract_type_from_text(contract_name, c.title, first_doc_name)
        )
        document_type = _normalize_contract_type_label(first_doc_type)
        if document_type and (not display_contract_type or display_contract_type == "other"):
            display_contract_type = document_type
        if inferred_type:
            if not display_contract_type or str(display_contract_type).strip().lower() in {"other", "-"}:
                display_contract_type = inferred_type
            elif str(display_contract_type).strip().lower() != inferred_type.strip().lower():
                display_contract_type = inferred_type
        if not display_contract_type:
            display_contract_type = "other"

        display_total_value = c.total_value
        if display_total_value is None and c.id in extracted_values:
            display_total_value = extracted_values[c.id]

        items.append(ContractListResponse(
            id=c.id,
            title=c.title,
            contract_name=contract_name,
            customer_name=customer_name,
            contract_type=display_contract_type,
            status=c.status,
            party_a=c.party_a,
            party_b=c.party_b,
            effective_date=c.effective_date,
            expiration_date=c.expiration_date,
            total_value=display_total_value,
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
    current_user: CurrentUser = Depends(require_role("owner", "admin", "editor")),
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

    loaded = await _load_contract_for_response(db, current_user.tenant_id, contract.id)
    if not loaded:
        raise HTTPException(404, "Contract not found")
    return ContractResponse.model_validate(loaded)


@router.get("/{contract_id}", response_model=ContractResponse)
async def get_contract(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get contract detail with all related data."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    contract = await _load_contract_for_response(db, current_user.tenant_id, contract_id)
    if not contract:
        raise HTTPException(404, "Contract not found")

    refreshed = await _refresh_legacy_mock_contract_data(db, current_user.tenant_id, contract)
    if refreshed:
        await db.flush()
        await db.commit()
        contract = await _load_contract_for_response(db, current_user.tenant_id, contract_id)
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
    await assert_contract_edit_access_or_403(db, current_user, contract_id)
    contract = await _load_contract_for_response(db, current_user.tenant_id, contract_id)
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

    loaded = await _load_contract_for_response(db, current_user.tenant_id, contract_id)
    if not loaded:
        raise HTTPException(404, "Contract not found")
    return ContractResponse.model_validate(loaded)


@router.get("/{contract_id}/fields", response_model=list[ExtractedFieldResponse])
async def get_extracted_fields(
    contract_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get all extracted fields for a contract with provenance."""
    await assert_contract_access_or_404(db, current_user, contract_id)
    result = await db.execute(
        select(ExtractedField).where(
            ExtractedField.contract_id == contract_id,
            ExtractedField.tenant_id == current_user.tenant_id,
        ).order_by(ExtractedField.created_at.desc())
    )
    fields = result.scalars().all()
    filtered_fields = []
    for field in fields:
        value = (field.human_value or field.field_value or "").strip()
        if (
            field.field_name == "customer_name"
            and _is_invalid_customer_vendor(value)
            and not field.human_verified
        ):
            continue
        if (
            field.field_name == "contract_name"
            and _is_invalid_contract_name(value)
            and not field.human_verified
        ):
            continue
        filtered_fields.append(field)
    return [ExtractedFieldResponse.model_validate(f) for f in filtered_fields]


@router.patch("/{contract_id}/fields/{field_id}")
async def update_extracted_field(
    contract_id: str,
    field_id: str,
    value: str = Query(...),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Human override of an extracted field - audit trail preserved."""
    await assert_contract_edit_access_or_403(db, current_user, contract_id)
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
