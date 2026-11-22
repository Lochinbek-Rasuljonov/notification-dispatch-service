import asyncio

import pytest

import delivery
import tasks
from database import Base, async_session, engine
from models import ChannelType, NotificationLog, NotificationTemplate


async def new_log(client, channel="webhook", recipient="https://example.com/hook"):
    r = await client.post("/dispatch", json={"recipient": recipient, "channel": channel, "template_key": "welcome", "context": {"name": "Ali", "amount": r"C:\new"}})
    assert r.status_code == 202, r.text
    return r.json()["id"]


async def load(log_id):
    async with async_session() as session:
        return await session.get(NotificationLog, log_id)


class Calls(list):
    fail = False


@pytest.fixture
def calls(monkeypatch):
    """Replaces the real senders; set calls.fail to make every send fail."""
    record = Calls()

    async def fake(recipient, subject, body):
        record.append((recipient, subject, body))
        if record.fail:
            raise delivery.DeliveryError("HTTP 500")

    for channel in delivery.SENDERS:
        monkeypatch.setitem(delivery.SENDERS, channel, fake)
    return record


async def test_successful_delivery(client, calls):
    log_id = await new_log(client)
    assert await tasks.process_notification(log_id) == "sent"
    assert calls == [("https://example.com/hook", "Hi Ali", r"Hello Ali, you paid C:\new")]
    entry = await load(log_id)
    assert entry.status.value == "sent" and entry.attempts == 1 and entry.sent_at


async def test_finished_notifications_are_never_sent_twice(client, calls):
    log_id = await new_log(client)
    await tasks.process_notification(log_id)
    assert await tasks.process_notification(log_id) == "skipped"
    assert len(calls) == 1


async def test_failure_retries_then_gives_up(client, calls):
    calls.fail = True
    log_id = await new_log(client)
    assert [await tasks.process_notification(log_id) for _ in range(4)] == ["retry", "retry", "failed", "skipped"]
    entry = await load(log_id)
    assert entry.status.value == "failed" and entry.attempts == 3 and entry.error_message == "HTTP 500"
    assert len(calls) == 3


async def fresh_log() -> int:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with async_session() as session:
        session.add(NotificationTemplate(template_key="welcome", body_template="Hello {{ name }}"))
        entry = NotificationLog(template_key="welcome", recipient="https://example.com/hook", channel=ChannelType.WEBHOOK, context={"name": "Ali"})
        session.add(entry)
        await session.commit()
        return entry.id


def test_celery_task_makes_exactly_three_attempts(calls):
    """Runs the real Celery task (eagerly) and counts how often the webhook is called."""
    calls.fail = True
    log_id = asyncio.run(fresh_log())
    tasks.celery_app.conf.task_always_eager = True
    try:
        tasks.dispatch_notification.apply(args=(log_id,))
    finally:
        tasks.celery_app.conf.task_always_eager = False
    assert len(calls) == 3
    entry = asyncio.run(load(log_id))
    assert entry.status.value == "failed" and entry.attempts == 3


def test_backoff_doubles(monkeypatch):
    monkeypatch.setenv("RETRY_BASE_SECONDS", "30")
    assert [tasks.backoff_seconds(n) for n in range(3)] == [30, 60, 120]
