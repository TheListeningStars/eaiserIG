"""Job queue. QUEUE_MODE=redis uses RQ; QUEUE_MODE=sync runs jobs inline (tests, local dev without Redis).

Run a single worker in production for now: the conversation flow relies on a user's
messages being processed in order.
"""

import logging
from functools import lru_cache

from app.config import get_settings

log = logging.getLogger(__name__)


@lru_cache
def _queue():
    from redis import Redis
    from rq import Queue

    return Queue("default", connection=Redis.from_url(get_settings().redis_url))


def enqueue_event(event_id: int) -> None:
    from app.workers.tasks import process_event

    if get_settings().queue_mode == "sync":
        process_event(event_id)
        return
    _queue().enqueue(process_event, event_id, job_timeout=300)
