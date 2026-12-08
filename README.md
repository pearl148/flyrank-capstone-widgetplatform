# flyrank-capstone-widgetplatform
# Embeddable Widget & Lead-Capture Platform

A customer defines a widget (signup form, CTA, popover), pastes **one `<script>` line** into any
website, and visitors' submissions come back to a hardened public API: validated, rate limited,
spam filtered, enriched with location data, stored, and shown in an owner dashboard.

Built for the FlyRank Backend Track capstone with Python, FastAPI and PostgreSQL.

## How it works

```
 Widget owner (authenticated)                Customer website (any origin)            Visitor
 ----------------------------                -----------------------------            -------
 POST /login  --> JWT                        <script src=".../widget.v4.js?id=abc">
 POST /widgets  (tenant-scoped)                      |                                    |
 GET  /widgets/{id}/embed --> snippet                v                                    |
 GET  /dashboard/*  <---------+              GET /widget.v4.js   (public, immutable)      |
                              |              GET /widgets/abc/config (public, 60 s cache) |
                              |                      |                                    |
                              |                      +------ renders the form ----------->|
                              |                                                           |
                              |                 POST /submissions  (public, CORS)  <------+
                              |                      |
                              |        +-------------v--------------+
                              |        | 1. per-IP rate limit  -> 429 if flooded
                              |        | 2. honeypot           -> silently dropped
                              |        | 3. widget lookup      -> 404 if unknown
                              |        | 4. Idempotency-Key    -> replay returns original
                              |        | 5. per-widget limit   -> 429
                              |        | 6. validate vs widget fields -> 422, never 500
                              |        | 7. geo: provider A -> provider B -> store anyway
                              |        | 8. INSERT (unique key settles races)
                              |        | 9. confirmation email AFTER the response; may fail
                              |        +-------------+--------------+
                              |                      v
                              +------------- PostgreSQL (tenant-isolated)
```

Code is split into three layers:

| Layer | Files | Rule |
|---|---|---|
| HTTP | `auth.py` `widgets.py` `public.py` `submissions.py` `dashboard.py` `main.py` | Parse the request, call a service, shape the response |
| Logic | `services.py` `errors.py` | Business rules. No FastAPI, no SQL. Raises domain errors |
| Data | `repositories.py` `models.py` `database.py` | All queries live here. Tenant filters sit inside the queries |

## Quick start (Docker)

Requires Docker with Compose v2. No other setup.

```bash
git clone https://github.com/pearl148/flyrank-capstone-widgetplatform.git
cd flyrank-capstone-widgetplatform
docker compose up --build
```

On start the API applies the migrations, seeds demo data (safe to repeat) and starts serving.

| What | Where |
|---|---|
| API and interactive docs | http://localhost:8000/docs |
| Customer site (the widget on a **different origin**) | http://localhost:5500 |
| Mock geo providers (toggle them for the fallback proof) | http://localhost:9001 |

**Demo login:** `demo@example.com` / `demo-password-123`. The demo widget has the fixed id
`demo-widget`, so the test page keeps working after any reset.

Optional: copy `.env.example` to `.env` to override settings (for example a fixed `SECRET_KEY`).
Without one, a temporary secret is generated at start-up and existing tokens stop working after a restart.

Stop with `Ctrl+C`. Wipe all data with `docker compose down -v`.

## Run without Docker (SQLite)

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then set SECRET_KEY
alembic upgrade head        # create the schema
python seed.py              # demo tenant, widget "demo-widget", sample submissions
python -m uvicorn main:app --reload
# in another terminal, serve the customer site on a second origin:
cd testsite && python -m http.server 5500
```

## Try it

```bash
B=http://localhost:8000

# 1. Log in as the demo owner and keep only the token
TOKEN=$(curl -s -X POST $B/login -H "Content-Type: application/json" \
  -d '{"email":"demo@example.com","password":"demo-password-123"}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")

# 2. Submit as an anonymous visitor from another origin
curl -i -X POST $B/submissions -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{"widget_id":"demo-widget","data":{"fullName":"Ada Lovelace","email":"ada@example.com"}}'

# 3. See it in the dashboard
curl -s "$B/dashboard/submissions?limit=3" -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
curl -s "$B/dashboard/stats" -H "Authorization: Bearer $TOKEN" | python3 -m json.tool
```

## Verifying the acceptance probes

Commands assume the Docker setup, `B=http://localhost:8000` and `TOKEN` from above. The rate limit is
10 requests per 10 seconds per IP in Docker (60 s when run without Docker), so wait a few seconds between probes.

| # | Probe | How |
|---|---|---|
| 1 | Cross-origin submission, visible in dashboard | Open http://localhost:5500, submit the form, then call `GET /dashboard/submissions` |
| 2 | Bad and oversized payloads | `curl -i -X POST $B/submissions -H "Content-Type: application/json" -d '{bad'` gives **422**. A body over 10 KB gives **413**. Both are JSON, never 500 |
| 3 | Burst | `for i in $(seq 1 15); do curl -s -o /dev/null -w "%{http_code}\n" -X POST $B/submissions -H "Content-Type: application/json" -d '{"widget_id":"demo-widget","data":{"fullName":"A B","email":"a@b.com"}}'; done \| sort \| uniq -c` shows **10 x 201, 5 x 429**. `/health` still answers. After the window passes (10 s), a normal request returns 201 again |
| 4 | Geo fallback | `curl -X POST localhost:9001/toggle/a/down`, submit: row has provider **B**'s country (`MockLand-B`). Also `toggle/b/down`: submission still **201**, country and city empty. Reset with `toggle/a/up` and `toggle/b/up`. Check rows via `/dashboard/submissions` |
| 5 | Failing email | `EMAIL_FORCE_FAIL=true docker compose up -d api`, submit: **201** and the row is stored. `docker compose logs api \| grep -E "Email attempt\|ALERT"` shows 3 retries then an `ALERT` line |
| 6 | Honeypot | Add `"website":"http://spam.example"` to the body: response looks like a success (`"id":0`) but nothing is stored |

Run the automated versions with `python -m pytest -q` (24 tests, one or more per probe).
They use a throwaway SQLite database and set their own environment. Set `TEST_DATABASE_URL`
to run them against another database such as the Compose Postgres.

## API

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST | `/signup` | no | Create a tenant and its user, returns a token (201). 409 if the email exists |
| POST | `/login` | no | Returns a bearer token. Same 401 for wrong email and wrong password |
| GET | `/me` | bearer | Current user and tenant |
| POST | `/widgets` | bearer | Create a widget (201). Fields: `type`, `title`, `description`, `fields`, `button_text`, `display_options` |
| GET | `/widgets` | bearer | List the tenant's widgets |
| GET / PUT / DELETE | `/widgets/{id}` | bearer | Read, partially update (bumps `version`), delete (also deletes its submissions) |
| GET | `/widgets/{id}/embed` | bearer | The `<script>` snippet to paste |
| GET | `/widget.{version}.js` | no | Versioned bundle, `Cache-Control: public, max-age=31536000, immutable` |
| GET | `/widgets/{public_id}/config` | no | Minimal render config, `Cache-Control: public, max-age=60` |
| POST | `/submissions` | no, CORS | Visitor submission. Optional `Idempotency-Key` header (max 64 chars) |
| GET | `/dashboard/submissions` | bearer | Paginated (`limit` 1-100, `offset`), optional `widget=<public_id>` |
| GET | `/dashboard/stats` | bearer | Counts by day, by widget and by country (`days` 1-365) |
| GET | `/health` | no | Liveness |

`POST /submissions` body: `{"widget_id": "<public_id>", "data": {...fields...}, "website": ""}`.
Responses: **201** `{"id","status"}`, **404** unknown widget, **413** over 10 KB, **422** invalid,
**429** rate limited (with `Retry-After`). All errors are `{"detail": "..."}` except FastAPI's own
422 for a malformed body, whose `detail` is a list.

## Configuration

See `.env.example` for every variable. The main ones:

| Variable | Meaning |
|---|---|
| `SECRET_KEY` | JWT signing key (required locally; generated at start-up in Docker if empty) |
| `BASE_URL` | Public API address, used in the embed snippet |
| `DATABASE_URL` | Default is a SQLite file; Docker uses Postgres |
| `RATE_LIMIT_IP_MAX` / `RATE_LIMIT_WIDGET_MAX` / `RATE_LIMIT_WINDOW_SECONDS` | Sliding-window limits |
| `GEO_A_URL` / `GEO_B_URL` / `GEO_TIMEOUT_SECONDS` | Geo providers, tried in order, 2 s timeout each |
| `GEO_DEV_IP_OVERRIDE` | Local testing only: treat every visitor as this public IP |
| `EMAIL_FORCE_FAIL` / `EMAIL_MAX_ATTEMPTS` / `EMAIL_BACKOFF_SECONDS` | Fake email sender, retries with exponential backoff |

## Design decisions

- **Tenant isolation lives in the query.** `get_owned_widget` filters on `tenant_id` inside the SQL, so an
  ownership check cannot be forgotten after the fetch. `Submission` carries its own `tenant_id` for the same
  reason. Another tenant's widget is a **404**, not a 403, so ids cannot be probed.
- **Public ids are random.** Public URLs use `public_id` (`secrets.token_urlsafe`), never the integer id.
- **Two cache lifetimes.** The script is versioned in its URL (`widget.v4.js`), so it can be cached for a year;
  releasing `v5` never changes `v4`. The config changes when an owner edits, so it is cached for 60 seconds.
- **CORS is wide only where it must be.** Origin `*`, but only GET/POST/OPTIONS and no `Authorization` header, with
  credentials off. Owner endpoints use bearer tokens and are not callable from other sites' scripts.
- **Degrade, never fail.** `enrich()` never raises: provider errors, timeouts and bad data all end in "no geo".
  The confirmation email is queued after the response and retried independently.
- **Idempotency is enforced by the database.** A unique constraint on `(widget_id, idempotency_key)` decides
  simultaneous duplicates. The lookup before the insert is only a shortcut.
- **The honeypot looks like success.** A bot receives a normal-shaped response so it cannot tell it was caught.
- **Errors never reveal accounts.** Wrong email and wrong password return the same 401.
- **Schema changes are migrations** (Alembic), never `create_all()`.

## Limitations

- Rate limiter state is in memory and per process: it resets on restart and is not shared between workers.
  Production would use Redis.
- The confirmation email is a logging fake, sent through FastAPI `BackgroundTasks`. A restart during retries
  loses the pending email. Production would use a real provider and a durable job queue.
- The 10 KB body limit reads the `Content-Length` header. A proxy should enforce it as well.
- The client IP is `request.client.host`. `X-Forwarded-For` is deliberately **not** trusted, so behind a proxy all
  visitors would share the proxy's address until it is configured as a trusted hop.
- The free ip-api.com tier is HTTP only and limited to 45 requests per minute. Docker uses mock providers.
- Tokens last 60 minutes with no refresh or revocation. Config edits take up to 60 seconds to reach visitors.
  Customers who pasted an older snippet stay on that bundle version until they update it.
- Submission data is stored as JSON and shown to the owner. This is a lead-capture tool: do not use `password`
  fields in widgets.
- Stats count by UTC day.
- The Compose database credentials are for local use only. The database port is not published.

## Project layout

```
main.py  auth.py  widgets.py  public.py  submissions.py  dashboard.py   HTTP layer
services.py  errors.py                                                   logic layer
repositories.py  models.py  database.py                                  data layer
security.py  validation.py  geo.py  notifications.py  ratelimit.py       helpers
migrations/            Alembic migrations (schema history)
static/widget.v4.js    the embeddable script (older versions stay in place)
testsite/index.html    the "customer website" for the second-origin test
tools/mock_geo.py      mock geo providers with an up/down switch
tests/                 acceptance tests mirroring the probes
seed.py                demo tenant, widget and sample submissions
Dockerfile  docker-compose.yml  docker-entrypoint.sh
EVIDENCE.md  BUILDLOG.md  capstone.yaml  .env.example  LICENSE
```

## License

MIT. See `LICENSE`.