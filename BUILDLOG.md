# BUILDLOG

How I used AI on this capstone: where it helped, where it (or I) got it wrong,
and what I changed. I used an AI assistant as a tutor and reviewer. I typed and
ran the code myself, and I can explain every file in this repo.

## Where AI helped

- **Design.** It helped me turn the brief into a data model (Tenant, User, Widget,
  Submission) and an endpoint map. I decided on `tenant_id` being duplicated on
  `Submission` so every query can filter on it directly.
- **Concepts I had not used before:** CORS and preflight requests, versioned
  bundles with `immutable` caching, idempotency keys, and database migrations
  with Alembic.
- **Code review.** Most of my first drafts had bugs, and the AI pointed out each one.
  The list is below.
- **Refactor and tests.** The AI wrote the final split into HTTP / service /
  repository layers and the pytest acceptance suite. I ran the tests and
  checked the results against my own `curl` transcripts in EVIDENCE.md.

## Where AI was wrong or unhelpful

- **Placeholder in a command.** An example `curl` used `<public_id>` as a
  placeholder, I pasted it literally, and every request returned 404. I now put
  values in shell variables.
- **File name mismatch.** The AI called the rate limiter file `rate_limit.py`;
  mine is `ratelimit.py`. I fixed the import.
- **Outdated pattern.** It first suggested `@app.on_event("startup")`, which is
  deprecated. I switched to a lifespan function, and later removed table
  creation from startup entirely once I adopted Alembic.
- **Design doc drift.** DESIGN.md said `popover` and `signup_form`, but my first
  enum had different values. I updated the doc to match the code.

## My own mistakes, found while testing

- **bcrypt / passlib version clash.** Signup returned a 500 with a misleading
  "password cannot be longer than 72 bytes" error. The real cause was a version
  mismatch. I pinned `bcrypt==4.0.1`.
- **Virtual environment not active.** `No module named 'fastapi'` came from the
  system uvicorn. I now run `python -m uvicorn`.
- **JSON column annotation.** I typed a field as `JSON` (a SQLAlchemy type)
  instead of `dict`.
- **Required geo fields.** `country` and `city` were required, which would have
  made a submission fail when both geo providers are down. I made them optional.
- **Query not executed.** I called `.first()` on a `select(...)` instead of on
  `session.exec(...)`. I made the same mistake with `.all()` in the dashboard.
- **Typos.** `hashed_password` vs `password_hash`, `.key()` vs `.keys()`,
  `maxlength` vs `max_length` (the last one silently disabled my length limit).
- **Token pasted wrongly.** I pasted the whole JSON response, then the token with
  quotes, into the Authorize box, and got 401s.
- **Honeypot dropped every real visitor.** I compared the honeypot value with
  `!= None`, but an empty form field arrives as `""`. Real submissions were
  silently discarded while the widget showed "Thanks!". The sign was an empty
  table. I changed it to a truthiness check, and I now test both the bot case
  and the human case.
- **Idempotency check in the wrong place.** My duplicate-key lookup ran after
  every successful insert, so no confirmation email was ever queued. I moved it
  into the `except IntegrityError` block.
- **Widget script bugs.** I attached `onsubmit` to the button instead of the form,
  and declared `attemptKey` inside an `if` block so it was out of scope.
- **Wrong database file.** `sqlite3 app.db` created an empty file in the wrong
  folder. I made the database path absolute in `database.py`.
- **Stale test page.** After resetting the database, my test page still pointed
  at a deleted widget id. This is why I added a seed script with a fixed
  `public_id`.

## What I changed after review

- Moved secrets into `.env` (with `.env.example` committed), and untracked
  `app.db` from git.
- Returned 404, not 403, for another tenant's widget, so ids can't be probed.
- Used one identical error for "wrong email" and "wrong password".
- Put the body-size limit before the CORS middleware, so a 413 still carries CORS
  headers and a browser can read it.
- Replaced `create_all()` with Alembic migrations, so schema changes are versioned.

## What I can explain without help

- Why the tenant filter lives inside the query (`get_owned_widget`).
- Why the widget script reads its own `<script src>` to find the API origin.
- Why `immutable` caching is safe for `widget.vN.js` but not for the config.
- Why the database unique constraint, not my "have I seen this key?" check, is what
  guarantees idempotency.
- Why `enrich()` never raises, and why the email runs after the response is sent.

## Known limitations (also in README)

- Rate limiter and background email retries are in-memory and per-process; a
  production system would use Redis and a real job queue.
- The 10 KB body limit trusts the `Content-Length` header.
- The geo free tier is HTTP-only.

- **Test suite wiped my dev database.** `database.py` hardcoded the SQLite path, so the
  tests ran their create/drop cycle on my real `app.db`. Alembic then reported being at
  the latest revision while the tables were gone, and downgrade failed with
  `NoSuchTableError`. I fixed `database.py` to read `DATABASE_URL`, and added a guard in
  `tests/conftest.py` that refuses to run unless the app is using the test database.
  The AI wrote the tests and had claimed they could not touch my real database.