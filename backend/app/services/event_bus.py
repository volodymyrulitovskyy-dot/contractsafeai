"""Lightweight event publishing for ingestion/extraction lifecycle."""

import json

import structlog

from app.core.redis import redis_client
from app.schemas.events import PipelineEvent

logger = structlog.get_logger()


def publish_pipeline_event(event: PipelineEvent) -> None:
    """Publish an event to Redis stream and structured logs (fail-open)."""
    payload = event.model_dump(mode="json")
    stream_name = f"contract_events:{event.tenant_id}"

    try:
        redis_client.xadd(
            stream_name,
            {"event": json.dumps(payload, ensure_ascii=True)},
            maxlen=10000,
            approximate=True,
        )
    except Exception:
        # Do not fail ingestion if event infrastructure is unavailable.
        pass

    logger.info(
        "pipeline_event",
        event_type=payload.get("event_type"),
        tenant_id=payload.get("tenant_id"),
        document_id=payload.get("document_id"),
        contract_id=payload.get("contract_id"),
        payload=payload,
    )

