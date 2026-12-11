# Notification Dispatch Service

[![tests](https://github.com/Lochinbek-Rasuljonov/notification-dispatch-service/actions/workflows/tests.yml/badge.svg)](https://github.com/Lochinbek-Rasuljonov/notification-dispatch-service/actions/workflows/tests.yml)

A small service that sends notifications from templates over email, SMS and webhooks. It is built with FastAPI, async SQLAlchemy 2.0, PostgreSQL, Redis and Celery.

## How it works

- **Templates.** Templates are stored in PostgreSQL with placeholders like `{{ name }}`. Values are inserted as plain text, so characters such as `\` or `$` can't break the output.
- **Priority queues.** Every notification goes to the `high`, `medium` or `low` Celery queue. Each queue has its own worker, so urgent messages never wait behind bulk ones.
- **Retries with backoff.** A failed delivery is retried after 30 s, then 60 s (the delay doubles each time), up to 3 attempts in total. The attempt count lives in the database and there is exactly one place that schedules a retry, so a message is never sent more times than allowed. A finished notification is never sent again, even if its task runs twice.
- **Delivery log.** Every notification has a status (`pending`, `processing`, `sent`, `failed`), its attempt count and the last error.
- **Queue outages.** If Redis can't take the job, `/dispatch` answers `503` and the entry is marked `failed` with the reason, so nothing waits in `pending` forever.
- **Channels.**
  - Webhooks get a JSON `POST`.
  - Email is sent through any SMTP server set in `SMTP_HOST`.
  - SMS is sent to an HTTP gateway set in `SMS_GATEWAY_URL`.
  - When SMTP or the SMS gateway isn't configured, the message is written to the worker log instead, which is handy for local development.
- **Safety.** Every endpoint needs the `X-API-Key` header. Webhook URLs that point to private or local addresses (such as `localhost`, `10.x.x.x` or cloud metadata) are refused when the request comes in. When the webhook is sent, the address the connection really goes to is checked ([httpx-secure](https://pypi.org/project/httpx-secure/)), so changing the DNS record in between doesn't help. A test covers this.

## API

All endpoints except `/health` need `X-API-Key`.

| Method | Path | What it does |
|---|---|---|
| `POST` | `/templates` | Create a template |
| `GET` | `/templates` | List templates |
| `POST` | `/dispatch` | Queue a notification and return its log entry (`202`) |
| `GET` | `/status/{id}` | Status, attempts and last error of a notification |
| `GET` | `/health` | Health check |

Example:

```bash
curl -X POST localhost:8001/templates -H 'X-API-Key: change-me' -H 'Content-Type: application/json' \
  -d '{"template_key": "payment", "subject_template": "Payment received", "body_template": "Hi {{ name }}, we got {{ amount }}."}'

curl -X POST localhost:8001/dispatch -H 'X-API-Key: change-me' -H 'Content-Type: application/json' \
  -d '{"recipient": "ali@example.com", "channel": "email", "priority": "high", "template_key": "payment", "context": {"name": "Ali", "amount": "$20"}}'
```

## Run it

```bash
git clone https://github.com/Lochinbek-Rasuljonov/notification-dispatch-service.git
cd notification-dispatch-service
cp .env.example .env   # set API_KEY, and SMTP or SMS settings if you have them
docker compose up --build
```

This starts PostgreSQL (port 5433), Redis, the API on port 8001 and three workers, one per queue.

## Tests

```bash
pip install -r requirements-dev.txt
TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/notifications_test \
TEST_REDIS_URL=redis://localhost:6379/15 pytest
```

The tests cover template rendering, validation, the API key, the SSRF guard, the retry rules and a queue outage. One test runs the real Celery task and checks that a failing webhook is called exactly 3 times. GitHub Actions runs them on every push.

## Project layout

```
main.py       API routes
tasks.py      Celery task: one delivery attempt and the retry schedule
delivery.py   Template rendering and the email, SMS and webhook senders
safety.py     Webhook URL check against private addresses
models.py     Templates and the delivery log
schemas.py    Request and response models
tests/        Tests
```

## License

MIT
