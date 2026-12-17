from __future__ import annotations

from collections import defaultdict
import math
import threading
import time
from typing import Callable


HISTOGRAM_BUCKETS = (0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape_label(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


class MetricsRegistry:
    def __init__(
        self,
        *,
        started_at: float | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.started_at = float(started_at if started_at is not None else clock())
        self.clock = clock
        self._request_counts: dict[tuple[str, str, int], int] = defaultdict(int)
        self._duration_counts: dict[tuple[str, str], int] = defaultdict(int)
        self._duration_sums: dict[tuple[str, str], float] = defaultdict(float)
        self._duration_buckets: dict[tuple[str, str, float], int] = defaultdict(int)
        self._readiness = 0
        self._lock = threading.RLock()

    def observe_http(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        normalized_method = str(method or "UNKNOWN").upper()
        normalized_route = str(route or "unmatched")
        duration = max(0.0, float(duration_seconds))
        with self._lock:
            self._request_counts[(normalized_method, normalized_route, int(status_code))] += 1
            key = (normalized_method, normalized_route)
            self._duration_counts[key] += 1
            self._duration_sums[key] += duration
            for bucket in HISTOGRAM_BUCKETS:
                if duration <= bucket:
                    self._duration_buckets[(normalized_method, normalized_route, bucket)] += 1

    def set_readiness(self, ready: bool) -> None:
        with self._lock:
            self._readiness = 1 if ready else 0

    def render(self, *, now: float | None = None) -> str:
        current = float(self.clock() if now is None else now)
        with self._lock:
            request_counts = dict(self._request_counts)
            duration_counts = dict(self._duration_counts)
            duration_sums = dict(self._duration_sums)
            duration_buckets = dict(self._duration_buckets)
            readiness = self._readiness
        lines = [
            "# HELP aitable_http_requests_total Total HTTP requests handled by route and status.",
            "# TYPE aitable_http_requests_total counter",
        ]
        for (method, route, status), value in sorted(request_counts.items()):
            lines.append(
                f'aitable_http_requests_total{{method="{_escape_label(method)}",route="{_escape_label(route)}",status="{status}"}} {value}'
            )
        lines.extend(
            [
                "# HELP aitable_http_request_duration_seconds HTTP request latency by route.",
                "# TYPE aitable_http_request_duration_seconds histogram",
            ]
        )
        for method, route in sorted(duration_counts):
            labels = f'method="{_escape_label(method)}",route="{_escape_label(route)}"'
            for bucket in HISTOGRAM_BUCKETS:
                value = duration_buckets.get((method, route, bucket), 0)
                lines.append(
                    f'aitable_http_request_duration_seconds_bucket{{{labels},le="{bucket:g}"}} {value}'
                )
            lines.append(
                f'aitable_http_request_duration_seconds_bucket{{{labels},le="+Inf"}} {duration_counts[(method, route)]}'
            )
            lines.append(
                f"aitable_http_request_duration_seconds_sum{{{labels}}} {duration_sums[(method, route)]:.9g}"
            )
            lines.append(
                f"aitable_http_request_duration_seconds_count{{{labels}}} {duration_counts[(method, route)]}"
            )
        uptime = max(0.0, current - self.started_at)
        if not math.isfinite(uptime):
            uptime = 0.0
        lines.extend(
            [
                "# HELP aitable_readiness Whether the last readiness probe succeeded.",
                "# TYPE aitable_readiness gauge",
                f"aitable_readiness {readiness}",
                "# HELP aitable_process_uptime_seconds Process uptime in seconds.",
                "# TYPE aitable_process_uptime_seconds gauge",
                f"aitable_process_uptime_seconds {uptime:.1f}",
            ]
        )
        return "\n".join(lines) + "\n"


metrics = MetricsRegistry()
