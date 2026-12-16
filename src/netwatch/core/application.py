"""Application-level orchestration for monitoring, history and alert events."""
from __future__ import annotations

import threading
from collections import defaultdict, deque
from collections.abc import Callable
from pathlib import Path
from typing import Self

from netwatch.core.alerts import AlertManager
from netwatch.core.engine import MonitoringEngine, MonitorTarget, ProbeResult
from netwatch.core.storage import HistoryStore


class MonitoringService:
    """Coordinates monitoring without depending on Qt or another presentation toolkit.

    Result callbacks execute on probe worker threads. Consumers that update a GUI
    must marshal those callbacks onto their UI thread.
    """

    def __init__(
        self,
        database: str | Path,
        on_result: Callable[[ProbeResult], None] | None = None,
        on_alert: Callable[[object], None] | None = None,
        max_workers: int = 8,
    ) -> None:
        self.store = HistoryStore(database)
        self.alerts = AlertManager()
        self._on_result = on_result or (lambda _result: None)
        self._on_alert = on_alert or (lambda _event: None)
        self._lock = threading.RLock()
        self._samples: dict[str, deque[ProbeResult]] = defaultdict(lambda: deque(maxlen=100))
        self.engine = MonitoringEngine(self._handle_result, max_workers=max_workers)
        self._closed = False

    def _handle_result(self, result: ProbeResult) -> None:
        with self._lock:
            if self._closed:
                return
            self._samples[result.target_id].append(result)
            samples = self._samples[result.target_id]
            loss = sum(not sample.success for sample in samples) * 100.0 / len(samples)
        self.store.add_sample(result)
        for event in self.alerts.evaluate(result, loss):
            self.store.add_event(event.severity, event.category, event.message, event.target_id)
            self._on_alert(event)
        self._on_result(result)

    def add_target(self, target: MonitorTarget) -> None:
        self.engine.add(target)

    def remove_target(self, target_id: str) -> None:
        self.engine.remove(target_id)
        with self._lock:
            self._samples.pop(target_id, None)

    def pause_target(self, target_id: str) -> None:
        self.engine.set_enabled(target_id, False)

    def resume_target(self, target_id: str) -> None:
        self.engine.set_enabled(target_id, True)

    def targets(self) -> tuple[MonitorTarget, ...]:
        return self.engine.targets()

    def history(self, target_id: str, limit: int = 1000) -> list[dict[str, object]]:
        return self.store.history(target_id, limit)

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
        self.engine.close()
        self.store.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()
