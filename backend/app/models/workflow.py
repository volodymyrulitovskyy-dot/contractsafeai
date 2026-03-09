"""Approval workflow models for contract-level review and sign-off."""

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ContractApprovalWorkflow(Base):
    __tablename__ = "contract_approval_workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    contract_id: Mapped[str] = mapped_column(String(36), ForeignKey("contracts.id"), nullable=False, index=True)
    submitted_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    final_approver_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="in_review")
    current_step_order: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_approval_workflows_tenant_status", "tenant_id", "status"),
        Index("ix_approval_workflows_tenant_contract", "tenant_id", "contract_id"),
    )

    contract = relationship("Contract", back_populates="approval_workflows")
    steps = relationship(
        "ContractApprovalStep",
        back_populates="workflow",
        lazy="selectin",
        cascade="all, delete-orphan",
    )
    comments = relationship(
        "ContractApprovalComment",
        back_populates="workflow",
        lazy="selectin",
        cascade="all, delete-orphan",
    )


class ContractApprovalStep(Base):
    __tablename__ = "contract_approval_steps"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workflow_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("contract_approval_workflows.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    step_order: Mapped[int] = mapped_column(Integer, nullable=False)
    step_type: Mapped[str] = mapped_column(String(30), nullable=False, default="review")  # review | final_approval
    reviewer_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="pending")  # pending | approved | rejected
    decision_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    decided_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("ix_approval_steps_workflow_order", "workflow_id", "step_order", unique=True),
        Index("ix_approval_steps_tenant_status", "tenant_id", "status"),
    )

    workflow = relationship("ContractApprovalWorkflow", back_populates="steps")


class ContractApprovalComment(Base):
    __tablename__ = "contract_approval_comments"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workflow_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("contract_approval_workflows.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    author_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        Index("ix_approval_comments_workflow_created", "workflow_id", "created_at"),
    )

    workflow = relationship("ContractApprovalWorkflow", back_populates="comments")


class ApprovalWorkflowTemplate(Base):
    """
    Tenant-level default approval template used to prefill new contract approvals.

    reviewer_sequence_json stores reviewer IDs in order, e.g.:
    ["user-id-1", "user-id-2"]
    """

    __tablename__ = "approval_workflow_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, default="Default approval template")
    reviewer_sequence_json: Mapped[str] = mapped_column(Text, nullable=False)
    final_approver_id: Mapped[str] = mapped_column(String(36), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_by: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_approval_workflow_templates_tenant"),
        Index("ix_approval_workflow_templates_tenant_updated", "tenant_id", "updated_at"),
    )
