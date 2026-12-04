import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from auth import router as auth_router
from dashboard import router as dashboard_router
from errors import AppError
from public import router as public_router
from submissions import router as submissions_router
from widgets import router as widgets_router

logging.basicConfig(level=logging.INFO)

# Schema is managed by Alembic migrations (`alembic upgrade head`), not at startup.
app = FastAPI(title="Embeddable Widget & Lead-Capture Platform")

MAX_BODY_BYTES = 10_000


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    """Turn domain errors from the service layer into clean JSON 4xx responses."""
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)


# Middleware added LAST is the OUTERMOST. Define the size limit first and add CORS
# after it, so even a 413 carries CORS headers and a browser can read the error.
@app.middleware("http")
async def limit_body_size(request: Request, call_next):
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_BODY_BYTES:
        return JSONResponse({"detail": "Payload too large"}, status_code=413)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # customers' sites are unknown, so public routes accept any origin
    allow_methods=["GET", "POST", "OPTIONS"],  # no PUT/DELETE: owner endpoints aren't reachable cross-origin
    allow_headers=["Content-Type", "Idempotency-Key"],  # no Authorization, for the same reason
    allow_credentials=False,  # bearer tokens, not cookies: this is what makes "*" safe
    max_age=600,
)

app.include_router(auth_router)
app.include_router(widgets_router)
app.include_router(public_router)
app.include_router(submissions_router)
app.include_router(dashboard_router)


@app.get("/health")
def health():
    return {"status": "ok"}