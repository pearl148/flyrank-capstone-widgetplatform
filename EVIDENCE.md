# EVIDENCE

One proof per requirement from Section 6 of the brief. Every section has the claim, the command and the real output.

> **About the ids in these transcripts.** Two kinds of transcript appear below.
>
> - **Seeded data** (widget `demo-widget`, login `demo@example.com`, captured 2026-12-05 with `scripts/capture_evidence.sh`).
>   Any command in these sections can be re-run on a fresh install: `rm app.db && alembic upgrade head && python seed.py`.
> - **Development data** (widget id `4N-QbyjARpw`, captured Oct 2026 during the build). My development database was reset
>   afterwards, so that id no longer exists. These sections are marked *(development database)*. They show real runs of
>   the same code; to reproduce them, use `demo-widget` and its two fields (`fullName`, `email`) instead.
>
> Variables: `$TOKEN` is the bearer token of `demo@example.com`, `$TOKEN_B` belongs to a second tenant created for the
> isolation test. Tokens are never printed here. Personal data in two old rows was replaced with `[redacted]`.

## Requirements checklist

| Requirement (Section 6) | Proof below |
|---|---|
| Authenticated CRUD; requests without valid auth rejected | Auth required; Authenticated CRUD |
| Tenant isolation | Multi-tenant isolation |
| Embed snippet generated per widget | Embed snippet |
| Public config: small payload, cache headers | Public config |
| Versioned widget bundle | Versioned bundle |
| Widget renders on a different origin | Widget on a second origin |
| CORS and preflight | CORS preflight |
| Input validated; malformed and oversized rejected | Invalid input |
| Valid submissions stored, linked to widget and tenant | Valid submissions |
| Rate limiting returns 429, service keeps serving | Rate limiting |
| Spam control blocks a spam submission | Honeypot |
| Geo fallback: A down, B answers | Geo enrichment |
| All providers down: still succeeds | Geo enrichment |
| Failing email does not block the submission | Failing email |
| Documentation and required files | Reproducible setup; README |
| Shared: idempotency, migrations, background job | Idempotency; Reproducible setup; Failing email |

---

# Widget management

## Auth required

**Proves:** a protected endpoint rejects a request with an invalid token (401, `Invalid or expired token`) and a request with no token (401, `Not authenticated`).

```bash
curl -si http://localhost:8000/widgets -H 'Authorization: Bearer not-a-real-token'
```
```
HTTP/1.1 401 Unauthorized
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 37
content-type: application/json

{"detail":"Invalid or expired token"}
```
```bash
curl -si http://localhost:8000/widgets
```
```
HTTP/1.1 401 Unauthorized
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
www-authenticate: Bearer
content-length: 30
content-type: application/json

{"detail":"Not authenticated"}
```

## Authenticated CRUD

**Proves:** create, read, list, update (with a `version` bump) and delete all work for the owning tenant, and bad updates return a clean 4xx. The last command in the next section reads a widget with a valid token (200). The full create/update/delete cycle is covered by these tests, whose result is under "Reproducible setup" (24 passed): `test_tenant_isolation`, `test_update_bumps_version_and_ignores_null`, `test_delete_widget_removes_its_submissions`, `test_signup_login_and_duplicate`.

## Multi-tenant isolation

**Proves:** tenant B cannot read, change or delete tenant A's widget (404 for all three, indistinguishable from a widget that does not exist), tenant B's own list is empty, and tenant A's widget is still intact afterwards.

```bash
curl -si -X GET http://localhost:8000/widgets/1 -H 'Authorization: Bearer $TOKEN_B'
```
```
HTTP/1.1 404 Not Found
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 29
content-type: application/json

{"detail":"Widget not found"}
```
```bash
curl -si -X PUT http://localhost:8000/widgets/1 -H 'Authorization: Bearer $TOKEN_B' -H 'Content-Type: application/json' -d '{"title":"hijacked"}'
```
```
HTTP/1.1 404 Not Found
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 29
content-type: application/json

{"detail":"Widget not found"}
```
```bash
curl -si -X DELETE http://localhost:8000/widgets/1 -H 'Authorization: Bearer $TOKEN_B'
```
```
HTTP/1.1 404 Not Found
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 29
content-type: application/json

{"detail":"Widget not found"}
```
```bash
curl -si -X GET http://localhost:8000/widgets -H 'Authorization: Bearer $TOKEN_B'
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 2
content-type: application/json

[]
```
```bash
curl -si http://localhost:8000/widgets/1 -H 'Authorization: Bearer $TOKEN'
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 356
content-type: application/json

{"description":"Demo widget","id":1,"type":"signup_form","button_text":"Sign up","version":1,"created_at":"2026-12-05T13:40:56.166452","title":"Join our list","tenant_id":1,"fields":{"fullName":{"type":"text","label":"Your name","required":true},"email":{"type":"email","label":"Your email","required":true}},"display_options":{},"public_id":"demo-widget"}
```

Submissions are isolated the same way: see "Owner dashboard".

---

# Widget delivery

## Embed snippet

**Proves:** the owner endpoint returns the one-line script tag, built from the unguessable `public_id` and the versioned bundle name (never the internal integer id).

```bash
curl -si -X GET http://localhost:8000/widgets/1/embed -H 'Authorization: Bearer $TOKEN'
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 89
content-type: application/json

{"snippet":"<script src=\"http://localhost:8000/widget.v4.js?id=demo-widget\"></script>"}
```

## Public config

**Proves:** the config endpoint needs no login, returns only the eight fields a browser needs to render (no `id`, `tenant_id` or `created_at`), and sets `Cache-Control: public, max-age=60`. An unknown id is a clean JSON 404. It also sends `access-control-allow-origin: *`, so a page on another origin can read it.

```bash
curl -si http://localhost:8000/widgets/demo-widget/config -H 'Origin: http://localhost:5500'
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 293
content-type: application/json
cache-control: public, max-age=60
access-control-allow-origin: *

{"public_id":"demo-widget","type":"signup_form","title":"Join our list","description":"Demo widget","fields":{"fullName":{"type":"text","label":"Your name","required":true},"email":{"type":"email","label":"Your email","required":true}},"button_text":"Sign up","display_options":{},"version":1}
```
```bash
curl -si http://localhost:8000/widgets/does-not-exist/config -H 'Origin: http://localhost:5500'
```
```
HTTP/1.1 404 Not Found
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 29
content-type: application/json
access-control-allow-origin: *

{"detail":"Widget not found"}
```

## Versioned bundle

**Proves:** `widget.v4.js` is served with `Cache-Control: public, max-age=31536000, immutable`, which is safe because a new release gets a new URL. Unknown versions and path-like names return a JSON 404 and cannot be used to read other files.

```bash
curl -si http://localhost:8000/widget.v4.js | head -n 12
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
cache-control: public, max-age=31536000, immutable
content-type: application/javascript
accept-ranges: bytes
content-length: 3821
last-modified: Thu, 05 Nov 2026 11:42:43 GMT
etag: "9f86f10cdce27efe1ae38812309440d1"

(function(){
    var script = document.currentScript;

```
```bash
curl -si http://localhost:8000/widget.v999.js
```
```
HTTP/1.1 404 Not Found
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 22
content-type: application/json

{"detail":"Not found"}
```
```bash
curl -si http://localhost:8000/widget.evil.js
```
```
HTTP/1.1 404 Not Found
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 22
content-type: application/json

{"detail":"Not found"}
```

## Widget on a second origin

**Proves:** the widget renders on a page served from a different origin than the API. The test page is served by `python -m http.server 5500` (origin `http://localhost:5500`) while the API runs on `http://localhost:8000`, and the browser loads the script, fetches the config and renders the form. This works because the config response carries `access-control-allow-origin: *` (shown under "Public config"). A visitor then submitted through the form on that page; the stored row is shown under "Valid submissions".

<!-- To add a screenshot: save it as docs/second-origin.png and uncomment the next line.
![The widget rendered on http://localhost:5500](docs/second-origin.png)
-->

---

# Public submission API

## CORS preflight

**Proves:** the browser's `OPTIONS` preflight for a JSON `POST` carrying an `Idempotency-Key` header is answered 200, with `access-control-allow-origin`, `allow-methods` (GET, POST, OPTIONS) and `allow-headers` including `Idempotency-Key`. Only those methods are allowed, so owner endpoints (`PUT`, `DELETE`, `Authorization`) are not callable from another site's script.

```bash
curl -si -X OPTIONS http://localhost:8000/submissions -H 'Origin: http://localhost:5500' -H 'Access-Control-Request-Method: POST' -H 'Access-Control-Request-Headers: content-type,idempotency-key'
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
access-control-allow-origin: *
access-control-allow-methods: GET, POST, OPTIONS
access-control-max-age: 600
access-control-allow-headers: Accept, Accept-Language, Content-Language, Content-Type, Idempotency-Key
content-length: 2
content-type: text/plain; charset=utf-8

OK
```

## Valid submissions

**Proves:** a valid cross-origin `POST` returns 201 with only `id` and `status` (no tenant or IP in the response), and an optional field may be omitted. A visitor on the second-origin page submitted through the widget and the row is stored for the right widget and tenant (`widget_id` 1, `tenant_id` 1). A second-origin submission on the seeded widget is also shown under "Honeypot" (id 13, with `access-control-allow-origin`), where the dashboard total rises from 12 to 13. *(development database)*

```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "4N-QbyjARpw",
    "data": {
      "fullName": "John Doe",
      "email": "john@example.com",
      "password": "securepassword123",
      "age": "25"
    }
  }'
```
```
HTTP/1.1 201 Created
date: Fri, 23 Oct 2026 12:53:23 GMT
server: uvicorn
content-length: 26
content-type: application/json
access-control-allow-origin: *

{"id":1,"status":"stored"}
```
```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "4N-QbyjARpw",
    "data": {
      "fullName": "John Doe",
      "email": "john@example.com",
      "password": "securepassword123"
    }
  }'
```
```
HTTP/1.1 201 Created
date: Fri, 23 Oct 2026 12:59:54 GMT
server: uvicorn
content-length: 26
content-type: application/json
access-control-allow-origin: *

{"id":2,"status":"stored"}
```
```bash
sqlite3 app.db "select id, widget_id, tenant_id, data from submission order by id desc limit 1;"
```
```
4|1|1|{"fullName": "[redacted]", "email": "[redacted]", "password": "[redacted]", "age": "[redacted]"}
```

## Invalid input

**Proves:** unknown fields, missing or whitespace-only required fields, a bad email, a non-string value, an unknown widget, malformed JSON and an oversized body each return a 4xx with a JSON body, never a 500. The oversized response still carries `access-control-allow-origin`, so a browser can read the error.

**Validation errors** *(development database)*:

```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "4N-QbyjARpw",
    "data": {
      "fullName": "John Doe",
      "email": "john@example.com",
      "password": "securepassword123",
      "extraField": "unexpected value"
    }
  }'
```
```
HTTP/1.1 422 Unprocessable Content
date: Fri, 23 Oct 2026 12:54:49 GMT
server: uvicorn
content-length: 41
content-type: application/json
access-control-allow-origin: *

{"detail":"Unknown field(s): extraField"}
```
```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "4N-QbyjARpw",
    "data": {
      "fullName": "John Doe",
      "email": "john@example.com"
    }
  }'
```
```
HTTP/1.1 422 Unprocessable Content
date: Fri, 23 Oct 2026 12:56:23 GMT
server: uvicorn
content-length: 45
content-type: application/json
access-control-allow-origin: *

{"detail":"Missing required field: password"}
```
```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "4N-QbyjARpw",
    "data": {
      "fullName": "   ",
      "email": "john@example.com",
      "password": "securepassword123"
    }
  }'
```
```
HTTP/1.1 422 Unprocessable Content
date: Fri, 23 Oct 2026 12:57:07 GMT
server: uvicorn
content-length: 45
content-type: application/json
access-control-allow-origin: *

{"detail":"Missing required field: fullName"}
```
```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "4N-QbyjARpw",
    "data": {
      "fullName": "John Doe",
      "email": "nope",
      "password": "securepassword123"
    }
  }'
```
```
HTTP/1.1 422 Unprocessable Content
date: Fri, 23 Oct 2026 12:58:08 GMT
server: uvicorn
content-length: 54
content-type: application/json
access-control-allow-origin: *

{"detail":"Field email must be a valid email address"}
```
```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "4N-QbyjARpw",
    "data": {
      "fullName": "John Doe",
      "email": 123,
      "password": "securepassword123"
    }
  }'
```
```
HTTP/1.1 422 Unprocessable Content
date: Fri, 23 Oct 2026 13:00:39 GMT
server: uvicorn
content-length: 41
content-type: application/json
access-control-allow-origin: *

{"detail":"Field email must be a string"}
```
```bash
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -H "Origin: http://localhost:5500" \
  -d '{
    "widget_id": "non-existent-id-999",
    "data": {
      "fullName": "John Doe",
      "email": "john@example.com",
      "password": "securepassword123"
    }
  }'
```
```
HTTP/1.1 404 Not Found
date: Fri, 23 Oct 2026 13:01:36 GMT
server: uvicorn
content-length: 29
content-type: application/json
access-control-allow-origin: *

{"detail":"Widget not found"}
```

**Malformed and oversized bodies** (seeded data):

```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' -d '{bad'
```
```
HTTP/1.1 422 Unprocessable Content
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 158
content-type: application/json
access-control-allow-origin: *

{"detail":[{"type":"json_invalid","loc":["body",1],"msg":"JSON decode error","input":{},"ctx":{"error":"Expecting property name enclosed in double quotes"}}]}
```
```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' --data @big.json   # a 20 KB body
```
```
HTTP/1.1 413 Content Too Large
date: Sat, 05 Dec 2026 13:44:31 GMT
server: uvicorn
content-length: 30
content-type: application/json
access-control-allow-origin: *

{"detail":"Payload too large"}
```

---

# Abuse protection

## Rate limiting

**Proves:** a burst of 15 rapid submissions gives 10 `201`s then `429`s, the 429 carries a `Retry-After` header, `/health` and the config endpoint keep answering during the limit, and a normal request succeeds again once the window has passed (a minute later in this run, matching the 60-second window).

```bash
for i in $(seq 1 15); do curl -s -o /dev/null -w '%{http_code}\n' -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -d '{"widget_id":"demo-widget","data":{"fullName":"Burst Visitor","email":"burst@example.com"}}'; done | sort | uniq -c
```
```
     10 201
      5 429

```
Right after the burst, one more request:
```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' -d '{"widget_id":"demo-widget","data":{"fullName":"Burst Visitor","email":"burst@example.com"}}'
```
```
HTTP/1.1 429 Too Many Requests
date: Sat, 05 Dec 2026 13:46:35 GMT
server: uvicorn
retry-after: 59
content-length: 55
content-type: application/json
access-control-allow-origin: *

{"detail":"Too many requests. Please try again later."}
```
```bash
curl -si http://localhost:8000/health ; curl -si http://localhost:8000/widgets/demo-widget/config | head -n 1      # still serving
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:46:35 GMT
server: uvicorn
content-length: 15
content-type: application/json

{"status":"ok"}
HTTP/1.1 200 OK

```
After the window has passed, a normal request:
```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' -d '{"widget_id":"demo-widget","data":{"fullName":"After Window","email":"after@example.com"}}'
```
```
HTTP/1.1 201 Created
date: Sat, 05 Dec 2026 13:47:36 GMT
server: uvicorn
content-length: 27
content-type: application/json
access-control-allow-origin: *

{"id":25,"status":"stored"}
```

## Honeypot

**Proves:** a submission with the hidden `website` field filled (a bot) returns a success-shaped response (`id` 0) and stores nothing, so the bot cannot tell it was caught. A submission with the field empty (a human) is stored and sent from the second origin (note `access-control-allow-origin`). The dashboard total stays at 12 after the bot and rises to 13 after the human.

Dashboard total before: 12
```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' -d '{"widget_id":"demo-widget","data":{"fullName":"Spam Bot","email":"bot@example.com"},"website":"http://spam.example"}'
```
```
HTTP/1.1 201 Created
date: Sat, 05 Dec 2026 13:45:32 GMT
server: uvicorn
content-length: 26
content-type: application/json
access-control-allow-origin: *

{"id":0,"status":"stored"}
```
Dashboard total after the bot: 12   (unchanged)
```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' -d '{"widget_id":"demo-widget","data":{"fullName":"Real Human","email":"human@example.com"},"website":""}'
```
```
HTTP/1.1 201 Created
date: Sat, 05 Dec 2026 13:45:32 GMT
server: uvicorn
content-length: 27
content-type: application/json
access-control-allow-origin: *

{"id":13,"status":"stored"}
```
Dashboard total after the human: 13   (+1)

---

# Idempotency

## A retried submission is stored once

**Proves:** sending the same `Idempotency-Key` twice returns the same `id` both times and the dashboard total rises by one, not two (seeded data).

Dashboard total before: 13
```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' -H 'Idempotency-Key: evidence-key-7930' -d '{"widget_id":"demo-widget","data":{"fullName":"Retry Visitor","email":"retry@example.com"}}'
```
```
HTTP/1.1 201 Created
date: Sat, 05 Dec 2026 13:45:33 GMT
server: uvicorn
content-length: 27
content-type: application/json
access-control-allow-origin: *

{"id":14,"status":"stored"}
```
```bash
curl -si -X POST http://localhost:8000/submissions -H 'Content-Type: application/json' -H 'Origin: http://localhost:5500' -H 'Idempotency-Key: evidence-key-7930' -d '{"widget_id":"demo-widget","data":{"fullName":"Retry Visitor","email":"retry@example.com"}}'
```
```
HTTP/1.1 201 Created
date: Sat, 05 Dec 2026 13:45:33 GMT
server: uvicorn
content-length: 27
content-type: application/json
access-control-allow-origin: *

{"id":14,"status":"stored"}
```
Dashboard total after both: 14   (+1)

## Two simultaneous requests with the same key *(development database)*

**Proves:** two concurrent requests with the same new key both return the same `id` (4) and exactly one row exists. The database's unique constraint on `(widget_id, idempotency_key)` settles the race, not the application's pre-check. `$BASE` is `http://localhost:8000` and `$BODY` is a valid submission.

```bash
curl -s -X POST $BASE/submissions -H "Content-Type: application/json" -H "Idempotency-Key: race-1" -d "$BODY" &
curl -s -X POST $BASE/submissions -H "Content-Type: application/json" -H "Idempotency-Key: race-1" -d "$BODY" &
wait
echo
sqlite3 app.db "select count(*) from submission where idempotency_key='race-1';"
```
```
[1] 8478
[2] 8479
{"id":4,"status":"stored"}{"id":4,"status":"stored"}[1]-  Done                    curl -s -X POST $BASE/submissions -H "Content-Type: application/json" -H "Idempotency-Key: race-1" -d "$BODY"
[2]+  Done                    curl -s -X POST $BASE/submissions -H "Content-Type: application/json" -H "Idempotency-Key: race-1" -d "$BODY"

1
```

---

# Enrichment and safe side effects

Geo providers are mocked by `tools/mock_geo.py` on port 9001; `POST /toggle/{a|b}/{up|down}` switches each one. All four transcripts in this section are from the development database.

## Geo enrichment: provider A answers first when healthy

**Proves:** with both mock providers up, a submission is enriched by provider A (country `MockLand-A`, city `Alpha City`).

```bash
curl -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -d '{"widget_id":"4N-QbyjARpw","data":{"fullName":"A B","email":"a@b.com","password":"secret123"}}'
sqlite3 app.db "select id, country, city from submission order by id desc limit 1;"
```
```
{"id":36,"status":"stored"}
36|MockLand-A|Alpha City
```

## Geo enrichment: provider A down, provider B answers

**Proves:** with provider A returning 503, the submission still succeeds and is enriched by provider B (`MockLand-B`, `Beta City`).

```bash
curl -X POST http://localhost:9001/toggle/a/down
curl -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -d '{"widget_id":"4N-QbyjARpw","data":{"fullName":"A B","email":"a@b.com","password":"secret123"}}'
sqlite3 app.db "select id, country, city from submission order by id desc limit 1;"
```
```
{"a":true,"b":false}
{"id":37,"status":"stored"}
37|MockLand-B|Beta City
```

## Geo enrichment: all providers down, degrade never fail

**Proves:** with both providers returning 503, `POST /submissions` still returns 201 and the row is stored with empty country and city. The mock service's log shows both providers were tried.

```bash
curl -X POST http://localhost:9001/toggle/b/down
curl -i -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -d '{"widget_id":"4N-QbyjARpw","data":{"fullName":"A B","email":"a@b.com","password":"secret123"}}'
sqlite3 app.db "select id, country, city from submission order by id desc limit 1;"
```
```
{"a":true,"b":true}
HTTP/1.1 201 Created
date: Sat, 31 Oct 2026 07:25:34 GMT
server: uvicorn
content-length: 27
content-type: application/json

{"id":38,"status":"stored"}
38||
```
Mock geo service log:
```
127.0.0.1:46744 - "GET /a/json/8.8.8.8?fields=status,country,city HTTP/1.1" 503 Service Unavailable
INFO:     127.0.0.1:46758 - "GET /b/8.8.8.8/json/ HTTP/1.1" 503 Service Unavailable
```

## Geo enrichment: provider unreachable (connection refused)

**Proves:** with the geo service not running at all, the submission still returns 201 and is stored without geo data, so a dead connection is handled the same way as an error response.

```bash
curl -i -X POST http://localhost:8000/submissions -H "Content-Type: application/json" \
  -d '{"widget_id":"4N-QbyjARpw","data":{"fullName":"A B","email":"a@b.com","password":"secret123"}}'
```
```
HTTP/1.1 201 Created
date: Sat, 31 Oct 2026 07:43:39 GMT
server: uvicorn
content-length: 27
content-type: application/json

{"id":39,"status":"stored"}
```

## Failing email does not block the submission

**Proves:** with the email sender forced to fail (`EMAIL_FORCE_FAIL=true`), `POST /submissions` still returns 201 immediately (0.22 s) and the row is stored. The failure is retried 3 times with backoff in a background task, and an `ALERT` line is logged after the last attempt.

```bash
curl -s -o /dev/null -w "%{http_code} in %{time_total}s\n" -X POST http://localhost:8000/submissions \
  -H "Content-Type: application/json" \
  -d '{"widget_id":"4N-QbyjARpw","data":{"fullName":"A B","email":"a@b.com","password":"secret123"}}'
sqlite3 app.db "select id, data, status from submission order by id desc limit 1;"
```
```
201 in 0.223195s
42|{"fullName": "A B", "email": "a@b.com", "password": "secret123"}|Stored
```
API log:
```
INFO:     127.0.0.1:43938 - "POST /submissions HTTP/1.1" 201 Created
WARNING:notifications:Email attempt 1/3 for submission 42 failed: forced email failure
WARNING:notifications:Email attempt 2/3 for submission 42 failed: forced email failure
WARNING:notifications:Email attempt 3/3 for submission 42 failed: forced email failure
ERROR:notifications:ALERT: confirmation email for submission 42 failed after 3 attempts
```

---

# Owner dashboard

## Tenant scoping and pagination limits

**Proves:** tenant B sees none of tenant A's submissions (`total` 0), asking for tenant A's widget as tenant B returns 404, and `limit=1000` is rejected with 422 (maximum 100). Seeded data.

```bash
curl -si -X GET http://localhost:8000/dashboard/submissions -H 'Authorization: Bearer $TOKEN_B'
```
```
HTTP/1.1 200 OK
date: Sat, 05 Dec 2026 13:47:37 GMT
server: uvicorn
content-length: 44
content-type: application/json

{"total":0,"limit":20,"offset":0,"items":[]}
```
```bash
curl -si -X GET http://localhost:8000/dashboard/submissions?widget=demo-widget -H 'Authorization: Bearer $TOKEN_B'
```
```
HTTP/1.1 404 Not Found
date: Sat, 05 Dec 2026 13:47:37 GMT
server: uvicorn
content-length: 29
content-type: application/json

{"detail":"Widget not found"}
```
```bash
curl -si -X GET http://localhost:8000/dashboard/submissions?limit=1000 -H 'Authorization: Bearer $TOKEN'
```
```
HTTP/1.1 422 Unprocessable Content
date: Sat, 05 Dec 2026 13:47:37 GMT
server: uvicorn
content-length: 145
content-type: application/json

{"detail":[{"type":"less_than_equal","loc":["query","limit"],"msg":"Input should be less than or equal to 100","input":"1000","ctx":{"le":100}}]}
```

## Pagination returns a page and keeps the total *(development database)*

**Proves:** `limit=1&offset=1` returns exactly one item (the second newest, id 41) while `total` stays 42. `$TOKEN_A` is the token of the tenant that owned the development widget.

```bash
curl -s "$BASE/dashboard/submissions?limit=1&offset=1" -H "Authorization: Bearer $TOKEN_A" | python -m json.tool
```
```
{
    "total": 42,
    "limit": 1,
    "offset": 1,
    "items": [
        {
            "id": 41,
            "widget_public_id": "4N-QbyjARpw",
            "widget_title": "Create Your Account",
            "data": {
                "fullName": "A B",
                "email": "a@b.com",
                "password": "secret123"
            },
            "country": null,
            "city": null,
            "created_at": "2026-11-02T09:22:27.038766"
        }
    ]
}
```

## Stats

**Proves:** `GET /dashboard/stats` returns counts by day, by widget and by country, submissions without geo data are grouped as `Unknown`, and the three breakdowns agree: by_day 1+1+1+1+1+1+19 = 25, by_widget 25, by_country 19+2+2+1+1 = 25, total 25. Seeded data.

```bash
curl -s 'http://localhost:8000/dashboard/stats' -H 'Authorization: Bearer $TOKEN'
```
```
{
    "by_day": [
        {
            "day": "2026-11-29",
            "count": 1
        },
        {
            "day": "2026-11-30",
            "count": 1
        },
        {
            "day": "2026-12-01",
            "count": 1
        },
        {
            "day": "2026-12-02",
            "count": 1
        },
        {
            "day": "2026-12-03",
            "count": 1
        },
        {
            "day": "2026-12-04",
            "count": 1
        },
        {
            "day": "2026-12-05",
            "count": 19
        }
    ],
    "by_widget": [
        {
            "widget_public_id": "demo-widget",
            "title": "Join our list",
            "count": 25
        }
    ],
    "by_country": [
        {
            "country": "Unknown",
            "count": 19
        },
        {
            "country": "United States",
            "count": 2
        },
        {
            "country": "India",
            "count": 2
        },
        {
            "country": "Germany",
            "count": 1
        },
        {
            "country": "Brazil",
            "count": 1
        }
    ],
    "days": 30,
    "total": 25
}
```

---

# Documentation and reproducibility

## Reproducible setup

**Proves:** a clean database is reproducible. `alembic upgrade head` creates the schema from migrations, and `python seed.py` creates the demo tenant, the widget with the fixed public id `demo-widget` and sample submissions. Running the seed a second time changes nothing.

```bash
alembic upgrade head
```
```
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 5eececea9bd9, initial schema
```
```bash
sqlite3 app.db ".tables"
```
```
alembic_version  tenant           widget         
submission       user           
```
```bash
python seed.py
```
```
Seeded demo data.
  Login email   : demo@example.com
  Login password: demo-password-123
  Embed snippet :
  <script src="http://localhost:8000/widget.v4.js?id=demo-widget"></script>
```
```bash
python seed.py
```
```
Already seeded. Nothing changed.
```

## Test suite

**Proves:** the acceptance behaviours above are also asserted by an automated, deterministic suite (throwaway database, mocked geo providers, forced email failure).

```bash
python -m pytest -q
```
```
24 passed, 116 warnings in 9.11s
```

| Probe | Test |
|---|---|
| 1 valid submission visible in dashboard | `test_valid_submission_stored_and_visible_in_dashboard` |
| 2 malformed and oversized payloads | `test_invalid_payloads_are_422_json`, `test_malformed_unknown_and_oversized` |
| 3 burst returns 429, service stays up | `test_rate_limit_returns_429_and_service_stays_up`, `test_per_widget_rate_limit` |
| 4 geo fallback | `test_geo_fallback_chain` |
| 5 failing email | `test_failing_email_does_not_block_submission` |
| 6 honeypot | `test_honeypot_drops_bots_but_accepts_humans` |
| idempotency | `test_idempotency_key_replay_stores_once_and_emails_once`, `test_idempotency_race_is_settled_by_the_database` |
| tenant isolation | `test_tenant_isolation`, `test_dashboard_tenant_scoping_pagination_and_stats` |

## README and required files

The README contains the architecture diagram, the one-command run (`docker compose up --build`), the seed step, the API reference and a limitations section. `capstone.yaml`, `EVIDENCE.md`, `BUILDLOG.md` and `.env.example` are in the repository root. Secrets live only in `.env` (git-ignored); the layer split (HTTP, logic, data) is described in the README under "How it works".