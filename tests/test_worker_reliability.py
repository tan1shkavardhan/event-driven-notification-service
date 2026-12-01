import pytest
from unittest.mock import AsyncMock

from app.workers import event_worker
from redis.exceptions import RedisError

from app.workers import outbox_worker


@pytest.mark.asyncio
async def test_successful_message_is_acknowledged(monkeypatch):
    process_event = AsyncMock()
    acknowledge = AsyncMock()

    monkeypatch.setattr(event_worker, "process_event", process_event)
    monkeypatch.setattr(
        event_worker,
        "get_delivery_count",
        AsyncMock(return_value=1),
    )
    monkeypatch.setattr(
        event_worker,
        "acknowledge_message",
        acknowledge,
    )

    await event_worker.handle_message(
        "1000-0",
        {
            "event_uuid": "valid-event",
            "tenant_id": "valid-tenant",
        },
    )

    process_event.assert_awaited_once()
    acknowledge.assert_awaited_once_with("1000-0")


@pytest.mark.asyncio
async def test_failed_message_remains_pending_before_max_attempts(
    monkeypatch,
):
    process_event = AsyncMock(side_effect=ValueError("Processing failed"))
    acknowledge = AsyncMock()
    move_to_dlq = AsyncMock()

    monkeypatch.setattr(event_worker, "process_event", process_event)
    monkeypatch.setattr(
        event_worker,
        "get_delivery_count",
        AsyncMock(return_value=1),
    )
    monkeypatch.setattr(
        event_worker,
        "acknowledge_message",
        acknowledge,
    )
    monkeypatch.setattr(event_worker, "move_to_dlq", move_to_dlq)

    await event_worker.handle_message(
        "1001-0",
        {"event_uuid": "event-1", "tenant_id": "tenant-1"},
    )

    acknowledge.assert_not_awaited()
    move_to_dlq.assert_not_awaited()


@pytest.mark.asyncio
async def test_failed_message_moves_to_dlq_at_max_attempts(
    monkeypatch,
):
    process_event = AsyncMock(side_effect=ValueError("Processing failed"))
    move_to_dlq = AsyncMock()

    monkeypatch.setattr(event_worker, "process_event", process_event)
    monkeypatch.setattr(
        event_worker,
        "get_delivery_count",
        AsyncMock(return_value=event_worker.MAX_ATTEMPTS),
    )
    monkeypatch.setattr(event_worker, "move_to_dlq", move_to_dlq)

    await event_worker.handle_message(
        "1002-0",
        {"event_uuid": "event-2", "tenant_id": "tenant-1"},
    )

    move_to_dlq.assert_awaited_once_with(
        "1002-0",
        {"event_uuid": "event-2", "tenant_id": "tenant-1"},
        event_worker.MAX_ATTEMPTS,
        "Processing failed",
    )


@pytest.mark.asyncio
async def test_dlq_message_is_published_before_original_ack(
    monkeypatch,
):
    calls = []

    class FakeRedis:
        async def xadd(self, stream, data):
            calls.append("dlq_publish")
            return "2000-0"

        async def xack(self, stream, group, message_id):
            calls.append("acknowledge")
            return 1

    monkeypatch.setattr(
        event_worker,
        "get_redis",
        lambda: FakeRedis(),
    )

    await event_worker.move_to_dlq(
        "1003-0",
        {"event_uuid": "event-3"},
        3,
        "Processing failed",
    )

    assert calls == ["dlq_publish", "acknowledge"]


@pytest.mark.asyncio
async def test_pending_messages_are_recovered(monkeypatch):
    messages = [
        ("3000-0", {"event_uuid": "event-1"}),
        ("3001-0", {"event_uuid": "event-2"}),
    ]

    class FakeRedis:
        async def xautoclaim(self, **kwargs):
            assert kwargs["min_idle_time"] == event_worker.CLAIM_IDLE_TIME
            assert kwargs["count"] == event_worker.BATCH_SIZE
            return "0-0", messages, []

    handle = AsyncMock()

    monkeypatch.setattr(event_worker, "get_redis", lambda: FakeRedis())
    monkeypatch.setattr(event_worker, "handle_message", handle)

    await event_worker.recover_pending_messages()

    assert handle.await_count == 2
    handle.assert_any_await("3000-0", {"event_uuid": "event-1"})
    handle.assert_any_await("3001-0", {"event_uuid": "event-2"})


@pytest.mark.asyncio
async def test_outbox_successful_publish_updates_entry(monkeypatch):
    entry = type("Entry", (), {
        "id": "outbox-1",
        "stream_name": "notification_events",
        "message": {"event_uuid": "event-1"},
        "attempts": 0,
        "status": "PENDING",
        "published_at": None,
        "last_error": "old error",
    })()

    class FakeResult:
        def scalars(self):
            return self

        def all(self):
            return [entry]

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, query):
            return FakeResult()

        async def commit(self):
            pass

    class FakeRedis:
        async def xadd(self, stream, message):
            assert stream == "notification_events"
            return "4000-0"

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        lambda: FakeSession(),
    )
    monkeypatch.setattr(
        outbox_worker,
        "get_redis",
        lambda: FakeRedis(),
    )

    await outbox_worker.publish_pending_events()

    assert entry.status == "PUBLISHED"
    assert entry.attempts == 1
    assert entry.published_at is not None
    assert entry.last_error is None


@pytest.mark.asyncio
async def test_outbox_redis_failure_records_error(monkeypatch):
    entry = type("Entry", (), {
        "id": "outbox-2",
        "stream_name": "notification_events",
        "message": {"event_uuid": "event-2"},
        "attempts": 0,
        "status": "PENDING",
        "published_at": None,
        "last_error": None,
    })()

    class FakeResult:
        def scalars(self):
            return self

        def all(self):
            return [entry]

    class FakeSession:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def execute(self, query):
            return FakeResult()

        async def commit(self):
            pass

        async def rollback(self):
            pass

        async def get(self, model, entry_id):
            return entry

    sessions = []

    def session_factory():
        session = FakeSession()
        sessions.append(session)
        return session

    class FakeRedis:
        async def xadd(self, stream, message):
            raise RedisError("Redis unavailable")

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        session_factory,
    )
    monkeypatch.setattr(
        outbox_worker,
        "get_redis",
        lambda: FakeRedis(),
    )

    await outbox_worker.publish_pending_events()

    assert len(sessions) == 2
    assert entry.attempts == 1
    assert entry.status == "PENDING"
    assert entry.last_error == "Redis unavailable"