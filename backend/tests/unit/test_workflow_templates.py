"""Unit tests for default approval workflow template helpers."""

import pytest
from fastapi import HTTPException

from app.api.v1.endpoints.workflows import (
    WorkflowStepInput,
    _normalize_reviewer_sequence,
    _parse_template_sequence,
)


def test_parse_template_sequence_returns_ids_in_order():
    result = _parse_template_sequence('["u1", "u2", "u3"]')
    assert result == ["u1", "u2", "u3"]


def test_parse_template_sequence_handles_invalid_payload():
    assert _parse_template_sequence("not-json") == []
    assert _parse_template_sequence('{"a": 1}') == []
    assert _parse_template_sequence(None) == []


def test_normalize_reviewer_sequence_trims_and_validates():
    steps = [
        WorkflowStepInput(reviewer_id=" user-a "),
        WorkflowStepInput(reviewer_id="user-b"),
    ]
    result = _normalize_reviewer_sequence(steps)
    assert result == ["user-a", "user-b"]


def test_normalize_reviewer_sequence_rejects_duplicates():
    steps = [
        WorkflowStepInput(reviewer_id="user-a"),
        WorkflowStepInput(reviewer_id="user-a"),
    ]
    with pytest.raises(HTTPException):
        _normalize_reviewer_sequence(steps)
