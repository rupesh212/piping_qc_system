"""Thread-safe pure-Python Prometheus exposition metrics registry."""
import threading
from collections import defaultdict


class MetricsRegistry:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
        self._http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self._ocr_jobs: dict[str, int] = defaultdict(int)

    def record_http(self, method: str, path: str, status_code: int, duration_seconds: float) -> None:
        with self._lock:
            self._http_requests[(method, path, status_code)] += 1
            self._http_duration_sum[(method, path)] += max(0.0, duration_seconds)
            self._http_duration_count[(method, path)] += 1

    def record_ocr_job(self, status: str) -> None:
        with self._lock:
            self._ocr_jobs[status] += 1

    def render_prometheus(self) -> str:
        lines: list[str] = [
            "# HELP http_requests_total Total HTTP requests handled by FastAPI.",
            "# TYPE http_requests_total counter",
        ]
        with self._lock:
            for (method, path, status), count in sorted(self._http_requests.items()):
                safe_path = path.replace('"', '\\"')
                lines.append(
                    f'http_requests_total{{method="{method}",path="{safe_path}",status="{status}"}} {count}'
                )
            lines.append("# HELP http_request_duration_seconds Total HTTP request duration.")
            lines.append("# TYPE http_request_duration_seconds summary")
            for (method, path), total in sorted(self._http_duration_sum.items()):
                safe_path = path.replace('"', '\\"')
                cnt = self._http_duration_count[(method, path)]
                lines.append(
                    f'http_request_duration_seconds_sum{{method="{method}",path="{safe_path}"}} {total:.6f}'
                )
                lines.append(
                    f'http_request_duration_seconds_count{{method="{method}",path="{safe_path}"}} {cnt}'
                )
            lines.append("# HELP ocr_jobs_total Total OCR background jobs finished by status.")
            lines.append("# TYPE ocr_jobs_total counter")
            for status, count in sorted(self._ocr_jobs.items()):
                lines.append(f'ocr_jobs_total{{status="{status}"}} {count}')
        return "\n".join(lines) + "\n"

    def reset(self) -> None:
        with self._lock:
            self._http_requests.clear()
            self._http_duration_sum.clear()
            self._http_duration_count.clear()
            self._ocr_jobs.clear()


metrics_registry = MetricsRegistry()
