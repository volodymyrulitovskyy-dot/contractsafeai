"""Runtime validation tests for extraction schema enforcement."""

from app.services.extraction import (
    EXTRACTION_SCHEMA,
    _validate_extraction_json,
    build_extraction_schema,
)


def test_extraction_schema_available():
    assert EXTRACTION_SCHEMA["type"] == "object"
    assert "properties" in EXTRACTION_SCHEMA


def test_validation_fails_on_invalid_shape():
    schema = build_extraction_schema(
        {
            "fields": [],
            "tables": {
                "billing_milestones": True,
                "revenue_milestones": True,
                "deliverables": True,
                "obligations": True,
            },
        }
    )

    payload = {
        "parties": {"party_a": "Acme", "party_b": "Beta"},
        "dates": {"effective_date": "2026-99-99"},
        "milestones": [{"milestone_type": "billing"}],  # missing required title
    }
    valid, error = _validate_extraction_json(payload, schema)

    assert not valid
    assert error is not None
    assert "milestones.0" in error or "date" in error.lower()


def test_validation_accepts_valid_minimal_payload():
    schema = build_extraction_schema(
        {
            "fields": [],
            "tables": {
                "billing_milestones": True,
                "revenue_milestones": True,
                "deliverables": True,
                "obligations": True,
            },
        }
    )
    payload = {
        "parties": {"party_a": "Acme Corp", "party_b": "Beta LLC"},
        "dates": {"effective_date": "2026-01-01"},
        "financial": {"total_value": 100000, "currency": "USD"},
    }
    valid, error = _validate_extraction_json(payload, schema)

    assert valid
    assert error is None
