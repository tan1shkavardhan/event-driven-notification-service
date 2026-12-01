# Event-Driven Notification Management System

A multi-tenant, event-driven notification service built with **FastAPI,
PostgreSQL, SQLAlchemy, Redis Streams, and WebSockets**.

External applications submit events through a REST API. The service
authenticates the source application, validates and stores each event,
publishes it through a transactional outbox to Redis Streams, and
processes it asynchronously into user notifications. Notifications can
then be retrieved and managed through REST endpoints, with best-effort
real-time delivery over WebSockets.

## Key capabilities

-   **Multi-tenant isolation** --- tenants, users, events, preferences,
    and notifications are scoped to the owning application.
-   **Authenticated event ingestion** --- tenant API keys are supplied
    through the `X-API-Key` header.
-   **Idempotent event handling** --- duplicate event IDs within the
    same tenant are rejected.
-   **Transactional outbox** --- event persistence and outbox creation
    occur in the same database transaction.
-   **Asynchronous processing** --- Redis Streams consumer groups
    decouple ingestion from event processing.
-   **Reliable worker behavior** --- pending-message recovery, retries,
    acknowledgements, and a dead-letter stream.
-   **Template-based notification generation** --- event payload values
    are rendered into tenant-specific templates.
-   **User preferences** --- users can enable or disable notification
    channels.
-   **Notification APIs** --- list notifications, check unread counts,
    and mark notifications as read.
-   **Real-time delivery** --- WebSocket connections are authenticated
    using short-lived, single-use Redis tickets.
-   **Concurrency protection** --- database constraints and
    conflict-safe inserts protect event and notification idempotency.

## Architecture

``` text
External Applications
        |
        | POST /api/v1/events
        | X-API-Key
        v
 FastAPI Event API
        |
        | Authenticate tenant
        | Validate event
        | Check idempotency
        v
 PostgreSQL
   |          |
   | Event    | Event Outbox
   |          |
   +----------+
        |
        v
 Outbox Worker
        |
        | Publish
        v
 Redis Streams
        |
        v
 Event Worker
        |
        | Resolve recipients
        | Load templates/preferences
        | Generate notifications
        v
 PostgreSQL Notifications
        |
        +----------------------+
        |                      |
        v                      v
 REST Notification API    Redis Pub/Sub
                               |
                               v
                         WebSocket Clients
```

PostgreSQL is the persistent source of truth. Redis Streams provides
asynchronous event transport, while Redis Pub/Sub is used for
best-effort real-time notification delivery.

## Technology stack

  Component             Technology
  --------------------- --------------------------------
  API                   FastAPI
  Language              Python 3.12
  Database              PostgreSQL
  ORM                   SQLAlchemy 2.x (async)
  Database driver       asyncpg
  Migrations            Alembic
  Event queue           Redis Streams
  Real-time transport   WebSockets and Redis Pub/Sub
  Validation/settings   Pydantic and pydantic-settings
  Automated tests       pytest, pytest-asyncio, HTTPX

## Project structure

``` text
.
├── app/
│   ├── api/
│   │   └── v1/              # Event, notification, and WebSocket APIs
│   ├── core/                # Configuration, security, Redis lifecycle
│   ├── db/                  # Async database engine and sessions
│   ├── delivery/            # Real-time delivery subscriber
│   ├── events/              # Event-related components
│   ├── models/              # SQLAlchemy models
│   ├── repositories/        # Data-access layer
│   ├── schemas/             # Pydantic request/response schemas
│   ├── services/            # Notification and stream services
│   ├── websocket/           # WebSocket connection manager
│   └── workers/             # Outbox and event workers
├── migrations/
│   └── versions/            # Alembic migration history
├── scripts/                 # Development and diagnostic scripts
├── tests/                   # API, engine, security, worker, and reliability tests
├── .env.example
├── alembic.ini
├── pytest.ini
└── requirements.txt
```

## Prerequisites

-   Python 3.12
-   PostgreSQL
-   Redis
-   Git

The application configuration in `.env.example` uses PostgreSQL on
`localhost:5432` and Redis on `localhost:6379` by default. Adjust these
values for your environment.

## Local setup

### 1. Clone the repository

``` bash
git clone https://github.com/tan1shkavardhan/event-driven-notification-service.git
cd event-driven-notification-service
```

### 2. Create and activate a virtual environment

**Windows PowerShell**

``` powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**macOS/Linux**

``` bash
python3 -m venv venv
source venv/bin/activate
```

### 3. Install dependencies

``` bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env`:

**Windows PowerShell**

``` powershell
Copy-Item .env.example .env
```

**macOS/Linux**

``` bash
cp .env.example .env
```

Update `DATABASE_URL` with your PostgreSQL credentials and confirm
`REDIS_URL` points to your Redis instance.

Example configuration:

``` env
APP_NAME=Event-Driven Notification Service
DEBUG=True
DATABASE_URL=postgresql+asyncpg://postgres:YOUR_PASSWORD@localhost:5432/notification_db
REDIS_URL=redis://localhost:6379/0
REDIS_STREAM_KEY=notification_events
```

Use your own local credentials. Never commit `.env` or production
secrets.

### 5. Create the database

Create a PostgreSQL database named `notification_db` (or use the
database name configured in `DATABASE_URL`).

### 6. Apply database migrations

``` bash
alembic upgrade head
```

### 7. Start the API

``` bash
uvicorn app.main:app --reload
```

The API will be available at:

-   `http://127.0.0.1:8000`
-   Interactive API documentation: `http://127.0.0.1:8000/docs`

Redis and PostgreSQL must be running. The outbox and event worker
processes must also be running for asynchronous event processing; start
them using the worker process entrypoints configured in the application.

## API overview

All versioned REST endpoints use the `/api/v1` prefix.

  ------------------------------------------------------------------------------------------------
  Method                  Endpoint                                         Purpose
  ----------------------- ------------------------------------------------ -----------------------
  `POST`                  `/api/v1/events`                                 Submit an event for
                                                                           asynchronous processing

  `GET`                   `/api/v1/notifications`                          Retrieve notifications
                                                                           for the authenticated
                                                                           tenant user

  `GET`                   `/api/v1/notifications/unread-count`             Get the unread
                                                                           notification count

  `PATCH`                 `/api/v1/notifications/{notification_id}/read`   Mark one notification
                                                                           as read

  `PATCH`                 `/api/v1/notifications/read-all`                 Mark all of the user's
                                                                           notifications as read

  `GET`                   `/api/v1/notifications/preferences`              Retrieve notification
                                                                           preferences

  `PUT`                   `/api/v1/notifications/preferences`              Create or update
                                                                           notification
                                                                           preferences

  `POST`                  `/api/v1/notifications/ws-ticket`                Issue a short-lived
                                                                           WebSocket
                                                                           authentication ticket

  `WS`                    `/api/v1/notifications/ws?ticket=...`            Establish an
                                                                           authenticated WebSocket
                                                                           connection
  ------------------------------------------------------------------------------------------------

### Event ingestion

Submit events using the tenant API key in the `X-API-Key` header.

Example request body:

``` json
{
  "event_id": "assignment-published-001",
  "event_type": "assignment.published",
  "payload": {
    "recipient_ids": ["student_101", "student_102"],
    "assignment_title": "Database Systems Assignment",
    "course": "Database Management Systems",
    "due_date": "2026-12-15"
  }
}
```

A successfully accepted event returns HTTP `202 Accepted`. Reusing an
event ID within the same tenant returns HTTP `409 Conflict`. Missing or
invalid API credentials are rejected.

The notification engine uses the event type to locate an active tenant
template and uses `recipient_ids` to resolve active users within that
tenant. Notification preferences are evaluated before notifications are
created.

### Notification access

Notification endpoints require tenant authentication and the external
user identity header `X-External-User-ID`. The service resolves that
identity within the authenticated tenant; an external user ID belonging
to another tenant cannot be used to access its data.

### WebSocket authentication

First request a WebSocket ticket through the ticket endpoint using the
supported API authentication and user identity. Connect using the
returned short-lived ticket. Tickets expire after 60 seconds and are
single-use. Do not put tenant API keys in WebSocket URLs.

## Running tests

Run the complete automated test suite:

``` bash
pytest -v
```

The project's Phase 9 verification completed with:

``` text
68 passed, 1 warning
```

The suite covers:

-   Event and notification APIs
-   Notification engine behavior
-   Tenant data integrity and tenant isolation
-   WebSocket authentication, connection management, and delivery
-   Worker retries, pending-message recovery, and dead-letter handling
-   Outbox processing
-   Concurrent ingestion and notification idempotency

Additional checks:

``` bash
python -m compileall app
alembic current
alembic check
```

The recorded migration state was `1f306a3abf92 (head)`, and
`alembic check` reported no new upgrade operations.

## Reliability and design notes

-   **At-least-once stream processing:** Redis Stream messages may be
    delivered more than once. Database uniqueness constraints and
    conflict-safe notification inserts make processing idempotent.
-   **Outbox publishing:** The outbox decouples the database transaction
    from Redis publication. Workers claim records using database row
    locking to avoid concurrent duplicate claims.
-   **Retries and dead letters:** Failed event processing is retried.
    Messages that exceed the configured attempt limit are moved to the
    dead-letter stream.
-   **Real-time delivery is best effort:** Notifications are committed
    to PostgreSQL before real-time publication. If Redis Pub/Sub
    delivery fails after the database commit, the notification remains
    available through the REST API, but WebSocket delivery is not
    durably retried.

## Production deployment considerations

This repository represents the implemented application and its automated
verification; it is not a complete production deployment package. Before
production use, configure and validate:

-   Secret management and rotation for tenant API keys and database
    credentials
-   HTTPS/WSS, WebSocket origin validation, and connection limits
-   PostgreSQL backups, connection pooling, and operational monitoring
-   Redis authentication, persistence, resource limits, and monitoring
-   Pinned dependency versions and vulnerability scanning
-   Process supervision and health monitoring for API and worker
    processes
-   Durable retry/replay for real-time delivery if guaranteed WebSocket
    delivery is required

## Current status

The implementation roadmap through Phase 9 (testing, reliability,
concurrency, and application hardening) has been completed. The latest
recorded automated test run passed **68 tests**, with one Starlette
deprecation warning.

## License

No license has been specified yet. Add a `LICENSE` file before
presenting this repository as open source for reuse.
