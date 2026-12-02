"""Per-user input guard: message rate limits backed by the messages table (shared across workers), FR-AI-12."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app import store
from insureflow_common.errors import RateLimited


def check(user_id: str, per_min: int, per_day: int, now: datetime | None = None) -> None:
    """Raise RateLimited (429 + Retry-After) if the user already sent ``per_min``/``per_day`` messages in the window."""
    now = now or datetime.now(UTC)
    day = timedelta(days=1)
    minute = timedelta(minutes=1)
    times = store.recent_user_message_times(user_id, now - day)
    last_minute = [t for t in times if t >= now - minute]
    if len(last_minute) >= per_min:
        wait = store.retry_after_seconds(last_minute, per_min, minute, now)
        raise RateLimited(
            "You are sending messages too quickly. Please wait a moment.",
            headers={"Retry-After": str(wait)},
        )
    if len(times) >= per_day:
        wait = store.retry_after_seconds(times, per_day, day, now)
        raise RateLimited("Daily message limit reached. Please try again later.", headers={"Retry-After": str(wait)})
