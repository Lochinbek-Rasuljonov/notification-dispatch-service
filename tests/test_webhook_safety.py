"""A webhook must not reach the service's own network, even if its DNS record changes."""
import asyncio

import pytest

import delivery


@pytest.fixture
async def internal_server():
    """Something private on localhost. Records every request it gets."""
    requests = []

    async def handle(reader, writer):
        if data := await reader.read(1000):
            requests.append(data)
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    async with server:
        yield server.sockets[0].getsockname()[1], requests


async def test_host_that_became_private_after_the_check_is_refused(internal_server, monkeypatch):
    """The check in /dispatch saw a public address, but the name points inside by now."""
    port, requests = internal_server
    monkeypatch.setattr("safety.check_webhook_url", lambda url: None)
    monkeypatch.setattr(delivery, "check_webhook_url", lambda url: None, raising=False)

    with pytest.raises(delivery.DeliveryError, match="private"):
        await delivery.send_webhook(f"http://localhost:{port}/hook", "Hi", "Hello")
    assert requests == []


async def test_private_webhooks_can_be_allowed(internal_server, monkeypatch):
    port, requests = internal_server
    monkeypatch.setenv("ALLOW_PRIVATE_WEBHOOKS", "1")
    await delivery.send_webhook(f"http://localhost:{port}/hook", "Hi", "Hello")
    assert len(requests) == 1
