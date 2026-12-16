"""进程内轻量指标计数（不引入外部依赖）。"""

import threading


class MetricsRecorder:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, int] = {}

    def _inc(self, name: str) -> None:
        with self._lock:
            self._counters[name] = self._counters.get(name, 0) + 1

    def inc_run_started(self) -> None:
        self._inc("run_started")

    def inc_run_finished(self) -> None:
        self._inc("run_finished")

    def inc_tool_call(self) -> None:
        self._inc("tool_call")

    def inc_approval(self) -> None:
        self._inc("approval")

    def observe_duration(self, name: str, duration_ms: int) -> None:
        with self._lock:
            self._counters[f"{name}_duration_ms_total"] = (
                self._counters.get(f"{name}_duration_ms_total", 0) + duration_ms
            )

    def snapshot(self) -> dict[str, int]:
        with self._lock:
            return dict(self._counters)
