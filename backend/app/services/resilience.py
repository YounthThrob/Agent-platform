from collections import defaultdict, deque
from dataclasses import dataclass
from threading import Lock
import time
from typing import Any


class DownstreamTimeoutError(Exception):
    """Raised when a downstream tool call times out."""


class DownstreamTransientError(Exception):
    """Raised when a downstream tool returns a transient 5xx/network error."""


@dataclass
class _CircuitState:
    consecutive_failures: int = 0
    open_until: float = 0.0


class ResilienceManager:
    """In-process rate limiter, circuit breaker, and deterministic fault injector."""

    def __init__(self) -> None:
        self._lock = Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._rate_limit_max: int = 60
            self._rate_limit_window_sec: float = 60.0
            self._rate_buckets: dict[tuple[str, str], deque[float]] = defaultdict(deque)

            self._cb_failure_threshold: int = 3
            self._cb_cooldown_sec: float = 30.0
            self._circuits: dict[str, _CircuitState] = defaultdict(_CircuitState)

            # Queue of fault modes per tool_name:
            # "timeout" | "transient_error" | "timeout_after_commit"
            self._fault_queues: dict[str, deque[str]] = defaultdict(deque)
            # Simulated downstream idempotency ledger for reconciliation lookup
            self._downstream_reconcile_store: dict[tuple[str, str], dict[str, Any]] = {}

    def configure_rate_limit(self, *, max_requests: int, window_seconds: float = 60.0) -> None:
        with self._lock:
            self._rate_limit_max = max_requests
            self._rate_limit_window_sec = window_seconds

    def configure_circuit_breaker(self, *, failure_threshold: int, cooldown_seconds: float = 30.0) -> None:
        with self._lock:
            self._cb_failure_threshold = failure_threshold
            self._cb_cooldown_sec = cooldown_seconds

    def inject_faults(self, tool_name: str, faults: list[str]) -> None:
        with self._lock:
            self._fault_queues[tool_name] = deque(faults)

    def check_rate_limit(self, tenant_id: str, tool_name: str, *, now: float | None = None) -> bool:
        ts = now if now is not None else time.monotonic()
        key = (tenant_id, tool_name)
        with self._lock:
            bucket = self._rate_buckets[key]
            cutoff = ts - self._rate_limit_window_sec
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self._rate_limit_max:
                return False
            bucket.append(ts)
            return True

    def is_circuit_open(self, tool_name: str, *, now: float | None = None) -> bool:
        ts = now if now is not None else time.monotonic()
        with self._lock:
            state = self._circuits[tool_name]
            return state.open_until > ts

    def record_success(self, tool_name: str) -> None:
        with self._lock:
            state = self._circuits[tool_name]
            state.consecutive_failures = 0
            state.open_until = 0.0

    def record_failure(self, tool_name: str, *, now: float | None = None) -> None:
        ts = now if now is not None else time.monotonic()
        with self._lock:
            state = self._circuits[tool_name]
            state.consecutive_failures += 1
            if state.consecutive_failures >= self._cb_failure_threshold:
                state.open_until = ts + self._cb_cooldown_sec

    def pop_injected_fault(self, tool_name: str) -> str | None:
        with self._lock:
            queue = self._fault_queues.get(tool_name)
            if queue:
                return queue.popleft()
            return None

    def record_downstream_committed(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
        record: dict[str, Any],
    ) -> None:
        with self._lock:
            self._downstream_reconcile_store[(tenant_id, idempotency_key)] = record

    def lookup_downstream_status(
        self,
        *,
        tenant_id: str,
        idempotency_key: str,
    ) -> dict[str, Any] | None:
        with self._lock:
            return self._downstream_reconcile_store.get((tenant_id, idempotency_key))


resilience_manager = ResilienceManager()


def reset_resilience_state() -> None:
    resilience_manager.reset()
