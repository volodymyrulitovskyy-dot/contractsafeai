"""Review queue endpoints."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.middleware.auth import get_current_user, CurrentUser
from app.models.review import ReviewTask
from app.schemas.search import ReviewTaskResponse, ReviewTaskUpdate
from app.services.audit import log_audit_event
from app.services.contract_access import (
    assert_contract_access_or_404,
    get_visible_contract_ids_for_user,
)

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.get("", response_model=list[ReviewTaskResponse])
async def list_reviews(
    status: str = Query("pending"),
    review_type: str = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """List review tasks for the current tenant."""
    query = select(ReviewTask).where(
        ReviewTask.tenant_id == current_user.tenant_id,
    )

    if status:
        query = query.where(ReviewTask.status == status)
    if review_type:
        query = query.where(ReviewTask.review_type == review_type)

    query = query.order_by(
        ReviewTask.priority.desc(),
        ReviewTask.created_at.desc(),
    )
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    reviews = result.scalars().all()

    contract_ids = [r.contract_id for r in reviews if r.contract_id]
    if contract_ids:
        visible_contract_ids = await get_visible_contract_ids_for_user(
            db=db,
            current_user=current_user,
            candidate_contract_ids=contract_ids,
        )
        if visible_contract_ids is not None:
            reviews = [
                r for r in reviews
                if not r.contract_id or r.contract_id in visible_contract_ids
            ]

    return [
        ReviewTaskResponse(
            id=r.id,
            review_type=r.review_type,
            status=r.status,
            priority=r.priority,
            title=r.title,
            description=r.description,
            context=r.context,
            contract_id=r.contract_id,
            document_id=r.document_id,
            created_at=r.created_at.isoformat(),
        )
        for r in reviews
    ]


@router.get("/counts")
async def review_counts(
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Get counts of pending reviews by type."""
    result = await db.execute(
        select(
            ReviewTask.review_type,
            func.count(ReviewTask.id),
        )
        .where(
            ReviewTask.tenant_id == current_user.tenant_id,
            ReviewTask.status == "pending",
        )
        .group_by(ReviewTask.review_type)
    )
    counts = {row[0]: row[1] for row in result.fetchall()}
    total = sum(counts.values())
    visible_contract_ids = await get_visible_contract_ids_for_user(db, current_user)
    if visible_contract_ids is None:
        return {"total": total, "by_type": counts}

    pending_result = await db.execute(
        select(ReviewTask).where(
            ReviewTask.tenant_id == current_user.tenant_id,
            ReviewTask.status == "pending",
        )
    )
    pending_reviews = pending_result.scalars().all()
    filtered = [
        review for review in pending_reviews
        if not review.contract_id or review.contract_id in visible_contract_ids
    ]

    by_type: dict[str, int] = {}
    for review in filtered:
        by_type[review.review_type] = by_type.get(review.review_type, 0) + 1
    return {"total": sum(by_type.values()), "by_type": by_type}


@router.patch("/{review_id}")
async def update_review(
    review_id: str,
    data: ReviewTaskUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Approve, reject, or skip a review task."""
    result = await db.execute(
        select(ReviewTask).where(
            ReviewTask.id == review_id,
            ReviewTask.tenant_id == current_user.tenant_id,
        )
    )
    review = result.scalar_one_or_none()
    if not review:
        raise HTTPException(404, "Review task not found")
    if review.contract_id:
        await assert_contract_access_or_404(db, current_user, review.contract_id)

    if data.status not in ("approved", "rejected", "skipped"):
        raise HTTPException(400, "Status must be approved, rejected, or skipped")

    review.status = data.status
    review.resolution = data.resolution
    review.resolved_by = current_user.user_id
    review.resolved_at = datetime.now(timezone.utc)

    await log_audit_event(
        db, current_user.tenant_id, current_user.user_id,
        "review_resolved", "review_task", review_id,
        {"status": data.status, "resolution": data.resolution},
    )

    return {"status": "updated", "review_id": review_id}


@router.post("/bulk-approve")
async def bulk_approve(
    review_ids: list[str],
    db: AsyncSession = Depends(get_db),
    current_user: CurrentUser = Depends(get_current_user),
):
    """Bulk approve multiple review tasks."""
    updated = 0
    for rid in review_ids:
        result = await db.execute(
            select(ReviewTask).where(
                ReviewTask.id == rid,
                ReviewTask.tenant_id == current_user.tenant_id,
                ReviewTask.status == "pending",
            )
        )
        review = result.scalar_one_or_none()
        if review:
            if review.contract_id:
                await assert_contract_access_or_404(db, current_user, review.contract_id)
            review.status = "approved"
            review.resolved_by = current_user.user_id
            review.resolved_at = datetime.now(timezone.utc)
            updated += 1

    return {"approved": updated, "total_requested": len(review_ids)}
