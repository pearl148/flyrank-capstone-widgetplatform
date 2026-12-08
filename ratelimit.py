
import os
import time
import threading
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window = window_seconds
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> int:
        """Return 0 if allowed, otherwise seconds until retry."""
        now = time.monotonic()

        with self.lock:
            q = self.hits[key]

            # Remove expired timestamps
            while q and q[0] <= now - self.window:
                q.popleft()

            # Reject if the limit has been reached
            if len(q) >= self.max_requests:
                retry_after = q[0] + self.window - now
                return max(1, int(retry_after) + (
                    1 if retry_after > int(retry_after) else 0
                ))

            # Record the allowed request
            q.append(now)
            return 0


ip_limiter = SlidingWindowLimiter(
    int(os.getenv("RATE_LIMIT_IP_MAX", "10")),
    int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
)

widget_limiter = SlidingWindowLimiter(
    int(os.getenv("RATE_LIMIT_WIDGET_MAX", "100")),
    int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
)
