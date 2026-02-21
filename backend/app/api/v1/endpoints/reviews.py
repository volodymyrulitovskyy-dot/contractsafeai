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
    return {"total": total, "by_type": counts}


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
            review.status = "approved"
            review.resolved_by = current_user.user_id
            review.resolved_at = datetime.now(timezone.utc)
            updated += 1

    return {"approved": updated, "total_requested": len(review_ids)}
