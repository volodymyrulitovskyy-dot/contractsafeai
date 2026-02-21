"""RQ Worker main entry point."""

import structlog
from redis import Redis
from rq import Worker, Queue

from app.core.config import get_settings

settings = get_settings()
logger = structlog.get_logger()


def main():
    logger.info("Starting RQ worker", queues=["ingestion", "extraction", "indexing", "source_sync"])

    redis_conn = Redis.from_url(settings.REDIS_URL)

    queues = [
        Queue("ingestion", connection=redis_conn),
        Queue("extraction", connection=redis_conn),
        Queue("indexing", connection=redis_conn),
        Queue("source_sync", connection=redis_conn),
    ]

    worker = Worker(queues, connection=redis_conn)
    worker.work(with_scheduler=False)


if __name__ == "__main__":
    main()
