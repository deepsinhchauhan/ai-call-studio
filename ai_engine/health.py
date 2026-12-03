"""Passive health and a single half-open recovery trial. No billable health pings."""
import asyncio
import time
from dataclasses import dataclass, field
from enum import StrEnum


class Category(StrEnum):
    AUTH = 'invalid_credentials'
    RATE = 'rate_limited'
    QUOTA = 'quota_exhausted'
    TIMEOUT = 'timeout'
    SERVER = 'service_unavailable'
    NETWORK = 'connection_failed'
    CLOSED = 'session_terminated'
    CONFIG = 'configuration_error'
    LOCAL = 'local_inference_failed'


class ProviderFailure(Exception):
    def __init__(self, category, retry_after=0,injected=False):
        self.category = Category(category)
        self.retry_after = max(0, min(float(retry_after or 0), 3600))
        self.injected=injected
        super().__init__(self.category.value)  # Never propagate SDK bodies/credentials.


def normalize(exc):
    if isinstance(exc, ProviderFailure):
        return exc
    code = getattr(exc, 'code', None) or getattr(exc, 'status_code', None)
    response = getattr(exc, 'response', None)
    code = code or getattr(response, 'status_code', None)
    # Text is inspected internally only; it is never logged or returned.
    detail = str(exc).lower()
    retry = getattr(exc, 'retry_after', 0)
    headers = getattr(response, 'headers', {}) or getattr(exc,'headers',{}) or {}
    try:
        retry = float(headers.get('Retry-After', retry) or 0)
    except (TypeError, ValueError):
        retry = 0
    if str(code) in {'401', '403', '1008'} or any(s in detail for s in ('api key not valid', 'invalid api key', 'permission_denied', 'unauthenticated')):
        category = Category.AUTH
    elif any(s in detail for s in ('quota', 'resource_exhausted')):
        category = Category.QUOTA
    elif str(code) == '429' or 'rate limit' in detail:
        category = Category.RATE
    elif isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        category = Category.TIMEOUT
    elif str(code).startswith('5') or str(code) in {'1011', '1012', '1013'}:
        category = Category.SERVER
    elif isinstance(exc, (ConnectionError, OSError)):
        category = Category.NETWORK
    elif 'connectionclosed' in type(exc).__name__.lower() or 'websocket' in detail or 'closed' in detail:
        category = Category.CLOSED
    else:
        category = Category.CONFIG
    return ProviderFailure(category, retry)


@dataclass
class Health:
    status: str = 'INITIALIZING'
    last_success: float | None = None
    last_failure: float | None = None
    category: str | None = None
    failures: int = 0
    retry_at: float = 0
    trial: bool = False
    latencies: list = field(default_factory=list)


class HealthManager:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.providers = {'gemini': Health(), 'local': Health()}
        self.configurations = {}

    def configure(self,name,fingerprint):
        if self.configurations.get(name)!=fingerprint:
            self.providers[name]=Health()
            self.configurations[name]=fingerprint

    def eligible(self, name):
        h = self.providers.setdefault(name, Health())
        if h.category == Category.AUTH or h.trial or self.clock() < h.retry_at:
            return False
        if h.failures:
            h.trial = True
        return True

    def success(self, name, latency=None):
        h = self.providers[name]
        h.status, h.failures, h.category, h.trial = 'HEALTHY', 0, None, False
        h.last_success, h.retry_at = time.time(), 0
        if latency is not None:
            h.latencies = (h.latencies + [latency])[-100:]

    def failure(self, name, error, cooldown):
        h = self.providers[name]
        h.failures += 1
        h.category, h.last_failure, h.trial = error.category.value, time.time(), False
        h.status = {Category.RATE: 'RATE_LIMITED', Category.QUOTA: 'QUOTA_EXHAUSTED'}.get(error.category, 'UNAVAILABLE')
        h.retry_at = self.clock() + max(cooldown, error.retry_after)

    def snapshot(self):
        return {name: {'status': h.status, 'failure_category': h.category,
                       'consecutive_failures': h.failures, 'last_success': h.last_success,
                       'last_failure': h.last_failure,
                       'retry_in_seconds': max(0, h.retry_at - self.clock()),
                       'retry_eligible': h.category != Category.AUTH and not h.trial and self.clock() >= h.retry_at,
                       'average_response_ms': sum(h.latencies)/len(h.latencies) if h.latencies else None}
                for name, h in self.providers.items()}
