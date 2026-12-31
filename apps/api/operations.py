"""Production rate limits and low-cardinality HTTP metrics."""

from functools import lru_cache
from ipaddress import ip_address

from prometheus_client import Counter, Gauge, Histogram
from redis import Redis
from redis.backoff import NoBackoff
from redis.exceptions import RedisError
from redis.retry import Retry
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from .runtime import CA, secret

ready = Gauge("rca_ready", "Last readiness probe succeeded")
requests = Counter("rca_http_requests", "HTTP responses", ["route", "status"])
latency = Histogram(
    "rca_request_seconds",
    "Time to response headers",
    ["route"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60),
)
DEMO = {
    "/v1/logs/preview",
    "/v1/logs/sample/anomalies",
    "/v1/investigations/sample",
    "/v1/investigations/preview",
    "/v1/knowledge/demo/ask",
}


@lru_cache(maxsize=1)
def cache():
    return Redis(
        host="redis",
        ssl=True,
        ssl_ca_certs=CA,
        ssl_check_hostname=True,
        password=secret("REDIS_PASSWORD"),
        socket_timeout=2,
        socket_connect_timeout=2,
        max_connections=64,
        retry=Retry(NoBackoff(), 0),
    )


def consume(client, key):
    # MULTI/EXEC keeps the increment and first expiry atomic.
    with client.pipeline() as pipe:
        count, _ = pipe.incr(key).expire(key, 60, nx=True).execute()
    return count


async def guard(request):
    path = request.url.path.rstrip("/")
    if path in DEMO:
        return JSONResponse({"detail": "not_found"}, 404)
    if not path.startswith("/v1/"):
        return None
    # The sole public entrypoint overwrites this header with the peer IP.
    try:
        peer = ip_address(request.headers.get("X-RCA-Peer", ""))
    except ValueError:
        return JSONResponse({"detail": "proxy_required"}, 403)
    login = path == "/v1/auth/login"
    key = f"limit:{'login' if login else 'api'}:{peer}"
    try:
        count = await run_in_threadpool(lambda: consume(cache(), key))
    except RedisError:
        return JSONResponse({"detail": "limiter_unavailable"}, 503)
    if count > (10 if login else 180):
        return JSONResponse(
            {"detail": "rate_limited"}, 429, headers={"Retry-After": "60"}
        )
    return None
