"""Redis client for queue and caching."""

import redis
from rq import Queue

from app.core.config import get_settings

settings = get_settings()

redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
redis_client_bytes = redis.from_url(settings.REDIS_URL, decode_responses=False)

# RQ Queues
ingestion_queue = Queue("ingestion", connection=redis_client_bytes)
extraction_queue = Queue("extraction", connection=redis_client_bytes)
indexing_queue = Queue("indexing", connection=redis_client_bytes)
source_sync_queue = Queue("source_sync", connection=redis_client_bytes)
