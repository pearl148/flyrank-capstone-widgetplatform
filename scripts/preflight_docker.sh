#!/usr/bin/env bash
# Checks everything that commonly breaks the first `docker compose up --build`.
# Run from the project root:  bash scripts/preflight_docker.sh
# Prints OK / WARN / FIX lines. Fix every FIX line before building.
fix=0; warn=0
ok()   { echo "  OK   $1"; }
warn() { echo "  WARN $1"; warn=$((warn+1)); }
bad()  { echo "  FIX  $1"; fix=$((fix+1)); }

echo "1. Required files"
for f in Dockerfile docker-compose.yml docker-entrypoint.sh requirements.txt alembic.ini seed.py main.py \
         tools/mock_geo.py testsite/index.html; do
  [ -e "$f" ] && ok "$f" || bad "$f is missing"
done
[ -d migrations/versions ] && ls migrations/versions/*.py >/dev/null 2>&1 && ok "migrations/versions has migrations" || bad "no migration files in migrations/versions"

echo "2. Python packages the image installs from requirements.txt"
if [ -f requirements.txt ]; then
  norm=$(tr 'A-Z_' 'a-z-' < requirements.txt)
  for pkg in fastapi uvicorn sqlmodel alembic psycopg httpx email-validator python-dotenv passlib bcrypt python-jose python-multipart; do
    echo "$norm" | grep -qE "^$pkg(\[|==|>=|<=|~=|<|>| |$)|^$pkg-binary" && ok "$pkg" || bad "$pkg is not in requirements.txt (pip install it, then: pip freeze > requirements.txt)"
  done
  echo "$norm" | grep -qE '^psycopg\[binary\]|^psycopg-binary' || bad "psycopg[binary] missing: the container cannot talk to Postgres without it"
  grep -qE ' @ file:|^-e ' requirements.txt && bad "requirements.txt contains local-path entries (' @ file:' or '-e'); regenerate it from your venv"
fi

echo "3. Code that must work in Docker"
grep -qE 'getenv\(\s*["'"'"']DATABASE_URL|environ.*DATABASE_URL' database.py 2>/dev/null \
  && ok "database.py reads DATABASE_URL (so the container will use Postgres)" \
  || bad "database.py does not read DATABASE_URL: the container would silently use SQLite instead of Postgres"
grep -q 'DATABASE_URL' migrations/env.py 2>/dev/null && ok "migrations/env.py uses the app's DATABASE_URL" || bad "migrations/env.py does not use DATABASE_URL, so migrations would not target Postgres"
if [ -f config.py ]; then
  ver=$(grep -oE 'BUNDLE_VERSION *= *"v[0-9]+"' config.py | grep -oE 'v[0-9]+')
  [ -n "$ver" ] && [ -f "static/widget.$ver.js" ] && ok "static/widget.$ver.js exists for BUNDLE_VERSION=$ver" || bad "static/widget.<BUNDLE_VERSION>.js is missing"
  if [ -f testsite/index.html ]; then
    grep -q "widget.$ver.js" testsite/index.html && ok "testsite/index.html loads widget.$ver.js" || bad "testsite/index.html does not load widget.$ver.js"
    grep -q 'id=demo-widget' testsite/index.html && ok "testsite/index.html uses the fixed id demo-widget" || bad "testsite/index.html must use ?id=demo-widget (the seeded widget)"
  fi
fi
grep -q 'demo-widget' seed.py 2>/dev/null && ok "seed.py creates demo-widget" || bad "seed.py does not create demo-widget"

echo "4. Your local .env (docker compose reads it for a few settings)"
if [ -f .env ]; then
  grep -qiE '^EMAIL_FORCE_FAIL=true' .env && warn "EMAIL_FORCE_FAIL=true in .env: the container would fail every email on purpose. Set it to false."
  w=$(grep -E '^RATE_LIMIT_WINDOW_SECONDS=' .env | cut -d= -f2)
  [ -n "$w" ] && warn "RATE_LIMIT_WINDOW_SECONDS=$w in .env will be used by Docker too (default there is 10). Use WINDOW=$w with the evidence script."
  grep -qE '^SECRET_KEY=.+' .env && ok ".env has a SECRET_KEY (tokens survive container restarts)" || ok "no SECRET_KEY in .env (a temporary one is generated per start; fine)"
else
  ok "no .env (Docker defaults will be used)"
fi

echo "5. Git: a fresh clone only gets committed files"
if git rev-parse --git-dir >/dev/null 2>&1; then
  for f in Dockerfile docker-compose.yml docker-entrypoint.sh requirements.txt alembic.ini seed.py tools/mock_geo.py testsite/index.html capstone.yaml README.md LICENSE .env.example; do
    git ls-files --error-unmatch "$f" >/dev/null 2>&1 && ok "$f is tracked" || bad "$f is not committed (git add it)"
  done
  ls static/widget.*.js >/dev/null 2>&1 && git ls-files --error-unmatch static >/dev/null 2>&1 && ok "static/ bundle is tracked" || bad "static/widget.*.js is not committed"
  git ls-files migrations/versions | grep -q . && ok "migrations/versions are tracked" || bad "migration files are not committed"
  git ls-files --error-unmatch .env >/dev/null 2>&1 && bad ".env is tracked by git: remove it (git rm --cached .env) and rotate any secret in it"
  git ls-files --error-unmatch app.db >/dev/null 2>&1 && bad "app.db is tracked by git (git rm --cached app.db)"
  [ -z "$(git status --porcelain | grep -v '^??')" ] && ok "no uncommitted changes to tracked files" || warn "uncommitted changes exist: commit them before the fresh-clone test"
else
  warn "not a git repository"
fi

echo "6. Ports and Docker"
for p in 8000 5500 9001; do
  (echo > /dev/tcp/127.0.0.1/$p) >/dev/null 2>&1 && bad "port $p is already in use (stop the local server: ss -ltnp 'sport = :$p')" || ok "port $p is free"
done
if command -v docker >/dev/null 2>&1; then
  docker compose version >/dev/null 2>&1 && ok "docker compose is available" || bad "'docker compose' (v2 plugin) is not available"
  docker info >/dev/null 2>&1 && ok "Docker daemon is reachable" || bad "cannot reach the Docker daemon (is it running? permission denied? try: sudo usermod -aG docker \$USER, then log out and in)"
else
  bad "docker is not installed"
fi

echo
echo "Result: $fix to fix, $warn warning(s)."
[ "$fix" -eq 0 ] && echo "Ready: docker compose up --build" || echo "Fix the FIX lines above, then run this again."
exit $fix