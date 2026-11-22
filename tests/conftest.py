import os
import sys
from pathlib import Path

# Configure the app for tests before it is imported
os.environ.setdefault("DATABASE_URL", os.getenv("TEST_DATABASE_URL", "postgresql+asyncpg://postgres:postgres@localhost:5432/notifications_test"))
os.environ.setdefault("REDIS_URL", os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15"))
os.environ["DB_NULLPOOL"] = "1"
os.environ["API_KEY"] = "test-key"
os.environ["RETRY_BASE_SECONDS"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402
import pytest  # noqa: E402

import tasks  # noqa: E402
from database import Base, engine  # noqa: E402
from main import app, lifespan  # noqa: E402

KEY = {"X-API-Key": "test-key"}


@pytest.fixture
def queued(monkeypatch):
    """Records what the API puts on the queues instead of sending it to Redis."""
    sent = []
    monkeypatch.setattr(tasks, "enqueue", lambda log_id, priority: sent.append((log_id, priority)))
    return sent


@pytest.fixture
async def client(queued):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    async with lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=KEY) as c:
            r = await c.post("/templates", json={"template_key": "welcome", "subject_template": "Hi {{ name }}", "body_template": "Hello {{ name }}, you paid {{ amount }}"})
            assert r.status_code == 201, r.text
            yield c
