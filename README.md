# Notification Dispatch Service

A unified notification dispatch microservice built with FastAPI, Redis, and Celery, designed for template-based priority notification delivery (Email, SMS, Webhooks) with exponential backoff retries.

## Features
- **Template Engine**: Dynamically compiles message subjects and bodies using placeholders (e.g. `{{ username }}`, `{{ amount }}`) stored inside PostgreSQL.
- **Priority Routing**: Automatically routes notifications into separate Celery queues (`high`, `medium`, `low`) based on delivery urgency.
- **Webhook Delivery & Retries**: Delivers actual JSON payloads via HTTP POST requests to recipient webhook URLs with connection time limits.
- **Exponential Backoff**: Tasks that fail during dispatch (e.g., recipient API returns a 5xx error or mail server timeout) are automatically queued for retries with exponential delay (`30 * 2^retry_count` seconds).
- **Delivery Log System**: Tracks audit logs of all notifications with status updates (`pending`, `processing`, `sent`, `failed`) and exact error messages.

## System Architecture
```
                  +---------------------+
                  |   API Gateway /     |
                  |   FastAPI Dispatch  |
                  +----------+----------+
                             |
       +---------------------+---------------------+
       |                     |                     |
       v                     v                     v
+------+------+       +------+------+       +------+------+
| High Queue  |       | Medium Queue|       |  Low Queue  |
+------+------+       +------+------+       +------+------+
       |                     |                     |
       v                     v                     v
+------+------+       +------+------+       +------+------+
| High Worker |       |Medium Worker|       | Low Worker  |
+------+------+       +------+------+       +------+------+
       |                     |                     |
       +---------------------+---------------------+
                             |
                             v
               +-------------+-------------+
               |  Delivery: Webhook/SMTP/  |
               |  SMS Gateway Providers    |
               +---------------------------+
```

## API Endpoints
- `POST /templates`: Creates a template with placeholders.
- `GET /templates`: Lists all registered templates.
- `POST /dispatch`: Enqueues a notification into the Celery priority queue.
- `GET /status/{log_id}`: Retrieves delivery logs and current status.

## Local Setup & Deployment

1. Clone the repository:
   ```bash
   git clone https://github.com/Lochinbek-Rasuljonov/notification-dispatch-service.git
   cd notification-dispatch-service
   ```

2. Spin up containers:
   ```bash
   docker-compose up --build -d
   ```

   This launches:
   - PostgreSQL on port `5433`
   - Redis on port `6380`
   - FastAPI application on port `8001`
   - Celery workers (three separate workers listening on the `high`, `medium`, and `low` queues respectively).
