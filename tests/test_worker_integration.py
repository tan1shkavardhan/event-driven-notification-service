import json
from uuid import uuid4
from unittest.mock import AsyncMock

import pytest_asyncio
from redis.asyncio import Redis

from app.core.config import settings
from app.workers import event_worker, outbox_worker


@pytest_asyncio.fixture
async def redis_client():
    client = Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
    )

    await client.ping()

    yield client

    await client.aclose()


async def create_test_stream(redis_client, stream, group):
    await redis_client.xgroup_create(
        name=stream,
        groupname=group,
        id="0",
        mkstream=True,
    )


async def cleanup_streams(redis_client, *streams):
    if streams:
        await redis_client.delete(*streams)


async def test_pending_message_recovered_with_xautoclaim(
    redis_client,
    monkeypatch,
):
    stream = f"test:recovery:{uuid4()}"
    group = f"test_group_{uuid4()}"

    await create_test_stream(redis_client, stream, group)

    try:
        message_id = await redis_client.xadd(
            stream,
            {"event_uuid": "event-1"},
        )

        await redis_client.xreadgroup(
            groupname=group,
            consumername="consumer-a",
            streams={stream: ">"},
            count=1,
        )

        monkeypatch.setattr(
            settings,
            "REDIS_STREAM_KEY",
            stream,
        )
        monkeypatch.setattr(event_worker, "CONSUMER_GROUP", group)
        monkeypatch.setattr(event_worker, "CONSUMER_NAME", "consumer-b")
        monkeypatch.setattr(event_worker, "CLAIM_IDLE_TIME", 0)
        monkeypatch.setattr(
            event_worker,
            "get_redis",
            lambda: redis_client,
        )

        handle = AsyncMock()
        monkeypatch.setattr(event_worker, "handle_message", handle)

        await event_worker.recover_pending_messages()

        handle.assert_awaited_once_with(
            message_id,
            {"event_uuid": "event-1"},
        )

        pending = await redis_client.xpending(
            stream,
            group,
        )

        assert pending["pending"] == 1

    finally:
        await cleanup_streams(redis_client, stream)


async def test_failed_message_is_moved_to_real_dlq(
    redis_client,
    monkeypatch,
):
    stream = f"test:events:{uuid4()}"
    dlq = f"test:dlq:{uuid4()}"
    group = f"test_group_{uuid4()}"

    await create_test_stream(redis_client, stream, group)

    try:
        message_id = await redis_client.xadd(
            stream,
            {"event_uuid": "event-2"},
        )

        await redis_client.xreadgroup(
            groupname=group,
            consumername="consumer-a",
            streams={stream: ">"},
            count=1,
        )

        monkeypatch.setattr(
            settings,
            "REDIS_STREAM_KEY",
            stream,
        )
        monkeypatch.setattr(event_worker, "CONSUMER_GROUP", group)
        monkeypatch.setattr(event_worker, "DLQ_STREAM", dlq)
        monkeypatch.setattr(
            event_worker,
            "get_redis",
            lambda: redis_client,
        )

        original_data = {"event_uuid": "event-2"}

        await event_worker.move_to_dlq(
            message_id,
            original_data,
            3,
            "Processing failed",
        )

        dlq_messages = await redis_client.xrange(dlq)

        assert len(dlq_messages) == 1

        _, dlq_data = dlq_messages[0]

        assert dlq_data["original_message_id"] == message_id
        assert dlq_data["attempts"] == "3"
        assert dlq_data["failure_reason"] == "Processing failed"
        assert json.loads(dlq_data["original_data"]) == original_data

        pending = await redis_client.xpending(stream, group)

        assert pending["pending"] == 0

    finally:
        await cleanup_streams(redis_client, stream, dlq)


async def test_outbox_publishes_to_real_redis_stream(
    redis_client,
    monkeypatch,
):
    stream = f"test:outbox:{uuid4()}"

    entry = type(
        "Entry",
        (),
        {
            "id": uuid4(),
            "stream_name": stream,
            "message": {
                "event_uuid": "event-3",
                "tenant_id": "tenant-1",
            },
            "attempts": 0,
            "status": "PENDING",
            "published_at": None,
            "last_error": None,
        },
    )()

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

    monkeypatch.setattr(
        outbox_worker,
        "AsyncSessionLocal",
        lambda: FakeSession(),
    )

    monkeypatch.setattr(
        outbox_worker,
        "get_redis",
        lambda: redis_client,
    )

    try:
        await outbox_worker.publish_pending_events()

        messages = await redis_client.xrange(stream)

        assert len(messages) == 1

        _, published_data = messages[0]

        assert published_data == {
            "event_uuid": "event-3",
            "tenant_id": "tenant-1",
        }

        assert entry.status == "PUBLISHED"
        assert entry.attempts == 1
        assert entry.published_at is not None

    finally:
        await cleanup_streams(redis_client, stream)