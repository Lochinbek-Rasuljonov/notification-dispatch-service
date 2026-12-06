import re

import httpx

import tasks


async def test_api_key_is_required(client):
    r = await client.get("/templates", headers={"X-API-Key": "wrong"})
    assert r.status_code == 401


async def test_duplicate_template_key(client):
    r = await client.post("/templates", json={"template_key": "welcome", "body_template": "x"})
    assert r.status_code == 400


async def test_dispatch_puts_it_on_the_right_queue(client, queued):
    r = await client.post("/dispatch", json={"recipient": "ali@example.com", "channel": "email", "priority": "high", "template_key": "welcome", "context": {"name": "Ali"}})
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "pending" and body["attempts"] == 0
    assert queued == [(body["id"], "high")]

    status = await client.get(f"/status/{body['id']}")
    assert status.json()["recipient"] == "ali@example.com"


async def test_unknown_template(client):
    r = await client.post("/dispatch", json={"recipient": "ali@example.com", "channel": "email", "template_key": "nope"})
    assert r.status_code == 404


async def test_recipient_must_match_channel(client):
    bad = [
        {"recipient": "not-an-email", "channel": "email"},
        {"recipient": "hello", "channel": "sms"},
        {"recipient": "ftp://example.com/hook", "channel": "webhook"},
    ]
    for item in bad:
        r = await client.post("/dispatch", json={**item, "template_key": "welcome"})
        assert r.status_code == 422, item


async def test_webhooks_to_internal_addresses_are_refused(client):
    for url in ["http://127.0.0.1:6379/", "http://localhost/hook", "http://10.0.0.5/hook", "http://169.254.169.254/latest/meta-data"]:
        r = await client.post("/dispatch", json={"recipient": url, "channel": "webhook", "template_key": "welcome"})
        assert r.status_code == 422, url


async def test_queue_outage_does_not_leave_a_stuck_pending_entry(client, monkeypatch):
    def broker_down(log_id, priority):
        raise ConnectionError("Redis is down")

    monkeypatch.setattr(tasks, "enqueue", broker_down)
    r = await client.post("/dispatch", json={"recipient": "ali@example.com", "channel": "email", "template_key": "welcome"})
    assert r.status_code == 503

    log_id = int(re.search(r"notification (\d+)", r.json()["detail"]).group(1))
    status = (await client.get(f"/status/{log_id}")).json()
    assert status["status"] == "failed"
    assert "Redis is down" in status["error_message"]
